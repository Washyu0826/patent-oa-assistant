# PatentMind UI/UX 優化細部設計稿（研究驅動）
> 2026-12-18 · 依 UI/UX 研究文獻 + 現有程式碼實地盤點產出，每份設計稿均經過對抗式可行性審查（逐欄位核對 API 回應、data-testid、產品不變量、demo 腳本相容性）。
> 狀態：**五項已全部實作（2026-12-20）**，含各項「審查修正」清單的採納。實作紀錄：新增 lib（verifyMethod / evidenceAlign / coverage / firstRun / useLineViewed）＋元件（VerifyMethodChips / FirstRunCard / CoverageNav），改動 RejectionReview / DraftEditor / ReferencesPanel / Analyze / AppShell / workspaceState / i18n(Pages)。


---

## 一、證據對齊側欄（引用 → 來源段落一鍵對照）

**設計標題**：證據對齊側欄 — 引用藥丸 → 來源段落一鍵釘選對照（含字詞高亮與移除引用區）

### 目標

讓律師在 1–2 次互動內，從草稿中的任一引用看到來源原文段落並停留在對照狀態：點擊引用藥丸 → 右側前案面板捲動至該段落、釘選展開全文、以底色標示草稿句與段落共有的字詞，並顯示逐句對齊狀態徽章。現有實作已做到「點擊 → popover 看段落 → 面板閃爍 2.2 秒」；本設計把閃爍升級為「釘選對照」（aligned sidebar, arXiv 2601.14611：引用密度升高時最耐資訊過載的呈現方式），加上漸進展開的四層揭露（hover 摘要 → popover 段落 → 面板釘選+高亮 → 完整段落 Dialog；attribution gradients, arXiv 2510.00361），用高亮取代純編號對照（arXiv 2405.20434：高亮在信任與驗證容易度上勝過 [1][2] 編號），並把引用牆剝除的引用（含紅隊演示的 ghost citations）首次帶進面板，讓「發現 AI 錯誤」有實體落點。預設全部收合、一次只展開一張卡片（PaperTrail, arXiv 2602.21045：時間壓力下全量 claim-evidence 對映會損害可用性）。

### 使用者流程

- 1. 律師完成分析，在中欄草稿看到〔引用 n〕藥丸（既有樣式不變：grounded 為品牌色、未對齊為警告色——此雙色編碼即 CEUR-WS Vol-4265 建議的依對齊信心著色，已存在，不再加第三種顏色以免雜訊）。
- 2.（可選的第一層）滑鼠在藥丸上停留 0.5 秒 → 浮出輕量摘要 Tooltip：patent_no · section + 段落前約 100 字。純滑鼠便利功能；鍵盤與觸控使用者走第 3 步的 popover（維持 UX_REVIEW T7 的可及性原則）。
- 3. 點擊 / Enter / focus 藥丸 → 既有 Popover：完整來源段落 blockquote +「在前案面板開啟」按鈕。
- 4. 按「在前案面板開啟」→ 右欄（<1536px 時為 Dialog）捲動至對應前案卡片並『釘選對照』：卡片展開全文（解除 line-clamp-4）、草稿句與段落共有的字詞加底色 <mark>、顯示〔引用對齊／引用未對齊／無法自動比對〕徽章與「字詞覆蓋 NN%」（與既有 element_table.score 同一誠實框架：確定性的字詞統計，非模型信心）。未對齊時列出「草稿用語未見於本段：…」（alignment[].missing_terms）。
- 5. 需要上下文 → 卡片內既有「查看完整段落」開 Dialog（第四層揭露）。
- 6. 遇到〔已移除引用〕藥丸 → popover 新增「在證據面板檢視」→ 右欄頂部『引用牆移除的引用』區塊自動展開：列出被剝除的引用字串；紅隊演示注入者另掛〔演示注入〕徽章（與 demo_injected_citations 交叉比對）。
- 7. 點另一個藥丸即切換對照；按卡片上的 ✕ 清除；切換核駁理由或重新分析時自動清除釘選。

### 線框圖

```text
【狀態 A｜≥1536px 三欄－點「在前案面板開啟」後，右欄(380px, sticky)釘選對照】
┌─ 中欄：答辯草稿 ───────────────────────────┐┌─ 右欄：前案證據 ──────────────────────────┐
│ …該微通道具非均勻截面〔引用1〕，且採銅質… ││ ▸ 引用牆移除的引用（2）          （收合） │
│                ▲點擊                       │├───────────────────────────────────────────┤
│ ┌─ Popover（既有）────────────────┐        ││ 檢索到的前案段落                          │
│ │ 引用來源                        │        ││ ┌ 引用1 US7654321 ─「對照中」────── ✕ ──┐│
│ │ US7654321 · claim_1             │        ││ │ claim_1 · 字詞覆蓋 82%   〔引用對齊〕  ││
│ │ 「一種具有非均勻截面之微通道…」│        ││ │ 一種具有▒非均勻截面▒之▒微通道▒散熱   ││
│ │ 〔在前案面板開啟〕──────────────┼───────▶││ │ 結構，其基板為▒銅質▒，藉由…(全文展開) ││
│ └─────────────────────────────────┘        ││ │ ▒底色▒＝與草稿句共有字詞（字詞重疊，  ││
│                                            ││ │ 非語意判定）          〔查看完整段落〕 ││
│ 其中蝕刻深度隨位置變化〔引用未對齊2〕⚠    ││ └────────────────────────────────────────┘│
│ （既有警告樣式；不可直接接受）             ││ ┌ 引用2 US6543210 ───────────────────────┐│
│                                            ││ │ spec_para_3 · 字詞覆蓋 45%〔引用未對齊〕││
│                                            ││ │ （折疊：line-clamp 4 行…）            ││
│                                            ││ │ 草稿用語未見於本段：蝕刻、深度         ││
└────────────────────────────────────────────┘│ └────────────────────────────────────────┘│
                                              └───────────────────────────────────────────┘
【狀態 B｜hover 0.5s 摘要 ＋ 已移除引用區展開（紅隊演示）】
│ …〔引用1〕← 滑鼠停留 0.5s                  ││ ▾ 引用牆移除的引用（2）          （展開） │
│    ┌ Tooltip（唯讀）──────────────┐        ││ ┌────────────────────────────────────────┐│
│    │ US7654321 · claim_1          │        ││ │ ✖ Phantom v. Citation      〔演示注入〕││
│    │ 一種具有非均勻截面之微通道散 │        ││ │ ✖ US 9999/0000001 A1       〔演示注入〕││
│    │ 熱結構，其中…（前 100 字）  │        ││ │ 引用牆已自草稿剝除；對應句顯示〔已移除 ││
│    └──────────────────────────────┘        ││ │ 引用〕，不可直接接受，請改寫或排除。   ││
│ …〔已移除引用〕✖ 點擊 → popover（既有文案││ └────────────────────────────────────────┘│
│   ＋新按鈕〔在證據面板檢視〕）──────────────▶（<1536px：右欄內容改以既有 Dialog 呈現，  │
│                                            │  行為相同；釘選狀態在 Dialog 重開時保留） │
```

### 狀態（載入／空／錯誤／深色）

- loading：無新網路請求（全部資料已在 analyze payload）；分析進行中整頁為 RunningPanel，本功能不出現。字詞高亮為同步計算，段落 ≤4096 字無需 loading 態。
- empty：無檢索命中 → 既有 analyze.refs.no_hits 空狀態；引用查無來源（如法條字串）→ popover 顯示既有 citation.no_source 且不渲染「在前案面板開啟」；invalid_citations 為空 → 移除引用區整段不渲染（預設收合原則，PaperTrail）；alignment 缺席（舊快取 payload）→ 不顯示徽章/覆蓋率/高亮，完全退回現行行為。
- error：純前端功能，無錯誤態；ref 對不到卡片時退回 patent_no 匹配，再對不到則僅不釘選（不丟 toast，不打斷工作流）。
- dark mode：全部使用語意 token——<mark> 用 bg-brand-soft/text-brand-fg、釘選框 border-brand-fg、移除區 danger-soft、徽章走既有 Badge tone；.dark 下自動換色，無新硬編顏色。注意 <mark> 需明確覆寫 UA 預設黃底（加 bg-brand-soft 即覆寫）。

### 程式變更

- **`frontend/src/components/analyze/ReferencesPanel.jsx`**
  核心改動。(1) selectedCitation 由「2.2 秒閃爍」升級為釘選：以 nonce 觸發 scrollIntoView 與既有 ring 動畫（保留），但 border-brand-fg 與展開狀態持續到清除為止；選中卡片加 data-selected="true"（不改 reference-card testid）、解除 line-clamp-4、顯示「對照中」標籤與 ✕ 清除鈕（testid evidence-clear-selection）。(2) 命中卡片優先以 selectedCitation.ref 對 metadata.ref_index 匹配，缺 ref 時退回現行 patent_no 匹配（相容 ElementTable 與舊 payload）。(3) 從 result.drafts.find(d => d.rejection_id === activeRejectionId).alignment 以 ref 字串（完整 "[GROUNDED_REF_n]" token，alignment.py:397——切勿用 sentence_index 對映）為每張卡掛對齊徽章（supported/unsupported/unverifiable；testid evidence-align-badge）＋「字詞覆蓋 NN%」(lexical_support)＋missing_terms 列表；無對應列（法條引用、舊快取）則不顯示。(4) 選中卡片以 evidenceAlign.js 計算 sentenceText 與 hit.text 的共有字詞，渲染 <mark class="rounded-sm bg-brand-soft px-0.5 text-brand-fg">（CEUR-WS Vol-4265：同感知成本下提高信任與來源查看次數；arXiv 2405.20434：高亮優於編號）。(5) 新增頂部『引用牆移除的引用』收合區（testid evidence-removed-section，切換鈕 evidence-removed-toggle）：draft.invalid_citations 非空才渲染，項目與 demo_injected_citations 交集者加〔演示注入〕徽章；selectedCitation.removed=true 時自動展開並捲至該區。
- **`frontend/src/components/DraftEditor.jsx`**
  (1) CitationText 把整行 text 以 sentenceText 傳給 CitationPill；onCitationClick payload 擴充為 {patentNo, ref: `[GROUNDED_REF_${n}]`, sentenceText, nonce}（舊欄位保留，向下相容）。(2) CitationPill 的 PopoverTrigger 外包既有 ui/overlay Tooltip（delayDuration 500ms）做 hover 摘要：patent_no · section + hit.text 前 100 字（testid citation-hover-preview）；click/focus popover 原封不動（不違反 UX_REVIEW T7 的「不可只靠 hover」）。Radix Tooltip+PopoverTrigger 需 asChild 合成，若衝突則此項整段可砍（popover 本身已是一次互動看到段落）。(3) RemovedPill 接收 onCitationClick，popover 加「在證據面板檢視」按鈕（testid citation-removed-panel-link），呼叫 onCitationClick({removed: true, nonce: Date.now()})；CitationText 把 onCitationClick 傳入 RemovedPill。
- **`frontend/src/components/Analyze.jsx`**
  selectedCitation state 形狀擴充（仍為本地 useState）；新增兩個 effect：activeRejectionId 變更或 result 變更時 setSelectedCitation(null)（避免跨核駁理由/跨分析的殘留釘選）；handleCitationClick 不變（<isWide 仍開 Dialog）。ReferencesPanel 無需新 props（draft 可由 result+activeRejectionId 自行求得）。
- **`frontend/src/lib/evidenceAlign.js（新檔）`**
  純邏輯模組（比照 draftText/citations 的 lib+vitest 模式）：tokenize（ASCII 詞 ≥3 字元＋CJK bigram）、sharedTerms(sentenceText, passage)、segmentsWithMarks(passage, terms) → [{text, marked}] 供面板渲染。不碰 DOM。
- **`frontend/src/lib/evidenceAlign.test.js（新檔）`**
  vitest：中英混排、CJK bigram、空輸入、重疊詞合併、不產生巢狀 mark 區段。
- **`frontend/src/lib/i18nPages.js`**
  citation.view_removed_in_panel 與 evidence.* 新 key 加入 zh 區塊（~line 72 citation 旁新增 evidence 區塊）與 en 區塊（~line 431 旁），兩語缺一不可。

### 使用的既有資料欄位（已核對存在）

- result.related_prior_art[].{patent_no, section, text, score, metadata.rejection_id, metadata.ref_index} — 段落全文已在 payload（models.py:118-127；orchestrator.py:505-506 打 tag），無需新端點
- result.drafts[].alignment[].{ref, status, lexical_support, semantic_similarity, missing_terms} — 後端已回但 SPA 目前未用；ref 為含方括號的 "[GROUNDED_REF_n]"（alignment.py:397），一律以 ref token 對映，不可用 sentence_index（後端分句器與前端 splitIntoLines 不保證同步）
- result.drafts[].invalid_citations — 移除引用區的資料來源（VerificationBanner 已在用同一欄位）
- result.drafts[].demo_injected_citations — 紅隊演示〔演示注入〕徽章交叉比對
- result.drafts[].blocked_reason — prompt_injection 隔離時草稿為佔位文字、無藥丸，面板維持現狀
- result.oa.rejections[].cited_prior_art — 既有面板 examiner-cited 區塊，不動

### 後端變更需求

- 必要：無——全部資料今日已在 AnalysisResponse 中。
- 可選（Phase 2，~2 行後端）：orchestrator.py:594-602 把 verify_citations 已算出但丟棄的 cross_jurisdiction_citations 複製到 DraftResponse（models.py 加一個 default_factory=list 欄位），讓移除引用區能把「跨法域法條」與「捏造引用」分開標示；不加也不影響本設計其餘部分。

### 新增 i18n keys

- citation.view_removed_in_panel: '在證據面板檢視'（en: 'View in evidence panel'）
- evidence.selected_badge: '對照中'（en: 'Pinned'）
- evidence.clear_selection: '清除對照'（en: 'Clear pinned source'）
- evidence.align.supported: '引用對齊'（en: 'Citation aligned'）
- evidence.align.unsupported: '引用未對齊'（en: 'Citation not aligned'）
- evidence.align.unverifiable: '無法自動比對'（en: 'Not auto-checkable'）
- evidence.align.coverage: '字詞覆蓋 {{pct}}%'（en: 'Term coverage {{pct}}%'）
- evidence.align.hint: '依字詞重疊自動比對，僅供定位參考；是否支持論點由專利師判斷。'（en: 'Automated lexical check for navigation only; whether the passage supports the argument is the attorney's call.'）
- evidence.missing_terms: '草稿用語未見於本段：{{terms}}'（en: 'Draft terms not found in this passage: {{terms}}'）
- evidence.marks_hint: '底色＝與草稿句共有的字詞（字詞重疊，非語意判定）'（en: 'Highlights = terms shared with the draft sentence (lexical overlap, not a semantic judgment)'）
- evidence.removed_title: '引用牆移除的引用（{{count}}）'（en: 'Citations removed by the citation wall ({{count}})'）
- evidence.removed_note: '引用牆已自草稿剝除這些引用；對應句顯示〔已移除引用〕，不可直接接受，請改寫或排除。'（en: 'The citation wall stripped these from the draft; the affected sentences show [Citation removed] and cannot be accepted as-is.'）
- evidence.removed_demo_badge: '演示注入'（en: 'Demo-injected'）
- evidence.expand: '展開' / evidence.collapse: '收合'（en: 'Expand' / 'Collapse'）

### 新增 data-testid

- evidence-clear-selection — 釘選卡片上的 ✕ 清除鈕
- evidence-removed-toggle — 移除引用區展開/收合鈕
- citation-removed-panel-link — RemovedPill popover 內「在證據面板檢視」按鈕
- evidence-align-badge — 卡片對齊徽章（非互動，供 QA 斷言 data-status=supported|unsupported|unverifiable）
- evidence-removed-section — 移除引用區容器（非互動，供 QA）
- citation-hover-preview — hover 摘要 Tooltip 內容（非互動，供 QA）
- （另：既有 reference-card 加 data-selected 屬性，不改名）

### 邊界情況

