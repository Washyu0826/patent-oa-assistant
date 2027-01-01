# CLAUDE.md — handoff to Claude Code

> 這份是給 Claude Code agent 看的接手文件。讀完這份就能繼續開發。
> 人類請看 `README.md`。
>
> **現在的產品是申請人端**（看懂智慧局的通知函，§3 第一張表）。專利師端（檢索、擬稿、Dify、digiRunner）
> 從 2026-12-31 起凍結：留著、跟著測試一起跑，但不加功能，說明在 `docs/ATTORNEY_VERSION.md`。
> 接下來做什麼、為什麼：`docs/PRODUCTION_PLAN.md`。以一個單位一台主機為標準，不做多家共用。
> 裝在主機上怎麼管：`ops/README.md`。防什麼、哪個測試守著：`docs/THREAT_MODEL.md`。

## 1. Repo overview (ground truth in 30 seconds)

```
patentmind-poc/
├── README.md（繁中，主要）/ README.en.md — overview for humans
├── HANDOFF.md            — session-by-session 開發史 (Day 1–15 + 2026-09-25 review branch)
├── docs/
│   ├── DECISIONS.md      — 20 reasoning Q&A 的最終決策表 (READ FIRST)
│   ├── QUESTIONS.md      — 20 題的詳細選項分析
│   ├── ARCHITECTURE.md   — 每個 Q 對應到哪份 code (READ SECOND)
│   ├── DELIVERY_RUNBOOK.md — 真 digiRunner + Dify 全 stack 起停手冊（雙語）
│   ├── PRODUCTION_PLAN.md — 接下來的順序和過關條件（先讀）
│   ├── THREAT_MODEL.md   — 防什麼、怎麼防；裡面的攻擊清單就是 `pytest -m attack`
│   ├── SOURCES.md        — 官方規定、同類產品、研究的出處；畫面上用到的連結在 `data/official_sources.json`
│   ├── ATTORNEY_VERSION.md — 凍結的專利師端
│   ├── evaluation/       — README 引用的每個量測結果；README.md 是總表
│   ├── PHASE3_MIGRATION.md — digiRunner/Dify 落地計畫（專利師端）
│   ├── observability/    — Q19 /metrics 說明 + Grafana wiring
│   └── (另有 SECURITY_AUDIT / UX / market / legal 等研究文件 ~15 份)
├── compose.onehost.yml   — 一個單位一台主機：全部容器和誰連得到誰；設定範本 onehost.env.example
├── ops/README.md         — 給管主機的人：安裝、帳號、收到通知時做什麼、還原、更新（DR_RUNBOOK.md 是細節）
├── backend/
│   ├── shared/           — models.py + config.py (所有 env knobs) + streaming.py（讀者離開就停）
│   │                       + metrics.py (Q19 Prometheus) + observability.py (Sentry)
│   ├── gateway/          — FastAPI :8010  (厚 Gateway, Q1; 可由真 digiRunner :18080 前置)
│   │   ├── auth.py       — Q12 JWT + case ACL + upstream-header auth (digiRunner)
│   │   ├── rate_limit.py — Q18 RPM + quota + cost circuit breaker (memory | redis)
│   │   ├── masking.py    — Q10 PII + per-tenant dict + Q25 NER (NER_BACKEND) + HMAC placeholder ids
│   │   │                   + subject_hmac lookup column (Q27 per-subject erasure)
│   │   ├── audit.py      — Q13 append-only audit + hash chain (+ global verify); rows
│   │   │                   hash_version=2 = HMAC-SHA256 (AUDIT_HMAC_KEY) over ALL fields
│   │   │                   AUDIT_BACKEND=sqlite | postgres（同 trigger/同鏈，verify 共用）
│   │   ├── audit_archive.py / audit_outbox.py — Q13 WORM 封存 + write-ahead outbox
│   │   │                   ARCHIVE_BACKEND=local | s3（RustFS Object Lock，scripts/init_object_store.py）
│   │   ├── cache.py / redis_cache.py — Q9 CACHE_BACKEND=memory | redis
│   │   ├── revocation.py — H-5 JWT jti 撤銷 (memory | redis)
│   │   ├── signoff.py    — Q16 sign-off / provenance / export-gate helpers
│   │   ├── accounts.py   — 這台主機的帳號（指令：add / password / disable / remove / list），`data/accounts.db`
│   │   ├── caretaker.py  — 值班程式：每晚備份並讀回來，每分鐘看一遍，出事寄 email（ops/README.md）
│   │   ├── backup.py     — Q20 snapshot / restore / DR drill / erase_subject (Q27) + tenant erase
│   │   ├── mailer.py     — Q23 magic-link email (SMTP_*, MAGIC_LINK_BASE_URL)
│   │   ├── quality_eval.py — Q19 attorney-acceptance 品質報告
│   │   ├── orchestrator.py — Q1+FU 厚 Gateway 流程
│   │   └── main.py       — FastAPI wire-up (+ /auth/{oidc,saml,magic}/*, /metrics)
│   ├── ai_engine/        — FastAPI :8011  (single-step inference)
│   │   ├── llm_client.py — Q15 router: mock | anthropic | local(Ollama) | dify; Q11 canary;
│   │   │                   anthropic 1.8.0: claude-sonnet-5 / claude-haiku-4-5, Citations API
│   │   │                   (two-call draft), structured outputs (output_config.format), effort
│   │   ├── rag.py        — Q6 chunking; Q7 VECTOR_BACKEND=memory|qdrant (per-tenant
│   │   │                   collections, 1.19 dense+sparse RRF); EMBEDDING_BACKEND=mock|bge-m3|qwen3;
│   │   │                   RERANKER_BACKEND=none|qwen3-4b; CONTEXTUAL_RETRIEVAL=off|template|llm
│   │   ├── oa_analyzer.py— Q11 spotlight, Q14 grounded citations + verifier
│   │   ├── pdf_parser.py / figure_regions.py / ocr_local.py — Q8 PDF/DOCX 萃取（pypdfium2）+ 圖式區域 + 地端 OCR
│   │   │                   (OCR_BACKEND=paddleocr-vl | tesseract | vision；機密案只走地端)
│   │   ├── claim_tree.py / element_table.py — claim 結構解析
│   │   ├── injection_guard.py — prompt-injection 偵測
│   │   ├── model_queue.py — 一張顯示卡一次答一題，輪到誰；等的人看得到自己排第幾
│   │   ├── explain.py    — 申請人端：一次問模型一點意見，邊問邊送出（`Explainer`）；
│   │   │                   模型再讀一遍（`second_reading`，只能刪、不能加）
│   │   ├── notice_text.py — 規則讀事實：每一點意見、請求項、法條、文獻、原文的位置；一點意見再按請求項切開；
│   │   │                   PDF 在頁面邊緣斷行的字也照讀（`_wraps`）
│   │   ├── source_check.py + citation_patterns.py — 一句白話要過的檢查；只用標準函式庫，
│   │   │                   網頁試用版在瀏覽器裡跑的就是這兩個檔案（加 notice_text、statements、tw_notice）
│   │   ├── compare.py    — 對照表：段落編號、每一格的核對、審查委員承認的差異、結合的理由
│   │   ├── statements.py — 哪份文件「有」、哪份「沒有」，哪幾句是申請人說的（compare.py、source_check.py 用）
│   │   ├── tw_notice.py  — 智慧局來函的種類與上面印的期間（期限與畫面共用同一份判斷）
│   │   ├── ocr_letter.py / ocr_windows.py / ocr_text.py — 照片與掃描檔，只在本機辨識
│   │   ├── attribution.py — 逐段遮蔽：模型真的用到它引用的那一段嗎（只支援 local）
│   │   ├── prompt_loader.py + prompts/*.yaml — prompts 外部化 (Dify DSL 的 single source)
│   │   ├── deadline.py   — Q17 multi-jurisdiction; calendar-month 算法; 送達日起算 (Q19);
│   │   │                   JP 國內/外 (Q16)、CN 第N次 (Q17)；假日表 data/calendars/*.json (auto 依年份)
│   │   ├── retrieval_eval.py — RAG 檢索評測
│   │   └── main.py
│   ├── reader/           — 讀上傳檔案的小程序：沒有金鑰、有記憶體上限，一個檔案一個程序；可放進自己的容器 :8012
│   ├── minimal/main.py   — 單 process 精簡版 (scripts/start_minimal.sh)
│   └── patent_db/seed.py — demo patents
├── frontend/             — Q4 product SPA (Vite + React + Tailwind build + i18n + dark mode)
│   ├── src/api/          — client.js + queries.js (TanStack Query)
│   ├── src/locales/      — 畫面文字，一種語言一次下載（zh-TW、en；鍵值相同由測試守住）
│   ├── src/trial/        — 網頁試用版專用：錄好的回答、在瀏覽器裡跑正式的查證程式
│   ├── src/lib/          — i18n / theme / toast / sentry / utils + 純邏輯模組（letter = 通知函頁的邏輯，
│   │                       draftText, citations, chainChip, confidence, …）+ *.test.js (vitest)
│   └── src/components/   — Landing（首頁）、pages/Letter.jsx + letter/*（通知函頁，現在的產品）；
│                           專利師端：AppShell (trust band), Login, Analyze (3-pane → analyze/*),
│                           DraftEditor (Q16), AuditView (Q13), OAUpload (drag-drop PDF),
│                           StackStatus (digiRunner/Dify 四燈), ui/
├── data/
│   ├── eval/comparison_notices.json — 對照表的考題（8 份虛構通知函、220 格答案）；eval/examiner_sentences.json — 別的 AI 編的 679 段審查委員的話，只考「有」「沒有」讀得對不對（`scripts/eval_statements.py`，不用模型）；eval/unseen_sentences.json — 最後一批 80 段，專挑一個否定的字都沒有的寫法，不在考題裡
│   ├── eval/layout_notices.json — 別人編的 26 份長通知函，版面各不相同（三批，量過才打開；`docs/evaluation/unseen_notices_*.json`）；eval/unseen_notices.json — 第四批 10 份，不在考題裡：2027-01-01 先量（122 項切對 103 項）、寫下來才打開看錯在哪，補完是 117 項。要再量一次沒看過的，得請別人另寫一批；eval/real_wording.json — 判決裡引用的 75 段真實審查用語
│   ├── eval/answers_gemma4-12b-it-qat.jsonl — 模型對全部考題的回答，考試就是拿它重算
│   ├── oa_samples/       — sample_oa_{us,tw,cn,ep,kr}.txt + pdf/
│   ├── cases/            — 96 個合成案例 (CASE-DEMO-001..096；TW 74 / EP 8 / JP 8 / US 6；全部虛構識別碼)
│   ├── case_registry.json — Q22 案件機密等級登錄（未登錄 = confidential, fail-closed）
│   ├── calendars/        — Q17 versioned holiday JSONs (TW/US/JP/CN/EP/KR, 2025–2027；metadata 記來源)
│   ├── tenant_dicts/     — Q10 per-tenant mask dictionaries
│   └── (audit.db, redaction_mapping.db, backups/ generated at runtime — gitignored)
├── dify_workflows/ + digirunner/ — Phase 3 artefacts (workflow DSL, route/oidc/model templates)
├── packaging/            — 給個人用的 Windows 免安裝包：build.py、launcher、使用說明、檢查（README.md）
├── presentation/         — 較早版本的簡報產生器；finals_2026/（不進 git）是 2026-12-27 決賽的檔案，重做方法在它的 怎麼重做.md
└── scripts/              — start/smoke/setup/eval scripts — see §2
```

