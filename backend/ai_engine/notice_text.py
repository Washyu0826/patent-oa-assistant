"""What rules read in a notice from TIPO: its paragraphs, the objections in them, and the
claims, articles, documents and figures each one names.

No model and no judgement: a thing is printed in the paragraph or it is not. The page
shows these facts as they are, and ``explain`` holds every sentence of the model against
them. Which kind of letter it is and which period it sets is read in ``tw_notice``.

The wording covered is that of real notices as published judgments quote them, for
example 「依據引證1揭示內容，本案請求項1-10不符合專利法第22條第2項之規定」 over a list of
points that takes the claims one by one.
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, replace

from backend.ai_engine import tw_notice

Span = tuple[int, int]

# ---------------------------------------------------------------------------
# Locating a passage
# ---------------------------------------------------------------------------

# A pointer shorter than this matches half the notice ("專利法", "請求項 1").
_MIN_QUOTE_CHARS = 10
_QUOTE_MARKS = dict.fromkeys(map(ord, "「」『』“”‘’\"'〝〞"), '"')
_DASHES = dict.fromkeys(map(ord, "~～〜∼"), "~")


def _fold_char(ch: str) -> str:
    """Width/quote-style folding for comparison only (never for display)."""
    folded = unicodedata.normalize("NFKC", ch).translate(_QUOTE_MARKS).translate(_DASHES)
    return "".join(c for c in folded if not c.isspace())


def fold(text: str) -> str:
    return "".join(_fold_char(c) for c in text or "")


def joined(text: str) -> str:
    """Without the line breaks of the printed page, which text copied out of a PDF has in
    the middle of its words (「不予專⏎利理由」)."""
    out: list[str] = []
    for line in text.splitlines():
        if line := line.strip():
            if out and out[-1][-1].isdigit() and line[0].isdigit():
                out.append(" ")
            out.append(line)
    return "".join(out)


_CN_DIGIT = {"〇": 0, "零": 0, "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_UNIT = {"十": 10, "百": 100, "千": 1000}
_CN_NUMBER = "[〇零一二兩三四五六七八九十百千]{1,7}"
_CN_ARTICLE_RE = re.compile(rf"(?<=第)\s?({_CN_NUMBER})\s?(?=[條項款])")


def cn_int(token: str) -> int | None:
    """「四十五」 → 45. None for a run that is not one number (「三三」)."""
    total = digit = 0
    seen_digit = False
    for ch in token:
        if ch in _CN_UNIT:
            total += (digit if seen_digit else 1) * _CN_UNIT[ch]
            digit, seen_digit = 0, False
        elif seen_digit and digit:
            return None
        else:
            digit, seen_digit = _CN_DIGIT[ch], True
    return total + digit


# 「第 3 項在導軌上加設刻度」, 「故第 1、2、14 項不具新穎性」: some examiners leave out the word 請求項. Not
# 「第 26 條第 1 項及第 2 項」, 「申請專利範圍第 1 項」, which has a word for it, 「第 1 項前段」 or 「第 2 項理由」.
_UNNAMED_CLAIMS_RE = re.compile(
    r"(?<![條款圍項])(?<![條款圍項]\s)(?<!條[之的])(?<![款項][、,，及與和或至])(?<![款項][、,，及與和或至]\s)(?<!說明)"
    r"第(?=\s{0,3}\d{1,3}(?:\s{0,3}項?\s{0,3}[、,，及與和或~～至到\-]\s{0,3}第?\s{0,3}\d{1,3}){0,30}\s{0,3}項"
    r"(?!\s?第\s?\d|[前後][、段]|但書|各款|[之的]?(?:理由|事由|缺失|意見|規定|情[事形]|問題)))"
)


def flat(text: str) -> str:
    """``joined``, and width-normalised: for reading by rules, not for display. A semicolon
    stays 「；」, where every rule ends a clause, 「第二十六條第二項」 is 第26條第2項, and a claim is
    called one."""
    said = joined(unicodedata.normalize("NFKC", text)).replace(";", "；")
    said = _CN_ARTICLE_RE.sub(lambda m: m[0] if (n := cn_int(m[1])) is None else str(n), said)
    return _UNNAMED_CLAIMS_RE.sub("請求項第", said)


class NoticeIndex:
    """The notice folded for matching, with a map back to the original text."""

    def __init__(self, text: str):
        self.text = text
        chars: list[str] = []
        origin: list[int] = []
        for i, ch in enumerate(text):
            for c in _fold_char(ch):
                chars.append(c)
                origin.append(i)
        self.folded = "".join(chars)
        self._origin = origin

    def locate(
        self, passage: str, within: Span | None = None, at_least: int = _MIN_QUOTE_CHARS
    ) -> Span | None:
        """(start, end) of ``passage`` in the ORIGINAL text, or None. ``within``: only
        there. The same words can stand under two objections."""
        needle = fold(passage)
        if len(needle) < at_least:
            return None
        lo, hi = (bisect_left(self._origin, at) for at in within or (0, len(self.text)))
        at = self.folded.find(needle, lo, hi)
        if at < 0:
            return None
        return self._origin[at], self._origin[at + len(needle) - 1] + 1

    def contains(self, fragment: str) -> bool:
        needle = fold(fragment)
        return bool(needle) and needle in self.folded


# ---------------------------------------------------------------------------
# Paragraphs
# ---------------------------------------------------------------------------

_NUMERALS = "一二三四五六七八九十"
_FORMAL = "壹貳參叁肆伍陸柒捌玖拾"
_STEMS = "甲乙丙丁戊己庚辛壬癸"
# "(二) 本案請求項 …" / "二、本案…" / "㈡本案…", under "參、審查意見" or a title like
# 「【不具新穎性】」. PDF text can read "( 二)". Missing a head merges two paragraphs, and an
# objection merged with "其餘請求項未發現不予專利理由" would not be read as one.
_MARK = (
    rf"(?:(?P<part>[{_FORMAL}]{{1,3}}[ 　]?、)|(?P<main>[{_NUMERALS}]{{1,3}}[ 　]?、)"
    rf"|(?P<sub>[（(][ 　]?[{_NUMERALS}]{{1,3}}[ 　]?[)）]|[㈠-㈩])|(?P<title>【(?!\s?\d)[^】\n]{{1,24}}】)"
    rf"|(?P<stem>[{_STEMS}][ 　]?、(?![{_STEMS}])))"
)
_MARK_ONLY = re.sub(r"[?]P<[a-z]+>", "?:", _MARK)
_PARAGRAPH_HEAD_RE = re.compile(rf"(?m)^[ \t　]*{_MARK}")
_DEPTH = {"part": 1, "main": 2, "sub": 3}


def _width(line: str) -> float:
    """In full-width characters; a digit or a Latin letter is half of one."""
    return 999.0 if len(line) > 200 else sum(1 if unicodedata.east_asian_width(c) in "FWA" else 0.5 for c in line)


def _wraps(text: str, at: int) -> bool:
    """Whether the edge of the page made the line break at ``at``, as in text copied out of a PDF:
    「…；請求項 14 為具有⏎請求項 1 退除機構之移液器」. What the next line begins with, a claim or a
    number, then opens nothing. On such a page no line is wider, and others are as wide."""
    start = text.rfind("\n", 0, at) + 1
    line = text[start:at].strip()
    if text[at : at + 1] != "\n" or not line or line[-1] in "。；;：:】":
        return False
    if line[-1] in "，,、":
        return True
    width, others, lo, hi = _width(line), [], start - 1, at
    if not 24 <= width <= 60:
        return False
    for _ in range(6):
        if lo > 0:
            hi_, lo = lo, text.rfind("\n", 0, lo)
            others.append(text[lo + 1 : hi_].strip())
        if 0 <= hi < len(text):
            lo_, hi = hi, text.find("\n", hi + 1)
            others.append(text[lo_ + 1 : hi if hi >= 0 else len(text)].strip())
    as_wide = [o for o in others if o and abs(_width(o) - width) <= 3 and o[-1] not in "。；;：:】"]
    return len(as_wide) > 1 and all(_width(o) <= width + 3 for o in others)


def _begins_line(text: str, at: int) -> bool:
    """``at`` stands right after a line break: one of the notice, not of the page?"""
    return not at or text[at - 1] != "\n" or not _wraps(text, at - 1)


def _first_line(text: str, span: Span) -> str:
    """The line a paragraph opens with, whole where the page broke it."""
    start = span[0] + len(text[slice(*span)]) - len(text[slice(*span)].lstrip())
    end = text.find("\n", start, span[1])
    while end >= 0 and _wraps(text, end):
        end = text.find("\n", end + 1, span[1])
    return joined(text[start : end if end >= 0 else span[1]])
# 「關於充電」, 「關於請求項 16、17」, 「■逐項說明」: a short line of its own without a number, after a full
# stop or an empty line. Not 「請求項 1、4　不具新穎性」 nor 「申請案號　209904419」. Under a bullet it may
# have numbers in it: 「◆與引證案 1 相同之部分」.
_BULLET = "[■-◿※★☆]"
_PLAIN_TITLE = (
    rf"(?:{_BULLET}[ 　]?)?(?:(?:關於|有關|針對|就)(?:請求項|第(?=\s?\d))[\d、至及與~～\- ]{{1,20}}項?(?:之?部分)?"
    r"|(?=[㐀-鿿])[^。；;：:，,！？!?「」（）()\d\n]{2,20})"
    rf"|{_BULLET}[ 　]?(?!請求項)(?=[㐀-鿿])[^。；;：:，,！？!?「」（）()\n]{{2,24}}"
)
_PLAIN_TITLE_RE = re.compile(
    rf"(?m)(?:(?<=\n\n)|(?<=[。：:]\n)|(?<=\n)(?=[ \t　]*{_BULLET}))[ \t　]*(?:{_PLAIN_TITLE})(?=[ \t　]*\n)"
)


# 「4.1　配方。」 under 「4　與引證文件之比較」.
_DECIMAL_RE = re.compile(r"(?m)^[ \t　]*(\d{1,2}(?:[.．]\d{1,2}){0,2})[.．]?[ \t　]+(?=[^\W\d_])")


def _decimals(text: str) -> dict[int, int]:
    """Where a paragraph with such a number starts, and how deep it stands. A line can begin with a
    measured number too: these are the ones that follow each other, 4.1 after 4 and 4.2 after 4.1."""
    out: dict[int, int] = {}
    last: tuple[int, ...] = ()
    for m in _DECIMAL_RE.finditer(text):
        if not _begins_line(text, m.start()):
            continue
        number = tuple(map(int, re.split("[.．]", m[1])))
        after = [(*last[:n], last[n] + 1) for n in range(len(last))] if last else [(1,)]
        if number in (*after, (*last, 1), (*(last or (1,)), 1)) and not _FIGURE_RE.match(text, m.start(1)):
            out[m.start()], last = len(number), number
    return out if max(out.values(), default=0) > 1 else {}


def paragraphs(text: str) -> list[Span]:
    """(start, end) of every paragraph under a number or a title, the opening block included."""
    heads = [m.start() for rx in (_PARAGRAPH_HEAD_RE, _PLAIN_TITLE_RE) for m in rx.finditer(text)]
    heads += _decimals(text)
    edges = sorted({0, *(at for at in heads if _begins_line(text, at)), len(text)})
    return [(a, b) for a, b in zip(edges, edges[1:], strict=False) if text[a:b].strip()]


def _outline(text: str) -> list[tuple[Span, float]]:
    """The paragraphs, each with its depth: 壹、 over 一、 over (一). A 【title】 stands under
    whatever was numbered before it, and so do 甲、 乙、, unless they come first."""
    out: list[tuple[Span, float]] = []
    numbered_last, stems = 0.0, None
    decimals = _decimals(text)
    for span in paragraphs(text):
        head = _PARAGRAPH_HEAD_RE.match(text, span[0])
        kind = head.lastgroup if head else None
        if kind == "stem":
            stems = stems or numbered_last + 0.25
            numbered_last = stems
        elif kind in _DEPTH:
            numbered_last = _DEPTH[kind]
        elif span[0] in decimals:
            numbered_last = decimals[span[0]]
        titled = kind == "title" or (not head and _PLAIN_TITLE_RE.match(text, span[0]))
        out.append((span, numbered_last + (0.5 if titled else 0)))
    return out


def paragraph_around(text: str, start: int, end: int) -> str:
    """The numbered paragraph(s) of the notice that contain ``text[start:end]``."""
    touching = [(a, b) for a, b in paragraphs(text) if a < end and b > start]
    return text[touching[0][0] : touching[-1][1]] if touching else text


ITEM = r"(?:[（(]?\d{1,2}[)）.．、](?!\d)|[①-⑳⑴-⒇⒈-⒛])"  # 「1.」, 「(2)」, 「③」
_SENTENCE_END_RE = re.compile(rf"[。；;]|(?:\n|[：:])(?=[ \t　]{{0,20}}(?:{ITEM}|請求項|申請專利範圍第))|[：:](?=[ \t　]*\n)")
# 「四、進步性」 on a line of its own, or before a colon.
# A longer one ends with the article: 「甲、請求項 5 之修正超出申請時所揭露之範圍（專利法第 43 條第 2 項）」.
_TITLE_WORDS = r"(?:[^。；;：:，,\n]{0,30}(?=\n)|[^。；;：:，,\n]{31,60}(?:[)）]|規定)(?=\n))"
_TITLE_LINE_RE = re.compile(rf"(?m)^[ \t　]*{_MARK}{_TITLE_WORDS}")
_TITLE_RE = re.compile(rf"[ \t　]*(?:{_MARK}(?:{_TITLE_WORDS}|[^。；;：:，,\n]{{0,30}}[：:])|(?:{_PLAIN_TITLE})(?=[ \t　]*\n))")


# 「請求項 3 記載「該固定件」；請求項 5 記載「該彈性件」，前文均未曾提及」: one sentence. What is said
# of them comes after the last.
_LISTS_RE = re.compile(
    r"(?:請求項|第(?=\s?\d))(?:(?![不未無缺])[^「」。；;，,\n]){1,24}「[^「」\n]{1,300}」(?:等語|[者等])?[；;]\s*$"
)
_LISTS_ON_RE = re.compile(r"\s*(?:以及|[及與或暨])?\s*(?:請求項\s?\d|第\s?\d{1,3}\s?項)")


# 「不具新穎性：請求項 1、3」, a row of a table: too short to be a line broken by the edge of the page.
_ROW_LINE_RE = re.compile(r"(?m)^[ \t　]*(?:請求項|專利法第|第\s?\d{1,3}\s?[條項、至]|不[具符明])[^。；\n]{2,24}(?=\n)")
_ENDS = (_SENTENCE_END_RE, _TITLE_LINE_RE, _PLAIN_TITLE_RE, _ROW_LINE_RE)
# 「請求項　審查結果　專利法條文」 over 「1、2、13　不具新穎性　第22條第1項第1款」.
_TABLE_RE = re.compile(
    r"(?m)^[ \t　]*請求項(?:次|號)?[ \t　]+[㐀-鿿][^。；\d\n]{0,80}\n"
    r"(?P<rows>(?:[ \t　]*(?:第\s?)?\d{1,3}(?:[ ]?[、,，~～\-–至及][ ]?\d{1,3}){0,40}項?[ \t　]+[㐀-鿿][^。；\n]{0,120}(?:\n|\Z))+)"
)


def _table_rows(text: str, span: Span) -> list[Span]:
    """The lines of such a table, each of them a sentence."""
    tables = _TABLE_RE.finditer(text, *span)
    return [m.span() for table in tables for m in re.compile(r"\S[^\n]*(?<=\S)").finditer(text, *table.span("rows"))]


def _row_said(text: str, row: Span) -> str:
    """A line of a table with the words its heading stands for, and without the empty cells."""
    said = re.sub(r"\s(?:無|[-—–/])(?=\s|$)", "", flat(text[slice(*row)]))
    return re.sub(r"(?<!專利法)(?=第\s?\d+\s?條)", "專利法", f"請求項{said}")


def sentences(text: str, span: Span) -> list[Span]:
    """What a question to the model numbers, so that it can answer with a number: whoever
    does not copy a sentence cannot change it, and is done sooner."""
    out, at = [], span[0]
    found = [m for rx in _ENDS for m in rx.finditer(text, *span)]
    ends = {m.end() for m in found if _begins_line(text, m.end() if m[0] == "\n" else m.start()) and not _wraps(text, m.end())}
    ends |= {at for row in _table_rows(text, span) for at in row}
    for end in sorted({*ends, span[1]}):
        body = text[at:end]
        if end < span[1] and _LISTS_RE.search(body) and _LISTS_ON_RE.match(text, end):
            continue
        if body.strip():
            start = at + len(body) - len(body.lstrip())
            out.append((start, start + len(body.strip())))
        at = end
    return out


def is_title(text: str, start: int, end: int) -> bool:
    """「丙、請求項 9 不明確（專利法第 26 條第 2 項）」 on a line of its own."""
    title = _TITLE_RE.match(text, start)
    return bool(title) and title.end() >= end and text[end - 1] not in "：:"


def numbered(lines: list[str], heading: str = "") -> str:
    """Sentences as the model gets them, under the heading nobody can point at. Without a label
    of its own the model counts the heading as the first."""
    rows = [f"[{n}] {line}" for n, line in enumerate(lines, 1)]
    return "\n".join([f"[標題] {heading}", *rows] if heading else rows)


# ---------------------------------------------------------------------------
# Claims, articles, documents and figures
# ---------------------------------------------------------------------------

_AND = "、,，及和與或"
_TO = "~～〜∼\\-‐–—−－至到"

# Bounded on purpose: every number is delimited and a separator is mandatory
# between two of them, so a long digit run in an untrusted notice has exactly
# one parse (the obvious nested-quantifier version backtracks exponentially).
# 「請求項 1、2 個元件」 names one claim, and 「附屬項⏎2. 請求項…」 none. 「請求項 1…其中」 is
# 「1...」 once it is folded.
_ONE_CLAIM = r"第?\s{0,3}\d{1,3}(?!\d|[.．](?![.．])|\s{0,3}[條款個年])\s{0,3}項?"
# 「請求項 4 至請求項 10」 is a range too, 「請求項 5 與請求項 1 之差異」 is about one of them.
_AGAIN = rf"(?:[、及或{_TO}]|[與和](?![^，,。；]{{0,20}}?(?:差|不同|相同|相較|比較|區別|結合)))\s{{0,3}}請求項"
_CLAIMS = _ONE_CLAIM + rf"(?:\s{{0,3}}(?:{_AGAIN}|以及|[{_AND}{_TO}])\s{{0,3}}" + _ONE_CLAIM + ")*"
# "申請專利範圍第 1 至 3 項" is the older way TIPO writes the same thing.
_CLAIM_LIST_RE = re.compile(r"(?:請求項|申請專利範圍|獨立項|附屬項)\s{0,3}(?P<claims>" + _CLAIMS + ")")
_RANGE_RE = re.compile(rf"(?<!\d)(\d{{1,3}})\s{{0,3}}項?\s{{0,3}}[{_TO}]\s{{0,3}}(?:請求項|第)?\s{{0,3}}(\d{{1,3}})(?!\d)")
# 「其請求項共計 5 項」, 「申請專利範圍（共14項，…）」, 「計有 12 項請求項」, 「共7項，其中請求項1為獨立項」,
# 「申請專利範圍，計14項」, 「共有十二項請求項」
_TOTAL_CLAIMS_RE = re.compile(
    rf"(?:請求項|申請專利範圍)(?:修正本)?\s{{0,3}}[(（，,]?\s{{0,3}}總?[共計](?:計|有)?\s{{0,3}}(\d{{1,3}}|{_CN_NUMBER})\s{{0,3}}項"
    rf"|[共計](?:計|有)?\s{{0,3}}(\d{{1,3}}|{_CN_NUMBER})\s{{0,3}}項(?=(?:[，,]\s?其中)?(?:請求|獨立)項)(?!請求項[^。；，,]{{0,10}}[不未無])"
    rf"|(?:本案|本件|本申請案?|申請專利範圍)[共計]?(?:計|有)?\s{{0,3}}(\d{{1,3}}|{_CN_NUMBER})\s{{0,3}}[個項](?=請求項)(?!請求項[^。；，,]{{0,10}}[不未無])"
)
# 「本次審查對象為該修正本之請求項 1 至 13」, where nobody counts them.
_EXAMINED_CLAIMS_RE = re.compile(
    rf"審查(?:之)?(?:對象|範圍|標的|基礎)[^。；]{{0,40}}?請求項\s{{0,3}}1\s{{0,3}}[{_TO}]\s{{0,3}}(\d{{1,3}})(?!\d)"
)
_ALL_CLAIMS_RE = re.compile(r"(?:全部|所有|各)(?:之)?請求項[^。；]{0,12}?(?:不符|不具|不明確|違反)")
# 「計16項，請求項 1（方法）及 11（系統）為獨立項，其餘為附屬項。」 says what claims there are, and nothing of them.
_WHAT_THERE_IS_RE = re.compile(
    r"(?<![^。；])(?=[^。；]*獨立(?:請求)?項)(?=[^。；]*(?:附屬(?:請求)?項|依附|[共計][^。；，,]{0,6}項))[^。；]+"
)


def _numbers(run: str) -> set[int]:
    """「1 至 3、5」 → {1, 2, 3, 5}."""
    out = {int(n) for n in re.findall(r"\d{1,3}", run)}
    for a, b in _RANGE_RE.findall(run):
        lo, hi = int(a), int(b)
        if lo <= hi <= lo + 300:
            out.update(range(lo, hi + 1))
    return out


def claims_in(text: str) -> set[int]:
    """Every claim number written after 「請求項」, ranges expanded."""
    return set().union(*(_numbers(m["claims"]) for m in _CLAIM_LIST_RE.finditer(flat(text))))


def total_claims(text: str) -> int | None:
    said = flat(text)
    if m := _TOTAL_CLAIMS_RE.search(said):
        return _count(m[1] or m[2] or m[3]) or None
    return int(m[1]) if (m := _EXAMINED_CLAIMS_RE.search(said)) else None


# 「第26條第1、4項」 and 「第22條第1項第1款及第2項」 are two paragraphs each. What follows
# 「及第」 may be another article (「第22條第2項及第26條第2項」), so the run must end in 項.
_PARAGRAPH_RUN = (
    r"第\s{0,3}\d{1,2}(?:\s{0,3}(?:項(?:\s{0,3}第\s{0,3}\d{1,2}\s{0,3}款)?\s{0,3})?"
    rf"[{_AND}至]\s{{0,3}}第?\s{{0,3}}\d{{1,2}}){{0,9}}\s{{0,3}}項"
)


def _article(number: str, sub: str, paras: str) -> str:
    return rf"第\s{{0,3}}{number}\s{{0,3}}條(?:\s{{0,3}}之\s{{0,3}}{sub})?(?:\s{{0,3}}{paras})?"


_ARTICLE_RE = re.compile(_article(r"(\d{1,3})", r"(\d{1,2})", f"({_PARAGRAPH_RUN})"))
_ANY_ARTICLE = _article(r"\d{1,3}", r"\d{1,2}", _PARAGRAPH_RUN)
_CLAUSE_NO_RE = re.compile(r"第\s{0,3}\d{1,2}\s{0,3}款")
_ACT = r"(?:專利法|同法|本法)"
# 「不符專利法第 22 條第 2 項及第 26 條第 2 項」: what an objection rests on, not what it mentions.
_CLAUSE = r"(?:\s{0,3}第\s{0,3}\d{1,2}\s{0,3}款)?"
_ARTICLES = rf"{_ANY_ARTICLE}{_CLAUSE}(?:\s{{0,3}}[{_AND}]\s{{0,3}}{_ACT}?\s{{0,3}}{_ANY_ARTICLE}{_CLAUSE}){{0,9}}"
_OBJECTED_LAW_RE = re.compile(rf"(?:不符|不合|違反|有違)[^。；]{{0,8}}?{_ACT}\s{{0,3}}({_ARTICLES})")
_PATENT_ACT_RE = re.compile(rf"專利法\s{{0,3}}({_ARTICLES})")
_PROCEDURE = {"46"}  # 「依專利法第 46 條…核駁」 says what happens, not what is wrong
# 「爰依專利法第 43 條第 4 項規定，發給最後通知」: so does this, and another sentence may object with the same article.
_SENT_UNDER_RE = re.compile(rf"依{_ACT}\s{{0,3}}{_ARTICLES}之?規定[，,]?[^。；，,]{{0,8}}(?:發|核|通知)[^。；，,]{{0,8}}最後通知")

Article = tuple[str, str, str]  # 條, 之, 項


def _article_list(text: str) -> list[Article]:
    out: list[Article] = []
    for article, sub, run in _ARTICLE_RE.findall(flat(text)):
        paras = sorted(_numbers(_CLAUSE_NO_RE.sub("", run)))
        out += [(article, sub, str(p)) for p in paras] or [(article, sub, "")]
    return out


def articles_in(text: str) -> set[Article]:
    return set(_article_list(text))


def _laws(text: str) -> list[Article]:
    """The articles an objection rests on, in the order they are given."""
    text = _SENT_UNDER_RE.sub("", flat(text))
    runs = _OBJECTED_LAW_RE.findall(text) or _PATENT_ACT_RE.findall(text)
    return list(dict.fromkeys(a for run in runs for a in _article_list(run) if a[0] not in _PROCEDURE))


def _law_name(article: Article) -> str:
    number, sub, para = article
    return f"專利法第{number}條" + (f"之{sub}" if sub else "") + (f"第{para}項" if para else "")


def laws_in(text: str) -> list[str]:
    """The same by name: 「專利法第22條第2項」."""
    return list(map(_law_name, _laws(text)))


# The kinds of reason an article stands for: what the page explains the term with. 26(2) asks
# for two things, clear claims and claims the description supports; the words tell which one.
_GROUNDS = {
    ("22", "1"): ("novelty",),
    ("22", "2"): ("inventive_step",),
    ("23", ""): ("novelty",),
    ("26", "1"): ("support",),
    ("26", "2"): ("clarity", "support"),
    ("33", ""): ("unity",),
    ("33", "1"): ("unity",),
    ("33", "2"): ("unity",),
    ("43", "2"): ("new_matter",),
}
# A negation, and what the claim has to be or to have: 「不具進步性」, 「難謂具有進步性」, 「並不清楚」.
_NOT = (
    r"(?:[不未無非欠缺](?:具有?|備|能|可|得|足|法|有|合|夠|臻|盡|甚|缺|乏|認為?|謂|以|記載){0,3}其?"
    r"|難[謂以認](?!認?定)[^，,。；不未無]{0,8}?)"
)
_NOT_NEW = rf"{_NOT}新穎性|喪失新穎性"
_TOO_EASY = rf"{_NOT}(?:新穎性[、及與或])?進步性"
# 「引證 1 雖未明確指出…」 is about a document, 「難謂明確且充分揭露」 about the description.
_UNCLEAR = (
    rf"{_NOT}(?:明確|明瞭|清楚|簡潔)(?!且充分)(?=[，,。；：:、」』()者而之且]|$|界定|限定|定義)|語[意義]不[清明]|不知[何所][指所謂]"
)
_NOT_DISCLOSED = rf"{_NOT}明確且充分揭露"
_UNSUPPORTED = (
    r"[不未無非難](?:能|得|法|以|足)?(?:獲|受|經|為|由|被|見|有|得到?)[^，,。；]{0,12}?支持"
    r"|[不未無難](?:能|得|法|以|足以)?支持[^，,。；]{0,8}?(?:請求項|範圍)|超出[^，,。；]{0,14}支持"
)
_NOT_ENABLED = rf"{_NOT}據以實[現施]"
# Nearly every notice ends with 「修正不得超出申請時…所揭露之範圍」: that objects to nothing.
_NEW_MATTER = r"(?<![得未不否無免])(?:引[進入]新事項|超出[^，,。；]{0,12}申請時[^。；]{0,30}?揭露之?範圍)"
# 「非屬一個廣義發明概念，不具發明單一性」: several inventions in one application.
_NOT_ONE = rf"{_NOT}(?:發明)?單一性|(?:[不未非]|難[謂認])屬?於?同?一?個?廣義(?:之)?發明概念"
_FAILS = rf"{_NOT_NEW}|{_TOO_EASY}|{_UNCLEAR}|{_NOT_DISCLOSED}|{_UNSUPPORTED}|{_NOT_ENABLED}|{_NOT_ONE}"
_GROUND_WORDS = {
    "novelty": re.compile(_NOT_NEW),
    "inventive_step": re.compile(rf"{_TOO_EASY}|輕易(?:完成|思及|推[知導]|聯想)"),
    "clarity": re.compile(rf"{_UNCLEAR}|先行詞"),
    "support": re.compile(rf"{_UNSUPPORTED}|據以實[現施]|{_NOT_DISCLOSED}"),
    "unity": re.compile(_NOT_ONE),
    "new_matter": re.compile(_NEW_MATTER),
}


def grounds_in(text: str, around: str | None = None) -> list[str]:
    """The reasons of ``text``, read off its articles or, where they do not say, the words of
    ``text`` or what stands ``around`` it. Empty if neither does."""
    words = flat(text if around is None else around)
    said = [name for name, rx in _GROUND_WORDS.items() if rx.search(words)]
    found: list[str] = []
    for number, _sub, para in _article_list(text):
        kinds = _GROUNDS.get((number, para), () if (number, para) in (("22", ""), ("26", "")) else ("other",))
        found += [k for k in kinds if k in said] or kinds[:1]
    return list(dict.fromkeys(found or said))


_PUBLICATION_NO_RE = re.compile(r"(?<![A-Za-z0-9])[A-Z]{1,3}[- ]?\d{5,}[A-Z]?\d?(?![A-Za-z0-9])")
_DOCUMENT_WORD = r"(?:引證|證據)(?:文件|文獻|資料|案)?"
# A recognised text can have 「引證 l」 for 「引證 1」, and so do printed ones.
_ONE_DOCUMENT = rf"(?:\d{{1,2}}(?!\d)|[lI|](?![A-Za-z0-9])|[{_NUMERALS}]{{1,3}})"
_DOCUMENTS = (
    _ONE_DOCUMENT + rf"(?:\s{{0,2}}[{_AND}{_TO}]\s{{0,2}}(?:{_DOCUMENT_WORD}\s{{0,2}})?" + _ONE_DOCUMENT + ")*"
)
_DOCUMENT_LIST_RE = re.compile(rf"{_DOCUMENT_WORD}\s{{0,2}}({_DOCUMENTS})")


def _document_numbers(run: str) -> set[int]:
    """「一至三」, 「1、引證3」 → numbers."""
    digits = re.sub(f"[{_NUMERALS}]+", lambda m: str(cn_int(m[0]) or ""), run)
    return _numbers(re.sub("[lI|]", "1", re.sub(_DOCUMENT_WORD, "", digits)))


def publications_in(text: str) -> list[str]:
    return list(dict.fromkeys(_PUBLICATION_NO_RE.findall(flat(text))))


def document_mentions(text: str, names: list[str] | None = None) -> list[tuple[int, int, set[int]]]:
    """``(start, end, numbers)`` wherever ``text`` (already ``flat``) names cited documents:
    「引證 1、2」, or one of ``names`` by its place in the list."""
    if names:
        return [
            (m.start(), m.end(), {names.index(m[0]) + 1}) for m in _PUBLICATION_NO_RE.finditer(text) if m[0] in names
        ]
    return [(m.start(), m.end(), _document_numbers(m[1])) for m in _DOCUMENT_LIST_RE.finditer(text)]


def documents_in(text: str) -> set[int]:
    """The cited documents a paragraph names, by their number in the notice
    (「引證1」, 「引證一至三」). Without such labels they are counted: a reader calls the
    first publication number the first document."""
    labelled = set().union(*(_document_numbers(run) for run in _DOCUMENT_LIST_RE.findall(flat(text))))
    return labelled or set(range(1, len(publications_in(text)) + 1))


def last_label(text: str) -> int | None:
    """The number of the last 「引證一」 in ``text``: whose publication number comes next."""
    runs = _DOCUMENT_LIST_RE.findall(text)
    return max(_document_numbers(runs[-1]), default=None) if runs else None


# What is measured in a claim, however the unit is written.
_MEASURES = {
    "秒": "秒鐘?|s(?![A-Za-z])",
    "分鐘": "分鐘|min(?![A-Za-z])",
    "小時": "小時|hr?(?![A-Za-z])",
    "奈米": "奈米|nm(?![A-Za-z])",
    "微米": "微米|[μu]m(?![A-Za-z])",
    "公釐": "公[釐厘]|毫米|mm(?![A-Za-z])",
    "公分": "公分|[厘釐]米|cm(?![A-Za-z])",
    "公尺": "公尺|米|m(?![A-Za-z])",
    "公里": "公里|km(?![A-Za-z])",
    "毫克": "毫克|mg(?![A-Za-z])",
    "公斤": "公斤|kg(?![A-Za-z])",
    "公克": "公?克(?!服)|g(?![A-Za-z])",
    "毫升": "毫升|m[lL](?![A-Za-z])",
    "公升": "公升",
    "度": "度(?!量)|°C?",
    "瓦": "瓦特?|W(?![A-Za-z])",
    "伏特": "伏特?|V(?![A-Za-z])",
    "毫安培": "毫安培?|mA(?![A-Za-z])",
    "分貝": "分貝|dB",
    "千帕": "千帕|kPa",
    "百萬帕": "百萬帕|MPa",
    "巴": "巴(?![士掌])",
    "安培": "安培",
    "流明": "流明|lm(?![A-Za-z])",
    "勒克斯": "勒克斯|lux",
    "ppm": "ppm",
    "rpm": "rpm",
    "赫茲": "赫茲?|Hz",
    "倍": "倍",
    "次": "次(?![序元要])",
    "重量%": r"(?:重量|質量|wt\.?)\s?(?:%|百分比)",
    "體積%": r"(?:體積|vol\.?)\s?(?:%|百分比)",
    "莫耳%": r"(?:莫耳|mol\.?)\s?(?:%|百分比)",
    "重量份": "(?:重量|質量)份",
    "體積份": "體積份",
    "%": "%",
}
_MEASURE_RE = {unit: re.compile(spelt) for unit, spelt in _MEASURES.items()}


def _unit(spelt: str) -> str:
    return next((unit for unit, rx in _MEASURE_RE.items() if rx.fullmatch(spelt)), spelt)


_ANY_MEASURE = "|".join(_MEASURES.values())
_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_TIME_OR_MONEY = "個月|年|月|日|天|週|萬元|元|萬|成(?![分形品型立為本])"
_FIGURE_RE = re.compile(
    rf"(?<![\d.])(?:(?P<from>{_NUMBER})\s?[{_TO}]\s?)?(?P<number>{_NUMBER})\s*"
    rf"(?P<unit>{_TIME_OR_MONEY}|{_ANY_MEASURE})"
)
# 「同一天」 and 「一度」 are phrases, not figures.
_CN_FIGURE_RE = re.compile(
    rf"(?<![同有某])(?!一度)(?:(?P<from>{_CN_NUMBER})\s?[{_TO}]\s?)?(?P<number>{_CN_NUMBER})\s*"
    rf"(?P<unit>{_TIME_OR_MONEY}|{_ANY_MEASURE})"
)
_PER_CENT_RE = re.compile(rf"百分之\s?({_NUMBER}|{_CN_NUMBER})")
# 「約為 1/2 之位置」, 「四分之三圈」, but no date and no 「H01L 21/00」 in a sentence for a reader.
_FRACTION_RE = re.compile(
    rf"(?<![\d/.])(?P<over>\d{{1,3}})\s?[/⁄∕]\s?(?P<under>\d{{1,3}})(?![\d/])|(?P<cn_under>{_CN_NUMBER})分之(?P<cn_over>{_CN_NUMBER})"
)

# 「圖5」, 「第 2C 圖」, 「圖1至3」, 「圖1及圖2」: a drawing, and no number of anything.
_DRAWING = r"\d{1,2}(?!\d)\s?[A-Za-z]?(?![A-Za-z])"
_DRAWINGS = rf"{_DRAWING}(?:\s?[{_AND}{_TO}]\s?(?:第|圖)?\s?{_DRAWING})*"
_DRAWING_RE = re.compile(rf"(?<![意企試])圖\s?(?P<after>{_DRAWINGS})|第\s?(?P<before>{_DRAWINGS})\s?圖")


def figures_at(text: str) -> list[tuple[int, int, str, str]]:
    """``(start, end, number, unit)`` of every figure in digits, 「10 至 30 mm」 as two."""
    found = [(m, _unit(m["unit"])) for m in _FIGURE_RE.finditer(text)]
    return [(*m.span(g), m[g], unit) for m, unit in found for g in ("from", "number") if m[g]]


def figures_in(text: str) -> set[tuple[float, str]]:
    """Every figure with a unit, 「兩個月」 and 「2 個月」 alike, 「10 至 30 mm」 as 10 公釐 and
    30 公釐. 八成 is 80%, 「七日」 are 7 天, and the 7 日 of a date (「3 月 7 日」) are not.
    「40 重量%」 is 40% as well; 40% need not be 「40 重量%」. 「1/2」 is one figure, not two, and
    「圖5」 a drawing."""
    text = _PER_CENT_RE.sub(r"\1%", flat(text))
    out = {(float(n), "圖") for m in _DRAWING_RE.finditer(text) for n in _numbers(m["after"] or m["before"])}
    for m in _FRACTION_RE.finditer(text):
        over, under = (int(m["over"]), int(m["under"])) if m["over"] else (cn_int(m["cn_over"]), cn_int(m["cn_under"]))
        if over and under:
            out.add((round(over / under, 6), "分之"))
    for m in (*_FIGURE_RE.finditer(text), *_CN_FIGURE_RE.finditer(text)):
        unit = _unit(m["unit"])
        for number in {m["number"], m["from"]} - {None}:
            value = float(number.replace(",", "")) if number[0].isdigit() else cn_int(number)
            if value is None:
                continue
            if unit == "日" and not text[max(0, m.start() - 3) : m.start()].rstrip().endswith("月"):
                unit = "天"
            out.add((value * 10, "%") if unit == "成" else (float(value), unit))
            if unit.endswith("%"):
                out.add((float(value), "%"))
    return out


_LOW = rf"(?<![\d.])(?P<low>{_NUMBER})\s?"
_HIGH = rf"(?P<high>{_NUMBER})\s?(?P<unit>{_ANY_MEASURE})"
_MEASURED_RANGES = (
    re.compile(rf"{_LOW}(?:{_ANY_MEASURE})?\s?[{_TO}]\s?{_HIGH}"),  # 「5 至 12 公分」, 「5mm~12mm」
    # 「5 公分以上，12 公分以下」, 「5 公分與 12 公分之間」, 「大於 5 公分且小於 12 公分」
    re.compile(rf"{_LOW}(?:{_ANY_MEASURE})(?:\s?以上[^。；\d]{{0,8}}?{_HIGH}\s?以[下內]|\s?[與和及]\s?{_HIGH.replace('<high>', '<high_>').replace('<unit>', '<unit_>')}\s?之?間)"),
    re.compile(rf"(?:[大高]於|超過|至少|不[小低]於)\s?{_LOW}(?:{_ANY_MEASURE})?[^。；\d]{{0,8}}?(?:[小低]於|至多|不超過|不[大高]於)\s?{_HIGH}"),
)


def ranges_in(text: str) -> set[tuple[float, float, str]]:
    """Every 「5 至 12 公分」 as (5, 12, 公分)."""
    out = set()
    for m in (m for rx in _MEASURED_RANGES for m in rx.finditer(flat(text))):
        part = m.groupdict()
        high, unit = part["high"] or part["high_"], part["unit"] or part["unit_"]
        out.add((float(m["low"].replace(",", "")), float(high.replace(",", "")), _unit(unit)))
    return out


_DATE_RE = re.compile(
    rf"(?<![\d.])(?:(?P<year>\d{{1,4}}|{_CN_NUMBER})\s?年\s?)?(?P<month>\d{{1,2}}|{_CN_NUMBER})\s?月"
    rf"(?:\s?(?P<day>\d{{1,2}}|{_CN_NUMBER})\s?日)?"
)


def dates_in(text: str) -> set[tuple[int, int, int]]:
    """Every date as (year, month, day), with 0 for a part that is not there. 「3 月」 alone is a
    figure like any other."""

    def number(said: str | None) -> int:
        return 0 if said is None else int(said) if said.isdecimal() and said.isascii() else cn_int(said) or 0

    dates = {(number(m["year"]), number(m["month"]), number(m["day"])) for m in _DATE_RE.finditer(flat(text))}
    return {d for d in dates if d[1] and (d[0] or d[2])}


# 「30 公分…並不在你第 6 項寫的 20 到 35 公分之間」, 「縫了 6 個，也在你寫的 4 到 8 個裡面」.
_COUNTED = rf"(?:{_TIME_OR_MONEY}|{_ANY_MEASURE}|[個筆支片條層次圈組顆倍])"
_COUNT_RE = re.compile(rf"(?<![\d.{_TO}])(?<![{_TO}]\s)({_NUMBER})\s?({_COUNTED})(?!\s?[{_TO}]\s?\d)")
_BETWEEN_RE = re.compile(
    rf"(?P<says>[^，,。；]{{0,24}}?在)[^，,。；]{{0,16}}?(?<![\d.])(?P<low>{_NUMBER})\s?{_COUNTED}?\s?[{_TO}]\s?(?P<high>{_NUMBER})\s?(?P<unit>{_COUNTED})"
    r"[^，,。；\d]{0,4}?(?:之?間|之?內|以內|裡|範圍|當中)"
)


def miscounted(plain: str) -> str:
    """「30 公分，並不在你寫的 20 到 35 公分之間」 is wrong whatever the notice says: 「30 公分在 20 到 35 公分
    之間」, or nothing."""
    text = re.sub(
        rf"{_CN_NUMBER}(?=\s?(?:{_COUNTED}|[{_TO}]))", lambda m: str(cn_int(m[0]) if cn_int(m[0]) is not None else m[0]), flat(plain)
    )

    for m in _BETWEEN_RE.finditer(text):
        sentence = text[max(text.rfind(c, 0, m.start()) for c in "。；") + 1 : m.end("says")]
        counts = [c for c in _COUNT_RE.finditer(sentence) if _unit(c[2]) == _unit(m["unit"])]
        if not counts:
            continue
        value, low, high = (float(n.replace(",", "")) for n in (counts[-1][1], m["low"], m["high"]))
        inside, denied = low <= value <= high, bool(re.search(r"[不沒未非][^，,。；]{0,3}在$", m["says"]))
        if inside is denied:
            where = f"{m['low']} 到 {m['high']} {m['unit']}"
            return f"{counts[-1][1]} {counts[-1][2]}{'在' if inside else '不在'} {where}之間"
    return ""


# ---------------------------------------------------------------------------
# The same things as a plain sentence says them
# ---------------------------------------------------------------------------

# 「第 1、2 項」 without the word 請求項 — read after article references are taken
# out, so 「第 22 條第 2 項」 is not a claim.
_LOOSE_CLAIMS_RE = re.compile(
    r"第\s{0,2}(\d{1,3}(?:\s{0,2}[、,和與及或至到~\-]\s{0,2}第?\s{0,2}\d{1,3}){0,20})\s{0,2}項"
)
_CN_CLAIM_RE = re.compile(rf"第({_CN_NUMBER})項")


def claims_said(plain: str) -> set[int]:
    """Claims the sentence itself talks about: 「請求項 1、2」, 「第 3 項」, 「第三項」."""
    text = _ARTICLE_RE.sub(" ", flat(plain))
    said = claims_in(text)
    for run in _LOOSE_CLAIMS_RE.findall(text):
        said |= _numbers(run)
    return said | {n for t in _CN_CLAIM_RE.findall(text) if (n := cn_int(t))}


# 「第一份」 can only be a document; 「第一個」 is one when the word follows. 「兩件專利」 may
# be the applicant's own.
_OLD = r"(?:舊|先前|以前|之前|前面|既有|公開)?(?:的|之)?"
_DOCUMENT_NOUN = _OLD + "(?:文件|文獻|資料)"
_NTH_DOCUMENT_RE = re.compile(
    rf"第\s?({_ONE_DOCUMENT}(?:\s?[{_AND}跟{_TO}]\s?第?\s?{_ONE_DOCUMENT})*)\s?(?:[份篇]|[個件]{_DOCUMENT_NOUN})"
)
_SO_MANY_DOCUMENTS_RE = re.compile(
    rf"([兩{_NUMERALS}]|\d)\s?(?:[份篇]{_OLD}(?:文件|文獻|資料|專利)|[個件]{_DOCUMENT_NOUN})"
)


_LABEL_RE = re.compile(rf"(?m)(?:^[ \t　]{{0,20}}|(?<=[。；;：:]))\s?{ITEM}")


_NAMES = (
    *(_ARTICLE_RE, _CLAIM_LIST_RE, _LOOSE_CLAIMS_RE, _CN_CLAIM_RE, _DRAWING_RE, _PUBLICATION_NO_RE),
    *(_NTH_DOCUMENT_RE, _DOCUMENT_LIST_RE, _SO_MANY_DOCUMENTS_RE),
)


def _without_names(text: str) -> str:
    """The text without the numbers that name something, a claim, an article, a drawing, a document, a
    point of a list, and without 「四份舊文件」. What is said of documents is checked with them."""
    text = flat(_LABEL_RE.sub(" ", text))
    for rx in _NAMES:
        text = rx.sub(" ", text)
    return text


def numbers_in(text: str) -> set[float]:
    """Every number printed that counts or measures something, in digits or in words."""
    text = _without_names(text)
    out = {float(n.replace(",", "")) for n in re.findall(rf"(?<![\d.]){_NUMBER}", text)}
    return out | {float(n) for run in re.findall(_CN_NUMBER, text) if (n := cn_int(run)) is not None}


# 「2 份舊文件」, 「三種做法」 are counted by the one who writes the sentence; 「四個步驟」 the notice has to say.
_BARE_NUMBER_RE = re.compile(rf"(?<![\d.A-Za-z])(?![1-3]\s?(?:[份篇件種樣點]|個(?!月))){_NUMBER}(?!\d|\.\d)")
_COUNT_IN_WORDS_RE = re.compile(rf"(?<!第)({_CN_NUMBER})\s?(?:個(?!月)|[份篇件種樣點層片條支組圈顆筆段道處面排格級根枚塊])")


def bare_numbers_said(plain: str) -> set[float]:
    """The numbers of a plain sentence that are no claim, article, document or figure."""
    text = _without_names(plain)
    for rx in (_FRACTION_RE, _FIGURE_RE):
        text = rx.sub(" ", text)
    in_words = {n for run in _COUNT_IN_WORDS_RE.findall(text) if (n := cn_int(run)) and n > 3}
    return {float(n.replace(",", "")) for n in _BARE_NUMBER_RE.findall(text)} | set(map(float, in_words))


_FIRST_DOCUMENTS_RE = re.compile(rf"前面?([兩{_NUMERALS}]|\d)\s?(?:[份篇]{_OLD}(?:文件|文獻|資料|專利)?|[個件]{_DOCUMENT_NOUN})")


_DIGIT_NAMES = "零一二三四五六七八九"


def _in_chinese(number: re.Match) -> str:
    n = int(number[0])
    if not 0 < n < 100:
        return number[0]
    tens, ones = divmod(n, 10)
    return (_DIGIT_NAMES[tens] if tens > 1 else "") + ("十" if tens else "") + (_DIGIT_NAMES[ones] if ones else "")


# 「第一份舊文件（引證 1）」, 「兩份舊文件（引證 1 和引證 2）」: once is enough.
_NAMED_TWICE_RE = re.compile(r"(?:[第前]?[一二兩三四五六七八九十]{1,3}份)?舊?文件\s?[（(]\s?(第[^（()）份]{1,12}份舊文件)\s?[）)]")


def name_documents(plain: str) -> str:
    """「引證 3」 → 「第三份舊文件」, 「引證 1 到 3」 → 「第一到三份舊文件」, 「引證文件裡」 → 「舊文件裡」: the number
    stays, the word of the trade goes. What stands in 「…」 is quoted and stays as it is."""

    def named(m: re.Match) -> str:
        if m.lastgroup == "quoted":
            return m[0]
        if not m["run"]:
            return "舊文件"
        run = re.sub(_DOCUMENT_WORD + r"|\s", "", m["run"])
        return f"第{re.sub('[0-9]+', _in_chinese, re.sub('[lI|]', '1', run))}份舊文件"

    told = re.sub(
        rf"(?P<quoted>「[^」]*」)|\s?{_DOCUMENT_WORD}\s{{0,2}}(?P<run>{_DOCUMENTS})\s?|引證(?:文件|文獻|資料|(?=[裡中內]))",
        named,
        plain,
    )
    return _NAMED_TWICE_RE.sub(r"\1", told)


def documents_said(plain: str) -> tuple[set[int], int]:
    """``(which, how many)``: 「第三份舊文件」 → ({3}, 0), 「兩份舊文件」 → (∅, 2)."""
    text = flat(plain)
    which = set().union(
        *(_document_numbers(run) for rx in (_NTH_DOCUMENT_RE, _DOCUMENT_LIST_RE) for run in rx.findall(text))
    )
    rest = _NTH_DOCUMENT_RE.sub("", text)  # 「第三、四份」 is not four
    return which, max(map(_count, _SO_MANY_DOCUMENTS_RE.findall(rest)), default=0)


def _count(token: str) -> int:
    return int(token) if token.isdigit() else cn_int(token) or 0


def documents_meant(plain: str, cited: set[int], names: list[str]) -> list[tuple[int, int, set[int]]]:
    """``(start, end, numbers)`` wherever ``plain`` (already ``flat``) speaks of cited documents:
    「第三份舊文件」, 「引證 3」, 「前兩份」, and 「兩份舊文件」 where ``cited`` are two. ``names``: as in
    ``document_mentions``."""
    found = document_mentions(plain, names) + document_mentions(plain)
    found += [(m.start(), m.end(), _document_numbers(m[1])) for m in _NTH_DOCUMENT_RE.finditer(plain)]
    found += [(m.start(), m.end(), set(range(1, _count(m[1]) + 1))) for m in _FIRST_DOCUMENTS_RE.finditer(plain)]
    every = [m for m in _SO_MANY_DOCUMENTS_RE.finditer(plain) if _count(m[1]) == len(cited)]
    found += [(m.start(), m.end(), cited) for m in every]
    out: list[tuple[int, int, set[int]]] = []
    for start, end, which in sorted(found, key=lambda f: (f[0], -f[1])):
        if not out or start >= out[-1][1]:
            out.append((start, end, which))
    return out


# ---------------------------------------------------------------------------
# Objections
# ---------------------------------------------------------------------------

_NOTHING_FOUND = r"(?:未發現|[尚暫並]無)[^。；，,]{0,8}(?:不具|不符|違反)[^。；，,]{0,24}?(?:理由|事由|情事|情形|處)"
_NO_OBJECTION_RE = re.compile(rf"(?:未發現|尚無|暫無|並無|無)[^。；]{{0,6}}不[予准]專利(?:之)?(?:理由|事由|情事)|{_NOTHING_FOUND}")
_REASON = r"(?<!發現)(?<![如若])有不[予准]專利(?:之)?(?:理由|事由)"
# 「…所能輕易完成者。」 Not 「非…所能輕易完成」, nor the words of the Act: 「…所能輕易完成時，仍不得…」.
_EASY = (
    r"(?:^|(?<=[。；，,：:]))(?:(?!非|難[謂以認]|無法|[不未]能|是否)[^。；，,：:]){0,80}?"
    r"輕易(?:完成|思及|推[知導]|聯想)(?!時|與否)"
)
_OBJECTION_RE = re.compile(rf"不符|不具|{_FAILS}|{_NEW_MATTER}|{_EASY}|{_REASON}|第\s?24\s?條[^。；]{{0,24}}不予")
# 「…時，依專利法第 22 條第 2 項規定，不得取得專利。本案請求項 1 至 11 即有此情形。」
_SO_IT_IS_RE = re.compile(r"有(?:此|上[開述揭]|前[開述揭]|該|下[述列])[等種項各]?之?(?:情形|情事|事由|缺失)")
# 「至請求項 1、8 所增列之「連續 3 日」，…，並無上開情事。」: not with them. It says nothing else of them.
_SPARED_RE = re.compile(
    r"(?:未發現|[尚暫並]無|未有|沒有)[^。；，,]{0,4}(?:[上前][開述揭]|此[等種類]?|該[等種]?)[^。；，,]{0,8}(?:情[事形]|事由|缺失|問題)"
)
# 「請求項 8 至 10 於前述情事改善前，暫不論究其進步性。」 puts the question off: no objection, and no all-clear.
_PUT_OFF = (
    r"暫(?:時|且)?[不未緩毋][^。；，,]{0,24}?(?:表示意見|論|審|評|檢索|比對|比較|判斷|認定)"
    r"|[不未][^。；，,]{0,24}?(?:表示意見|論究|論斷|審酌|審究|檢索|評述)"
)
_PUT_OFF_RE = re.compile(_PUT_OFF)
# "請求項 1、2、3 有不符 專利法第22條第2項" — the claims the sentence objects to.
_OBJECTED_CLAIMS_RE = re.compile(
    _CLAIM_LIST_RE.pattern + rf"(?:(?!未發現|[尚暫並]無)[^。；]){{0,12}}?(?:不符|不具|違反|有不[予准]專利|{_FAILS})"
)
# 「因請求項 2 不明確，致使請求項 5 至 7 不明確」, 「請求項 1 既已為引證 1 所揭露，…」: the first is
# not what this one is about.
_SOME_CLAIMS = _CLAIM_LIST_RE.pattern.replace("?P<claims>", "?:")
_CAUSE_RE = re.compile(
    rf"(?:因|由於|基於)[^。；，,]{{0,12}}{_SOME_CLAIMS}[^。；，,]{{0,16}}(?=[，,])|{_SOME_CLAIMS}[^。；，,]{{0,4}}既[^。；，,]{{0,24}}(?=[，,])"
)
# 「請求項 1 不具進步性，請求項 2 至 8 亦同」: four characters are the whole reason.
_THE_SAME_RE = re.compile(_CLAIM_LIST_RE.pattern + r"[^。；，,]{0,8}?亦(?:同|然)")
# The claim another one builds on is not the one objected to, nor is a number from before
# the amendment (「原請求項 2」) or a claim of a cited document (「引證 1 於其請求項 1」).
_PARENT_RE = re.compile(
    rf"(?:依附(?:[^，,。；]{{0,12}}?[於之])?|如|引用|包含|參[照見閱]|(?<!復)原|{_DOCUMENT_WORD}\s{{0,2}}{_ONE_DOCUMENT}(?:之|的|於?其)?)"
    rf"\s{{0,3}}{_SOME_CLAIMS}(?:\s{{0,3}}[{_AND}]\s{{0,3}}{_SOME_CLAIMS}){{0,4}}"
    rf"|(?:本項|[將把])(?:僅|係|另|再|更|則|[將把]){{0,3}}\s{{0,3}}{_SOME_CLAIMS}(?=[^。；，,]{{0,40}}?(?:[限界]定|置換|改[為成用以]|換[為成]))"
    rf"|(?:理由|原因|部分)[^。；，,]{{0,6}}[同如]\s{{0,3}}{_SOME_CLAIMS}|於\s{{0,3}}請求項\s{{0,3}}\d{{1,3}}\s{{0,3}}之基礎|即[為係是屬]?\s{{0,3}}{_SOME_CLAIMS}(?=\s{{0,3}}[之的所])"
)
# 「與請求項 10 之「鑽孔導引組」不一致」: nor is one it is compared with. But 「請求項 1 與請求項 4 間無相同或
# 對應之特別技術特徵」 objects to both.
_COMPARED_RE = re.compile(
    rf"[與和較]\s{{0,3}}{_SOME_CLAIMS}(?![^。；]{{0,40}}?(?:特別技術特徵|發明概念|單一性))"
    r"(?=[^，,。；]{0,24}?(?:差|不同|相同|相較|比較|區別|一致|相符|不符|對應|無異|類似|矛盾|重複|搭配|併用|配合))"
)
# 「請求項 12…，其內容即請求項 6 除去桶體」, 「請求項 11 比請求項 1 多一個吊床」: where a sentence opens
# with a claim, another one counts only if a clause opens with it too, or the list goes on. 「請求項 1、7
# 中均未見該詞」 is where it was looked for.
_ALSO_ABOUT_RE = re.compile(
    rf"(?:[，,、；：:。及或暨]|[與和](?![^，,。；]{{0,20}}?(?:差|不同|相同(?!或對應之特別)|相較|比較|區別)))"
    rf"\s{{0,3}}(?:至於|而|又|且|另|並|其中|以及)?\s{{0,3}}{_CLAIM_LIST_RE.pattern}"
)
_LOOKED_FOR_THERE_RE = re.compile(r"\s{0,3}中[^，,。；]{0,3}[未無沒]")
# 「除請求項 1 至 3 以外」, 「除上述指出請求項以外之請求項」: what comes after 除 is not meant.
_EXCEPT_RE = re.compile(r"除[^。；]{1,60}?外")
# What does not object, though it uses the words:
# * 「如有不符規定者」, 「申復後仍不符規定者，」 threaten. 「如第 3 圖所示」 is no condition;
# * 「前於 115 年 5 月 20 日以…號函通知請求項 1 至 8 不具…，」 tells what an earlier letter said;
# * 「尚無不具進步性之情形」 finds nothing, and 「本案既有前述不符規定之請求項」 looks back, as does
#   「請求項 1 不具進步性，已如前述。」
# * 「前次通知函所指請求項 1 不具新穎性之事由已不存在」 is over.
_WRONG = rf"(?:不符|不具|違反|{_FAILS})"
# The second look-ahead saves trying all of ``_WRONG`` forty times where none of it can follow.
_NOT_NOW_RE = re.compile(
    rf"[如若倘](?!第|圖|引證|請求項|說明|[前上下附])(?=[^。；，,：:]{{0,40}}[不未無非欠缺難喪語超違])"
    rf"[^。；，,：:]{{0,40}}?{_WRONG}[^。；，,：:]{{0,30}}?(?<!知識)[者時]"
    rf"|{_WRONG}[^。；，,：:]{{0,30}}?(?<!知識)者(?=[，,])"
    rf"|(?:前[於經以]|業[於經]|曾[於經])[^。；]{{0,60}}?函(?!數)[^。；，,]*"
    rf"(?:[，,][^。；，,]{{0,4}}(?:指出|認為?|表示|敘明|告知|說明|略以)[^。；]*)?|{_NOTHING_FOUND}|既[有已經][^。；，,]{{0,40}}"
    rf"|{_WRONG}[^。；，,]{{0,24}}?[，,]?[已業]{{1,2}}(?:經|[因經][^。；，,]{{0,12}}?而)?(?:不復?存在|克服|排除|消除|解決|改善)"
    rf"|[已業]{{1,2}}經?(?:克服|排除|消除|解決|改善)[^。；，,]{{0,24}}?{_WRONG}[^。；，,]{{0,12}}"
    r"|(?<![^。；])[^。；]{0,120}?[已業均皆亦]{0,2}[如同]前[所開]?[述揭論](?![^。；])"
)
# 「綜上，請求項 1 至 10 不符…」: says again what was said before it.
_SUMS_UP_RE = re.compile(
    rf"\s*(?:(?:{_MARK}|{ITEM})\s{{0,3}})?"
    rf"(?:綜上|據上|承上|基上|綜合上述|依上所述|綜此|(?:[上前][開述揭列]|以上)[^。；，,]{{0,30}}?{_WRONG})"
)
# 「如認前述理由有誤，請提出申復理由書」, 「屆期未申復者」, 「如不服本審定」: what to do now, after the last reason.
_WHAT_NOW_RE = re.compile(
    r"[屆逾]期[未不]|如[^。；，,]{0,20}?(?:有誤|不服|不同意|欲修正|須?修正|有修正|延[長展期])|請[^。；]{0,24}?(?:申復|修正申請書|申請書)|本函為最後通知"
)
# 「本案有不符專利法第 22 條第 2 項及第 26 條第 2 項之情事，茲分述如下」: the reasons themselves come after it.
_ANNOUNCES_RE = re.compile(r"(?:說明|分述|敘述|詳述|論述|臚列|理由|分別|整理|所[列述])[^。；，,]{0,6}?[如於][下后後次]|[下後][述列]|詳[見如]")
_THE_REST_RE = re.compile(r"\s*(?:至於|另|而|又)?[，,]?其[餘他]之?(?:各項|各?請求項|附屬項|部分)")
_THEREFORE_RE = re.compile(rf"\s*(?:(?:{_MARK_ONLY}|{ITEM})\s{{0,3}})?(?:故|是以|因此|從而|準此|職是|爰)")
# 「關於請求項 2」, 「其中，附屬項 3」, 「再查請求項 4」: words that may stand before the claim.
_NAMES_CLAIMS_FIRST = (
    r"(?:(?:修正後|本案|系爭|申請案|關於|有關|至於?|針對|就|而|其中|此外|其次|同理|同樣地?|相同地|(?:獨立|附屬)項?(?:之?部分)?|之"
    r"|[又另再次復末先首續][外者查按就論]?)[，,]?\s{0,2}){0,4}"
    + _CLAIM_LIST_RE.pattern
)
# 「…，故請求項 6 之溫度未臻明確」
_SO_THESE_RE = re.compile(r"(?:^|[，,；])\s{0,3}(?:故|是以?|因此|從而|準此|職是|爰)[，,]?\s{0,3}" + _NAMES_CLAIMS_FIRST)
_ONLY_CLAIMS_RE = re.compile(r"[^\w]{0,4}(?:[一二三四五六七八九十]{1,3}[)、]|\d{1,2}[.、)])?\s{0,3}" + _NAMES_CLAIMS_FIRST + r"\s{0,3}")
# 「不符專利法第 26 條第 2 項（請求項 1、6）、第 22 條第 1 項第 1 款（請求項 5）及同條第 2 項（請求項 2）」
_LISTED_RE = re.compile(
    rf"(?:(?P<article>{_ANY_ARTICLE})|同條\s{{0,3}}(?P<same>{_PARAGRAPH_RUN})){_CLAUSE}"
    rf"\s{{0,3}}\(\s{{0,3}}{_CLAIM_LIST_RE.pattern}\s{{0,3}}\)"
)
# A sentence that opens with a claim, after any mark or none: 「請求項 5：…」, 「3.1 請求項 5…」, 「●至於
# 請求項 6 之…」. One that opens with something else (「3. 惟引證二…」) goes on with the one before.
_TAKES_UP_RE = re.compile(
    rf"(?:{ITEM}|{_MARK_ONLY}|[（(][^（）()\d\s。；，,]{{2,16}}[)）]"
    rf"|[^\w\s]{{0,2}}(?:[A-Za-z]|\d{{1,2}}(?:[.\-]\d{{1,2}}){{0,3}})?[^\w\s]{{0,2}})\s{{0,3}}" + _NAMES_CLAIMS_FIRST
)
# 「並無技術障礙」, 「並非難以想到」, 「無須更動設備」: two times "no".
_NOT_HARD = (
    r"[無非][^。；，,]{0,6}?(?:困難|難[事度處以](?![謂認])|障礙|阻礙|窒礙)"
    r"|無[須需庸待][^。；，,]{0,6}?(?:更動|改變|變更|修改|克服|特別|特殊|過度|大量|創作|創造|努力|額外)"
)
_NOT_HARD_RE = re.compile(_NOT_HARD)
# What says why a claim is not new, or was easy to think of: everybody knows it, …
_KNOWN_RE = re.compile(
    r"通常知識(?!者)|習[知見用]|慣用|常[見規用]|例行|簡單|周知|公知|熟知|市[售面]|業界|業者|輕易|無異|二致|尋得"
    rf"|(?:無|沒有)(?:任何)?(?:不同|差[別異]|區別|分別)|{_NOT_HARD}"
)
# … it makes no difference (「說明書亦未記載有何無法預期之功效」), it is only a choice, …
_NO_EFFECT_RE = re.compile(
    r"[未無難不][^。；，,]{0,24}?(?:[功成]效|效果|優[點勢異]|好處|意義|特殊|特別|困難)|[未不]有?改變|不影響|不變"
    r"|(?:僅|只|不過|無非|純)(?:仍|亦|能|可)?[屬係為是]"
)
# … it can be done, unless the claim itself is described with the same words (「請求項 7 以燈號取代鈴聲」), …
_EASY_RE = re.compile(
    r"[置互替轉]換|[取替]代|轉用|相[同當符]|對應|一致|[類近]似|容易|普遍|日常|預期|動機|有限次|範圍[之內中]|落[入於]|可得而知|[即便]可?[得能]"
)
# … or a document has it.
_A_DOCUMENT_RE = re.compile(
    rf"{_DOCUMENT_WORD}\s{{0,2}}{_ONE_DOCUMENT}|[該此前上][揭述開]?(?:件|份)?(?:文獻|引證|前案|證據)|[兩二]者|[兩二]件?引證"
)
# A place in a document (「其第 [0034] 段另載有控制器 45」).
_PLACE_RE = re.compile(rf"(?:第|段落)\s?[\[【]?\d+[\]】]?\s?(?:[段頁]|至第?\s?[\[【]?\d)|圖\s?\d|第\s?(?:\d{{1,3}}|{_CN_NUMBER})\s?[圖段頁]")
# 「引證 1 並無導引柱，惟…」: what the documents lack, or where they differ, is no reason yet. In
# 「引證 2 揭示三次仍未取藥時…」 it is what the document shows that is lacking something, and
# 「其含量亦無一不在該範圍內」 lacks nothing.
_LACKING_RE = re.compile(
    r"未(?![必來知免超逾脫])|(?<![^並尚均皆亦既雖而則仍卻且])無(?!線|二致|異|不同|困難|差[別異]|區別|分別|一?[不非])"
    r"|沒有(?!(?:任何)?(?:不同|差[別異]|區別|分別))|欠缺|缺乏|不具(?=有|備)|不[包含能]|[並而]非|難[以謂]?認|[僅只](?!屬|係|為|是|需|須)|闕如|所無|(?<!無)(?<!沒有)(?<!任何)(?:差[別異]|區別|不同)|並不相同"
)
_DENIES_RE = re.compile("^.?(?:未(?![必來知免超逾脫])|[並而]非|並無|沒有|欠缺|缺乏)")
_SHOWS_RE = re.compile(
    r"(?<![未無不沒有或])(?:揭[露示載]|教示|記載|載[有明於]|見(?:[於諸]|引證|圖)|[具備裝設配附]有|採用|相當於|對應|[即亦同][為係屬是有])(?!之|通常)"
)
# What the applicant said, up to the 「惟」 of the examiner's answer.
SOMEBODY = "申請人|申復人|代理人|專利師|專利權人|原告|上訴人|訴願人"
THEIR_PAPER = "(?:(?:申復|起訴|訴願|上訴)(?:書|理由書?|意旨|意見|內容|說明)|來函)"
_APPLICANT = (
    rf"(?:{SOMEBODY}|{THEIR_PAPER})[^。；，,]{{0,12}}?(?:主張|申復(?!書|理由|意[旨見])|(?<![之所有該])[辯訴指]?稱|認為?|指出)"
    r"[^。；]{0,400}?"
)
_ANSWERED_RE = re.compile(_APPLICANT + r"(?:云云|等語|(?=[，,](?:惟|然|但|不過|查|經查)))")
_APPLICANT_SAID_RE = re.compile(rf"(?:^|(?<=[。；]))[^。；]{{0,400}}(?:云云|等語)|{_APPLICANT}(?=[，,](?:惟|然|但|不過|查|經查)|[。；]|$)")
_QUOTED_RE = re.compile(r"「[^」]{0,200}」")
# Clauses that tell an applicant nothing: 「該部分已如前(一)所述」, 「分述如下」, 「以下請求項…」,
# 「暫不就請求項 9 之進步性表示意見」, 「該二項暫不另論進步性」.
_EMPTY_RE = re.compile(
    r"[如同]前[^。；]{0,12}?[述論揭]|(?:分述|說明|理由|詳述)[^。；，,]{0,6}如[下後]|以下(?:各|之|幾|數)?(?:請求項|細節|[點項]|說明|情[形事]|事由)|下[述列]"
    rf"|逐[一項]|[係乃]關於|前次|以上[^，,。；]{{0,4}}[點項]|仍未[^，,。；]{{0,4}}[修改]正|{_PUT_OFF}"
)
# 「依上述第 6 點之相同理由」: that is an answer for a claim nothing else is said about.
_SAME_REASON_RE = re.compile(
    r"(?:相同|同一|同樣)(?:之|的)?理由|理由[^。；，,]{0,4}同(?!樣)|同理|與請求項\s?\d+[^。；，,]{0,16}(?:相同|對應|無異|類似)"
)
# Not 「仍未明確界定麵粉種類」, which says what is unclear.
_CONCLUDES_RE = re.compile(
    rf"[並致而係屬尚實自均皆亦仍顯]?(?:{_FAILS}|{_NEW_MATTER})(?!界定|定義|[記敘載]|說明|限定|描述|指[出明]|揭)"
    rf"|(?:不符|違反|不合|有違)[^。；，,]{{0,12}}(?:{_ACT}[^。；，,]{{0,20}}|規定)|有{_ACT}[^。；，,]{{0,20}}情[事形]"
)
_CLAUSE_END_RE = re.compile("[，,；：:。]")
# 「上列各項，均為所屬技術領域中具有通常知識者依引證一及引證二所能輕易完成。」 concludes, with whom and what.
_BY_WHOM_RE = re.compile(
    r"(?:所屬|該)?(?:技術)?領域中?(?:之|具有?)*通常知識(?:者|之人)|輕易(?:完成|思及|推[知導]|聯想)|[上前]列|各項|[能可得應乃]"
)
# 「請求項 3 除不具單一性外，暫無其他不准專利事由」 has something against it.
_BUT_FOR_RE = re.compile(rf"除(?!請求項)[^。；，,]{{0,12}}?{_WRONG}[^。；，,]{{0,40}}?外[，,]?")
# 「請求項 2 相較於引證 1 及 2 之組合」, 「所依據者為引證 1」: names, and nothing said of them.
_ONLY_NAMES_RE = re.compile(
    rf"{_CLAIM_LIST_RE.pattern.replace('?P<claims>', '?:')}|{_DOCUMENT_LIST_RE.pattern}|{_PUBLICATION_NO_RE.pattern}|{_MARK_ONLY}"
    r"|相較|相對|比較|對照|依據|基於|組合|結合|足以?證明?|可證|修正後?|(?:本|系爭)(?:申請)?案|系爭|申請案|附屬|獨立|技術特徵|內容|[^\w]"
    r"|[於依由以就之及與和或而為係所者其該均皆項已]"
)


@dataclass(frozen=True)
class Part:
    """What one question to the model is about: an objection, or one point of an
    objection that takes the claims one by one."""

    span: Span  # where its passages are looked for
    claims: frozenset[int]
    body: str
    heading: str = ""  # what stands over it and names the article
    others: frozenset[int] = frozenset()  # claims it also speaks of, asked about on their own

    @property
    def text(self) -> str:
        return f"{self.heading}\n{self.body}" if self.heading else self.body


@dataclass(frozen=True)
class ObjectionText:
    """One objection as the notice raises it."""

    span: Span
    text: str
    claims: frozenset[int]
    laws: tuple[str, ...]
    grounds: tuple[str, ...]
    parts: tuple[Part, ...]


def clears(text: str) -> bool:
    """「…未發現不予專利理由」: the notice has nothing against the claims it names here."""
    said = flat(text)
    nothing = _NO_OBJECTION_RE.search(said)
    return bool(nothing) and not _BUT_FOR_RE.search(said, 0, nothing.start())


def _objects(text: str) -> bool:
    rest = _NOT_NOW_RE.sub("", flat(text))
    return bool(
        _OBJECTION_RE.search(rest) or _laws(rest) and (_OBJECTED_LAW_RE.search(rest) or _SO_IT_IS_RE.search(rest))
    )


def only_clears(text: str) -> bool:
    """It says of some claims that nothing was found, and of no other that something is wrong:
    not 「請求項 1 不具新穎性，請求項 3 暫無不准專利事由」."""
    return clears(text) and not _objects(text)


@dataclass(frozen=True)
class _Why:
    """What a stretch of text says is wrong: the articles it prints, and what its words, or
    else the articles, may mean."""

    articles: frozenset[Article]
    kinds: frozenset[str]

    def __bool__(self) -> bool:
        return bool(self.kinds)

    def differs(self, other: _Why) -> bool:
        apart = self.articles and other.articles and not self.articles & other.articles
        return bool(apart) or not self.kinds & other.kinds


_NOTHING = _Why(frozenset(), frozenset())


def _why(text: str) -> _Why:
    if not _objects(text):
        return _NOTHING
    said = _NOT_NOW_RE.sub("", flat(text))
    articles = _laws(text)
    kinds = set(grounds_in("", said))
    if not kinds:
        kinds = {k for number, _sub, para in articles for k in _GROUNDS.get((number, para), ("other",))}
    return _Why(frozenset(articles), frozenset(kinds))


def _without_related(said: str) -> str:
    """Without the claims others build on (「依附於請求項 1」) or are compared with."""
    return _COMPARED_RE.sub("", _PARENT_RE.sub("", said))


def claims_about(sentence: str) -> set[int]:
    """The claims a sentence speaks of."""
    said = _EXCEPT_RE.sub("", _without_related(flat(sentence)))
    opening = _TAKES_UP_RE.match(said)
    if not opening:
        return claims_in(said)
    also = _ALSO_ABOUT_RE.finditer(said, opening.end("claims"))
    also = (m for m in also if not _LOOKED_FOR_THERE_RE.match(said, m.end()))
    return _numbers(opening["claims"]).union(*(_numbers(m["claims"]) for m in also))


# -- Which claims it is about ------------------------------------------------------------


def _of_this(text: str) -> str:
    """What it says of the claims it objects to: not of the ones that are the cause, or that
    others build on, nor what the applicant says or what was dealt with before."""
    said = flat(text)
    for rx in (_CAUSE_RE, _NOT_NOW_RE, _ANSWERED_RE):
        said = rx.sub("", said)
    return _without_related(said)


def found_wrong(sentence: str) -> set[int]:
    """Whom a sentence that objects is about. 「請求項 4 記載「該定位銷」，惟於請求項 1 中並未見有…，不明確」:
    claim 4. 「請求項 1、2 記載…，故請求項 6 不明確」: claim 6."""
    concluded = (m for rx in (_OBJECTED_CLAIMS_RE, _SO_THESE_RE) for m in rx.finditer(sentence))
    direct = set().union(*(_numbers(m["claims"]) for m in concluded))
    opening = claims_about(sentence)
    return direct if direct and direct.isdisjoint(opening) and not re.search("[亦也均皆]", sentence) else direct | opening


def _objected_claims(text: str) -> set[int]:
    """Those the first sentence objects to, and those said to be wrong further on."""
    own = _of_this(text)
    opening = re.split("[。：:]", own, maxsplit=1)[0]
    named = found_wrong(opening) if _objects(opening) and not clears(opening) else set()
    direct = set().union(*(_numbers(m["claims"]) for m in _OBJECTED_CLAIMS_RE.finditer(own)))
    concluded, same = _concluded(own)
    if named and own[len(opening) : len(opening) + 1] in (":", "："):
        # A heading. What follows may well mention others: 「惟請求項 6 未記載該按鍵，致請求項 9…」
        return named | direct | same
    if concluded and _ONLY_CLAIMS_RE.fullmatch(heading := re.split("[。：:；]", own, maxsplit=1)[0]):
        concluded |= claims_in(heading)
    found = named | direct | concluded | same
    others = (_WHAT_THERE_IS_RE.sub("", said) for said in (own, _NOT_NOW_RE.sub("", flat(text))))
    return found or next(filter(None, map(claims_in, others)), set())


def _concluded(text: str) -> tuple[set[int], set[int]]:
    """The claims of the sentences that say something is wrong (「故本項…所能輕易完成」 is
    about the claim named last), and those it is 「亦同」 for."""
    concluded: set[int] = set()
    same: set[int] = set()
    last: set[int] = set()
    wrong = False
    for sentence in re.split("[。；]", text):
        for m in _THE_SAME_RE.finditer(sentence):
            before = sentence[: m.start()]
            if not clears(before) and (wrong or _objects(before)):
                same |= _numbers(m["claims"])
        named = claims_in(sentence)
        if clears(sentence):
            wrong = False
        elif _objects(sentence):
            wrong = True
            concluded |= found_wrong(sentence) or (last if "本項" in sentence else set())
        last = named or last
    return concluded, same


def _claims_of_point(point: str, opens_with: set[int]) -> set[int]:
    """「2. 請求項 1、2 記載…溫度，…故請求項 6…未明確」 opens with claims it only compares."""
    concluded, _same = _concluded(_of_this(point))
    return opens_with if not concluded or concluded & opens_with else concluded


def _starts_line(text: str, at: int) -> bool:
    line = text.rfind("\n", 0, at) + 1
    return not text[line:at].strip() and _begins_line(text, line)


# 「請求項 7 有二項問題。其一，…不明確。其二，…所能輕易完成。」
_COUNTS_RE = re.compile(r"\s*(?:其|第)[一二三四五]點?[，,、：:]")


def _pieces(text: str, span: Span, apart: frozenset[Span] = frozenset()) -> list[Span]:
    """A paragraph at its points, its lines and the sentences that open with a claim, and at those
    that stand ``apart``. 「10. 請求項 10、11：」 heads what follows on its line."""
    starts, headed, was_apart, labelled = [span[0]], frozenset[int](), False, False
    for start, end in sentences(text, span):
        said = flat(text[start:end])
        opening = _TAKES_UP_RE.match(said)
        named = claims_about(said) if opening else set()
        opens = _starts_line(text, start) or _COUNTS_RE.match(said) or named and not (headed and named <= headed)
        if labelled and opening and _numbers(opening["claims"]) <= headed:
            opens = False  # 「8.請求項 12：」 on a line of its own, and 「請求項 12 為一種…」 below it
        is_apart = (start, end) in apart
        if start > span[0] and (opens or is_apart != was_apart):
            starts.append(start)
        was_apart = is_apart
        headed = frozenset(named) if said.rstrip().endswith(":") and _starts_line(text, start) else frozenset()
        labelled = bool(headed and _ONLY_CLAIMS_RE.fullmatch(said.rstrip().rstrip(":")))
    return list(zip(starts, [*starts[1:], span[1]], strict=True))


# -- Why -----------------------------------------------------------------------------------


_INTRODUCES_RE = re.compile(r"公開日|公告日|(?:以下|下列|後[述列])各?(?:請求)?項|最接近之(?:先前技術|引證)|互為參[考酌]")


def _clauses(sentence: str) -> list[str]:
    """What it says besides names, the conclusion and the applicant's words."""
    said = _CAUSE_RE.sub("", _APPLICANT_SAID_RE.sub("", _QUOTED_RE.sub("", flat(sentence))))
    if clears(said):
        return []
    said = re.sub(r"[，,](?=[已業均皆亦]{0,2}[如同]前)", "", said)  # 「…，已如前述」 is said of what stands before it
    if articles_in(said):  # 「請求項 3 至 5 為…所能輕易完成，違反專利法第 22 條第 2 項規定」 only heads the reasons
        said = re.sub(r"(?<![^，,；：:。])[^，,；：:。]{0,300}輕易完成", "", said)
    clauses = _CLAUSE_END_RE.split(_CONCLUDES_RE.sub("", said))
    return [c for c in clauses if _ONLY_NAMES_RE.sub("", _BY_WHOM_RE.sub("", c)) and not _EMPTY_RE.search(c)]


