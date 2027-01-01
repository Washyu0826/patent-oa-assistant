import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Check, Copy, Download } from 'lucide-react';

import { OUTLINE, buildHandoffSummary, buildReplySkeleton } from '../../lib/letter.js';
import { toast } from '../../lib/toast.jsx';
import { Button } from '../ui/button.jsx';
import { Card } from '../ui/card.jsx';

function saveText(filename, content) {
  // BOM so Word and Notepad open the Chinese text correctly.
  const url = URL.createObjectURL(new Blob(['﻿', content], { type: 'text/plain;charset=utf-8' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

/** The documents the reader leaves with: the outline of a reply, a page for an attorney. */
export function Takeaway({ ex, text, ds, serviceDate, kind, answers }) {
  const { t } = useTranslation();
  const written = Object.values(answers).filter((a) => a.trim()).length;
  const deadlineIso = (ds.statutory_deadline || '').slice(0, 10);
  const docs = [
    OUTLINE[kind] && {
      id: 'skeleton',
      title: t(`letter.takeaway.${OUTLINE[kind]}`),
      body: t('letter.takeaway.skeleton_body'),
      build: () => buildReplySkeleton({ explanation: ex, noticeText: text, deadlineIso, answers }),
    },
    {
      id: 'handoff',
      title: t('letter.takeaway.handoff'),
      body: t('letter.takeaway.handoff_body'),
      build: () =>
        buildHandoffSummary({
          explanation: ex,
          noticeText: text,
          deadlineIso,
          serviceIso: serviceDate,
          safeIso: ds.safe_deadline,
          answers,
        }),
    },
  ].filter(Boolean);
  return (
    <section aria-labelledby="letter-takeaway">
      <h2
        id="letter-takeaway"
        className="text-fg mb-3 text-xl font-bold tracking-tight sm:text-2xl"
      >
        {t(docs.length > 1 ? 'letter.takeaway.title' : 'letter.takeaway.title_one')}
      </h2>
      <div className="grid gap-3 sm:grid-cols-2">
        {docs.map((d) => (
          <Card key={d.id} className="flex flex-col p-5" data-testid={`letter-doc-${d.id}`}>
            <h3 className="text-fg text-base font-semibold">{d.title}</h3>
            <p className="text-fg-muted mt-1 flex-1 text-sm">{d.body}</p>
            {written > 0 && (
              <p className="text-success mt-2 text-sm font-medium" data-testid="letter-written">
                {t('letter.takeaway.written', { count: written })}
              </p>
            )}
            <div className="mt-4 flex gap-2">
              <Button
                size="sm"
                onClick={() => {
                  saveText(`${d.title}.txt`, d.build());
                  toast.success(t('letter.takeaway.downloaded'));
                }}
              >
                <Download className="h-4 w-4" aria-hidden="true" />
                {t('letter.takeaway.download')}
              </Button>
              <CopyButton build={d.build} />
            </div>
          </Card>
        ))}
      </div>
    </section>
  );
}

function CopyButton({ build }) {
  const { t } = useTranslation();
  const [done, setDone] = useState(false);
  return (
    <Button
      size="sm"
      variant="outline"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(build());
          setDone(true);
          setTimeout(() => setDone(false), 2000);
        } catch {
          setDone(false);
        }
      }}
    >
      {done ? (
        <Check className="text-success h-4 w-4" aria-hidden="true" />
      ) : (
        <Copy className="h-4 w-4" aria-hidden="true" />
      )}
      {done ? t('letter.takeaway.copied') : t('letter.takeaway.copy')}
    </Button>
  );
}
