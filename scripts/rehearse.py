"""Two bad days, rehearsed with the real programs on this computer.

    python scripts/rehearse.py disk     # the computer is lost: is everything back, and how soon?
    python scripts/rehearse.py model    # the model stops: how soon is somebody told? (seven minutes)

A complete second installation runs in a temporary folder with keys made for the rehearsal;
nothing of a real one is touched. The words come from a stand-in for the model, the mail goes
to a mail server inside this script. ``--out`` keeps the result as JSON.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import socket
import socketserver
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from datetime import date
from email import message_from_bytes, policy
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.load_notices import read_one, sign_in, tipo_notices  # noqa: E402

# One year of every notice in Taiwan that goes to somebody without an attorney:
# 4,493 applications of 2025 (https://www.tipo.gov.tw/tw/tipo1/87-105811.html).
A_YEAR = 4500
_WRITE_ROWS = """
import sys
from backend.gateway import audit
from backend.shared.models import User, UserRole
user = User(user_id="guest", tenant_id="tenant_self", role=UserRole.APPLICANT, display_name="guest")
for i in range(int(sys.argv[1])):
    audit.writer.write(user=user, case_id="CASE-MY-001", endpoint="/v1/oa/explain", request_payload={"q": i},
        response_payload={"a": i}, masked_rules=["email"], model_used="gemma4:12b-it-qat", prompt_tokens=900,
        completion_tokens=120, latency_ms=8400, policy_decisions={"redacted": True})
