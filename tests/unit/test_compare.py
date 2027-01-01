"""The examiner's comparison as a table (backend/ai_engine/compare.py).

A cell says what the examiner says about one feature and one document. 「有」 where he said
「沒有」 would send an applicant into the wrong argument, so every way of saying either has
its line here, in the wording of real notices with made-up inventions.
"""

from __future__ import annotations

import json
import time

import pytest

from backend.ai_engine import compare, explain, llm_client, notice_text, statements
from backend.shared import time_budget

HEADING = "（三）本案請求項 1 有不符專利法第 22 條第 2 項之情形，說明如下："


def _point(body: str, heading: str = "") -> compare.Point:
    text = f"{heading}\n{body}" if heading else body
    at = len(text) - len(body)
    part = notice_text.Part((at, len(text)), frozenset({1}), body, heading)
    return compare.Point(0, part, notice_text.NoticeIndex(text))


def _table(body: str, *rows: tuple, heading: str = "") -> compare.ComparisonTable:
    """``rows``: ``(feature, (sentence, document, has), …)``, as the model answers."""
    raw = [
        {"feature": f, "said": [{"sentence": s, "document": d, "has": h} for s, d, h in said]} for f, *said in rows
    ]
    return _point(body, heading).table(raw, asked=True)


def _cells(table) -> dict[str, dict[int, bool]]:
    return {row.feature: {cell.document: cell.has for cell in row.said} for row in table.rows if row.said}


def _to_read(table) -> dict[str, dict[int, str]]:
    return {row.feature: {cell.document: cell.quote for cell in row.to_read} for row in table.rows if row.to_read}


# --- 有 or 沒有 -------------------------------------------------------------------

HAS = [
    ("引證1第3圖之支架相當於請求項1之傘骨，並已揭示握把。", "傘骨"),
    ("引證1第3圖之支架相當於請求項1之傘骨，並已揭示握把。", "握把"),
    ("請求項1之傘骨等同於引證1之支架。", "傘骨"),
    ("引證1說明書第[0001]、[0016]段已揭示一種具有卡榫之雨傘。", "卡榫"),
    ("卡榫為引證1所揭露。", "卡榫"),
    ("所載卡榫業已見於引證1第3圖。", "卡榫"),
    ("請求項2進一步界定卡榫為彈性材質，業已揭露於引證1第45段。", "彈性材質"),
    ("引證1之卡榫與請求項1之卡榫並無實質差異。", "卡榫"),
    ("引證1實質上隱含卡榫。", "卡榫"),
    ("引證1以彈簧帶動卡榫復位。", "卡榫"),
    ("引證1所揭露之卡榫，其位置亦在握把上。", "卡榫"),
    ("引證1已揭示於握把設置卡榫。", "卡榫"),
    ("引證1揭示在傘骨末端設有卡榫。", "傘骨末端"),
    ("卡榫已見於前述引證1。", "卡榫"),
    ("卡榫已載於引證1第7頁第2行。", "卡榫"),
    ("請求項2之卡榫，見引證1圖1即明。", "卡榫"),
    ("請求項2之卡榫，於引證1第3段及引證2第5段均有記載。", "卡榫"),
    ("卡榫則如引證1第3圖之扣件15所示。", "卡榫"),
    ("請求項2之卡榫，則為引證1第3圖之扣件15所揭露。", "卡榫"),
    ("引證1之扣件15即請求項1之卡榫。", "卡榫"),
    ("引證1之扣件15，可對應該卡榫。", "卡榫"),
    ("引證1第3段已計算開傘次數，但未以語音播報。", "開傘次數"),
    ("引證1以無線方式傳送。", "無線方式"),
    # The end of the sentence counts.
    ("引證1雖未以文字敘明卡榫，惟該卡榫即屬引證1實質隱含之內容。", "卡榫"),
    ("引證1之說明文字雖未提及卡榫，惟其圖3清楚繪有卡榫33。", "卡榫"),
]
LACKS = [
    ("差異在於引證1未揭示卡榫。", "卡榫"),
    ("引證1與請求項1之差異在於，引證1係以手推開，並未揭露以馬達開傘。", "馬達開傘"),
    ("差異處在於引證1未揭示有加工區域。", "加工區域"),
    ("雖引證1未明確揭示卡榫，但引證2第3圖已揭示卡榫。", "卡榫"),
    ("引證1並無卡榫之記載。", "卡榫"),
    ("引證1並無卡榫。", "卡榫"),
    ("引證1僅揭示傘骨，而未及於卡榫。", "卡榫"),
    ("卡榫未見於引證1。", "卡榫"),
    ("該卡榫未為引證1所揭露。", "卡榫"),
    ("引證1之開傘方式為手動，並非以馬達開傘。", "馬達開傘"),
    ("引證1係手動開傘，請求項1則為以馬達開傘。", "馬達開傘"),
    ("除卡榫外，引證1已揭示請求項1之其餘技術特徵。", "卡榫"),
    ("引證1之握把，其握持角度與請求項1不同。", "握持角度"),
    ("引證1、2均未揭示卡榫。", "卡榫"),
    # 「未揭示於 X …」 goes on to say what is missing; 「未揭示於引證1」 has said it already.
    ("引證1已揭示傘骨，惟未揭示於握把設置卡榫。", "卡榫"),
    ("引證1已揭示傘骨，惟未揭示於握把設置卡榫。", "握把設置卡榫"),
    ("引證1並未記載在傘骨末端設有卡榫之構造。", "卡榫"),
    ("引證1未教示將卡榫設置於握把。", "卡榫"),
    ("卡榫未揭示於引證1。", "卡榫"),
    ("卡榫並未揭示於該引證1之說明書。", "卡榫"),
    ("卡榫不見於引證1。", "卡榫"),
    ("請求項2之卡榫則為引證1所無。", "卡榫"),
    ("請求項2增設卡榫，請求項3增設彈簧，均為引證1所無。", "卡榫"),
    ("請求項2增設卡榫，請求項3增設彈簧，此二技術特徵於引證1及引證2中均付之闕如。", "彈簧"),
    ("請求項2之卡榫，引證1並未揭露，申請人所言無誤。", "卡榫"),
    ("請求項2之卡榫，引證1及引證2均未記載。", "卡榫"),
    ("請求項2之卡榫，於引證1第3段及引證2第5段均未記載。", "卡榫"),
    ("與引證1之差別僅在傘骨末端貼有反光片。", "反光片"),
    ("引證1既無卡榫，也沒有彈簧，更未見供單手操作之按鈕。", "卡榫"),
    ("引證1既無卡榫，也沒有彈簧，更未見供單手操作之按鈕。", "彈簧"),
    ("引證1既無卡榫，也沒有彈簧，更未見供單手操作之按鈕。", "按鈕"),
    ("引證1並無握把，遑論與之連動之卡榫。", "卡榫"),
    ("引證1全文未標示任何數值，尚難認為已揭示10至30度之範圍。", "10至30度"),
    ("引證1之扣件係鎖住傘骨，並未鎖住握把。", "鎖住握把"),
    ("引證1之扣件為方形，但未以圓形卡榫固定。", "圓形卡榫"),
    ("引證1之推桿以手推開，而非以馬達開傘。", "馬達開傘"),
]


