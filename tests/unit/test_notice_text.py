"""What rules read in a notice, tried on the wording of real ones.

The sentence patterns are those of TIPO notices as published judgments quote them;
inventions, documents and numbers here are made up. A claim read wrongly is what an
applicant would act on, so every pattern has its own line.
"""

from __future__ import annotations

import time

import pytest

from backend.ai_engine import notice_text, tw_notice


def _notice(*paragraphs: str) -> str:
    return "\n".join(["主旨：…請查照。", "說明：", "一、本案經審查認為：", *paragraphs, "二、檢送檢索報告1份。"])


def _read(*paragraphs: str) -> list[tuple[list[int], list[str], list[str]]]:
    found = notice_text.objections_in(_notice(*paragraphs))
    return [(sorted(o.claims), list(o.laws), list(o.grounds)) for o in found]


INVENTIVE = (["專利法第22條第2項"], ["inventive_step"])


@pytest.mark.parametrize(
    ("sentence", "claims", "laws", "grounds"),
    [
        ("（三）依據引證1揭示內容，本案請求項1-10不符合專利法第22條第2項之規定：", [*range(1, 11)], *INVENTIVE),
        (
            "（三）依據引證4所揭示之內容，請求項1至2，7至10不符專利法第22條第2項之規定；"
            "依據引證2、4所揭示內容，本案請求項3至6不符專利法第22條第2項之規定。",
            [*range(1, 11)],
            *INVENTIVE,
        ),
        (
            "（二）依據引證1及引證2揭示內容，請求項4至5、9至10、14至15不符合專利法第22條第2項之規定。",
            [4, 5, 9, 10, 14, 15],
            *INVENTIVE,
        ),
        ("㈢依據引證1，本案申請專利範圍第1至3項不符專利法第22條第1項第1款之規定。", [1, 2, 3], ["專利法第22條第1項"], ["novelty"]),
        # A defect of the description names no claim, and two paragraphs of one article.
        # 26(4) is about the form of the papers.
        ("（四）本案說明書不符專利法第26條第1、4項之規定。", [], ["專利法第26條第1項", "專利法第26條第4項"], ["support", "other"]),
        # 26(2) asks for clear claims and for claims the description supports.
        *(
            (f"（五）本案請求項3、5{why}，不符專利法第26條第2項之規定。", [3, 5], ["專利法第26條第2項"], grounds)
            for why, grounds in [
                ("記載「約略」，其範圍不明確", ["clarity"]),
                ("未為說明書所支持", ["support"]),
                ("之範圍不明確，亦未得到說明書支持", ["clarity", "support"]),
                ("用語前後不一", ["clarity"]),
            ]
        ),
        (
            "（五）本案請求項1不符專利法第22條第1項第1款及第2項之規定。",
            [1],
            ["專利法第22條第1項", "專利法第22條第2項"],
            ["novelty", "inventive_step"],
        ),
        (
            "（五）本案請求項1不符專利法第22條第2項及第26條第2項之規定。",
            [1],
            ["專利法第22條第2項", "專利法第26條第2項"],
            ["inventive_step", "clarity"],
        ),
        ("（二）本案請求項1不符專利法第23條之規定。", [1], ["專利法第23條"], ["novelty"]),
        # No article printed: the words say which reason it is.
        ("（二）引證文件1已揭露A+B'之技術內容，故請求項1不具新穎性，請求項2不具進步性，請求項3暫無不准專利事由。",
         [1, 2], [], ["novelty", "inventive_step"]),
        ("（二）本案請求項1至6、8、9有不予專利之理由（請求項7、10、11均未發現有不予專利之理由）。",
         [1, 2, 3, 4, 5, 6, 8, 9], [], ["other"]),
        # The claim it depends on is not the one objected to.
        ("（二）請求項4依附於請求項1，亦不具進步性。", [4], [], ["inventive_step"]),
        ("（二）如請求項1所述之裝置，請求項5記載「約略」，不明確。", [5], [], ["clarity"]),
        ("（二）請求項3於請求項1之基礎上增設卡榫，不具進步性。", [3], [], ["inventive_step"]),
        ("（二）請求項2至4不具進步性：\n1. 請求項2至4均包含請求項1之全部技術特徵。", [2, 3, 4], [], ["inventive_step"]),
        # The opening names them all, however far away the reason is; a later sentence takes up one.
        (
            "（一）請求項1至7及12為所屬技術領域中具有通常知識者依引證1及引證2所能輕易完成，不符專利法第22條第2項之規定。"
            "卡榫已見於引證1，請求項1自不具進步性。",
            [*range(1, 8), 12],
            *INVENTIVE,
        ),
        (
            "（二）請求項5、6相較於引證1、引證2、引證3及引證4之組合不具進步性，違反專利法第22條第2項規定。"
            "請求項6為複數個請求項1之雨傘。",
            [5, 6],
            *INVENTIVE,
        ),
        # What a document leaves open is not what is wrong with the claim.
        ("（二）引證1雖未明確指出傘骨之材料，請求項2仍不具進步性。", [2], [], ["inventive_step"]),
        # What an earlier letter said, and what is still wrong.
        ("（一）前於115年5月20日以審查意見通知函敘明請求項1至8不具新穎性，修正後請求項1、2不具進步性。",
         [1, 2], [], ["inventive_step"]),
        # Copied out of a PDF: the lines break inside the words.
        ("（三）依據引證1揭示內容，本案請求\n項1至3不符合專利法第22\n條第2項之規定，不\n具進步性。", [1, 2, 3], *INVENTIVE),
    ],
)  # fmt: skip
def test_an_objection_as_real_notices_word_it(sentence, claims, laws, grounds):
    assert _read(sentence) == [(claims, laws, grounds)]


@pytest.mark.parametrize(
    ("sentence", "claims", "grounds"),
    [
        # What a reason is called, other than 「不明確」, 「不具進步性」.
        ("（二）請求項3記載之「適當距離」語意不清。", [3], ["clarity"]),
        ("（二）請求項3之「前述把手」所指為何，未臻明確。", [3], ["clarity"]),
        ("（二）說明書未記載配方比例，請求項2難謂已明確且充分揭露。", [2], ["support"]),
        ("（二）請求項2之傘骨為所屬技術領域中具有通常知識者依引證1所能輕易完成。", [2], ["inventive_step"]),
        ("（二）修正後請求項4增加「磁吸扣」，已引進新事項。", [4], ["new_matter"]),
        ("（二）修正後請求項4之磁吸扣，超出申請時說明書、申請專利範圍或圖式所揭露之範圍。", [4], ["new_matter"]),
        ("（二）修正後請求項4不符專利法第43條第2項之規定。", [4], ["new_matter"]),
        ("（二）請求項4至6與請求項1非屬一個廣義發明概念，不具發明單一性。", [1, 4, 5, 6], ["unity"]),
        ("（二）請求項1、2與請求項4、5間無相同或對應之特別技術特徵，不符專利法第33條第2項規定。", [1, 2, 4, 5], ["unity"]),
        ("（二）請求項3除不具發明單一性外，暫無其他不准專利事由。", [3], ["unity"]),
        # Which claims: 「本項」 is the one named last, 「亦同」 needs no reason of its own, and a claim
        # the examiner only compares with, or one from before the amendment, is not objected to.
        ("（二）請求項5增設刻度。引證2之刻度與其相同，故本項不具進步性。", [5], ["inventive_step"]),
        ("（二）請求項1不具進步性，請求項2至8亦同。", [*range(1, 9)], ["inventive_step"]),
        ("（二）請求項7依附於請求項1或請求項2，不具進步性。", [7], ["inventive_step"]),
        ("（二）請求項1係由原請求項2併入，不具新穎性。", [1], ["novelty"]),
    ],
)  # fmt: skip
def test_reasons_and_claims_in_the_words_of_real_refusals(sentence, claims, grounds):
    """Learnt from published decisions (data/eval/real_wording.json); the sentences are not from there."""
    assert [(c, g) for c, _laws, g in _read(sentence)] == [(claims, grounds)]


def test_a_line_that_lists_articles_with_their_claims_is_as_many_objections():
    line = "（一）本案不符專利法第26條第2項（請求項1、6）、第22條第1項第1款（請求項5）及同條第2項（請求項2）之規定。"
    assert _read(line) == [
        ([1, 6], ["專利法第26條第2項"], ["clarity"]),
        ([5], ["專利法第22條第1項"], ["novelty"]),
        ([2], *INVENTIVE),
    ]


def test_items_with_different_reasons_are_different_objections():
    items = "（一）經審查認為：\n1.請求項1之「適當」不明確。\n2.請求項2之「大約」不明確。\n3.請求項3不具進步性。"
    assert [(c, g) for c, _laws, g in _read(items)] == [([1, 2], ["clarity"]), ([3], ["inventive_step"])]


@pytest.mark.parametrize(
    "sentence",
    [
        "（一）本案「手持吹葉機」申請專利範圍共5項，其中第1項為獨立項，其餘為附屬項。",
        "（二）修正不得超出申請時說明書、申請專利範圍或圖式所揭露之範圍。",
        "（二）修正後請求項4未超出申請時說明書、申請專利範圍或圖式所揭露之範圍。",
        "（二）請求項2之傘骨，非所屬技術領域中具有通常知識者依引證1所能輕易完成。",
        "（一）引證1為2098年1月2日公開之專利案，可作為論究本案是否具有新穎性及進步性之先前技術。",
        "（二）本案如有修正、訂正，應依專利法第43條、第44條第3項、專利法施行細則第36條至第38條之規定辦理。",
        "（二）修正申請書如有不符規定者，將通知限期補正。",
        "（二）若修正內容違反專利法第43條第2項者，不予受理。",
        "（六）本案請求項7、10、11均未發現有不予專利之理由。",
        "（六）逾期未申復者，將續行審查；申復後仍不符規定者，依專利法第46條第1項規定核駁。",
        "（一）本局前於115年5月20日以(115)智專字第1號函通知請求項1至8不具新穎性，申請人於115年7月15日申復。",
    ],
)
def test_what_is_no_objection(sentence):
    assert _read(sentence) == []


