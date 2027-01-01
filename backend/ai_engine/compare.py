"""The examiner's comparison as a table: which feature of a claim is found in which cited
document, which one the examiner concedes a document lacks, and where no document is named.

That is what a reply is made of. An applicant answers 「太容易想到」 feature by feature, and
the best places to start from are the ones the examiner concedes.

The model sorts; code decides what is shown.

* The sentences of the notice are numbered. The model names a feature in the notice's own
  words and, for every document, the number of the sentence that speaks about it. It never
  copies a passage, so it cannot misquote one.
* Rules hold each cell against its sentence (``statements.py``): it has to be about that
  document and that feature, and 「有」 or 「沒有」 has to be what its verb says (「已揭露」,
  「並未揭露」, 「差異在於」). Examiners also write 「恰在其間」 or 「二者皆為固定」, and no list of
  such words ends. Where the sentence is about the document and the rules cannot tell what it
  says, the page gives the sentence and no verdict (``to_read``). If they do read a concession
  in it and only the feature goes by another name, the cell says that much (``conceded``). A
  cell about another document or without a sentence is not shown.
* What the examiner concedes is read by rules as well, before any model answers. A
  concession that no row gives is listed as it was written (``unlisted``), so the model
  cannot drop one unnoticed. The rules can miss one themselves: how often, on notices they
  had not been written for, is in ``docs/evaluation/``.
* Why several documents are put together is read by rules too (``combination``): it is what
  an inventive-step reply argues about most, and a notice may give no reason at all.

What this does not do: say whether the examiner is right, or read the cited documents.
"""

from __future__ import annotations

import re

from backend.ai_engine import injection_guard, notice_text, oa_analyzer, statements
from backend.ai_engine.notice_text import NoticeIndex, ObjectionText, Part, Span, flat, fold
from backend.ai_engine.prompt_loader import render_system
from backend.ai_engine.statements import FILLER, WHERE
from backend.shared.models import ComparedFeature, ComparisonTable, DocumentSays, SentenceToRead

_SYSTEM = render_system("compare_claims")
_COMPARED = {"novelty", "inventive_step"}  # the reasons that rest on a comparison
_MAX_ROWS = 40
_MAX_CELLS = 12
_MAX_FEATURE_CHARS = 60
_MAX_STATEMENTS = 60  # in one sentence

# The examiner's conclusions and headings, never a feature of a claim.
_NO_FEATURE_RE = re.compile(
    r"引證|證據\s?\d|請求項|申請專利範圍|說明書|進步性|新穎性|通常知識|輕易|動機|關[聯連]性|共通性|技術領域|所欲解決"
    r"|技術特徵|差[異別]|無法預期|功效"
)
# What surrounds a feature in the examiner's sentence: 「於請求項 1 之 X 之技術特徵」. The
# 「以」 of 「以無線方式傳送」 belongs to the feature.
_EDGES_RE = re.compile(
    r"^(?:\s|[\"「」]|[於將以](?=請求項|本案|所屬)|之|有|該|一種|屬|為|本案|所屬技術領域|請求項\s?\d{1,3}(?:所載|所界定)?)+"
    r"|(?:\s|[\"「」]|之|的|等|技術特徵|技術內容|技術手段|技術|特徵|構造|結構|[。；;])+$"
)
_CLAUSE_RE = re.compile(r"[，,：:]")
_LIST_RE = re.compile(r"[、及與和]")
_DESCRIPTION_RE = re.compile(r"\s?(?:[設位]於|用[以於]|供|藉)(?![^、]*之)")
_WHERE_RE = re.compile(WHERE)
# 「引證 1（第 3 圖）揭示…」 goes for the whole of what follows, 「傘骨（第 3 圖）」 for that alone.
_BRACKETS_RE = re.compile(r"(?<!說明書)(?<!說明書 )\([^()]{0,80}\)")
# 「第 3 圖之 A 及第 5 圖之 B，分別對應 X 及 Y」: which goes with which is not worked out.
_EACH_ITS_OWN_RE = re.compile(r"分別|依序|各自")
# 「設有電極 5（圖 2），已揭露該下探針」: the place of what the clause before describes.
_SUMS_UP_RE = re.compile(r"\s?[，,]\s?[業已即可亦均]{0,3}(?:揭[露示]|對應|相當於|等同)")

