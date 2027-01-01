"""The process that backs up and writes an e-mail when a person is needed."""

from __future__ import annotations

import contextlib
import socket
import sqlite3
import ssl
import threading
from collections import namedtuple
from datetime import datetime, timedelta

import pytest

from backend.gateway import caretaker, mailer
from backend.shared import config
from backend.shared.config import settings

GATEWAY, ENGINE, SITE = "http://gateway", "http://engine", "http://site"
SUNDAY = datetime(2027, 1, 3, 12, 0, tzinfo=caretaker.TAIPEI)
MINUTE, HOUR, DAY = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)


def _meters(read: int = 0, quick: int | None = None, silent: int = 0) -> str:
    quick = read if quick is None else quick
    return (
        "# TYPE explain_seconds histogram\n"
        'explain_seconds_bucket{until="first_sentence",le="45"} 0\n'
        f'explain_seconds_bucket{{until="first_sentence",le="60"}} {quick}\n'
        'explain_seconds_bucket{until="end",le="60"} 77\n'
        f'explain_seconds_count{{until="first_sentence"}} {read}\n'
        'explain_seconds_count{until="end"} 77\n'
        f'llm_errors_total{{model="gemma4:12b-it-qat"}} {silent}\n'
    )


class House:
    """An installation in which everything is fine until a test breaks something."""

    def __init__(self):
        self.up = {f"{GATEWAY}/livez", f"{GATEWAY}/readyz", f"{ENGINE}/livez", f"{ENGINE}/readyz", f"{SITE}/api/livez"}
        self.meters: str | None = _meters()
        self.down = ""  # dependency_up lines
        self.mails: list[tuple[str, str]] = []
        self.mail_works = True
        self.sets: list[datetime] = []  # the backups on the disk
        self.tries = 0
        self.disk_error: str | None = None
        self.readable = True
        self.broken: list[tuple[str, str]] = []  # audit rows that do not fit
        self.cut = False  # the newest audit rows are gone
        self.certificate: datetime | None = SUNDAY + 90 * DAY
        self.now = SUNDAY

    def get(self, url: str) -> str | None:
        if url.endswith("/metrics"):
            return self.meters and self.meters + self.down
        return "ok" if url in self.up else None

    def lose(self, *what: str) -> None:
        self.up -= {f"http://{w}" for w in what}

    def model_stops(self) -> None:
        self.lose("gateway/readyz", "engine/readyz")
        self.down = 'dependency_up{dependency="ollama"} 0\ndependency_up{dependency="warmup"} 1\n'

    def model_is_back(self) -> None:
        self.up |= {f"{GATEWAY}/readyz", f"{ENGINE}/readyz"}
        self.down = ""

    def send(self, msg) -> None:
        if not self.mail_works:
            raise OSError("no route to the mail server")
        self.mails.append((msg["Subject"].removeprefix("[PatentMind] "), msg.get_content()))

    def snapshot(self, prune_keep=None) -> dict:
        assert prune_keep == settings.BACKUP_RETENTION_KEEP
        self.tries += 1
        if self.disk_error:
            raise OSError(self.disk_error)
        self.sets.append(self.now)
        return {"ok": True, "backup_id": str(len(self.sets))}

    def prove(self, backup_id: str) -> dict:
        assert backup_id == str(len(self.sets))
        return {
            "files_verified": 5, "files_total": 5, "anomalies": [], "rows": 1234,
            "chain_intact": not self.broken, "chain": {"broken": self.broken},
            "mapping": {"rows": 3, "unreadable": 0 if self.readable else 3},
        }  # fmt: skip

    def looks(self, times: int = 1, every: timedelta = MINUTE) -> list[str]:
        """What is wrong at the last of ``times`` looks."""
        problems = []
        for _ in range(times):
            problems = caretaker.once(self.now)
            self.now += every
        return [p.key for p in problems]

    def subjects(self) -> list[str]:
        return [subject for subject, _ in self.mails]


