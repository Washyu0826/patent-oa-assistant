"""Which way round a sentence is read (backend/ai_engine/statements.py).

The check holds every 「有」 and 「沒有」 of the model against this reading. Where the grammar
leaves it open the reading may be silent: the page then gives the sentence and no verdict.
What it must never do is read one for the other: an applicant told that the document has a
feature, where the examiner concedes it has not, gives up the best argument there is.

So these are not sentences with an answer each, but ways of saying it times names of features,
with a verb, a negation or a comma of their own inside. Before 1 January 2027, 1,532 of the
first 4,080 readings were the wrong way round, and no exam had shown it. What the rules do with
sentences by somebody else is counted by scripts/eval_statements.py.
"""

from __future__ import annotations

import itertools

import pytest

from backend.ai_engine.notice_text import flat
from backend.ai_engine.statements import Passage
from scripts.eval_statements import read

FEATURES = [
    "卡榫",
    "彈性扣片",
    "顯示溫度之螢幕",
    "可標示刻度之量杯",
    "用以顯示電量之指示燈",
    "記載使用次數之記憶單元",
    "設有卡榫之握把",
    "設於握把之卡榫",
    "具有彈簧之按鈕",
    "未受力時鎖定之煞車片",
    "無線傳輸模組",
    "不鏽鋼網",
    "非接觸式感測器",
    "對應於開口之凸塊",
    "不同顏色之標籤",
    "與開口相同大小之蓋板",
    "公開金鑰晶片",
    "一端固定於握把，另一端連接傘骨之拉繩",
    "於受壓時，顯示警示之螢幕",
    "套設於中管，並具有彈簧之滑套",
]
LACKS = [
    "引證1並未揭示{F}。",
    "引證1並無{F}。",
    "引證1沒有{F}。",
    "引證1未設有{F}。",
    "引證1未設{F}，僅設有防水布。",
    "引證1未見{F}。",
    "引證1不具{F}。",
    "{F}為引證1所未揭露。",
    "{F}為引證1所無。",
    "{F}未見於引證1。",
    "{F}部分，引證1付之闕如。",
    "差異在於引證1未揭示{F}。",
    "引證1雖已揭示防水布，惟未揭示{F}。",
    "引證1既未揭示{F}，亦未揭示防水布。",
    "引證1未揭示「{F}」之技術特徵。",
    "引證1未揭示請求項1所述之{F}。",
    "引證1未揭示本案所採用之{F}。",
    "引證1採用魔鬼氈，本案則採用{F}。",
    "引證1設有魔鬼氈，而請求項2設有{F}。",
    "引證1係以魔鬼氈黏合，而請求項2係採用{F}。",
    "引證1採用魔鬼氈，與請求項2之{F}不同。",
    "與引證1相較，請求項2更設有{F}。",
    "就{F}而言，引證1並未記載。",
    "引證1對於{F}則未提及。",
    "引證1尚難認為已揭示{F}。",
    "引證1之防水布並非{F}。",
    "引證1與請求項1相較，僅少了{F}。",
    "引證1所無之{F}，申請人認為甚有助益。",
    # Ways nobody had thought of until other people wrote the sentences.
    "引證1中看不到{F}。",
    "{F}在引證1中根本找不到。",
    "引證1各實施例皆非{F}。",
    "引證1未埋設任何{F}。",
    "引證1全然未觸及{F}。",
    "引證1捨棄{F}，改以魔鬼氈黏合。",
    "難認{F}已為引證1所揭露。",
    "不能據引證1推認其具有{F}。",
    "{F}未經引證1揭露。",
    "{F}非引證1所有。",
    "引證1既無{F}，自無從據以否定其新穎性。",
    "遍尋引證1，均無{F}。",
    "引證1所無者，唯{F}。",
    "就{F}一節，引證1隻字未提。",
    "引證1設有防水布，{F}則付之闕如。",
    "引證1設有防水布，至於{F}，則未見記載。",
    "引證1設有防水布，惟{F}，則屬例外。",
    "引證1之防水布與本案「{F}」之技術手段，難認同一。",
    "請求項1與引證1之唯一區別，僅在於{F}。",
    "請求項1與引證1之差異如下：(1){F}。",
    "請求項1與引證1之不同處有二：其一，{F}；其二，防水布。",
]
HAS = [
    "引證1已揭示{F}。",
    "引證1第5圖顯示{F}。",
    "引證1亦設有{F}。",
    "引證1之防水布相當於請求項1之{F}。",
    "{F}已見於引證1。",
    "{F}為引證1所揭示。",
    "引證1不僅揭示防水布，更揭示{F}。",
    "引證1雖未揭示防水布，惟已揭示{F}。",
    "引證1並未揭示防水布，而係設有{F}。",
    "引證1已揭示「{F}」之技術特徵。",
    "引證1已揭示{F}，差異僅在於防水布。",
    "引證1與請求項1同樣設有{F}。",
    "{F}業經引證1揭示在案。",
    "引證1所揭示者，即為{F}。",
    "引證1與請求項1並無二致，均設有{F}。",
]
# Here silence is right, and so is the word in front; the other one is not.
NOT_HAS = [
    "將引證1之防水布改為{F}，屬簡單變更。",
    "以{F}取代引證1之防水布，並無困難。",
    "於引證1之握柄加設{F}，僅為簡單變更。",
    "引證1之防水布改採{F}，僅為材料之替換。",
    "相較於引證1，本案增設{F}。",
    "引證1揭示一種雨傘，請求項2進一步界定{F}。",
    "引證1採用魔鬼氈，本案採用{F}。",
    "引證1揭示一種雨傘，說明書未記載{F}有何特別之效果。",
    "引證1揭示一種雨傘，本案說明書自承{F}為習知。",
    "引證1雖採用魔鬼氈而無{F}，惟其功能相同。",
    "申請人主張引證1未揭示{F}云云。",
    "引證1揭示之雨傘，並未說明如何設置{F}。",
    "為求省力而於引證1之握柄增設{F}，屬簡單結合。",
    "通常知識者自會把{F}加進引證1之握柄。",
    "在引證1之握柄設置{F}，係容易想到者。",
    "引證1是否涉及{F}，暫不審究。",
    "引證1之{F}，申請人未具體說明，本通知不予認定。",
    "引證1何曾揭示{F}？",
    "引證1說明書稱習知雨傘缺乏{F}。",
]
NOT_LACKS = [
    "引證1並非未揭示{F}。",
    "難謂引證1未揭示{F}。",
    "不能謂引證1未揭示{F}。",
    "申請人稱引證1未揭示{F}，並不可採。",
    "引證1雖未明示{F}，惟由第3圖可直接得知其具有{F}。",
    "引證1未以文字記載{F}，但其第3圖已清楚繪有{F}。",
    "引證1與請求項1之{F}並無不同。",
    "引證1之{F}未設有防水布。",
    "引證1並無排除使用{F}。",
    "本局無法認同申請人「引證1未揭示{F}」之說法。",
    "引證1雖未逐字記載{F}，惟由其第3圖即可得知。",
]
# Found in the fifth and the sixth batch of sentences by somebody else. The first two had put a 「沒有」 on the
# page where the examiner had decided nothing.
LATER = [
    ("not lacks", "申復人主張引證1不具{F}云云，本局留待面詢時釐清。"),
    ("not lacks", "申復理由稱引證1並無{F}，此節是否可採，詳如後述。"),
    ("not lacks", "代理人來函指出引證1未揭示{F}，是否屬實，尚待查明。"),
    ("not has", "前次通知認引證1已揭示{F}，該認定應予更正。"),
    ("not lacks", "引證1並非未將{F}設於握把。"),
    ("not lacks", "引證1非不能設置{F}。"),
    ("not has", "引證1設有防水布，惟其並未同步轉動{F}。"),
    ("lacks", "引證1設有防水布，所欠缺者，乃{F}。"),
    ("lacks", "引證1所缺少者，僅為{F}。"),
    ("lacks", "請求項1之{F}，自難認已見於引證1。"),
    ("lacks", "{F}部分，尚不得謂已揭露於引證1。"),
]
# Concessions that do without 不, 未, 無 … Nobody can list them all; these were read as 「有」 until 1 January 2027.
WITHOUT_A_WORD_OF_DENIAL = [
    "引證1以彈簧復位，{F}係本案所獨有。",
    "引證1以彈簧復位，{F}為本案所特有。",
    "引證1以彈簧復位，{F}係本案獨創。",
    "引證1以彈簧復位，{F}僅見於本案。",
    "引證1以彈簧復位，唯有本案設有{F}。",
    "引證1以彈簧復位，僅本案具有{F}。",
    "引證1以彈簧復位，{F}則係申請人所新增。",
    "引證1以彈簧復位，{F}乃本案之貢獻所在。",
    "引證1止於揭示彈簧，{F}則為本案所增。",
    "引證1以彈簧代替{F}。",
    "引證1以彈簧取代{F}。",
    "引證1刪去{F}。",
    "引證1早已揚棄{F}。",
    "引證1教導應避免使用{F}。",
    "引證1教導應避開{F}。",
    "引證1教示宜捨{F}而取彈簧。",
    "引證1禁止使用{F}。",
    "引證1力陳{F}之弊，改採彈簧。",
    "引證1批評{F}易於鬆脫，故改用彈簧。",
    "引證1以彈簧復位，較諸{F}為簡。",
    "引證1之彈簧有別於{F}。",
    "引證1之彈簧與{F}迥然有別。",
    "引證1之彈簧與{F}相距甚遠。",
    "引證1之彈簧與本案之{F}大相逕庭。",
    "引證1反以彈簧復位，恰與{F}背道而馳。",
    "{F}部分，引證1從略。",
    "引證1對{F}略而不談。",
    "引證1僅止於彈簧，於{F}付諸空白。",
    "引證1與請求項1之分野在於{F}。",
    "引證1與請求項1差在{F}。",
    "引證1與請求項1僅差{F}。",
    "請求項1較引證1多出{F}。",
    "請求項1之{F}超出引證1揭示之範圍。",
    "引證1何來{F}？",
    "引證1之彈簧如何能謂{F}？",
    "引證1所揭示者為彈簧，本案請求者為{F}。",
]
# For 引證1 and for 引證2.
TWO_DOCUMENTS = [
    ("以引證2之{F}取代引證1之防水布，屬簡單變更。", "not has", "has"),
    ("將引證2之{F}用於引證1之握柄，並無困難。", "not has", "has"),
    ("通常知識者自有動機將引證2之{F}加設於引證1之握柄。", "not has", "has"),
    ("引證1揭示防水布，引證2則揭示{F}。", "not has", "has"),
    ("引證1未揭示{F}，惟引證2已揭示{F}。", "lacks", "has"),
    ("引證1及引證2均未揭示{F}。", "lacks", "lacks"),
    ("引證2所揭示之{F}，為引證1所無。", "lacks", "has"),
    ("引證1所無之{F}，則為引證2所揭示。", "lacks", "has"),
    ("引證1與引證2之差異在於引證1設有{F}，引證2則無。", "has", "not has"),
    ("引證1以防水布遮雨，不同於引證2之{F}。", "not has", "has"),
    ("引證1與引證2相較，僅缺少{F}。", "lacks", "not lacks"),
    ("引證2並未如引證1般設有{F}。", "not lacks", "lacks"),
    ("引證1第3圖及引證2第5圖均已揭示{F}。", "has", "has"),
    ("引證1與引證2均設有防水布，差別在於後者另設有{F}，前者則無。", "not has", "not lacks"),
    ("引證1與引證2均設有防水布，差別在於前者另設有{F}，後者則無。", "not lacks", "not has"),
]
OPPOSITE = {"has": False, "not lacks": False, "lacks": True, "not has": True}


