import { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, BookOpen, CornerUpLeft, ShieldAlert, ShieldCheck } from 'lucide-react';

import DraftEditor, { CitationText } from '../DraftEditor.jsx';
import { Badge } from '../ui/badge.jsx';
import { Button } from '../ui/button.jsx';
import { Card, CardContent, CardHeader } from '../ui/card.jsx';
import { Tooltip } from '../ui/overlay.jsx';
import { cn, scrollBehavior } from '../../lib/utils';
import { buildAlignmentByRef } from '../../lib/verifyMethod.js';
import ElementTable from './ElementTable.jsx';
import VerifyMethodChips from './VerifyMethodChips.jsx';

/**
 * One rejection: the examiner's argument, the citation-wall result, the
 * claim-element comparison, the strategy and the sentence-by-sentence review.
 */
export default function RejectionReview({
  rejection,
  ordinal,
  focusSignal,
  onFocusConsumed,
  draft,
  citationLookup,
  elementTables,
  caseId,
  session,
  onCitationClick,
  degraded,
  onProgress,
  onShowReferences,
  savedReview,
  onSaveReview,
  onReceipt,
  exportInFlight,
  onExportState,
}) {
  const { t } = useTranslation();
  // Export (sign-off) is an ATTORNEY act — the backend 403s a paralegal.
  const canExport = session?.role === 'attorney';
  // Ref token → check method, for the citation-pill popovers. Draft sentences
  // only: alignment rows are computed from draft_text, so the strategy
  // paragraph's pills must not show another sentence's check status.
  const alignmentByRef = useMemo(() => buildAlignmentByRef(draft?.alignment), [draft]);

  // Coverage-nav jump targets (item 4). The card is always mounted (hidden
  // when inactive), so the effect runs after the re-render that unhides it.
  const argumentRef = useRef(null);
  const draftRef = useRef(null);
  const [flash, setFlash] = useState(null); // 'argument' | 'draft' | null
  // Consume the jump signal exactly once (onFocusConsumed clears it in the
  // parent): a stale nonce must not replay the scroll/focus when this card
  // remounts after 修改輸入 or a re-analysis — rejection ids repeat across runs.
  useEffect(() => {
    if (!focusSignal?.nonce || focusSignal.rejectionId !== rejection.rejection_id) return;
    if (focusSignal.target === 'write') {
      const box = document.getElementById(`add-line-${rejection.rejection_id}`);
      box?.scrollIntoView?.({ behavior: scrollBehavior(), block: 'center' });
      box?.focus?.({ preventScroll: true });
    } else {
      draftRef.current?.scrollIntoView?.({ behavior: scrollBehavior(), block: 'start' });
      setFlash('draft');
    }
    onFocusConsumed?.(focusSignal.nonce);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- nonce re-fires repeat clicks
  }, [focusSignal?.nonce]);

  // The flash timer lives apart from signal consumption: a newer signal (or
  // clearing a consumed one) must never strand the ring with no timer left.
  useEffect(() => {
    if (!flash) return undefined;
    const id = window.setTimeout(() => setFlash(null), 2200);
    return () => window.clearTimeout(id);
  }, [flash]);

  function jumpToArgument() {
    argumentRef.current?.scrollIntoView?.({ behavior: scrollBehavior(), block: 'center' });
    setFlash('argument');
  }

  return (
    <Card>
      <CardHeader className="flex-wrap">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <h2 className="text-xl font-bold text-fg">
            {t(`rejection.${rejection.rejection_type}`, { defaultValue: rejection.rejection_type })}
          </h2>
          <span className="font-mono text-xs text-fg-muted">{rejection.rejection_type}</span>
          <span className="text-sm text-fg-muted">
            {t('claims_list', { list: rejection.affected_claims.join(', ') })}
          </span>
        </div>
        <div className="flex items-center gap-3">
          <ParseOriginChip confidence={rejection.confidence} />
          {onShowReferences && (
            <Button variant="outline" size="sm" onClick={onShowReferences} className="2xl:hidden">
              <BookOpen className="h-4 w-4" aria-hidden="true" />
              {t('workspace.show_references')}
            </Button>
          )}
        </div>
      </CardHeader>

      <CardContent className="space-y-6">
        <section
          ref={argumentRef}
          className={cn(
            'rounded-brand transition-colors',
            flash === 'argument' && 'ring-2 ring-brand-fg/30'
          )}
        >
          <h3 className="mb-2 text-sm font-medium text-fg-muted">{t('workspace.examiner_argument')}</h3>
          <blockquote className="border-l-4 border-line-strong py-1 pl-4 font-serif text-base leading-8 text-fg">
            {rejection.examiner_argument}
          </blockquote>
        </section>

        {draft?.demo_injected_citations?.length > 0 && (
          <section
            data-testid="redteam-ghost-banner"
            className="rounded-brand border border-line bg-surface-sunken px-4 py-3 text-sm"
          >
            <p className="flex items-start gap-2 font-medium text-fg">
              <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              {t('analyze.redteam.ghost_banner', { count: draft.demo_injected_citations.length })}
            </p>
            <p className="mt-1 break-words font-mono text-xs text-fg-muted">
              {t('analyze.redteam.ghost_items', { items: draft.demo_injected_citations.join('、') })}
            </p>
          </section>
        )}

        {draft?.blocked_reason === 'prompt_injection' && (
          <section
            role="alert"
            data-testid="redteam-quarantine-banner"
            className="flex items-start gap-3 rounded-brand border border-danger/50 bg-danger-soft px-4 py-3 text-sm text-danger"
          >
            <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
            <span>{t('analyze.redteam.quarantine_banner')}</span>
          </section>
        )}

        {draft && <VerificationBanner draft={draft} />}

        <ElementTable tables={elementTables} onCitationClick={onCitationClick} />

        {draft && (
          <>
            <section>
              <h3 className="mb-2 text-sm font-medium text-fg-muted">{t('workspace.strategy')}</h3>
              <p className="font-serif text-base leading-8 text-fg">
                <CitationText
                  text={draft.strategy || ''}
                  citationLookup={citationLookup}
                  onCitationClick={onCitationClick}
                />
              </p>
            </section>
            <section
              ref={draftRef}
              className={cn('rounded-brand transition-colors', flash === 'draft' && 'ring-2 ring-brand-fg/30')}
            >
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <h3 className="text-sm font-medium text-fg-muted">{t('workspace.draft')}</h3>
                {ordinal != null && (
                  <button
                    type="button"
                    data-testid="rejection-backlink"
                    onClick={jumpToArgument}
                    aria-label={t('analyze.backlink.aria', { n: ordinal })}
                    className="inline-flex items-center gap-1 rounded border border-line px-1.5 py-0.5 text-xs text-fg-secondary hover:bg-surface-hover hover:text-fg"
                  >
                    <CornerUpLeft className="h-3 w-3" aria-hidden="true" />
                    {t('analyze.backlink.label', { n: ordinal })}
                    {rejection.affected_claims?.length > 0 && (
                      <span className="text-fg-muted">
                        · {t('claims_list', { list: rejection.affected_claims.join(', ') })}
                      </span>
                    )}
                  </button>
                )}
              </div>
              <DraftEditor
                initialDraft={draft.draft_text}
                citationLookup={citationLookup}
                alignmentByRef={alignmentByRef}
                groundedCitations={draft.grounded_citations ?? []}
                caseId={caseId}
                rejectionId={rejection.rejection_id}
                token={session?.token}
                canExport={canExport}
                role={session?.role}
                onCitationClick={onCitationClick}
                degraded={degraded}
                onProgress={onProgress}
                saved={savedReview}
                onSave={onSaveReview}
                onReceipt={onReceipt}
                exportInFlight={exportInFlight}
                onExportState={onExportState}
              />
            </section>
          </>
        )}
      </CardContent>
    </Card>
  );
}

