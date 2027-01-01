// What a visitor of the public page can do: two fictitious notices, recorded answers, and
// the product's own check of a sentence to try to fool.
import { readFileSync } from 'node:fs';
import { expect, test } from '@playwright/test';

import { LONG_SAMPLE_NOTICE } from '../../src/lib/letterSample.js';
import long from '../../src/trial/recordings/long.json' with { type: 'json' };
import short from '../../src/trial/recordings/short.json' with { type: 'json' };
import tricks from '../../src/trial/tricks.json' with { type: 'json' };
import { ADDRESS } from '../../playwright.trial.config.js';

// The check is Python on Pyodide, fetched from jsDelivr by whoever tries it. In its place
// answers a stand-in that knows one rule: no percentages. What the real one says to these
// sentences is tested in tests/unit/test_trial_check.py; REAL_PYODIDE=1 runs it here too.
const PYODIDE = 'https://cdn.jsdelivr.net/pyodide/';
const STAND_IN = `export const loadPyodide = async () => ({
  FS: { mkdirTree() {}, writeFile() {} },
  runPython: () => (_notice, said) => {
    const { plain } = JSON.parse(said);
    const wrong = /\\d+%/.test(plain);
    return JSON.stringify({ plain: wrong ? null : plain, reason: wrong ? 'unsourced_number' : null });
  },
});`;

const said = (recording) => recording.lines.at(-2)[1].plain_explanation;
let asked;
let problems;

test.beforeEach(async ({ page }) => {
  asked = [];
  problems = [];
  page.on('request', (r) => asked.push(r.url()));
  page.on('pageerror', (e) => problems.push(String(e)));
  page.on('console', (m) => m.type() === 'error' && problems.push(m.text()));
  if (process.env.REAL_PYODIDE !== '1') {
    await page.route(`${PYODIDE}**`, (route) =>
      route.fulfill({
        contentType: 'text/javascript',
        headers: { 'access-control-allow-origin': '*' },
        body: STAND_IN,
      })
    );
  }
  // Time passes as fast as the test wants; the visitor comes on a day of 2027.
  await page.clock.install({ time: new Date('2027-01-15T10:00:00+08:00') });
});

test.afterEach(() => expect(problems).toEqual([]));

async function openSample(page) {
  await page.goto('');
  await page.getByRole('button', { name: '打開範例通知函' }).click();
  await expect(page.getByLabel('通知函內容')).toHaveAttribute('readonly', '');
}

/** Has the notice explained, and the recording run to its end. */
async function explain(page, { recorded }) {
  await page.getByRole('button', { name: '看懂這份通知函' }).click();
  await expect(page.getByTestId('trial-recorded')).toBeVisible();
  await expect(async () => {
    await page.clock.runFor((recorded.seconds * 1000) / 4);
    await expect(page.getByTestId('trial-check')).toBeVisible({ timeout: 500 });
  }).toPass();
}

test('a visitor reads the sample notice without any server', async ({ page }) => {
  await openSample(page);
  await explain(page, short);
  const note = page.getByTestId('trial-recorded');
  await expect(note).toContainText(`${Math.round(short.recorded.seconds)} 秒`);
  await expect(note).toContainText('照原來的速度');
  for (const { plain } of said(short).issues) {
    await expect(page.getByText(plain, { exact: true }).first()).toBeVisible();
  }
  // Every sentence has its passage marked in the notice beside it.
  const marks = page.getByTestId('letter-original').locator('mark');
  expect(await marks.count()).toBeGreaterThanOrEqual(said(short).issues.length);
  // The page fetched itself and nothing else.
  expect(asked.filter((url) => !url.startsWith(ADDRESS))).toEqual([]);
  expect(asked.filter((url) => url.includes('/api/'))).toEqual([]);
});

test('the notice seems to have come two weeks ago, whenever the visitor comes', async ({ page }) => {
  await openSample(page);
  await expect(page.getByLabel('通知函內容')).toHaveValue(/中華民國 115 年 12 月 30 日/);
  await expect(page.getByLabel('這份通知函送達的日期')).toHaveValue('2027-01-01');
  await explain(page, short);
  // Two months end on 1 March, which makes up for the holiday on Sunday 28 February.
  await expect(page.getByTestId('letter-deadline')).toContainText('2027年3月2日');
});

test('the long notice is played faster, and says so', async ({ page }) => {
  await openSample(page);
  await page.getByRole('button', { name: /換成長的/ }).click();
  const [title] = LONG_SAMPLE_NOTICE.match(/溫室[^，。\n]*/);
  await expect(page.getByLabel('通知函內容')).toHaveValue(new RegExp(title));
  await explain(page, long);
  await expect(page.getByTestId('trial-recorded')).toContainText('4 倍速');
  await expect(page.getByText(said(long).issues.at(-1).plain).first()).toBeVisible();
});

test('a sentence with a made-up number is stopped, the original one is not', async ({ page }) => {
  await openSample(page);
  await explain(page, short);
  expect(asked.filter((url) => url.startsWith(PYODIDE))).toEqual([]); // megabytes nobody asked for
  await page.getByRole('link', { name: '試著騙過它的檢查' }).click();
  const check = page.getByTestId('trial-check');
  await expect(check).toBeInViewport();

  await check.getByRole('button', { name: '編一個數字' }).click();
  await expect(check.locator('[data-verdict=removed]')).toContainText(tricks.number, { timeout: 45_000 });
  await check.getByLabel(/AI 寫的說明/).fill(said(short).issues[0].plain);
  await check.getByRole('button', { name: '檢查這一句' }).click();
  await expect(check.locator('[data-verdict=kept]')).toBeVisible();
});

test('it reads in English too, over the notice in Chinese', async ({ page }) => {
  await page.goto('');
  await page.getByRole('button', { name: /EN|English/ }).first().click();
  await page.getByRole('button', { name: 'Open a sample notice' }).click();
  await page.getByRole('button', { name: 'Explain this notice' }).click();
  await expect(page.getByTestId('trial-recorded')).toContainText('It took');
  await expect(page.getByTestId('letter-original')).toContainText('智慧財產');
});

test('an address inside the trial leads to its front page', async ({ page }) => {
  // GitHub Pages answers any unknown address with 404.html.
  const built = (name) => readFileSync(new URL(`../../dist-trial/${name}`, import.meta.url), 'utf8');
  expect(built('404.html')).toBe(built('index.html'));
  await page.goto('letter');
  await expect(page).toHaveURL(ADDRESS);
  await expect(page.getByRole('button', { name: '打開範例通知函' })).toBeVisible();
});
