/**
 * Pure helpers for the applicant view (pages/Letter.jsx).
 *
 * `locatePassage` mirrors the folding in backend/ai_engine/explain.py: widths,
 * quote styles, dashes and whitespace are ignored when comparing, and the
 * match is mapped back to the ORIGINAL characters so the page highlights the
 * applicant's own letter, never a re-typed copy.
 */
const QUOTE_MARKS = new Set([...'「」『』“”‘’"\'〝〞']);
const DASHES = new Set([...'~～〜∼']);

function foldChar(ch) {
  let out = '';
  for (const c of ch.normalize('NFKC')) {
    if (/\s/u.test(c)) continue;
    if (QUOTE_MARKS.has(c)) out += '"';
    else if (DASHES.has(c)) out += '~';
    else out += c;
  }
  return out;
}

/** `text` folded, and for every character of the result where it came from. */
function fold(text) {
  let folded = '';
  const origin = [];
  let at = 0;
  for (const ch of text) {
    const f = foldChar(ch);
    folded += f;
    for (let i = 0; i < f.length; i += 1) origin.push([at, at + ch.length]);
    at += ch.length;
  }
  return { folded, origin };
}

// Many passages are looked up in the same letter: fold it once.
let last = { text: null };
const foldLetter = (text) => {
  if (last.text !== text) last = { text, ...fold(text) };
  return last;
};

/**
 * [start, end) of `passage` inside `text`, or null when it is not there. `within`
 * narrows the search: two objections often share a sentence word for word.
 */
export function locatePassage(text, passage, within = null) {
  const needle = fold(passage || '').folded;
  if (!text || needle.length < 4) return null;
  const { folded, origin } = foldLetter(text);
  const [from, to] = within || [0, text.length];
  for (let i = folded.indexOf(needle); i >= 0; i = folded.indexOf(needle, i + 1)) {
    const span = [origin[i][0], origin[i + needle.length - 1][1]];
    if (span[0] >= from && span[1] <= to) return span;
  }
  return null;
}

/**
 * Split `text` into runs for rendering: `[{ text, index }]`, where `index` is the
 * position in `spans` of the span the run belongs to, or -1. Entries may be null.
 * Overlapping spans: the earlier one in the text wins. With `focus`, the passage the
 * reader has just asked for, every run also says whether it is `focused`.
 */
export function markSpans(text, spans, focus = null) {
  const found = spans
    .map((span, index) => ({ index, span }))
    .filter((s) => s.span)
    .sort((a, b) => a.span[0] - b.span[0]);
  const out = [];
  let at = 0;
  for (const { index, span } of found) {
    if (span[0] < at) continue;
    if (span[0] > at) out.push({ text: text.slice(at, span[0]), index: -1 });
    out.push({ text: text.slice(span[0], span[1]), index });
    [, at] = span;
  }
  if (at < text.length) out.push({ text: text.slice(at), index: -1 });
  if (!focus) return out;
  at = 0;
  return out.flatMap((run) => {
    const start = at;
    at += run.text.length;
    const edges = [start, ...focus.filter((e) => e > start && e < at), at];
    return edges.slice(1).map((end, i) => ({
      ...run,
      text: text.slice(edges[i], end),
      focused: edges[i] >= focus[0] && end <= focus[1],
    }));
  });
}

/**
 * The explanation with every passage in the applicant's own characters, and where it
 * stands in the letter (`span`). The masking layer normalises punctuation before
 * anything leaves the gateway, so a quote can come back with half-width commas; what
 * the page calls "original" must be cut out of the letter itself.
 */