def _names_document(clause: str) -> bool:
    return bool(_A_DOCUMENT_RE.search(clause) or publications_in(clause))


def _lacks(clause: str) -> bool:
    if _NOT_HARD_RE.search(clause) or _NO_EFFECT_RE.search(clause) and not _names_document(clause):
        return False
    shows = _SHOWS_RE.search(clause)
    return bool(_LACKING_RE.search(clause, 0, shows.start() if shows else len(clause)))


def _left_standing(clauses: list[str]) -> list[str]:
    """Those after the last one that says what is lacking: 「引證 1 之周壁封閉，未揭示進氣孔」 says
    nothing else of the document."""
    return clauses[max((n for n, c in enumerate(clauses, 1) if _lacks(c)), default=0) :]


def says_why(sentence: str, compared: bool = True) -> bool:
    """The examiner gives a reason here: more than what the claim adds, what the documents
    lack, or the conclusion. ``compared``: with older documents."""
    clauses = _clauses(sentence)
    if not compared:
        # 「所載用語「相對於」並不明確」 says which words, 「因請求項 1 不明確，致請求項 3 亦不明確」 why.
        # 「四、請求項 9 不符…之規定：請求項 9 記載「…」。」 says neither.
        for said in re.split("[。；：]", flat(sentence).replace(":", "：")):
            if _CONCLUDES_RE.search(said) and (_QUOTED_RE.search(said) or _CAUSE_RE.search(said)):
                return True
        return any(re.search(r"[未無不難]|過[廣大]|超出", c) and not _A_DOCUMENT_RE.search(c) for c in clauses)
    # 「引證 2 圖 6 之各室大小一致，未揭示該特徵」 only says what the document lacks.
    of_one_that_lacks = bool(clauses and _DENIES_RE.search(clauses[-1]) and not _NOT_HARD_RE.search(clauses[-1]))
    for clause in clauses:
        document = _names_document(clause)
        if _lacks(clause):
            of_one_that_lacks = of_one_that_lacks or document
        elif _KNOWN_RE.search(clause) or _NO_EFFECT_RE.search(clause):
            return True
        elif document and _SHOWS_RE.search(clause) or _PLACE_RE.search(clause) and not of_one_that_lacks:
            return True
    return any(_names_document(c) or (_EASY_RE.search(c) and not claims_in(c)) for c in _left_standing(clauses))


