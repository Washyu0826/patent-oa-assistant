import { useTranslation } from 'react-i18next';
import { Table2 } from 'lucide-react';

import { coveragePct, statusCounts, statusKey, statusTone } from '../../lib/elementTable.js';

/* Tone keys come from lib/elementTable.js (tested contract); the classes map
   them onto the semantic status tokens, so dark mode needs no pairs here. */
const TONE_CLS = {
  rose: 'bg-danger-soft text-danger',
  amber: 'bg-warning-soft text-warning',
  emerald: 'bg-success-soft text-success',
  slate: 'bg-surface-sunken text-fg-secondary',
};

/**
 * Q15/Q16 claim-element comparison table for one rejection.
 *
 * One table per charted independent claim: element | prior-art passage |
 * finding | difference. The passage button uses the same onCitationClick
 * contract as the draft citation pills, so the ReferencesPane scrolls to and
 * highlights the matching reference card.
 */
export default function ElementTable({ tables, onCitationClick }) {
  const { t } = useTranslation();
  if (!tables?.length) return null;
  return (
    <section className="space-y-4" data-testid="element-tables" aria-label={t('element_table.heading')}>
      {tables.map((table) => (
        <ClaimTable
          key={`${table.rejection_id}-${table.claim_no}`}
          table={table}
          onCitationClick={onCitationClick}
          t={t}
        />
      ))}
    </section>
  );
}

function ClaimTable({ table, onCitationClick, t }) {
  const counts = statusCounts(table);
  const headingId = `et-${table.rejection_id}-${table.claim_no}`;
  return (
    <div className="overflow-hidden rounded-brand bg-surface-raised shadow-elev-1" data-testid="element-table">
      <div className="flex flex-wrap items-center gap-2 border-b border-line-subtle px-3 py-2 text-xs">
        <Table2 className="h-4 w-4 text-accent" aria-hidden="true" />
        <span id={headingId} className="font-semibold">
          {t('element_table.heading')} · {t('element_table.claim', { no: table.claim_no })}
        </span>
        <span className="rounded-full bg-surface-sunken px-2 py-0.5 text-2xs text-fg-secondary">
          {t(`element_table.method.${table.method === 'llm' ? 'llm' : 'rules'}`)}
        </span>
        <span className="ml-auto flex flex-wrap gap-1">
          {['disclosed', 'partial', 'not_disclosed'].map((s) =>
            counts[s] ? (
              <StatusChip key={s} status={s} t={t} suffix={` ${counts[s]}`} />
            ) : null
          )}
        </span>
      </div>
      {table.evidence_available === false && (
        <p className="border-b border-line-subtle px-3 py-2 text-xs text-fg-secondary" data-testid="element-table-no-evidence">
          {t('element_table.no_evidence_note')}
        </p>
      )}
      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs" aria-labelledby={headingId}>
          <thead className="text-2xs uppercase tracking-wider text-fg-muted">
            <tr>
              <th scope="col" className="px-3 py-1.5">{t('element_table.col_element')}</th>
              <th scope="col" className="px-3 py-1.5">{t('element_table.col_evidence')}</th>
              <th scope="col" className="px-3 py-1.5">{t('element_table.col_status')}</th>
              <th scope="col" className="px-3 py-1.5">{t('element_table.col_difference')}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line-subtle border-t border-line-subtle">
            {table.elements.map((el) => (
              <tr key={el.index} className="align-top" data-testid="element-row" data-status={el.status}>
                <td className="px-3 py-2">
                  {el.is_preamble && (
                    <span className="mr-1 text-2xs uppercase text-fg-muted">
                      {t('element_table.preamble')}
                    </span>
                  )}
                  {el.text}
                </td>
                <td className="px-3 py-2">
                  <Evidence el={el} onCitationClick={onCitationClick} t={t} />
                </td>
                <td className="px-3 py-2 whitespace-nowrap">
                  <StatusChip status={el.status} t={t} />
                  {coveragePct(el.lexical_support) != null && el.status !== 'no_evidence' && (
                    <div className="mt-1 text-2xs text-fg-muted">
                      {t('element_table.score', { pct: coveragePct(el.lexical_support) })}
                    </div>
                  )}
                </td>
                <td className="px-3 py-2 text-fg-secondary">
                  <Difference el={el} t={t} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="border-t border-line-subtle px-3 py-1.5 text-2xs text-fg-muted">
        {t('element_table.disclaimer')}
      </p>
    </div>
  );
}

function StatusChip({ status, t, suffix = '' }) {
  return (
    <span
      className={`inline-block rounded px-1.5 py-0.5 text-2xs font-medium ${TONE_CLS[statusTone(status)]}`}
      data-testid="element-status"
    >
      {t(statusKey(status))}
      {suffix}
    </span>
  );
}

function Evidence({ el, onCitationClick, t }) {
  const ev = el.evidence;
  if (!ev) return <span className="text-fg-muted">—</span>;
  const label = `${ev.patent_no}${ev.section ? ` / ${ev.section}` : ''}`;
  return (
    <div>
      {onCitationClick ? (
        <button
          type="button"
          onClick={() => onCitationClick({ patentNo: ev.patent_no, nonce: Date.now() })}
          aria-label={t('element_table.open_ref', { patent: ev.patent_no })}
          className="font-mono text-2xs text-fg-link underline decoration-dotted hover:opacity-80 focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-accent"
          data-testid="element-evidence-link"
        >
          [{ev.ref_index}] {label}
        </button>
      ) : (
        <span className="font-mono text-2xs">[{ev.ref_index}] {label}</span>
      )}
      <p className="mt-1 line-clamp-4 text-fg-secondary" title={ev.passage}>
        {ev.passage}
      </p>
    </div>
  );
}

function Difference({ el, t }) {
  if (el.status === 'no_evidence') return <span className="text-fg-muted">—</span>;
  if (el.missing_terms?.length) {
    return <span>{t('element_table.missing', { terms: el.missing_terms.join('、') })}</span>;
  }
  return <span className="text-fg-muted">{t('element_table.all_found')}</span>;
}
