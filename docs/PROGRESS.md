# Progress Log

## M0 - Project skeleton - 2026-12-01 00:21
- Done: Verified repository skeleton, FastAPI `/health` and `/api/health`, Vite React frontend ("Backend connected"), `README.md`, `.env.example`, `.gitignore`, and `AGENTS.md`. Updated `backend/app/config.py` to resolve the repository root `.env` regardless of working directory. Installed Python 3.11.9 and created `backend/.venv` with `backend/requirements.txt`.
- Command run: `cd backend && uvicorn app.main:app --port 8000` + `curl -s http://localhost:8000/api/health`; `cd frontend && npm run build`
- Result: Pass — `GET /api/health` returned `200 OK` with `{"status":"ok","service":"core-backend"}`; frontend `tsc -b && vite build` succeeded (16 modules, 207ms).
- Notes/assumptions: Switched from local `build` branch (same commit as `main`) to `build/m0` so stacked milestone branches follow the `build/<milestone>` convention.
