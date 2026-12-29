# FinFetch V2 — Technical Requirements Document

> Markdown edition of the existing Word document. Page references refer to the original Word edition; requirements and scope are unchanged.

### Financial research made simple.

Engineering specification for an intuitive, multi-market, AI-assisted financial research platform. Built for maintainability and zero paid data/API subscriptions.

| **Document control** | **Details**                                                                                |
|----------------------|--------------------------------------------------------------------------------------------|
| Version / status     | 2.0 • 10 December 2026 • Approved technical direction, with feasibility gates                      |
| Source of truth      | Approved FinFetch V2 PRD (19 pages) + subsequent approved market and free-source decisions |
| Repository           | github.com/abhishek-kr01/FinFetch                                                          |
| Target readers       | Product owner, implementation agent, engineering, QA and design                            |
| Scope                | India + US target coverage; research, watchlists, news, library and multimodal AI          |
| Hard boundaries      | Free APIs/sources only; no RAG, embeddings, portfolio, wallet, trading or billing          |
| Release condition    | Verified data rights and technical feasibility; no unsupported live-price promise          |

### How to use this TRD

MUST identifies a release requirement. SHOULD denotes an enhancement contingent on feasibility. OPEN identifies a decision or gate. DEFER denotes explicitly excluded scope. Numeric settings are proposed initial defaults unless identified as approved; change them through documented review. The TRD is a design and acceptance specification, not evidence that the repository or provider integrations have been implemented.

### Engineering principle

One modular backend, one primary relational database, one worker process when needed, a simple responsive web application, and a small number of authorized sources. Complexity is hidden from users, not multiplied across infrastructure.

## 01 — Contents & traceability

| **Section / page** | **Coverage**                                 |
|--------------------|----------------------------------------------|
| 01 / 2             | Contents & traceability                      |
| 02 / 3             | Decisions and scope control                  |
| 03 / 4             | Architecture and deployment topology         |
| 04 / 5             | Technology stack and repository              |
| 05 / 6             | Frontend and experience contracts            |
| 06 / 7             | API standards and contracts                  |
| 07 / 8             | Identity, authorization and sessions         |
| 08 / 9             | Database model: market and financial data    |
| 09 / 10            | Database model: user, AI and operations      |
| 10 / 11            | Data providers and permission gates          |
| 11 / 12            | Ingestion, freshness and job execution       |
| 12 / 13            | Financial normalization and calculations     |
| 13 / 14            | Research services and endpoint catalog       |
| 14 / 15            | Watchlists, news, alerts and library         |
| 15 / 16            | AI orchestration and tool contracts          |
| 16 / 17            | Multimodal files and streaming responses     |
| 17 / 18            | Security, privacy and abuse prevention       |
| 18 / 19            | Infrastructure, observability and operations |
| 19 / 20            | Verification strategy and quality targets    |
| 20 / 21            | Implementation milestones and release gates  |
| 21 / 22            | Open decisions, risks and reference register |

PRD traceability: AUTH/HOME/EXP → §§5–7, 13; CO/CMP/SCR/charts → §§8, 12–13; WL/NEWS/EVT/alerts/calculators/LIB → §§12–14; AI/FILE → §§15–17; DATA/FEAS → §§8, 10–12; ADM/SEC/NFR → §§7, 17–20. The PRD remains the functional baseline except for the explicitly superseded decisions in §2.

## 02 — Decisions & scope control

| **Area**                       | **Decision and status**                                                                                                                              |
|--------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------|
| Approved product scope         | Six destinations: Home, Explore, Watchlists, News, Library, FinFetch AI. Settings and calculators secondary; admin private.                          |
| Approved markets               | India + US are V2 targets (NSE/BSE; NYSE/NASDAQ). US technical integration first, India second. Activate only validated coverage.                    |
| Approved cost constraint       | No paid API or data subscriptions in V2. No automatic paid fallback; reassess later only with owner approval.                                        |
| Approved freshness strategy    | Use freshest authorized free data: real-time if feasible, then delayed, latest completed session, permitted stale data, or unavailable.              |
| Approved exclusions            | RAG, managed semantic search, embeddings, vector stores, portfolio, wallet, holdings, transactions, trading and autonomous agents deferred/excluded. |
| Approved technical direction | Next.js/TypeScript + Python/FastAPI + PostgreSQL; REST; native Gemini tools; private object storage; SQL-backed jobs.                                |
| Open decisions                 | Data provider rights/coverage, hosting, actual quota/retention limits, OAuth/email setup, provider privacy, exact release feature availability.      |

### Scope resolution and precedence

The later approved market and zero-paid-API decisions are reflected in the PRD and supersede the original US-first/EOD candidate and any earlier paid-provider proposal. US-first means implementation order, not product restriction. Real-time is best-effort, not mandatory. Provider-independent schema supports other markets later without exposing unverified countries in V2.

**TR-SCP-01** No extra feature may enter the release solely because the architecture supports it. A missing licensed dataset must result in a documented limitation or approved scope change, not fabricated data or forbidden scraping.

**TR-SCP-02** Development and demo modes must be visibly differentiated from authorized production data. A synthetic quote must never be presented as a real quote for a listed issuer.

## 03 — Architecture & deployment topology

### Logical system

```text
Browser → same-origin HTTPS gateway → Next.js UI
└→ /api/v1 → FastAPI modular backend
├→ PostgreSQL
├→ private object storage
├→ authorized market / filing / news APIs
└→ Gemini / permitted search tools
Worker (same Python codebase) → PostgreSQL job queue → providers
```

A modular monolith owns all business logic; frontend renders typed contracts. A worker shares backend domain code and the database, not a separate independently versioned service. Use the same origin for browser APIs to avoid cross-origin cookie complexity. A platform proxy or Next.js rewrite must preserve streaming, cookie headers and request limits; verify this on chosen hosting.

