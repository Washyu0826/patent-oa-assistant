import { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, Check, CheckCheck, ExternalLink, Pencil, ShieldX, Undo2, X } from 'lucide-react';
import { api, ApiError } from '../api/client.js';
import { toast } from '../lib/toast.jsx';
import { cn, scrollBehavior } from '../lib/utils';
import { Button } from './ui/button.jsx';
import { Kbd } from './ui/page.jsx';
import { Popover, PopoverContent, PopoverTrigger, Tooltip } from './ui/overlay.jsx';
import {
  CITATION_REMOVED,
  RISK_CITATION,
  RISK_LEGAL,
  RISK_TRANSITIONAL,
  applyEdit,
  classifyRisk,
  isAcceptBlocked,
  splitIntoLines,
} from '../lib/draftText.js';
import { useLineViewed } from '../lib/useLineViewed.js';

/**
 * Sentence-level review + sign-off export (responsibility boundary).
 *
 * Every line (segment) carries provenance:
 *   - source: 'ai_generated' | 'attorney_edited' | 'attorney_added'
 *             | 'paralegal_edited' | 'paralegal_added'
 *   - status: 'pending' | 'accepted' | 'excluded'. Excluded lines are still
 *     sent in the export payload (accepted=false) so provenance stays complete,
 *     but never reach the final document.
 *
 * Export gate: every line decided + "I have reviewed each item" ticked, and the
 * result must not be DEGRADED; the backend 409s without attorney_signoff. A line
 * carrying [CITATION_REMOVED] or [UNSUPPORTED_REF_n] cannot be accepted as-is.
 *
 * Keyboard on a focused line: A accept · E edit · X exclude · U undo; while
 * editing Ctrl+Enter saves, Esc cancels. IME composition never triggers them.
 *
 * `onProgress` reports {total, decided, accepted, excluded, exported} so the
 * workspace can show whole-OA progress across rejections.
 *
 * `saved` / `onSave` (research 09 FE-L1): the decisions also live in the
 * workspace above the routes. `saved` is what was there when this editor
 * mounted — restored if it belongs to the same draft — and `onSave` receives
 * every change, so leaving the page and coming back loses nothing.
 */
