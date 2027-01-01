/**
 * The web trial (`npm run build:trial`): the product's own pages without a server. Two
 * fictitious letters, and the answers a real run gave to them (src/trial/server.js).
 * Fixed when the page is built. A module that loads a part of the trial asks
 * `import.meta.env.MODE` itself: only then does the bundler leave that part out of an
 * ordinary build (checked by scripts/check-bundle.mjs).
 */
export const TRIAL = import.meta.env?.MODE === 'trial';

export const SOURCE_CODE = 'https://github.com/Washyu0826/patent-oa-assistant';