def test_all_claims_are_the_ones_the_notice_counts():
    count = "（一）本案「手持吹葉機」申請專利範圍共4項，其中第1項為獨立項，其餘為附屬項。"
    every = "（二）依據引證1、2揭示內容，本案全部請求項不符專利法第22條第2項之規定。"
    assert notice_text.total_claims(_notice(count)) == 4
    assert _read(count, every) == [([1, 2, 3, 4], *INVENTIVE)]
    assert _read(every) == [([], *INVENTIVE)]


@pytest.mark.parametrize(
    "words",
    [
        "申請專利範圍（共12項，第1、10項為獨立項）",
        "計有 12 項請求項，其中請求項 1 為獨立項",
        "共12項，其中請求項1為獨立項",
        "共有12個請求項，請求項1（方法）和請求項12（裝置）是獨立項，其餘是附屬項",
        "有十二個請求項",
        "申請專利範圍計12個請求項",
    ],
)
def test_how_many_claims_there_are(words):
    assert notice_text.total_claims(f"一、本案{words}。") == 12


@pytest.mark.parametrize(
    "words",
    ["以上共有3個請求項不具新穎性", "其餘4個請求項亦不具進步性", "請求項1、2、5共3項請求項不具進步性", "以上共2項請求項均不明確", "本案有3個請求項不具進步性"],
)
def test_how_many_are_objected_to_is_not_how_many_there_are(words):
    """Taken for the number of all claims it would silence the only alarm for what was not read."""
    assert notice_text.total_claims(f"（一）{words}。") is None


def test_the_subject_line_only_announces_the_objections():
    subject = "主旨：第115999042號發明專利申請案，經審查尚有不符專利要件之處，請於文到次日起2個月內申復。\n"
    objection = "（一）本案請求項1不具進步性。"
    assert [sorted(o.claims) for o in notice_text.objections_in(subject + objection)] == [[1]]
    # Where nothing else was read it is all there is to show.
    assert len(notice_text.objections_in(subject)) == 1


def test_a_summary_adds_no_objection():
    first = "（二）本案請求項1至3不符專利法第22條第2項之規定。"
    second = "（三）本案請求項2不符專利法第26條第2項之規定。"
    assert len(_read(first, second, "（四）綜上所述，本案請求項1至3不符專利法第22條第2項及第26條第2項之規定。")) == 2
    # Nor does the article, where the paragraphs before it only said it in words.
    assert len(_read("（二）本案請求項1不具進步性。", "（四）綜上所述，本案請求項1違反專利法第22條第2項規定。")) == 1
    # Unless it says something the paragraphs before it did not.
    assert len(_read(first, second, "（四）綜上所述，本案請求項1至4不符專利法第22條第2項之規定。")) == 3


# --------------------------------------------------------------------------- #
# The claims the notice has nothing against
# --------------------------------------------------------------------------- #

COUNT = "（一）本案「手持吹葉機」申請專利範圍共5項，其中第1項為獨立項，其餘為附屬項。"
OBJECTED = "（二）本案請求項1、2不符專利法第22條第2項之規定。"


@pytest.mark.parametrize(
    ("sentence", "cleared"),
    [
        ("（三）本案請求項3至5，於現在時點並未發現不予專利理由。", [3, 4, 5]),
        ("（三）請求項4、5均未發現有不予專利之理由。", [4, 5]),
        ("（三）請求項3暫無不准專利事由。", [3]),
        ("（三）本案其餘請求項於現在時點並未發現不予專\n利理由。", [3, 4, 5]),
        ("（三）本案除上述指出請求項以外之請求項發明，雖於現在時點並未發現不予專利理由，惟如有發現新的不予專利理由時，將再行通知。",
         [3, 4, 5]),
        # What stands after 除 is not fine, also where the rules did not see why.
        ("（三）除請求項1至3以外，其餘請求項未發現不予專利理由。", [4, 5]),
        # Never a claim that is objected to elsewhere.
        ("（三）請求項2至5未發現不予專利理由。", [3, 4, 5]),
        ("（三）請求項3如有修正，將另行審查。", []),
    ],
)  # fmt: skip
def test_cleared_claims(sentence, cleared):
    text = _notice(COUNT, OBJECTED, sentence)
    assert notice_text.cleared_claims(text, notice_text.objections_in(text)) == cleared


def test_nothing_is_cleared_when_an_objection_names_no_claim():
    text = _notice(COUNT, OBJECTED, "（三）本案說明書不符專利法第26條第1項之規定。", "（四）其餘請求項未發現不予專利理由。")
    assert notice_text.cleared_claims(text, notice_text.objections_in(text)) == []


# --------------------------------------------------------------------------- #
# An objection that takes the claims one by one
# --------------------------------------------------------------------------- #

HEAD = "（三）依據引證1及引證2揭示內容，本案請求項1至5不符專利法第22條第2項之規定："
POINTS = [
    "1.請求項1：引證1第3圖已揭示風管及葉輪；差異在於引證1未揭示消音棉。",
    "2.惟引證2第[0021]段已揭示消音棉，所屬技術領域中具有通常知識者有動機結合。",
    "3.請求項2、3依附於請求項1，其附加技術特徵已見於引證1第5圖。",
    "4.附屬項4、5：背帶為通常知識之簡單變更。",
    "5.綜上，請求項1至5不具進步性。",
]


def _parts(*paragraphs):
    (objection,) = notice_text.objections_in(_notice(*paragraphs))
    return objection.parts


def test_the_points_of_an_objection_are_asked_about_one_by_one():
    parts = _parts("\n".join([HEAD, *POINTS]))
    assert [sorted(p.claims) for p in parts] == [[1], [2, 3], [4, 5]]
    # The sentence that heads the objection says which article and documents it is about.
    assert all(p.text.startswith(HEAD) for p in parts)
    # A point without claims of its own goes on with the one before it.
    assert "惟引證2" in parts[0].text and "附加技術特徵" not in parts[0].text
    assert "背帶" in parts[2].text and "消音棉" not in parts[2].text


@pytest.mark.parametrize("mark", ["{}.", "{}、", "({})", "（{}）"])
def test_points_however_they_are_numbered(mark):
    points = [f"{mark.format(n)}請求項{n}：引證1已揭示其特徵。" for n in (1, 2, 3)]
    head = HEAD.replace("1至5", "1至3")
    assert [sorted(p.claims) for p in _parts("\n    ".join([head, *points]))] == [[1], [2], [3]]
    # Run together on one line, as text copied from a page can be.
    assert [sorted(p.claims) for p in _parts(head + "".join(points))] == [[1], [2], [3]]


def test_claims_no_point_speaks_about_are_asked_for_too():
    parts = _parts("\n".join([HEAD, POINTS[0], POINTS[2]]))
    assert [sorted(p.claims) for p in parts] == [[1], [2, 3], [4, 5]]
    assert "消音棉" in parts[2].text and "附加技術特徵" in parts[2].text  # all of the objection


def test_a_point_that_clears_its_claims_is_not_asked_about():
    for number in ("4.", ""):
        clear = f"{number}請求項4、5未發現不予專利理由。"
        parts = _parts("\n".join([HEAD.replace("1至5", "1至3"), POINTS[0], POINTS[2], clear]))
        assert [sorted(p.claims) for p in parts] == [[1], [2, 3]]
        assert "未發現" not in parts[1].text


def test_all_claims_at_once_and_then_one_by_one():
    text = _notice(COUNT, "（二）所有請求項均不具進步性，違反專利法第22條第2項規定。請求項1見於引證1。請求項2至5為慣用手段。")
    (objection,) = notice_text.objections_in(text)
    assert [(sorted(p.claims), "所有請求項" in p.heading) for p in objection.parts] == [([1], True), ([2, 3, 4, 5], True)]


def test_one_point_or_one_claim_is_not_cut_up():
    assert [sorted(p.claims) for p in _parts("\n".join([HEAD, *POINTS[:2]]))] == [[1, 2, 3, 4, 5]]
    steps = ["1.請求項1：引證1已揭示風管。", "2.請求項1與引證1之差異在於消音棉。"]
    assert len(_parts("\n".join([HEAD.replace("1至5", "1"), *steps]))) == 1


def _one(*lines):
    return [(sorted(p.claims), notice_text.flat(p.body)) for p in _parts("\n".join(lines))]


ALL_FIVE = "（三）請求項1至5依引證1及引證2之組合不具進步性，違反專利法第22條第2項規定。"


def test_claims_taken_up_one_after_another_without_numbers():
    """Lines that open with a claim, and sentences of one paragraph that do. Given nine claims
    at once the model explained claim 11, a hook, with the reason of claim 10, a film."""
    lines = [
        "請求項1之罩體已見於引證1第3圖。",
        "請求項2、3：請求項2增設握把，請求項3增設背帶，均為引證1所無。引證2第[0012]段揭露握把20及背帶21。",
        "請求項4：引證1並無掛鉤；引證2圖2之吊環27即為該掛鉤。",
        "至於請求項5之全像膜，為市售材料之簡單選用。",
    ]
    apart = _one(ALL_FIVE, *lines)
    assert [claims for claims, _body in apart] == [[1], [2, 3], [4], [5]]
    assert [body for _claims, body in apart] == list(map(notice_text.flat, lines))
    assert _one(ALL_FIVE + "".join(lines)) == apart