| **Boundary** | **Responsibility**                                                                                           |
|--------------|--------------------------------------------------------------------------------------------------------------|
| Presentation | Next.js routes, accessible components, client state, server data queries, chart rendering. No provider keys. |
| Application  | FastAPI routers, auth dependencies, request orchestration, services, response DTOs.                          |
| Domain       | Instrument identity, financial definitions, screening, alert rules, AI tools and ownership policies.         |
| Persistence  | SQLAlchemy repositories, transactions, Alembic migrations, object metadata and storage access.               |
| Integrations | Provider adapters, Gemini adapter, email, safe URL fetcher and document parsers.                             |
| Worker       | Durable schedules, leases, ingestion, file processing, alert delivery and cleanup.                           |

**TR-ARC-01** Routes do not directly call external providers; application services use repositories and authorized adapters. AI tools call the same application services as REST routes.

**TR-ARC-02** Do not introduce Redis, WebSocket infrastructure, microservices, Kafka, Kubernetes or vector infrastructure as prerequisites. SSE is used only for AI streaming.

**TR-ARC-03** Use feature flags for each market, dataset and AI attachment capability. Enforce them server-side; UI derives capability state from backend.

## 04 — Technology stack & repository

| **Layer**    | **Proposed stack**                                                                                                                                   |
|--------------|------------------------------------------------------------------------------------------------------------------------------------------------------|
| Frontend     | Next.js App Router, TypeScript strict, Tailwind CSS, shadcn/ui, TanStack Query/Table, React Hook Form + Zod.                                         |
| Charts       | Lightweight Charts for OHLCV; Recharts or native accessible summaries for comparison charts. Verify attribution/license.                             |
| Backend      | Python, FastAPI, Pydantic, SQLAlchemy async, asyncpg, Alembic, HTTPX async; uv lockfile.                                                             |
| Calculations | Decimal for financial amounts, NumPy/Pandas for time-series analytics as justified; explicit rounding policy.                                        |
| Documents    | Private S3-compatible object storage (R2 candidate); PDF parser selected with compatible license; openpyxl, python-docx, safe text/image processing. |
| AI           | Google GenAI SDK, configurable supported Gemini model, native function calling, structured responses, SSE; no orchestration framework required.      |
| Quality      | Pytest, Ruff, type checking, Vitest, Playwright, axe, ESLint, Gitleaks, dependency auditing, GitHub Actions.                                         |

### Repository layout (proposed)

```text
FinFetch/
frontend/ app/, components/, features/, lib/api/, tests/
backend/ finfetch/ (api/, settings.py, db.py, http.py, main.py in M1A)
migrations/, tests/, pyproject.toml, uv.lock
docs/ PRD, TRD, System Design, roadmap, feasibility and project status
.github/workflows/ .env.example README.md
```

Preserve V1 at the verified remote baseline, with the tag `v1.0.0` pending security disposition and separate approval. Develop V2 on `dev` in the same repository, use `main` for stable work, and reserve `v2.0.0` for the approved stable release. V2 starts with fresh PostgreSQL. No V1 users, conversations, watchlists, market caches or other application data migrate. Keep the original MongoDB isolated and verify an encrypted backup. Follow PROJECT_STATUS.md for actual ref and protection state. History rewriting requires explicit approval.

**TR-DEV-01** Pin package/runtime versions after compatibility checks; use lockfiles, reproducible install commands, generated OpenAPI types or contract tests, and environment-specific configuration. Do not commit secrets or real private fixtures.

## 05 — Frontend & experience contracts

| **Route family**  | **Screen / behavior**                                                                                          |
|-------------------|----------------------------------------------------------------------------------------------------------------|
| /                 | Home or public landing depending on access policy; search, market status, movers, concise news, quick actions. |
| /explore          | Markets, Companies, Screener; simple default filters; comparison contextual.                                   |
| /companies/\[id\] | Overview, Financials, Analysis, News/Reports; chart; save, compare, Ask AI.                                    |
| /compare          | 2–5 instruments; compatible metrics, period/currency warnings; save.                                           |
| /watchlists       | List selector, members, notes, alerts and contextual AI.                                                       |
| /news             | News, reports and events within a single destination.                                                          |
| /library          | Saved objects, files, research notes, prior chat access.                                                       |
| /ai/\[id\]        | Conversation, attachments, streaming, citations and related questions.                                         |
| /settings; /admin | Account/theme/privacy; separate authorized internal administration.                                            |

### State and component rules

TanStack Query manages server data using stable keys (market, instrument, period, filters, user scope). Keep UI state local; URL encodes shareable search, tabs and filters without private data. Invalidate relevant queries after mutations; clear private query cache at sign-out. Do not hold access tokens in localStorage. Theme preference may be stored locally.

**TR-UI-01** Use light/dark/system design tokens, accessible chart summaries and keyboard controls. Show price freshness, currency, exchange, missing values and disclosure inline; avoid dense dashboards and unnecessary badges.

**TR-UI-02** Every feature has loading, empty, partial, denied, unavailable and retry states as relevant. Disable unsupported date ranges and alerts with a reason. Maintain screen-reader announcements for AI completion without reading every token.

**TR-UI-03** Apply the [System Design §4.2 workflow](FinFetch_V2_System_Design.md). Codex automatically produces a focused Stitch prompt when the approved phase needs new or substantially changed UI. The owner supplies approved designs before implementation. Route proposals preserve the six approved destinations.

## 06 — API standards & contracts

Use versioned JSON REST under /api/v1. Generate OpenAPI from Pydantic and test frontend compatibility. GET is side-effect-free from the user perspective; ingestion on cache miss is deduplicated and quota-controlled. All timestamps are ISO 8601 UTC; trading date is exchange-local YYYY-MM-DD. Money and precise numeric values serialize as decimal strings; null is distinct from zero.