## 2. How to run (verify nothing broke)

```bash
# 最常用 — 一鍵 demo (ai_engine :8011 + gateway :8010 + vite :5173；mock LLM，
# 首次啟動自動產 secrets；偵測到 ANTHROPIC_API_KEY 自動切 LLM_MODE=anthropic)
bash scripts/start_demo.sh

# 交付版全 stack — docker infra (qdrant :6333 / redis :6379 / postgres :15432)
# + 上面三個 process；另 probe digiRunner :18080 與 Dify :8088（不擋啟動）。
# LLM_MODE=dify 走真模型 (Dify CE → Ollama qwen2.5:7b)。
bash scripts/start_delivery.sh

# 驗證（另開 terminal）
bash scripts/verify.sh            # e2e invariants — should print ALL CHECKS PASSED
bash scripts/smoke_demo.sh        # health → login → analyze → upload happy path
bash scripts/smoke_digirunner.sh  # 經 digiRunner :18080 的全鏈路（需先 start_digirunner.sh）
bash scripts/smoke_dify.sh        # LLM_MODE=dify 真模型路徑（需 Dify up + setup_dify.py + Ollama）

# 個別啟動（仍可用）
bash scripts/start_backend.sh               # 只起兩個 backend service
cd frontend && npm install && npm run dev   # http://localhost:5173

# 改了提示詞、查證規則或模型以後：考試。用存下來的回答重算，沒有顯示卡也能跑，CI 會擋
python scripts/quality_gate.py            # 0 過；1 有一項變差；2 這個版本還沒問過模型
python scripts/quality_gate.py --ask      # 在有模型的電腦上補問（全部重問約 80 分鐘，中斷可接著跑；跑的時候不要開第二個）；--accept 訂成新的標準
python -m pytest -m attack                # docs/THREAT_MODEL.md 的攻擊清單
python scripts/rehearse.py disk           # 演練：主機壞了，從備份救回來（model：模型停掉，多久有人知道）
python3 scripts/check_installation.py     # 裝好的那一台主機，三十幾項

# 2027-01-01 基準（無 docker 容器）：pytest 3630 passed / 47 skipped（約 9 分鐘）；vitest 336；Playwright 293 passed / 32 skipped（`--workers=1`，約 14 分鐘）；`npm run test:trial` 12；`pytest -m attack` 108。
# 測試 suites（2026-09-25 基準，Python 3.12 venv、無 docker 容器：
# pytest 1615 passed / 48 skipped（postgres/qdrant/rustfs/keycloak/tesseract/bge-m3 缺席時 skip）；
# frontend: vitest 58 passed、Playwright 92 passed / 33 skipped）
python -m pytest
cd frontend && npm run lint && npm run test:unit && npx playwright test
# Python：pyproject 要求 >=3.13（CI 用 3.13）；系統預設的 3.14 目前缺部分 wheel，勿用。
```

