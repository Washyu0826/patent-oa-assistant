import { describe, expect, it } from 'vitest';

import {
  applicationNumber,
  buildHandoffSummary,
  buildReplySkeleton,
  claimRanges,
  deadlineSteps,
  documentsCompared,
  endsOnSaturday,
  inOriginalWords,
  inventionTitle,
  isDemoModel,
  locatePassage,
  markSpans,
  modelName,
  nextDay,
  noticeFacts,
  objectionCards,
  periodMonths,
  publications,
  questionsToAsk,
  unwrapped,
} from './letter.js';
import { LONG_SAMPLE_NOTICE, SAMPLE_NOTICE, SAMPLE_SERVICE_DATE, sampleLetter } from './letterSample.js';

const EXPLANATION = {
  notice_type: 'office_action',
  challenged_claims: [1, 2, 4],
  unchallenged_claims: [3, 5],
  objections: [
    {
      claims: [1, 2],
      laws: ['專利法第22條第2項'],
      grounds: ['inventive_step'],
      text: '(二) 本案請求項 1、2 有不符專利法第 22 條第 2 項之情形。依引證一及引證二之組合即可輕易完成請求項 1、2 之發明，不具進步性。',
    },
    {
      claims: [4],
      laws: ['專利法第26條第2項'],
      grounds: ['clarity'],
      text: '(三) 本案請求項 4 有不符專利法第 26 條第 2 項之情形。',
    },
  ],
  asked: 2,
  issues: [
    {
      claims: [1, 2],
      plain: '…',
      quote: '依引證一及引證二之組合即可輕易完成請求項 1、2 之發明，不具進步性。',
      law: '專利法第22條第2項',
      ground: 'inventive_step',
      objection: 0,
    },
    {
      claims: [4],
      plain: '…',
      quote: '本案請求項 4 有不符專利法第 26 條第 2 項之情形。',
      law: '專利法第26條第2項',
      ground: 'clarity',
      objection: 1,
    },
  ],
  removed: [],
  uncovered: [],
};

// What the examiner says about two features, and the sentence that says neither.
const COMPARED_LETTER = `(二) 請求項 1、2 不具進步性：
1. 引證一（TW209960021）第 0018 段已揭露凸輪，並未揭露扭力彈簧。
2. 引證二（TW209960034）第 0021 段則揭露扭力彈簧。
3. 握把之角度為所屬領域之簡單變更。
4. 引證一亦未揭露止滑紋。
5. 兩者屬相同技術領域，有動機結合引證一及引證二。`;
const line = (n) => COMPARED_LETTER.split('\n')[n].replace(/^\d\. /, '');
// As the server sends it: half-width commas.
const sent = (n) => line(n).replaceAll('，', ',');
const COMPARED_EXPLANATION = {
  notice_type: 'office_action',
  objections: [
    {
      claims: [1, 2],
      laws: ['專利法第22條第2項'],
      grounds: ['inventive_step'],
      text: COMPARED_LETTER.replaceAll('，', ','),
      combined: [1, 2],
      why_combined: [sent(5)],
      reason_gap: 'field',
    },
  ],
  asked: 1,
  issues: [],
  uncovered: [],
  tables: [
    {
      objection: 0,
      claims: [1],
      documents: [],
      asked: true,
      rows: [
        { feature: '凸輪', said: [{ document: 1, has: true, quote: sent(1), where: '第 0018 段' }] },
        {
          feature: '扭力彈簧',
          said: [
            { document: 1, has: false, quote: sent(1), where: null },
            { document: 2, has: true, quote: sent(2), where: '第 0021 段' },
          ],
        },
      ],
      unlisted: [{ document: 1, has: false, quote: sent(4), where: null }],
      refused: 0,
    },
    {
      objection: 0,
      claims: [2],
      documents: [],
      asked: true,
      rows: [{ feature: '握把之角度', said: [{ document: 0, has: true, quote: sent(3), where: null }] }],
      unlisted: [],
      refused: 0,
    },
  ],
};