def _introduces(sentence: str) -> bool:
    """「引證 1（TW209905678）為寵物牽繩，公開日早於本案申請日」, 「以下各項均以引證 1 為最接近之先前技術」: said
    before the first claim is taken up, and against none in particular."""
    said = flat(sentence)
    return not claims_in(said) and bool(_INTRODUCES_RE.search(said) or publications_in(said))


def says_more(sentence: str) -> bool:
    """More than names and the conclusion: 「請求項 3 不符專利法第 22 條第 2 項規定。」 does not."""
    return bool(_clauses(sentence))


def tells(sentence: str) -> bool:
    """It says something of its own, in whatever words: no name of a claim, nothing that is
    lacking, no conclusion."""
    said = [] if _SUMS_UP_RE.match(sentence) else _left_standing(_clauses(sentence))
    return any(len(c.strip()) > 5 and not claims_in(c) for c in said)


def _compares(sentence: str) -> bool:
    """The claim and a document in one sentence: what comes after them is said of both."""
    return any(map(_names_document, _clauses(sentence))) and tells(sentence)


def _argues(sentence: str) -> bool:
    """「申請人主張引證 1 係以塗佈方式使用，與本案有別云云；」, and nothing of the examiner's own."""
    own = _APPLICANT_SAID_RE.sub("", said := flat(sentence))
    return own != said and len(re.findall(r"\w", own)) < 4


