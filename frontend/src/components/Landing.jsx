import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router';
import { ArrowRight, Check, Loader2, Lock, ShieldX } from 'lucide-react';

import { api } from '../api/client.js';
import { setLanguage } from '../lib/i18n.js';
import { SOURCE_CODE, TRIAL } from '../lib/trial.js';
import { cn } from '../lib/utils';
import { Button } from './ui/button.jsx';

// On one person's own computer (packaging/build.py) there is nothing to sign in to.
const ACCOUNTS = import.meta.env.VITE_ACCOUNTS !== 'none';

/**
 * The public front page. One idea: someone reads the letter with you.
 *
 * It speaks to a person who filed on their own and just got a letter from the
 * patent office. The headline answers the first fear ("have I been refused?")
 * with the office's own statistics, and beside it lies the letter itself — set
 * in the typeface of Taiwanese official documents — being marked up line by
 * line, plain words appearing in the margin. No identity picker: whoever has an
 * account signs in at /login, and where one is needed the start button leads there.
 */
export default function Landing({ onSession }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(null); // 'start' | 'sample'
  const [error, setError] = useState(null);

  async function start(kind) {
    setBusy(kind);
    setError(null);
    try {
      onSession(await api.guest(), { sample: kind === 'sample' });
    } catch (e) {
      if (e?.status === 404) return navigate('/login'); // no guests on this host
      setError(e?.status ? t('front.unavailable') : t('errors.network'));
      setBusy(null);
    }
  }

  return (
    <div className="bg-surface-raised text-fg flex min-h-screen flex-col">
      <PublicHeader>
        {TRIAL ? (
          <a href={SOURCE_CODE} className={HEADER_LINK}>
            {t('front.source_code')}
          </a>
        ) : (
          ACCOUNTS && <HeaderLink to="/login">{t('front.sign_in')}</HeaderLink>
        )}
      </PublicHeader>

      <main className="flex-1">
        {/* Words on white, the letter on a desk: the split runs to the window's
            edge and the paper overlaps it slightly, so it reads as an object. */}
        <section className="lg:bg-[linear-gradient(90deg,transparent_46.5%,var(--cw-surface)_46.5%)]">
          <div
            className={cn(
              WRAP,
              'grid items-center gap-x-10 gap-y-12 pt-12 pb-16 lg:min-h-[calc(100vh-3.5rem)] lg:grid-cols-[minmax(0,29.5rem)_minmax(0,1fr)] lg:py-8'
            )}
          >
            <div>
              <h1 className="text-fg text-[2.75rem] leading-[1.14] font-bold tracking-[-0.03em] sm:text-6xl xl:text-[4.25rem]">
                {t('front.title_1')}
                <br />
                {t('front.title_2')}
              </h1>
              <p className="text-fg-secondary mt-6 text-lg leading-[1.75]">
                {t('front.lead_before')}
                <strong className="text-fg font-semibold">{t('front.lead_fact')}</strong>
                {t('front.lead_after')}
              </p>
              <div className="mt-8 flex flex-wrap items-center gap-x-6 gap-y-3">
                <Button
                  size="lg"
                  className="h-13 rounded-full px-7 text-lg shadow-none"
                  onClick={() => start(TRIAL ? 'sample' : 'start')}
                  disabled={busy !== null}
                >
                  {busy === (TRIAL ? 'sample' : 'start') && (
                    <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />
                  )}
                  {t('front.start')}
                </Button>
                {TRIAL ? (
                  <Button asChild variant="link" className="px-0 text-lg">
                    <a href={SOURCE_CODE}>
                      {t('front.install')}
                      <ArrowRight className="h-5 w-5" aria-hidden="true" />
                    </a>
                  </Button>
                ) : (
                  <Button
                    variant="link"
                    className="px-0 text-lg"
                    onClick={() => start('sample')}
                    disabled={busy !== null}
                  >
                    {t('front.sample')}
                    {busy === 'sample' ? (
                      <Loader2 className="h-5 w-5 animate-spin" aria-hidden="true" />
                    ) : (
                      <ArrowRight className="h-5 w-5" aria-hidden="true" />
                    )}
                  </Button>
                )}
              </div>
              {error && (
                <p role="alert" className="text-danger mt-4 text-sm">
                  {error}
                </p>
              )}
              <p className="text-fg-muted mt-6 text-sm">{t('front.terms')}</p>
            </div>

            <AnnotatedLetter />
          </div>
        </section>

        <Reasons />
        {ACCOUNTS && <OfficeBand />}
      </main>

      <footer className="bg-surface text-fg-muted px-5 py-8 text-center text-xs leading-relaxed">
        <p>{t('front.source')}</p>
        <p className="mt-1">{t('letter.disclaimer')}</p>
        <p className="mt-1">{t('front.footer')}</p>
      </footer>
    </div>
  );
}