describe('locatePassage', () => {
  it('maps a match back to the original characters', () => {
    const [a, b] = locatePassage(SAMPLE_NOTICE, '請求項4記載『該定位銷』');
    expect(SAMPLE_NOTICE.slice(a, b)).toBe('請求項 4 記載「該定位銷」');
  });

  it('matches across a line break inserted by PDF extraction', () => {
    const [a, b] = locatePassage('請於文到次日起 2 個月內提出申\n復說明', '2個月內提出申復說明');
    expect('請於文到次日起 2 個月內提出申\n復說明'.slice(a, b)).toBe('2 個月內提出申\n復說明');
  });

  it('returns null for a passage that is not in the letter', () => {
    expect(locatePassage(SAMPLE_NOTICE, '依最高行政法院 999 年度判字第 9999 號判決')).toBeNull();
    expect(locatePassage(SAMPLE_NOTICE, '')).toBeNull();
    expect(locatePassage('', '任何內容都沒有')).toBeNull();
  });
});

describe('markSpans', () => {
  it('splits the letter without losing a character', () => {
    const at = (p) => locatePassage(SAMPLE_NOTICE, p);
    const runs = markSpans(SAMPLE_NOTICE, [
      at('請求項 4 記載「該定位銷」'),
      at('不存在的一句話'),
      at('請於文到次日起 2 個月內提出申復說明或修正。'),
    ]);
    expect(runs.map((r) => r.text).join('')).toBe(SAMPLE_NOTICE);
    expect(runs.filter((r) => r.index >= 0).map((r) => r.index)).toEqual([2, 0]);
  });

  it('keeps the first of two overlapping spans', () => {
    expect(markSpans('甲乙丙丁戊己庚辛', [[0, 5], [3, 8], null])).toEqual([
      { text: '甲乙丙丁戊', index: 0 },
      { text: '己庚辛', index: -1 },
    ]);
  });

  it('shows the passage asked for whole, whatever is marked in it already', () => {
    const runs = markSpans('甲乙丙丁戊己庚辛', [[2, 4]], [1, 6]);
    expect(runs.map((r) => r.text).join('')).toBe('甲乙丙丁戊己庚辛');
    expect(runs.filter((r) => r.focused)).toEqual([
      { text: '乙', index: -1, focused: true },
      { text: '丙丁', index: 0, focused: true },
      { text: '戊己', index: -1, focused: true },
    ]);
  });
});

describe('inOriginalWords', () => {
  // The office repeats itself word for word; the server's copy has half-width commas.
  const letter =
    '(二) 請求項 1 不符規定。為所屬技術領域者所能輕易完成，不具進步性。\n' +
    '(三) 請求項 5 不符規定。為所屬技術領域者所能輕易完成，不具進步性。\n';
  const same = '為所屬技術領域者所能輕易完成,不具進步性。';
  const [first, second] = letter.trim().split('\n');
  const ex = inOriginalWords(
    {
      objections: [first, second].map((p) => ({ claims: [], text: p.replaceAll('，', ',') })),
      issues: [
        { quote: same, objection: 1 },
        { quote: same, objection: 0 },
        { quote: '這句不在裡面', objection: 0 },
      ],
      period_quote: null,
    },
    letter
  );

  it('gives every passage in the characters of the letter', () => {
    expect(ex.objections.map((o) => o.text)).toEqual([first, second]);
    expect(ex.issues[0].quote).toBe('為所屬技術領域者所能輕易完成，不具進步性。');
    expect(ex.issues[2]).toMatchObject({ quote: '這句不在裡面', span: null });
  });

  it('finds a repeated sentence in its own objection', () => {
    const [inSecond, inFirst] = ex.issues;
    expect(inFirst.span[0]).toBeLessThan(letter.indexOf('(三)'));
    expect(inSecond.span[0]).toBeGreaterThan(letter.indexOf('(三)'));
  });

  it('does the same for the comparison and for the reason to combine', () => {
    const { tables, objections } = inOriginalWords(COMPARED_EXPLANATION, COMPARED_LETTER);
    const [first, second] = tables[0].rows[1].said;
    expect([first.quote, second.quote]).toEqual([line(1), line(2)]);
    expect(COMPARED_LETTER.slice(...first.span)).toBe(line(1));
    expect(tables[0].unlisted[0].quote).toBe(line(4));
    expect(objections[0].why_combined[0].quote).toBe(line(5));
  });
});

