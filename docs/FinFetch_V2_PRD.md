# FinFetch V2 — Product Requirements Document

> Markdown edition of the existing Word document. Page references refer to the original Word edition; requirements and scope are unchanged.

Financial research made simple.

Discover companies, understand markets and research financial information with AI — in one intuitive workspace.

| **Document control** | **Details**                                                                                            |
|----------------------|--------------------------------------------------------------------------------------------------------|
| Version              | 2.0 • Product baseline, 10 December 2026                                                               |
| Status               | Approved product baseline. Release coverage and feasibility-dependent capabilities require validation.     |
| Repository           | github.com/abhishek-kr01/FinFetch                                                                      |
| Audience             | Product owner, design, engineering and QA                                                              |
| Core promise         | Powerful underneath; simple, attractive and accessible on the surface.                                 |
| Explicit exclusions  | RAG, embeddings, vector search, wallet and portfolio tracking, trading, billing and autonomous agents. |

### How to use this document

This PRD consolidates the agreed simplified V2 direction and replaces the earlier expansive feature proposal. It specifies product behavior, acceptance criteria and release gates. It is not a TRD, finalized interface specification, provider contract or implementation authorization.

Status language: MUST = V2 release requirement; SHOULD = intended enhancement within V2 if feasible; DEFER = outside V2; OPEN = requires an explicit decision or validation. Unless marked otherwise, numbered requirements below are MUST. Feasibility-dependent features must be resolved before the release scope is frozen.

## 01 — Contents & scope map

| **Section** | **Page** | **Coverage**                             |
|-------------|----------|------------------------------------------|
| 01          | 2        | Contents and scope map                   |
| 02          | 3        | Vision, objectives and scope boundaries  |
| 03          | 4        | Users, journeys and access               |
| 04          | 5        | Information architecture and experience  |
| 05          | 6        | Accounts, home and onboarding            |
| 06          | 7        | Explore: search and market intelligence  |
| 07          | 8        | Company research and financials          |
| 08          | 9        | Charts, comparison and screening         |
| 09          | 10       | Watchlists, news and events              |
| 10          | 11       | Alerts, calculators and research library |
| 11          | 12       | AI conversations and contextual research |
| 12          | 13       | AI attachments, documents and responses  |
| 13          | 14       | Data acquisition and financial integrity |
| 14          | 15       | Provider feasibility and rights          |
| 15          | 16       | Administration, security and privacy     |
| 16          | 17       | Quality, measurement and accessibility   |
| 17          | 18       | Delivery and release acceptance          |
| 18          | 19       | Open decisions, risks and future scope   |

### Product boundaries at a glance

Six primary user destinations: Home, Explore, Watchlists, News, Library and FinFetch AI. Settings and calculators are contextual or secondary; admin is a separate protected workspace. Financial data acquisition, calculation and AI tools are shared supporting capabilities, not extra navigation items.

## 02 — Vision, objectives & scope boundaries

### Problem and opportunity

Financial research often requires switching between price charts, company filings, screeners, news and AI assistants. Users encounter unexplained metrics, conflicting timestamps, expensive data subscriptions and interfaces designed for specialists. FinFetch should make it easy to find a company, understand its business and financial performance, and investigate a question without needing to learn a complex terminal.

### Product objectives

**G-01** Make core research tasks discoverable and easy for non-experts; expose advanced details only on demand.

**G-02** Unify company discovery, research, charts, comparisons, news and watchlists with consistent navigation and clear actions.

**G-03** Provide trustworthy AI assistance through verified financial tools, direct document analysis and source links; never invent market figures.

**G-04** Build a maintainable, provider-independent platform that can start with limited authorized coverage and expand after validation.

### V2 product scope

Keep accounts/settings, market overview, instrument discovery, company financials and charts, simplified screening and comparison, watchlists, news and filings, basic events and alerts, essential calculators, research library, multimodal AI and internal administration. Keep navigation compact and avoid adding features simply because competitors have them.

### Explicit non-goals

DEFER: portfolios, holdings, transactions, cost basis, wallet, performance attribution, portfolio-specific alerts or AI, RAG, embeddings, vector databases, semantic document search, autonomous research, advanced alerts, broker integrations, native mobile apps and subscription billing. EXCLUDE: money custody or transfers, order execution, social/copy trading, stock-price predictions and automated buy/sell recommendations.

