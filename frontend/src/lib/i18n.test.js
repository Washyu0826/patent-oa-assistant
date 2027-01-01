import { afterEach, describe, expect, it } from 'vitest';

import en from '../locales/en.js';
import host from '../locales/host.js';
import zhTW from '../locales/zh-TW.js';
import i18n, { onThisComputer, setLanguage } from './i18n.js';

const keys = (texts, path = '') =>
  Object.entries(texts).flatMap(([key, value]) =>
    typeof value === 'object' ? keys(value, `${path}${key}.`) : [`${path}${key}`]
  );
// English writes a singular and a plural where Chinese has one form.
const keysOf = (parts) =>
  new Set(parts.flatMap((p) => keys(p)).map((k) => k.replace(/_(one|other)$/, '')));

const slots = (parts) => {
  const found = new Map();
  const walk = (texts, path) =>
    Object.entries(texts).forEach(([key, value]) => {
      const at = `${path}${key}`;
      if (typeof value === 'object') walk(value, `${at}.`);
      else {
        const base = at.replace(/_(one|other)$/, '');
        const names = [...value.matchAll(/\{\{(\w+)\}\}/g)].map((m) => m[1]);
        found.set(base, new Set([...(found.get(base) || []), ...names]));
      }
    });
  parts.forEach((p) => walk(p, ''));
  return found;
};

describe('the page texts', () => {
  it('has the same keys in both languages: nothing falls back on the other one', () => {
    expect([...keysOf(zhTW)].sort()).toEqual([...keysOf(en)].sort());
  });

  it('fills in only names the other language knows as well', () => {
    const [zh, other] = [slots(zhTW), slots(en)];
    // "one sentence" needs no number, and English says "the letter" where Chinese names it.
    const optional = ['count', 'doc'];
    const odd = [...zh.keys()].filter((key) =>
      [...zh.get(key).symmetricDifference(other.get(key))].some((n) => !optional.includes(n))
    );
    expect(odd).toEqual([]);
  });
});

describe('a page opened from another computer', () => {
  it('knows where it is', () => {
    const here = ['localhost', 'pm.localhost', '127.0.0.1', '127.1.2.3', '[::1]'];
    const elsewhere = ['patent.example.org', '192.168.1.20', 'localhost.example.org', '10.127.0.1'];
    expect(here.filter((name) => !onThisComputer(name))).toEqual([]);
    expect(elsewhere.filter((name) => onThisComputer(name))).toEqual([]);
  });

  it('never says that the notice stays on the computer in front of the reader', () => {
    // Nor that there is a folder to delete: what remains is with the organisation.
    const said = {
      'zh-TW': [zhTW, /這台電腦|你自己的電腦|整個資料夾/],
      en: [en, /this computer|your own machine|delete the PatentMind folder/i],
    };
    for (const [lng, [parts, mine]] of Object.entries(said)) {
      const texts = new Map();
      const walk = (tree, path) =>
        Object.entries(tree).forEach(([key, value]) =>
          typeof value === 'object'
            ? walk(value, `${path}${key}.`)
            : texts.set(`${path}${key}`, value)
        );
      parts.forEach((part) => walk(part, ''));
      const known = new Set(texts.keys());
      walk(host[lng], '');
      expect([...texts.keys()].filter((key) => !known.has(key))).toEqual([]); // no misspelt key
      expect([...texts].filter(([, text]) => mine.test(text))).toEqual([]);
    }
  });
});

describe('the language of the page', () => {
  afterEach(() => setLanguage('zh-TW'));

  it('fetches the other language when it is chosen, and keeps the choice', async () => {
    expect(i18n.hasResourceBundle('en', 'common')).toBe(false);
    await setLanguage('en');
    expect(i18n.t('front.title_1')).toBe('A notice is not');
    expect(document.documentElement.lang).toBe('en');
    expect(window.localStorage.getItem('pm.lang')).toBe('en');
    await setLanguage('zh-TW');
    expect(i18n.t('front.title_1')).toBe('收到通知函，');
    expect(document.documentElement.lang).toBe('zh-Hant');
  });
});
