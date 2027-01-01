import { useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ChevronRight, Loader2, MapPin } from 'lucide-react';

import { claimRanges, documentsCompared, unwrapped } from '../../lib/letter.js';
import { cn } from '../../lib/utils';
import { Button } from '../ui/button.jsx';
import { Field, Textarea } from '../ui/field.jsx';

/** The notice's own words. */
export function Original({ className, children }) {
  return (
    <blockquote
      className={cn('font-kai text-fg text-base leading-relaxed whitespace-pre-line', className)}
    >
      {unwrapped(children)}
    </blockquote>
  );
}

/** "Show in the letter": only for a passage that was found there. */
export function ShowInLetter({ span, onShow, doc }) {
  const { t } = useTranslation();
  if (!span) return null;
  return (
    <Button variant="link" size="xs" className="h-auto px-0" onClick={() => onShow(span)}>
      <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
      {t('letter.issues.show_in_letter', { doc })}
    </Button>
  );
}

/**
 * What a reply is made of: which feature of a claim the examiner finds in which cited
 * document, which one he himself says a document lacks, and where he shows none. The
 * overview comes first; a row opens to his sentence and to a place for the applicant's
 * own words. Nothing here is written by a model. Where the rules cannot tell what a sentence
 * says of a feature (`to_read`), the cell says so and gives the sentence; if they do read there
 * that the document differs (`conceded`), it says that much.
 */
export function Comparison({ card, reading, publications, first, notes, target, onShow, doc }) {
  const { t } = useTranslation();
  const { tables, together } = card;
  if (!tables.length && !together) return null;
  const names = tables[0]?.documents || [];
  const name = (n) =>
    n === 0 ? t('letter.table.no_document') : names[n - 1] || t('letter.table.document', { n });
  const point = { name, notes, onShow, doc };
  return (
    <div className="border-line-subtle mt-5 border-t pt-4" data-testid="letter-comparison">
      <h4 className="text-fg text-base font-semibold">{t('letter.table.title')}</h4>
      {first && (
        <p className="text-fg-secondary mt-1 text-sm">{t('letter.table.what', { target })}</p>
      )}
      {reading && tables.some((table) => !table.asked) ? (
        <p className="text-fg-secondary mt-2 flex items-center gap-2 text-base">
          <Loader2 className="text-fg-link h-4 w-4 shrink-0 animate-spin" aria-hidden="true" />
          {t('letter.table.sorting')}
        </p>
      ) : (
        <>
          {tables.length > 0 && (
            <Table tables={tables} publications={publications} first={first} point={point} />
          )}
          <Unlisted tables={tables} point={point} />
          {together && <Together together={together} point={point} />}
        </>
      )}
    </div>
  );
}

function Table({ tables, publications, first, point }) {
  const { t } = useTranslation();
  const groups = tables.filter((table) => table.rows.length);
  if (!groups.length) {
    const read = tables.some((table) => !table.asked && table.unlisted.length);
    return (
      <p className="text-fg-secondary mt-1 text-sm">
        {t(read ? 'letter.table.unasked' : 'letter.table.empty')}
      </p>
    );
  }
  const columns = documentsCompared(groups);
  const rows = groups.flatMap((table) => table.rows);
  const cells = rows.flatMap((row) => row.said);
  const unsure = rows.flatMap((row) => row.to_read);
  const differs = unsure.some(isDifferent);
  const lead = cells.some((c) => !c.has)
    ? 'concedes'
    : cells.some((c) => c.document === 0)
      ? 'asserts'
      : cells.length && !differs
        ? 'finds_all'
        : null;
  // The first row to answer from stands open, to show what a row holds: one the examiner
  // concedes outright, if there is any.
  const conceded = rows.find((row) => row.said.some((c) => !c.has));
  const opened = (conceded || rows.find((row) => row.opens))?.key;
  const numbers = columns.filter((n) => publications[n] && !groups[0].documents.length);
  return (
    <>
      <p className="text-fg-secondary mt-1 text-sm">
        {lead && t(`letter.table.lead.${lead}`)}
        {differs && t('letter.table.lead.differs')}
        {!unsure.every(isDifferent) && t('letter.table.lead.to_read')}
      </p>
      {/* Explicit roles: on a phone the rows are laid out as blocks, and a browser then no
          longer reports a table. */}
      <table
        role="table"
        className="mt-2 w-full border-collapse text-left max-sm:block"
        data-testid="letter-table"
      >
        <thead role="rowgroup" className="max-sm:sr-only">
          <tr role="row" className="text-fg-muted border-line border-b text-sm">
            <th role="columnheader" scope="col" className="py-2 pr-3 pl-6 font-medium">
              {t('letter.table.feature')}
            </th>
            {columns.map((n) => (
              <th
                key={n}
                role="columnheader"
                scope="col"
                className="w-20 px-2 py-2 font-medium whitespace-nowrap"
              >
                {point.name(n)}
              </th>
            ))}
          </tr>
        </thead>
        {groups.map((table, i) => (
          <tbody key={i} role="rowgroup" className="max-sm:block">
            {tables.length > 1 && (
              <tr role="row" className="max-sm:block">
                <th
                  role="rowheader"
                  scope="rowgroup"
                  colSpan={columns.length + 1}
                  className="text-fg-link pt-4 pb-1 text-sm font-medium max-sm:block"
                >
                  {t('letter.issues.claims', {
                    claims: claimRanges(table.claims, t('letter.comma')) || '—',
                  })}
                </th>
              </tr>
            )}
            {table.rows.map((row) => (
              <Row
                key={row.key}
                row={row}
                columns={columns}
                startsOpen={row.key === opened}
                point={point}
              />
            ))}
          </tbody>
        ))}
      </table>
      {numbers.length > 0 && (
        <p
          className="text-fg-muted mt-2 flex flex-wrap gap-x-4 text-sm"
          data-testid="letter-publications"
        >
          {numbers.map((n) => (
            <span key={n}>
              {t('letter.table.number', { document: point.name(n), number: publications[n] })}
            </span>
          ))}
          {first && <span className="basis-full">{t('letter.table.find')}</span>}
        </p>
      )}
    </>
  );
}