| **Convention**  | **Contract**                                                                                                                                                     |
|-----------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Identity        | Opaque UUID for internal resource IDs; instrument IDs stable across ticker changes.                                                                              |
| Pagination      | Cursor + limit (default 25, max 100 proposed); deterministic sort with ID tie-break. Return next_cursor.                                                         |
| Errors          | Problem-style JSON: code, message, request_id, field_errors (optional), retry_after (optional). No stack traces.                                                 |
| HTTP            | 200/201/204 success; 400 malformed; 401 unauthenticated; 403 unauthorized; 404 missing/hidden; 409 conflict; 422 invalid; 429 quota; 503 dependency unavailable. |
| Mutation safety | Idempotency key for retriable create/send actions; scope to user and operation. Use unique constraints and transactions.                                         |
| Caching         | Public GET cache only where permitted; private endpoints no-store. ETag/conditional GET where helpful. No shared private responses.                              |

### Example quote contract (synthetic values)

```json
{
  "instrument_id": "<uuid>",
  "price": "182.45",
  "currency": "USD",
  "source_id": "demo",
  "feed_scope": "synthetic",
  "as_of": "2026-12-09T21:00:00Z",
  "retrieved_at": "2026-12-09T21:10:00Z",
  "freshness": "eod",
  "trading_date": "2026-12-09",
  "delay_seconds": null,
  "is_demo": true,
  "availability": "available"
}
```

Production freshness values: live, delayed, eod, stale, unavailable; live requires confirmed feed and current timestamp. Source and feed scope distinguish exchange-only vs consolidated data. Stale data includes prior freshness and explicit reason. Unavailable returns null price and a reason, not 0.

**TR-API-01** Validate all request fields and filter operators; apply authentication, dataset capabilities and ownership before domain access. Structured errors remain readable to a non-expert.

## 07 — Identity, authorization & sessions

| **Endpoint (relative to /api/v1)**            | **Behavior**                                                                                                                        |
|-----------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------|
| POST /auth/register; /auth/login              | Normalize email, validate password, hash using Argon2id or reviewed equivalent, generic auth failure, issue opaque session cookie.  |
| POST /auth/logout; /auth/logout-all           | Revoke session(s); expire cookie; clear client private caches.                                                                      |
| POST /auth/verify; /auth/resend-verification  | Single-use expiring token; rate limit; prevent email enumeration.                                                                   |
| POST /auth/forgot; /auth/reset                | Generic acknowledgement; email token stored hashed; revoke sessions on reset.                                                       |
| GET /auth/google/start; /auth/google/callback | OAuth authorization code + PKCE/state/nonce as applicable; verify issuer/audience; safe linking; no automatic unsafe email linking. |
| GET/PATCH /me; DELETE /me                     | Profile/preferences, reauthentication for sensitive changes, deletion workflow.                                                     |
| GET /me/sessions; DELETE /me/sessions/{id}    | List and revoke owned sessions.                                                                                                     |

### Session and access model

Store a hash of a cryptographically random opaque session token in PostgreSQL. Cookie: HttpOnly, Secure in HTTPS, SameSite=Lax, Path=/, no Domain (use \_\_Host- prefix in production). Proposed session lifetime 7 days idle / 30 days absolute; rotate on login and privilege change. Verify Origin and CSRF token on unsafe cookie-authenticated requests. OAuth redirect handling and development cookie exceptions require tests.

Guests may browse only datasets allowed for public display; sign-in required for saved data, watchlists, alerts, chat and uploads. User roles: USER and ADMIN. Admin access is separately assigned, never self-service; require strong authentication (MFA preferred, validate before launch). All private DB queries constrain owner_id; ownership is never inferred from a client-provided role or ID.

**TR-AUTH-01** Password reset and verification tokens are random, hashed, scoped, single-use and time-limited (proposed 30 min reset, 24 h verification). Use transactional token consumption; prevent races and brute force.

**TR-AUTH-02** Email/password, verified Google OAuth, email verification and recovery are release scope. Verify real account-email delivery on an approved free path before release. Session, CSRF, OAuth, enumeration, credential stuffing and IDOR tests are release gates. No legacy JWT fallback secrets.

## 08 — Database: financial data model

PostgreSQL is the canonical store. Use UUID PKs, foreign keys, UTC timestamptz, numeric precision chosen after range tests, check constraints, explicit nulls and reversible Alembic migrations. Monetary values use numeric (candidate 28,8), ratios use precision appropriate to formulas; do not use float for monetary persistence.

| **Entity**                     | **Key columns / constraints**                                                                                                                            |
|--------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------|
| markets, exchanges             | country, currency, MIC/code, timezone, calendar_id; unique exchange code; active capability.                                                             |
| issuers                        | id, legal name, country, industry/sector; external issuer IDs in issuer_identifiers (namespace, value unique).                                           |
| instruments                    | issuer_id, exchange_id, type, currency, status; symbols in instrument_symbols with valid_from/to; unique active exchange + symbol.                       |
| providers, datasets, rights    | provider key, dataset capability, feed scope, status, terms evidence/version; usage permissions and retention rules.                                     |
| quotes                         | instrument_id, dataset_id, as_of, retrieved_at, price, currency, feed scope, status; unique instrument + dataset + as_of.                                |
| candles                        | instrument_id, dataset_id, interval, start_at, trading_date, adjustment, OHLCV; unique identity + interval + start + adjustment; checks high/low/volume. |
| filings, financial_facts       | issuer_id, source filing ID, form, published_at, period; fact concept, units, start/end, value, revision, dimensional context and source reference.      |
| metric_snapshots               | instrument/issuer, metric code, period, as_of, formula_version, value, input lineage, status; unique snapshot definition.                                |
| corporate_actions              | instrument, type, ex_date, effective_date, ratio/amount, currency, source event ID; unique source key.                                                   |
| news, news_instruments, events | canonical URL/source ID, dates, allowed excerpt, tags; join table; event date precision/status/source.                                                   |