export function inOriginalWords(ex, text) {
  const cut = (passage, within) => {
    const span = locatePassage(text, passage, within);
    return { span, words: span ? text.slice(...span) : passage };
  };
  const quoted = (item, within) => {
    const { span, words } = cut(item.quote, within);
    return { ...item, quote: words, span };
  };
  const objections = (ex.objections || []).map((o) => {
    const { span, words } = cut(o.text);
    const why = (o.why_combined || []).map((quote) => quoted({ quote }, span));
    return { ...o, text: words, span, why_combined: why };
  });
  const issues = (ex.issues || []).map((i) => quoted(i, objections[i.objection]?.span));
  const tables = (ex.tables || []).map((table) => {
    const within = objections[table.objection]?.span;
    return {
      ...table,
      rows: table.rows.map((row) => ({
        ...row,
        feature: unwrapped(cut(row.feature, within).words),
        said: row.said.map((cell) => quoted(cell, within)),
        to_read: (row.to_read || []).map((cell) => quoted(cell, within)),
      })),
      unlisted: table.unlisted.map((cell) => quoted(cell, within)),
    };
  });
  const period = ex.period_quote ? cut(ex.period_quote) : null;
  return {
    ...ex,
    objections,
    issues,
    tables,
    period_quote: period?.words || null,
    period_span: period?.span || null,
  };
}

/** 「專利法第22條第2項」 set like every other article on the page. */
const spaced = (law) => law.replace(/\s*(\d+)\s*/g, ' $1 ').trim();

/** Where a reply can start: the examiner concedes it, or shows no document for it. */
const opensAReply = (cell) => ('has' in cell ? !cell.has || cell.document === 0 : cell.conceded);

const cellsOf = (row) => [...row.said, ...(row.to_read || [])];

/** Every row and every sentence left over gets a `key` for what the applicant writes to it. */
const keyed = (table, n, i) => ({
  ...table,
  rows: table.rows.map((row) => ({
    ...row,
    key: `${n}.${i}.${row.feature}`,
    opens: cellsOf(row).some(opensAReply),
  })),
  unlisted: table.unlisted.map((cell, k) => ({ ...cell, key: `${n}.${i}.#${k}` })),
});

/** The documents the examiner speaks about in `tables`, 0 (「沒附文件」) last. */
export function documentsCompared(tables) {
  const named = tables.flatMap((t) => t.rows.flatMap((row) => cellsOf(row).map((c) => c.document)));
  return [...new Set(named)].sort((a, b) => (a || Infinity) - (b || Infinity));
}

/**
 * One card per objection, in the letter's order: what rules read (claims, articles,
 * the paragraph), with the sentences that passed the check and the examiner's comparison.
 *
 * `state` is read | reading | waiting, or missed when the answer ended before it. While
 * other notices are ahead in the line (`ex.ahead`), nothing is being read yet.
 * `left` are the claims no sentence explains, [] for all of the objection, null when
 * nothing is left to the reader. A sentence about none of the objections the rules
 * know gets a card of its own.
 */
export function objectionCards(ex, { reading = false } = {}) {
  const asked = ex?.asked || 0;
  const sentences = (ex?.issues || []).map((i, index) => ({ ...i, index }));
  const uncovered = new Map((ex?.uncovered || []).map((u) => [u.objection, u.claims]));
  const cards = (ex?.objections || []).map((o, n) => {
    const read = n < asked;
    const next = n === asked && !ex.ahead;
    const state = read ? 'read' : !reading ? 'missed' : next ? 'reading' : 'waiting';
    return {
      ...o,
      laws: o.laws.map(spaced),
      state,
      left: read ? (uncovered.get(n) ?? null) : reading ? null : [],
      sentences: sentences.filter((i) => i.objection === n),
      tables: (ex.tables || []).filter((t) => t.objection === n).map((t, i) => keyed(t, n, i)),
      together:
        o.combined?.length > 1
          ? { key: `${n}.together`, documents: o.combined, why: o.why_combined, gap: o.reason_gap }
          : null,
    };
  });
  const others = sentences
    .filter((i) => !Number.isInteger(i.objection))
    .map((i) => ({
      claims: i.claims,
      laws: i.law ? [spaced(i.law)] : [],
      grounds: [i.ground],
      text: '',
      state: 'read',
      left: null,
      sentences: [i],
      tables: [],
      together: null,
    }));
  return [...cards, ...others];
}

// A line of its own in the letter: 「(1)」「1.」「一、」「・」, but not the 「3.5 公分」 of a sentence.
const NUMBERED =
  /^(?:[（(](?:\d{1,2}|[一二三四五六七八九十]{1,3})[)）]|\d{1,2}[.．](?!\d)|[一二三四五六七八九十]{1,3}、|[・•●])/u;

