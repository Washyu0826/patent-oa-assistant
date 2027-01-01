"""Shared Pydantic models — the contract between Gateway and AI Engine.

Q1 / Q2: This file defines the API surface that both digiRunner mock and Dify mock
agree on. Keeping it shared lets you swap either side without touching the other.

Security Chunk C — H-2
-----------------------
Every BaseModel in this file uses `extra="forbid"` so an unknown field
triggers a 422 instead of being silently dropped. String fields carry
`max_length` caps so a multi-MB blob can't smuggle past the body-size
middleware (which uses Content-Length) and into the hash-chained audit
log. Pick caps based on a generous upper bound for realistic patent-prosecution
content — they're not tight; they just have to be SOMETHING below ∞.

The `model_used` field on AuditEntry collides with Pydantic v2's protected
`model_` namespace, so AuditEntry (and any future model carrying a
`model_*` field) sets `protected_namespaces=()` in addition to
`extra="forbid"`.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

# Cap matching `settings.MAX_BODY_BYTES` / Pydantic v2 default validation
# semantics. 5MB of OA text is ~1M tokens — far above any real OA document
# (typical: 5-30 pages, ~25k chars) but well below the body-size middleware
# cap. Picked as a defence-in-depth tier between "Content-Length too large"
# (413) and "field too long" (422).
_MAX_OA_TEXT_CHARS = 5 * 1024 * 1024


# ---------- Auth / User ----------


class UserRole(str, Enum):
    ATTORNEY = "attorney"  # 律師：可上傳 OA、看分析、簽核
    PARALEGAL = "paralegal"  # 法務助理：協助上傳、查詢
    IT_ADMIN = "it_admin"  # 客戶 IT：管理 connector、看儀表板
    AUDITOR = "auditor"  # 合規：唯讀 audit log
    # 個人申請人（未委任代理人）：只能看自己的通知函的白話說明與期限。伺服器端
    # 不讓這個角色產生 AI 答辯草稿或簽核匯出（gateway analyze 的 audience 檢查）。
    APPLICANT = "applicant"


class User(BaseModel):
    # `extra="forbid"` here closes a subtle issue: this model is round-tripped
    # through dict() / model_dump() inside the JWT path and the audit row
    # serialisation; an attacker who could smuggle extra fields would pollute
    # downstream consumers. forbid + the per-field caps below means a
    # forged `User` dict with a 1GB `display_name` is rejected at parse time.
    model_config = {"extra": "forbid"}

    user_id: str = Field(..., max_length=64)
    tenant_id: str = Field(..., max_length=64)  # Q5: tenant 隔離
    role: UserRole
    display_name: str = Field(..., max_length=256)
    daily_token_quota: int = 100_000  # Q18


# ---------- OA Document ----------


class RejectionType(str, Enum):
    """USPTO 駁回類型；台灣 TIPO 大致對應。"""

    NOVELTY_102 = "102_novelty"  # 新穎性 (US §102 / TW §22-1)
    OBVIOUSNESS_103 = "103_obviousness"  # 進步性 / 非顯而易見 (US §103 / TW §22-2)
    INDEFINITENESS_112 = "112_indefiniteness"  # 明確性 (US §112(b) / TW §26-2 之一般情形)
    ANTECEDENT_BASIS = (
        "antecedent_basis"  # 缺先行詞 (TW §26-2 / US §112(b) 之 antecedent basis 子類)
    )
    SUBJECT_MATTER_101 = "101_subject_matter"  # 適格性
    DOUBLE_PATENTING = "double_patenting"
    OTHER = "other"


class Rejection(BaseModel):
    model_config = {"extra": "forbid"}

    rejection_id: str = Field(..., max_length=128)
    rejection_type: RejectionType
    affected_claims: list[int]
    cited_prior_art: list[str]  # patent numbers
    examiner_argument: str = Field(..., max_length=_MAX_OA_TEXT_CHARS)  # 審查官論點摘要 (已 redact)
    confidence: float  # AI 解析的信心度 0-1


class OADocument(BaseModel):
    model_config = {"extra": "forbid"}

    oa_id: str = Field(..., max_length=128)
    case_id: str = Field(..., max_length=256)
    tenant_id: str = Field(..., max_length=64)
    received_date: datetime  # Q17: 期日計算起算
    # False: no issue date could be read from the notice, and ``received_date`` is
    # only the moment of analysis. Nothing may be counted from it.
    received_date_found: bool = True
    deadline: datetime  # Q17: 答辯截止
    raw_text_hash: str = Field(..., max_length=128)  # SHA-256，原文不上雲
    rejections: list[Rejection] = []


# ---------- Patent / Prior Art ----------


class Patent(BaseModel):
    # NOT extra=forbid: external patent feeds (USPTO XML, TIPO API) carry
    # provider-specific extra metadata that we tolerate-and-ignore at ingest.
    # Length caps still bound the per-field blast radius.
    patent_no: str = Field(..., max_length=64)
    title: str = Field(..., max_length=2048)
    abstract: str = Field(..., max_length=32_768)
    claims: list[str]
    publication_date: datetime
    jurisdiction: str = Field(..., max_length=8)  # US, EP, TW, JP, CN, ...
    is_local: bool  # True = on-prem 客戶內部專利, False = 公開引證案


class RetrievalHit(BaseModel):
    """RAG retrieval 結果。Q6 / Q14：每個 hit 都要能對回原文。"""

    model_config = {"extra": "forbid"}

    patent_no: str = Field(..., max_length=64)
    section: str = Field(..., max_length=128)  # "claim_1", "spec_para_3", ...
    text: str = Field(..., max_length=_MAX_OA_TEXT_CHARS)
    score: float
    metadata: dict[str, Any] = {}


# ---------- Analysis Request / Response ----------


class AnalysisRequest(BaseModel):
    """前端 → Gateway → AI Engine 的請求.

    `extra="forbid"` plus per-field caps closes H-2 (no body size cap,
    `oa_text` unbounded). The MaxBodySizeMiddleware in `backend/gateway/main.py`
    catches gigabyte-scale bodies before they reach Pydantic; these caps catch
    "small body, huge field" abuse where the Content-Length header is honest
    but one specific string is sized to OOM downstream consumers (e.g. the
    audit hash chain, the LLM tokeniser, the cache key hasher).
    """

    model_config = {"extra": "forbid"}

    oa_text: str = Field(
        ...,
        max_length=_MAX_OA_TEXT_CHARS,
        description="OA 全文，會在 Gateway 被 redact",
    )
    case_id: str = Field(..., max_length=256)
    target_patent_no: str = Field(..., max_length=64)  # 被 OA 的本案專利號
    filing_date: str | None = Field(
        default=None,
        max_length=32,
        description=(
            "本案申請/優先權日 (ISO-8601, e.g. '2024-03-01')。提供時，前案檢索硬性排除"
            "publication_date 晚於此日的引證 (專利法 §22/§23：前案須早於申請日)。"
            "省略則不做日期過濾 (向後相容)。"
        ),
    )
    user_hint: str | None = Field(default=None, max_length=8000)  # 律師補充說明
    # ---- Deadline inputs (Q16/Q17/Q19). All optional: unknown facts make the
    # deadline engine assume the EARLIER period and say so in its warnings. ----
    applicant_domestic: bool | None = Field(
        default=None, description="申請人是否為該國內國人 (JP: 國內 60 日 / 在外者 3 個月)"
    )
    oa_sequence: int | None = Field(
        default=None, ge=1, le=50, description="第幾次審查意見通知 (CN: 第一次 4 個月、之後 2 個月)"
    )
    service_date: str | None = Field(
        default=None,
        max_length=32,
        pattern=r"^\d{4}-\d{2}-\d{2}",
        description="OA 送達日 (ISO-8601)。期限自送達日起算；未提供時依各國推定或以發文日並警示",
    )

    # ---- Red-team demo. Honored ONLY when the server runs with
    # DEMO_INJECTION_ENABLED=true; otherwise silently ignored. When active the
    # AI Engine appends fabricated citations to the draft BEFORE the Q14 wall,
    # so the strip the attorney sees is the real wall doing real work. ----
    demo_ghost_citation: bool = Field(
        default=False,
        description="紅隊演示：草稿產生後注入捏造引用，展示 Q14 驗證牆剝除（需伺服器開啟 DEMO_INJECTION_ENABLED）",
    )

    # Who the result is for. "attorney" = the full drafting pipeline. "inventor"
    # = plain-language explanation + deadline only: no retrieval, no AI draft.
    audience: Literal["attorney", "inventor"] = "attorney"

    @field_validator("service_date")
    @classmethod
    def _service_date_is_a_real_date(cls, v: str | None) -> str | None:
        if v is not None:
            date.fromisoformat(v[:10])  # ValueError -> 422, not a 500 downstream
        return v


class SentenceAlignment(BaseModel):
    """Q14/Q17: does the draft sentence carrying ``ref`` match hit n's text?

    Produced by ``backend.ai_engine.alignment.align_draft``. ``status``:
    supported | unsupported (ref rewritten to [UNSUPPORTED_REF_n]) |
    unverifiable (too short / cross-script without a multilingual embedder —
    a warning, not a block).
    """

    model_config = {"extra": "forbid"}

    sentence_index: int
    ref: str = Field(..., max_length=64)
    status: str = Field(..., max_length=16)
    lexical_support: float
    semantic_similarity: float | None = None
    reason: str = Field(default="", max_length=32)
    missing_terms: list[str] = Field(default_factory=list, max_length=16)


class DraftResponse(BaseModel):
    """AI Engine 對單一 rejection 的答辯草稿。Q14 / Q16。"""

    model_config = {"extra": "forbid"}

    rejection_id: str = Field(..., max_length=128)
    strategy: str = Field(..., max_length=8192)  # 答辯策略摘要
    draft_text: str = Field(..., max_length=_MAX_OA_TEXT_CHARS)  # 答辯文字草稿
    grounded_citations: list[str]  # 引用的法條 / prior art，必須在 retrieval set 中
    confidence: float
    requires_attorney_review: bool = True  # Q16: 永遠 True

    # ---- Q14 verifier transparency ----
    # Populated by the gateway orchestrator AFTER the verifier (Q14 layer 3)
    # runs; the defaults keep the AI-engine draft constructor and the degraded
    # placeholder valid (they have no verifier output yet). These surface the
    # "hallucination wall" to the front-end so the attorney can SEE what the
    # verifier stripped and how confident the (separate) verifier model was —
    # instead of only an anonymous [CITATION_REMOVED] marker in draft_text.
    invalid_citations: list[str] = Field(default_factory=list)  # citations stripped by the verifier
    verifier_confidence: float | None = (
        None  # standalone verifier confidence (≠ folded `confidence`)
    )
    verifier_model: str | None = None  # which model performed verification
    # ---- Q14/Q17 sentence-level alignment (2026-09-25) ----
    # One row per [GROUNDED_REF_n] occurrence: was the sentence carrying it
    # actually supported by hit n's text? Unsupported refs are rewritten to
    # [UNSUPPORTED_REF_n] in draft_text (SPA blocks direct acceptance).
    alignment: list[SentenceAlignment] = Field(default_factory=list)
    unsupported_citations: list[str] = Field(default_factory=list)
    # ---- Red-team demo transparency (2026-12) ----
    # Citations the DEMO deliberately fabricated and appended before the Q14
    # wall ran (demo_ghost_citation). The SPA cross-checks them against
    # invalid_citations to show "injected N → wall stripped N". Empty outside
    # the demo. NEVER populated by the model itself.
    demo_injected_citations: list[str] = Field(default_factory=list)
    # Why this draft is a quarantined placeholder instead of AI text.
    # "prompt_injection" = the Q11 output filter flagged the model response
    # and the saga failed this rejection closed. None for normal drafts and
    # for ordinary (non-security) degradations.
    blocked_reason: str | None = Field(default=None, max_length=64)


# ---------- Q16 — Provenance / human-in-the-loop sign-off ----------

# Provenance source labels. These ARE the responsibility boundary (責任界線)
# the Q16 decision requires: every exported sentence is tagged with who is
# accountable for it.
#   ai_generated     — produced by the AI Engine draft, accepted verbatim by
#                      the reviewer (AI is the author; the human accepted).
#   attorney_edited  — an AI sentence the ATTORNEY rewrote (shared authorship;
#                      the EDIT is the feedback signal Q16 wants mined later).
#   attorney_added   — a sentence the ATTORNEY wrote from scratch.
#   paralegal_edited — an AI sentence a PARALEGAL rewrote while preparing the
#                      draft for attorney sign-off (multi-person responsibility
#                      chain: paralegal drafts → attorney reviews/signs).
#   paralegal_added  — a sentence a PARALEGAL wrote from scratch.
# The paralegal_* variants make the human contribution visible PER ROLE so the
# exported document's responsibility boundary distinguishes "王(助理)擬稿 →
# 林(律師)改寫 → 陳(合夥人)簽核" rather than collapsing all human edits to
# "attorney". The attorney still owns final sign-off (the export gate).
ProvenanceSource = Literal[
    "ai_generated",
    "attorney_edited",
    "attorney_added",
    "paralegal_edited",
    "paralegal_added",
]


class ProvenanceSegment(BaseModel):
    """One sentence/paragraph of a draft, tagged with its authorship.

    Q16 requires the system to record "哪些段落是 AI 生成、哪些是律師改寫"
    (the responsibility boundary). The FRONT-END tracks per-sentence edits in
    the DraftEditor and supplies the segments at EXPORT time — they are NOT
    regenerated by the AI. `accepted=False` segments are excluded from the
    assembled document (the attorney rejected that sentence outright).
    """

    model_config = {"extra": "forbid"}

    segment_id: str = Field(..., max_length=128)
    text: str = Field(..., max_length=_MAX_OA_TEXT_CHARS)
    source: ProvenanceSource
    accepted: bool = True


class ExportRequest(BaseModel):
    """Body for POST /v1/oa/export — the mandatory-sign-off export gate (Q16).

    `attorney_signoff` is the enforced checkbox ("我已逐項確認"): the gateway
    refuses to assemble any document unless it is exactly ``True``. The
    `segments` carry the per-sentence provenance the attorney curated in the
    DraftEditor; the gateway concatenates the accepted ones into the final
    document and records the provenance SUMMARY (counts only) in the audit row.

    `rejection_id` ties the export back to the specific OA rejection the draft
    answered; `draft_set_id` is an optional handle for a multi-rejection bundle.
    At least one of the two should be supplied so the audit trail can correlate
    the export with the analysis that produced it (not enforced as a hard
    constraint to keep older callers working).
    """

    model_config = {"extra": "forbid"}

    case_id: str = Field(..., max_length=256)
    rejection_id: str | None = Field(default=None, max_length=128)
    draft_set_id: str | None = Field(default=None, max_length=128)
    # Cap the segment count so a hostile body can't push thousands of
    # max-sized segments through the assembler / hasher.
    segments: list[ProvenanceSegment] = Field(..., max_length=10_000)
    attorney_signoff: bool = False


class ProvenanceSummary(BaseModel):
    """Aggregate provenance counts — the responsibility boundary, distilled.

    These counts (NOT the raw text) are what lands in the audit row. The
    ``attorney_edited`` + ``attorney_added`` counts are also the lightweight
    feedback signal Q16 asks for: a future loop can mine exports with high
    edit ratios to find where the AI draft is weakest, without needing a full
    training pipeline today.
    """

    model_config = {"extra": "forbid"}

    total_segments: int = 0
    accepted_segments: int = 0
    ai_generated: int = 0
    attorney_edited: int = 0
    attorney_added: int = 0
    paralegal_edited: int = 0
    paralegal_added: int = 0


class ExportResponse(BaseModel):
    """Result of a successful POST /v1/oa/export.

    `document` is the assembled draft (accepted segments concatenated). It is
    returned to the caller but NEVER stored raw in the audit log — only its
    SHA-256 (`content_sha256`) and the provenance summary are persisted.
    """

    model_config = {"extra": "forbid"}

    case_id: str = Field(..., max_length=256)
    rejection_id: str | None = Field(default=None, max_length=128)
    draft_set_id: str | None = Field(default=None, max_length=128)
    document: str = Field(..., max_length=_MAX_OA_TEXT_CHARS)
    content_sha256: str = Field(..., max_length=64)
    provenance_summary: ProvenanceSummary
    signed_off_by: str = Field(..., max_length=64)
    attorney_signoff: bool


class ResponseSection(BaseModel):
    """One rejection's reviewed draft inside a whole-response export."""

    model_config = {"extra": "forbid"}

    rejection_id: str = Field(..., max_length=128)
    # Human heading for the section, e.g. "進步性（請求項 1–3）" — supplied by
    # the SPA in the attorney's language.
    heading: str = Field(..., max_length=256)
    segments: list[ProvenanceSegment] = Field(..., max_length=10_000)


