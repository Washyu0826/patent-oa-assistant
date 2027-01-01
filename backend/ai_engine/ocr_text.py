"""From recognised words to a letter that reads like the original.

A recogniser returns words and boxes. Taken as plain text that is one space
between every two Chinese characters, numbers in pieces ("1 14 年") and a line
break wherever the paper ran out — and then no rule finds the issue date, the
period or the paragraph an objection stands in. This module puts back what the
boxes show:

* a space only where the paper has one;
* wrapped lines joined into paragraphs, while every numbered head (「(二)」,
  「二、」) and every header line (「發文日期：…」) keeps a line of its own, which
  is what ``notice_text.paragraphs`` cuts by;
* the numerals recognisers drop: a line that starts with a bare 「、」 has lost
  its 一/二/三, one that starts with 「(、)」 after 「(三)」 its 四, and the
  numbering says which;
* the handful of confusions that have only one possible reading where they
  stand (「II5 年」, 「發文字豌」, a full stop read as 「·」), and what falls off the
  end of a line: the last 「。」 of a numbered paragraph, the 「日」 of the issue
  date.

Everything else is left as recognised. The applicant is shown the result next to
the photo and corrects it before anything is analysed.
"""

from __future__ import annotations

import re
import statistics
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass
class OcrWord:
    line: int  # the recogniser's own line number
    x: int
    y: int
    w: int
    h: int
    text: str


@dataclass
class OcrPage:
    width: int = 0
    height: int = 0
    angle: int = 0
    words: list[OcrWord] = field(default_factory=list)


@dataclass
class _Row:
    text: str
    left: float
    right: float
    y: float  # where the line begins; in a slanted photo it does not stay there
    height: float


_NUMERALS = "一二三四五六七八九十"
_HEAD_RE = re.compile(rf"[（(][{_NUMERALS}]{{1,3}}[)）]|[{_NUMERALS}]{{1,3}}、")
_TOP_HEAD_RE = re.compile(rf"([{_NUMERALS}]{{1,3}})、")
# Not 「如說明一|(二)所述」 broken over a line.
_SUB_HEAD_RE = re.compile(rf"[（(]([{_NUMERALS}]{{1,3}})[)）](?![所之及與或、，。；項款點])")
# What a thin 一 or 二 between brackets comes out as.
_THIN = {"-": "一", "—": "一", "–": "一", "―": "一", "ー": "一", "－": "一", "_": "一", "=": "二", "＝": "二", "ニ": "二"}
_THIN_HEAD_RE = re.compile(r"^([（(])([-—–―ー－_=＝ニ])([)）])")
# All that is left of a numeral between brackets: a mark, or a character that looks
# like it. A look-alike counts only where that very numeral is due.
_BRACKETS_RE = re.compile(r"[（(]\s?(\S)\s?[)）]")
_MARKS = "、，,.。．·・•'`‘’˙~～^ˇ;；:："
_LOOKS_LIKE = {"三": "≡ミ彡", "四": "口囗ロ匹西", "五": "玉王", "六": "大穴", "七": "匕", "八": "人入ハ", "九": "丸几", "十": "+＋"}
# 「、旨：」 and 「、明：」 are 主旨 and 說明, not heads without their numeral.
_LABEL_REST_RE = re.compile(rf"[{re.escape(_MARKS)}]?\s?([旨明])\s?(?=[:：])")
_LABEL_RE = re.compile(
    r"(?:機關地址|地址|聯絡人|承辦人|聯絡電話|電話|傳真|受文者|發文日期|發文字號|速別|密等[^：:]{0,16}"
    r"|附件|主旨|說明|理由|主文|正本|副本|申請案號|申請人|代理人|發明名稱)\s?[:：]"
)
_TERMINAL = tuple("。：:；;！？")
# Paragraphs written in sentences; everything else is letterhead.
_SENTENCES_RE = re.compile(rf"{_HEAD_RE.pattern}|主旨")

