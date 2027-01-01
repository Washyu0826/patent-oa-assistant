// Signing in: the front page, an account of the host (password or mailed link), the demo
// accounts, and what a wrong password looks like. Hermetic: page.route() mocks.
import { test, expect } from '@playwright/test';
import {
  DEMO_USERS,
  EMPTY_REGISTRY,
  mockCases,
  mockGuest,
  mockLogin,
  mockQuota,
} from './helpers/mock_backend.js';

const LIN = {
  token: 'token-lin',
  user_id: 'lin',
  tenant_id: 'tenant_org',
  role: 'applicant',
  display_name: '林大川',
};

test.describe('Login flow', () => {
  test('the front page speaks to applicants and offers no identities', async ({ page }) => {
    await page.goto('/');
    await expect(page.locator('header').getByText('PatentMind')).toBeVisible();
    await expect(page.getByRole('heading', { level: 1 })).toContainText('不代表被拒絕');
    await expect(page.getByRole('button', { name: '看懂我的通知函' })).toBeVisible();
    await expect(page.getByRole('button', { name: /Alice|Bob|Carol|Dave/ })).toHaveCount(0);
    await page.getByRole('banner').getByRole('link', { name: '登入' }).click();
    await expect(page).toHaveURL(/\/login$/);
  });

  test('sign-in asks for an account; demo identities stay folded', async ({ page }) => {
    await page.goto('/login');
    await expect(page.getByLabel('Email 或帳號')).toBeVisible();
    await expect(page.getByRole('button', { name: /Alice/ })).toHaveCount(0);
    await page.getByTestId('demo-accounts-toggle').click();
    for (const name of ['Alice', 'Bob', 'Carol', 'Dave']) {
      await expect(page.getByRole('button', { name: new RegExp(name) })).toBeVisible();
    }
  });

  test('where nobody comes in without an account, the start button leads to the sign-in', async ({
    page,
  }) => {
    await mockGuest(page, { status: 404, body: { detail: 'guest access is not enabled' } });
    await mockLogin(page, LIN);
    await mockQuota(page);
    await page.goto('/');
    await page.getByRole('button', { name: '看懂我的通知函' }).click();
    await expect(page).toHaveURL(/\/login$/);

    const sent = page.waitForRequest('**/api/v1/auth/login');
    await page.getByLabel('Email 或帳號').fill(' lin ');
    await page.getByLabel('密碼').fill('mxap-26tk-9vqr-hd4c');
    await page.getByLabel('密碼').press('Enter');
    expect((await sent).postDataJSON()).toEqual({ user_id: 'lin', password: 'mxap-26tk-9vqr-hd4c' });
    await expect(page).toHaveURL(/\/letter$/);
    await page.getByTestId('account-menu').click();
    await expect(page.getByRole('menu')).toContainText('林大川');
  });

  test('a wrong password says so, and leaves the account typed in', async ({ page }) => {
    await mockLogin(page, LIN, { status: 401, body: { detail: 'Invalid credentials' } });
    await page.goto('/login');
    await page.getByLabel('Email 或帳號').fill('lin');
    await expect(page.getByRole('button', { name: '登入', exact: true })).toBeDisabled();
    await expect(page.getByRole('button', { name: '寄送登入連結' })).toBeEnabled();
    await page.getByLabel('密碼').fill('wrong');
    await page.getByRole('button', { name: '登入', exact: true }).click();
    await expect(page.getByRole('alert')).toHaveText('帳號或密碼不對。');
    await expect(page.getByLabel('Email 或帳號')).toHaveValue('lin');
    await expect(page).toHaveURL(/\/login$/);
  });

  test('a page behind the sign-in sends a signed-out visitor to it', async ({ page }) => {
    await page.goto('/analyze');
    await expect(page).toHaveURL(/\/login$/);
    await page.goto('/letter');
    await expect(page).toHaveURL(/\/$/);
  });

  test('an attorney lands on the dashboard', async ({ page }) => {
    await mockLogin(page, 'alice');
    await mockQuota(page);
    await mockCases(page);

    await page.goto('/login?demo');
    await page.getByRole('button', { name: /Alice/ }).click();

    await page.waitForURL(/\/home/, { timeout: 5000 });
    await expect(page.locator('header').getByText('PatentMind')).toBeVisible();
    // Dashboard: the case with a deadline is listed.
    await expect(page.getByTestId('home-deadlines')).toContainText('CASE-2025-001');
  });

  test('Carol logs in as IT Admin with tenant_b', async ({ page, viewport }) => {
    // Name + role sit on the account-menu trigger, shown from `lg` (1024px);
    // the tenant is in the trust band (from `sm`).
    test.skip(viewport && viewport.width < 1024, 'account name/role label is lg: only');

    await mockLogin(page, 'carol');
    await mockQuota(page);
    await page.route('**/api/v1/admin/cases**', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(EMPTY_REGISTRY) })
    );
    // AppShell calls auditVerify on mount for it_admin / auditor — mock so it
    // doesn't error out (would otherwise show a fail chip but not crash).
    await page.route('**/api/v1/audit/verify**', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ broken: [], verified: 0 }),
      })
    );

    await page.goto('/login?demo');
    await page.getByRole('button', { name: /Carol/ }).click();
    // IT admins land on the case registry.
    await page.waitForURL(/\/admin\/cases/, { timeout: 5000 });

    const header = page.locator('header');
    await expect(header.getByText(DEMO_USERS.carol.display_name)).toBeVisible();
    // Role label: t('shell.role_badge.it_admin') = 'IT 管理'.
    await expect(header.getByText(/IT 管理/)).toBeVisible();
    await expect(page.getByTestId('trust-band')).toContainText('tenant_b');
  });

  test('error message appears when backend returns 401', async ({ page }) => {
    await mockLogin(page, 'alice', {
      status: 401,
      body: { detail: 'Unauthorized — demo secret mismatch' },
    });

    await page.goto('/login?demo');
    await page.getByRole('button', { name: /Alice/ }).click();

    // Login.jsx renders the error as <div role="alert"> in the login card.
    const alert = page.getByRole('alert').first();
    await expect(alert).toBeVisible();
    await expect(alert).toContainText(/Unauthorized|demo secret|401/i);

    // URL must NOT have changed.
    await expect(page).toHaveURL(/\/login/);
  });
});
