// Pure logic for the evidence-alignment panel (UX_IMPROVEMENT_SPECS item 1):
// shared-term highlighting between a draft sentence and a source passage, and
// per-ref aggregation of the backend's sentence-alignment rows.
//
// The highlight is LEXICAL overlap only — a deterministic statistic in the
// same honesty framing as the element table's 字詞覆蓋 %, never a semantic or
// model-confidence claim (the UI copy says so). No DOM here: unit-tested in
// evidenceAlign.test.js.

// Defensive cap: RetrievalHit.text is only bounded at 5 MB server-side. Past
// this length we skip marking entirely rather than scan a huge passage.
const MAX_PASSAGE_LEN = 20000;

const MARKER_RE = /\[(?:GROUNDED_REF|UNSUPPORTED_REF)_\d+\]|\[CITATION_REMOVED\]/g;
const ASCII_TOKEN_RE = /[a-z0-9][a-z0-9-]{2,}/g;
const CJK_RUN_RE = /[㐀-鿿豈-﫿]+/g;

// Frequent English function words that would mark noise, not evidence.
const STOPWORDS = new Set([
  'the', 'and', 'for', 'with', 'that', 'this', 'are', 'was', 'has', 'have',
  'its', 'their', 'which', 'from', 'into', 'over', 'under', 'been', 'being',
  'will', 'would', 'can', 'may', 'shall', 'not', 'one', 'any', 'each', 'such',
  'said', 'wherein', 'thereof', 'therein', 'comprising', 'according',
]);

/**
 * Tokenize for overlap matching: lowercased ASCII words (≥3 chars, minus
 * stopwords) plus CJK bigrams. Citation markers are stripped first.
 */
export function tokenize(text) {
  if (!text) return [];
  const clean = String(text).replace(MARKER_RE, ' ').toLowerCase();
  const tokens = new Set();
  for (const m of clean.match(ASCII_TOKEN_RE) || []) {
    if (!STOPWORDS.has(m)) tokens.add(m);
  }
  for (const run of clean.match(CJK_RUN_RE) || []) {
    for (let i = 0; i + 1 < run.length; i++) tokens.add(run.slice(i, i + 2));
  }
  return [...tokens];
}

// ASCII terms must match whole words: bare indexOf would mark "rate" inside
// "substrate" or "art" inside "particular" — visibly false "shared terms".
// CJK bigrams have no word delimiters, so substring matching stays right.
const ASCII_TERM_RE = /^[a-z0-9][a-z0-9-]*$/;
const WORD_CHAR_RE = /[a-z0-9]/;

/** Yields [start, end) for every valid occurrence of `term` in `hay`. */
function* termMatches(hay, term) {
  const needsBoundary = ASCII_TERM_RE.test(term);
  let from = 0;
  let at;
  while ((at = hay.indexOf(term, from)) !== -1) {
    const end = at + term.length;
    const bounded =
      !needsBoundary ||
      ((at === 0 || !WORD_CHAR_RE.test(hay[at - 1])) &&
        (end === hay.length || !WORD_CHAR_RE.test(hay[end])));
    if (bounded) yield [at, end];
    from = at + 1;
  }
}

/** The draft sentence's tokens that also occur in the passage. */
export function sharedTerms(sentenceText, passage) {
  if (!sentenceText || !passage) return [];
  const hay = String(passage).toLowerCase();
  return tokenize(sentenceText).filter((term) => !termMatches(hay, term).next().done);
}

/**
 * Split a passage into [{text, marked}] segments, marking every occurrence of
 * every term (case-insensitive, overlaps merged — never nested marks).
 */
export function segmentsWithMarks(passage, terms) {
  if (!passage) return [];
  const text = String(passage);
  if (!terms?.length || text.length > MAX_PASSAGE_LEN) return [{ text, marked: false }];
  const hay = text.toLowerCase();

  // Collect match ranges, then merge overlapping/adjacent ones.
  const ranges = [];
  for (const term of terms) {
    if (!term) continue;
    for (const range of termMatches(hay, term)) ranges.push(range);
  }
  if (!ranges.length) return [{ text, marked: false }];
  ranges.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const merged = [ranges[0].slice()];
  for (const [s, e] of ranges.slice(1)) {
    const last = merged[merged.length - 1];
    if (s <= last[1]) last[1] = Math.max(last[1], e);
    else merged.push([s, e]);
  }

  const out = [];
  let pos = 0;
  for (const [s, e] of merged) {
    if (s > pos) out.push({ text: text.slice(pos, s), marked: false });
    out.push({ text: text.slice(s, e), marked: true });
    pos = e;
  }
  if (pos < text.length) out.push({ text: text.slice(pos), marked: false });
  return out;
}

// Worst first: a ref cited by several sentences keeps its worst outcome.
const STATUS_ORDER = ['unsupported', 'unverifiable', 'supported'];

/**
 * Aggregate the backend's alignment rows (one per ref occurrence per sentence,
 * NOT unique per ref) into one conservative entry per "[GROUNDED_REF_n]"
 * token: worst status, lowest lexical_support, union of missing_terms.
 * Returns null when there are no rows (old cache payloads → no badges).
 */
export function aggregateAlignmentByRef(alignment) {
  if (!Array.isArray(alignment) || alignment.length === 0) return null;
  const map = {};
  for (const row of alignment) {
    if (typeof row?.ref !== 'string' || !STATUS_ORDER.includes(row.status)) continue;
    const prev = map[row.ref];
    const lex = Number.isFinite(row.lexical_support) ? row.lexical_support : null;
    const missing = Array.isArray(row.missing_terms) ? row.missing_terms : [];
    if (!prev) {
      map[row.ref] = { status: row.status, lexical_support: lex, missing_terms: [...new Set(missing)] };
      continue;
    }
    if (STATUS_ORDER.indexOf(row.status) < STATUS_ORDER.indexOf(prev.status)) prev.status = row.status;
    if (lex !== null && (prev.lexical_support === null || lex < prev.lexical_support)) prev.lexical_support = lex;
    prev.missing_terms = [...new Set([...prev.missing_terms, ...missing])];
  }
  return Object.keys(map).length ? map : null;
}