# In 標楷體 the digits 1 and 0 come out as letters or a roman numeral. They are
# read back only where a number must stand, so 「化合物 II」 stays as it is.
_DIGITISH = str.maketrans({**dict.fromkeys("Il|｜∣丨Ⅰ", "1"), "O": "0", "Ⅱ": "11"})
_DIGITISH_RE = re.compile(r"(?<![A-Za-z0-9])[0-9IlO|｜∣丨ⅠⅡ]{1,14}(?![A-Za-z0-9])")
_NUMBER_BEFORE_RE = re.compile(r"(?:第|民國|請求項|引證|[0-9年月、至及和~～(])\s?$")
_NUMBER_AFTER_RE = re.compile(r"\s?(?:年|月|日|號|豌|項|條|個月|元|份|頁|件)")
_DOT_LABEL_RE = re.compile(r"([^·・•]{2,16}?)\s?[·・•]")
_DOT_STOP_RE = re.compile(r"(?<=[一-鿿」』)）])\s?[·・•](?=\s?(?:[一-鿿「『(（]|$))")
# 「文到次日起」 starts the period; nothing else stands between 次 and 起.
_NEXT_DAY_RE = re.compile(r"(?<=文到次)[0O口曰目](?=起)")
_ISSUE_DATE_RE = re.compile(r"(發文日期：中)\s?華?\s?(民國.*月\s?\d{1,2})\s?日?$")
_UNFINISHED = tuple("（(「『、，")
# Simplified look-alikes this recogniser returns for a Traditional letter.
_TRADITIONAL = str.maketrans("词证说説请项条号发专审书", "詞證說說請項條號發專審書")
_FULL = {",": "，", ":": "：", ";": "；"}
_MAX_CHARS = 60_000


def _is_cjk(ch: str) -> bool:
    return bool(ch) and (unicodedata.east_asian_width(ch) in "WF" or ch in "「」『』…")


def _is_latin(ch: str) -> bool:
    return ch.isascii() and ch.isalnum()


def _row_text(words: list[OcrWord], size: float) -> str:
    out = words[0].text
    for before, word in zip(words, words[1:], strict=False):
        gap = word.x - (before.x + before.w)
        a, b = before.text[-1:], word.text[:1]
        if _is_latin(a) and _is_latin(b):
            # "1 14" is one number set wide, "35 U" is two words.
            wide = gap > (0.65 if a.isdigit() and b.isdigit() else 0.3) * size
        elif _is_cjk(a) and _is_cjk(b):
            wide = gap > 1.3 * size  # 「林大川　君」
        else:
            wide = gap > 0.9 * size
        out += (" " if wide else "") + word.text
    return out


def _middle(words: list[OcrWord]) -> float:
    return statistics.mean(w.y + w.h / 2 for w in words)


def _level(words: list[OcrWord], x: float, size: float) -> float:
    """How high a line runs at ``x``: the middle of the characters around it. Small
    marks do not count, 「，」 sits at the foot of its line."""
    tall = [w for w in words if w.h > 0.6 * size] or words
    nearest = sorted(tall, key=lambda w: abs(w.x + w.w / 2 - x))[:5]
    return statistics.median(w.y + w.h / 2 for w in nearest)


def _without_specks(lines: list[list[OcrWord]]) -> list[list[OcrWord]]:
    """Drop a stray mark read beside the paper ("i." on the desk): two or three
    Latin characters lying wholly outside the column of text."""

    def is_speck(ws: list[OcrWord]) -> bool:
        text = "".join(w.text for w in ws)
        return len(text) <= 3 and text.isascii()

    body = [w for ws in lines if not is_speck(ws) for w in ws]
    if not body:
        return lines
    left, right = min(w.x for w in body), max(w.x + w.w for w in body)
    return [ws for ws in lines if not is_speck(ws) or (ws[0].x < right and ws[-1].x + ws[-1].w > left)]


def _rows(page: OcrPage) -> list[_Row]:
    """Visual rows, top to bottom. A recogniser splits a row at a wide gap."""
    by_line: dict[int, list[OcrWord]] = {}
    for word in page.words:
        if word.text.strip():
            by_line.setdefault(word.line, []).append(word)
    lines = _without_specks(list(by_line.values()))
    if not lines:
        return []
    size = max(1, statistics.median(w.h for ws in lines for w in ws))
    rows: list[list[OcrWord]] = []
    for ws in sorted(lines, key=_middle):
        for row in reversed(rows[-3:]):
            # Compared where the two meet: in the middle of the gap between them, or
            # of what they share. By their averages, the right half of a line that
            # rises to the right would come before the left half.
            x = (
                max(min(w.x for w in ws), min(w.x for w in row))
                + min(max(w.x + w.w for w in ws), max(w.x + w.w for w in row))
            ) / 2
            if abs(_level(row, x, size) - _level(ws, x, size)) < 0.45 * size:
                row.extend(ws)
                break
        else:
            rows.append(list(ws))
    out = []
    for ws in rows:
        ws.sort(key=lambda w: w.x)
        out.append(
            _Row(
                text=_tidy(_row_text(ws, size).strip()),
                left=min(w.x for w in ws),
                right=max(w.x + w.w for w in ws),
                y=_level(ws, ws[0].x, size),
                height=size,
            )
        )
    return out


