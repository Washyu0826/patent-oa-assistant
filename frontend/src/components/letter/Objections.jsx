import { useTranslation } from 'react-i18next';
import { Hourglass, Loader2, RotateCcw, ShieldCheck, ShieldX } from 'lucide-react';

import { claimRanges, isDemoModel, modelName } from '../../lib/letter.js';
import { cn } from '../../lib/utils';
import { Badge } from '../ui/badge.jsx';
import { Button } from '../ui/button.jsx';
import { Card } from '../ui/card.jsx';
import { Comparison, Original, ShowInLetter } from './Comparison.jsx';

/**
 * What the examiner objects to, one card per objection. The cards stand there at
 * once, from what rules read; the model's sentences come in as they pass the check, and
 * after them the examiner's comparison with the cited documents.
 */
export function Objections({
  ex,
  cards,
  reading,
  ahead,
  busy,
  broken,
  unanswered,
  publications,
  notes,
  target,
  focus,
  onShow,
  onRetry,
  doc,
}) {
  const { t } = useTranslation();
  if (!cards.length && !reading && !broken && !unanswered) return null;
  // A term is explained where the reader first meets it, not on every card.
  const firstWith = {};
  cards.forEach((c, n) => c.grounds.forEach((g) => (firstWith[g] ??= n)));
  const firstCompared = cards.findIndex((c) => c.tables.length > 0 || c.together);
  return (
    <section aria-labelledby="letter-issues">
      <h2 id="letter-issues" className="text-fg text-xl font-bold tracking-tight sm:text-2xl">
        {t('letter.issues.title')}
      </h2>
      <p className="text-fg-muted mt-1 mb-3 text-sm">{t('letter.issues.lead')}</p>
      <NotRead ex={ex} doc={doc} />
      {reading && <Progress cards={cards} ahead={ahead} doc={doc} />}
      {!reading && (broken || unanswered > 0) && (
        <div
          role="alert"
          data-testid="letter-no-answer"
          className="bg-warning-soft rounded-brand mb-3 flex flex-wrap items-center justify-between gap-x-6 gap-y-3 px-5 py-4"
        >
          <div className="min-w-0 flex-1 basis-72">
            <p className="text-warning text-base font-medium">
              {broken
                ? t('letter.issues.broken')
                : busy
                  ? t('letter.issues.busy')
                  : t('letter.issues.no_answer', { count: unanswered })}
            </p>
            <p className="text-fg-secondary mt-0.5 text-sm">
              {t(busy && !broken ? 'letter.issues.busy_body' : 'letter.issues.no_answer_body')}
            </p>
          </div>
          <Button variant="outline" onClick={onRetry}>
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
            {t('letter.issues.retry')}
          </Button>
        </div>
      )}
      <ol className="flex flex-col gap-3">
        {cards.map((card, n) => (
          <li key={n}>
            <Objection
              card={card}
              n={n + 1}
              terms={card.grounds.filter((g) => g !== 'other')}
              isNew={(g) => firstWith[g] === n}
              focus={focus}
              onShow={onShow}
              doc={doc}
            >
              <Comparison
                card={card}
                reading={reading}
                publications={publications}
                first={n === firstCompared}
                notes={notes}
                target={target}
                onShow={onShow}
                doc={doc}
              />
            </Objection>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** The claims are counted: one that nobody mentions would look like one without a problem. */
function NotRead({ ex, doc }) {
  const { t } = useTranslation();
  const claims = claimRanges(ex.unread_claims, t('letter.comma'));
  const what = !ex.objections.length
    ? ex.issues.length > 0 && 'layout'
    : claims
      ? 'claims'
      : !ex.total_claims && 'total';
  if (!what) return null;
  return (
    <div className="bg-warning-soft rounded-brand mb-3 px-5 py-4" data-testid="letter-not-read">
      <p className="text-warning text-base font-medium">
        {t(`letter.issues.not_read.${what}`, { claims, doc })}
      </p>
      <p className="text-fg-secondary mt-0.5 text-sm">
        {t(`letter.issues.not_read.${what}_body`, { total: ex.total_claims, doc })}
      </p>
    </div>
  );
}

function Progress({ cards, ahead, doc }) {
  const { t } = useTranslation();
  if (ahead > 0) {
    return (
      <p
        role="status"
        data-testid="letter-ahead"
        className="text-fg-secondary mb-4 flex items-start gap-2 text-base"
      >
        <Hourglass className="mt-1 h-4 w-4 shrink-0" aria-hidden="true" />
        {t('letter.issues.ahead', { count: ahead })}
      </p>
    );
  }
  const total = cards.length;
  const asked = cards.filter((c) => c.state === 'read').length;
  const tables = cards.flatMap((c) => c.tables);
  const sorted = tables.filter((table) => table.asked).length;
  const comparing = total > 0 && asked === total && sorted < tables.length;
  return (
    <div className="mb-4" data-testid="letter-progress">
      <p role="status" className="text-fg-secondary flex items-center gap-2 text-base">
        <Loader2 className="h-4 w-4 shrink-0 animate-spin" aria-hidden="true" />
        {comparing
          ? t('letter.issues.progress_tables', { total, sorted, tables: tables.length })
          : total
            ? t('letter.issues.progress', { total, asked })
            : t('letter.issues.reading_all', { doc })}
      </p>
      {total > 1 && (
        <div aria-hidden="true" className="bg-line mt-2 h-1 overflow-hidden rounded-full">
          <div
            className="bg-accent h-full rounded-full transition-[width] duration-500"
            style={{ width: `${((asked + sorted) / (total + tables.length)) * 100}%` }}
          />
        </div>
      )}
    </div>
  );
}

const sameSpan = (a, b) => Boolean(a && b) && a[0] === b[0] && a[1] === b[1];

function Objection({ card, n, terms, isNew, focus, onShow, doc, children }) {
  const { t } = useTranslation();
  const list = (numbers) => claimRanges(numbers, t('letter.comma'));
  const claims = list(card.claims);
  return (
    <Card
      className={cn('p-5', card.state === 'waiting' && 'opacity-60')}
      data-testid="letter-objection"
      data-state={card.state}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h3 className="text-fg text-base font-semibold">
          <span className="text-fg-muted mr-2.5 font-normal">
            {t('letter.issues.point', { n })}
          </span>
          {t('letter.issues.claims', { claims: claims || '—' })}
        </h3>
        <p className="text-fg-muted text-sm">
          {[...terms.map((g) => t(`letter.ground.${g}.term`)), ...card.laws].join(' · ')}
        </p>
      </div>

      {card.state === 'reading' && (
        <p className="text-fg-secondary mt-3 flex items-center gap-2 text-base">
          <Loader2 className="text-fg-link h-4 w-4 shrink-0 animate-spin" aria-hidden="true" />
          {t('letter.issues.reading')}
        </p>
      )}
      {card.state === 'waiting' && (
        <p className="text-fg-muted mt-3 text-base">{t('letter.issues.waiting')}</p>
      )}

      {card.sentences.map((i) => (
        <Sentence
          key={i.index}
          issue={i}
          // Said again only where one card holds sentences about different claims.
          claims={list(i.claims) === claims ? '' : list(i.claims)}
          active={sameSpan(i.span, focus)}
          onShow={onShow}
          doc={doc}
        />
      ))}

      {card.left && (
        <div className="bg-warning-soft mt-4 rounded-lg px-3.5 py-3" data-testid="letter-uncovered">
          <p className="text-warning text-base font-medium">
            {card.left.length
              ? t('letter.issues.left', { claims: list(card.left) })
              : t('letter.issues.left_all')}
          </p>
          <p className="text-fg-secondary mt-0.5 text-sm">{t('letter.issues.left_body')}</p>
          <Original className="mt-2">{card.text}</Original>
        </div>
      )}

      {children}

      {terms.filter(isNew).map((g) => (
        <p key={g} className="text-fg-secondary mt-3 text-sm">
          <span className="text-fg font-medium">{t(`letter.ground.${g}.term`)}</span>
          {'　'}
          {t(`letter.ground.${g}.text`)}
        </p>
      ))}

      {!card.left && card.text && (
        <details className="mt-3 text-sm">
          <summary className="text-fg-link w-fit cursor-pointer select-none">
            {t('letter.issues.whole')}
          </summary>
          <Original className="mt-2">{card.text}</Original>
        </details>
      )}
    </Card>
  );
}

/** One plain sentence with the passage it rests on right under it. */
function Sentence({ issue, claims, active, onShow, doc }) {
  const { t } = useTranslation();
  return (
    <div className="page-enter mt-4" data-testid="letter-issue">
      {claims && (
        <p className="text-fg-link text-sm font-medium">{t('letter.issues.claims', { claims })}</p>
      )}
      <p className="text-fg text-lg leading-relaxed font-medium">{issue.plain}</p>
      <figure
        className={cn(
          'bg-surface-sunken/70 mt-2 rounded-lg px-3.5 py-3 transition-shadow',
          active && 'ring-accent/50 ring-2'
        )}
      >
        <figcaption className="text-fg-muted flex items-center justify-between gap-3 text-xs">
          {t('letter.issues.original', { doc })}
          <ShowInLetter span={issue.span} onShow={onShow} doc={doc} />
        </figcaption>
        <Original className="mt-1">{issue.quote}</Original>
      </figure>
    </div>
  );
}

/** What the check let through, what it took out and why. */
export function CheckReport({ ex, reading, doc }) {
  const { t } = useTranslation();
  const { issues, objections } = ex;
  const removed = ex.removed || [];
  const nothing = !reading && !issues.length && !objections.length;
  const rows = ex.tables.flatMap((table) => table.rows);
  const cells = rows.reduce((sum, row) => sum + row.said.length, 0);
  const toRead = rows.reduce((sum, row) => sum + row.to_read.length, 0);
  const refused = ex.tables.reduce((sum, t) => sum + t.refused, 0);
  if (!nothing && !issues.length && !removed.length) return null;
  const model = ex.model_used;
  return (
    <Card className="overflow-hidden" data-testid="letter-check">
      {nothing && (
        <div className="bg-warning-soft px-5 py-3.5 text-sm" data-testid="letter-nothing">
          <p className="text-warning font-medium">{t('letter.check.nothing')}</p>
          <p className="text-fg-secondary mt-0.5">{t('letter.check.nothing_body', { doc })}</p>
        </div>
      )}
      {issues.length > 0 && (
        <div className="px-5 py-4">
          <p className="text-fg flex items-center gap-2 text-base">
            <ShieldCheck className="text-success h-5 w-5 shrink-0" aria-hidden="true" />
            {t('letter.check.ok', { count: issues.length, doc })}
          </p>
          <p className="text-fg-secondary mt-1 pl-7 text-sm" data-testid="letter-read-twice">
            {t(ex.read_twice ? 'letter.check.read_twice' : 'letter.check.read_once')}
          </p>
          {objections.length > 0 && ex.total_claims > 0 && !ex.unread_claims?.length && (
            <p className="text-fg-secondary mt-1 pl-7 text-sm" data-testid="letter-counted">
              {t(
                ex.unchallenged_claims?.length
                  ? 'letter.check.counted'
                  : 'letter.check.counted_all',
                {
                  total: ex.total_claims,
                  objected: ex.challenged_claims.length,
                  clear: ex.unchallenged_claims?.length,
                }
              )}
            </p>
          )}
          {cells > 0 && (
            <p className="text-fg-secondary mt-1 pl-7 text-sm" data-testid="letter-cells">
              {t('letter.check.cells', { count: cells })}
              {toRead > 0 && t('letter.check.cells_to_read', { count: toRead })}
              {refused > 0 && t('letter.check.cells_refused', { count: refused })}
            </p>
          )}
          {model && (
            <p className="text-fg-muted mt-1 pl-7 text-sm" data-testid="letter-model">
              {isDemoModel(model)
                ? t('letter.check.model_demo')
                : t('letter.check.model', { model: modelName(model) })}
            </p>
          )}
        </div>
      )}
      {removed.length > 0 && (
        <div
          className="border-line-subtle border-t px-5 py-4 first:border-t-0"
          data-testid="letter-removed"
        >
          <p className="text-fg flex items-center gap-2 text-base font-medium">
            <ShieldX className="text-danger h-5 w-5 shrink-0" aria-hidden="true" />
            {t('letter.check.removed', { count: removed.length })}
          </p>
          <ul className="mt-2 flex flex-col gap-3 pl-7">
            {removed.map((r, i) => (
              <li key={i} className="text-base">
                {r.plain !== '—' && (
                  <del className="text-fg-muted decoration-danger/60">{r.plain}</del>
                )}
                <span className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1">
                  {Number.isInteger(r.objection) && objections.length > 1 && (
                    <span className="text-fg-muted">
                      {t('letter.issues.point', { n: r.objection + 1 })}
                    </span>
                  )}
                  <span className="text-danger">
                    {t(`letter.check.reason.${r.reason}`, { doc })}
                  </span>
                  {r.demo_injected && <Badge tone="warning">〔{t('letter.check.demo')}〕</Badge>}
                  {r.replaced && (
                    <span className="text-fg-secondary">{t('letter.check.replaced')}</span>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}