@pytest.fixture()
def house(monkeypatch, tmp_path):
    house = House()
    (tmp_path / "calendars").mkdir()
    (tmp_path / "calendars" / "TW_2027.2.json").write_text("{}")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "backups")
    for name, value in {
        "GATEWAY_URL": GATEWAY, "AI_ENGINE_URL": ENGINE, "SITE_URL": SITE, "ALERT_EMAIL": "it@example.org",
        "SMTP_HOST": "mail.example.org", "SMTP_FROM": "patentmind@example.org", "BACKUP_HOUR": 2,
    }.items():  # fmt: skip
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setattr(caretaker, "_get", house.get)
    monkeypatch.setattr(mailer, "send_email", house.send)
    monkeypatch.setattr(caretaker.backup, "snapshot", house.snapshot)
    monkeypatch.setattr(caretaker.backup, "prove", house.prove)
    monkeypatch.setattr(caretaker.backup, "newest", lambda: (str(len(house.sets)), house.sets[-1]) if house.sets else None)
    monkeypatch.setattr(caretaker.backup, "list_backups", lambda: [str(n + 1) for n in range(len(house.sets))])
    monkeypatch.setattr(caretaker.backup, "trail_was_cut", lambda backup_id: house.cut)
    monkeypatch.setattr(caretaker, "_certificate_ends", lambda: house.certificate)
    return house


def test_nobody_hears_anything_while_all_is_well(house):
    assert house.looks(10) == []
    assert house.mails == []


def test_the_model_is_down_one_mail_one_a_day_and_one_when_it_is_back(house):
    house.now += 2 * DAY  # not on the Monday, which has a mail of its own
    house.model_stops()
    assert house.looks(30) == ["service"]
    [(subject, body)] = house.mails
    assert subject == "Ollama 沒有回應，AI 模型不能用"
    assert "看不到白話說明" in body and "重新啟動 Ollama" in body  # for whom it matters, and what to do
    assert "從 01 月 05 日 12:00 開始" in body
    house.now += DAY
    house.looks(5)
    assert len(house.mails) == 2 and "還沒有解決" in house.mails[1][1]
    house.model_is_back()
    house.looks(5)
    assert house.subjects()[2:] == ["網站和模型恢復了"]


def test_a_restart_worries_nobody(house):
    house.model_stops()
    house.looks(4)
    house.model_is_back()
    house.looks(5)
    assert house.mails == []


@pytest.mark.parametrize(
    ("lost", "depends", "says"),
    [
        (("site/api/livez",), "", "網頁伺服器沒有回應"),
        (("gateway/readyz", "gateway/livez", "engine/livez", "engine/readyz"), "", "閘道沒有回應"),
        (("gateway/readyz", "engine/livez", "engine/readyz"), "ai_engine", "AI 引擎沒有回應"),
        (("gateway/readyz", "engine/readyz"), "ollama", "Ollama 沒有回應，AI 模型不能用"),
        (("gateway/readyz", "engine/readyz"), "local_model", "Ollama 裡沒有要用的模型"),
        (("gateway/readyz", "engine/readyz"), "warmup", "AI 模型還不能用"),
        (("gateway/readyz",), "audit_db", "稽核紀錄打不開"),
        (("gateway/readyz",), "mapping_store", "遮蔽對照打不開"),
    ],
)
def test_it_says_which_part_is_down(house, lost, depends, says):
    house.lose(*lost)
    house.down = f'dependency_up{{dependency="{depends}"}} 0\n' if depends else ""
    house.looks(6)
    assert house.subjects() == [says]


def test_it_writes_again_when_something_else_fails_but_not_every_minute(house):
    house.model_stops()
    house.looks(6)
    house.up.clear()  # now nobody can open the page either
    house.looks(10)
    assert len(house.mails) == 1
    house.looks(60)
    assert house.subjects() == ["Ollama 沒有回應，AI 模型不能用", "閘道沒有回應"]


def test_questions_without_an_answer_are_told_and_old_ones_are_not(house):
    house.meters = _meters(read=40, silent=7)  # before the caretaker came
    assert house.looks() == []
    house.meters = _meters(read=41, silent=9)
    assert house.looks() == []  # two are chance
    house.meters = _meters(read=41, silent=10)
    assert house.looks() == ["answers"]
    assert "有 3 個問題沒有答出來" in house.mails[0][0]
    house.meters = _meters(read=1, silent=1)  # the engine was started again: its meters too
    assert house.looks() == ["answers"]
    assert caretaker.load()["hour"][-1][1:] == [1.0, 0.0, 1.0]
    house.now += HOUR
    assert house.looks() == []


