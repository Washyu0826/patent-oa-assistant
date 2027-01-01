// API client — the only place that knows the gateway URL contract.
// Production: wrap in a TanStack Query layer; POC stays plain fetch.

const BASE = '/api'; // proxied by vite to the gateway (:8010 — see vite.config.js)

// The web trial has no gateway: a script in the page answers from recordings.
const send =
  import.meta.env?.MODE === 'trial'
    ? async (url, init) => (await import('../trial/server.js')).answer(url, init)
    : (url, init) => fetch(url, init);

// Generous default: most calls answer in ms, but a hung gateway should not
// spin forever. Analyze/export ride the full LLM chain (Dify → local model can
// take minutes on CPU), so they pass their own much larger budget.
const DEFAULT_TIMEOUT_MS = 30_000;
const LLM_TIMEOUT_MS = 420_000; // > the gateway's analysis deadline (ANALYZE_DEADLINE_SEC, 390 s)

export class ApiError extends Error {
  constructor(status, message, body, requestId = null) {
    super(message);
    this.status = status;
    this.body = body;
    // The gateway's X-Request-ID for this call — the same id its logs carry,
    // so an attorney can quote it and ops can find the request.
    this.requestId = requestId;
  }
}

/**
 * A FastAPI error body as ONE string. `detail` is a string for HTTPException
 * but an ARRAY of {loc,msg,type} objects for request-validation 422s; passing
 * that array on as the message made <ErrorBanner> render objects as a React
 * child, which crashed the whole app (FAILURE_LOG B-9). Pure — unit tested.
 */
export function errorDetailText(body, fallback = '') {
  const detail = body && typeof body === 'object' ? body.detail : null;
  if (typeof detail === 'string' && detail) return detail;
  if (Array.isArray(detail)) {
    const msgs = detail
      .map((d) => {
        if (typeof d === 'string') return d;
        if (!d || typeof d !== 'object' || typeof d.msg !== 'string' || !d.msg) return null;
        // Name the field (last `loc` segment) — "String should have at most
        // 64 characters" alone does not say which input (review V-F6).
        const field = Array.isArray(d.loc)
          ? d.loc.filter((s) => typeof s === 'string').pop()
          : null;
        return field && field !== 'body' ? `${field}: ${d.msg}` : d.msg;
      })
      .filter((m) => typeof m === 'string' && m);
    if (msgs.length) return msgs.join('; ');
  }
  return fallback;
}

// 401 on an AUTHED call means the session died server-side (expired JWT or
// jti revoked by logout-elsewhere). The SPA can't recover by retrying — it
// must re-login. Emit one window event; App.jsx owns the logout + toast.
// Login-shaped 401s (bad password, bad magic token) carry no Bearer token and
// therefore never fire this.
export const SESSION_EXPIRED_EVENT = 'pm:session-expired';

/** The caller aborted (`signal`): not an error to show — `err.cancelled`. */
function cancelledError() {
  const err = new ApiError(0, 'request cancelled');
  err.cancelled = true;
  return err;
}

/**
 * One request. `read(res, inTime)` consumes the body of a good reply and decides
 * what the caller gets; `inTime()` stops the clock, for a reply that shows its own
 * progress. Everything that goes wrong becomes an ApiError.
 */
async function request(
  path,
  { method = 'GET', body, token, headers = {}, timeoutMs = DEFAULT_TIMEOUT_MS, signal } = {},
  read
) {
  const fullHeaders = { 'Content-Type': 'application/json', ...headers };
  if (token) fullHeaders.Authorization = `Bearer ${token}`;
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  // A caller's signal (research 09 FE-L1: the user cancels a running
  // analysis) aborts the same fetch, but is reported as a cancellation, not
  // as a timeout.
  if (signal?.aborted) {
    clearTimeout(timer);
    throw cancelledError();
  }
  const onCallerAbort = () => controller.abort();
  signal?.addEventListener('abort', onCallerAbort, { once: true });
  let res;
  let text;
  try {
    res = await send(BASE + path, {
      method,
      headers: fullHeaders,
      body: body ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });
    // Inside the try: an abort (timeout or caller) can land while the body is
    // still arriving, and must be reported the same way.
    if (res.ok) return await read(res, () => clearTimeout(timer));
    text = await res.text();
  } catch (e) {
    // Normalise transport-level failures to ApiError(0/408) so every caller's
    // `instanceof ApiError` branch handles them with a readable message
    // instead of a raw TypeError("Failed to fetch").
    // No path in the message: it is shown to the user, and paths are not
    // theirs to read (a path once carried a case id — FAILURE_LOG B-10).
    if (e?.name === 'AbortError') {
      // Only the CALLER aborting is a cancellation; our timer, or anything
      // else, stays the timeout it always was.
      if (signal?.aborted && !timedOut) throw cancelledError();
      throw new ApiError(408, `request timed out after ${Math.round(timeoutMs / 1000)}s`);
    }
    throw new ApiError(0, 'network error: gateway unreachable. check your connection.', null);
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', onCallerAbort);
  }
  if (res.status === 401 && token) {
    window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT));
  }
  const data = parsed(text);
  throw new ApiError(
    res.status,
    errorDetailText(data, res.statusText),
    data,
    res.headers?.get?.('X-Request-ID') || null
  );
}