V2 is a research and education product, not a brokerage or personalized investment adviser. India and the US are the V2 target markets, with US integration first. Only free APIs and authorized free data sources are permitted. Exact release coverage, public access policy and commercial launch intent remain OPEN.

## 03 — Users, journeys & access

### Primary users

| **User**               | **Job to be done**                                                                                  |
|------------------------|-----------------------------------------------------------------------------------------------------|
| Beginner / learner     | Understand a company or financial concept in plain language without navigating complex data tables. |
| Retail researcher      | Find, compare and monitor listed companies using reliable metrics and sources.                      |
| Independent researcher | Review statements, reports and news; use AI to explain documents and save findings.                 |
| Administrator          | Maintain source quality, user access, system health and operational budgets.                        |

### Core journeys

**J-01** Discover: Home → Explore or global search → choose company → review overview → open Financials or ask AI → add to watchlist.

**J-02** Compare: select company → Compare → add one or more peers → inspect comparable metrics and charts → save to Library.

**J-03** Screen: Explore → Screener → choose basic filters → review matches → refine or save → open a company.

**J-04** Monitor: Watchlists → select list → view changes and related news → configure a basic alert → receive and open alert.

**J-05** Research with AI: AI or contextual Ask AI → enter a question or attach files/companies → inspect cited answer → ask related follow-up → save or export.

**J-06** Review documents: News/company page or Library → open a permitted source → preview/download or attach to chat → review cited passages.

### Access model

Proposed default: guests can browse permitted public research, with sign-in required for watchlists, alerts, chat history, uploads and saved research. Registered users manage only their own private objects. Admin privileges are assigned separately and are not inherited by ordinary accounts. Public browsing and AI access limits depend on data licensing and budget; confirm before implementation.

### Acceptance criteria

Each journey is reachable through recognizable labels; private actions require authorization and preserve the intended destination after sign-in. No user can access another user’s saved items by changing an ID.

## 04 — Information architecture & UX

| **Destination** | **What belongs here**                                                                |
|-----------------|--------------------------------------------------------------------------------------|
| Home            | At-a-glance market overview, search, quick watchlist and relevant news.              |
| Explore         | Markets, company directory, search results, screener, comparison and company detail. |
| Watchlists      | Lists, notes, prices, related news, basic alert entry points.                        |
| News            | Financial news, filings and upcoming events/calendar.                                |
| Library         | Saved research, documents, screeners, comparisons and chat access.                   |
| FinFetch AI     | Dedicated chat, contextual questions, file attachment and research tools.            |

**UX-01** Use a consistent desktop shell and responsive mobile navigation; maintain one obvious primary action on each screen. Global search is always discoverable; account/settings and calculators are secondary actions.

**UX-02** Show simple summaries first; place advanced statistics, filters, indicators and detailed tables behind tabs or expandable sections. Do not turn the overview into a financial terminal.

**UX-03** Use familiar terms (e.g. “Financials”, “Compare”, “Ask AI”), concise explanations and inline definitions for unfamiliar metrics. Always show the current company, selected list, active filters and reporting period.

**UX-04** Use clean typography, consistent spacing, restrained color, responsive charts and tables, light/dark/system themes and clear keyboard focus. Red/green movement must also include sign or text.

**UX-05** Every asynchronous view supports loading, empty, no-results, error, offline/unavailable and stale-data states where relevant. Empty states explain what to do next; preserve inputs on recoverable failures.

**UX-06** Responsive design prioritizes essential information on narrow screens; wide tables may scroll within their own container without forcing the entire page to overflow. Avoid hover-only actions.

### Acceptance criteria

A first-time user can search, open a company, add a watchlist item and ask AI without help. Proposed usability target: at least 80% of representative test participants complete these four tasks unaided. Test keyboard and mobile workflows before release.

## 05 — Accounts, home & onboarding

### Authentication and settings

**AUTH-01** Support email/password registration, sign-in, sign-out, email verification, Google sign-in, forgot/reset password and secure session lifecycle. Unverified-account restrictions must be explicit; reset links expire and cannot be reused.

**AUTH-02** Profile settings expose name, avatar if supported, preferred theme, notification preferences, privacy and account deletion. Offer password change for password-based accounts. Confirm sensitive changes and revoke sessions when appropriate.

