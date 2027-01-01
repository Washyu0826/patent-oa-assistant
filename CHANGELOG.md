# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project aims
to follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

> Status: **Proof of Concept.** APIs, schemas, and behaviour may change without
> a major-version bump while the project is pre-1.0.

## [Unreleased]

### 0.3.0, 2027-01-01 — the applicant's page is the product

The drafting tool for attorneys is frozen: kept, still tested, nothing added
(`docs/ATTORNEY_VERSION.en.md`). What comes next and why is in
`docs/PRODUCTION_PLAN.md`.

#### Added
- `POST /v1/oa/explain` answers line by line. The first line holds everything
  the rules read (deadline, every point the examiner makes) after about 0.1 s;
  the plain sentences follow as they pass the check. When the reader leaves,
  the model stops.
- Comparison table: which feature the examiner finds in which cited document,
  and which one the examiner concedes a document lacks. The model only points at a
  sentence; rules check the document, the feature and the verb, and list every
  concession the table missed. Where they cannot tell "has it" from "lacks it", the cell
  gives the sentence and no verdict, and says so where the examiner concedes that something
  differs. The applicant writes the argument.
- Long notices are read one objection at a time, and an objection claim by claim,
  instead of being cut off.
- The claims are counted. Where those objected to and those found in order do not
  add up to the number the notice states, the page names the ones it has not read.
- Two more kinds of reason (new matter, more than one invention), what a final
  notice still allows, how to send the reply, and questions to ask the examiner.
- A line for the graphics card. Whoever has had nothing yet goes first, readers
  see their place, and what the rules read does not wait at all.
- An exam for prompts, rules and the model (`scripts/quality_gate.py`): the
  model's answers are kept, so CI can mark them without a graphics card. A
  changed prompt that has not sat the exam turns CI red. One version asked twice differs by
  up to five mistakes in a mark; where a mark is worse by no more than that, the gate shuts
  all the same and says so.
- One computer for one organisation (`compose.onehost.yml`, `ops/README.md`).
  Nothing that sees a notice has a way out of the computer. Afterwards
  `scripts/check_installation.py` knocks on it from outside.
- Accounts made on the command line of that computer; whoever is disabled is out
  with the next request.
- A caretaker: backs up every night, restores the backup elsewhere and reads it
  back, looks at everything once a minute and writes an e-mail when a person is
  needed. `scripts/rehearse.py` rehearses the two bad days.
- Files from outside are opened by a process of their own, without a key and with
  a limit of memory and time.
- A threat model whose list of attacks is a set of tests (`pytest -m attack`).
- A zip for one person's Windows computer (`packaging/`): unpack, double-click, no
  installation. With a local model it reads for real, without one it shows canned sentences
  and says so.
- A trial that runs in the browser (`npm run build:trial`): the same page with
  recorded answers; the check itself is the server's Python, run by Pyodide.
- `scripts/read_real_notices.py`: the product reads a folder of real notices on this
  computer and makes a page on which a person judges every fact and every sentence.
- A test with people, ready to be held (`docs/READER_TEST.md`, `scripts/reader_test.py`):
  two notices, one with the explanation and one without, the bar set beforehand.
- `docs/evaluation/`: every number in the README, how it was measured and what
  it does not show.
- CI looks through every commit for keys (gitleaks).

#### Changed
- The rules that read a notice follow how notices are written instead of the
  sentences of our own examples. `docs/evaluation/README.md` says how they did on
  four batches of notices they had never seen.
- The article of an objection is read by rules and no longer asked of the model.
- The model names the sentence an explanation rests on instead of copying it. A
  long notice takes a quarter less time.
- The model answers three questions side by side, one of each kind (explain, read again,
  compare), and keeps the instructions of each kind read. Eight readers at once wait 21 s
  for the first sentence instead of 28, and an hour is enough for 850 short notices
  instead of 531.