describe('objectionCards', () => {
  const states = (cards) => cards.map((c) => c.state);

  it('puts every sentence on the card of its objection', () => {
    const cards = objectionCards(EXPLANATION);
    expect(states(cards)).toEqual(['read', 'read']);
    expect(cards.map((c) => c.sentences.map((i) => i.index))).toEqual([[0], [1]]);
    expect(cards.every((c) => c.left === null)).toBe(true);
  });

  it('knows what is being read and what comes later', () => {
    const facts = { ...EXPLANATION, asked: 0, issues: [] };
    expect(states(objectionCards(facts, { reading: true }))).toEqual(['reading', 'waiting']);
    // Nothing is handed to the reader as "no explanation" while it may still come.
    expect(objectionCards(facts, { reading: true }).map((c) => c.left)).toEqual([null, null]);
  });

  it('reads nothing yet while other notices are ahead in the line', () => {
    const facts = { ...EXPLANATION, asked: 0, issues: [], ahead: 2 };
    expect(states(objectionCards(facts, { reading: true }))).toEqual(['waiting', 'waiting']);
  });

  it('hands over what was not reached when the answer breaks off', () => {
    const cards = objectionCards({ ...EXPLANATION, asked: 1, issues: EXPLANATION.issues.slice(0, 1) });
    expect(states(cards)).toEqual(['read', 'missed']);
    expect(cards.map((c) => c.left)).toEqual([null, []]);
  });

  it('says which claims are left without a sentence', () => {
    const cards = objectionCards({ ...EXPLANATION, uncovered: [{ objection: 0, claims: [2] }] });
    expect(cards.map((c) => c.left)).toEqual([[2], null]);
  });

  it('keeps a sentence about something the rules did not read', () => {
    const loose = { ...EXPLANATION.issues[0], objection: null };
    const cards = objectionCards({ objections: [], issues: [loose], uncovered: [] });
    expect(cards).toHaveLength(1);
    expect(cards[0]).toMatchObject({ claims: [1, 2], laws: ['專利法第 22 條第 2 項'], state: 'read', left: null });
  });

  it('is empty for an empty answer', () => {
    expect(objectionCards(undefined)).toEqual([]);
    expect(objectionCards({})).toEqual([]);
  });
});

describe("the examiner's comparison", () => {
  const [card] = objectionCards(COMPARED_EXPLANATION);

  it('says where a reply can start: a difference conceded, or no document shown', () => {
    const rows = card.tables.flatMap((t) => t.rows);
    expect(rows.map((r) => [r.feature, r.opens])).toEqual([
      ['凸輪', false],
      ['扭力彈簧', true],
      ['握把之角度', true],
    ]);
  });

  it('has a column for each document, and the one without a document comes last', () => {
    expect(documentsCompared(card.tables)).toEqual([1, 2, 0]);
    expect(documentsCompared([])).toEqual([]);
  });

  describe('a sentence of which nobody can say whether it means yes or no', () => {
    const doubtful = structuredClone(COMPARED_EXPLANATION);
    const [cam, spring] = doubtful.tables[0].rows;
    cam.said = [];
    cam.to_read = [{ document: 3, quote: sent(1) }];
    spring.to_read = [{ document: 0, quote: sent(3) }];
    const ex = inOriginalWords(doubtful, COMPARED_LETTER);
    const [one] = objectionCards(ex);

    it('is found in the letter like every other, and has its column', () => {
      const [cell] = one.tables[0].rows[0].to_read;
      expect(COMPARED_LETTER.slice(...cell.span)).toBe(cell.quote);
      expect(documentsCompared(one.tables)).toEqual([1, 2, 3, 0]);
    });

    it('is no concession to answer from, and nothing to ask the examiner about', () => {
      expect(one.tables[0].rows[0].opens).toBe(false);
      expect(questionsToAsk(ex).join()).not.toContain('引證 3');
    });

    it('never becomes a yes or a no in the draft', () => {
      const answers = { [one.tables[0].rows[0].key]: '我的凸輪是偏心的' };
      const text = buildReplySkeleton({ explanation: ex, noticeText: COMPARED_LETTER, deadlineIso: '2027-02-11', answers });
      expect(text).toContain('凸輪：引證 3 看原文');
      expect(text).toContain('扭力彈簧：引證 1 沒有；引證 2 有（第 0021 段）；沒附文件 看原文');
      expect(text).not.toMatch(/引證 3 (有|沒有)/);
      expect(text).toContain('我的凸輪是偏心的');
    });

    it('is a place to answer from where the examiner does name a difference', () => {
      const differing = structuredClone(doubtful);
      const [first, second] = differing.tables[0].rows;
      first.to_read[0].conceded = true;
      second.to_read[0].conceded = true;
      const read = inOriginalWords(differing, COMPARED_LETTER);
      expect(objectionCards(read)[0].tables[0].rows[0].opens).toBe(true);
      const text = buildReplySkeleton({ explanation: read, noticeText: COMPARED_LETTER, deadlineIso: '2027-02-11' });
      expect(text).toContain('凸輪：引證 3 有差別');
      expect(text).toMatch(/凸輪（引證 3 有差別）[\s\S]*?因為有它，我的發明多了什麼好處/);
      expect(text).toContain('沒附文件 看原文'); // which feature is common knowledge is not said
      expect(text).not.toMatch(/引證 3 (有(?!差別)|沒有)/);
    });
  });

  it('gives every place to write a name of its own', () => {
    const keys = [
      ...card.tables.flatMap((t) => [...t.rows, ...t.unlisted].map((x) => x.key)),
      card.together.key,
    ];
    expect(new Set(keys).size).toBe(keys.length);
  });

  it('speaks of a combination only where documents are put together', () => {
    expect(card.together).toMatchObject({ documents: [1, 2], gap: 'field' });
    const [alone] = objectionCards({
      ...COMPARED_EXPLANATION,
      objections: [{ ...COMPARED_EXPLANATION.objections[0], combined: [] }],
    });
    expect(alone.together).toBeNull();
    // An answer from before the comparison existed.
    expect(objectionCards(EXPLANATION)[0]).toMatchObject({ tables: [], together: null });
  });
});

