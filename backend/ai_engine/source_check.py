"""The code's check of one plain sentence: does the notice bear it out?

The model points at a passage and explains it. Before anybody reads the explanation, this
file looks whether the passage exists, whether every claim, article, document and figure
of the sentence stands in the same part of the notice, whether the sentence says that all
is well where the notice objects, and whether it gives the reason the article stands for.
A sentence that fails is not shown. ``explain`` describes what this does not prove.

No model, no settings, only the standard library: the server and the web trial, where a
visitor can try to get a wrong sentence past it, run this same file.
"""

from __future__ import annotations

import re
import unicodedata
from typing import NamedTuple

from backend.ai_engine import notice_text, statements
from backend.ai_engine.citation_patterns import extract_citations
from backend.ai_engine.notice_text import NoticeIndex, Part, Span, fold

MAX_PLAIN_CHARS = 300

# The paragraph raises an objection. A sentence that says the opposite names no
# wrong fact and is still the most dangerous one the page could show.
_ALL_CLEAR_RE = re.compile(
    r"沒有?問題|沒有(?:意見|疑慮)|(?:不用|不必|無須|不須)(?:再)?擔心"
    r"|(?:不用|不必|不需要|無須|不須)(?:再)?(?:回覆|回信|處理|理會|修改|做(?=任何|什麼|回應|處理|修改|[，,。！!]|$))"
    r"|(?:可以|會|已經|直接|就能)核准"
    r"|(?<!不)(?<!沒)(?<!未)(?<!沒有)(?:符合(?:規定|專利法|要求)|具有?(?:進步性|新穎性))"
)


# No notice says how likely a patent is.
_FORECAST_RE = re.compile(r"機率|勝算|成功率|把握|過關|(?:通過|核准|拿到(?:專利)?)的?(?:機會|可能)")

# Each article is a reason of its own, and an applicant told the wrong one repairs
# the wrong thing: 22(1) is "not new", 22(2) "too easy to think of". 「這個特徵已經被公開過」 can
# go with either; 「你的請求項 1 已經被公開過」 cannot.
_ALL_OF_IT = r"(?:(?:你的|這個|整個)(?:發明|設計|產品|做法)|請求項\s?\d[\d、和到與及至 ]*|第\s?\d[\d、和到與及至 ]*項)(?:的內容)?"
_SAID_REASON = {
    "not_new": re.compile(
        r"不夠新|不新穎|新穎性|不是新的"
        rf"|{_ALL_OF_IT}(?:早就|早已|已經|都|也|就)*(?:被(?:別人|人家)?|有人|別人)?(?:公開|做)過(?!程)"
    ),
    "too_easy": re.compile(r"[容輕]易[^，。]{0,14}(?:想到|做出|做到|完成)|想得到"),
}
_NOT_NEW_ENDING_RE = re.compile(r"[，,][^，,。]{0,14}(?:不夠新穎?|不新穎|不是新的(?:東西|技術)?了?)(?=。?$)")
# The model likes to close with 「太容易想到」 and runs it into the words before it: 「你的發明跟以前的
# 技術相比，太容易想到」, 「跟它太容易想到」. One sentence in twenty. 「跟第一份舊文件相比」 says something.
_SAYS_NOTHING_RE = re.compile(
    r"跟(?:它|(?:以前|之前|過去|舊有)的?(?:技術|東西|做法|內容)?)(?:相比)?[，,]?(?:差別|差異)?(?=太容易想到)|就(?=很容易就)"
)


def given_reasons(paragraph: str) -> set[str]:
    """The reasons above that the paragraph gives. Empty where it does not say."""
    names = {"novelty": "not_new", "inventive_step": "too_easy"}
    return {names.get(ground, "other") for ground in notice_text.grounds_in(paragraph)}


def wrong_reason(plain: str, paragraph: str) -> bool:
    given = given_reasons(paragraph)
    return bool(given) and any(rx.search(plain) and name not in given for name, rx in _SAID_REASON.items())


def _without_wrong_ending(plain: str, paragraph: str) -> str:
    """「…很容易就能想到，所以不夠新穎。」 → 「…很容易就能想到。」

    The local model is told not to say this and closes one sentence in five on
    article 22(2) with it. What stays is its own sentence, and only if that gives
    the right reason; nothing is added."""
    if not wrong_reason(plain, paragraph):
        return plain
    rest = _NOT_NEW_ENDING_RE.sub("", plain)
    right = [rx for name, rx in _SAID_REASON.items() if name in given_reasons(paragraph)]
    return rest if any(rx.search(rest) for rx in right) else plain