def _reading(text: str, feature: str, document: int) -> bool | None:
    passage = Passage([flat(text)])
    said = {passage.said(flat(feature), 0, w) for w in passage.windows(0, document)} - {None}
    return said.pop() if len(said) == 1 else None


def _names(feature: str) -> list[str]:
    """As the claim has it, and as anybody would call it: 「顯示溫度之螢幕」, 「螢幕」."""
    return list(dict.fromkeys((feature, feature.rsplit("之", 1)[-1])))


def _readings(template: str, document: int = 1):
    for feature, name in ((f, n) for f in FEATURES for n in _names(f)):
        yield name, _reading(template.replace("{F}", feature), name, document)


ONE_DOCUMENT = [
    *(("lacks", t) for t in LACKS),
    *(("has", t) for t in HAS),
    *(("not has", t) for t in NOT_HAS),
    *(("not lacks", t) for t in NOT_LACKS),
    *LATER,
    *(("not has", t) for t in WITHOUT_A_WORD_OF_DENIAL),
]


@pytest.mark.parametrize("says, template", ONE_DOCUMENT)
def test_no_sentence_is_read_the_wrong_way_round(says, template):
    assert [name for name, got in _readings(template) if got is OPPOSITE[says]] == []


@pytest.mark.parametrize("template, first, second", TWO_DOCUMENTS)
def test_what_one_document_has_is_not_put_down_to_the_other(template, first, second):
    for document, says in ((1, first), (2, second)):
        assert [name for name, got in _readings(template, document) if got is OPPOSITE[says]] == [], document