def reasons_at(text: str, span: Span, compared: bool) -> list[Span]:
    """The sentences of a part that say why. No list has all the words examiners find for
    it: where none is known, those that tell something after the claim is named, or send
    the reader to the reason of another claim. The answer to an argument is one."""
    lines = sentences(text, span)
    found = (
        [s for s in lines if says_why(text[slice(*s)], compared)]
        or [s for n, s in enumerate(lines) if (tells if n else _compares)(text[slice(*s)])]
        or [s for s in lines if _SAME_REASON_RE.search(flat(text[slice(*s)]))]
    )
    answers = [s for before, s in zip(lines, lines[1:], strict=False) if _argues(text[slice(*before)])]
    return sorted({*found, *(s for s in answers if not _argues(text[slice(*s)]))})


# 「請求項 3 不具進步性。本項界定反射膜為上下二片」
_THIS_CLAIM_RE = re.compile(r"\s{0,3}(?:而|又|且|其中)?[本該](?:請求)?項(?!不|亦|均|之[^，,。；]{0,20}?[不未無])")


def recital(sentence: str) -> str:
    """What the claim says, in a sentence that opens with one: up to the clause that names a document."""
    said = flat(sentence)
    if not _TAKES_UP_RE.match(said) and not _THIS_CLAIM_RE.match(said):
        return ""
    document = _DOCUMENT_LIST_RE.search(said)
    return said[: max(said.rfind(c, 0, document.start()) for c in "，,；;：:") + 1] if document else said


