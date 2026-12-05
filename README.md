# C.O.R.E. — Contextual Operations & Recovery Engine

Voice-first AI agent that helps factory technicians diagnose and recover from machine breakdowns.

## Overview

C.O.R.E. assists technicians on the factory floor during equipment failures. Built around Google Gemini, the Google Agent Development Kit (ADK), and the Gemini Live API, it listens to failure reports, searches equipment manuals and maintenance history, checks spare-part inventory and approved alternates, recommends a sourced recovery plan, and drafts a work order for human approval. All factory data is simulated for the prototype.

## Architecture

```
Technician Input (Voice / Text)
        │
        ▼
Gemini Reasoning Engine (ADK + Gemini Live API)
        │
        ▼
Enterprise Data (Simulated)
  ├── Manuals & SOPs
  ├── Maintenance History
  ├── Spare-Part Inventory
  └── Approved Suppliers & Alternates
        │
        ▼
Recommended Recovery Plan (with Sources)
        │
        ▼
Human Approval Gate ──▶ Drafted Work Order
```

## Run locally

### Backend

```bash
cd backend
python -m venv .venv
# Windows (PowerShell): .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Verify the backend at `http://localhost:8000/health`.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.

## Project status

- [x] Skeleton (repo structure, FastAPI + Vite hello world)
- [x] Seed data (simulated factory equipment, manuals, inventory, history)
- [x] Tools (manual search, history lookup, inventory & alternates, work order draft)
- [x] ADK agent (reasoning loop & tool orchestration)
- [x] Retrieval (manual / SOP indexing and search)
- [x] Dashboard (technician UI, stateful workflow, & human-in-the-loop work order approval)
- [ ] Voice (Gemini Live API integration — M8)
- [ ] Deploy (Cloud Run & production config — M9)

## Known limitations (demo-only)

- **No authentication / RBAC on `/approve` (D15):** `POST /api/work-orders/{id}/approve` does not authenticate the caller or verify role/session identity; `approved_by` is accepted as free text from the request body (with only a guard rejecting agent/model actor strings). For production, this endpoint must be protected behind authenticated SSO/session identity and role-based authorization (e.g., licensed maintenance lead).
- **Confirmation token expiry scope — design decision (D16):** One-time `ConfirmationToken` expiry (`expires_at`) and spoken phrase verification are enforced on `POST /api/work-orders/{id}/commit` (`auth_mode="SPOKEN_TOKEN"`), and intentionally **not** enforced on the human UI button endpoint `POST /api/work-orders/{id}/approve` (`auth_mode="UI_APPROVAL"`). This allows a technician reviewing a staged draft in the dashboard to approve it after inspecting physical equipment without hitting a short voice-token timeout, while keeping voice-triggered commits strictly bound to an unexpired one-time token.
- **UI-only approval / spoken confirmation disabled (D9):** Approval is UI-only; spoken confirmation is not enabled. D9 closed as not implemented. Spoken confirmation or approval phrases are intercepted by the backend without invoking the ADK agent or commit service, and C.O.R.E. responds that work orders must be reviewed and approved on screen. The `/commit` backend endpoint and token verification service remain in place behind `ENABLE_VOICE_COMMIT=false` (default off).
- **Simulated plant data & TODO safety procedures:** All factory telemetry, inventory, and maintenance history are simulated. Procedures not backed by source manuals (LOTO #E-12 restore/release, OEM inverter gate reset sequence, and 1,000 RPM test sweep duration/failure escalation) are marked `[TODO - HUMAN MAINTENANCE ENGINEER]` in `data/manuals/` rather than invented.