class ResponseExportRequest(BaseModel):
    """Body for POST /v1/oa/export_response — the whole OA response in one
    document (UX_REVIEW W1/W2), under the same sign-off gate as /v1/oa/export."""

    model_config = {"extra": "forbid"}

    case_id: str = Field(..., max_length=256)
    title: str = Field(default="", max_length=256)
    sections: list[ResponseSection] = Field(..., min_length=1, max_length=50)
    attorney_signoff: bool = False


class ResponseExportResponse(BaseModel):
    """Result of a successful whole-response export.

    `content_sha256` hashes the assembled PLAIN TEXT (deterministic); the DOCX
    bytes embed timestamps, so hashing them would never reproduce. Only the
    hash and the provenance counts reach the audit row.
    """

    model_config = {"extra": "forbid"}

    case_id: str = Field(..., max_length=256)
    document: str
    content_sha256: str = Field(..., max_length=64)
    provenance_summary: ProvenanceSummary
    section_count: int
    signed_off_by: str = Field(..., max_length=64)
    attorney_signoff: bool
    filename: str = Field(..., max_length=256)
    docx_base64: str


class ClaimNode(BaseModel):
    """One node in the claim dependency tree (UX_RESEARCH §4.1 / §5 #2).

    Produced by `backend.ai_engine.claim_tree.parse_claim_dependencies`. The
    front-end ClaimTree component renders these as a vertical tree, colored
    by rejection status. `depends_on` is the FIRST parent for tree layout;
    `parents` carries all parents for multi-parent claims so the UI can
    surface cascade-risk highlighting when an independent claim is rejected.
    """

    model_config = {"extra": "forbid"}

    claim_no: int
    depends_on: int | None = None
    parents: list[int] = Field(default_factory=list)
    text: str = Field(..., max_length=_MAX_OA_TEXT_CHARS)
    is_independent: bool
    depth: int = 0


