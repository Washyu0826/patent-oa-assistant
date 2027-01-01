import { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { BookOpen, ChevronDown, ChevronRight, Link2, ShieldX, X } from 'lucide-react';

import { hitsForRejection } from '../../lib/citations.js';
import { aggregateAlignmentByRef, segmentsWithMarks, sharedTerms } from '../../lib/evidenceAlign.js';
import { cn, scrollBehavior } from '../../lib/utils';
import EmptyState from '../EmptyState.jsx';
import { Badge } from '../ui/badge.jsx';
import { Button } from '../ui/button.jsx';
import { Dialog, DialogBody, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '../ui/overlay.jsx';

/**
 * Prior art for the active rejection: the passages the draft cites
 * ([GROUNDED_REF_n], in ref order) and the examiner's own citations, flagged
 * when they were not in the retrievable corpus.
 *
 * Evidence-alignment upgrade (UX_IMPROVEMENT_SPECS item 1): a citation click
 * elsewhere now PINS the matching card — scroll + flash (kept), then the card
 * stays expanded with the draft sentence's shared terms marked and the
 * per-ref alignment badge shown, until cleared or the rejection changes
 * (aligned-sidebar pattern, arXiv 2601.14611; highlights over numbered refs,
 * arXiv 2405.20434). Everything else stays collapsed by default — full
 * claim-evidence maps hurt usability under time pressure (PaperTrail,
 * arXiv 2602.21045). Citations the wall stripped get their own collapsed
 * section, so "the AI was wrong here" has a physical landing spot.
 */
export default function ReferencesPanel({ result, activeRejectionId, selectedCitation, onClearSelection }) {
  const { t } = useTranslation();
  const [openHit, setOpenHit] = useState(null);
  const [highlight, setHighlight] = useState(null);
  const [removedOpen, setRemovedOpen] = useState(false);
  const cardRefs = useRef({});
  const removedRef = useRef(null);

  const rejection = (result?.oa?.rejections || []).find((r) => r.rejection_id === activeRejectionId);
  const draft = (result?.drafts || []).find((d) => d.rejection_id === activeRejectionId);
  const hits = useMemo(() => hitsForRejection(result, activeRejectionId), [result, activeRejectionId]);
  const retrieved = useMemo(() => new Set(hits.map((h) => h.patent_no)), [hits]);
  const cited = rejection?.cited_prior_art || [];
  const alignByRef = useMemo(() => aggregateAlignmentByRef(draft?.alignment), [draft]);
  const invalid = Array.isArray(draft?.invalid_citations) ? draft.invalid_citations : [];
  const demoInjected = useMemo(() => new Set(draft?.demo_injected_citations || []), [draft]);

  // Pinned card: resolved from the live selection — by ref token first
  // (precise when one patent grounds several passages), patent_no as fallback
  // (ElementTable clicks and untagged payloads carry no ref).
  const pinnedIdx = useMemo(() => {
    if (!selectedCitation || selectedCitation.removed) return -1;
    if (selectedCitation.ref) {
      const m = /^\[GROUNDED_REF_(\d+)\]$/.exec(selectedCitation.ref);
      const n = m ? Number(m[1]) : null;
      if (n != null) {
        const byRef = hits.findIndex((h) => h.metadata?.ref_index === n);
        if (byRef !== -1) return byRef;
      }
    }
    if (selectedCitation.patentNo) return hits.findIndex((h) => h.patent_no === selectedCitation.patentNo);
    return -1;
  }, [selectedCitation, hits]);

  useEffect(() => {
    // Every non-pinning path clears the flash index: it is a bare position in
    // `hits`, so left stale (selection cleared mid-flash, rejection switched)
    // it would mark an unrelated card in the next list as selected.
    if (!selectedCitation?.nonce) {
      setHighlight(null);
      return undefined;
    }
    if (selectedCitation.removed) {
      // A [CITATION_REMOVED] pill has no card — land on the stripped-citations
      // section instead, expanded.
      setHighlight(null);
      setRemovedOpen(true);
      removedRef.current?.scrollIntoView?.({ behavior: scrollBehavior(), block: 'center' });
      return undefined;
    }
    if (pinnedIdx === -1) {
      setHighlight(null);
      return undefined;
    }
    const el = cardRefs.current[pinnedIdx];
    el?.scrollIntoView?.({ behavior: scrollBehavior(), block: 'center' });
    setHighlight(pinnedIdx);
    const id = window.setTimeout(() => setHighlight((cur) => (cur === pinnedIdx ? null : cur)), 2200);
    return () => window.clearTimeout(id);
    // nonce re-fires repeated clicks on the same pill.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedCitation?.nonce]);

  if (!result) {
    return (
      <EmptyState
        bare
        icon={<Link2 className="mx-auto h-9 w-9 text-fg-muted" strokeWidth={1.5} aria-hidden="true" />}
        title={t('analyze.refs.empty_title')}
        description={t('analyze.refs.empty_desc')}
      />
    );
  }

  return (
    <div className="space-y-5" data-testid="references-panel">
      {invalid.length > 0 && (
        <section
          ref={removedRef}
          data-testid="evidence-removed-section"
          className="rounded-brand border border-danger/40 bg-danger-soft/50 px-3 py-2"
        >
          <button
            type="button"
            data-testid="evidence-removed-toggle"
            aria-expanded={removedOpen}
            onClick={() => setRemovedOpen((o) => !o)}
            className="flex w-full items-center gap-1.5 text-left text-sm font-medium text-danger"
          >
            {removedOpen ? (
              <ChevronDown className="h-4 w-4 shrink-0" aria-hidden="true" />
            ) : (
              <ChevronRight className="h-4 w-4 shrink-0" aria-hidden="true" />
            )}
            {t('evidence.removed_title', { count: invalid.length })}
          </button>
          {removedOpen && (
            <div className="mt-2 flex flex-col gap-1.5">
              <ul className="flex flex-col gap-1">
                {invalid.map((c) => (
                  <li key={c} className="flex flex-wrap items-center gap-2 break-all font-mono text-sm text-danger">
                    <ShieldX className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    {c}
                    {demoInjected.has(c) && (
                      <Badge tone="neutral" size="sm" className="font-sans">
                        {t('evidence.removed_demo_badge')}
                      </Badge>
                    )}
                  </li>
                ))}
              </ul>
              <p className="text-xs text-fg-secondary">{t('evidence.removed_note')}</p>
            </div>
          )}
        </section>
      )}

      {cited.length > 0 && (
        <section>
          <h3 className="mb-2 text-sm font-medium text-fg-muted">{t('analyze.refs.cited_title')}</h3>
          <ul className="flex flex-wrap gap-1.5">
            {cited.map((p) => (
              <li key={p}>
                <Badge tone={retrieved.has(p) ? 'brand' : 'neutral'} className="font-mono" title={retrieved.has(p) ? undefined : t('workspace.not_retrieved')}>
                  {p}
                  {!retrieved.has(p) && <span className="font-sans text-fg-muted">· {t('workspace.not_retrieved')}</span>}
                </Badge>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <h3 className="mb-2 text-sm font-medium text-fg-muted">{t('analyze.refs.rag_title')}</h3>
        {hits.length === 0 ? (
          <p className="rounded-brand border border-dashed border-line-strong bg-surface-sunken p-3 text-sm text-fg-muted">
            {t('analyze.refs.no_hits')}
          </p>
        ) : (
          <ol className="space-y-3">
            {hits.map((h, i) => {
              const n = h.metadata?.ref_index || i + 1;
              const pinned = pinnedIdx === i;
              const align = alignByRef?.[`[GROUNDED_REF_${h.metadata?.ref_index}]`];
              return (
                <li
                  key={`${h.patent_no}-${i}`}
                  ref={(el) => (cardRefs.current[i] = el)}
                  tabIndex={-1}
                  className={cn(
                    'rounded-brand border bg-surface-raised p-3 transition-colors',
                    highlight === i && 'ring-2 ring-brand-fg/30',
                    pinned ? 'border-brand-fg' : highlight === i ? 'border-brand-fg' : 'border-line'
                  )}
                  data-testid="reference-card"
                  data-selected={pinned ? 'true' : undefined}
                >
                  <div className="mb-1.5 flex flex-wrap items-center gap-2">
                    <Badge tone="brand" size="sm" className="font-mono">
                      {t('citation.pill')} {n}
                    </Badge>
                    <span className="font-mono text-sm font-medium text-fg">{h.patent_no}</span>
                    {h.examinerCited && (
                      <Badge tone="info" size="sm">
                        {t('workspace.cited_badge')}
                      </Badge>
                    )}
                    {pinned && (
                      <Badge tone="brand" size="sm">
                        {t('evidence.selected_badge')}
                      </Badge>
                    )}
                    <span className="ml-auto inline-flex items-center gap-1.5">
                      <span className="text-xs text-fg-muted">
                        {t('analyze.refs.score')} {Number(h.score ?? 0).toFixed(2)}
                      </span>
                      {pinned && (
                        <button
                          type="button"
                          data-testid="evidence-clear-selection"
                          aria-label={t('evidence.clear_selection')}
                          title={t('evidence.clear_selection')}
                          onClick={() => {
                            // This button unmounts with the pin — keep
                            // keyboard focus on the card it belonged to.
                            const card = cardRefs.current[i];
                            onClearSelection?.();
                            requestAnimationFrame(() => card?.focus?.());
                          }}
                          className="rounded p-0.5 text-fg-muted hover:bg-surface-hover hover:text-fg"
                        >
                          <X className="h-3.5 w-3.5" aria-hidden="true" />
                        </button>
                      )}
                    </span>
                  </div>
                  <div className="mb-1 flex flex-wrap items-center gap-2">
                    <p className="text-xs text-fg-muted">{h.section}</p>
                    {align && (
                      <AlignBadge align={align} t={t} />
                    )}
                  </div>
                  {pinned ? (
                    <PinnedPassage hit={h} sentenceText={selectedCitation?.sentenceText} align={align} t={t} />
                  ) : (
                    <p className="line-clamp-4 text-sm leading-6 text-fg-secondary">{h.text}</p>
                  )}
                  <Button variant="link" size="xs" className="mt-1 h-auto px-0" onClick={() => setOpenHit(h)}>
                    <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
                    {t('analyze.refs.open_full')}
                  </Button>
                </li>
              );
            })}
          </ol>
        )}
      </section>

      <Dialog open={!!openHit} onOpenChange={(o) => !o && setOpenHit(null)}>
        <DialogContent wide closeLabel={t('signoff.close')}>
          {openHit && (
            <>
              <DialogHeader>
                <DialogTitle className="font-mono">{openHit.patent_no}</DialogTitle>
                <DialogDescription>
                  {openHit.section} · {t('analyze.refs.score')} {Number(openHit.score ?? 0).toFixed(2)}
                </DialogDescription>
              </DialogHeader>
              <DialogBody>
                <p className="whitespace-pre-wrap text-[15px] leading-7 text-fg">{openHit.text}</p>
              </DialogBody>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}

const ALIGN_TONE = { supported: 'success', unsupported: 'warning', unverifiable: 'neutral' };

function AlignBadge({ align, t }) {
  const pct = Number.isFinite(align.lexical_support) ? Math.round(align.lexical_support * 100) : null;
  return (
    <Badge
      tone={ALIGN_TONE[align.status] || 'neutral'}
      size="sm"
      data-testid="evidence-align-badge"
      data-status={align.status}
      title={t('evidence.align.hint')}
    >
      {t(`evidence.align.${align.status}`)}
      {pct != null && <span className="font-normal">· {t('evidence.align.coverage', { pct })}</span>}
    </Badge>
  );
}

/**
 * The pinned card's body: full passage (no line clamp) with the terms it
 * shares with the draft sentence marked. Lexical overlap only — the hint says
 * so, and the neutral brand tint (not success green) keeps the highlight from
 * reading as "verified correct".
 */
function PinnedPassage({ hit, sentenceText, align, t }) {
  const segments = useMemo(
    () => segmentsWithMarks(hit.text, sharedTerms(sentenceText, hit.text)),
    [hit.text, sentenceText]
  );
  const anyMark = segments.some((s) => s.marked);
  return (
    <div className="flex flex-col gap-1.5">
      <p className="text-sm leading-6 text-fg-secondary">
        {segments.map((s, i) =>
          s.marked ? (
            <mark key={i} className="rounded-sm bg-brand-soft px-0.5 text-brand-fg">
              {s.text}
            </mark>
          ) : (
            <span key={i}>{s.text}</span>
          )
        )}
      </p>
      {anyMark && <p className="text-xs text-fg-muted">{t('evidence.marks_hint')}</p>}
      {align?.status === 'unsupported' && align.missing_terms?.length > 0 && (
        <p className="text-xs text-warning">
          {t('evidence.missing_terms', { terms: align.missing_terms.join('、') })}
        </p>
      )}
    </div>
  );
}
