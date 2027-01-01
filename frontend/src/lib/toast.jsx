/* eslint-disable react-refresh/only-export-components */
import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react';

// Minimal toast system: no deps, no provider. Subscribers (one — ToastViewport)
// listen for items; toast.success/.error/.info push; auto-dismiss after `duration`.

const listeners = new Set();
let counter = 0;
let items = [];

function emit() {
  for (const fn of listeners) fn(items);
}

function push(item) {
  items = [...items, item];
  emit();
}

function drop(id) {
  items = items.filter((it) => it.id !== id);
  emit();
}

function show(kind, message, opts = {}) {
  const id = ++counter;
  const duration = opts.duration ?? 3000;
  push({ id, kind, message, createdAt: Date.now() });
  if (duration > 0) setTimeout(() => drop(id), duration);
  return id;
}

export const toast = {
  success: (msg, opts) => show('success', msg, opts),
  error: (msg, opts) => show('error', msg, opts),
  info: (msg, opts) => show('info', msg, opts),
  dismiss: (id) => drop(id),
  // Tests: the store is module-level, so a toast would outlive its test.
  clear: () => {
    items = [];
    emit();
  },
};

// Apple-style glass toasts: one translucent surface, the status lives in the
// icon color only (semantic tokens → correct in dark mode for free).
const KIND_ICON = {
  success: { Icon: CheckCircle2, cls: 'text-success' },
  error: { Icon: AlertCircle, cls: 'text-danger' },
  info: { Icon: Info, cls: 'text-info' },
};

export function ToastViewport() {
  const [list, setList] = useState(items);
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
    const fn = (next) => setList(next);
    listeners.add(fn);
    setList([...items]);
    return () => listeners.delete(fn);
  }, []);

  if (!mounted || typeof document === 'undefined') return null;

  // a11y: errors interrupt (assertive), everything else is non-interrupting
  // (polite). Two separate live regions so screen readers route correctly.
  const assertive = list.filter((it) => it.kind === 'error');
  const polite = list.filter((it) => it.kind !== 'error');

  return createPortal(
    <div className="pointer-events-none fixed right-4 top-4 z-1000 flex w-[calc(100%-2rem)] max-w-sm flex-col gap-2 sm:w-auto">
      <div aria-live="assertive" aria-atomic="false" className="flex flex-col gap-2">
        {assertive.map((it) => (
          <ToastItem key={it.id} item={it} onDismiss={() => drop(it.id)} />
        ))}
      </div>
      <div aria-live="polite" aria-atomic="false" className="flex flex-col gap-2">
        {polite.map((it) => (
          <ToastItem key={it.id} item={it} onDismiss={() => drop(it.id)} />
        ))}
      </div>
    </div>,
    document.body
  );
}

function ToastItem({ item, onDismiss }) {
  const { t } = useTranslation();
  const [shown, setShown] = useState(false);

  useEffect(() => {
    const id = requestAnimationFrame(() => setShown(true));
    return () => cancelAnimationFrame(id);
  }, []);

  const { Icon, cls } = KIND_ICON[item.kind] || KIND_ICON.info;

  return (
    // No per-item role: the surrounding aria-live region (assertive/polite)
    // owns the announcement. A nested role=alert here would double-announce.
    <div
      className="liquid-glass pointer-events-auto flex items-start gap-2.5 rounded-2xl px-3.5 py-2.5 text-sm text-fg"
      style={{
        opacity: shown ? 1 : 0,
        transform: shown ? 'translateY(0) scale(1)' : 'translateY(-0.375rem) scale(0.97)',
        transition: 'opacity 220ms ease-out, transform 220ms cubic-bezier(0.16, 1, 0.3, 1)',
      }}
    >
      <Icon aria-hidden="true" className={`mt-px h-[1.125rem] w-[1.125rem] shrink-0 ${cls}`} strokeWidth={2} />
      <span className="flex-1 wrap-break-word leading-5">{item.message}</span>
      <button
        type="button"
        onClick={onDismiss}
        aria-label={t('errors.dismiss')}
        className="-mr-1 rounded-full p-0.5 text-fg-muted transition-colors hover:bg-surface-hover hover:text-fg"
      >
        <X className="h-4 w-4" aria-hidden="true" />
      </button>
    </div>
  );
}
