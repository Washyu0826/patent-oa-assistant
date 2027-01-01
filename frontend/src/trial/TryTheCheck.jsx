import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Loader2, ShieldCheck, ShieldX } from 'lucide-react';

import { Original } from '../components/letter/Comparison.jsx';
import { Button } from '../components/ui/button.jsx';
import { Card } from '../components/ui/card.jsx';
import { Label, Textarea } from '../components/ui/field.jsx';
import { SOURCE_CODE } from '../lib/trial.js';
import { check } from './check.js';
import MEASURED from './measured.json';
// One thing wrong in each, the last one apart: it gets no fact wrong, only the meaning.
// In Chinese whatever the page speaks, because that is what the check reads.
import TRICKS from './tricks.json';

/**
 * The visitor breaks a sentence of the model and sees whether the check lets it through.
 * `second`: what the model said, reading once more, to the one trick no rule can catch.
 * That was recorded with the letter; there is no model here.
 */
export default function TryTheCheck({ ex, text, doc, second }) {
  const { t } = useTranslation();
  const [issue] = ex.issues;
  const [plain, setPlain] = useState(issue.plain);
  const [verdict, setVerdict] = useState(null); // { of, plain, reason }
  const [state, setState] = useState('idle'); // idle | fetching | checking | failed
  const [ready, setReady] = useState(false); // Python is here
  const busy = state === 'fetching' || state === 'checking';

  async function run(sentence) {
    setPlain(sentence);
    setVerdict(null);
    setState(ready ? 'checking' : 'fetching');
    try {
      setVerdict({ of: sentence, ...(await check(text, { ...issue, plain: sentence })) });
      setReady(true);
      setState('idle');
    } catch {
      setState('failed');
    }
  }

  return (
    <Card id="trial-check" className="scroll-mt-32 p-5 sm:p-6" data-testid="trial-check">
      <h2 className="text-fg text-xl font-bold tracking-tight sm:text-2xl">
        {t('trial.check.title')}
      </h2>
      <p className="text-fg-secondary mt-1 text-base">{t('trial.check.lead')}</p>
      <form
        className="mt-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (plain.trim() && !busy) run(plain);
        }}
      >
        <Label htmlFor="trial-sentence" className="text-sm font-semibold">
          {t('trial.check.sentence')}
        </Label>
        <Textarea
          id="trial-sentence"
          rows={2}
          maxLength={300}
          value={plain}
          onChange={(e) => {
            setPlain(e.target.value);
            setVerdict(null); // it was about another sentence
          }}
          className="mt-2 text-base leading-relaxed"
        />
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <span className="text-fg-muted mr-1 text-sm">{t('trial.check.tricks')}</span>
          {Object.entries(TRICKS).map(([id, sentence]) => (
            <Button
              key={id}
              type="button"
              variant="outline"
              size="sm"
              disabled={busy}
              onClick={() => run(sentence.replace('{cleared}', ex.unchallenged_claims[0]))}
            >
              {t(`trial.check.trick.${id}`)}
            </Button>
          ))}
        </div>
        <Button type="submit" className="mt-4" disabled={!plain.trim() || busy}>
          {t('trial.check.run')}
        </Button>
      </form>

      <div role="status" className="mt-4 flex flex-col gap-3" data-testid="trial-verdict">
        {busy && (
          <p className="text-fg-secondary flex items-center gap-2 text-base">
            <Loader2 className="h-4 w-4 shrink-0 animate-spin" aria-hidden="true" />
            {t(`trial.check.${state}`)}
          </p>
        )}
        {state === 'failed' && <p className="text-warning text-base">{t('trial.check.failed')}</p>}
        {verdict?.reason && (
          <Verdict removed title={t('trial.check.removed', { reason: why(t, verdict, doc) })}>
            <del className="decoration-danger/60">{verdict.of}</del>
          </Verdict>
        )}
        {verdict && !verdict.reason && (
          <Verdict title={t('trial.check.kept')}>
            {verdict.plain !== verdict.of && t('trial.check.shortened', { plain: verdict.plain })}
            {second?.plain !== verdict.of && t('trial.check.no_second')}
          </Verdict>
        )}
        {verdict && !verdict.reason && second?.plain === verdict.of && (
          <Verdict removed title={t('trial.check.second_removed', { reason: why(t, second, doc) })}>
            {t('trial.check.second_note')}
          </Verdict>
        )}
      </div>

      <figure className="bg-surface-sunken/70 mt-4 rounded-lg px-3.5 py-3">
        <figcaption className="text-fg-muted text-xs">{t('trial.check.passage')}</figcaption>
        <Original className="mt-1">{issue.quote}</Original>
      </figure>
      <p className="text-fg-muted mt-4 text-sm leading-relaxed">
        {t('trial.check.measured', MEASURED)}{' '}
        <a
          href={`${SOURCE_CODE}/blob/main/backend/ai_engine/source_check.py`}
          className="text-fg-link underline-offset-4 hover:underline"
        >
          {t('trial.check.code')}
        </a>
      </p>
    </Card>
  );
}

const why = (t, { reason }, doc) => t(`letter.check.reason.${reason}`, { doc });

function Verdict({ removed = false, title, children }) {
  const Icon = removed ? ShieldX : ShieldCheck;
  return (
    <div
      className="page-enter flex items-start gap-2.5"
      data-verdict={removed ? 'removed' : 'kept'}
    >
      <Icon
        className={`${removed ? 'text-danger' : 'text-success'} mt-0.5 h-5 w-5 shrink-0`}
        aria-hidden="true"
      />
      <div className="text-base">
        <p className={`${removed ? 'text-danger' : 'text-fg'} font-medium`}>{title}</p>
        <p className="text-fg-secondary mt-0.5">{children}</p>
      </div>
    </div>
  );
}
