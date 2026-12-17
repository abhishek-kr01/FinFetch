# FinFetch V2 — Implementation Roadmap & Development Plan

> Markdown edition of the existing Word document. Page references refer to the original Word edition; requirements and scope are unchanged.

Financial research made simple.

A practical, milestone-by-milestone plan for rebuilding FinFetch from its existing V1 codebase into a simple, reliable financial research application. This document converts the approved product and technical baselines into development work, verification evidence and owner approval gates.

| **Document control**   | **Details**                                                                                                       |
|------------------------|-------------------------------------------------------------------------------------------------------------------|
| Version / status       | 1.0 • Approved delivery baseline with owner gates                                                               |
| Date                   | 10 December 2026                                                                                                  |
| Repository             | github.com/abhishek-kr01/FinFetch                                                                                 |
| Source of truth        | FinFetch_V2_PRD.md + FinFetch_V2_TRD.md; subsequent approved free-only, India/US and adaptive price decisions |
| Execution              | Solo development with Codex; Google Stitch designs when needed                                                    |
| Release sequence       | M0–M8; no fixed calendar or delivery estimate                                                                     |
| Current checkpoint     | See [PROJECT_STATUS.md](PROJECT_STATUS.md) for phase status, evidence and the next approval gate. |

### Delivery principles

- Powerful engineering, minimal interface, clear user actions.

- Free APIs and authorized free data sources only. No paid fallback or automatic upgrade.

- Validate US integration first, then India; enable only authorized, verified coverage.

- No RAG, embeddings, vector infrastructure, portfolios or wallets in V2.

- Keep V1 recoverable; make small, tested changes with explicit approval at milestone gates.

This roadmap is a plan, not implementation evidence. Provider permissions, hosting and quotas remain subject to validation. V2 uses fresh PostgreSQL without V1 application data.

## 01 / DELIVERY MAP — Sequence and scope

One shared implementation path; every milestone must leave the repository in a verifiable state.

| **Milestone / pages** | **Outcome**                                        | **Depends on**          |
|-----------------------|----------------------------------------------------|-------------------------|
| M0 • 4–5              | Security audit, feasibility and owner decisions    | Approved PRD/TRD        |
| M1 • 6                | Working application foundation and auth            | M0 foundation approval  |
| M2 • 7                | Normalized financial data and calculation services | M1 + source gates       |
| M3 • 8                | Home, Explore, company research and charts         | M2 + approved designs   |
| M4 • 9                | Screener, comparison, watchlists, calculators      | M2–M3                   |
| M5 • 10               | News, reports, calendar and basic alerts           | M2, M4                  |
| M6 • 11               | Multimodal AI, tools, streaming and citations      | M1–M5 + AI privacy gate |
| M7 • 12               | Library, admin and lifecycle management            | M4–M6                   |
| M8 • 13               | Production verification and release                | M0–M7 acceptance        |

### Scope guardrails

Keep six primary user destinations: Home, Explore, Watchlists, News, Library and FinFetch AI. Comparison and screening live within Explore; calendars live within News; calculators/settings are secondary. Admin is separate. Never expose technical settings just to simplify implementation.

Target India and US listed equities. A market or dataset can be disabled behind backend capability flags; an unavailable required feature cannot silently disappear from the release. Obtain owner approval for the specific scope adjustment.

### Reading order

Page 3: development workflow. Pages 4–13: milestone work and gates. Page 14: common verification and handoff standards. Page 15: M0 kickoff prompt and tracking template.

Dependencies refer to accepted work, not merely code written. Synthetic fixtures can unblock local engineering; they do not establish public release readiness.

## 02 / EXECUTION MODEL — Development and design workflow

Work in small vertical slices. Avoid a large rewrite, a separate exhaustive UI specification or unnecessary tooling.

### Per-phase operating loop

**1. Inspect** Codex reads the PRD, TRD, System Design, roadmap and PROJECT_STATUS.md and inspects the existing implementation. Report the next approved phase, dependencies, blockers and proposed changes.

**2. Design only if needed** For new or significantly changed UI, Codex automatically writes a self-contained Stitch prompt for the current slice. Follow [System Design §4.2](FinFetch_V2_System_Design.md) for scope, states and accessibility. The owner generates and reviews designs. Independent backend or infrastructure work within the approved phase can proceed.

**3. Approve** Pause affected UI until the owner supplies approved Stitch designs. Inspect designs and available exports before implementation. Phase and scope changes require explicit approval.