class ElementEvidence(BaseModel):
    """The prior-art passage an element was matched to. ``ref_index`` is the
    1-based GROUNDED_REF position in the rejection's grounded set, so the SPA
    resolves it exactly like a draft citation pill."""

    model_config = {"extra": "forbid"}

    ref_index: int
    patent_no: str = Field(..., max_length=64)
    section: str = Field(default="", max_length=128)
    passage: str = Field(default="", max_length=4096)


class ClaimElementRow(BaseModel):
    model_config = {"extra": "forbid"}

    index: int
    text: str = Field(..., max_length=_MAX_OA_TEXT_CHARS)
    is_preamble: bool = False
    # disclosed | partial | not_disclosed | no_evidence (no prior-art text)
    status: str = Field(..., max_length=16)
    evidence: ElementEvidence | None = None
    lexical_support: float = 0.0
    semantic_similarity: float | None = None
    missing_terms: list[str] = Field(default_factory=list, max_length=16)


class ClaimElementTable(BaseModel):
    """Q15/Q16: one rejected independent claim, element by element."""

    model_config = {"protected_namespaces": (), "extra": "forbid"}

    rejection_id: str = Field(..., max_length=128)
    claim_no: int
    method: str = Field(..., max_length=16)  # llm | rules
    model_used: str | None = Field(default=None, max_length=128)
    # False when the rejection's grounded set holds no prior-art text (only the
    # target patent itself, or nothing) — rows are then "no_evidence".
    evidence_available: bool = True
    elements: list[ClaimElementRow] = Field(default_factory=list)


