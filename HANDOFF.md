# PatentMind POC — Session Handoff

> 這份是給「另一個 terminal」接手用的完整 session 摘要。
> 工作目錄：`<repo 目錄>`（Windows, PowerShell + Git Bash）
> 分支：`feature/patentmind-poc`
> 時點：2026-05-12（session 開始時的 currentDate）

---

## 0. TL;DR

兩個階段：
- **Phase A — 已完成 ✅**：把專案中的真實 OA（`docs/初審審查意見通知函.pdf`，TW §26(2) 缺先行詞）端到端跑進 minimal MVP backend，mock 模式所有 assertion 通過。
- **Phase B — 進行中 🚧**：使用者要求「生成 30 份類似真實的案例組（專利文件 + 初審意見書，部分含複審駁回書）」。已建好任務骨架、規劃完 30 案 taxonomy，**尚未產出實際內容檔案**。

接手者只要做 Phase B 的剩餘步驟。Phase A 的程式碼修改已就位且有測試覆蓋。

---

## 1. 專案速覽（給沒讀過 CLAUDE.md 的接手者）

**PatentMind AI POC** — 律師事務所處理專利 Office Action（OA）答辯的半自動化平台。

**架構分兩個服務（mock）**：
- `gateway :8000` 厚 Gateway（Auth → RateLimit → Redaction → Cache → Orchestrator → Audit）
- `ai_engine :8001` Dify mock（parse_oa → retrieve RAG → draft → verify_citations → deadline）
- **Minimal MVP**：`backend/minimal/main.py` 是把兩者壓成單 process 跑在 `:8010` 的精簡版（無 auth、無 audit chain），用 `bash scripts/start_minimal.sh` 啟動，預設 `LLM_MODE=local` 接 Ollama `llama3.1:8b`。

**架構鐵律（不能違反）** — 詳見 `CLAUDE.md §4`：
1. Gateway 永不直呼 LLM
2. AI Engine 不存業務狀態
3. 所有 LLM call 前必 redaction
4. 每個 Gateway request 必有 audit row（即使 cache hit）
5. Citation 必須來自 grounded set（這條為了配合 TW 申復書，我已新增 statute whitelist 例外，見後）
6. case_id ACL 永遠檢查
7. 機密案件（case_id 以 `-CONF` 結尾）強制走地端 LLM
8. Token 配額在 LLM call 前先擋

**Demo 帳號**：`alice`（attorney, tenant_a）、`bob`、`carol`、`audit_dave`，皆無密碼（POC 簡化）。

**重要設定**（`backend/shared/config.py`）：
- `LLM_MODE`：`mock | anthropic | local`（minimal 預設 local）
- `EMBEDDING_BACKEND`：`mock | bge-m3`
- `VECTOR_BACKEND`：`memory | qdrant`
- `HOLIDAY_CALENDAR_VERSION`：`"2025.1"`（holidays 表硬編 2025 年）

---

## 2. 原始素材

`docs/` 下的兩個 PDF（**兩份在 2026-05-12 都已公開**，TIPO GPSS 可下載）：

| 檔案 | 實際頁數 | 狀態 |
|------|----------|------|
| （已移除）公報封面 PDF | 1 頁 | 純掃描圖片無文字層 |
| （已移除）審查意見通知函 PDF | 2 頁 | 有文字層 |

> 2026-09-26：公開 repo 前已刪除這兩份真實文件，下列案件事實改為虛構化識別碼（與 `data/cases/CASE-DEMO-001` 一致）。
> 2026-12-23：連同發明內容、名稱、日期、請求項和被指摘的用語也全部換掉，現在的 `CASE-DEMO-001`、`sample_oa_tw.txt` 與 seed 都是虛構的，和那件真實案子無關。

**OA 案件事實**：
- 申請案號：113999017，發文日 民國 114 (2025) 年 8 月 18 日，發文字號 11499000070
- 申請人：昕澄科技股份有限公司
- 公開號：TW 209900000，公開日 民國 115 (2026) 年 3 月 16 日
- 名稱：依離場時間排序之停車場充電方法及系統
- IPC：B60L53/60、B60L53/68
- 唯一瑕疵：**請求項 9「該備援車位」缺先行詞 → §26-2 明確性**
- 請求項 1~8、10：目前未發現不予專利理由
- 答辯期限：文到次日起 2 個月內（早已過期，今天 2026-05-12）

---

## 3. Phase A — 已完成的修改（讓 TW 中文 OA 跑得通）

### 改動清單（6 個檔案）

| 檔案 | 行數參考 | 改動內容 |
|------|----------|----------|
| `backend/shared/models.py` | L35-43 | `RejectionType` enum 新增 `ANTECEDENT_BASIS = "antecedent_basis"`（TW §26-2 缺先行詞子類） |
| `backend/patent_db/seed.py` | L81-141 新增節 | 種入 **TW209900000** 完整 patent（10 項 claims）；請求項 9 故意保留「該備援車位」匹配 OA 指摘；其他項用語前後一致 |
| `backend/ai_engine/oa_analyzer.py` | 多處 | (a) `_PARSE_OA_SYSTEM` 加 TW 專利法 → enum 對照表 + 中英文語言保留指令<br>(b) `_DRAFT_SYSTEM_TEMPLATE` 加語言/管轄域感知 + antecedent_basis 三種補救方案模板（改「一」+用語、定義併入上位項、改依附關係）<br>(c) `_CITATION_PATTERNS` 加 `專利法第N條第M項` + 9 碼 TW 公開號<br>(d) 新增 `_STATUTE_WHITELIST` 與 `_is_statute()`，讓 OA 引述的法條（`專利法第26條第2項`、`35 U.S.C. § 103`）不會被驗證器砍成 `[CITATION_REMOVED]`<br>(e) 新增 `extract_received_date()`，解析 `中華民國 NNN 年 N 月 N 日` / ISO / `Mailing Date: YYYY-MM-DD` 三種格式 |
| `backend/ai_engine/llm_client.py` | `_mock_parse_oa` / `_mock_draft` | Mock LLM 新增 (a) TW §26 先行詞路徑優先序（自動抓「請求項 N」）；(b) `_mock_draft` 對 `antecedent_basis` 回傳完整 TIPO 申復書格式 |
| `data/oa_samples/sample_oa_tw.txt` | 新檔 | 從 PDF 萃取後手動清整的繁體中文 OA，可直接貼進前端 Analyze 表單 |
| 已清理 | — | 刪掉我探索期建立的暫存檔 `docs/_oa.pdf`、`docs/_oa.txt`、`docs/_patent.pdf`、`docs/_patent.txt` |

### 設計決策（為什麼這樣做）

- **`ANTECEDENT_BASIS` 獨立 enum，不併入 `INDEFINITENESS_112`**：因為補救方案不一樣（明確性可能要重寫整段，缺先行詞只要加「一」就好），下游 draft step 要能分流。
- **`_STATUTE_WHITELIST` 例外**：TW 申復書一定要寫「專利法第26條第2項」這種法條引用，原本 verifier 把這些當「不在 grounded set」全砍掉，會把申復書掏空。法條來自 OA 自身且公開可驗證，加白名單是合理例外。
- **`extract_received_date()` 優先序**：先抓 ROC 民國日期（TIPO 公文格式），再抓 USPTO `Mailing Date:`，最後 fallback 任意 ISO 日期。**`make_oa_document()` 已改成呼叫這個 helper**，所以 deadline 是用真實 OA 日期算的，不是 `datetime.now()`。

### 驗證結果（mock 模式）

```
TW OA end-to-end smoke test (LLM_MODE=mock)
============================================================
OA received_date  : 2025-05-29T09:00:00+00:00   ← 從「中華民國 114 年 5 月 29 日」抓出 ✓
OA rejections     : 1
  - rej-1 type=antecedent_basis claims=[9] conf=0.93 ✓

Drafts            : 1
  strategy:  請求項9之「該備援車位」缺先行詞，係屬專利法第26條第2項之記載瑕疵...
  citations: ['[GROUNDED_REF_1]', '專利法第43條第2項', '專利法第26條第2項'] ← statute 沒被砍 ✓
  draft_text: 申請人謹依鈞局民國114年5月29日（114）智專一（作）05150字第11499000070號審查意見通知函...

RAG hits (mock embeddings, 仍可辨識):
  - TW209900000#claim_2  ← seed 的新 patent 被檢索到 ✓
  - TW209900000#claim_3

Deadline          :
  statutory       : 2025-07-28T23:59:00+08:00   ← +60 天，落星期一不需 roll forward ✓
  recommended     : 2025-07-21T23:59:00+08:00
  warnings        : ['⛔ DEADLINE PASSED 288 days ago.']   ← 對的，今天是 2026-05-12 ✓
```

**US 既有樣本回歸測試也通過**：US OA 仍回 §103 + §102 兩條 rejection，新版 `extract_received_date()` 也正確抓出 `Mailing Date: 2025-04-15`。

### 跑真 Ollama 的方式

```bash
# 確認 Ollama 已 pull llama3.1:8b 並 serve 在 :11434
bash scripts/start_minimal.sh          # backend :8010
cd frontend && npm run dev             # UI :5173
```

Analyze 頁輸入：
- 案號：`CASE-2025-TW-001`
- 目標專利：`TW209900000`
- OA 內容：複製 `data/oa_samples/sample_oa_tw.txt` 全文

想讓 RAG 更精準排序：
```bash
EMBEDDING_BACKEND=bge-m3 bash scripts/start_minimal.sh
# 多語言 BGE-M3 會把 TW209900000#claim_1/9 排到前面（mock 雜湊 embedding 會排第一名給雜訊）
```

---

## 4. Phase B — 進行中：生成 30 份合成案例

### 使用者意圖（原句）

> 「可以幫我生成裡面文件可能的內容嗎  經過研究 我想生成30份類似我的產品需要的報告  包含專利內容文件和初審複審駁回書」

**解讀**：要 30 組假造但擬真的案例，每組包含：
- 1 份**專利文件**（TW 公開公報風格：title + 摘要 + claims + spec + IPC + 申請人 + 公開號）
- 1 份**初審審查意見通知函**（TIPO 格式）
- **約 6-8 組**另外含**再審查核駁審定書（複審駁回書）**，演示完整 prosecution timeline

用途：餵進 PatentMind demo corpus，讓 RAG 有變化、parse_oa 能展示多種 rejection_type、deadline 演示多個 ROC 日期。

### 30 案 Taxonomy（已規劃好，待產出）

| # | 技術領域 | 公開號 | 主要 Rejection | 受影響請求項 | 含複審？ |
|---|---------|--------|----------------|--------------|---------|
| 1 | 電動車充電站充電管理（已存在於 seed） | TW209900000 | §26-2 antecedent_basis | [9] | ❌ |
| 2 | 電動車電池熱管理 | TW202612345 | §22-2 進步性 | [1,2,3] | ❌ |
| 3 | 太陽能逆變器 MPPT | TW202611234 | §22-2 + §26-2 | [1-5, 7] | ✅ |
| 4 | 風力發電葉片設計 | TW202609876 | §22-1 新穎性 | [1,4] | ❌ |
| 5 | BMS / SOC 估測 | TW202608765 | §22-2 進步性 | [1-3] | ❌ |
| 6 | 智慧電網需量反應 | TW202607654 | §26-4 支持要件 | [6,7] | ❌ |
| 7 | 無線充電線圈對位 | TW202606543 | §22-2 進步性 | [1,2,5] | ✅ |
| 8 | LED 驅動 IC | TW202605432 | §22-2 進步性 | [1] | ❌ |
| 9 | 半導體封裝散熱 | TW202604321 | §26-1 揭露不充分 | [3,4] | ❌ |
| 10 | 5G 毫米波天線陣列 | TW202603210 | §22-2 進步性 | [1,2] | ❌ |
| 11 | IoT 低功耗廣域 (LPWAN) | TW202602109 | §22-1 新穎性 | [1] | ❌ |
| 12 | AI 製造瑕疵檢測 | TW202601098 | §22-2 + §26-2 | [1,3,8] | ✅ |
| 13 | LiDAR 點雲處理 | TW202600987 | §24 法定不予（純演算法） | [10] | ❌ |
| 14 | 醫療 CT 影像分析 | TW202598765 | §22-2 進步性 | [1-4] | ❌ |
| 15 | 穿戴式生理感測 | TW202597654 | §26-2 antecedent_basis | [5] | ❌ |
| 16 | 智慧手錶心率演算法 | TW202596543 | §22-2 進步性 | [1,2,3] | ✅ |
| 17 | 手術機器人控制 | TW202595432 | §26-4 支持要件 | [7] | ❌ |
| 18 | 藥物緩釋微粒 | TW202594321 | §22-2 進步性 | [1] | ❌ |
| 19 | 生物可降解骨支架 | TW202593210 | §22-1 新穎性 | [1,2] | ❌ |
| 20 | 食品保鮮包裝 | TW202592109 | §22-2 進步性 | [1-3] | ❌ |
| 21 | 鋰電池電解液添加劑 | TW202591098 | §22-2 + §26-2 | [1,4,5] | ✅ |
| 22 | 固態電池正極材料 | TW202590987 | §22-1 新穎性 | [1] | ❌ |
| 23 | 氫燃料電池雙極板 | TW202589876 | §22-2 進步性 | [1,2,3] | ❌ |
| 24 | 海水淡化薄膜 | TW202588765 | §22-2 進步性 | [1,5] | ❌ |
| 25 | 廢水處理光觸媒 | TW202587654 | §26-1 揭露不充分 | [3] | ❌ |
| 26 | 半導體蝕刻氣體 | TW202586543 | §22-2 進步性 | [1] | ✅ |
| 27 | 光阻劑配方 | TW202585432 | §22-1 新穎性 | [1,2] | ❌ |
| 28 | 量子點顯示器 | TW202584321 | §22-2 進步性 | [1,2,3] | ❌ |
| 29 | 折疊手機鉸鏈 | TW202583210 | §26-2 antecedent_basis | [4,8] | ❌ |
| 30 | 機器手臂力回饋 | TW202582109 | §22-2 + §32 一案兩請 | [1] | ✅ |

