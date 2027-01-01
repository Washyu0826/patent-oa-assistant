"""What counts as a citation in a text a model wrote: publication numbers, statutes, case
law, and the references of our own prompts. Whatever is found here has to have a source, or
it is taken out (Q14). Standard library only: ``source_check`` also runs in a browser."""

from __future__ import annotations

import re

_CITATION_PATTERNS = [
    re.compile(r"\[GROUNDED_REF_\d+\]"),
    re.compile(r"§\s?\d+(?:\.\d+)*"),
    re.compile(r"\bUS\s?\d{6,8}[A-Z]?\d?\b"),
    re.compile(r"\bTW\s?\d{6,9}[A-Z]?\b"),  # TW 公開號可達 9 碼，如 TW209900000A
    re.compile(r"\bEP\s?\d{6,8}\b"),
    re.compile(r"專利法第\d+條(?:第\d+項)?"),  # TW: 專利法第26條第2項
    re.compile(r"35\s?U\.?S\.?C\.?\s?§\s?\d+"),  # US: 35 U.S.C. § 103
    # US case-law reporter citation, e.g. "999 F.3d 1234", "550 U.S. 398".
    # Case names are the classic LLM fabrication ("Smith v. Jones, 999 F.3d
    # 1234") — there is no grounded slot for them, so capturing the reporter
    # cite lets the hard wall strip the fabrication. Statutes (35 U.S.C. § N)
    # are matched by the line above and whitelisted; bare reporters are not.
    re.compile(r"\b\d{1,3}\s+(?:F\.\s?(?:2d|3d|4th)|U\.\s?S\.|S\.\s?Ct\.)\s+\d{1,4}\b"),
    # Further patent / publication number families an LLM fabricates. None has
    # a grounded slot unless it matches a grounded hit's patent_no (see
    # _matches_grounded_patent), so an unmatched one is stripped.
    re.compile(r"\bUS\s?\d{4}/\d{7}\s?[AB]\d\b"),  # US 2019/0123456 A1
    re.compile(r"\bUS\s?\d{11}\s?[AB]\d\b"),  # US20190123456A1
    re.compile(r"\bU\.\s?S\.\s?Pat(?:ent)?\.?\s?No\.?\s?\d{1,2},?\d{3},?\d{3}\b"),
    re.compile(r"\bCN\s?\d{9,13}(?:\.\d)?\s?[A-Z]?\b"),
    re.compile(r"\bJP\s?(?:\d{4}-\d{6}|\d{7,10})\s?[A-Z]?\d?\b"),
    re.compile(r"\bWO\s?\d{4}/\d{6}\s?(?:A\d)?\b"),
    re.compile(r"\bKR\s?(?:\d{2}-\d{4}-\d{7}|\d{7,13})\s?[A-Z]?\d?\b"),
    re.compile(r"\bEP\s?\d{6,8}\s?[AB]\d\b"),  # EP 3123456 A1 (kind code)
    # Case names without a reporter cite ("KSR v. Teleflex", "In re Fisher").
    re.compile(r"\bIn re [A-Z][A-Za-z'\-]+"),
    re.compile(r"\b[A-Z][A-Za-z'\-]+(?: [A-Z][A-Za-z'\-]+)? v\. [A-Z][A-Za-z'\-]+"),
]


def extract_citations(text: str) -> list[str]:
    """Every citation in ``text``, once each."""
    return list(dict.fromkeys(found for pattern in _CITATION_PATTERNS for found in pattern.findall(text)))
