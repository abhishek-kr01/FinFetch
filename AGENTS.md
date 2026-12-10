# FinFetch engineering instructions

## Before starting work

- Read the [PRD](docs/FinFetch_V2_PRD.md), [TRD](docs/FinFetch_V2_TRD.md), [System Design](docs/FinFetch_V2_System_Design.md), [Implementation Roadmap](docs/FinFetch_V2_Implementation_Roadmap.md) and [PROJECT_STATUS.md](docs/PROJECT_STATUS.md). Inspect the current implementation. Consult the [M0A audit](docs/FinFetch_V2_M0A_Audit.md) for legacy security and the [M0B report](docs/FinFetch_V2_M0B_Feasibility.md) for feasibility and release gates.
- Confirm the approved milestone, prerequisites, requested changes and verification plan. Stop at the review gate and obtain explicit approval before moving to the next phase. Record open decisions in PROJECT_STATUS.md.

## Product and design

- Build an accessible, simple financial research workspace for India and the US. Integrate US data first, then India, subject to source rights and feasibility. Keep the six primary destinations and progress from summary to detail.
- Favor clear navigation, consistent typography and spacing, one obvious primary action, and progressive disclosure for expert tasks. Maintain a small shared design system for desktop, tablet and mobile, including light, dark and system themes and WCAG 2.2 AA.
- For each approved phase, identify new screens, layouts, components or significant interaction changes. Automatically present a self-contained Stitch prompt for affected UI, following [System Design §4.2](docs/FinFetch_V2_System_Design.md). Propose and seek approval for any missing visual baseline. The owner runs Stitch and supplies approved designs. Pause affected UI work until approval. Backend-only and other independent work may proceed within the approved phase. Reuse approved patterns for routine changes.
- Inspect approved screenshots and exports as design references before coding. Verify the implemented behavior, responsive layout, themes, keyboard use, accessibility, data states and visual consistency. Extend shared tokens and components when a current requirement needs them.
- Include email/password, Google OAuth, verification and recovery. Include AI document uploads and web grounding where free provider capabilities, privacy and usage rights support them. Keep calculators to the approved core.
- RAG, GraphRAG, embeddings, vector databases, semantic document retrieval, autonomous multi-agent systems, portfolios, wallets, broker integrations, automated trading and subscription billing are outside V2. Get approval before changing scope, including when dropping a required capability.

## Architecture and code

- Use Next.js App Router with strict TypeScript, Tailwind/shadcn and the frontend libraries specified in the TRD. Use Python with FastAPI/Pydantic, PostgreSQL, async SQLAlchemy, Alembic and HTTPX. Keep one modular backend, same-origin versioned REST, SQL-backed jobs when needed and SSE for AI. Use native Gemini tools and private storage only after feasibility and permissions are verified.
- Keep routes thin and place domain logic in shared services used by API routes, worker handlers and AI tools. Validate contracts and ownership on the server. Keep changes small, reuse established code and pin builds with lockfiles. Finalize physical schemas and executable API contracts one phase at a time. Add dependencies, abstractions or documentation only for a demonstrated need.
- V2 setup uses `frontend/package-lock.json` with npm and `backend/uv.lock` with uv. Read the [local setup](README.md) for V2 entry points and isolated tests. Keep V2 backend settings in the process environment or the ignored `backend/.env.v2` file.
- Use a fresh V2 PostgreSQL database. V1 MongoDB remains separate and receives no writes from V2. Import no V1 application data.

## Security and financial integrity

- Use free APIs and authorized free data sources only. Require evidence for the specific use, including display, storage, derivation, export and AI processing. If approval, provenance or freshness is missing, show unavailable or explicitly permitted stale data. Label synthetic fixtures and demo data clearly.
- Never expose credentials, private records or backups in Git, builds, reports, logs or prompts. Use runtime secrets, redacted diagnostics, secure sessions and CSRF protection, server-side ownership/roles, quotas and validated inputs. Gate file and URL handling and keep AI tools read-only.
- Preserve instrument identity, currency, units, periods, as-of time and source. Use deterministic decimal calculations and test missing data, adjustments and provider failure.

## Git and verification

- Keep `main` stable and use `dev` for V2. Verify refs and repository settings before editing them. Preserve the verified V1 commit for `v1.0.0` after security disposition and approval. Reserve `v2.0.0` for the approved stable release.
- Do not commit, push, merge, deploy, publish or tag without authorization. History rewrites, destructive operations, deployment changes and paid dependencies require explicit approval. Keep private files and generated artifacts out of Git.
- Verify applicable lint, types, tests, build, migrations, auth/ownership, data accuracy and dependency/secret scans. Cover critical user journeys, WCAG 2.2 AA goals, responsive layout and keyboard use. Log exact outcomes and blocked checks without claiming unverified coverage.
- Update PROJECT_STATUS.md after each phase with completed work, design references where applicable, decisions, verification evidence, blockers and the next approval gate. Maintain a single root `docs/` and update detailed plans for approved changes.