def test_what_follows_from_an_outage_is_not_a_second_problem(house):
    house.looks()
    house.model_stops()
    house.meters = _meters(read=1, silent=2)
    house.looks(3)
    house.meters = _meters(read=1, silent=30)
    house.looks(5)
    house.model_is_back()
    assert house.looks(3) == []
    assert house.subjects() == ["Ollama 沒有回應，AI 模型不能用", "網站和模型恢復了"]


@pytest.mark.parametrize(
    ("read", "quick", "told"),
    [(4, 0, False), (20, 19, False), (20, 18, True), (40, 38, False), (40, 37, True)],
)
def test_waiting_is_told_when_it_is_a_pattern(house, read, quick, told):
    house.looks()
    house.meters = _meters(read=read, quick=quick)
    assert house.looks() == (["waiting"] if told else [])


def test_a_disk_that_fills_up(house, monkeypatch):
    usage = namedtuple("usage", "total used free")
    gigabyte = 1024**3
    monkeypatch.setattr(caretaker.shutil, "disk_usage", lambda _p: usage(500 * gigabyte, 0, 6 * gigabyte))
    assert house.looks() == []
    monkeypatch.setattr(caretaker.shutil, "disk_usage", lambda _p: usage(500 * gigabyte, 0, 4 * gigabyte))
    assert house.looks() == ["disk"]
    assert "只剩 4.0 GB" in house.mails[0][1]


def test_it_backs_up_once_a_night(house):
    house.now = SUNDAY.replace(hour=1, minute=58)
    house.looks()
    assert house.tries == 0
    house.looks(5)
    assert house.tries == 1
    assert caretaker.load()["proved"]["rows"] == 1234
    house.now = SUNDAY + DAY
    house.looks(3, every=DAY)
    assert house.tries == 4


def test_a_backup_that_fails_is_tried_every_hour_and_told_after_two(house):
    house.now = SUNDAY.replace(hour=2)
    house.looks()
    house.now = SUNDAY.replace(hour=2) + 2 * DAY  # it was fine on Monday
    house.sets = [SUNDAY.replace(hour=2) + DAY]
    house.tries, house.disk_error = 0, "no space left"
    assert house.looks(4, every=HOUR / 2) == []
    assert house.tries == 2
    assert house.looks(2, every=HOUR / 2) == ["backup"]
    [(subject, body)] = house.mails
    assert subject == "最近一次備份是 2027-01-04 02:00"
    assert "no space left" in body and "會失去 26 小時的紀錄" in body
    house.disk_error = None
    assert house.looks(2, every=HOUR) == []
    assert house.subjects()[-1] == "備份恢復了"


def test_a_folder_that_was_never_right_is_told_on_the_first_day(house):
    house.disk_error = "Permission denied: '/backups'"
    assert house.looks(3, every=HOUR) == []  # the service may still be starting
    assert house.looks() == ["backup"]
    assert house.subjects() == ["還沒有任何備份"]


def test_it_asks_the_disk_and_not_its_memory(house):
    house.looks()
    assert caretaker.load()["proved"]
    house.sets.clear()  # somebody unplugged it
    house.now += 4 * HOUR
    assert house.looks() == ["backup"]


def test_a_backup_that_cannot_be_read_back_is_not_a_backup(house):
    house.readable = False
    assert house.looks() == ["backup"]
    [(subject, body)] = house.mails
    assert subject == "最近一次備份還原不回來"
    assert "遮蔽對照有 3 列解不開" in body and "MAPPING_ENCRYPTION_KEY" in body
    assert "proved" not in caretaker.load()


@pytest.mark.parametrize(("day", "told"), [("2027-09-22", False), ("2027-09-23", True), ("2028-02-01", True)])
def test_the_calendar_runs_out_before_the_last_days_do(house, day, told):
    house.now = datetime.fromisoformat(f"{day}T12:00:00+08:00")
    assert house.looks() == (["holidays"] if told else [])