If `verify.sh` doesn't pass, **stop and fix that first** before adding features.
The 20 architectural decisions are baked into that test; if it goes red, an
invariant has broken.

## 3. Hardening status (Day 8–14 sprints implemented most of the original stubs)

### 3a. 現在的產品：申請人端

| 項目 | 內容 | 位置 |
|----|-------------|------------------------|
| 白話說明 | `audience="inventor"` 走 `_orchestrate_explanation`（遮蔽→`/v1/explain_oa`→期限；不檢索、不擬稿）。規則先讀事實，法條也是，不問模型；一點意見按請求項切開，模型一次只看一小段，只指出是第幾句、換句話說。每一句都要過程式的檢查，一項不過整句移除（只有說錯理由的結尾會改用剪的）；讀不懂時絕不顯示「沒問題」 | `explain.py`、`notice_text.py`、`source_check.py`、`prompts/explain_oa.yaml` |
| 數請求項 | 通知函會寫一共有幾項。被質疑的加上說沒問題的，湊不滿總數，頁面就說出少了哪幾項；讀不到總數、認不出排版也會說。規則讀漏時，這是唯一不靠讀懂的保險 | `PlainExplanation.unread_claims`、`explain._facts`、`Objections.jsx` 的 `NotRead`、`eval_plain_explanations.py` |
| 邊讀邊送 | `POST /v1/oa/explain`，一行一個 JSON：第一行是規則讀到的全部（期限、每一點意見），之後只送變長的欄位，最後 `{"done": true}` 或 `{"error": …}`。讀者離開，模型就停 | `gateway/main.py`、`shared/streaming.py`、`frontend/src/api/client.js` |
| 對照表 | 模型只回「特徵、第幾句、哪份文件、有或沒有」，不抄原文；規則核對那一句的動詞和主詞；看不出是有還是沒有的，給那一句、寫「看原文」，審查委員承認不一樣時寫「有差別」，不下判斷（`SentenceToRead`），不准悄悄拿掉（成績 `cells_lost_without_a_word`）。**特徵旁邊只要還有一個否定的字沒有規則讀懂，就不准說「有」**（`statements.a_no_is_left`；加新說法是為了少寫「看原文」，不是為了安全）。**只是提到特徵，或只是假設，也不算「有」**（`_is_only_the_topic`、`_SUPPOSES_RE`）。最弱的是一個否定的字都沒有的「沒有」（「X 猶待後人補足」）：沒看過的 62 處，規則讀反 8 處。自己列說法幾乎沒用（24 → 23），加原則才有用（16 → 8）。審查委員承認的差異由規則另外讀，沒進表的列在表下面。表上的字都是通知函的，程式沒看過請求項本身。理由由申請人自己寫 | `compare.py`、`statements.py`、`prompts/compare_claims.yaml`、`components/letter/Comparison.jsx` |
| 再讀一遍 | 通過檢查的句子，同一個模型只拿那一段原文再讀一次，理由不同、說反了或多說了就刪（少講不算）；它不能加字，也不是獨立驗證（同一個模型） | `second_reading`、`prompts/second_read.yaml`、`EXPLAIN_SECOND_READER`（預設 true） |
| 句子編號 | 每一段的句子先編號，模型只回「第幾句」，原文由程式剪。少抄這些字，長通知函快了四分之一。標題要標成 `[標題]`，不然模型會把它當第 1 句 | `notice_text.numbered` |
| 誰說的、說誰的 | 申請人的主張不是審查委員的意見，不能當根據；「第一份就有」要真的是在說第一份。規則看文法（主詞、動詞、「惟」），規則看不出來的靠再讀一遍。數字也一樣：第二份文件的 1 秒，不能寫成你要求的 0.5 秒；日期和範圍當成一個整體查 | `statements.examiners_own`、`Passage`（`figures_of`）、`source_check.turned_round`、`_dates_fit`、`_ranges_fit`；考題 `data/eval/turned_round.json` |
| 回覆的下一步 | 「可以問」：從通知函沒講清楚的地方列出打電話要問的問題，不用模型。「怎麼送」：表格、哪一天才算數。最後通知只剩四種改法 | `lib/letter.js` 的 `questionsToAsk`、`Send.jsx`、`tw_notice.is_final`；官方出處 `data/official_sources.json`，`scripts/check_official_sources.py` 會去看它們還在不在 |
| 回答的格式 | 本機模型的每一段文字都有上限，白話一定是一句、句號結尾（`_local_form`）。沒有這個限制時，它漏寫一個引號就在字串裡一直寫，占住顯示卡 110 秒 | `llm_client.py` |
| 排隊 | 有顯示卡時一次三題，說明、再讀一遍、對照表各一題（同一種不並排，會把別種的指示擠掉）。還沒輪到過的先，再來是輪到次數少的先；同一個人的兩份算一位；後面沒人等時一份可以並排問，但第一句出來以前只問一題；沒有人的下一輪會等超過 `patience`。規則讀到的期限和意見不用排隊。滿了就說滿了，不需要 AI 的照給 | `model_queue.py`、`LLM_SLOTS`、`EXPLAIN_ROOM` |
| 品質門檻 | 每一項都是「錯幾個」。任何一項比上次訂的標準差，自動測試就紅；改了提示詞卻沒重考也是紅。同一版考兩次也會差幾個（`marks.json` 的 `by_chance`）：照樣是紅的，但會寫明，讀過句子才用 `--accept` 收。考試要用出貨的 Ollama 設定 | `scripts/quality_gate.py`、`recorded_model.py`、`docs/evaluation/marks.json`、`tests/unit/test_quality_gate.py` |
| 帳號 | 只能在主機上用指令管理，沒有網頁。密碼由程式產生；停用、換密碼、改角色，舊的登入下一個請求就失效。示範帳號（alice…）在 mock 模式以外不存在 | `accounts.py`、`DEMO_ACCOUNTS_ENABLED`、租戶 `tenant_org` |
| 讀檔隔離 | 上傳的檔案由另一個程序打開：看不到金鑰，讀檔前先放棄開程式、吃記憶體的權限，時間到就結束。閘道和引擎只收文字和說好大小的圖 | `backend/reader/`、`READER_URL`（空的＝引擎的子程序） |
| 值班程式 | 每晚備份，還原到別處讀一遍，和上一次的備份比對稽核紀錄有沒有少。每分鐘看：服務、模型有沒有回答、等太久、磁碟、備份、紀錄被改、憑證、假日表。一件事只寄一次，每天再提醒，好了再寄 | `caretaker.py`、`ALERT_EMAIL`、`SMTP_*`、`SITE_URL`、`TLS_SITE` |
| 一台主機 | 看得到通知函的容器沒有對外的路；檔案系統唯讀；金鑰只給需要的那一個。裝好後要跑 `check_installation.py` | `compose.onehost.yml`、`ops/README.md`、CI 的 `one-host` |
| 模型 | 量測都用 `gemma4:12b-it-qat`（無顯示卡用 `gemma4:e2b-it-qat`）。思考模式要關，否則一份 40–170 秒。上下文長度只能走 Ollama 原生 `/api/chat` 指定。Ollama 開三格（`OLLAMA_NUM_PARALLEL=3`、`LLM_SLOTS=3`），三種問題各一格，固定的開頭不用重讀：8 人同時第一句 28 → 21 秒，一小時 531 → 850 份，顯示記憶體 9.4 GB；四格反而慢（`docs/evaluation/side_by_side_2027-01-01.json`）。並排問時，約一半的句子用字不同，品質一樣（`asked_twice_2027-01-01.json`）。猜字的加速選項沒有開：最快的 `ngram-cache` 會記得上一份通知函的字，和「看完不留」衝突；會忘的只快一成（`docs/evaluation/model_server_settings_2027-01-01.json`） | `LLM_MODE=local`、`LLM_MODEL_LOCAL`、`LOCAL_REASONING_EFFORT=none` |
| 個人身分 | `UserRole.APPLICANT` 只能 `audience="inventor"`，要草稿一律 403。**看完不留**：遮蔽對照只在記憶體（`vault`），不快取、不寫案件摘要，只留一列稽核 | `gateway/main.py`、`masking.py`、`tests/integration/test_applicant_view.py` |
| 照片與掃描 | JPG／PNG／掃描 PDF：Windows 內建辨識 → Tesseract；沒有任何一條路上雲；不寫暫存檔 | `APPLICANT_OCR` = auto / windows / tesseract / off、`OCR_WINDOWS_LANG` |
| 免註冊 | `POST /v1/auth/guest`，關閉時 404；租戶 `tenant_self` | `GUEST_ACCESS_ENABLED`（預設 false，`start_demo.sh` 為 true）、`GUEST_DAILY_TOKEN_QUOTA` |
| 期限 | 公文上印的期間優先；三種公文（通知函、核駁、再審查核駁→訴願 30 日）；讀不到期間就不給日期；`safe_deadline` = 從發文日算，和期限不同時才顯示 | `tw_notice.py`、`deadline.py`；對帳 `scripts/eval_deadline_tw.py`、`tests/data/official_deadlines_tw.json` |
| 可解釋性 | 逐段遮蔽的上下文歸因（分數定義取自 SelfCite）；另一種是把一個詞整份換掉再讀（`scripts/eval_counterfactual.py`） | `attribution.py`、`scripts/eval_attribution.py` |
| 量測 | 結果和「不代表什麼」都在 `docs/evaluation/README.md`。**規則照原則寫，不要背看過的句子**：背出來的在看過的 8 份全對，沒看過的 8 份只有 4 份讀對是哪幾項；學過一批，對下一批幫助也不大。改規則前先凍結，用沒看過的題目量第一次；只看一半的錯來改，另一半留著量。量測時另開一個 Ollama（`LLAMA_ARG_CACHE_RAM=0`），否則記憶體會被提示快取吃滿 | `scripts/eval_reading.py`、`eval_real_wording.py`（不用模型）、`eval_plain_explanations.py`、`eval_source_check.py`、`eval_second_reader.py`、`eval_comparison.py`；真實的通知函用 `read_real_notices.py <專案外的資料夾>`，產生一頁給人判斷對錯；人看不看得懂用 `reader_test.py`（`docs/READER_TEST.md`，還沒做過） |
| 網頁試用版 | `npm run build:trial` → `frontend/dist-trial`：同一套畫面，只把伺服器換成錄好的回答；查證用 Pyodide 跑正式的 Python 檔。通知函看起來永遠是兩週前收到的，日期查 `recordings/deadlines.json`（假日表更新後要重做：`scripts/record_trial.py --deadlines-only`）。載入試用版零件的模組要自己寫 `import.meta.env.MODE === 'trial'`，否則會混進正式版（`check:bundle` 會擋） | `src/trial/`、`src/lib/trial.js`、`scripts/record_trial.py`；測試 `npm run test:trial`、`tests/unit/test_trial_check.py`；發布 `.github/workflows/pages.yml`（變數 `PUBLISH_TRIAL=true` 才會動） |
| 用語 | 畫面和文件一律寫「審查意見通知函」或「通知函」（第一次帶「Office Action，簡稱 OA」），不寫「信」「一封」；竄改只說「可被偵測」 | `frontend/src/locales/{zh-TW,en}/` |
| 介面 | `/` 公開首頁、`/letter` 通知函頁、`/login?demo` 示範帳號。**標楷體只給通知函的原文用**（DESIGN_SYSTEM §0b） | `Landing.jsx`、`pages/Letter.jsx`、`components/letter/` |