/** Dark glass bar shared by the signed-out pages. */
export function PublicHeader({ children }) {
  const { t, i18n } = useTranslation();
  const isZh = (i18n.language || 'zh').startsWith('zh');
  return (
    <header className="glass-nav sticky top-0 z-40 text-white">
      <div className="mx-auto flex h-14 max-w-[1240px] items-center justify-between gap-3 px-5 sm:px-8">
        <Link
          to="/"
          className="flex items-center gap-2.5 rounded-lg focus-visible:ring-2 focus-visible:ring-white/60 focus-visible:outline-hidden"
        >
          <span
            className="from-navy-400 to-navy-600 flex h-8 w-8 items-center justify-center rounded-[9px] bg-gradient-to-b text-xs font-bold tracking-tight"
            aria-hidden="true"
          >
            PM
          </span>
          <span className="text-base font-semibold tracking-tight">{t('app_title')}</span>
        </Link>
        <div className="flex items-center gap-1">
          <button
            type="button"
            lang={isZh ? 'en' : 'zh-Hant-TW'}
            onClick={() => setLanguage(isZh ? 'en' : 'zh-TW')}
            className={HEADER_LINK}
          >
            {isZh ? 'English' : '中文'}
          </button>
          {children}
        </div>
      </div>
    </header>
  );
}

const HEADER_LINK =
  'rounded-full px-3 py-1.5 text-sm text-white/90 hover:bg-white/10 hover:text-white focus-visible:ring-2 focus-visible:ring-white/60 focus-visible:outline-hidden';

export function HeaderLink({ to, children }) {
  return (
    <Link to={to} className={HEADER_LINK}>
      {children}
    </Link>
  );
}

// One content width for every band of the page, so left edges line up.
const WRAP = 'mx-auto w-full max-w-[1240px] px-5 sm:px-8';

const BAND_BUTTON =
  'mt-7 inline-flex h-12 items-center rounded-full bg-white px-6 text-base font-medium text-black transition-opacity hover:opacity-90 focus-visible:ring-2 focus-visible:ring-white/60 focus-visible:ring-offset-2 focus-visible:ring-offset-black focus-visible:outline-hidden';

// When each passage is marked, in seconds. Reading order, unhurried.
const BEAT = { when: 0.5, says: 1.5, fine: 2.5 };

/**
 * The letter and its margin notes share one grid, so a note always sits beside
 * the passage it explains, at any width. The paper is a background spanning
 * every row of the first column.
 */
