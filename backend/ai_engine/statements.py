"""What one sentence of the examiner says about a feature: the document has it, the document
lacks it, or the sentence does not say.

``compare.py`` holds every 「有」 and 「沒有」 of the model against this, and ``source_check.py`` what
an explanation says of a document. It reads grammar, not meaning: the sentence is cut at its
verbs, and each verb says something of the words beside it (「已揭露 X」, 「X 為引證 1 所無」) or of
what stood before them (「…，並未揭露該技術特徵」).

Four rules decide:

* 「有」 may name something narrower: a document with a 「五點式安全帶」 has a 「安全帶」.
* 「沒有」 may only name something as wide or wider: one without any 「安全帶」 has no
  「五點式安全帶」, and not the other way round.
* No word of denial may be left over. There are more ways to say no than anybody can list (「看不到
  X」, 「皆非 X」, 「X 一節，遍尋全文均無」), so 「有」 is said only where every 不, 未, 無 … beside the
  feature has been read (``a_no_is_left``). Without this rule, wordings nobody had thought of were
  read as their opposite.
* To name a feature is not to say that it is there. A clause that only begins with it, names no
  document and has no verb of disclosure (「…，X 仍屬留白」) is no 「有」, whatever follows
  (``_is_only_the_topic``).

What is not covered: a concession with a verb of disclosure and without a word of denial (「唯有本案設有
X」, 「以彈簧取代 X」). ``is_set_against`` knows some of these ways; nobody can list them all.

Where they cannot tell, the answer is None: the page gives the sentence and no verdict. How often
that happens on sentences by somebody else, and how often a sentence is still read the wrong way
round, is in ``docs/evaluation/``; ``scripts/eval_statements.py`` counts it.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from backend.ai_engine.notice_text import (
    SOMEBODY,
    THEIR_PAPER,
    Span,
    document_mentions,
    documents_in,
    figures_in,
    fold,
    publications_in,
)

Topic = Callable[[int, str], str]  # what a verb at this place can point back to, with 「該技術特徵」 or without

# --- Verbs ----------------------------------------------------------------------

_DISCLOSE = (
    "揭露|揭示|教示|記載|明載|載明|載有|載述|提及|提到|述及|論及|敘及|敘明|指明|指出|例示|自承|涉及|界定|[繪畫]有|繪[示出]|示出|標示"
    "|說明(?!書)|公開(?![日號案金場])|顯示(?![器幕面裝單模])"
)
_HOLD = (
    "設置(?!位置|方式)|設有|裝設|加設|增設|具有(?!通常知識)|具備|包含|包括|採用|使用(?![者時上])"
    "|[雖僅只已亦確均皆備裝帶附含配]有(?!動機|理由|關|無|不|何|相|類似|記|揭|教|說)"
)
_NOTED = "記載|揭露|揭示|教示|說明|敘述|啟示"
_NO = "無(?![線人段刷])"  # 「無線」 is no 「無」
# 「…，無卡榫」. Not 「，無縫鋼管設於…」 nor 「，無法得知」.
_WITH_NO = r"(?:(?<=[，,])|^)\s?無(?![線人段刷縫毒鉛塵菌機紡油氧法需須關異論庸礙從非不誤疑妨虞])"
# 「未開啟時以卡榫鎖定」 says when; 「並未感測踩踏時之力矩」 does not.
_NOT_YET = rf"未(?![必來知免就對將把因與]|(?<!並未)(?:(?!{_DISCLOSE}|{_HOLD})[^，,。；;]){{1,10}}時)"
_END = "(?=[，,。；;]|$)"
# 「揭露於引證 1」 has named the feature before; 「揭露於握把設置彈簧」 is about to.
_A_DOCUMENT = r"(?=\s?(?:該|上述|上開|前述|前揭)?(?:引證|證據|先?前|習知|[A-Z]{1,3}[- ]?\d))"
_IN_A_DOCUMENT = rf"(?:於|諸|在){_A_DOCUMENT}"
# 「並無困難」, 「亦無可採」: nothing a document lacks.
_NO_FEATURE_MISSING = (
    "法|技術上?之?困難|困難|不當|不合|疑義|可採|理由|依據|違|關[聯連]|影響|必要|預期|意外|限定|何|二致|異|差|區別"
    "|不同(?![大尺形材長寬高厚顏間規數種類位])"
    "|排除|禁止|限制|歧異|爭|疑"
)
# 「並無不同」 ends there: 「並無不同顏色之標籤」 is a thing the document lacks.
_AND_NO_MORE = r"(?=[，,、。；;）)」·而且故]|$|之?處(?![理置於分])|之?點|者|之?可言|存在|於\s?(?:本案|請求項|引證|證據|[該此前上]))"
_THE_CLAIM = r"(?:本案|請求項\s?\d{1,3})"
_BY_A_DOCUMENT = r"(?:為|由|乃|係|屬)?\s?(?:引證|證據)(?:文件|文獻|案)?\s?[\d一二三四五六七八九十]"
_HARD_TO = "(?:難以?|無法|不能|無從|不[可得應宜])(?:逕|遽|即)?"
_ONLY_A_DOCUMENT = r"(?<=[證據案件獻][\d一二三四五六七八九十])"  # 「…，引證 1 無；引證 2 有之」
_A_JUDGEMENT = "輕易|通常知識|簡單|組合|結合|引證|證據|發明|習[知用]|慣用"
# 「惟其功能相同」 says that it serves the same end, not that it is there.
_THE_SAME_USE = "".join(f"(?<!{use}{also})" for use in ("功能", "作用", "功效", "效果", "目的", "原理", "用途") for also in ("", "亦", "均", "皆"))
# Each verb with what it says, and on which side of it the feature stands. The first
# alternative that matches wins, so a negation comes before the verb inside it.
_VERBS = re.compile(
    # 「與引證 1 並無差異」, 「已見於引證 1」, 「與請求項 1 相同」, 「於引證 1 及引證 2 均有記載」
    rf"(?P<has_before>(?:[並亦均皆]?無|沒有)(?:實質|明顯|顯著|任何)?上?之?(?:差異|差別|不同|區別|二致|分別){_AND_NO_MORE}"
    rf"|(?<![未不])(?<!未明確)(?<!未具體)(?<!未曾)見(?:{_IN_A_DOCUMENT}|{_A_DOCUMENT})"
    rf"|{_THE_SAME_USE}相同(?![之的大尺形材長寬高厚顏直角間規數種類位距比])|{_THE_SAME_USE}一致(?![之的性])|無[異別](?=[於致，,。；;]|之處|$)|(?<![未不])相符{_END}|(?<!非){_BY_A_DOCUMENT}所有{_END}|(?:無一|莫)不(?:具?備|具?有){_END}|[均皆俱亦並則也]?有之{_END}|{_ONLY_A_DOCUMENT}[均皆俱亦則]?有{_END}|有(?:相同|類似|相應|對應|同樣)?之?(?:{_NOTED}){_END})"
    # 「未見於引證 1」, 「未為引證 1 所揭露」, 「為引證 1 所無」, 「均付之闕如」, 「其形狀與引證 1 不同」
    rf"|(?P<lacks_before>[未不](?:明確|具體|曾)?(?:見|載|{_DISCLOSE}){_IN_A_DOCUMENT}"
    rf"|{_HARD_TO}(?:據以)?(?:推?認定?|謂)[為其]?業?已?(?:見|載|{_DISCLOSE})(?:{_IN_A_DOCUMENT}|{_A_DOCUMENT})"  # 「難認已見於引證 1」
    rf"|未(?:能|曾)?[為經由][^，,。；;]{{0,40}}?(?:{_DISCLOSE})|[不非]為?{_BY_A_DOCUMENT}[^，,。；;]{{0,6}}?所(?:{_DISCLOSE}|有|採|具|能|示)"
    rf"|為[^，,。；;]{{0,40}}?所(?:無|缺|欠缺|不具|未(?:{_DISCLOSE}|見|有|及))|(?:付[之諸])?闕如"
    rf"|{_HARD_TO}(?:認|謂)[^，,。；;]{{0,6}}?為[^，,。；;]{{0,40}}?所(?:{_DISCLOSE})|{_HARD_TO}(?:認|謂)[為係屬]?(?:相同|一致|相當|等同|無異)"
    rf"|(?:(?:有所)?不同|[未不]盡?相同|相異|有[別間]|迥異|大異其趣|名同實異){_END}|[並皆均亦]?不存在{_END}|[為係屬是]?例外{_END}|不在此[列限]{_END}"
    rf"|[未不]能?(?:滿足|符合){_END}|[均皆俱並亦則]無之?{_END}|了無所見{_END}|[隻只]字未提{_END}|未(?:出現|發現|見|備|具|設|有著墨|有觸及){_END}|[尚顯並亦]?非(?:其|該案|該[引證文獻件前]{2})所(?:有|具|設|備|能|揭|教|示)\w{0,2}{_END}|無可?對應者?{_END}|找不到{_END}|看不[到出見]{_END}|不相?符{_END}|{_ONLY_A_DOCUMENT}無之?{_END})"
    # 「相當於 X」, 「業已揭露於引證 3」, 「引證 1 所揭露之 X」 and 「X 為引證 1 所揭露」
    rf"|(?P<both>相當於|等同(?:於)?|即[為係屬是]|即(?=請求項|本案|該)|對應(?:於|至|到)?(?=本案|請求項|[該此「\"])"
    rf"|所(?:{_DISCLOSE}|示|載|採用?|具有?)|(?:載|{_DISCLOSE}){_IN_A_DOCUMENT}|(?:所?實質)?隱含)"
    # 「並未揭露 X」, 「並無 X 之記載」, 「尚難認為已揭示 X」, 「不具 X」
    rf"|(?P<lacks>(?:未|沒有|{_NO})(?:能|曾|有|予|見|另|再)?(?:以文字|明確|具體|直接|特別|進一步|完全)?地?"
    rf"(?:{_DISCLOSE}|{_HOLD}|及於|[裝附]?設(?![計想定備])|[裝附]有|[埋裝配佈布嵌安架搭附黏貼鍍塗敷覆套掛穿鑽開摻混添加內儲觸配](?:[設置裝附貼佈布入用上有載存]|及(?!時))|具(?![體名])|備有)|{_HARD_TO}(?:據以)?(?:推?認|謂|看出|得知|推知|推論)[為定]?其?業?已?(?:{_DISCLOSE}|有(?:[揭教記摻添使採]\w)?|{_HOLD})?"
    rf"|(?:[並尚亦均皆既更又也仍查而雖但惟且卻則然自確實]{_NO}|{_WITH_NO}|沒有|未見(?!{_IN_A_DOCUMENT})|未有|{_NO}(?=[^，,。；;]{{1,30}}?之(?:{_NOTED})))"
    rf"(?!{_NO_FEATURE_MISSING})"
    r"|不具(?:有|備)?(?!進步|新穎|通常|專利|可專利|產業)|不(?:包含|包括|含)|看不[到出見]|找不到|不設(?![計想定])|缺(?=[「該此])|未(?:曾|能)?[就對](?=[^，,。；;]{{1,40}}?(?:{_NOTED}|提及|著墨|論述|描述))|[並而均皆亦]非|非[為屬係]|欠缺|缺少|缺乏|[獨惟尚僅唯仍]缺[少乏]?|所[無缺](?=[之的者])|遑論|少了|(?<!可)省[略去])"
    # 「差異在於 X」, 「差別僅在 X」, 「本案請求項 1 則為 X」. Not 「該差異」 nor 「差異(1)」, which point back.
    r"|(?P<differs>所(?:無|欠?缺[少乏]?)者[，,·]?\s?[唯惟為乃僅即係]|(?:差異|差別|區別)(?:之處|點|處|者)?[，,·]?\s?[僅主要只乃即係唯]{0,2}(?:在於|在|為|係)"
    r"|(?<![該此述揭開等一二三兩項就])(?:差異|差別|區別)(?:之處|點|處)?(?!\s?\(?\d)"
    r"|不同(?:(?:之處|點|處|者)?[，,·]?\s?[僅只乃即係唯]{0,2}在於|之處|點|處|者|於)"
    rf"|{_THE_CLAIM}(?:之發明)?(?:則|更|另|尚|還|多|[僅係乃]?(?:增[設列加添]|加[設裝入]|改[採用以為]))"
    # 「引證 1 以魔鬼氈黏合，而請求項 2 係採用磁扣」
    rf"|(?<=[而惟但]){_THE_CLAIM}(?:之發明)?(?:係|採用?|以|具有?|有|使用|設[有置]|為)(?![^，,。；;]*?(?:{_A_JUDGEMENT})))"
    # 「引證 1 之教示」 is a noun.
    rf"|(?P<has>(?<!之)(?:{_DISCLOSE})|(?:可|能|足以?)[^，,。；;「」]{{0,10}}?(?:得知|看出|推知|獲知|看到|找到|見到)|落[入於]|(?<![不未])(?:符合|滿足)(?=本案|請求項|[該此「\"])|而[係是](?![否無未非]))"
    # Not a verb of its own after another one: 「並未揭露具有 X 之裝置」 lacks X, 「已揭示於 X 仍未開蓋時…」.
    rf"|(?P<holds>{_HOLD})"
    # 「並未鎖住踏板」, 「引證 1 未加入 X」, 「但未以低於 80% 作為條件」: any other verb.
    r"|(?P<does_not>(?:(?<=[並亦均皆尚卻仍但惟而則且又也雖固既，,])|(?<=引證[\d一二三四五六七八九十])\s?"
    rf"|(?<=引證\s[\d一二三四五六七八九十])\s?|^){_NOT_YET})"
)
DOCUMENT_RE = re.compile(r"(?:引證|證據)(?:文件|文獻|案)?\s?[\d一二三四五六七八九十]|[A-Z]{1,3}[- ]?\d{5,}")
_PASSIVE_RE = re.compile(rf"\s?[則均皆亦已業即乃也又並]{{0,3}}(?:分別|依序)?為\s?(?:{DOCUMENT_RE.pattern})")
_OF_A_DOCUMENT_RE = re.compile(rf"\s?[僅只]?\s?(?:{DOCUMENT_RE.pattern})")
_BEFORE = {"has_before": True, "lacks_before": False, "both": True}
_AFTER = {"has": True, "lacks": False, "differs": False, "holds": True, "does_not": False}
_IN_PASSING = {"holds", "does_not"}
# 「請求項 1 所界定之 X」: a frame around X, not a verb about a document.
_CLAIMED_RE = re.compile(
    r"(?:請求項\s?\d{1,3}(?:\s?[、及與和至]\s?\d{1,3}){0,20}|本案)(?:之發明)?"
    rf"(?:所?(?:界定|記載|請求|限定|附加|載|述|請)(?:之|的)?|所(?:{_DISCLOSE}|{_HOLD}|增[設列加]|[稱示採設有欲])(?:之|的)?|增[設列加][之的])"
)
_WORDS_OF_A_CLAIM_RE = re.compile(
    rf"(?:{_CLAIMED_RE.pattern}|請求項\s?\d{{1,3}}|申請專利範圍第\s?\d{{1,3}}\s?項|本案)[之的]?\s?「(?P<words>[^「」]*)」"
)
# What the claim, this case or the applicant has or says is nothing the document has: 「…，請求項 2 係採用磁扣」,
# 「說明書亦未指出該數值有何特別之效果」. Only 「本案則…」 and 「而請求項 2 係…」 say how the document differs.
_SOMEBODY_ELSES_RE = re.compile(
    rf"\s?[而惟但然又至於且即故]{{0,2}}(?:(?P<claim>請求項\s?\d)|本案|本發明|系爭|{SOMEBODY}|說明書(?!\s?(?:第|\[|【|之?實施例)))"
)
# 「除 X 外，其餘技術特徵均已揭示」: X is what is missing.
_ALL_BUT_RE = re.compile(r"除了?(?P<left>[^，,。；;]{1,40}?)(?:以|之)?外(?=[^。；;]{0,30}?(?:其餘|其他|全部|所有|均|皆))")
# 「引證 1 說明書稱習知雨傘缺乏卡榫」: what it says of the art before it is not what it lacks itself.
_THE_ART_BEFORE_IT_RE = re.compile(
    rf"(?:習知|傳統|既有|以往|先前技術)(?:(?!{DOCUMENT_RE.pattern})[^，,。；;「」]){{0,20}}?[缺無未不](?:(?!{DOCUMENT_RE.pattern})[^，,。；;「」]){{0,40}}"
)
_ALTHOUGH_RE = re.compile(r"雖|縱|固(?=[未已無有然亦為屬])")  # 「雖未…，惟…」: the end of the sentence counts
_GOES_ON_RE = re.compile(r"\s*(?:以及|及|與|和|或|暨|、|亦即)")
# 「未揭示「一端固定於握把，另一端連接傘骨之拉繩」」: a comma in quotation marks cuts nothing.
_QUOTED_RE = re.compile("「[^「」]*」")
# After a negation a verb says something new only behind such a word: 「未揭示卡榫而揭示凸肋」. In 「並無顯示溫度之螢幕」
# it describes what is missing.
_ANEW_RE = re.compile(r"[而但惟卻僅只然][已亦也另均皆係則仍於在其]{0,2}\s?$")
_NEAR = 60  # a name is no longer than that; a sentence can be as long as somebody cares to make it
_USED_FOR_RE = re.compile(r"(?:用以|用來|供|可|能|得|以|一種?|複數個?|\s)*")
# And so does the next clause: 「並未揭示一端固定於握把，另一端連接傘骨之拉繩」 says nothing one can be sure of.
_NEW_CLAUSE_RE = re.compile(r"\s*(?:[而但惟然卻僅只係乃則反是已業固雖仍即又亦也均皆經查故因]|另(?!一|[端側])|其(?![中上設具]))")
# 「對於設有卡榫之握把則未提及」: what it speaks of has verbs of its own.
_SPEAKS_OF_RE = re.compile(
    r"[^，,]{0,16}?(?:對(?!應)於?|關於|至於|有關|針對|就(?![座業是位]))[^，,]+?(?:而言|部分|一節|[則均皆亦尚仍並卻]{1,2})?(?=[未無付已業]|沒有|[隻只]字)"
)
# 「倘引證 1 備有 X，當可免除…」: what somebody supposes is nobody's finding. Not 「若溫度過高，則…」, which the document
# may say of itself, nor 「如引證 1 圖 2 所示」.
_SUPPOSES_RE = re.compile(
    rf"\s?[惟但然又且而故]?(?:倘若?|假[使如設若]|設[若使]|若|如果?|要是)\s?(?:[該前][述開揭]?|上[述開])?\s?(?:{DOCUMENT_RE.pattern})"
    r"(?![^，,。；;]*(?:所[示載述揭見]|可[知見]|一?[般樣])\s?(?:[，,]|$))"
)
_THEN_RE = re.compile(r"\s?[則當即仍亦方始便將也必自應惟但然]")
# 「此與本案「X」之手段，難認同一」, 「與 X 相去甚遠」
_COMPARES_RE = re.compile(
    r"\s?[惟但然而]?(?:此|其|[兩二]者)?[與和](?:\s?(?:本案|請求項|系爭)|[^，,。；;]{1,60}?(?:相[去距較比近似當等]|迥|截然|大[相異]|有[別間]))"
)
_BUT_NOT_RE = re.compile(rf"\s*[並亦均皆尚卻仍但惟然其而則且又也雖固既]{{0,4}}{_NOT_YET}")  # 「…，固未混入竹漿」 ends a list

# --- What everybody knows, and what the applicant says ------------------------------

# No document, only a claim about what everybody in the field knows.
_ASSERTED_RE = re.compile(
    r"通常知識(?!者)|簡單(?:之|地)?(?:變[更化]|設定|置換|替[換代]|改變|選[擇用]|修[飾改]|調整|[運應轉]用|轉換)"
    r"|慣用|習[用知見]|[周皆]知|公知|常[見用]|例行|常規|市售|(?:基本|標準)(?:之)?配備"
    r"|一般(?:之)?(?:設計|常識|技術手段|知識|[作做]法)|設計(?:上)?(?:之)?選擇|輕易(?:思及|選用|置換|調整)"
    r"|可(?:任意|自行|依需求|視需要)(?:選擇|設定|調整)"
)
# 「此僅為簡單變更」, 「該數值範圍僅為簡單之選擇」: about what was said just before.
_POINTS_BACK_RE = re.compile(
    r"(?:此|該|上述|上開|前述|前揭|前開|所述)[一二三四五六兩]?(?:等|些|項|種|部分)?(?:之)?(?:附屬|附加)?(?:之)?"
    r"(?:差[異別]|區別|不同|技術|特徵|構[造件成]|結構|限定|步驟|手段|配置|設計|數值|範圍|僅|亦|乃|為|係|屬|已|等)|[前後]者"
)
_OF_THE_CLAUSE_BEFORE_RE = re.compile(
    r"\s?(?:[於在依按][^，,]{1,16}?[中上內下時])?[均皆亦乃即僅又實自應可故而惟則極頗甚]{0,3}(?:[為係屬乃常習]|可(?:任意|自行|依|視))"
)
# A clause that denies or concludes something, or is about the claim, is not simply 「有」.
_NOT_PLAIN_RE = re.compile(rf"[未非差缺欠沒異闕難]|{_NO}|不(?![銹鏽織透斷])|輕易|動機|結合|組合|請求項|本案|倘|假[使如設]|若(?!干)|如[要果]|欲")
# 「申請人申復稱引證 1 未揭示 X，惟查…」: what the applicant says, up to the examiner's answer. It can
# run over several sentences, in quotation marks or up to 「云云」; without either it is over with
# 「惟…」, or with the sentence. 「申請人之主張」, 「申請人所稱 X」 and 「申請人未說明」 are the examiner's words.
_SOMEBODY_SAYS = (
    rf"(?:{SOMEBODY}|{THEIR_PAPER}|申復(?=[略主辯]))(?:(?!未)[^。；;，,\n]){{0,20}}?(?:為由[，,]\s?)?"
    r"(?<![之所有該])(?:稱|主張|認為|略以|略謂|指出|陳明|說(?!明書)|表示|強調|指摘|質疑|爭執|抗辯|辯解|執以?|謂)"
)
# 「本局前次通知認引證 1 已揭露 X，…，前次認定應予更正」: an earlier notice said so; whether this one still does is
# another matter. Not 「原處分認定…」: in a decision on an appeal that is the examiner's own finding.
_EARLIER_NOTICE_SAYS = (
    r"(?:(?:前次|前一次|上次|先前)之?(?:審查|核駁|通知|認定|審定|處分)|原(?:審查意見)?通知)"
    r"[^。；;，,「」\n]{0,12}?(?:(?<=認定)|認定?|稱|謂|指出|以為|載明)"
)
_ANSWERED = "[不無未]足?採|難採|[不未非]可採|憑採|誤解|無理由|無據|有據|實情|無誤|事實"
_APPLICANT_SAYS_RE = re.compile(
    rf"(?:{SOMEBODY})[之的]?\s?「[^「」]{{0,200}}(?:引證|證據)[^「」]{{0,2000}}」|{_SOMEBODY_SAYS}(?:"
    r"\s?[：:]?\s?「[^」]{0,2000}」(?:等語|云云|(?=[。；;\n]|$))"
    rf"|(?:(?!{SOMEBODY}|惟|然|經查|[，,\n]查|按|但)[\s\S]){{0,800}}?(?:云云|等語|等情)"
    # 「雖…，惟…」 inside is still the applicant's.
    rf"|(?:雖[^。；;，,\n]{{1,60}}[，,]\s?惟|(?!{SOMEBODY}|{_ANSWERED})[^\n]){{0,400}}?"
    r"(?=[。；;](?:惟|然|但|經?查)|[，,](?:惟|(?:然|但)此)|[，,]?(?:然而?|但是?|經查|查|而)查?[，,]?(?:引證|證據|本案|說明書|請求項|申請人|依|該|[上前][開述揭]|第))"
    rf"|[^。；;\n]*)|{_EARLIER_NOTICE_SAYS}[^。；;\n]*"
)
# 「…，固屬實情」, 「前次認定…，仍予維持」: the examiner says so too.
_AGREED_RE = re.compile(
    r"(?<!否)[固誠確洵]屬(?:實情|事實|有據|無誤|可採)|[固雖]非無[據見]|所[言稱述辯](?:確|洵|尚)?屬?(?:實|可採|有據)|(?<![不未無非難否])(?:可以?|堪予?|應予|足)採[信認]?(?!用)"
    r"|(?:本局|審查[委人]員)[^，,。；;]{0,8}?(?:無異[見議]|肯認|同意|認同|不爭)|(?<![不未無非難否])[應予仍]予?維持|並?無(?:違誤|不當)"
)

# --- Which feature the words name -------------------------------------------------

_N = r"[\[【]?\d{1,4}[A-Za-z]?[\]】]?"
_NUMBERS = rf"{_N}(?:\s{{0,2}}[至到~～\-–及、,]\s{{0,2}}第?\s{{0,2}}{_N}){{0,9}}"
_POINTER = (
    rf"(?:第\s{{0,2}}{_NUMBERS}\s{{0,2}}[段圖頁欄行]|段落\s{{0,2}}{_NUMBERS}|第[一二三四五六七八九十]{{1,3}}圖"
    r"|[圖表]\s{0,2}\d{1,3}[A-Za-z]?(?:\([a-z]\))?|F(?:IG|ig)S?\.?\s{0,2}\d{1,3}[A-Za-z]?|實施例\s{0,2}\d{1,2})"
)
# Where in a document: 「第 3 圖」, 「說明書第 [0012] 段、第 5 頁第 3 行」.
WHERE = rf"{_POINTER}(?:\s{{0,2}}[、,，及至]?\s{{0,2}}(?:說明書\s?)?{_POINTER}){{0,5}}"
# Characters that hold a phrase together and say nothing about which one it is.
FILLER = "之的該所於及與和或且並其一二三複數個以為係在至由被對予依則而也"
_BESIDE_A_NAME = f"{FILLER}有將使供可能經惟"
_DO = "[添附施]加|[加摻混填][入充合]|塗[布佈]|形成|安裝|裝置|鋪設|製[作成]"
_NAME_STARTS_RE = re.compile(rf"(?:^|{_HOLD}|{_DO}|任[何一]|[{_BESIDE_A_NAME}時後過就]|\W|[\dA-Za-z_])$")
_NAME_RE = re.compile(rf"[^\W\d_A-Za-z{_BESIDE_A_NAME}]{{2,}}")
_HOLD_RE = re.compile(_HOLD)
# 「該整流格板」, 「對應請求項 1 之「整流格板」」: short for a feature described at length before.
_SHORT_FOR_RE = re.compile(r"(?:[該此\"]|請求項[\d、及與和至~\-]{1,20}之)$")
# 「並無高於該下探針之上探針」: what is missing is the last of these. 「X 之記載」 is X.
_DESCRIBES_RE = re.compile(
    r"[底表正背前後頂側內外上下中旁周左右兩][面端部側緣方間邊壁周]"
    rf"|[^、，,及與和或。；;\"]{{0,12}}?之(?!(?:{_NOTED}|計算|功能|作用|設[置計]|構[造件成]|結構|技術|特徵|手段|方[式法]|步驟"
    r"|概念|配置|使用|機構|範圍|數值|限定|設定|選擇|控制|[作做]法|情形|事項|內容|部分|偵測|判斷|記錄|條件|依據|[基標]準"
    r"|添加|存在|製程|工序|流程))"
)
# After a whole name: nothing, a particle or verb, or a word for what was not noted of it
# (「之記載」, 「功能」). 「壓力感測器」 after 「座墊」 makes it another name.
_NAME_ENDS_RE = re.compile(
    rf"$|[\W_]|[之者的等及與和或係為有無即已均皆亦仍於在以用供可能而且並但惟其此該時則雖固既未不尚僅經所故因]|[設位加始乃耳矣]|[一乙][節事]|取代|[替置]換|代替|{_NOTED}|計算|功能|作用|構[造件成]|結構"
    r"|技術|特徵|手段|方[式法]|步驟|概念|配置|使用|機[構制]|範圍|數值|限定|選擇|控制|[作做]法|情形|事項|內容|部分|偵測|判斷|記錄|條件|依據|[基標]準"
)
_WITHOUT_RE = re.compile(r"(?:無|沒有|不含|不具|不設|[未免非]|未[設有具用]|去除|省[略去]|取代|代替)(?:[任何前上述該此等之]{1,3})?$")  # 「無卡榫之雨傘」
_A_PLACE_RE = re.compile(rf"[^、，,及與和或。；;\"]{{0,6}}?(?:{_HOLD})")  # 「於握把設置卡榫」 lacks no 「握把」
# What stands around a feature, and what only points at one (「該技術特徵」, 「此三項構件」).
_AROUND_RE = re.compile(
    rf"^\s*\(?\d{{1,2}}[).、]|{WHERE}|(?:引證|證據)(?:文件|文獻|案)?\s?(?:\d{{1,2}}|[一二三四五六七八九十]{{1,3}})"
    r"|[A-Z]{1,3}[- ]?\d{5,}[A-Z]?\d?|請求項\s?\d{0,3}"
)
_ADVERBS = "(?:[\\s均皆亦已業尚仍僅自即乃又再更並則雖惟但然而故且就其都也]|根本|完全|全然|絲毫)"
_NO_NAME_RE = re.compile(
    rf"^{_ADVERBS}+|[中裡內]?{_ADVERBS}+$|[此該][一二三四五六七八九十兩]?[種項些點處等]?|之[處點]"
    r"|說明書|圖式|全文|通篇|文獻|本案|附屬|附加|全部|所有|其餘|其他|相[同當應]|類似|對應|同樣|技術|特徵|內容|手段"
    r"|構[造件成]|結構|元件|步驟|配置|設計|數值|範圍|部分|限定|差[異別]|區別|不同|事項|概念|[前後兩]者|上[述開]|前[述揭開]"
    rf"|明確|具體|實質|分別|依序|[{_BESIDE_A_NAME}]|[\W_]"
)


def points_back(words: str) -> bool:
    """They name no feature themselves: nothing (「並未揭露。」), or 「該技術特徵」. A figure
    (「10 至 30 度」) is a name."""
    words = _AROUND_RE.sub("", words)
    return not re.search(r"\d", words) and len(_NO_NAME_RE.sub("", words)) < 2


def _is_what_is_missing(words: str, start: int, end: int) -> bool:
    """Not what describes it or where it would be: 「並無高於該下探針之上探針」 lacks only the last
    of these, 「未揭示於握把設置卡榫」 no 「握把」, and 「並無座墊壓力感測器」 no 「座墊」."""
    in_a_place = words[:start].rstrip("該").endswith(("於", "在")) and _A_PLACE_RE.match(words, end)
    return not in_a_place and not _DESCRIBES_RE.match(words, end) and bool(_NAME_ENDS_RE.match(words, end))


def names(feature: str, words: str, has: bool | None) -> int:
    """How much of the feature's name the words give, 0 where they name something else.
    ``has``: what is said of it; None for what is called common knowledge."""
    feature, words = fold(feature), fold(words)
    for m in re.finditer(re.escape(feature), words):
        before = words[: m.start()]
        if has and _WITHOUT_RE.search(before):
            continue
        if has is not False or (_NAME_STARTS_RE.search(before) and _is_what_is_missing(words, *m.span())):
            return len(feature)
    head = feature.rsplit("之", 1)[-1]  # 「設於該罩體前端之整流格板」 is a 「整流格板」
    best = 0
    for m in _NAME_RE.finditer(_HOLD_RE.sub(lambda m: " " * len(m[0]), words)):
        name = m[0]
        most_of_it = len(name) > 2 and 2 * len(name) >= len(feature)
        if len(name) <= best or name not in feature or not (feature.endswith(name) or most_of_it):
            continue
        if has is False:
            fits = _is_what_is_missing(words, *m.span())
        else:
            before = words[: m.start()]
            fits = (name == head or _SHORT_FOR_RE.search(before)) and not (has and _WITHOUT_RE.search(before))
        if fits:
            best = len(name)
    return best


# --- What has not been understood ---------------------------------------------------

# There are more ways to say no than anybody can list: 「看不到 X」, 「皆非 X」, 「X 一節，遍尋全文均無」. But
# hardly one of them does without one of these characters, or a word for leaving out. So as long as one
# stands beside the feature and no rule has read it, nobody says that the document has the feature.
_NO_WORD_RE = re.compile(
    r"[不未無非沒缺欠闕乏難否莫豈]|何[曾嘗]|哪[裡有]|少[了一]|[捨摒]棄|[去移刪排]除|省[略去]|免[去除用設]"
    r"|有[別間](?=[^於]|$)|(?<=[相迥互殊大實])異|反是|背道|遜於|例外|除外"
)
# Where a clause or its predicate begins, a 「無」 denies: 「並無人臉辨識模組」 is not 「無人機」.
_IN_A_NAME = r"(?<![並亦均皆尚既更又也仍而雖但惟且卻則然\d一二三四五六七八九十，,：:\s])(?<!^)"
_NO_DENIAL_RE = re.compile(
    # part of a name: 「不鏽鋼」, 「無線」, 「非接觸式」, 「是否」
    r"不(?:[銹鏽織]|斷電|同[大尺形材長寬高厚顏間規數種類位])"
    rf"|{_IN_A_NAME}(?:不透[明光水氣X]|無(?:[線人段刷縫毒鉛塵菌機紡油氧]|障礙))"
    r"|非(?:接觸|對稱|球面|晶|揮發|導電|金屬|磁性|同步|[例平]常)|未來|缺[口角]|[之的]不便|難燃|[可能已]否|是否(?!為|\s?(?:已|業已)?(?:揭|涉|具|設|載|包|教|述|有揭|有教|相同|一致|等同|相當|對應))"
    # the opposite of a denial, and what is no feature: 「不僅」, 「無別」, 「不具進步性」, 「並無困難」
    r"|不(?:[僅但只論拘惟]|影響|外(?=[乎是為係])|過(?=[是為係僅屬，,])|單(?=[是止只僅純])|獨(?=[有是]))|無(?:論|庸|待)"
    rf"|無(?:法)?(?:區[別隔辨]|不同|差[異別]|二致|分[別軒]){_AND_NO_MORE}|無[異別](?=[於致，,。；;]|之處|$)|非(?:難事|不可)"
    r"|(?:不[具符予]|難謂[具有]?)[^，,。；;]{0,8}?(?:進步|新穎|專利|規定)"
    r"|(?:[並亦均皆尚]?無|沒有)[^，,。；;]{0,6}?"
    rf"(?:困難|疑義|二致|爭議|疑問|特別(?=之?[處限說效意功])|(?:不同|差[異別]|區別|特別|不當|不可|不合){_AND_NO_MORE})"
)
# A state: 「未開啟時，…」, 「於未開蓋狀態」. In 「未感測踩踏時之力矩」 the 「時」 belongs to what is denied.
_STATE_RE = re.compile(
    r"(?<=[於在當示露])[不未非][^，,。；;]{1,8}?(?:時|狀態|前|期間|過程)"
    r"|(?<!並)[不未非](?:(?![於在當不未非])[^，,。；;]){1,8}?(?:時|狀態|(?<!先)前|期間)(?=[，,])"
    r"|(?<![並亦均皆仍卻])[不未非](?:(?:(?![於在當不未非])[^，,。；;]){1,8}?(?:時|狀態|(?<!先)前|期間)"
    r"(?=[。；;下中以由係即仍藉則會]|可[向以由自於供與將藉隨]|透過|$)|使用(?=中|之))"
)
_A_NAME_IN_QUOTES_RE = re.compile("(?<![載明有述及到稱謂露示出])「[^「」]*」")  # not 「載明「不以設置卡榫為必要」」
_BOTH_OF_THEM_RE = re.compile(r"[兩二前後]者|此[點一部項特二兩等]|該(?:等|項|特徵|技術|結構|構造|功能)|[前上]述")
_THE_APPLICANTS_RE = re.compile(rf"\s?(?:{SOMEBODY}|所[稱辯指])")
# 「至能隨風速關閉者，…」, 「是「X」之條件，…」: what the next words are about; nothing is said of it yet.
_A_TOPIC_RE = re.compile(
    "(?:者|[一乙]節|一事|部分|」|[之的](?:功能|條件|特徵|技術特徵|界定|限定|設計|構[造件]|結構|手段|步驟|技術|內容|情形))\\s*$"
)


_TURNS_TO_RE = re.compile(r"\s?[惟但然而]?(?:至於|關於|有關|針對|至(?![\d少多今此距該一第]|\s?\d)(?=[^，,]*(?:$|[，,])))")


_SAYS_ALL_RE = re.compile(rf"{DOCUMENT_RE.pattern}|[不未無非沒缺]|[已均皆亦]")  # 「至於卡榫亦未揭露，…」 does say something


def _is_a_topic(window: str, clause: Span) -> bool:
    return bool(_A_TOPIC_RE.search(window, *clause) or _TURNS_TO_RE.match(window, *clause))


def _pairs(words: str) -> set[str]:
    words = re.sub(r"[\W_之的]", "", fold(words))
    return {words[i : i + 2] for i in range(len(words) - 1)}


def _names_nothing(words: str) -> bool:
    """「…，引證 1 並未滿足」, 「…，難認已為引證 1 所揭露」: said of what stands before."""
    left = re.sub(r"[\W_之其所可言此]", "", _AROUND_RE.sub("", words))
    return len(left) <= 3 or points_back(words) or bool(DOCUMENT_RE.search(words))


def _ends_with(feature: str, words: str) -> bool:
    feature, words = fold(feature), fold(words)
    return any(_is_what_is_missing(words, *m.span()) for m in re.finditer(re.escape(feature), words))


# 「引證 1 之水泥板之耐候性，本通知不予認定」: the examiner leaves it open.
_LEFT_OPEN_RE = re.compile(
    "[不未毋無](?:[予再另行作為庸須需加]|就此|一併){0,3}(?:比對|判斷|認定|確認|考量|斟酌|討論|評[斷論述]|審[究酌查認]|論[究述斷及])"
)
_WHAT_IT_LACKS_IS_RE = re.compile("所[未無缺不欠][^，,]{0,10}者\\s*$")
_AT_LAST_RE = re.compile(rf"\s?(?:[惟但然而並]|(?P<its>{DOCUMENT_RE.pattern})\s?[之的]|用以|可|能)*")


def _what_is_denied(text: str, no: int) -> str:
    """「排出」 of 「難以排出」 and of 「無法排出」: the same denial in other words."""
    m = re.compile("[難無不未沒][以法能得可從有]?(..)").match(text, no)
    return m[1] if m else ""


def a_no_is_left(feature: str, window: str, verbs: set[int]) -> bool:
    """Something is denied beside the feature or beside the ``verbs`` that say the document has it,
    and no rule has read what. A feature that is a denial itself (「難以排出」) has one of its own there."""
    its_own_nos = {
        _what_is_denied(feature, m.start())
        for m in _NO_WORD_RE.finditer(_STATE_RE.sub(_blank, _NO_DENIAL_RE.sub(_blank, feature)))
    }
    if "" in its_own_nos:  # 「難以」 alone, which an explanation may be asked about
        return False
    text = _without_frames(window)
    understood = bytearray(len(window))  # for every character, whether some rule has read it
    settled = max(verbs, default=0) if takes_it_back(window) else 0  # 「固未直接稱其為 X，然…」
    for m in _VERBS.finditer(text):
        rest = re.split("[，,。；;]", text[m.end() : m.end() + _NEAR])[0]
        # 「未同步調整 X」: what 「同步」 does there nobody has read, and X may well be what is denied.
        perhaps_x = m.start() >= settled and _ends_with(feature, rest)
        if m.lastgroup != "does_not" or not (_names_nothing(rest) or perhaps_x):
            understood[slice(*m.span())] = b"1" * len(m[0])
    harmless = bytearray(len(window))  # … whether it denies nothing: 「不鏽鋼」, 「並無不同」, a name in quotation marks
    name = re.compile(re.escape(feature))
    for its_own in (_ALL_BUT_RE, _THE_ART_BEFORE_IT_RE, _A_NAME_IN_QUOTES_RE, _NO_DENIAL_RE, _STATE_RE, name):
        for m in its_own.finditer(window):
            # Not where the feature begins inside it: 「無線圈」, 「未記錄充電狀態」.
            if its_own in (_NO_DENIAL_RE, _STATE_RE) and window.find(feature, m.start() + 1, m.end() + len(feature) - 1) >= 0:
                continue
            understood[slice(*m.span())] = harmless[slice(*m.span())] = b"1" * len(m[0])
    verdict = bytearray(len(window) + 1)  # the same for the verbs that say it
    for verb in verbs:
        verdict[verb] = 1
    wanted = [pairs for part in re.split("[，,]", feature) if (pairs := _pairs(part))]
    the_art_before = _THE_ART_BEFORE_IT_RE.sub(_blank, window)
    is_topic = just_named = False  # the feature was named and nothing said of it yet; in the clause before
    no_more_than_named = False  # the same, and the document may be named with it
    denied = hard_to_say = False  # in the clause before, whose object may go on: 「捨棄一端固定於握把，另一端連接傘骨之拉繩」
    for clause in _clauses(window):
        if _THE_APPLICANTS_RE.match(clause[0]) or _somebody_elses(clause[0]):
            continue
        here = _pairs(clause[0])
        named = any(3 * len(part & here) >= 2 * len(part) for part in wanted)
        if named and denied and not _NEW_CLAUSE_RE.match(clause[0]) and (hard_to_say or not DOCUMENT_RE.search(clause[0])):
            return True
        introduces = _WHAT_IT_LACKS_IS_RE.search(clause[0])  # 「其所未揭露者，一為 X」 is about what follows
        nos = [no for no in _NO_WORD_RE.finditer(window, *clause.span()) if not (harmless[no.start()] or introduces)]
        unread = [
            no.end() for no in nos if not understood[no.start()] and _what_is_denied(window, no.start()) not in its_own_nos
        ]
        hard_to_say = _HARD_TO_SAY_RE.match(window, clause.start(), clause.end() + 1)
        denied = bool(unread or hard_to_say) or the_art_before[slice(*clause.span())] != window[slice(*clause.span())]
        says_it = verdict.find(1, *clause.span()) >= 0
        if unread and (named or says_it or _BOTH_OF_THEM_RE.search(clause[0])):
            return True
        # 「惟卡榫，則屬例外」, 「…，卡榫一節，遍尋全文均無」: a bare denial is about what was named before.
        if is_topic and any(_names_nothing(window[no : clause.end()]) for no in (map(re.Match.end, nos) if just_named else unread)):
            return True
        if no_more_than_named and _LEFT_OPEN_RE.search(clause[0]):
            return True
        just_named = named
        if named:
            # A verb the clause begins with belongs to the name: 「惟顯示溫度之螢幕，則屬例外」.
            begins = _AT_LAST_RE.match(window, *clause.span())
            name = begins.end()
            verb = _VERBS.match(text, name, clause.end())
            if begins["its"] or (verb and verb.lastgroup in ("has", "holds")):
                name = max(name, window.rfind("之", name, clause.end()) + 1)
            no_more_than_named = not _VERBS.search(text, name, clause.end())
            is_topic = no_more_than_named and not DOCUMENT_RE.search(clause[0])
    return False


# --- What is set against the document ------------------------------------------------

# A concession can do without any word of denial: 「引證 1 以彈簧代替 X」, 「X 為本案所獨有」, 「請求項 1 多出 X」. Unlike
# those words these are an open list, so this catches the usual ones and not all.
_TAKES_AWAY = (
    # not 「捨棄過弱之訊號」, 「替換濾網」, 「刪除紀錄」, which are things a machine does
    "代替|取代|替代|[揚摒屏放]棄|捨(?!棄)|避開|避免(?=使用|採用|設[置有]|配置|[該此「])|禁[止用]|刪去|批評|力陳|較諸"
    r"|相?較於|(?<!無)[異別]於|差在|[僅只]差|分[野際][僅只乃即]?在於?|多[出了]|何來|(?:如何|何以)[能可得]|止於|(?<=[\d一二三四五六七八九十])距"
)
_TAKEN_AWAY_RE = re.compile(
    rf"(?:{_TAKES_AWAY})(?:使用|採用|設置|設有|具有|配置|利用|[謂稱認]為?)?(?:[^，,。；;而並且即則]{{0,24}}?[之的]|[該此其])?\s?「?$"
)
_TAKES_AWAY_RE = re.compile(_TAKES_AWAY)
_SET_APART_RE = re.compile(
    "[獨特]有|[獨首]創|獨到|所[增加]|新[增加創]|所短|之弊|弊[病端]|貢獻|創[新舉]|空白|從略|略[而去過]|始[見有具得]|另見|見於\\s?(?:本案|請求項)"
    "|迥|逕庭|南轅|相[距去]|分屬|[二兩]事|兩回事|背道|相悖|超[出乎]|逾越|揚棄"
)
_ON_A_PAR_RE = re.compile("相[當同符]|對應|一致|等同|同樣|無[異別]|二致|不同|[即亦均皆俱也]|[所揭見載]|得知|看出|落[入在於]|存在|符合|滿足")
_A_CLAIMS = r"(?:本案|本發明|系爭|請求項\s?\d)"
_BELONGS_TO_A_CLAIM_RE = re.compile(rf"{_A_CLAIMS}|{SOMEBODY}")
_ONLY_THE_CLAIM_RE = re.compile(rf"[唯惟僅只]有?\s?{_A_CLAIMS}|(?<!除)於\s?(?:{DOCUMENT_RE.pattern})[^，,。；;除]{{0,8}}外[，,]")
_ABOUT_A_CLAIM_RE = re.compile(rf"\s?[而惟但然又至於且即故]{{0,2}}{_A_CLAIMS}")


def is_set_against(feature: str, window: str, verbs: set[int]) -> bool:
    """The feature is named as what the claim has and the document has not, without a word of denial."""
    text = _without_frames(window)
    text = text.replace(feature, re.sub("[，,：:]", "·", feature))
    feature = re.sub("[，,：:]", "·", feature)
    goes_on = False  # 「代替一端固定於握把，另一端連接傘骨之拉繩」
    clauses = _clauses(text)
    for n, clause in enumerate(clauses):
        words, head = clause[0], feature.rsplit("之", 1)[-1]
        name = feature if feature in words else head
        holds = next((m.start() for m in _HOLD_RE.finditer(words)), len(words))
        apart = max((m.start() for m in _SET_APART_RE.finditer(words)), default=-1)
        for m in re.finditer(re.escape(name), words):
            near = max(0, m.start() - _NEAR)
            taken = _TAKEN_AWAY_RE.search(words[near : m.start()])
            if taken and near + taken.start() < holds:  # not 「設有避免鬆脫之 X」
                return True
            if m.end() <= apart or (goes_on and not _NEW_CLAUSE_RE.match(words)):
                return True
        away = _TAKES_AWAY_RE.search(words)
        goes_on = bool(away) and not DOCUMENT_RE.search(words, away.start())
        if not any(clause.start() <= verb < clause.end() for verb in verbs):
            continue
        others = words.replace(name, "·" * len(name))
        document, before = DOCUMENT_RE.search(words), clauses[n - 1][0] if n else ""
        # 「唯有本案設有 X」, 「請求項 1 於引證 1 之外，另有 X」, 「請求項 1 較引證 1 多出 X」
        if _ONLY_THE_CLAIM_RE.search(words + ",") or (not document and _ONLY_THE_CLAIM_RE.search(before + ",")):
            return True
        if _ON_A_PAR_RE.search(others):
            continue
        if _ABOUT_A_CLAIM_RE.match(words) or (not document and _BELONGS_TO_A_CLAIM_RE.search(others)):
            return True
        if not document and _ABOUT_A_CLAIM_RE.match(before) and not _ON_A_PAR_RE.search(before):
            return True
    return False


# --- Reading a sentence -----------------------------------------------------------


_A_CLAIM_RE = re.compile(r"請求項\s?(\d{1,3})")


@dataclass(frozen=True)
class Statement:
    """A stretch of a sentence, and what the verb beside it says of it."""

    words: Span  # empty where the verb only points back
    has: bool
    verb: int
    beside: bool  # not further on in the list
    this: str = ""  # the words it points back with: 「該技術特徵」, 「前者」
    claim: str = ""  # 「已揭露請求項 1 之全部技術特徵」 says nothing of what claim 5 adds


def _blank(m: re.Match) -> str:
    return re.sub(r"[^\n]", " ", m[0])


def examiners_own(text: str) -> str:
    """Without what the applicant says and the examiner does not agree with; everything else
    stays where it was."""
    return _APPLICANT_SAYS_RE.sub(lambda m: m[0] if _AGREED_RE.search(m[0]) else _blank(m), text)


_ONE_CLAUSE_RE = re.compile(
    r"(?:(?<=所[無缺]者)|(?<=缺[少乏]者)|(?<=欠缺者))[，,](?=\s?[唯惟為乃僅即係])|(?:(?<=[差相][異別])|(?<=區別)|(?<=不同)|(?<=[異別同][處點者])|(?<=[異別同]之處))[，,](?=\s?[僅只乃即係唯]{0,2}在)"
)


def _quotes_whole(text: str) -> str:
    """With no comma left inside 「…」, nor in 「所無者，唯…」 or 「其區別，僅在於…」; everything stays where it was."""
    return _ONE_CLAUSE_RE.sub("·", _QUOTED_RE.sub(lambda m: re.sub("[，,：:]", "·", m[0]), text))


def _clauses(text: str) -> list[re.Match]:
    return [c for c in re.finditer(r"[^，,：:]+", _quotes_whole(text)) if c[0].strip("。；; ")]


def _is_asserted(clause: str) -> bool:
    """It calls something common knowledge and names no document. 「引證 1 為習知之雨傘」 does name one."""
    return bool(_ASSERTED_RE.search(clause)) and not DOCUMENT_RE.search(clause)


def _about_the_document(text: str) -> list[re.Match]:
    """The clauses that say something about it, without those that call something common
    knowledge: 「刻度為引證 1 所無，(然於桿體標示刻度，僅為簡單變更)」."""
    out: list[re.Match] = []
    for clause in _clauses(text):
        if not _is_asserted(clause[0]):
            out.append(clause)
        elif _OF_THE_CLAUSE_BEFORE_RE.match(clause[0]):
            while out and not DOCUMENT_RE.search(out[-1][0]):
                out.pop()
    return out


def _somebody_elses(clause: str) -> bool:
    """It is about the claim, this case or the applicant, and names neither a document nor a place in one."""
    m = _SOMEBODY_ELSES_RE.match(clause)
    return bool(m) and not DOCUMENT_RE.search(clause) and not (m["claim"] and re.search(WHERE, clause))


def _describes(kind: str | None, says: bool | None, between: str | None, rest: str) -> bool:
    """A verb that is part of what the one before it names: 「並無顯示溫度之螢幕」, 「繪有用以顯示溫度之螢幕」.
    ``between``: the words between the two, None at the start of a clause."""
    if says is False:
        return kind in ("has", "both") or (kind == "has_before" and "之" in rest and not DOCUMENT_RE.search(rest))
    return says is True and kind == "has" and "之" in rest and between is not None and bool(_USED_FOR_RE.fullmatch(between))


_INSTEAD_OF_RE = re.compile("而[非無未不]")  # 「嬰兒推車而非寵物推車」 is two names and a verb
_DENIED_AGAIN_RE = re.compile(r"\s?(?:未(?!來)|不(?![銹鏽織透斷同])|無法|沒有)")  # 「並非(未對各電芯量測溫度)」


# 「不同處有二：其一，X；其二，Y。」, 「差異如下：(1)X；(2)Y。」: whatever is listed there the document lacks.
_LISTS_DIFFERENCES_RE = re.compile(
    r"(?:差[異別]|區別|不同|相異)(?:之處|[處點者])?(?:[計共]?有[一二三四五兩數\d]{1,2}[項點處者]?|如下|[僅只]?在於|[計有包]?[括含]|為)?\s?[：:]"
)
_ITEM = r"(?:其[一二三四五次]|\(?[一二三四五六\d]{1,2}\s?[).、．]|[①-⑨])"
_AN_ITEM_RE = re.compile(rf"\s*{_ITEM}\s*")
_ANSWERS_RE = re.compile(r"\s*(?:惟|然|但|卻|仍|而此|此[等一二]?|該等|上述|前述|[兩二]者)")


def _without_frames(window: str) -> str:
    """Without 「除 X 外」, 「請求項 1 所界定之」 and what a document says of the art before it."""
    return _THE_ART_BEFORE_IT_RE.sub(_blank, _CLAIMED_RE.sub(_blank, _ALL_BUT_RE.sub(_blank, window)))


def _without_its_verbs(text: str, window: str, feature: str) -> str:
    """「與請求項 1「實質上不含砷」相符」: 「不含」 is part of a name there, as it is wherever the words
    are the feature's own. Only a verb the feature begins with is the sentence's: 「未設有卡榫」."""
    names = [m.span("words") for m in _WORDS_OF_A_CLAIM_RE.finditer(window)]
    if feature and not _INSTEAD_OF_RE.search(feature):
        begins = _VERBS.match(feature)
        behind = begins.end() if begins else 0
        names += [(m.start() + behind, m.end()) for m in re.finditer(re.escape(feature), text)]
    for start, end in names:
        text = text[:start] + "·" * (end - start) + text[end:]
    return text


def read(window: str, feature: str = "", in_a_list: bool = False) -> list[Statement]:
    """The sentence, or the part of it about one document, cut at its verbs. ``in_a_list``: it goes
    on with the differences listed in the sentence before."""
    out = [Statement(m.span("left"), False, m.start(), True) for m in _ALL_BUT_RE.finditer(window)]
    text = _without_frames(window)
    spoken = _without_its_verbs(text, window, feature)

    def add(start: int, end: int, has: bool, verb: int, beside: bool, back: bool) -> None:
        if not points_back(text[start:end]):
            out.append(Statement((start, end), has, verb, beside))
        elif (this := _POINTS_BACK_RE.search(text, start, end)) or back:
            if not (has or this) and out and out[-1].verb in only_told:
                out.pop()  # 「扣合狀態之無線回報，則屬例外」: the clause before says only what this one is about
            claim = _A_CLAIM_RE.search(window, start, end)
            out.append(Statement((verb, verb), has, verb, beside, this[0] if this else "", claim[1] if claim else ""))

    only_told: set[int] = set()  # where a clause without a verb or a document begins, until the next one
    listed = _LISTS_DIFFERENCES_RE.search(text)
    listed_from = 0 if in_a_list else listed.end() if listed else len(text)
    says: bool | None = None  # what the verb before says, as long as its list goes on
    theirs = supposed = False
    clauses = _about_the_document(text)
    for clause in clauses:
        if clause.start() >= listed_from and not DOCUMENT_RE.search(clause[0]):
            if _ANSWERS_RE.match(clause[0]):
                listed_from = len(text)
            else:
                says = None
                if not _AN_ITEM_RE.fullmatch(clause[0]):
                    out.append(Statement(clause.span(), False, clause.start(), True))
                continue
        if clause is not clauses[-1] and _TURNS_TO_RE.match(clause[0]) and not _SAYS_ALL_RE.search(window, *clause.span()):
            says = None
            continue
        goes_on = _GOES_ON_RE.match(clause[0])
        its_own = _NEW_CLAUSE_RE.match(clause[0]) or DOCUMENT_RE.search(clause[0]) or re.search(WHERE, clause[0])
        unsure = (says is False or theirs) and not goes_on and not its_own
        theirs = _somebody_elses(window[slice(*clause.span())])
        # … with what goes on behind a comma: 「倘引證 1 備有一端固定於握把，另一端連接傘骨之拉繩，當可…」
        begins_anew = _THEN_RE.match(clause[0]) or _NEW_CLAUSE_RE.match(clause[0]) or DOCUMENT_RE.search(clause[0])
        supposed = bool(_SUPPOSES_RE.match(clause[0]) or (supposed and not begins_anew))
        if supposed:
            says = None
            continue
        compares = _COMPARES_RE.match(clause[0])
        if theirs or compares or (says is False and not goes_on) or _BUT_NOT_RE.match(clause[0]):
            says = None
        so_far = len(out)
        at, verb, beside, back = clause.start(), clause.start(), False, False
        speaks_of = _SPEAKS_OF_RE.match(spoken, *clause.span())
        behind: int | None = None  # the end of the verb before, in this clause
        its_part = clause.start()  # from here on it is the document that is spoken of
        denied = twice = False  # 「並非未揭示」, 「難謂引證 1 未揭示」
        verbs = list(_VERBS.finditer(spoken, *clause.span()))
        said_before = max((m.start() for m in verbs if m.lastgroup in _BEFORE), default=-1)
        for m in verbs:
            kind = m.lastgroup
            if (kind in _IN_PASSING and says is not None) or (speaks_of and m.start() < speaks_of.end()):
                continue
            if (theirs and kind != "differs" and says is None) or (compares and kind not in (*_BEFORE, "differs")):
                continue
            anew = m[0].startswith("而") or _ANEW_RE.search(text, max(clause.start(), m.start() - 6, behind or 0), m.start())
            between = None if behind is None else text[behind : m.start()]
            rest = text[m.end() : min(clause.end(), m.end() + _NEAR)]
            if not anew and _describes(kind, says, between, rest):
                continue
            # 「，並具有彈簧之滑套則未提及」: the verb before is part of what it speaks of.
            topic = says is True and bool(between) and kind == "lacks" and points_back(rest) and not anew
            if kind in ("lacks", "does_not"):
                if denied and points_back(text[at : m.start()]) and not re.search("[、及或且並亦也]", text[at : m.end()]):
                    twice = True
                    break
                if _DENIED_AGAIN_RE.match(rest):
                    twice = True
                    break
                denied = True
            if kind in _BEFORE:
                named = not points_back(text[at : m.start()])
                add(at, m.start(), _BEFORE[kind], m.start(), True, kind != "both")
                if named and _PASSIVE_RE.match(text, at):  # 「則為引證 3 之藍牙單元所揭露」, of what stands before
                    out.append(Statement((m.start(), m.start()), _BEFORE[kind], m.start(), True))
                says, beside, back = (True, True, not named) if kind == "both" else (says or None, False, False)
            else:
                if (says is not None and not topic) or m[0] == "而非":  # 「將氣閥設於腳端而非頭端」
                    add(at, m.start(), says is not False, verb, beside, False)
                # 「引證 2 述及，…」 is about to say it, 「該 X，引證 2 已揭示之。」 has said it.
                says, beside, back = _AFTER[kind], True, kind == "lacks" or (kind == "has" and clause is clauses[-1])
                if kind == "differs" and _OF_A_DOCUMENT_RE.match(rest):  # 「差異在於引證 1 設有 X」, 「不同於引證 2 之 X」
                    says, its_part = None, m.end()
            verb, behind = m.start(), m.end()
            # 「圓盤中央設有穿孔」 is said as a whole, and so is 「顯示溫度之螢幕(為引證 1 所無)」.
            if kind != "holds" and not (kind == "has" and "之" in text[m.end() : max(said_before, 0)]):
                at = m.end()
        if twice:
            says = None
            continue
        only_named = behind is None and not goes_on and not DOCUMENT_RE.search(clause[0]) and _is_a_topic(window, clause.span())
        if says is not None:
            if not (says and only_named):
                add(at, clause.end(), says, verb, beside, back)
        elif at == its_part and not (theirs or only_named or compares or _NOT_PLAIN_RE.search(text, at, clause.end())):
            add(at, clause.end(), True, at, False, False)  # 「引證 1 以彈簧復位」
            if not DOCUMENT_RE.search(clause[0]):
                only_told.add(at)
        if unsure:  # but 「…，並無差異」 is said of what stands before
            out[so_far:] = [s for s in out[so_far:] if not s.has or s.words[0] == s.words[1]]
    return out


# 「引證 1 雖未明載 X，惟由第 3 圖可知…」: not in so many words, and perhaps there all the same. 「…，惟僅為簡單
# 變更」 leaves it at the difference.
_NOT_IN_SO_MANY_WORDS_RE = re.compile(
    r"(?:未|沒有|無)[^，,。；;]{0,6}?(?:明[載示文確白言]|直接|文字|具體|逐[字一])[^。；;]{0,120}?[，,]\s?(?P<but>(?:惟|但|然|卻|仍|實則|其實)[^。；;]*)"
)


def _perhaps_there_all_the_same(window: str) -> bool:
    m = _NOT_IN_SO_MANY_WORDS_RE.search(_quotes_whole(window))
    return bool(m) and not _ASSERTED_RE.search(m["but"])


def takes_it_back(sentence: str) -> bool:
    """「雖未…，惟…」: the end of the sentence counts."""
    return bool(_ALTHOUGH_RE.search(sentence))


_DIFFERS_RE = re.compile("(?:有所)?不同|[未不]盡?相同|相異|有[別間]|迥異|大異其趣|名同實異")


# Where no verb of disclosure stands and the clause does not name the document, what it begins with is only its
# topic: 「…；雙端面機械軸封之具體構造，仍屬留白」. Behind a word that describes it is there, and so is what goes on
# with the document or is called its own: 「…，並以拉鍊開合」, 「…，其內膽為真空雙層」.
_DESCRIBES_IT_RE = re.compile(
    "[為係是有以用採具含設裝配附置埋嵌縫貼塗覆填加混施開鑽穿套掛接連繞包帶把將藉由使]|透過|其(?![他餘次一二三])|^[並且亦也又復]|[並且亦也又即均皆已]$"
)


# 「顯示溫度之螢幕仍屬留白」 begins with its topic as well, though that has a verb of its own; 「設有具卡榫之握把」 and
# 「設有具卡榫之握把以供握持」 say that it is there.
_HEAD_RE = re.compile(r"\s?[而惟但然又故]?(?P<as_for>至於?|關於|對於|就)?\s?(?:可供?|能|得|[用供]以|供)?\s?")
_PART_OF_THE_NAME_RE = re.compile(
    r"(?![以由將把其為係是並且亦也藉使即同屬落]|透過|符合|滿足|相當|等同)[^，,。；;]{1,24}[之的]\s?"
)
_ITS_NUMBER = r"(?:\s?\d{1,4}[a-zA-Z]?(?![\d.%]))?(?:\s?[（(][^）)]*[）)])?"  # 「弧形齒板 31（圖 2）」
_GOES_ON_TO_SAY_RE = re.compile(rf"{_ITS_NUMBER}\s?[^\s，,。；;、）)（(\d以用供俾而及與和並且或]")


def _is_only_the_topic(feature: str, clause: str, verb: int | None) -> bool:
    """``verb``: where a verb of disclosure stands in the clause."""
    clause, name = fold(clause), fold(feature)
    name = name if name in clause else name.rsplit("之", 1)[-1]
    at, head = max(clause.find(name), 0), _HEAD_RE.match(clause)
    if DOCUMENT_RE.search(clause) or (verb is not None and verb != head.end()):
        return False
    its_own = at <= head.end() or _PART_OF_THE_NAME_RE.fullmatch(clause, head.end(), at)
    if its_own and (head["as_for"] or _GOES_ON_TO_SAY_RE.match(clause, at + len(name))):
        return True
    return verb is None and not _DESCRIBES_IT_RE.search(clause[:at])


def said_of(feature: str, window: str, topic: Topic, in_a_list: bool = False) -> bool | None:
    """True: the document has it. False: it lacks it. None: the sentence does not say."""
    found, denied, differs = [], [], 0
    for s in read(window, feature, in_a_list):
        words = window[slice(*s.words)]
        if words and not s.has:
            denied.append((s.verb, _pairs(words)))
        elif not s.has and _DIFFERS_RE.match(window, s.verb):
            differs = s.verb
        before = "" if words else topic(s.verb, s.this)
        if s.claim and (claims := _A_CLAIM_RE.findall(before)) and s.claim not in claims:
            continue
        if named := names(feature, words or before, s.has):
            clause = max(window.rfind(c, 0, s.verb) + 1 for c in "，,")
            verb = s.verb - clause if s.beside else None
            only_named = s.has and words and _is_only_the_topic(feature, window[clause : s.words[1]], verb)
            found.append((named if words else 1, None if only_named else s.has, s.verb))
    best = max((named for named, _has, _verb in found), default=0)
    says = [has for named, has, _verb in found if named == best]
    if None in says and True not in says:  # named as a topic: nobody knows what is said of it
        return None
    says = [has for has in says if has is not None]
    if not says or (len(set(says)) > 1 and not takes_it_back(window)):
        return None
    if says[-1]:
        name = fold(feature)
        verbs = {verb for named, _has, verb in found if named == best}
        taken_back = max(verbs) if takes_it_back(window) else 0  # 「雖未敘明 X，惟 X 即屬隱含」: what was denied up to there
        rest = _pairs(name) - _pairs(name[-best:]) if 1 < best < len(name) else set()  # what the sentence leaves out of it
        if any(verb > taken_back and pairs & rest for verb, pairs in denied) or a_no_is_left(feature, window, verbs):
            return None
        # 「僅有單一夾套之槽體，顯然不同」 names no more than the 「槽體」 of 「具有二溫控區之槽體」.
        if rest and differs > taken_back:
            return None
        return None if is_set_against(name, fold(window), verbs) else True
    return None if _perhaps_there_all_the_same(window) else False


def common_knowledge(sentence: str) -> list[tuple[Span, str]]:
    """The clauses that call something common knowledge without a document, and what stands
    in them before those words."""
    clauses = [c for c in _clauses(sentence) if _is_asserted(c[0])]
    return [(c.span(), c[0][: _ASSERTED_RE.search(c[0]).start()]) for c in clauses]


def is_called_common(feature: str, sentence: str, topic: Topic) -> bool:
    """The sentence calls this feature common knowledge."""
    for (start, end), _before in common_knowledge(sentence):
        words = sentence[start:end]
        if names(feature, words, None):
            return True
        # 「…於探針外圍設置防濺罩，係慣用手法」, 「此僅為簡單變更」: said of what stands before.
        this = _POINTS_BACK_RE.search(words)
        if this or _OF_THE_CLAUSE_BEFORE_RE.match(words):
            if names(feature, topic(start, this[0] if this else ""), None):
                return True
    return False


# --- Which words are about which document -------------------------------------------

_HARD_TO_SAY_RE = re.compile(rf"{_HARD_TO}(?:推?認|謂)[^，,。；;]{{2,44}}[，,]$")  # 「難認 X，Y 已為引證 1 所揭露」
_ALL_BUT_BEFORE_RE = re.compile(r"除[^，,。；;]{1,42}外[，,]$")  # 「除 X 外，引證 1 …」 belongs to 引證 1
# 「引證 1 第 3 圖及引證 2 第 5 圖均已揭示…」: said of both.
_AND_THE_NEXT_RE = re.compile(
    rf"\s?之?(?:說明書)?\s?(?:{WHERE}|\([^()]{{0,80}}\))?\s?[、及與和或暨]\s?(?:於|在)?\s?"
)


# From here on a sentence says what somebody would do with the documents, not what is in them:
# 「…，通常知識者有動機將引證 2 之 X 加設於引證 1」, 「將引證 2 之布片用於引證 1 之拉鍊，屬…」. 「引證 1 雖將氣閥
# 設於腳端」 is what it shows.
_STARTS = "(?:(?<=[，,：:；])|^)"
_WOULD_DO = (
    rf"{_STARTS}(?![^，,：:；將把]{{0,2}}(?:{DOCUMENT_RE.pattern})[^，,：:；將把之]{{0,4}}[將把])"
    r"(?:[^，,：:；]{0,4}|[^，,：:；]{0,24}?(?:通常知識者|動機|[輕容]易|[自當]可)[^，,：:；]{0,6}?)[將把][^，,：:；]{0,40}?"
    r"(?:[用裝設置施套加放植移併導納引][於到在至進入上]|移用|改[為用採以成]|換[成為用]|取代|替換|置換|變更為|調整為|加[裝設]|省[略去]|[去移刪]除)"
    # 「以磁扣取代引證 1 之魔鬼氈」, 「於引證 1 之握柄加設卡榫」, 「引證 1 之魔鬼氈改採磁扣」
    rf"|{_STARTS}[^，,：:；]{{1,44}}?(?:(?:取代|替換|置換|代替)[^，,：:；]{{0,4}}?|(?:[加增][設裝]|[應運套]用|移[植用]|[併加導納放置引]入|[加裝放][進到]|用(?=[於到在]))[於至到在]{{0,2}}\s?)(?:{DOCUMENT_RE.pattern})"
    rf"|{_STARTS}[^，,：:；於在]{{0,20}}(?<![載見露示])[於在]\s?(?:{DOCUMENT_RE.pattern})(?:(?!{_DISCLOSE})[^，,：:；]){{0,30}}?"
    r"(?:[加增添裝][設裝上加添置]|加[入進]|設置(?!有)|改[用採為以])"
    rf"|(?:{DOCUMENT_RE.pattern})\s?之(?:(?!{_DISCLOSE})[^，,：:；]){{1,20}}?(?:改[採用為以成]|換[成為用]|(?:替換|置換|變更|調整)為)"
)
_WOULD_DO_RE = re.compile(_WOULD_DO)
_HOW_EASY_RE = re.compile("輕易|容易|簡單|困難|通常知識|慣用|習[知用見]|常[見用]|不過|僅|動機|預期|可以想到")


def _is_only_an_idea(line: str, would: re.Match) -> bool:
    """「將布片用於引證 1 之拉鍊」, 「將卡榫設於握把，並無困難」. Not 「引證 1 揭示一種雨傘，將卡榫設於握把」."""
    clause = re.split("[，,：:；]", line[would.start() : would.start() + 4 * _NEAR], maxsplit=1)
    return bool(DOCUMENT_RE.search(clause[0]) or _HOW_EASY_RE.search("".join(clause)))


_PUTS_TOGETHER_RE = re.compile(rf"(?:(?<=[，,：:])|^)[^，,：:]*(?:通常知識者|動機|結合|組合|輕易)|{_WOULD_DO}")


# 「引證 2 達 2 秒後始釋放，已符合持續 1 秒以上之條件」, 「引證 1 之 1 秒落入請求項 4 之 0.5 至 2 秒」: from here on the
# figures are what the claim asks for. Not in 「僅能在 20 度至 50 度之間調整」, which the document says of itself.
_HELD_AGAINST_RE = re.compile(
    r"符合|滿足|落入|(?:[已亦也均皆仍正恰]|同樣|完全|分別|顯然)(?:落[在於]|[屬介位]於?|在於?)|請求項\s?\d|本案|系爭"
)
# 「已揭示請求項 3 之 30 度夾角」, 「與請求項 3 之 30 度相同」: the document has them as well.
_HAS_THEM_TOO_RE = re.compile(rf"(?:{_DISCLOSE}|{_HOLD}|相當於|等同於?|對應於?|[即為如同])[^\d，,]{{0,6}}$")
_JUST_THE_SAME_RE = re.compile(r"(?<!不)(?<!不盡)(?:相同|一致|無異|相符|吻合)")
_ITS_OWN_CLAIM_RE = re.compile(rf"(?P<its>{DOCUMENT_RE.pattern})\s?之?\s?(?:請求項|申請專利範圍)\s?第?\s?\d{{1,3}}\s?項?")


_COMPARED_RE = re.compile(r"\s?(?:相[較比互]|比較|之間?相[較比])")
_UNLIKE_RE = re.compile(r"(?:未|不|無法|沒有)能?(?:如同?|像)\s?$")


def _without_the_yardstick(line: str, mentions: list) -> list:
    """The documents a sentence names, without one that another is only held against: 「引證 1 與引證 2
    相較，僅缺少 X」, 「引證 2 並未如引證 1 般設有 X」."""
    out = []
    for a, b, documents in mentions:
        if len(documents) == 2 and _COMPARED_RE.match(line, b):
            documents = documents_in(re.split("[與和及跟]", line[a:b])[0]) or documents
        if not out or not _UNLIKE_RE.search(line, max(0, a - 8), a):
            out.append((a, b, documents))
    return out


class Passage:
    """The sentences of one point, and which words of each are about which document."""

    def __init__(self, lines: list[str], heading: str = ""):
        self.lines = lines  # ``flat``
        # The examiner's own words, at the same positions.
        self.own = examiners_own("\n".join(lines)).split("\n")
        # Without 「引證 1」 in it, the publication numbers are counted.
        numbered = any(document_mentions(line) for line in lines)
        self.names = [] if numbered else publications_in("\n".join([heading, *lines]))
        self.mentions = [_without_the_yardstick(line, document_mentions(line, self.names)) for line in self.own]
        # For a sentence that names none: the documents named last before it.
        above = documents_in(heading)
        last = above if len(above) == 1 else set()
        self._ideas: dict[int, list[Span]] = {}
        self.goes_on_listing: list[bool] = []  # the differences the sentence before began to list
        listing = False
        for line in self.own:
            self.goes_on_listing.append(listing and bool(_AN_ITEM_RE.match(line)))
            listing = self.goes_on_listing[-1] or bool(_LISTS_DIFFERENCES_RE.search(line))
        self._last_named = []
        for mentions in self.mentions:
            self._last_named.append(last)
            last = mentions[-1][2] if mentions else last

    def documents(self, n: int) -> list[int]:
        return sorted({d for _a, _b, ds in self.mentions[n] for d in ds} or self._last_named[n])

    def windows(self, n: int, document: int) -> list[Span]:
        """Where sentence ``n`` speaks about ``document``: from the clause that names it to
        the one that names another."""
        line, mentions = _quotes_whole(self.own[n]), self.mentions[n]
        if not mentions:
            goes_on = self._carries_on(n) and document in self._last_named[n]
            return [(0, len(line))] if goes_on else []
        # 「引證 1 第 3 圖及引證 2 第 5 圖均…」 names them together.
        with_next = [
            bool(_AND_THE_NEXT_RE.fullmatch(line, a[1], b[0])) for a, b in zip(mentions, mentions[1:], strict=False)
        ]
        out: list[Span] = []
        for i, (_start, _end, documents) in enumerate(mentions):
            if document not in documents or (i and document in mentions[i - 1][2]):
                continue
            first = last = i
            while first and with_next[first - 1]:
                first -= 1
            while last < len(with_next) and with_next[last]:
                last += 1
            before = mentions[first - 1][1] if first else 0
            begin = max(line.rfind(c, before, mentions[first][0]) + 1 for c in "，,") or before
            if first and line.startswith("、", mentions[first][0] - 1):  # 「引證 1 未落入、引證 2 落入該範圍」
                begin = mentions[first][0]
            if m := _ALL_BUT_BEFORE_RE.search(line[before:begin]) or _HARD_TO_SAY_RE.search(line[before:begin]):
                begin = before + m.start()
            start = mentions[last][0]
            other = next((a for a, _b, ds in mentions[last + 1 :] if document not in ds), None)
            stop = len(line)
            if other is not None:
                stop = max(line.rfind(c, start, other) for c in "，,")
                stop = other if stop < 0 else stop
            out.append((begin, stop))
        return out

    def _carries_on(self, n: int) -> bool:
        """The sentence names no document and goes on about the last one named, rather
        than saying what the claim contains, what the applicant says or what everybody knows."""
        rest = re.sub(r"(?:相當|對應|等同)於?[^，,。；;]*|[與和]請求項\s?\d+", "", self.own[n])
        about_the_claim = re.search(r"請求項\s?\d|本案說明書|申請人|申復", rest)
        return bool(rest.strip()) and not about_the_claim and not common_knowledge(self.own[n])

    def topic(self, n: int, upto: int, this: str) -> str:
        """What 「並未揭露」 and ``this`` (「該技術特徵」) can point back to: the words before them in
        the sentence. Where these name nothing, or ``this`` is said, also the sentences before
        it, up to the one that names a claim."""
        text = self.own[n][:upto]
        if this in ("前者", "後者"):
            clauses = [c for c in re.split("[，,：:]", text) if not points_back(c)]
            two = [c for c in clauses if not DOCUMENT_RE.search(c)]
            if two and len(both := re.split(r"(?<=」)\s?[、及與和]\s?(?=「)", two[-1])) == 2:
                two = both
            return "，".join(two[-1:] if this == "後者" else two[:-1])
        if not this and not points_back(text):
            return text
        for before in reversed(self.own[max(0, n - 3) : n]):
            if re.search(r"請求項\s?\d", text):
                break
            text = before + text
        return text

    def said(self, feature: str, n: int, window: Span) -> bool | None:
        """What this stretch of sentence ``n`` says of the feature, up to what somebody would make of the
        document: 「將引證 1 之魔鬼氈改為磁扣」 does not say it has one."""
        start, stop = window
        line = self.own[n]
        of_one = re.compile(rf"[前後]者(?:(?![前後]者|[皆均俱]|請求項|本案)[^。；;])*?{re.escape(feature.rsplit('之', 1)[-1])}")
        if of_one.search(line, start, stop) and len(set(DOCUMENT_RE.findall(line[start:stop]))) > 1:
            return None  # 「引證 1 與引證 2 均纏有吸汗帶，差別在於後者另設有 X，前者則無」
        if n not in self._ideas:
            self._ideas[n] = [m.span() for m in _WOULD_DO_RE.finditer(line) if _is_only_an_idea(line, m)]
        would = min(stop, next((a for a, b in self._ideas[n] if start < b), stop))
        if start < would:
            says = said_of(
                feature, line[start:would], lambda at, this: self.topic(n, start + at, this), self.goes_on_listing[n]
            )
            if says is not None:
                return says
        # 「以引證 2 之布片取代…」: what is called its own it has.
        its = re.compile(rf"\s?之[^，,。；;、及與和或未無不缺非沒引請加增改換設裝代]{{0,6}}?{re.escape(feature)}")
        called = any(start <= a < stop and its.match(line, b) for a, b, _documents in self.mentions[n])
        return True if would < stop and called else None

    def calls_its(self, feature: str) -> set[int]:
        """The documents it is named as part of: 「引證 1 之配方」."""
        its = re.compile(rf"\s?(?:之[^，,。；;、及與和或未無不缺非沒引請]{{0,6}}?)?{re.escape(feature)}")
        named = zip(self.own, self.mentions, strict=True)
        return {d for line, mentions in named for _start, end, ds in mentions if its.match(line, end) for d in ds}

    def about(self, document: int) -> str:
        """All that is said about it."""
        return "\n".join(line[slice(*w)] for n, line in enumerate(self.own) for w in self.windows(n, document))

    def figures_of(self, document: int) -> set[tuple[float, str]]:
        """The figures given for it, without those of the claim it is held against."""
        out: set[tuple[float, str]] = set()
        for clause in re.split(r"[，。；;：:\n]|,(?!\d{3}(?!\d))", self.about(document)):  # 「15,000 公厘」
            clause = _ITS_OWN_CLAIM_RE.sub(lambda m: m["its"], clause)
            same = max((m.start() for m in _JUST_THE_SAME_RE.finditer(clause)), default=-1)
            held = (m for m in _HELD_AGAINST_RE.finditer(clause) if same < m.end())
            ends = (m.start() for m in held if not _HAS_THEM_TOO_RE.search(clause, max(0, m.start() - 20), m.start()))
            out |= figures_in(clause[: next(ends, len(clause))])
        return out

    def who_has(self, feature: str) -> dict[int, set[bool]]:
        """For every document it is said of: that the document has it (True), that it lacks it (False)."""
        out: dict[int, set[bool]] = {}
        for n, line in enumerate(self.own):
            ends = m.start() if (m := _PUTS_TOGETHER_RE.search(line)) else len(line)
            for document in self.documents(n):
                windows = [(a, min(b, ends)) for a, b in self.windows(n, document) if a < ends]
                says = {self.said(feature, n, w) for w in windows} - {None}
                if says:
                    out.setdefault(document, set()).update(says)
        return out