def _cites(said: str, paragraph: str) -> bool:
    """Every article of ``said`` is printed in the paragraph. One without its 項
    (「第 22 條」) stands for any of them."""
    printed = notice_text.articles_in(paragraph)
    printed |= {(number, sub, "") for number, sub, _para in printed}
    return notice_text.articles_in(said) <= printed


def _dates_fit(said: str, printed: str) -> bool:
    """「108 年 3 月 16 日」 is no day of a passage with 「108 年 1 月 16 日」 and 「109 年 3 月 6 日」, though
    every number of it is there."""
    known = notice_text.dates_in(printed)
    return all(
        any(all(a == b or not a or not b for a, b in zip(date, day, strict=True)) for day in known)
        for date in notice_text.dates_in(said)
    )


def _ranges_fit(said: str, printed: str) -> bool:
    """「5 到 8 公分」 is no range of a passage with 「5 至 12 公分」 and 「8 公分」."""
    known = notice_text.ranges_in(printed)
    return not any(
        unit == other and len({low, high} & {*limits}) == 1
        for low, high, unit in notice_text.ranges_in(said) - known
        for *limits, other in known
    )


def _document_belongs(doc: str, paragraph: str, index: NoticeIndex) -> bool:
    """``doc`` is printed in this paragraph, or listed elsewhere in the notice
    under a label (「引證一」) this paragraph uses."""
    needle = fold(doc)
    if needle in fold(paragraph):
        return True
    at = index.folded.find(needle)
    label = notice_text.last_label(index.folded[max(0, at - 20) : at]) if at >= 0 else None
    return label in notice_text.documents_in(paragraph)


def _documents_fit(text: str, paragraph: str) -> bool:
    """「第三份舊文件」 is the 引證三 of this paragraph, and 「三份舊文件」 are not two."""
    which, how_many = notice_text.documents_said(text)
    cited = notice_text.documents_in(paragraph)
    unnumbered = not cited and "引證" in paragraph  # 「依上述引證之組合」
    return which <= cited and (how_many <= len(cited) or unnumbered)


# 「第二份舊文件沒有提到」, 「第三份就有」: the first verb after it. 「跟第一份沒有差別」 says that
# it has the same.
_IT_RE = re.compile(
    r"(?P<lacks>沒(?:有)?(?!差|不同|兩樣|什麼|問題|特別|困難)|缺少|少了|找不到|看不到)"
    r"|(?P<neither>結合|合起來|合併|組合|湊|加[進到])|(?P<has>有|寫|出現|提到|講到|畫|會|用|的)"
)
# 「探針寫在第二份舊文件」, 「靠板沒出現在第一份」
_FOUND_IN_IT_RE = re.compile(
    r"(?:(?P<lacks>(?:沒有?|未曾?|不)(?:寫|出現|畫|記載|見|提)到?)|(?P<has>寫|出現|畫|記載|見))?(?:在|於|到)\s?$|(?:跟|和|與)\s?$"
)
# 「把濾膜裝在第一份舊文件的進氣孔上」 is what somebody would do, not what the document shows.
_DOES_RE = re.compile("[把將拿]")
_CLAUSE_RE = re.compile(r"[，。；;：:]|,(?!\d{3}(?!\d))|但是?|不過")  # not in 「15,000 公厘」
_WORDS_RE = re.compile(r"[\u3400-\u9fff]{2,}")
_ANY_THING = {"材料", "材質", "構件", "元件", "零件", "方式", "方法", "做法", "結構", "構造", "裝置", "技術", "設計", "產品", "功能", "部分"}


def _terms(words: str, passage: str) -> set[str]:
    """The longest stretches of ``words`` that the passage has too, two characters or more, and
    that name something."""
    out: set[str] = set()
    for run in _WORDS_RE.findall(words):
        done = 0
        for start in range(len(run) - 1):
            end = start + 1
            while end < len(run) and run[start : end + 1] in passage:
                end += 1
            if end - start > 1 and end > done:
                out.add(run[start:end])
                done = end
    return out - _ANY_THING


