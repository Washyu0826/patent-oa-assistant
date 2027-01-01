"""PatentMind on one Windows computer: start everything, open the browser, stop everything.

Runs only inside the package that packaging/build.py assembles:

    PatentMind/
      <start file>.bat   double-click
      app/               this file, backend/, data/, web/ (the built pages)
      runtime/           a private Python; nothing is installed on the computer
      local/             made on first start: this copy's secrets and its logs

Everything listens on 127.0.0.1 only, so no firewall question comes up and no
other computer can reach it.
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import hashlib
import json
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import webbrowser
from ctypes import wintypes
from pathlib import Path

APP = Path(__file__).resolve().parent
HOME = APP.parent
LOCAL = HOME / "local"
LOGS = LOCAL / "logs"
WEB = APP / "web"

HOST = "127.0.0.1"
# Not the ports of the development stack (5173/8010/8011): both can run at once.
PORTS = {"web": 8173, "gateway": 8110, "engine": 8111}
MODELS = {"gemma4:12b-it-qat": "Gemma 4 12B", "gemma4:e2b-it-qat": "Gemma 4 E2B"}
OLLAMA = "http://127.0.0.1:11434"

SECRETS = (
    "JWT_SECRET",
    "INTERNAL_TOKEN",
    "DEMO_LOGIN_SECRET",
    "UPSTREAM_AUTH_SHARED_SECRET",
    "OIDC_STUB_SIGNING_SECRET",
    "SAML_STUB_SIGNING_SECRET",
    "MAPPING_ENCRYPTION_KEY",
    "AUDIT_HMAC_KEY",
    "METRICS_TOKEN",
)
# What Windows itself needs. Everything else stays outside: an API key or a
# setting that happens to be on this computer must not change what the product
# does, least of all give it a way to a cloud model.
SYSTEM_ENV = (
    "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP",
    "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA",
    "PROGRAMFILES", "PUBLIC", "USERNAME", "COMPUTERNAME", "OS", "PSMODULEPATH",
    "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE",
)  # fmt: skip


class Failed(Exception):
    """Something the person at the computer can act on; the text is for them."""


def say(text: str = "") -> None:
    print(text, flush=True)


# --------------------------------------------------------------------------- #
# Secrets
# --------------------------------------------------------------------------- #


def load_secrets() -> dict[str, str]:
    """This copy's own secrets: made on first start, kept, never printed."""
    path = LOCAL / "secrets.json"
    have: dict[str, str] = {}
    if path.is_file():
        with contextlib.suppress(ValueError):
            have = {k: v for k, v in json.loads(path.read_text(encoding="utf-8")).items() if isinstance(v, str)}
    missing = [name for name in SECRETS if len(have.get(name, "")) < 32]
    if missing:
        have.update({name: secrets.token_hex(32) for name in missing})
        part = path.with_suffix(".part")
        part.write_text(json.dumps(have, indent=1), encoding="utf-8")
        part.replace(path)
    return have


# --------------------------------------------------------------------------- #
# Ports
# --------------------------------------------------------------------------- #


def is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            s.bind((HOST, port))
        except OSError:
            return False
    return True


def pick_port(wanted: int, taken: set[int]) -> int:
    """``wanted`` if it can be had, else another one. Not only the next numbers:
    Windows itself sets whole blocks of a hundred aside (Hyper-V, WSL, Docker)."""
    others = [wanted + i for i in range(1, 6)] + [wanted + k for k in (10_000, 20_000, 30_000)]
    port = next((p for p in [wanted, *others] if p not in taken and is_free(p)), None)
    while port is None or port in taken:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind((HOST, 0))
            port = s.getsockname()[1]
    taken.add(port)
    return port


def instance_id() -> str:
    return hashlib.sha256(str(HOME).lower().encode("utf-8")).hexdigest()[:16]


def already_running() -> str | None:
    """The address of this very copy, when it is started a second time."""
    try:
        url = json.loads((LOCAL / "running.json").read_text(encoding="utf-8"))["url"]
        with urllib.request.urlopen(f"{url}__patentmind__", timeout=1.0) as r:
            return url if json.loads(r.read()).get("instance") == instance_id() else None
    except (OSError, ValueError, KeyError, urllib.error.URLError):
        return None