def recited(text: str, within: Span, at: Span) -> bool:
    """It stands in what the claim says: 「請求項 1 為一種…，包含：步驟(a)…；步驟(b)…。」 runs to the
    full stop, or to the first document."""
    stretch = flat(text[max(within[0], text.rfind("。", within[0], at[0]) + 1) : at[1]])
    opens = _TAKES_UP_RE.match(stretch) or _THIS_CLAIM_RE.match(stretch)
    return bool(opens) and not _names_document(stretch) and not says_why(stretch)


# -- The parts it is asked about in ----------------------------------------------------------


def _taken_up(text: str, span: Span, claims: set[int], compared: bool) -> list[tuple[Span, frozenset[int]]]:
    """The claims of an objection as the examiner takes them up one after another, each with
    the sentences about it."""
    lines = [(start, flat(text[start:end])) for start, end in sentences(text, span)]
    line_of, line = {}, -1
    for start, before in zip((start for start, _said in lines), [0, *(start for start, _said in lines)], strict=False):
        breaks = (m.start() for m in re.finditer("\n", text[before:start]))
        line_of[start] = line = max((before + at for at in breaks if not _wraps(text, before + at)), default=line)
    opens = {start: frozenset(claims_about(said) & claims) for start, said in lines if _TAKES_UP_RE.match(said)}
    # 「引證三之底座，即相當於請求項 8 之可拆式瓶底。」 takes up claim 8, if no sentence opens with it.
    never = claims.difference(*(about for about in opens.values() if about < claims))
    heads: list[tuple[int, frozenset[int]]] = []
    argued = None  # where the applicant's argument stands that this sentence answers
    for start, said in lines:
        before = heads[-1][1] if heads else frozenset()
        about = opens.get(start)
        answered, argued = argued, start if _argues(said) else None
        therefore = heads and _THEREFORE_RE.match(said) and claims_about(said) > before
        if _SUMS_UP_RE.match(said) or therefore or (before and about is None and _THE_REST_RE.match(said)):
            heads.append((start, frozenset()))
        elif answered is not None and before and before.isdisjoint(whom := claims_in(_without_related(said)) & claims) and whom:
            # 「申請人主張…云云；惟請求項 1 並未限定…」 after claim 4: both are about claim 1.
            heads.append((max(answered, heads[-1][0] + 1), frozenset(whom)))
        elif about is None:
            named = claims_in(_without_related(said)) & claims
            if before and named > before:
                heads.append((start, frozenset()))  # says something of this claim and of others
            elif (new := named & never - before) and _clauses(said):
                # 「引證 1 塗抹凝膠；引證 2 改採矽膠墊。以矽膠墊取代凝膠，便得到請求項 4 之發明。」
                led = [at for at, words in lines if line_of[at] == line_of[start] and at < start]
                lead = led[0] if led and led[0] > (heads[-1][0] if heads else -1) and not any(at in opens for at in led) else start
                heads.append((lead, frozenset(new)))
                never -= new
        elif about == claims and _objects(said) and len(claims) > 1:
            continue  # says of all of them what is wrong
        elif _CONCLUDES_RE.search(said) and not _clauses(said) and not _starts_line(text, start):
            continue  # ends what stands before it
        # 「請求項 4、5 未發現不予專利理由。」 ends what was said about claim 3.
        elif (about or clears(said)) and about != before:
            heads.append((start, about))
    ends = [*(at for at, _about in heads[1:]), span[1]]
    out: list[tuple[Span, frozenset[int]]] = []
    for (at, about), end in zip(heads, ends, strict=False):
        if out and about and out[-1][0][1] == at and _goes_on(text, out[-1][0], compared):
            (at, _end), described = out.pop()
            about |= described
        if about:
            out.append(((at, end), about))
    return out