function parsed(text) {
  try {
    return text ? JSON.parse(text) : null;
  } catch {
    return { raw: text };
  }
}

export const call = (path, options) =>
  request(path, options, async (res) => parsed(await res.text()));

/** A reply of one JSON object a line, handed on as the lines arrive. */
async function readLines(res, onLine) {
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = '';
  for (;;) {
    const { value = '', done } = await reader.read();
    const lines = (rest + value).split('\n');
    rest = done ? '' : lines.pop();
    for (const line of lines) if (line) onLine(JSON.parse(line));
    if (done) return;
  }
}

// The demo accounts ("click Alice") sign in with an X-Demo-Secret header, so nobody
// types a password in front of an audience. The operator sets `VITE_DEMO_LOGIN_SECRET`
// at build time to the same string as `DEMO_LOGIN_SECRET` on the gateway.
//
// ⚠ WARNING — DEV BUILDS ONLY ⚠
// Vite STATICALLY INLINES `import.meta.env.VITE_*` values into every
// build artefact, including `npm run build` for production. Never set
// `VITE_DEMO_LOGIN_SECRET` for a build whose JS will be served to
// untrusted browsers — the secret would be visible in DevTools to any
// visitor. A real installation sets neither: its people have accounts of their
// own (`signIn`), and the demo accounts do not exist there.
// (Day 8 post-review Important #2.)
const DEMO_LOGIN_SECRET = import.meta.env?.VITE_DEMO_LOGIN_SECRET || '';

// Public mock-mode demo (docker/demo.Dockerfile, research phase 5): the
// "click Alice" buttons send the PUBLISHED `demo-{user_id}` password, which
// the gateway honours only in LLM_MODE=mock (Q24, `demo_passwords_enabled`).
// Nothing secret is inlined: on any real deployment the flag does nothing.
// Read per call (not at import) so tests can flip it.
const demoPasswords = () => import.meta.env?.VITE_DEMO_PUBLIC_PASSWORDS === 'true';

/** Can this build sign in as a demo identity at all? A real deployment sets
 *  none of these, and the demo accounts then do not exist in its UI. */
export const demoAccountsAvailable = () =>
  Boolean(import.meta.env?.DEV || DEMO_LOGIN_SECRET || demoPasswords());