function AnnotatedLetter() {
  const { t } = useTranslation();
  const L = (k) => t(`front.letter.${k}`);
  return (
    <figure className="relative" aria-label={L('label')}>
      <div className="grid sm:grid-cols-[minmax(0,1fr)_14.25rem]">
        <div
          aria-hidden="true"
          className="col-start-1 row-start-1 row-end-5 rounded-[3px] bg-white shadow-[0_1px_2px_rgb(0_0_0/0.10),0_30px_60px_-20px_rgb(0_0_0/0.32)] ring-1 ring-black/5 max-sm:hidden"
        />

        <Row row={1} className="pt-9">
          <p className="text-center text-[1.05rem] leading-relaxed tracking-[0.14em]">
            {L('head_1')}
          </p>
          <p className="text-center text-[1.05rem] leading-relaxed tracking-[0.14em]">
            {L('head_2')}
          </p>
          <p className="mt-4">{L('to')}</p>
          <p>{L('date')}</p>
        </Row>

        <Row row={2} className="pt-3">
          {L('when_before')}
          <Mark at={BEAT.when}>{L('when_mark')}</Mark>
        </Row>
        <Note row={2} at={BEAT.when}>
          <span className="text-fg block text-2xl font-bold tracking-tight">{L('when_note')}</span>
          <span className="text-fg-muted mt-0.5 block text-sm">{L('when_why')}</span>
        </Note>

        <Row row={3} className="pt-3">
          {L('says_before')}
          <Mark at={BEAT.says}>{L('says_mark')}</Mark>
        </Row>
        <Note row={3} at={BEAT.says}>
          <span className="text-fg block text-[1.0625rem] leading-relaxed font-medium">
            {L('says_note')}
          </span>
        </Note>

        <Row row={4} className="pt-3 pb-10">
          {L('fine_before')}
          <Mark at={BEAT.fine}>{L('fine_mark')}</Mark>
          {L('fine_after')}
        </Row>
        <Note row={4} at={BEAT.fine}>
          <span className="text-fg flex items-start gap-1.5 text-[1.0625rem] leading-relaxed font-medium">
            <Check
              className="text-success mt-1 h-5 w-5 shrink-0"
              strokeWidth={2.5}
              aria-hidden="true"
            />
            {L('fine_note')}
          </span>
        </Note>
      </div>
      <figcaption className="text-fg-muted mt-5 text-xs">{L('caption')}</figcaption>
    </figure>
  );
}

// Explicit rows: the paper already occupies the first column of all four, and
// auto-placement would push the text below it.
const ROW = { 1: 'sm:row-start-1', 2: 'sm:row-start-2', 3: 'sm:row-start-3', 4: 'sm:row-start-4' };

function Row({ row, className, children }) {
  return (
    <div
      className={cn(
        'font-kai relative px-8 text-[0.98rem] leading-[1.95] text-[#1d1d1f] max-sm:bg-white max-sm:ring-1 max-sm:ring-black/5 sm:col-start-1',
        ROW[row],
        className
      )}
    >
      {children}
    </div>
  );
}

function Mark({ at, children }) {
  return (
    <mark className="sweep text-inherit" style={{ animationDelay: `${at}s` }}>
      {children}
    </mark>
  );
}

/** A margin note: a short rule from the paper's edge, then plain words. */
function Note({ row, at, children }) {
  return (
    <div
      className={cn(
        'note-in max-sm:bg-brand-soft relative flex items-center text-balance max-sm:my-2 max-sm:rounded-lg max-sm:px-4 max-sm:py-3 sm:col-start-2 sm:pl-12',
        ROW[row]
      )}
      style={{ animationDelay: `${at + 0.45}s` }}
    >
      <span
        aria-hidden="true"
        className="bg-accent before:bg-accent absolute top-1/2 left-0 hidden h-px w-9 before:absolute before:-top-[3px] before:-left-[3px] before:h-[7px] before:w-[7px] before:rounded-full sm:block"
      />
      <p>{children}</p>
    </div>
  );
}