# 「…，故請求項 2 之附屬技術特徵已為引證三所揭露」, 「…，與請求項 9 之內容相同」: said of all the claim adds,
# whatever the examiner calls it in the document. A document without all of it takes no novelty away.
_CLAIMS = r"(?P<claims>請求項\s?\d{1,3}(?:\s?[、及與和至或]\s?(?:請求項\s?)?\d{1,3}){0,20})"
_ALL_OF_IT = (
    r"\s?(?:所|之|的|全部|所有|整體|附屬|前述|上述|進一步|增加|附加|界定|限定|各){0,6}(?:技術特徵|技術內容|技術手段|內容|步驟|構成)"
)
_ALSO = r"\s?(?:[已亦也均皆即並業仍正恰]|完全|實質上?|顯然){0,4}\s?"
_HAS_ALL_RES = (
    re.compile(
        rf"{_CLAIMS}{_ALL_OF_IT}{_ALSO}(?:[為被由經]\s?(?=引證|證據|該|其|前[揭述]|上[揭述]|[A-Z])|(?:見|載|揭[露示]|記載)於|落入)"
    ),
    re.compile(rf"(?:揭[露示]|教示|記載|相當於|等同於?|對應於?|[即亦]為|涵蓋)\s?(?:了|有)?\s?{_CLAIMS}{_ALL_OF_IT}"),
    re.compile(
        rf"(?:^|[，,：:]|(?:技術手段|技術內容|技術特徵|構造|結構|步驟)[^，,]{{0,6}}?){_ALSO}[與和同]\s?{_CLAIMS}(?:{_ALL_OF_IT})?"
        rf"{_ALSO}(?:相同|一致|無異|無(?:二致|差[異別]|不同))(?!之?[理部])"
    ),
    re.compile(rf"{_CLAIMS}(?:之發明|{_ALL_OF_IT})?\s?[亦即均皆自故應仍也]{{0,3}}(?:不具|欠缺|喪失)備?新穎性"),
)
_IN_ITS_RANGE_RE = re.compile(rf"(?:落入|符合|滿足|涵蓋|[在屬])於?\s?{_CLAIMS}[^，,。；]{{0,14}}?(?:範圍|界定|限定|數值)")
_SAYS_LESS_RE = re.compile(r"[未不無非難沒]|[前後]者|部分")
# 「引證 1 之音片厚 1.0 毫米，固不在此範圍內」, 「高於請求項 3 之上限」, 「與請求項 7 之順序相反」: no word
# says what is missing, and it is as good a place to start a reply.
_OUTSIDE_RE = re.compile(
    r"(?<![非難無])不在[^，,。；;]{0,14}(?:範圍|之[列間內]|其內)|相反(?=[，,。；;]|$)|未達[^，,。；;]{0,14}下限"
    r"|[短長高低大小多少寬窄厚薄]於[^，,。；;]{0,14}[上下]限|[超逾][出過]?[^，,。；;]{0,14}之(?:上限|範圍)"
)
# 「差異僅在於 X」, 「唯一區別為 X」: in the examiner's own words, nothing but X is different.
_NOTHING_ELSE_DIFFERS_RE = re.compile(
    r"(?:差[異別]|區別|不同)(?:之處|[處點者])?[，,]?\s?[僅只唯]|[僅只唯]一?[之的]?(?:差[異別]|區別|不同)|所(?:無|欠?缺[少乏]?)者[，,]?\s?[僅只唯惟]"
)
# 「引證 1 含米穀粉 72 重量%，落在請求項 1 所定之 60 至 80 重量%範圍內」: 72 is not what the claim says.
_MEASURED_AGAINST_RE = re.compile(r"落[在入於]|範圍|[高低大小]於|[上下]限|重疊|超出|端點|之[內間]|以內")
# 「請求項 4 依附於請求項 1，進一步界定…」 says nothing of common knowledge; with one of these words it may.
_RECITES_RE = re.compile(r"[\W\d_一二三四五六七八九十]{0,8}請求項\s?\d{1,3}[^，,。；]{0,12}?(?:依附|[界限]定|係|為|包[含括]|記載)")
_JUDGES_RE = re.compile(r"通常知識|慣用|習[知用見]|常[見用識]|簡單|例行|普遍|周知|[容輕]易|[僅只][為係屬是]|不過|無非|選擇|變更|調整|替換|一般|市售|困難")
_UP_TO_ITS_FIGURE_RE = re.compile(r"(\D*?[^\d\s為係約達是含有於在至])(?:[為係約達是含有於在至]|含量|之)*\s?\d")
_BEHIND_ITS_FIGURE_RE = re.compile(r"\D?\d[^之的]*[之的](\D{2,})")  # 「15 至 30 重量份之蛤殼粉」


