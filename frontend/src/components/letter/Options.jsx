import { useTranslation } from 'react-i18next';

import { cn } from '../../lib/utils';
import { Card } from '../ui/card.jsx';
import { Official } from './Official.jsx';

const OPTION_IDS = {
  office_action: ['argue', 'amend', 'phone', 'interview', 'extend', 'attorney', 'nothing'],
  // After a refusal every further step is formal, so advice comes first.
  rejection_decision: ['attorney', 'reexam', 'nothing'],
  reexam_decision: ['attorney', 'appeal', 'nothing'],
  unknown: ['office', 'attorney'],
};

// Pages of the patent office, by option.
const PAGES = {
  interview: 'https://www.tipo.gov.tw/tw/patents/469-6515.html',
  phone: 'https://www.tipo.gov.tw/tw/patents/556.html',
  attorney: 'https://www.tipo.gov.tw/tw/tipo1/93.html',
};

/** What can be done, when it fits and what to mind. The choice is the reader's.
 * `questions`: what this notice leaves open, for the phone call. */
export function Options({ kind, final = false, questions = [] }) {
  const { t } = useTranslation();
  return (
    <section aria-labelledby="letter-options">
      <h2 id="letter-options" className="text-fg text-xl font-bold tracking-tight sm:text-2xl">
        {t('letter.options.title')}
      </h2>
      <p className="text-fg-muted mt-1 mb-3 text-sm">{t('letter.options.lead')}</p>
      <Card className="divide-line-subtle divide-y" data-testid="letter-options">
        {OPTION_IDS[kind].map((id) => {
          // After a 最後通知 the claims may only be changed in four ways.
          const base = `letter.options.${kind}.${final && id === 'amend' ? 'amend_final' : id}`;
          const fits = t(`${base}.fits`, { defaultValue: '' });
          const law = t(`${base}.law`, { defaultValue: '' });
          return (
            <div key={id} className="px-5 py-4">
              <p className="flex flex-wrap items-baseline justify-between gap-2">
                <span
                  className={cn(
                    'text-base font-semibold',
                    id === 'nothing' ? 'text-danger' : 'text-fg'
                  )}
                >
                  {t(`${base}.title`)}
                </span>
                {law && <span className="text-fg-muted text-xs">{law}</span>}
              </p>
              <dl className="mt-1.5 grid grid-cols-[minmax(3.5rem,auto)_minmax(0,1fr)] gap-x-2 gap-y-1 text-sm">
                {fits && (
                  <>
                    <dt className="text-fg-muted whitespace-nowrap">{t('letter.options.fits')}</dt>
                    <dd className="text-fg-secondary">{fits}</dd>
                  </>
                )}
                {id === 'phone' && questions.length > 0 && (
                  <>
                    <dt className="text-fg-muted whitespace-nowrap">{t('letter.options.ask')}</dt>
                    <dd className="text-fg-secondary">
                      <ul className="flex flex-col gap-1" data-testid="letter-questions">
                        {questions.map((q) => (
                          <li key={q}>{q}</li>
                        ))}
                      </ul>
                    </dd>
                  </>
                )}
                <dt className="text-fg-muted whitespace-nowrap">{t('letter.options.mind')}</dt>
                <dd className="text-fg-secondary">
                  {t(`${base}.mind`)}{' '}
                  {PAGES[id] && (
                    <Official href={PAGES[id]}>{t(`letter.options.page.${id}`)}</Official>
                  )}
                </dd>
              </dl>
            </div>
          );
        })}
      </Card>
    </section>
  );
}
