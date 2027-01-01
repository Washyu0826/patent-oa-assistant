/**
 * Answers the page in the web trial; there is no gateway and no model behind it.
 *
 * What the product said to the two sample letters was recorded line by line, with the
 * second each line came in (scripts/record_trial.py), and is played back as it was. Only
 * the dates are worked out here, for a letter that seems to have come two weeks ago: they
 * are looked up in a table the product's deadline engine wrote.
 */
import { readSample } from '../lib/letterSample.js';
import deadlines from './recordings/deadlines.json';

const RECORDINGS = {
  short: () => import('./recordings/short.json'),
  long: () => import('./recordings/long.json'),
};
// Nobody waits a minute and a half for a sample. The page says how long it really took.
const SPEED = { short: 1, long: 4 };

const GUEST = {
  token: 'trial',
  user_id: 'guest',
  tenant_id: 'tenant_self',
  role: 'applicant',
  display_name: '訪客',
};

const json = (body, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });

/** Stands in for `fetch`: the same requests, the same replies as from the gateway. */
export async function answer(url, { body, signal } = {}) {
  if (url === '/api/v1/auth/guest') return json(GUEST);
  if (url === '/api/v1/auth/logout') return json({ ok: true });
  if (url === '/api/v1/oa/explain') return explain(JSON.parse(body), signal);
  return json({ detail: 'not part of the trial' }, 404);
}

async function explain({ oa_text, service_date }, signal) {
  const sample = readSample(oa_text);
  if (!sample) return json({ detail: 'the trial only knows its two sample letters' }, 422);
  const { recorded, lines } = (await RECORDINGS[sample.id]()).default;
  const speed = SPEED[sample.id];
  const [[, first]] = lines;
  const opening = {
    ...first,
    deadline_summary: {
      ...first.deadline_summary,
      ...deadlineFor(sample.issued, service_date, new Date()),
    },
    recorded: { ...recorded, speed },
  };

  const encoder = new TextEncoder();
  const started = performance.now();
  let next = 0;
  const reply = new ReadableStream({
    async pull(out) {
      const [second, line] = lines[next];
      await wait(started + (second * 1000) / speed - performance.now(), signal);
      if (signal?.aborted) {
        out.error(new DOMException('the reader has left', 'AbortError'));
        return;
      }
      out.enqueue(encoder.encode(`${JSON.stringify(next === 0 ? opening : line)}\n`));
      next += 1;
      if (next === lines.length) out.close();
    },
  });
  return new Response(reply, { headers: { 'Content-Type': 'application/x-ndjson' } });
}

function wait(ms, signal) {
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, Math.max(0, ms));
    signal?.addEventListener('abort', () => {
      clearTimeout(timer);
      resolve();
    });
  });
}

/** What depends on the day the letter came, as the deadline engine states it. */
export function deadlineFor(issued, serviceDate, now) {
  const { served } = deadlines;
  // A service date before the letter was written is a slip; the product passes over it too.
  const start = serviceDate >= issued && served[serviceDate] ? serviceDate : issued;
  const [last, reminder, periodEnds, restDays] = served[start];
  const [fromIssue] = served[issued];
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  return {
    mailing_date: issued,
    start_date: start,
    start_date_basis: start === serviceDate ? 'service_date' : 'mailing_date',
    statutory_deadline: `${last}T23:59:00+08:00`,
    recommended_internal_deadline: `${reminder}T23:59:00+08:00`,
    period_last_day: periodEnds,
    rest_days_skipped: restDays.map(([date, name]) => ({ date, name })),
    safe_deadline: fromIssue < last ? fromIssue : null,
    days_remaining: Math.round((Date.parse(last) - today) / 86_400_000),
    warnings: [],
  };
}
