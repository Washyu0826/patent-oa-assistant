"""Start an assembled (or unzipped) package the way its reader's computer would
and walk through it, then try both ways of stopping.

    python packaging/check_package.py <folder that contains "app" and "runtime">

The package gets no Python, no Node and no PATH beyond System32. ``--mock`` is
passed so that a check never loads a real model. Exit code 1 on the first thing
that is not as it should be.

    python packaging/check_package.py <folder> --real <evidence.json>

reads the sample notice and the sample photo with the real local model instead,
with a proxy configured that leads nowhere, while the connections of the package
and of the model server are listed four times a second. Whatever is not this
computer's own address goes into the evidence file, and fails the check.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.request
import uuid
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MY_CASE = "CASE-MY-001"


def ok(condition: object, what: str) -> None:
    if not condition:
        sys.exit(f"   FAILED: {what}")
    print(f"   ok  {what}")


class Site:
    def __init__(self, port: int) -> None:
        self.base = f"http://127.0.0.1:{port}"

    def ask(self, path: str, *, data: bytes | None = None, headers: dict | None = None, method: str | None = None):
        req = urllib.request.Request(self.base + path, data=data, headers=headers or {}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def json(self, path: str, body: dict | None = None, token: str = "", **headers: str):
        h = {"Content-Type": "application/json", **headers}
        if token:
            h["Authorization"] = f"Bearer {token}"
        status, _h, raw = self.ask(
            path, data=None if body is None else json.dumps(body).encode(), headers=h, method="GET" if body is None else "POST"
        )
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, raw[:200]

    def explain(self, ask: dict, token: str) -> tuple[dict, float]:
        """What the page gets, line by line: (the finished answer, seconds to the first line)."""
        req = urllib.request.Request(
            self.base + "/api/v1/oa/explain",
            data=json.dumps(ask).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}", "X-Case-Id": ask["case_id"]},
        )
        answer: dict = {"plain_explanation": {}}
        first = 0.0
        began = time.monotonic()
        with urllib.request.urlopen(req, timeout=600) as r:
            for line in map(json.loads, r):
                first = first or time.monotonic() - began
                if line.get("done"):
                    return answer, first
                if "error" in line:
                    break
                answer |= line | {"plain_explanation": answer["plain_explanation"] | line["plain_explanation"]}
        raise AssertionError("the explanation ended early")

    def upload(self, path: Path, kind: str, token: str, case: str):
        edge = uuid.uuid4().hex
        body = (
            f'--{edge}\r\nContent-Disposition: form-data; name="file"; filename="notice{path.suffix}"\r\n'
            f"Content-Type: {kind}\r\n\r\n"
        ).encode() + path.read_bytes() + f"\r\n--{edge}--\r\n".encode()
        status, _h, raw = self.ask(
            "/api/v1/oa/upload",
            data=body,
            headers={
                "Content-Type": f"multipart/form-data; boundary={edge}",
                "Authorization": f"Bearer {token}",
                "X-Case-Id": case,
            },
        )
        return status, json.loads(raw)


def bare_env() -> dict[str, str]:
    """A laptop without developer tools."""
    root = os.environ["SystemRoot"]
    keep = ("SYSTEMROOT", "SYSTEMDRIVE", "COMSPEC", "PATHEXT", "TEMP", "TMP", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
            "PROGRAMDATA", "USERNAME", "COMPUTERNAME", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE")  # fmt: skip
    return {k: v for k, v in os.environ.items() if k.upper() in keep} | {
        "PATH": rf"{root}\System32;{root}",
        # Traps: settings on that computer must not reach the product.
        "PYTHONHOME": r"C:\nowhere",
        "PYTHONPATH": r"C:\nowhere",
        "LLM_MODE": "anthropic",
        "ANTHROPIC_API_KEY": "sk-not-a-key",
    }


# A proxy that leads nowhere: whatever tries to go out through it fails, loudly.
NOWHERE = dict.fromkeys(("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"), "http://127.0.0.1:9")


class _Memory(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
        (name, ctypes.c_size_t)
        for name in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                     "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage",
                     "PrivateUsage")
    ]  # fmt: skip


def processes(home: Path) -> list[dict]:
    """Everything running from this package, with its memory in MB."""
    k32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
    k32.OpenProcess.restype = wintypes.HANDLE
    pids, got = (wintypes.DWORD * 8192)(), wintypes.DWORD()
    psapi.EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(got))
    prefix, found = str(home).lower() + "\\", []
    for pid in pids[: got.value // ctypes.sizeof(wintypes.DWORD)]:
        handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            continue
        path, size = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
        if k32.QueryFullProcessImageNameW(wintypes.HANDLE(handle), 0, path, ctypes.byref(size)) and path.value.lower().startswith(prefix):
            memory = _Memory()
            psapi.GetProcessMemoryInfo(wintypes.HANDLE(handle), ctypes.byref(memory), ctypes.sizeof(memory))
            found.append({"pid": pid, "working": memory.WorkingSetSize >> 20, "private": memory.PrivateUsage >> 20})
        k32.CloseHandle(wintypes.HANDLE(handle))
    return found


def press_ctrl_c(pid: int) -> None:
    """What the keys do in that process's own window: every program attached to
    its console gets the event. Sent from a helper, which must join that console."""
    subprocess.run(
        [sys.executable, "-c", "import ctypes, sys, time; k = ctypes.windll.kernel32; k.FreeConsole(); "
         "ok = k.AttachConsole(int(sys.argv[1])); k.SetConsoleCtrlHandler(None, True); "
         "ok = ok and k.GenerateConsoleCtrlEvent(0, 0); time.sleep(0.5); sys.exit(not ok)", str(pid)],
        check=True, creationflags=subprocess.CREATE_NO_WINDOW,
    )  # fmt: skip


def listening(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


class Package:
    ports: tuple[int, ...] = ()
    proc: subprocess.Popen | None = None

    def __init__(self, home: Path, wanted: tuple[int, ...], real: bool = False) -> None:
        self.home, self.wanted, self.real = home, wanted, real
        self.out = Path(tempfile.mkdtemp()) / "window.txt"

    def start(self) -> float:
        began = time.monotonic()
        with open(self.out, "wb") as f:
            self.proc = subprocess.Popen(
                [str(self.home / "runtime" / "python.exe"), "-I", "-X", "utf8", str(self.home / "app" / "launcher.py"),
                 "--no-browser", *([] if self.real else ["--mock"]), "--web-port", str(self.wanted[0]), "--gateway-port", str(self.wanted[1]),
                 "--engine-port", str(self.wanted[2])],
                cwd=os.environ["SystemRoot"], env=bare_env() | (NOWHERE if self.real else {}), stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,  # a console of its own, only not on the screen
            )  # fmt: skip
        while time.monotonic() - began < 180:
            if self.proc.poll() is not None or "沒有開起來" in self.window():
                break
            if "已經開好了" in self.window():
                took = time.monotonic() - began
                note = json.loads((self.home / "local" / "running.json").read_text(encoding="utf-8"))
                self.ports = tuple(note["ports"].values())
                return took
            time.sleep(0.2)
        sys.exit(f"   FAILED: it did not start\n{self.window()}")

    def __enter__(self) -> Package:
        return self

    def __exit__(self, *_exc: object) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.gone()
        shutil.rmtree(self.out.parent, ignore_errors=True)

    def window(self) -> str:
        return self.out.read_text(encoding="utf-8", errors="replace")

    def gone(self, limit: float = 12) -> bool:
        end = time.monotonic() + limit
        while time.monotonic() < end:
            if not processes(self.home) and not any(listening(p) for p in self.ports):
                return True
            time.sleep(0.3)
        return False


class Watch(threading.Thread):
    """Lists who the package and the model server talk to, four times a second."""

    ROW = re.compile(r"^\s*TCP\s+\S+\s+(\S+):(\d+|\*)\s+(\S+)\s+(\d+)\s*$", re.M)

    def __init__(self, home: Path) -> None:
        super().__init__(daemon=True)
        self.home, self.samples, self.inside, self.outside, self.done = home, 0, 0, set(), threading.Event()

    @staticmethod
    def model_server() -> dict[int, str]:
        listed = subprocess.run(
            ["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True, errors="replace", creationflags=subprocess.CREATE_NO_WINDOW
        ).stdout
        rows = re.findall(r'^"([^"]+)","(\d+)"', listed, re.M)
        return {int(pid): name for name, pid in rows if name.lower() in ("ollama.exe", "llama-server.exe")}

    def run(self) -> None:
        while not self.done.is_set():
            who = self.model_server() | {p["pid"]: "PatentMind" for p in processes(self.home)}
            for _ in range(8):  # the list of programs changes slowly
                table = subprocess.run(
                    ["netstat", "-ano"], capture_output=True, text=True, errors="replace", creationflags=subprocess.CREATE_NO_WINDOW
                ).stdout
                self.samples += 1
                for address, port, state, pid in self.ROW.findall(table):
                    if int(pid) not in who or state.upper().startswith("LISTEN"):
                        continue
                    if address in ("127.0.0.1", "[::1]"):
                        self.inside += 1
                    else:
                        self.outside.add(f"{who[int(pid)]} -> {address}:{port} {state}")
                if self.done.wait(0.25):
                    break


def read_for_real(package: Package, evidence: Path) -> int:
    """One notice as text and one as a photo, with the model that is on this computer."""
    watch = Watch(package.home)
    watch.start()
    started = package.start()
    ok("真模型" in package.window(), "it found the real model")
    site = Site(package.ports[0])
    _, guest = site.json("/api/v1/auth/guest", {})
    readings = {}
    began = time.monotonic()
    status, got = site.upload(package.home / "範例檔案" / "翻拍的通知函.jpg", "image/jpeg", guest["token"], MY_CASE)
    ok(status == 200 and got["extracted_text"].strip(), "the photo is read on this computer")
    readings["photo_to_text_seconds"] = round(time.monotonic() - began, 1)
    for name, text in (("text", sample_notice()), ("photo", got["extracted_text"])):
        began = time.monotonic()
        said, first = explained(site, text, guest["token"])
        ok(first < 5, f"the date and the objections are there after {first:.1f} s, from {name}")
        ok("mock" not in said["model_used"].lower(), f"by {said['model_used']}")
        ok(said["read_twice"], "every sentence was read a second time")
        readings[name] = {
            "seconds": round(time.monotonic() - began, 1),
            "seconds_to_the_date_and_the_objections": round(first, 1),
            "model": said["model_used"],
            "sentences": [i["plain"] for i in said["issues"]],
        }
    watch.done.set()
    watch.join(5)
    evidence.write_text(
        json.dumps(
            {
                "measured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "what": "the unpacked package read one notice as text and one as a photo; connections of the package and of the model server, sampled with netstat",
                "proxy_configured": NOWHERE["HTTP_PROXY"],
                "samples": watch.samples,
                "connections_seen_on_this_computer": watch.inside,
                "connections_to_other_computers": sorted(watch.outside),
                "started_in_seconds": round(started, 1),
                "readings": readings,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    ok(watch.samples > 20 and watch.inside, f"{watch.samples} looks at the connections")
    ok(not [o for o in watch.outside if o.startswith("PatentMind")], "PatentMind talked to no other computer")
    ok(not watch.outside, f"nor did the model server {sorted(watch.outside)}")
    press_ctrl_c(package.proc.pid)
    ok(package.gone(), "Ctrl+C: nothing left running, no port open")
    return 0


def sample_notice() -> str:
    source = (ROOT / "frontend/src/lib/letterSample.js").read_text(encoding="utf-8")
    return re.search(r"SAMPLE_NOTICE = `(.*?)`", source, re.S).group(1)


def explained(site: Site, text: str, token: str) -> tuple[dict, float]:
    """The sample notice read, and what has to be true of it with any model."""
    ask = {"oa_text": text, "case_id": MY_CASE, "target_patent_no": "TW115999042", "audience": "inventor",
           "service_date": "2026-12-09"}  # fmt: skip
    read, first = site.explain(ask, token)
    said = read["plain_explanation"]
    ok(read["deadline_summary"]["statutory_deadline"][:10] == "2027-02-11", "the last day is 11 February 2027")
    ok(sorted({c for i in said["issues"] for c in i["claims"]}) == [1, 2, 4], "claims 1, 2 and 4 are explained")
    # Masking folds 「，」 to 「,」 before the engine sees the notice; the page cuts the words it shows out of the notice.
    folded = unicodedata.normalize("NFKC", text)
    ok(all(i["quote"] in folded for i in said["issues"]), "every quote is in the notice, word for word")
    return said, first


def walk(package: Package) -> None:
    site = Site(package.ports[0])
    status, headers, page = site.ask("/")
    ok(status == 200 and b"<div id=" in page and "no-store" in headers["cache-control"], "the front page")
    ok("script-src 'self' 'sha256-" in headers["content-security-policy"], "only the pages' own scripts may run")
    scripts = re.findall(rb'(?:src|href)="(/assets/[^"]+\.js)"', page)
    js = b"".join(site.ask(s.decode())[2] for s in scripts)
    ok(scripts and site.ask(scripts[0].decode())[1]["content-type"].startswith("text/javascript"), "scripts have the right type")
    keys = json.loads((package.home / "local" / "secrets.json").read_text(encoding="utf-8")).values()
    ok(not any(k.encode() in js or k in package.window() for k in keys), "this copy's keys are neither in the pages nor in the window")
    ok(site.ask("/letter")[2] == page, "an address typed by hand opens the product")
    ok(site.ask("/assets/none.js")[0] == 404, "a missing file is missing")
    ok(site.ask("/", headers={"Host": "elsewhere.example"})[0] == 421, "another host name is refused")
    forged = {"x-user-id": "audit_dave", "x-tenant-id": "tenant_a", "x-user-role": "auditor"}
    ok(site.json("/api/v1/quota", None, **forged)[0] == 401, "an identity typed into a header is ignored")
    ok(site.json("/api/v1/auth/login", {"user_id": "alice", "password": "demo-alice"})[0] == 401, "there are no demo accounts")

    status, guest = site.json("/api/v1/auth/guest", {})
    ok(status == 200 and guest["role"] == "applicant", "an applicant needs no account")
    said, _ = explained(site, sample_notice(), guest["token"])
    ok("mock" in said["model_used"], "the demonstration model answered")
    ask = {"oa_text": sample_notice(), "case_id": MY_CASE, "target_patent_no": "TW115999042", "audience": "attorney"}
    status, _ = site.json("/api/v1/oa/analyze", ask, guest["token"], **{"X-Case-Id": MY_CASE})
    ok(status == 403, "an applicant gets no drafted answer")

    samples = package.home / "範例檔案"
    for pdf in sorted(samples.glob("*.pdf")):
        status, got = site.upload(pdf, "application/pdf", guest["token"], MY_CASE)
        ok(status == 200 and "專利法" in got["extracted_text"], f"{pdf.name} is read")
    status, got = site.upload(samples / "翻拍的通知函.jpg", "image/jpeg", guest["token"], MY_CASE)
    if status == 200:
        ok("115999042" in got["extracted_text"].replace(" ", ""), "the photographed notice is read")
    else:
        print(f"   --  a photo is not read here ({status}: {str(got.get('detail'))[:90]})")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("home", type=Path)
    ap.add_argument("--real", type=Path, metavar="EVIDENCE", help="read with the real model and watch the connections")
    ap.add_argument("--ports", default="8173,8110,8111", help="web,gateway,engine; others are used if these are taken")
    args = ap.parse_args()
    home = args.home.resolve()
    if processes(home):
        sys.exit("this package is already running; stop it first")

    with Package(home, tuple(int(p) for p in args.ports.split(",")), real=bool(args.real)) as package:
        return read_for_real(package, args.real) if args.real else check(package)


def check(package: Package) -> int:
    home = package.home
    first = package.start()
    print(f"   started in {first:.0f} s on ports {package.ports}")
    walk(package)
    used = processes(home)
    print(f"   {len(used)} processes, {sum(p['working'] for p in used)} MB in memory, {sum(p['private'] for p in used)} MB reserved")
    press_ctrl_c(package.proc.pid)
    ok(package.gone(), "Ctrl+C: nothing left running, no port open")
    ok(package.proc.wait(5) == 0 and package.window().rstrip().endswith("已經停止。"), "and it says so")

    # Somebody else has the port it wants.
    with socket.socket() as squatter:
        squatter.bind(("127.0.0.1", 0))
        squatter.listen()
        package.wanted = (squatter.getsockname()[1], *package.wanted[1:])
        again = package.start()
        ok(package.ports[0] != package.wanted[0], "a taken port is no obstacle")
    print(f"   second start {again:.0f} s")
    package.proc.kill()
    ok(package.gone(), "killed outright: Windows ended the rest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
