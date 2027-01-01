# 資料與出處

2027-01-01 整理。每一頁都在這一天打開讀過，沒打開的不列。連結的文字改了或頁面不見了，用這個指令會知道：`python scripts/check_official_sources.py`（只檢查畫面上用到的官方連結，清單在 [`data/official_sources.json`](../data/official_sources.json)）。

標記：**新聞**＝官方頁面找不到，只有報導。**預印**＝還沒有經過同儕審查的論文。**廠商**＝寫的人在介紹自己的產品。**自算**＝用公布的數字算出來的。

## 1. 為什麼做這個題目

| 事實 | 出處 | 怎麼用 |
|---|---|---|
| 2025 年智慧局審結 46,275 件發明，發出 43,775 件第一次的審查意見通知。審結的案子裡 19.8% 核駁 | [2025 年報英文版，頁 19–20](https://www.tipo.gov.tw/wSite/public/Attachment/007/f1781659867761.pdf) | 大部分申請發明的人都會收到一份 |
| 從申請實體審查到第一次通知平均 8.0 個月，到審結 13.8 個月 | 同上，頁 20 | 收到時常常已經忘了細節 |
| 2025 年本國的新申請案，個人占發明 1,639 件、新型 2,911 件、設計 780 件 | [智慧局 2026-02-26 新聞稿圖 3](https://www.tipo.gov.tw/wSite/public/Attachment/008/f1772068807972.pdf) | 主角是這些人 |
| 2025 年有 4,493 件新申請案沒有代理人（三種專利合計） | [智慧局統計](https://www.tipo.gov.tw/tw/tipo1/87-105811.html) | 一個工作天大約 18 件，一台主機就夠（[PRODUCTION_PLAN](PRODUCTION_PLAN.md)） |
| 自然人的發明案委任代理人的比例，從 2022 年的 81.1% 降到 2026 年 11 月的 63.9% | [北美智權報轉述局長談話](https://naipnews.naipo.com/76042/)（**新聞**） | 自己辦的人在變多。官方頁沒有這個數字，不放進畫面 |
| 美國：沒有律師的申請案 76.4% 最後放棄，有律師的 34.8%。第一次通知，沒有律師的 41% 有回，有律師的 86% | [Gaudry 2012，500 件](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0033141) | 卡在「看不懂、沒回」。只能說是美國的數字 |
| 美國隨機試驗：審查委員多解釋、主動約談，沒有代理人的核准率從 37% 提高，男性多 6.2、女性多 16.8 個百分點 | [工作論文](https://aeaweb.org/conference/2023/program/paper/znERHNeE)（**預印**） | 目前唯一有因果證據的幫助是「和審查委員講到話」，所以頁面有「打電話問」這一條 |

**找不到，所以不說：** 台灣沒有代理人的申請案有多少核准、放棄或逾期；所有發明案的核駁理由各占多少。

## 2. 官方規定，畫面上用到的

| 規定 | 出處 | 用在哪裡 |
|---|---|---|
| 國內申請案 2 個月，可以延長一次，加起來以 4 個月為原則；國外 3 個月和 6 個月 | [專利 Q&A 十二.28](https://www.tipo.gov.tw/wSite/public/Attachment/0/f1794380928695.pdf) | 期限、「時間不夠」 |
| 延長要在期間內申請，過了不受理 | [審查基準第一篇第十六章](https://www.tipo.gov.tw/wSite/public/Attachment/0/f1751852727537.pdf) | 同上 |
| 不回覆，就直接作成不予專利的審定 | [專利法第 46 條](https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=J0070007&flno=46) | 「不回覆會怎樣」 |
| 只要還有一點沒有克服，就可以核駁 | [審查基準第二篇第七章，頁 2-7-3](https://www.tipo.gov.tw/wSite/public/Attachment/0/f1751854552988.pdf) | 每一點都列出來，漏講的也標出來 |
| 過期才送的修正不算數 | 同上，頁 2-7-10 | 「修改請求項」 |
| 修正不能加進申請時沒寫過的內容 | [專利法第 43 條第 2 項](https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=J0070007&flno=43) | 同上，也是一種審查理由 |
| 請求項要明確、簡潔，而且要有說明書支持，都是第 26 條第 2 項。第 4 項只管寫法 | [專利法第 26 條](https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=J0070007&flno=26) | 理由的分類。我們原本把「支持」寫成第 4 項，寫考題的人發現的 |
| 一件申請只能放一個發明。幾個發明要放在一起，得有同一個以前沒有的技術特徵；不然可以刪掉，或分割成另一件，申請日不變 | [專利法第 33 條](https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=J0070007&flno=33)、[第 34 條](https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=J0070007&flno=34)、[施行細則第 27 條](https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=J0070008&flno=27) | 「單一性」這種理由的說明和回覆範本 |
| 收到最後通知，請求項只剩四種改法：刪除、減縮、改錯字、把不清楚的說清楚 | [專利法第 43 條第 4 項](https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=J0070007&flno=43)、[審查基準頁 2-7-5](https://www.tipo.gov.tw/wSite/public/Attachment/0/f1751854552988.pdf) | 最後通知的畫面。很少見，2025 年 55 件 |
| 打電話可以問看不懂的地方；不能代替書面，期限照算，也不會告訴你會不會准 | [電話溝通與面詢作業答客問](https://www.tipo.gov.tw/wSite/public/Attachment/0/f1744358884703.pdf) | 「打電話問審查委員」 |
| 面詢每次 1,000 元；再審查 7,000 元起，超過 10 項每項加 800 元 | [專利規費收費辦法第 2、8 條](https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=J0070012) | 「你可以怎麼做」 |
| 志工諮詢免費，教填表和怎麼辦，不幫忙寫 | [智慧局](https://www.tipo.gov.tw/tw/tipo1/93.html)、專利 Q&A 三.64 | 同上 |
| 郵局看郵戳，民間快遞看送到那天，網路看系統收到的時間 | 專利 Q&A 三.67、[施行細則第 5 條](https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=J0070008&flno=5) | 「寫好以後，怎麼送」 |
| e-mail 和傳真不收申復和修正 | [簡易事項清單](https://www.tipo.gov.tw/wSite/public/Attachment/0/f1744783051172.pdf) | 同上 |
| 修正要附劃線的和不劃線的各一份 | [施行細則第 36 條](https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=J0070008&flno=36) | 同上 |
| 申復書以後任何人都看得到；營業秘密要另做附件標明 | [115 年度業務座談會彙整表](https://www.tipo.gov.tw/wSite/public/Attachment/007/f1788329145703.pdf) | 同上 |

**官方沒有寫，所以畫面也不寫：** 申復「免費」（收費辦法沒有這一項，但沒有這句話）；延長一定會准；申復書要寫哪些段落。

## 3. 別人做了什麼

只用公開搜尋，打開頁面讀過。沒有登入，也沒有查應用程式商店、LINE 機器人和微信小程式。

**沒有找到**一個中文產品，會讀申請人自己的通知函、用白話解釋、再把每一句拿回通知函核對。這是「沒有找到」，不是「沒有人做」：柿子AI（中國）說服務個人發明人，它的網站沒有讀到內容。

| 最接近的 | 給誰 | 它做的 | 和這裡不同 |
|---|---|---|---|
| [TLPatent 的教學](https://www.tlpatent.com/post/%E5%B0%88%E5%88%A9%E5%B7%A5%E7%A8%8B%E5%B8%AB%E6%95%99%E4%BD%A0%E7%94%A8ai%E7%94%B3%E8%AB%8B%E5%B0%88%E5%88%A92)（台灣） | 發明人 | 教他把通知函上傳到聊天機器人，請它用白話講 | 沒有人核對答案，未公開的內容也離開了自己的電腦。這才是真正的對手 |
| [Floen](https://floen.ai/oa-patent/reader)（台灣，**廠商**） | 事務所 | 通知函、引證段落、圖並排，點引用就跳過去 | 它不解釋。**它看得到引證本身，這裡看不到** |
| [專利小智](https://www.tipo.gov.tw/tw/tipo1/799-99697.html)（智慧局，2026-11 起試辦） | 所有人 | 回答一般專利問題 | 公告沒有說它會讀個別案件 |
| [JPO お助けサイト](https://www.jpo.go.jp/system/basic/otasuke-n/tokkyo/kyozetsu/)（日本特許廳） | 沒有代理人的申請人 | 一份加註解的範例、每種理由一句白話、回覆範本 | 是固定的頁面，不讀自己的那一份 |
| [中国专利.skill](https://github.com/handsomestWei/patent-disclosure-skill)（中國，開源） | 研發人員 | 拆開通知書，寫出答覆草稿 | 它寫答覆；規則是寫給模型看的指示，不是程式 |
| [PatentPC 的上傳工具](https://patentpc.com/ai-tools/patent-office-action-esponse/)（美國，**廠商**） | 發明人、公司 | 上傳官方通知，得到分析 | 英文；自己寫明內容可能不保密，沒有說怎麼核對 |

## 4. 研究說了什麼，我們照著做了什麼

| 發現 | 出處 | 做了什麼 |
|---|---|---|
| 同一個模型看自己的答案，容易放行：錯的有 71.0% 被接受 | [2605.10850](https://arxiv.org/html/2605.10850)（**預印**，醫學影像） | 第二次閱讀只能刪、不能加，也不說它是獨立驗證。能用規則查的一律用規則 |
| 自己挑出來的錯，比真正發生的錯容易抓 | [2604.05623](https://arxiv.org/html/2604.05623v1)（**預印**） | 量測分開報：我們造的錯句、模型真的寫錯的句子 |
| 小模型分不清「誰對誰」講反：Gemma-3-12B 在 2,000 組中文換位句上 57.05%，亂猜是 50% | [2608.04904](https://arxiv.org/html/2608.04904)（**預印**） | 我們也量到了：第二次閱讀原本 45 句講反的只擋下 13 句。改成規則核對文件和特徵的關係、第二次閱讀逐件事比對以後，沒看過的 208 句擋下 201 句 |
| 模型判斷「漏了什麼」和丟銅板差不多 | [2608.31016](https://arxiv.org/pdf/2608.31016)（**預印**） | 漏掉的意見和請求項由程式數，不問模型 |
| 一次問一個特徵，比一次問全部好：F1 從 38.6 到 53.7 | [FiNE-Patents，SIGIR 2026](https://arxiv.org/pdf/2605.02392) | 一次只給模型一點意見，再按請求項切開 |
| 引用常常是事後補上的，最多 57% | [2412.18004](https://arxiv.org/pdf/2412.18004)（**預印**） | 用逐段遮蔽檢查模型是不是真的用了那一段（[evaluation](evaluation/README.md)） |
| 判斷有沒有新穎性，Gemma-3-12B 是 32.54，亂猜 32.33 | [PANORAMA，NeurIPS 2025](https://arxiv.org/html/2510.24774v1) | 不讓模型評論意見對不對，也不說勝算 |
| 簡化會漏掉風險和條件 | [npj Digital Medicine 2026](https://www.nature.com/articles/s41746-026-02591-9) | 期限和不回覆的後果由規則寫，不經過模型 |
| 讀的人說「很清楚」，不代表看懂了 | [2505.10409](https://arxiv.org/html/2505.10409)、[2505.01980](https://arxiv.org/pdf/2505.01980)（**預印**） | 試讀的題目每一題都有標準答案，不問滿不滿意，標準也先訂好（[READER_TEST](READER_TEST.md)，還沒有做過） |
| 同一份通知函裡的題目不是獨立的，誤差會被低估到三分之一 | [2411.00640](https://arxiv.org/pdf/2411.00640)（**預印**） | 先報幾份通知函有錯，再報幾句。8 份都沒錯，真正的錯誤率仍可能有 37%（**自算**，95%） |

## 5. 真的通知函長什麼樣子

| 來源 | 有什麼 | 用了什麼 |
|---|---|---|
| [智慧財產及商業法院的判決](https://judgment.judicial.gov.tw/)、智慧局出版的案例彙編 | 判決裡引用核駁理由的原文 | 抄出 75 段，去掉人名，每段附網址和案號：[`data/eval/real_wording.json`](../data/eval/real_wording.json)。著作權法第 9 條，公文和判決不受著作權保護 |
| [智慧局專利公開資訊查詢](https://tiponet.tipo.gov.tw/S092_OUT/2022/info) | 公開案的通知函、審定書和申復書，整份 | 還沒有用。網頁要人輸入檢核碼；[正式的介面](https://www.tipo.gov.tw/wSite/public/Attachment/0/f1745825024395.pdf)要申請帳號 |
| [PatentAgentBench](https://github.com/patsnap/PatentAgentBench) | 13 份中國的通知書、15 張中文的特徵對照表 | 沒有用。中國的法條、簡體字，授權限非商業 |

判決引用的是片段，寫法也經過機關的律師整理，不能代表整份通知函。讀完整的真實通知函，是下一步最該做的事：`python scripts/read_real_notices.py <資料夾>` 讓產品讀完一個資料夾，產生一頁讓人逐格判斷對錯，全部留在自己的電腦上。

## 6. 快要變的

- 電子送件軟體 2.9.0 版從 2027-01-04 起不能送件，要換 3.1.0（[公告](https://www.tipo.gov.tw/tw/tipo1/799-105844.html)）。
- 專利法修正草案 2026-11-18 在委員會審畢，還沒有三讀。內容主要是設計專利，沒有改回覆通知函的規定（[智慧局](https://www.tipo.gov.tw/tw/tipo1/890-99652.html)）。
- 審查基準第二篇第一章 2027-01-01 換新版：請求項寫商標或商品名稱，原則上不明確（[公告](https://www.tipo.gov.tw/tw/tipo1/890-105799.html)）。
- 2028 年的假日表公布以後，期限要更新：`python scripts/fetch_holidays.py`。