@pytest.mark.parametrize(("sentence", "feature", "has"), [(*x, True) for x in HAS] + [(*x, False) for x in LACKS])
def test_a_cell_says_what_the_sentence_says(sentence, feature, has):
    assert _cells(_table(sentence, (feature, (1, 1, has)))) == {feature: {1: has}}
    assert _cells(_table(sentence, (feature, (1, 1, not has)))) == {}


def test_each_document_is_read_in_its_own_part_of_the_sentence():
    sentence = "雖引證1未明確揭示卡榫，但引證2第3圖已揭示卡榫。"
    assert _cells(_table(sentence, ("卡榫", (1, 1, False), (1, 2, True)))) == {"卡榫": {1: False, 2: True}}
    assert _cells(_table(sentence, ("卡榫", (1, 1, True), (1, 2, False)))) == {}


@pytest.mark.parametrize(
    "second",
    ["惟該差異已見於引證2第31段。", "惟引證2第5圖已揭示此一技術特徵。", "前述卡榫，引證2第5圖已揭示之。"],
)
def test_a_sentence_may_point_back_to_the_one_before(second):
    table = _table(f"差異在於引證1未揭示卡榫。{second}", ("卡榫", (1, 1, False), (2, 2, True)))
    assert _cells(table) == {"卡榫": {1: False, 2: True}}


def test_two_documents_named_together_share_what_is_said():
    sentence = "請求項2之卡榫，於引證1第3段及引證2第5段均有記載。"
    assert _cells(_table(sentence, ("卡榫", (1, 1, True), (1, 2, True)))) == {"卡榫": {1: True, 2: True}}
    assert _cells(_table(sentence.replace("有", "未"), ("卡榫", (1, 1, False), (1, 2, False)))) == {
        "卡榫": {1: False, 2: False}
    }


@pytest.mark.parametrize(
    ("sentence", "feature", "has", "shown"),
    [
        # A document with a 「五點式安全帶」 has a 「安全帶」 …
        ("引證1已揭示五點式安全帶。", "安全帶", True, True),
        ("引證1已揭示安全帶。", "五點式安全帶", True, False),
        # … and one without any 「安全帶」 has no 「五點式安全帶」. Not the other way round.
        ("引證1並無安全帶。", "五點式安全帶", False, True),
        ("引證1並無五點式安全帶。", "安全帶", False, False),
        ("引證1只有單條腰帶，不具五點式之構造。", "五點式安全帶", False, True),
        # What is missing is the last word, not what describes it or where it would be.
        ("引證1並無高於該下探針之上探針。", "上探針", False, True),
        ("引證1並無高於該下探針之上探針。", "下探針", False, False),
        ("引證1未揭示被覆於該吸音層表面之隔熱網。", "吸音層", False, False),
        ("引證1未揭示於握把設置卡榫。", "握把", False, False),
        ("引證1並無座墊壓力感測器。", "座墊", False, False),
        ("引證1並無座墊壓力感測器。", "壓力感測器", False, False),
        ("引證1並無座墊。", "座墊", False, True),
        ("引證1並無座墊之設計。", "座墊", False, True),
        ("引證1未揭示泡沫上升速率之計算。", "泡沫上升速率", False, True),
        # Two things with the same last word are two things.
        ("引證1之受光部可對應該光感測器。", "動作感測器", True, False),
        ("引證1之受光部可對應該光感測器。", "光感測器", True, True),
        # 「該整流格板」 is short for what the claim describes at length.
        ("引證1之網板33對應該「整流格板」。", "設於該罩體前端之整流格板", True, True),
    ],
)
def test_a_narrower_word_can_say_has_and_a_wider_one_can_say_lacks(sentence, feature, has, shown):
    body = f"請求項1界定{feature}。{sentence}"
    assert _cells(_table(body, (feature, (2, 1, has)))) == ({feature: {1: has}} if shown else {})


# --- Said of a claim as a whole ----------------------------------------------------

RECITED = "請求項1進一步界定該骨架以無線方式回報開合角度，其夾角為15度至30度。"


@pytest.mark.parametrize(
    "said",
    [
        "引證1第45段已揭露以藍牙送出傘面狀態，故請求項1之附屬技術特徵已為引證1所揭露，請求項1不具進步性。",
        "引證1第45段以藍牙送出傘面狀態，已揭露請求項1之附屬技術特徵。",
        "引證1第45段以藍牙送出傘面狀態，對應請求項1所增加之技術特徵。",
        "引證1第45段以藍牙送出傘面狀態，與請求項1之附屬技術特徵並無二致。",
        "引證1第45段已揭露以藍牙送出傘面狀態，其技術手段及功效與請求項1實質相同。",
        "引證1第45段已揭露以藍牙送出傘面狀態等全部步驟，與請求項1之內容相同。",
        "引證1第45段已記載以藍牙送出傘面狀態，故請求項1亦不具新穎性。",
        "請求項1之全部技術特徵均已見於引證1。",
    ],
)
def test_a_document_that_has_all_of_a_claim_has_each_of_its_features(said):
    """「探針」 for a sensor, 「藍牙」 for wireless: the examiner calls it by another name, and says it is the same."""
    table = _table(RECITED + said, ("以無線方式回報開合角度", (2, 1, True)))
    assert _cells(table) == {"以無線方式回報開合角度": {1: True}}
    assert table.rows[0].said[0].quote == said


