import { describe, expect, it } from 'vitest';
import { buildAlignmentByRef, methodForRef, methodSummary } from './verifyMethod.js';

const row = (ref, status, reason) => ({ ref, status, reason, lexical_support: 0.5 });

describe('methodSummary', () => {
  it('counts supported rows by reason and unverifiable by status', () => {
    const draft = {
      alignment: [
        row('[GROUNDED_REF_1]', 'supported', 'lexical'),
        row('[GROUNDED_REF_2]', 'supported', 'semantic'),
        row('[GROUNDED_REF_3]', 'unverifiable', 'too_short'),
        row('[GROUNDED_REF_4]', 'unsupported', 'low_overlap'),
      ],
      grounded_citations: ['[GROUNDED_REF_1]', '[GROUNDED_REF_2]'],
    };
    const s = methodSummary(draft);
    expect(s.lexical).toBe(1);
    expect(s.semantic).toBe(1);
    expect(s.unverifiable).toBe(1);
    expect(s.statute).toBe(0);
    expect(s.patent).toBe(0);
    expect(s.hasAlignment).toBe(true);
  });

  it('splits non-ref grounded citations into statutes and patent numbers', () => {
    const draft = {
      alignment: [],
      grounded_citations: [
        '[GROUNDED_REF_1]',
        '專利法第26條第2項',
        '35 U.S.C. § 103',
        'Art. 56 EPC',
        'US7654321', // direct patent-number match is NOT a statute
        'TW209900000',
      ],
    };
    const s = methodSummary(draft);
    expect(s.statute).toBe(3);
    expect(s.patent).toBe(2);
    expect(s.hasAlignment).toBe(false);
    expect(s.groundedCount).toBe(6);
    expect(s.refTokenCount).toBe(1);
  });

  it('bare "§ 103" is a whitelisted statute, never a patent chip; punctuated patent shapes count as patent; unknowns get no chip', () => {
    const s = methodSummary({
      alignment: [],
      grounded_citations: [
        '§ 103', // extracted standalone from "35 U.S.C. § 103" — statute
        '§ 1.111', // from a C.F.R. cite — statute
        'U.S. Pat. No. 7,654,321',
        'KR 10-2020-1234567',
        'CN 201910123456.1',
        'something unrecognisable', // never claim a check we cannot name
      ],
    });
    expect(s.statute).toBe(2);
    expect(s.patent).toBe(3);
    expect(s.statute + s.patent).toBe(5); // the unknown string got no chip
  });

  it('handles missing fields (old cache payloads) without throwing', () => {
    expect(methodSummary({})).toMatchObject({
      lexical: 0,
      semantic: 0,
      unverifiable: 0,
      statute: 0,
      patent: 0,
      hasAlignment: false,
      groundedCount: 0,
    });
    expect(methodSummary(null).groundedCount).toBe(0);
  });
});

describe('methodForRef', () => {
  it('returns the most conservative method across duplicate rows', () => {
    const alignment = [
      row('[GROUNDED_REF_1]', 'supported', 'lexical'),
      row('[GROUNDED_REF_1]', 'supported', 'semantic'),
      row('[GROUNDED_REF_2]', 'supported', 'lexical'),
      row('[GROUNDED_REF_2]', 'unverifiable', 'cross_script'),
    ];
    expect(methodForRef(alignment, '[GROUNDED_REF_1]')).toBe('semantic');
    expect(methodForRef(alignment, '[GROUNDED_REF_2]')).toBe('unverifiable');
  });

  it('returns null for an unknown ref or missing alignment', () => {
    expect(methodForRef([], '[GROUNDED_REF_9]')).toBeNull();
    expect(methodForRef(undefined, '[GROUNDED_REF_9]')).toBeNull();
  });
});

describe('buildAlignmentByRef', () => {
  it('builds a conservative map keyed by the full ref token', () => {
    const map = buildAlignmentByRef([
      row('[GROUNDED_REF_1]', 'supported', 'lexical'),
      row('[GROUNDED_REF_1]', 'unverifiable', 'too_short'),
      row('[GROUNDED_REF_2]', 'supported', 'semantic'),
    ]);
    expect(map['[GROUNDED_REF_1]']).toBe('unverifiable');
    expect(map['[GROUNDED_REF_2]']).toBe('semantic');
  });

  it('returns null when there are no rows (membership fallback)', () => {
    expect(buildAlignmentByRef([])).toBeNull();
    expect(buildAlignmentByRef(undefined)).toBeNull();
  });
});