### 3b. 較早完成的（兩端共用的底層，和凍結的專利師端）

| Q  | What landed | How to enable / where |
|----|-------------|------------------------|
| Q2 | Real Dify CE workflow (`DifyLLM`; parse_oa + draft_response 走 Dify → Ollama qwen2.5:7b；verifier 留本地當 Q14 硬牆) | `LLM_MODE=dify` + `python scripts/setup_dify.py` |
| Q3 | Cloud-egress 顯式聲明：anthropic 模式有 egress guard；Dify hop 在地性由 knob 宣告，false 時 `-CONF` 硬拒 | `DIFY_EGRESS_LOCAL` (`backend/shared/config.py`) |
| Q5 | Per-tenant Qdrant collections + tenant-salted mock/lexical embeddings (H-3) | `VECTOR_BACKEND=qdrant`（`rag.py` `_coll(tenant_id)`） |
| Q7 | Real Qdrant store（docker-compose 容器；空批次 upsert bug 已修） | `VECTOR_BACKEND=qdrant` |
| Q8 | PDF/DOCX 上傳 + 萃取（`pdf_parser.py`，pypdfium2；**不要再用 PyMuPDF，它是 AGPL**）+ Tesseract 地端 OCR（`ocr_local.py`，機密案不離機）+ Claude Vision OCR fallback | `/v1/oa/upload`；Tesseract 為 optional dep |
| Q9 | Redis cache（graceful degradation；JSON 序列化） | `CACHE_BACKEND=redis`（另有 `RATE_LIMIT_BACKEND` / `REVOCATION_BACKEND=redis`） |
| Q10 | Per-tenant uploadable JSON dictionary（file drop + reload，不用重啟） | `data/tenant_dicts/<tenant_id>.json` + `reload_tenant_dictionary()` |
| Q12 | `/auth/oidc/begin` + `/auth/oidc/callback`、`/auth/saml/acs`、`/auth/magic/request` + `/consume` + JWT 撤銷（`revocation.py`）。OIDC 可走**真 Keycloak**（discovery + code→token + JWKS 驗章 + role/tenant claim 映射，`backend/gateway/oidc_keycloak.py`；realm 匯入檔 `keycloak/realm-patentmind.json`，compose 服務 :8081） | `OIDC_MODE=stub\|keycloak`；smoke: `bash scripts/smoke_keycloak.sh` |
| Q13 | WORM archiver（`audit_archive.py`：sealed segments + Merkle root chain；`ARCHIVE_BACKEND=local` 本地唯讀目錄 / `=s3` 真 S3 **Object Lock** bucket（compose 用 RustFS；MinIO 已於 2026-09 下架），per-object retention GOVERNANCE\|COMPLIANCE）+ write-ahead outbox（`audit_outbox.py`，invariant #4 backstop）；audit DB 可切 Postgres（`AUDIT_BACKEND=postgres`，同 trigger 阻擋 UPDATE/DELETE + 同 hash chain，verify 邏輯兩 backend 共用） | `ARCHIVE_BACKEND=s3` + `python scripts/init_object_store.py`（RustFS :19000/:19001）；`AUDIT_BACKEND=postgres` + `POSTGRES_URL`（:15432）；驗證走 `verify_archive` |
| Q14 | Verifier 是獨立第二 model call（`assert_verifier_independence()`；anthropic 模式 = Haiku）。dify 與 local 模式預設用確定性驗證器（同一顆地端模型自己驗自己沒有獨立性，還多一輪延遲；FAILURE_LOG B-19） | `LLM_MODEL_VERIFIER`（必 ≠ REASONING）；local 可設 `LOCAL_VERIFIER_MODEL`（須 ≠ `LLM_MODEL_LOCAL`） |
| Q15 | 真地端 LLM：Ollama OpenAI-compat endpoint | `LLM_MODE=local` + `LLM_MODEL_LOCAL`（這台機器用 `qwen2.5:7b`，**無** llama3.1:8b） |
| Q17 | Holiday producer（`scripts/fetch_holidays.py`：TW data.gov.tw / US 法定規則 / JP 内閣府）+ versioned `data/calendars/*.json`；deadline.py 讀檔，硬編表僅 fallback | `HOLIDAY_SOURCE=bundled|jsonfile|remote` |
| Q19 | Prometheus `/metrics`（gateway + ai_engine，text exposition v0.0.4，`backend/shared/metrics.py`）+ 品質報告 pipeline（`quality_eval.py`）+ eval harness（`scripts/eval_cases.py` / `eval_compare.py`） | `docs/observability/README.md` |
| Q20 | `backup.py`：snapshot / restore / **DR drill**（restore 後驗 audit chain）/ GDPR erasure | `BACKUP_DIR`、`BACKUP_RETENTION_KEEP` |