# --------------------------------------------------------------------------- #
# Which model
# --------------------------------------------------------------------------- #


def find_model(base: str = OLLAMA) -> str | None:
    """The best Gemma this computer already has in Ollama, or None."""
    try:
        with urllib.request.urlopen(f"{base}/api/tags", timeout=1.5) as r:
            names = {str(m.get("name")) for m in json.loads(r.read()).get("models", [])}
    except (OSError, ValueError, AttributeError, TypeError, urllib.error.URLError):
        return None
    return next((m for m in MODELS if m in names), None)


# --------------------------------------------------------------------------- #
# Child processes
# --------------------------------------------------------------------------- #


class KillWithMe:
    """A Windows job object: when this process ends — closed window, crash, end
    task — Windows ends every process in the job. Nothing is left behind."""

    def __init__(self) -> None:
        self.k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.k32.CreateJobObjectW.restype = wintypes.HANDLE
        self.k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        self.k32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
        ]  # fmt: skip
        self.k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        self.job = self.k32.CreateJobObjectW(None, None)

        class Basic(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class Extended(ctypes.Structure):
            _fields_ = [
                ("Basic", Basic),
                ("IoInfo", ctypes.c_uint64 * 6),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        info = Extended()
        info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self.job or not self.k32.SetInformationJobObject(
            self.job, 9, ctypes.byref(info), ctypes.sizeof(info)
        ):
            raise ctypes.WinError(ctypes.get_last_error())

    def add(self, proc: subprocess.Popen) -> None:
        if not self.k32.AssignProcessToJobObject(self.job, int(proc._handle)):
            raise ctypes.WinError(ctypes.get_last_error())


class Children:
    def __init__(self, env: dict[str, str]) -> None:
        self.env = env
        self.job = KillWithMe()
        self.procs: dict[str, subprocess.Popen] = {}
        self._stopped = threading.Lock()

    def start(self, name: str, *args: str) -> subprocess.Popen:
        log = LOGS / f"{name}.log"
        with open(log, "wb") as out:
            # Its own process group, so a Ctrl+C in the window reaches only this
            # launcher, which then stops the others in order.
            proc = subprocess.Popen(
                [sys.executable, "-I", "-X", "utf8", str(Path(__file__).resolve()), *args],
                cwd=APP,
                env=self.env,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
            )
        self.job.add(proc)
        self.procs[name] = proc
        return proc

    def stop(self) -> None:
        if not self._stopped.acquire(blocking=False):
            return
        running = [p for p in self.procs.values() if p.poll() is None]
        for p in running:
            with contextlib.suppress(OSError):
                p.send_signal(signal.CTRL_BREAK_EVENT)  # uvicorn finishes what it is doing
        end = time.monotonic() + 3.0
        for p in running:
            try:
                p.wait(max(0.1, end - time.monotonic()))
            except subprocess.TimeoutExpired:
                p.kill()


def tail(name: str, lines: int = 6) -> str:
    try:
        return "\n".join((LOGS / f"{name}.log").read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])
    except OSError:
        return ""


def wait_until_healthy(name: str, proc: subprocess.Popen, port: int, label: str, limit: float = 120) -> None:
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if proc.poll() is not None:
            raise Failed(f"{label}沒有開起來。最後的訊息：\n{tail(name)}\n完整紀錄在 {LOGS / (name + '.log')}")
        try:
            with urllib.request.urlopen(f"http://{HOST}:{port}/v1/health", timeout=2) as r:
                if r.status == 200:
                    return
        except (OSError, urllib.error.URLError):
            time.sleep(0.25)
    raise Failed(f"{label}等了 {limit:.0f} 秒還沒有回應。完整紀錄在 {LOGS / (name + '.log')}")


def child_env(ports: dict[str, int], keys: dict[str, str], model: str | None) -> dict[str, str]:
    """Same switches as scripts/start_demo.sh, nothing inherited but Windows' own."""
    env = {k: v for k, v in os.environ.items() if k.upper() in SYSTEM_ENV}
    origin = f"http://{HOST}:{ports['web']}"
    env.update(keys)
    env.update(
        {
            # Everything we talk to is on this computer. Without this a proxy set in
            # Windows would be handed the notice on its way to 127.0.0.1.
            "NO_PROXY": "*",
            "LISTEN_HOST": HOST,
            "GATEWAY_PORT": str(ports["gateway"]),
            "AI_ENGINE_PORT": str(ports["engine"]),
            "GATEWAY_URL": f"http://{HOST}:{ports['gateway']}",
            "AI_ENGINE_URL": f"http://{HOST}:{ports['engine']}",
            "CORS_ALLOWED_ORIGINS": f"{origin},http://localhost:{ports['web']}",
            "MAGIC_LINK_BASE_URL": f"{origin}/login",
            # Whoever sits here reads notices without an account; there are none.
            "GUEST_ACCESS_ENABLED": "true",
            "DEMO_ACCOUNTS_ENABLED": "false",
            "LLM_MODE": "local" if model else "mock",
            # numpy reserves memory per thread; the laptop has 8 GB for everything.
            "OPENBLAS_NUM_THREADS": "1",
            # Named even when the fixed sentences stand in for it (shown as "...-mock").
            "LLM_MODEL_LOCAL": model or next(iter(MODELS)),
            "OLLAMA_BASE_URL": f"{OLLAMA}/v1",
        }
    )
    return env


def serve_backend(target: str, port: int) -> None:
    """``--serve``: one backend service, in its own process."""
    sys.path.insert(0, str(APP))
    import uvicorn

    uvicorn.run(target, host=HOST, port=port, log_level="info")


# --------------------------------------------------------------------------- #
# The pages, and /api in front of the gateway
# --------------------------------------------------------------------------- #

# Set here because Windows' registry may say .js is text/plain, and a browser
# refuses to run a module script served as that.
MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".txt": "text/plain; charset=utf-8",
}
HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer",
    "transfer-encoding", "upgrade", "content-length",
}  # fmt: skip