def test_a_certificate_is_told_two_weeks_before_it_ends(house, monkeypatch):
    house.certificate = SUNDAY + 16 * DAY
    assert house.looks() == []  # nobody comes in there on this host
    monkeypatch.setattr(settings, "TLS_SITE", "web-tls:8443")
    assert house.looks() == []
    house.now += 2 * DAY
    assert house.looks() == ["certificate"]
    assert house.subjects() == ["加密用的憑證 2027-01-19 到期"]
    house.certificate += 90 * DAY
    assert house.looks() == [] and house.subjects()[-1] == "加密用的憑證換好了"


def test_the_encrypted_entrance_can_be_down_alone(house, monkeypatch):
    monkeypatch.setattr(settings, "TLS_SITE", "web-tls:8443")
    house.certificate = None
    assert house.looks(6) == ["service"]
    assert house.subjects() == ["加密的入口沒有回應"]


def test_audit_rows_that_are_gone_are_told_until_the_proof_is_put_away(house):
    house.looks()  # the first backup
    house.cut = True
    house.now += DAY
    assert house.looks() == ["trail"]
    [(subject, body)] = house.mails
    assert subject.startswith("稽核紀錄少了：備份 1 的最後一列") and "資料夾 1 搬到別的地方" in body
    house.cut = False  # the new set agrees with what is left; the first one still does not
    house.now += DAY
    assert house.looks() == ["trail"] and len(house.sets) == 3
    house.sets.clear()
    assert "trail" not in house.looks()
    assert house.subjects()[-1] == "稽核紀錄的檢查正常了"


def test_changed_audit_rows_are_not_called_a_bad_backup(house, caplog):
    house.broken = [("tenant_org", "a1"), ("tenant_org", "a2")]
    assert house.looks() == ["trail"]
    assert house.subjects() == ["稽核紀錄有 2 列對不起來"]
    assert caretaker.main(["--backup"]) == 1 and "2 列對不起來" in caplog.text
    house.broken = []  # the old key is back
    assert caretaker.main(["--backup"]) == 0 and house.looks() == []


def test_every_monday_it_says_that_it_is_there(house):
    house.meters = _meters(read=3)
    house.looks()
    house.meters = _meters(read=43, quick=41)
    house.looks()
    house.now = SUNDAY + DAY - 5 * HOUR  # Monday, seven o'clock
    house.looks()
    assert house.mails == []
    house.now += HOUR
    house.looks(5)
    [(subject, body)] = house.mails
    assert subject == "一切正常"
    assert "40 份通知函，2 份等第一句" in body
    assert "2027-01-04 07:00，已經還原讀回（稽核紀錄 1,234 列）" in body
    house.now += 7 * DAY
    house.looks()
    assert house.subjects() == ["一切正常"] * 2


def test_it_does_not_say_all_is_well_when_it_is_not(house):
    house.up.clear()
    house.now = SUNDAY + DAY
    house.looks(8)
    assert house.subjects() == ["閘道沒有回應"]


def test_it_says_when_it_cannot_see(house):
    house.meters = None  # METRICS_TOKEN is missing
    house.now = SUNDAY + DAY
    house.looks()
    assert "METRICS_TOKEN" in house.mails[0][1]


def test_a_mail_that_did_not_get_out_is_tried_again(house):
    house.up.clear()
    house.mail_works = False
    house.looks(8)
    house.mail_works = True
    house.looks(2)
    assert len(house.mails) == 1


def test_without_an_address_it_goes_to_the_log_once_a_day(house, monkeypatch, caplog):
    monkeypatch.setattr(settings, "ALERT_EMAIL", "")
    house.up.clear()
    house.looks(20)
    assert house.mails == []
    assert caplog.text.count("閘道沒有回應") == 2  # subject and text of one


def test_a_look_that_breaks_is_told_and_hides_nothing(house, monkeypatch):
    def _broken(_now, _state):
        raise KeyError("x")

    monkeypatch.setattr(caretaker, "LOOKS", (_broken, *caretaker.LOOKS))
    house.up.clear()
    assert house.looks(6) == ["caretaker", "service"]
    assert house.subjects() == ["值班程式自己出錯：broken，KeyError('x')", "閘道沒有回應"]


