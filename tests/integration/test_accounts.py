"""The people of a real installation: accounts of the host, and no demo account in sight."""

from __future__ import annotations

import sqlite3

import pytest

from backend.gateway import accounts, audit, auth, mailer, revocation
from backend.shared import config
from backend.shared.config import settings
from backend.shared.models import UserRole


@pytest.fixture(autouse=True)
def a_real_installation(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ACCOUNTS_DB_PATH", tmp_path / "accounts.db")
    monkeypatch.setattr(settings, "DEMO_ACCOUNTS_ENABLED", False)
    monkeypatch.setattr(settings, "MAGIC_LINK_RETURN_TOKEN", False)


def _sign_in(client, name, password, **headers):
    return client.post("/v1/auth/login", json={"user_id": name, "password": password}, headers=headers)


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _who_am_i(client, token):
    return client.get("/v1/quota", headers=_bearer(token)).status_code


def _rows(endpoint):
    return [r for r in audit.writer.list_for_tenant(None, limit=1000) if r["endpoint"] == endpoint]


def test_signing_in_with_the_password_that_was_shown_once(gateway_client):
    password = accounts.add("lin", "林大川")
    answer = _sign_in(gateway_client, "lin", password).json()
    assert (answer["role"], answer["tenant_id"], answer["display_name"]) == ("applicant", "tenant_org", "林大川")
    assert _who_am_i(gateway_client, answer["token"]) == 200
    with sqlite3.connect(config.ACCOUNTS_DB_PATH) as db:
        kept = db.execute("SELECT password_hash FROM accounts").fetchone()[0]
    assert kept.startswith("$argon2id$") and password not in kept


def test_every_password_is_new_and_long():
    made = {accounts._new_password() for _ in range(200)}
    assert len(made) == 200 and len(accounts._LETTERS) == 32
    assert all(len(p.replace("-", "")) == 16 for p in made)  # 80 bits


def test_a_wrong_password_and_an_unknown_name_look_the_same(gateway_client):
    accounts.add("lin", "林大川")
    wrong, unknown = _sign_in(gateway_client, "lin", "x"), _sign_in(gateway_client, "nobody", "x")
    assert wrong.status_code == unknown.status_code == 401 and wrong.json() == unknown.json()


def test_the_published_demo_accounts_do_not_exist(gateway_client, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_LOGIN_SECRET", "s3cret")
    accounts.add("lin", "林大川")
    for name in ("alice", "carol", "audit_dave"):
        assert _sign_in(gateway_client, name, f"demo-{name}").status_code == 401
        assert _sign_in(gateway_client, name, None, **{"X-Demo-Secret": "s3cret"}).status_code == 401
    # The demo secret never opens an account of the host, not even in a demo.
    monkeypatch.setattr(settings, "DEMO_ACCOUNTS_ENABLED", True)
    assert _sign_in(gateway_client, "lin", None, **{"X-Demo-Secret": "s3cret"}).status_code == 401
    assert _sign_in(gateway_client, "alice", None, **{"X-Demo-Secret": "s3cret"}).status_code == 200


def test_nobody_becomes_the_demo_auditor_through_an_identity_provider():
    user = auth._resolve_idp_user(auth.IdpIdentity(subject="audit_dave", issuer="idp", role_hint="auditor"))
    assert user.role == UserRole.PARALEGAL
    assert auth.case_scope(user) == (False, set())
    alice = auth._resolve_idp_user(auth.IdpIdentity(subject="alice", issuer="idp"))
    assert auth.case_scope(alice) == (False, set())


def test_disabling_ends_the_session_at_once(gateway_client):
    password = accounts.add("lin", "林大川")
    token = _sign_in(gateway_client, "lin", password).json()["token"]
    accounts.set_active("lin", False)
    assert _who_am_i(gateway_client, token) == 401
    assert _sign_in(gateway_client, "lin", password).status_code == 401
    with pytest.raises(auth.IdpError, match="disabled"):
        auth._resolve_idp_user(auth.IdpIdentity(subject="lin", issuer="idp"))
    accounts.set_active("lin", True)
    assert _who_am_i(gateway_client, token) == 401  # the old session stays closed
    assert _sign_in(gateway_client, "lin", password).status_code == 200


def test_a_new_password_ends_the_sessions_of_the_old_one(gateway_client):
    old = accounts.add("lin", "林大川")
    token = _sign_in(gateway_client, "lin", old).json()["token"]
    new = accounts.new_password("lin")
    assert _who_am_i(gateway_client, token) == 401
    assert _sign_in(gateway_client, "lin", old).status_code == 401
    assert _sign_in(gateway_client, "lin", new).status_code == 200


def test_a_changed_right_counts_from_the_next_request(gateway_client):
    token = _sign_in(gateway_client, "mei", accounts.add("mei", "王小美")).json()["token"]
    recent = lambda: gateway_client.get("/v1/audit/recent", headers=_bearer(token)).status_code  # noqa: E731
    assert recent() == 403
    accounts.change("mei", role=UserRole.AUDITOR)
    assert recent() == 200
    accounts.change("mei", role=UserRole.APPLICANT)
    assert recent() == 403


def test_cases_come_from_the_account(gateway_client):
    accounts.add("chen", "陳律師", role=UserRole.ATTORNEY, cases=["CASE-1"])
    assert auth.case_scope(accounts.find("chen").user) == (False, {"CASE-1"})
    accounts.change("chen", cases=["CASE-2", "CASE-3"])
    assert auth.case_scope(accounts.find("chen").user) == (False, {"CASE-2", "CASE-3"})
    # An applicant has the one case of every applicant, whatever the table says.
    accounts.change("chen", role=UserRole.APPLICANT)
    assert auth.case_scope(accounts.find("chen").user) == (False, {auth.APPLICANT_CASE_ID})


def test_a_mailed_link_works_once_also_after_a_restart(gateway_client, monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "smtp_configured", lambda: True)
    monkeypatch.setattr(mailer, "dispatch_magic_link", lambda to, token: sent.append((to, token)) or object())
    assert accounts.add("mei", "王小美", email="Mei@Example.org") is None  # no password at all
    for name in ("mei", "mei@example.org"):
        assert gateway_client.post("/v1/auth/magic/request", json={"user_id": name}).json()["magic_token"] is None
    assert [to for to, _ in sent] == ["Mei@Example.org"] * 2
    first, second = (token for _, token in sent)
    use = lambda token: gateway_client.post("/v1/auth/magic/consume", json={"token": token}).status_code  # noqa: E731
    assert use(first) == 200
    auth._CONSUMED_MAGIC_JTIS.clear()  # what a restart forgets
    revocation.clear()
    assert use(first) == 401
    assert use(second) == 401  # an older link still in the mailbox is dead too
    assert _sign_in(gateway_client, "mei", "").status_code == 401


def test_links_of_a_disabled_account_are_dead(gateway_client, monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "dispatch_magic_link", lambda _to, token: sent.append(token) or object())
    accounts.add("mei", "王小美", email="mei@example.org")
    gateway_client.post("/v1/auth/magic/request", json={"user_id": "mei"})
    accounts.set_active("mei", False)
    assert gateway_client.post("/v1/auth/magic/consume", json={"token": sent[0]}).status_code == 401
    accounts.set_active("mei", True)
    assert gateway_client.post("/v1/auth/magic/consume", json={"token": sent[0]}).status_code == 401


# --- whose turn it is ------------------------------------------------------------


def test_ten_visits_from_one_place_are_one_turn_in_the_queue():
    """A guest is somebody new with every visit; the address they come from stays."""
    here = {auth.whose_turn(auth.register_guest("10.0.0.7")) for _ in range(10)}
    there = auth.whose_turn(auth.register_guest("10.0.0.8"))
    accounts.add("lin", "林大川")
    accounts.add("mei", "王小美")
    people = {auth.whose_turn(accounts.find(name).user) for name in ("lin", "mei")}
    assert len(here) == 1 and len(here | {there} | people) == 4


def test_forgetting_a_guest_forgets_the_address(monkeypatch):
    monkeypatch.setattr(auth, "_MAX_GUESTS", 3)
    for n in range(9):
        auth.register_guest(f"10.0.0.{n}")
    assert set(auth._GUESTS_AT) == set(auth._GUESTS) and len(auth._GUESTS) == 3


def test_the_limit_of_attempts_counts_visitors_and_not_our_own_web_server(gateway_client, monkeypatch):
    from backend.gateway import rate_limit

    def attempts(address):
        rate_limit._login_ip_rpm.clear()
        gateway_client.post("/v1/auth/login", json={"user_id": "x", "password": "x"}, headers={"X-Real-IP": "10.1.1.1"})
        return _sign_in(gateway_client, "x", "x", **{"X-Real-IP": address}).status_code

    monkeypatch.setattr(settings, "LOGIN_RPM", 1)
    assert attempts("10.1.1.1") == 429
    assert attempts("10.2.2.2") == 429  # nobody vouches for the header: it does not count
    monkeypatch.setattr(settings, "BEHIND_OWN_PROXY", True)
    assert attempts("10.1.1.1") == 429
    assert attempts("10.2.2.2") == 401


# --- what the audit trail says -------------------------------------------------


def test_every_attempt_to_sign_in_leaves_one_row(gateway_client):
    password = accounts.add("lin", "林大川")
    before = len(_rows("/v1/auth/login"))
    _sign_in(gateway_client, "lin", password)
    _sign_in(gateway_client, "lin", "wrong")
    _sign_in(gateway_client, "a-password-typed-into-the-name-field", None)
    rows = _rows("/v1/auth/login")[: len(_rows("/v1/auth/login")) - before]
    assert [(r["user_id"], r["policy_decisions"]["outcome"]) for r in reversed(rows)] == [
        ("lin", "signed_in"),
        ("lin", "rejected"),
        ("_unknown_", "rejected"),
    ]


def test_a_refusal_leaves_one_row_with_the_name(gateway_client):
    token = _sign_in(gateway_client, "lin", accounts.add("lin", "林大川")).json()["token"]
    assert gateway_client.get("/v1/audit/recent", headers=_bearer(token)).status_code == 403
    assert gateway_client.get("/v1/cases", headers={**_bearer(token), "X-Case-Id": "CASE-2025-001"}).status_code == 403
    [role] = [r for r in _rows("/v1/audit/recent") if r["user_id"] == "lin"][:1]
    [case] = [r for r in _rows("/v1/cases") if r["user_id"] == "lin"]
    assert role["policy_decisions"] == {"outcome": "refused", "status": 403} == case["policy_decisions"]
    assert case["case_id"] == "CASE-2025-001"


def test_who_read_the_trail_is_in_the_trail(gateway_client):
    token = _sign_in(gateway_client, "mei", accounts.add("mei", "王小美", role=UserRole.AUDITOR)).json()["token"]
    gateway_client.get("/v1/audit/recent", params={"limit": 3}, headers=_bearer(token))
    assert _rows("/v1/audit/recent")[0]["policy_decisions"] == {"outcome": "read", "rows": 3}
    found = gateway_client.get("/v1/audit/verify", params={"scope": "global"}, headers=_bearer(token)).json()
    assert not found["by_tenant"]["tenant_org"].get("unknown_tenant")


def test_the_auditor_of_the_host_sees_its_guests_and_failed_sign_ins(gateway_client):
    _sign_in(gateway_client, "somebody", "x")
    token = _sign_in(gateway_client, "mei", accounts.add("mei", "王小美", role=UserRole.AUDITOR)).json()["token"]
    seen = {r["user_id"] for r in gateway_client.get("/v1/audit/recent", headers=_bearer(token)).json()}
    assert {"_unknown_", "_console_", "mei"} <= seen


def test_every_change_at_the_console_is_a_row_and_no_row_means_no_change(monkeypatch):
    accounts.add("lin", "林大川")
    accounts.change("lin", role=UserRole.AUDITOR)
    accounts.new_password("lin")
    accounts.set_active("lin", False)
    rows = [r for r in audit.writer.list_for_tenant(accounts.ORGANISATION, limit=4) if r["user_id"] == "_console_"]
    assert [r["endpoint"].split()[-1] for r in reversed(rows)] == ["add", "change", "password", "disable"]
    assert rows[2]["policy_decisions"] == {"account": "lin", "changed": ["role"], "role": "auditor"}

    def _full(**_row):
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(audit.writer, "write", _full)
    with pytest.raises(sqlite3.OperationalError):
        accounts.set_active("lin", True)
    assert not accounts.find("lin").active


# --- at the console -------------------------------------------------------------


def test_the_console(capsys):
    assert accounts.main(["add", "lin", "--name", "林大川"]) == 0
    password = capsys.readouterr().out.split("密碼  ")[1].split("\n")[0]
    assert auth.password_sign_in("lin", password).user_id == "lin"
    assert accounts.main(["add", "mei", "--name", "王小美", "--role", "auditor"]) == 0
    assert accounts.main(["change", "lin", "--cases", "CASE-1,CASE-2"]) == 0
    assert accounts.main(["disable", "lin"]) == 0
    capsys.readouterr()
    accounts.main(["list"])
    listed = capsys.readouterr().out
    assert "停用 lin　林大川" in listed and "CASE-1 CASE-2" in listed and "　mei　王小美" in listed
    assert password not in listed


def test_an_address_needs_no_password_where_mail_can_be_sent(monkeypatch, capsys):
    add = ["--name", "王小美", "--email"]
    assert accounts.main(["add", "mei", *add, "mei@example.org"]) == 0  # this host cannot
    said = capsys.readouterr().out
    assert "改用密碼" in said and auth.password_sign_in("mei", said.split("密碼  ")[1].split("\n")[0])
    monkeypatch.setattr(config.settings, "SMTP_HOST", "mail.example.org")
    monkeypatch.setattr(config.settings, "SMTP_FROM", "patentmind@example.org")
    assert accounts.main(["add", "mei2", *add, "mei2@example.org"]) == 0
    assert "密碼" not in capsys.readouterr().out and accounts.find("mei2").password_hash is None


def test_removing_somebody_leaves_the_account_name_and_nothing_else(gateway_client):
    password = accounts.add("lin", "林大川", email="lin@example.org", cases=["CASE-1"])
    token = _sign_in(gateway_client, "lin", password).json()["token"]
    assert accounts.main(["remove", "lin"]) == 0
    assert _who_am_i(gateway_client, token) == 401
    assert _sign_in(gateway_client, "lin", password).status_code == 401
    left = config.ACCOUNTS_DB_PATH.read_bytes()
    assert not [trace for trace in ("林大川", "lin@example.org", "CASE-1", "argon2") if trace.encode() in left]
    # What the trail says of "lin" stays true: nobody else can become "lin".
    for typed in (["add", "lin", "--name", "林小川"], ["enable", "lin"], ["password", "lin"], ["change", "lin", "--name", "林小川"]):
        assert accounts.main(typed) == 1
    assert audit.writer.list_for_tenant(accounts.ORGANISATION, limit=9)


@pytest.mark.parametrize(
    "typed",
    [
        ["add", "Lin", "--name", "林"],  # one spelling for one person
        ["add", "guest-1", "--name", "林"],
        ["add", "_console_", "--name", "林"],
        ["add", "lin", "--name", "林", "--email", "not an address"],
        ["add", "mei", "--name", "again"],
        ["add", "other", "--name", "林", "--email", "MEI@example.org"],
        ["change", "nobody", "--name", "林"],
        ["change", "mei"],
        ["password", "nobody"],
    ],
)
def test_a_mistake_at_the_console_changes_nothing(typed, capsys):
    accounts.add("mei", "王小美", email="mei@example.org")
    before = accounts.everyone()
    assert accounts.main(typed) == 1
    assert capsys.readouterr().err and accounts.everyone() == before


def test_a_stolen_backup_holds_no_key_no_password_and_no_name(tmp_path, monkeypatch):
    from backend.gateway import backup, masking

    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "backups")
    password = accounts.add("lin", "林大川")
    masking.redact("聯絡電話：0912-345-678", "tenant_a")
    backup.snapshot()
    stolen = b"".join(f.read_bytes() for f in (tmp_path / "backups").rglob("*") if f.is_file())
    assert b"accounts" in stolen and b"tenant_a" in stolen
    keys = [config.settings.JWT_SECRET, config.settings.AUDIT_HMAC_KEY, config.settings.MAPPING_ENCRYPTION_KEY]
    assert not [what for what in (password, "0912-345-678", *filter(None, keys)) if what.encode() in stolen]


def test_accounts_are_in_the_backup(tmp_path, monkeypatch):
    from backend.gateway import backup

    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "backups")
    password = accounts.add("lin", "林大川")
    made = backup.snapshot()
    config.ACCOUNTS_DB_PATH.unlink()
    assert auth.password_sign_in("lin", password) is None
    backup.restore(made["backup_id"], tmp_path / "restored")
    monkeypatch.setattr(config, "ACCOUNTS_DB_PATH", tmp_path / "restored" / "accounts.db")
    assert auth.password_sign_in("lin", password).user_id == "lin"