def web_app(ports: dict[str, int]):
    import httpx
    from starlette.applications import Starlette
    from starlette.requests import Request
    from starlette.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
    from starlette.routing import Route

    build = json.loads((WEB / "build.json").read_text(encoding="utf-8"))
    # Browsers never assert an identity: same list, same reason, as
    # frontend/vite.config.js (the build script copies it from there).
    dropped = HOP_BY_HOP | {"host", "accept-encoding"} | {h.lower() for h in build["identity_headers"]}
    files: dict[str, tuple[bytes, str]] = {}
    for path in WEB.joinpath("dist").rglob("*"):
        if path.is_file() and path.suffix != ".gz":
            url = "/" + path.relative_to(WEB / "dist").as_posix()
            files[url] = (path.read_bytes(), MIME.get(path.suffix.lower(), "application/octet-stream"))
    index = files["/index.html"]
    allowed_hosts = {f"{h}:{ports['web']}" for h in (HOST, "localhost")}
    client = httpx.AsyncClient(base_url=f"http://{HOST}:{ports['gateway']}", timeout=httpx.Timeout(1800, connect=10))

    def refused(request: Request) -> Response | None:
        # A web page elsewhere could point its own host name at 127.0.0.1.
        if request.headers.get("host", "").lower() not in allowed_hosts:
            return PlainTextResponse("unknown host", status_code=421)
        return None

    async def until_closed(r):
        try:
            async for chunk in r.aiter_bytes():
                yield chunk
        finally:  # the reader may leave first: then the model can stop as well
            await r.aclose()

    async def api(request: Request) -> Response:
        if no := refused(request):
            return no
        path = request.scope["raw_path"].decode("latin-1").removeprefix("/api") or "/"
        query = request.scope["query_string"].decode("latin-1")
        headers = [(k, v) for k, v in request.headers.raw if k.decode("latin-1").lower() not in dropped]
        onward = client.build_request(
            request.method, path + (f"?{query}" if query else ""), headers=headers, content=await request.body()
        )
        kept = HOP_BY_HOP | {"content-encoding"}
        try:
            r = await client.send(onward, stream=True)
            if r.headers.get("content-type", "").startswith("application/x-ndjson"):
                # The explanation, sent line by line while it is written.
                out = StreamingResponse(until_closed(r), status_code=r.status_code)
                out.raw_headers = [(k, v) for k, v in r.headers.raw if k.decode("latin-1").lower() not in kept]
                return out
            data = await r.aread()
        except httpx.HTTPError as exc:
            return JSONResponse({"detail": f"the service on this computer did not answer ({type(exc).__name__})"}, 502)
        out = Response(data, status_code=r.status_code)
        out.raw_headers = [(k, v) for k, v in r.headers.raw if k.decode("latin-1").lower() not in kept] + [
            (b"content-length", str(len(data)).encode())
        ]
        return out

    async def page(request: Request) -> Response:
        if no := refused(request):
            return no
        path = request.url.path
        found = files.get(path)
        if found is None:
            if path.startswith("/assets/"):
                return PlainTextResponse("not found", status_code=404)
            found = index  # the pages do their own routing
        data, kind = found
        # Never cached: a newer copy of the package must not meet old pages.
        return Response(data, headers=build["headers"] | {"content-type": kind, "cache-control": "no-store"})

    async def hello(_request: Request) -> Response:
        return JSONResponse({"instance": instance_id()})

    methods = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    return Starlette(
        routes=[
            Route("/__patentmind__", hello),
            Route("/api/{rest:path}", api, methods=methods),
            Route("/{rest:path}", page, methods=["GET", "HEAD"]),
        ]
    )