**4. Implement** Make scoped changes with typed contracts, tests, migrations and configuration updates. Prefer a small, functioning slice over disconnected scaffolding.

**5. Verify** Run targeted tests, full relevant CI checks, builds, responsive/accessibility checks and data/security assertions. Record results, failures and limitations.

**6. Review and commit** Summarize diff, design adherence, acceptance evidence and remaining issues. Owner reviews; commit approved work and update project status. Proceed only after gate acceptance.

### Repository and release rules — proposed

- Inspect existing branch and working-tree state first; preserve uncommitted user work. Record remote refs and baseline commit. Preserve V1 with owner-approved tag/branch; do not rewrite history without approval.

- Use `dev` for V2 and `main` for stable implementation. Preserve the verified remote V1 commit as `v1.0.0` after security disposition and separate authorization. Reserve `v2.0.0` for the approved stable release. Use reviewed changes and required CI before merging. Keep production deployment manual.

- Commit only intended files. Keep secrets, local captures, private documents and real user fixtures out of Git. Use synthetic test data. Never push, merge or deploy without authorization for that action.

### Working documentation

Use the single repository-root `docs/` for the PRD, TRD, System Design, roadmap, M0A audit, M0B feasibility report and PROJECT_STATUS.md. Update PROJECT_STATUS.md after every phase with approved design references, decisions, evidence, blockers and next steps. Revise requirements only for an approved decision.

## M0 / AUDIT & FEASIBILITY • 1 OF 2 — Secure and preserve V1

First establish facts about the repository and remove immediate risk. Do not start V2 scaffolding in this phase.

### Entry conditions

Approved PRD/TRD; access to repository and local environment. Owner controls any provider accounts, secrets, branch/tag publication and destructive actions.

### M0A — Baseline and security audit

**M0A.1 Repository inventory** Record branch, commit, tags, status, deployment configuration, frontend/backend entry points, dependency files, environment variable names, data collections and API routes. Inspect CI, tests, documentation and existing builds.

**M0A.2 Preserve V1** Record the verified remote V1 commit, create and verify an encrypted local backup in an isolated environment, and record the V2 branch plan. A V1 tag or any deployment change requires separate approval.

**M0A.3 Credential remediation** Verify the previously reported hardcoded provider keys and JWT secret. Owner revokes or rotates exposed values and reviews provider access. Document confirmation and plan an approved remediation for unsafe defaults, sensitive logging, tracked bytecode, runtime configuration and secret scanning. Never copy old secrets into reports. Propose history cleanup only if necessary and approved.

**M0A.4 Legacy behavior** Reproduce install/build/tests if possible; map auth, chat, pricing, history, news and watchlist flows, including reported ownership/recovery/cache issues. Record severity, reproducibility, and whether V2 replaces or fixes each path.

**M0A.5 Migration decision** Record aggregate inventory and backup/restore evidence. Preserve the original MongoDB. Use fresh V2 PostgreSQL and migrate no V1 application data.

### Security gate

- No new public deployment using exposed keys or a known default signing secret. Rotation must be confirmed by owner or recorded as blocking; deleting a key from source is not sufficient.

- Baseline manifest and audit findings are reproducible. Existing deployments, user changes and history remain intact unless the owner explicitly approved changes.

- Known build failures are documented with logs and exact commands, not reported as passing.

Evidence: baseline SHA, branch/tag proposal, sanitized security report, test/build results, approved no-migration decision and outstanding security dispositions.

## M0 / AUDIT & FEASIBILITY • 2 OF 2 — Validate free data and AI

Prove representative data and legal/operational feasibility before committing to launch coverage.

### M0B — Dataset and provider prototype

**M0B.1 Rights register** For each dataset and provider record official terms URL/date, free quota, coverage, feed, delay, storage/cache and retention rights, public display, derived values, export, AI processing, attribution and decision. Unknown permission = denied for that usage.

**M0B.2 US then India samples** Evaluate SEC EDGAR and candidate free US price sources; then permitted Indian issuer/exchange data. Target at least five representative instruments per market where available, including incomplete data, splits and diverse sectors. Check historical candles, statements, identifiers, reports, events and news; no restricted scraping.

**M0B.3 Accuracy and freshness** Compare sample results with authorized reference evidence; test currency, units, timestamps, trading calendar, adjustments, missing dates and restatements. Measure actual credits, response latency, backfill size and refresh capacity. Record permitted live/delayed/EOD/stale states.

