// Pure logic for the "核對方式" (checks-performed) chips that replace the
// uncalibrated verifier-confidence display (UX_IMPROVEMENT_SPECS item 2).
//
// The UI must say what the system CHECKED (behaviour), never how sure the
// model feels: miscalibrated numeric confidence impairs appropriate reliance
// and users cannot detect the miscalibration (arXiv 2402.07632). The numbers
// themselves stay untouched in the API response and audit log.
//
// Mapping, from existing response fields only:
//   lexical      alignment row  status='supported'   reason='lexical'
//   semantic     alignment row  status='supported'   reason='semantic'
//   unverifiable alignment row  status='unverifiable' (too_short/cross_script)
//   statute      grounded_citations entry, statute-shaped (whitelist check)
//   patent       grounded_citations entry, direct patent-number match
//   membership   fallback when no alignment rows exist but citations passed
//
// Alignment rows are keyed by the full "[GROUNDED_REF_n]" token and are NOT
// unique per ref (one row per occurrence per sentence) — aggregation always
// takes the most conservative row. Never map by sentence_index: the backend
// sentence splitter and the SPA's splitIntoLines are not guaranteed to agree.

import { STATUTE_RE, isPatentNumberCitation } from './draftText.js';

export const GROUNDED_REF_RE = /^\[GROUNDED_REF_\d+\]$/;

// Most conservative first. methodForRef picks the worst row for a ref.
const METHOD_ORDER = ['unverifiable', 'semantic', 'lexical'];

function rowMethod(row) {
  if (!row) return null;
  if (row.status === 'unverifiable') return 'unverifiable';
  if (row.status === 'supported') return row.reason === 'semantic' ? 'semantic' : 'lexical';
  return null; // unsupported rows surface as [UNSUPPORTED_REF_n] pills, not chips
}

/**
 * Count how each citation was checked, for the banner chips.
 * Returns { lexical, semantic, unverifiable, statute, patent, hasAlignment,
 *           groundedCount, refTokenCount }.
 */
export function methodSummary(draft) {
  const rows = Array.isArray(draft?.alignment) ? draft.alignment : [];
  const grounded = Array.isArray(draft?.grounded_citations) ? draft.grounded_citations : [];
  const counts = { lexical: 0, semantic: 0, unverifiable: 0, statute: 0, patent: 0 };
  let refTokenCount = 0;
  for (const row of rows) {
    const m = rowMethod(row);
    if (m) counts[m] += 1;
  }
  for (const c of grounded) {
    if (typeof c !== 'string') continue;
    if (GROUNDED_REF_RE.test(c)) {
      refTokenCount += 1;
      continue;
    }
    // Statute shapes first (incl. bare "§ 103" — a whitelisted statute, which
    // the backend also extracts standalone from "35 U.S.C. § 103"); then the
    // patent-number shapes the extractor produces. A string that is neither
    // gets NO chip: never claim a check we cannot name.
    if (STATUTE_RE.test(c)) counts.statute += 1;
    else if (isPatentNumberCitation(c)) counts.patent += 1;
  }
  return {
    ...counts,
    hasAlignment: rows.length > 0,
    groundedCount: grounded.length,
    refTokenCount,
  };
}

/**
 * The check method for ONE grounded ref token ("[GROUNDED_REF_n]"), for the
 * citation-pill popover. Multiple rows can exist for one ref (one per
 * occurrence); the most conservative wins: unverifiable > semantic > lexical.
 * Returns null when no alignment row covers the ref (caller shows the
 * membership copy).
 */
export function methodForRef(alignment, refToken) {
  if (!Array.isArray(alignment)) return null;
  let best = null;
  for (const row of alignment) {
    if (row?.ref !== refToken) continue;
    const m = rowMethod(row);
    if (!m) continue;
    if (best === null || METHOD_ORDER.indexOf(m) < METHOD_ORDER.indexOf(best)) best = m;
  }
  return best;
}

/** Map of ref token → method, built once per draft for the pill popovers. */
export function buildAlignmentByRef(alignment) {
  if (!Array.isArray(alignment) || alignment.length === 0) return null;
  const map = {};
  for (const row of alignment) {
    if (typeof row?.ref !== 'string') continue;
    const m = rowMethod(row);
    if (!m) continue;
    const prev = map[row.ref];
    if (prev == null || METHOD_ORDER.indexOf(m) < METHOD_ORDER.indexOf(prev)) map[row.ref] = m;
  }
  return map;
}
