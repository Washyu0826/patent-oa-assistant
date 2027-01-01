import { describe, expect, it } from 'vitest';
import { aggregateAlignmentByRef, segmentsWithMarks, sharedTerms, tokenize } from './evidenceAlign.js';

describe('tokenize', () => {
  it('extracts ASCII words (≥3 chars, no stopwords) and CJK bigrams', () => {
    const tokens = tokenize('The copper microchannel 散熱結構 is non-uniform');
    expect(tokens).toContain('copper');
    expect(tokens).toContain('microchannel');
    expect(tokens).toContain('non-uniform');
    expect(tokens).toContain('散熱');
    expect(tokens).toContain('熱結');
    expect(tokens).toContain('結構');
    expect(tokens).not.toContain('the');
    expect(tokens).not.toContain('is');
  });

  it('strips citation markers before tokenizing', () => {
    const tokens = tokenize('依據〔前案〕[GROUNDED_REF_1]之揭露 [CITATION_REMOVED]');
    expect(tokens).not.toContain('grounded');
    expect(tokens).not.toContain('ref');
    expect(tokens).not.toContain('citation');
  });

  it('handles empty input', () => {
    expect(tokenize('')).toEqual([]);
    expect(tokenize(null)).toEqual([]);
  });
});

describe('sharedTerms', () => {
  it('keeps only sentence terms that occur in the passage, mixed-script', () => {
    const terms = sharedTerms(
      '該微通道具非均勻截面且採 copper 材質 [GROUNDED_REF_1]',
      '一種具有非均勻截面之微通道散熱結構，其基板為 copper 材質'
    );
    expect(terms).toContain('copper');
    expect(terms).toContain('微通');
    expect(terms).toContain('截面');
    expect(terms).not.toContain('具非'); // not present in the passage
  });

  it('returns [] when either side is empty', () => {
    expect(sharedTerms('', 'abc')).toEqual([]);
    expect(sharedTerms('abc', '')).toEqual([]);
  });

  it('does not report an ASCII term that only occurs inside another word', () => {
    // "rate" occurs only inside "substrate"; "art" only inside "particular".
    const terms = sharedTerms('the etch rate of the art', 'a particular substrate layer');
    expect(terms).not.toContain('rate');
    expect(terms).not.toContain('art');
    expect(sharedTerms('etch rate', 'the etch rate is low')).toContain('rate');
  });
});

describe('segmentsWithMarks', () => {
  it('marks occurrences and merges overlapping ranges without nesting', () => {
    const segs = segmentsWithMarks('非均勻截面之微通道', ['均勻', '勻截', '微通']);
    // 均勻 + 勻截 overlap → one merged mark 均勻截
    expect(segs).toEqual([
      { text: '非', marked: false },
      { text: '均勻截', marked: true },
      { text: '面之', marked: false },
      { text: '微通', marked: true },
      { text: '道', marked: false },
    ]);
  });

  it('is case-insensitive for ASCII terms', () => {
    const segs = segmentsWithMarks('Copper plate', ['copper']);
    expect(segs[0]).toEqual({ text: 'Copper', marked: true });
  });

  it('returns one unmarked segment for no terms, no matches, or huge passages', () => {
    expect(segmentsWithMarks('abc', [])).toEqual([{ text: 'abc', marked: false }]);
    expect(segmentsWithMarks('abc', ['zzz'])).toEqual([{ text: 'abc', marked: false }]);
    const huge = 'x'.repeat(30000);
    expect(segmentsWithMarks(huge, ['xx'])).toEqual([{ text: huge, marked: false }]);
  });

  it('handles empty passage', () => {
    expect(segmentsWithMarks('', ['a'])).toEqual([]);
  });

  it('requires word boundaries for ASCII terms (no mid-word marks)', () => {
    expect(segmentsWithMarks('a particular substrate', ['rate', 'art'])).toEqual([
      { text: 'a particular substrate', marked: false },
    ]);
    expect(segmentsWithMarks('the etch rate', ['rate'])).toEqual([
      { text: 'the etch ', marked: false },
      { text: 'rate', marked: true },
    ]);
    // CJK bigrams keep substring semantics — no word delimiters to respect.
    expect(segmentsWithMarks('非均勻截面', ['均勻'])).toEqual([
      { text: '非', marked: false },
      { text: '均勻', marked: true },
      { text: '截面', marked: false },
    ]);
  });
});

describe('aggregateAlignmentByRef', () => {
  it('takes worst status, lowest lexical_support and the union of missing_terms', () => {
    const map = aggregateAlignmentByRef([
      { ref: '[GROUNDED_REF_1]', status: 'supported', lexical_support: 0.9, missing_terms: [] },
      { ref: '[GROUNDED_REF_1]', status: 'unsupported', lexical_support: 0.2, missing_terms: ['蝕刻'] },
      { ref: '[GROUNDED_REF_1]', status: 'supported', lexical_support: 0.7, missing_terms: ['深度'] },
      { ref: '[GROUNDED_REF_2]', status: 'unverifiable', lexical_support: null, missing_terms: [] },
    ]);
    expect(map['[GROUNDED_REF_1]'].status).toBe('unsupported');
    expect(map['[GROUNDED_REF_1]'].lexical_support).toBe(0.2);
    expect(map['[GROUNDED_REF_1]'].missing_terms.sort()).toEqual(['深度', '蝕刻']);
    expect(map['[GROUNDED_REF_2]'].status).toBe('unverifiable');
    expect(map['[GROUNDED_REF_2]'].lexical_support).toBeNull();
  });

  it('returns null for missing or empty alignment (old cache payloads)', () => {
    expect(aggregateAlignmentByRef(undefined)).toBeNull();
    expect(aggregateAlignmentByRef([])).toBeNull();
  });
});
