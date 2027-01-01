# PatentMind

看懂智慧局的審查意見通知函。AI 寫的每一句白話，下面都附原文；沒通過查證的，不顯示。

**[▶ 在瀏覽器試用](https://washyu0826.github.io/patent-oa-assistant/)**　通知函是虛構的，回答是真的模型寫好、事先錄下來的。不用註冊，也不用安裝。

[English](README.en.md) ｜ [量測](docs/evaluation/README.md) ｜ [產品計畫](docs/PRODUCTION_PLAN.md) ｜ [Apache-2.0](LICENSE)

![左邊是白話說明和期限，右邊是通知函原文，引用的地方都標了出來](docs/images/letter.png)

自己申請專利的人，會收到智慧局的「審查意見通知函」（Office Action，簡稱 OA），要在期限內回覆。通知函是寫給專業的人看的。PatentMind 讀完，告訴申請人三件事：

- **說了什麼**：審查委員的每一點意見，一句白話，加上原文。
- **哪一天以前要回**：期限，和算出來的每一步。
- **從哪裡開始回**：一張對照表，寫出審查委員說哪些特徵引證已經有、承認哪些沒有；還有可以打電話問的問題、回覆怎麼送。理由由申請人自己寫。

發明還沒公開，所以整套在自己的電腦上跑，模型也是（Gemma 4 12B，一張 RTX 3060）。

## 怎麼確定 AI 沒有亂講

模型讀得懂通知函，但也會編。所以分工是：**事實由程式讀，模型只負責換句話說，能不能顯示由程式決定。**

```mermaid
flowchart LR
  N[通知函] --> M[遮住姓名、<br/>地址、電話]
  M --> R[程式讀事實<br/>期限、請求項、法條、文獻]
  R -- 0.1 秒 --> P[畫面]
  R --> L[模型寫白話<br/>指出根據哪一段]
  L --> C{程式查證}
  C -- 原文由程式剪下 --> S{只看那一段<br/>再讀一遍}
  S -- 通過 --> P
  C -- 不符 --> X[移除，並說明原因]
  S -- 不符 --> X
  X --> P
```

| 會錯在哪 | 怎麼擋 | 量到的結果 |
|---|---|---|
| 編出通知函裡沒有的事 | 請求項、文獻、數字逐一核對；法條由規則讀，不問模型；原文由程式剪，模型改不了 | 考題裡故意改錯事實的 22,082 句全部擋下，沒改過的 731 句全部留下 |
| 事實都對，意思講反 | 規則看是哪一份文件有、哪一份沒有；同一個模型再拿那一段原文讀一遍，只能刪，不能加 | 沒看過的通知函上，講反的 208 句擋下 201 句，講對的 208 句誤刪 15 句 |
| 漏讀了幾項請求項 | 數一數：湊不滿通知函寫的總數，就說哪幾項沒讀到 | 第一次讀錯的 7 份，指得出 6 份 |
| 對照表把「沒有」寫成「有」 | 看那一句的動詞：說的是哪一份文件，有還是沒有。旁邊還有一個否定字沒讀懂，或只是提到名稱，就只給原文，不猜 | 別的 AI 專挑難的寫法編了 414 處「沒有」。第一次遇到時，規則讀反 29 處，模型 0 處；兩邊都讀反才會寫錯，所以畫面上 0 處。最弱的是一個否定字都不用的寫法（「X 猶待後人補足」）：62 處，規則讀反 8 處，模型 4 處，畫面上 1 處 |
| 期限算錯 | 通知函上印的期間優先，假日查官方行事曆 | 和法條的算法比對 2,004 筆、和官方寫出來的 35 個末日比對，全部相同 |
| 模型沒有回答 | 直接說沒有回答，不用範本頂替 | 把模型停掉的演練：0.08 秒有期限和原文，白話是空的 |

### 遇到沒看過的通知函

規則先鎖定，再請沒看過規則的 AI 代理出題，每一批只量一次，量完才打開看錯在哪，改完換下一批。表上都是打開以前的成績。

| 整份全對的份數 | 第一批 | 第二批 | 第三批 | 第四批 |
|---|---|---|---|---|
| 被質疑的是哪幾項 | 4／8 | 7／8 | 9／10 | 9／10 |
| 每一項是為了哪個理由 | 3／8 | 4／8 | 3／10 | 4／10 |

模型為沒看過的文字寫的 440 句白話，19 句意思是錯的（4%，由另一個 AI 逐句讀，不是人）。

每個數字怎麼量的、不代表什麼，寫在[量測](docs/evaluation/README.md)。

## 怎麼確定改版不會變差、出事救得回來

- **改提示詞要先考試。** 108 份虛構的通知函、75 段真實的審查用語、24 項錯誤率。模型的回答存成檔案，自動測試每次重算；改了沒有重考就過不了。[考試的程式](scripts/quality_gate.py)
- **攻擊清單就是測試。** 108 個，`python -m pytest -m attack`。[威脅模型](docs/THREAT_MODEL.md)
- **備份要能還原才算數。** 每晚備份完就還原一次讀讀看。整台主機換掉的演練：還原 0.7 秒，登入得了，稽核紀錄接得起來。[紀錄](docs/evaluation/rehearsal_disk_2027-01-01.json)
- **壞了會有人知道。** 模型停掉的演練：4 分 37 秒後寄出電子郵件。[紀錄](docs/evaluation/rehearsal_model_2027-01-01.json)
- **一張 RTX 3060 的實際速度。** 8 個人一直同時用，一小時讀 904 份短的，第一句白話等 25 秒；一個人用，第一句 3.3 秒，18 項請求項的長通知函 54 秒讀完。12 月 31 日的版本是 447 份、40 秒、5.5 秒、99 秒，[怎麼變快的](docs/reports/CASE_STUDY_latency_2027-01.md)

## 還沒有證明的

- 還沒有用整份真實的通知函量過。真實的只有從公開判決抄出來的 75 段。
- 沒看過的寫法，還是常常把請求項放到別的理由下面（上面那張表的第二列）。
- 讀者讀不讀得懂，還沒有找真人試過。[做法和標準](docs/READER_TEST.md)先訂好了。
- 期限規則沒有經過專利師覆核。
- 給一個單位共用的那一套（[`compose.onehost.yml`](compose.onehost.yml)）還沒有在真的 Linux 主機上裝過。

## 在自己的電腦上跑

需要 Python 3.13、Node 24。

```bash
# 先看畫面：固定的範本回答，不用模型，也不用金鑰
bash scripts/start_demo.sh            # http://localhost:5173

# 真的讀：先裝 Ollama，再下載模型（7.2 GB，建議 12 GB 顯示卡）
ollama pull gemma4:12b-it-qat
LLM_MODE=local LLM_MODEL_LOCAL=gemma4:12b-it-qat bash scripts/start_demo.sh

# 測試（.venv 是上面的指令第一次執行時建的）
source .venv/bin/activate             # Windows 的 Git Bash：source .venv/Scripts/activate
pip install -r requirements-dev.txt
python -m pytest
cd frontend && npm run lint && npm run test:unit && npx playwright test
```

沒有顯示卡可以改用 `gemma4:e2b-it-qat`，說明會比較粗。

## 系統

```mermaid
flowchart LR
  B[瀏覽器<br/>React] --> G[閘道 FastAPI<br/>登入、權限、遮蔽、稽核]
  G --> E[AI 引擎 FastAPI<br/>規則、查證、期限]
  E --> O[(本機模型<br/>Ollama)]
  G --> D[(稽核鏈<br/>SQLite／Postgres)]
```

三條規則由測試守住：閘道不直接呼叫模型；先遮蔽才交給模型；每個請求寫一筆稽核，竄改可被偵測。

| 想看什麼 | 在哪裡 |
|---|---|
| 讀出每一點意見、針對哪幾項 | [`notice_text.py`](backend/ai_engine/notice_text.py) |
| 查證一句白話 | [`source_check.py`](backend/ai_engine/source_check.py)（試用網頁跑的就是這個檔案） |
| 讀出審查委員說「有」還是「沒有」 | [`statements.py`](backend/ai_engine/statements.py)、[`compare.py`](backend/ai_engine/compare.py) |
| 期限 | [`deadline.py`](backend/ai_engine/deadline.py)、[`tw_notice.py`](backend/ai_engine/tw_notice.py) |
| 提示詞 | [`prompts/`](backend/ai_engine/prompts) |
| 量測的程式 | [`scripts/eval_*.py`](scripts) |
| 出過的錯和怎麼修的 | [`docs/reports/`](docs/reports) |
| 給一個人用的 Windows 免安裝包 | [`packaging/README.md`](packaging/README.md) |
| 裝在一台主機上給一個單位用 | [`ops/README.md`](ops/README.md) |
| 規定、同類產品和研究的出處 | [`docs/SOURCES.md`](docs/SOURCES.md) |

## 較早的版本

2026 年 4 月到 10 月，先做的是給專利師的擬稿工具：檢索前案、起草申復書、逐句簽核。那一版已經凍結，程式和測試都還在，說明在 [`docs/ATTORNEY_VERSION.md`](docs/ATTORNEY_VERSION.md)。

## 授權

[Apache License 2.0](LICENSE)。安全問題請看 [SECURITY.md](SECURITY.md)，參與請看 [CONTRIBUTING.md](CONTRIBUTING.md)。

`data/` 裡的案件和通知函全部是虛構的，不是智慧財產局的文件；只有 [`real_wording.json`](data/eval/real_wording.json) 是從公開判決抄出來的片段，每段附出處。請不要放進任何真實、未公開的案件或個人資料。