- The demo accounts exist only where demo sign-in was asked for.
- Reading the audit trail leaves an audit row as well.
- A misspelt `LLM_MODE` refuses to start instead of answering with canned text.

#### Fixed
- The local model could leave out a quotation mark and write on inside the
  sentence: 110 s of the graphics card and no answer. Every text in an answer now
  has an end, and a sentence is over with its full stop.
- A reader who closed the page left the model running for 93 s.
- Restore wrote the masking table under a name the service does not open, and
  reported success. The drill now decrypts every row.
- A PDF of 330 bytes could take 360 MB per page; a Word file of 1.6 MB unpacked
  to 1.5 GB; a body that did not state its length had no limit.
- A stopped model answered "success"; it is now counted, and `/readyz` says so.
- A model that takes a question and never answers was asked the next one as well, and the
  reader waited its time limit, five minutes, twice before the page said so.
- An audit trail with its last rows cut off still verified; it is now compared
  with the last backup every night.
- "Supported by the description" is Article 26(2) of the Patent Act; we had 26(4).
- A sentence in which every word is right and the relation is the wrong way round
  ("the first document has it", when it is the second) passed the second reading.
- An ordinal the passage does not have (「第三份文件」 where two are cited) passed
  the check.
- A wrong number passed the check when its digits stood in the passage as the
  name of something (「請求項 9」 vouched for "nine steps", 「圖 5」 for "five holes").
  Numbers in words are checked as well now, and a fraction is one number.
- A date was checked number by number, so a month of another date passed. A date is one
  fact now, and so is a range (「5 至 12 公分」).
- A figure printed for the claim passed as one of a cited document (「第二份舊文件用 0.5 秒」,
  where that document has one second). 7 of 44 such sentences got past the check and the
  second reading; now none, and the exam has a mark for them.
- A sentence the model wrote twice was shown twice.
- "The description cannot support the claims" came out as "the claims cannot support the
  description", and passed.
- Text copied out of a PDF breaks its lines at the edge of the page. Where 「請求項 9」 came to
  stand at the beginning of a line, it was taken for a new point.
- On notices its rules were not written for, the comparison table left out about half of what the
  model had read rightly, and showed a dash as if the notice did not mention it. Those cells now
  give the sentence to read, and the exam counts what is lost without a word.
- A figure of a cited document (「米穀粉 72 重量%」) stood in the table as what the claim says.
- The check behind the table took many plain ways of saying "lacks it" for "has it"
  (「X 則付之闕如」, 「缺了 X」): 29 of 414 in sentences by other authors, at first sight. The model
  never made that mistake in them, so no page showed one. As long as a word of denial beside
  the feature has not been understood, the cell now gives the sentence and no verdict, and the
  exam counts it. Nor is it a 「有」 that a sentence only names the feature (「X 之具體構造，仍屬留白」)
  or supposes something (「倘引證 1 備有 X」). Concessions without any word of denial stay the
  weakest spot: 8 of 62 at first sight, and one of them reached the page.
- A value outside the claimed range (「高於上限」, 「不在此範圍內」) is marked as a difference now.
- A passage with thousands of claims and no comma could keep the check busy for 18 s.
- After an update of the gateway alone, the web server kept its old address and
  answered 502 until it was restarted.
- The first start of a fresh copy fetched torch, several gigabytes that only the frozen
  professional side uses. It has a list of its own now (`backend/requirements-embedding.txt`),
  and so have the tests (`requirements-dev.txt`). It also installed into the computer's own
  Python; now it makes `.venv`, and CI runs that first command on a clean computer.

#### Removed
- `scripts/run_backup.py` and `scripts/backup_cron.sh`: the caretaker does it.

### 2026-12-24 — a page for people who file without an attorney

- Plain-language explanation of a TIPO notice, every sentence checked against
  the notice and the original shown under it; a second reading that can only
  remove; no account needed; nothing kept but one audit row.
