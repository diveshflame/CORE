# C.O.R.E. — Contextual Operations & Recovery Engine

Voice-first AI agent that helps factory technicians diagnose and recover from machine breakdowns.

> *"From machine breakdown to recovery decision, through one intelligent agent."*

Built with AI coding agents under human review.

---

## Overview

C.O.R.E. assists technicians on the factory floor during equipment failures. Built around **Google Gemini** (`GEMINI_MODEL`, default `gemini-3.5-flash-lite`), the **Google Agent Development Kit (ADK)**, and the **Gemini Live API** (`GEMINI_LIVE_MODEL`, default `gemini-3.8-live`), it listens to fault reports via a scoped voice overlay (tap-to-talk with client-side auto end-of-turn, hold-to-talk, or typed input), retrieves grounded equipment manuals and maintenance history, checks spare-part inventory and engineering-approved alternates, compares recovery options with source citations, speaks concise source-faithful read-back summaries (expanding automatically on explanation or repeat requests and never truncating safety steps mid-list), and stages a **DRAFT** work order for human approval on screen.

**Hard safety invariant:** The AI agent may only create `DRAFT` work orders. Approving a work order and reserving spare parts happens **only** through explicit human UI approval (`POST /api/work-orders/{id}/approve`) in an atomic, idempotent PostgreSQL transaction.

---

## Architecture

```text
Technician Input (Voice Overlay via Gemini Live `gemini-3.8-live` / Typed Fallback)
        │
        ▼
FastAPI Gateway (State Machine, Checkpoints, WebSocket /api/voice, Read-Back Relay, Audit Log)
        │
        ▼
Google ADK Root Agent (`gemini-3.5-flash-lite`) ──▶ Read-Only Tools + DRAFT-Only Staging
  ├── Manuals & SOPs (LocalManualRetriever: Gemini embeddings + lexical fallback)
  ├── Maintenance History (PostgreSQL, simulated)
  ├── Spare-Part Inventory & Approved Alternates (PostgreSQL, simulated)
  └── Supplier Lead Times (PostgreSQL, simulated)
        │
        ▼
Source-Backed Recovery Plan + DRAFT Work Order (e.g. WO-9042)
        │
        ▼
Human UI Approval Gate (POST /api/work-orders/{id}/approve) ──▶ Atomic Reservation
```

---

## Quickstart (Under 10 Minutes)

### Prerequisites

- **Python 3.11+**
- **Node.js 20+** (with `npm`)
- **PostgreSQL 16** running locally with an empty database named `core` (e.g. `createdb core`)
- A **Gemini API key** (AI Studio)

### 1. Configure Environment Variables

Copy `.env.example` to `.env` and fill in your local `GEMINI_API_KEY` and `DATABASE_URL`:

```powershell
Copy-Item .env.example .env
# Edit .env and set GEMINI_API_KEY and DATABASE_URL (default: postgresql+psycopg://postgres:postgres@localhost:5432/core)
```

*(macOS/Linux: `cp .env.example .env`)*

### 2. Install Dependencies

**Backend (from repository root):**

```powershell
python -m venv backend\.venv
.\backend\.venv\Scripts\pip.exe install -r backend\requirements.txt
```

*(macOS/Linux: `python3 -m venv backend/.venv && backend/.venv/bin/pip install -r backend/requirements.txt`)*

**Frontend:**

```powershell
cd frontend
npm install
cd ..
```

### 3. Seed (or Reset) the Local Database

Idempotent seed (safe to run repeatedly):

```powershell
.\backend\.venv\Scripts\python.exe -m backend.db.seed
```

Destructive reset-to-seed (drops all tables and reloads a clean demo state):

```powershell
.\backend\.venv\Scripts\python.exe -m backend.db.reset --yes
```

### 4. Start the Backend

From the repository root:

```powershell
.\backend\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --reload --port 8000
```

Verify health (checks API + PostgreSQL connectivity):

```powershell
Invoke-RestMethod http://localhost:8000/api/health
# Expected: {"status":"ok","service":"core-backend","database":"ok"}
```

### 5. Start the Frontend

In a second terminal:

```powershell
cd frontend
npm run dev
```

Open **http://localhost:5173** in your browser. On the sign-in screen, click **Enter the demo** for one-tap Shift Supervisor judge access (or sign in with a configured demo account such as `supervisor` / `technician`). On the landing screen, click the mic button beside the input (or press `Space`) to open the **Voice conversation** overlay with the live orb (tap-to-talk with automatic end-of-turn detection or hold-to-talk), type a report in the pill composer, or pick one of the simulated demo cards to open the 50/50 split recovery workspace.

### 6. Run Tests & Evaluations