**TR-DB-01** Index candles by instrument/interval/start descending; financial facts by issuer/concept/period/publication; metrics by code/as_of; ticker aliases by normalized symbol. Keep raw inputs only when licensed; otherwise preserve permitted source IDs and evidence.

**TR-DB-02** Use as-of publication timestamps and revision history; avoid overwriting historical restatements. Cross-listings share issuer facts but not price series. Do not merge incompatible venues or adjustment types.

## 09 — Database: user, AI & operations

| **Entity**                         | **Key columns / constraints**                                                                                                 |
|------------------------------------|-------------------------------------------------------------------------------------------------------------------------------|
| users, identities, sessions        | Unique normalized email and provider/subject pair, role/status, unique session digest, expiry/revocation and owner index. |
| account_tokens, preferences        | Purpose/hash/expiry/consumed_at; user theme, locale, notifications; unique user preference row.                               |
| watchlists, watchlist_items        | owner_id, name; membership unique list + instrument; note and sort; cascade only owned child items.                           |
| alerts, notifications              | owner, instrument/event rule, threshold, enabled, last evaluated, last triggered; unique rule event delivery key; read_at.    |
| saved_items, research_notes        | owner, kind, validated target ID or versioned filter/comparison JSON, title, timestamps; unique bookmark where applicable.    |
| files                              | owner, storage key unique, mime, size, digest, status, scope, retention deadline; no public URL; library flag.                |
| conversations, messages            | owner, title, context summary, timestamps; message role, parent_id, content, status, model, token usage, request_id; lineage. |
| message_attachments, citations     | message, owned file or allowed reference, context kind; citation source ID/page/span/timestamp; verify ownership on reuse.    |
| ai_runs, tool_runs, usage_counters | owner, run state, durations, safe error code, token/tool count; unique idempotency key; sanitized metadata, not raw prompts.  |
| jobs, job_attempts, audit_events   | job type, key, state, run_at, lease_until, attempts, payload schema version; audit actor/action/target/time; no secrets.      |

No portfolios, transaction ledgers, wallet balances, vector fields or embeddings in V2. A private note may contain text, but ordinary text search is not an AI retrieval pipeline. Saved comparisons and screeners store query definitions, not unlicensed copies of financial data.

**TR-DB-03** Ownership checks use indexed owner_id and parent membership. Prefer composite ownership constraints for nested objects where practical; test cross-user insert/read/update/delete and attachment reuse. RLS may add defense in depth later; application authorization is mandatory.

**TR-DB-04** Delete private data via transactional tombstone and cleanup jobs; revoke access immediately, purge objects and provider artifacts per retention policy. Backup retention is disclosed.

## 10 — Data providers & permission gates

The provider list is a candidate register from prior feasibility research, not a verified production license. Free tier access, public redistribution, AI use and retention are separate rights. No paid plans, unauthorized endpoints, bypassing blocks or scraping restricted price sites.

| **Dataset**             | **Free candidate / release rule**                                                                                                |
|-------------------------|----------------------------------------------------------------------------------------------------------------------------------|
| US fundamentals/filings | SEC EDGAR official JSON, XBRL and filings; verify access policy, issuer/filing coverage, reuse of third-party content.           |
| US quotes/candles       | Alpaca, Twelve Data, Finnhub, Massive free tiers for evaluation only where permitted; public display and AI rights unresolved.   |
| US historical           | HF Data Library / IEX-derived data candidate; confirm underlying terms, attribution, history and feed scope.                     |
| India fundamentals      | Permitted issuer filings/reports and official authorized datasets; assess XBRL/format mapping and coverage.                      |
| India prices            | NSE/BSE or authorized free source only; no broker-private feeds or restricted scraping for public use. Unresolved.               |
| News/events/economy     | Permitted RSS, government/central bank data (FRED candidate), issuer calendars; verify per-series rights and source timing.      |
| AI                      | Gemini free tier only if use case and privacy terms permit. No sensitive user uploads to unsuitable terms; disable if necessary. |

### Permission registry and activation

Record source URL, reviewed date, owner, plan, permitted markets/endpoints, quota/credits, timestamp/delay, coverage, retention, attribution, internal testing, public display, private display, caching, derived metrics, exports and AI processing (including provider transfer). Each permission is ALLOWED, DENIED or UNKNOWN; UNKNOWN fails closed. Record written evidence, expiry and review trigger. API responses and tools check dataset rights; no automatic fallback to an unapproved source.

**TR-RGT-01** M0 must validate representative samples (at least 5 instruments per target market where available), historical series, financial facts, rights and budget. If India or US coverage fails, document exact unsupported functions and seek scope approval before launch.

**TR-RGT-02** Separate demo/synthetic fixtures from real financial series. Demonstration mode is not proof of production readiness; never fill missing real values with synthetic numbers.

## 11 — Ingestion, freshness & durable jobs

### Provider contract and selection

Adapters expose capabilities: instruments, quote, candles, fundamentals, filings, corporate_actions, news and events. Each returns normalized values plus raw-source reference, source timestamp, retrieval time, feed scope, rights ID and availability. Use HTTPX async, bounded concurrency, timeouts, provider quota tracking and safe redacted logs.

resolve(dataset, instrument, requested_freshness):\
verify rights + coverage + quota\
read permitted fresh cache; return if compatible\
primary → validate → persist if permitted\
authorized secondary → validate same semantics\
permitted last-known data → mark stale; else unavailable

