// UX item 5 — first-run expectation card + "About this system" recall.
// Opts OUT of loginAsAlice's default pm.intro.v1 preset to see the card.
import { expect, test } from '@playwright/test';
import { loginAsAlice } from './helpers/mock_backend.js';

test.describe('First-run expectation card', () => {
  test('shows once, dismisses, persists the flag, recallable from the trust band', async ({ page }) => {
    await loginAsAlice(page, '/analyze', { presetIntro: false });

    const card = page.getByTestId('first-run-card');
    await expect(card).toBeVisible();
    // Limits get equal billing with guarantees — both columns present.
    await expect(card).toContainText('引用牆');
    await expect(card).toContainText('系統「不」保證');

    await page.getByTestId('first-run-dismiss').click();
    await expect(card).toHaveCount(0);
    expect(await page.evaluate(() => window.localStorage.getItem('pm.intro.v1'))).toBe('1');

    // Recall point: same content, as a dialog, from any page.
    await page.getByTestId('trust-about').click();
    const dialog = page.getByTestId('about-system-dialog');
    await expect(dialog).toBeVisible();
    await expect(dialog).toContainText('引用牆');
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
  });

  test('the default helper preset hides the card (existing specs unaffected)', async ({ page }) => {
    await loginAsAlice(page);
    await expect(page.getByTestId('first-run-card')).toHaveCount(0);
    await expect(page.getByTestId('analyze-submit')).toBeVisible();
  });
});