**2026-09-25 review branch (`fix/review-2026-09-25`) — added knobs (all in `backend/shared/config.py` + `.env.example`):**

| Area | What landed | Knobs / where |
|----|-------------|------------------------|
| Q22 機密等級 | 伺服器端案件屬性，`backend/shared/case_registry.py` 單一 `security_level_for_case()`；未登錄/讀不到 = confidential；`-CONF` 仍強制機密 | `CASE_REGISTRY_PATH`（預設 `data/case_registry.json`，改檔自動重讀） |
| Q23 magic link | 寄 email（token 只在 URL fragment）；未知帳號 / 未設 SMTP 回同一訊息 | `SMTP_HOST` `SMTP_PORT` `SMTP_USER` `SMTP_PASSWORD` `SMTP_FROM` `SMTP_SECURITY` `SMTP_TIMEOUT_SEC`、`MAGIC_LINK_BASE_URL`、`MAGIC_LINK_RETURN_TOKEN`（demo 旁路，預設僅 mock） |
| Q24 demo 密碼 | `demo-{user_id}` 只在 mock 模式有效 | `DEMO_PASSWORDS_ENABLED` |
| Q25 NER 遮罩 | 人名（職稱錨定）/ 機構（法定後綴）/ 地址；ckip 可選 | `NER_BACKEND` = none / rules / ckip、`NER_CKIP_MODEL`、`NER_CKIP_DEVICE` |
| Q26 稽核 HMAC | `hash_version=2`：HMAC-SHA256 覆蓋全部欄位；v1 列照舊驗；v2 後出現 v1 = 竄改；sqlite/postgres 冪等遷移 | `AUDIT_HMAC_KEY`（mock/test 以外必填，否則拒絕啟動） |
| Q27 個資刪除 | `backup.erase_subject()`；CLI `erase-subject <tenant> --value V [--value V] [--dry-run]` | mapping 表 `subject_hmac` 欄（`migrate_mapping_db` 冪等） |
| Q28/Q29/Q30 | demo 腳本自動產生金鑰；ngrok 強制 basic-auth；`/metrics` 需 bearer | `MAPPING_ENCRYPTION_KEY`、`NGROK_BASIC_AUTH`、`METRICS_TOKEN`（未設 = 僅 loopback） |
| Q1–Q5 模型 | Sonnet 5 推理、Haiku 4.5 別名驗證；不送 sampling 參數，改 effort；Citations API 兩段式；structured outputs；anthropic SDK 1.8.0 | `LLM_MODEL_REASONING=claude-sonnet-5`、`LLM_MODEL_CHEAP` / `LLM_MODEL_VERIFIER=claude-haiku-4-5`、`LLM_MODEL_LOCAL=qwen2.5:7b` |
| Q9–Q13 檢索 | Qdrant 1.19 named dense+sparse + Query API RRF（per-tenant collection 保留）、Qwen3 embedding A/B、Qwen3 reranker、contextual retrieval | `EMBEDDING_BACKEND=qwen3`、`QWEN3_EMBEDDING_MODEL`、`EMBEDDING_DEVICE`、`RETRIEVAL_MODE`、`RERANKER_BACKEND=qwen3-4b`、`RERANKER_MODEL`、`RERANKER_DEVICE`、`RERANK_CANDIDATES`、`CONTEXTUAL_RETRIEVAL` = off / template / llm、`CONTEXT_CACHE_DIR`；遷移 `scripts/qdrant_migrate_v2.py`；A/B `scripts/eval_retrieval_ab.py`；公開評測集 `scripts/build_public_eval_set.py` |
| Q14 OCR | PaddleOCR-VL（地端，GPU/CPU 自動），缺套件退 Tesseract，絕不退雲端 | `OCR_BACKEND=paddleocr-vl`、`OCR_PADDLE_DEVICE` |
| Q16–Q21 期限 | 月份算法、送達日起算（CN 發文 +15 日推定）、JP 國內 60 日 / 國外 3 個月、CN 第一次 4 個月 / 之後 2 個月、TW 保守 2 個月 + 提示；每筆回 `rules_reviewed: false` 與 `assumptions[]` | `HOLIDAY_CALENDAR_VERSION=auto`；AnalysisRequest 新欄位 `applicant_domestic` / `oa_sequence` / `service_date`（SPA 輸入表單已接） |
| Q15 / Q37 平台 | Python 3.13（pyproject、CI）；Dify 目標 1.17.1、digiRunner `release-v4.7.3`；analyze_oa workflow 每個 LLM 節點都有機密閘門 | `scripts/setup_dify.md`、`scripts/setup_digirunner.md` |
| 紅隊演示＋漏答 (2026-12) | `demo_ghost_citation`（AnalysisRequest）草稿後注入捏造引用→Q14 牆現場剝除（`demo_injected_citations` 透明欄位）；mock 於 draft intent 遇 override 詞模擬被越獄→Q11 輸出濾網 409→orchestrator 隔離（`blocked_reason="prompt_injection"`）；每次分析回 `rejection_coverage` 漏答提醒（SPA 橫幅）。測試 `tests/integration/test_redteam_demo.py` | `DEMO_INJECTION_ENABLED`（預設 false；`start_demo.sh` 預設 true；demo 旗標入 cache key） |

