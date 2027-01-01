import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronUp, CornerDownRight, PenLine } from 'lucide-react';

import { buildCoverageRows, coverageTone } from '../../lib/coverage.js';
import { cn } from '../../lib/utils';
import { Badge } from '../ui/badge.jsx';
import { Button } from '../ui/button.jsx';

/**
 * Coverage navigation (UX_IMPROVEMENT_SPECS item 4): the 漏答 banner upgraded
 * from a warning into per-rejection navigation. Keeps the coverage-banner
 * testid, position and headline copy, so demo scripts and muscle memory both
 * survive. One row per rejection: answered rows jump to their draft, missing
 * rows jump to the manual-write box or can be marked "刻意不回應" — a
 * workspace-only note that turns the banner amber, NEVER green, and is wiped
 * by re-analysis (CASE_BOUND_FIELDS).
 */
export default function CoverageNav({ coverage, rejections, drafts, acks, onAck, onJump }) {
  const { t } = useTranslation();
  const rows = useMemo(
    () => buildCoverageRows(coverage, rejections, drafts, acks || {}),
    [coverage, rejections, drafts, acks]
  );
  const tone = coverageTone(rows);
  const missing = rows.filter((r) => r.state !== 'answered').length;
  const acked = rows.filter((r) => r.state === 'acknowledged').length;
  const [open, setOpen] = useState(missing > 0);
  // A new analysis = a new coverage object: reset the fold to its default.
  useEffect(() => {
    setOpen(rows.some((r) => r.state !== 'answered'));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reset on new coverage only
  }, [coverage]);

  if (rows.length === 0) return null;

  const headline =
    tone === 'success'
      ? t('analyze.coverage.ok', { total: coverage.total })
      : tone === 'warning'
        ? t('analyze.coverage.acked_summary', { total: coverage.total, acked })
        : t('analyze.coverage.missing', { total: coverage.total, missing });

  return (
    <section
      data-testid="coverage-banner"
      className={cn(
        'rounded-brand border px-4 py-3 text-sm',
        tone === 'danger' && 'border-danger/50 bg-danger-soft',
        tone === 'warning' && 'border-warning/50 bg-warning-soft',
        tone === 'success' && 'border-success/30 bg-success-soft/40'
      )}
    >
      <div className="flex flex-wrap items-start gap-2">
        {/* role=alert on the headline only — the rows are interactive. */}
        <p
          role={tone === 'success' ? undefined : 'alert'}
          className={cn(
            'flex min-w-0 flex-1 items-start gap-2',
            tone === 'danger' ? 'text-danger' : tone === 'warning' ? 'text-warning' : 'text-success'
          )}
        >
          {tone === 'success' ? (
            <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
          ) : (
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
          )}
          <span>{headline}</span>
        </p>
        <button
          type="button"
          data-testid="coverage-toggle"
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
          className="inline-flex shrink-0 items-center gap-1 text-xs font-medium text-fg-secondary hover:text-fg hover:underline"
        >
          {open ? (
            <>
              <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
              {t('analyze.coverage.hide_list')}
            </>
          ) : (
            <>
              <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
              {t('analyze.coverage.show_list')}
            </>
          )}
        </button>
      </div>

      {open && (
        <ul className="mt-3 flex flex-col gap-2">
          {rows.map((row) => (
            <li
              key={row.rejectionId}
              data-testid="coverage-row"
              data-rejection-id={row.rejectionId}
              data-coverage-state={row.state}
              className="flex flex-col gap-1 rounded-brand border border-line/60 bg-surface-raised px-3 py-2"
            >
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-sm font-medium text-fg">
                  {row.ordinal != null
                    ? t('analyze.coverage.ordinal', { n: row.ordinal })
                    : row.rejectionId}
                  {row.rejectionType && (
                    <span className="ml-1.5 font-normal text-fg-secondary">
                      {t(`rejection.${row.rejectionType}`, { defaultValue: row.rejectionType })}
                    </span>
                  )}
                  {row.claims.length > 0 && (
                    <span className="ml-1.5 text-xs font-normal text-fg-muted">
                      {t('claims_list', { list: row.claims.join(', ') })}
                    </span>
                  )}
                </span>
                <Badge
                  tone={row.state === 'answered' ? 'success' : row.state === 'acknowledged' ? 'warning' : 'error'}
                  size="sm"
                >
                  {t(`analyze.coverage.state_${row.state === 'acknowledged' ? 'acked' : row.state}`)}
                  {row.reason && (
                    <span className="font-normal">· {t(`analyze.coverage.reason_${row.reason}`)}</span>
                  )}
                </Badge>
                <span className="ml-auto flex flex-wrap items-center gap-1.5">
                  {row.canJump && row.state === 'answered' && (
                    <Button
                      variant="outline"
                      size="xs"
                      data-testid="coverage-jump"
                      data-target="draft"
                      aria-label={t('analyze.coverage.jump_aria', { n: row.ordinal })}
                      onClick={() => onJump?.(row.rejectionId, 'draft')}
                    >
                      <CornerDownRight className="h-3.5 w-3.5" aria-hidden="true" />
                      {t('analyze.coverage.jump')}
                    </Button>
                  )}
                  {row.canJump && row.state !== 'answered' && (
                    <>
                      <Button
                        variant="outline"
                        size="xs"
                        data-testid="coverage-jump"
                        data-target="write"
                        aria-label={t('analyze.coverage.write_aria', { n: row.ordinal })}
                        onClick={() => onJump?.(row.rejectionId, 'write')}
                      >
                        <PenLine className="h-3.5 w-3.5" aria-hidden="true" />
                        {t('analyze.coverage.write')}
                      </Button>
                      <Button
                        variant="ghost"
                        size="xs"
                        data-testid="coverage-ack"
                        onClick={() => onAck?.(row.rejectionId)}
                      >
                        {row.state === 'acknowledged' ? t('analyze.coverage.unack') : t('analyze.coverage.ack')}
                      </Button>
                    </>
                  )}
                </span>
              </div>
              {row.state !== 'answered' && (
                <p className="text-xs text-fg-muted">{t('analyze.coverage.ack_note')}</p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
