// Applicant view (/letter): one letter in, three answers out.
//
// The reply is the gateway's real answer for the sample letter, written by the real
// model (fixtures/letter_result.json), so the page is tested against the shape and
// punctuation the server actually sends.
import { readFileSync } from 'node:fs';
import { test, expect } from '@playwright/test';

import {
  explanationLines,
  liveExplain,
  mockExplain,
  mockGuest,
  mockUpload,
} from './helpers/mock_backend.js';
import { SAMPLE_NOTICE } from '../../src/lib/letterSample.js';

const RESULT = JSON.parse(readFileSync(new URL('./fixtures/letter_result.json', import.meta.url), 'utf-8'));
const PHOTO = new URL('./fixtures/letter_photo.jpg', import.meta.url);
const clone = (over = {}, deadline = {}) => {
  const r = structuredClone(RESULT);
  Object.assign(r.plain_explanation, over);
  Object.assign(r.deadline_summary, deadline);
  return r;
};
const NO_DATE = {
  received_date: null,
  statutory_deadline: null,
  recommended_internal_deadline: null,
  days_remaining: null,
  mailing_date: null,
  start_date: null,
  start_date_basis: 'unknown',
  period_applied: null,
  period_months: null,
  period_last_day: null,
  rest_days_skipped: [],
};
const read = (over = {}) => ({
  extracted_text: SAMPLE_NOTICE,
  page_count: 1,
  char_count: SAMPLE_NOTICE.length,
  warnings: [],
  source: 'ocr',
  ...over,
});
const jpeg = () => ({ name: 'IMG_0412.jpg', mimeType: 'image/jpeg', buffer: readFileSync(PHOTO) });

async function openLetter(page) {
  await page.clock.setFixedTime(new Date('2026-12-23T10:00:00+08:00'));
  await mockGuest(page);
  await page.goto('/');
  await page.getByRole('button', { name: '看懂我的通知函' }).click();
  await page.waitForURL(/\/letter/);
}

async function readSample(page) {
  await page.getByRole('button', { name: '用範例試試' }).click();
  await page.getByRole('button', { name: '看懂這份通知函' }).click();
  await expect(page.getByTestId('letter-deadline')).toBeVisible();
}

