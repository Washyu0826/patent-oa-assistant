// Pure logic for the coverage navigation panel (UX_IMPROVEMENT_SPECS item 4):
// one row per rejection with its answered/unanswered state. Presentation-only
// upgrade of the backend's rejection_coverage — no new analysis here.

/**
 * @param {object|null} coverage   result.rejection_coverage ({total, answered, unanswered_ids})
 * @param {Array}  rejections      result.oa.rejections
 * @param {Array}  drafts          result.drafts
 * @param {object} acks            {rejectionId: true} — UI-only "刻意不回應" notes
 * @returns rows: {rejectionId, ordinal, rejectionType, claims, state, reason, canJump}
 *   state:  'answered' | 'unanswered' | 'acknowledged'
 *   reason: null | 'quarantine' | 'no_draft' (only for unanswered/acknowledged)
 */
export function buildCoverageRows(coverage, rejections, drafts, acks = {}) {
  if (!coverage || !(coverage.total > 0)) return [];
  const unanswered = new Set(coverage.unanswered_ids || []);
  const draftsById = new Map((drafts || []).map((d) => [d.rejection_id, d]));
  const rows = (rejections || []).map((r, i) => {
    const d = draftsById.get(r.rejection_id);
    // Defensive: the orchestrator computes unanswered_ids over DRAFTS; a
    // rejection with no draft at all must still read as unanswered even if
    // the id list missed it (the saga normally guarantees one draft each).
    const isUnanswered = unanswered.has(r.rejection_id) || !d;
    return {
      rejectionId: r.rejection_id,
      ordinal: i + 1,
      rejectionType: r.rejection_type,
      claims: r.affected_claims || [],
      state: isUnanswered ? (acks[r.rejection_id] ? 'acknowledged' : 'unanswered') : 'answered',
      reason: isUnanswered ? (d?.blocked_reason === 'prompt_injection' ? 'quarantine' : 'no_draft') : null,
      canJump: true,
    };
  });
  // An unanswered id that matches no rejection (inconsistent payload):
  // degrade to a raw-id row without navigation — never crash, never hide.
  const known = new Set((rejections || []).map((r) => r.rejection_id));
  for (const id of unanswered) {
    if (known.has(id)) continue;
    rows.push({
      rejectionId: id,
      ordinal: null,
      rejectionType: null,
      claims: [],
      state: acks[id] ? 'acknowledged' : 'unanswered',
      reason: 'no_draft',
      canJump: false,
    });
  }
  return rows;
}

/** Headline tone for the panel: danger > warning (all missing acked) > success. */
export function coverageTone(rows) {
  if (rows.some((r) => r.state === 'unanswered')) return 'danger';
  if (rows.some((r) => r.state === 'acknowledged')) return 'warning';
  return 'success';
}