@pytest.mark.parametrize("mark", ["", "1.", "(1)", "3.1 ", "A. ", "●", "【", "又，", "其中，", "再按", "同理，", "關於附屬"])
def test_a_claim_is_taken_up_whatever_stands_before_it(mark):
    lines = [f"{mark}請求項{n}：已見於引證1。" for n in (1, 2, 3)]
    head = "（三）請求項1至3不具進步性，違反專利法第22條第2項規定："
    assert [claims for claims, _body in _one(head, *lines)] == [[1], [2], [3]]


def test_what_opens_no_point():
    said = _one(
        ALL_FIVE,
        "請求項1至5均為裝置請求項，其中請求項2至5依附於請求項1，已如前（二）所述。",  # gives no reason
        "請求項1之罩體已見於引證1，請求項2之握把亦見於引證1第3圖。",
        "請求項3依附於請求項2，其背帶為慣用之配備。",  # claim 2 is what it builds on
        "請求項4、5之掛鉤見於引證2。請求項4、5不具進步性。",  # the conclusion stays with its reason
        "綜上，請求項1至5不具進步性。",
    )
    assert [claims for claims, _body in said] == [[1, 2], [3], [4, 5]]
    assert said[2][1] == "請求項4、5之掛鉤見於引證2。請求項4、5不具進步性。"  # what sums up belongs to nobody


def test_what_stands_before_the_first_claim_taken_up():
    # About the claims that nobody takes up …
    said = _one(ALL_FIVE, "引證1第2圖揭露罩體及馬達。", "請求項2至5之握把為慣用手段。")
    assert said == [([1], "引證1第2圖揭露罩體及馬達。"), ([2, 3, 4, 5], "請求項2至5之握把為慣用手段。")]
    # … or, where every claim is, the way to the first.
    said = _one(ALL_FIVE, "引證1第2圖揭露罩體及馬達。", "請求項1與之並無不同。", "請求項2至5之握把為慣用手段。")
    assert said[0] == ([1], "引證1第2圖揭露罩體及馬達。請求項1與之並無不同。")


def test_a_part_that_is_all_of_the_objection_says_which_claims_it_is_not_about():
    parts = _parts("\n".join([ALL_FIVE, "請求項1之罩體見於引證1。", "請求項2之握把見於引證1。"]))
    assert [(sorted(p.claims), sorted(p.others)) for p in parts] == [([1], []), ([2], []), ([3, 4, 5], [1, 2])]


def test_a_claim_named_in_the_middle_of_a_sentence_is_taken_up_there():
    said = _one(
        "（三）請求項1至4相較於引證1及引證2之組合不具進步性，違反專利法第22條第2項規定。請求項1之罩體已見於引證1。",
        "引證2第3頁所載之吊環，即相當於請求項2之掛鉤。",
        "又以半透明材料製作該罩體（請求項3），於一般家電極為普遍。",
        "此種材料亦見於請求項4所引用之市售產品。請求項4之背帶為慣用手段。",  # claim 4 has a sentence of its own
    )
    assert [(claims, body[:6]) for claims, body in said] == [
        ([1], "請求項1之罩"), ([2], "引證2第3頁"), ([3], "又以半透明材"), ([4], "請求項4之背")
    ]


def test_what_is_said_of_all_claims_belongs_to_none():
    """The reason for combining two documents went with the claim that happened to come last."""
    said = _one(
        ALL_FIVE,
        "請求項1之罩體見於引證1。",
        "請求項2至5之握把見於引證2。",
        "引證1及引證2均屬手持家電，有動機結合二者而完成請求項1至5之發明。",
    )
    assert [body for _claims, body in said] == ["請求項1之罩體見於引證1。", "請求項2至5之握把見於引證2。"]


def test_a_reason_in_words_no_list_has():
    said = _one(
        ALL_FIVE,
        "請求項1之罩體見於引證1。",
        "請求項2增設夜燈。加裝夜燈於同類產品行之有年。",
        "請求項3之出風口呈橢圓形，引證1之出風口則為圓形，擇一而用即可。",  # in one sentence with the document
        "請求項4增設濾網。理由同請求項2。",
        "請求項5增設計時器。",  # says what the claim adds, and no more
    )
    assert [claims for claims, _body in said] == [[1], [2], [3], [4], [5]]
    assert "請求項1之罩體" in said[-1][1]  # whoever has no reason of its own is asked about with all of them


# --------------------------------------------------------------------------- #
# Every examiner arranges a notice in another way
# --------------------------------------------------------------------------- #

NOVEL = (["專利法第22條第1項"], ["novelty"])
POINT_1 = "請求項1之罩體、風管及葉輪，均為引證1第3圖所揭露。"
POINT_2 = "請求項2之握把見於引證2第[0012]段。"
POINT_3 = "請求項3之背帶為慣用手段。"


@pytest.mark.parametrize(
    "paragraphs",
    [
        # One paragraph for each reason, its claims taken up in the text …
        [
            f"二、請求項1不具新穎性，不符專利法第22條第1項第1款規定。{POINT_1}",
            f"三、請求項2、3不具進步性，不符專利法第22條第2項規定。{POINT_2}{POINT_3}",
        ],
        # … or in numbered paragraphs below the one that says what is wrong …
        [
            f"二、請求項1不具新穎性，不符專利法第22條第1項第1款規定：\n（一）{POINT_1}",
            f"三、請求項2、3不具進步性，不符專利法第22條第2項規定：\n（一）{POINT_2}\n（二）{POINT_3}",
        ],
        # … under a title that names the article, whose sentences do not say 「不具進步性」 …
        [f"貳、新穎性（專利法第22條第1項第1款）\n{POINT_1}", f"參、進步性（專利法第22條第2項）\n{POINT_2}\n{POINT_3}"],
        # … under one in brackets, inside one numbered paragraph …
        [
            "二、本案有下列不予專利之理由：\n"
            f"【不具新穎性】請求項1不符專利法第22條第1項第1款規定。{POINT_1}\n"
            f"【不具進步性】請求項2、3不符專利法第22條第2項規定。{POINT_2}{POINT_3}",
        ],
        # … or the Act first and the claims after it.
        [
            f"二、發明於申請前已見於刊物者，依專利法第22條第1項第1款規定，不得取得發明專利。本案請求項1即有此情形。{POINT_1}",
            "三、發明為所屬技術領域中具有通常知識者所能輕易完成時，依專利法第22條第2項規定，不得取得發明專利。"
            f"本案請求項2、3有上述情事，說明如下。{POINT_2}{POINT_3}",
        ],
    ],
    ids=["text", "below", "title", "brackets", "act"],
)
def test_the_same_objections_however_they_are_arranged(paragraphs):
    text = _notice("一、本案請求項共3項。", *paragraphs, "四、請於文到三個月內申復。")
    found = notice_text.objections_in(text)
    assert [(sorted(o.claims), list(o.laws), list(o.grounds)) for o in found] == [([1], *NOVEL), ([2, 3], *INVENTIVE)]
    by_claim = {tuple(sorted(p.claims)): p.body for o in found for p in o.parts}
    assert set(by_claim) == {(1,), (2,), (3,)}
    for claims, point in (((1,), POINT_1), ((2,), POINT_2), ((3,), POINT_3)):
        assert point in by_claim[claims]
    assert POINT_3 not in by_claim[(2,)] and POINT_2 not in by_claim[(3,)]


def test_a_paragraph_that_names_a_reason_of_its_own_is_another_objection():
    text = _notice(
        "二、請求項1至3不具進步性，不符專利法第22條第2項規定：",
        f"（一）{POINT_1}",
        "（二）請求項2記載「適當之握把」，「適當」並無標準，並不清楚，不符專利法第26條第2項規定。",
        f"（三）{POINT_3}",
    )
    found = [(sorted(o.claims), o.grounds) for o in notice_text.objections_in(text)]
    # What follows it goes on with the first reason, and is not given the second.
    assert found == [([1, 2, 3], ("inventive_step",)), ([2], ("clarity",)), ([3], ("inventive_step",))]


@pytest.mark.parametrize(
    ("sentence", "claims"),
    [
        ("二、請求項4至請求項7及請求項9不具進步性。", [4, 5, 6, 7, 9]),
        # What stands after a heading may well name others.
        ("二、請求項1、3不明確：請求項2既未記載該按鍵，請求項1、3之「該按鍵」即無所指。", [1, 3]),
        # The claim that is the cause, the one it builds on, the one it is compared with …
        ("二、因請求項2不明確，致使請求項5、6亦不明確。", [5, 6]),
        ("二、請求項5依附於請求項2，並不清楚。", [5]),
        ("二、請求項1、2記載加熱溫度，說明書則為冷卻溫度，故請求項6之「該溫度」所指為何並不明確。", [6]),
        ("二、請求項1、3為引證1第3圖所揭露，請求項5亦不具新穎性。", [1, 3, 5]),
        ("二、請求項4記載「該定位銷」，惟於請求項1中並未見有「定位銷」之先行詞，致使申請專利範圍不明確。", [4]),
        ("二、請求項5之名稱與請求項4之「鑽孔組」不一致，並不清楚。", [5]),
        # … a claim of a cited document, one before the amendment, one already dealt with.
        ("二、引證1於其請求項1、2記載該罩體，故請求項8不具進步性。", [8]),
        ("二、請求項3（原請求項4）不具進步性。", [3]),
        ("二、請求項8不具進步性。請求項1不具進步性，已如前述。", [8]),
        ("二、請求項1既已為引證1所揭露，其附屬項請求項2亦不具新穎性。", [2]),
        ("二、申請人雖稱請求項4具進步性云云，惟請求項6仍不具進步性。", [6]),
    ],
)
def test_which_claims_a_sentence_objects_to(sentence, claims):
    (objection,) = notice_text.objections_in(_notice(sentence))
    assert sorted(objection.claims) == claims