def test_the_commands_for_a_person(house, monkeypatch, caplog):
    assert caretaker.main(["--backup"]) == 0
    assert house.tries == 1
    assert caretaker.main(["--hello"]) == 0
    [(subject, body)] = house.mails
    assert subject == "值班程式的測試" and "已經還原讀回" in body
    house.disk_error = "no space left"
    assert caretaker.main(["--backup"]) == 1
    assert "no space left" in caplog.text
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    assert caretaker.main(["--hello"]) == 1


def test_the_meters_it_reads_are_the_ones_the_services_have(monkeypatch):
    from backend.shared import metrics, readiness

    monkeypatch.setattr(readiness, "_LAST", {})
    metrics.EXPLAIN_SECONDS.observe(12.0, {"until": "first_sentence"})
    metrics.LLM_ERRORS.inc({"model": "m"})
    readiness.ReadinessProbe(lambda: {"ollama": lambda: False}).check()
    text = metrics.render_prometheus()
    first = {"until": "first_sentence"}
    count = caretaker._reading(text, "explain_seconds_count", **first)
    assert count >= 1
    assert caretaker._reading(text, "explain_seconds_bucket", **first, le=str(caretaker._SLOW)) == count
    assert caretaker._reading(text, "llm_errors_total") >= 1
    assert 'dependency_up{dependency="ollama"} 0' in text


def test_it_reads_the_certificate_of_a_real_entrance(tmp_path, monkeypatch):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key, name = ec.generate_private_key(ec.SECP256R1()), x509.Name([])
    ends = datetime(2031, 5, 6, 7, 8, 9, tzinfo=caretaker.TAIPEI)
    made = x509.CertificateBuilder(name, name, key.public_key(), 1, ends - 90 * DAY, ends).sign(key, hashes.SHA256())
    both = made.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    (tmp_path / "both.pem").write_bytes(both)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(tmp_path / "both.pem")
    with socket.create_server(("127.0.0.1", 0)) as entrance:
        monkeypatch.setattr(settings, "TLS_SITE", f"127.0.0.1:{entrance.getsockname()[1]}")

        def answer():
            visitor, _ = entrance.accept()
            with context.wrap_socket(visitor, server_side=True) as talk, contextlib.suppress(OSError):
                talk.recv(1)

        thread = threading.Thread(target=answer)
        thread.start()
        assert caretaker._certificate_ends() == ends
        thread.join(10)
    assert caretaker._certificate_ends() is None  # closed


def test_the_audit_trail_against_the_backup_that_remembers_it(tmp_path, monkeypatch):
    from backend.gateway import audit, backup
    from backend.shared.models import User, UserRole

    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "backups")
    monkeypatch.setattr(config, "AUDIT_DB_PATH", tmp_path / "audit.db")
    writer = audit.AuditWriter(path=tmp_path / "audit.db")
    user = User(user_id="lin", tenant_id="tenant_org", role=UserRole.APPLICANT, display_name="")

    def rows(n):
        for _ in range(n):
            writer.write(user=user, case_id=None, endpoint="/x", request_payload={}, response_payload=None,
                         masked_rules=[], model_used=None, prompt_tokens=0, completion_tokens=0, latency_ms=0,
                         policy_decisions={})  # fmt: skip

    rows(5)
    kept = backup.snapshot()["backup_id"]
    rows(2)
    assert not backup.trail_was_cut(kept)
    writer.close()
    # Somebody with the file in hand takes off the last three. What is left is a valid chain ...
    with contextlib.closing(sqlite3.connect(tmp_path / "audit.db")) as db, db:
        db.execute("DROP TRIGGER audit_no_delete")
        db.execute("DELETE FROM audit WHERE rowid > 4")
    writer = audit.AuditWriter(path=tmp_path / "audit.db")
    assert not writer.verify_global_chain()["broken"]
    rows(3)  # ... also when work goes on
    assert not writer.verify_global_chain()["broken"]
    writer.close()
    assert backup.trail_was_cut(kept)