/** A passage without the line breaks of the printed page; numbered points keep theirs. */
export const unwrapped = (passage) =>
  passage
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
    .reduce((text, line) => {
      if (!text) return line;
      const words = /[a-z,;]$/i.test(text) && /^[a-z]/i.test(line);
      return text + (NUMBERED.test(line) ? '\n' : words ? ' ' : '') + line;
    }, '');

/** "1–3、5" from [1, 2, 3, 5]; `comma` is what the page's language puts between them. */
export function claimRanges(claims, comma = '、') {
  const nums = [...new Set((claims || []).map(Number).filter(Number.isFinite))].sort(
    (a, b) => a - b
  );
  const runs = [];
  for (const n of nums) {
    const last = runs[runs.length - 1];
    if (last && n === last[1] + 1) last[1] = n;
    else runs.push([n, n]);
  }
  return runs
    .map(([a, b]) => (a === b ? `${a}` : b === a + 1 ? `${a}${comma}${b}` : `${a}–${b}`))
    .join(comma);
}

/** The number of months in "2 months (stated in the notice)", or null. */
export function periodMonths(periodApplied) {
  const m = /^(\d+)\s+month/.exec(periodApplied || '');
  return m ? Number(m[1]) : null;
}

/** `iso` + 1 day, as an ISO date. */
export function nextDay(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || '');
  if (!m) return null;
  return new Date(Date.UTC(+m[1], +m[2] - 1, +m[3] + 1)).toISOString().slice(0, 10);
}

/**
 * How the deadline was reached, one row per step, each with the article it
 * rests on. Every value comes from the engine's reply; nothing is recomputed
 * here except "the day after service".
 */
export function deadlineSteps(ds, { kind = 'office_action' } = {}) {
  if (!ds?.start_date || !ds?.statutory_deadline) return [];
  const appeal = kind === 'reexam_decision';
  const refused = appeal || kind === 'rejection_decision';
  const days = ds.period_days || null;
  const months = days ? null : ds.period_months || periodMonths(ds.period_applied);
  const steps = [
    {
      id:
        (ds.start_date_basis === 'service_date' ? 'served' : 'mailed') +
        (refused ? '_decision' : ''),
      date: ds.start_date,
      law: null,
    },
    { id: 'first_day', date: nextDay(ds.start_date), law: appeal ? 'appeal_14' : 'patent_20' },
  ];
  const last = ds.period_last_day || ds.statutory_deadline.slice(0, 10);
  if (months) {
    steps.push({
      id: 'period',
      months,
      stated: /stated in the notice/.test(ds.period_applied || ''),
      date: last,
      law: kind === 'rejection_decision' ? 'patent_48' : 'period',
    });
  } else if (days) {
    steps.push({ id: 'period_days', days, date: last, law: appeal ? 'appeal_14' : 'period_days' });
  }
  const skipped = ds.rest_days_skipped || [];
  if (skipped.length) {
    steps.push({
      id: 'rolled',
      skipped,
      date: ds.statutory_deadline.slice(0, 10),
      law: appeal ? 'appeal_rest' : 'rest_day',
    });
  }
  return steps;
}

/**
 * The period ran out on a Saturday. The Administrative Procedure Act (art. 48 IV)
 * then says "the morning of the following Monday", the examination guidelines only
 * "the next working day": the page passes on the stricter one. An appeal follows
 * the Civil Code, which knows no such morning.
 */
export function endsOnSaturday(ds, kind) {
  const last = ds?.period_last_day || '';
  const moved = last && last !== (ds.statutory_deadline || '').slice(0, 10);
  return Boolean(moved) && kind !== 'reexam_decision' && new Date(`${last}T00:00:00Z`).getUTCDay() === 6;
}