@pytest.mark.parametrize(
    ("words", "ground"),
    [
        ("難謂具有進步性", "inventive_step"),
        ("自不具備進步性", "inventive_step"),
        ("為該領域具有通常知識者可輕易思及", "inventive_step"),
        ("欠缺新穎性", "novelty"),
        ("所指為何並不清楚", "clarity"),
        ("尚非明確", "clarity"),
        ("難認已臻明確", "clarity"),
        ("無法獲得說明書之支持", "support"),
        ("不能為說明書所支持", "support"),
        ("致無法據以實施", "support"),
    ],
)
def test_a_negation_and_what_the_claim_has_to_be(words, ground):
    (objection,) = notice_text.objections_in(_notice(f"二、請求項1之內容{words}。"))
    assert (sorted(objection.claims), objection.grounds) == ([1], (ground,))


@pytest.mark.parametrize(
    "sentence",
    [
        "二、請求項1具進步性，非所屬技術領域中具有通常知識者所能輕易完成。",
        "二、引證1雖未明確指出請求項1之罩體，其圖式仍可參考。",
        "二、請求項1之記載明確，並為說明書所支持。",
        "二、申請人之實驗數據不足以支持其所稱之功效。",
        "二、請求項1至3尚無不具進步性之情形。",
    ],
)
def test_the_same_words_that_object_to_nothing(sentence):
    assert notice_text.objections_in(_notice(sentence)) == []


OPENING = "三、按發明為所屬技術領域中具有通常知識者所能輕易完成時，不得取得發明專利，專利法第22條第2項定有明文。經查："


def test_an_article_named_once_over_all_the_objections():
    points = ["(二)請求項2、3不具進步性。", "1.請求項2之握把為慣用手段。", "2.請求項3之背帶見於引證2。"]
    text = _notice(OPENING, "(一)請求項1相較於引證1不具進步性。罩體10已見於引證1。", "\n".join(points))
    found = notice_text.objections_in(text)
    assert [(sorted(o.claims), o.laws, o.grounds) for o in found] == [
        ([1], ("專利法第22條第2項",), ("inventive_step",)),
        ([2, 3], ("專利法第22條第2項",), ("inventive_step",)),
    ]
    # The model and the check are told it with every part: all ten sentences on such a notice
    # had been refused for an article the paragraph did not print.
    assert all("專利法第22條第2項" in p.text for o in found for p in o.parts)
    # An objection of another kind does not get this article.
    (o,) = notice_text.objections_in(_notice(OPENING, "(一)請求項1記載之「該卡榫」不明確。"))
    assert (o.laws, o.grounds) == ((), ("clarity",))


@pytest.mark.parametrize(
    ("sentence", "why"),
    [
        ("引證1之套筒10內壁凸設有擋環13，已揭示該附屬技術特徵。", True),
        ("引證3設有感測器46（第[0031]段、圖5），但欠缺警示燈。", True),
        ("在引證3為可沿滑槽上下調整之腳踏55（第[0038]段、圖7），二者並無不同。", True),
        ("雖未見於引證1，惟引證2第5頁之坡度計47已揭露該感測器。", True),
        ("以警示燈取代蜂鳴器，屬習知手段間之簡單置換。", True),
        ("請求項1與引證1並無差別，不具新穎性。", True),
        ("依引證1及引證2之組合即可輕易完成請求項1之發明，不具進步性。", True),
        ("引證1之套筒12硬度為HRC60，並未超出該範圍。", True),
        ("引證1於第一次熱壓時即行壓出，說明書未記載延後壓出有何優點，僅為步驟先後之調整。", True),
        ("惟其第[0004]段已自承瓶底不易清潔，正可採用引證3之構造加以解決。", True),
        # What the claim adds, what a document lacks, the conclusion, the applicant's words.
        ("2.請求項2之附屬技術特徵為「該罩體設有複數環形肋，見於引證1」。", False),
        ("請求項7附加安全罩及卡榫。", False),
        ("引證2第[0030]段之喇叭42僅重複播放同一段鷹鳴，並無隨機播放。", False),
        ("此一數值範圍未見於引證2。", False),
        ("引證1之套筒10周壁封閉，未揭示進氣孔。", False),
        ("引證1僅將數值顯示於面板，未揭露無線模組。", False),
        ("引證1及引證2之組合足以證明系爭案請求項2、3不具進步性。", False),
        ("請求項5之防濺罩則為引證1及引證2所無；", False),
        ("請求項7與引證1之差異在於配重塊，該文獻就此並無說明。", False),
        ("(二)請求項2至6為所屬技術領域中具有通常知識者依引證1、2所能輕易完成，違反專利法第22條第2項規定。", False),
        ("該部分已如前(一)所述。", False),
        ("申請人主張引證1並未揭露請求項3之技術特徵，且引證2亦僅有單一功率云云。", False),
    ],
)
def test_what_counts_as_the_examiners_reason(sentence, why):
    assert notice_text.says_why(sentence) is why


def test_a_reason_without_older_documents():
    assert notice_text.says_why("請求項4記載「該定位銷」，惟請求項1中並未見有「定位銷」。", compared=False)
    assert not notice_text.says_why("(三)請求項13、14不明確，違反專利法第26條第2項規定。", compared=False)
    assert not notice_text.says_why("請求項4記載「該定位銷」。", compared=False)


def test_a_date_is_read_as_one():
    assert notice_text.dates_in("於109 年3 月\n6 日指明，108年1月16日所提") == {(109, 3, 6), (108, 1, 16)}
    assert notice_text.dates_in("民國一百零八年一月十六日") == {(108, 1, 16)}
    assert notice_text.dates_in("12 月 7 日送達，107年12月起") == {(0, 12, 7), (107, 12, 0)}
    assert notice_text.dates_in("3 月、2 個月、每月 3 日、15 日內、第 7 月台") == set()


@pytest.mark.parametrize(
    "printed",
    ["5至12公分", "5cm ~ 12cm", "5 公分以上，12 公分以下", "5 公分與 12 公分之間", "大於5公分且小於12公分", "不小於 5 公分、不超過 12 公分"],
)
def test_a_range_is_read_as_one(printed):
    assert notice_text.ranges_in(f"請求項 3 之厚度為{printed}者，寬度為 3 公分。") == {(5, 12, "公分")}


def test_a_week_is_seven_days_and_the_seventh_is_not():
    assert notice_text.figures_in("一週有7天") <= notice_text.figures_in("對應一週7日")
    assert notice_text.figures_in("七日") == {(7.0, "天")}
    assert (7.0, "天") not in notice_text.figures_in("115年12月7日") | notice_text.figures_in("十二月 七日")


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("厚度為6至12 mm", "6 到 12 公釐"),
        ("0.5 至 2 秒", "0.5～2 秒"),
        ("待溫度達80°C後", "80 度"),
        ("由800W改以400W續煮", "從 800 瓦改成 400 瓦"),
        ("重量小於 100 克", "100 公克"),
        ("提醒達3次", "三次"),
        ("長度 1,200 毫米", "1200 公釐"),
        ("容量限定為二百至二百五十毫升", "200 到 250 毫升"),
        ("斜桿係以六十度撐開", "60 度"),
        ("每100重量份水泥加入15至30重量份", "15 到 30 質量份"),
        ("出口壓力為 1.0 巴", "1 巴"),
    ],
)
def test_a_measure_is_the_same_however_it_is_written(printed, said):
    assert notice_text.figures_in(said) and notice_text.figures_in(said) <= notice_text.figures_in(printed)


def test_what_is_no_measure():
    assert notice_text.figures_in("第 3 度空間量測、程度 5、克服 2 種困難、次序 1") == {(3.0, "度")}
    assert notice_text.figures_in("搭 2 巴士、比 3 巴掌大、第 2 份文件") == set()


def test_a_share_by_weight_is_a_share():
    printed = notice_text.figures_in("含 30 至 50 重量%之竹漿")
    assert notice_text.figures_in("30%") | notice_text.figures_in("五成") <= printed
    assert notice_text.figures_in("50 wt%") | notice_text.figures_in("百分之五十") <= printed
    # By volume is another thing, and a bare share does not say by what.
    assert not notice_text.figures_in("50 體積%") <= printed
    assert not notice_text.figures_in("50 重量%") <= notice_text.figures_in("50%")
    assert notice_text.bare_numbers_said("請求項 1、2 和引證 3，圖 4 的 2 種做法，第 5 項，15 分鐘，專利法第 22 條") == set()


@pytest.mark.parametrize("said", ["長度約在 1/2 位置", "二分之一的長度", "長度的 2/4"])
def test_a_fraction_is_one_figure(said):
    assert notice_text.figures_in(said) == notice_text.figures_in("約為1/2之位置") == {(0.5, "分之")}
    assert notice_text.bare_numbers_said(said) == set()
    assert not notice_text.figures_in("約在 3/2 位置") <= notice_text.figures_in("約為1/2之位置")


def test_a_drawing_has_a_number_and_counts_nothing():
    drawings = notice_text.figures_in("如圖1及圖2、第 2C 圖與第4至5圖所示")
    assert drawings == {(float(n), "圖") for n in (1, 2, 4, 5)}
    assert notice_text.figures_in("圖 5A 只是一張照片") <= drawings
    assert not notice_text.figures_in("看圖 6 就知道") <= drawings
    assert notice_text.figures_in("企圖 3 次") == {(3.0, "次")}


def test_a_number_that_only_names_something_counts_nothing():
    """「請求項9」, 「第22條」, 「引證2」, 「圖5」 and the 「⑸」 before a point are not nine, two or five of anything."""
    printed = """專利法第22條第2項
⑸請求項7界定之「4個步驟」所指為何不明；⑹請求項1至10與引證2圖5之左右二關節，第三項亦同。"""
    assert notice_text.numbers_in(printed) == {4.0, 2.0}


