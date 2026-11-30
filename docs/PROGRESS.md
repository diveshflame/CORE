# Progress Log

## M0 - Project skeleton - 2026-12-01 00:21
- Done: Verified repository skeleton, FastAPI `/health` and `/api/health`, Vite React frontend ("Backend connected"), `README.md`, `.env.example`, `.gitignore`, and `AGENTS.md`. Updated `backend/app/config.py` to resolve the repository root `.env` regardless of working directory. Installed Python 3.11.9 and created `backend/.venv` with `backend/requirements.txt`.
- Command run: `cd backend && uvicorn app.main:app --port 8000` + `curl -s http://localhost:8000/api/health`; `cd frontend && npm run build`
- Result: Pass — `GET /api/health` returned `200 OK` with `{"status":"ok","service":"core-backend"}`; frontend `tsc -b && vite build` succeeded (16 modules, 207ms).
- Notes/assumptions: Switched from local `build` branch (same commit as `main`) to `build/m0` so stacked milestone branches follow the `build/<milestone>` convention.

## M1 - Seed data and database - 2026-12-01 00:26
- Done: Added PostgreSQL SQLAlchemy ORM schema (`backend/db/models.py`), engine/session helpers (`backend/db/session.py`), `FactoryStore` protocol and `PostgresFactoryStore` implementation (`backend/db/storage.py`), idempotent seed script (`backend/db/seed.py`), simulated factory seed datasets in `data/seed/` (machines, alarms, suppliers, inventory, approved alternates, maintenance history, work orders), `pytest.ini`, and `tests/test_seed.py`. Includes CNC K-402 (Bay 08-B), Alarm E-914 with exact wireframe sensor readings, Incident #8821 plus 4 similar-but-different incidents (#8765, #8712, #8640, #8590), SKF-7014 (stock 3, Warehouse Bay 14-B), SR-402 (stock 12), and out-of-stock parts (`SKF-7014-HV`, `INV-600A`, `BLT-550`) with engineering-approved in-stock alternates.
- Command run: `.\backend\.venv\Scripts\python.exe -m backend.db.seed` and `.\backend\.venv\Scripts\pytest.exe tests\test_seed.py -q` (run twice to verify idempotency)
- Result: Pass — `Seeded C.O.R.E. database successfully: machines=3, alarms=4, suppliers=4, inventory=10, approved_alternates=4, maintenance_history=5, work_orders=2`; `5 passed in 0.60s`.
- Notes/assumptions:
  - Added `pytest>=8.3.0,<10.0.0` to `backend/requirements.txt` because M1+ Done commands require `pytest`.
  - Seeded only historical `COMPLETED` work orders (`WO-8821`, `WO-8712`) and left `WO-9042` and `part_reservations` empty so the live K-402 draft/approval flow starts clean for M2 and M6.
  - Added `PartReservation` table and `FactoryStore` interface upfront so M2 tools and M6 approval endpoints can use them without schema churn and remain swappable for Cloud SQL later.