# --------------------------------------------------------------------------- #
# The window
# --------------------------------------------------------------------------- #


def at_a_window() -> bool:
    """Somebody can press Enter here. (``isatty`` also says yes to NUL.)"""
    k32 = ctypes.WinDLL("kernel32")
    k32.GetStdHandle.restype = wintypes.HANDLE
    mode = wintypes.DWORD()
    return bool(k32.GetConsoleMode(wintypes.HANDLE(k32.GetStdHandle(-10)), ctypes.byref(mode)))


def set_title(text: str) -> None:
    with contextlib.suppress(OSError, AttributeError):
        ctypes.windll.kernel32.SetConsoleTitleW(text)


def on_window_close(action) -> object:
    """Run ``action`` when the window is closed, the user signs out or Windows
    shuts down. The caller keeps the returned object alive."""
    kind = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)

    @kind
    def handler(event: int) -> bool:
        if event in (2, 5, 6):  # close, log off, shut down
            action()
            return True
        return False

    ctypes.windll.kernel32.SetConsoleCtrlHandler(handler, True)
    # Ctrl+C is ignored when whatever started this ignored it; here it must work.
    ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)
    return handler


def run(args: argparse.Namespace) -> None:
    os.environ["NO_PROXY"] = "*"  # this process hands the pages' requests on; see child_env
    set_title("PatentMind（這個視窗要一直開著）")
    say("PatentMind")
    say("=" * 46)
    try:
        LOGS.mkdir(parents=True, exist_ok=True)
        probe = LOCAL / "write.test"
        probe.write_text("ok", encoding="ascii")
        probe.unlink()
    except OSError as exc:
        raise Failed(f"這個資料夾不能寫入：{HOME}\n請把整個資料夾移到「文件」或「桌面」再試。") from exc

    if url := already_running():
        say("已經在執行了，幫你打開瀏覽器。")
        if not args.no_browser:
            webbrowser.open(url)
            time.sleep(2)
        return

    say("正在啟動，通常不到半分鐘…")
    keys = load_secrets()
    taken: set[int] = set()
    ports = {
        "web": pick_port(args.web_port, taken),
        "gateway": pick_port(args.gateway_port, taken),
        "engine": pick_port(args.engine_port, taken),
    }
    url = f"http://{HOST}:{ports['web']}/"
    note = LOCAL / "running.json"
    note.write_text(json.dumps({"url": url, "ports": ports}), encoding="utf-8")
    model = None if args.mock else find_model()

    children = Children(child_env(ports, keys, model))

    def closing() -> None:
        note.unlink(missing_ok=True)
        children.stop()

    keep = on_window_close(closing)  # noqa: F841 — Windows calls it later
    try:
        started = time.monotonic()
        engine = children.start(
            "engine", "--serve", "backend.ai_engine.main:app", "--port", str(ports["engine"])
        )
        gateway = children.start(
            "gateway", "--serve", "backend.gateway.main:app", "--port", str(ports["gateway"])
        )
        wait_until_healthy("engine", engine, ports["engine"], "AI 引擎")
        say("  好了  AI 引擎")
        wait_until_healthy("gateway", gateway, ports["gateway"], "閘道")
        say("  好了  閘道")

        import uvicorn

        server = uvicorn.Server(
            uvicorn.Config(web_app(ports), host=HOST, port=ports["web"], log_level="warning", access_log=False)
        )

        def opened() -> None:
            while not server.started and not server.should_exit:
                time.sleep(0.05)
            if server.should_exit:
                return
            say(f"  好了  網頁（一共 {time.monotonic() - started:.0f} 秒）")
            say()
            say(f"已經開好了： {url}")
            say("瀏覽器沒有自己打開的話，把上面這行網址貼到 Chrome 或 Edge。")
            say()
            if model:
                say(f"這台電腦跑的是真模型 {MODELS[model]}，通知函只在這台電腦上處理。")
                say("第一份通知函要等模型載入，可能要一分鐘。")
            else:
                say("這台電腦上沒有 AI 模型：白話說明是固定句型，只適合看範例。")
                say("期限、哪幾項、原文的核對都是真的。要讀自己的通知函，請看使用說明第 6 頁。")
            say()
            say("要停止：關掉這個視窗，或在這裡按 Ctrl+C。")
            if not args.no_browser:
                webbrowser.open(url)
            while not server.should_exit:  # a service that dies must not go unnoticed
                for name, proc, label in (("engine", engine, "AI 引擎"), ("gateway", gateway, "閘道")):
                    if proc.poll() is not None and not server.should_exit:
                        say(f"\n{label}停掉了。請關掉這個視窗再點一次啟動。紀錄在 {LOGS / (name + '.log')}")
                        return
                time.sleep(1)

        threading.Thread(target=opened, daemon=True).start()
        with contextlib.suppress(KeyboardInterrupt):
            server.run()
        say("\n正在停止…")
    finally:
        children.stop()
        note.unlink(missing_ok=True)
    say("已經停止。")


