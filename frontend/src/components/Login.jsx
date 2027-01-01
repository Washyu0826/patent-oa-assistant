import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useLocation } from 'react-router';
import { ChevronDown, ChevronRight, Loader2, LogIn } from 'lucide-react';

import { api, demoAccountsAvailable } from '../api/client.js';
import { classifyError } from '../lib/errorInfo.js';
import { cn } from '../lib/utils';
import { PublicHeader } from './Landing.jsx';
import { Button } from './ui/button.jsx';
import { Card } from './ui/card.jsx';
import { Field, Input } from './ui/field.jsx';

// Demo identities. Names stay verbatim (e2e selects the buttons by name).
const DEMO_USERS = [
  { id: 'alice', name: 'Alice', role: 'attorney' },
  { id: 'bob', name: 'Bob', role: 'paralegal' },
  { id: 'carol', name: 'Carol', role: 'it_admin' },
  { id: 'audit_dave', name: 'Dave', role: 'auditor' },
];
const DESC_KEY = { alice: 'login.user_alice', bob: 'login.user_bob', carol: 'login.user_carol', audit_dave: 'login.user_dave' };

/**
 * Sign-in with an account of this host: by password, or by a link that is mailed.
 *
 * The demo identities are a tool for whoever runs a demo, not part of the
 * product: they exist only in a build that can use them (demoAccountsAvailable)
 * and stay folded until asked for. `/login?demo` opens them directly.
 */
