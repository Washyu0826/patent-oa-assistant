"""compose.onehost.yml, the installation of one organisation: what must not come loose when
somebody edits it. That the containers then behave so is asked by
scripts/check_installation.py, on the host and in CI."""

import re
from pathlib import Path

import pytest
import yaml

from backend.ai_engine import llm_client

ROOT = Path(__file__).resolve().parents[2]
FILE = (ROOT / "compose.onehost.yml").read_text(encoding="utf-8")
ONE_HOST = yaml.safe_load(FILE)
SERVICES: dict[str, dict] = ONE_HOST["services"]
SEE_NOTICES = ("gateway", "ai_engine", "reader", "ollama")
KEYS = {"JWT_SECRET", "AUDIT_HMAC_KEY", "MAPPING_ENCRYPTION_KEY", "INTERNAL_TOKEN", "METRICS_TOKEN"}


def keys_of(service: str) -> set[str]:
    """The keys a service really gets: a value taken from .env, not a placeholder."""
    given = SERVICES[service].get("environment", {})
    return {name for name in KEYS & set(given) if given[name].startswith("${")}


def test_only_the_web_server_opens_a_port():
    assert {name for name, s in SERVICES.items() if s.get("ports")} == {"web", "web-tls"}
    # Without encryption: for this computer only.
    assert SERVICES["web"]["ports"] == ["127.0.0.1:${LOCAL_PORT:-8080}:8080"]
    assert SERVICES["web-tls"]["profiles"] == ["tls"]


@pytest.mark.parametrize("service", SEE_NOTICES)
def test_what_sees_a_notice_has_no_way_out(service):
    networks = SERVICES[service]["networks"]
    assert networks and all(ONE_HOST["networks"][n].get("internal") for n in networks)
    assert "network_mode" not in SERVICES[service] and "extra_hosts" not in SERVICES[service]


def test_the_file_reader_reaches_nobody_but_the_engine():
    neighbours = {name for name, s in SERVICES.items() if set(s["networks"]) & set(SERVICES["reader"]["networks"])}
    assert neighbours == {"reader", "ai_engine"}


def test_each_service_holds_only_the_keys_it_needs():
    assert keys_of("gateway") == KEYS
    assert keys_of("ai_engine") == {"INTERNAL_TOKEN", "METRICS_TOKEN"}
    assert not any(keys_of(s) for s in ("reader", "ollama", "web", "web-tls", "fetch-model"))
    # env_file would hand the whole of .env to a service.
    assert not [name for name, s in SERVICES.items() if "env_file" in s]


def test_the_engine_and_the_reader_have_no_disk():
    assert not SERVICES["ai_engine"].get("volumes") and not SERVICES["reader"].get("volumes")


@pytest.mark.parametrize("service", sorted(set(SERVICES) - {"ollama", "fetch-model"}))
def test_our_own_services_are_locked_down(service):
    s = SERVICES[service]
    assert s["read_only"] and s["cap_drop"] == ["ALL"] and s["security_opt"] == ["no-new-privileges:true"]
    assert s["mem_limit"] and s["pids_limit"] and s["logging"]["options"]["max-size"]


def test_no_published_account_and_nobody_elses_word():
    gateway = SERVICES["gateway"]["environment"]
    assert gateway["DEMO_ACCOUNTS_ENABLED"] == gateway["DEMO_PASSWORDS_ENABLED"] == "false"
    assert gateway["OIDC_ENABLED"] == gateway["SAML_ENABLED"] == "false"
    assert gateway["TRUSTED_UPSTREAM_IPS"] == ""
    assert gateway["LLM_MODE"] == SERVICES["ai_engine"]["environment"]["LLM_MODE"] == "local"


def test_every_setting_is_one_the_program_reads():
    """A misspelt name would be ignored without a word, and the default would hold."""
    program = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "backend").rglob("*.py"))
    given = {name for s in ("gateway", "ai_engine", "caretaker") for name in SERVICES[s]["environment"]}
    assert not [name for name in given if f'"{name}"' not in program]


def test_the_engine_asks_as_many_at_once_as_the_model_server_answers():
    """More of them only wait inside the server, where nobody sees their place in the line;
    and with fewer than one place for each kind of question they push out each other's
    instructions."""
    at_once = SERVICES["ai_engine"]["environment"]["LLM_SLOTS"]
    assert at_once == SERVICES["ollama"]["environment"]["OLLAMA_NUM_PARALLEL"]
    assert int(at_once) >= len(llm_client.APPLICANT_INTENTS)


def test_the_template_and_the_file_name_the_same_settings():
    template = (ROOT / "onehost.env.example").read_text(encoding="utf-8")
    offered = set(re.findall(r"^#?([A-Z_]+)=", template, re.M)) - {"COMPOSE_FILE", "COMPOSE_PROFILES"}
    wanted = set(re.findall(r"\$\{([A-Z_]+)", FILE))
    assert offered <= wanted
    # What stops the start when it is missing has to be in the template, and empty there.
    needed = set(re.findall(r"\$\{([A-Z_]+):\?", FILE))
    assert needed == KEYS and all(re.search(rf"^{name}=$", template, re.M) for name in needed)


def test_the_web_server_asks_for_the_gateways_address_again():
    """With the name written into proxy_pass nginx asks once: after an update the gateway had
    another address, and every visitor got a 502 until nginx was restarted (2027-01-01)."""
    server = (ROOT / "frontend/docker/default.conf.template").read_text(encoding="utf-8")
    assert re.search(r"resolver 127\.0\.0\.11 valid=\d+s;", server)
    assert re.findall(r"proxy_pass (\S+);", server) == ["$gateway"]