export default function DraftEditor({
  initialDraft,
  citationLookup,
  caseId,
  rejectionId,
  token,
  canExport = false,
  role,
  onCitationClick,
  alignmentByRef,
  groundedCitations = [],
  degraded = false,
  onProgress,
  saved,
  onSave,
  onReceipt,
  exportInFlight = false,
  onExportState,
}) {
  const { t } = useTranslation();
  const isParalegal = role === 'paralegal';
  const editedSource = isParalegal ? 'paralegal_edited' : 'attorney_edited';
  const addedSource = isParalegal ? 'paralegal_added' : 'attorney_added';
  // Restore only what was saved for THIS draft text.
  const [restored] = useState(() => (saved && saved.draft === initialDraft ? saved : null));
  const [lines, setLines] = useState(() => restored?.lines ?? splitIntoLines(initialDraft));
  const [editingIdx, setEditingIdx] = useState(null);
  const [editValue, setEditValue] = useState('');
  const [reviewed, setReviewed] = useState(() => restored?.reviewed ?? false);
  const [addingValue, setAddingValue] = useState('');
  const [exporting, setExporting] = useState(false);
  const [exportResult, setExportResult] = useState(() => restored?.exportResult ?? null);
  // The exact `lines` that were signed off and exported: a later change makes
  // a new array, so the workspace can tell exported work from unsaved work.
  const [exportedLines, setExportedLines] = useState(() => restored?.exportedLines ?? null);
  const [showOriginalIdx, setShowOriginalIdx] = useState(null);
  // --- Risk-tiered sign-off (item 3) ---
  // Per-line risk: citation markers are server-generated (authoritative);
  // statutes and direct patent cites come from grounded_citations + regex.
  const risks = useMemo(() => lines.map((l) => classifyRisk(l.text, groundedCitations)), [lines, groundedCitations]);
  // "Viewed" tracking for citation-bearing lines: dwell in viewport or any
  // explicit interaction. Restores with the saved review; old saves without
  // the field seed from already-decided lines (an individual decision WAS a
  // view — only accept-all must not count).
  const { viewed, markViewed, register, resetViewed } = useLineViewed({
    initial:
      restored?.viewed ??
      (restored ? restored.lines.filter((l) => l.status !== 'pending').map((l) => l.segment_id) : []),
  });
  const [showUnviewedWarning, setShowUnviewedWarning] = useState(false);
  const [groupPreview, setGroupPreview] = useState(false);
  // 2.2s ring on the line a jump landed on: programmatic focus() does not
  // match :focus-visible after a mouse click, so without this a mouse user
  // sees the scroll but cannot tell which line was the target.
  const [jumpFlashId, setJumpFlashId] = useState(null);
  const lineRefs = useRef({});
  const reviewedRef = useRef(null);
  // Stable per-line ref callbacks. An inline arrow would be a NEW callback
  // every render, so React would call old(null) + new(el) on each commit —
  // and register(null) clears the pending dwell timer, meaning any re-render
  // under 700ms (every keystroke, hover preview, markViewed itself) would
  // silently reset the viewed tracking.
  const lineRefCbs = useRef(new Map());
  function lineRef(id, isCitation) {
    const key = `${id}:${isCitation ? 1 : 0}`;
    let cb = lineRefCbs.current.get(key);
    if (!cb) {
      cb = (el) => {
        if (el) lineRefs.current[id] = el;
        else delete lineRefs.current[id];
        if (isCitation) register(el, id);
      };
      lineRefCbs.current.set(key, cb);
    }
    return cb;
  }
  // An export started by an EARLIER mount of this editor (the attorney left
  // and came back) reports through the workspace: the receipt and the
  // in-flight flag live there, and `exportInFlight` keeps the button disabled
  // until that export finishes — receipt or failure (review W2b-R2).
  const savedReceipt = saved && saved.draft === initialDraft ? (saved.exportResult ?? null) : null;
  const savedExportedLines = saved && saved.draft === initialDraft ? (saved.exportedLines ?? null) : null;
  useEffect(() => {
    // A receipt that landed after this editor mounted: adopt it with the
    // sentences it covered, so the signed-off panel shows and the next change
    // here does not save the receipt away.
    if (savedReceipt && savedReceipt !== exportResult) {
      setExportResult(savedReceipt);
      setExportedLines(savedExportedLines);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- react to a NEW receipt only
  }, [savedReceipt]);

  // A NEW draft resets the review. Not on mount: that would wipe what was
  // just restored.
  const draftRef = useRef(initialDraft);
  useEffect(() => {
    if (draftRef.current === initialDraft) return;
    draftRef.current = initialDraft;
    setLines(splitIntoLines(initialDraft));
    setReviewed(false);
    setExportResult(null);
    setExportedLines(null);
    setEditingIdx(null);
    setAddingValue('');
    setShowOriginalIdx(null);
    // The reset effect only clears the states it names — the viewed set and
    // the accept-all warning must not survive an in-place re-analysis.
    resetViewed();
    setShowUnviewedWarning(false);
    setGroupPreview(false);
    setJumpFlashId(null);
    lineRefCbs.current.clear();
  }, [initialDraft, resetViewed]);

  const acceptedCount = lines.filter((l) => l.status === 'accepted').length;
  const excludedCount = lines.filter((l) => l.status === 'excluded').length;
  const decidedCount = acceptedCount + excludedCount;
  const pendingCount = lines.length - decidedCount;
  const acceptBlocked = isAcceptBlocked;
  const acceptablePending = lines.filter((l) => l.status === 'pending' && !acceptBlocked(l)).length;
  const riskCounts = useMemo(() => {
    const c = { [RISK_CITATION]: 0, [RISK_LEGAL]: 0, [RISK_TRANSITIONAL]: 0 };
    for (const r of risks) c[r] += 1;
    return c;
  }, [risks]);
  const unviewedCitationIds = useMemo(
    () => lines.filter((l, i) => risks[i] === RISK_CITATION && !viewed.has(l.segment_id)).map((l) => l.segment_id),
    [lines, risks, viewed]
  );
  const pendingTransitionalIds = useMemo(
    () =>
      lines
        .filter((l, i) => risks[i] === RISK_TRANSITIONAL && l.status === 'pending' && !acceptBlocked(l))
        .map((l) => l.segment_id),
    [lines, risks, acceptBlocked]
  );
  // Group-accept only earns its place when it is NOT just accept-all renamed:
  // at least two transitional sentences pending, plus some other pending line.
  const showGroupAccept = pendingTransitionalIds.length >= 2 && pendingCount > pendingTransitionalIds.length;

  useEffect(() => {
    onSave?.({ draft: initialDraft, lines, reviewed, exportResult, exportedLines, viewed: [...viewed] });
  }, [onSave, initialDraft, lines, reviewed, exportResult, exportedLines, viewed]);

  useEffect(() => {
    if (!jumpFlashId) return undefined;
    const t = window.setTimeout(() => setJumpFlashId(null), 2200);
    return () => window.clearTimeout(t);
  }, [jumpFlashId]);

  // Also hands the per-sentence decisions up, so the workspace can export the
  // whole response in one document. Fires only when `lines` / export change.
  useEffect(() => {
    onProgress?.({
      total: lines.length,
      decided: decidedCount,
      accepted: acceptedCount,
      excluded: excludedCount,
      exported: !!exportResult,
      segments: lines.map((l) => ({
        segment_id: l.segment_id,
        text: l.text,
        source: l.source,
        accepted: l.status === 'accepted',
      })),
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- counts derive from `lines`
  }, [onProgress, lines, exportResult]);

  function setStatus(i, status) {
    // An individual decision counts as having viewed the sentence.
    markViewed(lines[i]?.segment_id);
    setLines((ls) => ls.map((l, idx) => (idx === i ? { ...l, status, ts: new Date().toISOString() } : l)));
  }
  function acceptAllPending() {
    // Deliberately does NOT mark lines viewed — this is the bypass path. If
    // citation sentences were skipped, say so (warn, never block: a hard
    // block gets worked around or abandoned; Buçinca CHI 2021).
    if (unviewedCitationIds.length > 0) setShowUnviewedWarning(true);
    const ts = new Date().toISOString();
    setLines((ls) =>
      ls.map((l) => (l.status === 'pending' && !acceptBlocked(l) ? { ...l, status: 'accepted', ts } : l))
    );
  }
  function acceptTransitionalPending() {
    const ids = new Set(pendingTransitionalIds);
    const ts = new Date().toISOString();
    setGroupPreview(false);
    setLines((ls) => ls.map((l) => (ids.has(l.segment_id) ? { ...l, status: 'accepted', ts } : l)));
  }
  function jumpToUnviewed() {
    const id = unviewedCitationIds[0];
    const el = lineRefs.current[id];
    el?.scrollIntoView?.({ behavior: scrollBehavior(), block: 'center' });
    el?.focus?.({ preventScroll: true });
    setJumpFlashId(id);
  }
  function startEdit(i) {
    markViewed(lines[i]?.segment_id);
    setEditingIdx(i);
    setEditValue(lines[i].text);
  }
  function commitEdit() {
    setLines((ls) => ls.map((l, idx) => (idx === editingIdx ? applyEdit(l, editValue, editedSource) : l)));
    setEditingIdx(null);
  }
  function addLine() {
    const text = addingValue.trim();
    if (!text) return;
    setLines((ls) => [
      ...ls,
      {
        segment_id: `seg-add-${ls.length}-${Date.now()}`,
        text,
        source: addedSource,
        status: 'accepted',
        ts: new Date().toISOString(),
      },
    ]);
    setAddingValue('');
  }

  function lineKeyDown(e, i) {
    if (editingIdx !== null) return;
    if (e.target !== e.currentTarget) return; // a pill / button inside the line has focus
    if (e.nativeEvent?.isComposing) return; // A2: zh-TW IME composition
    const k = e.key.toLowerCase();
    const l = lines[i];
    if (k === 'a' && l.status !== 'accepted' && !acceptBlocked(l)) {
      e.preventDefault();
      setStatus(i, 'accepted');
    } else if (k === 'x' && l.status !== 'excluded') {
      e.preventDefault();
      setStatus(i, 'excluded');
    } else if (k === 'e') {
      e.preventDefault();
      startEdit(i);
    } else if (k === 'u' && l.status !== 'pending') {
      e.preventDefault();
      setStatus(i, 'pending');
    }
  }

  async function doExport() {
    if (!reviewed || !canExport || !token || !caseId || pendingCount > 0 || degraded || exporting || exportInFlight) return;
    const segments = lines.map((l) => ({
      segment_id: l.segment_id,
      text: l.text,
      source: l.source,
      accepted: l.status === 'accepted',
    }));
    const sentLines = lines;
    // The handlers of THIS render: bound to the analysis on screen when the
    // export was clicked. A receipt that lands after a re-analysis or a
    // case switch is refused, not given to the newer analysis (W2b-S2).
    const report = { onReceipt, onExportState };
    setExporting(true);
    report.onExportState?.(true);
    try {
      const res = await api.exportDraft(token, {
        case_id: caseId,
        rejection_id: rejectionId,
        segments,
        attorney_signoff: true,
      });
      setExportResult(res);
      setExportedLines(sentLines);
      // Reported directly too: if the attorney left the page while the export
      // ran, this editor is gone and its effect will not report the receipt —
      // the sign-off happened on the server, so the workspace must know
      // (review W2b-D3). Only the receipt: the workspace merges it into the
      // CURRENT entry, so sentences changed during the export are kept (and
      // count as unsaved — they differ from `sentLines`) (review W2b-R1).
      const kept = report.onReceipt?.({ draft: initialDraft, exportResult: res, exportedLines: sentLines });
      // Refused (the analysis was replaced meanwhile): the sign-off happened,
      // but it is not shown anywhere — say so instead of "done" (W2b-T2).
      // The only notice that this sign-off happened: it stays until closed.
      if (kept === false) toast.info(t('signoff.export_superseded'), { duration: 0 });
      else toast.success(t('signoff.export_success'));
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        toast.error(t('signoff.signoff_required'));
      } else {
        toast.error(`${t('signoff.export_failed')}: ${e.message}`);
      }
    } finally {
      setExporting(false);
      report.onExportState?.(false);
    }
  }

  function downloadTxt() {
    if (!exportResult?.document) return;
    const blob = new Blob([exportResult.document], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${caseId || 'response'}${rejectionId ? '-' + rejectionId : ''}.txt`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  const progressPct = lines.length ? Math.round((decidedCount / lines.length) * 100) : 0;

  return (
    <div className="space-y-3">
      {/* Progress + legend. aria-live so screen readers hear progress. */}
      <div className="space-y-2 rounded-brand border border-line-subtle bg-surface-sunken px-3 py-2.5">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
          <span className="font-medium text-fg" aria-live="polite">
            {t('signoff.decided_count', { decided: decidedCount, total: lines.length })}
          </span>
          {acceptedCount > 0 && <span className="text-success">{t('signoff.accepted_count', { count: acceptedCount })}</span>}
          {excludedCount > 0 && <span className="text-danger">{t('signoff.excluded_count', { count: excludedCount })}</span>}
          <span className="ml-auto flex items-center gap-3 text-xs text-fg-muted">
            <span className="ai-line px-1">{t('signoff.source_ai')}</span>
            <span className="attorney-line px-1">{t('signoff.source_edited')}</span>
          </span>
        </div>
        <div
          className="h-1.5 overflow-hidden rounded-full bg-line"
          role="progressbar"
          aria-valuenow={decidedCount}
          aria-valuemin={0}
          aria-valuemax={lines.length}
          aria-label={t('signoff.decided_count', { decided: decidedCount, total: lines.length })}
        >
          <div className="h-full rounded-full bg-brand-fg transition-all" style={{ width: `${progressPct}%` }} />
        </div>
        {(riskCounts[RISK_CITATION] > 0 || riskCounts[RISK_LEGAL] > 0) && (
          <div
            data-testid="signoff-risk-summary"
            className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-muted"
          >
            <span>
              {t('signoff.risk_summary', {
                citation: riskCounts[RISK_CITATION],
                legal: riskCounts[RISK_LEGAL],
                transitional: riskCounts[RISK_TRANSITIONAL],
              })}
            </span>
            {riskCounts[RISK_CITATION] > 0 && (
              <span>
                {t('signoff.citation_viewed', {
                  viewed: riskCounts[RISK_CITATION] - unviewedCitationIds.length,
                  total: riskCounts[RISK_CITATION],
                })}
              </span>
            )}
            {unviewedCitationIds.length > 0 && (
              <button
                type="button"
                data-testid="signoff-next-unviewed"
                onClick={jumpToUnviewed}
                className="font-medium text-fg-link hover:underline"
              >
                {t('signoff.next_unviewed')} ↓
              </button>
            )}
          </div>
        )}
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-fg-muted">
          <span className="flex flex-wrap items-center gap-1.5">
            <Kbd>A</Kbd> {t('signoff.accept')} <Kbd>E</Kbd> {t('signoff.edit')} <Kbd>X</Kbd> {t('signoff.exclude')}{' '}
            <Kbd>U</Kbd> {t('signoff.undo')}
          </span>
          <span className="flex flex-wrap items-center gap-1.5">
            {showGroupAccept && (
              <Button
                size="xs"
                variant="outline"
                onClick={acceptTransitionalPending}
                onMouseEnter={() => setGroupPreview(true)}
                onMouseLeave={() => setGroupPreview(false)}
                onFocus={() => setGroupPreview(true)}
                onBlur={() => setGroupPreview(false)}
                data-testid="signoff-accept-group"
                title={t('signoff.accept_group_hint')}
                aria-label={`${t('signoff.accept_group', { count: pendingTransitionalIds.length })} — ${t('signoff.accept_group_hint')}`}
              >
                <Check className="h-3.5 w-3.5" aria-hidden="true" />
                {t('signoff.accept_group', { count: pendingTransitionalIds.length })}
              </Button>
            )}
            {acceptablePending > 1 && (
              <Button
                size="xs"
                variant="outline"
                onClick={acceptAllPending}
                data-testid="signoff-accept-all"
                className={cn(unviewedCitationIds.length > 0 && 'border-warning/60 text-warning')}
                title={
                  unviewedCitationIds.length > 0
                    ? t('signoff.accept_all_unviewed', { count: unviewedCitationIds.length })
                    : undefined
                }
              >
                {unviewedCitationIds.length > 0 ? (
                  <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                ) : (
                  <CheckCheck className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                {t('signoff.accept_all_rest', { count: acceptablePending })}
              </Button>
            )}
          </span>
        </div>
      </div>

      {/* role=alert, not status: the element is inserted together with its
          content, and a polite live region must pre-exist in the DOM to be
          announced — this is the sole feedback on the accept-all bypass. */}
      {showUnviewedWarning && unviewedCitationIds.length > 0 && (
        <div
          role="alert"
          data-testid="signoff-unviewed-warning"
          className="flex flex-col gap-2 rounded-brand border border-warning/50 bg-warning-soft px-3 py-2.5 text-sm text-warning"
        >
          <p className="flex items-start gap-2">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            {t('signoff.unviewed_warning', { count: unviewedCitationIds.length })}
          </p>
          <span className="flex flex-wrap gap-2 pl-6">
            <Button size="xs" variant="outline" onClick={jumpToUnviewed} data-testid="signoff-unviewed-review">
              {t('signoff.unviewed_review')}
            </Button>
            <Button
              size="xs"
              variant="ghost"
              onClick={() => {
                // The banner (and this button) unmounts: hand focus to the
                // next step instead of dropping it to <body>.
                setShowUnviewedWarning(false);
                const next = reviewedRef.current ?? document.getElementById(`add-line-${rejectionId}`);
                requestAnimationFrame(() => next?.focus?.());
              }}
              data-testid="signoff-unviewed-dismiss"
            >
              {t('signoff.unviewed_dismiss')}
            </Button>
          </span>
        </div>
      )}

      <ol className="space-y-1">
        {lines.map((l, i) => (
          <li
            key={l.segment_id}
            ref={lineRef(l.segment_id, risks[i] === RISK_CITATION)}
            data-testid="draft-line"
            data-status={l.status}
            data-risk={risks[i]}
            data-viewed={risks[i] === RISK_CITATION ? String(viewed.has(l.segment_id)) : undefined}
            tabIndex={0}
            onKeyDown={(e) => lineKeyDown(e, i)}
            onFocus={(e) => {
              if (e.target === e.currentTarget) markViewed(l.segment_id);
            }}
            aria-label={`${i + 1}. ${l.text}`}
            className={cn(
              'group relative flex items-start gap-2 rounded-brand py-1 pl-2.5 pr-1 transition-colors hover:bg-surface-hover focus-visible:bg-surface-hover',
              // Still undecided: a short bar at the left edge.
              l.status === 'pending' &&
                'before:absolute before:inset-y-2 before:left-0 before:w-[3px] before:rounded-full before:bg-accent',
              groupPreview &&
                risks[i] === RISK_TRANSITIONAL &&
                l.status === 'pending' &&
                !acceptBlocked(l) &&
                'bg-warning-soft/40',
              jumpFlashId === l.segment_id && 'ring-2 ring-warning/60'
            )}
          >
            <span className="w-6 shrink-0 pt-1 text-right font-mono text-xs text-fg-muted">{i + 1}</span>
            {risks[i] !== RISK_TRANSITIONAL && (
              <span
                data-testid="line-risk-tag"
                data-risk={risks[i]}
                className={cn(
                  'mt-1.5 inline-flex shrink-0 items-center gap-1 rounded border px-1 text-[10px] leading-4',
                  risks[i] === RISK_CITATION
                    ? 'border-brand-fg/30 bg-brand-soft text-brand-fg'
                    : 'border-info/30 bg-info-soft text-info'
                )}
              >
                {risks[i] === RISK_CITATION ? t('signoff.risk_citation') : t('signoff.risk_legal')}
                {risks[i] === RISK_CITATION && !viewed.has(l.segment_id) && (
                  <span
                    className="h-1.5 w-1.5 rounded-full bg-warning"
                    role="img"
                    aria-label={t('signoff.unviewed_dot')}
                    title={t('signoff.unviewed_dot')}
                  />
                )}
              </span>
            )}
            {editingIdx === i ? (
              <div className="flex-1">
                <textarea
                  value={editValue}
                  onChange={(e) => setEditValue(e.target.value)}
                  onKeyDown={(e) => {
                    // A2: Esc during IME composition cancels the COMPOSITION, not the edit.
                    if (e.nativeEvent?.isComposing) return;
                    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) commitEdit();
                    if (e.key === 'Escape') setEditingIdx(null);
                  }}
                  autoFocus
                  className="w-full rounded border border-success/50 bg-surface-raised p-2 font-serif text-base leading-8 text-fg"
                  rows={3}
                />
                <div className="mt-1.5 flex flex-wrap items-center gap-2">
                  <Button size="xs" onClick={commitEdit} className="bg-success text-fg-inverted hover:bg-success/90">
                    {t('signoff.save')}
                  </Button>
                  <Button size="xs" variant="ghost" onClick={() => setEditingIdx(null)}>
                    {t('signoff.cancel')}
                  </Button>
                  <span className="text-xs text-fg-muted">{t('signoff.edit_kbd_hint')}</span>
                </div>
              </div>
            ) : (
              <>
                <div className="min-w-0 flex-1">
                  <p
                    className={cn(
                      'px-1 font-serif text-base leading-8 text-fg',
                      l.status === 'excluded' && 'text-fg-muted line-through decoration-danger/50'
                    )}
                  >
                    {/* Inline, so the highlighter follows the words on every line. */}
                    <span className={l.source === 'ai_generated' ? 'ai-line' : 'attorney-line'}>
                      <CitationText
                        text={l.text}
                        citationLookup={citationLookup}
                        onCitationClick={onCitationClick}
                        alignmentByRef={alignmentByRef}
                        onPillOpen={() => markViewed(l.segment_id)}
                      />
                    </span>
                    {l.status === 'accepted' && (
                      <span className="ml-2 inline-flex items-center gap-1 align-middle text-xs font-medium text-success">
                        <Check className="h-3.5 w-3.5" aria-hidden="true" />
                        {sourceLabel(l.source, t)}
                      </span>
                    )}
                    {l.status === 'excluded' && (
                      <span className="ml-2 inline-flex items-center gap-1 align-middle text-xs font-medium text-danger no-underline">
                        <X className="h-3.5 w-3.5" aria-hidden="true" />
                        {t('signoff.excluded')}
                      </span>
                    )}
                  </p>
                  {l.edited_from && (
                    <div className="px-1">
                      <button
                        type="button"
                        onClick={() => setShowOriginalIdx(showOriginalIdx === i ? null : i)}
                        aria-expanded={showOriginalIdx === i}
                        className="text-xs text-fg-muted underline decoration-dotted underline-offset-2 hover:text-fg"
                      >
                        {showOriginalIdx === i ? t('signoff.hide_original') : t('signoff.view_original')}
                      </button>
                      {showOriginalIdx === i && (
                        <p className="mt-1 rounded border border-line bg-surface-sunken px-2 py-1 text-sm text-fg-muted line-through decoration-fg-muted/60">
                          {l.edited_from}
                        </p>
                      )}
                    </div>
                  )}
                </div>
                {/* Always visible (touch + keyboard), subdued until hover / focus. */}
                <div className="flex shrink-0 gap-0.5 opacity-70 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100">
                  {l.status !== 'accepted' &&
                    (acceptBlocked(l) ? (
                      <span
                        title={blockedReason(l.text, t)}
                        aria-label={blockedReason(l.text, t)}
                        data-testid="line-accept-blocked"
                        className="inline-flex cursor-not-allowed items-center gap-1 rounded px-1.5 py-1 text-xs font-medium text-fg-muted opacity-50"
                      >
                        <Check className="h-3.5 w-3.5" aria-hidden="true" />
                        <span className="hidden sm:inline">{t('signoff.accept')}</span>
                      </span>
                    ) : (
                      <LineAction label={t('signoff.accept')} testid="line-accept" onClick={() => setStatus(i, 'accepted')} className="text-success hover:bg-success-soft">
                        <Check className="h-3.5 w-3.5" aria-hidden="true" />
                      </LineAction>
                    ))}
                  <LineAction label={t('signoff.edit')} testid="line-edit" onClick={() => startEdit(i)} className="text-fg-secondary hover:bg-surface-sunken">
                    <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                  </LineAction>
                  {l.status !== 'excluded' && (
                    <LineAction label={t('signoff.exclude')} testid="line-exclude" onClick={() => setStatus(i, 'excluded')} className="text-danger hover:bg-danger-soft">
                      <X className="h-3.5 w-3.5" aria-hidden="true" />
                    </LineAction>
                  )}
                  {l.status !== 'pending' && (
                    <LineAction label={t('signoff.undo')} testid="line-undo" onClick={() => setStatus(i, 'pending')} className="text-fg-muted hover:bg-surface-sunken">
                      <Undo2 className="h-3.5 w-3.5" aria-hidden="true" />
                    </LineAction>
                  )}
                </div>
              </>
            )}
          </li>
        ))}
      </ol>

      {/* Human-added line */}
      <div className="flex items-start gap-2 pl-10">
        <div className="flex-1">
          <label className="sr-only" htmlFor={`add-line-${rejectionId}`}>
            {t('signoff.new_line_placeholder')}
          </label>
          <textarea
            id={`add-line-${rejectionId}`}
            value={addingValue}
            onChange={(e) => setAddingValue(e.target.value)}
            placeholder={t('signoff.new_line_placeholder')}
            className="w-full rounded border border-line-strong bg-surface-raised p-2 text-sm text-fg placeholder:text-fg-muted"
            rows={2}
          />
          <Button size="xs" variant="outline" onClick={addLine} disabled={!addingValue.trim()} className="mt-1.5">
            {t('signoff.add_line')}
          </Button>
        </div>
      </div>

      {/* Sign-off gate */}
      {canExport && (
        <div className="space-y-3 rounded-brand border border-line bg-surface-sunken p-3">
          <label className="flex items-start gap-2 text-sm text-fg">
            <input
              ref={reviewedRef}
              type="checkbox"
              checked={reviewed}
              onChange={(e) => setReviewed(e.target.checked)}
              className="mt-0.5 h-4 w-4 rounded border-line-strong accent-navy-900 dark:accent-navy-400"
              data-testid="signoff-checkbox"
            />
            <span>{t('signoff.review_each')}</span>
          </label>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm text-fg-muted" aria-live="polite">
              {degraded
                ? t('signoff.degraded_export_blocked')
                : pendingCount > 0
                  ? t('signoff.undecided_hint', { count: pendingCount })
                  : acceptedCount === 0
                    ? t('signoff.no_accepted')
                    : reviewed
                      ? null
                      : t('signoff.export_hint')}
            </p>
            <Button
              type="button"
              variant="primary"
              disabled={!reviewed || exporting || exportInFlight || acceptedCount === 0 || pendingCount > 0 || degraded}
              onClick={doExport}
              data-testid="signoff-export"
            >
              {exporting || exportInFlight ? t('signoff.exporting') : t('signoff.export')}
            </Button>
          </div>
        </div>
      )}

      {exportResult && (
        <ExportResultPanel result={exportResult} onDownload={downloadTxt} onClose={() => setExportResult(null)} t={t} />
      )}
    </div>
  );
}

function LineAction({ label, onClick, testid, className = '', children }) {
  return (
    <button
      type="button"
      onClick={onClick}
      data-testid={testid}
      aria-label={label}
      title={label}
      className={cn('inline-flex items-center gap-1 rounded px-1.5 py-1 text-xs font-medium transition-colors', className)}
    >
      {children}
      <span className="hidden sm:inline">{label}</span>
    </button>
  );
}

function ExportResultPanel({ result, onDownload, onClose, t }) {
  const s = result.provenance_summary || {};
  return (
    <div className="space-y-2 rounded-brand border border-success/40 bg-success-soft p-3" data-testid="export-result">
      <div className="flex items-center justify-between">
        <h4 className="text-sm font-semibold text-success">{t('signoff.result_title')}</h4>
        <Button type="button" variant="link" size="xs" onClick={onClose} className="text-fg-muted">
          {t('signoff.close')}
        </Button>
      </div>
      <p className="text-sm text-fg-secondary">
        {t('signoff.signed_off_by')}: <span className="font-medium text-fg">{result.signed_off_by}</span>
      </p>
      <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded border border-line bg-surface-raised p-2 text-sm text-fg">
        {result.document}
      </pre>
      <div className="flex flex-wrap gap-3 text-xs text-fg-muted">
        <span>{t('signoff.source_ai')}: {s.ai_generated ?? 0}</span>
        <span>{t('signoff.source_edited')}: {s.attorney_edited ?? 0}</span>
        <span>{t('signoff.source_added')}: {s.attorney_added ?? 0}</span>
        {(s.paralegal_edited ?? 0) > 0 && (
          <span>{t('signoff.source_paralegal_edited')}: {s.paralegal_edited}</span>
        )}
        {(s.paralegal_added ?? 0) > 0 && <span>{t('signoff.source_paralegal_added')}: {s.paralegal_added}</span>}
      </div>
      <p className="break-all font-mono text-xs text-fg-muted">
        {t('signoff.content_hash')}: {result.content_sha256}
      </p>
      <Button type="button" size="xs" onClick={onDownload} className="bg-success text-fg-inverted hover:bg-success/90">
        {t('signoff.download')}
      </Button>
    </div>
  );
}

function sourceLabel(source, t) {
  if (source === 'attorney_added') return t('signoff.source_added');
  if (source === 'attorney_edited') return t('signoff.source_edited');
  if (source === 'paralegal_added') return t('signoff.source_paralegal_added');
  if (source === 'paralegal_edited') return t('signoff.source_paralegal_edited');
  return t('signoff.accepted');
}

function blockedReason(text, t) {
  return text.includes(CITATION_REMOVED) ? t('signoff.citation_removed_no_accept') : t('alignment.no_accept');
}

/**
 * Renders a draft sentence with its citations as pills. Each pill opens an
 * accessible popover (focus / tap / Enter — not hover-only; UX_REVIEW T7) with
 * the source passage and a jump to the references panel. Also used for the
 * rejection's strategy paragraph, so no raw [GROUNDED_REF_n] marker is shown.
 */
export function CitationText({ text, citationLookup, onCitationClick, alignmentByRef, onPillOpen }) {
  const parts = useMemo(
    () => text.split(/(\[GROUNDED_REF_\d+\]|\[UNSUPPORTED_REF_\d+\]|\[CITATION_REMOVED\])/g),
    [text]
  );
  return (
    <>
      {parts.map((p, i) => {
        const grounded = /^\[GROUNDED_REF_(\d+)\]$/.exec(p);
        if (grounded) {
          return (
            <CitationPill
              key={i}
              n={grounded[1]}
              hit={citationLookup?.[p]}
              onCitationClick={onCitationClick}
              checkMethod={alignmentByRef ? (alignmentByRef[p] ?? 'membership') : null}
              sentenceText={text}
              onOpen={onPillOpen}
            />
          );
        }
        const unsupported = /^\[UNSUPPORTED_REF_(\d+)\]$/.exec(p);
        if (unsupported) {
          return (
            <CitationPill
              key={i}
              n={unsupported[1]}
              hit={citationLookup?.[`[GROUNDED_REF_${unsupported[1]}]`]}
              onCitationClick={onCitationClick}
              unsupported
              sentenceText={text}
              onOpen={onPillOpen}
            />
          );
        }
        if (p === CITATION_REMOVED)
          return <RemovedPill key={i} onCitationClick={onCitationClick} onOpen={onPillOpen} />;
        return <span key={i}>{p}</span>;
      })}
    </>
  );
}

function CitationPill({ n, hit, onCitationClick, unsupported = false, checkMethod = null, sentenceText = '', onOpen }) {
  const { t } = useTranslation();
  const label = unsupported ? `${t('alignment.unsupported_pill')} ${n}` : `${t('citation.pill')} ${n}`;
  // Hover-only convenience layer (500ms delay so a demo cursor gliding past
  // does not open it). Never the sole carrier: click/focus opens the popover
  // with the same passage (UX_REVIEW T7).
  const preview =
    !unsupported && hit ? (
      <span data-testid="citation-hover-preview">
        <span className="font-mono">{hit.patent_no}</span> · {hit.section}
        <br />
        {String(hit.text || '').slice(0, 100)}
        {(hit.text || '').length > 100 ? '…' : ''}
      </span>
    ) : null;
  return (
    <Popover onOpenChange={(open) => open && onOpen?.()}>
      <Tooltip content={preview} delayDuration={500}>
        <PopoverTrigger
          data-testid={unsupported ? 'unsupported-ref' : 'grounded-ref'}
          className={cn(
            'mx-0.5 inline-flex items-center gap-1 rounded border px-1.5 align-baseline font-mono text-xs leading-5 transition-colors',
            unsupported
              ? 'border-warning/50 bg-warning-soft text-warning hover:bg-warning-soft/70'
              : 'border-brand-fg/30 bg-brand-soft text-brand-fg hover:border-brand-fg/60'
          )}
        >
          {unsupported && <AlertTriangle className="h-3 w-3" aria-hidden="true" />}
          {label}
        </PopoverTrigger>
      </Tooltip>
      <PopoverContent className="w-96">
        {unsupported && (
          <p className="mb-2 flex items-start gap-1.5 rounded bg-warning-soft px-2 py-1.5 text-sm text-warning">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            {t('alignment.no_accept')}
          </p>
        )}
        {!unsupported && checkMethod && (
          <p data-testid="citation-check-status" className="mb-2 text-sm text-fg-secondary">
            {t(`citation.check.${checkMethod}`)}
          </p>
        )}
        {hit ? (
          <>
            <p className="text-xs text-fg-muted">{t('citation.source')}</p>
            <p className="mt-0.5 font-mono text-sm font-medium text-fg">
              {hit.patent_no}
              <span className="ml-1 font-sans font-normal text-fg-muted">· {hit.section}</span>
            </p>
            <blockquote className="mt-2 max-h-48 overflow-y-auto border-l-2 border-line-strong pl-3 font-serif text-sm leading-relaxed text-fg-secondary">
              {hit.text}
            </blockquote>
            {onCitationClick && (
              <Button
                variant="outline"
                size="xs"
                className="mt-3"
                onClick={() =>
                  onCitationClick({
                    patentNo: hit.patent_no,
                    ref: `[GROUNDED_REF_${n}]`,
                    sentenceText,
                    nonce: Date.now(),
                  })
                }
              >
                <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                {t('citation.open_in_panel')}
              </Button>
            )}
          </>
        ) : (
          <p className="text-sm text-fg-muted">{t('citation.no_source')}</p>
        )}
      </PopoverContent>
    </Popover>
  );
}

function RemovedPill({ onCitationClick, onOpen }) {
  const { t } = useTranslation();
  return (
    <Popover onOpenChange={(open) => open && onOpen?.()}>
      <PopoverTrigger
        data-testid="citation-removed"
        className="mx-0.5 inline-flex items-center gap-1 rounded border border-danger/40 bg-danger-soft px-1.5 align-baseline font-mono text-xs leading-5 text-danger"
      >
        <ShieldX className="h-3 w-3" aria-hidden="true" />
        {t('citation.removed_pill')}
      </PopoverTrigger>
      <PopoverContent className="w-80">
        <p className="text-sm font-medium text-danger">{t('citation.removed_title')}</p>
        <p className="mt-1 text-sm text-fg-secondary">{t('citation.removed_body')}</p>
        {onCitationClick && (
          <Button
            variant="outline"
            size="xs"
            className="mt-3"
            data-testid="citation-removed-panel-link"
            onClick={() => onCitationClick({ removed: true, nonce: Date.now() })}
          >
            <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
            {t('citation.view_removed_in_panel')}
          </Button>
        )}
      </PopoverContent>
    </Popover>
  );
}