**AUTH-03** Use minimal onboarding: explain the value of FinFetch, allow optional initial watchlist setup, provide skip and route to Home. Do not require portfolio or investment-risk questionnaires.

**AUTH-04** Show actionable validation, pending, invalid credentials, expired link, duplicate email and provider failure states. Avoid leaking whether an email belongs to an account in recovery responses.

### Home / market overview

**HOME-01** Provide search, key indices, market status and last update, market movers, most active stocks, concise sector performance and latest financial news for supported coverage.

**HOME-02** Show quick access to personal watchlists, recent research and upcoming relevant events when signed in. Guests see a useful research landing experience only if public access is permitted.

**HOME-03** SHOULD: include a compact sector heatmap or market breadth if data supports it; avoid multiple redundant visualizations. Use a clearly labeled latest-close view when prices are end-of-day.

**HOME-04** Display a simple Ask AI entry point and relevant suggested research questions. No portfolio balance, wallet or holdings card in V2.

### Acceptance criteria

A valid user can register, verify, sign in, recover credentials and sign out. Unauthorized access is denied. Home remains useful with partial provider outages; missing market data is marked unavailable, not replaced with zeros or synthetic live data.

## 06 — Explore: search & market intelligence

### Instrument discovery and search

**EXP-01** Search by company name, ticker and supported exchange. Present symbol, company name, exchange, currency and instrument type to disambiguate duplicate tickers. Search suggestions and recent views should help repeat research.

**EXP-02** Provide a browseable directory with pagination, basic sector/industry and exchange filters, sorting and clear reset controls. Only list instruments within supported and authorized coverage.

**EXP-03** Search results open a canonical company research page. Handle renamed, delisted, unsupported and ambiguous instruments without silently choosing the wrong company.

**EXP-04** Market overview includes supported indices, market sessions, top gainers/losers, active securities and sector performance. Define ranking universe, period, currency and source; distinguish price performance from total returns.

**EXP-05** Calendar-aware status and freshness must use the exchange time zone, trading holidays and provider timestamps. Do not imply intraday updates if only end-of-day pricing is licensed.

**EXP-06** Use a straightforward Explore landing page with Markets, Companies and Screener entry points, plus Compare as a contextual action. Keep advanced filters collapsed initially.

### Coverage behavior

Validate US listed equities first, then Indian listed equities. Start with a limited authorized universe, and use the freshest authorized free data available: live, delayed, latest completed session, permitted stale data, or unavailable. Exact exchanges, universe, historical lookback and delay remain open. Global, ETF, crypto and derivatives coverage remains outside this baseline.

### Acceptance criteria

Searching by an exact symbol or recognizable company name returns a correctly identified instrument if covered. Changing filters updates results and pagination. Market closed, unsupported symbol, no results, stale data and provider failure have distinct, understandable states.

## 07 — Company research & financials

**CO-01** Show a concise overview: company identity, exchange, currency, price and change, time/source, business description, essential statistics, watchlist/compare actions and Ask AI. Never show unsupported price intervals.

**CO-02** Financials tab: income statement, balance sheet and cash flow, annual and quarterly periods, with TTM when derivable from complete compatible quarters. Display reporting currency, units, period end, filing date, source, missing values and restatements.

**CO-03** Analysis tab: valuation (P/E, P/B, P/S, EV/EBITDA), profitability (ROE, ROA, ROIC and margins), growth (revenue, earnings, cash flow), liquidity and leverage (current ratio, debt/equity, coverage), dividend yield and payout. Use definitions/tooltips and explain nonmeaningful metrics.

**CO-04** Offer historical earnings, dividends and stock split history, upcoming events, buybacks and ownership where authorized and supported. SHOULD: comparable industry peers and institutional/insider/promoter holdings where relevant. Hide unsupported modules with a clear coverage note.

**CO-05** News and reports section provides company-specific news, annual and quarterly reports, filings and investor presentations, with source and publication dates. Link to original sources; only preview or download if permitted.

**CO-06** Provide context-specific AI actions for the company, selected metric or report. Explain the business model, financial performance, metrics, risks and differences over time without creating buy/sell advice.

### Information hierarchy