- ghost citation／[CITATION_REMOVED]（紅隊演示）：RemovedPill 無對應 hit，故面板連結導向『引用牆移除的引用』區並自動展開；與 demo_injected_citations 交集者標〔演示注入〕——與既有 redteam-ghost-banner 的「注入 N → 牆剝除 N」敘事互補，不重複計數。
- 注入隔離（blocked_reason='prompt_injection'）：draft_text 為隔離佔位文字、無任何藥丸；面板不顯示對齊徽章與移除區（invalid_citations 為空），既有 redteam-quarantine-banner 照常。
- alignment 列仍以 [GROUNDED_REF_n] 記 ref，但 draft_text 中該 ref 已被改寫為 [UNSUPPORTED_REF_n]：藥丸端以 n 還原 GROUNDED token 查 lookup（既有行為），面板端同樣以 [GROUNDED_REF_{ref_index}] 對映——兩側一致。
- 同一專利被多個 ref 引用：優先以 ref→metadata.ref_index 精準釘選，patent_no 僅為後備（修正現行「只閃第一張同專利卡」的粗粒度）。
- 舊 gateway payload（hits 無 metadata tag，走 citations.js '*' fallback）：ref_index 缺 → 以 patent_no 後備匹配；alignment 多半也缺 → 自動降級為現行閃爍行為。
- ElementTable 的 onCitationClick 只帶 {patentNo, nonce}：面板以 patent_no 匹配並釘選，但無 sentenceText → 不渲染字詞高亮（只展開全文），不報錯。
- 中英跨語（如中文草稿引英文前案）：bigram/詞彙重疊可能近乎零 → 高亮稀疏；evidence.marks_hint 已言明「字詞重疊，非語意判定」，且 alignment.status 可能為 unverifiable（顯示「無法自動比對」而非誤導性的空高亮）。
- 段落極長（≤4096 字）：展開後卡片變高——右欄本身 overflow-y-auto，可接受；「查看完整段落」Dialog 仍在。
- 切換核駁理由／重新分析／切換案件：effect 清除釘選，避免指向不存在的 hit。
- 鍵盤與觸控：hover Tooltip 刻意不承載獨有資訊（ui/overlay 註解原則）；所有內容可由 click/focus popover 與面板到達。

### 對 demo 腳本／E2E 的影響

皆可不修改直接通過。(1) visual regression：desktop 基準為 1440×900（playwright.config.js:67），低於 2xl 1536px → 右側 ReferencesPanel 不在任何 workspace-result 基準圖中；草稿藥丸預設外觀零改動（不加新顏色通道）；e2e mock（tests/e2e/helpers/mock_backend.js）無 alignment/invalid_citations 欄位 → 新徽章/移除區在測試中不渲染。mobile 375px 同理。(2) demo_video_final.mjs：只使用 redteam-panel、redteam-ghost-banner、coverage-banner、verification-banner、draft-line、line-accept(-blocked)、line-exclude、signoff-*、export-result、account-menu——全部保留；腳本從不點擊 grounded-ref 或開 references。唯一理論風險是 glide() 滑過藥丸觸發 hover Tooltip 入鏡，故 Tooltip 延遲設 500ms（腳本滑過單點 <300ms）；若仍疑慮，hover 層整個是可砍項。(3) 既有 vitest（lib 純邏輯測試）不受影響；新 lib 附帶自己的測試。

### 工作量估計

M — 約一個工作天（solo）：evidenceAlign.js + vitest 約 1.5h、ReferencesPanel 釘選/徽章/移除區約 3h、DraftEditor 藥丸 payload + RemovedPill 連結約 1h、hover Tooltip 約 1h（可砍）、i18n + 深色/窄幅手測約 1h；可切兩階段——Phase 1（核心：釘選＋展開＋高亮＋移除區）半天可交，Phase 2（hover 摘要、對齊徽章、cross_jurisdiction 後端 2 行）另半天。

### 研究指出的風險與對策

- 時間壓力下的 UI 雜訊（PaperTrail, arXiv 2602.21045 的核心警告）：全量 claim-evidence 對映會傷害可用性 → 本設計預設全收合：移除區收合、卡片維持 line-clamp-4、一次只釘選展開一張卡、徽章只在有 alignment 資料時渲染；沒有常駐連線/畫線。
- 流暢 vs 反思的張力（arXiv 2601.14611）：對照側欄若太順手，律師可能只掃徽章不讀原文 → 徽章永遠伴隨可讀的原文段落與 evidence.align.hint 免責句；「接受」閘門（isAcceptBlocked）完全不依賴本功能，未對齊句照舊擋下——驗證的硬牆在 code，不在 UI（不變量 #5 不動）。
- 高亮造成的虛假信心（arXiv 2405.20434 顯示高亮提升信任——信任升高本身是雙面刃）：底色僅用中性 brand-soft（非成功綠）、文案明示「字詞重疊，非語意判定」、lexical_support 以既有 element_table『字詞覆蓋 %』框架呈現（確定性統計，非模型信心），verifier_confidence 照舊只以 ConfidencePips 呈現——不新增任何未校準數字。
- hover 層可及性/工程風險：Radix Tooltip 包 PopoverTrigger 的 asChild 合成偶有 ref 衝突；hover 又是觸控不可達 → 設計上 hover 不承載獨有資訊，整層列為第一個可砍項（砍掉後仍是 1 次點擊看到段落，仍滿足目標）。
- 釘選狀態殘留指向錯誤證據：核駁切換/重新分析時 effect 強制清除；ref 優先、patent_no 後備的匹配順序避免同專利多段落誤釘。
- sentence_index 陷阱（資料稽核明示）：後端 alignment 分句與前端 splitIntoLines 不同步——實作務必只用 ref token 對映；code review 時以此為驗收點。

### 可行性審查結果

**可行**：是

**審查修正（實作時必須採納）**：
- Data-path file is wrong in data_requirements: the analyze response never flows through frontend/src/api/queries.js (that file only has useQuota/useCases and an unused analyze mutation at queries.js:64). It flows api/client.js:179 (api.analyze) -> lib/workspace.jsx:220-231 (setFields result) -> Analyze.jsx:72 useWorkspaceField('result') -> ReferencesPanel props (Analyze.jsx:425 and 441). All listed fields do reach the component untransformed; only the cited file should be corrected.
- Alignment rows are NOT unique per ref: backend/ai_engine/alignment.py:382-410 emits one row per [GROUNDED_REF_n] occurrence per sentence, so two sentences citing the same ref produce two rows that can disagree (oa_analyzer.py dedupes unsupported via a set for exactly this reason). The spec's '以 ref 字串為每張卡掛對齊徽章' needs an explicit aggregation rule (suggest worst-status precedence unsupported > unverifiable > supported, plus lowest lexical_support, and union of missing_terms); sentence_index is rightly forbidden and rows carry no sentence text, so per-sentence badge resolution is impossible.
- ui/overlay.jsx Tooltip (lines 111-128) hardcodes delayDuration=300 and accepts no prop — the spec's 500ms requires adding a delayDuration prop to the shared component. Also, Radix tooltips open on FOCUS immediately regardless of delayDuration, so the 'hover 0.5s, 鍵盤走 popover' claim should read hover/focus; the focus-opened tooltip will appear during analyze_flow.spec.js:135-145 (pill.focus()+Enter) but that assertion is scoped to getByRole('dialog') (the popover), so it still passes. TooltipProvider is already mounted (AppShell.jsx:121), so the tooltip works inside Analyze.
- Demo honesty gap: demo_video_final.mjs records at 1920x1080 (>=1536 three-pane) with ghost injection on a real backend, so invalid_citations is non-empty and the NEW '引用牆移除的引用' collapsed section WILL be visible in the right panel in the recorded footage. Nothing asserts or clicks it (script testids: nav-analyze, redaction-preview, redteam-panel, analyze-submit, coverage-banner, redteam-ghost-banner, verification-banner, signoff-*, line-*, draft-line, export-result, account-menu, logout, nav-audit — all untouched), but 'demo 皆可不修改直接通過' understates the visible frame change. qa_redteam_shots.mjs runs at 1440x900 (panel in dialog, never opened) — unaffected.
- Visual regression: confirmed NOT re-baselined if implemented exactly as specified — desktop project is 1440x900 and mobile 375x812 (playwright.config.js:60-82; 3-pane starts at 1536 per Analyze.jsx:47/350), so ReferencesPanel is absent from all workspace-result baselines, and mock_backend.js defaultAnalysisResponse ships hits with metadata:{} and drafts without alignment/invalid_citations, so pills and panel render byte-identically. Caveat: ANY change to the pill's default DOM (e.g. wrapping markup that shifts layout even 1px beyond the 5% threshold) invalidates 6 committed baselines — keep the Tooltip wrapper render-neutral or budget a re-baseline.
- '段落極長（≤4096 字）' is not a real bound: RetrievalHit.text is capped at 5MB (models.py:34,125); 4096 only caps ElementEvidence.passage (models.py:446). In practice rag.py chunks per claim/section so passages are short, but evidenceAlign.segmentsWithMarks should defend itself (cap input length) rather than rely on a nonexistent guarantee.
- Phase 2 note: cross_jurisdiction citations are ALREADY appended to invalid_citations too (oa_analyzer.py:404-410), so they appear in the removed-citations section from Phase 1; the 2-line orchestrator.py:594-602 + models.py change (DraftResponse is extra=forbid, so the field must be declared) only enables separate labeling — implement without double-listing.
- Minor confirmations that check out exactly: orchestrator.py:506 tags metadata.rejection_id/ref_index; alignment.py:397 stores ref as the full '[GROUNDED_REF_n]' token; ElementTable.jsx:132 sends {patentNo, nonce}; DraftEditor.jsx:568 resolves [UNSUPPORTED_REF_n] via the GROUNDED key; i18nPages.js zh citation block starts at line 72 and en at line 431; trust_gates.spec.js:71 only uses citation-removed as a has: filter, unaffected by adding a popover button.

**資料缺口**：
- No unique alignment row per card: alignment[] is keyed (sentence_index, ref) and one ref can carry multiple rows with conflicting status/lexical_support — the spec must define an aggregation rule before the per-card badge is implementable (workaround exists: worst-status precedence; not a blocker).
- ReferencesPanel cards from an untagged payload (metadata:{} — the e2e default and older gateways) are filtered by cited_prior_art (citations.js:49-53), so a patent_no-fallback pin can legitimately find zero cards; the spec's silent no-pin degrade covers it but implementers should know the card list itself differs, not just the lookup.

**建議分期**：Spec's own phasing is sound; sharpen it to: Phase 1 (half day) = evidenceAlign.js + vitest, pin/expand/clear in ReferencesPanel (nonce scroll + data-selected + unclamp + ✕), extended pill payload {patentNo, ref, sentenceText, nonce}, shared-term <mark> highlight, and the removed-citations section with RemovedPill panel link (this alone delivers the goal: 1-2 interactions to a pinned source, plus the ghost-citation landing spot). Phase 2 (half day) = alignment badges + coverage % + missing_terms (requires first settling the duplicate-row aggregation rule), hover Tooltip (after adding a delayDuration prop to ui/overlay.jsx Tooltip), and the optional cross_jurisdiction backend field. If time is short, cut hover entirely as the spec already permits — the popover remains one-click.

