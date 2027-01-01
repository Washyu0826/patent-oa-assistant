"""The people of this host: one organisation, one table, managed on the host itself.

    python -m backend.gateway.accounts add lin --name 林大川
    python -m backend.gateway.accounts add mei --name 王小美 --role auditor --email mei@example.org
    python -m backend.gateway.accounts change lin --cases CASE-2027-001,CASE-2027-002
    python -m backend.gateway.accounts password lin    # a new one; whoever uses the old one is out
    python -m backend.gateway.accounts disable lin     # out at once, on every device
    python -m backend.gateway.accounts remove lin      # and nothing personal of theirs stays
    python -m backend.gateway.accounts list

There is no page for this on purpose: it takes a shell on the host, so nobody who only has a
browser can do it. Somebody with an address signs in with a link that is mailed to them, if
this host sends mail; everybody else with a password that is made here (80 random bits, shown once, stored as
argon2id): nobody can pick a weak one, or one they use elsewhere. Every change is a row of the
audit trail (Q13), and a change that cannot be recorded does not happen.
"""

from __future__ import annotations

import argparse
import contextlib
import re
import secrets
import sqlite3
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any, NamedTuple

from backend.shared import config
from backend.shared.models import User, UserRole

ORGANISATION = "tenant_org"
REMOVED = "（已刪除）"
_NAME = re.compile(r"(?!guest-)[a-z0-9][a-z0-9._-]{0,31}")
_ADDRESS = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_LETTERS = "abcdefghijkmnpqrstuvwxyz23456789"  # 32 of them; no l, o, 0 or 1
_ROLES = {
    UserRole.APPLICANT: "申請人：讀自己的通知函",
    UserRole.AUDITOR: "稽核：看稽核紀錄",
    UserRole.IT_ADMIN: "管理：看稽核紀錄、登記案件",
    UserRole.ATTORNEY: "專利師（凍結的專利師端）",
    UserRole.PARALEGAL: "助理（凍結的專利師端）",
}
_SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    user_id       TEXT PRIMARY KEY,
    display_name  TEXT NOT NULL,
    role          TEXT NOT NULL,
    email         TEXT UNIQUE COLLATE NOCASE,
    cases         TEXT NOT NULL DEFAULT '',
    daily_tokens  INTEGER NOT NULL,
    password_hash TEXT,
    active        INTEGER NOT NULL DEFAULT 1,
    version       INTEGER NOT NULL DEFAULT 1,  -- part of every session; a new number ends them all
    links         INTEGER NOT NULL DEFAULT 0   -- sign-in links used; each works for one number only
)
"""


class AccountError(ValueError):
    """Says what to do about it, to whoever is at the console."""


class Account(NamedTuple):
    user_id: str
    display_name: str
    role: str
    email: str | None
    cases: str
    daily_tokens: int
    password_hash: str | None
    active: int
    version: int
    links: int

    @property
    def user(self) -> User:
        return User(
            user_id=self.user_id,
            tenant_id=ORGANISATION,
            role=UserRole(self.role),
            display_name=self.display_name,
            daily_token_quota=self.daily_tokens,
        )

    @property
    def case_ids(self) -> set[str]:
        return set(self.cases.split())


def _path() -> Path:
    return Path(config.ACCOUNTS_DB_PATH)


def _rows(sql: str, *values: Any) -> list[Account]:
    if not _path().exists():
        return []
    with contextlib.closing(sqlite3.connect(f"{_path().resolve().as_uri()}?mode=ro", uri=True)) as db:
        return [Account(*row) for row in db.execute(f"SELECT {', '.join(Account._fields)} FROM accounts {sql}", values)]  # noqa: S608


def find(name: str) -> Account | None:
    """By account name or e-mail address. Disabled accounts too: ask for ``active``."""
    found = _rows("WHERE user_id = ? OR email = ?", name, name)
    return found[0] if found else None


def everyone() -> list[Account]:
    return _rows("ORDER BY user_id")


def _existing(name: str) -> Account:
    account = find(name)
    if account is None:
        raise AccountError(f"沒有「{name}」這個帳號。")
    if account.display_name == REMOVED:
        raise AccountError(f"「{name}」已經刪除，不能再用。要給別人用，請開一個新的帳號。")
    return account


@contextlib.contextmanager
def _changing(action: str, user_id: str, **what: Any) -> Iterator[sqlite3.Connection]:
    from backend.gateway import audit

    _path().parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(_path())) as db, db:  # committed after the row below, or not at all
        db.execute(_SCHEMA)
        yield db
        audit.writer.write(
            user=User(user_id="_console_", tenant_id=ORGANISATION, role=UserRole.IT_ADMIN, display_name="主機的指令列"),
            case_id=None,
            endpoint=f"console:accounts {action}",
            request_payload=what,
            response_payload=None,
            masked_rules=[],
            model_used=None,
            prompt_tokens=0,
            completion_tokens=0,
            latency_ms=0,
            policy_decisions={"account": user_id, **what},
        )


def _checked(email: str | None, cases: list[str] | None) -> dict[str, Any]:
    if email and not _ADDRESS.fullmatch(email):
        raise AccountError(f"「{email}」不是電子郵件地址。")
    if any(re.search(r"\s", case) for case in cases or []):
        raise AccountError("案件編號裡不能有空格。")
    fields: dict[str, Any] = {}
    if email is not None:
        fields["email"] = email or None
    if cases is not None:
        fields["cases"] = " ".join(sorted(set(cases)))
    return fields


def _hashed(password: str) -> str:
    from argon2 import PasswordHasher

    return PasswordHasher().hash(password)


def _new_password() -> str:
    return "-".join("".join(secrets.choice(_LETTERS) for _ in range(4)) for _ in range(4))


def add(
    user_id: str,
    display_name: str,
    role: UserRole = UserRole.APPLICANT,
    email: str | None = None,
    cases: list[str] | None = None,
    daily_tokens: int | None = None,
) -> str | None:
    """A new account. Returns its password, or None for somebody who signs in by e-mail."""
    from backend.gateway import mailer

    if not _NAME.fullmatch(user_id):
        raise AccountError("帳號只能用小寫英文、數字和 . _ -，最多 32 個字，第一個字是英文或數字。")
    fields = _checked(email, cases)
    if find(user_id):
        raise AccountError(f"「{user_id}」已經有了。要改資料用 change，要重設密碼用 password。")
    if email and find(email):
        raise AccountError(f"「{email}」已經是別人的帳號了。")
    password = None if email and mailer.smtp_configured() else _new_password()
    fields |= {
        "user_id": user_id,
        "display_name": display_name,
        "role": role.value,
        "daily_tokens": daily_tokens or config.settings.GUEST_DAILY_TOKEN_QUOTA,
        "password_hash": password and _hashed(password),
    }
    with _changing("add", user_id, role=role.value, cases=fields.get("cases", "")) as db:
        db.execute(f"INSERT INTO accounts ({', '.join(fields)}) VALUES ({', '.join('?' * len(fields))})", [*fields.values()])  # noqa: S608
    return password


def change(
    name: str,
    display_name: str | None = None,
    role: UserRole | None = None,
    email: str | None = None,
    cases: list[str] | None = None,
    daily_tokens: int | None = None,
) -> None:
    """What is None stays. Works on the sessions that are open too: rights are read at every request."""
    account = _existing(name)
    fields = _checked(email, cases) | {
        k: v
        for k, v in (("display_name", display_name), ("role", role and role.value), ("daily_tokens", daily_tokens))
        if v
    }
    if not fields:
        raise AccountError("沒有寫要改什麼。")
    said = {k: v for k, v in fields.items() if k in ("role", "cases", "daily_tokens")}
    with _changing("change", account.user_id, changed=sorted(fields), **said) as db:
        db.execute(
            f"UPDATE accounts SET {', '.join(f'{k} = ?' for k in fields)} WHERE user_id = ?",  # noqa: S608
            [*fields.values(), account.user_id],
        )


def new_password(name: str) -> str:
    """The old one stops working, and everybody signed in with it is signed out."""
    account, password = _existing(name), _new_password()
    with _changing("password", account.user_id) as db:
        db.execute(
            "UPDATE accounts SET password_hash = ?, version = version + 1 WHERE user_id = ?",
            (_hashed(password), account.user_id),
        )
    return password


def set_active(name: str, active: bool) -> None:
    account = _existing(name)
    with _changing("enable" if active else "disable", account.user_id) as db:
        db.execute("UPDATE accounts SET active = ?, version = version + 1 WHERE user_id = ?", (active, account.user_id))


def remove(name: str) -> None:
    """Name, address, password and cases are gone. The account name stays, and stays taken: the
    audit trail says what it did, and nobody may come after it under the same name."""
    account = _existing(name)
    with _changing("remove", account.user_id) as db:
        db.execute("PRAGMA secure_delete = ON")
        db.execute(
            "UPDATE accounts SET display_name = ?, email = NULL, password_hash = NULL, cases = '', active = 0, "
            "version = version + 1 WHERE user_id = ?",
            (REMOVED, account.user_id),
        )


def keep_hash(user_id: str, password_hash: str) -> None:
    """The same password, hashed as strongly as is usual today (at a sign-in; no row of its own)."""
    with contextlib.closing(sqlite3.connect(_path())) as db, db:
        db.execute("UPDATE accounts SET password_hash = ? WHERE user_id = ?", (password_hash, user_id))


def use_link(user_id: str, links: Any) -> bool:
    """Once for every number, whatever happens at the same moment or to the program in between."""
    with contextlib.closing(sqlite3.connect(_path())) as db, db:
        used = db.execute("UPDATE accounts SET links = links + 1 WHERE user_id = ? AND links = ?", (user_id, links))
        return used.rowcount == 1


# ---------------------------------------------------------------------------
# The console
# ---------------------------------------------------------------------------


def _role(name: str) -> UserRole:
    try:
        return UserRole(name)
    except ValueError:
        raise argparse.ArgumentTypeError("可以是 " + "、".join(r.value for r in _ROLES)) from None


def _cases(text: str) -> list[str]:
    return [c for c in re.split(r"[,，]", text) if c]


def _say_password(user_id: str, password: str) -> None:
    print(f"\n  帳號  {user_id}\n  密碼  {password}\n\n密碼只顯示這一次，請直接交給本人，存進密碼管理程式。")


def _list() -> None:
    from backend.gateway import mailer

    people, mail = everyone(), mailer.smtp_configured()
    if not people:
        print("還沒有帳號。第一個：python -m backend.gateway.accounts add 帳號 --name 姓名")
    for a in people:
        ways = [way for way, there in (("密碼", a.password_hash), ("登入連結", mail and a.email)) if there]
        way = "或".join(ways) or "沒有登入方式"
        parts = [a.user_id, a.display_name, _ROLES[UserRole(a.role)], way, a.cases]
        print(("　" if a.active else "停用 ") + "　".join(p for p in parts if p))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.gateway.accounts", description="這台主機的帳號。")
    todo = parser.add_subparsers(dest="todo", required=True, metavar="動作")
    todo.add_parser("list", help="列出所有帳號")
    for verb, says in (("add", "新增帳號"), ("change", "改資料、角色或案件")):
        p = todo.add_parser(verb, help=says)
        p.add_argument("user_id", metavar="帳號")
        p.add_argument("--name", dest="display_name", required=verb == "add", help="姓名")
        p.add_argument("--role", type=_role, help="；".join(f"{r.value} = {what}" for r, what in _ROLES.items()))
        p.add_argument("--email", help="有地址的人用寄到信箱的連結登入，不必有密碼（這台主機要能寄信）")
        p.add_argument("--cases", type=_cases, help="可以開的案件，用逗號隔開（申請人不需要）")
        p.add_argument("--daily-tokens", type=int, help="一天的用量上限")
    for verb, says in (
        ("password", "產生新密碼，舊的立刻失效"),
        ("disable", "停用：立刻登出，也不能再登入"),
        ("enable", "恢復使用"),
        ("remove", "停用，並刪掉姓名、信箱和密碼；帳號名稱保留，不能再給別人"),
    ):
        todo.add_parser(verb, help=says).add_argument("user_id", metavar="帳號")
    said = vars(parser.parse_args(argv))
    verb, user_id = said.pop("todo"), said.pop("user_id", "")
    try:
        if verb == "list":
            _list()
        elif verb == "add":
            role = said.pop("role") or UserRole.APPLICANT
            password = add(user_id, role=role, **said)
            print(f"「{user_id}」建好了。{_ROLES[role]}。")
            if password:
                if said["email"]:
                    print("這台主機不能寄登入連結，所以改用密碼。")
                _say_password(user_id, password)
            else:
                print(f"登入時輸入帳號或 {said['email']}，系統會寄登入連結過去。")
        elif verb == "change":
            change(user_id, **said)
            print("改好了。已經登入的人，下一個動作就照新的規定。")
        elif verb == "password":
            _say_password(user_id, new_password(user_id))
        elif verb == "remove":
            remove(user_id)
            print("刪掉了。更早的備份裡還有，會隨著備份一份一份過期。")
        else:
            set_active(user_id, verb == "enable")
            print("恢復了。" if verb == "enable" else "停用了，所有裝置都已登出。")
    except AccountError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
