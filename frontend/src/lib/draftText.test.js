import { describe, expect, it } from 'vitest';
import {
  RISK_CITATION,
  RISK_LEGAL,
  RISK_TRANSITIONAL,
  applyEdit,
  classifyRisk,
  hasBlockingMarker,
  isAcceptBlocked,
  splitIntoLines,
} from './draftText.js';

const texts = (s) => splitIntoLines(s).map((l) => l.text);

describe('splitIntoLines', () => {
  it('splits zh-TW sentences with no space after 。！？', () => {
    expect(
      texts('申請人認為引證1未揭示特徵A。故請求項1具進步性！另請參照[GROUNDED_REF_1]。')
    ).toEqual(['申請人認為引證1未揭示特徵A。', '故請求項1具進步性！', '另請參照[GROUNDED_REF_1]。']);
  });

  it('leaves a closing quote or bracket with the sentence it closes', () => {
    expect(texts('修正前：「以暫停充電。」 修正後：「其中該備援車位充電。」【三、修正依據】見說明書（第3頁。）另查。')).toEqual([
      '修正前：「以暫停充電。」',
      '修正後：「其中該備援車位充電。」',
      '【三、修正依據】見說明書（第3頁。）',
      '另查。',
    ]);
    // It used to leave a lone 」 behind as a sentence of its own.
    expect(texts('「以暫停充電。」')).toEqual(['「以暫停充電。」']);
  });

  it('does not split on legal abbreviations', () => {
    expect(
      texts(
        'Claim 1 is rejected under 35 U.S.C. § 103. See Patent No. [GROUNDED_REF_1] and Fig. 2 thereof. Applicant disagrees!'
      )
    ).toEqual([
      'Claim 1 is rejected under 35 U.S.C. § 103.',
      'See Patent No. [GROUNDED_REF_1] and Fig. 2 thereof.',
      'Applicant disagrees!',
    ]);
  });

  it('keeps a pinpoint cite and a case name in one sentence', () => {
    const cite = 'Reference 2 teaches away (col. 4, ll. 12-18; see also pp. 3-4).';
    expect(texts(`${cite} In re Smith v. Jones, vol. 3 agrees.`)).toEqual([
      cite,
      'In re Smith v. Jones, vol. 3 agrees.',
    ]);
  });

  it('keeps a period without trailing whitespace inside a token', () => {
    expect(texts('version 1.2 is fine')).toEqual(['version 1.2 is fine']);
  });

  it('returns [] for empty input and seeds pending AI segments', () => {
    expect(splitIntoLines('')).toEqual([]);
    expect(splitIntoLines(null)).toEqual([]);
    const [first] = splitIntoLines('一句。');
    expect(first).toMatchObject({ segment_id: 'seg-0', source: 'ai_generated', status: 'pending' });
  });
});

describe('CITATION_REMOVED gates', () => {
  const ai = {
    segment_id: 's',
    text: 'X [CITATION_REMOVED] Y.',
    source: 'ai_generated',
    status: 'pending',
  };

  it('blocks accepting a line that still carries the marker', () => {
    expect(isAcceptBlocked(ai)).toBe(true);
    expect(isAcceptBlocked({ ...ai, text: 'clean.' })).toBe(false);
  });

  it('an edit that keeps the marker stays pending (no bypass)', () => {
    expect(applyEdit(ai, 'X [CITATION_REMOVED] rewritten.', 'attorney_edited').status).toBe(
      'pending'
    );
  });

  it('an edit that removes the marker is accepted and keeps provenance', () => {
    const edited = applyEdit(ai, 'X rewritten.', 'attorney_edited', new Date('2026-01-01T00:00:00Z'));
    expect(edited).toMatchObject({
      status: 'accepted',
      source: 'attorney_edited',
      edited_from: 'X [CITATION_REMOVED] Y.',
      ts: '2026-01-01T00:00:00.000Z',
    });
  });

  it('re-editing an added line keeps the *_added source', () => {
    const added = { segment_id: 'a', text: 'mine.', source: 'paralegal_added', status: 'accepted' };
    expect(applyEdit(added, 'mine v2.', 'attorney_edited').source).toBe('paralegal_added');
  });
});

