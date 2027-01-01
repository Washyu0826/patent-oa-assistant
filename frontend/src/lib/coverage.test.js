import { describe, expect, it } from 'vitest';
import { buildCoverageRows, coverageTone } from './coverage.js';

const rejections = [
  { rejection_id: 'rej-1', rejection_type: '103', affected_claims: [1, 2] },
  { rejection_id: 'rej-2', rejection_type: '102', affected_claims: [4] },
  { rejection_id: 'rej-3', rejection_type: '112', affected_claims: [6] },
];

describe('buildCoverageRows', () => {
  it('maps answered/unanswered with the quarantine reason from blocked_reason', () => {
    const rows = buildCoverageRows(
      { total: 3, answered: 2, unanswered_ids: ['rej-3'] },
      rejections,
      [
        { rejection_id: 'rej-1' },
        { rejection_id: 'rej-2' },
        { rejection_id: 'rej-3', blocked_reason: 'prompt_injection' },
      ]
    );
    expect(rows).toHaveLength(3);
    expect(rows[0]).toMatchObject({ rejectionId: 'rej-1', ordinal: 1, state: 'answered', reason: null });
    expect(rows[2]).toMatchObject({ state: 'unanswered', reason: 'quarantine', canJump: true });
  });

  it('acks turn unanswered into acknowledged (never answered)', () => {
    const rows = buildCoverageRows(
      { total: 3, answered: 2, unanswered_ids: ['rej-3'] },
      rejections,
      [{ rejection_id: 'rej-1' }, { rejection_id: 'rej-2' }, { rejection_id: 'rej-3' }],
      { 'rej-3': true }
    );
    expect(rows[2].state).toBe('acknowledged');
    expect(coverageTone(rows)).toBe('warning'); // amber, never green
  });

  it('treats a rejection with no draft at all as unanswered even when the id list missed it', () => {
    const rows = buildCoverageRows(
      { total: 3, answered: 3, unanswered_ids: [] },
      rejections,
      [{ rejection_id: 'rej-1' }, { rejection_id: 'rej-2' }]
    );
    expect(rows[2]).toMatchObject({ state: 'unanswered', reason: 'no_draft' });
  });

  it('degrades an unknown unanswered id to a raw row without navigation', () => {
    const rows = buildCoverageRows(
      { total: 4, answered: 3, unanswered_ids: ['rej-9'] },
      rejections,
      rejections.map((r) => ({ rejection_id: r.rejection_id }))
    );
    const raw = rows.find((r) => r.rejectionId === 'rej-9');
    expect(raw).toMatchObject({ ordinal: null, canJump: false, state: 'unanswered' });
  });

  it('returns [] without coverage or with total 0 (old cache payloads)', () => {
    expect(buildCoverageRows(null, rejections, [])).toEqual([]);
    expect(buildCoverageRows({ total: 0 }, rejections, [])).toEqual([]);
  });
});

describe('coverageTone', () => {
  it('is success only when every row is answered', () => {
    expect(coverageTone([{ state: 'answered' }])).toBe('success');
    expect(coverageTone([{ state: 'answered' }, { state: 'unanswered' }])).toBe('danger');
  });
});