def test_a_count_in_words_is_a_count_from_four_on():
    assert notice_text.bare_numbers_said("四個步驟、六片葉片，不是兩種做法，也不是五個月或第七層") == {4.0, 6.0}
    assert notice_text.bare_numbers_said("把四份舊文件合起來") == set()  # counted where the documents are


def test_a_list_of_claims_can_go_on_with_以及():
    assert notice_text.claims_in("請求項 1、9 以及 14 到 16 的內容") == {1, 9, 14, 15, 16}


def test_points_with_articles_of_their_own_are_objections_of_their_own():
    text = "說明：\n一、本案經審查認為：\n1.請求項1至3不符專利法第22條第2項之規定。\n2.請求項4不符專利法第26條第2項之規定。\n二、檢送檢索報告1份。"
    found = notice_text.objections_in(text)
    assert [(sorted(o.claims), list(o.laws)) for o in found] == [
        ([1, 2, 3], ["專利法第22條第2項"]),
        ([4], ["專利法第26條第2項"]),
    ]


# --------------------------------------------------------------------------- #
# Documents
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("text", "documents"),
    [
        ("引證1第[0001]、[0016]段已揭示", {1}),
        ("引證2、4所揭示內容", {2, 4}),
        ("引證一至引證四之組合", {1, 2, 3, 4}),
        ("引證案1及引證案3", {1, 3}),
        ("引證文件1已揭露，主要引證為引證一", {1}),
        ("引證一已揭示；引證二揭示", {1, 2}),
        ("引證 l 及引證 I 已揭示", {1}),  # a letter where the notice means the figure
        # No labels: the reader counts them.
        ("引證資料：US99500014、JP2099500001。", {1, 2}),
        ("依上述引證之組合", set()),
    ],
)
def test_documents_in(text, documents):
    assert notice_text.documents_in(text) == documents


@pytest.mark.parametrize(
    ("plain", "which", "how_many"),
    [
        ("把第一份舊文件和第二份舊文件合起來", {1, 2}, 0),
        ("看過第一、二份舊文件", {1, 2}, 0),
        ("第三、四份文件", {3, 4}, 0),
        ("第 2 份文件已經寫過", {2}, 0),
        ("引證三已經寫過", {3}, 0),
        ("把兩份舊文件合起來", set(), 2),
        ("第一個感測器和第二個開關", set(), 0),
        ("你同一天申請了兩件專利", set(), 0),
        ("跟一份舊文件一樣", set(), 1),
    ],
)
def test_documents_said(plain, which, how_many):
    assert notice_text.documents_said(plain) == (which, how_many)


# --------------------------------------------------------------------------- #
# The letter
# --------------------------------------------------------------------------- #


def test_the_second_kind_of_notice_and_a_look_alike_character():
    head = "經濟部智慧財產局\n審查意見最後通知函\n主旨：第115999042號專利申請案經審查認有如說明一所述情事，"
    text = head + "請於文到次日起2個月内提出修正、申復說明等，逾期未提出，將依現有資料續行審查。"
    assert tw_notice.notice_type(text) == "office_action"
    assert tw_notice.printed_period(text) == tw_notice.Period(months=2)
    assert "2個月内" in notice_text.period_quote(text)  # shown as it is printed


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("請求項 " + "1" * 50_000, id="one long number"),
        pytest.param("(一) 請求項 " + "1、" * 50_000 + "不", id="a list of claims"),
        pytest.param("(一) 請求項1不符專利法" + "第1條、" * 20_000, id="articles"),
        pytest.param("(一) 不符專利法第26條第1" + "項及第1" * 20_000, id="paragraphs of an article"),
        pytest.param("(一) 引證一" + "、引證一" * 20_000 + "不具", id="documents"),
        pytest.param("(一) 不具" + " " * 100_000 + "\n" * 1_000, id="spaces"),
        pytest.param("(一) 不具進步性：" + "1.請求項1：" * 5_000, id="points"),
        pytest.param("如" * 50_000 + "不符", id="if"),
        # Took a minute once: every objection read the whole notice again.
        pytest.param("(一) " + "1.請求項1不具進步性。2.請求項2不明確。" * 1_500, id="three thousand objections"),
        pytest.param("(一) " + "第1項、" * 20_000 + "不具進步性。", id="claims without the word"),
        pytest.param("大於5公分以上" * 15_000 + "不超過", id="ranges without an end"),
        pytest.param("".join(f"1.{n} 段\n" for n in range(1, 60)) * 200, id="decimal numbers"),
        pytest.param("請求項 結果\n" + "1、2 不具進步性\n" * 5_000, id="a table of results"),
        pytest.param("請求項 結果 " * 15_000 + "\n1、2 不具進步性", id="a table without rows"),
        pytest.param("請求項1為獨立項，" * 10_000 + "不符專利法第22條第2項", id="independent claims"),
        pytest.param("請求項1之技術特徵與引證一所揭露者並無不同是以不具進步性而難認\n" * 3_000, id="lines of one width"),
        pytest.param("一、請求項" * 20_000 + "\n請求項1\n" * 2_000, id="one wide line and many short ones"),
    ],
)
def test_a_hostile_text_does_not_hang_the_rules(text):
    started = time.monotonic()
    notice_text.objections_in(text)
    notice_text.documents_said(text)
    notice_text.claims_said(text)
    notice_text.figures_in(text)
    notice_text.dates_in(text)
    notice_text.ranges_in(text)
    assert time.monotonic() - started < 6  # one or two here


def test_a_line_that_only_lists_articles_is_asked_about_article_by_article():
    """Given the whole line, a model answered for all three articles at each question, and every
    sentence about another one was refused."""
    line = "本案有不符專利法第26條第2項（請求項1、6）、第22條第1項第1款（請求項1、5）及同條第2項（請求項2、3）之情事"
    found = notice_text.objections_in(f"主旨：…\n說明：\n一、{line}。\n二、請於文到3個月內申復。")
    parts = [p for o in found for p in o.parts]
    assert [sorted(p.claims) for p in parts] == [[1, 6], [1, 5], [2, 3]]
    assert [p.body for p in parts] == ["第26條第2項（請求項1、6）", "第22條第1項第1款（請求項1、5）", "同條第2項（請求項2、3）"]
    assert parts[2].heading == "專利法第22條第2項"  # 「同條」 does not say which


@pytest.mark.parametrize(
    ("sentence", "why"),
    [
        # What is not defined is the reason, and so is 「因…，致…」; the bare conclusion is not.
        ("請求項2雖增加對老麵糰之敘述，然仍未明確界定麵粉種類。", True),
        ("請求項3係依附於請求項1，因請求項1不明確，致使請求項3亦不明確。", True),
        ("請求項3之範圍不明確。", False),
    ],
)
def test_what_says_why_something_is_unclear(sentence, why):
    assert notice_text.says_why(sentence, compared=False) is why


def test_a_document_that_only_lacks_it_is_no_reason():
    assert not notice_text.says_why("引證2圖6之各諧振室大小一致，未揭示該附屬技術特徵。")
    assert notice_text.says_why("引證2圖6之各諧振室大小不一，已揭示該附屬技術特徵。")


# --------------------------------------------------------------------------- #
# Overviews: which article stands against which claims, and the reasons elsewhere
# --------------------------------------------------------------------------- #

_REASONS = (
    "請求項1：引證1第3圖已揭示全部構件。\n請求項2：引證2揭示彈簧，將其用於引證1並無困難。\n"
    "請求項3：引證1已載明該材質。\n請求項4：「約」字之範圍無從判斷。\n"
)


@pytest.mark.parametrize(
    "overview",
    [
        "一、依引證1所揭示之內容，請求項1、3不符專利法第22條第1項第1款之規定；依引證1、2之組合，請求項2不符"
        "專利法第22條第2項之規定；又請求項4不符專利法第26條第2項之規定。\n",
        "■審查結果一覽\n請求項1、3　不具新穎性（專利法第22條第1項第1款）\n請求項2　不具進步性（專利法第22條第2項）\n"
        "請求項4　不明確（專利法第二十六條第二項）\n請求項5　無不予專利之理由\n",
        "一、審查結果\n專利法第22條第1項第1款：請求項1、3\n專利法第22條第2項：請求項2\n專利法第26條第2項：請求項4\n",
        "一、本案不符專利法第22條第1項第1款（請求項1、3）、同條第2項（請求項2）及第26條第2項（請求項4）之規定。\n",
    ],
)
def test_an_overview_gives_the_article_of_the_reasons_that_follow(overview):
    """Four notices written by others had the articles in one place and the reasons in another.
    Read paragraph by paragraph, the overview became an objection of its own, without a reason."""
    found = notice_text.objections_in(f"說明：\n{overview}二、理由\n{_REASONS}")
    assert [(sorted(o.claims), o.laws) for o in found] == [
        ([1], ("專利法第22條第1項",)),
        ([2], ("專利法第22條第2項",)),
        ([3], ("專利法第22條第1項",)),
        ([4], ("專利法第26條第2項",)),
    ]


def test_an_overview_may_come_last():
    """「…綜上所述，請求項 1 違反 A，請求項 2 違反 B，爰…審定如主文。」 at the end of the text."""
    end = "綜上所述，請求項1、3違反專利法第22條第1項第1款，請求項2違反同法第22條第2項，請求項4違反同法第26條第2項，"
    text = f"理由\n關於構造\n{_REASONS}\n{end}爰依同法第46條第1項規定，審定如主文。\n"
    found = notice_text.objections_in(text)
    assert [(sorted(o.claims), o.grounds[0]) for o in found] == [
        ([1], "novelty"), ([2], "inventive_step"), ([3], "novelty"), ([4], "clarity"),
    ]  # fmt: skip


