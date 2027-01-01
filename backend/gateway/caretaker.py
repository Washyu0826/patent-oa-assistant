"""Looks after one installation, so that nobody has to look at it.

Every night it backs up, restores that backup somewhere else and reads it back. Every minute
it looks at what can go wrong, and writes an e-mail when a person is needed:

* ``service``   a part of it does not answer: the web page, the engine, the model, a database;
* ``answers``   the model runs but gave no answer to some questions;
* ``waiting``   more than one reader in twenty waited over a minute for the first sentence;
* ``disk``      the disk with the data, or the one with the backups, is nearly full;
* ``backup``    the last good backup is more than a day old, or cannot be restored;
* ``trail``     audit rows were changed, or are gone since the last backup;
* ``certificate`` the one of the encrypted entrance is about to end;
* ``holidays``  the calendar of holidays ends before the last days it is needed for.

One e-mail when a problem begins, one a day while it lasts, one when it is over. And one
every Monday to say that all is well: a caretaker that has died is as quiet as one with
nothing to report.

    python -m backend.gateway.caretaker           # stay and look every minute
    python -m backend.gateway.caretaker --once    # one look, for a scheduler; exit 1 if something is wrong
    python -m backend.gateway.caretaker --backup  # back up now and read it back; exit 1 if that failed
    python -m backend.gateway.caretaker --hello   # send a test e-mail

It needs ``ALERT_EMAIL`` and the ``SMTP_*`` settings. Without them it still backs up and
writes the same words to its log. Nothing from a notice, a user or a case is in an e-mail.
What to do about each of them: ops/README.md.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import shutil
import smtplib
import socket
import ssl
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any, NamedTuple

import httpx
from cryptography import x509

from backend import __version__
from backend.gateway import backup, mailer
from backend.shared import config
from backend.shared.config import settings

logger = logging.getLogger("patentmind.caretaker")

TAIPEI = timezone(timedelta(hours=8))  # whatever the container thinks
LOOK_EVERY = 60  # seconds
HOUR, DAY = timedelta(hours=1), timedelta(days=1)
# A restart is not a problem: with loading the model it took 2 min 18 s on the RTX 3060.
_LASTS = {"service": timedelta(minutes=4)}
_SLOW = 60  # seconds to the first sentence; an edge of the explain_seconds histogram
_FEW_READERS, _FEW_ANSWERS = 5, 3  # in an hour; below these it is chance, not a pattern
_BACKUP_AGE, _FIRST_BACKUP = 26 * HOUR, 3 * HOUR
_FREE_SHARE, _FREE_BYTES = 0.10, 5 * 1024**3
# Two months to reply, one more on request, and the days a notice is on its way.
_DAYS_AHEAD = 100
# Whoever renews by a program does it a month ahead; then nobody hears of it.
_CERTIFICATE_DAYS = 14


class Problem(NamedTuple):
    key: str
    what: str  # happened
    means: str  # for whom it matters, and how
    first: str  # what to do first


_NAMES = {
    "service": "網站和模型",
    "answers": "模型的回答",
    "waiting": "等待的時間",
    "disk": "硬碟空間",
    "backup": "備份",
    "trail": "稽核紀錄",
    "certificate": "加密用的憑證",
    "holidays": "放假日",
    "caretaker": "值班程式",
}

_OVER = {"trail": "稽核紀錄的檢查正常了", "certificate": "加密用的憑證換好了"}

_NO_WORDS = "申請人看得到期限和審查委員的原文，看不到白話說明。"
_NO_RECORD = "沒有紀錄就不處理，所以貼上通知函會看到錯誤。"
# The parts that can be down. The names after "engine" are those of dependency_up in /metrics.
_DOWN = {
    part: Problem("service", what, means, first)
    for part, what, means, first in (
        ("site", "網頁伺服器沒有回應。", "網址打不開。後面的服務都正常。", "重新啟動它：docker compose restart web。"),
        ("tls_site", "加密的入口沒有回應。", "其他電腦打不開網站，這台主機自己可以。",
         "看它說了什麼：docker compose logs --tail 20 web-tls。最常見的原因是憑證檔放錯，或它讀不到。"),
        ("gateway", "閘道沒有回應。", "網頁打得開，但貼上通知函會看到錯誤。",
         "看它有沒有在跑：docker compose ps。沒有就 docker compose up -d。"),
        ("engine", "AI 引擎沒有回應。", "貼上通知函會看到錯誤，連期限也算不出來。",
         "看它最後說了什麼：docker compose logs --tail 50 ai_engine。再重新啟動：docker compose restart ai_engine。"),
        ("audit_db", "稽核紀錄打不開。", _NO_RECORD, "看硬碟有沒有滿，再看 docker compose logs --tail 50 gateway。"),
        ("mapping_store", "遮蔽對照打不開。", _NO_RECORD, "看硬碟有沒有滿，再看 docker compose logs --tail 50 gateway。"),
        ("redis", "Redis 沒有回應。", "登入和用量的紀錄暫時不準。", "重新啟動它：docker compose restart redis。"),
        ("ollama", "Ollama 沒有回應，AI 模型不能用。", _NO_WORDS,
         "重新啟動 Ollama：docker compose restart ollama。第一次載入模型要一到兩分鐘。"),
        ("local_model", "Ollama 裡沒有要用的模型。", _NO_WORDS, "把模型抓回來：docker compose run --rm fetch-model。"),
        ("model", "AI 模型還不能用。", _NO_WORDS, "重新啟動 Ollama：docker compose restart ollama。"),
    )
}  # fmt: skip


# ---------------------------------------------------------------------------
# What it remembers between two looks, and over a restart
# ---------------------------------------------------------------------------


def _state_path() -> Path:
    return config.DATA_DIR / "caretaker.json"


def load() -> dict[str, Any]:
    try:
        return json.loads(_state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(state: dict[str, Any]) -> None:
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(".tmp")
    fresh.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(fresh, path)


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(TAIPEI)


# ---------------------------------------------------------------------------
# The looks. Each returns a problem or None, and may keep notes in the state.
# ---------------------------------------------------------------------------


def _get(url: str) -> str | None:
    """The body of a 200, else None."""
    token = settings.METRICS_TOKEN if url.endswith("/metrics") else ""
    try:
        reply = httpx.get(url, headers={"Authorization": f"Bearer {token}"} if token else None, timeout=10)
    except httpx.HTTPError:
        return None
    return reply.text if reply.status_code == 200 else None


def _certificate_ends() -> datetime | None:
    """The end of the certificate at the encrypted entrance; None if nothing answers there.
    Whether browsers trust it is not asked: from in here the entrance has another name."""
    host, _, port = settings.TLS_SITE.rpartition(":")
    context = ssl.create_default_context()
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    try:
        with socket.create_connection((host, int(port)), 10) as raw, context.wrap_socket(raw) as entrance:
            certificate = entrance.getpeercert(binary_form=True)
    except OSError:
        return None
    return x509.load_der_x509_certificate(certificate).not_valid_after_utc.astimezone(TAIPEI)


def _part_that_is_down(state: dict) -> str | None:
    gateway, engine, site = (
        url.rstrip("/") for url in (settings.GATEWAY_URL, settings.AI_ENGINE_URL, settings.SITE_URL)
    )
    if _get(f"{gateway}/readyz") is not None:
        if site and _get(f"{site}/api/livez") is None:
            return "site"
        if settings.TLS_SITE:
            ends = _certificate_ends()
            if ends is None:
                return "tls_site"
            state["certificate_ends"] = ends.isoformat()
        return None
    if _get(f"{gateway}/livez") is None:
        return "gateway"
    if _get(f"{engine}/livez") is None:
        return "engine"
    meters = (_get(f"{gateway}/metrics") or "") + (_get(f"{engine}/metrics") or "")
    down = re.findall(r'(?m)^dependency_up\{dependency="(\w+)"\} 0', meters)
    return next((part for part in _DOWN if part in down), "model")


def _service(_now: datetime, state: dict) -> Problem | None:
    part = _part_that_is_down(state)
    state["down"] = part
    return _DOWN[part] if part else None


def _reading(text: str, name: str, **labels: str) -> float:
    """The sum of a meter's lines that carry ``labels``."""
    total = 0.0
    for line in re.findall(rf"(?m)^{name}(?:\{{.*\}})? .+$", text):
        head, value = line.rsplit(" ", 1)
        if all(f'{k}="{v}"' in head for k, v in labels.items()):
            total += float(value)
    return total