**審查員核對紀錄**：
Confirmed every data_requirements field exists and reaches the SPA: RetrievalHit at models.py:118-127 with ref tagging at orchestrator.py:506; SentenceAlignment at models.py:195-212 populated at orchestrator.py:601 with ref='[GROUNDED_REF_n]' (alignment.py:397); invalid_citations/demo_injected_citations/blocked_reason at models.py:234/250/255, already consumed by RejectionReview.jsx:68/83/144. Result flows client.js:179 -> workspace.jsx:220-231 -> Analyze.jsx, not queries.js. Confirmed layout: 2xl grid 280/1fr/380px sticky panel (Analyze.jsx:350,418-429), 1536px WIDE_QUERY, sub-1536 Dialog (Analyze.jsx:434-445). Confirmed no testid conflicts: grep over src/tests/*.mjs found no evidence-*, citation-hover-preview, citation-removed-panel-link, or data-selected users; demo_video_final.mjs (1920x1080) and qa_redteam_shots.mjs (1440x900) touch none of the changed testids. Confirmed visual baselines safe: playwright desktop 1440x900 / mobile 375x812, mock_backend.js hits have metadata:{} and drafts lack alignment/invalid_citations. Confirmed invariants intact: feature is read-only presentation; isAcceptBlocked and the oa_analyzer.py:396-420 hard wall are untouched; lexical_support is a deterministic stat matching the element-table framing. Main defects found: duplicate alignment rows per ref need an aggregation rule, Tooltip hardcodes 300ms with no prop, and the removed-citations section will visibly appear in the 1920px demo video footage.


---

## 二、信心顯示改版（類別＋行為語言）

**設計標題**：信心顯示改版：類別＋行為語言標籤（撤掉未校準數字）

### 目標

把 UI 上所有「模型自評信心」的數字／序數顯示，改成描述系統實際核對行為的類別標籤。研究依據：未校準的 AI 信心會損害使用者的適當信賴，且使用者無法自行察覺失準（arXiv 2402.07632）；在數值、類別、自然語言三種格式中，類別／行為式標籤是最安全的預設（arXiv 2610.32883）。本產品的既有原則是「信心僅供參考，有效性由程式碼判定」——所以 UI 應該說「系統核對了什麼」，而不是「模型多有把握」。全面盤點後需改的數字面：(1) VerificationBanner 的驗證器信心圓點（RejectionReview.jsx:216，title/aria 仍暴露精確 %）；(2) 核駁標題列的辨識信心圓點（RejectionReview.jsx:50）。保留不動的數字面：ElementTable 的「字詞覆蓋 {{pct}}%」是確定性量測（本身就是行為語言，且已附免責聲明）；ReferencesPanel 的檢索「分數」是排序輔助非模型自信（列入 Phase 2 選項）；稽核紀錄與 API 回應中的數字一律不動。新的四層類別直接映射自既有驗證器輸出：逐字相符（alignment.status=supported、reason=lexical）／語意相符建議人工確認（reason=semantic）／無法自動核對（status=unverifiable：too_short、cross_script）／未對齊與已移除（沿用既有 UNSUPPORTED、REMOVED 顯示，不變）。rejection.confidence 僅單向使用：低於 0.6 時把中性標籤升級為警示（只會增加謹慎、永不增加保證）。

### 使用者流程

- 1. 律師完成分析進入 review 畫面，在每條核駁的「幻覺防禦」橫幅看到核對方式統計標籤：「逐字相符 2．語意相符 1．無法自動核對 1．法條白名單 1」——畫面上不再出現任何信心數字或圓點。
- 2. 滑鼠停留或鍵盤 focus 任一標籤，tooltip 以行為語言說明系統實際做了什麼（例：「這 1 句以語意相似度比對通過，非逐字核對——建議點開引用對照原文」）。
- 3. 律師點開草稿中的引用 pill，popover 第一行即顯示該引用的核對方式（已逐字核對到來源／語意相符請人工確認／無法自動比對請自行核對），下方照舊附來源段落全文，可立刻對照。
- 4. 對「語意相符」或「無法自動核對」的句子，律師對照原文後照常以 A／E／X 鍵逐句簽核；「引用未對齊」（UNSUPPORTED）不可直接接受、「已移除」（REMOVED）的既有阻擋行為完全不變。
- 5. 核駁標題列原本的辨識信心圓點改為中性標籤「AI 辨識，未經人工確認」；當模型自評偏低（<0.6）時自動升級為警示「辨識把握不足——請核對 OA 原文」。
- 6. 需要原始數值時（事後爭議），數值保留於分析 API 回應（verifier_confidence 與 rejection.confidence），UI 只是不再把未校準數字當結論展示。〔2026-12-20 審查更正：稽核紀錄只存請求／回應的雜湊與模型、token、延遲等欄位，**不含**信心數值——Audit 頁查不到數字，文案與本規格不得宣稱「保留於稽核紀錄」。〕

### 線框圖

```text
── 中欄 RejectionReview 卡片（主要狀態）────────────────────────────
┌ 核駁 1：103 顯而易見性  請求項 1, 3   〔AI 辨識，未經人工確認 ⓘ〕┐ ←parse-origin-chip
│ ▎……審查意見原文（blockquote，不變）……                            │   （取代原圓點）
│                                                                   │
│ ┌ 幻覺防禦 / Citation verification ────────────────────────────┐ │ ←verification-banner
│ │ 🛡 4 個引用全部驗證通過        〔grounded 4〕                 │ │   （testid 不變）
│ │ 核對方式：                                                    │ │
│ │ 〔✓ 逐字相符 2〕〔≈ 語意相符 1〕〔? 無法自動核對 1〕〔§ 法條 1〕│ ←verify-method-chips（新）
│ │ 由 qwen2.5:7b 把關                                            │ │   （取代驗證器信心圓點）
│ └───────────────────────────────────────────────────────────────┘ │
│ 答辯策略：……如〔引用 1〕所示……                                    │
│ 草稿：                                                            │
│ ▏本案請求項 1 具進步性，〔引用 1〕未揭露非均勻截面…    〔✓接受〕 │
└───────────────────────────────────────────────────────────────────┘

── 次要狀態 A：引用 pill popover（點擊／Enter 開啟，非 hover-only）──
   〔引用 1〕
    └─┌ Popover ─────────────────────────────────┐
      │ ≈ 此句與來源段落語意相符（非逐字）        │ ←citation-check-status（新）
      │   ——請對照下方原文確認。                  │
      │ 來源：US7654321 · claim_1                 │
      │ ▎……來源段落全文（blockquote，不變）……    │
      │ 〔在前案窗格開啟〕                        │
      └───────────────────────────────────────────┘

── 次要狀態 B：chip hover tooltip ──────────────────────────────────
   〔≈ 語意相符 1〕
     └ tooltip：「這 1 句以語意相似度比對通過，非逐字核對——
        建議點開引用對照原文。」

── 次要狀態 C：無逐句資料（舊快取或僅法條引用）─────────────────────
│ 核對方式：〔✓ 來源集已核對（未逐句比對） ⓘ〕                     │

── 次要狀態 D：辨識把握不足（rejection.confidence < 0.6，單向警示）─
┌ 核駁 2：112 記載不明確  請求項 5 〔⚠ 辨識把握不足——請核對 OA 原文〕┐

── 既有錯誤狀態（不變）：removed>0 → 紅色橫幅＋〔removed N〕badge；
   unsupported>0 → 黃色橫幅＋alignment-banner badge＋pill 阻擋接受。
```

### 狀態（載入／空／錯誤／深色）

- loading：分析中由 RunningPanel 整頁接管（既有行為），chips 無 loading 態需求；不加 skeleton。
- empty／fallback：draft 無 alignment（舊快取、e2e mock、僅法條引用）且 grounded>0 → 單顆 membership chip；grounded 資料全缺 → banner 維持既有中性「引用驗證資訊不足」，chips 整組不渲染；rejection.confidence 為 null → parse-origin-chip 顯示中性文案、不升級警示。
- error：removed>0 → banner 既有紅色錯誤態不變，chips 照常顯示（讓律師看到「其餘引用是怎麼核對的」）；blocked_reason='prompt_injection' → 草稿被隔離、無引用 → chips 不渲染，既有 redteam-quarantine-banner 獨挑大樑。
- dark mode：chips 一律用 Badge 的語意 tone（success/info/warning/neutral ＋ *-soft 底色，.dark 時由 @theme inline 的 --cw-* 變數自動換色）；圖示繼承 currentColor；不得寫死 hex 或 navy-* primitive；Tooltip 用 overlay.jsx 既有實作（已 dark-safe）。禁用色覺單一通道：每顆 chip 同時有圖示＋文字，不靠顏色區分（頻率格式研究 arXiv 2301.05809 的「給計數不給比例」原則也由 {{count}} 落實）。

### 程式變更

- **`frontend/src/lib/verifyMethod.js`**
  新檔。純邏輯：methodSummary(draft) 由 draft.alignment[] 統計 {lexical, semantic, unverifiable} 計數（lexical = status==='supported' && reason==='lexical'；semantic = supported && reason==='semantic'；unverifiable = status==='unverifiable'），並由 grounded_citations 算 statutes（不符 /^\[GROUNDED_REF_\d+\]$/ 的筆數）與 hasAlignment 旗標；methodForRef(alignment, refToken) 以 ref 全字串（"[GROUNDED_REF_n]"）查表、同 ref 多列取最保守（unverifiable > semantic > lexical）。附 verifyMethod.test.js（vitest，比照 confidence.test.js 模式）。重要：一律以 ref token 對映，絕不用 sentence_index（後端分句器與 splitIntoLines 索引不保證一致）。
- **`frontend/src/components/analyze/VerifyMethodChips.jsx`**
  新檔。呈現層：root testid verify-method-chips，每個計數 >0 才渲染一顆 chip（data-testid verify-method-chip、data-method=lexical|semantic|unverifiable|statute|membership），用既有 Badge 元件（tone：lexical=success、semantic=info、unverifiable=warning、statute=neutral、membership=neutral）＋ ui/overlay.jsx 的 Tooltip 包裹；tooltip 內容同時放進 aria-label（overlay.jsx 規約：tooltip 只能重複他處已有的資訊）。fallback：hasAlignment=false 且 groundedCount>0 → 單顆 membership chip。圖示用 lucide：CheckCheck（逐字）、ScanSearch（語意）、HelpCircle（無法核對）、Scale（法條）。
- **`frontend/src/components/analyze/RejectionReview.jsx`**
  兩處替換：(1) 第 50 行標題列 <ConfidencePips score={rejection.confidence} labelKey="confidence.kind.parse"/> 改為 parse-origin-chip（小型 Badge＋Tooltip；rejection.confidence 為 null 或 ≥0.6 → 中性「AI 辨識，未經人工確認」，<0.6 → warning tone「辨識把握不足——請核對 OA 原文」；加程式註解說明「未校準數字僅單向用於升級警示」）。(2) VerificationBanner 第 216 行 ConfidencePips(verifier) 整行移除，改插入 <VerifyMethodChips draft={draft}/>（放在 badges 列之後、verified_by 行之前）；第 147-151 行的 confidence 計算一併刪除。banner 既有 tone 邏輯、grounded/removed/alignment-banner badges、verifier_model 行、全部 testid 不動。另外把 methodForRef 建好的 alignmentByRef 查表往下傳給 CitationText / DraftEditor。
- **`frontend/src/components/DraftEditor.jsx`**
  CitationText 與 CitationPill 增加選用 prop alignmentByRef（無傳入時行為完全不變，策略段落可暫不傳）。grounded pill 的 popover（~598 行起）在來源資訊上方加一行 citation-check-status：依 methodForRef 顯示 citation.check.lexical/semantic/unverifiable 文案；查無列時顯示 citation.check.membership。pill 本體外觀、UNSUPPORTED 與 REMOVED pill、阻擋接受邏輯（isAcceptBlocked）全部不動。DraftEditor 把 alignmentByRef 透傳給內部 CitationText。
- **`frontend/src/components/ui/ConfidencePips.jsx 與 frontend/src/lib/confidence.js`**
  不刪檔（confidence.test.js 仍引用、避免無謂 churn），檔頭加 @deprecated 註解指向 verifyMethod.js；此改版後無任何渲染呼叫點，confidence-pips testid 自然從 DOM 消失（demo .mjs 腳本經全文搜尋確認無人引用；僅 ux_2026_09.spec.js 需同步調整，見 demo_impact）。後續 cleanup 再移除。
- **`frontend/src/lib/i18n.js`**
  於 zh-TW 與 en 兩個語言塊同時新增 verify.*、citation.check.*、parse.origin.* 鍵（見 i18n_keys）。既有 confidence.*、analyze.verifier.conf、analyze.drafts_meta.verifier_conf/confidence 成為死鍵，先保留不刪（降低 diff 風險），加註 TODO cleanup。
- **`frontend/tests/e2e/ux_2026_09.spec.js`**
  第 72-76 行：原斷言 confidence-pips 可見且 aria-label 含 %，改為斷言 parse-origin-chip 與 verify-method-chips 可見，且 verification-banner 與核駁標題列內 getByText(/\d+%/) 計數為 0（不可用全頁斷言——ElementTable 的「字詞覆蓋 %」是刻意保留的確定性量測）。mock_backend.js 的 defaultAnalysisResponse 無 alignment 欄位 → 正好覆蓋 membership fallback 路徑，可順手補一組含 alignment 的案例驗證三種 chip。
- **`frontend/tests/e2e/__screenshots__/visual_regression.spec.js/*.png`**
  workspace-result 三張（desktop/mobile/dark）因 banner 內容改變需以 npx playwright test visual_regression --update-snapshots 重拍（本分支本來就隨 re-skin 例行更新中，見 git status）。workspace-setup 三張不受影響。

### 使用的既有資料欄位（已核對存在）

- drafts[].alignment[] — {ref: "[GROUNDED_REF_n]"（全字串，與 SPA citationLookup 鍵一致，backend/ai_engine/alignment.py:397）, status: supported|unsupported|unverifiable, reason: lexical|semantic|too_short|cross_script|low_overlap（alignment.py:346-366）, missing_terms[]}（backend/shared/models.py:195-212、DraftResponse.alignment models.py:243）——目前 SPA 完全未用，本設計是它的第一個消費者
- drafts[].grounded_citations / invalid_citations / unsupported_citations（models.py:234-244）——沿用既有 badge 計數；grounded_citations 中不符 [GROUNDED_REF_n] 格式者計入法條白名單 chip
- drafts[].verifier_model（models.py:238）——「由 {{model}} 把關」行保留不動（e2e 斷言依賴）
- drafts[].verifier_confidence —— UI 不再消費（僅存於 API 回應；稽核只存雜湊。零後端變更）
- oa.rejections[].confidence（models.py Rejection）——僅單向消費：<0.6 時把 parse-origin-chip 升級為警示，不再以任何形式顯示數值
- drafts[].demo_injected_citations、drafts[].blocked_reason —— 紅隊邊界案行為沿用既有消費點（RejectionReview.jsx:68-92）

### 後端變更需求

- 無必要後端變更——四層類別全部由既有回應欄位（alignment[].status/reason、grounded/invalid/unsupported_citations）映射；數字（verifier_confidence、rejection.confidence）依規格原樣留在 API 回應（稽核紀錄只存雜湊，本就不含數值）。
- （選用、非本案範圍）orchestrator.py:594-602 目前把 verify_citations 算出的 cross_jurisdiction_citations 丟棄；若日後要在 removed 類別下細分「跨法域引用」子標籤，補 1 行複製＋models.py 一個欄位即可。

### 新增 i18n keys

- verify.heading = '核對方式：'（en: 'Checks performed:'）
- verify.chips_aria = '引用核對方式統計'（en: 'Citation check methods'）
- verify.method.lexical = '逐字相符 {{count}}'（en: 'verbatim-checked {{count}}'）
- verify.method.semantic = '語意相符 {{count}}'（en: 'semantic match {{count}}'）
- verify.method.unverifiable = '無法自動核對 {{count}}'（en: 'not auto-checkable {{count}}'）
- verify.method.statute = '法條白名單 {{count}}'（en: 'statute whitelist {{count}}'）
- verify.method.membership = '來源集已核對（未逐句比對）'（en: 'source-set checked (no per-sentence data)'）
- verify.tip.lexical = '這 {{count}} 句已逐字核對：句子用語與所引段落的字詞重疊達到門檻。'
- verify.tip.semantic = '這 {{count}} 句以語意相似度比對通過，非逐字核對——建議點開引用對照原文。'
- verify.tip.unverifiable = '這 {{count}} 句過短或跨語言，系統無法自動比對——請人工核對。'
- verify.tip.statute = '{{count}} 筆法條引用與內建法條白名單比對通過。'
- verify.tip.membership = '引用均存在於檢索到的來源集；本次結果沒有逐句比對資料，請自行對照原文。'
- citation.check.lexical = '此引用所在句子已逐字核對到來源段落。'
- citation.check.semantic = '此句與來源段落語意相符（非逐字）——請對照下方原文確認。'
- citation.check.unverifiable = '此句過短或跨語言，系統無法自動比對——請自行核對下方原文。'
- citation.check.membership = '此引用存在於來源集；本次結果無逐句比對資料。'
- parse.origin.default = 'AI 辨識，未經人工確認'（en: 'AI-parsed, not human-confirmed'）
- parse.origin.low = '辨識把握不足——請核對 OA 原文'（en: 'Low parse certainty — check the OA text'）
- parse.origin.tip = '核駁類型與請求項清單由模型辨識；原始信心數值保留於 API 回應（稽核紀錄僅存請求與回應的雜湊，不含數值本身）。'〔2026-12-20 審查更正原文案：稽核不存數值〕

### 新增 data-testid

- verify-method-chips（chip 群 root，位於 verification-banner 內）
- verify-method-chip（每顆 chip，附 data-method=lexical|semantic|unverifiable|statute|membership 供精準選取）
- citation-check-status（grounded pill popover 內的核對方式行）
- parse-origin-chip（核駁標題列，取代 parse 圓點；警示態加 data-low="true"）

### 邊界情況

- 紅隊幽靈引用演示（demo_ghost_citation）：注入的捏造引用進 invalid_citations → banner 紅色態＋〔removed N〕badge＋草稿內 [CITATION_REMOVED] pill 全部沿用；chips 仍統計存活引用的核對方式，redteam-ghost-banner testid 不動——演示敘事反而更強：「被剝除的」與「被逐字核對的」並排可見。
- 注入隔離（blocked_reason='prompt_injection'）：草稿是隔離占位文、無引用、alignment 空 → chips 不渲染，quarantine 橫幅照常；不可讓 membership fallback 誤觸發（需同時檢查 groundedCount>0）。
- 同一 [GROUNDED_REF_n] 在草稿出現多次且逐句狀態不同：popover 取最保守列（unverifiable 優先於 semantic 優先於 lexical）；banner 計數按 alignment 列數統計（一句一列），tooltip 文案以「句」為單位避免與引用數混淆。
- chips 總數 ≠ grounded 總數（法條無 alignment 列、同 ref 多句）：文案絕不寫「N/N 全部」——沿用既有 V-F5 審查規則（無誠實分母就不給分母）。
- unsupported 引用：已被後端改寫為 [UNSUPPORTED_REF_n]，不會出現在 grounded pill 的查表路徑；其阻擋接受（line-accept-blocked）與黃色 pill 完全不變。
- 舊快取 payload（cache 命中回傳 2026-09 前格式）：alignment 欄位缺失 → membership fallback，不拋錯。
- 語言切換：chips 與 tooltip 全走 i18n，en 文案同步提供；count=0 的 chip 不渲染，避免「逐字相符 0」這種反效果訊息。

### 對 demo 腳本／E2E 的影響

frontend/demo_video_final.mjs：不需修改——它對本區只做 getByTestId('verification-banner') 捲動與鏡頭滑過（第 120-124 行），testid 保留；畫面上 chips 取代圓點反而讓「幻覺防禦」特寫更有內容。其他 demo/QA .mjs 經全文搜尋均未引用 confidence/pips。e2e：analyze_flow.spec.js 的 banner 測試（斷言移除數、清單、verifier_model）不受影響；唯一需要的最小調整是 ux_2026_09.spec.js:72-76（原本斷言 confidence-pips 存在且 aria-label 含 %，約 4 行改為斷言新 chip 存在且 banner/標題列無 % 文字）；visual_regression.spec.js 的 workspace-result 三張快照需 --update-snapshots 重拍（本分支因 re-skin 已在例行更新這批 png），workspace-setup 三張不變。vitest 新增 verifyMethod.test.js，confidence.test.js 保留照跑。

### 工作量估計

S——約 4 至 6 小時：1 個純邏輯 lib＋單元測試（1.5h）、1 個呈現元件（1h）、RejectionReview 兩處替換＋DraftEditor popover 一行（1h）、i18n 雙語鍵（0.5h）、1 個 e2e 測試調整＋快照重拍（1h）；零後端變更，可整包單獨上、也可砍到只剩 banner chips（Phase 1）而把 popover 行與 parse chip 留作 Phase 2。

### 研究指出的風險與對策

- 過度保證的綠色標籤：研究指出類別標籤同樣會改變信任（arXiv 2610.32883），「逐字相符」若被讀成「內容正確」就重蹈覆轍。緩解：T1 文案只陳述核對行為（字詞重疊達門檻），絕不出現「正確／可靠」字眼；tooltip 明說核對的是字面重疊；removed/unsupported 永遠優先於 chips 呈現（banner tone 邏輯不變）。
- 時間壓力下的視覺雜訊：3-pane 已經很密，每條核駁多一排 chips 可能被跳過。緩解：count=0 不渲染（常態只剩 1-2 顆）、chips 只出現在 banner 一處而非逐句標注、逐句細節收進 pill popover 按需展開。
- 信任脆弱性（arXiv 2310.13544）：一次「語意相符」結果事後被律師發現引用錯誤，信任回復很慢。緩解：T2 永遠帶「建議人工確認」且用 info 而非 success tone——語意比對在這個 UI 裡永遠不給綠燈。
- parse 警示閾值仍建立在未校準數字上：<0.6 的升級本質上還是用了那個數字。緩解：單向使用（只會增加謹慎、永不增加保證），程式註解與本 spec 均載明；最壞情況是多提醒一次「請核對原文」，與誠實原則一致（arXiv 2402.07632 的陷阱是數字「給出保證」，不是數字「觸發警告」）。
- 進階使用者／QA 失去數字：驗證器信心從 UI 完全消失可能引發「資訊被藏起來」的質疑。緩解：數字原樣留在 API 回應（稽核紀錄只存雜湊、不含數值），AuditView 不動；parse.origin.tip 明文告知數字的去處。
- 法條白名單 chip 的誠實性：法條只做了白名單成員核對，不是內容比對——tooltip 文案已限定「與內建法條白名單比對通過」，不得寫成「已驗證法條內容」。
- 測試連動：confidence-pips testid 從 DOM 消失違反「不移除 testid」的字面原則——已查證僅 ux_2026_09.spec.js 一處引用（demo 腳本皆無），該測試本來就斷言『aria-label 含 %』、在撤數字後必然要改，屬本改版的最小必要測試調整，於 demo_impact 中明列。

### 可行性審查結果

**可行**：是

**審查修正（實作時必須採納）**：
- Statute-chip classifier is over-broad: non-[GROUNDED_REF_n] entries in grounded_citations come from THREE paths in backend/ai_engine/oa_analyzer.py:398-420 — statutes (:403-413) AND drafts naming a grounded patent number directly (_matches_grounded_patent, :414-416). Counting everything non-GROUNDED_REF as 「法條白名單」 would mislabel a plain patent-number citation as a statute, violating the spec's own honesty rule. Fix: classify client-side with a statute-shaped regex (專利法/第N條/U.S.C./§ …) and put the remainder in a generic 「其他已核對引用」 chip or into the membership chip.
- i18n keys should go in frontend/src/lib/i18nPages.js, not i18n.js: the live citation.* namespace is defined there (zh-TW line 72, en line 431) and the live analyze.verifier.* strings too (zh lines 60-70); i18nPages is deep-merged over i18n.js at i18n.js:1003-1004, and the i18n.js analyze.verifier block (394-400) is overridden legacy with mixed-language strings. Adding citation.check.* in i18n.js would technically survive the deep merge but splits one namespace across two files.
- Membership/statute tooltip wording: 「引用均存在於檢索到的來源集」 is inaccurate when grounded_citations contains whitelisted statutes or direct patent-number cites (they pass a whitelist/name match, not retrieval-set membership). Qualify the sentence, e.g. 「GROUNDED 引用均存在於來源集；法條另經白名單核對」.
- VerifyMethodChips keyboard focus: Badge renders a plain <span> (ui/badge.jsx:69) — not focusable, so user_flow step 2's 「鍵盤 focus」 tooltip never fires. Give each chip tabIndex={0} (Radix Tooltip opens on focus) or render it as a button; Badge is forwardRef so asChild works either way.
- ux_2026_09.spec.js:73-76 rewrite: note the banner shows no visible % today — the exact % lives only in aria-label/title (ConfidencePips.jsx:22-23), so a getByText(/\d+%/) count-0 assertion passes even before the change. The load-bearing assertions are: expect(page.getByTestId('confidence-pips')).toHaveCount(0) plus visibility of parse-origin-chip and verify-method-chips; keep the % check scoped to banner+header as a belt-and-braces.
- RejectionReview.jsx must also drop the now-unused `import ConfidencePips` (line 5) or `npm run lint` fails on no-unused-vars — the spec keeps the file but doesn't mention the import.
- Internal ambiguity: the RejectionReview change says to pass alignmentByRef down to CitationText (which also renders the STRATEGY paragraph at RejectionReview.jsx:103-107), while the DraftEditor change says 「策略段落可暫不傳」. Alignment rows are computed from draft_text sentences only (alignment.py align_draft), so a strategy pill would show a check-status for a different sentence. Resolve: pass alignmentByRef only to the DraftEditor path, not the strategy CitationText.
- Visual snapshots: workspace-result desktop/mobile/dark (3 PNGs) WILL change — the banner swaps pips for chips and the header swaps the parse pips for a chip. These same PNGs are already modified in the working tree by the in-flight re-skin (git status), so re-baseline ONCE after the re-skin lands to avoid folding two visual changes into one baseline. workspace-setup PNGs are unaffected (chips only render in the result view) — spec claim confirmed.
- element_table_alignment.spec.js:128-137 already ships an alignment-bearing mock (withTableAndUnsupported) — reuse it for the three-chip e2e case instead of writing a new fixture; its assertions (alignment-banner text, not-containText 全部通過驗證, line-accept-blocked) are unaffected by adding chips.

**資料缺口**：
- None blocking. All six data_requirements verified present and flowing: alignment (models.py:243, orchestrator.py:601), grounded/invalid/unsupported_citations (models.py:223/234/244, orchestrator.py:595-602), verifier_model (models.py:238, orchestrator.py:598), verifier_confidence (models.py:235), rejection.confidence (models.py:87), demo_injected_citations/blocked_reason (models.py:250/255, consumed at RejectionReview.jsx:68-92). Note rejection.confidence is a REQUIRED float, never null — the spec's null branch is dead code against the real backend (harmless for old mocks).
- Spec's optional note verified accurate: cross_jurisdiction_citations is computed and returned (oa_analyzer.py:397-409, :472) but never copied onto the draft by orchestrator.py:594-602 — correctly marked out of scope.

**不變量衝突**：
- None. Frontend-display-only: the Q14 hard wall (verify_citations), 409 export gate / isAcceptBlocked, UNSUPPORTED/REMOVED pill blocking, audit rows and API payloads are all untouched. One-way use of rejection.confidence (<0.6 escalates to warning, never adds assurance) is consistent with the 'confidence advisory, validity decided by code' principle, and verifier_confidence remains in the API response and audit trail as the spec requires.

**testid 衝突**：
- No renames/removals of testids used by demo or e2e scripts: verification-banner (kept; demo_video_final.mjs:120), alignment-banner, redteam-ghost-banner, redteam-quarantine-banner, grounded-ref, unsupported-ref, citation-removed, line-accept, line-accept-blocked all untouched. qa_redteam_shots.mjs uses only nav-analyze/analyze-submit.
- confidence-pips disappears from the DOM (component kept, call sites removed). Verified its ONLY consumer is ux_2026_09.spec.js:73-76, which the spec already schedules for rewrite — that test's current assertion (aria-label contains %) is incompatible with the goal, so the change is the minimum necessary. New testids (verify-method-chips, verify-method-chip, citation-check-status, parse-origin-chip) collide with nothing in the repo.

**建議分期**：Effort S (4-6h) is realistic for a solo dev — data already flows to the component, both replacement sites are single expressions (RejectionReview.jsx:50 and :216 + the 147-151 fallback calc), and Badge/Tooltip primitives exist. If cutting further: Phase 1 = verifyMethod.js + VerifyMethodChips in the banner + ux spec fix + snapshot re-baseline (~3h); defer the pill popover citation-check-status line and the parse-origin-chip to Phase 2, since the banner chips alone remove the most prominent uncalibrated number.

**審查員核對紀錄**：
Read both replacement sites: RejectionReview.jsx:50 (parse pips) and :216 (verifier pips, fed by the 147-151 fallback calc); line refs in the spec are exact. Confirmed alignment data exists end-to-end: alignment.py:393-404 emits rows keyed by full "[GROUNDED_REF_n]" (m.group(0), :397), orchestrator.py:601 copies them onto DraftResponse.alignment (models.py:243), Analyze.jsx:381 passes the raw draft to RejectionReview — the SPA indeed never consumes it today. Confirmed Badge tones incl. info (ui/badge.jsx:20-56, forwardRef) and Tooltip/TooltipProvider (overlay.jsx:111, AppShell.jsx:121). Confirmed demo/e2e exposure: confidence-pips referenced only at ux_2026_09.spec.js:73-76; demo_video_final.mjs touches only verification-banner (:120); mock_backend.js defaultAnalysisResponse has no alignment field (membership-fallback path) while element_table_alignment.spec.js already carries an alignment fixture. Found one real defect: the statute-chip classifier would mislabel direct patent-number citations (oa_analyzer.py:414-416) as statutes. Visual: 3 workspace-result PNGs re-baseline (already dirty from the re-skin branch); workspace-setup unaffected (visual_regression.spec.js:62-72,100-111).


---

## 三、風險分級簽核

**設計標題**：風險分級簽核 — 引用句逐句確認、過渡句分組接受、accept-all 檢視防呆

### 目標

在不動匯出 409 閘門與簽核勾選流程的前提下，把簽核摩擦集中在高風險句：含引用標記的句子（引用句）與含法條主張的句子（法條句）保留逐句接受、證據緊鄰操作鈕；其餘過渡句提供一鍵分組接受。「接受剩餘 N 句」維持原語意（demo 腳本相容），但在尚有引用句未檢視時改以警示樣式呈現，並於接受後顯示補救橫幅引導逐句檢視。研究依據：認知強制功能能降低對錯誤 AI 的過度依賴、但代價是負擔與接受度（Bucinca et al. CHI 2021, arXiv 2102.09692），故摩擦必須按風險分級而非一律套用；高工作負載下使用者會漏看自動化錯誤（arXiv 2509.08010），一律逐句摩擦反而養成蓋章心態；HITL 實務要求證據必須緊鄰接受／拒絕控制（Vercel enterprise human review、Zartis HITL patterns）——本設計沿用既有引用藥丸 popover（來源段落就在句子裡），不新增任何後端呼叫。

### 使用者流程

- 1. 分析完成進入審查頁：草稿每句自動標示風險層級——含引用標記（[GROUNDED_REF_n] / [UNSUPPORTED_REF_n] / [CITATION_REMOVED]）的句子在句首顯示「引用」小籤，含法條主張（regex＋grounded_citations 中的法條字串比對）的句子顯示「法條」小籤，過渡句不加任何標記、維持視覺安靜（降低時間壓力下的雜訊，arXiv 2509.08010）。
- 2. 進度列新增風險摘要：「引用 3 · 法條 1 · 過渡 5」與「已檢視引用句 0/3」。未檢視的引用句句首有警示色小圓點。
- 3. 律師點「下一句未檢視引用」跳至該句，或自然捲動——句子在視窗內停留約 0.7 秒、展開引用藥丸 popover（來源段落緊鄰接受鈕，HITL 證據鄰近原則）、或對該句做任何操作（接受／改寫／排除／聚焦），都算「已檢視」。逐句用既有 A/E/X/U 鍵或按鈕決定。
- 4. 被驗證牆剝除（[CITATION_REMOVED]）或標記未支持（[UNSUPPORTED_REF_n]）的句子行為完全不變：不可原樣接受（line-accept-blocked），需改寫或排除；這些句子也計入「必須檢視」清單，確保律師親眼看到牆的產出。
- 5. 引用句處理告一段落後，點新的「接受 N 句過渡句」按鈕：hover／聚焦時所有受影響的過渡句先亮底色（行動範圍先可見再執行），點擊一次接受全部待決過渡句。逐句可編輯性不變——任何句子事後仍可改寫或撤銷（句級建議保留編輯權以維持控制感與作者感，arXiv 2504.12488；粗粒度整稿接受是最差選項，arXiv 2601.10236）。
- 6. 若律師改走「接受剩餘 N 句」（signoff-accept-all，語意不變）而尚有引用句未檢視：按鈕事先呈警示色含 tooltip「含 N 句未檢視引用句」；點擊後照舊全部接受，但其下出現警告橫幅——「已全部接受，但 N 句含引用、尚未檢視其來源段落」，附「逐句檢視」跳轉鈕與「我已確認」關閉鈕。
- 7. 全部句子決定後，照舊勾選「我已逐項確認」（signoff-checkbox）→「匯出答辯稿」（signoff-export）；未簽核匯出仍被伺服器 409 擋下，流程與 testid 完全不變。

### 線框圖

```text
主要狀態（中欄 RejectionReview 內的 DraftEditor，寬度同現行草稿卡）：
┌─ 答辯草稿（逐句簽核）──────────────────────────────────────────┐
│ 3/9 已決定   2 接受   1 排除              AI生成  律師改寫     │
│ ▓▓▓▓▓▓░░░░░░░░░░░░░░░░░░░░░░░░                                 │
│ 風險：引用 3 · 法條 1 · 過渡 5 │ 已檢視引用句 1/3 ↓下一句未檢視 │
│ [A]接受 [E]改寫 [X]排除 [U]撤銷                                │
│                     ［接受 4 句過渡句］ ［⚠ 接受剩餘 8 句］    │
├────────────────────────────────────────────────────────────────┤
│ 1 ‹引用›● 系爭請求項1與〔引用1〕所揭露之差異在於…   ✓ ✎ ✗     │
│           ┌─ 引用 1（popover，點藥丸展開）──────┐              │
│           │ 來源 TW209900000 · claim_1          │ ←證據緊鄰    │
│           │ 「一種影像處理裝置，包含…」          │   接受鈕     │
│           │ ［在參考文獻面板開啟］               │              │
│           └─────────────────────────────────────┘              │
│ 2 ‹法條›  依專利法第26條第2項，請求項應明確記載…    ✓ ✎ ✗     │
│ 3         承上所述，就該差異技術特徵而言。          ✓ ✎ ✗     │
│   （過渡句：無標籤、視覺安靜；hover 群組鈕時亮底色）           │
│ 4 ‹引用›● 〔已剝除〕原引用遭驗證牆剝除，本句待改寫。(✓停用)✎ ✗ │
│ 5 ‹引用›  如〔⚠未支持 2〕所示…（不可原樣接受，同現行）✎ ✗     │
└────────────────────────────────────────────────────────────────┘
  ‹引用›/‹法條› = line-risk-tag 小籤；● = 未檢視警示點（檢視後消失）

次要狀態 A — 尚有引用句未檢視時點了「接受剩餘 N 句」：
┌────────────────────────────────────────────────────────────────┐
│ ⚠ 已全部接受，但其中 2 句含引用、您尚未檢視其來源段落。        │
│   引用已通過落地檢查（來源存在），是否支持該句論點仍需         │
│   律師判斷。            ［逐句檢視］   ［我已確認］            │
└────────────────────────────────────────────────────────────────┘
  （role="status"，出現在進度列正下方；「逐句檢視」捲動至第一句
   未檢視引用句並聚焦；全部檢視完或按「我已確認」即收合）

次要狀態 B — hover／聚焦「接受 4 句過渡句」：
│ 3 ▒▒承上所述，就該差異技術特徵而言。▒▒（受影響句亮底色）      │
│ 7 ▒▒綜上，敬請　審查委員明察。▒▒                               │
  （先看見範圍、再執行；引用句與法條句永遠不被群組接受觸及）
```

### 狀態（載入／空／錯誤／深色）

- loading：無額外載入態——classifyRisk 為同步純函式，隨草稿渲染即完成；IntersectionObserver 掛載後才開始累計「已檢視」，初始一律 0/N。
- empty：草稿無引用句 → 風險摘要省略引用段、無警示點、signoff-accept-all 外觀與行為與今日完全相同；待決過渡句 <2 或全稿皆過渡句 → 不顯示 signoff-accept-group（避免與 accept-all 重複）。
- error：classifyRisk 不丟例外；grounded_citations 缺失（舊快取 payload）時僅用 STATUTE_RE 分類，漏網法條句退為過渡句（見 risks 的緩解）；無 IntersectionObserver 環境退化為「互動即計入檢視」。
- dark mode：全部使用語意色票——小籤用 brand-soft/text-brand-fg（引用）與 info-soft/text-info（法條）、警示點 bg-warning、橫幅 border-warning/40 bg-warning-soft，.dark 下由既有 @theme 變數自動換色，無硬編色。
- degraded / 注入隔離：佔位文字（_DEGRADED_NOTE / 隔離說明）無引用標記 → 歸過渡句；匯出照舊被 degraded 旗標與 409 擋住，分組接受不開任何後門。

### 程式變更

- **`frontend/src/lib/draftText.js`**
  新增純函式（不碰 React、可 vitest 直測）：RISK_CITATION/RISK_LEGAL/RISK_TRANSITIONAL 常數；STATUTE_RE（涵蓋 專利法第N條(之N)(第N項)、施行細則、審查基準、35 U.S.C. §N、37 C.F.R.、Art. N EPC、特許法第N条、专利法第N条）；classifyRisk(text, groundedCitations=[])——含任一引用標記（[GROUNDED_REF_n]|[UNSUPPORTED_REF_n]|[CITATION_REMOVED]）→ 'citation'；否則 STATUTE_RE 命中或 grounded_citations 中任一不以 '[' 開頭的法條字串逐字出現在句中 → 'legal'；其餘 → 'transitional'。splitIntoLines 不改（segment_id 穩定性維持）。
- **`frontend/src/lib/draftText.test.js`**
  新增 classifyRisk 單元測試：各法域法條、引用標記優先於法條、grounded_citations 動態比對、空輸入、[CITATION_REMOVED] 歸 citation。
- **`frontend/src/lib/useLineViewed.js`**
  新檔（hook）：以 IntersectionObserver（threshold 0.6、停留 ≥700ms 計時器）追蹤指定 segment_id 的 <li>；回傳 { register(el,id), viewed:Set, markViewed(id) }。markViewed 供 popover 開啟、聚焦、任何決定動作呼叫。無 IntersectionObserver（舊環境/jsdom）時 degrade 為「僅互動計入」。
- **`frontend/src/components/DraftEditor.jsx`**
  核心改動：(1) useMemo 依 lines＋groundedCitations 算每句 risk；<li data-testid="draft-line"> 加 data-risk / data-viewed 屬性（不改既有 testid）；句首號碼後渲染 ‹引用›/‹法條› 小籤（testid line-risk-tag）與未檢視警示點。(2) 進度列加風險摘要行（testid signoff-risk-summary）＋「下一句未檢視引用」連結鈕（testid signoff-next-unviewed，scrollIntoView＋focus，prefers-reduced-motion 時改 behavior:'auto'）。(3) 新按鈕「接受 {{count}} 句過渡句」（testid signoff-accept-group）：acceptTransitionalPending() 只接受 pending 且 risk==='transitional' 且非 blocked 的句子；顯示條件 pendingTransitional>=2 且存在非過渡待決句（否則與 accept-all 重複，只留 accept-all）；onMouseEnter/onFocus 時對受影響句加 bg-warning-soft/40 預覽底色。(4) signoff-accept-all：testid、顯示條件（acceptablePending>1）、handler acceptAllPending() 完全不變；僅當 unviewedCitationCount>0 時外觀加 warning 邊框＋AlertTriangle＋title/aria；點擊後若仍有未檢視引用句，設 showUnviewedWarning=true 渲染警告橫幅（testid signoff-unviewed-warning，role=status，含「逐句檢視」跳轉鈕 testid signoff-unviewed-review 與「我已確認」關閉鈕 testid signoff-unviewed-dismiss）。(5) viewed 集合併入既有 onSave/saved 形狀（saved.viewed，與 draft 同鍵還原）——沿用 workspace 記憶體保存，遵守不落 localStorage 的既有政策。(6) CitationPill popover onOpen 與行內 accept/edit/exclude/focus 呼叫 markViewed。匯出 doExport、signoff-checkbox、409 處理一行不動。
- **`frontend/src/components/analyze/RejectionReview.jsx`**
  一行：<DraftEditor … groundedCitations={draft.grounded_citations ?? []} /> 傳入法條字串供 classifyRisk 動態比對。
- **`frontend/src/lib/i18n.js`**
  signoff.* 區塊新增下列鍵，zh-TW 與 en 兩個語言區塊都加（見 i18n_keys）。

### 使用的既有資料欄位（已核對存在）

- draft.draft_text — 既有；仍由 splitIntoLines 前端切句（models.py:222）。
- 行內標記 [GROUNDED_REF_n] / [UNSUPPORTED_REF_n] / [CITATION_REMOVED] — 既有；引用句分類的權威訊號（伺服器產生，無誤判）。
- draft.grounded_citations — 既有（models.py:223，混含 [GROUNDED_REF_n]、法條字串如「專利法第26條第2項」、專利號）；取其中非 '[' 開頭字串做法條句動態比對，補 regex 漏網。
- result.related_prior_art[].{text, patent_no, section, metadata.rejection_id, metadata.ref_index} — 既有；引用藥丸 popover 的來源段落（證據鄰近），經 buildCitationLookup 已在用。
- draft.invalid_citations / unsupported_citations — 既有；VerificationBanner 照用，不改。
- 明確不用：alignment[].sentence_index — 後端切句器與 splitIntoLines 索引不保證對齊（資料稽核警告），本設計完全不依賴它。

### 後端變更需求

- （必要）無——全部用既有回應欄位，純前端實作。
- （選配，非本設計必需）orchestrator.py:594-602 把已計算的 cross_jurisdiction_citations 複製到 DraftResponse（一行後端＋models.py 一欄），可讓 RemovedPill popover 區分「跨法域法條被剝除」與一般幻覺；缺此欄位時 UI 照現行文案顯示，不影響本功能。

### 新增 i18n keys

- signoff.risk_citation: '引用'（en: 'Citation'）
- signoff.risk_legal: '法條'（en: 'Statute'）
- signoff.risk_summary: '風險：引用 {{citation}} · 法條 {{legal}} · 過渡 {{transitional}}'（en: 'Risk: {{citation}} citation · {{legal}} statute · {{transitional}} transitional'）
- signoff.citation_viewed: '已檢視引用句 {{viewed}}/{{total}}'（en: 'Citation sentences viewed {{viewed}}/{{total}}'）
- signoff.next_unviewed: '下一句未檢視引用'（en: 'Next unviewed citation'）
- signoff.unviewed_dot: '此引用句尚未檢視'（en: 'Citation sentence not yet viewed'，aria-label）
- signoff.accept_group: '接受 {{count}} 句過渡句'（en: 'Accept {{count}} transitional sentences'）
- signoff.accept_group_hint: '僅接受不含引用與法條主張的過渡句；引用句需逐句確認。'（en: 'Accepts only transitional sentences without citations or statutory assertions; citation sentences need individual review.'）
- signoff.accept_all_unviewed: '含 {{count}} 句尚未檢視的引用句'（en: 'Includes {{count}} citation sentences you have not viewed'，title/aria）
- signoff.unviewed_warning: '已全部接受，但其中 {{count}} 句含引用、您尚未檢視其來源段落。引用已通過落地檢查（來源存在），是否支持該句論點仍需律師判斷。'（en: 'All accepted — but {{count}} sentences carry citations whose source passages you have not viewed. Grounding was machine-checked (the source exists); whether it supports the sentence is still your call.'）
- signoff.unviewed_review: '逐句檢視'（en: 'Review one by one'）
- signoff.unviewed_dismiss: '我已確認'（en: 'I have confirmed'）

### 新增 data-testid

- signoff-accept-group（過渡句分組接受鈕）
- signoff-risk-summary（風險摘要列）
- signoff-next-unviewed（跳至下一句未檢視引用）
- signoff-unviewed-warning（accept-all 後的警告橫幅容器）
- signoff-unviewed-review（橫幅內「逐句檢視」鈕）
- signoff-unviewed-dismiss（橫幅內「我已確認」鈕）
- line-risk-tag（句首風險小籤；另在既有 draft-line 上加 data-risk / data-viewed 屬性，屬性非 testid、不違反凍結清單）

### 邊界情況

- 紅隊幽靈引用（demo_ghost_citation）：幽靈句經 Q14 牆後帶 [CITATION_REMOVED] → 分類為引用句、照舊 line-accept-blocked 不可接受，且計入「必須檢視」——律師被引導親眼看到牆剝除了什麼；signoff-accept-group 永不觸及它。redteam-ghost-banner 照常顯示。
- 注入隔離（blocked_reason='prompt_injection'）：草稿是隔離佔位文，全句過渡分類；redteam-quarantine-banner 照常，匯出照舊被擋。
- [UNSUPPORTED_REF_n] 句：引用句分類＋不可原樣接受（現行 isAcceptBlocked 不動）；accept-all 與 group-accept 都跳過它（現行行為）。
- 整句即法條但 regex 未涵蓋的法域（如 KR 특허법）：退為過渡句——緩解：grounded_citations 動態比對可接住驗證器認得的法條字串；且 group-accept hover 預覽先亮出範圍，律師點擊前看得到哪些句子會被接受。
- 律師先逐句處理完所有引用句再按 accept-all：unviewedCitationCount=0（決定即計入檢視）→ 按鈕無警示、無橫幅，與今日體驗零差異。
- 編輯後文字變動：applyEdit 語意不動（仍帶 blocking 標記者維持 pending）；風險分類隨新文字重算（useMemo 依 lines），viewed 集合以 segment_id 為鍵、不受編輯影響。
- 重新分析 / 換案：initialDraft 變更時既有 reset effect 已清空狀態；viewed 集合存於 saved（以 draft 全文為鍵），舊草稿的 viewed 不會誤套到新草稿。
- 一個 OA 多個 rejection：每個 DraftEditor 各自獨立計算與追蹤；非作用中的 RejectionReview 被 hidden，IntersectionObserver 回報不相交，不會誤計已檢視。

### 對 demo 腳本／E2E 的影響

功能面 e2e 與 demo 腳本「零修改」可過：signoff-accept-all 的 testid、顯示條件（acceptablePending>1）與 handler（一鍵接受所有可接受待決句）完全不變，signoff_export.spec.js:75/111/139、trust_gates.spec.js:44、demo_video_final.mjs:129（以及 30s/interview/screenshots 各 mjs）點一下即全接受 → 勾選 → 匯出的流程照常；line-accept/line-undo/line-exclude 的 .first() 目標句序不變（不摺疊、不重排句子）。唯一必要調整：視覺回歸快照 workspace-result-*（6 張）會因新增風險摘要列、小籤與群組鈕而 diff → 跑一次 `npx playwright test visual_regression --update-snapshots` 更新基準（workspace-setup-* 不受影響）。次要可能性：demo 影片若 mock 草稿引用句未全數進過視窗，按 accept-all 後畫面會多出一條警告橫幅——role=status、位於進度列下方、不攔截任何點擊，腳本不需改；若要影片畫面乾淨，可在腳本接受前先 hover 各引用藥丸（非必要）。

### 工作量估計

M — 純前端、單人約 0.5–1 個工作天：classifyRisk＋單元測試 2–3 小時、DraftEditor 小籤／群組鈕／viewed 追蹤 3–4 小時、i18n 與快照更新 1–2 小時；可切兩階段——Phase 1（數小時）：分類小籤＋signoff-accept-group＋風險摘要；Phase 2：IntersectionObserver 檢視追蹤＋accept-all 警示與橫幅。Phase 1 單獨上線已有價值。

### 研究指出的風險與對策

- 過度摩擦反噬（Bucinca CHI 2021）：強制檢視會降低對「正確建議」的接受意願——故本設計只對引用句施加檢視期望、對過渡句反而把摩擦降到一鍵，且 accept-all 採「警示不封鎖」：硬封鎖會被繞過或棄用，警示保留律師的專業裁量。
- 時間壓力下的視覺雜訊（arXiv 2509.08010）：高負載時注意力外移、晚發現錯誤——緩解：小籤只出現在高風險句（過渡句零裝飾）、警示點在檢視後即消失、橫幅只在「跳過檢視」這一條路徑出現一次，可關閉。
- 「已檢視」是代理指標而非理解指標：視窗停留 0.7 秒不等於讀懂——誠實面對：UI 文案不宣稱品質保證（「是否支持該句論點仍需律師判斷」），popover 展開與逐句決定是更強的計入訊號；本功能不寫入稽核、不改變法律責任結構（簽核勾選與 409 仍是唯一閘門）。
- 分類誤判：regex 法條漏網會讓法條句落入分組接受——緩解三層：(1) 引用句分類以伺服器標記為權威、零誤判，檢視防呆只繫於引用句；(2) grounded_citations 動態比對接住驗證器認得的法條；(3) group-accept hover/focus 先亮出受影響句（範圍先可見再執行，Vercel/Zartis 證據鄰近原則的延伸），點擊後任何句子仍可 U 撤銷。
- 控制感與作者感（arXiv 2504.12488、2601.10236 N=176）：分組接受不可滑向整稿一鍵——本設計不摺疊句子、不移除任何句級編輯／排除／撤銷，分組僅是「多選後一次確認」，句子仍逐句呈現並可個別反悔。
- 誠實性：風險摘要與檢視計數皆為可驗證的客觀計數（句數、標記數），不出現未量測的品質或省時宣稱；verifier 信心維持 ConfidencePips 樣式不新增裸數字。

### 可行性審查結果

**可行**：是

**審查修正（實作時必須採納）**：
- Statute matching via grounded_citations will mislabel bare patent numbers: verify keeps patent-number citations (oa_analyzer.py:415-417 _matches_grounded_patent) and statute strings (oa_analyzer.py:410-414) together in valid_citations -> draft.grounded_citations (orchestrator.py:595). Filtering only 'strings not starting with [' therefore treats 'US7654321' / 'TW209900000' as 法條 text. Fix classifyRisk: strings matching a patent-number pattern (e.g. /^[A-Z]{2}\d/ or the existing patent regexes) should classify the sentence as 'citation' (it cites prior art), not 'legal'.
- Snapshot count is wrong: only 3 workspace-result baselines exist (workspace-result-chromium-desktop.png, workspace-result-chromium-mobile.png, workspace-result-dark-chromium-desktop.png in frontend/tests/e2e/__screenshots__/visual_regression.spec.js/); the other 3 files in git status are workspace-setup-*, which this change does not touch. Re-baseline 3, not 6.
- Visual-regression determinism: the 700ms-dwell viewed state mutates the UI shortly after render (warning dot disappears, counter flips 0/1 -> 1/1). freezeClock uses page.clock.setFixedTime (visual_regression.spec.js:20-22), which keeps timers running, so toHaveScreenshot's stabilization loop will usually settle on the post-dwell state — but capture the new baseline explicitly after the dwell settles (e.g. waitForTimeout(>700ms) before the shot, or mark all viewed in the test) or the baseline becomes timing-dependent.
- The initialDraft-change reset effect (DraftEditor.jsx:91-101) resets only the states it names — it will NOT clear the new viewed set automatically. The spec's claim '既有 reset effect 已清空狀態' is inaccurate for in-place re-analysis; explicitly setViewed(new Set()) in that effect, and add viewed to the restore path (DraftEditor.jsx:59-60) and the onSave effect deps (DraftEditor.jsx:110-112).
- Render the signoff-unviewed-warning banner by conditional JSX ({show && ...}), never via the hidden attribute: DraftEditor's root is space-y-3 (DraftEditor.jsx:251) and the progress card is space-y-2 (:253) — Tailwind v4 spaces a trailing hidden child (CLAUDE.md §7.3).
- i18n keys must be added to BOTH language blocks of the single resource file: zh-TW signoff starts at i18n.js:192, en at i18n.js:672; no key collisions with the existing signoff.* set (verified against the full block). Note i18next treats a passed `count` option as a plural trigger; the existing accept_all_rest key already uses this pattern safely, but add _one/_other variants for the en accept_group string if '1 transitional sentences' matters.
- qa_redteam_shots.mjs never touches sign-off testids (only nav-analyze/analyze-submit/coverage-banner, lines 15-33) — the spec's demo-impact analysis of it is moot; the scripts actually affected by the post-accept-all banner are demo_video_final.mjs (signoff-accept-all at :129), demo_video_30s.mjs, demo_video_interview.mjs, demo_screenshots_en.mjs and qa_theme_shots.mjs; banner is role=status below the progress card and intercepts nothing, so no script edits required (verified against demo_video_final.mjs:129-167).
- The optional backend change is accurately scoped and verified: cross_jurisdiction_citations is already computed (oa_analyzer.py:397-409, returned at :472) and already flows through POST /v1/verify_citations ({**result, **meta}, ai_engine/main.py:500); the orchestrator copy block is exactly lines 594-602; DraftResponse has model_config extra=forbid, so the models.py field is required, as the spec says.

**建議分期**：Scope is realistic at the top of the stated range (a full day rather than half): classifyRisk + vitest (2-3h) is accurate, but DraftEditor wiring (risk memo, tags, group button with hover preview, viewed-set save/restore/reset, warning banner) plus the IntersectionObserver hook with jsdom degradation plus re-baselining 3 snapshots is closer to 5-6h. The proposed Phase 1 cut (classifyRisk + line-risk-tag + signoff-risk-summary + signoff-accept-group, no IO tracking, no accept-all warning) is the right first slice: it needs no viewed state at all, so the reset/restore and snapshot-timing corrections above only land in Phase 2.

**審查員核對紀錄**：
Data: all claimed fields exist and reach the component — draft_text (models.py:222), grounded_citations (models.py:223, populated from v["valid_citations"] at orchestrator.py:595), invalid/unsupported_citations (models.py:234/244), demo_injected_citations (models.py:250), related_prior_art with metadata.rejection_id/ref_index (models.py:522, consumed by buildCitationLookup in frontend/src/lib/citations.js:13-28); the draft object reaches RejectionReview via Analyze.jsx:381 and the spec's one-line groundedCitations prop is genuinely missing today (RejectionReview.jsx:112-128). Testids: signoff-accept-all keeps testid, display condition (acceptablePending>1, DraftEditor.jsx:280) and handler (acceptAllPending, :136); all new testids (signoff-accept-group, line-risk-tag, signoff-unviewed-*, etc.) are unused anywhere in frontend/; e2e references verified at signoff_export.spec.js:75/111/139, trust_gates.spec.js:44, demo_video_final.mjs:129, element_table_alignment.spec.js:134-137 (asserts draft-line count 2 — unchanged, no folding), workspace_state.spec.js:23 (data-status attr — data-risk/data-viewed are additive). Invariants: pure frontend; doExport/409 handling (DraftEditor.jsx:187-233), signoff-checkbox, isAcceptBlocked (draftText.js:62) and group-accept's blocked-line exclusion leave CiteWall and the export gate intact; saved state stays in workspace memory (no localStorage), matching DraftEditor.jsx:32-36. Conventions: semantic tokens warning/warning-soft/info/info-soft/brand-soft exist (index.css:90-121); inactive rejections are mounted with hidden (Analyze.jsx:375-391), so IO correctly reports non-intersecting. Demo/e2e: 3 workspace-result snapshots need re-baselining (not 6); mock draft has 1 citation + 1 transitional sentence so the group button (needs >=2 transitional pending) never appears in existing e2e, leaving those flows untouched.


---

## 四、核駁 ↔ 答辯雙向導航

**設計標題**：核駁 ↔ 答辯雙向導航（rejection_coverage 從提醒升級為導航面板）

### 目標

把現有只會「警告」的 coverage 橫幅（Analyze.jsx:319-340）升級為互動式對應導航：每條核駁一列，顯示已答／漏答狀態；點擊即切換至該核駁並捲動、高亮對應答辯草稿區；草稿區掛「回應第 N 條核駁」晶片可反向跳回審查意見。漏答列提供「前往補寫」與 UI-only 的「標記為刻意不回應」。依據 HITL 原則（證據要放在決策點旁——只警告的橫幅迫使律師手動交叉比對，導航關閉這個缺口）、LE-PARIS（arXiv 2402.00421）按核駁結構化答辯並獲正向使用者研究、以及 PatentReplyAI／PatentSolve 的 per-rejection mapping 方向（廠商宣稱，僅作靈感）。後端 rejection_coverage 已算好 answered/unanswered——本設計是純呈現升級，不新增分析。

### 使用者流程

- 1. 分析完成進入 review 模式，結果頂部出現「核駁對應導航」面板：全數已答時收合為一行綠色摘要（可展開）；有漏答時自動展開、紅色 role="alert" 警示——延續現有橫幅位置與 testid，律師不需學新位置。
- 2. 我掃一眼清單：每條核駁一列——「第 N 條 · 核駁類型 · 請求項」加「已答／漏答」狀態徽章，漏答列再標原因（注入隔離／無可用草稿）。這把 LE-PARIS 式「按核駁結構化」帶進總覽層。
- 3. 點第 2 條的「檢視草稿」：中欄自動切到該核駁（同左側 Rail 的切換行為），畫面捲至其草稿區並以高亮環閃 2.2 秒（沿用引用卡片的既有高亮樣式），我直接開始逐句審閱——不必再對照橫幅文字自己找。
- 4. 審到長草稿深處想回頭核對審查意見原文：點草稿標題旁的「↰ 回應第 2 條核駁 · 請求項 4-5」晶片，畫面捲回同卡片頂部的審查意見引文並短暫高亮——證據回到決策點旁。
- 5. 清單第 3 條顯示「漏答 · 注入隔離」：點「前往補寫」，畫面跳到該核駁的補寫輸入框（既有 add-line-REJ-3）並聚焦，我手動撰寫答辯句——這才是真正的漏答補救動線。
- 6. 若該條是刻意不答辯（例如已另案請求刪除該請求項），點「標記為刻意不回應」：該列轉為琥珀色「已標記」，橫幅由紅轉琥珀但永不轉綠；文案明示此標記僅為工作區備註、不寫入匯出文件與稽核、該核駁法律上仍未答辯。
- 7. 重新分析（UX-5 既有確認流程）會連同標記與高亮一併清除，面板依新 coverage 重算——標記是 result-bound 工作區狀態，不落 localStorage（共用工作站政策）。

### 線框圖

```text
▼ 主狀態 — review 模式頂部（取代現有 coverage 橫幅；全寬、位於 ResultHeader 之上）
┌────────────────────────────────────────────────────────────────────────┐
│ ⚠ 漏答提醒：OA 共 3 條核駁，1 條尚無可用草稿。           〔收合清單 ▲〕│ ←容器沿用 coverage-banner
│ ──────────────────────────────────────────────────────────────────────│   role="alert"·danger-soft
│ ✓ 第 1 條 103 顯而易見性 · 請求項 1-3    [已答]        〔檢視草稿 →〕 │ ←coverage-row＋coverage-jump
│ ✓ 第 2 條 102 新穎性     · 請求項 4-5    [已答]        〔檢視草稿 →〕 │
│ ⚠ 第 3 條 112 明確性     · 請求項 6      [漏答 · 注入隔離]            │
│    〔前往補寫 →〕 〔標記為刻意不回應〕                                │ ←coverage-jump(write)/coverage-ack
│    標記僅為工作區備註，不寫入匯出與稽核；該核駁仍視為漏答。           │
└────────────────────────────────────────────────────────────────────────┘

▼ 次狀態 A — 第 3 條已標記（橫幅紅→琥珀 warning-soft，永不轉綠）
│ ⚠ OA 共 3 條核駁，1 條已標記為刻意不回應——法律上仍未答辯。〔收合 ▲〕 │
│ ⚠ 第 3 條 112 明確性 · 請求項 6  [漏答 · 已標記刻意不回應]〔取消標記〕│

▼ 次狀態 B — 全數已答（預設收合成一行，與現行成功文案相同）
│ ✓ 漏答檢查：OA 共 3 條核駁，全數已有對應草稿。    〔顯示對應清單 ▼〕 │ ←coverage-toggle

▼ 中欄 RejectionReview 卡片（點「檢視草稿」後；xl 3-pane 幾何不變）
┌─ 103 顯而易見性  請求項 1-3                        ◉◉○ 解析信心 ──────┐
│ 審查意見                                                              │
│ ▌Claims 1-3 are rejected under 35 U.S.C. §103 …  ◀── 反向跳回落點    │
│    （閃 2.2s：ring-2 ring-brand-fg/30，同 reference-card 高亮）       │
│ …引用驗證橫幅 ／ 元件對照表 ／ 答辯策略…                              │
│ 草稿  〔↰ 回應第 1 條核駁 · 請求項 1-3〕                              │ ←rejection-backlink 晶片
│ ╔════════════════════════════════════════════════╗                    │
│ ║ ▎本案請求項 1 具非均勻截面之微流道…[REF_1]      ║ ←「檢視草稿」落點 │
│ ║ ▎次按引證一未揭露銅材質之蝕刻參數…             ║   （閃環 2.2s）    │
│ ╚════════════════════════════════════════════════╝                    │
└───────────────────────────────────────────────────────────────────────┘
```

### 狀態（載入／空／錯誤／深色）

- loading：無獨立載入態——面板只在 result 存在的 review 模式渲染（分析中為 RunningPanel，維持現行為）。
- empty：result.rejection_coverage 為 null（舊快取 payload）或 total=0 → 整個面板不渲染，與現行 Analyze.jsx:320 的 gating 完全相同——這也是 e2e mock 下截圖不變的關鍵。
- error／資料不一致：unanswered_ids 含未知 rejection_id → 該列顯示原始 id、無跳轉按鈕；drafts 找不到對應項 → 狀態照常顯示、僅略去原因子標籤；headline 數字一律以後端 coverage 為準，列以 oa.rejections 為準。
- dark mode：全部使用語意色票（bg-danger-soft/bg-warning-soft/bg-success-soft/bg-surface-raised/border-line/text-brand-fg），高亮環 border-brand-fg ring-2 ring-brand-fg/30 與 ReferencesPanel 既有高亮同款，.dark 經 --cw-* 變數自動換色，無硬編 hex。
- 動效：scrollIntoView({behavior:'smooth', block:'center'})，prefers-reduced-motion 時降為 'auto'；高亮 2.2 秒後自動消失，重複點擊以 nonce 重新觸發（沿用 selectedCitation 模式）。
- 版面：面板用 flex flex-col gap-*（Tailwind v4 慣例，不用 space-y-*）；<xl 時左 Rail 只剩水平 strip，本面板成為主要狀態總覽，跳轉照常有效（卡片以 hidden 切換、不依賴斷點）。

### 程式變更

- **`frontend/src/components/analyze/CoverageNav.jsx`**
  新元件。Props: {coverage, rejections, drafts, acks, onAck(rejectionId), onJump(rejectionId, target:'draft'|'write'), activeRejectionId}。容器沿用 data-testid="coverage-banner"（兩種色調同一 testid，不改名）；headline 沿用既有 t('analyze.coverage.missing'/'ok') 文案；展開/收合按鈕（coverage-toggle，漏答>0 預設展開、全答預設收合）；每列 coverage-row（data-rejection-id、data-coverage-state=answered|unanswered|acknowledged）含狀態徽章（Badge 元件）、檢視草稿/前往補寫（coverage-jump）、標記/取消標記（coverage-ack）。色調邏輯：有未標記漏答=danger+role=alert；漏答全數已標記=warning+role=alert；全答=安靜 success 一行。
- **`frontend/src/lib/coverage.js`**
  新純邏輯模組（照 repo 的 lib+vitest 慣例）。buildCoverageRows(coverage, rejections, drafts, acks) → [{rejectionId, ordinal, rejectionType, claims, state, reason:'quarantine'|'no_draft'|null, canJump}]；reason 由 drafts[].blocked_reason==='prompt_injection' 推斷注入隔離，其餘漏答一律「無可用草稿」（前端不複製後端 placeholder 字串）。附 frontend/src/lib/coverage.test.js（vitest）。
- **`frontend/src/components/Analyze.jsx`**
  移除 319-340 行的內嵌橫幅 JSX，改渲染 <CoverageNav/>；新增 useState focusSignal（{rejectionId, target, nonce}）與 useWorkspaceField('coverageAcks', {})（經 setResultBound(result,'coverageAcks',…) 寫入，result-bound、重析自動清除）；onJump=(rid,target)=>{setActiveRejectionId(rid); setFocusSignal({rejectionId:rid, target, nonce:Date.now()});}；rejections.map 時傳 ordinal={i+1} 與 focusSignal 給 RejectionReview。
- **`frontend/src/components/analyze/RejectionReview.jsx`**
  新 props ordinal、focusSignal。加 argumentRef（審查意見 section）與 draftRef（草稿 section）；useEffect 以 focusSignal?.nonce 為 key：rejectionId 相符時，target='draft' → draftRef scrollIntoView+2.2s 高亮環；target='write' → document.getElementById(`add-line-${rejection.rejection_id}`) 捲動＋focus()（DraftEditor.jsx:416 既有 id，DraftEditor 本身不改）。草稿標題列加反向晶片（testid rejection-backlink，CornerUpLeft icon＋t('analyze.backlink.label',{n:ordinal})），點擊捲回 argumentRef＋高亮。卡片全程 mounted（Analyze.jsx:377 hidden 切換），effect 在 re-render 後執行即可命中可見元素。
- **`frontend/src/lib/i18n.js`**
  在 zh-TW（analyze.coverage 區塊 ~421 行）與 en（~900 行）兩邊同步新增 i18n_keys 列出的鍵；既有 analyze.coverage.missing 的 zh/en 值可選擇性刪去「（{{ids}}）」原始 id 清單（列已逐條呈現，headline 不再需要；已驗證無任何測試斷言該文字）。

### 使用的既有資料欄位（已核對存在）

- result.rejection_coverage.{total, answered, unanswered_ids[]} — models.py:498-512，orchestrator.py:807-824 計算；null 時整個面板不渲染（舊快取相容）。
- result.oa.rejections[].{rejection_id, rejection_type, affected_claims} — models.py:79；列的序號 N＝rejections 陣列索引+1（drafts 同序，data map 已確認）。
- result.drafts[].{rejection_id, blocked_reason} — models.py:215-255；blocked_reason==='prompt_injection' 推斷「注入隔離」子標籤，其餘漏答顯示「無可用草稿」。
- 既有 workspace result-bound 機制（lib/workspace.jsx setResultBound）承載 coverageAcks——純前端狀態，非 API 欄位。
- 刻意不用 alignment[]/sentence 對應：coverage 是 rejection 粒度，而答辯本來就是每核駁 1:1 一張 RejectionReview 卡，草稿 section 就是正確落點（data map 註明「Coverage → specific draft paragraph MISSING」——本設計繞開而非偽造段落級對應）。

### 後端變更需求

- （無必要變更——全部以既有欄位實作。以下兩項為選配、延後亦可：）
- 選配 1：若要讓「刻意不回應」跨 session／跨裝置保留並留稽核軌跡，需後端新欄位（如 AnalysisRequest/工作區 API 的 intentional_no_response: [rejection_id]）＋一列 audit；目前 UI-only 備註、重析即清除，文案已如實揭露。
- 選配 2：RejectionCoverage 增 per-id reason enum（degraded|quarantined|blank）——目前前端僅能從 drafts[].blocked_reason 辨識注入隔離，degraded 與空白草稿都歸「無可用草稿」；一行 orchestrator＋model 變更即可補足。

### 新增 i18n keys

- analyze.coverage.show_list = 顯示對應清單
- analyze.coverage.hide_list = 收合清單
- analyze.coverage.ordinal = 第 {{n}} 條
- analyze.coverage.state_answered = 已答
- analyze.coverage.state_unanswered = 漏答
- analyze.coverage.state_acked = 已標記刻意不回應
- analyze.coverage.reason_quarantine = 注入隔離
- analyze.coverage.reason_no_draft = 無可用草稿
- analyze.coverage.jump = 檢視草稿
- analyze.coverage.jump_aria = 跳至第 {{n}} 條核駁的答辯草稿
- analyze.coverage.write = 前往補寫
- analyze.coverage.write_aria = 跳至第 {{n}} 條核駁的補寫輸入框
- analyze.coverage.ack = 標記為刻意不回應
- analyze.coverage.unack = 取消標記
- analyze.coverage.ack_note = 標記僅為工作區備註，不會寫入匯出文件或稽核紀錄；該核駁在法律上仍視為漏答。
- analyze.coverage.acked_summary = OA 共 {{total}} 條核駁，{{acked}} 條已標記為刻意不回應——法律上該核駁仍未答辯，匯出前請再次確認。
- analyze.backlink.label = 回應第 {{n}} 條核駁
- analyze.backlink.aria = 跳回第 {{n}} 條核駁的審查意見原文
- （以上各鍵同步補 en 版；既有 analyze.coverage.missing / .ok 鍵名與用途不變）

### 新增 data-testid

- coverage-toggle（展開/收合清單按鈕）
- coverage-row（每條核駁列，附 data-rejection-id 與 data-coverage-state）
- coverage-jump（檢視草稿／前往補寫按鈕，附 data-target=draft|write）
- coverage-ack（標記/取消標記刻意不回應）
- rejection-backlink（草稿區反向跳回晶片）
- （coverage-banner 沿用於面板容器、兩種狀態同一 testid——不改名不移除；verification-banner、draft-line 等全部既有 testid 不動）

### 邊界情況

- 幽靈引用 demo（demo_ghost_citation → [CITATION_REMOVED]）：後端定義下該草稿仍計「已答」——正確，Q14 硬牆已剝除、verification-banner（error 色調）負責呈現；導航列不重複警示，避免同畫面雙重紅色互搶注意力。
- 注入隔離（blocked_reason='prompt_injection'）：列顯示「漏答 · 注入隔離」；「檢視草稿」落在卡片頂（隔離橫幅 redteam-quarantine-banner 可見），「前往補寫」聚焦 add-line 輸入框——律師看得到被封鎖的原因再動手補寫。
- 全部漏答（極端降級）：橫幅維持紅色 role="alert"；刻意不提供「全部標記」批次鈕——逐條確認是 HITL 要求。
- unanswered_ids 含未知 id／drafts 缺項：列降級顯示原始 id、無跳轉；不 crash、不隱藏。
- 重複點擊同一列：nonce 重發捲動與高亮（既有 selectedCitation 模式，ReferencesPanel.jsx:38 同註解）。
- <xl 行動版：卡片切換靠 hidden 屬性、與斷點無關，跳轉照常；補寫輸入框在長卡片底部，focus() 兼捲動。
- 匯出閘門不變：標記不影響 signoff-export 的 disabled 條件與後端 409——「刻意不回應」絕不弱化簽核不變量；ResponseExportCard 亦不讀 acks。
- IME／鍵盤：面板按鈕為原生 button（Enter/Space 原生支援）；不新增全域快捷鍵，避免與 DraftEditor 的 A/E/X/U 衝突。

### 對 demo 腳本／E2E 的影響

可以不改而通過。demo_video_final.mjs:105-106 只對 coverage-banner 做 isVisible＋glide——容器 testid 沿用即通過（真 demo 畫面上橫幅變成可展開面板，錄影視覺不同但腳本零修改）；qa_redteam_shots.mjs 僅 waitForSelector('[data-testid=coverage-banner]')，同樣通過。Playwright 視覺回歸：tests/e2e/helpers/mock_backend.js 的 defaultAnalysisResponse 沒有 rejection_coverage 欄位 → 六張 workspace 截圖從未包含此面板，新元件在該 gating 下完全不渲染，baseline 不需更新；analyze_flow.spec.js 無任何 coverage 斷言。唯一注意事項：若日後想把面板納入視覺基準，需在 fixture 加 rejection_coverage 並跑 --update-snapshots（列為後續選項，不在本次範圍）。

### 工作量估計

M — 資料欄位全數既有（純呈現升級），可分段：P1 清單＋跳轉＋高亮約 3-4 小時（CoverageNav＋focusSignal＋i18n），P2 反向晶片＋刻意不回應標記約 2-3 小時；合計半天至一天，符合 solo dev 決賽前時程，P1 單獨交付已有完整演示價值。

### 研究指出的風險與對策

- 時間壓力下的視覺雜訊：LE-PARIS（arXiv 2402.00421）支持按核駁結構化，但過多導航 chrome 會分散草稿審閱。緩解：全數已答時預設收合為一行（與現行成功態視覺等量）；列內容極簡（狀態＋一個主要動作）；不新增常駐側欄、不佔 3-pane 版面。
- 與左側 RejectionRail 職責重疊造成混淆：Rail 管「簽核進度」（decided/total＋進度條），本面板管「對應／漏答狀態」；列文案不重複進度資訊，點擊行為與 Rail 一致（同樣 setActiveRejectionId），學習成本趨近零。
- 「標記為刻意不回應」被誤讀為法律上已處理：文案明示僅工作區備註、不入匯出與稽核、法律上仍未答辯；橫幅因標記最多降為琥珀、永不轉綠；標記隨重析清除且不落 localStorage——符合誠實規範與共用工作站政策。
- scrollIntoView 目標在 hidden 卡片內失效：先 setActiveRejectionId 再於 effect（re-render 後）捲動，卡片全程 mounted 已逐行驗證（Analyze.jsx:375-397）；落點高亮沿用已驗證的 nonce 模式。
- 競品引用僅為方向性（vendor-claimed）：spec 不在 UI 文案宣稱任何未量測的效率提升；demo 講稿若提競品僅說「同方向」，不引數據。

### 可行性審查結果

**可行**：是

**審查修正（實作時必須採納）**：
- CRITICAL (one-line fix): the spec's claim that coverageAcks is '重析自動清除' is wrong as designed. setResultBound (frontend/src/lib/workspace.jsx:125-133) only refuses WRITES after the result changes; it never clears the stored field. On re-analysis, startAnalysis drops only CASE_BOUND_FIELDS (frontend/src/lib/workspaceState.js:12-29), which does not include 'coverageAcks', and mock rejection ids are deterministic ('rej-1','rej-2' — backend/ai_engine/llm_client.py:240-241), so stale acks would silently re-apply to the new result's rejections. Fix: add 'coverageAcks' to CASE_BOUND_FIELDS and extend workspaceState.test.js — add frontend/src/lib/workspaceState.js to component_changes.
- buildCoverageRows should defensively treat 'rejection has no matching draft AND id not in unanswered_ids' as unanswered: orchestrator computes unanswered_ids over drafts, not rejections (backend/gateway/orchestrator.py:815-819). In practice the saga guarantees a placeholder draft per rejection (orchestrator.py:621-624, 656), but if a draft were ever missing the row would show 已答 while the headline counts it missing — one extra condition in the pure module closes this.
- The review task's premise that the result reaches the component via frontend/src/api/queries.js is wrong (queries.js only has quota/cases/audit hooks). The analyze result flows workspace.jsx startAnalysis → api.analyze (frontend/src/api/client.js:178) → stored as the 'result' workspace field, read by Analyze.jsx via useWorkspaceField('result') — all fields pass through unmodified, so no gap, but the spec should name workspace.jsx as the data path.
- a11y: putting role="alert" on the whole expanded panel (interactive rows, buttons) is questionable — the current banner is text-only. Prefer role="alert" on the headline line only, with the row list as a plain region; keeps screen-reader announcement identical to today.
- Recorded demo artifacts will look different even though scripts pass unmodified: qa_redteam_shots.mjs Run A/B full-page screenshots and the demo video frames will show the expandable panel instead of the one-line banner. Scripts only waitForSelector/isVisible on coverage-banner (qa_redteam_shots.mjs:24,33; demo_video_final.mjs:105-106), so zero script changes — but re-record if the PNG/MP4 artifacts are shipped.
- Playwright visual regression: confirmed NO re-baseline needed from this feature. defaultAnalysisResponse (frontend/tests/e2e/helpers/mock_backend.js:107-198) has no rejection_coverage key; workspace result/setup shots (visual_regression.spec.js:62-72, 100-111) use that fixture, and the new panel gates identically to the current banner (Analyze.jsx:320: rejection_coverage?.total > 0). The currently-modified screenshot files in git status are from the earlier deck-brand re-skin commit, unrelated to this spec.
- Minor spec confirmation items that held up: Analyze.jsx:319-340 banner location/lines exact; add-line-${rejectionId} id at DraftEditor.jsx:416 (textarea rendered unconditionally, so 前往補寫 works for paralegal too); nonce+2200ms+ring-2 ring-brand-fg/30 highlight pattern at ReferencesPanel.jsx:29-40,87; cards stay mounted via hidden at Analyze.jsx:375-397; i18n zh coverage block at lib/i18n.js:421-425, en at 900-904; dropping '（{{ids}}）' from analyze.coverage.missing is safe — zero matches for 'coverage' anywhere in frontend/tests.

**資料缺口**：
- No blocking gaps — all required fields exist and reach the SPA: rejection_coverage.{total,answered,unanswered_ids} (backend/shared/models.py:498-512, populated at orchestrator.py:744 via rejection_coverage() at 807-824, optional-None at models.py:545 for legacy cache); oa.rejections[].{rejection_id,rejection_type,affected_claims} (models.py:79-87); drafts[].{rejection_id,blocked_reason} (models.py:215-255, blocked_reason at 255, already consumed by RejectionReview.jsx:83).
- Correctly flagged by the spec as optional: no per-id reason enum — frontend can distinguish only quarantine (blocked_reason==='prompt_injection'); degraded placeholder vs empty draft both collapse to 無可用草稿. Acceptable for UI-only phase.

**建議分期**：Scope is realistic at M (half-day to a day). If cutting further, P1 = CoverageNav list + 檢視草稿 jump + highlight + i18n (reusing coverage-banner testid and existing success/missing headlines) is independently demo-worthy in ~3-4h; defer the reverse backlink chip AND the 刻意不回應 ack to P2 — the ack carries the only real state-management risk (the CASE_BOUND_FIELDS fix) and the only honesty-sensitive copy, so deferring it also defers that review burden. Include the workspaceState.js one-liner + test in whichever phase ships acks.

**審查員核對紀錄**：
Read Analyze.jsx (banner 319-340, gating :320, hidden-mounted cards 375-397, RejectionRail onSelect=setActiveRejectionId :356), RejectionReview.jsx (blocked_reason :83, verification banner tones), DraftEditor.jsx:409-427 (add-line id, unconditional), ReferencesPanel.jsx:29-40/87 (nonce + 2.2s ring highlight — spec cites match exactly). Backend: models.py:79/215-255/498-512/545 and orchestrator.py:744/807-824 confirm every data_requirements field; saga guarantees one draft per rejection (orchestrator.py:621-624) and ghost-citation drafts count as answered (only blocked_reason/placeholder/empty are unanswered). Demo/e2e: coverage-banner is only touched by demo_video_final.mjs:105-106 (isVisible+glide) and qa_redteam_shots.mjs:24,33 (waitForSelector) — both survive the container reuse; grep found zero 'coverage' references in frontend/tests, and mock_backend.js defaultAnalysisResponse lacks rejection_coverage, so all six workspace visual baselines stay byte-identical. One real design bug found: coverageAcks will NOT clear on re-analysis without adding it to CASE_BOUND_FIELDS (workspaceState.js:12-22) — setResultBound guards writes, not stored reads, and rejection ids are deterministic across runs. No testid or invariant conflicts; feature is purely presentational and never touches export/409, redaction, or LLM paths.


---

## 五、首次使用期望卡

**設計標題**：首次使用期望卡（系統能做什麼／不做什麼）— FirstRunCard + 「關於本系統」召回入口

### 目標

第一次進入答辯工作區時，在步驟列下方用一張「非阻斷式」卡片講清楚系統的能與不能（Microsoft HAX G1「說清楚系統能做什麼」、G2「說清楚做得多好」——兩條初次接觸階段的準則），把產品四大保證（引用牆、機密不出機器、逐句簽核、稽核鏈）與兩項誠實限制（期限規則未經專利師覆核、AI 草稿內容可能出錯）變成律師的正確心智模型。卡片可關閉並以 localStorage 記住（沿用 pm.lang / theme 的 try/catch 模式），之後可從 AppShell 信任列的「? 關於本系統」隨時以對話框召回（Google PAIR Mental Models：心智模型需要 in-the-moment 的召回強化，不能只靠一次性 onboarding）。刻意選「內嵌卡片」而非 modal：HAX G1/G2 要求的是「初期」建立期望，不是「強制阻斷」；非阻斷設計同時保證 demo 腳本與 e2e selector 完全不受影響。

### 使用者流程

- 1. 律師第一次登入並點「答辯工作區」（nav-analyze）：在五步驟列（Stepper）下方、設定表單上方，看到「開始之前：這套系統能做什麼、不能做什麼」卡片——左欄四項「系統保證」、右欄兩項「系統不保證」（HAX G1/G2：初次接觸即建立能力邊界）。
- 2. 10 秒掃讀：每項為「粗體短標題＋一行白話」。保證用 ✓（success 色），限制用 ⚠（warning 色），兩欄等寬並列、字級相同——限制不是小字免責聲明（PAIR Explainability+Trust：設計要刻意抑制過度信任，而非極大化信任；避免「AI 魔法」式包裝）。
- 3. 按「我瞭解了，開始使用」：卡片收合，寫入 localStorage（pm.intro.v1），之後進入工作區不再自動出現。卡片不阻斷操作——律師也可以不理會它、直接填表按分析；第一次成功送出分析同樣視為已讀（runAnalyze 內一行 markIntroSeen()），避免卡片陰魂不散。
- 4. 之後任何時候（例如第一次看到草稿裡的〔已移除引用〕想確認它是什麼意思）：點導覽列右側信任列最末的「? 關於本系統」（trust-about），同一份內容以 Dialog 開啟，看完按關閉（PAIR Mental Models：可隨時召回的參照點）。
- 5. 實際遇到第一次系統「失誤」——引用被剝除、期限標示「未經專利師覆核」、或 coverage banner 提示漏答——畫面行為與卡片事先說過的一致：期望沒有被設高，單一錯誤不會擊穿對整個系統的信任（arXiv 2310.13544：期望設太高時，第一個自信的錯誤會使信任崩盤；誠實的能力框架保護長期信任）。

### 線框圖

```text
【主要狀態】首次進入工作區（setup 模式；卡片位於 Stepper 之下、設定表單之上，佔滿內容欄寬）

  答辯工作區
  ① 輸入OA ── ② 確認遮罩 ── ③ 分析 ── ④ 逐句審閱 ── ⑤ 簽核匯出
  ┌────────────────────────────────────────────────────────────────────┐
  │ 開始之前：這套系統能做什麼、不能做什麼          (first-run-card)   │
  │                                                                    │
  │  系統保證（由程式強制）         │  系統「不」保證                  │
  │  ✓ 引用牆                       │  ⚠ 期限僅供初核                  │
  │    草稿引用只能來自檢索到的     │    期限規則尚未經專利師覆核      │
  │    真實段落；驗證不過的引用     │    （結果頁會逐案標示），請      │
  │    由程式剝除並標示「已移除     │    以官方文件與事務所流程為準    │
  │    引用」                       │  ⚠ 草稿內容可能出錯              │
  │  ✓ 機密不出機器                 │    系統保證「不捏造引用」，      │
  │    機密案件一律走地端模型；     │    不保證「論點正確」——每句     │
  │    未登錄案件一律視同機密       │    話仍需你的專業判斷，這正      │
  │  ✓ 逐句簽核                     │    是逐句簽核存在的原因          │
  │    每句草稿由你核可或排除；     │                                  │
  │    簽核未完成前匯出會被擋下     │                                  │
  │  ✓ 全程稽核                     │                                  │
  │    每次請求寫入不可竄改的       │                                  │
  │    雜湊鏈稽核紀錄               │                                  │
  │                                                                    │
  │  [ 我瞭解了，開始使用 ] (first-run-dismiss)                        │
  │  之後可隨時從上方「關於本系統」重新開啟                            │
  └────────────────────────────────────────────────────────────────────┘
  ── 案件 ──────────────────────────────────┬─ 配額（原 280px aside）──
  （以下為既有設定表單：案件、OA 來源、期限事實、遮罩預覽——完全不變）

【次要狀態】信任列入口＋召回 Dialog（任何頁面、已 dismiss 之後）

  首頁  案件  答辯工作區    🛡 遮罩中 · 🖥 對照表留在地端
                            · 🔒 機密案件：僅地端模型 · ？關於本系統(trust-about)
            ┌────────── Dialog (about-system-dialog) ──────────┐
            │ 關於本系統：能做什麼、不能做什麼            [X] │
            ├──────────────────────────────────────────────────┤
            │ （與卡片相同的 4 保證＋2 限制內容，單欄排列）    │
            │ （無「我瞭解了」按鈕——召回模式只有右上角關閉） │
            └──────────────────────────────────────────────────┘
```

### 狀態（載入／空／錯誤／深色）

- loading：無。useState initializer 同步讀 localStorage 一次（無網路請求、無骨架、無首幀閃爍）。
- empty：不適用——內容為靜態 i18n 文案。
- error：localStorage 讀寫失敗（無痕模式／共用工作站政策）以 try/catch 吞掉，與 pm.lang、theme 相同模式；讀失敗視為「未看過」（指引寧可多顯示），該 session 內按 dismiss 仍以 React state 隱藏，只是下次 session 會再出現——可接受的退化。
- dark mode：全部使用語意 token（bg-surface-raised / border-line / text-fg / text-fg-secondary / text-success / text-warning），由 .dark 變數置換自動生效；Dialog 沿用 ui/overlay.jsx 既有樣式（panel 類已含 dark 支援）；不得硬編 navy-* 原始色。
- 窄螢幕（<md）：兩欄合併為單欄（保證在前、限制緊接其後），dismiss 按鈕 w-full；trust-about 與其他 TrustItem 一樣在 trust band 內自動換行。

### 程式變更

- **`frontend/src/lib/firstRun.js`**
  新檔（~20 行）。hasSeenIntro() / markIntroSeen()：讀寫 localStorage key 'pm.intro.v1'，全部包 try/catch（與 AppShell.jsx 的 pm.lang、theme.jsx 的 theme 完全相同的防護模式）。key 帶版本號，未來內容重大改版可升 v2 讓卡片重新出現。讀取失敗（無痕模式）視為未看過——對「提供指引」fail-open。
- **`frontend/src/components/analyze/FirstRunCard.jsx`**
  新檔（~120 行）。匯出兩個元件：(1) SystemExpectations——純內容：4 項保證（ShieldCheck，text-success）＋ 2 項限制（AlertTriangle，text-warning），md+ 兩欄 grid（grid gap-6 md:grid-cols-2），窄螢幕單欄；每項為粗體標題＋一行說明，全部走語意 token（bg-surface-raised / border-line / text-fg / text-fg-secondary）。(2) FirstRunCard——用現有 ui/card.jsx 的 Card 包 SystemExpectations，data-testid='first-run-card'，底部 Button（ui/button.jsx）data-testid='first-run-dismiss' 文案「我瞭解了，開始使用」＋ reopen 提示小字。按鈕文案刻意避開 demo 腳本的 regex（/preview|redaction|預覽/i 與 /確定|登出|離開|繼續/i，見 demo_video_final.mjs 第 75、174 行）。佈局用 flex flex-col gap-*，不用 space-y-*（Tailwind v4 慣例）。
- **`frontend/src/components/Analyze.jsx`**
  約 +6 行。import { hasSeenIntro, markIntroSeen }；const [introSeen, setIntroSeen] = useState(hasSeenIntro)（useState initializer 同步讀一次，不閃爍）；在 Stepper 區塊之後、{showSetup && <SetupPanel .../>} 之前插入 {showSetup && !introSeen && <FirstRunCard onDismiss={() => { markIntroSeen(); setIntroSeen(true); }} />}；在 runAnalyze() 的 startAnalysis 前加 markIntroSeen(); setIntroSeen(true)（送出分析＝已讀）。卡片只在 setup 模式出現，review/running 模式永不渲染，review 版面與既有 testid 零變動。
- **`frontend/src/components/AppShell.jsx`**
  約 +25 行。TrustStatus 內（tenant id 之前）新增一顆入口按鈕：HelpCircle icon（lucide-react，需加 import）、文案 t('intro.about_entry')、data-testid='trust-about'、樣式對齊既有 TrustItem（inline-flex items-center gap-1.5 text-fg-secondary hover:text-fg hover:underline）；local useState 控制 Dialog 開關；Dialog / DialogContent / DialogHeader / DialogTitle / DialogBody 皆由既有 ui/overlay.jsx 匯入（AppShell 已 import overlay.jsx，補列舉即可），DialogContent 加 data-testid='about-system-dialog'，body 渲染 SystemExpectations（單欄）。所有角色可見（auditor/it_admin 沒有 /analyze 入口、看不到卡片，但仍可由此了解系統邊界）。
- **`frontend/src/lib/i18n.js`**
  約 +40 行。在 zh-TW 與 en 兩個 resources 區塊各新增一個頂層 intro: {...} section（與 shell / analyze 同層；兩邊都要加，defaultNS 'common' 不變）。鍵值見 i18n_keys。
- **`frontend/tests/e2e/helpers/mock_backend.js`**
  loginAsAlice()（第 629 行）開頭加一行：await page.addInitScript(() => { try { window.localStorage.setItem('pm.intro.v1', '1'); } catch {} });——在 page.goto 之前安裝即生效。所有走這個 helper 的 e2e（含 visual_regression.spec.js 的 6 張 workspace-setup 基準圖）看不到卡片，截圖基準不必重拍。
- **`frontend/src/lib/firstRun.test.js + tests/e2e/first_run.spec.js`**
  （Phase 2，可裁切）vitest：hasSeenIntro/markIntroSeen 的 try/catch 行為；Playwright：不預置 flag 時卡片出現→dismiss→重整不再出現→trust-about 可召回 about-system-dialog。

### 使用的既有資料欄位（已核對存在）

- （刻意）零 API 欄位：卡片在任何分析之前就要能渲染，因此內容為靜態 i18n 文案，不等待任何請求——沒有 loading 狀態、不增加任何 gateway 請求（不變量 #4「一請求一稽核列」完全不受影響）。
- 文案的每一句話都有既有欄位／機制背書（誠實性驗證鏈，文案不得超出）：引用牆 ← drafts[].invalid_citations ＋ 內嵌 [CITATION_REMOVED] 標記（verify_citations 程式剝除，backend/ai_engine/oa_analyzer.py:379-481）；機密不出機器 ← GET /v1/cases 的 security_level（fail-closed：未登錄＝機密，backend/shared/case_registry.py，CLAUDE.md 不變量 #7）；逐句簽核 ← POST /v1/oa/export 無 attorney_signoff 回 409；全程稽核 ← GET /v1/audit/verify 雜湊鏈；期限限制 ← deadline_summary.rules_reviewed（今日恆為 false）；品質限制 ← verifier_confidence 僅屬 advisory、有效性由程式判定。

### 後端變更需求

- 無。純前端變更；不新增 endpoint、不改任何 response model。

### 新增 i18n keys

- intro.title: 開始之前：這套系統能做什麼、不能做什麼
- intro.can_title: 系統保證（由程式強制，非 AI 自律）
- intro.can_citewall_t: 引用牆
- intro.can_citewall_b: 草稿中的引用只能來自檢索到的真實段落；驗證不通過的引用會被程式剝除，並標示為「已移除引用」。
- intro.can_local_t: 機密不出機器
- intro.can_local_b: 機密案件一律使用地端模型，內容不送往雲端；未登錄的案件一律視同機密。
- intro.can_signoff_t: 逐句簽核
- intro.can_signoff_b: 每一句草稿都需要你核可或排除；簽核未完成前，匯出會被系統擋下。
- intro.can_audit_t: 全程稽核
- intro.can_audit_b: 每一次請求都寫入不可竄改的稽核紀錄（雜湊鏈），可隨時驗證。
- intro.limit_title: 系統「不」保證
- intro.limit_deadline_t: 期限僅供初核
- intro.limit_deadline_b: 期限計算規則尚未經專利師覆核（結果頁會逐案標示），請以官方文件與事務所流程為準。
- intro.limit_quality_t: 草稿內容可能出錯
- intro.limit_quality_b: 系統保證的是「不捏造引用」，不是「論點正確」。每一句話仍需要你的專業判斷——這正是逐句簽核存在的原因。
- intro.dismiss: 我瞭解了，開始使用
- intro.reopen_hint: 之後可隨時從上方「關於本系統」重新開啟。
- intro.about_entry: 關於本系統
- intro.about_title: 關於本系統：能做什麼、不能做什麼
- （以上每一鍵都需同步加入 en 區塊，例如 intro.dismiss → "Got it — start working"、intro.about_entry → "About this system"；兩個語言區塊都要改，否則 fallback 到 en 時缺鍵。）

### 新增 data-testid

- first-run-card（內嵌卡片容器）
- first-run-dismiss（「我瞭解了，開始使用」按鈕）
- trust-about（信任列的「? 關於本系統」入口按鈕）
- about-system-dialog（召回 Dialog 的 DialogContent）

### 邊界情況

- 紅隊 ghost citation demo：卡片事先解釋了「驗不過的引用會被剝除並標示」——當 demo 注入的捏造引用被 Q14 牆剝成〔CITATION_REMOVED〕、verification-banner 轉紅時，畫面行為與卡片說法一致（心智模型已預載，HAX G2）。卡片文案不得宣稱「AI 不會捏造」，只能說「捏造的會被程式剝除」。
- Injection quarantine（blocked_reason="prompt_injection"，整份草稿被隔離）：卡片的「不保證」已說明草稿可能出錯／需把關，且 coverage banner 會提示漏答；卡片文案不可承諾「每個核駁一定產出可用草稿」。
- localStorage 不可用（無痕／共用工作站）：卡片每個 session 重現一次；session 內 dismiss 仍有效（React state）。注意 workspace.jsx 刻意不用 localStorage 存案件資料，但「已看過導覽」非案件資料，低風險。
- 使用者不按 dismiss 直接分析：runAnalyze 也標記已讀，回到 setup（edit input）模式不會再被同一張卡擋在表單上方。
- flag 全瀏覽器共用（不分使用者）：同一台機器換人登入不會再看到卡片——POC 可接受；trust-about 永遠可召回作為補償。若要嚴格可改 key 為 pm.intro.v1.<user_id>（+2 行）。
- auditor / it_admin：navItemsForRole 沒有 /analyze 入口，永遠看不到卡片；trust-about 對他們仍可見且無害。
- 語言切換：卡片與 Dialog 內容隨 i18next 即時切換；dismiss 狀態與語言無關。
- editing 模式（分析後回頭改輸入）：showSetup 為 true，但此時 introSeen 必為 true（dismiss 或 runAnalyze 已標記），卡片不會出現。
- 內容改版：升 key 至 pm.intro.v2 即可對全體使用者重新顯示一次。

### 對 demo 腳本／E2E 的影響

frontend/demo_video_final.mjs：可「不修改」照跑。卡片是非阻斷內嵌元素，不攔截任何點擊；腳本用到的 selector（redaction-preview、redteam-panel、#redteam-ghost、analyze-submit、verification-banner、coverage-banner、signoff-*、export-result、account-menu、logout、nav-*）全部保留；卡片按鈕文案已刻意避開腳本的兩個 role-name regex（第 75 行 /preview|redaction|預覽/i、第 174 行 /discard and continue|確定|登出|離開|繼續/i）。副作用只有「卡片會入鏡」——對決賽 demo 反而是加分畫面（四大保證先上鏡、再逐一被現場驗證）；若不想入鏡，在既有 addInitScript（第 22-24 行）加一行 localStorage.setItem('pm.intro.v1','1') 即可。e2e 視覺基準：workspace-setup（desktop/mobile/dark 共 6 張基準圖）會因卡片出現而 fail——最小修正是在 tests/e2e/helpers/mock_backend.js 的 loginAsAlice()（第 629 行）加一行 addInitScript 預置 flag，所有用該 helper 的測試（含功能測試）一次覆蓋，基準圖零重拍；workspace-result 截圖在 review 模式、卡片不渲染，不受影響。

### 工作量估計

S — 兩個新小檔（firstRun.js ~20 行、FirstRunCard.jsx ~120 行）＋四處小改（Analyze.jsx +6 行、AppShell.jsx +25 行、i18n.js +40 行、e2e helper +1 行），零後端、零新 API、全靜態文案；solo dev 約 3-5 小時含測試，Phase 2（專屬 e2e + vitest）可獨立裁切。

### 研究指出的風險與對策

- 時間壓力下被盲目關閉：onboarding 卡片普遍遭忽視，PAIR Mental Models 明言一次性 onboarding 不足、需要 in-the-moment 強化——緩解：同一內容常駐於 trust-about 可隨時召回，且四項保證各自已有工作流內的即時強化點（verification-banner、trust band 機密路由、簽核 gate、chain chip），卡片只負責首次總覽，不是唯一載體。
- 期望設定過高的反噬（arXiv 2310.13544）：若保證句寫成「AI 很準」，第一次自信的錯誤會讓信任崩盤且難以修復——緩解：四項保證全部只描述「程式可驗證的機制」（剝除、路由、409、雜湊鏈），絕口不提「準確率」「省時」等未量測的品質聲稱（符合本案 honesty rules）。
- 過度信任／AI 魔法框架（PAIR Explainability+Trust：要刻意抑制過度信任）：若限制欄做成灰色小字，使用者只會記得保證——緩解：限制欄與保證欄等寬、同字級、warning 色 icon，標題直接寫「系統『不』保證」。
- Modal 阻斷風險：modal 會打斷趕期限的律師、擋 demo 腳本、並需要 focus-trap 處理——緩解：選內嵌卡片（HAX G1/G2 要求的是 initially 建立期望，不等於 modally 強制閱讀），demo 與 e2e selector 因此零風險。
- 畫面雜訊累積：卡片若常駐會稀釋 setup 表單——緩解：只在 setup 模式且未讀時渲染，dismiss 或首次送出分析後永久消失；review 模式永不出現。
- 文案漂移風險：未來後端行為改變（例如 rules_reviewed 轉 true）會讓卡片說謊——緩解：data_requirements 列出每句話的背書欄位作為維護檢核表，並以 pm.intro.v1 版本化 key 支援改版重顯。

### 可行性審查結果

**可行**：是

**審查修正（實作時必須採納）**：
- Screenshot claim is wrong: the 'trust-about' button renders in the trust band on EVERY authenticated page (AppShell.jsx TrustStatus, line ~475, before the tenant span), so the preset-flag helper fix neutralizes only the card, not the band change. Affected baselines: workspace-setup x3, workspace-result x3, home.png, home-dark.png, cases.png, audit-table-dark.png (landing + error-banner unaffected). On mobile (375px) the band already nearly fills one row; a fourth item wraps it to an extra row and shifts all content below, which will exceed the 5% maxDiffPixelRatio (playwright.config.js) — workspace-setup/result mobile baselines WILL need re-baselining. Desktop diffs (~1-3% of 1440x900) may squeak under the 5% threshold but should be re-baselined honestly rather than relied on. Replace '基準圖零重拍' with 'card: zero re-shots via helper flag; trust-about: re-baseline up to 10 screenshots (routine --update-snapshots)'.
- Phase-2 e2e self-conflict: once loginAsAlice() presets pm.intro.v1, the planned tests/e2e/first_run.spec.js ('不預置 flag 時卡片出現') cannot use that helper. Make the preset opt-out, e.g. loginAsAlice(page, path, { presetIntro = true }), or have first_run.spec.js inline mockLogin/mockQuota/mockCases + manual Alice click without the init script.
- Copy overclaim vs the card's own honesty rule: 'intro.can_audit_b: 每一次請求都寫入不可竄改的稽核紀錄' — (a) the hash chain is tamper-EVIDENT, not tamper-PROOF (GET /v1/audit/verify detects breaks; it does not prevent writes being tampered); suggest 「竄改可被偵測（雜湊鏈），可隨時驗證」. (b) CLAUDE.md invariant #4 itself still carries 'Even errors (TODO)' — verify every error path writes an audit row before shipping '每一次請求都寫入', or soften to 「每一次分析與匯出請求」.
- About dialog a11y: ui/overlay.jsx DialogContent hardcodes closeLabel='Close' as default (overlay.jsx:26) — pass closeLabel={t('signoff.close')} (the existing pattern, see Analyze.jsx:436) or the zh UI ships an English close aria-label.
- Minor spec misstatement: theme.jsx's localStorage READ (line 29) is NOT try/catch wrapped (only the write at 34-38 is), so 'theme 完全相同的防護模式' is inaccurate as precedent; the stricter all-wrapped pattern the spec plans for firstRun.js is correct — keep it, matching AppShell.jsx applyLanguage/useSavedLanguage (lines 302-325) which does wrap both.
- Untracked one-off drivers (qa_theme_shots.mjs, demo_screenshots_en*.mjs, demo_video_30s/interview.mjs) do not preset the flag, so the card will appear in their first workspace frame; qa_redteam_shots.mjs is safe (testid selectors; Run B's /prompt injection/ button regex only matches buttons, and the card is gone after Run A's analyze marks it seen) — worth one line in demo_impact.
- en copy constraint to state explicitly: the en dismiss label must also avoid /preview|redaction/i (demo_video_final.mjs:75) and /discard and continue/i (line 174) — the proposed 'Got it — start working' passes; keep that constraint in the i18n key comment so a future copy edit doesn't break the demo.

**建議分期**：Phase 1 (one evening, ~3-5h, matches spec's S estimate): firstRun.js + FirstRunCard.jsx + Analyze.jsx insert (between Stepper at Analyze.jsx:266-268 and {showSetup && <SetupPanel/>} at :272; running-mode RunningPanel at :270 never co-renders with the card) + AppShell trust-about dialog + i18n keys + loginAsAlice init-script line + one `npx playwright test visual_regression --update-snapshots` re-baseline pass (~10 images — budget 30 min, not zero). Phase 2 (cut-able): firstRun.test.js vitest + first_run.spec.js with the opt-out login helper.

**審查員核對紀錄**：
Verified against code: (1) all data_requirements exist and reach the SPA — invalid_citations/verifier_confidence backend/shared/models.py:234-237 set in backend/gateway/orchestrator.py:596-603; [CITATION_REMOVED] backend/ai_engine/oa_analyzer.py:424 (spec's 379-481 range accurate); GET /v1/cases security_level gateway/main.py:1163,1195 via case_registry.security_level_for_case → frontend/src/api/queries.js:29 useCases → Analyze.jsx:101 + AppShell TrustStatus; export 409 gate main.py:2574-2579; /v1/audit/verify main.py:2022; rules_reviewed models.py:523,567. (2) Spec's line-number claims check out exactly: loginAsAlice at mock_backend.js:629 (addInitScript-before-goto fix is valid), demo_video_final.mjs:22-24/:75/:174 regexes as quoted; dismiss copy avoids both. (3) No testid collisions (grep for first-run|trust-about|about-system|pm.intro: zero hits); all five Dialog exports exist in ui/overlay.jsx:173-195 and AppShell already imports overlay.jsx:34-43; i18n.js has no intro section, zh-TW/en common blocks at lines 17/490, fallbackLng en, defaultNS common. (4) All workspace e2e specs route through loginAsAlice (70 hits/18 files; login_flow + smoke never reach /analyze), so the helper line covers functional tests — but the trust-about button invalidates the 'zero re-baseline' claim (see corrections). Frontend-only, zero new requests: invariants #1-#8 untouched.