**複審共 7 案**：3, 7, 12, 16, 21, 26, 30。

**Rejection 類型分布**：
- §22-1 新穎性: 5 案（4, 11, 19, 22, 27）
- §22-2 進步性: 12 案（2, 5, 7, 8, 10, 14, 16, 18, 20, 23, 24, 28）
- §26-1 揭露不充分: 2 案（9, 25）
- §26-2 明確性 / antecedent_basis: 3 案（1, 15, 29）
- §26-4 支持要件: 2 案（6, 17）
- §24 法定不予: 1 案（13）
- §32 一案兩請: 1 案（30）
- 多重 rejection（§22-2 + §26-2）: 4 案（3, 12, 21, 30）

### 計畫的檔案產出結構

```
data/cases/
├── synthetic_cases.py        # 主要：CASES = [dict × 30] + render_*() helpers
├── manifest.json             # 30 案 index（case_id, title, rejection types, has_reexam）
└── CASE-DEMO-NN/             # 30 個 folder（NN = 01..30）
    ├── patent.txt            # TW 公開公報風格全文（title/摘要/claims/說明書節錄）
    ├── oa.txt                # 初審審查意見通知函（TIPO 格式 2 頁）
    └── reexam.txt            # 僅 7 案有：再審查核駁審定書

scripts/
└── render_cases.py           # 從 synthetic_cases.py 寫出上述 folder + manifest.json
```

每個 dict 大致長這樣（簡化版）：
```python
{
    "case_id": "CASE-DEMO-002",
    "patent": {
        "patent_no": "TW202612345",
        "title": "電動車電池模組之相變化熱管理裝置",
        "abstract": "...",                      # 2-4 句
        "claims": ["1. 一種...", ...],          # 5-8 項，含獨立 + 附屬
        "spec_text": "...",                     # 約 6-10 行，分節
        "filing_date_roc": (113, 5, 12),
        "publication_date_roc": (115, 4, 1),
        "ipc": ["H01M10/65"],
        "applicants": ["某某能源科技股份有限公司"],
        "inventors": ["王某", "李某"],
        "jurisdiction": "TW",
    },
    "oa": {
        "doc_type": "初審審查意見通知函",
        "date_roc": (114, 6, 15),
        "doc_no": "11420654321",
        "examiner": "張某某",
        "response_months": 2,
        "rejections": [{
            "statute": "專利法第22條第2項",
            "rejection_type": "103_obviousness",
            "affected_claims": [1, 2, 3],
            "cited_prior_art": ["TW201912345", "US10123456"],
            "argument": "...",                  # 2-3 句審查官論點
        }],
    },
    "reexam": None,  # 或 dict（同 oa 結構但 doc_type="再審查核駁審定書"）
}
```

---

## 5. 接手者的具體下一步

**TaskList 目前狀態**：
- #1~#6：✅ 全部完成（Phase A）
- #7 Draft 30-case taxonomy → ✅ 已完成（taxonomy 表在本文件第 4 節）
- #8 Write synthetic_cases.py → 🚧 **in_progress（這就是接手點）**
- #9 Add render helpers + extractor script → ⏳ pending
- #10 Generate per-case files → ⏳ pending
- #11 Smoke-test 3 random new cases → ⏳ pending

### 接手步驟

1. **創建 `data/cases/synthetic_cases.py`**
   - 一個 `CASES: list[dict]` 包 30 個 case
   - 每個 case 用上面的 dict 模板
   - 直接逐案撰寫（按 taxonomy 表的順序），確保 claims 與 rejection 在語意上吻合（例如 §26-2 antecedent_basis 的 case，claims 中要真的有一個沒先行詞的用語）

2. **同檔加 render 函式**
   - `render_patent_text(case) -> str`：產出 TW 公開公報風格文字
   - `render_oa_text(case) -> str`：產出 TIPO 初審通知函格式（可參考 `data/oa_samples/sample_oa_tw.txt` 的版面）
   - `render_reexam_text(case) -> str`：產出再審查核駁審定書格式

3. **創建 `scripts/render_cases.py`**
   ```python
   # 偽碼
   from data.cases.synthetic_cases import CASES, render_patent_text, render_oa_text, render_reexam_text
   for case in CASES:
       folder = Path(f"data/cases/{case['case_id']}")
       folder.mkdir(parents=True, exist_ok=True)
       (folder / "patent.txt").write_text(render_patent_text(case), encoding="utf-8")
       (folder / "oa.txt").write_text(render_oa_text(case), encoding="utf-8")
       if case.get("reexam"):
           (folder / "reexam.txt").write_text(render_reexam_text(case), encoding="utf-8")
   # 再產出 manifest.json
   ```

4. **跑一次 `python scripts/render_cases.py`**，檢查產出。

5. **冒煙測 3 個 random case**（mock 模式即可，不需要 Ollama）：
   - 選一個 §26-2、一個 §22-2、一個有複審的
   - 用 Phase A 的 `_orchestrate_analysis` 同樣手法測 parse_oa 是否分類正確、deadline 是否從 ROC 日期算出

### 重要約束（CLAUDE.md 提醒）

- ❌ 不要為了 demo 而違反 CLAUDE.md 鐵律（不要加 endpoint 跳過 redaction、不要 cross-user cache、不要把 mapping table 拉出 `data/`）
- ❌ 不要新建 `*.md` 文件（除非使用者明確要）。本 HANDOFF.md 是使用者明確要求的例外
- ❌ 不要加 emoji 到產出檔案（除非使用者要）
- ✅ 直接編現有檔案優於新建檔案，但 `data/cases/` 與 `scripts/render_cases.py` 是「合成資料目錄」的合理新建
- ✅ 中文檔案要 UTF-8（Windows 上 `python -c` 要 `PYTHONUTF8=1` 或 `io.TextIOWrapper`，否則 cp1252 會炸）

### Windows 環境眉角

- pdftoppm 不存在於這台機器；pdftotext 有（在 `C:\Program Files\Git\mingw64\bin\pdftotext.exe`）
- Chinese 檔名直接傳給 pdftotext 會 mojibake，要先 `cp` 到 ASCII 名再萃取
- Git Bash 與 PowerShell 都可用；本 session 使用 Bash 為主（透過 `Bash` tool，可跑 POSIX）

---

## 6. 一些尚未決定的事（如果使用者再被問可以幫忙釐清）

- 30 案的**目標格式**：目前計畫產出 plain text。如果要產出 PDF（更像原始素材），需另外裝 ReportLab/WeasyPrint，POC 沒這個依賴。建議先 plain text，要 PDF 再說。
- 每個 patent 的**完整 spec_text 篇幅**：原始 TW209900000 的說明書 46 頁，合成 30 份各 46 頁不現實。計畫每份產 ~8-12 行 spec_text（足夠 RAG chunking + retrieval 演示）。
- 是否**真的種進 RAG**：seed.py 加 30 patent 進去會讓 RAG 在 demo 時動作慢一些（首次 embedding）。可以保留為「optional 載入」，預設只跑既有 4 個 demo patent + TW209900000。

---

## 7. 截至這個視窗結束的檔案 git 狀態

```
M README.md                          ← 不是這個 session 改的，session 開始前就 M
M backend/ai_engine/llm_client.py    ← 本 session Phase A 改
M backend/ai_engine/oa_analyzer.py   ← 本 session Phase A 改
M backend/patent_db/seed.py          ← 本 session Phase A 改
M backend/shared/config.py           ← 不是這個 session 改的
M backend/shared/models.py           ← 本 session Phase A 改 RejectionType enum

新增（未追蹤）：
?? data/oa_samples/sample_oa_tw.txt  ← Phase A 新增
?? HANDOFF.md                        ← 本檔
?? backend/minimal/                  ← session 開始前就存在
?? docs/MVP_DEMO.md                  ← session 開始前就存在
?? docs/初審審查意見通知函.pdf        ← 原始素材
?? docs/專利文件.pdf                  ← 原始素材
?? scripts/smoke_test.py             ← session 開始前就存在
?? scripts/start_minimal.sh          ← session 開始前就存在
?? frontend/package-lock.json        ← session 開始前就存在
?? .analyze_result.json              ← session 開始前就存在
```

**本 session 沒有 commit**。Phase A 改動全部在 working tree。

---

## 8. 給接手 Claude 的一句話

> Phase A 已驗證可跑，請從第 5 節的步驟 1 開始：直接動手寫 `data/cases/synthetic_cases.py` 的 CASES list，按第 4 節 taxonomy 表逐案造資料。先不用太完美，30 案造完後再回頭微調。沒問題就接著做 render + extractor + 冒煙測。Mock 模式（`LLM_MODE=mock EMBEDDING_BACKEND=mock VECTOR_BACKEND=memory`）就足夠驗證，不用 Ollama。

---

# 2026-05-30 session — Phase 1 + Day 1-6 wrap-up

> 這 session 把 POC 推進到「下週可上線 internal demo」狀態。
> 11 commits 落地，pytest 12/12 + vite build 全綠。
> Section 0-8 是 2026-05-12 的歷史，下面 9-15 是這 session 的全部產出。
> Section 12 (presenter notes) 是 demo 當天直接念的台本。

## 9. 完成的 commit (11 個，都在 local feature/patentmind-poc — 卡 push auth 見 §11)

```
0dfdfca Day 6: mock LLM rewrite (53% → 100% rejection_type) + ngrok demo helper
a343cea Day 5: Sentry observability — backend + frontend (env-gated, no-op without DSN)
17613af Day 4: one-click local demo launcher + pre-demo smoke validator
06d2ef6 Day 3: frontend polish — landing page, error/empty/loading UX, toast
73c1245 Day 2B: drag-drop PDF upload UI + preview pane
3552e50 Day 2A: PDF/DOCX upload endpoint with Vision OCR fallback
b93354a Day 1B: eval harness over 30 synthetic cases
3c1adae Day 1A: wire real Anthropic LLM (LLM_MODE=anthropic)
7153e89 Phase 1C: pytest + Playwright + GitHub Actions CI + pre-commit
3e26e35 Phase 1B: real Tailwind build + shadcn foundation + router + i18n + dark mode
0f7cb74 Phase 1A: docker-compose infra + env template + config knobs
```

### Per-commit summary
- **Phase 1A**: docker-compose (PG/Redis/Qdrant 都 loopback-bound + healthchecked), `.env.example` 全改, JWT secret runtime guardrail (非 mock/test 模式若用 placeholder 啟動會 raise)
- **Phase 1B**: 移除 Tailwind CDN → 正規 Vite+PostCSS, shadcn Button + cn helper + components.json, react-router-dom v6 routes (/login /analyze /audit /cases), ThemeProvider (localStorage-backed, FOUC-proof), react-i18next (zh-TW default + en fallback)
- **Phase 1C**: `pyproject.toml` (pytest + ruff + mypy), `tests/` (6 pytest passes), Playwright config + 1 smoke spec, `.github/workflows/ci.yml` (3 parallel jobs, main-safe concurrency), `.pre-commit-config.yaml`
- **Day 1A**: `AnthropicLLM` (AsyncAnthropic, Sonnet 4.6 reasoning + Haiku 4.5 cheap/verifier, prompt caching ephemeral on system, retry-after RFC 7231 HTTP-date parsing, threadsafe `_session_usage`, defense-in-depth confidential routing 3 層), `_MODEL_PRICING_USD_PER_M` 真實 Anthropic 價格表
- **Day 1B**: `scripts/eval_cases.py` 跑 30 案 → 寫 `data/eval_results/<TS-uuid6>/{CASE-DEMO-NN.json, REPORT.md}` (mode mock | anthropic, asyncio.gather + Semaphore, hermetic in-process orchestrator)
- **Day 2A**: `POST /v1/oa/upload` multipart (max 30MB, content-type whitelist), AI engine `/v1/ai/extract_text` (base64 JSON), `pdf_parser.extract_pdf_text` (PyMuPDF + bounded-parallel Vision OCR), `python-docx`. Defense-in-depth: gateway refuse confidential cases → AI engine 也 refuse → AnthropicLLM.vision_ocr 也 refuse
- **Day 2B**: `OAUpload.jsx` (state machine: idle→file-selected→uploading→server-extracting→success/error), XHR upload progress + real cancel, PDF preview via `<embed>`, integrated into `Analyze.jsx` as additive path (toggle 「📋 改貼文字」保留 fallback)
- **Day 3**: Login 變正規 landing (gradient hero + 4 value bullets + role cards w/ hover lift), `ErrorBanner` (8 status codes — 401 給登入按鈕, 429 給 30s countdown), `Skeleton`/`SkeletonText`/`SkeletonCard`/`EmptyState`/`toast`, /cases 變正式 coming-soon, favicon SVG + meta description + theme-color
- **Day 4**: `scripts/start_demo.sh` (python deps check → ai_engine + gateway + seed + frontend → auto-open browser → Ctrl+C tear-down), `scripts/smoke_demo.sh` (6-step pre-demo e2e validator)
- **Day 5**: `backend/shared/observability.py` (init_sentry with FastAPI + Starlette integrations), `frontend/src/lib/sentry.jsx` (initSentry + SentryErrorBoundary with friendly fallback UI), env-gated VITE_SENTRY_DSN / SENTRY_DSN
- **Day 6**: `_mock_parse_oa` 重寫 — 改正 5 個 weakness (102_novelty TW Chinese, other / 101 catch, multi-rejection emission, parsed affected_claims, antecedent_basis 近鄰判斷)；`scripts/start_ngrok.sh` 單 tunnel 暴露 frontend