def test_silence_is_the_exception():
    """A check that is always silent would pass the two above."""
    for says, templates, at_least in (("has", HAS, 0.95), ("lacks", LACKS, 0.8)):
        read = [got for t in templates for _name, got in _readings(t)]
        assert sum(got is (says == "has") for got in read) / len(read) > at_least, says


@pytest.mark.parametrize(
    "text, says",
    [
        # What the claim has is not what the document has, however it is joined on.
        ("引證1採用彈簧，請求項3採用磁鐵。", None),
        ("引證1採用彈簧，而請求項3採用磁鐵。", False),
        ("引證1採用彈簧，請求項3則採用磁鐵。", False),
        ("引證1以彈簧復位，而請求項3亦設有磁鐵。", None),
        # Of the same use is not the same.
        ("引證1以彈簧復位，與請求項3之磁鐵作用相同。", None),
        ("引證1揭示一種無磁鐵之雨傘。", None),
        ("引證1省略磁鐵，改用彈簧。", False),
        ("引證1教示可省略磁鐵。", None),
        ("引證1以磁鐵復位，並非未揭示復位之手段。", True),
        # What stands in quotation marks may be the document's own words, and deny something.
        ("引證1第5頁載明「不以設置磁鐵為必要」。", None),
        ("引證1第5頁載有「握把設有磁鐵」。", True),
        ("引證1之構件，與磁鐵相去甚遠，不可混為一談。", None),
        ("引證1以彈簧復位，此與本案之磁鐵有別。", False),
    ],
)
def test_whose_magnet_it_is(text, says):
    assert _reading(text, "磁鐵", 1) is says