class RedactionSummary(BaseModel):
    """Day 9C — CHUNK-8 trust band feed.

    Aggregate count of PII / customer-dictionary entities that the gateway
    redacted from the OA before any text left on-prem. Surfaced to the SPA
    so the trust band can show `Redaction: N entities masked` instead of
    a generic "redaction active" badge — gives the attorney evidence the
    invariant fired on THEIR document, not just in the abstract.

    `rules_triggered` lists the rule ids only (e.g. ``email``, ``tw_phone``)
    — never the matched values. CLAUDE.md invariant #3 forbids the
    matched content from leaving the gateway.
    """

    model_config = {"extra": "forbid"}

    masked_entity_count: int = 0
    rules_triggered: list[str] = Field(default_factory=list, max_length=128)


class RejectionCoverage(BaseModel):
    """漏答提醒 (missed-rejection check, docs/research/02 §4).

    One unanswered rejection = that ground stands = the application stays
    rejected, so the SPA shows an explicit banner instead of letting a
    degraded/quarantined placeholder scroll by. "Answered" means the draft
    text is real AI/attorney content — not the saga's degraded note and not
    an injection-quarantined placeholder.
    """

    model_config = {"extra": "forbid"}

    total: int
    answered: int
    unanswered_ids: list[str] = Field(default_factory=list)


