# AGENTS.md

## Project
C.O.R.E. (Contextual Operations & Recovery Engine): a voice-first AI agent that
helps technicians recover from machine breakdowns. Hackathon prototype,
due Dec 6. All factory data is simulated.

## Stack
- Backend: Python 3.11, FastAPI, SQLAlchemy, PostgreSQL
- Agent: Google ADK + Gemini; voice via Gemini Live API
- Frontend: React + TypeScript (Vite)
- Deploy target: Google Cloud Run

## Structure
- backend/app: FastAPI app. backend/agents: ADK agent. backend/tools: one file per agent tool.
- frontend/src: dashboard components. data/: manuals and seed data.

## Rules
- Never commit secrets; read config from env vars (see .env.example).
- Keep Google-specific settings (project, API key, Vertex vs AI Studio) in config only.
- Retrieval and storage go behind small interfaces so we can swap local versions for Google Cloud ones.
- The agent may only create DRAFT work orders. Approval happens only through the
  UI approval endpoint, never from an agent tool.
- Every recommendation must include source references.
- Keep changes small and runnable; do not add dependencies without saying why.

## Demo scenario (source of truth)
TBD

## Commands
- Backend: TBD
- Frontend: `npm run dev`