def _grown(state: dict, name: str, now: float) -> float:
    """How much a meter has grown since the last look. It starts again with the service."""
    meters = state.setdefault("meters", {})
    before = meters.get(name, now)
    meters[name] = now
    return now - before if now >= before else now


def _answers(now: datetime, state: dict) -> Problem | None:
    """Reads the engine's meters, for ``_waiting`` too."""
    text = _get(f"{settings.AI_ENGINE_URL.rstrip('/')}/metrics")
    if not state["down"]:
        state["blind"] = text is None  # the engine runs and does not let us read
    if text is None:
        return None
    first = {"until": "first_sentence"}
    read = _grown(state, "read", _reading(text, "explain_seconds_count", **first))
    quick = _grown(state, "quick", _reading(text, "explain_seconds_bucket", **first, le=str(_SLOW)))
    silent = _grown(state, "silent", _reading(text, "llm_errors_total"))
    for span, keep in (("hour", HOUR), ("week", 7 * DAY)):
        notes = state.setdefault(span, [])
        if read or silent:
            notes.append([now.isoformat(), read, read - quick, silent])
        state[span] = [n for n in notes if now - _time(n[0]) < keep]
    if state["down"]:
        state["hour"] = []  # what follows from it is not a second problem
    silent = sum(n[3] for n in state["hour"])
    if silent < _FEW_ANSWERS:
        return None
    return Problem(
        "answers",
        f"過去一小時，模型有 {silent:.0f} 個問題沒有答出來。",
        "那幾份通知函會少幾句白話，畫面上有說是哪幾句。",
        "看顯示記憶體夠不夠（nvidia-smi）。別的程式同時用顯示卡時最常這樣。",
    )