/** Where the examiner names a difference, or no document, and no row shows it. */
function Unlisted({ tables, point }) {
  const { t } = useTranslation();
  const left = tables.filter((table) => table.unlisted.length);
  if (!left.length) return null;
  return (
    <div className="mt-4 flex flex-col gap-3" data-testid="letter-unlisted">
      {tables.some((table) => table.rows.length) && (
        <p className="text-fg-secondary text-sm">{t('letter.table.unlisted')}</p>
      )}
      {left.map((table, i) => (
        <div key={i} className="flex flex-col gap-3">
          {tables.length > 1 && (
            <p className="text-fg-link text-sm font-medium">
              {t('letter.issues.claims', {
                claims: claimRanges(table.claims, t('letter.comma')) || '—',
              })}
            </p>
          )}
          {table.unlisted.map((cell) => (
            <Point key={cell.key} id={cell.key} cells={[cell]} {...point} />
          ))}
        </div>
      ))}
    </div>
  );
}

function Row({ row, columns, startsOpen, point }) {
  const [open, setOpen] = useState(startsOpen || Boolean(point.notes.of(row.key)));
  const panel = useId();
  const cells = [...row.said, ...row.to_read];
  const said = new Map(cells.map((cell) => [cell.document, cell]));
  return (
    <>
      <tr
        role="row"
        data-testid="letter-feature"
        className={cn(
          'border-line-subtle align-baseline max-sm:flex max-sm:flex-wrap max-sm:gap-x-4 max-sm:border-t max-sm:py-2.5',
          !open && 'sm:border-b'
        )}
      >
        <th role="rowheader" scope="row" className="py-0 pr-3 font-normal max-sm:w-full">
          <button
            type="button"
            aria-expanded={open}
            aria-controls={panel}
            onClick={() => setOpen((v) => !v)}
            className="text-fg hover:text-fg-link flex w-full items-start gap-2 rounded text-left text-base sm:py-2.5"
          >
            <ChevronRight
              className={cn(
                'text-fg-muted mt-1 h-4 w-4 shrink-0 transition-transform',
                open && 'rotate-90'
              )}
              aria-hidden="true"
            />
            {row.feature}
          </button>
        </th>
        {columns.map((n) => {
          const cell = said.get(n);
          return (
            <td
              key={n}
              role="cell"
              className={cn('text-base max-sm:pl-6 sm:px-2 sm:py-2.5', !cell && 'max-sm:hidden')}
            >
              {n > 0 && (
                <span className="text-fg-muted mr-1.5 text-sm sm:hidden">{point.name(n)}</span>
              )}
              <Cell cell={cell} />
            </td>
          );
        })}
      </tr>
      <tr role="row" id={panel} hidden={!open} className={cn(open && 'max-sm:block')}>
        <td role="cell" colSpan={columns.length + 1} className="pb-3 max-sm:block">
          <Point id={row.key} cells={cells} feature={row.feature} {...point} />
        </td>
      </tr>
    </>
  );
}