test.describe('Applicant view', () => {
  test('"see an example" opens the page with the sample letter in place', async ({ page }) => {
    await page.clock.setFixedTime(new Date('2026-12-23T10:00:00+08:00'));
    await mockGuest(page);
    await page.goto('/');
    await page.getByRole('button', { name: '先看範例' }).click();
    await page.waitForURL(/\/letter/);
    await expect(page.getByLabel('通知函內容')).toHaveValue(/第 115999042 號/);
    await expect(page.getByLabel('這份通知函送達的日期')).toHaveValue('2026-12-09');
  });

  test('somebody without an account is a guest, in either language, and belongs to nobody', async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('pm.lang', 'en'));
    await mockGuest(page);
    await page.goto('/');
    await page.getByRole('button', { name: 'Explain my notice' }).first().click();
    await page.getByTestId('account-menu').click();
    await expect(page.getByRole('menu')).toContainText('Guest');
    await expect(page.getByRole('menu')).not.toContainText('tenant_self');
  });

  test('a host without guests asks for the account first', async ({ page }) => {
    await mockGuest(page, { status: 404, body: { detail: 'guest access is not enabled' } });
    await page.goto('/');
    await page.getByRole('button', { name: '看懂我的通知函' }).click();
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByRole('heading', { name: '登入' })).toBeVisible();
  });

  test('says so when it cannot start, and stays where it is', async ({ page }) => {
    await mockGuest(page, { status: 503, body: { detail: 'busy' } });
    await page.goto('/');
    await page.getByRole('button', { name: '看懂我的通知函' }).click();
    await expect(page.getByRole('alert')).toContainText('現在沒有辦法開始');
    await expect(page).toHaveURL(/\/$/);
  });

  test('sends the letter for explanation, never for drafting', async ({ page }) => {
    await openLetter(page);
    const { capture } = mockExplain(page, RESULT);
    await readSample(page);
    const body = await capture;
    expect(body.audience).toBe('inventor');
    expect(body.service_date).toBe('2026-12-09');
    expect(body.target_patent_no).toBe('TW115999042');
    expect(body.demo_ghost_citation).toBeUndefined();
  });

  test('shows the date with every step that led to it', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, RESULT);
    await readSample(page);
    await expect(page.getByTestId('letter-deadline').locator('time').first()).toContainText('2027年2月11日');
    const steps = page.getByTestId('letter-deadline-steps').locator('li');
    await expect(steps).toHaveCount(4);
    await expect(steps.nth(3)).toContainText('春節補假');
    await expect(steps.nth(3)).toContainText('行政程序法第 48 條');
    await expect(page.getByTestId('letter-deadline')).toContainText('尚未經專利師覆核');
  });

  test('no readable date is said out loud, and the way to fix it is one click', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, clone({}, { ...NO_DATE, no_deadline_reason: 'no_start_date' }));
    await readSample(page);
    const card = page.getByTestId('letter-deadline');
    await expect(card).toContainText('還算不出來');
    await expect(card.locator('time')).toHaveCount(0);
    await expect(card).not.toContainText(/\d{4}年/);
    await card.getByRole('button', { name: '填送達日期' }).click();
    await expect(page.getByLabel('這份通知函送達的日期')).toBeFocused();
    await expect(page.getByLabel('通知函內容')).toHaveValue(/第 115999042 號/); // nothing lost
  });

  test('a letter whose period is unknown gets no date and no false calm', async ({ page }) => {
    await openLetter(page);
    await mockExplain(
      page,
      clone(
        {
          notice_type: 'unknown',
          objections: [],
          issues: [],
          removed: [],
          uncovered: [],
          challenged_claims: [],
          unchallenged_claims: [],
          period_quote: null,
        },
        { ...NO_DATE, no_deadline_reason: 'unknown_period' }
      )
    );
    await readSample(page);
    const card = page.getByTestId('letter-deadline');
    await expect(card).toContainText('這種公文，這裡不替你算日期');
    await expect(card).toContainText('不代表沒有期限');
    await expect(card).not.toContainText(/\d{4}年/);
    // Entering a service date would not help here, so the page does not ask for one.
    await expect(card.getByRole('button')).toHaveCount(0);
    await expect(page.getByText('這還不是最後決定')).toHaveCount(0);
    await expect(page.getByTestId('letter-options')).toContainText('打公文上的電話問智慧局');
    await expect(page.getByTestId('letter-options')).not.toContainText('修改請求項的寫法');
    await expect(page.getByTestId('letter-doc-skeleton')).toHaveCount(0);
  });

  test('offers the date that is safe whenever the letter was served', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, clone({}, { safe_deadline: '2027-02-05' }));
    await readSample(page);
    const line = page.getByTestId('letter-safe-date');
    await expect(line).toContainText('拿不準是哪一天送達');
    await expect(line.locator('time')).toHaveText('2027年2月5日');
  });

  test('keeps quiet about a safe date when there is nothing to add', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, RESULT);
    await readSample(page);
    await expect(page.getByTestId('letter-safe-date')).toHaveCount(0);
  });

  test('says so when the service date could not be used', async ({ page }) => {
    await openLetter(page);
    const r = clone();
    Object.assign(r.deadline_summary, { start_date_basis: 'mailing_date_fallback', mailing_date: '2026-12-15' });
    await mockExplain(page, r);
    await readSample(page);
    await expect(page.getByTestId('letter-service-ignored')).toContainText('2026年12月15日');
  });

  test('every explanation carries the original words of the letter', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, RESULT);
    await readSample(page);
    const letter = await page.getByTestId('letter-original').innerText();
    const quotes = await page.getByTestId('letter-issue').locator('blockquote').allInnerTexts();
    expect(quotes.length).toBe(RESULT.plain_explanation.issues.length);
    // Full-width punctuation included: the server's copy has half-width commas.
    for (const q of quotes) expect(letter).toContain(q);

    const show = page.getByRole('button', { name: '在通知函裡標出來' }).last();
    await show.scrollIntoViewIfNeeded();
    const before = await page.evaluate(() => window.scrollY);
    await show.click();
    const mark = page.getByTestId('letter-original').locator('mark[data-passage="1"]');
    await expect(mark).toBeInViewport();
    // Side by side, only the letter scrolls; the reader keeps their place.
    if (page.viewportSize().width >= 1024) {
      await page.waitForTimeout(600);
      expect(await page.evaluate(() => window.scrollY)).toBe(before);
    }
    await expect(mark).toHaveAttribute('data-focused');
  });

  test('a removed statement is shown as removed, with the reason', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, RESULT);
    await readSample(page);
    const removed = page.getByTestId('letter-removed');
    await expect(removed.locator('del')).toHaveText(RESULT.plain_explanation.removed[0].plain);
    await expect(removed).toContainText('引用的原文不在這份通知函裡');
    await expect(removed).toContainText('演示注入');
  });

  for (const [reason, words] of [
    ['contradicts_notice', '說的和審查委員的意見相反'],
    ['wrong_reason', '講成另一種理由'],
    ['added_facts', '多說了那一段沒有寫的事'],
    ['not_an_objection', '這一段不是審查委員的意見'],
  ]) {
    test(`a removed statement gives its reason in words: ${reason}`, async ({ page }) => {
      await openLetter(page);
      await mockExplain(page, clone({ removed: [{ plain: '這幾項沒有問題。', reason, demo_injected: false }] }));
      await readSample(page);
      await expect(page.getByTestId('letter-removed')).toContainText(words);
    });
  }

  test('an objection without a checked explanation is handed to the reader', async ({ page }) => {
    await openLetter(page);
    await mockExplain(
      page,
      clone({ issues: RESULT.plain_explanation.issues.slice(1), uncovered: [{ objection: 0, claims: [] }] })
    );
    await readSample(page);
    const left = page.getByTestId('letter-uncovered');
    await expect(left).toHaveCount(1);
    await expect(left).toContainText('這一點請直接看原文');
    await expect(left).toContainText('引證二（TW209960034）說明書第 0018 段已揭露'); // all of it
  });

  test('claims left without a sentence are named, beside the ones that have one', async ({ page }) => {
    const [first, second] = structuredClone(RESULT.plain_explanation.issues);
    first.claims = [1];
    await openLetter(page);
    await mockExplain(page, clone({ issues: [first, second], uncovered: [{ objection: 0, claims: [2] }] }));
    await readSample(page);
    const card = page.getByTestId('letter-objection').first();
    await expect(card.getByTestId('letter-issue')).toContainText('請求項 1');
    await expect(card.getByTestId('letter-uncovered')).toContainText('請求項 2 請直接看原文');
  });

  test('a refused sentence that was replaced says so', async ({ page }) => {
    await openLetter(page);
    await mockExplain(
      page,
      clone({
        removed: [{ plain: '寫得不清楚。', reason: 'wrong_reason', demo_injected: false, objection: 0, replaced: true }],
      })
    );
    await readSample(page);
    const removed = page.getByTestId('letter-removed');
    await expect(removed).toContainText('第 1 點');
    await expect(removed).toContainText('已換成另一句通過核對的說明');
  });

  test('understanding nothing is never presented as an all-clear', async ({ page }) => {
    await openLetter(page);
    await mockExplain(
      page,
      clone({
        objections: [],
        issues: [],
        uncovered: [],
        removed: [],
        challenged_claims: [],
        unchallenged_claims: [],
      })
    );
    await readSample(page);
    await expect(page.getByTestId('letter-nothing')).toContainText('不要當成沒有問題');
    await expect(page.getByText('目前沒有發現問題')).toHaveCount(0);
  });

  test('a rejection decision offers re-examination, not a reply', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, clone({ notice_type: 'rejection_decision' }));
    await readSample(page);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('這件申請沒有核准');
    const options = page.getByTestId('letter-options');
    await expect(options.locator(':scope > div').first()).toContainText('找專利師談');
    await expect(options).toContainText('申請再審查');
    await expect(options).toContainText('不能延長');
    await expect(options).toContainText('理由書來不及可以後補');
    await expect(options).not.toContainText('修改請求項的寫法');
  });

  test('a refusal after re-examination leads to an appeal, in 30 days', async ({ page }) => {
    await openLetter(page);
    await mockExplain(
      page,
      clone(
        { notice_type: 'reexam_decision' },
        {
          statutory_deadline: '2027-01-08T23:59:00+08:00',
          days_remaining: 16,
          period_applied: '30 days',
          period_months: null,
          period_days: 30,
          period_last_day: '2027-01-08',
          rest_days_skipped: [],
        }
      )
    );
    await readSample(page);
    await expect(page.getByText('再審查核駁審定書').first()).toBeVisible();
    await expect(page.getByTestId('letter-deadline-steps')).toContainText('滿 30 天');
    await expect(page.getByTestId('letter-deadline-steps')).toContainText('訴願法第 14 條');
    // An appeal counts by the day it arrives.
    await expect(page.getByTestId('letter-deadline')).toContainText('最晚哪一天要送到智慧局');
    await expect(page.getByRole('region', { name: '審定書原文' })).toBeVisible();
    const options = page.getByTestId('letter-options');
    await expect(options.locator(':scope > div').first()).toContainText('找專利師談');
    await expect(options).toContainText('提起訴願');
    // A second re-examination is the mistake people really make here.
    await expect(options).toContainText('不能再申請一次再審查');
    await expect(page.getByTestId('letter-doc-skeleton')).toHaveCount(0);
    await expect(page.getByTestId('letter-doc-handoff')).toBeVisible();
    // An appeal goes another way, and the page does not describe it.
    await expect(page.getByTestId('letter-send')).toHaveCount(0);
  });

  test('after a final notice only four kinds of change are left, and the page says so', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, clone({ final_notice: true }));
    await readSample(page);
    await expect(page.getByText('審查意見最後通知函')).toBeVisible();
    await expect(page.getByText('請求項只剩四種改法')).toBeVisible();
    const options = page.getByTestId('letter-options');
    await expect(options).toContainText('修改請求項，但只剩四種改法');
    await expect(options).toContainText('專利法第 43 條第 4 項');
    await expect(options).not.toContainText('修改請求項的寫法');
  });

  test('says how the reply reaches the office, and which date counts for each way', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, RESULT);
    await readSample(page);
    const send = page.getByTestId('letter-send');
    for (const paper of ['申復書', '專利修正申請書', '延展指定期間申請書']) {
      await expect(send.getByText(paper, { exact: true })).toBeVisible();
    }
    await expect(send).toContainText('看郵戳上的日子');
    await expect(send).toContainText('民間快遞不同，看送到的那一天');
    await expect(send).toContainText('e-mail 和傳真不收申復書和修正');
    await expect(send).toContainText('任何人都能在網路上看到');
    const links = await send.getByRole('link').all();
    expect(links).toHaveLength(3);
    for (const link of links) {
      expect(await link.getAttribute('href')).toMatch(/^https:\/\/www\.tipo\.gov\.tw\//);
      expect(await link.getAttribute('rel')).toContain('noreferrer');
      await expect(link).toHaveAttribute('target', '_blank');
    }
  });

  test('what the notice leaves open becomes a question for the phone call', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, RESULT);
    await readSample(page);
    const questions = page.getByTestId('letter-questions');
    await expect(questions).toHaveText('請求項 1、2 的意見裡，引證 1、2 為什麼會放在一起看？');
    // In the option it belongs to, not on its own.
    await expect(page.getByTestId('letter-options')).toContainText('可以問');
  });

  test('the claims are counted, and the page says it comes out', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, RESULT);
    await readSample(page);
    await expect(page.getByTestId('letter-counted')).toHaveText('5 項請求項都數過了：3 項有意見，2 項沒有發現問題。');
    await expect(page.getByTestId('letter-not-read')).toHaveCount(0);
  });

  test('a claim that nobody mentions is pointed out before anything else', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, clone({ total_claims: 7, unread_claims: [6, 7] }));
    await readSample(page);
    const open = page.getByTestId('letter-not-read');
    await expect(open).toContainText('請求項 6、7，沒有讀到審查委員怎麼說');
    await expect(open).toContainText('通知函說一共有 7 項請求項');
    await expect(open).toContainText('不代表沒有問題');
    await expect(page.getByTestId('letter-counted')).toHaveCount(0);
  });

  test('without the number of claims the page says that it cannot count', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, clone({ total_claims: null }));
    await readSample(page);
    await expect(page.getByTestId('letter-not-read')).toContainText('沒有讀到一共有幾項請求項');
    await expect(page.getByTestId('letter-counted')).toHaveCount(0);
  });

  test('a layout the program cannot read is said, although the AI found something', async ({ page }) => {
    await openLetter(page);
    const issues = RESULT.plain_explanation.issues.map((i) => ({ ...i, objection: null }));
    const none = { objections: [], challenged_claims: [], unchallenged_claims: [], tables: [] };
    await mockExplain(page, clone({ ...none, issues, unread_claims: [1, 2, 3, 4, 5] }));
    await readSample(page);
    await expect(page.getByTestId('letter-not-read')).toContainText('程式認不出這份通知函的排版');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('AI 找到幾點意見，請對照原文');
    await expect(page.getByTestId('letter-counted')).toHaveCount(0);
  });

  test('several inventions in one application have an explanation of their own', async ({ page }) => {
    const result = clone();
    result.plain_explanation.objections[0].grounds = ['unity'];
    await openLetter(page);
    await mockExplain(page, result);
    await readSample(page);
    await expect(page.getByText('一件申請只能放一個發明。')).toBeVisible();
  });

  test('a refusal needs other papers', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, clone({ notice_type: 'rejection_decision' }));
    await readSample(page);
    const send = page.getByTestId('letter-send');
    await expect(send).toContainText('再審查申請書和理由書');
    await expect(send).toContainText('規費 7,000 元起');
    await expect(send).not.toContainText('延展');
  });

  test('a photo is shown beside the text that was read from it', async ({ page, viewport }) => {
    await openLetter(page);
    await mockUpload(page, read());
    await page.getByTestId('letter-file').setInputFiles(jpeg());
    const box = page.getByLabel('通知函內容');
    await expect(box).toHaveValue(/第 115999042 號/);
    const picture = page.getByRole('img', { name: '你上傳的通知函照片' });
    await expect(picture).toBeVisible();
    // Drawn here, from the file itself.
    expect(await picture.evaluate((i) => i.naturalWidth)).toBeGreaterThan(100);
    expect(await picture.getAttribute('src')).toMatch(/^data:image\/jpeg/);

    const note = page.getByTestId('letter-compare');
    await expect(note).toContainText('從照片讀出來的，可能有錯');
    await expect(note).toContainText('115 年 12 月 7 日');
    await expect(note).toContainText('2 個月');
    await expect(note).toContainText('第 1、2、4 項');
    // It follows what is in the box, so a correction shows at once.
    await box.fill(SAMPLE_NOTICE.replace('12 月 7 日', '12 月 1 日'));
    await expect(note).toContainText('115 年 12 月 1 日');

    const [photo, text] = [await picture.boundingBox(), await box.boundingBox()];
    if (viewport.width >= 1024) expect(photo.x + photo.width).toBeLessThan(text.x);
    else expect(photo.y).toBeLessThan(text.y);
  });

  test('an embedded-text PDF needs no picture beside it', async ({ page }) => {
    await openLetter(page);
    await mockUpload(page, read({ source: 'text', page_count: 2 }));
    await page
      .getByTestId('letter-file')
      .setInputFiles({ name: '通知函.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4') });
    await expect(page.getByRole('status')).toContainText('已讀取 通知函.pdf，共 2 頁');
    await expect(page.getByTestId('letter-photo')).toHaveCount(0);
  });

  test('a scanned PDF is shown beside its text too', async ({ page }) => {
    await openLetter(page);
    await mockUpload(page, read());
    await page
      .getByTestId('letter-file')
      .setInputFiles({ name: '掃描.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4') });
    await expect(page.getByTestId('letter-photo').locator('object')).toHaveAttribute('data', /^blob:/);
    await expect(page.getByTestId('letter-compare')).toBeVisible();
  });

  test('a picture nothing can be read from says what to do', async ({ page }) => {
    await openLetter(page);
    await mockUpload(page, { status: 422, body: { detail: 'no text recognised' } });
    await page.getByTestId('letter-file').setInputFiles(jpeg());
    await expect(page.getByTestId('letter-upload-problem')).toContainText('再拍一次');
    await expect(page.getByLabel('通知函內容')).toHaveValue('');
  });

  test('an empty reading is not passed off as a letter', async ({ page }) => {
    await openLetter(page);
    await mockUpload(page, read({ extracted_text: ' \n ' }));
    await page.getByTestId('letter-file').setInputFiles(jpeg());
    await expect(page.getByTestId('letter-upload-problem')).toContainText('讀不到上面的字');
    await expect(page.getByTestId('letter-photo')).toHaveCount(0);
  });

  test('a file of another kind is turned away before it is sent', async ({ page }) => {
    await openLetter(page);
    let sent = 0;
    await page.route('**/api/v1/oa/upload', (route) => {
      sent += 1;
      return route.abort();
    });
    await page
      .getByTestId('letter-file')
      .setInputFiles({ name: 'IMG_0412.HEIC', mimeType: 'image/heic', buffer: Buffer.from('x') });
    await expect(page.getByTestId('letter-upload-problem')).toContainText('JPG 或 PNG');
    expect(sent).toBe(0);
  });

  test('markup in a notice or in an answer is shown, never run', async ({ page }) => {
    const markup = '<img src="x" onerror="window.ran = 1"><script>window.ran = 1</script>';
    const poisoned = JSON.parse(JSON.stringify(RESULT), (_key, value) =>
      typeof value === 'string' && /[\u4e00-\u9fff]{4}/.test(value) ? value + markup : value,
    );
    await openLetter(page);
    await mockExplain(page, poisoned);
    await page.locator('textarea').first().fill(SAMPLE_NOTICE + markup);
    await page.getByRole('button', { name: '看懂這份通知函' }).click();
    await expect(page.getByTestId('letter-issue').first()).toContainText('<img src="x"');
    await expect(page.getByTestId('letter-original')).toContainText('<script>');
    await page.locator('main [aria-expanded="false"], main summary').evaluateAll((all) => all.forEach((one) => one.click()));
    await page.waitForTimeout(300);
    expect(await page.locator('img[src="x"]').count()).toBe(0);
    expect(await page.evaluate(() => window.ran)).toBeUndefined();
  });

  test('says which model wrote the sentences', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, clone({ model_used: 'gemma4:12b-it-qat' }));
    await readSample(page);
    await expect(page.getByTestId('letter-model')).toHaveText('白話由 AI（Gemma 4 12B）在這台電腦上寫成。');
  });

  test('says so when the sentences are fixed templates', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, clone({ model_used: 'gemma4:12b-it-qat-mock' }));
    await readSample(page);
    await expect(page.getByTestId('letter-model')).toContainText('展示用模型');
  });

  test('explains what a claim is where the word first appears', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, RESULT);
    await readSample(page);
    await expect(page.getByText('請求項，是你在申請書裡一項一項寫下')).toBeVisible();
  });

  test('tells the reader what happens to the letter', async ({ page }) => {
    await openLetter(page);
    await expect(page.getByText('不交給雲端 AI 業者').first()).toBeVisible();
    // Open from the start: what is kept must be read before anything is pasted.
    const notice = page.getByTestId('letter-privacy');
    await expect(notice.getByText('留下什麼')).toBeVisible();
    await expect(notice).toContainText('通知函和說明看完就丟');
    await expect(notice).toContainText('看不出內容');
  });

  test('says before anything is pasted that AI writes it and nobody has reviewed the rules', async ({
    page,
  }) => {
    await openLetter(page);
    const note = page.getByTestId('letter-ai-note');
    await expect(note).toContainText('白話由 AI 寫成，可能講錯');
    await expect(note).toContainText('還沒有專利師覆核');
    await expect(note).toContainText('不是法律意見');
    // What is typed here must not go to a browser's spelling service.
    await expect(page.getByLabel('通知函內容')).toHaveAttribute('spellcheck', 'false');
  });

  for (const [twice, words] of [
    [true, 'AI 又讀了第二遍'],
    [false, '意思有沒有講對，請自己再對一次'],
  ]) {
    test(`a second reading is claimed only when there was one: ${twice}`, async ({ page }) => {
      await openLetter(page);
      await mockExplain(page, clone({ read_twice: twice }));
      await readSample(page);
      await expect(page.getByTestId('letter-read-twice')).toContainText(words);
      await expect(page.getByText('白話是 AI 寫的，可能講偏')).toBeVisible();
    });
  }

  test('the result is announced: the focus goes to its heading', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, RESULT);
    await readSample(page);
    await expect(page.getByRole('heading', { level: 1 })).toBeFocused();
  });

  test('a page that was not read is pointed out', async ({ page }) => {
    await openLetter(page);
    await mockUpload(page, read({ source: 'text', warnings: ['page 2 has no readable text'] }));
    await page.getByTestId('letter-file').setInputFiles({
      name: 'notice.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.4'),
    });
    await expect(page.getByTestId('letter-upload-problem')).toContainText('把缺的段落補上');
  });

  test('puts one event in the calendar, in the language of the page', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, RESULT);
    await readSample(page);
    const [download] = await Promise.all([
      page.waitForEvent('download'),
      page.getByTestId('letter-deadline').getByRole('button', { name: '加入行事曆' }).click(),
    ]);
    const ics = readFileSync(await download.path(), 'utf-8').replaceAll('\r\n ', '');
    expect(download.suggestedFilename()).toBe('審查意見通知函-最後一天.ics');
    expect(ics.match(/BEGIN:VEVENT/g)).toHaveLength(1);
    expect(ics).toContain('DTSTART;VALUE=DATE:20270211');
    expect(ics).toContain('SUMMARY:最後一天：回覆智慧局的審查意見通知函');
    expect(ics).toContain('申請案號：115999042');
    // A calendar syncs to a cloud: what the invention is stays out of it.
    expect(ics).not.toContain('發明名稱');
    expect(ics).not.toContain('CASE-MY-001');
  });

  test('says so when the last day falls in a year without a holiday calendar', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, clone({}, { uncovered_years: [2028] }));
    await readSample(page);
    await expect(page.getByTestId('letter-no-calendar')).toContainText(
      '這裡還沒有 2028 年的放假日'
    );
  });

  test('takes away a reply outline with blanks and no AI argument', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, RESULT);
    await readSample(page);
    const [download] = await Promise.all([
      page.waitForEvent('download'),
      page.getByTestId('letter-doc-skeleton').getByRole('button', { name: '下載' }).click(),
    ]);
    const text = readFileSync(await download.path(), 'utf-8');
    expect(text).toContain('第 115999042 號');
    expect(text).toContain('最晚送件日：2027-02-11');
    expect(text).toContain('因為有它，我的發明多了什麼好處：＿＿');
    expect(text).toContain('為什麼不會有人這樣合：＿＿');
  });

  test('an applicant sees no firm pages', async ({ page }) => {
    await openLetter(page);
    await expect(page.getByTestId('nav-letter').first()).toBeVisible();
    for (const id of ['nav-home', 'nav-cases', 'nav-analyze', 'nav-audit']) {
      await expect(page.getByTestId(id)).toHaveCount(0);
    }
    await expect(page.getByTestId('trust-routing')).toContainText('只在這台電腦上處理');
    await expect(page.getByTestId('trust-mapping')).toContainText('看完不留');
  });
});