def _waiting(_now: datetime, state: dict) -> Problem | None:
    read, slow = (sum(n[i] for n in state.get("hour", [])) for i in (1, 2))
    if read < _FEW_READERS or slow <= read / 20:
        return None
    return Problem(
        "waiting",
        f"過去一小時有 {read:.0f} 份通知函，其中 {slow:.0f} 份等第一句白話超過一分鐘。",
        "同時用的人比一張顯示卡來得及的多。期限和原文不受影響，一打開就有。",
        "偶爾一次不用處理。連續一週都這樣，再看 docs/PRODUCTION_PLAN.md 第 5 節要先加什麼。",
    )


def _disk(_now: datetime, state: dict) -> Problem | None:
    state["free"] = {}
    full = None
    for folder in (config.DATA_DIR, config.BACKUP_DIR):
        there = next(p for p in (folder, *folder.parents) if p.exists())
        disk = shutil.disk_usage(there)
        state["free"][str(folder)] = disk.free
        if disk.free < min(_FREE_BYTES, _FREE_SHARE * disk.total) and not full:
            full = Problem(
                "disk",
                f"{folder} 所在的硬碟只剩 {disk.free / 1024**3:.1f} GB。",
                "滿了以後稽核紀錄寫不進去，網站就會停。備份也會失敗。",
                "清出空間。備份太多時，把 .env 的 BACKUP_RETENTION_KEEP 調小。",
            )
    return full