export default function Login({ onLogin }) {
  const { t } = useTranslation();
  const { search } = useLocation();
  const [err, setErr] = useState(null);
  const [consumingLink, setConsumingLink] = useState(false);
  const consumedRef = useRef(false);

  // Outside demo mode the backend emails `${MAGIC_LINK_BASE_URL}#token=…`
  // instead of returning the token. Landing on that link consumes it here.
  // The fragment is cleared BEFORE the call (never left in history / the
  // address bar) and the ref guards StrictMode's double effect — the token is
  // single-use, a second consume would fail and show a false error.
  useEffect(() => {
    if (consumedRef.current) return;
    const token = new URLSearchParams(window.location.hash.replace(/^#/, '')).get('token');
    if (!token) return;
    consumedRef.current = true;
    window.history.replaceState(null, '', window.location.pathname + window.location.search);
    setConsumingLink(true);
    api
      .magicConsume(token)
      .then((session) => onLogin(session))
      .catch(() => setErr(t('magic.consume_failed')))
      .finally(() => setConsumingLink(false));
  }, [onLogin, t]);

  return (
    <div className="hero-glow flex min-h-screen flex-col bg-surface text-fg">
      <PublicHeader>
        <Link
          to="/"
          className="rounded-full px-3 py-1.5 text-sm text-white/90 hover:bg-white/10 hover:text-white focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-white/60"
        >
          {t('login_page.front_page')}
        </Link>
      </PublicHeader>

      <main className="flex flex-1 items-start justify-center px-4 py-14 sm:px-6 sm:py-20">
        <div className="page-enter flex w-full max-w-md flex-col gap-6">
          <div className="text-center">
            <h1 className="text-3xl font-bold tracking-[-0.02em] text-fg sm:text-4xl">{t('login_page.title')}</h1>
            <p className="mt-3 text-base text-fg-secondary">{t('login_page.lead')}</p>
          </div>

          <Account onLogin={onLogin} />

          {consumingLink && (
            <div role="status" data-testid="magic-link-consuming" className="flex items-center justify-center gap-2 text-sm text-fg-secondary">
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              {t('magic_email.consuming')}
            </div>
          )}
          {err && (
            <div role="alert" className="rounded-brand bg-danger-soft px-4 py-3 text-sm text-danger">
              {err}
            </div>
          )}

          {demoAccountsAvailable() && (
            <DemoAccounts onLogin={onLogin} startOpen={new URLSearchParams(search).has('demo')} />
          )}
        </div>
      </main>
    </div>
  );
}

/**
 * In mock mode the gateway returns the token of the link directly (clearly labelled); a
 * real deployment emails it and the answer is the same for known and unknown accounts.
 */
function Account({ onLogin }) {
  const { t } = useTranslation();
  const [userId, setUserId] = useState('');
  const [password, setPassword] = useState('');
  const [phase, setPhase] = useState('idle'); // idle | signing_in | mailing | sent | consuming
  const [token, setToken] = useState(null);
  const [error, setError] = useState(null);
  const busy = ['signing_in', 'mailing', 'consuming'].includes(phase);

  async function attempt(doing, action) {
    setPhase(doing);
    setError(null);
    setToken(null);
    try {
      await action(userId.trim());
    } catch (e) {
      const said = { 401: 'login_page.wrong', 429: 'login_page.too_often' }[e?.status];
      setError(said ? t(said) : classifyError(e, t).message);
      setPhase('idle');
    }
  }

  const signIn = () =>
    attempt('signing_in', async (name) => onLogin(await api.signIn(name, password)));

  const mailLink = () =>
    attempt('mailing', async (name) => {
      const r = await api.magicRequest(name);
      // magic_token is the DEMO-ONLY escape hatch; null for unknown users
      // (the message is identical either way — enumeration-safe).
      setToken(r.magic_token || null);
      setPhase('sent');
    });

  async function consume() {
    if (!token) return;
    setPhase('consuming');
    setError(null);
    try {
      onLogin(await api.magicConsume(token));
    } catch {
      setError(t('magic.consume_failed'));
      setPhase('sent');
    }
  }

  return (
    <Card className="p-6">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          signIn();
        }}
        className="flex flex-col gap-5"
      >
        <Field label={t('login_page.account')}>
          <Input
            value={userId}
            onChange={(e) => setUserId(e.target.value)}
            placeholder={t('login_page.account_placeholder')}
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            className="h-11 text-base"
          />
        </Field>
        <Field label={t('login_page.password')}>
          <Input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            className="h-11 text-base"
          />
        </Field>
        <Button
          type="submit"
          size="lg"
          className="w-full"
          disabled={!userId.trim() || !password || busy}
        >
          {phase === 'signing_in' && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
          {t('login_page.sign_in')}
        </Button>
      </form>

      <p className="mt-4 text-center text-sm text-fg-secondary">
        {t('login_page.no_password')}
        <Button
          variant="link"
          size="sm"
          className="px-1.5"
          onClick={mailLink}
          disabled={!userId.trim() || busy}
        >
          {phase === 'mailing' && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
          {t('magic.request')}
        </Button>
      </p>

      {(phase === 'sent' || phase === 'consuming') && (
        <div className="mt-3 flex flex-col gap-2 text-center">
          {/* No token in the body = production shape: the link went by email. */}
          <div role="status" className="text-sm text-fg-secondary">
            {token ? t('magic.sent') : t('magic_email.sent')}
          </div>
          {token && (
            <div className="rounded-brand bg-warning-soft p-3">
              <div className="mb-1 text-xs font-semibold text-warning">{t('magic.demo_label')}</div>
              <div className="mb-2 break-all font-mono text-xs text-fg-secondary" data-testid="magic-token">
                {token}
              </div>
              <Button size="sm" onClick={consume} disabled={phase === 'consuming'}>
                {phase === 'consuming' ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : (
                  <LogIn className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
                )}
                {phase === 'consuming' ? t('magic.consuming') : t('magic.sign_in_with_link')}
              </Button>
            </div>
          )}
        </div>
      )}

      {error && (
        <div role="alert" className="mt-3 text-sm text-danger">
          {error}
        </div>
      )}
    </Card>
  );
}

function DemoAccounts({ onLogin, startOpen }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(startOpen);
  const [busy, setBusy] = useState(null);
  const [err, setErr] = useState(null);

  async function pick(uid) {
    setBusy(uid);
    setErr(null);
    try {
      onLogin(await api.login(uid));
    } catch (e) {
      // HTTP errors carry a human-readable gateway `detail`; anything without
      // a status is a network failure ("Failed to fetch") — show the
      // localized message instead of the raw browser string.
      setErr(e?.status ? e.message : t('errors.network'));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="flex flex-col gap-3">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        data-testid="demo-accounts-toggle"
        className="mx-auto inline-flex items-center gap-1 rounded-full px-3 py-1.5 text-sm text-fg-muted hover:text-fg focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-accent"
      >
        {t('login_page.demo_accounts')}
        <ChevronDown className={cn('h-4 w-4 transition-transform', open && 'rotate-180')} aria-hidden="true" />
      </button>
      {open && (
        <Card className="overflow-hidden">
          <ul className="divide-y divide-line-subtle">
            {DEMO_USERS.map((u) => (
              <li key={u.id}>
                <button
                  type="button"
                  onClick={() => pick(u.id)}
                  disabled={busy !== null}
                  aria-busy={busy === u.id}
                  className={cn(
                    'flex w-full items-center gap-3 px-4 py-3 text-left transition-colors focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary',
                    busy !== null ? 'cursor-wait opacity-60' : 'hover:bg-surface-hover'
                  )}
                >
                  <span className="min-w-0 flex-1">
                    <span className="flex flex-wrap items-baseline gap-x-2">
                      <span className="text-base font-semibold text-fg">{u.name}</span>
                      <span className="text-sm text-fg-secondary">{t(`shell.role_badge.${u.role}`)}</span>
                    </span>
                    <span className="mt-0.5 block text-sm text-fg-muted">{t(DESC_KEY[u.id])}</span>
                  </span>
                  {busy === u.id ? (
                    <Loader2 className="h-5 w-5 shrink-0 animate-spin text-brand-fg" aria-hidden="true" />
                  ) : (
                    <ChevronRight className="h-5 w-5 shrink-0 text-fg-muted" aria-hidden="true" />
                  )}
                </button>
              </li>
            ))}
          </ul>
        </Card>
      )}
      {err && (
        <div role="alert" className="rounded-brand bg-danger-soft px-4 py-3 text-sm text-danger">
          {err}
        </div>
      )}
    </div>
  );
}