## 10. 怎麼跑 — one-click demo

### 最常用 (mock 模式，不用 key)
```bash
bash scripts/start_demo.sh
# Auto: deps → ai_engine:8011 → gateway:8010 → seed → vite:5173 → open browser
# Ctrl+C cleanup all 3

# 另一 terminal:
bash scripts/smoke_demo.sh
# 6 GREEN = demo ready
```

### Real LLM (週日 key 到手後)
```bash
ANTHROPIC_API_KEY=sk-... bash scripts/start_demo.sh
# 自動切 LLM_MODE=anthropic (start_demo.sh 偵測 env)

# 跑 30 案 real LLM eval (對比 mock baseline):
ANTHROPIC_API_KEY=sk-... python scripts/eval_cases.py --mode anthropic
# 預計 token cost ~$2-5 (30 案 × ~50K tokens with cache)
# 報告: data/eval_results/<ts>/REPORT.md
```

### Remote demo audience
```bash
# Terminal 1:
bash scripts/start_demo.sh
# Terminal 2:
bash scripts/start_ngrok.sh
# → 印 https://<random>.ngrok.app URL，audience 開這個
```

## 11. Push status — 卡 GitHub auth (你還沒修)

Remote `<舊的私人 remote>`，password auth 已被 GitHub 停用。**11 commit 卡 local，沒 backup**。

修法（任一即可）：
1. **PAT (Personal Access Token)** — 最快
   ```bash
   # GitHub → Settings → Developer settings → Personal access tokens → Generate (scope: repo)
   git remote set-url origin https://<USER>:<TOKEN>@github.com/<OWNER>/<REPO>.git
   git push
   ```
2. **SSH key**
   ```bash
   ssh-keygen -t ed25519 -C "your@email.com"   # 貼 ~/.ssh/id_ed25519.pub 到 GitHub SSH keys
   git remote set-url origin git@github.com:<OWNER>/<REPO>.git
   git push
   ```
3. **GitHub CLI**
   ```bash
   gh auth login
   gh repo set-default <OWNER>/<REPO>
   git push
   ```

修好告訴下個 Claude session 「push 修好了」，它會幫推。

## 12. Demo presenter notes — 拿來直接念

### 12.1 Pre-demo checklist (T-30 min)

- [ ] `git pull` 最新（push 修好的話）
- [ ] 確認 `.env`: `JWT_SECRET` 不是 placeholder + `ANTHROPIC_API_KEY` 有值
- [ ] `bash scripts/start_demo.sh` — 等「Demo ready」訊息
- [ ] `bash scripts/smoke_demo.sh` — 6 個 GREEN
- [ ] 瀏覽器 http://localhost:5173 — 登入 Alice 跑一次確認流暢
- [ ] `docs/初審審查意見通知函.pdf` 放桌面備用
- [ ] 若用 ngrok：`bash scripts/start_ngrok.sh`，URL 貼 chat

### 12.2 The pitch (5 分鐘)

1. **問題 (1 min)** — 台灣 TIPO 每年 71,965 件專利申請 (2025 數字), 平均 8 個月才收到第一次 OA, 律師收到 OA 必須 2 個月內答辯, 每件人工平均 4-8 小時; 案件量+人力不足 → 答辯品質下滑風險
2. **解法 (1 min)** — PatentMind = OA 答辯草擬 AI 助手, 上傳 OA PDF → 自動 (a) 分類核駁理由 (b) RAG 找佐證 (c) 起草申復書 (d) 算法定期日, 律師審核+簽核+送件, AI 是放大器不取代律師
3. **差異化 (1 min)** — vs 競品 DeepIP / Solve Intelligence / Harvey / Lexis+ Protégé:
   - **TW 特化**: 中文 OA + 民國日期 + TIPO 公文格式 + 第26條第2項先行詞獨立 enum
   - **隱私可控**: redaction (Q10) + audit chain (Q13) + 機密案件強制地端 LLM (Q15)
   - **可驗證**: 每段 citation 必來自 grounded set (Q14), 防 hallucination
4. **架構 (1 min)** — 厚 Gateway + AI Engine 分層 (Q1+FU), 8 條鐵律 (CLAUDE.md §4)
5. **狀態 (1 min)** — POC 已 30 案 corpus + 真 Anthropic 接通 + PDF upload 含 Vision OCR + 一鍵 demo

### 12.3 The demo (5-10 分鐘) — 照順序操作

**段 1: Landing + login (30s)**
- 開 http://localhost:5173 — 看 gradient hero + value bullets
- 點 Alice (Attorney, tenant_a)
- 講: 「Bob paralegal 同租戶但案件 ACL 不同; Carol IT admin 無 case 權限; Dave auditor 只能讀 audit」

**段 2: 上傳 OA + 分析 (3-5 min)** — 核心 demo
- 拖 `docs/初審審查意見通知函.pdf` 到 drop zone
- 看 PDF preview (左) + status pane (右) 出現
- 點「上傳」— 進度條
- 講: 「PyMuPDF 萃取, 掃描頁 fallback 到 Claude Vision OCR」
- 出 success: 「已抽出 2 頁 / 1234 字」
- 點「使用此文字」— textarea 自動填
- 點「預覽 redaction」— 看 PII + 客戶識別碼被 redact (Q10)
- 點「分析 OA」— RunningPanel 動畫 (mock 即時; real LLM 約 30-60 秒)
- 出結果:
  - **Deadline card**: 2025-07-28 (從民國 114 年 5 月 29 日算出 +60 天)
  - **Rejection block**: antecedent_basis, claim=[9], confidence 0.93
  - **Examiner argument**: 中文原文
  - **RAG**: TW209900000#claim_2 (我們種的 patent, retrieval 命中)
  - **Draft**: 完整 TIPO 申復書格式, DraftEditor 可逐句簽核 (Q16)

**段 3: Audit + chain verify (1-2 min)** — 合規賣點
- 登出，登入 Dave (Auditor)
- 進 /audit → 看剛才兩筆 (upload + analyze) 都記錄
- 注意 `mask 規則` 欄 — 證明 redaction 真的觸發
- 注意 `policy` 欄 — 證明 authz/quota/RPM 都 pass
- 點「驗證 hash chain」— 綠燈 + 「N 列全部通過 hash 驗證」
- 講: 「Production 加 S3 Object Lock 每小時封存」

**段 4: 案件 ACL (30s)** — 隱私賣點
- 登出，登入 Carol (IT Admin, tenant_b)
- 嘗試輸入 CASE-2025-001 (tenant_a 的) + 分析
- 看 ErrorBanner 「您沒有此案件的存取權限」
- 講: 「防線在 gateway middleware (Q12), AI Engine 永遠收不到請求」

### 12.4 邊角值得提

- **Citation 必須 grounded**: verifier 砍編造引用 (Q14)
- **機密案件強制地端 LLM**: case_id 以 `-CONF` 結尾自動 route Ollama (Q15)
- **30 案 eval**: `python scripts/eval_cases.py --mode mock` 0.2s 出 markdown 報告
- **Sentry 接好 no-op**: 設 `SENTRY_DSN` 即啟用

### 12.5 Backup plan

| 故障 | 備案 |
|------|------|
| Anthropic API 掛 | mock mode 仍 work — 「切回 mock 證明架構解耦」 |
| Vite 卡 | refresh, 不行就 Ctrl+C + 重啟 start_demo.sh |
| PDF upload 失敗 | 改貼文字 toggle, 貼 `data/oa_samples/sample_oa_tw.txt` 內容 |
| Backend 死 | 看 `tmp/gateway.log` / `tmp/ai_engine.log`, 通常重啟 |
| Backend 起不來 | 確認 `.env` JWT_SECRET 不是 placeholder (Day 1A guardrail) |
| ngrok 限速 | free tier 同時 1 條 tunnel, 多人連會慢 — 用螢幕分享代替 |

## 13. External research (2026-05-30 web search snapshots)

### 13.1 Taiwan TIPO market 2025
- 71,965 patent applications (-1% YoY), 97,411 trademark (+8% YoY)
- First OA average: 8 months (improved from 2024)
- Total pendency: 13.8 months
- Foreign filings +0.6%, domestic -2.7% — foreign 比重持續增加
- **Implication**: 外國申請 → 英/日文 OA 需 TW 律師翻譯, i18n + 多語言 LLM 很重要

### 13.2 Competitive landscape

| 工具 | 形式 | 價格 | 強項 | 弱項 |
|------|------|------|------|------|
| **Harvey** | Web | $1000+/user/mo | broad legal, Assistant+Vault+Workflow, AmLaw 採用 | 不是 patent-specific, $$$ |
| **Westlaw/CoCounsel** | Web+Word | $200-500/user/mo | source-grounded, patent 模組 | US-focused, 無 TW |
| **Lexis+ Protégé** (rebranded Feb 2026) | Web | $200-400/user/mo | source-grounding | US-focused |
| **DeepIP** | Word add-in | n/a | full-lifecycle patent, drafting→prosecution | 無 on-prem |
| **Solve Intelligence** | Web | n/a | browser-based, claim charts + figures | 無 TW 中文, 無 on-prem |
| **PatentPal** | Web | <$1000/mo | terminology + flow diagrams | paralegal 為主, 非 OA |
| **PatentMind (us)** | Vite SPA | TBD | **TW-specific + on-prem + redaction + audit chain + grounded citations** | POC, 未實戰 |

**Pitch 差異化**:
- vs Harvey/Westlaw/Lexis: 「他們是 general legal, patent 不是核心」
- vs DeepIP/Solve: 「美式 prosecution 為主, 沒 TW §22/§26/§32 分類, 沒民國日期, 沒 TIPO 公文」
- 我們: 「TW 事務所專用 + 合規 + 機密不上雲 + 開放 30 案 baseline」

### 13.3 Anthropic 最佳實務 (對我們 demo / prod 直接相關)

**Prompt caching (Day 1A 已接好)**
- TTL: 預設 5 分鐘 (2026 初從 60 分鐘改的; 某些 workload cost +30-60%)
- 1 小時 cache 額外付費可用 (API/Bedrock/Vertex/Foundry)
- 我們把 patent-specific system prompt (2-4 KB) 標 ephemeral cache_control → 重複 case 第二次省 ~25% cost
- Workspace-level isolation (Feb 5, 2026): demo+prod 同 key 可控

**1M context window (Sonnet 4.6, GA March 2026)**
- 我們 oa_analyzer 一次只塞 OA + top-3 RAG hits (~10K tokens) — headroom 大
- 未來可一次塞整本 spec (~46 頁約 30K tokens) 給 draft step → 引用更準

**Batch API (50% cost savings, 300K output tokens beta)**
- 適合 eval pipeline: 30 案 batch → 一次 submit、隔天拿結果
- 適合定期 audit: 律師事務所每月把過去所有案件 re-analyze 看新 prior art

**Pricing (week 1 launch budget)**
- Sonnet 4.6: $3/M input + $15/M output, cache 90% off + batch 50% off
- Haiku 4.5: $1/M input + $5/M output (我們的 verifier + Vision OCR)
- 30 案 eval (real, no batch, no cache): ~$2-5
- 100 案/天 prod (with caching + batch): ~$5-10/day

