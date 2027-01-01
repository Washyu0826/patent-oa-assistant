import { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Camera, Loader2, ShieldCheck, Sparkles, ZoomIn, ZoomOut } from 'lucide-react';

import { api } from '../../api/client.js';
import { isoDay } from '../../lib/format.js';
import { noticeFacts } from '../../lib/letter.js';
import { readSample, sampleLetter } from '../../lib/letterSample.js';
import { TRIAL } from '../../lib/trial.js';
import { cn, scrollBehavior } from '../../lib/utils';
import ErrorBanner from '../ErrorBanner.jsx';
import { Button } from '../ui/button.jsx';
import { Card } from '../ui/card.jsx';
import { Input, Label, Textarea } from '../ui/field.jsx';

const UPLOAD_TYPES = ['image/jpeg', 'image/png', 'application/pdf'];

/** A picture for the page to show; it is read here and goes nowhere else. A data
 * URL, because the strictest policy the pages run under allows no blob images. */
function readPhoto(file) {
  if (file.type === 'application/pdf') {
    return Promise.resolve({ type: 'pdf', url: URL.createObjectURL(file), name: file.name });
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve({ type: 'image', url: reader.result, name: file.name });
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

/** The letter goes in here: pasted, photographed or as a PDF, and the day it was served. */
export function LetterInput({
  caseId,
  session,
  text,
  setText,
  photo,
  setPhoto,
  serviceDate,
  setServiceDate,
  running,
  focusDate,
  onSubmit,
}) {
  const { t } = useTranslation();
  const fileRef = useRef(null);
  const dateRef = useRef(null);
  useEffect(() => {
    if (!focusDate) return;
    dateRef.current?.focus();
    dateRef.current?.scrollIntoView?.({ block: 'center', behavior: scrollBehavior() });
  }, [focusDate]);
  const [uploading, setUploading] = useState(null); // null | 'photo' | 'file'
  const [uploadNote, setUploadNote] = useState(null);
  const [problem, setProblem] = useState(null); // a sentence of ours: the file, not the system
  const [uploadError, setUploadError] = useState(null);
  // Which sample stands in the box, untouched.
  const { id: sample, issued } = readSample(text) || {};

  function fillIn(id) {
    const letter = sampleLetter(id);
    forgetUpload();
    setPhoto(null);
    setText(letter.text);
    setServiceDate(letter.serviceDate);
  }

  function forgetUpload() {
    setUploadNote(null);
    setProblem(null);
    setUploadError(null);
  }

  async function upload(file) {
    if (!file) return;
    forgetUpload();
    if (!UPLOAD_TYPES.includes(file.type)) {
      setProblem(t('letter.input.unsupported'));
      return;
    }
    setUploading(file.type === 'application/pdf' ? 'file' : 'photo');
    try {
      const res = await api.uploadOA(caseId, session?.token, file).promise;
      if (!res.extracted_text?.trim()) {
        setProblem(t('letter.input.unreadable'));
        return;
      }
      const recognised = res.source === 'ocr';
      setPhoto(recognised ? await readPhoto(file) : null);
      setText(res.extracted_text);
      if (!recognised) {
        setUploadNote(t('letter.input.uploaded', { name: file.name, pages: res.page_count ?? 0 }));
      }
      // A page that was not read is an objection nobody will see below.
      if (res.warnings?.length) setProblem(t('letter.input.partial'));
    } catch (e) {
      if (e?.status === 422) setProblem(t('letter.input.unreadable'));
      else if (e?.status === 415) setProblem(t('letter.input.unsupported'));
      else setUploadError(e);
    } finally {
      setUploading(null);
    }
  }

  return (
    <Card className="p-5 sm:p-6">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (text.trim() && !running) onSubmit();
        }}
        className="flex flex-col gap-5"
      >
        <div
          className={cn(
            photo && 'grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)] lg:gap-6'
          )}
        >
          {photo && <PhotoPane photo={photo} />}
          <div className="min-w-0">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <Label htmlFor="letter-text" className="text-base font-semibold">
                {t('letter.input.label')}
              </Label>
              {!TRIAL && (
                <div className="flex flex-wrap gap-2">
                  <Button type="button" variant="ghost" size="sm" onClick={() => fillIn('short')}>
                    <Sparkles className="h-4 w-4" aria-hidden="true" />
                    {t('letter.input.sample')}
                  </Button>
                  <Button
                    type="button"
                    // With nothing to read yet, this is the next step.
                    variant={text.trim() ? 'outline' : 'primary'}
                    size="sm"
                    disabled={Boolean(uploading)}
                    onClick={() => fileRef.current?.click()}
                  >
                    {uploading ? (
                      <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                    ) : (
                      <Camera className="h-4 w-4" aria-hidden="true" />
                    )}
                    {uploading === 'photo'
                      ? t('letter.input.recognizing')
                      : uploading
                        ? t('letter.input.uploading')
                        : t('letter.input.upload')}
                  </Button>
                </div>
              )}
            </div>
            <Textarea
              id="letter-text"
              rows={12}
              value={text}
              onChange={(e) => setText(e.target.value)}
              readOnly={TRIAL}
              placeholder={t('letter.input.placeholder')}
              // Some browsers send what is typed to a spelling service.
              spellCheck={false}
              autoComplete="off"
              autoCorrect="off"
              className={cn(
                'font-kai text-base leading-relaxed placeholder:font-sans',
                photo && 'lg:h-[26rem]'
              )}
            />
            {!text.trim() && (
              <p className="text-fg-muted mt-2 text-sm">{t('letter.input.photo_hint')}</p>
            )}
            {sample && (
              <p className="text-fg-muted mt-2 flex flex-wrap items-center gap-x-2 text-sm">
                {t(`letter.input.sample_${sample}`)}
                <Button
                  type="button"
                  variant="link"
                  size="xs"
                  className="h-auto px-0 text-sm"
                  onClick={() => fillIn(sample === 'short' ? 'long' : 'short')}
                >
                  {t(`letter.input.sample_${sample}_other`)}
                </Button>
              </p>
            )}
            {photo && <CompareNote text={text} />}
            {uploadNote && (
              <p role="status" className="text-fg-secondary mt-2 text-sm">
                {uploadNote}
              </p>
            )}
            {problem && (
              <p
                role="alert"
                data-testid="letter-upload-problem"
                className="bg-warning-soft text-fg mt-2 rounded-lg px-4 py-3 text-sm"
              >
                {problem}
              </p>
            )}
            {uploadError && (
              <div className="mt-2">
                <ErrorBanner error={uploadError} onDismiss={() => setUploadError(null)} />
              </div>
            )}
          </div>
        </div>
        {/* Outside the flow above: v4 space utilities would space a hidden input. */}
        <input
          ref={fileRef}
          type="file"
          accept={UPLOAD_TYPES.join(',')}
          className="sr-only"
          tabIndex={-1}
          aria-hidden="true"
          data-testid="letter-file"
          onChange={(e) => {
            upload(e.target.files?.[0]);
            e.target.value = '';
          }}
        />

        <div className="max-w-md">
          <Label htmlFor="letter-service-date" className="block text-base font-semibold">
            {t('letter.input.service_date')}
          </Label>
          <Input
            ref={dateRef}
            id="letter-service-date"
            type="date"
            value={serviceDate}
            onChange={(e) => setServiceDate(e.target.value)}
            // The recorded answer holds for a letter served between these two days.
            min={TRIAL ? issued : undefined}
            max={TRIAL ? isoDay(new Date()) : undefined}
            className="mt-2 w-48"
            aria-describedby="letter-service-hint"
          />
          <p id="letter-service-hint" className="text-fg-muted mt-2 text-sm">
            {t('letter.input.service_date_hint')}
          </p>
        </div>

        <div className="border-line-subtle flex flex-wrap items-center gap-4 border-t pt-5">
          <Button type="submit" size="lg" disabled={!text.trim() || running}>
            {running && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
            {running ? t('letter.input.running') : t('letter.input.submit')}
          </Button>
          <p className="text-fg-muted flex items-center gap-1.5 text-sm">
            <ShieldCheck className="text-success h-4 w-4 shrink-0" aria-hidden="true" />
            {t('letter.input.local_note')}
          </p>
          <p className="text-fg-secondary basis-full text-sm" data-testid="letter-ai-note">
            {t('letter.input.ai_note')}
          </p>
        </div>
        {!TRIAL && <PrivacyNotice />}
      </form>
    </Card>
  );
}

/** The picture the text came from, beside the box so the two can be compared. */
function PhotoPane({ photo }) {
  const { t } = useTranslation();
  const [large, setLarge] = useState(false);
  return (
    <figure className="flex min-w-0 flex-col" data-testid="letter-photo">
      <figcaption className="mb-2 flex h-9 shrink-0 items-center justify-between gap-2">
        <span className="text-fg text-base font-semibold">{t('letter.input.photo.title')}</span>
        {photo.type === 'image' && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            aria-pressed={large}
            onClick={() => setLarge((v) => !v)}
          >
            {large ? (
              <ZoomOut className="h-4 w-4" aria-hidden="true" />
            ) : (
              <ZoomIn className="h-4 w-4" aria-hidden="true" />
            )}
            {t(large ? 'letter.input.photo.zoom_out' : 'letter.input.photo.zoom_in')}
          </Button>
        )}
      </figcaption>
      {photo.type === 'pdf' ? (
        <object
          type="application/pdf"
          data={photo.url}
          aria-label={photo.name}
          className="border-line h-[26rem] w-full flex-1 rounded-[10px] border"
        >
          <p className="text-fg-muted p-6 text-sm">{t('letter.input.photo.no_pdf')}</p>
        </object>
      ) : (
        // As tall as the column beside it; the picture scrolls inside.
        <div className="relative h-72 sm:h-[26rem] lg:h-auto lg:min-h-[26rem] lg:flex-1">
          <div
            tabIndex={0}
            role="group"
            aria-label={t('letter.input.photo.title')}
            className="bg-surface-sunken border-line absolute inset-0 overflow-auto rounded-[10px] border"
          >
            <img
              src={photo.url}
              alt={t('letter.input.photo.alt')}
              className={cn('block', large ? 'w-[200%] max-w-none' : 'w-full')}
            />
          </div>
        </div>
      )}
    </figure>
  );
}