def _tidy(text: str) -> str:
    """Punctuation as a Chinese letter prints it, and the unambiguous misreadings."""
    text = _THIN_HEAD_RE.sub(lambda m: m[1] + _THIN[m[2]] + m[3], text.translate(_TRADITIONAL))

    def number(m: re.Match[str]) -> str:
        token = m[0]
        if token.isdecimal():
            return token
        stands_for_one = _NUMBER_AFTER_RE.match(m.string, m.end()) or (
            _NUMBER_BEFORE_RE.search(m.string[: m.start()])
            # A lone stroke after 第 is a 1; letters alone could be a formula.
            and (any(c.isdecimal() for c in token) or not token.isalpha())
        )
        return token.translate(_DIGITISH) if stands_for_one else token

    text = _DIGITISH_RE.sub(number, text)
    text = re.sub(r"(?<=[0-9字])(\s?)豌", lambda m: m[1] + "號", text)
    text = _NEXT_DAY_RE.sub("日", text)
    label = _DOT_LABEL_RE.match(text)
    if label and _LABEL_RE.fullmatch(label[1] + "："):
        text = label[1] + "：" + text[label.end() :]
    text = _DOT_STOP_RE.sub("。", text)

    def full(m: re.Match[str]) -> str:
        before, after = m.string[: m.start()][-1:], m.string[m.end() :][:1]
        if before.isdecimal() and after.isdecimal():
            return m[0]
        return _FULL[m[0]] if _is_cjk(before) or _is_cjk(after) else m[0]

    text = re.sub(r"(?<=[^\x00-\x7f])\s+(?=[,:;])", "", text)
    text = re.sub(r"[,:;]", full, text)
    text = re.sub(r"\s+(?=[，。；：、」』）])|(?<=[「『（])\s+", "", text)
    return _ISSUE_DATE_RE.sub(lambda m: f"{m[1]}華{m[2]}日", text)


def _join(a: str, b: str) -> str:
    """Two halves of a wrapped line. Letters need a space, a cut number does not."""
    x, y = a[-1:], b[:1]
    return f"{a} {b}" if x.isascii() and x.isalpha() and y.isascii() and y.isalpha() else a + b


_ORDER = [*_NUMERALS, *("十" + n for n in _NUMERALS[:9]), "二十"]


def _next_numeral(previous: str | None) -> str:
    return _ORDER[min(_ORDER.index(previous) + 1, len(_ORDER) - 1)] if previous in _ORDER else _ORDER[0]


def _with_numeral(text: str, due: str) -> str:
    """「(、)本案請求項3…」 with the numeral that is due there. Without it the
    paragraph would run into the one before: a claim that is objected to, and
    those that are not, in one sentence."""
    m = _BRACKETS_RE.match(text)
    lost = m and (m[1] in _MARKS or m[1] in _LOOKS_LIKE.get(due, ""))
    return f"({due}){text[m.end() :]}" if lost else text


def _with_beginning(text: str, due: str) -> str:
    """The first character of a paragraph where it was lost: that of a label, or the
    numeral ``due`` in front of a bare 「、」."""
    if rest := _LABEL_REST_RE.match(text):
        return {"旨": "主旨", "明": "說明"}[rest[1]] + text[rest.end() :]
    return due + text if text.startswith("、") else text


