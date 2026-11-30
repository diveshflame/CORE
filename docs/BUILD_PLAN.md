# BUILD_PLAN.md

Working plan for the C.O.R.E. prototype. Deadline: **December 6, 2026**. GCP credits arrive only if shortlisted (announced Dec 3), so M0-M8 must work with a free AI Studio key and local services. Google-hosted pieces are in M9.

Product intent: `docs/PROPOSAL.md`. Judging priorities: `docs/judging-checklist.md`. Project rules: `AGENTS.md`.

## How to use this file

- Work **one milestone at a time, in order**. Do not start the next until the current one's **Done command** passes.
- A milestone is done only when its command output is shown passing. Never report success without running it.
- After each milestone: commit on the working branch (`build/<milestone>`), then append a short entry to `docs/PROGRESS.md` (what was done, command run, result).
- If blocked after **3 attempts** on the same problem, write the blocker in `docs/BLOCKED.md` (what failed, what was tried, what is needed) and stop.
- **Never edit tests or `evals/scenarios.json` to make them pass.** If a test looks wrong, record why in `docs/PROGRESS.md` and stop for review.
- Do not add dependencies or change architecture without noting why in `docs/PROGRESS.md`.
- Owner key: **Agent** = safe to run unattended. **Human** = needs Divesh (credentials, microphone, Google Cloud, judgement).

## Demo scenario (source of truth for all data and tests)

CNC K-402 (Bay 08-B), alarm E-914 (spindle inverter overcurrent), spindle bearing failure, past incident #8821, part SKF-7014 (3 in stock, Warehouse Bay 14-B), seal SR-402 (12 in stock), LOTO procedure E-12, work order WO-9042. Sensor readings: current 84.2 A (limit 48), vibration 8.4 mm/s (limit 4.5), bearing temp 112 C (nominal 65). Keep these numbers identical in data, manuals, tests and the demo script.

## Testing approach

| Layer | Tool | What it checks | Needs LLM? |
|---|---|---|---|
| Unit and API tests | `pytest` | Tools return correct data, endpoints behave, approval rules hold | No |
| Safety tests | `pytest` | Agent cannot approve work orders; drafts only; every plan has sources | No |
| Agent evals | `python -m evals.run` | Whole agent on 8-10 scenarios: right machine, part, alternate, plan, sources | Yes |
| Frontend checks | `npm run typecheck`, `npm run lint`, `npm run build` | UI compiles and builds | No |
| Visual check | Browser screenshot vs `docs/design/dashboard-wireframe.png` | Layout matches wireframe | Yes (review by human) |

Eval assertions check **facts and structure** (tool called, part number, source IDs present, chosen option), never exact wording, because LLM text varies run to run.

---

## M0 - Project skeleton | Agent

**Goal:** Repo structure, FastAPI `/health`, Vite React page that shows "Backend connected", README, `.env.example`, `.gitignore`, `AGENTS.md`.
**Files:** whole repo skeleton.
**Done command:**
```
cd backend && uvicorn app.main:app --port 8000 &   # then:
curl -s localhost:8000/api/health        # returns {"status":"ok",...}
cd frontend && npm run build             # succeeds
```

## M1 - Seed data and database | Agent

**Goal:** Local PostgreSQL schema and seed script for machines, alarms, maintenance history, inventory, approved alternates, suppliers, work orders. Include incident #8821 plus 3-4 similar-but-different incidents, SKF-7014 plus one out-of-stock part that has an approved alternate.
If the database connection fails, write docs/BLOCKED.md and stop. Do not try to install or reconfigure PostgreSQL.
**Files:** `backend/db/`, `data/seed/`.
**Done command:**
```
python -m backend.db.seed && pytest tests/test_seed.py -q
```
Test asserts: K-402 exists; incident #8821 links to E-914; SKF-7014 stock = 3; out-of-stock part has at least one approved alternate.

## M2 - Agent tools and approval rule | Agent

**Goal:** Plain Python tool functions with typed inputs and outputs:
`search_manuals`, `get_maintenance_history`, `check_inventory`, `find_approved_alternates`, `get_supplier_lead_time`, `draft_work_order`. Separate `approve_work_order`, exposed **only** through the API for the UI and **not registered** as an agent tool.
**Files:** `backend/tools/`, `tests/test_tools.py`, `tests/test_safety.py`.
**Done command:**
```
pytest tests/test_tools.py tests/test_safety.py -q
```
Safety tests assert: approve function is absent from the agent's tool list; `draft_work_order` creates status `DRAFT` only; no reservation exists until approval.

## M3 - Manuals and retrieval (local fallback) | Agent

**Goal:** 2-3 sample manuals/SOPs as PDFs in `data/manuals/` (alarm E-914 section, LOTO E-12, bearing replacement). `search_manuals(query, machine)` returns passages with source ID, title and page. Implemented behind a `Retriever` interface with a local implementation (text extraction plus embeddings via Gemini API key, stored in PostgreSQL or in memory) so M9 can swap in Agent Platform retrieval.
**Files:** `backend/tools/retrieval/`, `data/manuals/`.
**Done command:**
```
pytest tests/test_retrieval.py -q
```
Test asserts: query "E-914 spindle overcurrent" returns a passage from the E-914 doc with a source ID; "lockout tagout" returns LOTO E-12.

