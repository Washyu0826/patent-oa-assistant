import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { FileText, RotateCcw } from 'lucide-react';

import { useExplain } from '../../api/queries.js';
import { formatDate } from '../../lib/format.js';
import {
  OUTLINE,
  applicationNumber,
  claimRanges,
  inOriginalWords,
  markSpans,
  objectionCards,
  publications,
  questionsToAsk,
} from '../../lib/letter.js';
import { sampleLetter } from '../../lib/letterSample.js';
import { TRIAL } from '../../lib/trial.js';
import { cn, scrollBehavior } from '../../lib/utils';
import { RecordedNote } from '../../trial/RecordedNote.jsx';
import ErrorBanner from '../ErrorBanner.jsx';
import { DeadlineCard } from '../letter/DeadlineCard.jsx';
import { LetterInput } from '../letter/LetterInput.jsx';
import { CheckReport, Objections } from '../letter/Objections.jsx';
import { Options } from '../letter/Options.jsx';
import { Send } from '../letter/Send.jsx';
import { Takeaway } from '../letter/Takeaway.jsx';
import { Button } from '../ui/button.jsx';
import { Card } from '../ui/card.jsx';
import { Page, PageHeader } from '../ui/page.jsx';

/**
 * The applicant's page (role `applicant`): one letter in, three answers out —
 * what it says, by when, what can be done.
 *
 * Three rules shape it (docs/DESIGN_SYSTEM.md, applicant view):
 *   • The original text sits right under every plain sentence. Most readers do
 *     not follow source links, so a source behind a link is no source.
 *   • What the check removed is shown as removed, with the reason.
 *   • The date is shown with every step that led to it, so it can be redone by
 *     hand.
 */

const TryTheCheck =
  import.meta.env.MODE === 'trial' ? lazy(() => import('../../trial/TryTheCheck.jsx')) : null;

// The demo applicant's only case. Not in the case registry: unregistered means
// confidential, so the letter never reaches a cloud model.
const MY_CASE_ID = 'CASE-MY-001';

function releasePhoto(photo) {
  if (photo?.type === 'pdf') URL.revokeObjectURL(photo.url);
}