def test_an_overview_without_reasons_is_still_shown():
    text = "說明：本案請求項1、3不符專利法第22條第1項第1款之規定；請求項2不符同法第22條第2項之規定。請於文到2個月內申復。"
    found = notice_text.objections_in(text)
    assert [(sorted(o.claims), o.laws) for o in found] == [
        ([1, 3], ("專利法第22條第1項",)),
        ([2], ("專利法第22條第2項",)),
    ]


def test_a_claim_that_is_only_described_has_no_reason_yet():
    """「請求項 1 為獨立項」 in the head of a letter whose overview objects to claim 1."""
    text = (
        "審查版本　申請專利範圍，計2項；請求項1為獨立項，其餘為附屬項\n\n■審查結果\n請求項1　不具新穎性\n請求項2　不明確\n\n"
        "■說明\n【請求項1】引證1第3圖已揭示全部構件。\n【請求項2】「約」字之範圍無從判斷。\n"
    )
    assert [(sorted(o.claims), o.text[:7]) for o in notice_text.objections_in(text)] == [([1], "【請求項1】引"), ([2], "【請求項2】「")]
    assert notice_text.total_claims(text) == 2


def test_two_things_wrong_with_one_claim_are_two_objections():
    text = (
        "【請求項7】有二項問題。其一，「高防水性布料」之「高」字並無比較之基準，範圍不明確。"
        "其二，引證2所用布料之耐水壓為15,000公釐，以之製作引證1之雨衣，亦屬輕易完成。\n"
    )
    assert [(sorted(o.claims), o.grounds) for o in notice_text.objections_in(text)] == [([7], ("clarity",)), ([7], ("inventive_step",))]


# --------------------------------------------------------------------------- #
# Headings
# --------------------------------------------------------------------------- #


def test_headings_numbered_with_stems_and_articles_in_chinese_numerals():
    text = (
        "修正本共有十二項請求項。\n\n甲、請求項5之修正超出申請時所揭露之範圍（專利法第四十三條第二項）\n申請時僅有螺絲，並無撥桿之記載。\n\n"
        "乙、請求項1至4不具進步性（專利法第二十二條第二項）\n引證一揭示彈簧，將其用於引證二並無困難。\n\n"
        "丙、請求項9不明確（專利法第二十六條第二項）\n「該油槽」於前文並無對應之記載。\n"
    )
    found = notice_text.objections_in(text)
    assert [(sorted(o.claims), o.laws) for o in found] == [
        ([5], ("專利法第43條第2項",)),
        ([1, 2, 3, 4], ("專利法第22條第2項",)),
        ([9], ("專利法第26條第2項",)),
    ]
    assert notice_text.total_claims(text) == 12


@pytest.mark.parametrize("line", ["請求項1、4　不具新穎性", "申請案號　209904419", "3. 請求項 2", "所能輕易完成者，"])
def test_what_is_no_title(line):
    text = f"前文。\n{line}\n後文。\n"
    assert not notice_text._PLAIN_TITLE_RE.search(text)


@pytest.mark.parametrize("line", ["關於充電", "關於請求項16、17", "■逐項說明", "進步性"])
def test_what_is_a_title(line):
    text = f"前文。\n{line}\n後文。\n"
    assert notice_text._PLAIN_TITLE_RE.search(text)[0].strip() == line


# --------------------------------------------------------------------------- #
# What belongs to which claim
# --------------------------------------------------------------------------- #


def test_a_point_that_clears_its_claims_ends_the_objection_before_it():
    text = (
        "三、\n8.請求項8：「略大於」究係大於多少，並無客觀之標準，本項記載不明確。\n"
        "9.請求項9：記載「該緩衝墊」，請求項1、7中均未見「緩衝墊」一詞，本項亦不明確。因請求項8、9之範圍無法確定，本次暫不與引證文件比對。\n"
        "10.請求項10、11：請求項10另界定馬達，請求項11依附於請求項10。引證1至3均未揭露，該二項目前尚無不予專利之事由。\n"
    )
    (found,) = notice_text.objections_in(text)
    assert sorted(found.claims) == [8, 9]
    assert "請求項10" not in found.text
    assert notice_text.cleared_claims(text, [found]) == [10, 11]
    assert not notice_text.says_why("因請求項8、9之範圍無法確定，本次暫不與引證文件比對。", compared=False)


def test_the_answer_to_an_argument_belongs_to_the_claim_it_names():
    text = (
        "四、引證1之成分均對應於請求項1之成分，其含量亦無一不在請求項1所界定之範圍內，故請求項1不具新穎性。"
        "引證1之氮化硼為片狀，符合請求項4之限定，請求項4亦同樣不具新穎性。"
        "申請人主張引證1係以塗佈方式使用，與本案製成墊片者有別云云；惟請求項1並未限定其使用方式，無從據以認定具有新穎性。"
    )
    (found,) = notice_text.objections_in(text)
    assert [(sorted(p.claims), p.body[:9]) for p in found.parts] == [([1], "四、引證1之成分均對應"[:9]), ([4], "引證1之氮化硼為片"), ([1], "申請人主張引證1係")]


@pytest.mark.parametrize(
    ("sentence", "compared", "why"),
    [
        ("請求項10為以該方法製得之餐具，其材料及結構與之並無區別。", True, True),
        ("其含量亦無一不在該範圍內。", True, True),  # two times "no": it is in the range
        ("請求項9、10之修正已超出申請時說明書、申請專利範圍或圖式所揭露之範圍，違反專利法第43條第2項之規定。", False, False),
        ("四、請求項9不符專利法第26條第2項之規定：\n請求項9記載「於適當時機停止」。", False, False),
        ("上列各項，均為所屬技術領域中具有通常知識者依引證一及引證二所能輕易完成。", True, False),
    ],
)
def test_a_conclusion_is_no_reason_and_a_comparison_is_one(sentence, compared, why):
    assert notice_text.says_why(sentence, compared) is why


def test_what_the_claim_says_runs_to_the_full_stop():
    text = "請求項1為一種製造方法，包含：步驟(a)將茶渣濕磨；步驟(b)將茶渣與紙漿混合；步驟(c)熱壓。引證1揭示步驟(c)；步驟(d)則無。"
    lines = notice_text.sentences(text, (0, len(text)))
    assert [notice_text.recited(text, (0, len(text)), at) for at in lines] == [True, True, True, False, False]


# --------------------------------------------------------------------------- #
# What looks like an objection and is none
# --------------------------------------------------------------------------- #


def _found(text: str) -> list[tuple[list[int], list[str], list[str]]]:
    return [(sorted(o.claims), list(o.laws), list(o.grounds)) for o in notice_text.objections_in(text)]


def test_a_conclusion_at_the_end_is_no_objection_and_gives_the_articles():
    """A refusal ends with all its reasons in one sentence. 「同條第2項」 is of the article before it."""
    text = (
        "三、引證1足以證明請求項1、4不具新穎性：\n"
        "㈠引證1之夾鉗具有彈簧及轉軸，與請求項1之構件逐一相符。\n"
        "㈡請求項4界定該轉軸為不鏽鋼，引證1第[0012]段亦採不鏽鋼。\n"
        "四、引證1、2之組合足以證明請求項2、3不具進步性：\n"
        "㈠請求項2界定握把包覆橡膠，引證2已揭示包覆橡膠之握把。\n"
        "㈡請求項3界定橡膠厚度，僅為簡單變更。\n"
        "五、請求項5未為引證1、2所揭露，尚未發現不予專利之事由。惟其餘請求項既有前述不予專利之情事，應就全案審定。\n"
        "據上論結，本案請求項1、4不符專利法第22條第1項第1款規定，請求項2、3不符同條第2項規定，爰依同法第46條第1項規定，審定如主文。\n"
        "申請人如不服本審定，得於審定書送達後2個月內，備具理由書申請再審查。\n"
    )
    assert _found(text) == [([1, 4], ["專利法第22條第1項"], ["novelty"]), ([2, 3], ["專利法第22條第2項"], ["inventive_step"])]
    assert notice_text.cleared_claims(text, notice_text.objections_in(text)) == [5]


_AFTER_IT = (
    "二、請求項1、2：引證1已揭示夾鉗，引證2揭示彈簧，將其結合並無困難，不具進步性，不符專利法第22條第2項規定。\n"
    "三、請求項3記載「該護套」，前文並無護套，不明確，不符專利法第26條第2項規定。\n"
)


@pytest.mark.parametrize(
    "claims",
    [
        "請求項共9項，請求項1（夾具）、請求項7（系統）及請求項9（方法）為獨立項，其餘為附屬項。",
        "請求項共9項，獨立項為請求項1（夾具）、請求項7（系統）及請求項9（方法）。",
        "請求項1、7、9為獨立項，請求項2至6依附於請求項1，請求項8為請求項7之附屬項。",
        "",
    ],
)
def test_an_announcement_is_no_objection_to_the_independent_claims(claims):
    """Claims 1, 7 and 9 were said to be unclear, because the sentence before the announcement lists them."""
    told = "本案分別有不符專利法第22條第2項及第26條第2項規定之情事，茲分述如後。"
    assert _found(f"說明：\n一、{claims}經審查，{told}\n{_AFTER_IT}") == [
        ([1, 2], ["專利法第22條第2項"], ["inventive_step"]),
        ([3], ["專利法第26條第2項"], ["clarity"]),
    ]