**M0B.4 AI and infrastructure** Test authorized synthetic/public content with free Gemini model: tool calling, structured output, file input, SSE, quota limits and safe failure. Review free-tier privacy terms before private uploads. Validate candidate hosting/DB/storage/email and durable job execution; no paid API workaround.

**M0B.5 Decide release envelope** Recommend enabled markets/datasets, supported time ranges, access policy, calculator subset, usage/retention limits, provider shortlist and deployment topology. If unresolved, propose explicitly labeled demo mode or narrower authorized release for approval.

### Exit gate and deliverables

- Provider validation report and reproducible sample scripts/fixtures (no restricted data committed); rights register separates development, public display and AI use.

- Owner approves M0A security disposition and M0B release envelope, or authorizes synthetic-only foundation work while blockers remain open.

- No paid subscriptions, unrestricted live-data claims or unapproved provider activation. Required unsupported PRD features must be explicitly re-scoped before public release.

Handoff: approved decisions, provider matrix, sample outcomes, unresolved blockers and precise M1A plan.

DELIVERY MILESTONE / M1

## Application foundation

A maintainable full-stack base, secure accounts and a consistent experience.

### Entry conditions

M0 foundation gate accepted; V1 protected; repository and migration strategy approved. Local synthetic development may continue with explicit approval even if public-data rights are unresolved.

### Implementation phases

**M1A • Scaffold and CI** Next.js App Router + strict TypeScript; FastAPI/Pydantic modular backend; uv/npm lockfiles; environment validation and /api/v1 health/readiness; same-origin gateway plan; PostgreSQL, SQLAlchemy async and Alembic. Build clean install, migration and dev startup scripts; initialize CI, Ruff, ESLint, type checks and secret scanning.

**M1B • Design system and shells** Establish approved tokens, typography, light/dark/system themes, buttons/forms/tables, dialogs, focus, loading and errors. Build desktop/mobile navigation, global search entry, public/protected shells and accessible 404/error pages. Avoid placeholder links pretending to work.

**M1C • Account lifecycle** Opaque hashed server-side sessions and secure cookies; Argon2id, registration/login/logout, email verification, recovery, Google OAuth, account settings, sessions/revocation and deletion lifecycle foundation. Use local email fixture and safe redirects; add CSRF, rate limits and ownership middleware.

**M1D • Integration baseline** Contract-generated types or validated DTOs, TanStack Query, error envelope, correlation IDs, no-store private data, test factories and environment separation. Keep admin role provision secure and non-public.

### Design and integration

M1B Stitch covers shared shells and components across desktop, tablet and mobile, in light, dark and system modes, and their applicable interaction states. M1C separately covers account flows and their validation, recovery and error states. M1D verifies the integration baseline as planned. Owner approves the affected designs before UI implementation.

### Exit criteria — required evidence

- Fresh install, clean migration, repeat startup and production build pass; CI evidence recorded.

- Auth lifecycle and negative tests pass, including session expiry/revocation, CSRF, account isolation and safe redirect. External OAuth and account-email delivery are required for release. Record them as pending until genuinely verified on approved free services.

- Navigation works on phone/tablet/desktop; keyboard and axe checks pass for implemented screens; no secrets/client exposure.

Handoff: Foundation commit, migration evidence, design approval and M2 contract plan.

DELIVERY MILESTONE / M2

## Financial data engine

One reliable data layer serves UI, research tools and later AI.

### Entry conditions

M1 accepted; dataset-specific rights, sample fixtures and supported market configuration available. Unapproved providers remain disabled.

### Implementation phases

**M2A • Identity and rights** Create markets, exchanges, issuers, instruments, symbol history, providers/datasets/rights and capability flags. Handle ticker ambiguity, currency, timezone and calendars. Build rights checks before ingestion, display, export or AI usage.

**M2B • Adapters and jobs** Implement authorized US source first and India adapter only where validated; synthetic adapter for tests. Shared async HTTP client, schema validation, timeouts, quotas, retries/backoff, leases, idempotent jobs, backfill and incremental sync. Use PostgreSQL-backed jobs; no Redis or WebSocket prerequisite.

**M2C • Normalization and storage** Store quotes, candles, filings, facts, corporate actions, metrics and source/retrieval timestamps. Map annual/quarterly/TTM periods; handle restatements, adjusted series, splits, units and non-trading days. Validate completeness and maintain provenance.