class Objection(BaseModel):
    """One objection of the notice, read by rules. No model has touched it."""

    model_config = {"extra": "forbid"}

    claims: list[int] = Field(default_factory=list, max_length=500)
    # "專利法第22條第2項", in the order the notice gives them.
    laws: list[str] = Field(default_factory=list, max_length=16)
    # The same reasons as PlainIssue.ground, one per kind of reason.
    grounds: list[str] = Field(default_factory=list, max_length=8)
    text: str  # the paragraph, verbatim
    # Cited documents put together to call it easy to think of, and the sentences that say
    # why anybody would (none: no such sentence was read).
    combined: list[int] = Field(default_factory=list, max_length=99)
    why_combined: list[str] = Field(default_factory=list, max_length=20)
    # What that reason leaves open (backend.ai_engine.compare.combination).
    reason_gap: Literal["missing", "unexplained", "field"] | None = None


class Uncovered(BaseModel):
    """What no sentence explains: the reader has to look at the notice."""

    model_config = {"extra": "forbid"}

    objection: int  # index into PlainExplanation.objections
    claims: list[int] = Field(default_factory=list, max_length=500)  # empty: all of it


class PlainIssue(BaseModel):
    """One plain-language statement that survived the source check.

    ``plain`` is model text. ``quote`` never is: it is cut out of the notice by
    ``backend.ai_engine.explain`` at the position the model pointed to, so what
    the applicant reads as "the original" always is the original.
    """

    model_config = {"extra": "forbid"}

    claims: list[int] = Field(default_factory=list, max_length=500)
    plain: str = Field(..., max_length=1000)
    quote: str = Field(..., max_length=4000)
    law: str | None = Field(default=None, max_length=64)
    # inventive_step | novelty | clarity | support | other — picks the static
    # glossary entry in the SPA (written by us, not by the model).
    ground: str = Field(default="other", max_length=32)
    objection: int | None = None  # index into PlainExplanation.objections