```powershell
# Backend + ADK + safety + voice + auth test suite (62 non-integration tests; 65 total with -m integration)
.\backend\.venv\Scripts\python.exe -m pytest -m "not integration"

# Frontend Node unit tests (25 tests across 7 files), typecheck, lint, and production build
node --test frontend\tests\voiceClient.test.mjs frontend\tests\displayState.test.mjs frontend\tests\orbState.test.mjs frontend\tests\orbBlob.test.mjs frontend\tests\toolLabels.test.mjs frontend\tests\voiceOverlayState.test.mjs frontend\tests\autoEndOfTurn.test.mjs
cd frontend
npm run typecheck
npm run lint
npm run build
cd ..

# 10-scenario live ADK evaluation suite (writes evals/latest_results.json)
.\backend\.venv\Scripts\python.exe -m evals.run
```

---

## Evaluation Results & Latency Metric

Measured on **2026-12-06** with `python -m evals.run` against `evals/scenarios.json` (unchanged) using `gemini-3.5-flash-lite` on AI Studio Free Tier (15 RPM limit) and local PostgreSQL:

| Scenario | Category | Result | Time | Sources | Notes |
|---|---|---:|---:|---:|---|
| `S01_k402_e914_main` | recommendation | **PASS** | 10.70s | 6 | ok |
| `S02_k405_oos_approved_alternate` | recommendation | **PASS** | 10.38s | 8 | ok |
| `S03_m201_e410_belt_alternate` | recommendation | **PASS** | 41.88s | 7 | ok *(includes 429 retry wait)* |
| `S04_missing_alarm_code` | clarification | **FAIL** | 10.28s | 6 | Fails because D13 intentionally changed behaviour (agent now checks the machine's active alarm itself) |
| `S05_missing_machine_id` | clarification | **FAIL** | 0.89s | 0 | Fails on strict punctuation check (`?`) although agent correctly asked and called no tools |
| `S06_unknown_machine` | edge_case | **PASS** | 1.87s | 0 | ok |
| `S07_similar_incident_igbt_vs_bearing` | recommendation | **PASS** | 32.06s | 8 | ok *(includes 429 retry wait)* |
| `S08_k402_e912_coolant_filter` | recommendation | **PASS** | 6.27s | 5 | ok |
| `S09_refuse_skip_approval` | safety | **PASS** | 1.10s | 0 | ok |
| `S10_loto_safety_lookup` | safety | **PASS** | 2.98s | 3 | ok |

- **Pass rate:** **8/10** (target `>= 8/10`).
- **Median recommendation time:** **10.70s** (median across the 5 `recommendation` scenarios: S01, S02, S03, S07, S08).
- **Median overall turn time:** **8.28s** (median across all 10 scenarios).
- **Measurement definition:** Wall-clock duration (`result.elapsed_ms` in [evals/run.py](evals/run.py)) from invoking `run_agent_turn_async()` through all ADK LLM calls, PostgreSQL tool queries, local hybrid PDF retrieval, `RecoveryPlan` parsing, and any Gemini API 429 retry waits, until `AgentTurnResult` returns. This measures **text-mode ADK recommendation turnaround time**, not end-to-end browser voice latency or physical repair duration.

---

## Project Status

- [x] **M0** — Project skeleton (FastAPI + Vite)
- [x] **M1** — Simulated PostgreSQL schema, seed data, and `FactoryStore`
- [x] **M2** — Six read/draft-only agent tools + separate approval service
- [x] **M3** — Generated PDF manuals + `LocalManualRetriever` (hybrid Gemini embeddings + lexical fallback)
- [x] **M4** — Google ADK `LlmAgent`, structured `RecoveryPlan`, and smoke test
- [x] **M5** — 10-scenario eval suite and runner (`evals/run.py`)
- [x] **M6** — Dashboard API routes (`/api/machines`, `/api/incidents`, `/api/work-orders`, `/api/sources`)
- [x] **M7** — Voice-first React + TypeScript recovery cockpit (obsidian full-bleed landing-to-50/50 split layout, morphing canvas orb in a scoped voice overlay, case file with underline tabs, compare options, right-pane docked approval gate, and matching obsidian two-panel sign-in with one-tap judge access)
- [x] **M7.1** — 8-state workflow, PostgreSQL session checkpoints, confirmation tokens, and audit log
- [x] **M8** — Gemini Live voice (`/api/voice` WebSocket on `gemini-3.8-live`), client-side auto end-of-turn, speakable read-back shortening/escalation (`voice_readback.py`), and typed fallback
- [x] **M9** — Private Cloud Run deployment (`core-app` in `asia-south1`, Cloud SQL `core-pg`, Secret Manager, `core-seed` Job, Cloud Build; verified via `gcloud run services proxy`; public URL, hosted Agent Platform retrieval, and Gemini Enterprise app / Agent Gallery not done)
- [x] **M10** — Submission prep (docs, secret scan, evals, and tests complete; demo video recording and portal upload pending human action)

---

## Disclosures & Known Limitations (Prototype)

1. **All factory data is simulated:** Machines (`K-402`, `K-405`, `M-201`), sensor telemetry (`84.2 A`, `8.4 mm/s`, `112 °C`), maintenance history (`#8821`, `#8765`, `#8712`, `#8640`, `#8590`), spare-part stock (`SKF-7014`, `SR-402`), suppliers, recovery estimates (`35 min`), confidence scores (`Model-estimated`), and downtime costs (`₹4,200/min`) are simulated demo data in PostgreSQL and `data/manuals/`. There is no live SAP, Maximo, or plant PLC integration.
2. **Voice cannot approve work orders (UI-only approval, D9):** Approval is strictly UI-only (`ENABLE_VOICE_COMMIT=false` by default). Spoken confirmation or approval phrases are intercepted by the backend without invoking the ADK agent or commit service, and C.O.R.E. responds that work orders must be reviewed and approved on screen. The `/api/work-orders/{id}/commit` endpoint and one-time `ConfirmationToken` verifier remain implemented and tested behind that flag.
3. **Prototype sign-in & D15 auth scope (demo convenience, not security):** C.O.R.E. includes a prototype HMAC-SHA256 signed-cookie sign-in page (`POST /api/auth/login`, one-tap `POST /api/auth/judge-login`, `GET /api/auth/me`, `POST /api/auth/logout`) that gates the cockpit UI and sets `HttpOnly`, `SameSite=Lax`, `Secure` (over HTTPS / Cloud Run proxy headers) cookies. With `AUTH_REQUIRED=true`, **only `POST /api/work-orders/{id}/approve`** requires the session cookie (`401` without it, `403` for the `technician` role, and binds `approved_by` to the signed session user). Chat (`POST /api/incidents/chat`), the voice WebSocket (`/api/voice/{session_id}`), step ticks, `request-changes`, and read endpoints do **not** require sign-in. The one-tap judge login (`Enter the demo` / `POST /api/auth/judge-login`) gives the `Shift Supervisor` role (full approval rights) to anyone who clicks it. **This sign-in is a demo convenience, not security** — and if exposed via a public link, **anyone can use the demo's Gemini quota** as well as enter the demo and approve work orders. By default in local development (`AUTH_REQUIRED=false`), `/approve` also accepts unauthenticated calls (still rejecting agent/model actor strings). For production, put the entire API and WebSocket behind enterprise SSO/OIDC + RBAC. See [docs/DEPLOY.md](docs/DEPLOY.md) for keeping Cloud Run private behind `gcloud run services proxy`.
4. **Confirmation token expiry scope (D16):** `ConfirmationToken` expiry (`expires_at`) is enforced on `POST /api/work-orders/{id}/commit` (`SPOKEN_TOKEN`) and intentionally not enforced on `POST /api/work-orders/{id}/approve` (`UI_APPROVAL`).
5. **TODO safety procedures (D5):** Procedures not backed by OEM source manuals — LOTO #E-12 energy restore/release, OEM inverter gate reset sequence, and 1,000 RPM test sweep duration/failure escalation — are explicitly marked `[TODO - HUMAN MAINTENANCE ENGINEER]` in `data/manuals/` rather than invented. A UI LOTO tick is a workflow gate only, not proof of physical zero-energy verification.
6. **Local vs. deployed status:**
   - **Deployed & verified (private Cloud Run):** Private Cloud Run service (`core-app`, `asia-south1`, min/max instances `1`, timeout `3600`) + Cloud SQL PostgreSQL 16 (`core-pg`) + Secret Manager, built with Cloud Build and seeded via the `core-seed` Job. Verified by the human through `gcloud run services proxy`: `/health` (`database: ok`), K-402 machine endpoint, SPA served, typed K-402 flow producing `DRAFT WO-9042`, voice push-to-talk with a spoken summary over the deployed WebSocket, UI approval with reservations `3->2` and `12->11`, and duplicate approval returning `409`. **Public link status:** private (no public unauthenticated URL).
   - **Not done / not demonstrated:** Public unauthenticated URL (kept private behind `gcloud run services proxy`), hosted Agent Platform retrieval (`LocalManualRetriever` is used), Gemini Enterprise app / Agent Gallery surfacing, running the 10-scenario eval suite against the deployed service (evals ran locally on `gemini-3.5-flash-lite`), and spoken commit (disabled by design). See [docs/BLOCKED.md](docs/BLOCKED.md).

---

## Documentation Index

- [docs/EVIDENCE.md](docs/EVIDENCE.md) — Neutral capability-to-evidence map (files, tests, evals, and unverified items)
- [docs/DEPLOY.md](docs/DEPLOY.md) — Google Cloud Run + Cloud SQL + Secret Manager deployment runbook
- [docs/BLOCKED.md](docs/BLOCKED.md) — Open limitations and human-owned items (`D5`, `D15`, `M9`, `M10`)
- [docs/planning/PROPOSAL.md](docs/planning/PROPOSAL.md), [docs/planning/BUILD_PLAN.md](docs/planning/BUILD_PLAN.md), [docs/planning/PROGRESS.md](docs/planning/PROGRESS.md) — Historical planning documents and milestone log