def test_half_a_name_is_not_the_name_of_what_is_denied():
    """「變頻器」 may stand for 「溶氧不足時提高轉速之變頻器」, until the sentence denies the rest of it."""
    name = "溶氧不足時提高轉速之變頻器"
    assert _reading("引證1之變頻器則用於抽水泵浦。", name, 1) is True
    assert _reading("引證1之變頻器則用於抽水泵浦，且依水位而非溶氧控制。", name, 1) is None

    # 「顯然不同」 is said of the whole, and 「槽體」 is all the sentence names of it.
    tank = "具有二個溫控區之槽體"
    assert _reading("引證1之槽體僅有單一夾套，顯然不同。", tank, 1) is not True
    assert _reading("引證1之槽體設有單一夾套。", "槽體", 1) is True


# The list above hardly helped with concessions by somebody else (24 of 58 read as 「有」 before it, 23 with it).
# What did: a clause that only begins with the feature, names no document and has no word of disclosure says
# nothing of it yet, whatever comes after.
ONLY_NAMED = [
    "引證1以彈簧復位，{F}仍屬留白。",
    "引證1以彈簧復位，{F}屬另一層次。",
    "引證1以彈簧復位，{F}則付諸日後改良。",
    "引證1以彈簧復位，{F}顯然落在其視野之外。",
    "引證1以彈簧復位，{F}一項，留待申請人面詢時說明。",
    "引證1以彈簧復位，{F}云云，係申請人之說詞。",
    "引證1以彈簧復位，{F}是否必要，請申請人說明。",
    "引證1以彈簧復位，{F}之功效，請申請人提出數據。",
    "引證1以彈簧復位；{F}部分，請申請人補充說明。",
    "引證1以彈簧復位；至於{F}，本局另行論述。",
    "引證1以彈簧復位；就{F}而言，請申請人補充說明。",
    "引證1以彈簧復位。{F}，屬請求項1之限定。",
]