describe('publications', () => {
  it.each([
    ['引證一（TW209960021）已揭露凸輪', { 1: 'TW209960021' }],
    ['引證十二：US20990123456「Clamp」', { 12: 'US20990123456' }],
    ['引證1：101年11月21日公告之我國第TW I377068 B號「夾具」', { 1: 'TW I377068 B' }],
    ['引證2係2010/05/11公告之第M381356號', { 2: 'M381356' }],
    ['引證３（ＪＰ２００９－１２３４５６Ａ）', { 3: 'JP2009-123456A' }],
    // Not its number, only a number further on.
    ['引證一已揭露凸輪，請參考 TW209960021', {}],
    ['引證一：2010年5月11日公開，已揭露凸輪', {}],
    // The letter contradicts itself: say nothing.
    ['引證一（TW209960021）…引證一（TW209960034）', {}],
    ['', {}],
  ])('%s', (text, found) => {
    expect(publications(text)).toEqual(found);
  });
});

describe('unwrapped', () => {
  it.each([
    ['依引證一及引證\n二之組合', '依引證一及引證二之組合'],
    ['理由如下：\n1.引證一揭露夾臂。\n  (2) 引證二揭露彈簧。', '理由如下：\n1.引證一揭露夾臂。\n(2) 引證二揭露彈簧。'],
    ['長度為\n3.5 公分', '長度為3.5 公分'],
    ['a sliding\nrail', 'a sliding rail'],
    ['\n\n 甲 \n\n 乙\n', '甲乙'],
  ])('%j → %j', (printed, shown) => expect(unwrapped(printed)).toBe(shown));
});

describe('claimRanges', () => {
  it.each([
    [[1, 2, 3, 5], '1–3、5'],
    [[4], '4'],
    [[2, 1], '1、2'],
    [[], ''],
    [undefined, ''],
  ])('%j → %s', (claims, text) => expect(claimRanges(claims)).toBe(text));
});