# 「以警示燈取代蜂鳴器」, 「以之替換縫線」; in plain words 「把蜂鳴器換成警示燈」, 「用警示燈代替蜂鳴器」.
_FOR_RE = re.compile(r"以(?P<new>[^，,。；;：:以]{1,20}?)(?:取代|替換|替代|代替|置換|更換)(?P<old>[^，,。；;：:]{1,20})")
_CHANGED_RE = re.compile(
    r"(?:把|將|從)(?P<old>[^，,。；;：:]{1,30}?)(?:換成|換為|改成|改為|改用|換用)(?P<new>[^，,。；;：:]{1,20})"
    r"|用(?P<new_>[^，,。；;：:]{1,20}?)(?:取代|代替|替換|換掉)(?P<old_>[^，,。；;：:]{1,20})"
)


def swapped(plain: str, passage: str) -> str:
    """What was there before and what takes its place, the wrong way round: the words of the
    passage (「以警示燈取代蜂鳴器」), or nothing."""
    for said in _CHANGED_RE.finditer(notice_text.flat(plain)):
        old, new = said["old"] or said["old_"], said["new"] or said["new_"]
        for meant in _FOR_RE.finditer(notice_text.flat(passage)):
            if _terms(new, meant["old"]) and not _terms(new, meant["new"]) and not _terms(old, meant["old"]):
                return meant[0]
        # 「你把玻璃纖維網布換成更耐熱的材料」, where the glass fibre is what the claim says, and nobody else.
        for sentence in re.split("[。\n]", notice_text.flat(passage)):
            if claimed := notice_text.recital(sentence):
                others = notice_text.flat(passage).replace(claimed, "\n")
                was, becomes = _terms(old, passage), _terms(new, passage)
                ours = was and all(t in claimed and t not in others for t in was)
                if ours and becomes and not any(t in claimed for t in becomes):
                    return sentence
    return ""


# 「你的發明跟以前的東西合起來，很容易就能想到」: what the examiner puts together are the old documents.
_YOURS = r"你(?:的|這個|這項|要求的)?\s?(?:發明|請求項\s?\d{0,3}|第\s?\d{1,3}\s?項|做法|設計|想法|東西|產品|內容)"
_TOGETHER = r"(?:結合|合起來|合在一起|組合|湊|加在一起)"
_WITH_YOURS_RE = re.compile(
    rf"[跟和與]\s?{_YOURS}[^，,。]{{0,8}}?{_TOGETHER}"
    rf"|{_YOURS}(?:的?(?:內容|做法|設計))?\s?[跟和與](?![^，,。]{{0,8}}[把將])[^，,。]{{0,24}}?{_TOGETHER}(?:起來)?(?!起來|的|之|後|出)"
)

# 「說明書裡沒有寫到」, where the examiner only says that the description does not support so wide a claim.
_NOT_WRITTEN_RE = re.compile(
    r"說明書(?:[裡中內]|裡面|上)?[^，,。；;]{0,8}?(?:沒有?|未|[找看]不到)[^，,。；;]{0,4}?(?:寫|提|記載|說|交代|出現|定義|解釋|列|[找看]到)"
)
_DESCRIPTION_LACKS_RE = re.compile(
    r"說明書(?:(?!支持|[但惟然])[^。；;]){0,40}?(?:[未無缺僅只]|沒有|不見|闕如)"
    r"|(?:[未無]|沒有|不見)(?![^。；;，,]{0,14}支持)[^。；;，,]{0,20}?說明書"
)

# 「範圍寫得太廣，撐不起說明書的內容」: it is the description that has to hold up the claim.
_HOLDS_UP_THE_DESCRIPTION_RE = re.compile(r"(?:撐不[起住]|撐不了|支持不了|不足以(?:支持|支撐))你?的?說明書")

# 「與申請人於同日就相同創作申請之新型」: the other application is the reader's own as well.
_BOTH_ARE_YOURS_RE = re.compile(r"(?:(?<!不同)(?<!不同之)申請人|同一人)[^，,。；;]{0,8}同一?日|一案兩請")
_SAME_DAY = r"(?:申請|同一?[天日]|專利|相同|一樣)"
_SOMEBODY = r"(?:別人|他人|其他人|另一個?人)"
_SOMEBODY_ELSES_RE = re.compile(rf"{_SOMEBODY}[^，,。；;]{{0,16}}?{_SAME_DAY}|{_SAME_DAY}[^，,。；;]{{0,12}}?{_SOMEBODY}")