def _goes_on(text: str, at: Span, compared: bool) -> bool:
    """「請求項 11 以無線模組送出資料；」, and then 「請求項 12 則以電池供電。引證 3…」: what is said after
    the full stop is said of both."""
    body = text[slice(*at)].rstrip()
    said = flat(body)
    return body.endswith(("；", ";")) and not _names_document(said) and not says_why(said, compared) and not _objects(said)


def _parts(text: str, span: Span, claims: set[int], over: str, compared: bool) -> tuple[Part, ...]:
    """One part for each claim, or group of claims, with a reason of its own: a model that is
    given ten claims at once explains the eleventh with the reason of the tenth.

    ``over``: the articles, or the title, for a part that does not print them."""

    def part(at: Span, about: frozenset[int] | set[int], head: str = "") -> Part:
        body = text[slice(*at)].strip()
        lines = [line for line in (over, head) if line]
        if over and (articles_in(over) <= articles_in(head + body) if articles_in(over) else over in head + body):
            lines.remove(over)
        others = frozenset(claims.difference(about)) if at == span else frozenset()
        return Part(at, frozenset(about), body, "\n".join(lines), others)

    start, end = sentences(text, span)[0]
    head = text[start:end]
    if not (_objects(head) and (not claims_in(head) or claims_about(head) >= claims or _ALL_CLAIMS_RE.search(flat(head)))):
        end, head = span[0], ""  # not about all of them
    found = _taken_up(text, (end, span[1]), claims, compared)
    taken = [(at, about) for at, about in found if reasons_at(text, at, compared)]
    left = claims.difference(*(about for _at, about in taken))
    # What stands before the first claim taken up is about the claims that never are, or
    # leads up to it.
    before = (end, taken[0][0][0]) if taken else span
    if taken and any(says_why(said := text[slice(*s)], compared) and not _introduces(said) for s in sentences(text, before)):
        if left:
            taken, left = [(before, frozenset(left)), *taken], set()
        else:
            taken[0] = ((end, taken[0][0][1]), taken[0][1])
    # 「4. 請求項 11 之記載不明確。」 and no more: better no reason than the one of another claim.
    for at, about in found if taken else []:
        if about <= left and _objects(text[slice(*at)]):
            taken, left = sorted([*taken, (at, about)]), left - about
    if len(taken) < 2:
        return (part(span, claims),)
    return tuple([part(at, about, head) for at, about in taken] + ([part(span, left)] if left else []))