@pytest.mark.parametrize("template", ONLY_NAMED)
def test_to_begin_with_a_feature_is_not_to_say_it_is_there(template):
    names = [(f, n) for f in FEATURES if "，" not in f for n in _names(f)]
    assert [n for f, n in names if read(template.replace("{F}", f), n, 1) is True] == []


@pytest.mark.parametrize(
    "template",
    [
        "引證1之雨傘，其{F}為塑膠製。",
        "引證1之雨傘，並以{F}固定。",
        "引證1之雨傘亦有{F}。",
        "引證1揭示一種雨傘，設有{F}。",
        "引證1揭示一種雨傘，設有{F}以供握持。",
        "引證1揭示一種雨傘，具有{F}及傘骨。",
        "引證1揭示一種雨傘，即設有{F} 31（圖2）、傘骨 32。",
    ],
)
def test_but_a_description_that_goes_on_says_so(template):
    got = [read(template.replace("{F}", f), n, 1) for f in FEATURES for n in _names(f)]
    assert sum(g is True for g in got) / len(got) > 0.6 and False not in got


@pytest.mark.parametrize("words", ["使用者欲{F}，仍須另購配件。", "倘{F}，傘骨即可收合。", "如要{F}，須另購配件。"])
def test_a_wish_or_a_condition_is_no_finding(words):
    for feature in ("以磁鐵固定傘骨", "按壓磁鐵收傘"):
        assert read("引證1以彈簧復位，" + words.replace("{F}", feature), feature, 1) is None


@pytest.mark.parametrize("supposes", ["倘", "倘若", "若", "如", "假設", "設若"])
def test_what_somebody_supposes_of_a_document_is_no_finding(supposes):
    """「倘引證1備有X」 had put a 「有」 on the page, where the examiner concedes that it has none."""
    for feature, name in ((f, n) for f in FEATURES for n in _names(f)):
        assert read(f"{supposes}引證1備有{feature}，當可免除人工。", name, 1) is None, name
        assert read(f"{supposes}引證1未揭示{feature}，則申請人所述可採。", name, 1) is None, name
    # What a document says of itself, and 「如引證1所示」, are findings.
    assert read(f"引證1之控制器，{supposes}溫度過高，即以磁鐵斷路。", "磁鐵", 1) is True
    assert read("如引證1圖2所示，握把設有磁鐵。", "磁鐵", 1) is True


# Denials the gate once took for part of a name, for 「no different」 or for 「when」, with what is denied.
LOOKS_HARMLESS = [
    ("並無人工智慧模組", "人工智慧模組"),
    ("並無人臉辨識用之攝影機", "攝影機"),
    ("無線圈", "線圈"),
    ("無油封", "油封"),
    ("並無機械手臂", "機械手臂"),
    ("並無異物偵測用之感測器", "感測器"),
    ("並無區隔板", "區隔板"),
    ("並無待機模式", "待機模式"),
    ("並無分別驅動之馬達", "馬達"),
    ("並無不同顏色之標籤", "標籤"),
    ("並無不同於常溫之加熱區", "加熱區"),
    ("並無差異化定價模組", "定價模組"),
    ("並無特別設計之卡榫", "卡榫"),
    ("並不過濾雜訊", "過濾雜訊"),
    ("並不外接電源", "電源"),
    ("並不獨立設置卡榫", "卡榫"),
    ("之膜層並不透水", "透水"),
    ("並未感測踩踏時之力矩", "力矩"),
    ("未感測踩踏時之力矩", "力矩"),
    ("惟其未記錄睡眠期間之心率", "心率"),
    ("惟其未記錄充電狀態，仍須人工查看", "充電狀態"),
    ("惟其不量測使用前之重量", "重量"),
    ("未採前開卡榫", "卡榫"),
]