def meant_instead(plain: str, passage: str) -> str:
    """What was turned round, where there are words for it; the second request names it."""
    if words := swapped(plain, passage):
        return f"原文是「{words}」"
    if sums := notice_text.miscounted(plain):
        return sums
    if _WITH_YOURS_RE.search(notice_text.flat(plain)):
        return "合起來的是那幾份舊文件，不是他的發明"
    if _NOT_WRITTEN_RE.search(plain) and not _DESCRIPTION_LACKS_RE.search(passage):
        return "原文沒有說「說明書沒有寫到」，只說說明書的內容撐不起來"
    if _HOLDS_UP_THE_DESCRIPTION_RE.search(plain):
        return "是說明書的內容撐不起這麼大的範圍，不是範圍撐不起說明書"
    if _SOMEBODY_ELSES_RE.search(plain) and _BOTH_ARE_YOURS_RE.search(notice_text.flat(passage)):
        return "兩件都是他自己申請的，沒有別人"
    return ""


# The notice says 「非屬一個廣義發明概念」, the sentence 「只是同一個大概念」.
_ONE_IDEA_RE = re.compile(
    r"(?P<no>[不沒非未要須能應][^，,。；;]{0,8})?(?:是|屬於?|算)(?:同一個?|同樣|相同|一樣)的?[^，,。；;]{0,4}(?:概念|發明|構想|想法)"
)


def _of_the_wrong_one(words: str, has: bool, which: set[int], passage: statements.Passage, whole: str) -> bool:
    """``words`` are said to be in the documents ``which``, or missing there, and the passage says
    the opposite, or says it of another one."""
    terms, says, of_another = _terms(words, whole), [], 0
    for term in terms:
        who = passage.who_has(term)
        if has:  # 「引證 1 之配方」 is one that document 1 has
            who |= {d: {True} for d in passage.calls_its(term)}
            if any(True in who[d] for d in who.keys() - which):
                of_another = max(of_another, len(term))
        says += [who] if who else []
    wrong = []
    for d in which:
        missing = any(who.get(d) == {not has} for who in says)
        if of_another and not any(d in who for who in says):
            # 「調整」 is said of the other one, but 「家長不用工具就能」 of this one.
            own = max((len(t) for t in terms if t in passage.about(d)), default=0)
            missing = missing or own <= of_another
        wrong.append(missing)
    # 「兩份舊文件裡的 X 和 Y」: each of them in one of the two is enough.
    return all(wrong) or (any(wrong) and (not has or bool(re.search("[都各]", words))))


# 「第二份舊文件寫的 1 秒，在你要求的 0.5 到 2 秒裡面」: from these words on the figures are the claim's.
_THE_CLAIMS_RE = re.compile(
    r"你|請求項|第\s?\d{1,3}\s?項|要求|符合|滿足|落[在入於]|範圍|[跟與比]|超過|[高低大小多少長短]於|接近"
    r"|和(?=[^，,]{0,16}(?:一樣|相同|差不多|接近|重疊))"
)
_LIES_BETWEEN_RE = re.compile(r"\d[^，,\d]{1,16}?(?P<at>在)\s?\d")  # 「寫的 1 秒剛好在 0.5 到 2 秒之間」


def _figures_of_another(words: str, which: set[int], passage: statements.Passage) -> bool:
    """「第二份舊文件寫了 0.5 秒」, where that is what the claim asks for, and document 2 has one second."""
    found = (_THE_CLAIMS_RE.search(words), _LIES_BETWEEN_RE.search(words))
    words = words[: min([len(words), *(m.start(m.lastindex or 0) for m in found if m)])]
    theirs = set().union(*(passage.figures_of(d) for d in which))
    units = {unit for _number, unit in theirs} - {"圖", "分之", "年", "月", "日"}
    return any(figure[1] in units and figure not in theirs for figure in notice_text.figures_in(words))


def _readings(words: str, verbs: list[re.Match]) -> list[tuple[str, bool]]:
    """What is said of a document, and whether it has it: 「的拉鍊外面沒有布片」 is a zip that is there
    and a cloth that is not."""
    first = verbs[0]
    then = next((v for v in verbs[1:] if v.lastgroup == "lacks" or v[0] == "有"), None)
    if first[0] == "的" and then and _WORDS_RE.search(words, then.end()):
        return [(words[: then.start()], True), (words[then.end() :], then.lastgroup == "has")]
    if first.lastgroup == "lacks" and _WORDS_RE.search(words, first.end()):
        return [(words[first.end() :], False)]
    return [(words, first.lastgroup == "has")]