**M2D • Calculation and read APIs** Version ratio formulas, deterministic return and indicator calculations, decimal precision, denominator/insufficient-history rules, snapshots and cached read services. Prefer fresh compatible authorized prices; delayed/EOD/stale fallback or unavailable. Add pagination and capability metadata.

### Design and integration

No separate public UI design needed. Use internal API fixtures and job diagnostics; prepare exact data contracts for M3. Source activation requires permission evidence, not just an API key.

### Exit criteria — required evidence

- Golden calculation fixtures, provider contract tests, uniqueness, job crash/retry, quota and outage tests pass. No mixed-feed or fabricated values.

- Authorized sample ingestion and source traceability verified; unavailable fields return null/status, not zero. Market coverage and price freshness are accurately labeled.

- Feature flags block unauthorized display/export/AI and data retention follows recorded rights.

Handoff: Adapter tests, schema migrations, formula catalog, supported dataset matrix and sample API responses.

DELIVERY MILESTONE / M3

## Core research experience

Make finding and understanding a company the easiest thing in FinFetch.

### Entry conditions

M2 data contracts, fixtures and approved launch capability matrix available; M1 shells established.

### Implementation phases

**M3A • Home** Implement concise overview: market selector/status, authorized indices, covered-universe movers, sector summary and recent news preview when supported. Keep one clear research action; show data as-of, not invented market-wide rankings.

**M3B • Explore and global search** Company name/symbol search, exchange/country identification, filter by market/sector, pagination, search suggestions and recent views. Resolve duplicate tickers; distinguish unsupported instrument, empty search and provider failure.

**M3C • Company research** Overview with business description, price, key metrics and primary chart. Financials, Analysis, News/Reports as deeper sections; annual/quarterly/TTM when valid, valuation/growth/health/dividends, actions and ownership only if authorized. Plain-language definitions and source links.

**M3D • Charts** Line/candlestick OHLCV, supported ranges, zoom/pan/crosshair, volume, SMA/EMA, RSI/MACD/Bollinger where sufficient data. Corporate-action markers; accessible text summary; lazy load advanced indicators. Do not offer intraday ranges unsupported by the feed.

### Design and integration

Stitch: Home, Explore, search results and company detail with tabs, chart controls, partial/stale/unavailable states. Show essentials before advanced stats; approve desktop/mobile and theme behavior. Reserve contextual Ask AI entry for M6, or hide until enabled.

### Exit criteria — required evidence

- First-time user can search and open a covered company; exact ticker/exchange/currency and source timestamp visible.

- Financials and chart values match verified M2 fixtures; supported ranges behave correctly, missing values are explicit.

- No horizontal page overflow; chart keyboard/text alternatives, theme contrast, loading/empty/error states and responsive checks pass.