def _paper_edge(rows: list[_Row]) -> Callable[[_Row], float]:
    """Where the text column ends, at the height of a given row.

    Not simply the longest line: a photo taken at a slant makes the paper wider
    at the bottom, and a comma may hang over the edge. The edge is the straight
    line most full rows end on, with at most a stray row beyond it."""
    near = 1.2 * rows[0].height
    best: tuple[int, float, float] | None = None
    # A letter has some 40 rows. Of a page crammed with tiny print a sample will
    # do: trying every pair would keep the server busy for minutes.
    tried = rows[:: len(rows) // 50 + 1]
    for i, a in enumerate(tried):
        for b in tried[i + 1 :]:
            if b.y <= a.y:
                continue
            slope = (b.right - a.right) / (b.y - a.y)
            if abs(slope) > 0.2:
                continue
            off = [r.right - (a.right + slope * (r.y - a.y)) for r in rows]
            on, beyond = sum(abs(o) <= near for o in off), sum(o > near for o in off)
            if on >= 3 and beyond <= max(1, len(rows) // 20) and (best is None or on > best[0]):
                best = on, slope, a.right - slope * a.y
    if best is None:
        longest = max(r.right for r in rows)
        return lambda _row: longest
    _on, slope, start = best
    return lambda row: start + slope * row.y


def letter_text(pages: list[OcrPage]) -> list[str]:
    """One text per page, paragraphs restored (see the module docstring)."""
    out: list[str] = []
    last_top = last_sub = None  # the numbering runs on over the pages
    for page in pages:
        rows = _rows(page)
        if not rows:
            out.append("")
            continue
        edge = _paper_edge(rows)
        left = min(r.left for r in rows)
        pitch = statistics.median([b.y - a.y for a, b in zip(rows, rows[1:], strict=False)] or [0])
        paragraphs: list[str] = []
        previous: _Row | None = None
        for row in rows:
            text = _with_numeral(row.text, _next_numeral(last_sub))
            so_far = paragraphs[-1] if paragraphs else ""
            stops = so_far[-1:] in _TERMINAL
            sub = _SUB_HEAD_RE.match(text)
            # What a new paragraph begins with; a bare 「、」 has lost its numeral.
            opens = bool(sub or _TOP_HEAD_RE.match(text) or _LABEL_RE.match(text)) or text.startswith("、")
            if previous is None:
                ended, running = True, False
            else:
                # Characters that would still have fitted on the line before.
                room = (edge(previous) - previous.right) / previous.height
                running = bool(_SENTENCES_RE.match(so_far)) or (
                    previous.right - left > 0.6 * (edge(previous) - left) and not _LABEL_RE.match(so_far)
                )
                # A sentence does not end in mid-air because its line is a little
                # short: a long number moves to the next line whole. So a little is
                # enough only after a full stop or before the next head.
                short = room > (8 if running and not stops and not opens else 3)
                ended = (short or row.y - previous.y > 1.6 * max(pitch, 1)) and (
                    # Half a line left empty and a head below: that comma was a full stop.
                    so_far[-1:] not in _UNFINISHED or (opens and room > 8)
                )
            if ended or stops:
                text = _with_beginning(text, _next_numeral(last_top))
            starts = (
                ended
                or (stops and bool(_HEAD_RE.match(text)))
                # 「(四)」 after 「(三)」 is a head even where the full stop before it was
                # lost. 「二、」 is not: 「引證一、|二、三之組合」 breaks there too.
                or (sub is not None and sub[1] == _next_numeral(last_sub))
                or (bool(_LABEL_RE.match(text)) and (stops or not running))
            )
            if starts:
                paragraphs.append(text)
                if m := _TOP_HEAD_RE.match(text):
                    last_top, last_sub = m[1], None
                elif sub:
                    last_sub = sub[1]
            else:
                paragraphs[-1] = _join(so_far, text)
            previous = row
        after = [*paragraphs[1:], None]
        last_page = page is pages[-1]
        out.append(
            "\n".join(_closed(p, n, last_page) for p, n in zip(paragraphs, after, strict=True))[:_MAX_CHARS]
        )
    return out


def _closed(paragraph: str, following: str | None, last_page: bool) -> str:
    """Put back the 「。」 a numbered paragraph ended on: small, at the edge of the
    paper, it is what gets lost most often. Only where the paragraph is known to
    end — another head or header line follows, or the letter is over. At the foot
    of a page the sentence may run on."""
    ends = last_page if following is None else _HEAD_RE.match(following) or _LABEL_RE.match(following)
    sentence = ends and len(paragraph) > 20 and _SENTENCES_RE.match(paragraph)
    return paragraph + "。" if sentence and "一" <= paragraph[-1] <= "鿿" else paragraph


def plain_to_page(text: str) -> OcrPage:
    """Lines without boxes (Tesseract's plain output) as a page: every character
    one unit wide, so the same rules decide what is a wrapped line."""
    page = OcrPage()
    for n, line in enumerate(text.splitlines()):
        x = 0
        for token in re.findall(r"[!-~]+|[^\s!-~]", line):
            width = sum(20 if _is_cjk(c) else 10 for c in token)
            page.words.append(OcrWord(n, x, n * 40, width, 20, token))
            x += width
    return page
