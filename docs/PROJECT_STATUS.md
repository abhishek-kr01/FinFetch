# FinFetch V2 project status

**Updated 10 December 2026**

M0A closure, M0B findings, and M1A closure and System Design reconciliation are owner-approved. The owner authorized a local M0–M1A commit on `dev` and authorized M1B to start with visual direction for review. Credential rotation, V1 deployment and history disposition, and V1 tag approval remain open.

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
| M1B · Design system and shells | Authorized for visual direction review | Approve the visual foundation before preparing Stitch prompts. Approve the resulting designs before affected UI work. |
| M1C · Account lifecycle | Pending | Accepted M1B and account design, isolated test mail, and validated OAuth settings. |
| M1D · Integration baseline | Pending | Accepted account contract and approved staging scope. |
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
| Project owner | Approve the M1B visual direction and resulting Stitch designs. Authorize any remote Git activity and free staging separately. | M1B UI work is design-gated. Hosted CI and hosting verification await authorized Git and staging activity. |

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

**Next approval gate.** M1B starts with a proposal for visual identity, colors, typography, themes and the minimal design foundation. After visual approval, prepare the focused Stitch sequence and prompts. Wait for approved Stitch designs before affected UI implementation. Account flows remain M1C and integration verification remains M1D.

## Phase update format

After every implementation phase, update this file with the phase and date, authorization and source revision, completed work, approved design references where applicable, verification commands and outcomes, decisions, unresolved defects and the next review gate. Label local and hosted evidence. Link supporting evidence in the smallest useful form. Keep plans and status in this root `docs/`.
