import { useTranslation } from 'react-i18next';
import { CalendarPlus } from 'lucide-react';

import { deadlineTone } from '../../lib/cases.js';
import { downloadLastDayIcs } from '../../lib/ics.js';
import { deadlineSteps, endsOnSaturday } from '../../lib/letter.js';
import { toast } from '../../lib/toast.jsx';
import { cn } from '../../lib/utils';
import { Button } from '../ui/button.jsx';
import { Card } from '../ui/card.jsx';

const DAYS_TONE = { error: 'text-danger', warning: 'text-warning', neutral: 'text-fg-secondary' };

/** The last day to reply, with every step that led to it, so it can be redone by hand. */
export function DeadlineCard({
  ds,
  kind,
  doc,
  day,
  application,
  periodQuote,
  serviceDate,
  onFixDate,
}) {
  const { t } = useTranslation();
  // A letter with no period we know. A date assumed here could be months off.
  if (!ds.statutory_deadline && ds.no_deadline_reason === 'unknown_period') {
    return (
      <Card className="p-5 sm:p-6" data-testid="letter-deadline">
        <h2 className="text-fg text-base font-semibold">{t('letter.deadline.title')}</h2>
        <p className="text-fg mt-1 text-2xl font-bold tracking-tight">
          {t('letter.deadline.no_period')}
        </p>
        <p className="text-fg-secondary mt-2 text-base">{t('letter.deadline.no_period_body')}</p>
        <p className="text-warning mt-2 text-base font-medium">
          {t('letter.deadline.no_period_warn')}
        </p>
      </Card>
    );
  }
  // Nothing to count from. Saying so beats a date that would be too late.
  if (!ds.statutory_deadline) {
    return (
      <Card className="p-5 sm:p-6" data-testid="letter-deadline">
        <h2 className="text-fg text-base font-semibold">{t('letter.deadline.title')}</h2>
        <p className="text-fg mt-1 text-2xl font-bold tracking-tight">
          {t('letter.deadline.unknown')}
        </p>
        <p className="text-fg-secondary mt-2 text-base">{t('letter.deadline.unknown_body')}</p>
        <Button className="mt-4" onClick={onFixDate}>
          {t('letter.deadline.unknown_cta')}
        </Button>
      </Card>
    );
  }
  const steps = deadlineSteps(ds, { kind });
  // An appeal counts by the day it arrives, a reply by the day it is sent.
  const appeal = kind === 'reexam_decision';
  const days = Number.isFinite(ds.days_remaining) ? ds.days_remaining : null;
  const daysLabel =
    days === null
      ? ''
      : days < 0
        ? t('letter.deadline.overdue', { count: -days })
        : days === 0
          ? t('letter.deadline.today')
          : t('letter.deadline.days_left', { count: days });

  return (
    <Card className="p-5 sm:p-6" data-testid="letter-deadline">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-fg text-base font-semibold">
            {t(appeal ? 'letter.deadline.title_appeal' : 'letter.deadline.title')}
          </h2>
          <p className="mt-1 flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <time
              dateTime={ds.statutory_deadline}
              className="text-fg text-3xl font-bold tracking-[-0.02em] sm:text-4xl"
            >
              {day(ds.statutory_deadline, { weekday: 'short' })}
            </time>
            <span className={cn('text-base font-medium', DAYS_TONE[deadlineTone(days)])}>
              {daysLabel}
            </span>
          </p>
        </div>
        <Button
          variant="outline"
          onClick={() => {
            const saved = downloadLastDayIcs({
              file: t('letter.deadline.ics.file'),
              uid: `${application || 'notice'}-${kind}@patentmind.local`,
              date: ds.statutory_deadline,
              title: t(`letter.deadline.ics.${kind}`),
              description: [
                application && t('letter.deadline.ics.application', { number: application }),
                ds.safe_deadline && t('letter.deadline.ics.safe', { date: day(ds.safe_deadline) }),
                t('letter.deadline.not_reviewed'),
              ]
                .filter(Boolean)
                .join('\n'),
            });
            if (saved) toast.success(t('letter.deadline.ics.saved'));
          }}
        >
          <CalendarPlus className="h-4 w-4" aria-hidden="true" />
          {t('letter.deadline.calendar')}
        </Button>
      </div>

      <p className="text-fg-secondary mt-2 text-sm" data-testid="letter-not-reviewed">
        {t('letter.deadline.not_reviewed')}
      </p>
      {ds.uncovered_years?.length > 0 && (
        <p className="text-warning mt-2 text-sm font-medium" data-testid="letter-no-calendar">
          {t('letter.deadline.no_calendar', { years: ds.uncovered_years.join(t('letter.comma')) })}
        </p>
      )}
      {endsOnSaturday(ds, kind) && (
        <p className="text-warning mt-2 text-sm font-medium" data-testid="letter-saturday">
          {t('letter.deadline.saturday', { date: day(ds.statutory_deadline) })}
        </p>
      )}

      {ds.safe_deadline && (
        <p
          className="bg-accent/8 text-fg mt-4 rounded-lg px-4 py-3 text-base"
          data-testid="letter-safe-date"
        >
          {t('letter.deadline.safe_before', { doc })}
          <time dateTime={ds.safe_deadline} className="font-semibold whitespace-nowrap">
            {day(ds.safe_deadline)}
          </time>
          {t(appeal ? 'letter.deadline.safe_after_appeal' : 'letter.deadline.safe_after')}
        </p>
      )}

      <h3 className="text-fg-secondary mt-5 text-sm font-semibold">{t('letter.deadline.how')}</h3>
      <ol
        className="divide-line-subtle border-line-subtle mt-2 divide-y border-y"
        data-testid="letter-deadline-steps"
      >
        {steps.map((s, i) => (
          <li
            key={s.id}
            className="grid grid-cols-[1.5rem_minmax(0,1fr)_auto] items-baseline gap-x-3 py-2.5 text-sm"
          >
            <span className="text-fg-muted tabular-nums">{i + 1}</span>
            <span className="min-w-0">
              <span className="text-fg">
                {t(`letter.deadline.step.${s.id}`, { months: s.months, days: s.days })}
              </span>
              {s.skipped && (
                <span className="text-fg-muted block">
                  {s.skipped
                    .map(
                      (d) =>
                        `${day(d.date, { year: undefined })}（${d.name || t('letter.deadline.weekend')}）`
                    )
                    .join(t('letter.comma'))}
                </span>
              )}
              {s.law && (
                <span className="text-fg-muted block text-xs">
                  {t(`letter.deadline.law.${s.law}`)}
                </span>
              )}
            </span>
            <time
              dateTime={s.date}
              className={cn(
                'tabular-nums',
                i === steps.length - 1 ? 'text-fg font-semibold' : 'text-fg-secondary'
              )}
            >
              {day(s.date)}
            </time>
          </li>
        ))}
      </ol>
      {periodQuote && (
        <p className="text-fg-secondary mt-3 text-sm">
          <span className="text-fg-muted">{t('letter.deadline.from_notice', { doc })}</span>
          <span className="font-kai text-fg text-base">
            「{periodQuote.replace(/\s*\n\s*/g, '')}」
          </span>
        </p>
      )}
      {!serviceDate && ds.start_date_basis !== 'service_date' && (
        <p className="text-warning mt-2 text-sm">{t('letter.deadline.estimated', { doc })}</p>
      )}
      {serviceDate && ds.start_date_basis !== 'service_date' && (
        <p className="text-warning mt-2 text-sm" data-testid="letter-service-ignored">
          {t('letter.deadline.service_ignored', { mailed: day(ds.mailing_date || ds.start_date) })}
        </p>
      )}
    </Card>
  );
}