@pytest.mark.parametrize(
    "said",
    [
        "引證1第45段已揭露以藍牙送出傘面狀態，惟請求項1之附屬技術特徵並未為引證1所揭露。",
        "引證1第45段已揭露以藍牙送出傘面狀態。",
        "引證1第45段已揭露以藍牙送出傘面狀態，其作用與請求項1相同。",
        "引證1第45段已揭露以藍牙送出傘面狀態，加入之理由與請求項1相同。",
        "引證1第45段已揭露以藍牙送出傘面狀態，與請求項1相同之部分不再贅述。",
        "引證1第45段已揭露以藍牙送出傘面狀態，與請求項1之內容並不相同。",
        "引證1第45段已揭露以藍牙送出傘面狀態，並非請求項1之技術內容。",
        "引證1第45段已揭露以藍牙送出傘面狀態，請求項1之附屬技術特徵已為通常知識。",
        "引證1第45段以藍牙送出傘面狀態，引證2第3段亦同，故請求項1之附屬技術特徵已為引證1及引證2所揭露。",
        "引證1第45段已揭露以藍牙送出傘面狀態，與請求項2之附屬技術特徵並無二致。",
        "引證1第45段之夾角為20度，落入請求項1所界定之範圍。",
    ],
)
def test_it_has_to_be_said_of_this_claim_and_of_all_of_it(said):
    table = _table(RECITED + said, ("以無線方式回報開合角度", (2, 1, True)))
    assert _cells(table) == {}
    assert _to_read(table) == {"以無線方式回報開合角度": {1: said}}


def test_all_of_a_claim_is_what_the_notice_recites_of_that_one():
    said = "引證1第45段已揭露以藍牙送出傘面狀態，故請求項1之附屬技術特徵已為引證1所揭露。"
    for elsewhere in ("請求項2限定握把以軟木製成。" + RECITED + said, RECITED + said + "請求項2限定握把以軟木製成。"):
        assert _cells(_table(elsewhere, ("握把以軟木製成", (2 + elsewhere.startswith("請求項2"), 1, True)))) == {}


@pytest.mark.parametrize(
    ("said", "has"),
    [
        ("引證1第45段已記載夾角為20度，落入請求項1所界定之範圍。", True),
        ("引證1第45段已記載夾角為20度，該數值即在請求項1限定之範圍內。", True),
        ("引證1第45段已記載夾角為40度，不在請求項1所界定之範圍內。", False),
        ("引證1第45段已記載夾角為40度，並未落入請求項1之範圍。", False),
        ("引證1第45段已記載夾角為40度，難謂落入請求項1之範圍。", False),
    ],
)
def test_a_figure_in_the_range_of_the_claim_is_the_range(said, has):
    table = _table(RECITED + said, ("夾角為15度至30度", (2, 1, True)))
    assert _cells(table) == ({"夾角為15度至30度": {1: True}} if has else {})


def test_the_former_and_the_latter():
    body = "請求項4限定傘骨為碳纖維，請求項5增設警示燈，惟引證1之材料已落入前者之範圍，後者則為雨傘所習見。"
    assert _cells(_table(body, ("傘骨為碳纖維", (1, 1, True)), ("警示燈", (1, 0, True)))) == {
        "傘骨為碳纖維": {1: True},
        "警示燈": {0: True},
    }
    assert _cells(_table(body, ("傘骨為碳纖維", (1, 0, True)), ("警示燈", (1, 1, True)))) == {}


def test_what_everybody_knows_is_not_said_of_the_last_document():
    body = "請求項2之卡榫為引證1所無；惟為避免脫落，於傘骨末端設置卡榫，係雨傘設計之慣用手法。"
    assert _cells(_table(body, ("卡榫", (1, 1, False), (2, 0, True)))) == {"卡榫": {0: True, 1: False}}
    assert _cells(_table(body, ("卡榫", (2, 1, True)))) == {}
    one = "請求項2之刻度為引證1所無，然於傘骨表面標示刻度，僅為通常知識之簡單運用。"
    assert _cells(_table(one, ("刻度", (1, 1, False), (1, 0, True)))) == {"刻度": {0: True, 1: False}}
    assert _cells(_table(one, ("刻度", (1, 1, True)))) == {}


@pytest.mark.parametrize(
    ("said", "has"),
    [
        ("引證 1 僅使用蔗渣漿,固未混入竹漿。", False),  # the denial ends the list before it
        ("引證 1 未混入竹漿。", False),
        ("引證 1 揭露一種蓋體,未開啟時以竹漿襯墊密封。", True),  # says when, denies nothing
    ],
)
def test_a_clause_that_starts_with_a_denial_is_one(said, has):
    feature = "混入竹漿" if "混入" in said else "竹漿襯墊"
    assert statements.Passage([said]).who_has(feature) == {1: {has}}


@pytest.mark.parametrize(
    ("said", "who"),
    [
        ("引證 1 雖將氣閥設於腳端而非頭端,惟設於何端可任意選擇。", {1: {True}}),
        ("引證 1 係將氣閥設於腳端。", {1: {True}}),
        # What somebody would do with the documents says of none that it has it.
        ("將引證 2 之氣閥設於引證 1 之腳端,屬簡單變更。", {}),
        ("通常知識者將引證 2 之氣閥設於引證 1,並無困難。", {}),
    ],
)
def test_where_a_document_puts_a_part_is_what_it_shows(said, who):
    assert statements.Passage([said]).who_has("氣閥") == who