### 3c. Still stubbed (your job to harden)

程式碼裡已無剩餘 `TODO(claude-code)`（圖式區域在 `figure_regions.py`，已實作，產品還沒有呼叫它）；下列項目是架構層缺口。
（`docs/ARCHITECTURE.md` 內的 TODO 標記是早期敘述，多數已實作 — 對照本表為準。）

| What's stubbed | What real impl needs |
|----------------|----------------------|
| Q4 — No SSR landing page | Build separate Next.js app (out of POC repo) |
| Q8 — figure 區域偵測已實作（`figure_regions.py`：影像/向量聚類 + FIG. N／第 N 圖 caption 對應）| 後續：把每個 bbox crop 丟 Vision 模型做「描述圖 2」問答（機密案僅限地端 vision）|
| Q12 — SAML IdP 是 stub（OIDC 已接真 Keycloak ✅，`OIDC_MODE=keycloak`） | SAML 換 python3-saml + 真 ADFS/Azure AD；OIDC 換企業級 IdP 只需改 issuer/client（`digirunner/oidc.yaml` 模板已對齊 realm `patentmind`） |
| Q13 — WORM s3 模式目前對 RustFS 1.0.1（`ARCHIVE_BACKEND=s3` ✅，封存程式的 Object Lock + versioning + retention 由 CI 驗證（GOVERNANCE）；存儲本身的 COMPLIANCE 語意另有 CI 測試，封存程式的 COMPLIANCE 路徑未測） | 換 AWS S3 / Azure 只是 endpoint+credentials 設定；COMPLIANCE mode 上線前確認法遵期間 |
| Q13 — audit Postgres backend 已實作（`AUDIT_BACKEND=postgres` ✅） | backup.py / quality_eval.py 的離線讀取仍走 SQLite 檔案快照 — postgres 模式的備份要改走 pg_dump / streaming replication |
| Q20 — 備份由值班程式每晚做（`backend/gateway/caretaker.py`；`run_backup.py`、`backup_cron.sh` 已刪） | 最多丟一天。要更短才需要 streaming replication |
| 2026-09-25 branch — 未實機驗證 | 真 API key 跑 `scripts/anthropic_smoke.py`（Sonnet 5 schema + effort、citations 切塊）；GPU 上跑 PaddleOCR-VL / Qwen3 embedding + reranker；docker 實跑 Dify 1.17.1、digiRunner release-v4.7.3、Qdrant 1.19、audit Postgres `hash_version` 遷移 |
| 期限規則 / 日曆 | 規則未經專利師覆核（`rules_reviewed=false`；覆核清單 `docs/DEADLINE_RULES_REVIEW.md`）；KR 2026/27、EP 2026 已對照官方來源核實（2026-09-26）；TW 2027 用人事行政總處公布的日曆（`TW_2027.2.json`）；CN/EP 2027 未公布 |
| 稽核 HMAC key 輪替 | ✅ 已支援（Q21）：`AUDIT_HMAC_KEYS=k1:…,k2:…` + `AUDIT_HMAC_ACTIVE_KID`，每列記 `hash_key_id`；舊金鑰須留在金鑰環，否則該列回報 `unverifiable`（步驟見 `ops/README.md`）。後續：每租戶一把金鑰 |
| 公開發布 | 真實 OA/公報 PDF 已刪除、文件內真實申請人與文號已改虛構、delivery 截圖已遮蔽（2026-09-26）；2026-12-23 起 seed／評測／CASE-DEMO-001 也改成完全虛構的 `TW209900000`（原本沿用一件真實公開案的文字）；公開 repo 請以 `git archive`/`git ls-files` 快照建立，勿複製工作目錄（`frontend/.env.local`、`dist/`、`data/*.db` 為 gitignored） |

