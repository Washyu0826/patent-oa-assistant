import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { inOriginalWords } from '../lib/letter.js';
import { readSample, sampleLetter } from '../lib/letterSample.js';
import recordedReply from '../../tests/e2e/fixtures/letter_result.json';
import deadlines from './recordings/deadlines.json';
import long from './recordings/long.json';
import short from './recordings/short.json';
import { answer, deadlineFor } from './server.js';

const RECORDINGS = { short, long };
const TODAY = new Date(2026, 11, 31, 12);

beforeEach(() => vi.useFakeTimers({ now: TODAY }));
afterEach(() => vi.useRealTimers());

/** Asks for one letter; `lines` fills up as the reply comes in. */
async function ask({ text, serviceDate }, signal) {
  const res = await answer('/api/v1/oa/explain', {
    method: 'POST',
    body: JSON.stringify({ oa_text: text, service_date: serviceDate || undefined }),
    signal,
  });
  const lines = [];
  const finished = (async () => {
    for await (const chunk of res.body) lines.push(JSON.parse(new TextDecoder().decode(chunk)));
  })();
  return { res, lines, finished };
}

describe('the web trial answers in place of the gateway', () => {
  it('signs a visitor in as an applicant, and knows nothing of the rest', async () => {
    expect(await (await answer('/api/v1/auth/guest')).json()).toMatchObject({ role: 'applicant' });
    expect((await answer('/api/v1/oa/analyze', { body: '{}' })).status).toBe(404);
  });

  it.each(['short', 'long'])('plays the recorded reply to the %s sample as it came', async (id) => {
    const { recorded, lines } = RECORDINGS[id];
    const reply = await ask(sampleLetter(id));
    await vi.advanceTimersByTimeAsync(recorded.seconds * 1000 + 50);
    await reply.finished;
    expect(reply.lines).toHaveLength(lines.length);
    expect(reply.lines.at(-1)).toEqual({ done: true });
    // Word for word, apart from the dates.
    expect(reply.lines.slice(1)).toEqual(lines.slice(1).map(([, line]) => line));
    expect(reply.lines[0].plain_explanation).toEqual(lines[0][1].plain_explanation);
    expect(reply.lines[0].recorded).toMatchObject({ on: recorded.on, model: recorded.model });
  });

  it('takes its time: the short one as long as the model did, the long one a quarter', async () => {
    const quick = await ask(sampleLetter('short'));
    await vi.advanceTimersByTimeAsync(short.recorded.seconds * 1000 - 50);
    const come = short.lines.filter(([second]) => second < short.recorded.seconds - 0.05);
    expect(quick.lines).toHaveLength(come.length);
    const slow = await ask(sampleLetter('long'));
    await vi.advanceTimersByTimeAsync((long.recorded.seconds * 1000) / 4 + 50);
    expect(slow.lines.at(-1)).toEqual({ done: true });
    expect(slow.lines[0].recorded.speed).toBe(4);
  });

  it('stops when the reader leaves', async () => {
    const reader = new AbortController();
    const reply = await ask(sampleLetter('short'), reader.signal);
    // While the model writes its first sentence: what the rules read has come, nothing else.
    const first = short.lines.findIndex(([, line]) => line.plain_explanation?.issues?.length);
    await vi.advanceTimersByTimeAsync(short.lines[first][0] * 1000 - 100);
    reader.abort();
    await expect(reply.finished).rejects.toMatchObject({ name: 'AbortError' });
    expect(reply.lines).toHaveLength(first);
  });

  it('answers for no other letter', async () => {
    const { text, serviceDate } = sampleLetter('short');
    const { res } = await ask({ text: text.replace('彈簧', '橡皮筋'), serviceDate });
    expect(res.status).toBe(422);
  });

  it('was recorded from a real model, and every quote stands in the letter', () => {
    for (const [id, { recorded, lines }] of Object.entries(RECORDINGS)) {
      const said = lines.at(-2)[1].plain_explanation;
      expect(recorded.on, id).toMatch(/^\d{4}-\d\d-\d\d$/);
      expect(recorded.model, id).toMatch(/^gemma/);
      expect(said.unanswered, id).toBe(0);
      const { issues } = inOriginalWords(
        { ...lines[0][1].plain_explanation, ...said },
        sampleLetter(id).text
      );
      expect(issues.length, id).toBeGreaterThan(0);
      expect(
        issues.every((i) => i.span),
        id
      ).toBe(true);
    }
  });
});

describe('the dates in the web trial', () => {
  it('are the ones the product gave for the same letter', () => {
    const { warnings, ...worked } = deadlineFor('2026-12-07', '2026-12-09', TODAY);
    expect(recordedReply.deadline_summary).toMatchObject(worked);
    expect(warnings).toEqual([]); // English notes for the firm's page, not shown here
  });

  it('count from the letter’s own date where nobody says when it was served', () => {
    expect(deadlineFor('2026-12-14', '', TODAY)).toMatchObject({
      start_date: '2026-12-14',
      start_date_basis: 'mailing_date',
      safe_deadline: null,
    });
    // A service date before the letter was written is a slip.
    expect(deadlineFor('2026-12-14', '2026-12-01', TODAY).start_date).toBe('2026-12-14');
  });

  it('name the earlier, safe day where the service date gains some', () => {
    expect(deadlineFor('2027-03-01', '2027-03-10', TODAY)).toMatchObject({
      statutory_deadline: '2027-05-10T23:59:00+08:00',
      safe_deadline: '2027-05-03',
    });
  });

  it('are there for every day a visitor can come, as far as the calendars reach', () => {
    const last = Object.keys(deadlines.served).at(-1);
    const end = new Date(Date.parse(last) + 14 * 86_400_000);
    for (const d = new Date(2026, 11, 31); d <= end; d.setDate(d.getDate() + 1)) {
      const { text, serviceDate } = sampleLetter('short', d);
      const { issued } = readSample(text);
      const ds = deadlineFor(issued, serviceDate, d);
      expect(ds.start_date).toBe(serviceDate);
      expect(ds.days_remaining).toBeGreaterThan(30);
    }
    // After that the letter grows old, but the page still works.
    const { text, serviceDate } = sampleLetter('long', new Date(2030, 0, 1));
    expect(deadlineFor(readSample(text).issued, serviceDate, TODAY).start_date).toBe(last);
  });
});