const NUMERALS = '一二三四五六七八九十';
/** 「十二」 or "12" → 12. */
const ordinal = (s) => {
  if (/^\d/.test(s)) return Number(s);
  const digit = (ch, none) => (ch ? NUMERALS.indexOf(ch) + 1 : none);
  const [tens, ones] = s.includes('十') ? s.split('十') : [null, s];
  return (tens === null ? 0 : digit(tens, 1) * 10) + digit(ones, 0);
};
// 「引證一（TW209960021）」, 「引證1：101年11月21日公告之我國第TW I377068 B號」. A run of five
// digits, so that a date is not taken for a number.
const PUBLISHED =
  /引證(?:文件|案)?\s*(\d{1,2}|[一二三四五六七八九十]{1,3})\s*(?:[（(：:]|係|為)[^。；;，,引證]{0,24}?((?:[A-Z]{2}[- ]?)?[A-Z]?(?=[\d/-]*\d{5})\d[\d/-]{4,16}\d(?:[- ]?[A-Z]\d?)?)(?![A-Za-z0-9])/gu;

/** Which publication 「引證 N」 is, as the letter itself says: `{ 1: 'TW209960021' }`.
 * A document the letter gives two numbers for is left out. */
export function publications(text) {
  const found = {};
  for (const [, n, number] of (text || '').normalize('NFKC').matchAll(PUBLISHED)) {
    const k = ordinal(n);
    found[k] = found[k] === undefined || found[k] === number ? number : null;
  }
  return Object.fromEntries(Object.entries(found).filter(([, number]) => number));
}

/** The application number printed on the notice ("第 115999042 號專利申請案"). */
export function applicationNumber(text) {
  const m = /第\s*([0-9A-Z]{6,14})\s*號\s*專利申請案/u.exec(text || '');
  return m ? m[1] : '';
}

/**
 * The three things in the letter that decide the date and the reply, as they
 * stand in `text`, for a reader to hold against the photo it was read from.
 * Whitespace is ignored: recognised text has spaces between the characters.
 */
export function noticeFacts(text) {
  // Recognition reads 「内」 for 「內」, which NFKC keeps apart.
  const s = (text || '').normalize('NFKC').replace(/\s+/gu, '').replaceAll('内', '內');
  const issued = /發文日期:?(?:中華民國)?(\d{2,3})年(\d{1,2})月(\d{1,2})日/u.exec(s);
  const period =
    /(?:文到|送達)[^。;]{0,8}?(?:次日起|翌日起|後)[^。;]{0,4}?(\d{1,3}|[一二兩三四五六])(個月|日)內/u.exec(
      s
    );
  const claims = new Set();
  const objected =
    /請求項(\d{1,3}(?:[、,及和至到~-]\d{1,3}){0,30})項?[^。;]{0,12}?(?:不符|不具|不明確)/gu;
  for (const m of s.matchAll(objected)) {
    const run = m[1];
    for (const [, a, b] of run.matchAll(/(\d{1,3})[至到~-](\d{1,3})/gu)) {
      for (let n = Number(a); n <= Number(b); n += 1) claims.add(n);
    }
    for (const n of run.match(/\d{1,3}/gu)) claims.add(Number(n));
  }
  return {
    issued: issued ? `${issued[1]} 年 ${issued[2]} 月 ${issued[3]} 日` : '',
    period: period ? `${period[1]} ${period[2] === '日' ? '天' : '個月'}` : '',
    claims: claimRanges([...claims]),
  };
}

/** The stand-in model of the demonstration build (fixed sentences). */
export const isDemoModel = (id) => /(?:^|-)mock/i.test(id || '');

/** "Gemma 4 12B" from "gemma4:12b-it-qat"; an unknown id is shown as it is. */
export function modelName(id) {
  const m = /^([a-z]+)([\d.]+):(e?\d+b)/i.exec(id || '');
  if (!m) return id || '';
  const family = m[1][0].toUpperCase() + m[1].slice(1).toLowerCase();
  return `${family} ${m[2]} ${m[3].toUpperCase()}`;
}

/** 「…」 title in "本案「…」，申請日為", or ''. */
export function inventionTitle(text) {
  const m = /本案\s*「([^」]{2,80})」\s*[，,]\s*申請日/u.exec(text || '');
  return m ? m[1] : '';
}

const inOneLine = (s) => s.replace(/\s*\n\s*/g, '');

/** What an objection says in the letter's own words: the passages the checked
 * sentences rest on, or all of it as soon as one claim is left without a sentence. */
const passages = (card) =>
  (card.left ? [card.text] : [...new Set(card.sentences.map((i) => i.quote))]).map(inOneLine);

const BLANK = '＿＿＿＿＿＿＿＿';
// Full-width indents (CJK documents), named because they are invisible in source.
const IN2 = '　　';
const IN3 = '　　　';
const IN4 = '　　　　';

// What a reply has to say depends on what it answers.
const COMPARED = ['我的發明和引證不同的地方', '這個不同帶來的效果'];
const WORDING = ['審查委員說哪裡寫得不清楚', '我原本的意思'];
const TO_SAY = {
  inventive_step: COMPARED,
  novelty: COMPARED,
  clarity: WORDING,
  support: WORDING,
  unity: ['要留在這一件的是哪幾項', '其他幾項要刪掉，還是分割成另一件申請'],
  new_matter: ['這個內容，當初的說明書或圖式寫在哪裡'],
};
const questions = (grounds) => [
  ...new Set(grounds.flatMap((g) => TO_SAY[g] || ['我同不同意，為什麼'])),
];

/** 「引證 4 有（第 0012 段及第 1 圖）」. A cell of `to_read` has no `has`: nobody says which. */
const says = (cell, names) => {
  const name = names[cell.document - 1] || `引證 ${cell.document}`;
  if (!('has' in cell))
    return cell.document ? `${name} ${cell.conceded ? '有差別' : '看原文'}` : '沒附文件 看原文';
  if (cell.document === 0) return '審查委員沒附文件，說是一般知識';
  return `${name} ${cell.has ? '有' : '沒有'}${cell.where ? `（${inOneLine(cell.where)}）` : ''}`;
};

/** The examiner's comparison, a line for each feature. */
const compared = (card, indent) =>
  card.tables.flatMap((table) => [
    ...(card.tables.length > 1 && table.rows.length
      ? [`${indent}請求項 ${claimRanges(table.claims) || BLANK}`]
      : []),
    ...table.rows.map(
      (row) => `${indent}・${row.feature}：${cellsOf(row).map((c) => says(c, table.documents)).join('；')}`
    ),
  ]);

/**
 * What a reply to `card` can go into: every feature the examiner concedes or shows no
 * document for, whatever else the applicant has written about, and why the documents are
 * put together. `quotes` are the examiner's sentences, `asks` is what to answer.
 */
function replies(card, answers) {
  const written = (key) => (answers[key] || '').trim();
  const about = (title, cells, table, key) => ({
    title: `${title}（${cells.map((c) => says({ ...c, where: null }, table.documents)).join('，')}）`,
    quotes: [...new Set(cells.map((c) => inOneLine(c.quote)))],
    asks: cells.some((c) => c.document === 0)
      ? '我同不同意，為什麼'
      : cells.some((c) => c.has === false || c.conceded)
        ? '因為有它，我的發明多了什麼好處'
        : '和我的做法有什麼不同',
    answer: written(key),
  });
  const points = card.tables.flatMap((table) => [
    ...table.rows
      .filter((row) => row.opens || written(row.key))
      .map((row) => {
        const open = cellsOf(row).filter(opensAReply);
        return about(row.feature, open.length ? open : cellsOf(row), table, row.key);
      }),
    ...table.unlisted.map((cell) => about('審查委員也寫到', [cell], table, cell.key)),
  ]);
  const { together } = card;
  return {
    points,
    together: together && {
      title: `把引證 ${together.documents.join('、')} 合起來看`,
      quotes: together.why.map((w) => inOneLine(w.quote)),
      asks: '為什麼不會有人這樣合',
      answer: written(together.key),
    },
  };
}

const quotedList = (words) =>
  words.length > 2
    ? `「${words[0]}」、「${words[1]}」等 ${words.length} 項`
    : words.map((w) => `「${w}」`).join('和');

/**
 * What to ask the examiner on the phone, three at most, in the words to say: what the
 * notice leaves open, found without a model. Where a document shows what he says it has,
 * why the documents go together, what is held against a claim that no sentence explains.
 */
export function questionsToAsk(ex) {
  const cards = objectionCards(ex);
  const unshown = new Map();
  for (const table of cards.flatMap((card) => card.tables)) {
    for (const row of table.rows) {
      for (const cell of row.said.filter((c) => c.has && c.document && !c.where)) {
        const name = table.documents[cell.document - 1] || `引證 ${cell.document}`;
        unshown.set(name, (unshown.get(name) || new Set()).add(row.feature));
      }
    }
  }
  const kinds = [
    [...unshown]
      .sort((a, b) => b[1].size - a[1].size)
      .map(([name, features]) => `${name} 的哪一段或哪張圖，寫到${quotedList([...features])}？`),
    cards
      .filter((card) => ['missing', 'unexplained'].includes(card.together?.gap))
      .map(
        (card) =>
          `請求項 ${claimRanges(card.claims)} 的意見裡，引證 ${card.together.documents.join('、')} 為什麼會放在一起看？`
      ),
    cards
      .map((card) => card.left && claimRanges(card.left.length ? card.left : card.claims))
      .filter(Boolean)
      .map((claims) => `請求項 ${claims} 的意見，指的是哪一點？`),
  ];
  // One of each kind before a second of any.
  const rounds = Math.max(...kinds.map((k) => k.length));
  return Array.from({ length: rounds }, (_, i) => kinds.flatMap((k) => k.slice(i, i + 1)))
    .flat()
    .slice(0, 3);
}

/** The publications behind 「引證 1」, 「引證 2」, on one line. */
const cited = (noticeText) =>
  Object.entries(publications(noticeText))
    .map(([n, number]) => `引證 ${n}＝${number}`)
    .join('、');

/**
 * A reply skeleton the applicant fills in. No AI text on purpose: it repeats the
 * notice's own words and puts what the applicant wrote on the page (`answers`) where
 * it belongs. Everything else is left blank.
 */
export function buildReplySkeleton({ explanation, noticeText, deadlineIso, answers = {} }) {
  const no = applicationNumber(noticeText) || BLANK;
  const title = inventionTitle(noticeText) || BLANK;
  const decision = explanation?.notice_type === 'rejection_decision';
  const by = deadlineIso || BLANK;
  const source = decision ? '審定書' : '通知函';
  const documents = cited(noticeText);
  const begun = Object.values(answers).some((a) => a.trim());
  const stage = begun ? '草稿' : '草稿骨架';
  const lines = [
    ...fictitious(noticeText),
    decision ? `專利再審查理由書（${stage}）` : `專利申復書（${stage}）`,
    '',
    `申請案號：第 ${no} 號`,
    `發明名稱：${title}`,
    decision
      ? `再審查申請書最晚送件日：${by}（不能延長；理由書來不及可以後補。送件前請再次確認）`
      : `最晚送件日：${by}（依通知函與送達日推算，送件前請再次確認）`,
    ...(documents ? [`審查委員引用的文件：${documents}`] : []),
    '',
    '一、審查意見',
  ];
  objectionCards(explanation).forEach((card, i) => {
    const { points, together } = replies(card, answers);
    const table = compared(card, IN3);
    const quoted = new Set(passages(card));
    const point = ({ title: about, quotes, asks, answer }) => [
      `${IN3}・${about}`,
      // The same sentence often says it of several features: once is enough.
      ...quotes
        .filter((q) => !quoted.has(q) && quoted.add(q))
        .map((q) => `${IN4}${source}寫：「${q}」`),
      ...(answer
        ? answer.split('\n').map((line) => `${IN4}${line.trim()}`)
        : [`${IN4}${asks}：${BLANK}`]),
    ];
    const open = questions(card.grounds).filter((q) => !points.length || !COMPARED.includes(q));
    lines.push(
      '',
      `（${i + 1}）請求項 ${[claimRanges(card.claims) || BLANK, ...card.laws].join('，')}`,
      ...passages(card).map((p) => `${IN2}${source}的原文：「${p}」`),
      ...(table.length ? [`${IN2}審查委員的比對：`, ...table] : []),
      `${IN2}我的說明${begun ? '' : '（請自行填寫）'}：`,
      ...points.flatMap(point),
      ...open.map((q) => `${IN3}・${q}：${BLANK}`),
      ...(together ? point(together) : []),
      `${IN3}・說明書第幾段可以佐證：${BLANK}`,
      `${IN3}・需要修正請求項嗎？修正後的文字：${BLANK}`,
      ...(explanation.final_notice
        ? [`${IN3}・這個修正是哪一種（刪除請求項、縮小範圍、改錯字、把不清楚的寫清楚）：${BLANK}`]
        : [])
    );
  });
  const unread = claimRanges(explanation?.unread_claims);
  if (unread) {
    lines.push(
      '',
      `（請求項 ${unread} 沒有讀到審查委員怎麼說。請對照${source}，有意見就補在上面，再刪掉這一行。）`
    );
  }
  lines.push(
    '',
    '二、結論',
    `${IN2}${BLANK}`,
    '',
    '申請人：＿＿＿＿＿＿　　日期：＿＿＿＿＿＿',
    '',
    begun
      ? `—— 這份草稿放的是${source}的內容和你自己寫的說明，不是法律意見。送件前請刪掉這一行。`
      : `—— 這份骨架只整理${source}的內容，沒有替你撰寫理由，也不是法律意見。`
  );
  return lines.join('\n');
}

/** Our own sample letter says on its first line that it is fictitious; so must what is made from it. */
const fictitious = (text) => (/虛構範例/u.test(text || '') ? ['（虛構範例，不是真的案件）', ''] : []);

const KIND_NAME = {
  office_action: '審查意見通知函',
  rejection_decision: '核駁審定書',
  reexam_decision: '再審查核駁審定書',
};
/** The outline a letter can be answered with, by its kind. An appeal is argued before
 * another authority, and a letter we do not know may not ask for a reply at all. */
export const OUTLINE = { office_action: 'skeleton', rejection_decision: 'skeleton_reexam' };
const NEXT_STEP = {
  rejection_decision: '申請再審查（審定書送達後 2 個月內提出申請書，理由書可以後補）',
  reexam_decision: '提起訴願（送達隔天起 30 天內，經由智慧局向經濟部提起）',
};

/** One page for a first meeting with a patent attorney. */
export function buildHandoffSummary({
  explanation,
  noticeText,
  deadlineIso,
  serviceIso,
  safeIso,
  answers = {},
}) {
  const kind = explanation?.notice_type;
  const documents = cited(noticeText);
  const lines = [
    ...fictitious(noticeText),
    '給專利師的案情摘要',
    '',
    `申請案號：第 ${applicationNumber(noticeText) || BLANK} 號`,
    `發明名稱：${inventionTitle(noticeText) || BLANK}`,
    `文件：${
      explanation?.final_notice
        ? '審查意見最後通知函（請求項的修正只剩專利法第 43 條第 4 項的四種）'
        : KIND_NAME[kind] || '智慧局來函（系統無法判斷種類）'
    }`,
    ...(NEXT_STEP[kind] ? [`下一步：${NEXT_STEP[kind]}`] : []),
    `送達日：${serviceIso || (deadlineIso ? '未提供（以發文日估算）' : '未提供')}`,
    `${kind === 'reexam_decision' ? '最晚送到智慧局的日期' : '最晚送件日'}：${deadlineIso || BLANK}（規則推算，未經專利師覆核）`,
    ...(safeIso ? [`從發文日算的日期：${safeIso}（送達日拿不準時，以這天為準）`] : []),
    `有意見的請求項：${claimRanges(explanation?.challenged_claims) || '—'}`,
    `通知函表示未發現問題的請求項：${claimRanges(explanation?.unchallenged_claims) || '—'}`,
    ...(explanation?.unread_claims?.length
      ? [`沒有讀到審查委員怎麼說的請求項：${claimRanges(explanation.unread_claims)}（請對照原文）`]
      : []),
    ...(documents ? [`引用的文件：${documents}`] : []),
    '',
    '審查意見（原文）',
  ];
  objectionCards(explanation).forEach((card, i) => {
    lines.push(
      `${i + 1}. 請求項 ${claimRanges(card.claims) || '—'}｜${card.laws.join('、') || '—'}`,
      ...passages(card).map((p) => `   「${p}」`),
      ...compared(card, '   ')
    );
    const { points, together } = replies(card, answers);
    const written = [...points, ...(together ? [together] : [])].filter((r) => r.answer);
    if (written.length) lines.push('   申請人的說明：');
    for (const r of written) lines.push(`   ・${r.title}：${inOneLine(r.answer)}`);
  });
  const asked = [...questionsToAsk(explanation), ''];
  if (asked.length === 1) asked.push('');
  lines.push('', '想請教的問題：', ...asked.map((q, i) => `${i + 1}. ${q}`));
  return lines.join('\n');
}