# --- Where the document shows it --------------------------------------------------


def _pieces(feature: str) -> set[str]:
    """The pairs of characters a feature is recognised by."""
    folded = fold(feature)
    pairs = {folded[i : i + 2] for i in range(len(folded) - 1)}
    return {p for p in pairs if not set(FILLER) & set(p)} or pairs or {folded}


def _shared(pieces: set[str], text: str) -> int:
    text = fold(text)
    return sum(p in text for p in pieces)


def _stands(feature: str, text: str) -> Span | None:
    """Where ``text`` speaks of the feature: word for word, or in the clause that shares most
    with it."""
    index = NoticeIndex(text)
    if span := index.locate(feature, at_least=2):
        return span
    pieces, ends = _pieces(feature), [m.start() for m in _CLAUSE_RE.finditer(text)]
    clauses = list(zip([0, *ends], [*ends, len(text)], strict=True))
    clause = max(clauses, key=lambda c: _shared(pieces, text[slice(*c)]))
    found = [span for p in pieces if (span := index.locate(p, clause, at_least=1))]
    return (min(a for a, _b in found), max(b for _a, b in found)) if found else None


# ---------------------------------------------------------------------------
# One point of the notice
# ---------------------------------------------------------------------------

_ITEM_NUMBER_RE = re.compile(rf"{notice_text.ITEM}(?!\d)\s*")


def _words(text: str, span: Span) -> str:
    """A sentence as it is quoted: without the number of its item (「4. 」)."""
    item = _ITEM_NUMBER_RE.match(text, *span)
    return text[item.end() if item else span[0] : span[1]].rstrip("；;")