/** Why it can be trusted — each claim next to the piece of the product that keeps it. */
function Reasons() {
  const { t } = useTranslation();
  const R = (k) => t(`front.reasons.${k}`);
  return (
    <section className="border-line-subtle bg-surface-raised border-t py-20 sm:py-28">
      <div className={WRAP}>
        <h2 className="text-fg max-w-3xl text-3xl leading-tight font-bold tracking-[-0.025em] text-balance sm:text-5xl">
          {R('title_1')}
          <br className="sm:hidden" />
          {R('title_2')}
        </h2>
        <div className="mt-12 grid gap-x-8 gap-y-12 lg:grid-cols-3">
          <Reason title={R('source_t')} body={R('source_b')}>
            <p className="text-fg flex items-center gap-2 text-sm font-medium">
              <ShieldX className="text-danger h-5 w-5 shrink-0" aria-hidden="true" />
              {R('source_demo_1')}
            </p>
            <p className="text-fg-muted mt-2 text-[0.95rem] leading-relaxed">
              <del className="decoration-danger/70">{R('source_demo_2')}</del>
            </p>
            <p className="text-danger mt-1.5 text-sm">{R('source_demo_3')}</p>
          </Reason>
          <Reason title={R('date_t')} body={R('date_b')}>
            <ol className="divide-line-subtle divide-y text-sm">
              {[1, 2, 3].map((n) => (
                <li
                  key={n}
                  className="flex items-baseline justify-between gap-3 py-2 first:pt-0 last:pb-0"
                >
                  <span className="text-fg-secondary">{R(`date_step_${n}`)}</span>
                  <span
                    className={cn(
                      'tabular-nums',
                      n === 3 ? 'text-fg font-semibold' : 'text-fg-muted'
                    )}
                  >
                    {R(`date_val_${n}`)}
                  </span>
                </li>
              ))}
            </ol>
          </Reason>
          <Reason title={R('local_t')} body={R('local_b')}>
            <div className="flex h-full items-center gap-4">
              <span className="bg-fg text-surface-raised flex h-12 w-12 shrink-0 items-center justify-center rounded-full">
                <Lock className="h-5 w-5" aria-hidden="true" />
              </span>
              <p className="text-fg-secondary text-[0.95rem] leading-relaxed">{R('local_demo')}</p>
            </div>
          </Reason>
        </div>
      </div>
    </section>
  );
}

function Reason({ title, body, children }) {
  return (
    <div>
      <div className="rounded-brand bg-surface flex h-40 flex-col justify-center px-6">
        <div>{children}</div>
      </div>
      <h3 className="text-fg mt-6 text-xl font-semibold tracking-tight">{title}</h3>
      <p className="text-fg-secondary mt-2 text-base leading-relaxed">{body}</p>
    </div>
  );
}

const PROMISES = ['stays', 'line', 'trail', 'backup'];

/** For schools and companies: one computer of their own, for everybody there. */
function OfficeBand() {
  const { t } = useTranslation();
  return (
    <section className="bg-black text-white">
      <div
        className={cn(
          WRAP,
          'grid gap-x-16 gap-y-12 py-20 lg:grid-cols-[minmax(0,30rem)_minmax(0,1fr)] lg:py-24'
        )}
      >
        <div>
          <h2 className="text-3xl leading-tight font-bold tracking-[-0.025em] sm:text-[2.6rem]">
            {t('front.office.title_1')}
            <br />
            {t('front.office.title_2')}
          </h2>
          <p className="mt-4 text-lg leading-relaxed text-white/70">{t('front.office.body')}</p>
          {TRIAL ? (
            <a href={`${SOURCE_CODE}#readme`} className={BAND_BUTTON}>
              {t('front.office.install')}
            </a>
          ) : (
            <Link to="/login" className={BAND_BUTTON}>
              {t('front.sign_in')}
            </Link>
          )}
        </div>
        <dl className="grid content-start gap-x-12 gap-y-9 sm:grid-cols-2">
          {PROMISES.map((key) => (
            <div key={key} className="border-t border-white/20 pt-4">
              <dt className="text-lg font-semibold">{t(`front.office.${key}_t`)}</dt>
              <dd className="mt-1.5 leading-relaxed text-white/70">{t(`front.office.${key}_b`)}</dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  );
}