class RemovedStatement(BaseModel):
    """A statement the source check refused, kept so the page can show it."""

    model_config = {"extra": "forbid"}

    plain: str = Field(..., max_length=1000)
    # quote_not_found | law_not_found | claim_not_found | other_claim | unsourced_reference |
    # unsourced_number | contradicts_notice | wrong_reason | turned_round | added_facts |
    # not_an_objection | prompt_injection | empty
    reason: str = Field(..., max_length=32)
    demo_injected: bool = False
    objection: int | None = None
    # Another sentence that passed the check now explains what this one was about.
    replaced: bool = False


class DocumentSays(BaseModel):
    """What the examiner says about a feature and one cited document."""

    model_config = {"extra": "forbid"}

    document: int = Field(..., ge=0, le=999)  # 引證 N; 0: none is named, it is called common knowledge
    has: bool
    quote: str  # the examiner's sentence, cut from the notice
    where: str | None = None  # 「第 0018 段及第 2 圖」, cut from the sentence


class SentenceToRead(BaseModel):
    """A sentence the model points at for a feature and a document, where the rules cannot tell
    whether it says 「有」 or 「沒有」 of it. Nobody claims either: there is no ``has``."""

    model_config = {"extra": "forbid"}

    document: int = Field(..., ge=0, le=999)
    quote: str
    # The model says 「沒有」, and the rules read in the same sentence that this document differs
    # (for document 0: that something is called common knowledge). That it is this feature is the
    # model's word alone.
    conceded: bool = False


class ComparedFeature(BaseModel):
    model_config = {"extra": "forbid"}

    feature: str = Field(..., max_length=200)  # in the notice's own words
    said: list[DocumentSays] = Field(default_factory=list)
    to_read: list[SentenceToRead] = Field(default_factory=list)  # of documents that are not in ``said``


class ComparisonTable(BaseModel):
    """One claim, or a group the examiner takes together, against the cited documents
    (``backend.ai_engine.compare``)."""

    model_config = {"extra": "forbid"}

    objection: int  # index into PlainExplanation.objections
    claims: list[int] = Field(default_factory=list, max_length=500)
    # What document N is called where the notice names it by its number only (no 「引證 N」).
    documents: list[str] = Field(default_factory=list, max_length=99)
    asked: bool = False  # False: the model has not sorted it (yet); ``unlisted`` is read by rules
    rows: list[ComparedFeature] = Field(default_factory=list)
    # Where the examiner concedes a difference, or names no document, and no row gives the sentence.
    unlisted: list[DocumentSays] = Field(default_factory=list)
    refused: int = 0  # cells that point at nothing: they are not shown in any form