class Point(statements.Passage):
    """One part of an objection with its sentences numbered."""

    def __init__(self, objection: int, part: Part, index: NoticeIndex):
        self.objection, self.part, self.index = objection, part, index
        self.spans = notice_text.sentences(index.text, part.span)
        super().__init__([flat(index.text[slice(*s)]) for s in self.spans], part.heading)

    def request(self) -> str:
        passage = notice_text.numbered(self.lines, self.part.heading)
        names = "".join(f"文件 {n} 是 {name}。" for n, name in enumerate(self.names, 1))
        claims = "、".join(map(str, sorted(self.part.claims)))
        what = f"請求項 {claims} 的特徵" if claims else "這一段提到的特徵"
        return f"通知函的其中一段：\n{oa_analyzer._wrap_untrusted(passage)}\n\n{names}整理{what}。請依規則輸出 JSON。"

    # -- the cells -------------------------------------------------------------

    def _refused(self, feature: str, n: int, document: int, has: bool) -> str | None:
        """Why the cell may not be shown, or None."""
        if not 0 <= n < len(self.lines):
            return "no_such_sentence"
        if document == 0:
            known = statements.is_called_common(feature, self.own[n], lambda at, this: self.topic(n, at, this))
            return None if known else "not_said"
        windows = self.windows(n, document)
        if not windows:
            return "other_document"
        said = {self.said(feature, n, w) for w in windows} - {None}
        if not said:
            return None if has and self._has_all_of_it(feature, n, document) else "not_said"
        if len(said) == 2:  # read both ways: whichever the model says, it is not confirmed
            return "not_said"
        return None if has in said else "contradicts_notice"

    def _has_all_of_it(self, feature: str, n: int, document: int) -> bool:
        """Sentence ``n`` says of a claim as a whole that the document has it, and the feature is
        in what the notice recites of that claim."""
        line = self.own[n]
        if not self.mentions[n] or self.documents(n) != [document] or any(not s.has for s in statements.read(line)):
            return False
        claims: set[int] = set()
        for way in (*_HAS_ALL_RES, *([_IN_ITS_RANGE_RE] if re.search(r"\d", feature) else [])):
            for m in way.finditer(line):
                before = _CLAUSE_RE.split(line[max(0, m.start("claims") - 40) : m.start("claims")])[-1]
                if not _SAYS_LESS_RE.search(before):  # 「難謂落入請求項 3 之範圍」, 「後者落入…」
                    claims |= notice_text.claims_in(m["claims"])
        return bool(claims & self.part.claims & self._recited(feature, n))

    def _recited(self, feature: str, upto: int) -> set[int]:
        """The claim whose wording has the feature: 「請求項 2 依附於請求項 1，進一步界定…」."""
        words, claims = fold(feature), set()
        for line, mentions in zip(self.own[: upto + 1], self.mentions, strict=False):
            recital = line[: mentions[0][0]] if mentions else line
            claims = notice_text.claims_about(recital) or claims
            if words in fold(recital):
                return claims
        return set()

    def _where(self, feature: str, n: int, document: int) -> str | None:
        """Where in the document the feature is said to be. A place goes for what follows it
        (「第 3 圖揭示 X 及 Y」), in brackets for what it stands behind (「X（第 3 圖）」). None
        where the sentence leaves it open: a wrong figure is worse than none."""
        for start, stop in self.windows(n, document):
            text = self.own[n][start:stop]
            mentions = [(a - start, b - start, ds) for a, b, ds in self.mentions[n] if start <= a < stop]
            names = [(a, b) for a, b, ds in mentions if document in ds]
            named = {b for _a, b in names}
            brackets = [m.span() for m in _BRACKETS_RE.finditer(text) if len(text[: m.start()].rstrip()) not in named]
            behind, ahead = [], []  # (where it says so, the place)
            for m in _WHERE_RE.finditer(text):
                of = next((ds for _a, b, ds in reversed(mentions) if b <= m.start()), {document})
                if document not in of:
                    continue
                bracket = next((span for span in brackets if span[0] < m.start() < span[1]), None)
                (ahead if bracket is None else behind).append((m.start() if bracket is None else bracket[0], m[0]))
            if len(behind) + len(ahead) > 1 and _EACH_ITS_OWN_RE.search(text):
                continue
            at = _stands(feature, text)
            if at is None or (names and at[1] <= names[0][0]):  # 「X 已揭示於引證 1 第 3 圖」
                found = [place for _at, place in ahead[:1]]
            else:
                # 「…，X 亦見於引證 1 第 9 頁」, before the page of the clause before it
                clause = _CLAUSE_RE.search(text, at[1])
                later = [a for a, _b in names if at[1] <= a < (clause.start() if clause else len(text))]
                found = [place for a, place in ahead if later and later[0] < a][:1]
                own = [(text[at[1] : a], place) for a, place in behind if a >= at[1]]
                own = [(between, place) for between, place in own if not _CLAUSE_RE.search(between)]
                found += [place for between, place in own[:1] if not _LIST_RE.search(between)]
                found += [place for a, place in reversed(ahead) if a < at[0]]
                found += [place for _between, place in own]
            if not found and len(behind) == 1 and _SUMS_UP_RE.match(text, next(b for a, b in brackets if a == behind[0][0])):
                found = [behind[0][1]]
            if found:
                return found[0]
        return None

    def _cell(self, n: int, document: int, has: bool, feature: str = "") -> DocumentSays:
        where = self._where(feature, n, document) if feature and has and document else None
        return DocumentSays(document=document, has=has, quote=_words(self.index.text, self.spans[n]), where=where)

    def _is_the_documents_figure(self, feature: str, n: int, document: int) -> bool:
        """The row would say 「米穀粉 72 重量%」 of the claim, and 72 is what the document has."""
        if not 0 <= n < len(self.lines) or not document or self._recited(feature, len(self.own) - 1):
            return False
        line, words = fold(self.own[n]), fold(feature)
        held_against = _MEASURED_AGAINST_RE.search(line, line.find(words) + len(words)) if words in line else True
        return bool(held_against) and notice_text.figures_in(feature) <= self.figures_of(document)

    def _without_its_figure(self, feature: str) -> Span | None:
        """「米穀粉」 of 「米穀粉 72 重量%」, where it stands. None without a figure or a name."""
        if not notice_text.figures_in(feature):
            return None
        name = _UP_TO_ITS_FIGURE_RE.match(feature) or _BEHIND_ITS_FIGURE_RE.fullmatch(feature)
        return self.index.locate(name[1], self.part.span, at_least=2) if name else None

    def _may_speak_of_it(self, n: int, document: int) -> bool:
        """Sentence ``n`` is the examiner's and about the document; for 0, about none, and it does
        more than recite the claim."""
        line = self.own[n]
        recites = _RECITES_RE.match(line) and not _JUDGES_RE.search(line)
        return bool(line.strip()) and (document > 0 or not (self.mentions[n] or recites))

    def _to_read(self, n: int, document: int, conceded: bool) -> SentenceToRead:
        return SentenceToRead(document=document, quote=_words(self.index.text, self.spans[n]), conceded=conceded)

    def conceded(self) -> list[tuple[int, int, str]]:
        """``(sentence, document, what)`` where the examiner says a document lacks something
        (``what`` is empty for 「並未揭露該技術特徵」, which points back), and ``(sentence, 0, what)``
        where no document is named and it is called common knowledge."""
        out = []
        for n, line in enumerate(self.own):
            for document in self.documents(n):
                for window in self.windows(n, document):
                    text = line[slice(*window)]
                    if _OUTSIDE_RE.search(text):
                        out.append((n, document, ""))
                    said = statements.read(text, in_a_list=self.goes_on_listing[n])[:_MAX_STATEMENTS]
                    for i, s in enumerate(said):
                        if s.has or not s.beside:
                            continue
                        what = _EDGES_RE.sub("", text[slice(*s.words)])
                        if what and (len(fold(what)) < 2 or _NO_FEATURE_RE.search(what) or _OUTSIDE_RE.match(what)):
                            continue
                        # 「雖未以文字敘明 X，惟該 X 即屬引證 1 隱含之內容」 takes it back.
                        after = [text[slice(*x.words)] for x in said[i + 1 :] if x.has]
                        if statements.takes_it_back(text) and any(
                            not what or statements.names(what, words, True) for words in after
                        ):
                            continue
                        out.append((n, document, what))
            if known := statements.common_knowledge(line):
                out.append((n, 0, line[slice(*known[0][0])]))
        return out

    def by_rules(self) -> list[dict]:
        """The rows without a model, in the form it answers in: whatever stands beside a verb
        is taken for a feature. The stand-in model answers with these, and
        ``scripts/eval_comparison.py`` holds the real one against them."""
        rows: dict[str, list[dict]] = {}
        for n, line in enumerate(self.own):
            found = [
                (line[slice(*window)][slice(*s.words)], document, s.has)
                for document in self.documents(n)
                for window in self.windows(n, document)
                for s in statements.read(line[slice(*window)])
            ]
            found += [(before, 0, True) for _span, before in statements.common_knowledge(line)]
            for stretch, document, says in found:
                feature = _EDGES_RE.sub("", stretch)
                if 2 <= len(feature) <= _MAX_FEATURE_CHARS:
                    rows.setdefault(feature, []).append({"sentence": n + 1, "document": document, "has": says})
        return [{"feature": feature, "said": said} for feature, said in rows.items()]

    def table(self, raw_rows: list, *, asked: bool, refused: int = 0) -> ComparisonTable:
        """What passes the check, and the concessions no row shows."""
        rows: dict[Span, dict[int, tuple[int, bool] | None]] = {}
        unsure: dict[Span, dict[int, tuple[int, bool]]] = {}  # the sentence, and is it a concession
        conceded = self.conceded()
        for raw in raw_rows[:_MAX_ROWS]:
            feature = _EDGES_RE.sub("", str(raw.get("feature") or "")) if isinstance(raw, dict) else ""
            span = None
            if len(feature) <= _MAX_FEATURE_CHARS and not _NO_FEATURE_RE.search(feature):
                span = self.index.locate(feature, self.part.span, at_least=2)
            if span is None:
                refused += 1
                continue
            cells = raw.get("said") if isinstance(raw.get("said"), list) else []
            said = rows.setdefault(span, {})
            bare = self._without_its_figure(feature)
            for cell in cells[:_MAX_CELLS]:
                try:
                    n, document, has = int(cell["sentence"]) - 1, int(cell["document"]), bool(cell["has"])
                except (KeyError, TypeError, ValueError):
                    refused += 1
                    continue
                has = has or document == 0
                reason = self._refused(feature, n, document, has)
                its_figure = bool(bare and has and self._is_the_documents_figure(feature, n, document))
                if reason or its_figure:
                    if reason in (None, "not_said", "contradicts_notice") and self._may_speak_of_it(n, document):
                        named = bare if its_figure else span
                        rows.setdefault(named, {})
                        here = unsure.setdefault(named, {})
                        both = (
                            has == (document == 0)
                            and not (reason == "contradicts_notice" and _NOTHING_ELSE_DIFFERS_RE.search(self.own[n]))
                            and self._reads_a_concession_too(conceded, n, document, feature)
                        )
                        if both or document not in here:
                            here[document] = (n, both)
                    else:
                        refused += 1
                elif document not in said:
                    said[document] = (n, has)
                elif said[document] is not None and said[document][1] != has:
                    said[document] = None  # says both: neither can be shown
                    refused += 2
        shown = [
            (flat(self.index.text[slice(*span)]), {d: c for d, c in sorted(said.items()) if c})
            for span, said in sorted(rows.items())
        ]
        to_read = {s: {d: c for d, c in sorted(cells.items()) if d not in rows[s]} for s, cells in unsure.items()}
        return ComparisonTable(
            objection=self.objection,
            claims=sorted(self.part.claims),
            documents=self.names[:99],
            asked=asked,
            rows=[
                ComparedFeature(
                    feature=feature,
                    said=[self._cell(n, d, has, feature) for d, (n, has) in said.items()],
                    to_read=[self._to_read(n, d, both) for d, (n, both) in to_read.get(span, {}).items()],
                )
                for span, (feature, said) in zip(sorted(rows), shown, strict=True)
                if said or to_read.get(span)
            ],
            unlisted=self._unlisted(
                conceded, shown, {(n, d) for cells in to_read.values() for d, (n, both) in cells.items() if both}
            ),
            refused=refused,
        )

    @staticmethod
    def _reads_a_concession_too(conceded: list[tuple[int, int, str]], n: int, document: int, feature: str) -> bool:
        """The rules read a concession there, and not in words that hold the feature's name: of
        「並無座墊壓力感測器」 they do know that it is no 「座墊」 that is missing."""
        missing = [fold(what) for at, d, what in conceded if (at, d) == (n, document)]
        return bool(missing) and not any(fold(feature) in what for what in missing)

    def _unlisted(
        self,
        conceded: list[tuple[int, int, str]],
        shown: list[tuple[str, dict[int, tuple[int, bool]]]],
        given: set[tuple[int, int]],
    ) -> list[DocumentSays]:
        """The concessions that no row shows, one cell for each sentence and document. ``given``:
        a row has that very sentence, and says it is one."""
        missing: dict[tuple[int, int], None] = {}
        for n, document, what in conceded:
            if (n, document) in given:
                continue
            if document == 0:
                found = any(said.get(0, (None,))[0] == n for _feature, said in shown)
            else:
                rows = [(f, said[document][0]) for f, said in shown if document in said and not said[document][1]]
                # 「未揭露 A、B 及 C」: each of them. 「設於底面、用以刺破瓶身之刺針」 is one.
                items = [i for i in _LIST_RE.split(what) if len(fold(i)) >= 2 and not _DESCRIPTION_RE.match(i)]
                lacking = [_pieces(feature) for feature, _n in rows]
                found = all(any(_shared(p, item) for p in lacking) for item in items) if items else n in (k for _f, k in rows)
            if not found:
                missing[n, document] = None
        return [self._cell(n, d, d == 0) for n, d in missing]