export const api = {
  health: () => call('/v1/health'),
  // Somebody with an account: its name or its e-mail address.
  signIn: (user_id, password) =>
    call('/v1/auth/login', { method: 'POST', body: { user_id, password } }),
  // A demo account.
  login: (user_id) =>
    call('/v1/auth/login', {
      method: 'POST',
      body: demoPasswords() ? { user_id, password: `demo-${user_id}` } : { user_id },
      headers: DEMO_LOGIN_SECRET ? { 'X-Demo-Secret': DEMO_LOGIN_SECRET } : {},
    }),
  // Someone who files on their own: a session without an account, limited by
  // the server to the plain-language view.
  guest: () => call('/v1/auth/guest', { method: 'POST' }),
  // Q12 magic-link login. `magicRequest` returns { message, magic_token? }
  // (the token is a DEMO-ONLY escape hatch — production emails the link and
  // returns no token). `magicConsume` exchanges that token for the SAME
  // LoginResponse shape as password login.
  magicRequest: (user_id) => call('/v1/auth/magic/request', { method: 'POST', body: { user_id } }),
  magicConsume: (token) => call('/v1/auth/magic/consume', { method: 'POST', body: { token } }),
  // H-5: revoke the session jti server-side so the token dies with the logout.
  logout: (token) => call('/v1/auth/logout', { method: 'POST', token }),
  // Cases the caller may open (dashboard / case list). No case_id in the URL.
  cases: (token) => call('/v1/cases', { token }),
  // Quota is per user / tenant, and a case id in a query string lands in
  // proxy access logs (FAILURE_LOG B-10). The gateway now refuses any
  // ?case_id= with 400 (B-27).
  quota: (token) => call('/v1/quota', { token }),
  analyze: (token, payload, { signal } = {}) =>
    call('/v1/oa/analyze', {
      method: 'POST',
      token,
      body: payload,
      headers: { 'X-Case-Id': payload.case_id },
      timeoutMs: LLM_TIMEOUT_MS,
      signal,
    }),
  /**
   * The applicant's explanation, while it is written. `onStep` gets the whole answer
   * as it stands: at once with everything that needs no model (the date, the
   * objections in the notice's own words), then again after every objection.
   * Rejects when it ends early; what was handed on by then stays true.
   */
  explain: async (token, payload, { onStep, signal } = {}) => {
    let answer = null;
    let complete = false;
    await request(
      '/v1/oa/explain',
      {
        method: 'POST',
        token,
        body: payload,
        headers: { 'X-Case-Id': payload.case_id },
        timeoutMs: LLM_TIMEOUT_MS,
        signal,
      },
      (res, inTime) =>
        readLines(res, (line) => {
          inTime(); // from here on the gateway's own deadline ends the reply
          if (signal?.aborted) return;
          complete = line.done === true;
          if (complete || line.error) return;
          // Later lines carry only what has grown.
          const plain_explanation = { ...answer?.plain_explanation, ...line.plain_explanation };
          answer = { ...answer, ...line, plain_explanation };
          onStep(answer);
        })
    );
    if (!complete) throw new ApiError(502, 'the explanation ended early');
    return answer;
  },
  // Q16 sign-off export. Mirrors `analyze`: POST with the X-Case-Id header.
  // payload = { case_id, rejection_id?, segments:[{segment_id, text, source,
  // accepted}], attorney_signoff }. Backend 409s if attorney_signoff !== true
  // (the hard "不勾不能匯出" gate) — the ApiError carries status 409 so the
  // caller can surface the sign-off-required message instead of swallowing it.
  exportDraft: (token, payload) =>
    call('/v1/oa/export', {
      method: 'POST',
      token,
      body: payload,
      headers: { 'X-Case-Id': payload.case_id },
    }),
  // Whole-response export: every rejection's reviewed sentences in one DOCX,
  // same sign-off gate as exportDraft (409 without attorney_signoff).
  exportResponse: (token, payload) =>
    call('/v1/oa/export_response', {
      method: 'POST',
      token,
      body: payload,
      headers: { 'X-Case-Id': payload.case_id },
    }),
  redactionPreview: (token, text, case_id) =>
    call('/v1/debug/redaction_preview', {
      method: 'POST',
      token,
      body: { text },
      headers: { 'X-Case-Id': case_id },
    }),
  // Audit endpoints are role-gated, not case-scoped: no X-Case-Id. A demo case
  // id used to be hard-coded here, which ran the case ACL and 403'd every
  // IT admin and any real user without that demo case (FAILURE_LOG B-11).
  auditRecent: (token) => call('/v1/audit/recent?limit=50', { token }),
  auditVerify: (token, scope = 'tenant') =>
    call(`/v1/audit/verify?scope=${encodeURIComponent(scope)}`, { token }),

  // Day 2: PDF/DOCX OA upload via XHR (real progress + cancel).
  // Returns { promise, abort } — the OAUpload component wires the cancel button to abort().
  uploadOA: (caseId, token, file, onProgress) => {
    const xhr = new XMLHttpRequest();
    const promise = new Promise((resolve, reject) => {
      xhr.open('POST', BASE + '/v1/oa/upload');
      xhr.setRequestHeader('Authorization', `Bearer ${token}`);
      xhr.setRequestHeader('X-Case-Id', caseId);
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable && onProgress) onProgress(e.loaded / e.total);
      };
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            resolve(JSON.parse(xhr.responseText));
          } catch (e) {
            reject(new Error('Invalid JSON response: ' + e.message));
          }
        } else {
          // Same error contract as call(): an ApiError with a string message,
          // the gateway's request id, and the session-expired event on 401 —
          // the upload path used to bypass all three (review V-F2).
          let body = null;
          try {
            body = JSON.parse(xhr.responseText);
          } catch {
            /* response wasn't JSON — the status text stands in */
          }
          if (xhr.status === 401) window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT));
          reject(
            new ApiError(
              xhr.status,
              errorDetailText(body, xhr.statusText || `HTTP ${xhr.status}`),
              body,
              xhr.getResponseHeader('X-Request-ID')
            )
          );
        }
      };
      xhr.onerror = () => reject(new ApiError(0, 'network error during upload', null));
      xhr.onabort = () => reject(new Error('Upload cancelled'));
      const fd = new FormData();
      fd.append('file', file);
      xhr.send(fd);
    });
    return { promise, abort: () => xhr.abort() };
  },
};