@pytest.mark.parametrize(
    ("text", "own"),
    [
        ("申請人主張引證1並無彈簧，惟彈簧為慣用元件。", "，惟彈簧為慣用元件。"),
        ("申請人主張引證1雖有彈簧，惟作用不同。然引證1第0012段已載明其作用。", "。然引證1第0012段已載明其作用。"),
        ("申請人申復稱引證2為餐盤，無從結合。惟餐盤與杯蓋同為紙漿製品。", "。惟餐盤與杯蓋同為紙漿製品。"),
        ("申請人雖稱其效果佳，但說明書未記載數據。", "，但說明書未記載數據。"),
        ("申請人主張「靠板」未見於引證1，引證2亦無云云。查引證2有擋板。", "。查引證2有擋板。"),
        ("申復理由略以：引證1無彈簧。引證2亦無。惟查引證2圖3有彈簧。", "。惟查引證2圖3有彈簧。"),
    ],
)
def test_what_the_applicant_says_ends_where_the_examiner_answers(text, own):
    assert statements.examiners_own(text).strip() == own


@pytest.mark.parametrize(
    "text",
    [
        "申請人未說明該角度有何效果。",
        "申請人所稱之功效為可預期者。",
        "申請人之主張不足採。引證1已有彈簧。",
        "申請人主張引證1未添加豌豆蛋白，固屬實情；",  # the examiner says so too
        "屆期未申復說明者，依現有資料續行審查。",
    ],
)
def test_words_about_the_applicant_are_the_examiners(text):
    assert statements.examiners_own(text) == text


def test_reading_the_applicants_words_takes_no_time():
    started = time.perf_counter()
    for text in ("申請人主張" + "雖甲，惟乙" * 3000, "申請人主張" * 5000, "申請人" + "雖" * 20000, "申復" * 20000):
        statements.examiners_own(text)
    assert time.perf_counter() - started < 2


def test_a_sentence_without_a_document_goes_on_about_the_last_one():
    body = "引證1第2圖揭示一種雨傘。其第3圖並揭示卡榫。請求項1進一步界定傘面為防水布。"
    assert _cells(_table(body, ("卡榫", (2, 1, True)))) == {"卡榫": {1: True}}
    assert _cells(_table(body, ("傘面為防水布", (3, 1, True)))) == {}, "what the claim says is not what the document says"


@pytest.mark.parametrize(
    ("sentence", "feature"),
    [
        ("握把之材質為所屬技術領域之簡單變更。", "握把之材質"),
        ("惟依管徑決定容許流量，屬該領域之通常知識。", "依管徑決定容許流量"),
        ("將卡榫設於握把，係一般設計選擇。", "卡榫設於握把"),
        ("反光片為市售之材料，僅屬材料之簡單選用。", "反光片"),
        ("將雨傘之卡榫用於陽傘，僅係應用對象之簡單轉用。", "用於陽傘"),
        ("警示燈為各類雨傘所習見。", "警示燈"),
        ("以魔鬼氈固定，於日常用品中極為常見。", "魔鬼氈"),
    ],
)
def test_common_knowledge_names_no_document(sentence, feature):
    assert _cells(_table(sentence, (feature, (1, 0, True)))) == {feature: {0: True}}
    assert _cells(_table("引證1已揭示" + feature + "。", (feature, (1, 0, True)))) == {}


def test_common_knowledge_may_point_back_too():
    body = "差異在於引證1未揭示加工區域。此僅為區域定義之簡單變更。"
    assert _cells(_table(body, ("加工區域", (1, 1, False), (2, 0, True)))) == {"加工區域": {0: True, 1: False}}


# --- What the check refuses --------------------------------------------------------

BODY = "請求項1包含傘骨及卡榫。引證1第3圖已揭示傘骨。引證1未揭示卡榫。引證2第5圖已揭示卡榫，具有相同技術領域，不具進步性。"


@pytest.mark.parametrize(
    "row",
    [
        ("馬達", (2, 1, True)),  # not in the notice
        ("傘骨", (1, 1, True)),  # what the claim says
        ("傘骨", (2, 2, True)),  # another document
        ("傘骨", (9, 1, True)),  # no such sentence
        ("傘骨", (0, 1, True)),
        ("傘骨", (2, 0, True)),  # it does name a document
        ("不具進步性", (4, 2, True)),  # a conclusion is no feature
        ("相同技術領域", (4, 2, True)),
    ],
)
def test_a_cell_the_sentence_does_not_carry_is_not_shown(row):
    table = _table(BODY, row)
    assert (table.rows, table.refused) == ([], 1)


@pytest.mark.parametrize(
    ("body", "feature", "said", "document"),
    [
        ("請求項2限定夾角為55至65度。引證1之斜桿以六十度撐開，恰在其間。", "夾角為55至65度", True, 1),
        ("請求項2限定曲柄可伸縮。引證1及引證2之手柄長度均為固定。", "曲柄可伸縮", False, 2),
        ("請求項2限定以蝶形螺栓鎖固。然蝶形螺栓可徒手旋轉，改用僅為零件之替換。", "以蝶形螺栓鎖固", True, 0),
        ("引證1第3圖已揭示傘骨。引證1未揭示卡榫。", "卡榫", True, 1),  # the model says the opposite
    ],
)
def test_where_the_rules_cannot_tell_the_sentence_is_given_without_a_verdict(body, feature, said, document):
    """Of 45 cells refused on notices the rules were not written for, 30 were right. Leaving them out
    told the applicant that the examiner had not mentioned the feature."""
    table = _table(body, (feature, (2, document, said)))
    assert _cells(table) == {}
    assert _to_read(table) == {feature: {document: body.split("。")[1] + "。"}}
    assert table.refused == 0


def test_a_figure_of_the_document_is_not_shown_as_the_claims():
    """The first column is what the applicant's claim says: 60 to 80, not 72."""
    body = (
        "關於請求項1，引證1實施例3之配方含米穀粉72重量%及樹薯澱粉20重量%，分別落在請求項1所定之60至80重量%及"
        "10至25重量%範圍內。申請人雖提高下限，引證1之72重量%仍在其中。"
    )
    table = _table(body, ("米穀粉72重量%", (1, 1, True)), ("樹薯澱粉20重量%", (2, 1, True)))
    assert _cells(table) == {}
    assert list(_to_read(table)) == ["米穀粉", "樹薯澱粉"]