def test_an_objection_to_the_whole_application_is_no_announcement():
    text = f"說明：\n一、說明書未明確且充分揭露，無法據以實現，不符專利法第26條第1項規定。\n{_AFTER_IT}"
    assert [o[2] for o in _found(text)] == [["support"], ["inventive_step"], ["clarity"]]
    # Claim 1 is named as an independent one, and it is the one meant.
    alone = "一、請求項1為獨立項。引證1第3圖已揭示全部構件，是以該項不具新穎性，不符專利法第22條第1項第1款規定。"
    assert [o[0] for o in _found(f"說明：\n{alone}\n")] == [[1]]


def test_a_line_broken_by_the_edge_of_the_page_opens_nothing():
    """Text copied out of a PDF. What the examiner says of claim 14 went to claim 1, whose name began the next line."""
    text = (
        "二、引證一與本案之比較：\n"
        "(一)請求項1為一種多通道移液器之吸頭退除機構，包含握把本體、並排之複數吸\n"
        "頭接頭、退除板及經由連桿推動退除板之按鍵。引證一說明書第[0019]段揭露一種\n"
        "多連式移液器，其退除板24之底面形成有高低相差1.0 mm之二階，按下按鈕後，是\n"
        "請求項1之全部技術特徵已為引證一所揭露。\n"
        "(二)又請求項5界定設有使退除板復位之彈簧，相當於引證一之彈簧26；至於引證\n"
        "一、二之組合，容後述之。請求項14為具有前述退除機構之多通道移液器，亦即具有\n"
        "請求項1退除機構之多通道移液器，引證一所載者正是此種移液器。\n"
        "(三)是以，請求項1、5、14所請之內容於申請前已見於刊物，不具新穎性，不符專利\n"
        "法第22條第1項第1款之規定。\n"
    )
    about = {tuple(p.claims): notice_text.joined(p.body) for o in notice_text.objections_in(text) for p in o.parts}
    assert set(about) == {(1,), (5,), (14,)}
    assert "引證一所載者正是此種移液器" in about[14,] and "引證一所載者正是此種移液器" not in about[1,]
    assert "是請求項1之全部技術特徵已為引證一所揭露。" in about[1,]
    # where every paragraph has a line of its own, the same break is one of the notice
    apart = "一、請求項1至3不符專利法第22條第2項規定，不具進步性\n請求項1：引證1第2圖已有相同之夾臂，僅為簡單變更。\n請求項3：引證2第5段已有彈簧。"
    starts = [apart[a:b][:5] for a, b in notice_text.sentences(apart, (0, len(apart)))]
    assert starts[1:] == ["請求項1：", "請求項3："]


def test_a_claim_that_is_only_mentioned_is_not_objected_to():
    """The mistake found most often in notices the rules had not met: one claim too many under a reason."""
    builds_on = (
        "二、請求項2、13不具進步性，不符專利法第22條第2項規定\n"
        "（一）請求項2：本項限定調音塊為磁鐵。引證3已揭示以磁鐵改變音高，取代引證1之配重塊並無困難。\n"
        "（二）請求項13：本項將請求項12之調音塊限定為磁鐵，理由同請求項2。\n"
    )
    assert _found(builds_on) == [([2, 13], ["專利法第22條第2項"], ["inventive_step"])]
    looked_there = (
        "丁、申請專利範圍之記載\n"
        "第十一項：本項記載「該收納袋」，惟第一項及本項前段均未提及收納袋，無從得知，其範圍不明確，有違專利法第26條第2項之規定。\n"
    )
    assert _found(looked_there) == [([11], ["專利法第26條第2項"], ["clarity"])]
    next_point = (
        "（三）比對說明：\n"
        "7.請求項8、9：\n請求項8記載「一般煞車片」，並無公認之標準；請求項9記載「該耐磨環」，前文並未記載，故請求項8、9之記載均不明確。\n"
        "8.請求項12：\n請求項12為一種卡鉗，包含卡鉗本體及請求項1之來令片，將其裝入卡鉗已為引證1第1圖所揭示，故請求項12不具進步性。\n"
    )
    assert [(o[0], o[2]) for o in _found(next_point)] == [([8, 9], ["clarity"]), ([1, 12], ["inventive_step"])]


def test_the_conclusion_may_be_a_numbered_paragraph_of_its_own():
    text = (
        "三、經檢索，此一作法已見於引證一，說明如下：\n"
        "(一)請求項1為一種吸頭退除機構。引證一第6圖之退除板24底面形成有第一階及第二階，全部技術特徵已為引證一所揭露。\n"
        "(二)又請求項2界定階梯為二至四階，引證一之退除板24為二階，已在該範圍之內。\n"
        "(三)是以，請求項1、2所請之內容於申請前已見於刊物，不具新穎性，不符專利法第22條第1項第1款之規定。\n"
        "四、請求項3不具進步性：高低差之選定屬例行之調整，不符專利法第22條第2項之規定。\n"
    )
    found = notice_text.objections_in(text)
    assert [(sorted(o.claims), o.grounds) for o in found if o.grounds == ("novelty",)] == [([1], ("novelty",)), ([2], ("novelty",))]
    assert "第一階及第二階" in found[0].text and "二至四階" in found[1].text


def test_the_article_a_final_notice_is_sent_under_is_no_objection():
    text = (
        "一、前次通知所指請求項8用語不明確一節，已因修正而克服。惟修正後另有下述事由，爰依專利法第43條第4項規定，發給最後通知。\n"
        "二、請求項7之修正超出申請時說明書所揭露之範圍，違反專利法第43條第2項規定。\n"
    )
    assert _found(text) == [([7], ["專利法第43條第2項"], ["new_matter"])]
    other = "一、請求項7之修正非屬請求項之刪除，不符專利法第43條第4項規定。\n"
    assert _found(other) == [([7], ["專利法第43條第4項"], ["other"])]


def test_paragraphs_numbered_4_1():
    text = (
        "4　與引證文件之比較\n"
        "4.1　粒徑。請求項2限定粒徑為75至150微米，引證1為100至200微米，兩者重疊，不具進步性，違反專利法第22條第2項規定。\n"
        "4.2　用量。請求項4另含稻殼灰，其用量為\n4.5 重量%。引證3為\n4.3 重量%，差異僅屬例行試驗，不具進步性，違反專利法第22條第2項規定。\n"
        "5　說明書之支持\n5.1　溫度。請求項3未限定上限，無法為說明書所支持，違反專利法第26條第2項規定。\n"
    ).replace("4　與", "1　經過\n2　引證文件\n2.1　引證1：夾具。\n2.2　引證3：磚。\n3　修正\n4　與", 1)
    assert [(c, g) for c, _laws, g in _found(text)] == [([2], ["inventive_step"]), ([4], ["inventive_step"]), ([3], ["support"])]
    second = notice_text.objections_in(text)[1].text
    assert "4.5 重量%" in second and "4.3 重量%" in second  # measured, though at the start of a line
    # A list that counts 1, 2, 3 and no more is what it was.
    assert notice_text._decimals("1 夾具\n2 彈簧\n3 護套\n") == {}


def test_a_table_of_results_is_an_overview():
    text = (
        "■ 審查結果\n本案共有5個請求項，請求項1和請求項5是獨立項，其餘是附屬項。審查結果整理如下。\n"
        "請求項　　　審查結果　　　　　　　專利法條文　　　　　引證文件\n"
        "1、5　　　　不具新穎性　　　　　　第22條第1項第1款　　引證1\n"
        "2～3　　　　不具進步性　　　　　　第22條第2項　　　　引證1至3\n"
        "4　　　　　　未發現不予專利之理由　無　　　　　　　　　無\n\n"
        "■ 逐項說明\n【請求項1】\n引證1第6頁的製法也有混合、造粒和冷凍三個步驟，順序相同，兩者沒有差別。\n"
        "【請求項2】\n限定冷凍溫度。引證2的溫度落在這個範圍內，很自然會用在引證1。\n"
        "【請求項3】\n限定包裝袋。引證3圖3的袋子也有蒸氣孔，搬到引證1沒有困難。\n"
        "【請求項5】\n本項是用請求項1的方法做的粉圓。引證1第7頁的成品成分相同。\n"
    )
    found = notice_text.objections_in(text)
    assert [(sorted(o.claims), o.laws) for o in found] == [
        ([1], ("專利法第22條第1項",)),
        ([2], ("專利法第22條第2項",)),
        ([3], ("專利法第22條第2項",)),
        ([5], ("專利法第22條第1項",)),
    ]
    assert notice_text.cleared_claims(text, found) == [4]


def test_what_comes_after_the_last_reason_belongs_to_no_claim():
    text = (
        "說明：\n1.請求項共3項。\n"
        "2.請求項1、2：引證1已揭示夾鉗及彈簧，請求項1不具進步性。請求項2界定彈簧為螺旋彈簧，屬習用，請求項2不具進步性。\n"
        "3.請求項3：記載「該護套」，前文並無護套，所指為何無從得知，故其記載不明確。\n"
        "4.上開不具進步性及記載不明確之情事，分別不符專利法第22條第2項及第26條第2項之規定。\n"
        "5.貴公司如認前述理由有誤，請提出申復理由書。\n"
        "6.屆期未提出申復者，將依現有資料審定。\n"
    )
    assert _found(text) == [
        ([1, 2], ["專利法第22條第2項"], ["inventive_step"]),
        ([3], ["專利法第26條第2項"], ["clarity"]),
    ]
    last = notice_text.objections_in(text)[-1]
    assert last.text.endswith("故其記載不明確。")


