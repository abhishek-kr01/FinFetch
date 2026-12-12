# FinFetch V2 project status

**Updated 12 December 2026**

M0A, M0B and M1A–M1C are owner-approved. M1C is committed locally on `dev`. M1D covers local integration and an approval-gated staging plan. Credential rotation, V1 deployment and history disposition, and V1 tag approval remain open.

## Source of truth

- [Product requirements](FinFetch_V2_PRD.md)
- [Technical requirements](FinFetch_V2_TRD.md)
- [System Design and Architecture Blueprint](FinFetch_V2_System_Design.md)
- [Implementation roadmap](FinFetch_V2_Implementation_Roadmap.md)
- [M0A audit and preservation evidence](FinFetch_V2_M0A_Audit.md)
- [M0B feasibility and proposed M1 plan](FinFetch_V2_M0B_Feasibility.md)
- [Engineering instructions](../AGENTS.md)
- [V2 local setup and verification commands](../README.md)

## Milestones

| Phase | Status | Evidence or entry gate |
| --- | --- | --- |
| M0A · V1 audit and closure | Findings accepted. Closure verified. Security disposition open. | Sanitized audit, source anchor, MongoDB inventory, encrypted backup and isolated restore, approved no-migration decision. |
| M0B · Feasibility | Owner-approved | Dated rights register, US then India evidence, Gemini and infrastructure experiments. Keep unresolved capabilities gated. |
| M1A · Engineering foundation | Owner-approved | Independent locked V2 applications, isolated PostgreSQL, health integration, browser smoke tests, workflow review and reconciled System Design. Hosted CI has not run. |
| M1B · Design system and shells | Owner-approved | Approved component and shell references, responsive public shell, signed-in shell variant, and local verification evidence below. |
| M1C · Account lifecycle | Owner-approved and committed locally | `6b78746` on `dev`. Live mail and Google OAuth remain gated. |
| M1D · Integration baseline | Verified locally. Awaiting owner review. | Verified account contract, cache and purge lifecycle. Live provider checks and hosted CI depend on approval and setup. |
| M2 · Data engine | Pending | Accepted M1 and dataset rights and capabilities. |
| M3 · Core research | Pending | Accepted M2 contracts and approved incremental designs. |
| M4 · Research tools | Pending | Accepted core navigation, research data and ownership contracts. |
| M5 · News, events and alerts | Pending | Authorized feeds/events, watchlist and notification contracts. |
| M6 · AI | Pending | Validated free Gemini capabilities, permissions and privacy. |
| M7 · Library and admin | Pending | Owned research, file lifecycle and operations contracts. |
| M8 · Release | Pending | Accepted M0–M7 and explicit approval to deploy and publish. |

## Approved decisions and planning changes

The three documents were copied from the Desktop originals with matching SHA-256 hashes before reconciliation. The originals were retained. The edits below align the baseline with the owner's closure decisions.

| Decision | Material change and reason |
| --- | --- |
| Free data, India and US | PRD market and freshness text now agrees with TRD §2. Integrate the US first, then India. Enable only verified, authorized coverage. Use the freshest authorized free data and label its status. This resolves the earlier US-first and EOD suggestions without expanding coverage or promising live data. |
| Accounts and alerts | PRD AUTH-01 and TRD §7 make email/password, Google OAuth, verification and recovery release requirements. The roadmap's email fixture supports development. Real free delivery is required for account release. PRD AL-02 distinguishes the in-app inbox, conditional alert email and optional event reminders. |
| AI uploads and grounding | PRD AI-07 and FILE-01 and TRD §16 keep both in scope subject to free provider capability, safe processing, privacy and rights. Validate formats and sources during feasibility. Required limitations need owner approval and clear release disclosure. |
| Calculators and Library | The TRD and roadmap now follow the PRD core of compound interest, CAGR, SIP and basic investment return. XIRR needs validation. Advanced DCF and scenarios need approval. Use the established Watchlists action for saving companies. The Library retains saved research. |
| Design and exclusions | Use Google Stitch incrementally for relevant UI phases and approve designs before implementation. Keep the six destinations, simple mobile and desktop flows and progressive disclosure. RAG, embeddings, vector databases, portfolios and wallets stay out of V2. |
| V1 and Git | Use verified remote V1 commit `cf3ffdea948e3e98711050abc902060e07a9fdfd`. Use `main` for stable work and `dev` for V2. Local `dev` exists at that SHA. Defer `v1.0.0` until security disposition and separate tagging approval. Reserve `v2.0.0` for the approved stable release. Preserve original MongoDB. Start V2 with fresh PostgreSQL and zero V1 records. |
| Approval and documentation | The roadmap now points to this status log. Audit acceptance, owner security actions and M0B authorization have separate checkpoints. Root AGENTS.md records persistent engineering and verification rules. |