class PlainExplanation(BaseModel):
    """What an unrepresented applicant sees instead of a draft (audience=inventor)."""

    model_config = {"protected_namespaces": (), "extra": "forbid"}

    # rejection_decision: 初審核駁審定書 (next step 再審查, 2 months).
    # reexam_decision: 再審查核駁審定書 (next step 訴願, 30 days).
    notice_type: Literal["office_action", "rejection_decision", "reexam_decision", "unknown"] = "unknown"
    # An office action that is the 最後通知: only four kinds of change to the claims count now.
    final_notice: bool = False
    # Claims and article numbers below are read from the notice by rules.
    # None: not found, or fewer than the claims the notice speaks of.
    total_claims: int | None = None
    challenged_claims: list[int] = Field(default_factory=list)
    # Only filled when the notice itself says it found no objection to them.
    unchallenged_claims: list[int] = Field(default_factory=list)
    # The rest of ``total_claims``: neither objected to nor said to be fine, so not read.
    unread_claims: list[int] = Field(default_factory=list)
    objections: list[Objection] = Field(default_factory=list)
    # How many of them the model has been asked about so far; the rest are still to come.
    asked: int = 0
    issues: list[PlainIssue] = Field(default_factory=list)
    removed: list[RemovedStatement] = Field(default_factory=list)
    # Objections, or claims of one, that no surviving sentence explains.
    uncovered: list[Uncovered] = Field(default_factory=list)
    # The examiner's comparison with the cited documents, claim by claim.
    tables: list[ComparisonTable] = Field(default_factory=list)
    # Notices that go first, while this one waits for its first turn at the model.
    ahead: int = 0
    # Too many were waiting to take this one in; the reader is asked to come back.
    busy: bool = False
    # Objections the model gave no answer about (not running, out of memory, out of
    # time). Never filled in with canned text: the page shows the notice's words.
    unanswered: int = 0
    # The sentence of the notice that sets the response period, cut verbatim.
    period_quote: str | None = Field(default=None, max_length=1000)
    # The period as printed on the letter; at most one of the two is set.
    stated_months: int | None = None
    stated_days: int | None = None
    model_used: str = Field(default="", max_length=128)
    # Every sentence shown was also read a second time by the model (never a person).
    read_twice: bool = False


class AnalysisResponse(BaseModel):
    # NOT extra=forbid: AI Engine responses are versioned; we want to tolerate
    # the engine sending NEW fields (forward compatibility) while still
    # rejecting client-supplied request shapes.
    request_id: str = Field(..., max_length=128)
    oa: OADocument
    drafts: list[DraftResponse]
    related_prior_art: list[RetrievalHit]
    deadline_summary: DeadlineInfo
    cost_meta: CostMeta
    # UX_RESEARCH §5 #2 — claim dependency tree for left-rail rendering.
    # default_factory=list keeps the field optional from the AI Engine's
    # point of view (older engines that don't populate it will still
    # validate) and from the SPA's point of view (older clients that don't
    # render it will simply ignore the field).
    claim_tree: list[ClaimNode] = Field(default_factory=list)
    # CHUNK-8 trust band. Default = empty summary so legacy callers keep
    # working and so cached responses missing this field still validate.
    redaction_summary: RedactionSummary = Field(default_factory=RedactionSummary)
    # UX_REVIEW_2026-06 T1: the REAL per-request gate outcomes (same dict the
    # audit row records). The SPA's ResultSummaryBar used to hard-code these
    # chips to `true` — a fake trust signal. The gateway overwrites this on
    # every return path (including cache hits, where the cached copy carries
    # the ORIGINAL run's decisions); default empty keeps older engines /
    # cached payloads validating, and the SPA hides chips it has no data for.
    policy_decisions: dict[str, bool] = Field(default_factory=dict)
    # Q15/Q16 claim-element comparison tables (one per charted independent
    # claim per rejection). Empty when the target patent isn't indexed.
    element_tables: list[ClaimElementTable] = Field(default_factory=list)
    # 漏答提醒 — None on legacy cached payloads (SPA hides the banner then).
    rejection_coverage: RejectionCoverage | None = None
    # audience="inventor" only; None on every attorney analysis.
    plain_explanation: PlainExplanation | None = None


# ---------- Deadline (Q17) ----------


class RestDay(BaseModel):
    model_config = {"extra": "forbid"}

    date: str = Field(..., max_length=10)  # ISO
    name: str = Field(default="", max_length=128)  # holiday name; "" = plain weekend