@pytest.mark.parametrize(
    "said",
    [
        "（三）至請求項1、4所增列之「連續三次」，已見於申請時說明書第[0022]段，並無上開情事。",
        "（三）請求項1、4於前述參、肆所指情事改善前，暫不論究其進步性。",
        "（三）請求項1、4於所引進之新事項刪除前，不另論究其進步性。",
    ],
)
def test_spared_or_put_off_is_neither_an_objection_nor_an_all_clear(said):
    text = (
        "本案申請專利範圍共5項。\n"
        "三、請求項2、3之修正超出申請時說明書所揭露之範圍，不符專利法第43條第2項規定：\n"
        "（一）請求項2改為「超過半數」，申請時說明書僅記載「10戶以上」，兩者並不相同。\n"
        "（二）請求項3增列神經網路，申請時說明書未提及任何神經網路。\n"
        f"{said}\n"
        "四、請求項5未發現不予專利理由。\n"
    )
    found = notice_text.objections_in(text)
    assert [sorted(o.claims) for o in found] == [[2, 3]]
    assert notice_text.cleared_claims(text, found) == [5]  # 1 and 4 are left for the reader


def test_a_claim_that_does_what_another_one_does_is_the_one_objected_to():
    said = "請求項8為控制方法，其判斷條件與動作即為請求項1之控制器所執行者，不具進步性之理由與請求項1相同。"
    assert _read(f"(二) 依引證1、2之組合：{said}")[0][0] == [8]


# --------------------------------------------------------------------------- #
# More ways to arrange a notice
# --------------------------------------------------------------------------- #


def test_claims_without_the_word_for_them():
    """Some examiners write 「第 3 項」 throughout, as older notices do."""
    text = (
        "台端申請之發明，申請專利範圍共七項，以第1項及第7項為獨立項。\n"
        "◆用語\n"
        "第6項記載「該彈片」，然其依附之第1項僅有握把及刀片，從未出現「彈片」一詞，無從判斷所指為何，因此第6項不明確，不符專利法第26條第2項。\n"
        "◆與引證1相同之部分\n"
        "引證1之刮刀具有握把及刀片，第1項之構件與此完全一致。第2項限定刀片為不鏽鋼，引證1第3頁即採不鏽鋼。因此第1、2項不具新穎性，不符專利法第22條第1項第1款。\n"
        "◆進步性\n"
        "（握持之舒適）第3項於握把包覆橡膠；引證2已有包覆橡膠之握把，轉用於引證1並無困難。第5項將橡膠厚度限於2至4毫米，引證2為3毫米，已在其中。\n"
        "（收納）引證1之刀片外露，攜帶時易割傷；引證3設有刀套，即為解決此一問題。將引證3之刀套加於引證1，便得到第4項之發明。\n"
        "因此第3至5項不具進步性，不符專利法第22條第2項。\n"
    )
    assert notice_text.total_claims(text) == 7
    found = notice_text.objections_in(text)
    assert [(sorted(o.claims), list(o.grounds)) for o in found] == [
        ([6], ["clarity"]),
        ([1, 2], ["novelty"]),
        ([3, 4, 5], ["inventive_step"]),
    ]
    of_four = next(p for p in found[2].parts if p.claims == {4})
    assert of_four.body.startswith("（收納）引證1之刀片外露")  # the reason stands before the claim is named


@pytest.mark.parametrize(
    ("said", "claims"),
    [
        ("故第1、2、14項不具新穎性", {1, 2, 14}),
        ("第3項至第5項均屬習用", {3, 4, 5}),
        ("第十二項則以電池供電", {12}),
        ("不符專利法第26條第1項及第2項之規定", set()),
        ("不符專利法第22條第1項第1款、第2項", set()),
        ("第43條第4項第1款至第4款", set()),
        ("施行細則第23條第1 項、第2 項規定", set()),
        ("申請專利範圍第1項及第2項", {1, 2}),
        ("第2項前段規定", set()),
        ("上開第2項理由", set()),
    ],
)
def test_which_numbers_are_claims(said, claims):
    assert notice_text.claims_in(said) == claims


def test_a_heading_that_is_a_claim_owns_its_points():
    """An overview has two reasons against claim 1; the two points below it say which is which."""
    text = (
        "■審查結果一覽\n"
        "請求項1、2、4：不具進步性（專利法第22條第2項）\n"
        "請求項1、4：不為說明書所支持（專利法第26條第2項）\n"
        "請求項3：無不予專利事由\n"
        "■逐項理由\n"
        "【請求項1】\n"
        "①引證1（第4頁）之黏膠以澱粉製成，乾燥後覆膜，所缺者為壓紋。引證2（第2頁）於覆膜後壓紋以防滑，故有動機接續於引證1之後。\n"
        "②本項之「酸」並未限定種類，但說明書實施例1至4只使用檸檬酸，範圍大於說明書所能支持者。\n"
        "【請求項2】覆膜厚度為20至40微米。引證1為30微米，在所請範圍內。\n"
        "【請求項3】依附於請求項2，以紫外線硬化。引證1、2均無此作法，未發現不予專利事由。\n"
        "【請求項4】\n"
        "①設備之各單元與請求項1之步驟逐一對應，不具進步性之理由同請求項1之①。\n"
        "②本項同樣記載「酸」，未為說明書支持之理由同請求項1之②。\n"
    )
    found = notice_text.objections_in(text)
    of = {ground: set().union(*(o.claims for o in found if ground in o.grounds)) for ground in ("inventive_step", "support")}
    assert of == {"inventive_step": {1, 2, 4}, "support": {1, 4}}
    assert all(len(o.grounds) == 1 for o in found)
    assert notice_text.cleared_claims(text, found) == [3]


def test_the_conclusion_may_stand_one_paragraph_later():
    text = (
        "三、先論請求項1。引證一圖2之檯燈已具有燈座、燈臂及燈罩，其與請求項1不同之處，在於燈臂不能伸縮。惟引證二第5頁之燈臂為伸縮管，"
        "改用引證二之燈臂，對熟悉燈具之人而言並無困難。\n"
        "四、附屬項部分，請求項2限定伸縮管為三節，引證二即為三節。請求項3於燈座設防滑墊，此為習用手段。"
        "從而，請求項1至3係所屬技術領域中具有通常知識者依引證一、二及通常知識所能輕易完成，不具進步性，不符專利法第22條第2項規定。\n"
    )
    found = notice_text.objections_in(text)
    assert [(sorted(o.claims), list(o.laws)) for o in found] == [([1], ["專利法第22條第2項"]), ([2, 3], ["專利法第22條第2項"])]
    assert [sorted(p.claims) for o in found for p in o.parts] == [[1], [2], [3]]


def test_running_text_without_numbers_and_all_reasons_in_the_last_sentence():
    text = (
        "理　由\n"
        "本案請求項共4項，請求項1為獨立項，請求項2至4均依附於請求項1。\n\n"
        "請求項1為一種書架，具有層板及側板。引證1圖1之書架已有層板，其側板則較短；加長側板僅為尺寸之調整，並非難事。\n\n"
        "請求項2於側板設掛鉤，引證2第3頁已有相同之掛鉤。請求項3限定層板厚度為15至20毫米，引證1為18毫米，合於該範圍。\n\n"
        "另請求項4記載層板由「任何板材」製成。說明書僅以松木進行承重試驗，無法由松木一例合理推知其他板材亦能達成相同效果。\n\n"
        "綜上，請求項1至3為所屬技術領域中具有通常知識者依引證1、2及申請時之通常知識所能輕易完成，不具進步性，違反專利法第22條第2項規定；"
        "請求項4不為說明書所支持，違反同法第26條第2項規定。爰依專利法第46條第1項規定，審定如主文。\n"
    )
    found = notice_text.objections_in(text)
    assert [(sorted(o.claims), list(o.laws), list(o.grounds)) for o in found] == [
        ([1, 2, 3], ["專利法第22條第2項"], ["inventive_step"]),
        ([4], ["專利法第26條第2項"], ["support"]),
    ]


def test_two_claims_described_in_one_sentence_share_what_follows():
    text = (
        "(二) 依引證1、3之組合，請求項4、5不具進步性：\n"
        "1. 請求項4以無線模組定時送出資料；請求項5則以太陽能板充電。引證3雖為氣象站，但同樣裝設於戶外，其第15段每十分鐘傳送一次資料，圖4並有太陽能板，自有動機參考其作法。\n"
    )
    (found,) = notice_text.objections_in(text)
    assert [sorted(p.claims) for p in found.parts] == [[4, 5]]


def test_what_an_earlier_notice_said_may_be_over():
    text = (
        "一、修正後請求項1增加「可徒手旋轉」之限定，前次通知函所指請求項1不具新穎性之事由已不存在。本次審查對象為該修正本之請求項1至6。\n"
        "二、請求項2記載「該環」，前文未見，不明確，不符專利法第26條第2項規定。\n"
    )
    assert _found(text) == [([2], ["專利法第26條第2項"], ["clarity"])]
    assert notice_text.total_claims(text) == 6


@pytest.mark.parametrize(
    "sentence",
    [
        "將引證1之零點法改為互相關運算，並非難以想到。",
        "將之用於引證1之提把，對熟悉此類用品者而言並無難度。",
        "將該攝影機兼供偵測漏墨，無須更動設備。",
        "將透鏡之行程加長即可，並無技術障礙。",
    ],
)
def test_not_hard_is_a_reason(sentence):
    assert notice_text.says_why(sentence)


def test_a_claim_it_works_with_is_not_the_one_it_is_about():
    assert notice_text.claims_about("補償之方式為業界所熟知，將其與請求項15之偵測結果搭配使用，並無困難。") == set()
    assert notice_text.claims_about("未為說明書支持之理由同請求項1之②。") == set()


def test_what_this_claim_says_is_no_reason():
    text = "1. 請求項3不具進步性。本項界定反射膜為上下二片，且相隔10至30毫米。惟引證2第[0041]段之兩片金屬膜間距為15毫米，落入所請範圍。"
    lines = notice_text.sentences(text, (0, len(text)))
    assert [notice_text.recited(text, (0, len(text)), at) for at in lines[1:]] == [True, False]