def main() -> int:
    ap = argparse.ArgumentParser(description="PatentMind")
    ap.add_argument("--web-port", type=int, default=PORTS["web"])
    ap.add_argument("--gateway-port", type=int, default=PORTS["gateway"])
    ap.add_argument("--engine-port", type=int, default=PORTS["engine"])
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--mock", action="store_true", help="demonstration model even if Ollama has a real one")
    ap.add_argument("--serve", metavar="MODULE:APP", help=argparse.SUPPRESS)
    ap.add_argument("--port", type=int, help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.serve:
        serve_backend(args.serve, args.port)
        return 0
    if sys.stdout.encoding and not re.match(r"utf-?8", sys.stdout.encoding, re.I):
        sys.stdout.reconfigure(errors="replace")
    try:
        run(args)
        return 0
    except KeyboardInterrupt:
        return 0
    except Failed as exc:
        say(f"\n沒有開起來。\n{exc}")
    except Exception:  # noqa: BLE001 — the window must not vanish with the reason
        say("\n沒有開起來，原因在下面。問人的時候，把這個視窗整個拍給他看。\n")
        say(traceback.format_exc())
    if at_a_window():
        with contextlib.suppress(EOFError, KeyboardInterrupt):
            input("\n按 Enter 關閉視窗。")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