export default function Letter({ session, onLogout }) {
  const { t } = useTranslation();
  // "See an example" on the front page opens this page with the sample letter.
  const [first] = useState(() => (session?.openSample ? sampleLetter() : null));
  const [text, setText] = useState(first?.text || '');
  const [serviceDate, setServiceDate] = useState(first?.serviceDate || '');
  // What is being explained: { result, text, serviceDate }. `result` is there as soon as
  // the rules have read the letter and grows while the model works through it.
  const [read, setRead] = useState(null);
  const [askDate, setAskDate] = useState(false); // came back to fill in the service date
  // What the applicant writes beside the examiner's points. It belongs to one letter and
  // outlasts a second reading of it, or going back to correct the date.
  const [answers, setAnswers] = useState({});
  const answered = useRef(''); // the letter they were written about
  const written = Object.values(answers).some((a) => a.trim());
  useEffect(() => {
    if (!written) return undefined;
    const warn = (e) => e.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [written]);
  // The picture the text was read from, kept to compare against: { type, url, name }.
  const [photo, setPhoto] = useState(null);
  useEffect(() => () => releasePhoto(photo), [photo]);
  const explain = useExplain(session?.token);

  function submit() {
    if (answered.current !== text) setAnswers({});
    answered.current = text;
    const payload = {
      oa_text: text,
      case_id: MY_CASE_ID,
      target_patent_no: `TW${applicationNumber(text) || '000000000'}`,
      audience: 'inventor',
      ...(serviceDate ? { service_date: serviceDate } : {}),
    };
    let shown = Boolean(read); // trying again from the result: the reader stays where they are
    const onStep = (result) => {
      setRead({ result, text, serviceDate });
      if (!shown) window.scrollTo({ top: 0 });
      shown = true;
    };
    explain.mutate({ payload, onStep });
  }

  if (read) {
    const back = (forDate) => {
      explain.stop();
      setAskDate(forDate);
      setRead(null);
    };
    return (
      <LetterResult
        {...read}
        answers={answers}
        onAnswer={(key, words) => setAnswers((all) => ({ ...all, [key]: words }))}
        reading={explain.isPending}
        broken={explain.isError}
        onRetry={submit}
        onAgain={() => back(false)}
        onFixDate={() => back(true)}
      />
    );
  }
  return (
    <Page className={photo ? 'max-w-6xl' : 'max-w-4xl'}>
      <PageHeader title={t('letter.title')} description={t('letter.lead')} />
      <LetterInput
        caseId={MY_CASE_ID}
        session={session}
        text={text}
        setText={setText}
        photo={photo}
        setPhoto={setPhoto}
        serviceDate={serviceDate}
        setServiceDate={setServiceDate}
        running={explain.isPending}
        focusDate={askDate}
        onSubmit={submit}
      />
      {explain.isError && (
        <div className="mt-4">
          <ErrorBanner
            error={explain.error}
            onRetry={submit}
            onDismiss={explain.stop}
            onLogin={onLogout}
          />
        </div>
      )}
    </Page>
  );
}

function LetterResult({
  result,
  text,
  serviceDate,
  answers,
  onAnswer,
  reading,
  broken,
  onRetry,
  onAgain,
  onFixDate,
}) {
  const { t, i18n } = useTranslation();
  const ex = useMemo(() => inOriginalWords(result.plain_explanation || {}, text), [result, text]);
  const ds = result.deadline_summary || {};
  const kind = ex.notice_type || 'unknown';
  const doc = t(`letter.doc.${kind}`, { defaultValue: '' });
  const refused = kind === 'rejection_decision' || kind === 'reexam_decision';
  const claims = claimRanges(ex.challenged_claims, t('letter.comma'));
  // The passage the reader asked to see. A new array each time, also for the same one.
  const [focus, setFocus] = useState(null);
  const letterRef = useRef(null);
  const numbers = useMemo(() => publications(text), [text]);

  const runs = useMemo(
    () => markSpans(text, [...ex.issues.map((i) => i.span), ex.period_span], focus),
    [text, ex, focus]
  );

  const locale = (i18n.language || 'zh-TW').startsWith('zh') ? 'zh-TW' : 'en-US';
  const day = (iso, opts = {}) =>
    formatDate(iso, { locale, year: 'numeric', month: 'long', day: 'numeric', ...opts }) || '—';

  useEffect(() => {
    const letter = letterRef.current;
    const passage = focus && letter?.querySelector('[data-focused]');
    if (!passage) return;
    // Scroll the letter, not the page: the reader must not lose their place on
    // the left. (scrollIntoView moves every scrollable ancestor.)
    letter.scrollTo({
      top: passage.offsetTop - (letter.clientHeight - passage.offsetHeight) / 2,
      behavior: scrollBehavior(),
    });
    // On a narrow screen the letter is further down the page; go there.
    const box = letter.getBoundingClientRect();
    if (box.top > window.innerHeight * 0.75 || box.bottom < window.innerHeight * 0.25) {
      letter.scrollIntoView({ block: 'center', behavior: scrollBehavior() });
    }
  }, [focus]);

  return (
    <Page>
      <PageHeader
        announce
        eyebrow={t(`letter.result.type.${ex.final_notice ? 'final' : kind}`)}
        title={
          refused
            ? t('letter.result.headline_refused')
            : claims
              ? t('letter.result.headline', { claims: unbroken(claims) })
              : t(`letter.result.headline_${ex.issues.length > 0 ? 'ai_only' : 'none'}`)
        }
        description={
          <>
            {[
              t(`letter.result.status.${ex.final_notice ? 'final' : kind}`),
              refused && claims && t('letter.result.refused_claims', { claims }),
              ex.unchallenged_claims?.length > 0 &&
                t('letter.result.clear', {
                  claims: claimRanges(ex.unchallenged_claims, t('letter.comma')),
                  doc,
                }),
            ]
              .filter(Boolean)
              .join(locale === 'zh-TW' ? '' : ' ')}
            {claims && (
              <span className="text-fg-muted mt-1 block text-sm">
                {t('letter.result.claims_note')}
              </span>
            )}
          </>
        }
        actions={
          <Button variant="outline" onClick={onAgain}>
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
            {t('letter.result.again')}
          </Button>
        }
      />

      {TRIAL && result.recorded && (
        <RecordedNote recorded={result.recorded} finished={!reading && ex.issues.length > 0} />
      )}

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)] xl:grid-cols-[minmax(0,1fr)_minmax(0,30rem)]">
        <div className="flex min-w-0 flex-col gap-6">
          <DeadlineCard
            application={applicationNumber(text)}
            ds={ds}
            kind={kind}
            doc={doc}
            day={day}
            periodQuote={ex.period_quote}
            serviceDate={serviceDate}
            onFixDate={onFixDate}
          />
          <Objections
            ex={ex}
            cards={objectionCards(ex, { reading })}
            reading={reading}
            ahead={ex.ahead || 0}
            busy={ex.busy}
            broken={broken}
            unanswered={ex.unanswered || 0}
            publications={numbers}
            notes={{ of: (key) => answers[key] || '', write: onAnswer }}
            target={t(`letter.takeaway.${OUTLINE[kind] || 'handoff'}`)}
            focus={focus}
            onShow={(span) => setFocus([...span])}
            onRetry={onRetry}
            doc={doc}
          />
          <CheckReport ex={ex} reading={reading} doc={doc} />
          {TRIAL && !reading && ex.issues.length > 0 && (
            <Suspense fallback={null}>
              <TryTheCheck ex={ex} text={text} doc={doc} second={result.recorded?.second_reading} />
            </Suspense>
          )}
          <Options
            kind={kind}
            final={ex.final_notice}
            questions={reading ? [] : questionsToAsk(ex)}
          />
          {!reading && (
            <Takeaway
              ex={ex}
              text={text}
              ds={ds}
              serviceDate={serviceDate}
              kind={kind}
              answers={answers}
            />
          )}
          {!reading && <Send kind={kind} doc={doc} />}
          <p className="text-fg-muted text-sm">{t('letter.disclaimer')}</p>
        </div>

        <Card
          className="has-[:focus-visible]:ring-accent min-w-0 has-[:focus-visible]:ring-2 lg:sticky lg:top-32"
          role="region"
          aria-label={t('letter.result.letter', { doc })}
        >
          <div className="border-line-subtle flex items-center gap-2 border-b px-4 py-3">
            <FileText className="text-fg-muted h-4 w-4" aria-hidden="true" />
            <h2 className="text-fg text-base font-semibold">
              {t('letter.result.letter', { doc })}
            </h2>
          </div>
          <p className="text-fg-muted px-4 pt-3 text-sm">{t('letter.result.letter_hint')}</p>
          <div
            ref={letterRef}
            data-testid="letter-original"
            tabIndex={0}
            className="font-kai text-fg relative max-h-[70vh] overflow-y-auto [mask-image:linear-gradient(to_bottom,transparent_0.4rem,#000_1.5rem,#000_calc(100%-1.5rem),transparent)] px-4 pt-5 pb-6 text-base leading-8 break-words whitespace-pre-wrap focus-visible:outline-hidden"
          >
            {runs.map((r, i) =>
              r.index < 0 && !r.focused ? (
                <span key={i}>{r.text}</span>
              ) : (
                <mark
                  key={i}
                  data-passage={r.index}
                  data-focused={r.focused || undefined}
                  className={cn(
                    'text-fg rounded transition-colors',
                    r.focused ? 'bg-accent/35' : 'bg-accent/12'
                  )}
                >
                  {r.text}
                </mark>
              )
            )}
          </div>
        </Card>
      </div>
    </Page>
  );
}

/** Keep a short list of claims on one line of the headline (WORD JOINER after 「、」). */
const unbroken = (claims) =>
  claims.length > 12 ? claims : claims.replace(/、/g, '、\u2060').replace(/, /g, ',\u00a0');