class DeadlineInfo(BaseModel):
    model_config = {"extra": "forbid"}

    # The four are None together when there was nothing to count from: no readable
    # issue date and no service date (start_date_basis "unknown"). No date at all
    # is safer than one counted from today, which is always too late.
    received_date: datetime | None
    statutory_deadline: datetime | None  # 法定期日（含可延展前）
    recommended_internal_deadline: datetime | None  # 內部建議完成日（早 7 天）
    days_remaining: int | None
    holiday_calendar_version: str = Field(..., max_length=32)  # Q17: 假日表版本
    warnings: list[str] = []
    # Q19: the period's start event, shown alongside the mailing date.
    mailing_date: str | None = None  # 發文日 (case-local, ISO date)
    start_date: str | None = None  # 實際起算日 (ISO date)
    # mailing_date | service_date | presumed_service | mailing_date_fallback | unknown
    start_date_basis: str | None = Field(default=None, max_length=32)
    period_applied: str | None = Field(default=None, max_length=128)  # e.g. "2 months"
    assumptions: list[str] = []  # unknown facts resolved to the earlier deadline
    # How the date was reached, for a reader who wants to check it by hand: the
    # last day of the period before rolling, and the rest days it rolled over.
    period_last_day: str | None = Field(default=None, max_length=10)
    rest_days_skipped: list[RestDay] = Field(default_factory=list, max_length=31)
    # Years the date falls in for which no holidays are loaded: only weekends were
    # skipped there, so a public holiday would move the real last day later.
    uncovered_years: list[int] = Field(default_factory=list, max_length=2)
    # The period that was used; exactly one is set when there is a deadline.
    period_months: int | None = None
    period_days: int | None = None
    # The last day counted from the letter's OWN issue date (ISO date). Service
    # is never earlier than issue, so whoever is unsure when the letter was
    # served is safe on this day. None when it equals the deadline or when the
    # letter shows no issue date.
    safe_deadline: str | None = Field(default=None, max_length=10)
    # Why there is no date: nothing to count from, or a letter whose period is
    # neither printed on it nor fixed by statute for its kind.
    no_deadline_reason: Literal["no_start_date", "unknown_period"] | None = None
    rules_reviewed: bool = False  # Q21: rules NOT reviewed by a patent attorney


# ---------- Cost / Token (Q18) ----------


class CostMeta(BaseModel):
    model_config = {"protected_namespaces": (), "extra": "forbid"}

    prompt_tokens: int
    completion_tokens: int
    model: str = Field(..., max_length=128)
    estimated_cost_usd: float
    cache_hit: bool = False
    # M-3 fix: provenance label that tells billing dashboards whether to
    # trust `estimated_cost_usd` at face value.
    #
    #   "exact"    — model matched _MODEL_PRICING_USD_PER_M; cost is the
    #                published Anthropic list price.
    #   "fallback" — unknown model; cost was computed from the conservative
    #                sonnet-equivalent fallback table. Likely a typo in
    #                LLM_MODEL_* env or a model whose pricing isn't entered
    #                yet. WARNING is logged by rate_limit._pricing_for.
    #   "mock"     — model is a mock identifier (LLM_MODE=mock); cost is
    #                synthetic and MUST NOT be invoiced.
    #   "local"    — runs on our own computer, or no model answered: $0.
    #
    # Default "exact" keeps every existing test snapshot stable — the
    # CostMeta(...) call sites that don't supply provenance are the ones
    # building canned mock responses where the field is informational
    # only.
    cost_provenance: str = Field(default="exact", max_length=16)


# ---------- Audit (Q13) ----------


class AuditEntry(BaseModel):
    # `model_used` collides with Pydantic v2's protected `model_` namespace;
    # disabling the protected-namespace check silences the import-time
    # warning that 89-test baseline was emitting. `extra="forbid"` keeps the
    # invariant from the AuditAppendRequest schema (no forged columns).
    model_config = {"protected_namespaces": (), "extra": "forbid"}

    audit_id: str = Field(..., max_length=128)
    timestamp_utc: datetime
    timestamp_local: datetime
    user_id: str = Field(..., max_length=64)
    tenant_id: str = Field(..., max_length=64)
    case_id: str | None = Field(default=None, max_length=256)
    endpoint: str = Field(..., max_length=256)
    request_hash: str = Field(..., max_length=128)  # SHA-256 of request body
    response_hash: str = Field(..., max_length=128)  # SHA-256 of response
    masked_field_rules: list[str]  # 哪些 mask 規則被觸發 (rule id, 不存內容)
    model_used: str | None = Field(default=None, max_length=128)
    prompt_tokens: int | None
    completion_tokens: int | None
    latency_ms: int
    policy_decisions: dict[str, bool]  # {"rate_limit_passed": True, "authz_passed": True}


# resolve forward refs
AnalysisResponse.model_rebuild()
