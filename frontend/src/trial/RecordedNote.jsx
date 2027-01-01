import { useTranslation } from 'react-i18next';

import { formatDate } from '../lib/format.js';
import { modelName } from '../lib/letter.js';
import { SOURCE_CODE } from '../lib/trial.js';

/** Where the answer on this page comes from: written once, on a real machine, played back.
 * `finished`: the whole of it is there, and so is the check to try (TryTheCheck.jsx). */
export function RecordedNote({ recorded: { on, model, machine, seconds, speed }, finished }) {
  const { t, i18n } = useTranslation();
  const long = { year: 'numeric', month: 'long', day: 'numeric' };
  const date = formatDate(on, { locale: i18n.language, ...long });
  const link = 'text-fg-link font-medium underline-offset-4 hover:underline';
  return (
    <div
      className="bg-accent/8 mb-6 flex flex-wrap items-center justify-between gap-x-8 gap-y-2 rounded-lg px-4 py-3 text-base"
      data-testid="trial-recorded"
    >
      <p className="text-fg">
        {t('trial.recorded', {
          model: modelName(model),
          machine,
          date,
          seconds: Math.round(seconds),
        })}
        {t(speed > 1 ? 'trial.faster' : 'trial.same_speed', { speed })}
      </p>
      <p className="flex flex-wrap gap-x-6 gap-y-1">
        {finished && (
          <a href="#trial-check" className={link}>
            {t('trial.fool_it')}
          </a>
        )}
        <a href={SOURCE_CODE} className={link}>
          {t('trial.own_letter')}
        </a>
      </p>
    </div>
  );
}