def turned_round(plain: str, paragraph: str, heading: str = "") -> bool:
    """It says of a cited document what the examiner says of another one, or the opposite:
    「第一份舊文件已經有防護罩」, where only 引證 2 has it. Told by the words the two sentences share;
    a feature with another name in plain words is left to the second reading."""
    lines = [notice_text.flat(paragraph[slice(*s)]) for s in notice_text.sentences(paragraph, (0, len(paragraph)))]
    passage = statements.Passage(lines, heading)
    if meant_instead(plain, "\n".join(passage.own)):
        return True
    not_one = "unity" in notice_text.grounds_in(f"{heading}\n{paragraph}")
    if not_one and any(not m["no"] for m in _ONE_IDEA_RE.finditer(plain)):
        return True
    cited = notice_text.documents_in(f"{heading}\n{paragraph}")
    whole = fold(paragraph)
    for clause in _CLAUSE_RE.split(notice_text.flat(plain)):
        meant = notice_text.documents_meant(clause, cited, passage.names)
        ends = [start for start, _end, _which in meant[1:]] + [len(clause)]
        for i, ((start, end, which), stop) in enumerate(zip(meant, ends, strict=False)):
            words = clause[end:stop]
            verbs = list(_IT_RE.finditer(words))
            before = "" if i or _DOES_RE.search(clause[:start]) else clause[:start]
            if found := _FOUND_IN_IT_RE.search(before):  # 「靠板寫在第一份舊文件」
                words = f"{before} {words}"
                said = [(words, (verbs[0] if verbs else found).lastgroup == "has")] if verbs or found.lastgroup else []
            else:
                said = _readings(words, verbs) if verbs else []
            if verbs and verbs[0].lastgroup == "neither":
                continue
            if any(_of_the_wrong_one(words, has, which, passage, whole) for words, has in said):
                return True
            if any(has and _figures_of_another(words, which, passage) for words, has in said or [(words, not verbs)]):
                return True
    return False


def _refused(plain: str, body: str, heading: str, claims: frozenset[int], index: NoticeIndex) -> str | None:
    """Why the sentence may not be shown, or None. Everything it names must be in the
    paragraph it points at (``body``, under ``heading``), not merely somewhere in the notice;
    a claim, in what is said about ``claims``, not only in the list above it."""
    text, paragraph = unicodedata.normalize("NFKC", plain), f"{heading}\n{body}"
    if not notice_text.claims_said(text) <= notice_text.claims_in(body) | claims:
        return "claim_not_found"
    if not _cites(text, paragraph):
        return "law_not_found"
    documents = {*notice_text.publications_in(text), *extract_citations(text)}
    if not all(_document_belongs(d, paragraph, index) for d in documents) or not _documents_fit(text, paragraph):
        return "unsourced_reference"
    # The response period is the one thing said about the whole letter.
    printed = f"{paragraph}\n{notice_text.period_quote(index.text) or ''}"
    if not notice_text.figures_in(text) <= notice_text.figures_in(printed):
        return "unsourced_number"
    if not _dates_fit(text, printed) or not _ranges_fit(text, printed):
        return "unsourced_number"
    if not notice_text.bare_numbers_said(text) <= notice_text.numbers_in(paragraph):
        return "unsourced_number"
    if _ALL_CLEAR_RE.search(text):
        return "contradicts_notice"
    if _FORECAST_RE.search(text):
        return "added_facts"
    if wrong_reason(text, paragraph):
        return "wrong_reason"
    if turned_round(text, body, heading):
        return "turned_round"
    return None


_REST_OF_SENTENCE_RE = re.compile(r"[^。]{0,240}?。")


def _whole_sentence(text: str, start: int, end: int, part: Part | None) -> Span:
    """Carry a pointer that stops mid-sentence on to the full stop: what the
    office asks for often comes last (「…依法應擇一申請」)."""
    if text[end - 1] == "。" or notice_text.is_title(text, start, end):
        return start, end
    spans = [part.span] if part else notice_text.paragraphs(text)
    limit = next((b for a, b in spans if a < end <= b), len(text))
    m = _REST_OF_SENTENCE_RE.match(text, end, limit)
    return (start, m.end()) if m else (start, end)


def _is_the_applicants(text: str, span: Span, part: Part) -> bool:
    """「申請人主張引證 1 並無彈簧云云」: nothing in the passage is the examiner's own."""
    (start, end), at = part.span, part.span[0]
    own = statements.examiners_own(text[start:end])[span[0] - at : span[1] - at]
    return len(re.findall(r"\w", own)) < 4


_MAX_QUOTE_CHARS = 400