## Closure evidence

- GitHub listed only remote `main` during M0A, with no tags, releases or deployment records. Local `dev` points to the verified V1 commit. At M0B entry, `git switch dev` preserved all six documentation file hashes and untracked entries. V2 work now takes place on local `dev`. Remote branch publication and protections remain pending approval.
- The isolated restore matched 31,664 BSON documents across nine collections, 16 index definitions and the collection options. The encrypted Windows DPAPI archive is outside the repository with restricted access. The original database matched before and after. The [audit report](FinFetch_V2_M0A_Audit.md#backup-and-recovery-evidence) has the checksum, local recovery instructions and limitations.
- The V1 frontend built after a clean install. Lint found 8 errors and 4 warnings after bypassing the incompatible invocation, and pytest discovered zero tests. The [audit evidence](FinFetch_V2_M0A_Audit.md#verification-evidence) records commands, dependency scans and backend smoke checks.

## Open actions and blockers

| Owner | Action | Gate |
| --- | --- | --- |
| Project owner | Revoke or rotate FMP, Finnhub and Gemini keys. Verify JWT runtime settings and invalidate affected V1 sessions. Review provider and application logs. Supply redacted confirmation. | Blocks V1 public reuse or tag publication pending accepted disposition. |
| Project owner | Check whether an external host, custom domain or tunnel serves V1. Provide an approved URL or confirm no external deployment exists. | External public reachability remains unverified. |
| Project owner | Decide how to address historical secret exposure and separately authorize any V1 maintenance patch, deployment change, history cleanup, preservation tag or release, remote branch change, or branch protection. | V1 history still includes the reported findings. No V1 tag or release is authorized. |
| Engineering after approval | Apply V1 maintenance fixes if needed, and verify ownership, supported dependencies and secure configuration. The V2 tree retires the affected runtime files and tracked bytecode. | Required for any maintained public V1 instance. Preserved V1 history still contains the disclosed credentials. |
| Engineering (M2) and project owner | Retry authorized SEC integration in an approved environment and record free US equity-price evidence first, then India. Verify separately any public display, redistribution, storage, derivation, export or AI rights. Seek approval for a reduced release or demo if necessary. | SEC integration returned 403 in M0B. Public price-driven research remains blocked in both markets. |
| Engineering (M1C, M1D and M6) and project owner | Verify transactional delivery and Google OAuth. Confirm the free model quota, rights for approved public documents, private-file policy and a permitted grounding option. | Private AI document processing and native web grounding remain disabled. Real mail and OAuth remain release gates. |
| Project owner | Review M1D and separately authorize any M1D commit, remote Git activity, free staging and live credential use. | Hosted CI and provider verification await approval and account setup. |

## M0B findings and verification

- **US first, then India.** Reviewed five issuer disclosures in each market. SEC structured API and BLS calendar returned 403. IBM daily and adjusted demos each returned 100 bars, with no OHLCV invariant failures. Fed and RBI RSS and World Bank's India GDP indicator returned parseable data. India's verified samples are issuer disclosures and macro data. Public market-price licenses, market-wide directories, broader indices, events and cache/export/AI rights remain gated.
- **AI.** Gemini 3.1 Flash-Lite passed synthetic structured multi-turn follow-up on retry, function replay, streaming, PDF, PNG, DOCX, XLSX and spreadsheet-text checks. Legacy Google Search grounding returned 404. Modern Flash-Lite search is listed under paid billing. Keep native grounding and private file processing disabled pending approval and verified terms. The configured evaluation credential was used only for authentication and was distinct from the disclosed V1 literals.
- **Data architecture and infrastructure.** Seven synthetic freshness/rights scenarios and decimal normalization checks passed. A local PostgreSQL 17.6 scratch cluster verified lease lock separation, duplicate suppression and restart persistence. A Next.js production loopback rewrite preserved SSE chunks and cookies across FastAPI. Cloud resources, managed DB and storage, real email, OAuth and hosted SSE remain unverified.
- **Recommendation for review.** Use labeled local fixtures for M1, then test a separately authorized limited free staging topology. Prefer SEC when the access gate passes and selected public issuer/agency references. Keep equity data and private AI closed until the relevant permissions and launch decisions are approved.

See the [source matrix and tests](FinFetch_V2_M0B_Feasibility.md), [owner decisions](FinFetch_V2_M0B_Feasibility.md#release-blockers-and-owner-decisions) and [M1 sequence](FinFetch_V2_M0B_Feasibility.md#recommended-m1-plan-after-approval). FinFetch retains the approved PRD scope and all V1 data stays isolated.

## M1A implementation and evidence

M0B approval authorized synthetic-mode foundation work on local `dev` from `cf3ffdea948e3e98711050abc902060e07a9fdfd`. This phase retires the Vite/MongoDB V1 runtime files and 58 tracked bytecode files from the V2 working tree. V1 remains recoverable at the preserved commit. Both ignored application environment files were verified unchanged through the transition. The V2 Python settings loader uses `backend/.env.v2` and never loads the legacy backend dotenv file.

- **Frontend.** Next.js App Router, strict TypeScript, Tailwind and shadcn/ui configuration with npm lock. The foundation page presents connection status and a keyboard-operable retry. It uses relative `/api/v1` requests and a deployment-specific backend origin in the Next.js rewrite. Theme, navigation and product flows belong to subsequent phases.
- **Backend.** FastAPI, Pydantic and async SQLAlchemy with an independent uv lock. Startup creates a database engine and shutdown disposes it. Alembic owns schema changes. The first revision creates jobs storage for future PostgreSQL-backed work. Readiness checks migration heads under a timeout. Errors and logs expose safe diagnostics and request IDs. The capability response keeps actual market data, AI, native grounding and private uploads off.
- **Verification and CI.** GitHub Actions defines locked install, lint, formatting, types, migration and drift checks, tests, build, dependency auditing and fully redacted Gitleaks scanning. Its PostgreSQL is disposable. The hosted workflow has not run. The TRD's session digest wording was clarified to avoid a scanner false positive without changing the requirement.

| Check | Result on local Windows |
| --- | --- |
| Frontend | Clean `npm ci`, ESLint, Prettier, strict TypeScript and production `next build` passed. Vitest passed 4 tests. npm 12 blocked an unused esbuild lifecycle script and reported older ESLint peer ranges in the Next lint preset. The tested lint, build and browser commands passed with the pinned packages. |
| Backend | Locked uv sync, Ruff lint and format check and strict mypy passed. Pytest passed 5 unit cases and 1 PostgreSQL integration case. FastAPI's test client emitted an upstream HTTPX compatibility deprecation warning. |
| Database and process | Fresh loopback PostgreSQL 17.6 returned liveness 200 and readiness 503 before Alembic. `upgrade head`, head verification, `alembic check`, and a repeated upgrade passed. Migrated readiness and application lifespan passed. The isolated instance was stopped and removed. |
| Browser | Playwright Chromium passed 2 smoke checks against production-mode Next.js and local FastAPI. It verified same-origin readiness against migrated PostgreSQL, request ID and no-store headers, and keyboard retry after an unavailable response. Hosted proxy and SSE verification remain open. |
| Security | npm and pip-audit returned zero known advisories for the tested V2 dependencies. Redacted source scan passed. The V2 range contained no commits. A separate full-history scan reported 3 findings on V1 history. Credential rotation, V1 deployment disposition and history policy remain open. |

## M1A closure and System Design reconciliation

At local closure review, `dev` was at `cf3ffdea948e3e98711050abc902060e07a9fdfd`. M1A application changes and closure documents were unstaged or untracked, including the pending V2 removal of 58 legacy bytecode files. The preservation anchor was verified. The owner subsequently approved closure, the proposed decisions and the local M0–M1A commit.

The Desktop blueprint was copied into the single root `docs/` directory and verified against its SHA-256 hash before reconciliation. The original was retained. This closure changed documentation only. The PRD links the incremental design workflow. The TRD uses the actual backend package path. The Roadmap uses the live status checkpoint and preserves M1B, M1C and M1D. AGENTS.md makes reading the blueprint and preparing applicable Stitch prompts part of each approved phase. The README links the centralized baseline.

| Severity and disposition | Finding and reconciliation |
| --- | --- |
| P2 · Resolved | The HLD and modular monolith match the approved architecture. The LLD now distinguishes the existing `backend/finfetch/` package and Next.js shell from future modules. The API catalog names the actual versioned health endpoints and their unversioned aliases, direct typed success responses, redacted problem errors and request IDs. |
| P2 · Resolved | The blueprint separates Alembic revision `0001_foundation` and its actual job keys, states, attempt constraints and claim index from proposed relationships, indexes and worker behavior. Feature milestones own later physical schemas and migrations. No worker is implemented in M1A. |
| P2 · Resolved | The Stitch workflow now covers automatic phase-scoped prompts, missing visual defaults, owner design approval, export review, accessibility and evidence. The common shell, account lifecycle and integration verification remain separate M1 phases. |
| P0 · Open release gate | V1 exposed credentials, JWT session disposition, historical-secret handling and external public reachability remain open. Authorized financial use remains operation-specific. Future normalization, freshness, caching and deterministic calculation designs were reviewed against the PRD/TRD. No new market coverage or permission was verified in M1A. |
| P1 · Open in later phases | Identity, file privacy, Gemini tool orchestration, SSE, ingestion and job recovery were reviewed as logical designs. Real mail/OAuth, private AI file processing, free grounding, hosted CI, infrastructure limits, recovery and performance require phase-specific verification. |

| Decision and phase | Recommendation for owner review |
| --- | --- |
| M1C · Guest and unverified accounts | Allow guest discovery only for authorized public research. Keep personal research and AI behind verified account access unless the owner approves a narrower exception. Finalize the route, session and account lifecycle policies in M1C. |
| M1C · Token delivery | Start with bounded post-commit email delivery and rate-limited resend. Keep only token digests in account records. If durable retry is required, approve a protected short-lived outbox before adding it. Keep raw tokens out of generic job payloads. |
| M1D · Hosting and recovery | Authorize limited free staging separately. Verify hosted CI, DB connections and recovery, cookie/OAuth redirects, actual mail, cold starts and proxy behavior. Approve a topology after those results. |
| M2 · Provider and worker contracts | Keep a shared deterministic calculation service and validate source rights for each operation. Add lease fencing and idempotent recovery to the existing PostgreSQL job model as needed. Validate authorized US access before India. Seek approval for reduced coverage only if evidence requires it. |
| M6 · Streaming and file policy | The M0B candidate proxy documents a 60-second streaming function limit, below the TRD's proposed 90-second overall AI budget. Validate the chosen route and use bounded streaming with persisted status and reconnect if needed. Keep sensitive file processing and native grounding disabled until privacy, rights, free limits and the release approach are approved. |

**Local closure verification.** Re-ran frontend lint, formatting, TypeScript, four Vitest tests and the production build. Re-ran backend Ruff lint and formatting, mypy, uv lock validation and six pytest tests, including PostgreSQL integration. A fresh isolated PostgreSQL cluster passed pre-migration liveness/readiness, upgrade, head and drift verification, repeat upgrade and migrated readiness. Two Chromium smoke tests passed against production Next.js, FastAPI and that database. The scratch cluster was stopped and removed. npm and pip-audit returned zero known V2 advisories. The Actions workflow was parsed as YAML locally. The redacted scan and file eligibility check found no current credential leaks, actual dotenv files, backups, bytecode or generated build/test files in the V2 working-tree candidate. The separate historical scan previously reported three V1 findings. Hosted CI, hosting, production SSE and historical remediation remain unverified. The clean installs recorded above remain applicable because the manifests and locks did not change in closure.

**Local baseline.** Commit `a2d3da6885301b0a0f2291fc11431d1720756f97` records M0–M1A on `dev`, directly after the preserved V1 anchor. The staged whitespace check, redacted Gitleaks scan and 52-file index review passed. Only the safe environment examples were included. The local working tree was clean after the commit. Remote refs and hosted environments were untouched.

## M1B visual foundation and Stitch

The owner approved the neutral surfaces, teal brand accent, typographic FinFetch wordmark, Geist Sans, light/dark/system themes and responsive navigation approach. [System Design §4.3](FinFetch_V2_System_Design.md#43-m1b-visual-foundation-and-component-tokens) records the exact palette and remaining design tokens, with distinct market movement colors and labeled state patterns.

| Stitch pass | Scope and approval |
| --- | --- |
| 1 · Shared visual foundation | Owner-approved. Reviewed the Light Reference Sheet, Dark Reference Sheet, Compact Phone Specimen (390 px), and Compact Tablet Specimen (768 px). [FinFetch Stitch project](https://stitch.google.com/projects/9844957081966446609) |
| 2 · Application shells | Owner-approved. Reviewed all six HTML exports for 1440 px desktop, 768 px tablet and 390 px phone in light and dark. [FinFetch Stitch project](https://stitch.google.com/projects/9844957081966446609) |

**Implementation.** The desktop sidebar, tablet drawer and phone header share the approved semantic tokens and self-hosted Geist. Search stays visible. Native dialogs provide keyboard dismissal and focus return. System follows the device, and explicit Light/Dark choices persist locally. Home retains the M1A health check and recovery action. Shared states cover loading, unavailable, denied and 404.

The public shell exposes Home and labels Explore and News unavailable. Direct requests for Watchlists, Library and FinFetch AI show an access-denied state and a sign-in availability message. The signed-in shell accepts an account from its caller and is verified with a test fixture. It has no active session source until M1C. The Search scaffold preserves and clears input and displays service availability. Live search data, authentication, and feature interactions in the specimens remain phase-gated.

**Design verification.** The four pass 1 exports show theme controls, focus examples and table containers with labeled synthetic data. The screener, export, alert and save examples remain component specimens. Across 94 token comparisons, tested text pairs reached at least 5.48:1 and tested control outline and focus pairs reached at least 3.17:1. [WCAG 2.2](https://www.w3.org/TR/WCAG22/)

**Local verification.** The production Next.js build, TypeScript, ESLint and Prettier passed. Five Vitest cases passed, including signed-in navigation rendered with a fixture. Ten Chromium cases passed against the production frontend and FastAPI backed by isolated PostgreSQL. They covered light and dark at 320, 390, 768 and 1440 px, System mode, preference persistence and first paint, menu and Search keyboard focus and dismissal, restoration of Search input, the skip link, public access-denied pages, HTTP 404 and the M1A readiness/retry contract. Axe reported zero violations in the scanned states. Desktop and phone screenshots were visually reviewed in both palettes. Chromium confirmed Geist supplied the rupee, dollar and minus glyphs. Alembic reported no drift against the isolated database. The redacted source scan and npm advisory audit reported no findings for this change.

The Playwright-managed server wrapper hung during teardown in the Windows sandbox. The same suite exited successfully with directly managed loopback servers, and that scratch PostgreSQL instance stopped cleanly. The earlier disposable database processes were stopped afterward. Hosted CI, screen-reader testing and authentication integration were outside this local verification.

**Owner decision.** The M1B implementation and verification are accepted. The owner authorized the local M1B commit and the start of M1C with an account design review before affected UI work. Integration verification remains M1D.

**Local M1B commit.** `5fd9e5e5758942f14135962bf0c770a05792e9cc` on `dev`. Commit review reran the production build, TypeScript, lint, formatting, and all five unit cases. The updated npm audit, staged whitespace check and redacted working-tree and index scans passed. The previously accepted 10-case browser evidence applies to the identical application code. The commit was clean before M1C documentation work.

## M1C authentication and account design

**Dependencies.** Extend the existing FastAPI modular monolith with an identity module and incremental Alembic migrations on fresh PostgreSQL. Reuse the same-origin API rewrite, problem responses and M1B shell. Plan for an audited Argon2id library, an established OIDC verifier, and promotion of the existing HTTPX development dependency only when provider transport needs it. Start local tests with isolated mail and OAuth fixtures. No provider setup or new runtime dependency was added during design.

| Stitch pass | Scope |
| --- | --- |
| 1 · Account access and recovery | Owner-approved. Reviewed all four Account Access & Recovery HTML exports for desktop (1440 px) and phone (390 px) in Light and Dark. Exports include the approved 23 color roles and Geist, sign-in and registration examples, generic account and recovery feedback, email verification/resend, reset, expiry, and provider failure references. Desktop sheets annotate tablet and 320 px reflow. [FinFetch Stitch project](https://stitch.google.com/projects/9844957081966446609) |
| 2 · Account management | Owner-approved, including the targeted Pass 1 additions. Reviewed the four Account Management HTML exports at 1440 px and 390 px in Light and Dark, alongside the four Pass 1 exports. The companion specimens cover the email-only recovery request, separate link-open verification, fresh-link and Google return actions, and compact registration and new-password forms. The account sheets cover the menu, welcome, settings, sign-out, security, active sessions, and deletion. Specific loading, provider and deletion states are represented by compact specimens or annotations. [FinFetch Stitch project](https://stitch.google.com/projects/9844957081966446609) |

| Pass 1 review finding | Design handoff |
| --- | --- |
| The standalone forgot-password request form is missing. Desktop shows a new-password form and a generic acknowledgement. Phone shows the acknowledgement but omits the reset form and the Create account entry and form. | Add the email-only request form and responsive specimens for registration and reset using the approved card. Keep the generic acknowledgement and explicit retry on service-wide outage. |
| The inbox reminder places Verify email beside Resend. The Google return and linking fallback, and some invalid-link recovery actions, appear as annotations. | Show inbox/reminder with Resend and a separate link-open confirmation with Verify email. Use the shared card to show a fresh-link action for invalid or expired links and a safe return-to-sign-in state for a Google cancellation or collision. |
| The desktop Back to public Explore link targets a gated destination. Password rules and cooldown durations appear as fixed values. The Google specimen uses an inline redraw with FinFetch styling. | Use Home unless the original destination is permitted and available. Derive password guidance and timers from the eventual server policy. Use the official Google button assets or approved treatment when configured. Keep provider states disabled until live verification. [Google button guidelines](https://developers.google.com/identity/branding-guidelines) |

Static review confirms the layout and token references and identifies the missing variants above. Browser reflow, keyboard, autofill, screen-reader behavior, and provider behavior remain implementation checks.

**Design defaults for review.** A limited unverified session may complete verification, resend or sign out. Verified sessions and ownership are required for private research and AI. Recommend fresh sign-in after reset and atomic revocation of existing sessions and outstanding reset tokens. Use generic responses for public recovery/resend and a reusable safe next step for registration conflicts. Email links open a confirmation or reset form. Consume tokens only on the explicit protected action so a mail scanner's GET cannot use the link. Use bounded post-commit email with rate-limited resend. Keep raw tokens out of logs, persistent jobs and client storage. Keep one-time OAuth state, PKCE and nonce checks and exact same-origin callback binding. Key Google identity by issuer and subject. Require explicit authenticated linking for email collisions and independent email proof when Google is not authoritative. Preserve only an allowlisted local return destination. [System Design §§6.2 and 7](FinFetch_V2_System_Design.md#7-identity-authorization-and-account-flows-m1c)

| Live provider | Verified documentation and outstanding project checks |
| --- | --- |
| Resend transactional email | The published free quota is 100 sends per day and 3,000 transactional emails per month. Sending to ordinary third-party recipients requires a verified owned sender domain or subdomain and DNS control. The shared test sender is limited to the account holder for real inbox delivery. Before enabling, confirm an already-owned domain, publish and verify SPF/DKIM, use a domain-scoped sending key in runtime secrets, keep tracking and paid overages off, and test that verification/reset messages arrive and links work in authorized inboxes. Confirm quota and sender status in the actual account. [Pricing](https://resend.com/pricing) · [Domain requirements](https://resend.com/docs/dashboard/domains/introduction) · [Testing restriction](https://resend.com/docs/api-reference/errors) |
| Google web OAuth / OIDC | Use an owner-controlled Web application client, exact same-origin callback such as `http://127.0.0.1:3000/api/v1/auth/google/callback` for the approved loopback setup, and a separately agreed HTTPS callback for hosted use. Keep the client secret server-side. Scope to `openid email profile` and avoid offline access. Google's Testing exception for the basic scopes differs from public production branding. Confirm the actual project audience, consent details, approved domains and branding verification requirements before external use. A production homepage and privacy link must meet Google's requirements. Verify a real callback, denial, safe account linking and cookie behavior before enabling. [Web OAuth](https://developers.google.com/identity/protocols/oauth2/web-server) · [OIDC](https://developers.google.com/identity/openid-connect/openid-connect) · [Audience](https://support.google.com/cloud/answer/15549945) · [Branding](https://support.google.com/cloud/answer/15549049) · [Homepage requirements](https://support.google.com/cloud/answer/13807376) |

**Release verification to schedule.** Session fixation, expiry and revocation, cross-account access, Origin and CSRF checks, token scope/expiry/single use, enumeration-safe responses, quota and throttle behavior, OAuth callback and linking failures, no-store responses and sign-out data cleanup. Provider documentation was reviewed. Neither live account was configured, no external emails were sent, and no OAuth flow was started. Real mail, OAuth, hosted CI and the earlier V1, market-data and AI blockers remain open.

### M1C local implementation

- Email/password registration, limited unverified sign-in, explicit verification and resend, password recovery, first-visit welcome, and sign-out use the approved compact forms and shell. Recovery responds generically, and resetting a password requires fresh sign-in. Account settings support name, theme, the stored alert-email preference, password change, explicit linking of a synthetic Google identity, session revocation and sign-out everywhere.
- Alembic revision `0002_identity` adds account, identity, session, token and rate-limit records. Passwords use Argon2id. Opaque session and account-token digests stay server-side. Browser mutations check same-origin and session-bound CSRF, private actions require a verified session and ownership, and verification/reset links expire and are consumed once. Deletion requires confirmation and reauthentication, revokes sessions immediately, and queues cleanup. A purge worker and verification of final cleanup remain open.
- The in-memory mail and Google simulations are off by default and confined to local or test loopback configuration, using synthetic `@example.test` accounts. Live integrations remain disabled. No Google or Resend credential was needed and no requests were sent to either provider. Optional watchlist setup, alert delivery, telemetry and market features stay unavailable. Session rows show last activity and identify the current session without collecting precise locations.
- The implementation uses a 15-character password minimum and a 256-character input bound. Verification links last 24 hours, reset links 30 minutes, and sessions have 7-day idle and 30-day absolute expiry. The local Google action is identified as a fixture. The live button and provider handling remain gated.

**Local verification.** Upgraded isolated PostgreSQL from `0001_foundation` to `0002_identity` and ran `alembic check` with no drift. All 15 pytest cases passed, covering fixture isolation, HTTPS cookie flags, password rotation and recovery, CSRF and origin checks, session ownership and expiry, rate limits, token purpose/replay, OAuth state and explicit linking, and reauthenticated deletion. Ruff, mypy, and the 66-package uv lock check passed. npm and pip-audit reported no known advisories. The redacted source scan found no secrets. The backend suite emitted the existing Starlette TestClient/HTTPX deprecation warning.

The production build and TypeScript, ESLint and Prettier checks passed. All five Vitest cases and all 15 Chromium cases passed against the production frontend and isolated PostgreSQL. Browser coverage includes registration, email verification and recovery, Google fixture sign-in and deletion reauthentication, settings, keyboard focus and dialogs, plus the M1A/M1B regressions. Checked Light and Dark at representative 320, 390, 768 and 1440 px layouts. Axe reported zero violations in the scanned states. Hosted CI, manual screen-reader coverage and live provider checks remain open. The isolated database stopped cleanly, and an index and artifact review found no staged files or generated artifacts eligible for Git.

**Local M1C commit.** `6b78746b5421b0e93a66838cce4aa2a42f39e3eb`. The pre-commit review reran 15 PostgreSQL-backed pytest cases and checked migration drift, the 34 staged paths, whitespace and redacted staged and working-tree secret scans. The accepted M1C browser run applies to the committed application code. The working tree was clean before M1D.

## M1D integration verification

- Account responses now have explicit Pydantic/OpenAPI shapes and Zod validation in the frontend. Account context and active sessions use TanStack Query with abortable requests, browser-only memory, session-scoped cache keys and sign-out invalidation across tabs. API errors carry the existing request ID and a bounded retry delay. Sensitive browser routes use no-store and no-referrer. Frame and object restrictions apply globally.
- The bounded purge command processes due account deletion jobs in the existing PostgreSQL queue. It locks jobs with `SKIP LOCKED`, requires a matching tombstoned account, deletes owned account, session, identity and token rows with the job in one transaction, and rejects jobs targeting active accounts. An interrupted transaction leaves its jobs retryable. Staging scheduling, backup retention, and purge of future file or feature artifacts remain separate. [Local operation](../README.md#account-cleanup)
- The changes reuse the approved account design. No additional Stitch pass was needed.

**Verified locally.** The production Next.js build and TypeScript, ESLint, Prettier, Ruff and mypy checks passed. All 17 pytest, 8 Vitest and 16 Chromium cases passed against isolated PostgreSQL. The browser suite checked both themes, 320–1440 px layouts, keyboard and dialog behavior, cross-tab sign-out, no-store and frame headers, and M1A–M1C regressions. Axe reported zero violations in the scanned states. The purge test covered locked jobs, active-account protection, owned-row cleanup and isolation from unrelated jobs. The CLI drained two test deletions, then returned zero on repeat. Alembic reported no drift. npm audit, pip-audit, the redacted source scan, and a local GitHub Actions YAML parse passed. The isolated database stopped cleanly. The existing Starlette TestClient deprecation warning remains. Manual screen-reader coverage, actual hosted CI, and provider verification remain open.

### Provider setup requiring owner action

| Provider | What the owner supplies after approval |
| --- | --- |
| Resend Free | Confirm an already-owned sending subdomain, such as `auth.<owned-domain>`, and an authorized test inbox. In Resend Domains add the subdomain and publish the exact records shown in the dashboard. Expect a DKIM TXT record at the provided selector and SPF TXT and MX records at the return-path host. Preserve existing mail records and avoid duplicate SPF records on the same host. Check alignment with the domain's DMARC policy. Once Verified, choose a From address on the subdomain and create a domain-scoped **Sending access** key. Keep open/click tracking and paid overages disabled. The published free quota is 100 per day and 3,000 per month. The shared sender supports owner-only real delivery, so it does not establish general delivery. [Domains](https://resend.com/docs/dashboard/domains/introduction) · [Return-path DNS](https://resend.com/changelog/custom-return-path) · [Restricted keys](https://resend.com/changelog/new-api-key-permissions) · [Pricing](https://resend.com/pricing) · [Test restrictions](https://resend.com/docs/api-reference/errors) |
| Google OAuth | Confirm an owner-controlled Google Cloud project and the exact browser origin for the intended pilot. In Google Auth Platform complete Branding, set the desired Audience, and create a **Web application** client. Register `<approved-origin>/api/v1/auth/google/callback` exactly. The local callback can use `http://127.0.0.1:3000/api/v1/auth/google/callback`; use HTTPS and a separate client for hosted staging. Use `openid email profile` only. Provide the OAuth client ID, place the client secret in the backend secret store, and identify authorized pilot Google accounts. Google documents an exception to ordinary Testing restrictions for basic identity scopes. Public branding, authorized domain and privacy-page checks still apply. [Web OAuth](https://developers.google.com/identity/protocols/oauth2/web-server) · [Audience](https://support.google.com/cloud/answer/15549945) · [Branding](https://support.google.com/cloud/answer/15549049) |

For handoff, confirm the From address, OAuth client ID, intended origin, and DNS/client setup. If Google requires domain ownership verification, use the record supplied through Search Console for the approved domain. Keep the Resend sending key and Google client secret in an approved backend runtime secret store or ignored local configuration. Proposed setting names for the live adapters are `FINFETCH_RESEND_API_KEY`, `FINFETCH_EMAIL_FROM`, `FINFETCH_GOOGLE_CLIENT_ID`, and `FINFETCH_GOOGLE_CLIENT_SECRET`. The live transport and browser callback are activation work. The current application consumes fixture settings only. If no already-owned sender domain is available, keep the general-delivery gate closed and use an owner-only test inbox for any separately approved provider smoke test.

**Live activation gate.** Review the real transports with owner authorization. For email, require ownership proof before activating a registration password selected before verification, preserve generic recovery responses through delivery failures, and test mailbox delivery, expiry and single use. For Google, verify the exact callback, state/PKCE/nonce, token signature and claims, explicit linking, independent proof where Google is not authoritative, and secure cookies through the actual proxy. Leave fixture endpoints disabled on any hosted origin. Real credentials, inbox delivery and OAuth assertions have not been verified. [Google identity claims](https://developers.google.com/identity/openid-connect/openid-connect)

### Free staging and hosted CI proposal

Use existing repo CI before a staging pilot. The current workflow runs on standard GitHub-hosted Ubuntu with disposable PostgreSQL, pinned toolchain and locked dependencies. Grant read-only repository permissions, use fixture-only tests, and keep provider and staging credentials out of CI. Hosted execution needs explicit approval to publish the reviewed branch and confirmation that repository Actions are enabled. GitHub documents free standard runners for public repositories and plan allowances for private repositories. [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions)

For a later small pilot, evaluate Netlify Free for Next.js, Render Free for one FastAPI web service, and Supabase Free for an isolated V2 PostgreSQL database. Netlify's credit-based Free plan has 300 monthly credits and pauses at exhaustion. Render's free web service can sleep after 15 idle minutes and uses ephemeral files. Supabase Free has 500 MB per project and inactivity pausing. Test TLS, migrations, session-mode pooling if IPv4 is needed, cookie and redirect behavior, no-store proxy responses, cold starts, and a manual bounded purge run. Avoid keepalive workarounds, always-on worker assumptions and paid add-ons. No staging resources were provisioned. [Netlify credits](https://docs.netlify.com/manage/accounts-and-billing/billing/billing-for-credit-based-plans/credit-based-pricing-plans/) · [Render limits](https://render.com/docs/free) · [Supabase Free](https://supabase.com/kb/faqs/platform/free-postgres-for-side-projects) · [Supabase connections](https://supabase.com/docs/guides/database/connecting-to-postgres)

**Next approval gate.** Review uncommitted M1D work. Separately approve any M1D commit, branch publication, staging provisioning and live credential use. Earlier V1, market data, AI and release blockers remain open. M2 requires explicit approval.

## Phase update format

After every implementation phase, update this file with the phase and date, authorization and source revision, completed work, approved design references where applicable, verification commands and outcomes, decisions, unresolved defects and the next review gate. Label local and hosted evidence. Link supporting evidence in the smallest useful form. Keep plans and status in this root `docs/`.