describe('deadlineSteps', () => {
  const base = {
    start_date: '2026-12-09',
    start_date_basis: 'service_date',
    period_applied: '2 months (stated in the notice)',
    period_last_day: '2027-02-09',
    statutory_deadline: '2027-02-11T23:59:00+08:00',
    rest_days_skipped: [
      { date: '2027-02-09', name: '春節補假' },
      { date: '2027-02-10', name: '春節補假' },
    ],
  };

  it('shows the holiday roll as its own step', () => {
    const steps = deadlineSteps(base);
    expect(steps.map((s) => [s.id, s.date])).toEqual([
      ['served', '2026-12-09'],
      ['first_day', '2026-12-10'],
      ['period', '2027-02-09'],
      ['rolled', '2027-02-11'],
    ]);
    expect(steps[2]).toMatchObject({ months: 2, stated: true, law: 'period' });
  });

  it('has no roll step when the last day is a working day', () => {
    // A holiday moves an appeal by another law than a reply.
    const law = (kind) => deadlineSteps(base, { kind }).at(-1).law;
    expect([law('office_action'), law('reexam_decision')]).toEqual(['rest_day', 'appeal_rest']);
    const steps = deadlineSteps({ ...base, rest_days_skipped: [], period_last_day: '2027-02-11' });
    expect(steps.map((s) => s.id)).toEqual(['served', 'first_day', 'period']);
  });

  it('says so when it had to count from the mailing date', () => {
    expect(deadlineSteps({ ...base, start_date_basis: 'mailing_date_fallback' })[0].id).toBe(
      'mailed'
    );
  });

  it('cites the re-examination article for a rejection decision', () => {
    const steps = deadlineSteps(base, { kind: 'rejection_decision' });
    expect(steps[0].id).toBe('served_decision');
    expect(steps[2].law).toBe('patent_48');
  });

  it('counts an appeal in days, under its own act', () => {
    const steps = deadlineSteps(
      {
        ...base,
        period_applied: '30 days',
        period_days: 30,
        period_last_day: '2027-01-08',
        statutory_deadline: '2027-01-08T23:59:00+08:00',
        rest_days_skipped: [],
      },
      { kind: 'reexam_decision' }
    );
    expect(steps.map((s) => [s.id, s.date, s.law])).toEqual([
      ['served_decision', '2026-12-09', null],
      ['first_day', '2026-12-10', 'appeal_14'],
      ['period_days', '2027-01-08', 'appeal_14'],
    ]);
    expect(steps[2].days).toBe(30);
  });

  it('reads the period from the numbers the engine sends, not from its label', () => {
    expect(deadlineSteps({ ...base, period_months: 3, period_applied: null })[2].months).toBe(3);
    const days = deadlineSteps({ ...base, period_days: 15, period_months: null })[2];
    expect(days).toMatchObject({ id: 'period_days', days: 15, law: 'period_days' });
  });

  it('is empty without a deadline', () => {
    expect(deadlineSteps(null)).toEqual([]);
    expect(deadlineSteps({})).toEqual([]);
  });
});

describe('small readers', () => {
  it('reads the case off the letter', () => {
    expect(applicationNumber(SAMPLE_NOTICE)).toBe('115999042');
    expect(inventionTitle(SAMPLE_NOTICE)).toBe('可單手操作之省力夾具');
    expect(applicationNumber('沒有案號')).toBe('');
    expect(periodMonths('3 months')).toBe(3);
    expect(periodMonths('60 days')).toBeNull();
    expect(nextDay('2026-12-31')).toBe('2027-01-01');
    expect(nextDay('')).toBeNull();
  });
});

describe('noticeFacts', () => {
  it('reads what the reader should compare with the photo', () => {
    expect(noticeFacts(SAMPLE_NOTICE)).toEqual({
      issued: '115 年 12 月 7 日',
      period: '2 個月',
      claims: '1、2、4',
    });
  });

  it('is not disturbed by the spaces recognition puts between characters', () => {
    const spaced = [...'發文日期：中華民國115年1月29日 請於文到之次日起30日內 請求項1至3有不符']
      .filter((c) => c !== ' ')
      .join(' ');
    expect(noticeFacts(spaced)).toEqual({
      issued: '115 年 1 月 29 日',
      period: '30 天',
      claims: '1–3',
    });
  });

  it('reads 「内」, as recognition often gives 「內」', () => {
    expect(noticeFacts('請於文到次日起 2 個月内提出申復').period).toBe('2 個月');
  });

  it('leaves out what is not there', () => {
    expect(noticeFacts('')).toEqual({ issued: '', period: '', claims: '' });
    // Claims the letter clears are not claims it objects to.
    expect(noticeFacts('本案請求項3、5，於現在時點並未發現不予專利理由。').claims).toBe('');
  });
});

describe('the sample letters', () => {
  it.each(['short', 'long'])('the %s one always looks as if it had just arrived', (id) => {
    const { text, serviceDate } = sampleLetter(id, new Date(2027, 0, 10, 23, 30));
    expect(noticeFacts(text).issued).toBe('115 年 12 月 25 日');
    expect(serviceDate).toBe('2026-12-27');
    expect(text).not.toContain('115 年 12 月 7 日');
  });

  it('are the letters the tests know, on the day the tests are set to', () => {
    const now = new Date(2026, 11, 23);
    expect(sampleLetter('short', now)).toMatchObject({ text: SAMPLE_NOTICE, serviceDate: SAMPLE_SERVICE_DATE });
    expect(sampleLetter('long', now).text).toBe(LONG_SAMPLE_NOTICE);
  });

  it('say that they are fictitious', () => {
    for (const text of [SAMPLE_NOTICE, LONG_SAMPLE_NOTICE]) expect(text).toMatch(/^〔虛構範例/);
    expect(Object.keys(publications(LONG_SAMPLE_NOTICE))).toEqual(['1', '2', '3', '4']);
  });
});