function Cell({ cell }) {
  const { t } = useTranslation();
  if (!cell)
    return (
      <span className="text-fg-muted">
        <span aria-hidden="true">—</span>
        <span className="sr-only">{t('letter.table.silent')}</span>
      </span>
    );
  if (isDifferent(cell))
    return (
      <span className="border-success text-success rounded-full border px-2.5 py-0.5 text-sm font-medium">
        {t('letter.table.differs')}
      </span>
    );
  if (isToRead(cell))
    return <span className="text-fg-secondary text-sm">{t('letter.table.to_read')}</span>;
  if (cell.document === 0)
    return <span className="text-fg text-sm font-medium">{t('letter.table.asserted')}</span>;
  if (cell.has) return <span className="text-fg">{t('letter.table.has')}</span>;
  return (
    <span className="bg-success-soft text-success rounded-full px-2.5 py-0.5 text-sm font-semibold">
      {t('letter.table.lacks')}
    </span>
  );
}

/** A sentence without a verdict. Not the same as `has: false`. */
const isToRead = (cell) => !('has' in cell);
/** … in which the examiner does name a difference. Whether it is this feature is for the reader. */
const isDifferent = (cell) => isToRead(cell) && cell.conceded && cell.document > 0;

const whatItSays = (cell) => {
  if (isToRead(cell))
    return `letter.table.says_${cell.conceded ? 'differs' : 'to_read'}${cell.document ? '' : '_none'}`;
  if (cell.document === 0) return 'letter.table.says_asserted';
  return cell.has ? 'letter.table.says_has' : 'letter.table.says_lacks';
};

/** The examiner's sentences about one feature, and what the applicant says to them. */
function Point({ id, cells, feature, name, notes, onShow, doc }) {
  const { t } = useTranslation();
  const sure = cells.filter((c) => !isToRead(c));
  const found = sure.find((c) => c.has && c.document > 0);
  const lacks = sure.some((c) => !c.has) || cells.some(isDifferent);
  const asserted = cells.some((c) => c.document === 0 && (!isToRead(c) || c.conceded));
  // One sentence often speaks about two documents.
  const sentences = [...new Set(cells.map((c) => c.quote))].map((quote) => [
    quote,
    cells.filter((c) => c.quote === quote),
  ]);
  const kind = lacks ? 'lacks' : asserted ? 'asserted' : found ? 'has' : 'to_read';
  const place =
    found &&
    (found.where ? `${name(found.document)} ${unwrapped(found.where)}` : name(found.document));
  return (
    <Panel
      id={id}
      question={t(`letter.table.ask.${kind}`, { place })}
      hint={
        kind === 'has' || kind === 'to_read'
          ? undefined
          : t(`letter.table.hint.${kind === 'lacks' && found ? 'lacks_but' : kind}`, {
              found: found && name(found.document),
            })
      }
      about={feature}
      notes={notes}
    >
      {sentences.map(([quote, same]) => (
        <figure key={quote}>
          <figcaption className="text-fg-muted flex items-center justify-between gap-3 text-sm">
            <span className="flex flex-col">
              {same.map((c) => (
                <span key={c.document}>{t(whatItSays(c), { document: name(c.document) })}</span>
              ))}
            </span>
            <ShowInLetter span={same[0].span} onShow={onShow} doc={doc} />
          </figcaption>
          <Original className="mt-1">{quote}</Original>
        </figure>
      ))}
    </Panel>
  );
}

/** Why anybody would put the documents together: what an inventive-step reply argues about most. */
function Together({ together, point }) {
  const { t } = useTranslation();
  const { documents, why, gap, key } = together;
  const { notes, onShow, doc } = point;
  return (
    <div className="mt-5" data-testid="letter-together">
      <h5 className="text-fg text-base font-semibold">
        {t('letter.table.together', { documents: documents.join(t('letter.comma')) })}
      </h5>
      {gap && <p className="text-fg-secondary mt-0.5 text-sm">{t(`letter.table.gap.${gap}`)}</p>}
      <div className="mt-2">
        <Panel
          id={key}
          question={t('letter.table.ask.together')}
          hint={t('letter.table.hint.together')}
          notes={notes}
        >
          {why.map((w) => (
            <figure key={w.quote}>
              <figcaption className="text-fg-muted flex items-center justify-between gap-3 text-sm">
                {t('letter.table.says_why')}
                <ShowInLetter span={w.span} onShow={onShow} doc={doc} />
              </figcaption>
              <Original className="mt-1">{w.quote}</Original>
            </figure>
          ))}
        </Panel>
      </div>
    </div>
  );
}

function Panel({ id, question, hint, about, notes, children }) {
  return (
    <div className="bg-surface-sunken/70 flex flex-col gap-3 rounded-lg px-3.5 py-3">
      {children}
      <Field label={question} hint={hint} className="[&>label]:text-fg [&>label]:text-base">
        <Textarea
          rows={2}
          value={notes.of(id)}
          onChange={(e) => notes.write(id, e.target.value)}
          aria-label={about ? `${about}：${question}` : undefined}
          className="field-sizing-content min-h-16 text-base"
        />
      </Field>
    </div>
  );
}