| **Dataset**      | **Proposed refresh / behavior**                                                                                                                         |
|------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------|
| Quotes           | Shared periodic EOD baseline; on-demand recent price only if authorized and quota allows. Prefer freshest compatible feed; no mandatory live streaming. |
| Historical       | Initial authorized backfill; incremental trading-day updates; gaps detected and repaired within quotas.                                                 |
| Filings/facts    | Daily checks and source publication-driven ingestion; calculate new metrics on revision.                                                                |
| News/events      | 30 min / daily respectively, adjusted by free limits and feed freshness.                                                                                |
| Alerts           | Evaluate on successful data/event update; never trigger on demo/stale data unless explicitly labeled and intended.                                      |
| Calendar/profile | Trading calendar updates and weekly metadata checks; market holidays and DST aware.                                                                     |

Use a small authorized test universe first (target 100 US securities for capacity estimates, not a fixed product limit); expand India and US coverage by measured completeness and available quota. Example: 100 symbols × 1 EOD refresh = 100 single-symbol requests per session; 5-minute polling over 390 minutes = 7,800 requests, excluding backfills and other endpoints. Reserve a configurable quota buffer (proposed 20%); batch only when the provider permits it.

PostgreSQL queue: schedule unique (job type, dataset, target, window), atomically lease with FOR UPDATE SKIP LOCKED, record attempt, renew lease for long work, recover expired jobs, idempotent upserts, retry transient faults with jitter and Retry-After, stop on permanent/rights errors. Cap attempts (proposed 5); failed jobs visible for controlled replay. Never run repeated scheduler jobs per web replica.

**TR-JOB-01** Use per-provider budgets and reserve capacity for retries. Backfill pauses before quota exhaustion. Adaptive freshness is metadata-driven; do not label a polling quote “live” unless its actual source and age justify that label.

## 12 — Financial normalization & calculations

Build deterministic, versioned calculation functions with explicit input lineage and missing/invalid status. Use exchange trading dates, report currency, fiscal period, units, splits and reporting revisions. TTM flows sum four compatible standalone quarters; do not sum cumulative year-to-date statements. Balance sheets are point-in-time, not summed.

| **Metric**        | **Definition / guardrail**                                                                                                                                               |
|-------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Price change      | (latest − prior comparable close) / prior close × 100. Use consistent feed, currency, adjustments and session; denominator \> 0.                                         |
| Returns / CAGR    | Price return P1/P0 − 1; total return only with appropriate dividend adjustment. CAGR (end/start)^(1/years) − 1, positive endpoints.                                      |
| Valuation         | P/E price/EPS TTM; P/B market cap/equity; P/S market cap/revenue TTM; EV/EBITDA with documented EV components. Nonpositive denominators not meaningful where applicable. |
| Profitability     | Margins = applicable profit/revenue; ROE/ROA use average compatible equity/assets; ROIC = NOPAT / average invested capital, document definitions.                        |
| Growth / leverage | YoY compare equivalent fiscal periods; negative bases flagged; debt/equity, current ratio and interest coverage with explicit components.                                |
| Dividend yield    | Trailing eligible cash dividends / comparable price; adjust per share for splits. Payout = dividends / earnings where meaningful.                                        |
| Technical         | SMA/EMA, RSI (Wilder), MACD, Bollinger Bands; define windows and warmup; use consistent adjusted series. Insufficient data → null.                                       |
| Calculators       | Compound interest, CAGR, SIP and basic investment return. XIRR is conditional on validation of dated cash flows, including no solution and multiple roots. Scenario analysis and DCF require separate approval.                 |

**TR-FIN-01** Round only for presentation; keep currency and unit visible. No conversion without authorized timestamped FX; compare normalized percentage returns or original currencies with warning. Distinguish accounting differences, sector-specific definitions and restatements.

**TR-FIN-02** Golden tests cover splits, dividend adjustments, missing quarters, negative earnings, zero denominators, leap years, DST, delisted instruments and outliers. Formula version changes require metric re-computation and regression review.

## 13 — Research services & endpoint catalog

| **Service / endpoints (GET unless noted)** | **Implementation contract**                                                                                     |
|--------------------------------------------|-----------------------------------------------------------------------------------------------------------------|
| GET /capabilities; /markets                | Enabled markets, feed scope, features, available intervals, timestamp and reason for disabled items.            |
| /home; /markets/{id}/overview              | Indices, movers, sectors, news; rank over explicitly labeled covered universe only. Partial results allowed.    |
| /instruments?q=; /instruments/{id}         | Search normalized name/symbol/alias, exchange and sector; cursor paging; resolve ambiguities explicitly.        |
| /instruments/{id}/quote; /candles          | Authorized series, range/interval validation, provenance, adjusted status and gaps; limit points for rendering. |
| /companies/{id}/financials; /metrics       | Period/type/currency/unit and source; annual, quarterly, valid TTM; metric definitions and availability.        |
| /companies/{id}/actions; /reports; /news   | Corporate action, authorized report and news links, issuer mapping, period and event status.                    |
| POST /research/compare                     | 2–5 instrument IDs, period, requested metrics; align common periods, warnings and comparable series.            |
| POST /research/screen                      | Allowlisted filters/ops/sorts and paging; parameterized SQL, null policy, as-of and universe metadata.          |
| POST /calculators/{kind}                   | Validated input/assumptions, deterministic result and error/status; never invoke arbitrary code.                |
| GET /metrics/definitions                   | Versioned metric definitions, units, meaning, limitations and source requirements.                              |

### Data contracts and query constraints

Screener uses a typed filter schema (field enum, op enum, bounded numeric/string value), capped count and query timeout. Example: market=US, filters=\[{field: revenue_growth_yoy, op: gte, value: "0.10"}\]; ratios use documented fraction units. AI proposes the same schema; user can review applied filters. Never accept model SQL.

Company comparison includes per-cell source, period and unavailable reason, not fake aligned fiscal years. Market charts do not request provider data on every interaction; load authorized series through the backend. Market ranking cannot imply complete NSE, BSE or US exchange coverage unless actually available.

**TR-RES-01** Core user flows remain simple: search → overview → details / compare / watchlist / Ask AI. Advanced filters and chart indicators are progressively disclosed.

