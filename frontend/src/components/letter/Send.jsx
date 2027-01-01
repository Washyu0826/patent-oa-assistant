import { useTranslation } from 'react-i18next';

import { Card } from '../ui/card.jsx';
import { Official } from './Official.jsx';

const page = (id) => `https://www.tipo.gov.tw/tw/patents/${id}.html`;

/** What goes to the office, and the page of the office that has the form for it. */
const PAPERS = {
  office_action: [
    ['reply', page('474-5279')],
    ['amend', page('469-6520')],
    ['extend', page('469-6483')],
  ],
  rejection_decision: [
    ['reexam', page('469-6513')],
    ['amend', page('469-6520')],
  ],
};
const WAYS = ['post', 'desk', 'online'];
const BEFORE = ['each', 'public'];

/**
 * The last step of somebody who replies without an attorney: which papers, which way, and
 * what is easily missed. Rules of the office, not advice; every one of them is in
 * data/official_sources.json, where a script looks whether it still holds.
 */
export function Send({ kind, doc }) {
  const { t } = useTranslation();
  const papers = PAPERS[kind];
  if (!papers) return null;
  return (
    <section aria-labelledby="letter-send" data-testid="letter-send">
      <h2 id="letter-send" className="text-fg text-xl font-bold tracking-tight sm:text-2xl">
        {t('letter.send.title')}
      </h2>
      <p className="text-fg-muted mt-1 mb-3 text-sm">{t('letter.send.lead', { doc })}</p>
      <Card className="divide-line-subtle divide-y">
        <Group title={t('letter.send.papers')}>
          {papers.map(([id, href]) => (
            <Row key={id} title={t(`letter.send.paper.${id}.title`)}>
              {t(`letter.send.paper.${id}.body`)}{' '}
              <Official href={href}>{t(`letter.send.paper.${id}.form`)}</Official>
            </Row>
          ))}
        </Group>
        <Group title={t('letter.send.ways')} note={t('letter.send.not_by')}>
          {WAYS.map((id) => (
            <Row key={id} title={t(`letter.send.way.${id}.title`)}>
              {t(`letter.send.way.${id}.body`)}
            </Row>
          ))}
        </Group>
        <Group title={t('letter.send.before')}>
          {BEFORE.map((id) => (
            <Row key={id} title={t(`letter.send.check.${id}.title`)}>
              {t(`letter.send.check.${id}.body`)}
            </Row>
          ))}
        </Group>
      </Card>
      <p className="text-fg-muted mt-2 text-xs">{t('letter.send.basis')}</p>
    </section>
  );
}

function Group({ title, note, children }) {
  return (
    <div className="px-5 py-4">
      <h3 className="text-fg-muted text-sm">{title}</h3>
      <dl className="mt-2 flex flex-col gap-3">{children}</dl>
      {note && <p className="text-fg-secondary mt-3 text-sm">{note}</p>}
    </div>
  );
}

function Row({ title, children }) {
  return (
    <div className="grid gap-x-4 gap-y-0.5 sm:grid-cols-[11rem_minmax(0,1fr)]">
      <dt className="text-fg text-base font-semibold">{title}</dt>
      <dd className="text-fg-secondary text-sm leading-6">{children}</dd>
    </div>
  );
}