Overview shows a price chart, a few key metrics and plain-language business description. Financials, Analysis and News are deeper tabs; reports/events may live within the relevant tab. Advanced tables and historical metrics are not mandatory on the first viewport.

### Acceptance criteria

A user can identify a company, read its financial statements for an available period, see the definition and source of a ratio and open a supporting report. Missing fields are displayed as unavailable; incompatible periods or currencies are not silently compared.

## 08 — Charts, comparison & screening

### Interactive charts

**CH-01** Provide line and candlestick charts with OHLCV, time ranges, crosshair, zoom/pan, volume and clear currency/axis/date labels. Show dividend/split markers if supported; label adjusted versus unadjusted series.

**CH-02** Offer SMA, EMA, RSI, MACD and Bollinger Bands via a simple indicator menu; calculate from validated price series. Show insufficient-history states. Do not include drawing suites or custom scripting.

### Company comparison

**CMP-01** Compare two to five covered companies across prices/normalized returns, financial statements, growth, valuation, profitability, leverage and dividends. Provide readable tables and selected charts; allow add/remove and save to Library.

**CMP-02** Align reporting periods where possible and label different fiscal calendars, currencies, units and missing metrics. If conversion is not authorized or available, present original currencies and warn rather than implying comparability. AI can explain supported differences.

### Stock screener

**SCR-01** Offer a small set of default filters (exchange, sector, size, valuation, growth and profitability); reveal advanced filters for ROE/ROIC, debt, liquidity, dividends, price returns, RSI, moving averages and volume as data permits.

**SCR-02** Support combining filters, sorting, paging, adjustable columns, clear/reset, save screeners and open a matching company. SHOULD: CSV export only when licensed. Show data dates and exclude or explicitly identify missing filter values.

**SCR-03** AI natural-language screening SHOULD translate a user query into validated allowed filter parameters, show them for review and execute through the screener service, not generate invented matching companies.

### Acceptance criteria

Charts switch supported periods and indicators correctly. Comparisons display actual comparable values with limitations. Screen results match server-side predicates on a known fixture; empty results are distinguishable from provider failures.

## 09 — Watchlists, news & events

### Watchlists

**WL-01** Create, rename and delete multiple named lists; add/remove stocks from search, company pages or list view. Prevent duplicate membership within a list. Confirm destructive actions and show useful empty-state guidance.

**WL-02** Display latest authorized price/change, source freshness, compact performance view and optional user-selected metrics; support notes per saved company and sorting. No position quantity, cost basis or profit/loss.

**WL-03** Display relevant news and events for list members. Allow a user to attach a watchlist to AI chat for market/financial research; enforce ownership and cap the number of instruments processed.

### News and financial documents

**NEWS-01** Aggregate authorized RSS/news API entries, deduplicate, categorize by company/sector and allow search/filter by relevant coverage and date. Display headline, publisher, publication time and original link. Do not republish content beyond rights.

**NEWS-02** Allow bookmarking; provide company- and watchlist-specific news. SHOULD: grounded AI summaries where rights permit; distinguish reported facts from interpretation and label uncertainty.

**NEWS-03** Provide a report/filing directory with title, company, report type, period, publication date and source. Preview, download or attach to chat only when licensed and technically supported. Do not build a semantic document index.

### Events within News

**EVT-01** Provide a compact upcoming events view for supported earnings, dividend announcements, corporate actions, economic releases and market holidays; filter by watchlist or relevant company. Distinguish confirmed, estimated and changed dates; show local/exchange time.

### Acceptance criteria

List edits persist, duplicate stocks are rejected, personalized news contains only relevant covered instruments, and events show correct dates and sources. Unavailable or restricted content links to the original when permitted.

## 10 — Alerts, calculators & research library

### Basic alerts and notifications

**AL-01** Allow a signed-in user to create, edit, pause and delete basic price threshold or percentage-move alerts for covered instruments. Define direction, reference price/period, currency and trigger behavior. Evaluate only on available data updates.

**AL-02** Provide an in-app notification inbox with read/unread state and source links. Offer email alerts with preferences and opt-out when a verified sender and authorized free delivery are available. Watchlist earnings/dividend or filing reminders SHOULD be offered when data is reliable. Deduplicate repeated evaluations and disclose delayed or end-of-day monitoring. Account verification and password-recovery email remain required under AUTH-01.

