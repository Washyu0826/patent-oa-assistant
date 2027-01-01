// Screenshots of the running package, then the guide as a PDF.
//
//   node guide.mjs <url> <samples folder> <window.txt> <work folder> <out.pdf>
//
// Called by make_guide.py. Button texts are read from the pages, and the numbers
// on the screenshots are placed where the buttons really are, so the guide stays
// right when the product changes: just run it again.
import { createRequire } from 'node:module';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const { chromium } = createRequire(join(HERE, '../../frontend/package.json'))('@playwright/test');

const [url, samples, windowFile, work, out] = process.argv.slice(2);
if (!out) throw new Error('usage: node guide.mjs <url> <samples> <window.txt> <work> <out.pdf>');
mkdirSync(work, { recursive: true });

let label = {}; // the product's own button texts
let image = {}; // name -> { file, marks: [{ n, x, y }] } in percent of the picture
let has = { photo: false };
const notes = join(work, 'shots.json');
// For readers who hear the guide instead of seeing it.
const ALT = {
  front: '產品首頁，左邊是開始按鈕，右邊是一份虛構的通知函',
  front_small: '產品首頁',
  input: '貼上或拍下通知函的地方',
  result: '結果頁：被提出意見的請求項、最晚哪一天、通知函原文',
  issue: '一點意見的白話說明，下面是原文',
  check: '每一句都對過原文的說明',
  takeaway: '可以帶走的兩份文件',
  photo: '拍下的通知函和讀出來的文字並排',
};

const browser = await chromium.launch({ args: ['--disable-gpu'] }); // a model may be using the card
try {
  // Only the wording changed: print again from the pictures of the last run.
  if (url === 'reuse') ({ label, image, has } = JSON.parse(readFileSync(notes, 'utf-8')));
  else await photograph();
  await print();
} finally {
  await browser.close();
}

async function photograph() {
  const context = await browser.newContext({
    viewport: { width: 1200, height: 800 },
    deviceScaleFactor: 2,
    locale: 'zh-TW',
    reducedMotion: 'reduce',
  });
  const page = await context.newPage();
  const problems = [];
  page.on('pageerror', (e) => problems.push(String(e)));
  // Among them whatever the content policy refused.
  page.on('console', (m) => m.type() === 'error' && problems.push(m.text()));

  const words = async (locator) => (await locator.innerText()).trim().split('\n')[0];
  /** A picture of `clip` (viewport pixels). `marks`: number -> [element, where], the
   *  number standing before, after or above the element's text, never on it. */
  const shoot = async (name, clip, marks = {}) => {
    const file = join(work, `${name}.jpg`);
    await page.screenshot({ path: file, type: 'jpeg', quality: 88, clip });
    const at = [];
    // Half the width of a printed number, in pixels of this picture.
    const r = (3.4 / 174) * clip.width;
    for (const [n, [locator, where]] of Object.entries(marks)) {
      const b = await locator.first().evaluate((el) => {
        const range = document.createRange();
        range.selectNodeContents(el);
        const t = el.childNodes.length ? range.getBoundingClientRect() : el.getBoundingClientRect();
        return { x: t.x, y: t.y, width: t.width, height: t.height };
      });
      if (!b.width) throw new Error(`mark ${n} on ${name} is not on the page`);
      const middle = b.y + b.height / 2;
      const [x, y] = {
        before: [b.x - r - 5, middle],
        after: [b.x + b.width + r + 7, middle],
        above: [b.x + b.width / 2, b.y - r - 5],
      }[where];
      at.push({ n, x: ((x - clip.x) / clip.width) * 100, y: ((y - clip.y) / clip.height) * 100 });
    }
    image[name] = { file, marks: at };
  };
  const around = async (locator, { above = 14, below = 14, left = 34, right = 14, max = Infinity } = {}) => {
    await locator.scrollIntoViewIfNeeded();
    const b = await locator.boundingBox();
    const view = page.viewportSize();
    const y = Math.max(0, b.y - above);
    const x = Math.max(0, b.x - left);
    return {
      x, y,
      width: Math.min(view.width - x, b.width + left + right),
      height: Math.min(view.height - y, b.height + above + below, max),
    };
  };

  // ---- front page
  await page.goto(url, { waitUntil: 'networkidle' });
  await page.waitForTimeout(4500); // the letter is being marked up
  const sample = page.getByRole('button', { name: /範例/ }).first();
  label.sample = await words(sample);
  await shoot('front_small', { x: 0, y: 0, width: 1200, height: 640 });
  await shoot('front', { x: 0, y: 0, width: 1200, height: 640 }, { 1: [sample, 'above'] });

  // ---- the letter goes in
  await sample.click();
  const submit = page.locator('form button[type="submit"]').first();
  await submit.waitFor();
  label.submit = await words(submit);
  label.upload = await words(page.locator('form button').filter({ hasText: /上傳|拍照/ }).first());
  await page.setViewportSize({ width: 1200, height: 1100 });
  const form = page.locator('form').first();
  await page.evaluate(() => window.scrollTo(0, 0));
  {
    // From the service date down to the button; the letter itself is on the next pages.
    const box = await form.boundingBox();
    const date = await page.locator('label[for="letter-service-date"]').boundingBox();
    const s = await submit.boundingBox();
    const top = date.y - 18;
    await shoot('input', { x: box.x - 26, y: top, width: box.width + 52, height: s.y + s.height + 20 - top }, { 2: [submit, 'before'] });
  }

  // ---- three answers
  await submit.click();
  const deadline = page.getByTestId('letter-deadline');
  await deadline.waitFor({ timeout: 90_000 });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForTimeout(500);
  await shoot('result', { x: 0, y: 56, width: 1200, height: 640 }, {
    3: [page.locator('h1').first(), 'after'],
    4: [deadline.getByText(/還有 .*天/).first(), 'after'], // beside the title it would lie on the date
    5: [page.locator('[role="region"] h2').first(), 'after'],
  });

  const issue = page.getByTestId('letter-issue').last();
  const show = issue.getByRole('button').first();
  label.show = await words(show);
  await show.click();
  await page.waitForTimeout(700);
  {
    const a = await around(issue, { above: 18, below: 18 });
    await shoot('issue', { ...a, x: Math.max(0, a.x), width: 1200 - Math.max(0, a.x) - 20 }, { 6: [show, 'after'] });
  }
  const check = page.getByTestId('letter-check');
  await shoot('check', await around(check, { left: 14 }), { 7: [check.locator('p').first(), 'after'] });
  const takeaway = page.locator('section[aria-labelledby="letter-takeaway"]');
  await shoot('takeaway', await around(takeaway, { left: 14 }));

  // ---- a photo instead of typing: a new visitor, straight to an empty page
  await context.clearCookies();
  await page.evaluate(() => {
    localStorage.clear();
    sessionStorage.clear();
  });
  await page.goto(url, { waitUntil: 'networkidle' });
  await page.locator('main button').first().click();
  const picker = page.getByTestId('letter-file');
  await picker.waitFor({ state: 'attached' });
  if (/image\//.test((await picker.getAttribute('accept')) || '')) {
    await picker.setInputFiles(join(samples, '翻拍的通知函.jpg'));
    const compare = page.getByTestId('letter-compare');
    // Either the text to compare, or a sentence about why not.
    await compare.or(page.getByRole('alert')).first().waitFor({ timeout: 90_000 });
    if (await compare.count()) {
      has.photo = true;
      const pane = page.getByTestId('letter-photo');
      await page.setViewportSize({ width: 1200, height: 1300 }); // all of it, clear of the sticky bar
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.waitForTimeout(600);
      const p = await pane.boundingBox();
      const c = await compare.boundingBox();
      const f = await form.boundingBox();
      const bottom = Math.max(p.y + p.height, c.y + c.height) + 14;
      await shoot('photo', { x: f.x - 16, y: p.y - 14, width: f.width + 32, height: bottom - p.y + 14 }, { 8: [compare.locator('p').first(), 'after'] });
    }
  }
  if (!has.photo) console.warn('   WARNING: the product did not read the photo; the guide goes without that part');

  if (problems.length) throw new Error(`the pages reported: ${problems.join(' | ')}`);
  writeFileSync(notes, JSON.stringify({ label, image, has }, null, 1), 'utf-8');
}