## 14 — Watchlists, news, alerts & library

| **API family**                                         | **Behavior / integrity rule**                                                                                                           |
|--------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------|
| GET/POST /watchlists; PATCH/DELETE /watchlists/{id}    | Owned lists, name validation, limit, confirm delete; no holdings or position fields.                                                    |
| POST/DELETE /watchlists/{id}/items\[/{instrument_id}\] | Idempotent membership; PATCH item note/sort; owned watchlist context for AI.                                                            |
| GET /news; /reports; /events                           | Filter by supported market, issuer, date or owned watchlist. Canonical links and publication/confirmed status; permitted excerpts only. |
| GET/POST /alerts; PATCH/DELETE /alerts/{id}            | Basic price threshold, movement, earnings/dividend/filing events as supported. Validate authorized freshness; no portfolio alerts.      |
| GET /notifications; PATCH /notifications/{id}          | Owned inbox, read state; email preferences; idempotent delivery.                                                                        |
| GET/POST /library; PATCH/DELETE /library/{id}          | Owned saved screeners, comparisons, bookmarks, research notes, saved AI responses and files. Metadata/ordinary text search.             |
| GET/DELETE /files/{id}; GET /files/{id}/download       | Owned metadata and scoped download authorization; permission checked even for existing saved references.                                |
| POST /feedback                                         | Bounded text and category; sanitize before admin display; rate limit.                                                                   |

### Processing rules

News deduplicates by canonical URL/provider ID and normalized headline/date as a secondary signal, preserving attribution. Avoid full article republication or model processing without rights. Events include confirmed/estimated/cancelled status, exchange-local time and source. Alerts compare previous and current valid observations; deduplicate by rule and crossing/event key, apply cooldown and record last evaluation. Do not claim instant alerts on EOD feeds.

Library saves references or user-created content; exports respect original rights. For chat-only files, user must explicitly opt into Library reuse. Deleting a watchlist or file invalidates attached references gracefully; do not automatically remove independent saved research.

**TR-USER-01** Provide in-app alert delivery. Alert email is conditional on a free plan and verified sender. Account email verification and recovery follow TR-AUTH-02. Show clear limits and status; no push or advanced automation in V2.

## 15 — AI orchestration & tool contracts

Use a provider abstraction over the native Gemini SDK; select a supported free-tier model only after verifying capability, privacy and quotas. No RAG, vector search, embeddings or managed file-search. Financial facts come from read-only validated tools, not model recall. General educational explanations may use model knowledge but current claims require evidence.

### Request lifecycle

Authenticate → validate owned chat/context/attachments → reserve quota\
→ assemble recent turns + bounded summary + explicit references\
→ model call → validate requested tool → authorize and execute\
→ return typed evidence → bounded repeat → validate response\
→ stream/render safe content → persist status + usage + citations

| **Tool group** | **Allowlisted examples and output**                                                                                             |
|----------------|---------------------------------------------------------------------------------------------------------------------------------|
| Market         | search_instruments(query, market), get_quote(id), get_candles(id, range, interval): typed values, timestamp, feed, source IDs.  |
| Fundamentals   | get_financials(id, periods), get_metrics(id, codes), compare_companies(ids, metrics): values, units, periods, provenance.       |
| Discovery      | screen_stocks(filters, sort, limit): validated filter spec, bounded rows, missing fields, ranking universe.                     |
| Personal       | get_watchlist(id): owner enforced server-side, capped instruments, no cross-user references.                                    |
| Research       | get_reports(id), get_news(id), permitted web search: source URLs and dates, only allowed content; no hidden semantic retrieval. |
| Calculations   | calculate(kind, inputs): deterministic inputs/results/errors; no arbitrary SQL, shell or Python execution.                      |

**TR-AI-01** Proposed limits: 6 tool calls, 3 orchestration rounds, 90 s total, bounded context and token budget, 1 active run/user. Validate feasibility in M0/M6. Model cannot alter watchlists or settings; user performs actions through UI.

**TR-AI-02** Conversation context includes current company, period, chosen metric and explicit attachments. Ask clarification on ambiguous symbols. Refresh time-sensitive facts. Follow-up suggestions (3–4) reflect supported evidence, not advice. Summaries are navigation context, not authoritative market facts.

## 16 — Multimodal files & streaming responses

### Attachment pipeline (no RAG)

Upload → validate MIME signature and limits → private quarantine → scan/parse → ready or failed → direct model context / deterministic analysis → cleanup. PDF page mapping; CSV/XLSX parsed as data (no macro execution, no formula evaluation from uploads); PNG/JPG decoded and stripped of unnecessary metadata; TXT/DOCX extracted safely. Large files require explicit page/sheet selection or user narrowing; never silently truncate. No semantic indexing.

| **Endpoint / control**                                    | **Contract**                                                                                                                                              |
|-----------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------|
| POST /files; GET /files/{id}                              | Authenticated upload; candidate 10 MB/file, 3 files/message, 100 MB/user, 50 PDF pages/request. Validate limits against hosting/model; processing status. |
| POST /conversations; GET/PATCH/DELETE /conversations/{id} | Owned chat, title, bounded summary, history, deletion; message list paginated.                                                                            |
| POST /conversations/{id}/messages                         | Validated text, attachments, native company/watchlist/report/news references; creates user message and run with idempotency key.                          |
| GET /ai/runs/{id}/stream; POST /ai/runs/{id}/cancel       | Authenticated SSE; disconnect handling, explicit stop, terminal status and reconnect/read persisted result. Never duplicate runs on retry.                |
| POST /messages/{id}/regenerate; /edit                     | Create new message/run lineage; preserve original or chosen branch; ownership and quotas enforced.                                                        |

### Streaming and response representation