### Essential financial calculators

**CAL-01** Provide simple compound interest, CAGR, SIP and basic investment-return calculators. Include XIRR for supported dated cash-flow inputs if validated; basic dividend-return calculations SHOULD be offered where useful. Access through contextual tools or Explore, not a new primary destination.

**CAL-02** Use deterministic formulas, explicit assumptions, currency/units and validation. Explain results in plain language; allow input edits and recalculate. Advanced DCF, margin-of-safety and scenario models are deferred unless separately approved.

### Personal research library

**LIB-01** Store user-saved screeners, comparisons, bookmarked news/reports, personal research notes, saved AI responses and user-uploaded documents. Provide simple categories, search by title/metadata and ordinary text where supported, sorting and rename/delete.

**LIB-02** Support reusable private attachments across conversations when saved to Library; chat-only uploads remain scoped to that conversation. Provide file status, preview where supported, download original and storage usage. No embeddings, semantic retrieval or RAG.

**LIB-03** Give users control over saved objects and chat history. Deleting a file removes access and derived temporary processing artifacts according to the disclosed retention policy; explain references that will no longer work.

### Acceptance criteria

Alerts trigger once per configured event on test data; calculators match known examples and reject invalid values. Library objects remain private, searchable and reusable, and deletion is effective.

## 11 — AI conversations & contextual research

### Core AI product behavior

**AI-01** Dedicated FinFetch AI workspace with new chat, conversation history, rename/delete, multiline composer, attachments, streaming response, stop generation, retry and clear errors. Allow edit/resubmit and regenerate while preserving message lineage as appropriate.

**AI-02** Support general financial Q&A, company research, market questions, financial metric explanations, comparisons, watchlist questions, calculations and supported document analysis. Avoid stock tips, personalized recommendations, guaranteed predictions or trading actions.

**AI-03** Contextual Ask AI actions from company pages, selected metrics, comparison, charts, screeners, news, reports and watchlists prefill an intelligible context label. Users can inspect and remove attached contexts. No portfolio or wallet context in V2.

**AI-04** Maintain recent conversation history plus a bounded summary/context for follow-ups such as “What about last year?” Preserve company, period and reference resolution; ask a targeted clarification if genuinely ambiguous. Refresh time-sensitive data rather than treating history as current truth.

**AI-05** Show useful starter prompts and three or four relevant follow-up questions after appropriate answers. Suggestions must reflect the actual conversation and data availability, not introduce unsupported investment advice.

**AI-06** Use native function calling with a bounded orchestration loop for quotes, statements, ratios, comparison, screening, watchlists, events and calculation services. Server validates arguments and ownership; model cannot execute arbitrary SQL, code or privileged operations.

**AI-07** Include web-search grounding for recent developments where free provider capability, privacy and usage permissions allow. Clearly distinguish external web evidence from FinFetch data and uploaded documents. Fail transparently if sources are inaccessible.

### Acceptance criteria

A multi-turn chat correctly resolves company and period, uses server-provided figures, responds to a follow-up and shows relevant suggested questions. An unavailable quote produces a limitation, never a fabricated value. Chat history is isolated by user.

## 12 — AI attachments, documents & responses

### Attachments without RAG

**FILE-01** Include multiple attachments per chat within configured limits. Validate candidate PDF, CSV, XLSX, PNG/JPG, TXT and DOCX support against free provider capability, privacy, usage permissions and safe processing. Include native company, watchlist, report and news references and URLs from permitted sources. Any unsupported release capability requires an explicit decision. Validate file signature/size/type, show upload/processing/ready/failure states, allow removal before send.

**FILE-02** Process small documents directly using supported model file handling or extracted text; preserve page/section mappings. Use deterministic spreadsheet parsing and calculations; use multimodal vision for images and scanned pages where supported. Reject unsafe, encrypted, corrupt or over-limit files with useful guidance.

**FILE-03** Large inputs use explicit bounded page/section selection or ask the user to narrow the scope. Do not silently truncate and imply full review. No vector indexing, embeddings, retrieval-augmented generation, managed semantic file search or hidden RAG pipeline in V2.

**FILE-04** Use private storage, authorized file references, short-lived access and documented retention. Save to Library only by an explicit user action or clearly disclosed option. Enforce quotas and avoid sending private content to providers without appropriate terms.

