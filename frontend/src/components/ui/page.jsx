import { useEffect, useRef } from 'react';

import { cn } from '../../lib/utils';

/** One content width for the header, the navigation and every page, so their left edges line up. */
export const CONTAINER = 'mx-auto w-full max-w-[1440px] px-4 sm:px-6 lg:px-8';

const APP_TITLE = 'PatentMind';

/**
 * Page scaffolding, Apple HIG style: a Large Title, then grouped content
 * (cards, inset lists). Content settles in with the page-enter animation.
 */
export function Page({ className, children }) {
  return <div className={cn(CONTAINER, 'page-enter py-8 lg:py-10', className)}>{children}</div>;
}

/** `announce`: this header replaced another page's content; put the focus on it so a screen reader reads it. */
export function PageHeader({ title, description, actions, eyebrow, className, announce = false }) {
  const headingRef = useRef(null);
  useEffect(() => {
    if (announce) headingRef.current?.focus({ preventScroll: true });
  }, [announce]);
  // Browser-tab title follows the page (production nicety: history entries and
  // multiple firm tabs become tellable apart).
  useEffect(() => {
    if (typeof title !== 'string' || !title) return undefined;
    document.title = `${title} · ${APP_TITLE}`;
    return () => {
      document.title = APP_TITLE;
    };
  }, [title]);
  return (
    <div className={cn('mb-8 flex flex-wrap items-end justify-between gap-4', className)}>
      <div className="min-w-0">
        {eyebrow && <p className="mb-1 text-base text-fg-muted">{eyebrow}</p>}
        {/* Apple Large Title: big, bold, tight tracking. */}
        <h1
          ref={headingRef}
          tabIndex={announce ? -1 : undefined}
          className="text-3xl font-bold tracking-[-0.02em] text-balance text-fg focus:outline-hidden sm:text-4xl"
        >
          {title}
        </h1>
        {description && <p className="mt-2 max-w-3xl text-base text-pretty text-fg-secondary">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

/** A titled part of a page: heading, optional lead text, then content. */
export function Section({ id, title, description, actions, children, className }) {
  const headingId = id ? `${id}-heading` : undefined;
  return (
    <section aria-labelledby={headingId} className={cn('mb-10', className)}>
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h2 id={headingId} className="text-xl font-bold tracking-tight text-fg sm:text-2xl">
            {title}
          </h2>
          {description && <p className="mt-1 max-w-3xl text-sm text-fg-muted">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {children}
    </section>
  );
}

const FIGURE_TONE = {
  neutral: 'text-fg',
  warning: 'text-warning',
  danger: 'text-danger',
  success: 'text-success',
  confidential: 'text-confidential',
};

/**
 * Key figures as one Apple-style summary card (label over number), vertical
 * hairlines between figures. `items`: [{ label, value, tone?, hint? }].
 */
export function KeyFigures({ items, label, className }) {
  return (
    <dl
      aria-label={label}
      className={cn(
        'mb-10 grid grid-cols-2 overflow-hidden rounded-brand bg-surface-raised shadow-elev-1 sm:flex sm:divide-x sm:divide-line-subtle',
        className
      )}
    >
      {items.map((it) => (
        <div key={it.label} className="px-5 py-4 sm:flex-1">
          <dt className="text-sm text-fg-muted">{it.label}</dt>
          <dd
            className={cn(
              'mt-1 text-3xl font-semibold tabular-nums tracking-tight',
              FIGURE_TONE[it.tone || 'neutral']
            )}
          >
            {it.value}
          </dd>
          {it.hint && <dd className="mt-1 text-sm text-fg-muted">{it.hint}</dd>}
        </div>
      ))}
    </dl>
  );
}

/** Dashboard number tile — kept for the design-system page; pages use KeyFigures. */
export function Stat({ label, value, hint, tone = 'neutral', icon: Icon }) {
  return (
    <div className="rounded-brand bg-surface-raised p-4 shadow-elev-1">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm font-medium text-fg-muted">{label}</p>
        {Icon && <Icon className="h-4 w-4 text-fg-muted" strokeWidth={1.75} aria-hidden="true" />}
      </div>
      <p className={cn('mt-2 text-3xl font-semibold tabular-nums tracking-tight', FIGURE_TONE[tone] || FIGURE_TONE.neutral)}>
        {value}
      </p>
      {hint && <p className="mt-1 text-sm text-fg-muted">{hint}</p>}
    </div>
  );
}

/**
 * Apple "No Content" view: a quiet icon in a circle, a plain statement, an
 * optional next step — on a card so empty lists keep the page's rhythm.
 */
export function EmptyState({ icon: Icon, title, description, action, className }) {
  return (
    <div className={cn('rounded-brand bg-surface-raised px-6 py-12 text-center shadow-elev-1', className)}>
      {Icon && (
        <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-full bg-surface-sunken">
          <Icon className="h-5 w-5 text-fg-muted" strokeWidth={1.75} aria-hidden="true" />
        </div>
      )}
      <p className="font-medium text-fg">{title}</p>
      {description && <p className="mx-auto mt-1 max-w-md text-sm text-fg-muted">{description}</p>}
      {action && <div className="mt-4 flex justify-center">{action}</div>}
    </div>
  );
}

/** Keyboard shortcut hint. */
export function Kbd({ children }) {
  return (
    <kbd className="inline-flex min-w-6 items-center justify-center rounded border border-line-strong bg-surface-sunken px-1.5 font-mono text-xs text-fg-secondary">
      {children}
    </kbd>
  );
}