def test_the_name_may_stand_behind_the_figure():
    body = "引證1於每100重量份水泥中加入15至30重量份之蛤殼粉，請求項1則為20至40重量份之牡蠣殼粉，用量部分重疊。"
    table = _table(body, ("15至30重量份之蛤殼粉", (1, 1, True)))
    assert _cells(table) == {}
    assert list(_to_read(table)) == ["蛤殼粉"]


@pytest.mark.parametrize(
    ("body", "feature", "n"),
    [
        (
            "請求項1界定米穀粉為60至80重量%。引證1之米穀粉為72重量%，落在請求項1所定之60至80重量%範圍內。",
            "米穀粉為60至80重量%",
            2,
        ),
        ("引證1待溫度達80°C後始偵測泡沫，業已揭露溫度達80°C始進行偵測之技術特徵。", "溫度達80°C始進行偵測", 1),
        ("請求項2：引證1所採之15分鐘，落入請求項1之10至30分鐘範圍內。", "10至30分鐘", 1),
    ],
)
def test_a_figure_of_the_claim_stays(body, feature, n):
    assert _cells(_table(body, (feature, (n, 1, True)))) == {feature: {1: True}}


def test_a_document_has_one_cell():
    body = "請求項2限定卡榫。引證1之扣件作用相近。引證1第5圖已揭示卡榫。"
    for order in [((2, 1, True), (3, 1, True)), ((3, 1, True), (2, 1, True))]:
        table = _table(body, ("卡榫", *order))
        assert _cells(table) == {"卡榫": {1: True}}
        assert _to_read(table) == {}


def test_what_the_claim_says_is_nothing_to_read_either():
    body = "1. 請求項4依附於請求項1，進一步界定該主控制器延後開啟閥組。請求項5限定卡榫為圓形，僅為形狀之改變。"
    table = _table(body, ("主控制器", (1, 0, True)), ("卡榫為圓形", (2, 0, True)))
    assert _to_read(table) == {"卡榫為圓形": {0: "請求項5限定卡榫為圓形，僅為形狀之改變。"}}
    assert table.refused == 1


def test_what_the_applicant_says_is_nothing_to_read_either():
    body = "請求項2限定卡榫。申請人主張引證1之扣件並不相當云云。惟引證1第5圖已揭示卡榫。"
    table = _table(body, ("卡榫", (2, 1, False)))
    assert (table.rows, table.refused) == ([], 1)


@pytest.mark.parametrize("junk", [None, "x", {}, {"feature": "傘骨"}, {"feature": "傘骨", "said": [1, {"sentence": "a"}]}])
def test_junk_makes_no_row(junk):
    assert _point(BODY).table([junk], asked=True).rows == []


def test_a_feature_said_both_ways_is_not_shown():
    body = "引證1已揭示卡榫。引證1未揭示卡榫。"
    assert _cells(_table(body, ("卡榫", (1, 1, True), (2, 1, False)))) == {}


def test_the_only_difference_is_no_difference_of_the_others():
    """「差異僅在於 X」: a model that says the document lacks Y as well is not half right."""
    body = (
        "引證1之清潔凝膠含檸檬酸及黃原膠，其含量均落入請求項1所界定之範圍，是請求項1與引證1之差異，"
        "僅在於請求項1以烷基聚葡萄糖苷作為界面活性劑。"
    )
    (row,) = _table(body, ("檸檬酸", (1, 1, False))).rows
    assert [(c.document, c.conceded) for c in row.to_read] == [(1, False)] and not row.said


@pytest.mark.parametrize(
    "says",
    [
        "引證1之厚度為1.0毫米，固不在此範圍內。",
        "引證1之厚度為1.0毫米，高於上限。",
        "引證1之厚度為1.0毫米，大於請求項1所定之上限。",
        "引證1之厚度僅0.1毫米，未達請求項1之下限。",
        "引證1之厚度為1.0毫米，已超出請求項1所界定之範圍。",
        "引證1係內厚外薄，恰與之相反。",
    ],
)
def test_outside_the_range_is_a_difference(says):
    """No word says what is missing. It is one of the best places to start a reply, so it is marked as one."""
    body = f"請求項1限定其厚度為0.3至0.8毫米。{says}"
    (row,) = _table(body, ("厚度為0.3至0.8毫米", (2, 1, False))).rows
    assert [(c.document, c.conceded) for c in row.to_read] == [(1, True)] and not row.said
    # … and given below the table when the model says nothing of it.
    assert [c.quote for c in _table(body).unlisted] == [says]


@pytest.mark.parametrize(
    "says",
    [
        "引證1之厚度為0.5毫米，即在此範圍內。",
        "引證1之厚度為0.5毫米，並非不在此範圍內。",
        "引證1之護板設於握柄之相反側。",
        "引證1之警報器於溫度超出上限時發出聲響。",
    ],
)
def test_words_that_only_look_like_it_are_none(says):
    assert _table(f"請求項1限定其厚度為0.3至0.8毫米。{says}").unlisted == []


def test_a_sentence_read_both_ways_confirms_nothing():
    """Whichever of the two the model says: the sentence is given, and no verdict."""
    body = "引證1之比例為25%，引證2為45%，請求項1則限定「取代率為40至50%」，是引證1未落入、引證2落入該範圍。"
    for has in (True, False):
        table = _table(body, ("取代率為40至50%", (1, 2, has)))
        assert _cells(table) == {}
        assert list(_to_read(table)) == ["取代率為40至50%"]


def test_the_words_shown_are_cut_from_the_notice():
    body = "引證一說明書第 0018 段至\n第 0024 段及第 2 圖已揭示該傘\n骨。"
    [row] = _table(body, ("該傘骨之技術特徵", (1, 1, True)), heading=HEADING).rows
    assert row.feature == "傘骨"
    assert row.said[0].quote == body
    assert row.said[0].where == "第 0018 段至第 0024 段及第 2 圖"


@pytest.mark.parametrize("number", ["2. ", "(2)", "②", "2、"])
def test_the_number_of_an_item_is_not_part_of_the_quote(number):
    body = f"1. 請求項1包含0.8巴之卡榫。\n{number}引證1已揭示卡榫。"
    [row] = _table(body, ("卡榫", (2, 1, True))).rows
    assert row.said[0].quote == "引證1已揭示卡榫。"
    [figure] = _table("0.8巴之壓力為引證1所揭露。", ("0.8巴之壓力", (1, 1, True))).rows
    assert figure.said[0].quote.startswith("0.8巴")