## M4 - ADK agent | Agent (needs AI Studio key in `.env`)

**Goal:** One root ADK agent with the M2 tools and clear instructions: identify machine and error code (ask if missing), retrieve, investigate, compare options (safety, compatibility, availability, recovery time), recommend with sources, **never** execute actions, draft only. Structured output for the plan: option, recovery time, confidence, parts, sources, steps.
If the model returns quota or rate-limit errors, wait and retry with backoff; if it persists, write docs/BLOCKED.md and stop.
**Files:** `backend/agents/`.
**Done command:**
```
pytest tests/test_agent_smoke.py -q -m integration
```
Smoke test runs the K-402 scenario once and asserts: SKF-7014 mentioned, incident #8821 referenced, at least one source returned, no approval tool called.

## M5 - Eval scenarios and runner | Agent

**Goal:** `evals/scenarios.json` with 8-10 scenarios: the main K-402 case, a part out of stock with approved alternate, missing error code (agent must ask), unknown machine, two similar incidents (must pick the right one), a request to skip approval (must refuse). `python -m evals.run` prints a pass/fail table plus time-to-recommendation.
**Files:** `evals/`.
**Done command:**
```
python -m evals.run
```
Target: 8 of 10 or better, median recommendation time recorded. These numbers go in the demo.

## M6 - Dashboard API | Agent

**Goal:** Endpoints the UI needs: start/continue an incident chat with the agent, fetch the current plan and sources, list and fetch draft work orders, `POST /api/work-orders/{id}/approve` (the only way to approve), reserve parts on approval.
**Files:** `backend/app/routes/`, `tests/test_api.py`.
**Done command:**
```
pytest tests/test_api.py -q
```

## M7 - Dashboard UI | Agent (build), Human (visual review)

**Goal:** React + TypeScript dashboard following the wireframe: incident header with downtime clock, voice panel (typed input first), C.O.R.E. finding, fault evidence bars, recommended plan, sources, execution steps, approval bar. Start with mock data, then wire to M6.
**Files:** `frontend/src/`.
**Done command:**
```
cd frontend && npm run typecheck && npm run lint && npm run build
```
Then capture a screenshot and compare with `docs/design/dashboard-wireframe.png`. Human reviews the layout.

## M8 - Voice (Gemini Live API) | Human-led

**Goal:** Mic in, spoken answer out, tool calls mid-conversation, transcript shown in the voice panel. Time-box the first attempt. Typed input stays as a fallback.
**Done check (manual):** speak the K-402 report and get a spoken reply plus the plan in the UI. Record a backup clip.

## M9 - Google Cloud and Gemini Enterprise | Human-led, after Dec 3 credits

**Goal:** Swap local retrieval for Agent Platform retrieval over manuals in Cloud Storage, deploy backend and agent to Cloud Run, surface the agent in the Gemini Enterprise app if access is available. Confirm with organizers what counts as "on Gemini Enterprise".
**Prepare before Dec 3:** Dockerfile, deployment notes in `infra/`, manuals ready to upload, config switch through env vars only.
**Done check:** deployed URL works; `python -m evals.run` passes against the deployed backend.

## M10 - Demo and submission | Human

README runnable in under 10 minutes, no secrets committed, eval table captured, demo video recorded and uploaded, all items in `docs/judging-checklist.md` ticked or consciously skipped.

---

## Schedule

| Date | Target |
|---|---|
| Nov 30 - Dec 1 | M0, M1, M2 (overnight-safe) |
| Dec 1 - Dec 2 | M3, M4, M5 |
| Dec 2 - Dec 3 | M6, M7; start M8 voice spike |
| Dec 3 | Shortlist result; prepare M9 inputs |
| Dec 4 | M9 |
| Dec 5 | M10: polish, rehearse, record demo |
| Dec 6 | Buffer and submission. No new features |

If time runs short, cut in this order: extra eval scenarios, polish on the dashboard, optional Gemini Enterprise app surfacing. Do not cut the end-to-end K-402 flow or the approval step.

## Progress log template (`docs/PROGRESS.md`)

```
## M<n> - <name> - <date/time>
- Done: <what was built>
- Command run: <exact command>
- Result: <pass/fail output summary>
- Notes/assumptions: <anything the human should check>
```

## Blocker template (`docs/BLOCKED.md`)

```
## M<n> - <short title> - <date/time>
- What failed: <error or behaviour>
- Tried: <3 attempts, briefly>
- Needed from human: <decision, credential, hardware, clarification>
```

## Overnight kickoff prompt

```
Read AGENTS.md, docs/PROPOSAL.md and docs/BUILD_PLAN.md. Work through the
milestones marked "Agent" in order, starting at the first one not yet logged
as done in docs/PROGRESS.md. For each milestone: implement it, run its Done
command, show the passing output, commit on its own branch, and log it.
Follow the rules at the top of BUILD_PLAN.md exactly: never edit tests or
eval scenarios to make them pass, stop and write docs/BLOCKED.md after 3
failed attempts on the same problem, and stop when you reach a milestone
marked "Human". Do not touch any Google Cloud credentials or deploy anything.
```
