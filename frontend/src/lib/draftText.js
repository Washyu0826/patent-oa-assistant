// Pure draft-text helpers for the Q16 sign-off editor (DraftEditor.jsx).
// Kept free of React so the sentence splitter and the accept/edit gates can be
// unit-tested directly (src/lib/draftText.test.js).

export const CITATION_REMOVED = '[CITATION_REMOVED]';
// Q14/Q17: the verifier's sentence-level alignment rewrites a grounded ref
// whose sentence the cited passage does not support to [UNSUPPORTED_REF_n].
export const UNSUPPORTED_REF_RE = /\[UNSUPPORTED_REF_\d+\]/;

// A statute-shaped citation string (TW / CN / JP / US / EP forms). Used to
// tell whitelisted statutes apart from direct patent-number citations inside
// grounded_citations — the backend keeps both in one list (oa_analyzer
// _matches_grounded_patent + statute whitelist), so labelling everything
// non-[GROUNDED_REF_n] a "statute" would mislabel plain patent numbers.
export const STATUTE_RE =
  /(?:專利法|著作[權权]法|商標法|施行細則|審查基準|专利法|特許法|実用新案法)第?\s*\d+\s*(?:條|条)(?:之\s*\d+)?(?:第\s*\d+\s*項)?|(?:\d+\s*U\.?S\.?C\.?|C\.?F\.?R\.?)\s*§*\s*\d+|\bArt(?:icle|\.)?\s*\d+[a-z]?(?:\(\d+\))?\s*EPC|\bRule\s*\d+[a-z]?(?:\(\d+\))?\s*EPC|§\s*\d+(?:\.\d+)*/i;

// A patent-number-shaped citation string (US7654321, TW209900000,
// US 2020/0123456 A1, EP1234567B1 …).
export const PATENT_NO_RE = /^[A-Z]{2}[\s-]?\d{4,}(?:\/\d+)?(?:\s?[A-Z]\d?)?$/;

// The backend keeps direct patent-number citations in the shapes its
// extractor found them: compact (US7654321), spaced/hyphenated
// (JP 2019-123456, KR 10-2020-1234567), dotted application suffix
// (CN 201910123456.1), US long form (U.S. Pat. No. 7,654,321). Mirror
// oa_analyzer._normalize_patent_no: strip prefix words and punctuation,
// then check the compact shape. CJK or § means statute territory — never
// a patent number.
const PATENT_PREFIX_RE = /^(?:U\.?S\.?\s*)?Pat(?:ent)?\.?\s*No\.?\s*/i;
export function isPatentNumberCitation(s) {
  if (typeof s !== 'string') return false;
  const trimmed = s.trim();
  if (!trimmed || /[§㐀-鿿]/.test(trimmed)) return false;
  if (PATENT_NO_RE.test(trimmed)) return true;
  const compact = trimmed.replace(PATENT_PREFIX_RE, '').replace(/[\s,./-]/g, '');
  return /^(?:[A-Z]{2})?\d{6,}(?:[A-Z]\d?)?$/i.test(compact);
}

/** Does this text still carry a marker that forbids accepting it as-is? */
export function hasBlockingMarker(text) {
  return text.includes(CITATION_REMOVED) || UNSUPPORTED_REF_RE.test(text);
}

// --- Risk tiers for the sign-off editor (UX_IMPROVEMENT_SPECS item 3) ---
// Friction must be risk-targeted, not uniform (Buçinca et al., CHI 2021):
// citation-bearing and statute-bearing sentences keep individual review;
// transitional prose can be group-accepted.

export const RISK_CITATION = 'citation';
export const RISK_LEGAL = 'legal';
export const RISK_TRANSITIONAL = 'transitional';

const ANY_CITATION_MARKER_RE = /\[GROUNDED_REF_\d+\]|\[UNSUPPORTED_REF_\d+\]/;