- Deadlines follow the period printed in the notice, for three kinds of notice.
- Photos and scans are read on the computer itself (Windows OCR or Tesseract).
- PyMuPDF (AGPL) replaced by pypdfium2.
- A Windows package that starts with a double click.

### 2026-09-26 — public release prep (`patentmind-platform`)

- Removed the real OA / gazette PDFs from `docs/`; replaced remaining real
  applicant, application/document numbers and TIPO phone numbers with the
  fictitious values used in `data/cases`; redacted the real applicant name in
  four delivery screenshots.
- gitleaks scan (docker) + `.gitleaks.toml` allowlist for the public canary
  marker and the labelled local-dev Keycloak placeholder.
- `LICENSE` (Apache-2.0, © 2026 Washyu0826), `NOTICE`, Traditional-Chinese
  `SECURITY.md`; `README.md` is now the Traditional-Chinese primary README
  (English in `README.en.md`).
- Presentation and poster: unsupported claims removed, public eval-set numbers
  added, decks rebuilt.
- `docs/DEADLINE_RULES_REVIEW.md` checklist for a patent attorney; KR 2026/2027
  and EP 2026 holiday calendars verified against official sources (KR 2027 adds
  the 12/27 Christmas substitute holiday).

### 2026-09-25 — review branch `fix/review-2026-09-25`

#### Security
- Magic-link token returned in the HTTP body only when `MAGIC_LINK_RETURN_TOKEN`
  (default: mock mode); otherwise the link is emailed (`SMTP_*`,
  `MAGIC_LINK_BASE_URL`) with the token in the URL fragment.
- Stub OIDC/SAML secrets have no published default; the upstream-trust boot
  guard applies in mock mode; `demo-{user_id}` passwords are mock-only
  (`DEMO_PASSWORDS_ENABLED`).
- Confidentiality is a server-side case attribute (`data/case_registry.json`,
  `CASE_REGISTRY_PATH`); unregistered cases are confidential (fail-closed).
- Audit rows `hash_version=2`: HMAC-SHA256 (`AUDIT_HMAC_KEY`) over every stored
  field; v1 rows still verify; tenant-scoped verify no longer reports false breaks.
- Masking: keyed HMAC placeholder ids, wider invisible-character strip, NER for
  persons / organisations / addresses (`NER_BACKEND`), `user_hint` redacted,
  outbox stores payload digests only, per-subject erasure (`erase-subject`).
- `/metrics` requires `METRICS_TOKEN` (loopback-only when unset); ngrok requires
  basic auth (`NGROK_BASIC_AUTH`).
- Dependencies: fastapi 0.141.1, PyJWT 2.15.0, python-multipart 0.0.32.

#### AI engine
- Claude Sonnet 5 (reasoning) + Claude Haiku 4.5 alias (verifier), anthropic SDK
  1.8.0; no sampling parameters (effort instead); Citations API two-call draft;
  structured outputs; verifier honours the case security level.
- Citation wall rejects fabricated patent / publication numbers, case names and
  out-of-range statutes; spotlight tags neutralised; zh-TW dependent-claim parsing.
- Retrieval: Qdrant 1.19 dense + sparse with RRF, optional Qwen3 embedding and
  reranker, contextual retrieval, public examiner-citation eval builder.
- OCR: PaddleOCR-VL (local only for confidential documents).

#### Deadlines
- Calendar-month arithmetic; holiday calendars chosen by year (2025–2027 with
  sources); period starts at the service date (CN presumed issue + 15 days);
  JP domestic 60 days / foreign 3 months; CN first OA 4 months, later 2 months;
  every result carries `rules_reviewed: false` and `assumptions[]`.

#### Frontend
- React 19, Vite 8, Tailwind 4, React Router 7, ESLint 9; vitest unit tests.
- Citation pills resolve per rejection; review progress survives tab switches;
  zh-TW sentence splitting; logout revokes the session; confidence shown as pips;
  deadline inputs (domicile, OA number, service date) and start-date / assumption
  display; "not reviewed by a patent attorney" note.

