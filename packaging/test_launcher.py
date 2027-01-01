"""The parts of the launcher that decide something, without starting anything.

    python -m pytest packaging/test_launcher.py

(No __init__.py in this folder: it would hide the ``packaging`` library that
pytest itself imports.)
"""

from __future__ import annotations

import http.server
import importlib.util
import json
import os
import socket
import sys
import threading
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the launcher is Windows only")


@pytest.fixture
def launcher(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("pm_launcher", Path(__file__).with_name("launcher.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "HOME", tmp_path)
    monkeypatch.setattr(module, "LOCAL", tmp_path)
    return module


@pytest.fixture
def ollama():
    """A stand-in for Ollama's list of models."""
    state = {"names": [], "raw": None}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = state["raw"] or json.dumps({"models": [{"name": n} for n in state["names"]]}).encode()
            self.send_response(200 if self.path == "/api/tags" else 404)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    state["url"] = f"http://127.0.0.1:{server.server_port}"
    yield state
    server.shutdown()


@pytest.mark.parametrize(
    ("names", "found"),
    [
        ([], None),
        (["qwen2.5:14b", "gemma4:26b"], None),
        (["gemma4:e2b-it-qat"], "gemma4:e2b-it-qat"),
        (["gemma4:e2b-it-qat", "gemma4:12b-it-qat"], "gemma4:12b-it-qat"),
    ],
)
def test_the_best_gemma_on_this_computer_is_used(launcher, ollama, names, found):
    ollama["names"] = names
    assert launcher.find_model(ollama["url"]) == found


def test_something_else_on_that_port_is_not_a_model(launcher, ollama):
    for raw in (b"<html>", b"[]", b'{"models": null}', b'{"models": [1]}'):
        ollama["raw"] = raw
        assert launcher.find_model(ollama["url"]) is None


def test_no_ollama_at_all(launcher):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    assert launcher.find_model(f"http://127.0.0.1:{port}") is None


def test_secrets_are_made_once_and_kept(launcher, tmp_path):
    first = launcher.load_secrets()
    assert set(first) == set(launcher.SECRETS) and len(set(first.values())) == len(first)
    assert all(len(v) == 64 for v in first.values())
    assert launcher.load_secrets() == first
    # A damaged file starts over; a missing name is added to the others.
    kept = {k: v for k, v in first.items() if k != "JWT_SECRET"}
    (tmp_path / "secrets.json").write_text(json.dumps(kept), encoding="utf-8")
    again = launcher.load_secrets()
    assert again["JWT_SECRET"] != first["JWT_SECRET"] and again["AUDIT_HMAC_KEY"] == first["AUDIT_HMAC_KEY"]
    (tmp_path / "secrets.json").write_text("{", encoding="utf-8")
    assert launcher.load_secrets()["JWT_SECRET"] != again["JWT_SECRET"]


def test_nothing_from_this_computer_reaches_the_product(launcher, monkeypatch):
    for name, value in {
        "ANTHROPIC_API_KEY": "sk-x", "LLM_MODE": "anthropic", "PYTHONPATH": "C:/x", "OCR_BACKEND": "vision",
        "TRUSTED_UPSTREAM_IPS": "0.0.0.0", "HTTP_PROXY": "http://elsewhere",
    }.items():  # fmt: skip
        monkeypatch.setenv(name, value)
    ports = {"web": 1, "gateway": 2, "engine": 3}
    env = launcher.child_env(ports, {"JWT_SECRET": "s"}, None)
    assert env["LLM_MODE"] == "mock" and env["JWT_SECRET"] == "s" and env["LISTEN_HOST"] == "127.0.0.1"
    assert not {"ANTHROPIC_API_KEY", "PYTHONPATH", "OCR_BACKEND", "TRUSTED_UPSTREAM_IPS", "HTTP_PROXY"} & set(env)
    assert env["NO_PROXY"] == "*"  # nor the proxy in the Windows settings
    assert {k.upper() for k in env} >= {"SYSTEMROOT", "PATH", "TEMP"} & {k.upper() for k in os.environ}
    real = launcher.child_env(ports, {}, "gemma4:12b-it-qat")
    assert (real["LLM_MODE"], real["LLM_MODEL_LOCAL"]) == ("local", "gemma4:12b-it-qat")


def test_a_proxy_in_the_windows_settings_never_gets_the_notice(launcher, monkeypatch):
    """Windows hands its proxy to every program that asks, for 127.0.0.1 too."""
    import urllib.request

    from httpx import _utils

    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
    monkeypatch.setattr(urllib.request, "getproxies_registry", lambda: {"http": "http://proxy.example:8080"}, raising=False)
    if sys.platform == "win32":
        assert "http://proxy.example:8080" in str(_utils.get_environment_proxies())  # the danger is real
    env = launcher.child_env({"web": 1, "gateway": 2, "engine": 3}, {}, None)
    monkeypatch.setenv("NO_PROXY", env["NO_PROXY"])
    assert not _utils.get_environment_proxies()


def test_a_taken_port_gives_another_one(launcher):
    with socket.socket() as squatter:
        squatter.bind(("127.0.0.1", 0))
        squatter.listen()
        wanted = squatter.getsockname()[1]
        taken: set[int] = set()
        got = {launcher.pick_port(wanted, taken) for _ in range(12)}
    assert len(got) == 12 and wanted not in got and got == taken


def test_a_second_start_finds_the_first(launcher, tmp_path, ollama):
    assert launcher.already_running() is None
    (tmp_path / "running.json").write_text(json.dumps({"url": ollama["url"] + "/"}), encoding="utf-8")
    assert launcher.already_running() is None  # something answers, but not this copy


def test_an_answer_in_lines_is_passed_on_line_by_line(launcher, tmp_path, monkeypatch):
    """The page shows the date and the first sentences while the model is still writing."""
    import httpx
    import uvicorn

    go_on = threading.Event()

    class Gateway(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            self.rfile.read(int(self.headers["content-length"]))
            self.send_response(200)
            self.send_header("content-type", "application/x-ndjson")
            self.end_headers()
            self.wfile.write(b'{"n": 1}\n')
            go_on.wait(10)
            self.wfile.write(b'{"n": 2}\n')

        def log_message(self, *_args):
            pass

    gateway = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Gateway)
    threading.Thread(target=gateway.serve_forever, daemon=True).start()

    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").write_text("<html>", encoding="utf-8")
    (tmp_path / "build.json").write_text(json.dumps({"identity_headers": [], "headers": {}}), encoding="utf-8")
    monkeypatch.setattr(launcher, "WEB", tmp_path)
    port = launcher.pick_port(47_800, set())
    app = launcher.web_app({"web": port, "gateway": gateway.server_port, "engine": 1})
    web = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    running = threading.Thread(target=web.run, daemon=True)
    running.start()
    while not web.started:
        threading.Event().wait(0.02)
    try:
        with httpx.stream("POST", f"http://127.0.0.1:{port}/api/v1/oa/explain", json={}, timeout=8) as r:
            lines = r.iter_lines()
            assert json.loads(next(lines)) == {"n": 1}  # here before the second is written
            go_on.set()
            assert [json.loads(line) for line in lines] == [{"n": 2}]
    finally:
        go_on.set()
        web.should_exit = True
        running.join(10)
        gateway.shutdown()
