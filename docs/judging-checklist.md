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
| [x] | Voice conversation via Gemini Live API | Verified on deployed private Cloud Run WebSocket (`gemini-3.8-live` via `gcloud run services proxy`), scoped `VoiceOverlay` with auto end-of-turn, speakable read-back shortening/escalation (`voice_readback.py`), and unit/WS tests; spoken commit disabled by design |
| [x] | Agent deployed on Cloud Run | Verified — private Cloud Run (`core-app`, `asia-south1`, min/max 1, timeout 3600) + Cloud SQL PostgreSQL 16 (`core-pg`) + Secret Manager + `core-seed` Job, built with Cloud Build and verified via `gcloud run services proxy`. Hosted Agent Platform retrieval not implemented (local retriever used) |
| [ ] | Agent surfaced in the Gemini Enterprise app / Agent Gallery | **Not implemented / not demonstrated** (see [docs/BLOCKED.md](file:///c:/MyProjects/CORE/docs/BLOCKED.md)) |

---

## 2. Product Quality & Execution (25%)

| Done | Item | Status / Shown in demo as |
|---|---|---|
| [x] | K-402 / E-914 scenario works end to end with no errors | Verified locally (`62` non-integration + `3` integration pytest tests; `25` Node tests) and on private Cloud Run via `gcloud run services proxy` (`/health` DB ok, K-402 endpoint, SPA, typed DRAFT `WO-9042`, voice summary, UI approval `3->2` & `12->11`, duplicate approval `409`) |
| [x] | Dashboard matches the wireframe (header, voice, plan, sources, steps, approval) | Verified — voice-first cockpit (`VoiceOverlay`, morphing orb, case file, approval gate) plus two-panel sign-in with one-tap judge access in `frontend/src/`; `typecheck`, `lint`, `build` clean |
| [x] | Approval step works: nothing is created/reserved until a human approves | Verified locally and on Cloud Run — DRAFT-only agent, UI-only `POST /api/work-orders/{id}/approve`, atomic reservation (`3->2`, `12->11`), duplicate `409` protection; prototype signed-cookie auth gates UI and `/approve` when `AUTH_REQUIRED=true` (D15 full-API/SSO scope disclosed; spoken commit disabled by design) |
| [x] | Typed-input fallback if voice fails | Verified — typed chat and quick scenario presets always available |
| [x] | Eval run passes on the test scenarios | Verified **locally** on `gemini-3.5-flash-lite` — `8/10` passed (`>= 8/10` target), median recommendation time `10.70s` (`S04` fails because D13 intentionally changed behaviour to self-check active alarm; `S05` fails strict `?` punctuation check despite asking with 0 tools). Evals not run against deployed service |
| [ ] | Public or hosted demo link works | **Not done (private only)** — deployed privately on Cloud Run (`--no-allow-unauthenticated`, accessed via `gcloud run services proxy`); no public unauthenticated URL |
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
- [ ] Public hosted link (not done — Cloud Run service is private behind `gcloud run services proxy`)
- [ ] Portal form / one-pager submitted with buffer time before deadline