# -- The objections --------------------------------------------------------------------------

# 「四、進步性」: the title of a section says what it is about, and its sentences need not.
_TOPICS = {
    "novelty": re.compile("新穎性"),
    "inventive_step": re.compile("進步性"),
    "clarity": re.compile("明確"),
    "support": re.compile("支持|據以實現|充分揭露"),
}
# 「…，具進步性」 under such a title is no objection.
_HAS_IT_RE = re.compile(r"(?<![不未難無否])具(?:有|備)?(?:新穎性|進步性)|(?:非|難謂)[^。；]{0,60}?輕易完成")


@dataclass
class _Raised:
    """Where an objection stands, what is wrong, with which claims, and under which headings."""

    span: Span
    why: _Why
    over: list[Span]
    claims: set[int]
    may_name: set[int]  # the claims of the heading, which the paragraphs below take up


@dataclass
class _Over:
    """A paragraph as the heading of those below it."""

    span: Span
    depth: float
    why: _Why
    raised: _Raised | None = None


def _topic(paragraph: str) -> _Why:
    title = _TITLE_RE.match(paragraph)
    return _Why(frozenset(), frozenset(name for name, rx in _TOPICS.items() if title and rx.search(title[0])))


def _leaves_alone(text: str) -> bool:
    """「請求項 1、8…並無上開情事」, 「請求項 9…前，暫不論究其進步性」, and no more: nothing is held against
    them here, and they are not said to be fine either."""
    said = flat(text)
    others = [s for s in re.split("[。；]", said) if s.strip() and not _PUT_OFF_RE.search(s)]
    put_off = _PUT_OFF_RE.search(said) and not any(map(says_more, others))
    return bool(_SPARED_RE.search(said) or put_off)


def _takes_up(paragraph: str) -> bool:
    """Its text opens with a claim, and does not say that nothing is wrong with it."""
    title = _TITLE_RE.match(paragraph)
    said = flat(paragraph[title.end() :] if title and _topic(paragraph) else paragraph)
    spared = clears(said) or _HAS_IT_RE.search(said) or _leaves_alone(said)
    return bool(_TAKES_UP_RE.match(said)) and not spared


@dataclass(frozen=True)
class _Row:
    """What an overview says of some claims: they fail this article, and not why."""

    at: Span  # the sentence
    claims: frozenset[int]
    articles: tuple[Article, ...]
    why: _Why
    words: str
    heading: str = ""  # names the article where the row does not (「同條第 2 項（請求項 2）」)

    def told_by(self, o: ObjectionText) -> bool:
        """``o`` objects for the same reason."""
        return bool(self.why.kinds & set(o.grounds))

    def as_objection(self, text: str, index: NoticeIndex, claims: frozenset[int]) -> ObjectionText:
        # Asked about on its own: given the whole line, a model answers for every article at once.
        at = index.locate(self.words, self.at) or index.locate(self.words.replace("請求項第", "第"), self.at) or self.at
        names = tuple(map(_law_name, self.articles))
        grounds = tuple(g for g in _GROUND_WORDS if g in self.why.kinds)[:1] or ("other",)
        part = Part(at, claims, text[slice(*at)].strip(), self.heading, self.claims - claims)
        return ObjectionText(self.at, text[slice(*self.at)].strip(), claims, names, grounds, (part,))


# 「依引證 1 所揭示之內容」, 「由引證 1、2 之組合」 say which documents, and nothing they show. 「申請前已見於刊物」
# are the words of the Act.
_SAYS_WHICH_RE = re.compile(
    r"(?:所請|請求)之?(?:內容|發明)|申請前[已業]?(?:見於刊物|公開實施|為公眾所知悉)|"
    rf"(?:{_ACT}\s{{0,3}})?{_ARTICLES}|[，,]爰?依[^。；]{{0,40}}(?:審定|核駁)[^。；]{{0,12}}"
    rf"|揭[露示載]|教示|記載|公開|綜合|參[酌照]|根據|規定|情[事形]|部分|[綜據承基]上(?:所述|論結|述)?|[又另且再並故是則亦仍有應]"
    rf"|{_BY_WHOM_RE.pattern}|申請(?:當)?時|通常知識|先前技術|從而|因此|是以|準此|職是|爰|{_ONLY_NAMES_RE.pattern}"
)
_SAME_ARTICLE_RE = re.compile(rf"同條(?=\s{{0,3}}{_PARAGRAPH_RUN})")


def _last_article(articles: tuple[Article, ...]) -> str:
    """「第22條」, for 「同條第 2 項」 after it."""
    number, sub, _para = articles[-1]
    return f"第{number}條" + (f"之{sub}" if sub else "")


def _rows_in(said: str, at: Span, article: str) -> list[_Row] | None:
    """The rows of one sentence. None if it says more than which claims fail which article;
    ``article``: the one named last, for 「同條第 2 項」."""
    listed = list(_LISTED_RE.finditer(said))
    if listed:
        rows, rest = [], _LISTED_RE.sub("", said)
        if claims_in(rest) or not _objects(said):
            return None
        for m in listed:
            article = re.sub(r"(?<=條)(?!\s{0,3}之).*", "", m["article"]) if m["article"] else article
            articles = tuple(_article_list(m["article"] or article + m["same"]))
            kinds = frozenset(k for n, _s, p in articles for k in _GROUNDS.get((n, p), ("other",)))
            heading = "" if m["article"] else "、".join(map(_law_name, articles))
            rows.append(_Row(at, frozenset(_numbers(m["claims"])), articles, _Why(frozenset(articles), kinds), m[0], heading))
        return rows
    named = list(_CLAIM_LIST_RE.finditer(said))
    if not named:
        return None
    before, after = said[: named[0].start()], said[named[0].end() :]
    if len(named) == 1 and not after.strip("。；，,") and before.rstrip().endswith(":") and (why := _names_reason(before)):
        return [_Row(at, frozenset(_numbers(named[0]["claims"])), tuple(_laws(before)), why, said)]
    if _SAYS_WHICH_RE.sub("", before):
        return None
    rows = []
    for m, end in zip(named, [*(n.start() for n in named[1:]), len(said)], strict=True):
        words = said[m.start() : end]
        meant = _SAME_ARTICLE_RE.sub(f"專利法{article}", words) if article else words
        why = _why(meant)
        if not why or _SAYS_WHICH_RE.sub("", _CONCLUDES_RE.sub("", said[m.end() : end])):
            return None
        rows.append(_Row(at, frozenset(_numbers(m["claims"])), tuple(_laws(meant)), why, words.rstrip("，,；。又且另而")))
        article = _last_article(rows[-1].articles) if rows[-1].articles else article
    return rows


def _names_reason(head: str) -> _Why:
    """「不具新穎性：」, 「專利法第 22 條第 2 項：」 over a list of claims, and nothing else."""
    if _SAYS_WHICH_RE.sub("", _CONCLUDES_RE.sub("", head)):
        return _NOTHING
    articles = frozenset(_laws(head))
    return _why(head) or _Why(articles, frozenset(k for n, _s, p in articles for k in _GROUNDS.get((n, p), ("other",))))


def _overviews(text: str) -> tuple[list[_Row], frozenset[Span]]:
    """Where the notice says which article stands against which claims, for several of them
    side by side: in one sentence, or line by line. The reasons are given elsewhere, or
    nowhere. With the sentences that say it."""
    out: list[_Row] = []
    block: list[tuple[int, _Row]] = []  # rows that follow one another, each with its paragraph
    article, head = "", None
    lines = [(n, at) for n, span in enumerate(paragraphs(text)) for at in sentences(text, span)]
    said_by = {at: (at,) for _n, at in lines}
    in_table = {*_table_rows(text, (0, len(text)))}
    for n, at in [*lines, (-1, None)]:
        said = _row_said(text, at) if at in in_table else flat(text[slice(*at)]) if at else ""
        said = _NOT_NOW_RE.sub("", said)
        if head and at:  # 「專利法第 22 條第 2 項：請求項 2、4 至 7」, cut at the colon
            both = (head[0], at[1])
            said_by[both] = (head, at)
            at, said = both, _NOT_NOW_RE.sub("", flat(text[slice(*both)]))
        head = at if at and not head and said.endswith(":") and not claims_in(said) and _names_reason(said) else None
        if head:
            continue
        rows = _rows_in(said, at, article) if at else None
        if rows is None and at and (clears(said) or not claims_in(said) and not _objects(said) and not says_more(said)):
            continue  # 「請求項 12、14 無不予專利之理由」, 「審查結果一覽」
        if rows is None:
            here = [row for where, row in block if where == n]
            if len(here) == 1:  # the heading of what follows it
                block = [(where, row) for where, row in block if where != n]
            if any(row.why.differs(block[0][1].why) for _where, row in block):
                out += [row for _where, row in block]
            block = []
            continue
        block += [(n, row) for row in rows]
        if rows and rows[-1].articles:
            article = _last_article(rows[-1].articles)
    return out, frozenset(at for row in out for at in said_by[row.at])


def _conclusions(text: str) -> list[_Row]:
    """「從而，請求項 1 至 3、6 係…所能輕易完成，不符專利法第 22 條第 2 項規定。」 at the end of a paragraph:
    the reason against claim 1 may stand in the one before."""
    out: list[_Row] = []
    for at in sentences(text, (0, len(text))):
        said = _NOT_NOW_RE.sub("", flat(text[slice(*at)]))
        if (_THEREFORE_RE.match(said) or _SUMS_UP_RE.match(said)) and len(claims_in(said)) > 1:
            out += _rows_in(said, at, "") or []
    return out


