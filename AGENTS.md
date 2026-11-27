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
CNC K-402, alarm E-914, spindle bearing failure, past incident #8821,
part SKF-7014, LOTO procedure E-12.

## Commands
- Backend: `uvicorn app.main:app --reload --port 8000`
- Frontend: `npm run dev`

## Judging criteria (what we are scored on)
- Gemini Enterprise capability 25%: the agent must visibly run on the Agent Platform / ADK and be surfaced in the Gemini Enterprise app (if possible). Tool calls, grounded retrieval and voice should be demoable.
- Product quality & execution 25%: the K-402 scenario must work end to end without errors.
- Use case & business impact 20%: show downtime cost and time saved.
- Innovation & presentation 20%: decision support (compare options, recommend, justify), not a chatbot.
- User generated content 10%: details to be confirmed with organizers.

Priority rule: a working end-to-end flow beats extra features.