/**
 * Classify one sentence:
 *  - citation: carries a citation marker (server-generated — authoritative),
 *    or names a grounded patent number verbatim (a direct prior-art cite).
 *  - legal: statute-shaped text (STATUTE_RE), or a whitelisted statute string
 *    from grounded_citations appearing verbatim (catches statutes the regex
 *    misses but the verifier recognised).
 *  - transitional: everything else.
 */
export function classifyRisk(text, groundedCitations = []) {
  if (!text) return RISK_TRANSITIONAL;
  if (ANY_CITATION_MARKER_RE.test(text) || text.includes(CITATION_REMOVED)) return RISK_CITATION;
  let legal = STATUTE_RE.test(text);
  for (const c of groundedCitations || []) {
    if (typeof c !== 'string' || c.startsWith('[') || !c.trim()) continue;
    if (!text.includes(c)) continue;
    // A bare patent number in grounded_citations is a prior-art cite, not a
    // statute (oa_analyzer keeps both in one list) — it outranks 'legal'.
    if (isPatentNumberCitation(c)) return RISK_CITATION;
    legal = true;
  }
  return legal ? RISK_LEGAL : RISK_TRANSITIONAL;
}

// Western abbreviations that end in "." but do not end a sentence in OA prose.
const NON_TERMINAL_ABBREV =
  /(?:\b(?:U\.S\.C|U\.S|C\.F\.R|No|Nos|Fig|Figs|e\.g|i\.e|al|cf|Art|Sec|paras?|Ser|Pat|Appl|cols?|ll|pp?|vol|v)\.)$/i;

/**
 * Split a draft into reviewable sentences (segments).
 *
 * CJK terminators (。！？) end a sentence with or without following whitespace
 * — zh-TW prose rarely puts a space after 。 — and take a closing quote or
 * bracket with them, so 「……。」 is not cut in front of its 」. Western . ! ? need whitespace and
 * must not be a known abbreviation ("35 U.S.C. § 103", "Patent No. X").
 */
export function splitIntoLines(text) {
  if (!text) return [];
  const out = [];
  let buf = '';
  const re = /([。！？][」』）】》〕”’]*|[.!?](?=\s))\s*/g;
  let last = 0;
  let m;
  while ((m = re.exec(text)) !== null) {
    const end = m.index + m[1].length;
    const candidate = buf + text.slice(last, end);
    last = m.index + m[0].length;
    if (m[1] === '.' && NON_TERMINAL_ABBREV.test(candidate)) {
      buf = candidate + text.slice(end, last);
      continue;
    }
    out.push(candidate);
    buf = '';
  }
  out.push(buf + text.slice(last));
  return out
    .map((s) => s.trim())
    .filter(Boolean)
    .map((s, i) => ({
      segment_id: `seg-${i}`,
      text: s,
      source: 'ai_generated',
      status: 'pending',
      ts: null,
    }));
}

/**
 * UX_REVIEW T3: a sentence still carrying [CITATION_REMOVED] cannot be
 * accepted as-is — the verifier stripped a fabricated citation out of it, so
 * the prose around the hole needs a human rewrite (or exclusion).
 */
export function isAcceptBlocked(line) {
  return hasBlockingMarker(line.text);
}

/**
 * Apply a human edit to one segment (DraftEditor commitEdit).
 *
 * - Re-editing an *_added line keeps its "added" provenance; editing any other
 *   line marks it edited BY THE CURRENT ROLE (`editedSource`).
 * - The first AI original is kept in `edited_from`.
 * - An edit that still carries [CITATION_REMOVED] or [UNSUPPORTED_REF_n] stays
 *   pending — editing must not be a way around the accept gate.
 */
export function applyEdit(line, newText, editedSource, now = new Date()) {
  return {
    ...line,
    source: line.source.endsWith('_added') ? line.source : editedSource,
    edited_from: line.edited_from ?? (line.source === 'ai_generated' ? line.text : undefined),
    text: newText,
    status: hasBlockingMarker(newText) ? 'pending' : 'accepted',
    ts: now.toISOString(),
  };
}