SSE events: run_started, text_delta, tool_status, citation, structured_block, suggestions, usage, completed, failed, cancelled. Server-generated event IDs and sequence; reconnect returns persisted state or safely resumes supported event buffer. Stream text as escaped Markdown; structured blocks validated as table, chart, metric or source card. No executable HTML/JS. Source IDs must resolve to tool evidence or verified file pages; otherwise mark uncertainty.

**TR-FILE-01** Document uploads and web grounding are in scope subject to validated free capabilities, privacy and usage rights. Private file analysis is allowed only when model terms permit; if free tier is unsuitable, disable sensitive uploads with clear notice or restrict to explicitly public, non-sensitive materials. No silent transfer to an alternative paid model. Proposed chat-only retention 7 days after last use, library until deletion; confirm policy and provider deletion capabilities.

## 17 — Security, privacy & abuse prevention

| **Threat / control**       | **Mandatory mitigation**                                                                                                                                                                   |
|----------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Legacy exposed secrets     | Revoke/rotate existing keys and signing secrets; inspect repository and history, audit access, scan with Gitleaks. Never print old credentials; history changes need approval.             |
| Auth and IDOR              | Secure opaque sessions, CSRF/Origin, rate limits, server ownership checks, admin separation; test negative cases.                                                                          |
| Injection and XSS          | Pydantic/Zod validation, parameterized SQL, escaped Markdown, CSP, frame protection, no unsafe HTML or model-executable output.                                                            |
| Upload attacks             | Allowlist formats, signature and archive expansion limits, quarantine, parser time/memory budgets; malware check or disable risky formats until validated. Reject encrypted/corrupt files. |
| SSRF / URL attachments     | Prefer known public source allowlist; HTTPS, resolve and reject private/link-local/metadata addresses, revalidate redirects/DNS, size/time limits, no credential forwarding.               |
| Prompt injection           | Treat documents/web text as data; allowlisted read-only tools, no system instruction override; enforce ownership, permissions and quotas outside model.                                    |
| Privacy                    | Minimize provider input; no raw prompts/files/credentials in routine logs; signed short-lived object access; deletion workflow and retention notice.                                       |
| Abuse and cost             | Per-IP and per-user throttles, upload/AI/job budgets, quota circuit breaker; no payment method or auto-upgrade for API use.                                                                |
| Regulatory and data rights | Research/education scope; review applicable market and privacy obligations. Disclaimer alone does not establish compliance.                                                                |

Admin audit tracks actor, action, target, time and reason; private chat/document contents not normally accessible. Account deletion immediately blocks access, revokes tokens, schedules purge of private data and artifacts, and records minimal audit evidence where required. Define backup retention and provider-side deletion disclosures before release.

**TR-SEC-01** Zero unresolved critical/high security defects at launch. Threat-model and test auth, SSRF, upload bombs, prompt injection, tool misuse, cross-user data access, stale rights and quota bypass. No secret exposure in client bundles or logs.

## 18 — Infrastructure & operations

### Environments and configuration

Local/dev/staging/production use isolated databases, storage prefixes, OAuth callbacks and API credentials where possible. Use managed free services only after verifying quotas, terms, sleeping behavior and worker/scheduling support. No automatic upgrade or paid fallback. If free hosting cannot sustain worker execution or SSE, use local/demo operation or approve scope adjustment; hosting selection remains OPEN.

