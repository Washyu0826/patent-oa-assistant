import { useTranslation } from 'react-i18next';
import { AlertTriangle, ShieldCheck } from 'lucide-react';

import { Button } from '../ui/button.jsx';
import { Card, CardContent, CardHeader, CardTitle } from '../ui/card.jsx';

/**
 * First-run expectation setting (HAX G1 "make clear what the system can do" /
 * G2 "how well"; PAIR Mental Models). Non-blocking by design: an inline card,
 * never a modal — a lawyer on a deadline can ignore it, and demo/e2e selectors
 * are untouched.
 *
 * The guarantees list ONLY code-enforced mechanisms (strip, route, 409, hash
 * chain) and the limits get equal width and type size — never a small-print
 * disclaimer (PAIR: deliberately dampen over-trust). No accuracy or
 * time-saved claims anywhere (honesty rules).
 */

const GUARANTEES = [
  ['intro.can_citewall_t', 'intro.can_citewall_b'],
  ['intro.can_local_t', 'intro.can_local_b'],
  ['intro.can_signoff_t', 'intro.can_signoff_b'],
  ['intro.can_audit_t', 'intro.can_audit_b'],
];
const LIMITS = [
  ['intro.limit_deadline_t', 'intro.limit_deadline_b'],
  ['intro.limit_quality_t', 'intro.limit_quality_b'],
];

export function SystemExpectations({ singleColumn = false }) {
  const { t } = useTranslation();
  return (
    <div className={singleColumn ? 'flex flex-col gap-6' : 'grid gap-6 md:grid-cols-2'}>
      <section className="flex flex-col gap-3">
        <h4 className="text-sm font-semibold text-fg">{t('intro.can_title')}</h4>
        {GUARANTEES.map(([tk, bk]) => (
          <div key={tk} className="flex items-start gap-2">
            <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-success" aria-hidden="true" />
            <p className="text-sm text-fg-secondary">
              <span className="font-semibold text-fg">{t(tk)}</span>
              <span className="mx-1 text-fg-muted">—</span>
              {t(bk)}
            </p>
          </div>
        ))}
      </section>
      <section className="flex flex-col gap-3">
        <h4 className="text-sm font-semibold text-fg">{t('intro.limit_title')}</h4>
        {LIMITS.map(([tk, bk]) => (
          <div key={tk} className="flex items-start gap-2">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
            <p className="text-sm text-fg-secondary">
              <span className="font-semibold text-fg">{t(tk)}</span>
              <span className="mx-1 text-fg-muted">—</span>
              {t(bk)}
            </p>
          </div>
        ))}
      </section>
    </div>
  );
}

export default function FirstRunCard({ onDismiss }) {
  const { t } = useTranslation();
  return (
    <Card data-testid="first-run-card" className="mb-6">
      <CardHeader>
        <CardTitle>{t('intro.title')}</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <SystemExpectations />
        <div className="flex flex-wrap items-center gap-3">
          {/* Copy must keep avoiding the demo-script role-name regexes
              (/preview|redaction|預覽/i and /discard and continue|確定|登出|離開|繼續/i). */}
          <Button type="button" variant="primary" onClick={onDismiss} data-testid="first-run-dismiss">
            {t('intro.dismiss')}
          </Button>
          <span className="text-xs text-fg-muted">{t('intro.reopen_hint')}</span>
        </div>
      </CardContent>
    </Card>
  );
}