def _backup(now: datetime, state: dict) -> Problem | None:
    """Asks the disk, not its own memory: the folder may be gone."""
    if state.get("restore_error"):
        return Problem(
            "backup",
            f"最近一次備份還原不回來。原因：{state['restore_error']}",
            "主機現在壞掉的話，這份備份救不回資料。更早的備份還在。",
            "看 ops/DR_RUNBOOK.md。最常見的原因是遮蔽對照的金鑰（MAPPING_ENCRYPTION_KEY）換過。",
        )
    newest = backup.newest()
    since = newest[1].astimezone(TAIPEI) if newest else _time(state["began"])
    if now - since < (_BACKUP_AGE if newest else _FIRST_BACKUP):
        return None
    why = state.get("backup_error")
    return Problem(
        "backup",
        (f"最近一次備份是 {since:%Y-%m-%d %H:%M}。" if newest else "還沒有任何備份。")
        + (f"之後失敗的原因：{why}" if why else ""),
        f"主機現在壞掉，會失去 {(now - since) / HOUR:.0f} 小時的紀錄。" if newest else "主機現在壞掉，紀錄就都沒了。",
        "看備份的硬碟在不在、滿了沒有、寫不寫得進去。修好後執行 python -m backend.gateway.caretaker --backup。",
    )


def _trail(_now: datetime, state: dict) -> Problem | None:
    if changed := state.get("trail_changed"):
        return Problem(
            "trail",
            f"稽核紀錄有 {changed} 列對不起來。",
            "那幾列寫進去以後被改過，或是稽核的金鑰換過而沒有留下舊的。",
            "用稽核的帳號登入，看是哪幾列。更早的備份裡有它們原來的樣子，先不要刪。",
        )
    # Until somebody has put that set away: it is the only proof of what is gone.
    if (cut := state.get("trail_cut")) and cut in backup.list_backups():
        return Problem(
            "trail",
            f"稽核紀錄少了：備份 {cut} 的最後一列，現在的紀錄裡沒有。",
            "有人刪掉了後面的紀錄，或是主機還原到更早的備份。",
            f"把備份的資料夾 {cut} 搬到別的地方保存，少掉的在裡面。搬走以後就不再通知。",
        )
    return None


def _certificate(now: datetime, state: dict) -> Problem | None:
    if not settings.TLS_SITE:
        state.pop("certificate_ends", None)
    ends = state.get("certificate_ends") and _time(state["certificate_ends"])
    if not ends or ends - now > _CERTIFICATE_DAYS * DAY:
        return None
    return Problem(
        "certificate",
        f"加密用的憑證 {ends:%Y-%m-%d} 到期。" if ends > now else f"加密用的憑證在 {ends:%Y-%m-%d} 過期了。",
        "到期以後，瀏覽器會說這個網站不安全，多數人就不會再往下點。",
        "把新的 fullchain.pem 和 privkey.pem 放進 CERT_DIR，再執行 docker compose exec web-tls nginx -s reload。",
    )


def calendar_ends(folder: Path | None = None) -> date | None:
    """The last day the Taiwanese holidays are known for."""
    files = (folder or config.DATA_DIR / "calendars").glob("TW_*.json")
    years = [int(m[1]) for f in files if (m := re.match(r"TW_(\d{4})\.", f.name))]
    return date(max(years), 12, 31) if years else None


def _holidays(now: datetime, state: dict) -> Problem | None:
    ends = calendar_ends()
    state["calendar_ends"] = ends.isoformat() if ends else None
    if ends and (ends - now.date()).days >= _DAYS_AHEAD:
        return None
    return Problem(
        "holidays",
        f"台灣的放假日只到 {ends.year} 年底。" if ends else "找不到台灣的放假日。",
        "在那之後的最後一天只會避開週末。遇到國定假日，畫面上的日期會比真正的早。",
        "人事行政總處公布新的一年後，更新到有新假日表的版本，或執行 python scripts/fetch_holidays.py。",
    )


LOOKS: tuple[Callable[[datetime, dict], Problem | None], ...] = (
    _service,
    _answers,
    _waiting,
    _disk,
    _backup,
    _trail,
    _certificate,
    _holidays,
)


def look(now: datetime, state: dict) -> list[Problem]:
    state.setdefault("began", now.isoformat())
    found = []
    for one in LOOKS:
        try:
            problem = one(now, state)
        except Exception as e:  # noqa: BLE001 - a look that breaks must not hide the others
            logger.exception("%s failed", one.__name__)
            problem = Problem(
                "caretaker",
                f"值班程式自己出錯：{one.__name__.strip('_')}，{e!r}。",
                "這一項現在沒有人在看。",
                "把這段話交給維護程式的人。",
            )
        if problem:
            found.append(problem)
    return found


