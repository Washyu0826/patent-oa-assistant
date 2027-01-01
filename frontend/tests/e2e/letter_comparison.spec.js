// The examiner's comparison (/letter): which feature he finds in which cited document,
// what he concedes, and where the applicant writes the answer.
import { readFileSync } from 'node:fs';
import { test, expect } from '@playwright/test';

import { explanationLines, liveExplain, mockExplain, mockGuest } from './helpers/mock_backend.js';

const fixture = (name) =>
  JSON.parse(readFileSync(new URL(`./fixtures/${name}`, import.meta.url), 'utf-8'));
const LONG = fixture('letter_long.json');
const SHORT = fixture('letter_result.json');
const clone = (result, over) => {
  const r = structuredClone(result);
  Object.assign(r.plain_explanation, over);
  return r;
};

async function openLetter(page) {
  await page.clock.setFixedTime(new Date('2026-12-23T10:00:00+08:00'));
  await mockGuest(page);
  await page.goto('/');
  await page.getByRole('button', { name: '看懂我的通知函' }).click();
  await page.waitForURL(/\/letter/);
}

async function readLong(page, result = LONG) {
  await openLetter(page);
  await mockExplain(page, result);
  await page.getByRole('button', { name: '用範例試試' }).click();
  await page.getByRole('button', { name: /換成長的/ }).click();
  await page.getByRole('button', { name: '看懂這份通知函' }).click();
  await expect(page.getByTestId('letter-objection').first()).toBeVisible();
}

const card = (page, n) => page.getByTestId('letter-objection').nth(n);
const row = (page, feature) => page.getByRole('row').filter({ has: page.getByRole('button', { name: feature, exact: true }) });

async function download(page, id) {
  const [file] = await Promise.all([
    page.waitForEvent('download'),
    page.getByTestId(`letter-doc-${id}`).getByRole('button', { name: '下載' }).click(),
  ]);
  return readFileSync(await file.path(), 'utf-8');
}