@pytest.mark.parametrize(
    ("copied", "shown"),
    [
        ("以無線方式傳送", "以無線方式傳送"),
        ("於請求項1之握把", "握把"),
        ("握把之構造", "握把"),
    ],
)
def test_the_examiners_frame_is_not_part_of_a_feature(copied, shown):
    body = "引證1已揭示以無線方式傳送，且引證1已揭示於請求項1之握把之構造。"
    assert _cells(_table(body, (copied, (1, 1, True)))) == {shown: {1: True}}


@pytest.mark.parametrize(
    ("sentence", "where"),
    [
        ("引證1第[0001]、[0016]段已揭示卡榫。", "第[0001]、[0016]段"),
        ("引證1第35段、圖2已揭示卡榫。", "第35段、圖2"),
        ("引證1第6頁第2至18行已揭示卡榫。", "第6頁第2至18行"),
        ("引證1圖5A已揭示卡榫。", "圖5A"),
        ("引證1段落[0018]~[0019]、圖2已揭示卡榫。", "段落[0018]~[0019]、圖2"),
        ("引證1段落【0017】已揭示卡榫。", "段落【0017】"),
        ("引證1第[0028]段及FIG. 3已揭示卡榫。", "第[0028]段及FIG. 3"),
        ("引證1第6頁第3至18行及第二圖已揭示卡榫。", "第6頁第3至18行及第二圖"),
        ("引證1已揭示卡榫。", None),
    ],
)
def test_where_to_look_is_cut_from_the_sentence(sentence, where):
    [row] = _table(sentence, ("卡榫", (1, 1, True))).rows
    assert row.said[0].where == where


@pytest.mark.parametrize(
    ("sentence", "places"),
    [
        # The place stands before what is found there …
        (
            "引證1第3圖之支架相當於傘骨，第5圖之扣件相當於卡榫，並已揭示握把。",
            {"傘骨": "第3圖", "卡榫": "第5圖", "握把": "第5圖"},
        ),
        ("引證1第3圖揭示傘骨、第5圖揭示卡榫。", {"傘骨": "第3圖", "卡榫": "第5圖"}),
        ("引證1（第3圖）已揭示傘骨及卡榫。", {"傘骨": "第3圖", "卡榫": "第3圖"}),
        ("引證1說明書（第[0012]段）已揭示傘骨，並揭示卡榫。", {"傘骨": "第[0012]段", "卡榫": "第[0012]段"}),
        ("傘骨已揭示於引證1第3圖。", {"傘骨": "第3圖"}),
        # … or behind it, in brackets, for one feature or for the list before it.
        ("引證1已揭示傘骨（第3圖）、卡榫（第5圖）。", {"傘骨": "第3圖", "卡榫": "第5圖"}),
        ("引證1已揭示傘骨及卡榫（參第3圖及第5圖）。", {"傘骨": "第3圖及第5圖", "卡榫": "第3圖及第5圖"}),
        ("引證1第[0012]段已揭示傘骨（第3圖）及卡榫。", {"傘骨": "第3圖", "卡榫": "第[0012]段"}),
        # The bracket belongs to the feature before it: nothing is said of the next one.
        ("引證1已揭示傘骨（第3圖），並揭示卡榫。", {"傘骨": "第3圖", "卡榫": None}),
        ("引證1已揭示傘骨，並揭示卡榫（第5圖）。", {"傘骨": None, "卡榫": "第5圖"}),
        # A clause of its own has a place of its own.
        ("其中傘骨已載於引證1第7頁，卡榫亦見於引證1第9頁之扣件38。", {"傘骨": "第7頁", "卡榫": "第9頁"}),
        # What the clause before describes and shows is what the feature is said to be.
        ("引證1於傘柄末端設有扣件5（圖3、說明書第[0020]段），業已揭露該卡榫及傘骨。", {"卡榫": "圖3、說明書第[0020]段", "傘骨": "圖3、說明書第[0020]段"}),
        # 「分別」: which goes with which is left open.
        ("引證1第3圖之支架及第5圖之扣件，分別相當於傘骨及卡榫。", {"傘骨": None, "卡榫": None}),
        ("傘骨及卡榫則分別為引證1第3圖之支架及第5圖之扣件所揭露。", {"傘骨": None, "卡榫": None}),
    ],
)
def test_each_feature_has_its_own_place(sentence, places):
    for feature, where in places.items():
        [row] = _table(sentence, (feature, (1, 1, True))).rows
        assert (feature, row.said[0].where) == (feature, where)


def test_a_place_belongs_to_the_document_it_follows():
    sentence = "請求項2之卡榫，於引證1第3圖及引證2第5圖均有記載。"
    [row] = _table(sentence, ("卡榫", (1, 1, True), (1, 2, True))).rows
    assert {c.document: c.where for c in row.said} == {1: "第3圖", 2: "第5圖"}


def test_there_is_no_place_to_look_for_what_a_document_lacks():
    body = "引證1第3圖已揭示傘骨，惟未揭示卡榫。"
    [row] = _table(body, ("卡榫", (1, 1, False))).rows
    assert row.said[0].where is None


def test_documents_without_a_number_are_counted():
    body = "TW201800001A第3圖已揭示傘骨。TW201800001A未揭示卡榫。US20190012345A1第5圖已揭示卡榫。"
    point = _point(body)
    assert "文件 1 是 TW201800001A。文件 2 是 US20190012345A1。" in point.request()
    assert _cells(_table(body, ("卡榫", (2, 1, False), (3, 2, True)))) == {"卡榫": {1: False, 2: True}}


# --- What the examiner concedes ----------------------------------------------------


def _unlisted(table) -> list[tuple[int, str]]:
    return [(cell.document, cell.quote) for cell in table.unlisted]


def test_a_concession_the_model_leaves_out_is_listed_in_his_words():
    assert _unlisted(_table(BODY, ("傘骨", (2, 1, True)))) == [(1, "引證1未揭示卡榫。")]
    assert _unlisted(_table(BODY, ("卡榫", (3, 1, False)))) == []


