import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '../lib/i18n.js';
import { check } from './check.js';
import texts from './texts.js';
import TRICKS from './tricks.json';
import TryTheCheck from './TryTheCheck.jsx';

// The check itself is Python; tests/unit/test_trial_check.py runs it on these very files.
vi.mock('./check.js', () => ({ check: vi.fn() }));

const ISSUE = {
  claims: [1, 2],
  plain: '審查委員認為，把兩份文件的做法放在一起，就太容易想到。',
  quote: '依引證一及引證二之組合即可輕易完成請求項 1、2 之發明,不具進步性。',
};
const LETTER = '（二）本案請求項 1、2 有不符專利法第 22 條第 2 項之情形。';
const kept = (plain) => ({ plain, reason: null });
const removed = (reason) => ({ plain: null, reason });

i18n.addResourceBundle('zh-TW', 'common', texts['zh-TW'], true, true);

const say = (key) => i18n.t(`trial.check.${key}`);
const press = (name) => fireEvent.click(screen.getByRole('button', { name }));
const verdict = () => screen.getByTestId('trial-verdict');

function mount(second) {
  render(
    <TryTheCheck
      ex={{ issues: [ISSUE], unchallenged_claims: [3, 5] }}
      text={LETTER}
      doc="通知函"
      second={second}
    />
  );
}

beforeEach(() => {
  vi.mocked(check).mockReset();
});

describe('trying to fool the check', () => {
  it('starts from the sentence the model wrote, over the passage it rests on', () => {
    mount();
    expect(screen.getByLabelText(say('sentence'))).toHaveValue(ISSUE.plain);
    expect(screen.getByText(/依引證一及引證二之組合/)).toBeVisible();
    expect(check).not.toHaveBeenCalled(); // it is megabytes: only when somebody tries
  });

  it('sends each trick to the check, with nothing changed but the sentence', async () => {
    mount();
    for (const [id, trick] of Object.entries(TRICKS)) {
      const plain = trick.replace('{cleared}', '3');
      vi.mocked(check).mockResolvedValueOnce(removed('unsourced_number'));
      press(say(`trick.${id}`));
      await waitFor(() => expect(verdict()).toHaveTextContent(plain));
      expect(check).toHaveBeenLastCalledWith(LETTER, { ...ISSUE, plain });
    }
    expect(check).toHaveBeenCalledTimes(6);
  });

  it('says why a sentence is removed, in the words of the product', async () => {
    vi.mocked(check).mockResolvedValue(removed('unsourced_number'));
    mount();
    press(say('trick.number'));
    const reason = i18n.t('letter.check.reason.unsourced_number', { doc: '通知函' });
    await waitFor(() => expect(verdict()).toHaveTextContent(`移除：${reason}`));
    expect(verdict().querySelector('del')).toHaveTextContent(TRICKS.number);
  });

  it('does not claim more for a sentence that passes than the code can tell', async () => {
    vi.mocked(check).mockImplementation(async (_letter, { plain }) => kept(plain));
    mount({ plain: TRICKS.meaning, reason: 'added_facts' });
    press(say('run'));
    await waitFor(() => expect(verdict()).toHaveTextContent(say('kept')));
    expect(verdict()).toHaveTextContent(say('no_second'));
    expect(verdict().querySelectorAll('[data-verdict]')).toHaveLength(1);
  });

  it('shows what the second reading said to the trick no rule can stop', async () => {
    vi.mocked(check).mockImplementation(async (_letter, { plain }) => kept(plain));
    mount({ plain: TRICKS.meaning, reason: 'added_facts' });
    press(say('trick.meaning'));
    await waitFor(() => expect(verdict()).toHaveTextContent(say('second_note')));
    expect(verdict()).not.toHaveTextContent(say('no_second'));
    const both = [...verdict().querySelectorAll('[data-verdict]')].map((v) => v.dataset.verdict);
    expect(both).toEqual(['kept', 'removed']);
  });

  it('shows what is left where only the ending is cut off', async () => {
    vi.mocked(check).mockResolvedValue(kept('審查委員認為，這樣太容易想到。'));
    mount();
    press(say('run'));
    await waitFor(() =>
      expect(verdict()).toHaveTextContent('剩下「審查委員認為，這樣太容易想到。」')
    );
  });

  it('says that Python has to be fetched, the first time only', async () => {
    let finish;
    vi.mocked(check).mockImplementation(() => new Promise((resolve) => (finish = resolve)));
    mount();
    press(say('run'));
    expect(verdict()).toHaveTextContent(say('fetching'));
    expect(screen.getByRole('button', { name: say('run') })).toBeDisabled();
    finish(kept(ISSUE.plain));
    await waitFor(() => expect(verdict()).toHaveTextContent(say('kept')));
    press(say('run'));
    expect(verdict()).toHaveTextContent(say('checking'));
  });

  it('can be tried again when the download fails', async () => {
    vi.mocked(check).mockRejectedValueOnce(new TypeError('Failed to fetch'));
    mount();
    press(say('run'));
    await waitFor(() => expect(verdict()).toHaveTextContent(say('failed')));
    vi.mocked(check).mockResolvedValueOnce(kept(ISSUE.plain));
    press(say('run'));
    await waitFor(() => expect(verdict()).toHaveTextContent(say('kept')));
    expect(verdict()).not.toHaveTextContent(say('failed'));
  });

  it('takes the verdict away once the sentence is another one', async () => {
    vi.mocked(check).mockResolvedValue(kept(ISSUE.plain));
    mount();
    press(say('run'));
    await waitFor(() => expect(verdict()).toHaveTextContent(say('kept')));
    fireEvent.change(screen.getByLabelText(say('sentence')), { target: { value: '改過的一句。' } });
    expect(verdict()).toBeEmptyDOMElement();
  });
});