- Complete the mandatory data-readiness review before M3 closure. Record feature and market capabilities as synthetic only, authorized real for an explicit use, or unavailable. Verify source rights, accuracy, coverage, timing, deployment access and failure behavior before enabling any real-data capability. Keep unqualified data disabled and obtain separate owner approval for a narrower public release or public demo. [M3 data-readiness review](PROJECT_STATUS.md#m3-data-readiness-review)

Handoff: Core journey E2E results, approved design references, screenshot evidence and source/metric checks.

DELIVERY MILESTONE / M4

## Research tools

Practical discovery and personal watchlists without portfolio complexity.

### Entry conditions

M2 financial snapshots and M3 core navigation accepted; auth and owned-object contracts available.

### Implementation phases

**M4A • Screener** Allowlisted filters, comparison operators, sort, cursor paging and deterministic SQL. Default simple filters; reveal advanced valuation, profitability, growth, dividend, technical and performance options as available. Customize useful columns; save filter specs, export only if rights allow.

**M4B • Company comparison** Compare 2–5 instruments across selected metrics and periods, aligned currency/units where valid; display warnings and unavailable values rather than invalid conversions. Chart normalized performance with disclosed basis. Save comparison spec; contextual entry from company/Explore.

**M4C • Watchlists** Multiple owned lists, add/remove instruments, reorder and rename, notes, displayed metrics and delete confirmation. Unique membership and idempotent mutations; list-level context for later AI, no holdings, positions or transaction fields.

**M4D • Calculators** Implement compound interest, CAGR, SIP and basic investment return. Add XIRR only after validation. Additional valuation/scenario tools require approval. Validate assumptions and precision; disclose XIRR no/multiple-root cases and DCF limitations. Shared deterministic backend functions for M6.

### Design and integration

Stitch: Explore filter drawer, screener table, comparison, watchlist flows and calculator layouts. Keep advanced controls collapsible; clear active filters and obvious save/add actions.

### Exit criteria — required evidence

- Screener output matches known predicate fixtures; injection attempts and unsupported operators rejected. Comparison handles incompatible periods and missing data.

- Watchlists persist and remain private; duplicate membership and cross-user access denied; add/remove journey works on mobile.

- Calculator outputs match reference examples; invalid inputs produce actionable errors; export gated by rights.

Handoff: Research tool contracts, saved-spec schemas, calculation tests and E2E evidence.

DELIVERY MILESTONE / M5

## News, documents and alerts

Relevant information without a separate destination for every dataset.

### Entry conditions

M2 authorized feeds and event capabilities available; M4 watchlists and account preferences accepted.

### Implementation phases

**M5A • News ingestion** Implement permitted RSS/API/issuer sources. Canonical URLs, issuer/sector tags, publication time, deduplication and freshness. Store/display only permitted fields; link to originals. Filter by market, company and owned watchlist; bookmarks use shared save contracts.

**M5B • Reports and events** Ingest permitted filings, annual/quarterly reports, investor presentations and event metadata. Show source, period, event date precision and status; preview/download only when permitted. Integrate earnings, dividends, corporate actions and market holidays in News. Use official economic sources if validated.

**M5C • Basic alerts** Implement price threshold/movement and supported event rules, in-app notifications, email preferences and eligible delivery. Evaluate on new authorized data, not stale/demo data presented as real. Define crossing semantics, re-arm behavior, idempotent delivery, retries and cancellation.

**M5D • Failure handling** Monitor ingestion and delivery jobs, quotas, missing feeds, invalid dates and duplicate messages. Preserve original timestamps. Do not promise instant alerts on delayed/EOD feeds. Disable unsupported rules with an explanation.

### Design and integration

Stitch: News with Reports/Events, article/report detail or preview, watchlist feed, alert creation, inbox, loading and unavailable states. Keep alerts accessible from relevant company/watchlist actions.

### Exit criteria — required evidence

- News and reports respect excerpt/download rights; filters and deduplication pass deterministic tests; source links and dates are accurate.

- Alert fixtures verify threshold crossing, deduplicated notifications, stale-source suppression and user preferences; actual delivery verified or marked blocked.

- Watchlist feed is isolated and events show correct market timezone; retries and failures observable.

Handoff: Feed rights evidence, event/alert tests, job health and user notification verification.

DELIVERY MILESTONE / M6

## FinFetch AI — without RAG

Contextual, multimodal research using verified tools and direct document processing.

### Entry conditions

M1–M5 services accepted; free Gemini tool/file capabilities and data-processing terms verified for intended usage. Private upload capability disabled until privacy approval.

### Implementation phases

**M6A • Conversation and orchestration** Owned chats/messages, bounded history/summary, context labels, edit/resubmit/regenerate lineage, streaming SSE, cancel/retry and persisted terminal status. Enforce request, token, tool and concurrency budgets; use configurable native Gemini SDK, no agent framework.

**M6B • Financial tools** Read-only allowlisted functions for quotes, financials, ratios, compare, screen, watchlists, reports/news/events and calculators. Validate arguments, IDs, rights and ownership server-side. Contextual Ask AI actions across relevant pages; permitted web grounding distinct from internal evidence.

**M6C • File attachments** Upload PDF/CSV/XLSX/images/text/DOCX only when validated; private object storage, signature/size/page checks, safe parsing, quarantine and deletion. Direct multimodal input or bounded extracted text; spreadsheet calculations via deterministic services. Multiple attachments within approved limits; safe URLs and native references. No embeddings, RAG or vector indexes.

**M6D • Response and evaluation** Structured text, validated tables/charts, source IDs and verifiable page/section citations; related questions and starter prompts, copy/save/export with rights. Detect unsupported data, refuse invented values, isolate untrusted content, cap tool loops and sanitize logs.

### Design and integration

Stitch: AI workspace, history, composer, attachments/context chips, file processing and limits, streaming/stop/retry, citations and responsive chart/table results. No portfolio context or advanced model controls.

### Exit criteria — required evidence

- Eval suite covers exact facts, missing data, ambiguous companies, multi-turn follow-ups, citations, spreadsheet math, PDF/image analysis and permission denial.

- Cross-user chat/file access, malicious prompt/URL/file, cancellation, quota and provider failure tests pass; unsupported uploads clearly disabled.

- Numbers are sourced from validated tools or documented file calculations, not model guesses; suggested questions are relevant.

Handoff: AI evaluation report, sample authorized chat/attachment flows, usage metrics and approved privacy limits.

DELIVERY MILESTONE / M7

## Library and administration

Finish reusable research and essential internal operational controls.

### Entry conditions

M4 saved objects, M5 content/alerts and M6 conversations/files available with ownership and deletion contracts.

### Implementation phases

**M7A • Research library** Owned saved screeners, comparisons, news, reports, notes, AI responses and chats as applicable. Use Watchlists for saving companies under the current product scope. Group and filter by type, search metadata/ordinary text, rename/remove/reuse. Ensure linked unavailable or revoked content has a clear state.

**M7B • File lifecycle** Conversation-only vs library scope, secure download/preview, retention and storage quotas, safe reuse across chats, reference-aware deletion and cleanup. Complete account deletion workflow for owned items and stored files; document backup retention limitations.

**M7C • Internal admin** Separate protected workspace: users/status, market and dataset enablement subject to reviewed rights, ingestion/job attempts, data freshness, provider quotas, AI usage, storage, feedback and errors. Sanitized audit logs; no private chat content or credentials exposed by default.

**M7D • Operational recovery** Idempotent retry controls with role checks, provider suspension, audit evidence, quota overrides within approved free limits, health checks and cleanup scheduling. Add runbook for provider outage, failed jobs, disabled capabilities and account/file deletion.

### Design and integration

Stitch: Library collection/filter views, saved item and file actions; internal admin only as needed, functional rather than decorative. Avoid exposing system controls to normal users.

### Exit criteria — required evidence

- Library save/reuse/delete and metadata search pass; authorization verified on every referenced file and item.

- Account/file lifecycle and cleanup tested, including deletion from active storage and retention exceptions; no semantic index exists.

- Admin access denied to ordinary users; job retry, rights toggles and quota controls audited; no sensitive log or content leakage.

Handoff: Library E2E suite, retention tests, admin permission matrix and operational runbook.

DELIVERY MILESTONE / M8

## Production readiness and release

Ship only verified, authorized and usable functionality. No surprise production changes.

### Entry conditions

M0–M7 accepted; outstanding required features and source rights resolved or explicitly re-scoped by owner; deployment topology approved.

### Implementation phases

**M8A • Full verification** Trace PRD MUST requirements to test evidence; run lint/type/build, unit/integration, API/provider contracts, AI evaluation and critical Playwright journeys. Test responsive themes, accessibility, keyboard and chart summaries. Run secret/dependency/security scans and resolve blocking issues.

**M8B • Operational rehearsal** Apply migrations in staging/test, verify backup/restore and rollback, same-origin cookies/SSE, storage privacy, scheduled jobs and email. Test quota exhaustion, data outage, stale states, invalid documents and cancellation. Measure proposed usability and performance targets on representative environments.

**M8C • Release scope and documentation** Confirm enabled markets, datasets, public display/AI rights, free limits, actual freshness, feature restrictions, privacy/retention and disclosures. Update README, setup/env docs, screenshots from verified build, known limitations and release notes. Distinguish synthetic demo from authorized real data.

**M8D • Authorized release** Review clean release diff and CI; owner approves merge/deployment. Deploy approved commit, smoke-test public/private flows, compare deployed SHA and health, create `v2.0.0` and publish only after successful verification and explicit approval. Roll back on critical regression; preserve V1.

### Design and integration

Polish existing approved screens only. No redesign or feature expansion in the release milestone. Confirm phone/tablet/desktop layouts, empty/error states and accessibility with actual data availability.

### Exit criteria — required evidence

- No unresolved critical/high-risk security or accuracy defects; all required acceptance tests pass or explicit approved scope exceptions are recorded.

- Public price claims, data rights, private AI terms, quota/hosting feasibility, backup/restore and deployment evidence verified. Unvalidated capability remains disabled.

- Owner signs off release scope and deployment; CI, commit, smoke tests, limitations and rollback evidence documented.

Handoff: Release checklist, verification report, deployed SHA/tag if authorized, final documentation and future backlog.

## 03 / QUALITY & CONTROL — Common definition of done

Every phase is complete only when the implementation and its evidence are both ready for review.

| **Gate**             | **Minimum verification**                                                                                                               |
|----------------------|----------------------------------------------------------------------------------------------------------------------------------------|
| Functionality        | Acceptance criteria mapped to PRD/TRD; normal, invalid, empty, loading, partial, stale and error states as applicable.                 |
| Engineering          | Focused unit/integration tests; strict frontend types, Python checks, lint, build, migration and relevant CI. No hidden failing tests. |
| Security             | Ownership/role checks, rate limits, validation, CSRF, secret scan, safe file/URL handling and no private data leakage.                 |
| Financial integrity  | Golden calculations, currency/period, timestamp, feed scope, missing values, provenance and authorized use.                            |
| UX and accessibility | Approved designs, responsive views, keyboard focus, labels, contrast, reduced motion and accessible chart summaries.                   |
| Operations           | Timeouts, retry/idempotency, quota limits, safe logs, config and rollback notes; update relevant docs.                                 |
| Owner acceptance     | Review scope, actual diff, test evidence, blockers and decisions; approve before next milestone or release.                            |

### Evidence and issue severity

P0: exposed secrets, cross-user access, financial misrepresentation, unauthorized data use or destructive data loss. Stop affected work/release immediately. P1: broken critical journeys, major accuracy defects, unhandled provider or deployment failure. Fix before accepting affected milestone unless an explicitly safe scope reduction is approved. P2/P3: non-blocking defects and polish; record owner decision and follow-up.

### Change control

Do not add RAG, portfolios, wallet, paid APIs, new markets, streaming market infrastructure or unrelated features to a phase. For any required change, document user benefit, impact, cost/rights, risks, affected PRD/TRD requirements and decision. Approval must precede implementation. Numeric limits and performance targets from TRD are proposed until validated.

Release target examples from baselines: WCAG 2.2 AA, proposed p75 LCP ≤2.5 s on representative pages, and proposed ≥80% unaided completion of core research tasks. Measure and report actual results; do not assert compliance from automated checks alone.

## 04 / HANDOFF — Historical M0 kickoff and phase records

Use [PROJECT_STATUS.md](PROJECT_STATUS.md) for the current checkpoint. The kickoff instruction and checklist below are retained as M0 planning history.

### Copy-ready kickoff instruction

Read FinFetch_V2_PRD.md, FinFetch_V2_TRD.md and this implementation roadmap as the source of truth. Begin M0A only. Inspect the existing repository, working tree, branches, tags, deployments, configuration names, dependencies, API/routes and tests. Establish a sanitized baseline and reproduce existing issues where possible. Verify reported exposed credentials without printing them; identify actions I must take to revoke or rotate them. Recommend a V1 preservation strategy and a safe V2 development branch, but do not create/push tags, rewrite history, delete data, purchase services, deploy or start a rewrite without approval. Use only free authorized APIs/sources; RAG, portfolio and wallet are deferred. Report findings with severity, exact evidence, commands and results, proposed remediation, migration options and M0B feasibility plan. Stop at the review checkpoint. Do not proceed to M1 until I approve the M0 gate.

### M0 first review checklist

- PRD/TRD/roadmap available to Codex; actual repository and current branch confirmed.

- Baseline commit, existing V1 tag/release and working-tree changes recorded.

- Security findings and required owner actions separated from changes Codex can safely implement.

- Next phase includes free-source permissions, sample coverage for US then India, AI privacy and hosting checks.

- Owner approves the preservation and security disposition. The migration decision is fresh V2 data, with no V1 import.

### Status record template

| **Field**         | **Record at each phase**                                                 |
|-------------------|--------------------------------------------------------------------------|
| Milestone / phase | M0A, M0B, M1A …; status: pending / active / blocked / review / accepted  |
| Commit and scope  | Base SHA, approved changes, resulting SHA if committed                   |
| Evidence          | Commands, pass/fail counts, source checks, screenshots or test artifacts |
| Open items        | Severity, blocker, mitigation, owner decision and next action            |
| Approval          | Review date, accepted scope, exceptions and next authorized phase        |

Planning references: FinFetch_V2_PRD.md (18 sections); FinFetch_V2_TRD.md (21 sections); approved subsequent decisions on free-only sources, India/US target and adaptive freshness. This roadmap adds proposed execution phases, branch conventions and documentation names; no source or integration has been independently validated in this document.