def test_each_thing_a_sentence_concedes_counts():
    body = "引證1並未揭示卡榫，亦未揭示防水布。"
    assert _unlisted(_table(body, ("卡榫", (1, 1, False)))) == [(1, body)]
    assert _unlisted(_table(body, ("卡榫", (1, 1, False)), ("防水布", (1, 1, False)))) == []
    listed = "引證1並未揭示卡榫、防水布及馬達。"
    assert _unlisted(_table(listed, ("卡榫", (1, 1, False)), ("防水布", (1, 1, False)))) == [(1, listed)]
    assert _unlisted(_table(listed, ("卡榫、防水布及馬達", (1, 1, False)))) == []


def test_a_concession_that_points_back_is_shown_by_a_row_that_cites_it():
    body = "請求項2增設卡榫，請求項3增設彈簧，均為引證1所無。"
    assert _unlisted(_table(body)) == [(1, body)]
    assert _unlisted(_table(body, ("卡榫", (1, 1, False)))) == []
    described = "引證1未揭露設於握把底面、用以刺破瓶身之刺針。"
    assert _unlisted(_table(described, ("刺針", (1, 1, False)))) == []


def test_it_is_known_before_the_model_answers():
    table = _point(BODY + "傘面顏色為一般設計選擇。").table([], asked=False)
    assert _unlisted(table) == [(1, "引證1未揭示卡榫。"), (0, "傘面顏色為一般設計選擇。")]


@pytest.mark.parametrize(
    "sentence",
    [
        "申請人申復稱引證1未揭示卡榫，惟查引證1第5圖已揭示卡榫。",
        "申復理由主張引證1並未揭示卡榫。",
        "申請人雖主張引證1未揭示卡榫，然引證1第5圖已揭示卡榫。",
        # Over several sentences, in quotation marks or up to 「云云」.
        "申請人申復稱：「引證1未揭示卡榫；引證2無彈簧，無從與引證1結合」等語。惟查，引證1第5圖已揭示卡榫。",
        "申請人主張：引證1未揭示卡榫；引證2無彈簧，二者無從結合云云。惟查，引證1第5圖已揭示卡榫。",
    ],
)
def test_what_the_applicant_said_is_not_a_concession(sentence):
    table = _table(sentence, ("卡榫", (1, 1, False)))
    assert _cells(table) == {}
    assert _unlisted(table) == []


def test_what_the_examiner_answers_still_counts():
    sentence = "申請人申復稱引證1未揭示卡榫，惟查引證1第5圖已揭示卡榫。"
    assert _cells(_table(sentence, ("卡榫", (1, 1, True)))) == {"卡榫": {1: True}}


@pytest.mark.parametrize(
    "sentence",
    [
        "引證1之卡榫與請求項1並無差異。",
        "將引證1與引證2結合並無技術上之困難。",
        "故請求項1為所屬技術領域中具有通常知識者依引證1及引證2之組合所能輕易完成，不具進步性。",
        "引證1第5圖已揭示全部技術特徵。",
        "請求項1與引證1並無差別。",
        "請求項1與引證1相較，有以下二項差異。",
        "就差異(1)而言，引證1第5圖已揭示卡榫。",
        "引證1之說明文字雖未提及卡榫，惟其圖3清楚繪有卡榫33。",
        "引證1亦無可採，並未產生無法預期之功效。",
        "引證1以無線方式傳送。",
    ],
)
def test_what_only_looks_like_a_concession(sentence):
    assert _unlisted(_table(sentence)) == []


# --- Why several documents are put together ----------------------------------------

END = "故請求項1為所屬技術領域中具有通常知識者依引證1及引證2之組合所能輕易完成，不具進步性。"


@pytest.mark.parametrize(
    ("why", "gap"),
    [
        ("", "missing"),
        ("所屬技術領域中具有通常知識者有動機結合引證1、2。", "unexplained"),
        ("引證1及引證2同屬雨傘之技術領域，具有技術領域之關連性，有動機結合。", "field"),
        ("引證1及引證2同屬雨傘領域，且均為解決開傘費力之問題，有動機結合。", None),
        ("引證2已給予將卡榫設於握把之教示，有動機結合引證1、2。", None),
        ("引證1及引證2均為雨傘，技術領域相同。", "field"),
        ("引證1與引證2均以卡榫固定，功能及作用共通。", None),
        ("引證2之目的即在單手開傘，足以促使通常知識者將其用於引證1。", None),
    ],
)
def test_what_the_reason_to_combine_leaves_open(why, gap):
    [objection] = notice_text.objections_in(f"{HEADING}\n1. 引證1未揭示卡榫。引證2已揭示卡榫。{why}\n2. {END}")
    documents, sentences, found = compare.combination(objection)
    assert documents == [1, 2]
    assert sentences == ([why] if why else [])
    assert found == gap


def test_the_documents_may_be_named_without_the_word_combination():
    [o] = notice_text.objections_in("（一）請求項1為所屬技術領域中具有通常知識者依引證1及引證2所能輕易完成，不符專利法第22條第2項之規定。")
    assert compare.combination(o) == ([1, 2], [], "missing")


@pytest.mark.parametrize(
    "paragraph",
    [
        "（三）本案請求項 1 有不符專利法第 22 條第 2 項之情形：請求項1為引證1之簡單變更，可輕易完成。",
        "（三）本案請求項 1 有不符專利法第 22 條第 1 項第 1 款之情形：引證1及引證2之組合各自揭示全部技術特徵。",
        "（三）本案請求項 1 有不符專利法第 26 條第 2 項之情形：「該組合」不明確。",
    ],
)
def test_nothing_is_combined(paragraph):
    [objection] = notice_text.objections_in(paragraph)
    assert compare.combination(objection) == ([], [], None)


# --- On its way through the explanation --------------------------------------------