**Sources** (research done 2026-05-30):
- [Union Patent TIPO 2025 stats](https://en.unionpatent.com.tw/overview-of-2025-taiwan-patent-and-trademark-filing-statistics)
- [DeepIP vs Solve Intelligence comparison](https://www.lexology.com/library/detail.aspx?g=a945581a-89b2-45ca-9a37-894711af9cdc)
- [Best AI Patent Drafting Tools 2026](https://blog.patentext.com/blog-posts/best-ai-patent-drafting-tools)
- [Claude prompt caching docs](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)
- [Claude Sonnet 4.6 1M context guide](https://www.aiforanything.io/blog/claude-sonnet-4-6-1m-context-window-guide)
- [Anthropic 1M context GA announcement](https://dev.to/onsen/claudes-1m-context-window-is-now-generally-available-95f)

## 14. Next steps (週日 → 上線)

### 週日 (2026-05-31): real LLM smoke
1. 拿 ANTHROPIC_API_KEY → 加 `.env`
2. `bash scripts/start_demo.sh` → 看 「LLM_MODE=anthropic」 訊息
3. 上傳 `docs/初審審查意見通知函.pdf` → 看 real LLM output 品質
4. `python scripts/eval_cases.py --mode anthropic` → 跑 30 案 (~$2-5)
5. 比對 mock vs anthropic REPORT.md
6. 若 anthropic > 90% rejection_type + > 80% affected_claims → demo ready

### 週一 (2026-06-01): demo rehearsal
1. 跑 §12.3 demo flow (5-10 min)
2. 念 §12.2 talking points
3. 找朋友 mock 觀眾, 問會問什麼問題
4. 預備 §12.5 backup answers

### 週二-週六: buffer + soft launch
- T-3: 確認 internal 觀眾名單
- T-1: 重 smoke 一遍
- T-0: demo

### Phase 2 (上線後): production hardening
1. **Postgres audit** (current SQLite OK for pilot, swap > 1K rows/day)
2. **Redis cache** (Phase 2A 已開始 — 看 backend/gateway/redis_cache.py)
3. **Qdrant vector** (current numpy OK for < 1000 patents)
4. **OIDC** (Keycloak in docker-compose)
5. **Real PDF figure analysis** (Claude Vision 已接, 可擴大用途)
6. **Quality eval pipeline** (週/月律師抽樣評分)
7. **Prometheus + Grafana** (Sentry 是 error 層, 這是 metric 層)

## 15. 給接手 Claude 的一句話 (2026-05-30 版)

> POC 已推進到「下週可上線 internal demo」, 11 commit 落地但 push auth 卡 (§11). real LLM 路徑已接通但 demo 時還沒實機驗 (key 預定週日到手). 下個 session 優先序: (1) 確認 push 修好否 → push; (2) 真 LLM smoke (§14 週日 checklist); (3) demo rehearsal (§12 直接念); (4) 若還有時間 → Phase 2 chunks (從 backend/gateway/redis_cache.py 開始). §12 presenter notes 可以直接念給觀眾。

---

# 2026-06-01 session — Day 8 autonomous overnight sprint

> User asked for "資安和權限管理 + 前端 UIUX 產品等級 + 競品研究 + code review on
> everything" before going to sleep for 8 hours. This section documents what
> landed. 9 Day 8 commits, **120 pytests passing** (was 18 at session start),
> 0 breaking regressions on baseline.

## 16. Day 8 commit log

```
aa1e1e4 Day 8I: Security Chunks A/B post-review fixes — login rate limit + warnings
10775ee Day 8H: Security Chunk C — defense-in-depth headers + body caps + role gates
f389bc6 Day 8G: Security Chunk B — ACL bypass fix + audit row on every exit path (C-3 + H-7)
423520a Day 8F: Security Chunk A — lock front door (C-1 + C-2 + C-4 + H-8)
04071cf Day 8E: Three-pane Analyze workspace (UX_RESEARCH §5 #1 must-have)
95ad810 Day 8D: docs/UX_RESEARCH.md (competitor walkthroughs + workflow analysis)
9ac2356 Day 8C: Compat Refactor 3 — upstream-header auth for digiRunner front-line
492750f Day 8B: Compat Refactor 2 — first-class /v1/redact + /v1/audit/append
780bef3 Day 8A: Compat Refactor 1 — externalize prompts to YAML for Dify migration
```

Plus committed earlier this session: docs/SECURITY_AUDIT.md (30 findings), docs/UX_RESEARCH.md (8 must-have UX items).

## 17. What the Day 8 sprint accomplished

### digiRunner + Dify compatibility (user said "一定要能相容")
- **Day 8A**: All AI engine prompts (parse_oa / draft_response / verify_citations) moved from Python constants into `backend/ai_engine/prompts/*.yaml`. Dify workflows can `paste-import` these directly when migration happens. `GET /v1/prompts/{intent}` endpoint exposes them HTTP-style. Env-gated by `EXPOSE_PROMPT_API` (set false in prod once Dify import done).
- **Day 8B**: `/v1/debug/redaction_preview` promoted to first-class `/v1/redact` (deprecated alias kept with RFC 9745-compliant `Deprecation: @<unix>` header + Sunset + Link). New `/v1/audit/append` for digiRunner post-LLM hooks to push audit rows HTTP-style; `extra="forbid"` schema prevents identity forgery via body extras; `_AUDIT_APPEND_ROLES` whitelist.
- **Day 8C**: Gateway accepts `x-user-id` / `x-tenant-id` / `x-user-role` upstream headers from trusted IPs (digiRunner-validated identity), falls back to JWT for local dev. Role whitelist: AUDITOR / IT_ADMIN must come from local `_USERS` — upstream can only assert ATTORNEY / PARALEGAL (defense against confused-deputy via trusted-IP foothold). IPv4-mapped IPv6 normalized. CIDR rejected at config-load time (silent CIDR support would be a foot-gun). Boot guard refuses non-loopback trust without `UPSTREAM_AUTH_SHARED_SECRET` in non-mock mode.

### Product-grade UX (user said "前端 UIUX 要有產品等級")
- **Day 8D**: `docs/UX_RESEARCH.md` (2832 words, 56 URLs cited) — competitor walkthroughs (DeepIP / Solve Intelligence / Harvey / PatentPal / Lexis+ Protégé / Westlaw CoCounsel / NLPatent), patent attorney workflow analysis, 5-pattern UI library, 8 must-have + 6 nice-to-have UX recommendations with impact/effort ratings.
- **Day 8E**: Three-pane Analyze workspace (UX_RESEARCH §5 #1 must-have). Universal pattern across DeepIP / Solve / Patlytics — "tab switching" was the #1 cited UX pain. Desktop `≥xl`: 3-pane grid `[3fr 4fr 3fr]` (InputPane / DraftsPane / ReferencesPane), each scrolls independently, shared `activeRejectionId` state, sticky pane headers. Tablet/mobile `<xl`: tabbed single-column. `Analyze.jsx` slimmed 588 → 310 lines. Bundle +6KB raw / +1.5KB gz. ZERO new deps.

### Security + permission hardening (user said "資安和權限管理")
- **Day 8 audit deliverable**: `docs/SECURITY_AUDIT.md` — 30 findings (4 Critical, 8 High, 11 Medium, 7 Low) with file:line evidence + attack scenarios + recommended fixes + effort estimates.
- **Day 8F (Chunk A)**: Fixed C-1 (login mints token for any user_id with no credential — anyone reaching gateway could dump audit_dave's audit chain), C-2 (AI engine `:8011` had zero auth — anyone reachable could poison RAG / force public on -CONF / burn Anthropic budget), C-4 (JWT placeholder guardrail disabled in mock mode, which is the demo config), H-8 (login user enumeration via 404 vs 200). Added `_internal_headers()` on every gateway→AI engine httpx call; AI engine middleware refuses without `X-Internal-Token`. Demo passwords `demo-{user_id}` (sha256+salt+hmac.compare_digest; **POC ONLY** docstring per Day 8I), or `X-Demo-Secret` header for click-Alice frictionless UX (when `DEMO_LOGIN_SECRET` env set). `scripts/start_demo.sh` auto-generates secrets via `openssl rand` on first boot.
- **Day 8G (Chunk B)**: Fixed C-3 (ACL bypass — `auth.py` had a dead `_cached_body` read for body-bound case_id ACL that never fired; ACL silently passed for JSON POSTs omitting X-Case-Id) by gutting the branch + explicit `authorize_case_access(user, body.case_id)` after Pydantic parse. Fixed H-7 (invariant #4 violated on error path — only success/cache paths wrote audit row) via try/finally on every gateway endpoint. Added `_safe_audit_write` (swallows audit-DB errors so audit failure doesn't mask response). Header-vs-body case_id mismatch → 400 (confused-deputy defence).
- **Day 8H (Chunk C)**: SecurityHeadersMiddleware (CSP / HSTS / X-Frame-Options / X-Content-Type-Options / Referrer-Policy / Permissions-Policy on every response, even 4xx — clickjacking via 404 is still clickjacking). MaxBodySizeMiddleware (rejects > MAX_BODY_BYTES via Content-Length BEFORE Pydantic parse so 1GB attack doesn't burn memory). `extra="forbid"` + Pydantic `Field(..., max_length=N)` on every BaseModel. New `require_roles(*roles)` dependency factory. Role gates: /v1/oa/analyze + /v1/oa/upload + /v1/redact → ATTORNEY + PARALEGAL; /v1/quota → any; /v1/audit/* → AUDITOR. Env-driven CORS (specific methods+headers, no `*`). `LISTEN_HOST=127.0.0.1` default (was 0.0.0.0 — relied on dev firewalls).
- **Day 8I (post-review fixes)**: Login pre-auth rate limit (per-IP, default 10/min) — closes brute-force window on demo passwords. VITE_DEMO_LOGIN_SECRET loud warning ("dev builds only — vite inlines into JS bundle"). sha256 docstring loud warning ("POC ONLY — switch to argon2id/bcrypt for real user passwords").

### Code review on EVERYTHING (user mandate)
Each chunk got a dedicated reviewer agent before commit:
- Phase 1A/B/C (earlier sessions): 3 reviewers
- Day 1A LLM wiring: reviewer (threadsafe / retry-after / etc.)
- Day 1B eval harness: reviewer (concurrency / badness comparison / etc.)
- Compat Refactor 1/2/3: 3 reviewers (Day 8 ran with stale-base mitigation)
- Security Chunks A+B combined: reviewer (verdict "Ship as-is, 6 Important deferred")
- Day 8I addresses the 3 highest-impact Important findings; remaining 3 are documented design tradeoffs

## 18. Status snapshot (post Day 8I)

| Metric | Value |
|---|---|
| pytest | **120 passed** (1 warning, pre-existing pydantic protected_namespace, silenced for AuditEntry+CostMeta in 8H) |
| Frontend build | `vite build` 269 → 275 KB (+6KB raw, +1.5KB gz) |
| Local commits ahead of origin | **22** (still NOT pushed — auth issue from §11 not resolved) |
| Compat-with-digiRunner+Dify | All Hard Blockers from `docs/COMPAT_AUDIT` resolved (prompts externalized, /v1/redact + /v1/audit/append first-class, upstream-header auth ready). Migration plan ready in §16-17. |
| Security findings closed | 4/4 Critical (C-1 C-2 C-3 C-4) + 4/8 High (H-1 H-2 H-6 H-7 H-8) + 2/11 Medium (M-1 M-9) |
| Security findings open | 4/8 High (H-3 H-4 H-5 — chunk D never spawned) + 9/11 Medium + 7/7 Low |
| UX recommendations shipped | 1/8 must-have (#1 three-pane). 7 must-have + 6 nice-to-have remaining. |

## 19. What you should do when you wake up

### 1. Push to origin (still blocked — §11 has 3 recipes)
22 commits sit local. Until pushed, lose laptop = lose 1 weekend of work.
```bash
# Pick one of:
git remote set-url origin https://<USER>:<PAT>@github.com/<OWNER>/<REPO>.git && git push
# OR set up SSH and: git remote set-url origin git@github.com:<OWNER>/<REPO>.git && git push
# OR: gh auth login + git push
```

### 2. Get the Anthropic API key into `.env`
Day 8F's `scripts/start_demo.sh` auto-generates JWT_SECRET / INTERNAL_TOKEN /
DEMO_LOGIN_SECRET on first boot. ANTHROPIC_API_KEY you set manually:
```bash
echo "ANTHROPIC_API_KEY=sk-ant-..." >> .env
bash scripts/start_demo.sh   # auto-detects key → switches LLM_MODE=anthropic
```
Then `python scripts/eval_cases.py --mode anthropic` to A/B against the mock baseline. Cost: ~$2-5 for all 30 cases.

### 3. Stakeholder demo dry-run
§12 presenter notes still valid. Day 8E's three-pane layout changes the visual — re-walk the demo flow once. Mobile fallback works at < 1280px.

### 4. Outstanding security work (if pre-pilot)
Open findings from `docs/SECURITY_AUDIT.md`:
- **H-3** (mock embeddings same vector across tenants) — Chunk D scope
- **H-4** (cross-tenant audit verify missing) — Chunk D scope
- **H-5** (JWT HS256 single secret, no rotation/revocation) — defer to OIDC migration
- **M-2..M-8 / M-10..M-11** (assorted: in-memory rate state reset on restart, missing CSP nonces in prod, sqlite check_same_thread, Unicode normalize before redaction, cache key uses raw text, etc.) — none blocking pilot
- **L-1..L-7** — all defer

### 5. Outstanding UX work (post-demo)
From `docs/UX_RESEARCH.md` §5, must-have items NOT yet shipped:
- **#2** Claim dependency tree in left rail (S effort, High impact — backend has the data)
- **#3** Inline citation hover-preview + click-to-source-pane (S effort, High impact — Q14 data exists)
- **#4** USPTO underline/strikethrough export from DraftEditor (S effort, High impact)
- **#5** Cmd/Ctrl+K command palette (M effort — Harvey baseline)
- **#6** Examiner-style review pre-submit check (S effort)
- **#7** Shared "Workroom" view (M effort — Lexis+ Workrooms is new bar)
- **#8** Bilingual UX hardening (S effort — language switcher in header)

## 20. 給接手 Claude 的一句話 (2026-06-01 版 — overnight wrap)

> 22 commits ahead of origin, 120/120 pytests pass, all 4 Critical security findings closed + 4 High + 2 Medium, three-pane UX live, digiRunner+Dify migration unblocked (prompts externalized + /v1/redact + /v1/audit/append + upstream-header auth ready), HANDOFF §16-20 has the complete play-by-play. Push auth still blocks (§11). Priorities when you wake up: (1) push to origin §19.1; (2) ANTHROPIC_API_KEY + real LLM smoke §19.2; (3) demo dry-run §12 (visuals refreshed by 8E); (4) Phase 2 Chunk D (H-3 + H-4 cross-tenant) if time. UX_RESEARCH §5 items #2-#8 are the next sprint after demo.

---

# 2026-06-05 session — Phase 3 migration planning

## 21. Phase 3 migration plan

> User explicitly chose digiRunner + Dify as the production landing stack
> ("我要使用 digirunner 和 dify"). This session produced planning + artefacts
> only — no backend or frontend code changed.

- **Comprehensive plan:** [`docs/PHASE3_MIGRATION.md`](docs/PHASE3_MIGRATION.md) — 11 sections covering goals/non-goals, target architecture (3-layer → 5-layer), stays-vs-moves table with file:line evidence, 4-phase rollout (3.1 design + shadow → 3.2 digiRunner front-line → 3.3 cutover → 3.4 cleanup), risk register, open questions for TPIsoftware contact.
- **Generated Dify workflow artefacts:** [`dify_workflows/`](dify_workflows/)
  - `analyze_oa.workflow.json` — main orchestrator DAG (replaces `backend/gateway/orchestrator.py`)
  - `extract_pdf.workflow.json` — PDF/DOCX upload → text (replaces `/v1/oa/upload` path)
  - `ocr_page.workflow.json` — per-page Vision OCR sub-workflow (refuses confidential)
  - `prompts_export.md` — paste-ready system prompts + JSON schemas, manual-setup fallback
- **Generated digiRunner config templates:** [`digirunner/`](digirunner/)
  - `routes.yaml` — design-intent route definitions + auth + rate-limit + AI policy refs
  - `oidc.yaml` — OIDC provider template with claim mapping + audit hook forwarding
  - `ai-gateway-models.yaml` — Anthropic + Ollama provider config, routing rules, cost tracking, confidential-routing rule
- **Design invariants preserved:** all 8 from `CLAUDE.md §4`. Audit chain stays authoritative in our thin gateway; redaction mapping table stays on-prem; verifier stays as Dify HTTP node calling our `/v1/verify_citations` (Q14 hard wall); confidential routing has three walls (digiRunner AI gateway rule + Dify IF/ELSE branch + our `llm_client.py:556-563` assert).
- **Next steps:** (1) socialise the plan with TPIsoftware contact — see §10 of PHASE3_MIGRATION.md for the 10 open questions; (2) stand up Dify sandbox + import workflow JSONs; (3) Phase 3.1 shadow mode against 30 synthetic cases via `scripts/eval_cases.py`.
- **No code changed.** Backend gateway/ai_engine/orchestrator paths untouched. 120 pytests should still pass — no edits to any tested path.


# 2026-06-05 to 06-07 session — Day 9 autonomous multi-agent sprint

## 22. Day 9 sprint wrap

> User mandate this session: "盡量使用 token" + "繼續研究如何產品化" + "我覺得
> 要多研究使用者體驗或設計". Pattern: spawn 4-5 agents in parallel (worktree-
> isolated), cherry-pick on completion, fall back to file-copy when agents
> leak to main tree (recurring pattern documented in §22.pattern below).

**9 commits**, pytest **120 → 163 + 1 xfail** (+43), frontend e2e **1 → 50**
+ 6 visual baselines, ~**55k words** new research docs across 8 files.

### Commits
| Commit | Day | Deliverable | Tests |
|--------|-----|-------------|-------|
| `75f4f17` | 9A | UX #2 claim dependency tree (parser + `ClaimTree.jsx` in InputPane) | +13 |
| `cd56d8a` | 9B | Security Chunk D — tenant isolation (H-3+H-4+M-3+M-6+M-7+M-8) | +14 |
| `33bb19d` | 9D | Anthropic eval comparison harness | +7 |
| `6e6fd2c` | 9F | 7 productization + UX research docs (~50k words) | — |
| `3a85536` | 9G | Test data 30→80 cases + 12 adversarial fixtures | +10 |
| `663a953` | 9H | `docs/AI_TRANSPARENCY_UX.md` (8th research doc) | — |
| `fdf9bd8` | 9C | Frontend CHUNK-1 app shell + CHUNK-8 trust band | gzip −14kB |
| `f5f4749` | 9I | Playwright e2e 1→50 + visual regression baselines + CI | +49 e2e |

(Day 9E ops runbook content was rolled into the 9F multi-doc commit; the
file is `docs/OPERATIONS_AND_ONBOARDING.md`.)

### Backend hardening highlights (Day 9B, `cd56d8a`)
- `Embedder.embed_one` / `embed` / `index_patent` / `retrieve` salt mock SHA-256 with `f"{tenant_id}:{text}"` — cross-tenant mock embeddings no longer collide (verified < 1.0 sim).
- `verify_global_chain()` in `backend/gateway/audit.py` walks rows in **global rowid order** (the original `verify_chain(tenant)` was flawed when tenants interleaved — fixed + documented). `GET /v1/audit/verify?scope=global` is **auditor-only** (IT_ADMIN refused).
- `_pricing_for(model)` returns `(prices, provenance ∈ {exact, mock, fallback})`. Unknown-model fallback logs WARNING. `cost_provenance` propagates through orchestrator into `cost_meta` (rank: `exact < mock < fallback`, worst-case wins).
- `masking.redact()` runs **NFKC normalisation BEFORE regex** (fullwidth digits, ligatures, superscripts now caught). Mapping table stores normalised form (one-way, documented).
- `cache.hash_prompt(prompt, model, redaction_version)` — key now includes `settings.REDACTION_VERSION` (default `"v1"`). `_MemoryCache` rewritten with per-tenant FIFO eviction at `MAX_CACHE_ENTRIES_PER_TENANT` (default 1000).
- `CLAUDE.md §9 "Don't cache responses cross-user"` now **provably enforced via key derivation**, not just namespacing.

### Frontend shipped (Day 9C, `fdf9bd8`)
- New `frontend/src/components/AppShell.jsx`: top bar (navy `#1e3a8a`) + trust band + collapsible nav rail.
- Trust band exposes three previously-invisible differentiators:
  - Redaction chip (Shield, live count from new `RedactionSummary` model)
  - Mapping-table chip (Server, tooltip explains on-prem requirement)
  - Routing chip (Cloud/Lock, switches to purple `Routing: Local LLM (confidential)` for `-CONF` cases)
- Audit-chain header badge polls `/v1/audit/verify?scope=global` every 60s; clickable → AuditView.
- AuditView gained hero metric block (rows / mismatches / last-verified, JetBrains Mono).
- Google Fonts (Inter / Noto Sans TC / JetBrains Mono) via `index.html`.
- lucide-react replacing all emoji.
- **Tailwind safelist tightened from 216 → 15 candidates** — caught a 130kB CSS leak. Net gzip −14 kB despite shipping a whole new shell.
- New `backend/shared/models.py::RedactionSummary` exposed on `AnalysisResponse.redaction_summary`. Populated in `backend/gateway/orchestrator.py`.

### 8 research docs (~55k words, all in `docs/`)

**Productization (~30k)**
- `MARKET_AND_PRICING.md` (8.1k, 53 URLs) — top-20 TIPO firms, 3 pricing models (recommend Model C: platform + per-OA, 30% on-prem premium), 90-day GTM, 5 named design partners (NAIPO / Jianq Chyun / Top Team / Formosa Transnational / Longriver). **Key insight**: Lawbank v Lawsnote ruling (June 2025) makes "training-data lineage" the TW procurement entry question.
- `LEGAL_COMPLIANCE.md` (8.7k, 29 URLs) — bilingual disclosure clause (§1.5), 24-month cert pipeline, invariant→clause matrix (ABA 1.6 / ISO 27001 / ISO 42001 / PDPA §27). **Catastrophic risk**: confidential leak to cloud LLM = Mata v Avianca for TW.
- `OPERATIONS_AND_ONBOARDING.md` (7.3k) — Day 0 due-diligence → 90-day playbook. **3 P0 gaps**: `scripts/import_patents.py` missing (1 eng-day), backup cron unwired (0.5 eng-day), argon2 KDF swap (0.5 eng-day, avoidable if customer picks Path B). **~1.5-2 eng-days** to unblock customer #1.
- `BUILD_VS_BUY.md` (8.3k, 40+ URLs) — 24 components. TPIsoftware covers 5/24 (digiRunner, digiLism, digiLogs). **Wrong-choice-kills-us**: digiRunner / audit storage / confidential routing. **Surprising partner**: digiLogs for audit archival tier.

**UX / design (~25k)**
- `UX_PERSONA_JOURNEYS.md` (8.5k) — 5 named personas (陳麗華 partner / 林冠廷 mid-career / Jessica Wang bilingual / 王俊豪 paralegal / Marcus Lin IT). 3 journeys (iPad sign-off / fresh §103 / TW↔US handoff). 10 PatentMind Design Principles. **Riskiest persona**: Marcus Lin (kills tier-1 deals if procurement signals invisible). **Under-invested moment**: scaffold-mode draft with `[ATTORNEY_FILL]` placeholders — converts 林冠廷 from ChatGPT side-tab.
- `DESIGN_SYSTEM.md` (7.3k) — three-layer tokens (primitives → semantic → component), 20 component anatomy specs, CJK line-height 1.6 / Pangu-space verdict / `radius.brand = 6px`, motion cap 250ms. Audit chip + confidential lock **never invert** in dark mode.
- `ACCESSIBILITY_AND_I18N.md` (7.6k, ~50 URLs) — WCAG 2.2 AA (Audit + Sign-off AAA), keyboard maps + IME-safe shortcuts, NVDA/JAWS/VO matrix, zh-TW typography (Pangu-space: **NO for drafts, OK for UI labels**), 民國 calendar, iPad review-only mode. **3 a11y lurkers** flagged for review: ClaimTree roving tabindex, hover-only citation preview, Tailwind preflight stripping focus rings.
- `AI_TRANSPARENCY_UX.md` (4.6k) — 8 citation patterns, multi-signal confidence (**never single 0-1 score**), 5-rung verification ladder, AI-as-junior-associate framing, 6 competitor teardowns, 7 transparency principles. **Do NOT copy**: Solve's single confidence number.

### Test data + harness (Day 9G, `3a85536`)
- 50 new cases CASE-DEMO-031..080 across 12 TW + US rejection types + edge cases (079 zero rejections, 080 six rejections hostile examiner).
- 12 adversarial fixtures + 10 hardening tests in `tests/integration/test_adversarial_inputs.py`.
- `test_zero_width_chars_redacted_around` **xfail-gated on `_ZW_STRIP_LANDED` probe** — flips to XPASS when `re.sub(r'[​-‍﻿]', '', text)` is added BEFORE the NFKC step in `backend/gateway/masking.py`.
- `scripts/generate_test_data.py` regenerates binary fixtures idempotently.
- Mock-LLM weaknesses surfaced (documented in `data/cases/README.md`): case 079 falls back to default 103, `§26-1/§26-4/§32` collapse to `other`, multi-rejection claim aggregation mis-attributes across categories, Cyrillic homoglyph yields generic. These are the **regression baseline** for the Anthropic eval (Day 9D).

### Eval pipeline productionised (Day 9D, `33bb19d`)
- `scripts/eval_cases.py` writes `summary.json` alongside existing `REPORT.md` (additive, byte-identical REPORT).
- `scripts/eval_compare.py BASELINE CANDIDATE` → `data/eval_compare/<ts-uuid>/COMPARE.md` + `per_case_delta.json`. Tolerant of disjoint case sets + missing summary.json. Cost projection reads canonical `_MODEL_PRICING_USD_PER_M` at compute time (single source of truth).
- `scripts/anthropic_smoke.py` 4 assertions (auth / prompt caching / pricing / confidential routing). Gated on `ANTHROPIC_API_KEY` — exits 0 with SKIP banner when unset (CI-safe). Distinct exit codes mapped to playbook (3/4/5/6).
- `docs/EVAL_PLAYBOOK.md` — key-arrival runbook + delta interpretation + troubleshooting.

### Playwright e2e (Day 9I, `f5f4749`)
- 1 smoke → 5 new spec files + visual regression: `login_flow / analyze_flow / audit_flow / upload_flow / visual_regression / trust_band`.
- 64 tests = 32 desktop (chromium 1440×900) + 32 mobile (Pixel 5 375×812, Chromium-only). 50 passing + 14 intentional viewport-conditional skips. ~42s wall.
- 6 visual baselines @ 5% threshold.
- `frontend/tests/e2e/helpers/mock_backend.js` — shared `page.route()` interceptors + `loginAsAlice` + `DEMO_USERS`.
- `.github/workflows/ci.yml` `frontend-build` job: playwright cache, artifact upload on failure, PR-comment diff PNG list.
- Friction: **two `<main>` in DOM** (Analyze.jsx renders mobile + desktop concurrent, toggles via display:none — must scope to visible) — documented in `visibleMain()` helper.

### Pattern lessons (recurring)
1. **Agents leak to main tree** — 5/9 Day 9 agents wrote directly to `<repo 目錄>\` instead of their worktree. Mitigation that worked: `git add` selectively (e.g., `git add docs/` while leaving in-flight `frontend/*` mods unstaged). Always `git status -s` before commit.
2. **Stale-base worktrees** — Day 9G agent reported "Already up to date" against `ffc4cc3` (pre-9A/9B/9D), giving 120 not 147 baseline. Adding `git merge --no-edit feature/patentmind-poc` to every agent prompt mostly works but isn't bulletproof.
3. **Cherry-pick of merge commit fails** — when an agent merges feature/patentmind-poc but never commits its file, worktree HEAD is just the merge. `cp worktree/path main/path` is the workhorse.
4. **Bundle hygiene wins compound** — 9C agent caught a 130kB Tailwind safelist leak that had been bleeding into every page. `PRODUCT_STRATEGY §11` talks palette but never audits bundle — open P0 for next strategy refresh.
5. **Token-liberal autonomous mode produces breadth** — 9 agents in ~36 hours, ~55k words research + 50 e2e tests + new shell + tenant isolation. Quality holds because each agent gets a tight, citation-required brief.

### Pending after Day 9
- **4 orphan files** untracked in main: `LICENSE` (Apache 2.0), `NOTICE`, `SECURITY.md`, `CONTRIBUTING.md` + small `README.md` / `pyproject.toml` diffs. Unknown origin (no Day 9 agent claimed). Possibly user-added or earlier session. **Awaiting user decision** to commit or revert.
- **Push 39 commits to origin** — still blocked on user-side GitHub auth (HANDOFF §11 recipes unchanged).
- **`anthropic_smoke.py`** ready to run the moment the key arrives. SKIP banner fires currently.
- **3 P0 build gaps** from `OPERATIONS_AND_ONBOARDING.md`: `scripts/import_patents.py`, backup cron, argon2 swap. ~1.5-2 eng-days for customer #1.
- **Zero-width strip pre-pass** in `backend/gateway/masking.py` — one-line fix flips `test_zero_width_chars_redacted_around` from xfail to XPASS.
- **CHUNK-2..12** from `docs/PRODUCT_STRATEGY.md §9` not yet executed (CHUNK-1 + CHUNK-8 shipped Day 9C). Next per strategy: CHUNK-3 (cases list), CHUNK-7 (onboarding tour), CHUNK-2 (dashboard).
- **Real Anthropic + Dify integration** — Phase 3 plan + workflow JSONs ready; awaiting TPIsoftware contact (HANDOFF §21).

---

# 2026-06-11 session — Day 14 overnight: real digiRunner + real Dify + history rescue

## 23. Day 14 wrap (交付前夜)

**Git 歷史救援（最重要的事件）**: session 開始時 `feature/patentmind-poc` 只剩 2 個壓縮
commit、pytest 16 個收集錯誤。完整 Day 1-13 歷史（85+ commits）找回於 worktree-agent-*
branches：整合點 651ea31（Day 12 merges）+ 5 個 Day 13 branch（13F IdP / 13G audit WORM /
13H RAG / 13I quota / 13J PDF）。已 fast-forward + 全部合併（config.py 三次衝突 = 各 agent
附加區塊，雙方保留）。工作樹獨有內容（presentation/、OA PDFs）由
`rescue/working-tree-20260611`（93fb55c）找回。**教訓**: 主樹 branch ref 從未前進，
agent merge 都發生在 worktree 的同名 ref 上。

**Day 14 commits**:
- `0414539` 14A: 真 digiRunner OSS (dgrv4, :18080) — AC REST API 全自動 12 路由註冊
  (tptoken→AA0311→AA0303)、H2 in-mem 每次開機重灌路由、7 點 smoke 全綠、
  Day 8C upstream-header 實證（含偽造 401）。`/dgrc/<path>` 呼叫格式。
- `cd051c5` 14B: 後端 1226 全綠。根因 = venv 缺 pytest-asyncio + redis（非 API 漂移）。
  真 bug 修復: Qdrant 空批次 upsert 400。postgres host port → 15432（5432 被 pulse-db 佔）。
  `scripts/start_delivery.sh` 一鍵全 stack + `docs/DELIVERY_RUNBOOK.md`（雙語）。
- `1687d4f` JWT guard 測試 cp950 解碼修復（zh-TW Windows locale）。
- `d346653` 14C: 真 Dify CE 1.14.2 (12 容器, :8088, <infra 目錄>\dify) —
  `scripts/setup_dify.py` 100% 自動化（admin→Ollama plugin→qwen2.5:7b→DSL 匯入→key 回寫）。
  DSL 由 prompts/*.yaml 即時生成（single source of truth）。`LLM_MODE=dify` + DifyLLM
  （JSON 萃取 + 降級 mock 帶 DEGRADED 標籤進 audit）。verifier 留本地（Q14 硬牆設計決策）。
  E2E 證明 `data/dify_e2e_proof.json`：27.2s 真模型 zh-TW 申復書 + 硬牆攔截實證。
  Avast TLS MITM 解法在 docker-compose.override.yaml（企業乾淨主機不需要）。
- `b9bc2ec` 14D: 前端 — StackStatus 四燈 footer（對真實 digiRunner/Dify 驗證）、
  深色模式 nav 修復、i18n 掃蕩、Playwright 75 infra 失敗→0（workers:2 + warmup project +
  lockfile 對版 chromium）。

**實機驗證（2026-06-11 04:0x，全部通過）**:
- `smoke_demo.sh` ALL GREEN（LLM_MODE=dify 下）
- `smoke_dify.sh` PASS：model_used=dify/qwen2.5:7b，TW OA → antecedent_basis claim 9
- `smoke_digirunner.sh` 7/7：含「經 digiRunner 的完整 analyze」
- 完整鏈路 SPA→digiRunner(:18080/dgrc)→gateway(:8010)→ai_engine(:8011)→Dify(:8088)→Ollama qwen2.5:7b 是活的

**環境眉角**:
- Ollama 模型清單: qwen2.5:7b / qwen2.5:1.5b / phi3 / nomic-embed-text（無 llama3.1:8b！
  LOCAL_LLM 預設要用 qwen2.5:7b）
- 主機 5432 被外部 pulse-db 容器佔用；我們 postgres 綁 15432
- 8010 偶見「Pulse API」(另一個本機專案) dev server 搶佔 — 殺前先 `Get-CimInstance` 確認
  CommandLine 含 `backend.gateway.main:app` 才是我們的
- zh-TW Windows: subprocess 一律 encoding="utf-8"，否則 cp950 吃 em-dash 會炸

## 24. Day 14 後半（review fixes + 優化衝刺, 2026-06-11 03:00-04:30）

- `c12ee3d` 14E **review fixes（reviewer agent 審 651ea31..HEAD，verdict: ship-with-fixes）**:
  - P1-1（最重要）: main.py 沒接 13I 的 atomic-reserve 契約 → 每次 analyze 燒 ~1.9x 配額、
    cache hit 白燒配額、錯誤路徑漏額度。已修 + 3 個回歸測試。
  - P1-2: orchestrator 60s timeout < Dify 300s → dify 模式長推論 502。已改 DIFY_TIMEOUT_SEC+30。
  - P2-1: `DIFY_EGRESS_LOCAL` knob — Dify hop 在地性變成顯式聲明，false 時 -CONF 硬拒。
  - P2-4: oidc/begin 補 audit row。P2-5: stub IdP 預設 secret boot guard + start_demo 自動產生。
- `afc967c` 14F: DEGRADED-mock 結果顯示醒目 amber 警示橫幅（role=alert, 雙語）。
- `8c901bc` 14G: 實機預演截圖（`frontend/real_stack_shots.mjs` 可重跑）— 真 qwen 結果、
  audit 模型欄 dify/qwen2.5:7b、四燈全綠。
- `9824ee3` 14H: 簡報第 5 章改「實機落地」+ 2 張實機證明投影片（23 張）。
- `f2742b0`: README 架構圖含 digiRunner/Dify 實機層。
- **最終驗證: pytest 1232/0、e2e 73/0、經 digiRunner 的 Dify 全鏈路 28s。**
- **Push 已修好**（credential 已在 Windows credential manager）— `feature/patentmind-poc`
  與 `rescue/working-tree-20260611` 都已推上 origin。

---

# 2026-06-11 — 簡報改版 + 交付前驗證

## 25. Deck rework + deploy-verification pass

- **簡報改版**：`presentation/` 重整為 **17 張投影片**（render/ 有 17 張 PNG），
  並依回饋重做 **4 張圖**（`assets/`: architecture / flow_user / flow_data /
  flow_ai，由 `make_diagram.py` + `make_flow_diagrams.py` 產生，可重跑）。
- **交付驗證 pass（全套全綠）**：backend pytest **1232 passed / 2 skipped**、
  Playwright **73 passed**、`smoke_demo.sh` / `smoke_digirunner.sh` /
  `smoke_dify.sh` 全綠；實機鏈路 SPA :5173 → digiRunner :18080 →
  gateway :8010 → ai_engine :8011 → Dify :8088 → Ollama qwen2.5:7b，
  全鏈路 analyze 約 25–28s。
- 同日將 `CLAUDE.md` / `README.md` / `README.zh-TW.md` 對齊實際程式碼
  （§3 stub 表改為 done/remaining 兩段、repo tree 與 How-to-run 更新、
  README 實作狀態與測試基準更新）。

---

# 2026-06-12 — Day 15：P0 缺口全關 + UX 修復 + 多 agent 平行加固

## 26. Hardening sprint（3 個平行 worktree agent + 主線）

**P0 缺口三項全關**（§21.2 誠實清單 → 全部完成）：
- `feat(q13) 6b3daf5` — audit 可切 **Postgres**（`AUDIT_BACKEND=postgres`，同 trigger
  同 hash chain，verify 兩 backend 共用）；WORM 封存可切 **MinIO Object Lock**
  （`ARCHIVE_BACKEND=s3`，:19000，per-object retention，`scripts/init_minio.py`）。
- `feat(q12) 5b1fad3` — **真 Keycloak OIDC**（`OIDC_MODE=keycloak`，:8081，realm 自動
  匯入；JWKS 驗章拒 HS*/none；known user 一律 pin server-side `_USERS` 角色；
  Keycloak token 永不直接當 gateway token）。SAML 仍 stub。
- `feat(p1) 14ee299` — 收尾包五項：figure-region 萃取（關掉全 repo 最後一個 code
  TODO）、Grafana dashboards ×2、backup cron wrapper、`scripts/import_patents.py`、
  argon2id KDF（含 dummy-hash timing oracle 修正）。

**UX 線**：
- `ux(q16) 5c55363` — DraftEditor 三態簽核（接受/排除/撤銷 + 批次接受 + 鍵盤
  A/E/X/U + 改寫句顯示 AI 原文 + 引用 pill 跨欄連動）；匯出閘門升級為
  「每句必須決定過」。
- `docs/UX_REVIEW_2026-06.md` — agent 深度審查 30+ 發現（每項帶檔案行號 +
  工作量），最關鍵：**T1 P0 信任 chips 是寫死常數**。
- 同日修復 T1（`AnalysisResponse.policy_decisions` 帶真值，含 cache-hit 路徑
  順手修掉 `cost_meta.cache_hit` 在命中時凍結為 False 的舊 bug）、T2（DEGRADED
  禁簽核匯出）、T3（含 `[CITATION_REMOVED]` 句禁直接接受）、A2（IME composing
  guard，注音選字不再丟改寫）、W3（進度面板計時對齊實機 25–28s）、X1（移除
  Google Fonts CDN 外連 → 系統字體棧，對齊 on-prem 承諾）。

**工程線**：
- `refactor(q18) 4ca2508` — rate-limit 收斂為 `gate_rpm`/`reserve_llm_budget` +
  `_login_rpm_gate`。重要發現：**不能做成 middleware**，429 必須在 handler 的
  audit 框內發生（不變量 #4）。
- `feat(frontend) def4904` — LocalErrorBoundary（無 Sentry DSN 不再白屏）、API
  client timeout/網路錯誤正規化/401 自動登出、`/design` 設計系統審稿頁（16 卡）。

**流程備忘**：agent worktree 的 branch 可能停在過期 commit（兩個 agent 都遇到，
自行 ff/重建後開工）；merge 一律回主樹執行（worktree 內 merge 自己 = no-op，
Day 14 教訓再次驗證）。

**進行中**：視覺重設計 agent（冷墨極簡，Google/Apple 語言）在 worktree 迭代，
完成後審圖合併。測試基準見 §2（本日多輪全綠，數字隨 commit 演進）。

---

# 2026-09-25 — Multi-agent review + 40 decisions (branch `fix/review-2026-09-25`)

## 27. What happened

Project moved to a new machine (RTX 3060 8GB). A 5-agent read-only review
(gateway security, ai_engine, frontend, tests/CI/ops, docs/data) plus a
2025–2026 tech-landscape study produced a findings list; high-severity items
were fixed first, then the user answered 40 decision questions (Q1–Q40) and
the decisions were implemented by parallel agents. Nothing is pushed.

**Commits (`git log 2efb27d..HEAD`)**:
- `40a0b05` snapshot of the 33 uncommitted changes carried over from the old machine.
- `61d7281` review fixes: magic-link token only in mock mode; no published stub
  IdP secrets; upstream-trust guard no longer exempt in mock; HMAC placeholder ids;
  wider invisible-char strip; user_hint redacted; cache key covers hint/filing date;
  outbox stores digests only; tenant chain verify walks the global chain; honest
  GDPR no-op; calendar-month deadlines + year-based calendars; mailing-date
  extraction; citation wall hardening; verifier honours security_level; spotlight
  escaping; Qdrant AND filters; SPA per-rejection citations, review progress kept,
  zh-TW sentence split, logout revocation. Deps: fastapi 0.141.1, PyJWT 2.15.0,
  python-multipart 0.0.32, tzdata.
- `f916ce6` security phase 2 (Q22–Q30): case registry (fail-closed), emailed magic
  link, demo passwords mock-only, NER masking, audit `hash_version=2` HMAC over all
  fields, per-subject erasure, demo key generation, ngrok basic-auth, `/metrics` token.
- `8c223a8` frontend: React 19 / Vite 8 / Tailwind 4 / Router 7 / ESLint 9, vitest,
  confidence pips, deadline caveats, emailed magic-link login, i18n + a11y fixes.
- `e06545b` data: fictitious identifiers everywhere in cases/samples; +16 EP/JP cases.
- `be74dca` deadline: JP domicile, CN OA sequence, service-date start, `rules_reviewed`,
  `assumptions[]`, 2026/27 calendars with sources.
- `5d0313c` LLM: claude-sonnet-5 / claude-haiku-4-5, anthropic 1.8.0, Citations API
  two-call draft, structured outputs, effort instead of temperature.
- `b969129` RAG: Qdrant 1.19 dense+sparse RRF, Qwen3 embedding A/B, Qwen3 reranker,
  contextual retrieval, public examiner-citation eval builder.
- `64955e7` platform: PaddleOCR-VL, Python 3.13, CI rewrite, Dify 1.17.1 target,
  digiRunner `release-v4.7.3`, confidential gate on every Dify LLM node.
- `3500393` shared wiring (config, requirements, endpoint plumbing).
- (uncommitted at time of writing) SPA deadline inputs (`applicant_domestic`,
  `oa_sequence`, `service_date`) + start-date/assumptions display; docs refresh;
  public eval data under `data/eval/public_prior_art/` (still being built).

**Test baseline (Python 3.12 venv, no docker)**: pytest 1615 passed / 48 skipped;
vitest 58 passed; Playwright 92 passed / 33 skipped; ruff clean; eslint 0 errors.

## 28. Open items (must be done before claiming production readiness)

1. **Live API validation** — no key on this machine: run `scripts/anthropic_smoke.py`
   (Sonnet 5 schema + effort combination, citation block splitting, cache hits, refusals).
2. **GPU validation** on the RTX 3060: PaddleOCR-VL `predict()` output shape, Qwen3
   embedding / reranker VRAM next to `qwen2.5:7b` (4B models likely CPU-only there).
3. **Docker validation**: Dify 1.17.1 upgrade (`EDITION` → `DEPLOYMENT_EDITION`,
   Weaviate 1.39), digiRunner `release-v4.7.3`, Qdrant 1.19 + `scripts/qdrant_migrate_v2.py`,
   audit Postgres `hash_version` migration, CI service job on GitHub.
4. **Calendars**: ✅ KR 2026/27 and EP 2026 verified against official sources on
   2026-09-26 (see each JSON's `metadata`); CN/EP 2027 not yet published. Deadline rules
   are not reviewed by a patent attorney (`rules_reviewed=false`) — checklist for the
   reviewer: `docs/DEADLINE_RULES_REVIEW.md`.
5. **Real public data**: ✅ removed on 2026-09-26 (PDFs deleted, identifiers replaced,
   delivery screenshots redacted). `TW209900000` is kept as the seed/eval patent number.
6. ✅ **Audit HMAC key rotation** — done in `06e2b0e` (Q21): keyring
   `AUDIT_HMAC_KEYS` + `AUDIT_HMAC_ACTIVE_KID`, rows carry `hash_key_id`, unknown kid
   reported `unverifiable` (steps in `ops/README.md`). Remaining: per-tenant keys.
7. Existing demo `.env` files: `start_demo.sh` now generates `MAPPING_ENCRYPTION_KEY`,
   so mappings written under the old JWT-derived key become undecryptable (placeholders
   stay masked). Real cases must be registered in `data/case_registry.json` or they
   are routed local-only and uploads are refused.


## 29. 2026-09-26 — 公開發布準備（patentmind-platform）

使用者決定以全新歷史、公開、Apache-2.0 發布為 `patentmind-platform`，文件以繁中為主，簡報與研究文件一併公開。

- **真實資料**：刪除 `docs/初審審查意見通知函.pdf`、`docs/專利文件.pdf`；`docs/系統說明書.md`、本檔、`scripts/smoke_dify.sh`、`masking.py` 註解與 `test_masking_hardening.py` 中的真實申請人／案號／文號／智慧局電話改為虛構值；`docs/screenshots/delivery/real_0{3,4,5,6}_*.png` 的真實申請人名稱已遮蔽並改為虛構名稱。
- **機密掃描**：gitleaks（docker）掃描工作目錄；新增 `.gitleaks.toml`，只允許 canary 標記與本機開發 realm 的 placeholder secret。剩下的兩筆命中（`frontend/.env.local`、`frontend/dist/`）皆為 gitignored、從未追蹤——**公開快照必須從 `git ls-files`／`git archive` 建立**。
- **授權與治理**：`LICENSE` 著作權人改為 Washyu0826；更新 `NOTICE`；`SECURITY.md` 改為繁中並反映目前的部署前提。
- **README**：`README.md` 改為繁中主版本，英文版移到 `README.en.md`；移除無來源的「8–12 小時」。
- **簡報／海報**：移除無根據說法（「真模型捏造被攔截」、無來源工時），改用公開評測集數字（36 查詢／340 篇；lexical hybrid hit@5 0.583、MRR 0.401；隨機基線 0.167）與最新測試數；已重建 pptx、海報 PDF 與 `presentation/render/`。
- **期限**：新增 `docs/DEADLINE_RULES_REVIEW.md` 供專利師覆核；KR 2026/2027、EP 2026 假日曆對照官方來源核實（KR 2027 補上 12/27 聖誕節대체공휴일）。

## 30. 2026-12-23 — 主角改成自己申請的發明人

在這之前是給事務所用的擬稿工具。從這一天起，產品是給沒有代理人的申請人看懂通知函。

**產品**
- 公開首頁 `/`、免註冊的 `/letter`（`POST /v1/auth/guest`），事務所改從 `/login` 進入；示範帳號收在 `/login?demo`。
- 白話說明：模型只指出段落，原文由程式從信裡剪下，對不回去就整句移除；哪些請求項被質疑由規則讀。讀不懂時不會顯示「沒問題」。
- 個人身分只能要說明，要 AI 草稿一律 403。上傳 PDF 只讀文字層，不做 OCR，沒有任何路徑會把頁面送出去。
- 期限：信上印的期間優先；修正月底送達少算的問題（2 個月期間有 3 個送達日算早，沒有算晚）。
- 標楷體只給信上的原文用（DESIGN_SYSTEM §0b）。

**這次修掉的**
- 移除一句 AI 說明後，該請求項可能被誤顯示為「沒有問題」；完全讀不出審查意見時會變成全部通過。兩者都有測試。
- 分句把「」」留在下一句開頭（前後端兩份規則同步修正）；「AI 生成」底色套在整塊而不是每行文字。
- **期限會偏晚的錯**：信上讀不到發文日時，系統默默拿「今天」代替，再以「早於發文日」為由丟掉使用者填的送達日。
  現在 `OADocument.received_date_found=False` 就不從它起算；有送達日用送達日，兩者皆無則 `statutory_deadline=null`、
  `start_date_basis="unknown"`，畫面請他補送達日。發明人端只相信信上標明「發文日期」的日期。
- PDF 用全形字寬的字型時，抽出來的數字是「1 1 4 年」，日期、請求項、電話遮罩全部失效；`pdf_parser.join_spaced_characters` 只在這種文件上接回。
- `start_demo.sh` 產生了示範登入金鑰卻沒交給前端，全新環境點 Alice 必定 401。
- `tenant_self` 沒有登記時，稽核頁把訪客紀錄報成竄改。
- 稽核頁文案寫「不能修改或刪除」，改為「被改過，驗證時就會發現」。

**量測**：74 份合成通知函、90 句說明全部對得回原文；668 個送達日 × 2 種期間共 1,336 筆與獨立實作一致。沒有量「解釋得好不好」。

**注意**
- `data/audit.db*` 於 2026-12-23 移到 `data/backups/audit-2026-12-23-before-finals/`：開發腳本曾用臨時金鑰寫入一列，稽核鏈會驗不過。舊檔保留，沒有刪除。
- 不要用臨時金鑰對 `data/audit.db` 跑 gateway 程式；要跑就另設 `AUDIT_DB_PATH`。

---

## 31. 2026-12-23（下午）— 查證補洞、換模型、看完不留

**產品**
- 逐句查證補了四種漏洞（句子裡講錯請求項、講錯法條、編造數字、明明有意見卻說沒事）。用 2,174 句故意改錯的話測：原本擋下 1,442，現在全擋；91 句正確的都留著。「出處對、意思講偏」182 句一句都擋不住，這是已知限制。
- 模型換成 `gemma4:12b-it-qat`（公務機關與公立學校依法不能用大陸廠牌）。`LOCAL_REASONING_EFFORT=none` 一定要設，思考模式一封要 40–170 秒。
- 期限認得三種信；和官方文書寫明的 35 個日期一致（`tests/data/official_deadlines_tw.json`）。
- 申請人的信看完不留：遮蔽對照只在記憶體，不快取、不寫案件摘要，只留一列稽核。照片與掃描檔用 Windows 內建辨識，不連外、不寫暫存檔。
- `packaging/`：點兩下就能跑的 Windows 包。有 Ollama＋Gemma 就跑真模型，沒有就跑展示用模型並在畫面上標明。

**踩過的坑**
- Ollama 的 llama-server 會把看過的提示留在主記憶體（上限 8 GB）。大量不同的提示（可解釋性量測）會吃滿，回 500，產品就退回展示用模型。量測腳本遇到 DEGRADED 會重試、不計入；長時間量測另開 `LLAMA_ARG_CACHE_RAM=0 OLLAMA_HOST=127.0.0.1:11435 ollama serve`。
- `config.py` 的 `AUDIT_DB_PATH`、`MAPPING_DB_PATH`、`CASE_SUMMARY_DB_PATH` 寫死在 `data/`，環境變數只在 pytest 有效。會 import gateway 的開發腳本不要用臨時金鑰跑，會寫壞真的稽核鏈。
- 前端 e2e 的假資料有一個 `safe_deadline: 2027-02-05`，那是測試值。範例信從發文日算一樣是 2 月 11 日，真的產品不會多那一行；別拿 mock 截圖當產品截圖。

## 32. 2026-12-23（晚）～12-24 — 再讀一遍、換掉 AGPL 套件、改叫「通知函」

**產品**
- 查證從九項變十項：多一項「說的理由和法條是不是同一種」。第 22 條第 2 項（太容易想到）說成「不夠新穎」會讓人改錯東西；如果只有結尾那半句說錯，程式剪掉結尾，其他情況整句移除。
- 多了「再讀一遍」（`second_reading`、`prompts/second_read.yaml`、`EXPLAIN_SECOND_READER`）。通過十項的句子，同一個模型只拿那一段原文和那一句白話再讀一次，只能刪、不能加。它抓的是程式抓不到的「出處對、意思講偏」。同一個模型，不是獨立驗證，對外不能這樣講。
- PDF 改用 pypdfium2（Apache-2.0／BSD-3）。PyMuPDF 是 AGPL，放進安裝包會讓整包都要照 AGPL 走。圖式區域搬到 `figure_regions.py`，產品目前沒有呼叫它。安裝包裡多了「授權聲明」資料夾，打包時自動產生。
- 用語：畫面、簡報、文件都改寫「審查意見通知函」或「通知函」，不再寫「信」。
- 台灣 2027 年的假日改用人事行政總處公布的日曆（`TW_2027.2.json`）。
- 沒有顯示卡的電腦用 `gemma4:e2b-it-qat`，品質差一截，畫面上會標模型名稱。

**量測**（現在的結果在 `docs/evaluation/`）
- 74 份通知函、90 點意見：寫 91 句，顯示 90 句，1 句在再讀一遍時刪掉。中位數 7.2 秒，最久 36.6 秒。
- 故意改錯的 2,151 句：第一版規則擋下 1,427 句，現在全擋；原本的 90 句都留著。
- 出處對、意思講偏的句子程式一句都擋不住（180 句）。再讀一遍抓到 316 句裡的 315 句，174 句講對的沒有誤刪。錯句照規則做，錯得明顯，不能當成保證。
- 把一個詞整份換掉再讀：50 句裡 48 句跟著換。**事前訂的標準是 52 句裡至少 51 句，沒有達到**，只能報數字。
- E2B 只用處理器：一份中位數 44.6 秒。再讀一遍只抓到 316 句裡的 218 句。
- 用解壓縮後的安裝包和真模型看連線 222 次，沒有一條離開這台電腦（`packaging/check_package.py --real`）。

**已知漏洞，先沒有修**（2026-12-31 修好了，見第 33 節）
- 「第三份舊文件」「引證三」這種只講序號的說法，那一段其實只有兩份引證時，程式不會擋。`_refused` 只核對文獻號碼。現在只靠再讀一遍。要修就把序號和那一段引證的份數比一次，修完要重跑 `eval_source_check.py` 和 74 份。

**最後檢查（12-24 傍晚）**
- pytest 2288 passed／47 skipped，vitest 253 passed，ESLint 0 個錯誤，Playwright 223 passed／32 skipped（`--workers=1`，約 9 分鐘）。
- 安裝包重做後解壓縮，用真模型各讀一次貼上的文字和翻拍的照片：三項都有白話，故意放進去的假話有刪掉，最後一天是 2027-02-11，看連線 132 次都沒有連到別台電腦。

**踩過的坑**
- 這台電腦只有 16 GB 記憶體。跑 Gemma 和跑瀏覽器測試不要同時進行，不然會吃到分頁檔，C 槽也會跟著滿。載入一次 12B 模型，C 槽會少掉約 6 GB，卸載後才還回來。

---

## 33. 2026-12-31～2027-01-01 — 決賽之後：從會動，到別人敢用

順序和過關條件在 `docs/PRODUCTION_PLAN.md`，量測在 `docs/evaluation/`，這裡只寫接手的人需要知道、別的地方沒寫的。

**決定**
- 以一個單位一台主機為標準；專利師端（檢索、擬稿、Dify、digiRunner）凍結；不花錢，用現有的 RTX 3060。
- 對照表只整理審查委員說了什麼，理由由申請人自己寫。不做 AI 代寫。
- 試用網頁只放虛構的通知函和錄好的回答，不接雲端模型，不能貼自己的。

**做了什麼**
- 長通知函：一點意見按請求項切開，一次只問一小段（`notice_text._parts`、`Explainer`），不再截斷。模型只回第幾句，原文由程式剪。
- 法條改由規則讀，不再問模型。真實的寫法常常把法條印在別的地方：原本的檢查在 75 段真實文字上，因此刪掉了 244 句，只留下 82 句。
- 誰說的、說誰的：申請人的主張不能當根據（`statements.examiners_own`）；「第一份就有」要真的是在說第一份（`source_check.turned_round`）。
- 理由多了兩種：修改時加了新內容（第 43 條第 2 項）、一件申請放了不只一個發明（第 33 條）。最後通知只剩四種改法。
- 頁面多了「怎麼送」和打電話「可以問」的問題。官方連結和用到的那句話列在 `data/official_sources.json`，`scripts/check_official_sources.py` 會去看還在不在。
- 資料和出處：`docs/SOURCES.md`。
- 對照表（`compare.py`、`statements.py`）。題目由沒看過規則的 AI 代理出，過程在 `docs/reports/CASE_STUDY_comparison_check_2027-01.md`。
- 邊讀邊送、離開就停（`shared/streaming.py`）、排隊（`model_queue.py`）。
- 品質門檻（`scripts/quality_gate.py`），模型的回答存在 `data/eval/answers_*.jsonl`。
- 一台主機的整套容器（`compose.onehost.yml`）、帳號、讀檔隔離、值班程式、兩種演練、威脅模型。
- 網頁試用版（`frontend/src/trial/`），還沒有發布。
- Windows 免安裝包改成給一般申請人用（`packaging/`）：沒有示範帳號，網頁帶著和容器一樣的安全標頭，附一份六頁的使用說明。決賽那一版另外留著，不在 git 裡。
- 讀真實通知函的工具：`python scripts/read_real_notices.py <專案外的資料夾>`，產生一頁給人逐格判斷對錯。還沒有真的通知函可以讀。

**踩過的坑**
- **字串裡什麼都能寫。** 給了 JSON 格式，模型還是會漏寫字串結尾的引號，然後在字串裡寫 `}_]_}` 寫到上限（110 秒）。只擋括號，它就塞一個怪字進去；要規定「句號之後就結束」才行（`llm_client._local_form`）。
- **規則會背題目。** 讀通知函的規則在寫的時候看過的 8 份上全對，到了沒看過的 8 份，只有 4 份讀對是哪幾項。照版面和用語的原則重寫，不照句子寫，才有用。四批的成績和過程在 `docs/evaluation/README.md` 第一節。`scripts/eval_reading.py` 不用模型，幾秒就跑完，改規則時先看它。
- **學一批，對下一批幫助不大。** 第三批學了前五份再量後五份，一題都沒有多對。所以不要只靠改規則：通知函上印著總共幾項，數一數就知道有沒有讀漏（`unread_claims`，頁面上那一塊黃色的）。四批 36 份裡，第一次讀錯的 7 份，它指得出 6 份。
- **量之前先鎖定，量完才打開。** 改規則只准用打開過的題目。已經打開的 26 份都在 `data/eval/layout_notices.json`，再量它們只證明沒有退步。第四批 10 份在 `data/eval/unseen_notices.json`，不在考題裡，也已經打開：122 項切對 103 項，是打開以前的成績；補了五種寫法以後是 117 項。要再量一次沒看過的，得請別人另寫一批。
- **每一點意見都回頭讀整份，就會慢到變成攻擊。** 3,000 點意見、33,000 字的怪文字讓規則跑了一分鐘；後來查一句話的程式也犯過一次，幾千項請求項、中間沒有逗號的段落要 18 秒。新的正規式都要用這種怪文字量過，測試裡有一排現成的。
- **出現請求項的編號，不代表在講它。** 「請求項 1、11、16 為獨立項，其餘為附屬項。本案有不符……之情事，茲分述如後」只是開場白；被當成意見以後，第 1 項多了 4 句不屬於它的說明（`_WHAT_THERE_IS_RE`、`_only_announces`）。
- **從 PDF 複製下來的文字，一句話會斷在頁面邊緣。** 「請求項 9」剛好落在行首，就被當成新的一點。規則先看行寬，認出哪些換行是頁面造成的（`notice_text._wraps`）。測試把長通知函改成每行 30 和 36 個字再讀一次，要讀到一樣的東西。
- **拿掉東西要說出來。** 對照表的規則在自己的 8 份上幾乎都對。拿到沒看過表的 36 份，模型提的格子有六成被拿掉；抽 45 格來看，大約 30 格其實是對的。畫面卻寫「—」，看起來像審查委員沒提到。現在看不出是有還是沒有的，就給那一句、寫「看原文」，不下判斷；句子對不上的才算拿掉，而且寫出幾格。新的成績 `cells_lost_without_a_word` 守著。
- **「擋下 100%」要先問攻擊是誰寫的。** 對照表的檢查在自己的攻擊句上 167／167，可是「引證 1 缺了 X」「X 則付之闕如」都讀成「有」。請別的 AI 編 600 段句子才量得出來：第一次遇到時，414 處「沒有」讀反 29 處。畫面上沒有出事，是因為模型錯的方向剛好相反（它會把「有」說成「沒有」）。**換模型時要先看這一點還在不在。** 多加說法補不完，現在的原則是：特徵旁邊還有否定的字沒讀懂，就不准說「有」（`statements.a_no_is_left`）。一個否定的字都沒有的寫法（「X 猶待後人補足」）要靠另一條：只是提到特徵，不算說它有（`_is_only_the_topic`）。這裡還是最弱：最後一批 62 處，規則讀反 8 處，模型 4 處，兩邊一起錯、寫到畫面上的有 1 處（假設句，已修）。自己列的 36 種說法，在別人的題目上只多擋 1 處，所以不要再列。過程在 `docs/reports/CASE_STUDY_comparison_check_2027-01.md`，題目用 `scripts/eval_statements.py` 重跑。
- **審查委員說「差異僅在於 X」，別的特徵就是沒有差別。** 「有差別」原本會寫到同一句裡的每個特徵。現在只有 X 算。反過來，「高於上限」「不在此範圍內」「恰與之相反」沒有說缺了什麼，也算有差別，那是很好的回覆起點（`compare._OUTSIDE_RE`、`_NOTHING_ELSE_DIFFERS_RE`）。
- **表上的字是通知函的，不是請求項的。** 程式沒有請求項的全文。第一欄原本寫「你的請求項寫的」，抽查時看到引證的 72% 被放在那裡，請求項其實寫 60 到 80%。數字的那種由規則擋（`compare._is_the_documents_figure`），標題也改成「審查委員比的特徵」。
- **一次給模型十項，它會拿第 10 項的理由講第 11 項。** 所以按請求項切開。
- **標題也會被數。** 沒有標記的標題，模型把它當第 1 句，後面全部差一號。現在標成 `[標題]`。
- **第二位讀者會誤會自己的工作。** 它把「沒講到另一項」算成「多說」，也不知道「別人照著做不出來」就是第 26 條第 1 項的意思。提示詞要把不算問題的列清楚。
- **一種問題一格。** Ollama 的一格只留得住上一題的指示。說明、再讀一遍、對照表輪流問，格子不夠就每題重讀一千多個字（1 秒）。現在開三格、三種並排問（`LLM_SLOTS=3`），同一種不並排（`llm_client._KINDS`）。只開兩格時，單獨量長通知函快了 28%，整個產品 8 人同時用卻沒有快，是看 Ollama 紀錄裡的 `prompt eval time` 才找到原因。開四格全部變慢。
- **並排會讓第一句變慢。** 旁邊那題分走一半的卡。所以一份通知函的第一題單獨問（`model_queue.py`）。
- 讀者離開時，正在答的那一題會答完才把位置讓出來：`run_in_executor` 的回呼負責還，不是等的人負責。每一題帶著自己那個請求的 context，不然剩下的時間會算到別人頭上。
- **加速選項會記得上一份。** Ollama 的 `ngram-cache` 讓下一位讀者的回答變快，因為它留著上一份通知函的字。我們說過看完不留，所以沒有開。會忘的那幾種只快 4–10%。
- **法條寫錯過。** 「請求項要有說明書支持」是第 26 條第 2 項，我們原本寫成第 4 項，是出考題的 AI 代理發現的。程式、提示詞、範例和虛構案件都改了；較早的紀錄（這份文件前面幾節、`docs/系統說明書.md`、舊的量測檔）沒有動。
- 出考題的 AI 代理會自動讀到這個資料夾的 `CLAUDE.md`。它們沒有看過規則和提示詞，但知道有查證這件事。
- **檢查程式自己也要被檢查。** `check_installation.py` 第一次放行了一個模型每題都回 500 的系統，因為沒有檢查「有沒有白話」；當時的假模型自己也有錯。現在沒有白話就不通過。
- nginx 只在啟動時查一次名字。閘道重建後位址換了，就一直回 502。要用 `resolver` 加變數。
- 容器裡的第一個程式聽不到停止訊號，要 `init: true`。
- **同一個版本考兩次，成績會差幾個。** 旁邊有沒有別題，會改變計算時的捨入，差一點點就選到另一個詞：679 個說明只有 352 個逐字相同，20 項成績差 0 到 5 個。所以 `marks.json` 記著 `by_chance`，門檻會說「沒有超過運氣的範圍」，但還是擋下來，要人讀過句子才收。考試用並排的方式問，和出貨時一樣（`asked_twice_2027-01-01.json`）。
- **數字要看它在數什麼。** 一天裡在查證程式找到三個漏洞：項號替「9 個步驟」作證；日期的年、月、日分開查；同一段裡別人的數字（舊文件用 1 秒，寫成你要求的 0.5 秒）。都是用「把對的句子改錯」找到的，不是看出來的。規則在 `source_check._refused`、`_dates_fit`、`_ranges_fit`、`_figures_of_another`，證據在 `docs/evaluation/misplaced_figures_2027-01-01.json` 和 `source_check_before_the_numbers_fix_2027-01-01.json`。
- 模型沒有回應的時候，排在後面的那一題不再問；以前每一題都等到逾時，一份可以占住幾分鐘。
- 考試的回答一題一題寫進檔案，電腦半路關機最多少一題。考試正在跑的時候，不要開第二個，也不要改那個檔案。
- 測試「讀者離開」要走真的網路連線；手工造的請求測不到。
- Git Bash 會把容器裡的路徑改成 Windows 的，`docker exec` 前先 `export MSYS_NO_PATHCONV=1`。
- vitest 的 `beforeEach(() => mock.…())` 會把回傳值當成收尾要呼叫的函式，要加大括號。
- **參考截圖容許 5% 的差別，登入頁整張換掉也會通過。** 改過畫面就要用 `--update-snapshots=all` 重拍那幾頁，再自己看一遍，不能只等它變紅。
- **API 回傳的引文不是逐字的原文。** 遮蔽前會把全形標點換成半形，所以 `quote` 裡是「,」；畫面上的字是前端照位置從通知函剪回來的（`lib/letter.js`）。要拿 `quote` 比對原文，先對原文做 NFKC。安裝包的檢查就是這樣紅了一次。
- 等出題的代理說寫完了再量。檔案出現不代表寫完，它會回頭改。
- 跑 Gemma 的時候跑瀏覽器測試，顯示記憶體會不夠，模型要重新載入（一分鐘）。
- **自己的資料夾裡會過，不代表別人拿到的會過。** 把要推的內容複製到全新的資料夾再測，才發現有一個測試要用沒進 git 的 PDF。安裝清單也一樣：`sentence-transformers` 會帶進 torch（幾 GB），只有凍結的專利師端要用，所以分到 `backend/requirements-embedding.txt`。跑測試用 `requirements-dev.txt`。啟動腳本以前把套件裝進系統的 Python，現在第一次執行會建 `.venv`（`scripts/_python.sh`）；CI 的 `first-run` 守著 README 的第一個指令。

**還沒做**
- 真的映像檔還沒建過（要下載）。在 Linux 容器裡讀 PDF 和照片沒有驗證過；CI 的 `one-host` 會第一次證明，它還沒跑過。
- 真實的通知函、真人試讀、專利師覆核期限規則。
- 發布：這個分支有還沒推上去的內容，推之前要先整理成一個乾淨的提交。

**最後檢查**
- pytest 3630 passed／47 skipped（沒有 docker 容器，約 9 分鐘；其中攻擊清單 108 個），vitest 336 passed，Playwright 293 passed／32 skipped（`--workers=1`，約 14 分鐘），試用網頁 12 passed（真的 Pyodide 也跑過一次），ESLint 和 ruff 沒有錯誤。
- `verify.sh` ALL CHECKS PASSED。`rehearse.py disk`：還原 0.5 秒，登入得了，稽核紀錄接得上。
- 考試 24 項都在標準內。「一句一句」那兩項的題目從 399 段加到 679 段，標準重訂過；其他沒有動。
- 安裝包解壓縮後用真模型各讀一份文字和照片：看連線 195 次，都沒有離開這台電腦。剛啟動的第一份 64 秒（載入模型），第二份 14 秒。成品在 `tmp/PatentMind_Windows.zip`，不進 git。