async function print() {
  const escape = (s) => s.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[c]);
  let html = readFileSync(join(HERE, 'guide.html'), 'utf-8').replace(/<!--[\s\S]*?-->/g, '');
  html = html.replace(/\{\{([#^])(\w+)\}\}([\s\S]*?)\{\{\/\2\}\}/g, (_, kind, name, body) =>
    Boolean(has[name]) === (kind === '#') ? body : ''
  );
  html = html.replace(/\{\{img:(\w+)\}\}/g, (_, name) => {
    const it = image[name];
    if (!it) throw new Error(`no picture called ${name}`);
    const marks = it.marks.map((m) => `<span class="mark" style="left:${m.x.toFixed(2)}%;top:${m.y.toFixed(2)}%">${m.n}</span>`);
    return `<img src="${pathToFileURL(it.file).href}" alt="${ALT[name] ?? 'PatentMind 的畫面'}">${marks.join('')}`;
  });
  html = html.replace(/\{\{t:(\w+)\}\}/g, (_, name) => {
    if (!label[name]) throw new Error(`no words for ${name}`);
    return escape(label[name]);
  });
  html = html.replaceAll('{{window}}', escape(readFileSync(windowFile, 'utf-8').trim()));
  const file = join(work, 'guide.html');
  writeFileSync(file, html, 'utf-8');

  const sheet = await browser.newPage();
  await sheet.goto(pathToFileURL(file).href, { waitUntil: 'load' });
  // A page that runs over would be cut off without a word.
  const over = await sheet.evaluate(() =>
    [...document.querySelectorAll('.page')]
      .map((p, i) => {
        const foot = p.querySelector('.foot').getBoundingClientRect().top;
        const last = Math.max(...[...p.children].filter((c) => !c.classList.contains('foot')).map((c) => c.getBoundingClientRect().bottom));
        return { page: i + 1, mm: Math.round(((foot - last) / 96) * 25.4) };
      })
  );
  for (const o of over) console.log(`   page ${o.page}: ${o.mm} mm left`);
  if (over.some((o) => o.mm < 0)) throw new Error('a page of the guide runs over its end');
  await sheet.pdf({ path: out, format: 'A4', printBackground: true, preferCSSPageSize: true });
  console.log(`   printed ${out}`);
}