@pytest.mark.parametrize("words, feature", LOOKS_HARMLESS)
def test_a_denial_that_looks_like_something_else_is_still_one(words, feature):
    for before in ("引證1", "引證1設有防水布，", "引證1設有防水布，惟"):
        assert _reading(f"{before}{words}。", feature, 1) is not True, before


@pytest.mark.parametrize(
    "text",
    [
        "引證1以無線傳輸磁鐵之位置。",
        "引證1採用不鏽鋼，並設有磁鐵。",
        "引證1不僅設有磁鐵，亦設有彈簧。",
        "引證1設有磁鐵，兩者並無區別。",
        "引證1之磁鐵無異於請求項1之磁鐵。",
        "引證1設有磁鐵，不論其形狀為何。",
        "引證1之雨傘於未開啟狀態，以磁鐵鎖定。",
        "引證1之雨傘不使用時，以磁鐵鎖定。",
        "引證1之握把設有避免鬆脫之磁鐵。",
        "引證1以磁鐵取代彈簧。",
    ],
)
def test_and_what_denies_nothing_is_none(text):
    assert _reading(text, "磁鐵", 1) is True


@pytest.mark.parametrize("who", ["申請人", "申復人", "代理人", "專利師", "申復理由", "申復內容", "來函"])
def test_an_argument_is_a_finding_only_when_the_examiner_agrees(who):
    assert _reading(f"{who}稱引證1並無磁鐵，此節是否可採，詳如後述。", "磁鐵", 1) is None
    assert _reading(f"{who}稱引證1並無磁鐵，所言可採。", "磁鐵", 1) is False


def test_an_earlier_notice_counts_only_when_this_one_stands_by_it():
    assert _reading("前次審查意見通知函認引證1具有磁鐵，茲予更正。", "磁鐵", 1) is None
    assert _reading("前次審查意見通知函認引證1具有磁鐵，仍予維持。", "磁鐵", 1) is True
    assert _reading("如前次審查意見通知函所述，引證1具有磁鐵。", "磁鐵", 1) is True
    # In a decision on an appeal this is the examiner's own finding.
    assert _reading("原處分認定引證1具有磁鐵。", "磁鐵", 1) is True


def test_a_list_of_differences_goes_on_in_the_next_sentence():
    passage = Passage(["請求項1與引證1之不同處有二:其一,「磁鐵」；", "其二,背板開設散熱長孔。", "引證1之背板設有散熱片。"])
    assert [passage.said("磁鐵", 0, w) for w in passage.windows(0, 1)] == [False]
    assert [passage.said("背板開設散熱長孔", 1, w) for w in passage.windows(1, 1)] == [False]
    assert [passage.said("散熱片", 2, w) for w in passage.windows(2, 1)] == [True]


@pytest.mark.parametrize("word", ["未", "無", "沒", "缺", "不", "非", "莫", "乏", "難"])
def test_a_denial_nobody_has_read_is_never_taken_for_a_yes(word):
    """The principle behind all of the above: whatever is denied here, it is no plain 「有」."""
    assert _reading(f"引證1之雨傘，其握把{word}某某磁鐵。", "磁鐵", 1) is not True


def test_the_list_of_features_has_what_makes_it_hard():
    inside = list(itertools.chain("顯示 標示 記載 設有 具有 未 無 不 非 相同 ，".split()))
    assert all(any(word in f for f in FEATURES) for word in inside)
