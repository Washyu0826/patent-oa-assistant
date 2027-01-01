"""One version number, wherever it is written."""

import json
import tomllib
from pathlib import Path

from backend import __version__

ROOT = Path(__file__).resolve().parents[2]


def test_there_is_one_version_number():
    assert tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"] == __version__
    for name in ("package.json", "package-lock.json"):
        assert json.loads((ROOT / "frontend" / name).read_text(encoding="utf-8"))["version"] == __version__


def test_the_service_says_which_version_it_is(gateway_client):
    assert gateway_client.get("/v1/health").json()["version"] == __version__