### Response design and verification

**AI-08** Render plain-language text, validated financial tables/charts and source references. Provide document page/section citations when verifiable, source links, data timestamps and currency. Never invent citations; state missing evidence or uncertain interpretation.

**AI-09** Support copying, saving and exporting responses in a simple supported format; exported source content must respect usage rights. Render structured outputs through allowlisted UI components, not model-generated executable HTML.

**AI-10** Enforce request/token/tool budgets, cancellation and timeout. Separate untrusted source instructions from system/tool behavior. Rate-limit and log sanitized diagnostics; degrade gracefully on provider or file failures.

### Acceptance criteria

Test a PDF question, a spreadsheet calculation, an image explanation, two-document comparison and a follow-up using a saved file. Verify page references where supported, oversized-file refusal, cancellation and cross-user isolation.

## 13 — Data acquisition & financial integrity

### API-first hybrid strategy

**DATA-01** Use authorized price/indices/OHLCV APIs or bulk datasets, official structured filings for fundamentals, authorized RSS/news feeds and permitted document downloads/HTML extraction. Calculate ratios and technical indicators internally. Never scrape restricted exchange/aggregator pricing as the default or as a fallback.

**DATA-02** Use interchangeable provider adapters with a capability matrix for quote, historical candles, instruments, fundamentals, corporate actions, events, news and documents. Each dataset has explicit rights, source, quota, freshness and coverage metadata.

**DATA-03** Read fresh authorized cached data first; if missing/stale, fetch from primary source, validate, then try compatible authorized secondary source if configured. Return last known data only if retention allows and label it stale; otherwise return unavailable. Do not blend incompatible series.

**DATA-04** Normalize canonical instrument ID, ticker/exchange, currency, units, time zone, trading date, source timestamps, retrieval timestamps, adjusted status, period start/end, publication date and revision/version as relevant. Validate schemas, duplicates, outliers and missing data.

**DATA-05** Ingest history with initial backfill and incremental idempotent updates; use durable scheduled jobs, retry/backoff, bounded concurrency, quota protection, job status and provider-health monitoring. Cache, retention and batch use must comply with contracts.

**DATA-06** Use precision-appropriate decimal calculations for money and consistent formulas for ratios, adjusted prices and returns; account for stock splits/dividends and non-trading days. Define TTM/period comparability, zero denominators, negative earnings and insufficient history.

### Suggested freshness policy (pending feasibility)

EOD prices: once per trading day after provider availability; statements: filing-driven with daily checks; profiles: weekly; news: every 15–30 minutes; events: daily or source-driven; ratios/indicators: when inputs change. These are proposals, not latency promises. Live data is best-effort and may be labeled live only when the authorized free source and its freshness support the claim.

### Acceptance criteria

Use deterministic fixtures to verify duplicates, splits, missing observations, provider outage, staleness, schema errors and calculation results; every user-facing figure has traceable provenance.

## 14 — Provider feasibility & usage rights

Provider selection is a release prerequisite. No production provider, market coverage or paid plan has been approved. Evaluate each source for each required dataset; “free API” is not equivalent to public redistribution or AI permission.

| **Candidate / category**               | **Feasibility question**                                                                                        |
|----------------------------------------|-----------------------------------------------------------------------------------------------------------------|
| SEC EDGAR / official filings           | US filings and XBRL coverage, issuer IDs, rate limits, reporting and normalization requirements.                |
| FMP, Finnhub, Twelve Data              | Quotes, OHLCV, fundamentals, corporate actions, exchange coverage, delay, quotas, price and contractual rights. |
| Fiscal.ai, Massive / alternatives      | Evaluate only if coverage, quality and terms are suitable. Obtain written pricing if necessary.                 |
| Exchange / broker APIs                 | Verify exchange and third-party redistribution rules; do not assume private-use APIs permit a public app.       |
| RSS, government APIs, issuer documents | Permitted retrieval, storage, citation, preview, redistribution and AI processing rights.                       |

**FEAS-01** Record pricing, endpoint limits/credits, batch/WebSocket options, coverage, historical depth, latency, availability, caching/retention, display, redistribution/export, attribution and model/AI-use permissions. Review terms for development/testing as well as production.

