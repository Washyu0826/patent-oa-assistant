import React from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router';
import { I18nextProvider } from 'react-i18next';
import { QueryClientProvider } from '@tanstack/react-query';

import App from './App.jsx';
import CrashFallback from './components/CrashFallback.jsx';
import { ThemeProvider } from './lib/theme.jsx';
import { queryClient } from './lib/queryClient.js';
import i18n, { ready } from './lib/i18n.js';
import { ToastViewport } from './lib/toast.jsx';
import { initSentry, SentryErrorBoundary } from './lib/sentry.jsx';
import './index.css';

// Day 5: init Sentry before render so React errors are captured by the boundary.
initSentry();

const root = document.getElementById('root');

function start() {
  createRoot(root).render(
    <React.StrictMode>
      <SentryErrorBoundary fallback={<CrashFallback />}>
        <I18nextProvider i18n={i18n}>
          <QueryClientProvider client={queryClient}>
            <ThemeProvider>
              <BrowserRouter basename={import.meta.env.BASE_URL}>
                <App />
                <ToastViewport />
              </BrowserRouter>
            </ThemeProvider>
          </QueryClientProvider>
        </I18nextProvider>
      </SentryErrorBoundary>
    </React.StrictMode>
  );
}

ready.then(start, () => {
  // The texts did not arrive, so there is nothing to say it with but this.
  root.textContent = '頁面沒有載入完整，請重新整理。 The page did not load completely. Please reload it.';
});