describe('the model behind the sentences', () => {
  it.each([
    ['gemma4:12b-it-qat', 'Gemma 4 12B', false],
    ['gemma4:e2b-it-qat', 'Gemma 4 E2B', false],
    ['qwen2.5:14b', 'Qwen 2.5 14B', false],
    ['some-model', 'some-model', false],
    ['mock', 'mock', true],
    ['qwen2.5:7b-mock', 'Qwen 2.5 7B', true],
    ['gemma4:12b-it-qat-DEGRADED-mock', 'Gemma 4 12B', true],
    ['', '', false],
    [undefined, '', false],
  ])('%s → %s', (id, name, demo) => {
    expect(modelName(id)).toBe(name);
    expect(isDemoModel(id)).toBe(demo);
  });
});

describe('documents the applicant takes away', () => {
  it('the reply skeleton repeats the notice and leaves the argument blank', () => {
    const doc = buildReplySkeleton({
      explanation: EXPLANATION,
      noticeText: SAMPLE_NOTICE,
      deadlineIso: '2027-02-11',
    });
    expect(doc).toContain('專利申復書（草稿骨架）');
    expect(doc).toContain('第 115999042 號');
    expect(doc).toContain('依引證一及引證二之組合即可輕易完成請求項 1、2 之發明');
    expect(doc).toContain('我的發明和引證不同的地方：＿＿＿＿＿＿＿＿');
    expect(doc).toContain('也不是法律意見');
  });

  it('asks for what the objection is about', () => {
    const [, compared, wording] = buildReplySkeleton({
      explanation: EXPLANATION,
      noticeText: SAMPLE_NOTICE,
      deadlineIso: '2027-02-11',
    }).split(/（\d）/);
    expect(compared).toContain('我的發明和引證不同的地方');
    expect(compared).not.toContain('寫得不清楚');
    // Nothing to compare with where the examiner only finds the wording unclear.
    expect(wording).toContain('審查委員說哪裡寫得不清楚');
    expect(wording).not.toContain('引證不同');
    const other = { ...EXPLANATION.objections[0], grounds: ['other'] };
    expect(
      buildReplySkeleton({ explanation: { ...EXPLANATION, objections: [other] }, noticeText: '' })
    ).toContain('我同不同意，為什麼');
  });

  it('asks where the new content was written, when that is the objection', () => {
    const added = { ...EXPLANATION.objections[1], grounds: ['new_matter'] };
    const doc = buildReplySkeleton({
      explanation: { ...EXPLANATION, objections: [added], issues: [] },
      noticeText: '',
    });
    expect(doc).toContain('這個內容，當初的說明書或圖式寫在哪裡');
  });

  it('asks which claims stay, when several inventions share one application', () => {
    const several = { ...EXPLANATION.objections[1], grounds: ['unity'] };
    const doc = buildReplySkeleton({
      explanation: { ...EXPLANATION, objections: [several], issues: [] },
      noticeText: '',
    });
    expect(doc).toContain('要留在這一件的是哪幾項');
    expect(doc).toContain('其他幾項要刪掉，還是分割成另一件申請');
  });

  it('after a final notice a change has to be one of four', () => {
    const papers = (final_notice) => {
      const args = { explanation: { ...EXPLANATION, final_notice }, noticeText: SAMPLE_NOTICE };
      return [buildReplySkeleton(args), buildHandoffSummary(args)];
    };
    const [reply, summary] = papers(true);
    expect(reply).toContain('這個修正是哪一種（刪除請求項、縮小範圍、改錯字、把不清楚的寫清楚）');
    expect(summary).toContain('文件：審查意見最後通知函');
    for (const paper of papers(false)) expect(paper).not.toMatch(/哪一種|最後通知/);
  });

  describe('with the comparison', () => {
    const args = {
      explanation: inOriginalWords(COMPARED_EXPLANATION, COMPARED_LETTER),
      noticeText: COMPARED_LETTER,
      deadlineIso: '2027-02-11',
    };
    const written = { '0.0.扭力彈簧': '一隻手就能鬆開，\n說明書第 0012 段寫過。', '0.0.凸輪': '他的是偏心輪。' };

    it('the skeleton asks feature by feature, and says where the examiner looked', () => {
      const doc = buildReplySkeleton(args);
      expect(doc).toContain('審查委員引用的文件：引證 1＝TW209960021、引證 2＝TW209960034');
      expect(doc).toContain('・扭力彈簧：引證 1 沒有；引證 2 有（第 0021 段）');
      expect(doc).toContain('・扭力彈簧（引證 1 沒有）');
      expect(doc).toContain(`通知函寫：「${line(1)}」`);
      expect(doc).toContain('因為有它，我的發明多了什麼好處：＿＿');
      expect(doc).toContain('・握把之角度（審查委員沒附文件，說是一般知識）');
      expect(doc).toContain(line(4)); // what no row shows is there too
      expect(doc).toContain('・把引證 1、2 合起來看');
      expect(doc).toContain('專利申復書（草稿骨架）');
      // Asked feature by feature, not once more in general.
      expect(doc).not.toContain('我的發明和引證不同的地方');
      expect(doc).not.toContain('・凸輪（');
    });

    it('what the applicant wrote goes where it belongs', () => {
      const doc = buildReplySkeleton({ ...args, answers: written });
      expect(doc).toContain('專利申復書（草稿）');
      const [, own] = doc.split('我的說明：');
      expect(own).toContain('一隻手就能鬆開，\n　　　　說明書第 0012 段寫過。');
      // Asked once only: about the concession nobody has answered yet.
      expect(own.split('因為有它，我的發明多了什麼好處')).toHaveLength(2);
      expect(own).toContain('・審查委員也寫到（引證 1 沒有）');
      expect(own).toContain('・凸輪（引證 1 有）'); // he disagrees with this one
      expect(own.indexOf('・凸輪')).toBeLessThan(own.indexOf('・扭力彈簧'));
      expect(doc).toContain('送件前請刪掉這一行');
    });

    it('the attorney sees the comparison and those words', () => {
      expect(buildHandoffSummary(args)).not.toContain('申請人的說明');
      const page = buildHandoffSummary({ ...args, answers: written });
      expect(page).toContain('・凸輪：引證 1 有（第 0018 段）');
      expect(page).toContain('・扭力彈簧（引證 1 沒有）：一隻手就能鬆開，說明書第 0012 段寫過。');
    });
  });

  it('switches to a re-examination brief for a rejection decision', () => {
    const doc = buildReplySkeleton({
      explanation: { ...EXPLANATION, notice_type: 'rejection_decision' },
      noticeText: '',
      deadlineIso: '',
    });
    expect(doc.startsWith('專利再審查理由書')).toBe(true);
    // The form is what must arrive in time; the reasons may follow.
    expect(doc).toContain('再審查申請書最晚送件日');
    expect(doc).toContain('理由書來不及可以後補');
  });

  it('the hand-off page names the letter and the next formal step', () => {
    const page = (notice_type, over = {}) =>
      buildHandoffSummary({
        explanation: { ...EXPLANATION, notice_type },
        noticeText: SAMPLE_NOTICE,
        deadlineIso: '2027-01-08',
        serviceIso: '2026-12-09',
        ...over,
      });
    expect(page('office_action')).toContain('文件：審查意見通知函');
    expect(page('office_action')).not.toContain('下一步：');
    expect(page('rejection_decision')).toContain('下一步：申請再審查');
    const appeal = page('reexam_decision', { safeIso: '2027-01-06' });
    expect(appeal).toContain('文件：再審查核駁審定書');
    expect(appeal).toContain('下一步：提起訴願（送達隔天起 30 天內');
    expect(appeal).toContain('從發文日算的日期：2027-01-06');
    expect(page('unknown')).toContain('系統無法判斷種類');
  });

  it('never drops a paragraph the system could not explain', () => {
    const para = EXPLANATION.objections[1].text;
    for (const over of [
      { issues: EXPLANATION.issues.slice(0, 1), uncovered: [{ objection: 1, claims: [] }] },
      { issues: EXPLANATION.issues.slice(0, 1), asked: 1 }, // it broke off before
    ]) {
      const args = {
        explanation: { ...EXPLANATION, ...over },
        noticeText: SAMPLE_NOTICE,
        deadlineIso: '2027-02-11',
      };
      expect(buildReplySkeleton(args)).toContain(para);
      expect(buildHandoffSummary(args)).toContain(para);
    }
  });

  it('the hand-off page says the date is not reviewed by a patent attorney', () => {
    const doc = buildHandoffSummary({
      explanation: EXPLANATION,
      noticeText: SAMPLE_NOTICE,
      deadlineIso: '2027-02-11',
      serviceIso: '2026-12-09',
    });
    expect(doc).toContain('未經專利師覆核');
    expect(doc).toContain('有意見的請求項：1、2、4');
    expect(doc).toContain('通知函表示未發現問題的請求項：3、5');
    expect(doc).not.toContain('沒有讀到');
  });

  it('a claim that was not read is named in both documents', () => {
    const args = {
      explanation: { ...EXPLANATION, unread_claims: [6, 7] },
      noticeText: SAMPLE_NOTICE,
      deadlineIso: '2027-02-11',
    };
    expect(buildReplySkeleton(args)).toContain('請求項 6、7 沒有讀到審查委員怎麼說。請對照通知函');
    expect(buildHandoffSummary(args)).toContain('沒有讀到審查委員怎麼說的請求項：6、7（請對照原文）');
    const whole = { ...args, explanation: { ...EXPLANATION, unread_claims: [] } };
    expect(buildReplySkeleton(whole)).not.toContain('沒有讀到');
  });
});