describe('hasBlockingMarker (Q14/Q17)', () => {
  it('blocks CITATION_REMOVED and UNSUPPORTED_REF_n, not GROUNDED_REF_n', () => {
    expect(hasBlockingMarker('x [CITATION_REMOVED] y')).toBe(true);
    expect(hasBlockingMarker('x [UNSUPPORTED_REF_12] y')).toBe(true);
    expect(hasBlockingMarker('x [GROUNDED_REF_1] y')).toBe(false);
    expect(hasBlockingMarker('x [UNSUPPORTED_REF_] y')).toBe(false);
  });
  it('isAcceptBlocked / applyEdit honour the unsupported marker', () => {
    const line = { text: '句子[UNSUPPORTED_REF_2]。', source: 'ai_generated', status: 'pending' };
    expect(isAcceptBlocked(line)).toBe(true);
    expect(applyEdit(line, '仍有[UNSUPPORTED_REF_2]。', 'attorney_edited').status).toBe('pending');
    expect(applyEdit(line, '已改寫。', 'attorney_edited').status).toBe('accepted');
  });
});

describe('classifyRisk (UX item 3)', () => {
  it('citation markers are authoritative and outrank everything', () => {
    expect(classifyRisk('如[GROUNDED_REF_1]所示，依專利法第26條。')).toBe(RISK_CITATION);
    expect(classifyRisk('如[UNSUPPORTED_REF_2]所示。')).toBe(RISK_CITATION);
    expect(classifyRisk('原引用遭移除 [CITATION_REMOVED]。')).toBe(RISK_CITATION);
  });

  it('statute-shaped sentences across jurisdictions classify as legal', () => {
    expect(classifyRisk('依專利法第26條第2項，請求項應明確記載。')).toBe(RISK_LEGAL);
    expect(classifyRisk('Rejected under 35 U.S.C. § 103 as obvious.')).toBe(RISK_LEGAL);
    expect(classifyRisk('See 37 C.F.R. 1.111 for the reply rules.')).toBe(RISK_LEGAL);
    expect(classifyRisk('This violates Art. 123(2) EPC as filed.')).toBe(RISK_LEGAL);
    expect(classifyRisk('特許法第36条の規定により。')).toBe(RISK_LEGAL);
    expect(classifyRisk('根据专利法第22条的规定。')).toBe(RISK_LEGAL);
    // Review fixes: the real 著 (U+8457, both TW and simplified forms), the
    // EP Rule-with-paragraph form, and the bare-§ US/TIPO shorthand.
    expect(classifyRisk('引用符合著作權法第65條合理使用。')).toBe(RISK_LEGAL);
    expect(classifyRisk('根据著作权法第24条的规定。')).toBe(RISK_LEGAL);
    expect(classifyRisk('The amendment complies with Rule 137(5) EPC.')).toBe(RISK_LEGAL);
    expect(classifyRisk('Rejected under § 103 as obvious.')).toBe(RISK_LEGAL);
  });

  it('whitelisted statute strings from grounded_citations catch regex misses', () => {
    expect(classifyRisk('依審查基準之揭露要件判斷。', ['審查基準'])).toBe(RISK_LEGAL);
  });

  it('a bare grounded patent number is a prior-art cite, NOT a statute', () => {
    expect(classifyRisk('前案 US7654321 已揭露該特徵。', ['US7654321'])).toBe(RISK_CITATION);
    expect(classifyRisk('另見 TW209900000 之說明。', ['TW209900000', '專利法第26條'])).toBe(RISK_CITATION);
  });

  it('recognises the punctuated patent shapes the backend extractor keeps', () => {
    // oa_analyzer keeps these verbatim in grounded_citations (hyphens, the
    // KR 2-digit prefix, the CN ".1" check digit, the US long form).
    expect(classifyRisk('引証例は JP 2019-123456 に記載。', ['JP 2019-123456'])).toBe(RISK_CITATION);
    expect(classifyRisk('선행문헌 KR 10-2020-1234567 참조。', ['KR 10-2020-1234567'])).toBe(RISK_CITATION);
    expect(classifyRisk('对比文件 CN 201910123456.1 已公开。', ['CN 201910123456.1'])).toBe(RISK_CITATION);
    expect(classifyRisk('See U.S. Pat. No. 7,654,321 at col. 3.', ['U.S. Pat. No. 7,654,321'])).toBe(
      RISK_CITATION
    );
  });

  it('plain prose is transitional; ref tokens inside grounded_citations are ignored', () => {
    expect(classifyRisk('承上所述，就該差異技術特徵而言。', ['[GROUNDED_REF_1]'])).toBe(RISK_TRANSITIONAL);
    expect(classifyRisk('')).toBe(RISK_TRANSITIONAL);
    expect(classifyRisk('綜上，敬請審查委員明察。')).toBe(RISK_TRANSITIONAL);
  });
});