## 4. Design invariants — never violate these

1. **Gateway never directly calls an LLM.** All LLM calls go via `ai_engine`. (Q1 + FU)
2. **AI Engine holds no business state.** No DB writes from `ai_engine/` except RAG vectors. (Q1 + FU)
3. **Redaction is mandatory before any LLM call.** Search `masking.redact(` — it must wrap any text that originates from user/OA before going to AI Engine. (Q3 + Q10)
4. **Every gateway request writes exactly one audit row.** Even cache hits. Even errors (TODO). (Q13)
5. **Citations in drafts MUST come from the grounded set.** `verify_citations` is the hard wall. (Q14)
6. **`case_id` is checked on every request.** No way to bypass. (Q12)
7. **Confidential cases auto-route to local LLM.** The level comes ONLY from `backend/shared/case_registry.security_level_for_case()` (unregistered = confidential); levels in `LOCAL_LLM_FOR_SECURITY_LEVELS` never reach a cloud model — parse, draft, verify, OCR and contextual retrieval included. (Q15/Q22)
8. **Token quota check happens BEFORE the LLM call.** Cost circuit breaker checked second. (Q18)

## 5. Suggested next features (priority order)

### P0 — production readiness
- [x] ✅ Real Anthropic client in `llm_client.py` (`LLM_MODE=anthropic`; Dify/Ollama path via `LLM_MODE=dify` / `local`)
- [x] ✅ Replace SQLite audit with Postgres（`AUDIT_BACKEND=postgres`）+ real S3 Object Lock target（`ARCHIVE_BACKEND=s3` → RustFS，`scripts/init_object_store.py`；AWS S3 只差 endpoint/credentials）
- [x] ✅ Redis cache (`CACHE_BACKEND=redis`)
- [x] ✅ Qdrant vector store (`VECTOR_BACKEND=qdrant`)
- [x] ✅ Real PDF/DOCX OA upload（`/v1/oa/upload` + pypdfium2 + Tesseract/Vision OCR）
- [x] ✅ Real IdP integration（Keycloak）— `OIDC_MODE=keycloak`：discovery + code→token + JWKS 驗章 + role/tenant 映射，gateway 簽自己的 session JWT（`backend/gateway/oidc_keycloak.py`；`docker compose up -d keycloak` 自動匯入 realm；smoke `scripts/smoke_keycloak.sh`）。SAML 仍是 stub；Azure AD 對接留 ops

### P1 — feature gaps
- [x] ✅ Q8 figure-region extraction（`figure_regions.py` layout 偵測 + caption 對應）— Vision 描述問答仍 future
- [x] ✅ Q14 independent verifier model（`assert_verifier_independence`；anthropic 模式走 Haiku）
- [x] ✅ Q17 holiday fetcher（`scripts/fetch_holidays.py` + `data/calendars/`，`HOLIDAY_SOURCE=remote`）
- [x] ✅ Q19 Grafana dashboard JSONs（`docs/observability/grafana/`：system overview + AI quality/cost，import 步驟見 observability README）
- [x] ✅ Q19 AI quality eval pipeline（`quality_eval.py` + `scripts/eval_cases.py` / `eval_compare.py`）
- [x] ✅ Q20 backup + restore drill（`backup.py`，含 DR drill）+ 每晚自動執行（`caretaker.py`）