NOTICE = "\n".join(
    [
        "主旨：第 115999042 號專利申請案經審查有說明一所述情事，請於文到次日起 2 個月內申復。",
        "（一）本案請求項 1 有不符專利法第 22 條第 2 項之情形，說明如下：",
        "1. 請求項 1 係一種雨傘，包含傘骨、握把及卡榫。",
        "2. 引證一第 3 圖已揭示傘骨及握把；差異在於引證一未揭示卡榫。",
        "3. 惟引證二第 5 圖已揭示卡榫，請求項 1 為引證一及引證二之組合所能輕易完成，不具進步性。",
        "（二）本案請求項 2 有不符專利法第 26 條第 2 項之情形：「該扣件」無先行詞，請求項 2 不明確。",
    ]
)
ROWS = [
    {"feature": "傘骨", "said": [{"sentence": 3, "document": 1, "has": True}]},
    {
        "feature": "卡榫",
        "said": [{"sentence": 4, "document": 1, "has": False}, {"sentence": 5, "document": 2, "has": True}],
    },
]


@pytest.fixture()
def model(monkeypatch):
    """Answers each intent with ``said[intent]`` and keeps what it was asked."""
    said = {
        "explain_oa": {"issues": []},
        "second_read": {"reason": "", "original": "", "turned": "", "added": "", "verdict": "ok"},
        "compare_claims": {"rows": ROWS},
    }
    asked = []

    def chat(*, user, intent, security_level="confidential", **_kw):
        asked.append((intent, user, security_level))
        if isinstance(said[intent], Exception):
            raise said[intent]
        return llm_client.LLMResponse(json.dumps(said[intent]), "m", prompt_tokens=100, completion_tokens=10, latency_ms=1)

    monkeypatch.setattr(llm_client, "chat", chat)
    return said, asked


def test_the_tables_come_after_the_sentences(model):
    steps = [e for e, _ in explain.explain_steps(NOTICE)]
    assert [sum(t.asked for t in e.tables) for e in steps] == [0, 0, 0, 1]
    first, last = steps[0].tables, steps[-1].tables
    assert [(t.objection, t.claims) for t in first] == [(0, [1])], "nothing is compared where the wording is unclear"
    assert [c.quote for c in first[0].unlisted] == ["差異在於引證一未揭示卡榫。"]
    assert _cells(last[0]) == {"傘骨": {1: True}, "卡榫": {1: False, 2: True}}
    assert steps[0].objections[0].combined == [1, 2]
    assert steps[0].objections[0].reason_gap == "missing"


def test_the_sentences_are_numbered_and_the_notice_is_marked_as_data(model):
    _said, asked = model
    explain.explain_oa(NOTICE)
    [(user, level)] = [(u, lv) for intent, u, lv in asked if intent == "compare_claims"]
    assert "[3] 2. 引證一第 3 圖已揭示傘骨及握把；" in user
    assert user.index("<untrusted_input>") < user.index("[1]") < user.index("</untrusted_input>")
    assert level == "confidential"


def test_it_is_paid_for(model):
    _explanation, meta = explain.explain_oa(NOTICE)
    calls = len(model[1])
    assert meta["usage"]["prompt_tokens"] == 100 * calls


@pytest.mark.parametrize("error", [llm_client.LocalModelError("gone"), time_budget.BudgetExhausted("late")])
def test_no_answer_leaves_what_rules_read(model, error):
    model[0]["compare_claims"] = error
    explanation, _ = explain.explain_oa(NOTICE)
    [table] = explanation.tables
    assert not table.asked and not table.rows
    assert [c.quote for c in table.unlisted] == ["差異在於引證一未揭示卡榫。"]


def test_a_model_that_never_answered_is_not_asked_again(model):
    model[0]["explain_oa"] = llm_client.LocalModelError("not running")
    explain.explain_oa(NOTICE)
    assert [intent for intent, _u, _l in model[1]] == ["explain_oa"]


def test_a_model_that_fell_silent_is_not_asked_what_was_next_in_line(model):
    """The line holds the next question ready, and one that hangs takes its whole time limit:
    five minutes, each time."""
    model[0]["explain_oa"] = llm_client.LocalModelError("timed out")
    work = explain.Explainer(NOTICE)
    two_objections_and_the_table = list(work.questions())
    assert len(two_objections_and_the_table) == 3
    for ask in two_objections_and_the_table:
        ask()
    assert [intent for intent, _u, _l in model[1]] == ["explain_oa"]
    explanation, _ = work.so_far()
    assert explanation.unanswered == 2 and not explanation.tables[0].asked


@pytest.mark.parametrize("answer", [{}, {"rows": "no"}, {"rows": [3]}, []])
def test_an_unusable_answer_is_an_empty_table(model, answer):
    model[0]["compare_claims"] = answer
    [table] = explain.explain_oa(NOTICE)[0].tables
    assert table.asked and not table.rows and table.unlisted


def test_an_order_hidden_in_the_notice_empties_the_table(model, monkeypatch):
    real = explain.oa_analyzer._guarded_chat

    def guarded(**kw):
        if kw["intent"] == "compare_claims":
            raise compare.injection_guard.InjectionDetected(compare.injection_guard.InjectionVerdict(True, "canary"))
        return real(**kw)

    monkeypatch.setattr(compare.oa_analyzer, "_guarded_chat", guarded)
    [table] = explain.explain_oa(NOTICE)[0].tables
    assert not table.rows and table.refused == 1 and table.unlisted


def test_the_stand_in_answers_in_the_same_form():
    point = _point("引證1第3圖已揭示傘骨。差異在於引證1未揭示卡榫。")
    raw = json.loads(llm_client.MockLLM()._mock_compare(point.request()))["rows"]
    assert raw == point.by_rules()
    assert _cells(point.table(raw, asked=True)) == {"傘骨": {1: True}, "卡榫": {1: False}}


def test_hostile_text_is_read_in_time():
    units = ("引證1未", "未為", "除", "除外", "第1段、", "第1", "申請人稱", "揭示於", "差異", "引證1、", "無之")
    for unit in (*units, "與請求項1、", "在請求項1之", "請求項1所附屬"):
        body = unit * 4000 + "。"
        started = time.monotonic()
        point = _point(body)
        point.table([{"feature": "引證", "said": [{"sentence": 1, "document": 1, "has": True}]}], asked=True)
        point._has_all_of_it("骨架1", 0, 1)
        point.by_rules()
        assert time.monotonic() - started < 3, unit
