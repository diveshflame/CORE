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
- [ ] Seed data (simulated factory equipment, manuals, inventory, history)
- [ ] Tools (manual search, history lookup, inventory & alternates, work order draft)
- [ ] ADK agent (reasoning loop & tool orchestration)
- [ ] Retrieval (manual / SOP indexing and search)
- [ ] Voice (Gemini Live API integration)
- [ ] Dashboard (technician UI & human-in-the-loop work order approval)
- [ ] Deploy (Cloud Run & production config)