**FEAS-02** Prototype representative instruments and filings with authorized test data; compare coverage and timestamp accuracy, splits, missing values and failure behavior. Estimate daily requests and monthly cost for intended coverage and user/AI load.

**FEAS-03** Maintain written evidence of source permissions and compliance decisions. If rights or cost cannot be established, disable the affected feature or use clearly labeled licensed/synthetic demo data. Never switch to unauthorized scraping.

Candidate reference starting points (verify during feasibility): data.sec.gov; site.financialmodelingprep.com; finnhub.io; twelvedata.com; fred.stlouisfed.org; official exchange documentation. This is a candidate list, not a fresh pricing or legal opinion.

### Acceptance criteria

Approve a dataset-by-dataset source matrix, sample ingestion results, budget and rights before freezing release coverage; unsupported features are explicitly removed or labeled unavailable.

## 15 — Administration, security & privacy

### Internal administration

**ADM-01** Protected admin workspace: users and account status, source configuration (no exposed secrets), provider quotas, ingestion jobs and retries, stale/missing data, system health, AI usage/costs, storage, user feedback and platform limits. Show actionable failure status and audit important admin actions.

**ADM-02** Admins must not casually browse private chats or uploads. Restrict access by role and support needs, with audit trail and minimal data exposure. No public admin registration.

### Security and privacy

**SEC-01** Rotate any exposed legacy API credentials and JWT secrets before new deployment; scan repository/history, review old access and remove hardcoded fallback secrets. Preserve V1 safely; coordinate history changes rather than rewriting it without approval.

**SEC-02** Use secure session cookies, CSRF defenses, strong password hashing, session expiry/revocation, server-side authorization, request validation, security headers and rate limits for authentication, uploads, AI and APIs.

**SEC-03** Private objects use ownership checks in every query and file/tool operation. Enforce file upload limits, malware/content checks as feasible, isolation, safe parsers and restricted outbound URL fetching (block private networks, redirect abuse and oversized responses).

**SEC-04** Prevent prompt injection and data exfiltration; model tools are read-only, narrowly scoped and validated. Do not include secrets or unnecessary private information in prompts or logs. Use suitable provider data-processing terms.

**SEC-05** Publish privacy and retention notices, support account/content deletion and data export as required, and define backup/restore and incident processes. Provide clear educational-use notices and review applicable financial/privacy obligations before a public launch.

### Acceptance criteria

Pass auth/session, IDOR, CSRF, malicious upload/URL, prompt-injection, secret scanning and admin authorization checks. Confirm retention/deletion behavior and recovery procedures with test data.

## 16 — Quality, measurement & accessibility

### Non-functional requirements

**NFR-01** Responsive web experience on desktop, tablet and phone; light/dark/system themes; target WCAG 2.2 AA, keyboard navigation, visible focus, adequate contrast, screen-reader labels and readable chart summaries. Respect reduced motion.

**NFR-02** Fast initial loading using pagination, cached data, lazy loading of advanced sections and efficient queries. Proposed target: p75 LCP ≤2.5 s on representative pages and environment; validate before sign-off. Never block the entire shell on an upstream call.

**NFR-03** Reliable failure handling: explicit data freshness, timeouts, retries, graceful partial results, cancellable AI streams, and clear error recovery. Log provider and job failures with correlation IDs and sanitized metrics.

**NFR-04** Test calculations with known fixtures, schema/contracts, permissions, provider fallback and AI output/citations. Unit/integration/E2E tests, accessibility checks, dependency and secret scanning, migration and production build checks in CI.

**NFR-05** Design for low initial operational complexity: modular backend, simple deployment, shared authorized data cache, quotas, secure storage, backups and a documented recovery runbook. No mandatory distributed systems or vector infrastructure.

### Success metrics (proposed targets)

| **Measure**           | **Initial validation target**                                                                                                          |
|-----------------------|----------------------------------------------------------------------------------------------------------------------------------------|
| Usability             | ≥80% unaided completion of core journey usability tests; observe confusion and time on task.                                           |
| Data integrity        | 100% material displayed figures traceable to source and timestamp in release fixtures.                                                 |
| AI quality            | No fabricated values or citations in critical golden tests; evaluate accuracy, grounding and context.                                  |
| Reliability & privacy | Zero unresolved critical/high security defects; no cross-user access in test cases.                                                    |
| Product engagement    | Measure search-to-research, watchlist creation, useful AI follow-ups, saved research and return use; set numeric goals after baseline. |