test.describe('While the AI is reading', () => {
  const [FACTS, FIRST, SECOND, WHOLE, DONE] = explanationLines(RESULT);

  async function startReading(page) {
    const live = await liveExplain(page);
    await openLetter(page);
    await page.getByRole('button', { name: '用範例試試' }).click();
    await page.getByRole('button', { name: '看懂這份通知函' }).click();
    await expect(page.getByRole('button', { name: '正在讀通知函…' })).toBeDisabled();
    await live.send(FACTS);
    await expect(page.getByTestId('letter-deadline')).toBeVisible();
    return live;
  }
  const states = (page) =>
    page.getByTestId('letter-objection').evaluateAll((cards) => cards.map((c) => c.dataset.state));

  test('the date and every objection are there before the first sentence', async ({ page }) => {
    const live = await startReading(page);
    await expect(page.getByTestId('letter-deadline').locator('time').first()).toContainText('2027年2月11日');
    await expect(page.getByRole('heading', { level: 1 })).toContainText('請求項 1、⁠2、⁠4 被提出意見');
    expect(await states(page)).toEqual(['reading', 'waiting']);
    await expect(page.getByTestId('letter-progress')).toContainText('共 2 點意見，AI 讀完 0 點');
    await expect(page.getByTestId('letter-objection').last()).toContainText('專利法第 26 條第 2 項');
    // Waiting is not the same as "no explanation", and nothing has been checked yet.
    await expect(page.getByTestId('letter-uncovered')).toHaveCount(0);
    await expect(page.getByTestId('letter-check')).toHaveCount(0);
    await expect(page.getByTestId('letter-doc-skeleton')).toHaveCount(0);

    await live.send(FIRST);
    await expect(page.getByTestId('letter-issue')).toHaveCount(1);
    expect(await states(page)).toEqual(['read', 'reading']);
    await expect(page.getByTestId('letter-progress')).toContainText('AI 讀完 1 點');

    for (const line of [SECOND, WHOLE, DONE]) await live.send(line);
    await live.end();
    await expect(page.getByTestId('letter-progress')).toHaveCount(0);
    expect(await states(page)).toEqual(['read', 'read']);
    await expect(page.getByTestId('letter-doc-skeleton')).toBeVisible();
    await expect(page.getByTestId('letter-no-answer')).toHaveCount(0);
  });

  test('says how many are ahead, and starts when it is the turn', async ({ page }) => {
    const live = await startReading(page);
    await live.send({ plain_explanation: { ahead: 2 } });
    await expect(page.getByTestId('letter-ahead')).toContainText('前面還有 2 份');
    expect(await states(page)).toEqual(['waiting', 'waiting']);
    await expect(page.getByTestId('letter-deadline')).toBeVisible();
    await live.send({ plain_explanation: { ahead: 1 } });
    await expect(page.getByTestId('letter-ahead')).toContainText('前面還有 1 份');
    await live.send({ plain_explanation: { ahead: 0 } });
    await expect(page.getByTestId('letter-ahead')).toHaveCount(0);
    expect(await states(page)).toEqual(['reading', 'waiting']);
  });

  test('a line that is full is said, and what needs no AI stays', async ({ page }) => {
    const live = await startReading(page);
    await live.send({ plain_explanation: { busy: true, unanswered: 2 } });
    await live.send(DONE);
    await live.end();
    const notice = page.getByTestId('letter-no-answer');
    await expect(notice).toContainText('現在用的人太多');
    await expect(notice).toContainText('過幾分鐘再試一次');
    await expect(notice.getByRole('button', { name: '再試一次' })).toBeVisible();
    await expect(page.getByTestId('letter-uncovered')).toHaveCount(2);
    await expect(page.getByTestId('letter-doc-skeleton')).toBeVisible();
  });

  test('a lost connection keeps what was read and offers to try again', async ({ page }) => {
    const live = await startReading(page);
    await live.send(FIRST);
    await expect(page.getByTestId('letter-issue')).toHaveCount(1);
    await live.cut();
    const notice = page.getByTestId('letter-no-answer');
    await expect(notice).toContainText('AI 讀到一半停了');
    expect(await states(page)).toEqual(['read', 'missed']);
    await expect(page.getByTestId('letter-uncovered')).toContainText('這一點請直接看原文');
    // The outline is the notice's own words: complete with or without the AI.
    await expect(page.getByTestId('letter-doc-skeleton')).toBeVisible();

    await notice.getByRole('button', { name: '再試一次' }).click();
    await expect.poll(live.calls).toBe(2);
    await live.send(FACTS);
    await expect(notice).toHaveCount(0);
    expect(await states(page)).toEqual(['reading', 'waiting']);
    await expect(page.getByTestId('letter-deadline')).toBeVisible();
  });

  test('a model that does not answer is said out loud, never papered over', async ({ page }) => {
    const live = await startReading(page);
    const silent = [0, 1].map((objection) => ({ objection, claims: [] }));
    await live.send({ plain_explanation: { asked: 2, issues: [], uncovered: silent, unanswered: 2 } });
    await live.send(DONE);
    await live.end();
    const notice = page.getByTestId('letter-no-answer');
    await expect(notice).toContainText('AI 有 2 點沒有回答');
    await expect(notice).toContainText('期限也不受影響');
    await expect(notice.getByRole('button', { name: '再試一次' })).toBeVisible();
    await expect(page.getByTestId('letter-uncovered')).toHaveCount(2);
    await expect(page.getByTestId('letter-nothing')).toHaveCount(0);
  });

  test('leaving half way ends the reading', async ({ page }) => {
    const live = await startReading(page);
    await page.getByRole('button', { name: '換一份' }).click();
    await expect(page.getByLabel('通知函內容')).toHaveValue(/第 115999042 號/);
    expect(await live.left()).toBe(true);
    // No error for something the reader did on purpose, and the form can be sent again.
    await expect(page.getByRole('alert')).toHaveCount(0);
    await expect(page.getByRole('button', { name: '看懂這份通知函' })).toBeEnabled();
  });

  test('a refusal before the first line stays on the form', async ({ page }) => {
    await openLetter(page);
    await mockExplain(page, { status: 503, body: { detail: 'busy' } });
    await page.getByRole('button', { name: '用範例試試' }).click();
    await page.getByRole('button', { name: '看懂這份通知函' }).click();
    await expect(page.getByRole('alert')).toBeVisible();
    await expect(page.getByTestId('letter-deadline')).toHaveCount(0);
    await expect(page.getByLabel('通知函內容')).toHaveValue(/第 115999042 號/);
  });
});
