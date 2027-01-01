import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';

/**
 * The page's texts, one language at a time: nobody downloads the one they do not read.
 * Both languages carry the same keys (i18n.test.js), so none falls back on the other.
 */
const TEXTS = {
  'zh-TW': () => import('../locales/zh-TW.js'),
  en: () => import('../locales/en.js'),
};
const LANG_STORAGE_KEY = 'pm.lang'; // also read by index.html, before anything is drawn

/** The value for `<html lang>`: the script is what screen readers and fonts go by. */
const htmlLangFor = (lng) => (lng === 'en' ? 'en' : 'zh-Hant');

function savedLanguage() {
  try {
    const saved = window.localStorage.getItem(LANG_STORAGE_KEY);
    if (saved in TEXTS) return saved;
  } catch {
    /* no storage (private window): the default will do */
  }
  return 'zh-TW';
}

i18n.use(initReactI18next).init({
  resources: {},
  lng: savedLanguage(),
  fallbackLng: false,
  defaultNS: 'common',
  ns: ['common'],
  interpolation: { escapeValue: false },
  react: { useSuspense: false },
});

/** Whether the page was opened on the very computer it runs on. */
export const onThisComputer = (name = window.location.hostname) =>
  /^(localhost|.+\.localhost|127(\.\d+){3}|\[::1\])$/.test(name);

async function load(lng) {
  if (i18n.hasResourceBundle(lng, 'common')) return;
  const { default: parts } = await TEXTS[lng]();
  // What the web trial, or a page opened from another computer, has to say differently.
  let more = null;
  if (import.meta.env.MODE === 'trial') more = await import('../trial/texts.js');
  else if (!onThisComputer()) more = await import('../locales/host.js');
  // A key that stands in two parts keeps the later one.
  for (const part of [...parts, ...(more ? [more.default[lng]] : [])]) {
    i18n.addResourceBundle(lng, 'common', part, true, true);
  }
}

/** Settles once the reader's language can be shown; nothing is drawn before. */
export const ready = load(i18n.language);

/** Switches the page to `lng` and keeps the choice for the next visit. */
export async function setLanguage(lng) {
  await load(lng);
  await i18n.changeLanguage(lng);
  document.documentElement.lang = htmlLangFor(lng);
  try {
    window.localStorage.setItem(LANG_STORAGE_KEY, lng);
  } catch {
    /* no storage: the choice holds until the page is closed */
  }
}

export default i18n;