Use privacy-conscious aggregated telemetry; no invasive analytics or raw private prompt logging by default. Measurement provider and retention are OPEN.

## 17 — Delivery & release acceptance

| **Milestone**            | **Deliverable and exit condition**                                                                             |
|--------------------------|----------------------------------------------------------------------------------------------------------------|
| M0 • Audit / feasibility | Secure legacy credentials, preserve V1, validate provider rights and representative data, settle launch scope. |
| M1 • Foundation          | Repository, database, auth, design tokens, navigation, CI, accessibility and base states verified.             |
| M2 • Data engine         | Instrument identity, ingestion, normalized datasets, calculations, freshness and failure behavior verified.    |
| M3 • Core research       | Home, Explore, company detail, statements and charts complete and usable.                                      |
| M4 • Research tools      | Screener, comparison, watchlists and essential calculators complete.                                           |
| M5 • News / alerts       | News, reports, events and basic alerts verified against provider coverage.                                     |
| M6 • AI                  | Chat, contextual tools, uploads, document analysis, streaming, citations and evaluation complete; no RAG.      |
| M7 • Library / admin     | Saved research, privacy controls, job health, quotas and support operations complete.                          |
| M8 • Release             | Security, data rights, usability, performance, accessibility, deployment and rollback checks passed.           |

### Definition of done

Each milestone includes functional acceptance tests, error/empty/loading states, responsive and keyboard behavior, authorization, provider-permission review, documentation and owner review. Use Google Stitch incrementally for the current approved UI work and approve designs before implementation. The [System Design §4.2 workflow](FinFetch_V2_System_Design.md) defines the design handoff.

### Release gate

Approve scope and coverage; verify all MUST requirements or explicitly accept changes; pass critical journeys, data/AI accuracy and security tests; confirm licensing and costs; verify migration/rollback, backup/restore, operations and deployment; publish limitations and release notes. No feature may depend on unauthorized sources or silently invented data. Preserve V1 release/tag and avoid destructive changes without approval.

## 18 — Open decisions, risks & future scope

| **Open decision / risk**         | **Recommended resolution**                                                                                                                                                                                                                                                  |
|----------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Market, coverage and price delay | Integrate US first, then India. Approve the authorized universe and freshness after feasibility.                                                                                                                                                                      |
| Commercial rights / costs        | Obtain provider permissions for display, caching, AI and exports. Decide demo vs commercial objective and validate free-plan limits.                                                                                                                                        |
| Technical stack / hosting        | Proposed Next.js + TypeScript, Tailwind/shadcn, TanStack Query/Table, Lightweight Charts; FastAPI, PostgreSQL, SQLAlchemy/Alembic, HTTPX, Gemini SDK, secure cookies, durable jobs, private R2-compatible storage. Redis only if justified. Validate in TRD; retain Python. |
| Accounts and private files       | Google OAuth is in scope. Confirm guest access, OAuth setup, upload limits, supported file types, retention, AI quotas and provider terms.                                                                                                                                                              |
| Operational scope                | Confirm alert frequency/channels, conditional calculator enhancements, provider-dependent metrics, analytics and support workflow.                                                                                                                                                            |
| Existing project / release       | Preserve V1 in the same repository. Start V2 with fresh PostgreSQL and zero V1 data import. See PROJECT_STATUS.md for evidence and gates.                                                                                                                                       |
| UI and brand                     | Confirm navigation labels, visual identity and responsive design through incremental design/usability review.                                                                                                                                                               |

### Future release (V3 or later)

RAG with permission-aware embeddings, hybrid retrieval and citations; semantic document library; portfolio/wallet tracking (not custody), manual transactions, holdings, performance and risk analytics; portfolio-aware AI; advanced alerts, research automation and optional market expansion. These are future candidates, not V2 requirements. Additional ideas should be evaluated against simplicity, user value, feasibility and budget before approval.

### Next step

After explicit M0B authorization, validate provider rights and data feasibility. Use the TRD and Implementation Roadmap for the acceptance gates and record approved release decisions in PROJECT_STATUS.md.