def _by_reason(text: str, span: Span, rows: list[_Row], listed: frozenset[Span]) -> list[tuple[Span, _Why]]:
    """A paragraph cut where the examiner turns to something else that is wrong: 「1. 請求項
    1…不明確。2. 請求項 2…不具進步性。」 What gives no reason of its own goes with what stands
    before it, unless an overview (``rows``, in the sentences ``listed``) says what is wrong
    with its claim."""
    out: list[tuple[Span, _Why]] = []
    lead = False  # 「經審查，有下列情事：」 names no claim: it is no objection beside those it announces
    ended = False  # 「10. 請求項 10、11：…，該二項尚無不予專利之事由。」 is not part of what was said about claim 9
    pieces = _pieces(text, span, listed)
    owner = _owner(text, span)
    takes_up = [start for start, end in pieces if owner or _TAKES_UP_RE.match(flat(text[start:end]))]
    for start, end in pieces:
        piece = text[start:end]
        why = _NOTHING if _SUMS_UP_RE.match(piece) else _why(piece)
        if rows and not why:
            following = bisect_right(takes_up, start)
            why = _foretold(text, (start, takes_up[following] if following < len(takes_up) else span[1]), rows, owner)
        spared = clears(piece) or _leaves_alone(piece)
        fine = not why and _starts_line(text, start) and spared and bool(_TAKES_UP_RE.match(flat(piece)))
        if listed.intersection(sentences(text, (start, end))):  # an overview is no objection of its own
            why, fine = _NOTHING, True
        if out and _starts_line(text, start) and _closes(piece):
            continue
        if not out or fine or ended and why:
            out.append(((start, end), why))
            lead, ended = piece.rstrip().endswith(("：", ":")) and not claims_in(piece), fine
            continue
        (at, _end), before = out[-1]
        turns = why.articles or claims_about(piece) or _COUNTS_RE.match(piece) or owner and _starts_line(text, start)
        if why and before and why.differs(before) and turns:
            out.append(((start, end), why))
        elif lead and len(out) == 1:
            out[-1], lead = ((at, end), why or before), not why
        else:
            out[-1] = ((at, end), before or why)
    return out


def _closes(piece: str) -> bool:
    """Of no claim in particular: 「上開不具新穎性、不具進步性之情事，分別不符…」, 「屆期未申復者，…」."""
    said = flat(piece)
    if claims_in(said) or _names_document(said):
        return False
    return bool(_SUMS_UP_RE.match(said) and len(_why(said).kinds) > 1 or _WHAT_NOW_RE.search(said) and not _why(said))


_COMPARED_KINDS = {"novelty", "inventive_step"}
_OF_THE_TEXT_RE = re.compile(r"說明書|實施例|支持|明確|清楚|何謂|不明|前文|先行詞|申請時|圖式")


def _foretold(text: str, span: Span, rows: list[_Row], owner: set[int]) -> _Why:
    """What an overview says is wrong with the claims taken up here, if a reason follows:
    「請求項 1 為獨立項」 gives none. ``owner``: the claims of the heading, 「【請求項 1】」. Of two
    reasons it is the one that fits: older documents for one, the applicant's own text for the other."""
    said = flat(text[slice(*span)])
    opening = _TAKES_UP_RE.match(said)
    about = _numbers(opening["claims"]) if opening else owner
    if not about or clears(said) or _HAS_IT_RE.search(said) or not about <= set().union(*(r.claims for r in rows)):
        return _NOTHING
    against = {r.why for r in rows if about & r.claims}
    if len(against) > 1:
        documents = _names_document(said)
        against = {why for why in against if (documents if why.kinds & _COMPARED_KINDS else not documents and _OF_THE_TEXT_RE.search(said))}
    if len(against) != 1:
        return _NOTHING
    why = against.pop()
    return why if reasons_at(text, span, bool(_COMPARED_KINDS & why.kinds)) else _NOTHING


def _owner(text: str, span: Span) -> set[int]:
    """「【請求項 1】」, 「（一）請求項 5：」 on a line of its own: what stands below it is about that claim."""
    line = flat(_first_line(text, span))
    opening = _TAKES_UP_RE.match(line)
    return _numbers(opening["claims"]) if opening and not re.search(r"\w", line[opening.end() :]) else set()


def _claims_raised(text: str, span: Span, total: int | None, told: set[int]) -> set[int]:
    """``told``: those an overview has against this reason, for a stretch that only gives the reasons."""
    whole, title = text[slice(*span)], _TITLE_RE.match(text, *span)
    if title and text[title.end() : title.end() + 1] == "\n" and _starts_line(text, span[0]) and not _wraps(text, title.end()):
        whole = f"{title[0]}。{text[title.end() : span[1]]}"  # 「丁、申請專利範圍之記載」 on a line of its own
    if total and _ALL_CLAIMS_RE.search(flat(whole)):
        return set(range(1, total + 1))
    if told and not _objects(whole) and (named := claims_in(_of_this(whole)) & told):
        return named
    claims = _objected_claims(whole)
    for at in _pieces(text, span)[1:]:
        piece = _of_this(text[slice(*at)])
        opening = _TAKES_UP_RE.match(piece)
        if opening and not _SUMS_UP_RE.match(piece) and (_objects(piece) or not (clears(piece) or _leaves_alone(piece))):
            claims |= _claims_of_point(piece, _numbers(opening["claims"]))
    return claims


def _objected_articles(text: str) -> list[Article]:
    """Every article the notice objects with. Some print them only once, at the end: 「上開不具新穎性、不具進步性
    之情事，分別不符專利法第 22 條第 1 項第 1 款、第 22 條第 2 項之規定。」"""
    runs = _OBJECTED_LAW_RE.findall(_NOT_NOW_RE.sub("", flat(text)))
    return sorted({a for run in runs for a in _article_list(run)})


def _named_elsewhere(printed: list[Article], grounds: list[str]) -> list[Article]:
    """The one article that stands for this reason in the whole notice."""
    fitting = ([a for a in printed if ground in _GROUNDS.get((a[0], a[2]), ())] for ground in grounds)
    return [fit[0] for fit in fitting if len(fit) == 1]


def _objection(text: str, raised: _Raised, rows: list[_Row], printed: list[Article]) -> ObjectionText:
    whole = text[slice(*raised.span)]
    laws = _laws(whole)
    grounds = grounds_in("、".join(map(_law_name, laws)), _NOT_NOW_RE.sub("", flat(whole))) or sorted(raised.why.kinds)
    title = ""
    for at in reversed(raised.over):
        if laws:
            break
        laws = [a for a in _laws(text[slice(*at)]) if set(_GROUNDS.get((a[0], a[2]), ())) & set(grounds)]
        if not title and _topic(text[slice(*at)]).kinds & set(grounds):
            title = _first_line(text, at)
    if not laws:
        laws = next((r.articles for r in rows if raised.claims <= r.claims and r.why.kinds & set(grounds)), ())
        laws = laws or _named_elsewhere(printed, grounds)
    names = tuple(map(_law_name, laws))
    compared = bool({"novelty", "inventive_step"} & set(grounds))
    return ObjectionText(
        span=raised.span,
        text=whole.strip(),
        claims=frozenset(raised.claims),
        laws=names,
        grounds=tuple(grounds or ["other"]),
        parts=_parts(text, raised.span, raised.claims, "、".join(names) or title, compared),
    )


def _only_announces(text: str, raised: _Raised, others: list[_Why]) -> bool:
    """It names no claim, says that the reasons come later, and they do: ``others``."""
    here = raised.why
    told = here.articles <= set().union(*(w.articles for w in others)) if here.articles else False
    return (told or here.kinds <= set().union(*(w.kinds for w in others))) and bool(
        _ANNOUNCES_RE.search(flat(text[slice(*raised.span)]))
    )


def _without_told(found: list[ObjectionText]) -> list[ObjectionText]:
    """Each without the claims it only counts, where another paragraph gives the reason against them:
    「從而，請求項 1 至 3…」 closes one about 2 and 3."""
    given: dict[tuple[str, int], set[int]] = {}  # which objections give a reason of its own for a claim
    for n, o in enumerate(found):
        for key in ((ground, c) for p in o.parts if not p.others for c in p.claims for ground in o.grounds):
            given.setdefault(key, set()).add(n)
    out = []
    for n, o in enumerate(found):
        counted = {c for p in o.parts if p.others for c in p.claims}
        gone = {c for c in counted if any(given.get((ground, c), set()) - {n} for ground in o.grounds)}
        parts = [replace(p, claims=p.claims - gone) if p.others else p for p in o.parts]
        parts = [p for p in parts if p.claims or not o.claims]
        out.append(replace(o, claims=o.claims - gone, parts=tuple(parts)) if gone and parts else o)
    return out


def objections_in(text: str) -> list[ObjectionText]:
    """Every objection of the notice, in its order.

    Read by rules, never by the model: which claims are in trouble — and above
    all which are NOT — is exactly what an applicant would act on. A paragraph that
    also says 「其餘…未發現不予專利理由」 (two paragraphs run together by a pasted or
    recognised text) still raises its objection.

    Every examiner arranges a notice in another way. What holds for all of them: a heading
    gives the reason for what stands below it, unless that names one of its own."""
    total = total_claims(text)
    raised: list[_Raised] = []
    rows, listed = _overviews(text)
    concluded = _conclusions(text)
    over: list[_Over] = []
    for span, depth in _outline(text):
        para = text[slice(*span)]
        over = [o for o in over if o.depth < depth]
        rest = "".join(text[slice(*at)] for at in sentences(text, span) if at not in listed) if listed else para
        if not rest.strip():
            continue  # all of it is an overview
        here = _Over(span, depth, _topic(para))
        above = next((o for o in reversed(over) if o.why), None)
        parent = above.raised if above else None
        over.append(here)
        if depth < 1 and not raised and not claims_in(para) and not _laws(para) and _objects(text[span[1] :]):
            continue  # 「主旨：…仍有不准專利事由，請於…」 only announces them
        found = [(at, why) for at, why in _by_reason(text, span, rows, listed) if why]
        headings = [o.span for o in over[:-1]]
        heading = here.why or (above.why if above else _NOTHING)
        if not found and heading and _takes_up(para):
            found = [(span, heading)]  # the title says what is wrong with it
        elif not found and _objects(_APPLICANT_SAID_RE.sub("", flat(rest))):
            found = [(span, _why(rest) or _Why(frozenset(), frozenset({"other"})))]
        elif not found and concluded and (why := _foretold(text, span, concluded, set())):
            found = [(span, why)]
        owner = _owner(text, span)
        concludes = _SUMS_UP_RE.match(para) or any(text[slice(*row.at)] == para.strip() for row in concluded)
        for at, why in found:
            claims = _claims_raised(text, at, total, set().union(*(r.claims for r in rows if r.why.kinds & why.kinds)))
            if at[0] > span[0] and _COUNTS_RE.match(text[slice(*at)]) and (opening := _TAKES_UP_RE.match(flat(para))):
                claims = _numbers(opening["claims"])
            claims = owner or claims
            known = [r for r in raised if not r.why.differs(why)]
            if known and concludes and claims <= set().union(*(r.claims for r in known)):
                continue
            if above and parent and not why.differs(parent.why) and claims <= parent.may_name:
                if raised[-1] is parent:
                    parent.span = (parent.span[0], at[1])
                    parent.claims |= claims
                else:  # another objection stands between them
                    raised.append(replace(parent, span=at, claims=claims))
                    above.raised = parent = raised[-1]
                continue
            if parent and not parent.claims and parent in raised:
                raised.remove(parent)  # 「二、本案有下列不予專利之理由：」
            raised.append(_Raised(at, why, headings, claims, claims))
            here.raised, here.why = raised[-1], why
    raised = [r for r in raised if r.claims or not _only_announces(text, r, [x.why for x in raised if x.claims])]
    printed = _objected_articles(text)
    out = [_objection(text, r, rows, printed) for r in raised]
    out = _without_told(out)
    for row in rows:
        if left := row.claims.difference(*(o.claims for o in out if row.told_by(o))):
            out.append(row.as_objection(text, NoticeIndex(text), left))
    return sorted(out, key=lambda o: o.span)


_THE_OTHERS_RE = re.compile(r"其餘|其他(?:之)?請求項")


def cleared_claims(text: str, objections: list[ObjectionText]) -> list[int]:
    """Claims the notice itself says it found no objection to.

    Saying "this one is fine" is the most dangerous thing the page can get
    wrong, so it is said only when every objection was read down to its claim
    numbers. A notice with no recognised objection, or with one whose claims
    could not be read, clears nothing."""
    if not objections or any(not o.claims for o in objections):
        return []
    challenged = set().union(*(o.claims for o in objections))
    total = total_claims(text)
    _rows, listed = _overviews(text)  # says nothing of the paragraph it stands in
    fine: set[int] = set()
    for span in paragraphs(text):
        para = flat("".join(text[slice(*at)] for at in sentences(text, span) if at not in listed))
        if not clears(para):
            continue
        if _objects(para):
            # Mixed with an objection, and which claims are meant is a guess, unless a point of its own
            # says it: 「10. 請求項 10、11：…，該二項目前尚無不予專利之事由。」
            for start, end in _pieces(text, span):
                piece = flat(text[start:end])
                if _starts_line(text, start) and _TAKES_UP_RE.match(piece) and clears(piece) and not _objects(piece):
                    fine |= claims_about(piece)
            continue
        excepted = _EXCEPT_RE.search(para)
        named = claims_in(_EXCEPT_RE.sub("", para))
        if not named and total and (excepted or _THE_OTHERS_RE.search(para)):
            named = set(range(1, total + 1)) - claims_in(excepted[0] if excepted else "")
        fine |= named
    rows_said = (_row_said(text, row) for row in _table_rows(text, (0, len(text))))
    fine = fine.union(*(claims_in(row) for row in rows_said if only_clears(row)))
    return sorted(fine - challenged)


# ---------------------------------------------------------------------------
# The period
# ---------------------------------------------------------------------------

_BLOCK_BREAK_RE = re.compile(r"\n\s*\n|\n(?=\s{0,8}(?:主旨|說明|附件|速別|主文)\s{0,4}[:：])")


def period_quote(text: str) -> str | None:
    """The sentence that sets this letter's period, cut verbatim."""
    kind = tw_notice.notice_type(text)
    wanted = tw_notice.printed_period(text, kind)
    if wanted is None:
        return None
    for m in re.finditer(r"[^。]+。", text):
        # A sentence may be wrapped over lines (PDF text), but a blank line
        # above it belongs to the header block, not to the sentence. PDF text
        # often has no blank lines; there the letter's own headings end a block.
        sentence = _BLOCK_BREAK_RE.split(m.group(0))[-1]
        if tw_notice.printed_period(sentence, kind) == wanted:
            return sentence.strip()[:1000]
    return None
