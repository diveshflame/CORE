# Judging Checklist

Prototype is scored on five weighted criteria. Statuses below reflect actual, verified state as of **2026-12-06** (aligned with [docs/BUILD_PLAN.md](file:///c:/MyProjects/CORE/docs/BUILD_PLAN.md) and [docs/PROGRESS.md](file:///c:/MyProjects/CORE/docs/PROGRESS.md)). Unfinished or access-dependent items are explicitly left unchecked.

Last updated: 2026-12-06

---

## 1. Gemini Enterprise Capability (25%)

| Done | Item | Status / Shown in demo as |
|---|---|---|
| [x] | Agent built with ADK on Gemini models | Verified — Google ADK `LlmAgent` (`backend/agents/agent.py`) on `gemini-3.5-flash-lite` |
| [x] | Agent calls tools (manuals, history, inventory, alternates, work order draft) | Verified — 6 tools in `backend/tools/`, live tool-call trace visible in UI |
| [x] | Grounded retrieval over manuals with source references | Verified (local) — `LocalManualRetriever` (hybrid `gemini-embedding-001` + lexical TF-IDF) with clickable source chips; hosted Agent Platform retrieval not implemented |
| [x] | Voice conversation via Gemini Live API | Verified (code + unit/WS tests) — `/api/voice` WebSocket push-to-talk with typed fallback; human mic/browser demo clip pending |
| [ ] | Agent running on Agent Platform / deployed on Cloud Run | **Pending human execution** — `Dockerfile` + `docs/DEPLOY.md` ready and verified locally on `PORT=8080`, not yet deployed to GCP |
| [ ] | Agent surfaced in the Gemini Enterprise app / Agent Gallery | **Not implemented** — access-dependent / out of scope for M9 spike (see [docs/BLOCKED.md](file:///c:/MyProjects/CORE/docs/BLOCKED.md)) |

---

## 2. Product Quality & Execution (25%)

| Done | Item | Status / Shown in demo as |
|---|---|---|
| [x] | K-402 / E-914 scenario works end to end with no errors | Verified — live Chrome + PostgreSQL + ADK E2E walkthrough and `55 passed` full `pytest` suite |
| [x] | Dashboard matches the wireframe (header, voice, plan, sources, steps, approval) | Verified — all 8 panels implemented in `frontend/src/`; `typecheck`, `lint`, `build` clean |
| [x] | Approval step works: nothing is created/reserved until a human approves | Verified — DRAFT-only agent, UI-only `POST /api/work-orders/{id}/approve`, atomic reservation, duplicate `409` protection (D15 auth limitation disclosed) |
| [x] | Typed-input fallback if voice fails | Verified — typed chat and quick scenario presets always available |
| [x] | Eval run passes on the test scenarios | Verified — `8/10` passed (`>= 8/10` target), median recommendation time `10.70s` (`python -m evals.run`, unmodified) |
| [ ] | Public or hosted demo link works | **Pending human execution** — deploy via [docs/DEPLOY.md](file:///c:/MyProjects/CORE/docs/DEPLOY.md) if required (note D15 warning before enabling public access) |
| [x] | README lets someone run it in under 10 minutes | Verified — [README.md](file:///c:/MyProjects/CORE/README.md) quickstart steps tested locally |

---

## 3. Use Case & Business Impact (20%)

| Done | Item | Status / Shown in demo as |
|---|---|---|
| [x] | Problem stated with downtime cost (`$4,200/min` illustrative) | Implemented in header downtime clock and `docs/PROPOSAL.md` |
| [x] | Before/after: time to a recovery decision, manual vs C.O.R.E. | Supported by `10.70s` median ADK recommendation time (with honest measurement definition) |
| [x] | Who adopts it: technician, maintenance lead, inventory team | Covered in `docs/PROPOSAL.md` and UI roles |
| [x] | Prototype uses simulated data, with a clear path to CMMS/ERP integration | Explicitly disclosed in `README.md` (`FactoryStore` and `Retriever` abstractions) |

---

## 4. Innovation & Presentation (20%)

| Done | Item | Status / Shown in demo as |
|---|---|---|
| [x] | Decision support, not a chatbot: options compared, one recommended, reasons given | Verified — `"Compare other options"` view + `"Select & Draft Option"` (`DRAFT`-only) |
| [x] | Approved alternates when the original part is out of stock | Verified — K-405 (`SKF-7014-HV -> NSK-7014-HV`) and M-201 (`BLT-550 -> BLT-550-HD`) pass evals and UI tests |
| [x] | Safety by design: human approval, source-backed answers, LOTO ordering | Verified — DRAFT-only agent, UI-only approval, LOTO prerequisite enforcement, `[TODO - HUMAN MAINTENANCE ENGINEER]` markers instead of invented steps |
| [ ] | Demo video is tight and scripted, audio is clear | **Pending human action** — record and review final cut |
| [ ] | One-line pitch repeated at start and end | **Pending human action** — include in recorded narration |

---

## 5. User Generated Content (10%)

| Done | Item | Notes |
|---|---|---|
| [ ] | Confirm with organizers what counts for UGC | **Open** — tracked in [docs/BLOCKED.md](file:///c:/MyProjects/CORE/docs/BLOCKED.md) |
| [ ] | Complete UGC deliverable | **Pending organizer clarification** |

---

## Demo Video Checklist (Human)

- [ ] Script written with a time per section
- [x] Fresh seed data reset command ready (`python -m backend.db.reset --yes`)
- [ ] Backup recording of the voice flow in case it fails live
- [ ] Final cut under the length limit
- [ ] Uploaded and link tested in a private window

---

## Submission Checklist (Dec 6)

- [ ] Demo video link
- [x] Repo clean with no secrets committed (verified via full tracked + git history scan)
- [x] `.env.example` contains placeholders only
- [x] `docs/PROGRESS.md`, `docs/BLOCKED.md`, and `docs/judging-checklist.md` updated
- [ ] Hosted prototype link (optional / pending `docs/DEPLOY.md` execution)
- [ ] Portal form / one-pager submitted with buffer time before deadline