def _with_reason(text: str, span: Span, part: Part) -> Span:
    """A pointer at what the claim adds, at what a document lacks or at the conclusion is
    carried on to the sentence that says why. One at the bare conclusion, with nothing after
    it, goes back to the reason before it."""
    given = given_reasons(part.text)
    said, compared = text[slice(*span)], given != {"other"}
    argued = _is_the_applicants(text, span, part)
    if not given or (notice_text.says_why(said, compared) and not argued and not notice_text.is_title(text, *span)):
        return span
    lines = notice_text.reasons_at(text, part.span, compared)
    opens = not text[part.span[0] : span[0]].strip() or notice_text.recited(text, part.span, span)
    if not opens and compared and notice_text.tells(said) and not argued:
        return span  # a reason in words of its own
    lines = [_whole_sentence(text, *s, part) for s in lines if not _is_the_applicants(text, s, part)]
    after = next((s for s in lines if s[0] >= span[1]), None)
    if after and argued:
        return after  # the examiner's answer to it
    if after and after[1] - span[0] <= _MAX_QUOTE_CHARS:
        return span[0], after[1]
    if after and opens:
        return after
    if notice_text.says_more(said) and not argued:
        return span
    return next((s for s in reversed(lines) if s[1] <= span[0]), span)


class Checked(NamedTuple):
    """A sentence that may be shown, over the passage it explains."""

    claims: list[int]
    plain: str
    quote: str  # cut from the notice, not copied from the model
    law: str | None  # read by rules, like the ground: the model is not asked for it
    ground: str


def check(
    raw: object, index: NoticeIndex, part: Part | None = None, at: Span | None = None
) -> tuple[Checked | None, str | None]:
    """``(sentence, None)`` when every check passes, else ``(None, reason)``.

    ``raw``: ``{"claims", "plain"}``, and what it rests on: ``at``, the sentence whose
    number the model gave, or a ``"quote"`` that has to stand in the notice.

    ``part``: what the model was given. A passage outside it is not one the model
    can have read. Without it, the numbered paragraph the passage stands in."""
    if not isinstance(raw, dict):
        return None, "empty"
    plain = notice_text.name_documents(str(raw.get("plain") or "").strip())[:MAX_PLAIN_CHARS]
    plain = _SAYS_NOTHING_RE.sub("", plain)
    if not plain:
        return None, "empty"
    span = at or index.locate(str(raw.get("quote") or ""), part.span if part else None)
    if span is None:
        return None, "quote_not_found"
    span = _whole_sentence(index.text, *span, part)
    # 「請求項 10 與請求項 1 相同，…，是請求項 2 至 12 皆能輕易完成」 is about all of them.
    about = notice_text.claims_about(index.text[slice(*span)]) | notice_text.found_wrong(index.text[slice(*span)])
    span = _with_reason(index.text, span, part) if part else span
    quote = index.text[slice(*span)]
    if notice_text.only_clears(quote) or (part and _is_the_applicants(index.text, span, part)):
        return None, "not_an_objection"
    paragraph = part.text if part else notice_text.paragraph_around(index.text, *span)

    raw_claims = raw.get("claims")
    claims = {int(c) for c in raw_claims if str(c).strip().isdigit()} if isinstance(raw_claims, list) else set()
    objected = part.claims if part else frozenset()
    if part and not objected and not notice_text.claims_in(paragraph):
        claims = set()  # 「說明書…不符第 26 條第 1 項」 is about no claim, whatever number the model adds
    if not claims <= notice_text.claims_in(paragraph) | objected:
        return None, "claim_not_found"
    if objected:
        # 「請求項 5 依附於請求項 4」 is about claim 5, whatever the model says.
        if claims and claims.isdisjoint(objected):
            return None, "claim_not_found"
        claims = claims & objected or objected
        # The sentence it points at is about another claim: the reason would be that one's.
        if about & objected and claims.isdisjoint(about) or about & part.others and not about & objected:
            return None, "other_claim"
        claims = claims & about or claims

    plain = _without_wrong_ending(plain, paragraph)
    body, heading = (part.body, part.heading) if part else (paragraph, "")
    if reason := _refused(plain, body, heading, objected, index):
        return None, reason
    return (
        Checked(
            claims=sorted(claims),
            plain=plain,
            quote=quote,
            law=next(iter(notice_text.laws_in(paragraph)), None),
            ground=next(iter(notice_text.grounds_in(paragraph)), "other"),
        ),
        None,
    )