#### Data & platform
- All case / sample identifiers are fictitious; 16 EP/JP synthetic cases added.
- Python 3.13, CI rewrite (least privilege, audit, frontend job), Dify 1.17.1
  target, digiRunner pinned `release-v4.7.3`.

### 2026-06-12 — Day 15
- Audit on Postgres (`AUDIT_BACKEND=postgres`), WORM archive on MinIO Object Lock
  (`ARCHIVE_BACKEND=s3`), real Keycloak OIDC (`OIDC_MODE=keycloak`), argon2id,
  figure-region extraction, Grafana dashboards, backup cron wrapper.
- DraftEditor tri-state sign-off with keyboard shortcuts; real policy chips.

### 2026-06-11 — Day 14
- Real digiRunner OSS (:18080) and Dify CE 1.14.2 → Ollama `qwen2.5:7b` chain;
  `scripts/start_delivery.sh`, `docs/DELIVERY_RUNBOOK.md`; git history rescue.


### Added
- **Open-source readiness**: `LICENSE` (Apache-2.0), `NOTICE`, `CONTRIBUTING.md`,
  `SECURITY.md`, `CODE_OF_CONDUCT.md`, GitHub issue / PR templates.
- **JWT lifecycle hardening (security H-5)**: issuer/audience (`iss`/`aud`)
  pinning, a `jti` revocation list, and `POST /v1/auth/logout` (kill switch);
  magic-link vs session token separation enforced in `verify_token`.
  Optional **RS256 asymmetric signing** (`JWT_ALGO=RS256` + PEM key pair) so a
  verify-only service holds a public key that cannot mint tokens; HS256 stays
  the default. The revocation store is now **pluggable** (`REVOCATION_BACKEND=
  memory|redis`): the Redis backend makes the logout kill switch durable across
  restart and replicas, with each jti auto-expiring at the token's TTL.
- **Verifier transparency**: `DraftResponse` now carries `invalid_citations`,
  `verifier_confidence`, and `verifier_model`, surfaced in the UI as a
  hallucination-defense panel (what the verifier stripped + which model vetted).
- **Multi-person provenance**: `paralegal_edited` / `paralegal_added` provenance
  sources so the responsibility chain (paralegal drafts → attorney signs) is
  visible per sentence and counted separately in the export summary + audit row.
- **Frontend**: deadline calculation is now explainable (roll-forward reason,
  recommended internal deadline, holiday-calendar version); full i18n coverage
  of the analyze flow with a working zh-TW / EN switcher; dark mode (theme
  toggle + `dark:` variants across the app).
- **Frontend architecture**: TanStack Query server-state layer (cache, retry,
  de-dupe) — the audit chain-verify request is now shared between the AppShell
  chip and the AuditView page instead of being issued twice.

### Fixed
- Test isolation: a unit test reloaded `backend.shared.config` in-process,
  desynchronising the `settings` singleton and causing order-dependent failures
  across the suite (passed alone, failed together). Now reads a fresh `Settings`
  instance instead of reloading the module.
- Documentation: corrected stale gateway/AI-engine ports (`:8000`/`:8001` →
  `:8010`/`:8011`) to match `scripts/start_backend.sh`.

### Security
- See `docs/SECURITY_AUDIT.md` for the full self-audit. As of this changelog,
  the original 4 Critical + 8 High findings are closed except H-5 (now also
  addressed here for the POC; production still needs Redis-backed revocation
  and RS256 — tracked in that document).

## [0.2.0]

- POC baseline: end-to-end gateway → AI-engine flow (mock backends), the 20
  architectural decisions in `docs/DECISIONS.md` each backed by runnable code,
  and the React SPA (login → analyze → sign-off → audit). See `README.md`.