### P2 — UX / polish
- [x] ✅ Frontend: PDF preview pane（`OAUpload.jsx` `<embed>`）— figure callouts 部分仍缺（綁 Q8 P1）
- [x] ✅ Frontend: dark mode（ThemeProvider, localStorage-backed）
- [x] ✅ Frontend: i18n（react-i18next, zh-TW default + en）
- [x] ✅ Frontend: drag-and-drop OA upload（`OAUpload.jsx`）
- [x] ✅ Backend: rate-limit 呼叫點收斂（`rate_limit.gate_rpm` / `reserve_llm_budget` + `main.py _login_rpm_gate`）。**刻意不是 middleware**：429 必須發生在各 handler 的 try/finally audit 框內，否則打破不變量 #4（一請求一稽核列）— 理由記載於 `gate_rpm` docstring

## 6. Architecture diagrams

```
┌─────────────────────────────────────────────────────────────────┐
│                        Frontend (Vite SPA)                      │
│  Login → Analyze → AuditView  (React 19 + Vite 8 + Tailwind 4)  │
└───────────────────────┬─────────────────────────────────────────┘
                        │ /api/* (vite proxy)
                        ▼
┌─────────────────────────────────────────────────────────────────┐
│                  Gateway :8010  (thick gateway)                  │
│ ┌────────┐ ┌──────────┐ ┌─────────┐ ┌───────┐ ┌──────┐ ┌──────┐ │
│ │  Auth  │→│RateLimit │→│ Mask    │→│Cache  │→│Orch. │→│Audit │ │
│ │ Q12    │ │  Q18     │ │ Q10/Q3  │ │ Q9    │ │Q1+FU │ │ Q13  │ │
│ └────────┘ └──────────┘ └─────────┘ └───────┘ └──────┘ └──────┘ │
└───────────────────────┬─────────────────────────────────────────┘
                        │ HTTP (intra-vpc)
                        ▼
┌─────────────────────────────────────────────────────────────────┐
│                AI Engine :8011  (inference)                      │
│ ┌────────────┐ ┌─────────┐ ┌────────────┐ ┌──────────────┐      │
│ │ parse_oa   │ │retrieval│ │draft_resp  │ │verify_cite   │      │
│ │ Q11        │ │Q6/Q7    │ │Q14/Q15     │ │Q14           │      │
│ └────────────┘ └─────────┘ └────────────┘ └──────────────┘      │
│       │              │           │                 │             │
│       ▼              ▼           ▼                 ▼             │
│  ┌─────────────────────────────────────────────────────┐         │
│  │  llm_client.py  (Q15 router + Q11 canary)           │         │
│  └─────────────────────────────────────────────────────┘         │
└──────────────────┬──────────────────────────────────────────────┘
                   │
        ┌──────────┴──────────────┐
        ▼                         ▼
┌──────────────────┐       ┌──────────────┐
│ Vector store Q7  │       │ LLM backends │
│ Qdrant per tenant│       │ Q15 routed   │
└──────────────────┘       └──────────────┘
```

**Live delivery chain（2026-06-11 實機驗證，全綠）：**
SPA :5173 → digiRunner OSS :18080 (`/dgrc`) → gateway :8010 → ai_engine :8011
→ Dify CE :8088 → Ollama `qwen2.5:7b`。全鏈路 analyze 約 25–28s。
LLM 後端由 `LLM_MODE` 路由：`mock | anthropic | local(Ollama) | dify`。

## 7. Pitfalls / gotchas

1. **Python 要 3.13，套件裝在 `.venv`** — `start_demo.sh`、`start_backend.sh` 第一次執行會自己建（`scripts/_python.sh`），不動系統的 Python。清單有三份：產品 `backend/requirements.txt`、測試 `requirements-dev.txt`、只有凍結的專利師端要的 torch `backend/requirements-embedding.txt`。
2. **Vite proxy** — frontend uses `/api` prefix, vite proxies to `:8010` (gateway; ai_engine is :8011). Don't hardcode port in `client.js`.
3. **Tailwind v4** — compiled by `@tailwindcss/vite` (no `tailwind.config.js` / PostCSS). v4 `space-y-*` also spaces a trailing hidden child; prefer `flex flex-col gap-*` where a hidden input ends a stack.
4. **Audit chain is per-tenant** — verifier walks one tenant at a time. Cross-tenant verification needs a separate function.
5. **Mock embeddings are deterministic via tenant-salted SHA-256** — same tenant + same query → same retrieval（H-3 修復後跨 tenant 不再同向量）。Demo 可重現，但會遮蔽真實 RAG 品質問題。要看真檢索品質用 `EMBEDDING_BACKEND=bge-m3`（sentence-transformers BGE-M3，多語言）。

## 8. How to extend each layer

**Add a new mask rule:** `backend/gateway/masking.py` → `PII_RULES` or `TENANT_DICTIONARIES[tenant_id]`. Restart gateway.

**Add a new jurisdiction:** `backend/ai_engine/deadline.py` → add `RULES["XX"]`，假日表放 `data/calendars/XX_<version>.json`（用 `scripts/fetch_holidays.py` 產生，或手寫同 schema；`_FALLBACK_HOLIDAYS` 只是 safety net）。Add to `SUPPORTED_JURISDICTIONS` in config（目前 TW/US/JP/EP/CN/KR）。

**Add a new LLM intent:** `backend/ai_engine/llm_client.py` → add to `route_model()` and `MockLLM._respond()`. Add system prompt in `oa_analyzer.py`.

**Add a new role:** `backend/gateway/auth.py` → `UserRole` enum + `_USERS` map. Add role check in endpoint.

**Add a new policy gate:** `backend/gateway/main.py` → before `orchestrate_analysis(...)` call. Record decision in `policy_decisions` dict.

## 9. Don't do this

- **Don't put case_id-bearing data in URL paths.** Always headers or body. Logs and proxies leak URLs.
- **Don't add an endpoint that bypasses redaction.** If a path takes user-supplied text and forwards to AI Engine, redaction is required.
- **Don't skip the verifier.** Even for "trusted" prompts. The verifier is also a defence against prompt injection escaping `<untrusted_input>`.
- **Don't cache responses cross-user.** The cache key includes user_id for a reason (Q9). One client's answer is privileged from another's.
- **Don't store mapping table outside on-prem.** `MAPPING_DB_PATH` lives in `data/` for a reason (Q3).