_TOGETHER_RE = re.compile(r"結合|組合|合併|併入|加入|用於|輕易(?:完成|思及)")
_WHY_RE = re.compile(
    r"動機|關[聯連]性|共通|教示或建議|合理期待|促使|領域[亦均皆]?(?:相[同近關]|一致)|(?:相[同近關]|同一)之?(?:技術)?領域"
    r"|同[屬為][^，,。；;]{0,24}?(?:領域|技術|裝置|產品)"
)
_SKILLED_PERSON_RE = re.compile(r"(?:所屬|該)(?:技術)?領域[^，。；]{0,6}?(?:通常知識|通常技術|普通技能)")
_BEYOND_THE_FIELD_RE = re.compile(r"問題|功能|作用|功效|效果|目的|教示|建議|啟示|提示")


def combination(objection: ObjectionText) -> tuple[list[int], list[str], str | None]:
    """``(documents, sentences, gap)``: which documents the examiner puts together to say it
    was easy to think of, the sentences that say why anybody would, and what they leave open:

    * ``missing``: no such sentence was read;
    * ``unexplained``: it says there is a motive and not what it is;
    * ``field``: it names the technical field and nothing else, which the guidelines
      usually do not take for enough (part 2, chapter 3, 3.4.1.1.1, edition of 2024).

    A gap is only claimed if none of the words of another reason is there at all."""
    text = objection.text
    together: set[int] = set()
    why = []
    for start, end in notice_text.sentences(text, (0, len(text))):
        sentence = flat(text[start:end])
        named = notice_text.documents_in(sentence)
        if _TOGETHER_RE.search(sentence) and len(named) > 1:
            together |= named
        if _WHY_RE.search(sentence):
            why.append(_words(text, (start, end)))
    if "inventive_step" not in objection.grounds or len(together) < 2:
        return [], [], None
    said = _SKILLED_PERSON_RE.sub("", flat("".join(why)))
    if not why:
        gap = "missing"
    elif _BEYOND_THE_FIELD_RE.search(said):
        gap = None
    else:
        gap = "field" if "領域" in said else "unexplained"
    return sorted(together), why, gap


def points(objections: list[ObjectionText], index: NoticeIndex) -> list[Point]:
    """The parts of the notice that compare the claims with documents."""
    found = [Point(n, part, index) for n, o in enumerate(objections) if _COMPARED & set(o.grounds) for part in o.parts]
    return [p for p in found if any(p.mentions) or p.conceded()]


def ask(point: Point, security_level: str) -> tuple[ComparisonTable, dict]:
    """``(table, usage)`` for one point. An answer that obeys an order hidden in the notice
    is thrown away whole (Q11); what rules read stays."""
    try:
        resp = oa_analyzer._guarded_chat(
            system=_SYSTEM, user=point.request(), intent="compare_claims", security_level=security_level
        )
    except injection_guard.InjectionDetected:
        return point.table([], asked=True, refused=1), {}
    rows = oa_analyzer._safe_json(resp.text).get("rows")
    return point.table(rows if isinstance(rows, list) else [], asked=True), oa_analyzer._usage_dict(resp)