test.describe("The examiner's comparison", () => {
  test('is one table for each objection, with the concessions standing out', async ({ page, isMobile }) => {
    await readLong(page);
    // Three of the seven rest on a comparison; the others are about the wording.
    await expect(page.getByTestId('letter-table')).toHaveCount(3);
    await expect(card(page, 3).getByTestId('letter-comparison')).toHaveCount(0);

    const cells = async (feature) => {
      const texts = await row(page, feature).getByRole('cell').allInnerTexts();
      return texts.map((x) => x.replace(/引證 \d\s*/, '').trim());
    };
    // A phone leaves out the documents nothing is said about.
    const silent = expect.stringMatching(/^—\s*沒提到$/);
    expect(await cells('流量計')).toEqual(isMobile ? ['沒有', '有'] : ['沒有', silent, silent, '有']);
    expect(await cells('主控制器')).toEqual(isMobile ? ['有'] : ['有', silent, silent, silent]);
    await expect(card(page, 0)).toContainText('先從這裡回');
    await expect(card(page, 1)).toContainText('審查委員要把理由寫清楚');
    await expect(card(page, 2)).toContainText('是不是真的和你的一樣');
    // Which publication "reference 1" is stands in the letter itself.
    await expect(card(page, 0).getByTestId('letter-publications')).toContainText('引證 4：TW209970058');
  });

  test('opens a row to the sentence behind it, in the words of the letter', async ({ page }) => {
    await readLong(page);
    const meter = page.getByRole('button', { name: '流量計', exact: true });
    await expect(meter).toHaveAttribute('aria-expanded', 'true'); // the first one to answer from
    const others = page.getByRole('button', { name: '主控制器', exact: true });
    await expect(others).toHaveAttribute('aria-expanded', 'false');

    await others.click();
    const panel = page.locator(`[id="${await others.getAttribute('aria-controls')}"]`);
    await expect(panel).toContainText('審查委員說引證 1 有');
    await expect(panel).toContainText('翻開引證 1 第 0018 段至第 0024 段及第 2 圖，和你的做法有什麼不同？');
    const letter = await page.getByTestId('letter-original').innerText();
    for (const quote of await page.getByTestId('letter-comparison').locator('blockquote').allInnerTexts()) {
      if (quote) expect(letter).toContain(quote);
    }

    await panel.getByRole('button', { name: '在通知函裡標出來' }).click();
    const marked = page.getByTestId('letter-original').locator('[data-focused]');
    await expect(marked.first()).toBeInViewport();
    expect((await marked.allInnerTexts()).join('')).toContain('已揭露一種溫室滴灌系統');
  });

  test('what the applicant writes goes into both documents, and only there', async ({ page }) => {
    await readLong(page);
    expect(await download(page, 'skeleton')).toContain('專利申復書（草稿骨架）');
    await expect(page.getByTestId('letter-written')).toHaveCount(0);

    await page.getByLabel('流量計：因為有它，你的發明多了什麼好處？').fill('接近上限時會延後開閥，水壓不會掉。');
    await card(page, 0).getByLabel('為什麼不會有人這樣合？').fill('引證一是定時開關，不量土壤。');
    await expect(page.getByTestId('letter-written').first()).toContainText('你寫的 2 段');
    const reply = await download(page, 'skeleton');
    expect(reply).toContain('專利申復書（草稿）');
    expect(reply).toContain('接近上限時會延後開閥，水壓不會掉。');
    expect(reply).toContain('引證一是定時開關，不量土壤。');
    expect(await download(page, 'handoff')).toContain('流量計（引證 1 沒有）：接近上限時會延後開閥');
  });

  test('is kept while the reader goes back to correct the date', async ({ page }) => {
    await readLong(page);
    const answer = page.getByLabel('流量計：因為有它，你的發明多了什麼好處？');
    await answer.fill('水壓不會掉。');
    await page.getByRole('button', { name: '換一份' }).click();
    await page.getByRole('button', { name: '看懂這份通知函' }).click();
    await expect(answer).toHaveValue('水壓不會掉。');
    // Another letter is another matter.
    await page.getByRole('button', { name: '換一份' }).click();
    await page.getByLabel('通知函內容').press('End');
    await page.getByLabel('通知函內容').pressSequentially('。');
    await page.getByRole('button', { name: '看懂這份通知函' }).click();
    await expect(answer).toHaveValue('');
  });

  test('says what the reason to combine leaves open', async ({ page }) => {
    await readLong(page);
    await expect(card(page, 0).getByTestId('letter-together')).toContainText('所欲解決之問題具有共通性');
    await expect(card(page, 1).getByTestId('letter-together')).toContainText('沒有讀到為什麼會有人這樣合');
    const objections = structuredClone(LONG.plain_explanation.objections);
    objections[0].reason_gap = 'field';
    await readLong(page, clone(LONG, { objections }));
    await expect(card(page, 0).getByTestId('letter-together')).toContainText('光是這樣通常還不夠');
  });

  test('a sentence no row shows is handed to the reader', async ({ page }) => {
    const tables = structuredClone(LONG.plain_explanation.tables);
    const [meter] = tables[0].rows.filter((r) => r.feature === '流量計');
    tables[0].rows = tables[0].rows.filter((r) => r !== meter);
    tables[0].unlisted = [meter.said[0]];
    tables[0].refused = 1;
    await readLong(page, clone(LONG, { tables }));
    const left = card(page, 0).getByTestId('letter-unlisted');
    await expect(left).toContainText('沒辦法確定是表格的哪一列');
    await expect(left).toContainText('亦未揭露設置於主管路之流量計');
    await expect(left.getByRole('textbox')).toHaveCount(1);
    await expect(page.getByTestId('letter-cells')).toContainText('還有 1 格對不上，已經拿掉');
  });

  test('where the program cannot tell yes from no, it gives the sentence', async ({ page }) => {
    const tables = structuredClone(LONG.plain_explanation.tables);
    const meter = tables[0].rows.find((r) => r.feature === '流量計');
    const [first, ...others] = meter.said;
    meter.said = others;
    meter.to_read = [{ document: first.document, quote: first.quote }];
    await readLong(page, clone(LONG, { tables }));
    await expect(row(page, '流量計').getByRole('cell').first()).toContainText('看原文');
    await expect(card(page, 0)).toContainText('程式沒辦法確定審查委員說的是有還是沒有');
    await expect(page.getByTestId('letter-cells')).toContainText('另外 1 格程式沒辦法確定');
    await row(page, '流量計').getByRole('button').click();
    await expect(card(page, 0)).toContainText('這一句講到引證 1，有沒有請自己看');
  });

  test('where a difference is named and the feature is not, it says that much', async ({ page }) => {
    const tables = structuredClone(LONG.plain_explanation.tables);
    const meter = tables[0].rows.find((r) => r.feature === '流量計');
    const [first, ...others] = meter.said;
    meter.said = others;
    meter.to_read = [{ document: first.document, quote: first.quote, conceded: true }];
    await readLong(page, clone(LONG, { tables }));
    await expect(row(page, '流量計').getByRole('cell').first()).toContainText('有差別');
    await expect(card(page, 0)).toContainText('先點開確定差的是不是這個特徵');
    await expect(card(page, 0)).not.toContainText('寫「看原文」的');
    // What the examiner concedes outright is still the row that stands open.
    await expect(row(page, '流量計').getByRole('button')).toHaveAttribute('aria-expanded', 'false');
    await row(page, '流量計').getByRole('button').click();
    await expect(card(page, 0)).toContainText('這一句說引證 1 有差別，是不是這個特徵請自己看');
  });

  test('without the model, what rules read is still there', async ({ page }) => {
    const live = await liveExplain(page);
    await openLetter(page);
    await page.getByRole('button', { name: '用範例試試' }).click();
    await page.getByRole('button', { name: '看懂這份通知函' }).click();
    const [table] = SHORT.plain_explanation.tables;
    const conceded = table.rows.flatMap((r) => r.said).filter((c) => !c.has);
    const unread = [{ ...table, asked: false, rows: [], unlisted: conceded }];
    const [facts, , , , done] = explanationLines(clone(SHORT, { tables: unread }));
    await live.send(facts);
    await expect(card(page, 0)).toContainText('就會在這裡整理成對照表');
    await expect(page.getByTestId('letter-unlisted')).toHaveCount(0); // nothing to type into yet

    await live.send({ plain_explanation: { asked: 2, unanswered: 2, uncovered: [], tables: unread } });
    await live.send(done);
    await live.end();
    await expect(card(page, 0)).toContainText('AI 沒有整理這張表');
    await expect(page.getByTestId('letter-unlisted')).toContainText('惟未揭露於握把設置扭力彈簧');
  });

  test('the progress goes on while the tables are sorted', async ({ page }) => {
    const live = await liveExplain(page);
    await openLetter(page);
    await page.getByRole('button', { name: '用範例試試' }).click();
    await page.getByRole('button', { name: '看懂這份通知函' }).click();
    const { tables } = SHORT.plain_explanation;
    const waiting = tables.map((t) => ({ ...t, asked: false, rows: [] }));
    const [facts, , second, whole, done] = explanationLines(SHORT);
    await live.send({ ...facts, plain_explanation: { ...facts.plain_explanation, tables: waiting } });
    await live.send({ plain_explanation: { ...second.plain_explanation, tables: waiting } });
    await expect(page.getByTestId('letter-progress')).toContainText('正在整理對照表（0／1）');
    await live.send(whole);
    await live.send(done);
    await live.end();
    await expect(page.getByTestId('letter-progress')).toHaveCount(0);
    await expect(page.getByTestId('letter-table')).toBeVisible();
  });
});