"""


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def new_keys() -> dict[str, str]:
    return {
        name: secrets.token_hex(32)
        for name in ("JWT_SECRET", "INTERNAL_TOKEN", "AUDIT_HMAC_KEY", "MAPPING_ENCRYPTION_KEY", "METRICS_TOKEN")
    }


class Computer:
    """The program, its data and its services, in a folder of their own."""

    def __init__(self, folder: Path, env: dict[str, str]):
        self.folder = folder
        no_cache = shutil.ignore_patterns("__pycache__")
        shutil.copytree(ROOT / "backend", folder / "backend", ignore=no_cache)
        for name in ("calendars", "tenant_dicts"):
            shutil.copytree(ROOT / "data" / name, folder / "data" / name)
        shutil.copy2(ROOT / "data" / "case_registry.json", folder / "data")
        self.ports = {"gateway": free_port(), "ai_engine": free_port()}
        self.url = f"http://127.0.0.1:{self.ports['gateway']}"
        self.env = {
            **os.environ,
            "PYTHONUTF8": "1",
            "GATEWAY_URL": self.url,
            "AI_ENGINE_URL": f"http://127.0.0.1:{self.ports['ai_engine']}",
            "GUEST_ACCESS_ENABLED": "true",
            "VECTOR_BACKEND": "memory",
            "CACHE_BACKEND": "memory",
            "EMBEDDING_BACKEND": "mock",
            "AUDIT_BACKEND": "sqlite",
            "ARCHIVE_BACKEND": "local",
            **env,
        }
        self.processes: dict[str, subprocess.Popen] = {}

    def spawn(self, name: str, *args: str) -> subprocess.Popen:
        log = (self.folder / f"{name}.log").open("ab")
        self.processes[name] = subprocess.Popen(
            [sys.executable, *args], cwd=self.folder, env=self.env, stdout=log, stderr=log
        )
        return self.processes[name]

    def start(self) -> None:
        for name in ("ai_engine", "gateway"):
            self.spawn(name, "-m", "uvicorn", f"backend.{name}.main:app", "--port", str(self.ports[name]))
        until = time.monotonic() + 120
        while not self.answers("/readyz"):
            if time.monotonic() > until:
                raise SystemExit("the services did not start:\n" + (self.folder / "gateway.log").read_text("utf-8")[-2000:])
            time.sleep(0.2)

    def answers(self, path: str) -> bool:
        try:
            return httpx.get(self.url + path, timeout=5).status_code == 200
        except httpx.HTTPError:
            return False

    def run(self, *args: str) -> tuple[int, str]:
        done = subprocess.run(
            [sys.executable, *args], cwd=self.folder, env=self.env, capture_output=True, text=True, encoding="utf-8"
        )
        return done.returncode, done.stdout or done.stderr

    def must(self, *args: str) -> str:
        code, said = self.run(*args)
        if code:
            raise SystemExit(f"{args} failed: {said[-2000:]}")
        return said

    def stop(self) -> None:
        for process in self.processes.values():
            process.kill()
            process.wait()
        self.processes.clear()

    def rows(self) -> int:
        with sqlite3.connect(f"file:{(self.folder / 'data/audit.db').as_posix()}?mode=ro", uri=True) as db:
            count = db.execute("SELECT COUNT(*) FROM audit").fetchone()[0]
        db.close()
        return count

    def explain(self, model: bool = True) -> dict:
        """One notice, with sentences in plain words exactly when there is a ``model``."""
        with httpx.Client(base_url=self.url, timeout=120) as client:
            seen = read_one(client, sign_in(client), tipo_notices()[0])
        if "failed" in seen or ("first_sentence" in seen) != model:
            raise SystemExit(f"the notice was not explained as it should be: {seen}")
        return seen

    def sign_in(self, name: str, password: str) -> bool:
        reply = httpx.post(f"{self.url}/v1/auth/login", json={"user_id": name, "password": password}, timeout=30)
        return reply.status_code == 200

    def work_on_a_case(self) -> None:
        """Somebody of the office: this leaves names in the masking map."""
        with httpx.Client(base_url=self.url, timeout=120) as client:
            token = client.post("/v1/auth/login", json={"user_id": "alice", "password": "demo-alice"}).json()["token"]
            client.post(
                "/v1/oa/analyze",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "oa_text": tipo_notices()[0] + "\n聯絡人 inventor@example.org 0912-345-678",
                    "case_id": "CASE-2025-001",
                    "target_patent_no": "TW209900000",
                },
            ).raise_for_status()


def seconds(what) -> tuple[float, object]:
    started = time.monotonic()
    result = what()
    return round(time.monotonic() - started, 1), result


def disk(work: Path) -> dict:
    """Backup at night, a notice in the morning, then the computer is gone. The program, the
    keys and the folder with the backups are what is left."""
    env = {**new_keys(), "LLM_MODE": "mock", "BACKUP_DIR": str(work / "another disk")}
    backup_tool = ("-m", "backend.gateway.backup")
    first = Computer(work / "first computer", env)
    second = None
    try:
        first.must("-c", _WRITE_ROWS, str(A_YEAR))
        password = first.must("-m", "backend.gateway.accounts", "add", "lin", "--name", "林大川").split("密碼  ")[1].split()[0]
        first.start()
        first.explain()
        first.work_on_a_case()
        took_backup, _ = seconds(lambda: first.must("-m", "backend.gateway.caretaker", "--backup"))
        saved = first.rows()
        first.explain()
        had = first.rows()
        first.stop()
        shutil.rmtree(first.folder)

        lost_at = time.monotonic()
        second = Computer(work / "second computer", env)
        newest = json.loads(second.must(*backup_tool, "list"))["backups"][-1]
        took_restore, said = seconds(lambda: second.must(*backup_tool, "restore", newest, "data"))
        took_start, _ = seconds(second.start)
        second.explain()
        took_all = round(time.monotonic() - lost_at, 1)
        people_are_back = second.sign_in("lin", password) and not second.sign_in("lin", password[::-1])
        came_back = second.rows()
        proof = json.loads(second.must(*backup_tool, "drill"))

        # The same files with another key: nobody should believe that they are back.
        second.env["MAPPING_ENCRYPTION_KEY"] = new_keys()["MAPPING_ENCRYPTION_KEY"]
        code, said_wrong = second.run(*backup_tool, "prove", newest)
        wrong_key = json.loads(said_wrong)
    finally:
        for computer in (first, second):
            if computer:
                computer.stop()
    result = {
        "audit_rows_before_the_loss": had,
        "audit_rows_in_the_backup": saved,
        "audit_rows_lost": had - saved,
        "audit_rows_after": came_back,
        "files_restored": json.loads(said)["files_verified"],
        "people_sign_in_as_before": people_are_back,
        "masked_names_readable": proof["mapping"]["rows"] - proof["mapping"]["unreadable"],
        "audit_chain_intact_old_and_new_rows": proof["chain_intact"] and proof["rows"] == came_back,
        "without_the_key_it_says_so": code == 1 and wrong_key["mapping"]["unreadable"] > 0,
        "seconds": {
            "backup_and_reading_it_back": took_backup,
            "restore": took_restore,
            "start_until_ready": took_start,
            "from_an_empty_computer_to_the_first_explained_notice": took_all,
        },
        "not_included": "getting a computer, installing Python and Ollama, downloading and loading the model, "
        "the time the model needs to write (a stand-in answered at once), finding the keys",
    }
    # Every row of the backup, and one for each of the two requests afterwards (guest, notice).
    result["ok"] = bool(
        came_back >= saved
        and result["people_sign_in_as_before"]
        and result["masked_names_readable"]
        and result["audit_chain_intact_old_and_new_rows"]
        and result["without_the_key_it_says_so"]
    )
    return result


class Mailbox(socketserver.StreamRequestHandler):
    """Just enough of a mail server to be written to."""

    mails: list[tuple[float, str, str]] = []

    def handle(self) -> None:
        def say(text: str) -> None:
            self.wfile.write(text.encode() + b"\r\n")

        say("220 rehearsal")
        while line := self.rfile.readline():
            word = line[:4].upper()
            if word == b"DATA":
                say("354 go on")
                raw = b""
                while (row := self.rfile.readline()) != b".\r\n":
                    raw += row
                mail = message_from_bytes(raw, policy=policy.default)
                self.mails.append((time.monotonic(), mail["Subject"], mail.get_content()))
                print(f"  {time.strftime('%H:%M:%S')} mail: {mail['Subject']}", flush=True)
                say("250 ok")
            elif word == b"QUIT":
                say("221 bye")
                return
            else:
                say("250 ok")


def mail_after(moment: float, words: str, patience: float = 600) -> tuple[float, str]:
    until = time.monotonic() + patience
    while time.monotonic() < until:
        for at, subject, body in Mailbox.mails:
            if at >= moment and words in subject:
                return round(at - moment, 1), f"{subject}\n\n{body}"
        time.sleep(0.2)
    raise SystemExit(f"no mail with {words!r}; there were {[m[1] for m in Mailbox.mails]}")


def model(work: Path) -> dict:
    ollama, post = free_port(), free_port()
    threading.Thread(
        target=socketserver.ThreadingTCPServer(("127.0.0.1", post), Mailbox).serve_forever, daemon=True
    ).start()
    computer = Computer(
        work / "computer",
        {
            **new_keys(),
            "LLM_MODE": "local",
            "LLM_MODEL_LOCAL": "gemma4:12b-it-qat",
            "OLLAMA_BASE_URL": f"http://127.0.0.1:{ollama}/v1",
            "BACKUP_DIR": str(work / "another disk"),
            "ALERT_EMAIL": "it@example.org",
            "SMTP_HOST": "127.0.0.1",
            "SMTP_PORT": str(post),
            "SMTP_SECURITY": "none",
            "SMTP_FROM": "patentmind@example.org",
        },
    )

    def start_model() -> subprocess.Popen:
        return computer.spawn("ollama", str(ROOT / "scripts" / "stand_in_ollama.py"), "--port", str(ollama))

    try:
        start_model()
        computer.start()
        computer.spawn("caretaker", "-m", "backend.gateway.caretaker")
        computer.explain()
        time.sleep(90)
        unasked = [m[1] for m in Mailbox.mails]
        computer.processes.pop("ollama").kill()
        stopped = time.monotonic()
        print(f"  {time.strftime('%H:%M:%S')} the model stopped", flush=True)
        # What a reader gets meanwhile: the date and the examiner's words, no sentence.
        seen = computer.explain(model=False)
        told, mail = mail_after(stopped, "Ollama 沒有回應")
        start_model()
        back = time.monotonic()
        print(f"  {time.strftime('%H:%M:%S')} the model is back", flush=True)
        over, _ = mail_after(back, "恢復了")
        computer.explain()
    finally:
        computer.stop()
    return {
        "mails_while_all_was_well": unasked,
        "seconds_until_somebody_was_told": told,
        "seconds_until_told_that_it_is_over": over,
        "a_reader_meanwhile": {
            "seconds_to_the_deadline_and_the_original": round(seen["first_line"], 2),
            "plain_sentences": False,
        },
        "plain_sentences_before_and_after": True,
        "mail": mail.replace(socket.gethostname(), "（這台電腦的名稱）"),
        "ok": not unasked and told < 330,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("day", choices=("disk", "model"))
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="rehearsal-", ignore_cleanup_errors=True) as work:
        result = {"disk": disk, "model": model}[args.day](Path(work))
    result = {"rehearsal": args.day, "on": date.today().isoformat(), "script": f"scripts/rehearse.py {args.day}", **result}
    text = json.dumps(result, ensure_ascii=False, indent=1)
    print(text)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8", newline="\n")
    sys.exit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