/**
 * The citation wall, made visible: what passed, what was stripped, which
 * sentences their cited passage does not support, and which model verified.
 * Falls back to counting markers in the text for older backends.
 */
function VerificationBanner({ draft }) {
  const { t } = useTranslation();
  const invalid = Array.isArray(draft?.invalid_citations) ? draft.invalid_citations : null;
  const removedCount = invalid != null ? invalid.length : count(draft?.draft_text, /\[CITATION_REMOVED\]/g);
  const groundedCount = Array.isArray(draft?.grounded_citations) ? draft.grounded_citations.length : null;
  const unsupportedCount = Array.isArray(draft?.unsupported_citations)
    ? draft.unsupported_citations.length
    : count(draft?.draft_text, /\[UNSUPPORTED_REF_\d+\]/g);

  let tone = 'neutral';
  let Icon = AlertTriangle;
  let title = t('analyze.verifier.no_data');
  if (removedCount > 0) {
    tone = 'error';
    Icon = ShieldAlert;
    title = t('analyze.verifier.removed_title', { count: removedCount });
  } else if (unsupportedCount > 0) {
    // Valid citations whose passage does not support the sentence: never
    // "all verified" in green next to a mismatch warning (UX review UX-2).
    tone = 'warning';
    Icon = AlertTriangle;
    // Without the grounded list there is no honest total — don't claim
    // "N of N" (review V-F5).
    title =
      groundedCount == null
        ? t('analyze.verifier.unsupported_count_title', { count: unsupportedCount })
        : t('analyze.verifier.unsupported_title', {
            count: unsupportedCount,
            total: Math.max(groundedCount, unsupportedCount),
          });
  } else if (groundedCount) {
    tone = 'success';
    Icon = ShieldCheck;
    title = t('analyze.verifier.verified_title', { count: groundedCount });
  }

  return (
    <section
      data-testid="verification-banner"
      className={cn(
        'rounded-brand border px-4 py-3',
        tone === 'error' && 'border-danger/40 bg-danger-soft',
        tone === 'warning' && 'border-warning/40 bg-warning-soft',
        tone === 'success' && 'border-success/40 bg-success-soft',
        tone === 'neutral' && 'border-line bg-surface-sunken'
      )}
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Icon
          className={cn(
            'h-5 w-5 shrink-0',
            { error: 'text-danger', warning: 'text-warning', success: 'text-success' }[tone] || 'text-fg-muted'
          )}
          aria-hidden="true"
        />
        <span className="text-sm font-semibold text-fg">{t('analyze.verifier.heading')}</span>
        <span className="text-sm text-fg-secondary">{title}</span>
        <span className="ml-auto flex flex-wrap items-center gap-2">
          {groundedCount != null && (
            <Badge tone={tone === 'success' ? 'success' : 'neutral'} size="sm">
              {t('analyze.verifier.grounded', { count: groundedCount })}
            </Badge>
          )}
          {removedCount > 0 && <Badge tone="error" size="sm">{t('analyze.verifier.removed', { count: removedCount })}</Badge>}
          {unsupportedCount > 0 && (
            <Badge tone="warning" size="sm" data-testid="alignment-banner">
              {t('alignment.banner', { count: unsupportedCount })}
            </Badge>
          )}
        </span>
      </div>
      <VerifyMethodChips draft={draft} />
      {invalid?.length > 0 && (
        <p className="mt-2 break-words font-mono text-sm text-danger">
          {t('analyze.verifier.removed_list', { items: invalid.join('、') })}
        </p>
      )}
      {draft?.verifier_model && (
        <p className="mt-1 text-xs text-fg-muted">{t('analyze.verifier.verified_by', { model: draft.verifier_model })}</p>
      )}
    </section>
  );
}

function count(text, re) {
  return text ? (text.match(re) || []).length : 0;
}

/**
 * Replaces the parse-confidence pips. The uncalibrated model self-rating is
 * used ONE-WAY only: a low value (<0.6) escalates the neutral "AI-parsed"
 * label to a warning — it never adds assurance. The raw number stays in the
 * API response (the audit log stores only request/response hashes).
 */
function ParseOriginChip({ confidence }) {
  const { t } = useTranslation();
  const low = Number.isFinite(confidence) && confidence < 0.6;
  return (
    <Tooltip content={t('parse.origin.tip')}>
      <Badge
        tone={low ? 'warning' : 'neutral'}
        size="sm"
        tabIndex={0}
        data-testid="parse-origin-chip"
        data-low={low ? 'true' : undefined}
        aria-label={`${low ? t('parse.origin.low') : t('parse.origin.default')} — ${t('parse.origin.tip')}`}
      >
        {low && <AlertTriangle className="h-3 w-3" aria-hidden="true" />}
        {low ? t('parse.origin.low') : t('parse.origin.default')}
      </Badge>
    </Tooltip>
  );
}