Use the [environment variable checklist](../README.md#environment-variable-checklist) and linked templates for actual runtime names. The examples below describe design candidates.

| **Config group** | **Examples (names proposed, no values)**                                                                                   |
|------------------|----------------------------------------------------------------------------------------------------------------------------|
| App              | APP_ENV, APP_ORIGIN, DATABASE_URL, SESSION_SECRET (if needed for CSRF signing), ALLOWED_HOSTS                              |
| Data             | DATA_MODE, ENABLED_MARKETS, provider keys, DATA_QUOTA_LIMITS; provider rights stored as reviewed metadata.                 |
| AI               | GEMINI_API_KEY, AI_MODEL, AI_MAX_TOKENS, AI_DAILY_LIMIT, AI_ENABLED, AI_UPLOAD_ENABLED                                     |
| Files / email    | OBJECT_BUCKET, OBJECT_ENDPOINT, object keys, MAX_UPLOAD_BYTES, FILE_RETENTION_DAYS, RESEND_API_KEY, EMAIL_FROM             |
| Worker           | JOB_POLL_INTERVAL, JOB_LEASE_SECONDS, JOB_MAX_ATTEMPTS, JOB_ENABLED; protected worker/scheduler credentials if applicable. |

### Operational interfaces

GET /health/live checks process; /health/ready checks required database/migration readiness with bounded timeout, not every upstream API. Admin APIs expose sanitized job status, dataset freshness, rights state, quotas, AI/storage totals, user status, feedback and audited retry controls. Logs use request/run/job IDs, latency, status and safe error codes. Monitor quota exhaustion, failed jobs, stale feeds, AI errors, storage and backup age.

CI: lint/type check/test, migration upgrade, build, dependency/secret scan, critical E2E. Promote reviewed commits only. Back up before schema migrations; test restore and document RPO/RTO (proposed 24h/4h, subject to free hosting). Rollback app to prior compatible build; prefer forward-fix migrations, avoid destructive rollback without backups. Document incident, quota exhaustion and source-rights revocation runbooks.

**TR-OPS-01** No hidden paid infrastructure dependency. Record free plan limits and practical uptime constraints; keep feature disabled when a dependency is unavailable rather than misrepresenting functionality.

## 19 — Verification & quality targets

| **Test layer**             | **Required cases / evidence**                                                                                                                                  |
|----------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Unit                       | Financial formula golden cases, period normalization, freshness state, filters, rights decisions, session expiry, alert crossing, file limits.                 |
| Database integration       | Migration on clean database and upgrade, uniqueness/FKs, concurrency, ownership, job leasing/recovery, idempotency, deletion.                                  |
| Provider contract          | Fixture-based tests plus authorized live smoke checks; schema change, 429, timeout, missing values, incompatible feed and rights denied.                       |
| API contracts              | OpenAPI validation, pagination, precise serialization, all error states and authentication/authorization matrix.                                               |
| AI evaluation              | Company ambiguity, follow-up context, verified facts/citations, missing data, tool schema, prompt injection, private context, file pages, cancellation, quota. |
| E2E                        | Search → company → compare → watchlist; screener; news/report; alert; chat with attachment; save/reuse/delete; admin access denial.                            |
| Accessibility / responsive | Keyboard, focus, labels, chart text summary, contrast, reduced motion, phone/tablet/desktop; axe plus manual checks.                                           |
| Reliability / release      | Build, migrations, health, provider outage, backup/restore, quota, rollback and deployment smoke test.                                                         |

### Proposed measurable targets

PRD baseline: at least 80% unaided completion of four core tasks in representative usability tests; p75 LCP ≤ 2.5s on representative pages; 100% material financial figures traceable to source/timestamp in fixtures; no fabricated numbers/citations in critical AI golden tests; zero critical/high unresolved security defects. Additional technical targets: cached common GET p95 ≤ 500 ms in representative load test; no duplicate alert/job effects under retry; no private data leakage in negative tests. Measure, do not claim before testing.

**TR-QA-01** Use synthetic or authorized data in CI. Mock upstream APIs by default; free quota smoke runs are opt-in and do not expose credentials. Record expected vs actual outcomes, environment and known limitations in milestone reports.

## 20 — Milestones & release gates

| **Milestone (PRD aligned)** | **Implementation / exit evidence**                                                                                                                                                                                |
|-----------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| M0 Audit & feasibility      | Preserve V1, rotate secrets, inventory routes/data, verify source-rights register, prototype US then India samples; test free AI/model/file privacy and hosting. Approve launch coverage, limitations and budget. |
| M1 Foundation               | Scaffold monolith, DB/migrations, API contracts, auth/session, shared layout/theme, CI and health; tests and responsive designs approved.                                                                         |
| M2 Data engine              | Instrument IDs, adapters, jobs, permission gates, price freshness, financial normalization/calculations; golden fixtures and quota/failure tests.                                                                 |
| M3 Core research            | Home, Explore, company overview, financials/charts, unavailable states; data/source traceability and core journeys.                                                                                               |
| M4 Research tools           | Screeners, compare, watchlists and essential calculators; deterministic query/metric tests, save flows.                                                                                                           |
| M5 News & alerts            | Authorized feeds/reports/events and basic alerts; dedup, retry, freshness, in-app and eligible email.                                                                                                             |
| M6 AI                       | Chat, tools, contextual questions, direct uploads, structured output, citations, SSE and evaluation; no RAG or portfolio.                                                                                         |
| M7 Library & admin          | Saved research, reusable file scopes, delete/retention, operational views, audit and quota controls.                                                                                                              |
| M8 Release                  | Full acceptance, rights approval, accessibility/usability, security scan, performance, restore/rollback, deployment and release notes.                                                                            |

### Milestone workflow

Before coding each milestone: review PRD/TRD and current repo, identify missing decisions, propose bounded plan and acceptance tests. If screens are needed, generate focused Stitch prompts and approve designs before implementing. After implementation: verify automated/manual tests, document changes and open risks, review diff, commit only approved scope. No production deploy without release approval.

**TR-REL-01** M0 rights and data quality are blocking for public real-data features, not for synthetic local work. Any disabled MUST feature requires explicit PRD revision or release scope acceptance. Maintain test evidence and a release checklist; no claims of live data without proof.

## 21 — Open decisions, risks & references

| **Risk / open decision**            | **Resolution / owner gate**                                                                                                                           |
|-------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------|
| No authorized free real-time feeds  | M0: verify public display, storage, AI and derived-use rights per market. Fall back only to authorized delayed/EOD/stale data; otherwise unavailable. |
| India coverage incomplete           | M0: map issuer and exchange sources; prototype. Launch only validated markets/features with owner approval; retain multi-market schema.               |
| Free AI privacy/quota               | M0/M6: confirm model support, free-tier terms and private file handling; restrict or disable affected capabilities. No paid API workaround.           |
| Free hosting sleeps / workers       | M0: test same-origin SSE, scheduled execution, DB limits, storage and email; choose viable topology or demo-only release.                             |
| Data discrepancies / restatements   | M2: define metrics and feed comparability, preserve provenance, validate against known figures; log unavailable/invalid status.                       |
| Legacy data preservation           | Preserve V1 MongoDB and verify an isolated restore of the encrypted backup. V2 uses fresh PostgreSQL without V1 application data.                                                   |
| Exact limits and legal requirements | M0/M6: approve user quotas, retention, public access, calculator subset, source permissions and privacy/regulatory review before public launch.       |

### Reference register for implementation validation

Baseline: FinFetch_V2_PRD.md, v2.0, 10 Dec 2026; subsequent approved decisions on free-only sources, India/US target, adaptive freshness. Candidate official sources: sec.gov/search-filings/edgar-application-programming-interfaces; alpaca.markets/data; twelvedata.com/pricing; finnhub.io; massive.com; hfdatalibrary.com; nseindia.com; bseindia.com; fred.stlouisfed.org; ai.google.dev/gemini-api/terms. Technical reference: fastapi.tiangolo.com; nextjs.org/docs; postgresql.org/docs; docs.sqlalchemy.org; ai.google.dev/gemini-api/docs. Recheck terms, SDK/model versions and prices during M0; these links are starting points, not new licensing confirmations.

Implementation evidence, outstanding security actions and milestone approvals are tracked in PROJECT_STATUS.md. Source rights and specific release capabilities remain subject to validation.