# ---------------------------------------------------------------------------
# What it does by itself
# ---------------------------------------------------------------------------


def back_up(now: datetime, state: dict) -> bool:
    """A set that was not read back is not a backup."""
    state["backup_error"] = state["restore_error"] = None
    try:
        # Before there is a new set: that one would agree with whatever is left.
        if (last := backup.newest()) and backup.trail_was_cut(last[0]):
            state["trail_cut"] = last[0]
        made = backup.snapshot(prune_keep=settings.BACKUP_RETENTION_KEEP)
        if not made["ok"]:
            state["backup_error"] = made["error"]
            return False
    except Exception as e:  # noqa: BLE001 - told by e-mail
        logger.exception("backup failed")
        state["backup_error"] = repr(e)
        return False
    try:
        proof = backup.prove(made["backup_id"])
    except Exception as e:  # noqa: BLE001 - told by e-mail
        logger.exception("restore failed")
        state["restore_error"] = repr(e)
        return False
    # A trail that does not hold together was that way before it was copied.
    state["trail_changed"] = len(proof["chain"].get("broken", ()))
    if proof["anomalies"] or proof["mapping"]["unreadable"] or not (proof["chain_intact"] or state["trail_changed"]):
        state["restore_error"] = (
            f"{proof['files_total']} 個檔案中有 {proof['files_verified']} 個完好，"
            f"稽核紀錄{'讀得到' if proof['rows'] or proof['chain_intact'] else '讀不到'}，"
            f"遮蔽對照有 {proof['mapping']['unreadable']} 列解不開"
        )
        return False
    state["proved"] = {"at": now.isoformat(), "rows": proof["rows"], "names": proof["mapping"]["rows"]}
    return True


def chores(now: datetime, state: dict) -> None:
    """At ``BACKUP_HOUR``, or later if the computer was off then. A failed one is tried
    again every hour."""
    if now.hour < settings.BACKUP_HOUR or state.get("backed_up_on") == now.date().isoformat():
        return
    if (tried := state.get("backup_tried")) and now - _time(tried) < HOUR:
        return
    state["backup_tried"] = now.isoformat()
    if back_up(now, state):
        state["backed_up_on"] = now.date().isoformat()


# ---------------------------------------------------------------------------
# Telling somebody
# ---------------------------------------------------------------------------


def can_send() -> bool:
    return bool(settings.ALERT_EMAIL.strip() and mailer.smtp_configured())


def send(subject: str, body: str) -> bool:
    """False only if it should be tried again. Without an address the log is all there is."""
    logger.warning("%s\n%s", subject, body)
    if not can_send():
        return True
    to = [a.strip() for a in settings.ALERT_EMAIL.split(",") if a.strip()]
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = f"[PatentMind] {subject}", settings.SMTP_FROM, ", ".join(to)
    msg.set_content(f"{body}\n\n主機：{socket.gethostname()}\n")
    try:
        mailer.send_email(msg)
    except (OSError, smtplib.SMTPException) as e:
        logger.error("the e-mail was not sent: %r", e)
        return False
    return True


def tell(problems: list[Problem], now: datetime, state: dict) -> None:
    known = state.setdefault("problems", {})
    for p in problems:
        seen = known.setdefault(p.key, {"since": now.isoformat(), "told": None})
        since, told = _time(seen["since"]), seen["told"] and _time(seen["told"])
        if now - since < _LASTS.get(p.key, timedelta(0)):
            continue
        said = re.sub(r"\d+", "", p.what)  # its numbers change with every look
        if told and now - told < (DAY if seen["said"] == said else HOUR):
            continue
        body = f"{p.what}\n\n影響：{p.means}\n\n先做：{p.first}\n\n從 {since:%m 月 %d 日 %H:%M} 開始。"
        if told:
            body += "還沒有解決。"
        # Not delivered: the next look tries again.
        if send(p.what.split("。")[0], body):
            seen.update(told=now.isoformat(), said=said)
    for key in [k for k in known if k not in {p.key for p in problems}]:
        seen = known.pop(key)
        if seen["told"]:
            over, since = _OVER.get(key, f"{_NAMES[key]}恢復了"), _time(seen["since"])
            send(over, f"{over}。從 {since:%m 月 %d 日 %H:%M} 到 {now:%m 月 %d 日 %H:%M}。")


