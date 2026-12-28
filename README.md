# FinFetch V2

FinFetch is a financial research workspace for US and Indian markets. The build on `dev` includes market-aware Home, service health and opt-in local research and account fixtures.

Start with [PROJECT_STATUS.md](docs/PROJECT_STATUS.md) for the current phase and [AGENTS.md](AGENTS.md) for engineering rules. The [PRD](docs/FinFetch_V2_PRD.md), [TRD](docs/FinFetch_V2_TRD.md), [System Design](docs/FinFetch_V2_System_Design.md) and [roadmap](docs/FinFetch_V2_Implementation_Roadmap.md) define requirements, architecture and delivery.

See [M8C production preparation](docs/PROJECT_STATUS.md#m8c-production-preparation) for the approved release scope, free-tier deployment instructions and outstanding launch gates.

## Local development

Install Node.js 24.20.0 with npm 12.2.3, Python 3.13.18 with uv 0.13.13, and PostgreSQL 17. Use `uv python install 3.13.18` if you need a managed Python build. Use a fresh V2 database and role. For an existing local PostgreSQL server, its administrator can run these commands from a terminal with PostgreSQL tools on PATH:

```text
createuser --pwprompt --no-superuser --no-createdb --no-createrole -U postgres finfetch_app
createdb -U postgres -O finfetch_app finfetch_v2
```

If the file is missing, copy `backend/.env.v2.example` to `backend/.env.v2`. Set `FINFETCH_DATABASE_URL` to the fresh V2 PostgreSQL connection string using the `postgresql+asyncpg` scheme. URL-encode special characters in the role credentials. Leave the V1 `.env` files in place.

For Neon development, use the direct endpoint and set `?ssl=verify-full` in the asyncpg URL. Omit the libpq options `sslmode` and `channel_binding`. FinFetch uses its installed CA bundle to verify the certificate and hostname for both FastAPI and Alembic. [Neon direct connections](https://neon.com/docs/connect/choose-connection) · [Neon TLS](https://neon.com/docs/connect/connect-securely)

Migration `0003_market_catalog` uses PostgreSQL's bundled `btree_gist` extension to prevent overlapping ticker assignments. The V2 database owner can install it during migration. If the migration role lacks `CREATE` on the database, have the V2 database administrator enable the extension first.

From `backend/`:

```text
uv sync --locked
uv run --locked alembic upgrade head
uv run --locked uvicorn finfetch.main:create_app --factory --host 127.0.0.1 --port 8000 --no-access-log
```

From a second terminal in `frontend/`:

```text
npm ci
npm run dev
```

Open [Home](http://127.0.0.1:3000). Next.js forwards browser requests under `/api/v1` to FastAPI on port 8000. To use a different backend port, set `FINFETCH_BACKEND_ORIGIN` in `frontend/.env.local` or in the frontend process environment before starting or building Next.js.

- `GET /api/v1/health/live` reports process liveness. `GET /api/v1/health/ready` requires a successful PostgreSQL check at the current Alembic heads. It retries a failed connection or query once within two eight-second attempt windows and returns HTTP 503 if the check still fails. Unversioned aliases serve operational probes.
- `GET /api/v1/capabilities` reports synthetic mode and disabled market/AI capabilities. `/docs` and `/openapi.json` are available directly on the local backend.
- API failures return a stable code, safe message and request ID. Use the ID to correlate sanitized application logs. Keep Uvicorn access logging disabled to avoid logging request URLs.

For local M1C testing, set `FINFETCH_AUTH_FIXTURES=true` in the backend environment and use the exact loopback frontend URL in `FINFETCH_APP_ORIGIN`. Use a synthetic email ending in `@example.test` and a synthetic password. Open verification and recovery links using **Open local test message** in the same browser. **Continue with Google (local test)** uses a mock identity and does not contact Google. Restarting FastAPI clears the in-memory test inbox and pending Google flows. Account records and sessions persist in the selected V2 test database. Use an isolated database for fixture accounts.

### Environment variable checklist

| When | File or configuration | What to set |
| --- | --- | --- |
| Required for backend startup | Ignored `backend/.env.v2` | `FINFETCH_DATABASE_URL` from the fresh V2 database and role you created. |
| Optional local overrides | Ignored `backend/.env.v2` and `frontend/.env.local` | Backend mode, browser origin and logging have defaults. Set `FINFETCH_BACKEND_ORIGIN` on the frontend only if the backend uses a different origin. Keep credentials in the backend. |
| Optional account integration checks | Ignored `backend/.env.v2` | Use the Resend and Google configuration below. Generate a separate random `FINFETCH_AUTH_RATE_KEY` for each environment that enables a live account provider. |
| Development only | Ignored `backend/.env.v2` or process environment | Fixtures use a disposable V2 database. Gemini requires the verified free project limits below. The [SEC pilot](#sec-edgar-access-probe) uses an authorized project mailbox in `FINFETCH_SEC_CONTACT_EMAIL`. Existing news pilots use keyless feeds. |
| Deployment only | Hosting environment and build settings | Set the backend mode and exact HTTPS frontend origin, a separate TLS-enabled PostgreSQL URL, and separately approved backend credentials. Supply the HTTPS backend origin to the Next.js build. The host assigns `PORT`. Set `PYTHON_VERSION` and `UV_VERSION` in the host build settings as described in the [production handoff](docs/PROJECT_STATUS.md#m8c-production-preparation). |

The [backend template](backend/.env.v2.example) and [frontend template](frontend/.env.example) list the supported runtime settings. Local attachment fixtures and durable jobs use the V2 PostgreSQL connection. Job scheduling is external to application startup. Hosted object storage and unqualified market providers have no implemented credentials to configure. When overriding Playwright origins, supply `FINFETCH_APP_ORIGIN` and `FINFETCH_BACKEND_ORIGIN` to its process before running the tests.

### Bounded local provider verification

Keep credentials in ignored `backend/.env.v2` or the backend process environment. Use a fresh loopback V2 database at migration head and `FINFETCH_APP_ORIGIN=http://127.0.0.1:3100`. Start the frontend on port 3100 with `FINFETCH_BACKEND_ORIGIN=http://127.0.0.1:8100`. Run FastAPI on loopback port 8100 with `uv run --locked uvicorn finfetch.main:create_app --factory --host 127.0.0.1 --port 8100 --no-access-log --no-proxy-headers`. Set only the provider flag needed for the current check in that process. Keep a stable random `FINFETCH_AUTH_RATE_KEY` of at least 32 characters in that environment for either live account provider. Use a different database for live checks and synthetic fixtures.

| Provider | Configuration and local check |
| --- | --- |
| Resend Free | Verify a subdomain you own by publishing Resend's SPF and DKIM records. Use a sending-only key for that domain and an authorized receiving mailbox. Set `FINFETCH_RESEND_API_KEY`, `FINFETCH_EMAIL_FROM` (bare verified address), `FINFETCH_AUTH_EMAIL_TEST_RECIPIENT` and optionally `FINFETCH_AUTH_EMAIL_DAILY_LIMIT` (default 25, maximum 90). Run with `FINFETCH_AUTH_EMAIL_ENABLED=true`, `FINFETCH_GOOGLE_OAUTH_ENABLED=false` and `FINFETCH_AUTH_FIXTURES=false`. Turn off sender link tracking for account links. Verify one signup and recovery through the controlled mailbox. Delivery is a bounded post-response task, with one attempt per link and no plaintext token in jobs or logs. A failed send retains the generic browser acknowledgement and can be retried via the existing resend or recovery flow. [Resend DNS](https://resend.com/docs/dashboard/domains/introduction) · [Sending-only keys](https://resend.com/docs/dashboard/api-keys/introduction) |
| Google OAuth | In Google Auth Platform, set External Testing, add the test Gmail or Workspace identity, and create a Web application OAuth client. Register `http://127.0.0.1:3100/api/v1/auth/google/callback` exactly. Set `FINFETCH_GOOGLE_CLIENT_ID`, `FINFETCH_GOOGLE_CLIENT_SECRET`, `FINFETCH_GOOGLE_REDIRECT_URI` and `FINFETCH_GOOGLE_TEST_EMAIL`. Run with `FINFETCH_GOOGLE_OAUTH_ENABLED=true`, `FINFETCH_AUTH_EMAIL_ENABLED=false` and `FINFETCH_AUTH_FIXTURES=false`. Test sign-in and cancellation using the approved browser account. Linking additionally requires an existing verified account and reauthentication. A Google-only deletion requires a recent signed `auth_time` claim from Google. Verify that claim and the deletion flow with the project owner before enabling hosted access. [Google Web OAuth setup](https://developers.google.com/identity/protocols/oauth2/web-server) |
| Gemini Developer API Free | Confirm the dedicated project is unbilled. Set `FINFETCH_GEMINI_API_KEY`, `FINFETCH_GEMINI_MODEL=gemini-3.1-flash-lite` and the verified `FINFETCH_GEMINI_VERIFIED_RPM`, `FINFETCH_GEMINI_VERIFIED_TPM` and `FINFETCH_GEMINI_VERIFIED_RPD`. Use a separate loopback fixture process and database with `FINFETCH_AUTH_FIXTURES=true`, both live account flags false and `FINFETCH_GEMINI_PROBE_ENABLED=true` only for the approved [fixed synthetic probes](#local-finfetch-ai-conversations-m6a). Native grounding, sensitive documents and live user inference stay disabled. [AI Studio keys](https://aistudio.google.com/apikey) · [Rate limits](https://aistudio.google.com/docs/rate-limits) · [Gemini terms](https://aistudio.google.com/docs/terms) |

No live provider call runs in default CI. Use the [production handoff](docs/PROJECT_STATUS.md#m8c-production-preparation) to review data permissions, hosted credentials, pinned build settings, migration, health, recovery and the separate approvals for deployment and release.

### Account cleanup

After confirming the configured V2 database and its migration status, run one bounded batch from `backend/` with `uv run --locked python -m finfetch.identity.purge --limit 25`. The command processes queued, confirmed deletions. It reports counts only. A failed validation returns a nonzero exit status. For hosted use, follow the [M1D provider and staging gates](docs/PROJECT_STATUS.md#m1d-integration-verification).

### Synthetic catalog ingestion

Use a separate disposable V2 PostgreSQL database, apply `uv run --locked alembic upgrade head`, and use a loopback app origin in local or test mode. From `backend/`, seed the synthetic configuration and run one bounded window per market.

```text
uv run --locked python -m finfetch.market.worker seed
uv run --locked python -m finfetch.market.worker enqueue --market US --start 2020-01-01 --through 2024-07-01 --backfill
uv run --locked python -m finfetch.market.worker run
uv run --locked python -m finfetch.market.worker enqueue --market IN --start 2020-01-01 --through 2024-07-01 --backfill
uv run --locked python -m finfetch.market.worker run
uv run --locked python -m finfetch.market.worker observe --market US
uv run --locked python -m finfetch.market.worker observe --market IN
```

Choose a new window for an incremental job and omit `--backfill`. Matching dataset, target and window use one durable job key. The worker reports outcome counts and respects provider cooldowns. Run it again when a deferred job is due. Seeding preserves existing rights and flags. The seeded local rights expire after 30 days and retained catalog rows are eligible for reads for 24 hours after ingestion. No scheduler runs on application startup.

`observe` requires the seeded catalog listings. It stores synthetic sessions, prices, filings, facts, actions and a metric snapshot with its source fact. An exact replay preserves the first retrieval timestamp. A changed observation requires a new revision. This is an internal development command on a disposable database.

After the 24-hour fixture retention window, explicitly revalidate the catalog and financial fixtures under their current unexpired local grants:

```text
uv run --locked python -m finfetch.market.worker refresh --market US
uv run --locked python -m finfetch.market.worker refresh --market IN
```

Refresh records revalidation separately from first retrieval, preserves revision/publication history and does not renew revoked or expired grants. If the 30-day fixture entitlement expires, review its disposition or use a fresh disposable V2 fixture database. Never repurpose this operation for real provider data. Split-adjusted fixture history is published at the final verified synthetic split snapshot, July 5, 2024; earlier as-of reads can use raw prices, with raw derived returns disabled until verified adjustment coverage is available.

To inspect the typed research responses, set `FINFETCH_RESEARCH_FIXTURES=true` in the ignored V2 backend environment and run the backend on loopback. Open its local API docs or query `/api/v1/instruments?market=US&q=SYNTH` and `/api/v1/research/capabilities?market=US`. The catalog returns the listing and issuer UUIDs for quote, candle and financial routes. Use fixture-era cutoffs such as `2024-07-03T18:00:00Z` for US quotes. `as_of` limits publication time. The installed observation and display grants still apply at request time. Hosted and default configurations keep these routes disabled. [Research details](docs/PROJECT_STATUS.md#m2d-financial-calculations-and-research-apis)

Home shows one labeled historical demo quote per market when those same fixture gates and stored observations allow it. The as-of time is the original fixture close in the listing time zone. Home reports unavailable data until the fixtures are enabled, seeded and eligible for display.

Company Overview includes the opt-in synthetic daily price history. Run the same `observe` command in the disposable fixture database to add the bounded May–July 2024 history. The chart API is `/api/v1/instruments/{instrument_id}/chart?market=US&adjustment=split_adjusted`. Indicator choices are optional and remain disabled by default. Raw volume, missing dates, price basis and historical source details are visible in the chart and its expandable table. Real market capabilities remain gated.

### SEC EDGAR access probe

After the owner designates and authorizes a project contact mailbox, set `FINFETCH_SEC_CONTACT_EMAIL` in the process environment or ignored `backend/.env.v2`. The public endpoints require no API key. The probe sends the contact in the SEC-declared `User-Agent`, makes up to two sequential requests, stops on a denial, and prints counts or a sanitized failure code. It stores no response data and is separate from worker scheduling. [SEC declared-agent and fair-access policy](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)

```text
uv run --locked python -m finfetch.market.sec_probe --cik 1045810 --live
```

### Local SEC fundamentals pilot

Use a dedicated disposable loopback PostgreSQL database. Set `FINFETCH_DATABASE_URL` for that database, `FINFETCH_APP_ENV=local` or `test`, a loopback `FINFETCH_APP_ORIGIN`, and `FINFETCH_SEC_FUNDAMENTALS_PILOT=true` in the process environment. Configure the authorized SEC contact as described above. Run from `backend/`.

```text
uv run --locked alembic upgrade head
uv run --locked python -m finfetch.market.sec_worker 1045810 --live
uv run --locked uvicorn finfetch.main:create_app --factory --host 127.0.0.1 --port 8100 --no-proxy-headers
```

Read `http://127.0.0.1:8100/api/v1/research/sec/issuers/1045810/fundamentals` directly. The other approved CIKs are `789019`, `320193`, `80424` and `18230`. Each command queues at most one filing job per CIK per UTC day. If the worker reports `retry` or `deferred`, rerun the same command after the backoff. Run the commands sequentially. Recheck the same approved snapshot on another UTC day before the 24-hour verification window expires. Review any amendment, conflict or new filing before adding it to the allowlist. The original fiscal period always stays visible. The 30-day pilot grant never auto-renews. Keep this database isolated and retire it at the end of review under the owner's database disposal process. [Pilot evidence and release gates](docs/PROJECT_STATUS.md#pre-m4a-sec-edgar-fundamentals-pilot)

### Local news feeds

With the synthetic catalog already seeded and `FINFETCH_RESEARCH_FIXTURES=true`, run from `backend/`:

```text
uv run --locked python -m finfetch.market.news_worker fixture --market US
uv run --locked python -m finfetch.market.news_worker fixture --market IN
```

For the separate first-party headline pilot use a disposable loopback PostgreSQL database, local/test app settings, and `FINFETCH_NEWS_PILOT=true`. Apply migrations, then qualify and refresh US before India:

```text
uv run --locked python -m finfetch.market.news_worker refresh --market US
uv run --locked python -m finfetch.market.news_worker refresh --market IN
```

Each source uses a 30-minute job key, at most 48 requests per day, the existing retry/backoff policy, and an expiring 30-day permission grant with seven-day retention. The command never automatically renews rights, and the News refresh button rereads stored eligible data. Schedule the worker separately only within an approved environment. No external feed is enabled by default. [Source qualification and limits](docs/PROJECT_STATUS.md#m5a-news-planning-and-stitch-handoff)

### Local reports and events

With the synthetic catalog already seeded and `FINFETCH_RESEARCH_FIXTURES=true`, apply the latest migration and run from `backend/`:

```text
uv run --locked python -m finfetch.market.disclosure_worker fixture --market US
uv run --locked python -m finfetch.market.disclosure_worker fixture --market IN
```

The News destination includes Reports and Events. The fixture commands provide clearly labeled examples in both markets and preserve filing dates and event revisions.

For the separately authorized metadata pilot, use a disposable loopback PostgreSQL database with local/test settings and `FINFETCH_DISCLOSURES_PILOT=true`. Configure the existing authorized SEC contact in the process environment or ignored V2 environment file.

```text
uv run --locked python -m finfetch.market.disclosure_worker reports --market US --cik 320193
uv run --locked python -m finfetch.market.disclosure_worker events --market US
uv run --locked python -m finfetch.market.disclosure_worker events --market IN
```

The filing metadata allowlist is restricted to the five existing SEC pilot issuers. Each source runs at most once per UTC-day job key, within its shared provider budget. Original links are available only under eligible metadata rights. The event pilot revalidates two specifically reviewed central-bank meeting windows, with as-announced dates, no inferred time, and a review hold if the original calendar changes. No report files are fetched or stored. Permissions expire after 30 days; retained metadata is limited to seven days since revalidation. The API routes are `/api/v1/reports?market=US` and `/api/v1/events?market=IN`. No source is enabled by default. [M5B status](docs/PROJECT_STATUS.md#m5b-reports-and-events-implementation)

### Local alert simulation

Apply the latest migration and seed the synthetic catalog using the earlier commands on a disposable loopback PostgreSQL database. Set `FINFETCH_AUTH_FIXTURES=true`, `FINFETCH_RESEARCH_FIXTURES=true` and `FINFETCH_ALERT_FIXTURES=true` in the local/test backend environment. From `backend/`:

```text
uv run --locked python -m finfetch.market.alert_worker seed --market US
uv run --locked python -m finfetch.market.alert_worker seed --market IN
```

Sign in using a verified fixture account, then open Watchlists → Alerts. Create a price alert using Synthetic Maple Grid (NASDAQ) crossing above USD 45, or a separate percentage movement rule. Advance the invented EOD sequence explicitly:

```text
uv run --locked python -m finfetch.market.alert_worker step --market US --step 1
uv run --locked python -m finfetch.market.alert_worker step --market US --step 2
```

Step 1 establishes a baseline and step 2 crosses the example threshold. Steps 3–6 exercise continued movement, re-arming and repeated crossings. For India, use the matching `--market IN` sequence and a threshold appropriate to INR. Each step accepts one simulated completed session into an independent synthetic dataset and drains bounded durable evaluation jobs. Repeating a step creates no duplicate jobs or notices. The six session dates are intentionally historical scenario dates and remain explicitly synthetic. To retry pending evaluation jobs use `alert_worker drain --market US`; the queue is shared across markets. Source grants expire after 30 days, with seven-day observation retention and independently checked catalog rights. Use a new disposable fixture database if a fresh simulation is needed.

The inbox is accessible through the signed-in Notifications control. Live equity price monitoring, issuer-event reminders and external email delivery remain gated. [M5C status](docs/PROJECT_STATUS.md#m5c-basic-alerts-and-notifications-implementation)

### Local M5 failure diagnostics

From `backend/`, with V2 configured for a disposable local/test loopback PostgreSQL database:

```text
uv run --locked python -m finfetch.market.maintenance status
```

The read-only command reports aggregate job states, expired leases, pending retries, quota deferrals, sanitized failure categories, provider budget counters and configured source freshness. It does not print job payloads, user information, credentials or provider response bodies. Existing refresh and alert-worker commands process due jobs using their recorded backoff and rights. A failed real calendar revalidation or stale source withholds upcoming dates until the source is checked again.

An explicit `prune-expired-metadata` subcommand removes expired approved-source news, report and event metadata in bounded batches under each row's recorded storage retention. News bookmark references to expired records follow the existing cascade policy. Run this only on the intended disposable V2 pilot database after reviewing the retention scope. The command leaves source grants and financial observation, alert and account records intact. There is no automatic production scheduler or external delivery in this phase.

### Local FinFetch AI conversations (M6A)

Apply the V2 migrations and use a local/test loopback PostgreSQL database, loopback frontend and verified local fixture account. Set `FINFETCH_AUTH_FIXTURES=true` and `FINFETCH_AI_FIXTURES=true` in the ignored V2 settings or process environment. Open FinFetch AI after signing in. Conversation history persists privately in PostgreSQL. Questions, synthetic context, edit/regenerate and streaming are exercised by deterministic educational fixtures. Each account can reserve four runs per minute and 30 per UTC day, with a shared local allowance of 30 per minute and 200 per day. Responses have a 35-second execution deadline and inactive run leases expire after 45 seconds.

Actual user conversations, private files, real financial data and grounding have no external inference path in M6A. The official Google GenAI SDK is installed for an isolated, fixed synthetic probe. Leave `FINFETCH_GEMINI_PROBE_ENABLED=false` until the owner confirms the dedicated Gemini Developer API project's unbilled tier and current quotas. After approval, configure `FINFETCH_GEMINI_API_KEY` and the confirmed `FINFETCH_GEMINI_VERIFIED_RPM`, `FINFETCH_GEMINI_VERIFIED_TPM` and `FINFETCH_GEMINI_VERIFIED_RPD` in the ignored V2 settings. Use the configured Flash-Lite model and explicitly enable the probe. From `backend/`:

```text
uv run --locked python -m finfetch.ai.provider
```

The probe sends a fixed non-sensitive question only, reserves one call per rolling 24 hours and reports a boolean result. The provider must have at least 512 input tokens/minute and a positive request allowance. No browser route enables this probe. No billing, grounding, attachment or private conversation transfer is enabled.

### Local contextual Ask AI (M6B)

On the disposable V2 test database, enable `FINFETCH_RESEARCH_FIXTURES=true` alongside the authentication and AI fixture settings. Seed the synthetic catalog, observations and any news, reports or events needed for the test using the earlier commands. Explicitly provision local AI-processing grants for the seeded fixture datasets from `backend/`:

```text
uv run --locked python -m finfetch.ai.fixtures
```

The command respects the current storage grant and leaves existing denials, revocations and expirations intact. It grants local processing only. The calculator handoff needs the AI fixture setting and uses user-entered hypothetical values. Contextual Ask AI opens an editable draft and starts a run only after Send. Verify a proposed screener filter before selecting Apply filters.

Application tool calls use a deterministic local Gemini-format transport. The separate native calculator roundtrip can be tested with `python -m finfetch.ai.provider --financial-tools` after the owner confirms the Free/unbilled tier and quotas and authorizes that fixed synthetic probe. It reserves two requests and up to 16,384 input tokens in a rolling 24-hour window shared with the M6A probe, with no automatic retry. Keep the probe disabled until then. No user, watchlist or source dataset content is sent by either probe.

### Local synthetic file attachments (M6C)

Apply the latest migration to a disposable loopback PostgreSQL database. Along with the M6A fixture settings, set `FINFETCH_ATTACHMENT_FIXTURES=true` to exercise chat-scoped uploads of synthetic, non-sensitive PDF, CSV, XLSX, PNG/JPG, TXT and DOCX files. Use only invented samples. Attachment capability defaults to false and is unavailable outside the isolated loopback fixture configuration. Files are parsed in short-lived processes. The local test storage uses private, transactionally scoped PostgreSQL bytes and metadata. Images are re-encoded without original metadata. No hosted object storage or provider file API is configured.

The composer supports three files, up to 3 MiB each, 100 MiB per account, and 20 selected PDF pages per message. Use Details to select pages or a spreadsheet sheet and a range of up to 400 cells. Local outcomes contain deterministic numeric totals or explicitly labeled text previews. PDF and image visual interpretation and arbitrary document question answering require approved live inference. Attachments are scoped to the current conversation and the user explicitly selects Send.

Unused files expire after 24 hours. Sending or regenerating extends retention to seven days after accepted use. Deleting a file removes its bytes and selected-scope metadata and withholds affected responses. In the local database, deleting a conversation or purging the account cascades to owned files. Run the bounded local cleanup command periodically for expired files, or use it manually during fixture verification:

```text
uv run --locked python -m finfetch.ai.attachments
```

The separate `uv run --locked python -m finfetch.ai.provider --multimodal` probe is restricted to a generated blank PDF, red image and two synthetic numeric cells. It shares the existing verified-free project reservation gate and reserves one request and 8,192 input tokens. Keep it disabled until the owner authorizes the probe. No uploads, user questions or private data reach that path. Keep public upload and private document processing disabled until storage, malware controls, privacy requirements and project permissions are verified.

### Local structured FinFetch AI responses (M6D)

Use the isolated M6B/M6C fixture setup and migration head. FinFetch presents exact server-projected financial values, source details, selected file references and supported historical chart data. Source and file permissions are checked again when history, saved responses or export actions are requested. Related questions prefill an editable draft. The user explicitly sends the question.

For FinFetch-created synthetic market fixtures only, explicitly provision the separate local export operation using the same verified fixture database:

```text
uv run --locked python -m finfetch.ai.fixtures --export
```

This respects existing current rights versions, denials, revocations and expiration. Other providers remain gated. Copy and text download use the server-authorized response projection; saving stores an owned marker on the existing response, subject to its current evidence and retention. Private file processing and live Gemini inference remain disabled.

The signed-in `/library` workspace uses verified local accounts and the existing synthetic research and AI gates. It lists saved screens, comparisons, news and report bookmarks, notes, saved responses, conversations and explicitly saved files. Notes and references are private to the owner. Reopening research rechecks source rights and preserves the saved query specification; an unavailable reference can be removed. The Files category manages Library and chat-only files, previews validated synthetic inputs, downloads their stored bytes and shows account usage (100 MiB and 100 files). Save to Library explicitly promotes the existing file. It remains until deletion or account purge and can be selected in other owned conversations. Removing a Library file from a draft only detaches it. Deleting a file invalidates its references and affected saved AI responses across chats.

Chat-only file expiry remains 24 hours for unused drafts and seven days after last admitted use. Preview, download and listing do not extend that deadline. `python -m finfetch.ai.attachments` with the isolated local V2 configuration processes a bounded expiry-cleanup batch. Newly validated synthetic uploads preserve the original bytes once, with images sanitized for preview and analysis on demand. Legacy PNG/JPEG files contain sanitized stored bytes and are labeled for download. File processing uses local fixtures only; hosted storage, sensitive uploads and live inference remain gated. Active database deletion does not erase already downloaded copies or guarantee immediate physical erasure from PostgreSQL WAL or retained backups.

### Local admin workspace

On a disposable V2 loopback PostgreSQL database, apply the latest migration and set `FINFETCH_AUTH_FIXTURES=true` and `FINFETCH_ADMIN_FIXTURES=true`. Bind Next.js and FastAPI to loopback and keep the workspace local. From `backend/`, grant or remove admin access for a verified local account using its UUID from the isolated database.

```text
uv run --locked python -m finfetch.admin.provision grant ACCOUNT_UUID
uv run --locked python -m finfetch.admin.provision revoke ACCOUNT_UUID
```

Sign in again after a role change, then open `/admin`. Local roles default to User. The workspace exposes sanitized operational views and audited session revocation or eligible dataset toggles. Source qualification and rights remain enforced. Feedback intake accepts a category from a verified local account and presents only the category and timestamp in Overview.

### Local operational recovery

Use the isolated V2 database and the local administrator setup above. Check `/health/live` and `/health/ready` on the backend. If readiness fails, verify the database and Alembic revision before operating the queue. Provider health and coverage appear in Admin Data.

| Situation | Recovery |
| --- | --- |
| Provider outage or source-rights change | In **Data**, suspend the affected provider or disable the specific dataset. A suspension withholds provider data and pauses new claims. Workers recheck rights before storing results from in-flight requests. Review authorization and evidence before resuming a provider. Disabled datasets stay disabled. |
| Quota exhaustion or throttling | Check UTC budget windows and the next eligible time. Adjust provider limits within the approved application maximums or clear an override to restore its default. Counters, upstream cooldowns and the incremental request reserve remain enforced. An indefinite cooldown requires a separate policy review. |
| Failed or interrupted job | Check the latest safe reason, attempt count and lease state in **Jobs**. Let the worker reclaim expired leases. After resolving the cause, confirm **Retry job** for an eligible failure. This queues one capped retry cycle on the original job with its existing identity, payload and next eligible time. Start the same worker that normally handles that job. Invalid jobs, superseded source refreshes and unconfirmed deletion jobs require investigation. |
| Retention or account deletion backlog | Confirm **Schedule cleanup** in **Jobs**, then run the local cleanup worker. It processes confirmed account deletions, expired chat-scoped files and expired qualified source metadata in bounded batches. Account deletion and the existing file lifecycle determine eligibility. Saved Library files on active accounts follow their existing deletion policy. Review the resulting job status and sanitized counts. |

From `backend/`, process one queued cleanup or use one external **local** scheduler to schedule and process a bounded batch. The scheduler can call `tick` every few minutes. Scheduling deduplicates hourly and while cleanup is pending or running. There is no work scheduled from a web replica. A local scheduler job is intentionally not installed by the application.

```text
uv run --locked python -m finfetch.admin.cleanup run
uv run --locked python -m finfetch.admin.cleanup tick
```

Use `schedule` to enqueue without processing. CLI scheduling is audited as a local operator action. Each successful cleanup step commits independently, so a recovered batch continues from the records that are still eligible. Handling of PostgreSQL backups and WAL follows separately approved retention and recovery requirements. Hosted admin and scheduled cleanup remain gated.

## Verification

From `backend/`, run:

```text
uv lock --check
uv run --locked ruff check finfetch migrations tests
uv run --locked ruff format --check finfetch migrations tests
uv run --locked mypy
uv run --locked pytest -m "not integration"
```

For the PostgreSQL integration and Playwright checks, set `FINFETCH_DATABASE_URL` as a process variable directed at a separate test database. Apply `uv run --locked alembic upgrade head` and run `uv run --locked alembic check` and `uv run --locked pytest`. In the same environment, set `FINFETCH_APP_ENV=test`, `FINFETCH_APP_ORIGIN=http://127.0.0.1:3100`, and `FINFETCH_BACKEND_ORIGIN=http://127.0.0.1:8100`. Then run these commands from `frontend/`:

```text
npm run lint
npm run format:check
npm run typecheck
npm test
npm run build
npx --no-install playwright install chromium
npm run test:e2e
```

For the additional attachment and Library-file browser journeys, set `FINFETCH_ATTACHMENT_FIXTURES=true` in the isolated test environment and run `npx --no-install playwright test tests/e2e/attachments.spec.ts tests/e2e/library-files.spec.ts`. Run the default regression first with attachments disabled.

For the isolated admin browser journey, set `FINFETCH_ADMIN_FIXTURES=true` and `FINFETCH_RESEARCH_FIXTURES=true` in the test environment. Run `uv run --locked python -m finfetch.market.worker seed` from `backend/`, then `npx --no-install playwright test tests/e2e/admin.spec.ts` from `frontend/`. The default browser suite checks that administration is unavailable with the fixture flag off.

Playwright starts the production frontend on 3100 and backend on 8100. Build with the test backend origin first because Next.js sets rewrites at build time. Install browser system libraries where needed. Run `npm --prefix frontend audit --audit-level=high`, `uv run --project backend --locked pip-audit --strict` and `python .github/scripts/scan_workspace.py` from the repository root for the dependency and redacted source checks. CI uses its own disposable PostgreSQL database and scans V2 commit history. See [PROJECT_STATUS.md](docs/PROJECT_STATUS.md) for verification results and release blockers.

## V1 preservation

The historical V1 tree is anchored at `cf3ffdea948e3e98711050abc902060e07a9fdfd`. Keep its MongoDB isolated. The [M0A audit](docs/FinFetch_V2_M0A_Audit.md) records credential remediation and tag gates. The [M0B report](docs/FinFetch_V2_M0B_Feasibility.md) records market-data, AI and production infrastructure gates.
