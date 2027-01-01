"""What the page tells an applicant to do rests on official pages. data/official_sources.json
names them, and scripts/check_official_sources.py looks whether they still say it."""

import json
import re

import pytest

from scripts import check_official_sources as sources
from tests.conftest import _REPO_ROOT

LISTED = json.loads(sources.SOURCES.read_text(encoding="utf-8"))
LETTER = _REPO_ROOT / "frontend/src/components/letter"


def test_every_official_page_the_letter_links_to_is_watched():
    options = (LETTER / "Options.jsx").read_text(encoding="utf-8")
    send = (LETTER / "Send.jsx").read_text(encoding="utf-8")
    linked = set(re.findall(r"https://www\.tipo\.gov\.tw/[\w/.-]+\.html", options))
    linked |= {f"https://www.tipo.gov.tw/tw/patents/{p}.html" for p in re.findall(r"page\('([\d-]+)'\)", send)}
    assert len(linked) >= 7
    assert linked <= {s["url"] for s in LISTED}


def test_a_rule_that_changed_and_a_page_that_is_gone_are_both_told():
    pages = {
        "same": "<p>以郵寄地<b>郵戳</b>所載日期為準。</p>".encode(),
        "changed": "<script>以郵寄地郵戳所載日期為準</script><p>以到達之日為準。</p>".encode(),
    }

    def fetch(url):
        if url not in pages:
            raise OSError("404")
        return pages[url]

    asked = [{"url": u, "says": "以郵寄地 郵戳所載日期為準", "for": u} for u in ("same", "changed", "gone")]
    assert [s["for"] for s, _why in sources.missing(asked, fetch)] == ["changed", "gone"]


@pytest.mark.parametrize("source", LISTED, ids=lambda s: s["id"])
def test_each_says_where_it_is_used_and_when_it_was_read(source):
    assert source["url"].startswith(("https://www.tipo.gov.tw/", "https://law.moj.gov.tw/"))
    assert source["for"] and source["says"] and re.fullmatch(r"20\d\d-\d\d-\d\d", source["read"])