/** What a misread character would change, as it stands in the box right now. */
function CompareNote({ text }) {
  const { t } = useTranslation();
  const facts = useMemo(() => noticeFacts(text), [text]);
  return (
    <div
      role="status"
      data-testid="letter-compare"
      className="bg-warning-soft mt-3 rounded-lg px-4 py-3 text-sm"
    >
      <p className="text-fg text-base font-medium">{t('letter.input.photo.note')}</p>
      <p className="text-fg-secondary mt-0.5">{t('letter.input.photo.note_body')}</p>
      <dl className="mt-2.5 flex flex-wrap gap-x-8 gap-y-2">
        {['issued', 'period', 'claims'].map((k) => (
          <div key={k}>
            <dt className="text-fg-muted">{t(`letter.input.photo.${k}`)}</dt>
            <dd
              className={cn(
                'text-base font-semibold tabular-nums',
                facts[k] ? 'text-fg' : 'text-warning'
              )}
            >
              {facts[k]
                ? t(`letter.input.photo.${k}_value`, { value: facts[k], defaultValue: facts[k] })
                : t('letter.input.photo.missing')}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function PrivacyNotice() {
  const { t } = useTranslation();
  return (
    <details open className="text-sm" data-testid="letter-privacy">
      <summary className="text-fg-secondary hover:text-fg w-fit cursor-pointer select-none">
        {t('letter.privacy.title')}
      </summary>
      <dl className="mt-3 grid gap-x-5 gap-y-2 sm:grid-cols-[7rem_minmax(0,1fr)]">
        {['who', 'what', 'why', 'kept', 'ask'].map((k) => (
          <div key={k} className="contents">
            <dt className="text-fg font-medium max-sm:mt-1">{t(`letter.privacy.${k}`)}</dt>
            <dd className="text-fg-secondary">{t(`letter.privacy.${k}_b`)}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}
