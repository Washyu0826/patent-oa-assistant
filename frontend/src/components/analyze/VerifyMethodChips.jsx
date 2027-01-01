import { useTranslation } from 'react-i18next';
import { CheckCheck, FileCheck, HelpCircle, Scale, ScanSearch } from 'lucide-react';

import { Badge } from '../ui/badge.jsx';
import { Tooltip } from '../ui/overlay.jsx';
import { methodSummary } from '../../lib/verifyMethod.js';

// Behaviour-language replacement for the verifier-confidence pips: says what
// the system CHECKED, never how sure the model feels (UX_IMPROVEMENT_SPECS
// item 2). Semantic matches deliberately get `info`, never `success` — a
// semantic match is a hint, not a green light.
const CHIP = {
  lexical: { tone: 'success', Icon: CheckCheck },
  semantic: { tone: 'info', Icon: ScanSearch },
  unverifiable: { tone: 'warning', Icon: HelpCircle },
  statute: { tone: 'neutral', Icon: Scale },
  patent: { tone: 'neutral', Icon: FileCheck },
};

export default function VerifyMethodChips({ draft }) {
  const { t } = useTranslation();
  const s = methodSummary(draft);
  const methods = Object.keys(CHIP).filter((m) => s[m] > 0);
  // No per-sentence alignment data but grounded [GROUNDED_REF_n] tokens exist
  // (old cache payloads): those refs' only check was set membership — say so
  // even when statute/patent chips are also shown, or the refs' check would
  // go unstated everywhere (the pill popovers have no alignment either).
  const showMembership = !s.hasAlignment && s.refTokenCount > 0;
  if (methods.length === 0 && !showMembership) return null;

  return (
    <div
      data-testid="verify-method-chips"
      role="group"
      aria-label={t('verify.chips_aria')}
      className="mt-2 flex flex-wrap items-center gap-2"
    >
      <span className="text-xs text-fg-muted">{t('verify.heading')}</span>
      {methods.map((m) => {
        const { tone, Icon } = CHIP[m];
        const tip = t(`verify.tip.${m}`, { count: s[m] });
        return (
          <Tooltip key={m} content={tip}>
            <Badge
              tone={tone}
              size="sm"
              tabIndex={0}
              data-testid="verify-method-chip"
              data-method={m}
              aria-label={tip}
            >
              <Icon className="h-3 w-3" aria-hidden="true" />
              {t(`verify.method.${m}`, { count: s[m] })}
            </Badge>
          </Tooltip>
        );
      })}
      {showMembership && (
        <Tooltip content={t('verify.tip.membership')}>
          <Badge
            tone="neutral"
            size="sm"
            tabIndex={0}
            data-testid="verify-method-chip"
            data-method="membership"
            aria-label={t('verify.tip.membership')}
          >
            <FileCheck className="h-3 w-3" aria-hidden="true" />
            {t('verify.method.membership')}
          </Badge>
        </Tooltip>
      )}
    </div>
  );
}