def summary(state: dict) -> str:
    read, slow = (sum(n[i] for n in state.get("week", [])) for i in (1, 2))
    proved = state.get("proved")
    ends, certificate = state.get("calendar_ends"), state.get("certificate_ends")
    lines = [
        f"程式版本：{__version__}",
        f"過去七天：{read:.0f} 份通知函，{slow:.0f} 份等第一句白話超過一分鐘",
        f"最近一次備份：{_time(proved['at']):%Y-%m-%d %H:%M}，已經還原讀回（稽核紀錄 {proved['rows']:,} 列）"
        if proved
        else "最近一次備份：還沒有",
        *(f"硬碟空間：{folder} 還有 {free / 1024**3:.0f} GB" for folder, free in state.get("free", {}).items()),
        f"台灣的放假日：到 {ends}" if ends else "台灣的放假日：找不到",
        *([f"加密用的憑證：到 {_time(certificate):%Y-%m-%d}"] if certificate else []),
    ]
    if state.get("blind"):
        lines.append(
            "注意：讀不到 AI 引擎的數字，所以等待時間和沒答出來的問題沒有人在看。在 .env 設 METRICS_TOKEN。"
        )
    if _same_disk():
        lines.append("注意：備份和資料在同一顆硬碟，硬碟壞了會一起不見。把備份的資料夾指到另一顆。")
    if state.get("problems"):
        lines.append("還沒解決：" + "、".join(_NAMES[k] for k in state["problems"]))
    return "\n".join(lines)


def _same_disk() -> bool:
    try:
        return config.DATA_DIR.stat().st_dev == config.BACKUP_DIR.stat().st_dev
    except OSError:
        return False


def say_all_is_well(now: datetime, state: dict) -> None:
    week = "{}-{}".format(*now.isocalendar())
    if now.weekday() or now.hour < 8 or state.get("told_week") == week or state.get("problems"):
        return
    if send("一切正常", summary(state) + "\n\n每週一都會寄一次。哪一週沒收到，就是值班程式停了。"):
        state["told_week"] = week


# ---------------------------------------------------------------------------


def once(now: datetime | None = None) -> list[Problem]:
    now, state = now or datetime.now(TAIPEI), load()
    chores(now, state)
    problems = look(now, state)
    tell(problems, now, state)
    say_all_is_well(now, state)
    save(state)
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="caretaker", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    what = ap.add_mutually_exclusive_group()
    what.add_argument("--once", action="store_true", help="one look; exit 1 if something is wrong")
    what.add_argument("--backup", action="store_true", help="back up now and read it back")
    what.add_argument("--hello", action="store_true", help="send a test e-mail")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if args.once:
        return 1 if once() else 0
    if args.backup:
        now, state = datetime.now(TAIPEI), load()
        good = back_up(now, state)
        logger.info("%s", summary(state) if good else state["backup_error"] or state["restore_error"])
        if trail := _trail(now, state):
            logger.error("%s", trail.what)
        save(state)
        return 0 if good and not trail else 1
    if args.hello:
        if not can_send():
            logger.error("set ALERT_EMAIL, SMTP_HOST and SMTP_FROM first")
            return 1
        state = load()
        look(datetime.now(TAIPEI), state)
        text = "收到這一則，代表出事時你會收到通知。\n\n" + summary(state)
        return 0 if send("值班程式的測試", text) else 1
    if not can_send():
        logger.warning("ALERT_EMAIL or SMTP_* is not set: problems are only written to this log")
    while True:
        try:
            once()
        except Exception:  # noqa: BLE001 - it has to be there tomorrow as well
            logger.exception("this look failed")
        time.sleep(LOOK_EVERY)


if __name__ == "__main__":
    raise SystemExit(main())