describe('questions for the phone call', () => {
  const cell = (document, has, where = null) => ({ document, has, where, quote: '…' });
  const table = (rows) => ({ objection: 0, claims: [1], documents: [], rows, unlisted: [] });
  const asked = (over, ...rows) =>
    questionsToAsk({
      objections: [{ claims: [1], laws: [], grounds: ['inventive_step'], text: '…', ...over }],
      asked: 1,
      issues: [],
      tables: [table(rows)],
    });

  it('ask where a document shows what the examiner says it has', () => {
    const rows = [
      { feature: '彈簧', said: [cell(1, false), cell(2, true, '第 0021 段')] },
      { feature: '凸輪', said: [cell(1, true)] },
      { feature: '握把', said: [cell(0, true)] }, // no document: nothing to point at
    ];
    expect(asked({}, ...rows)).toEqual(['引證 1 的哪一段或哪張圖，寫到「凸輪」？']);
    const more = ['底座', '蓋體'].map((feature) => ({ feature, said: [cell(1, true)] }));
    expect(asked({}, ...rows, ...more)).toEqual([
      '引證 1 的哪一段或哪張圖，寫到「凸輪」、「底座」等 3 項？',
    ]);
  });

  it('ask why the documents go together only where the notice does not say', () => {
    const pair = (reason_gap) => asked({ combined: [1, 2], why_combined: [], reason_gap });
    expect(pair('missing')).toEqual(['請求項 1 的意見裡，引證 1、2 為什麼會放在一起看？']);
    expect(pair(null)).toEqual([]);
  });

  it('are three at most, one of each kind first, and go to the attorney too', () => {
    const explanation = {
      objections: [1, 2].map((n) => ({
        claims: [n],
        laws: [],
        grounds: ['inventive_step'],
        text: '…',
        combined: [1, 2],
        why_combined: [],
        reason_gap: 'missing',
      })),
      asked: 2,
      issues: [],
      uncovered: [{ objection: 1, claims: [] }],
      tables: [table([{ feature: '凸輪', said: [cell(1, true), cell(2, true)] }])],
    };
    const questions = questionsToAsk(explanation);
    expect(questions).toEqual([
      '引證 1 的哪一段或哪張圖，寫到「凸輪」？',
      '請求項 1 的意見裡，引證 1、2 為什麼會放在一起看？',
      '請求項 2 的意見，指的是哪一點？',
    ]);
    const page = buildHandoffSummary({ explanation, noticeText: '', deadlineIso: '' });
    expect(page.endsWith(`想請教的問題：\n1. ${questions[0]}\n2. ${questions[1]}\n3. ${questions[2]}\n4. `)).toBe(true);
    expect(buildHandoffSummary({ explanation: {}, noticeText: '' })).toMatch(/：\n1\. \n2\. $/);
  });
});

describe('a period that ends on a Saturday', () => {
  const ds = { period_last_day: '2027-01-16', statutory_deadline: '2027-01-18T23:59:00+08:00' };
  it('is to be answered in the morning; an appeal is not', () => {
    expect(endsOnSaturday(ds, 'office_action')).toBe(true);
    expect(endsOnSaturday(ds, 'reexam_decision')).toBe(false);
  });
  it('is not claimed for a Sunday, or for a day that did not move', () => {
    expect(endsOnSaturday({ ...ds, period_last_day: '2027-01-17' }, 'office_action')).toBe(false);
    expect(endsOnSaturday({ period_last_day: '2027-01-18', statutory_deadline: '2027-01-18' }, 'office_action')).toBe(false);
    expect(endsOnSaturday({}, 'office_action')).toBe(false);
  });
});
