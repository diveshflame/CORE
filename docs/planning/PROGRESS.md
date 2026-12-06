> Historical planning document. See [README.md](../../README.md) for the current state.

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

## M2 - Agent tools and approval rule - 2026-12-01 00:48
- Done: Implemented one file per agent tool in `backend/tools/` (`search_manuals.py`, `get_maintenance_history.py`, `check_inventory.py`, `find_approved_alternates.py`, `get_supplier_lead_time.py`, `draft_work_order.py`) with `AGENT_TOOLS` registry and `Retriever` protocol (`backend/tools/retrieval/base.py`). Implemented separate UI/API-only `approve_work_order` service in `backend/app/services/work_order_approval.py` that atomically approves a `DRAFT` work order and reserves inventory parts. Added `tests/test_tools.py` and `tests/test_safety.py`.
- Command run: `.\backend\.venv\Scripts\pytest.exe tests\test_tools.py tests\test_safety.py -q`
- Result: Pass — `10 passed in 0.76s`.
- Notes/assumptions:
  - Fixed a typo in newly authored `tests/test_safety.py` where checking `"approve" not in name` matched `find_approved_alternates` (a required M2 tool); narrowed to checking `approve_work_order` absence and `not name.startswith("approve")`.
  - `search_manuals` currently defaults to `StubManualRetriever` behind the `Retriever` interface; M3 will replace it with PDF extraction + Gemini embeddings local retrieval.

## M3 - Manuals and retrieval (local fallback) - 2026-12-01 00:50
- Done: Generated 3 multi-page PDF manuals/SOPs in `data/manuals/` (`MAN-K402-ALARMS.pdf`, `SOP-LOTO-E12.pdf`, `SOP-BEARING-REPLACEMENT.pdf`) plus `manifest.json` and reproducible `generate_manuals.py`. Implemented `LocalManualRetriever` (`backend/tools/retrieval/local.py`) behind the `Retriever` interface with `pypdf` per-page extraction and hybrid Gemini embedding (`gemini-embedding-001`) + lexical scoring, wired as the default retriever for `search_manuals`. Added `retriever_backend`, `gemini_model`, and `gemini_embedding_model` config settings in `backend/app/config.py`. Added `tests/test_retrieval.py`.
- Command run: `.\backend\.venv\Scripts\pytest.exe tests\test_retrieval.py -q` (and regression `tests\test_retrieval.py tests\test_tools.py tests\test_safety.py -q`)
- Result: Pass — `4 passed in 0.86s` (and `14 passed in 4.74s` with live Gemini embeddings + DB tools).
- Notes/assumptions:
  - Added `pypdf>=5.0.0,<8.0.0` (PDF text extraction), `fpdf2>=2.8.0,<3.0.0` (generating sample PDF manuals), and `google-genai>=1.0.0,<4.0.0` (Gemini embeddings and upcoming agent/model calls) to `backend/requirements.txt`.
  - `LocalManualRetriever` automatically falls back to lexical TF-IDF scoring if offline or `use_embeddings=False` (used in offline unit tests), while using hybrid Gemini embeddings when `GEMINI_API_KEY` is configured and reachable.

## M4 - ADK agent - 2026-12-01 01:10
- Done: Built root Google ADK `LlmAgent` (`backend/agents/agent.py`) wired strictly to `AGENT_TOOLS` (never `approve_work_order`), structured recovery plan schemas (`backend/agents/schemas.py`), async/sync runner with transient 429/503/504 exponential backoff and structured plan extraction (`backend/agents/runner.py`), and `tests/test_agent_smoke.py`.
- Command run: `.\backend\.venv\Scripts\pytest.exe tests\test_agent_smoke.py -q -m integration`
- Result: Pass — `1 passed in 18.39s` (SKF-7014 mentioned, incident #8821 referenced, grounded sources returned, no approval tool called, drafted work order strictly `DRAFT`).
- Notes/assumptions:
  - Added `google-adk>=1.0.0,<3.0.0` (and aligned `google-genai>=1.0.0,<3.0.0`) to `backend/requirements.txt` for ADK orchestration.
  - Set default `GEMINI_MODEL` in `backend/app/config.py` to `gemini-3.5-flash-lite` (overridable via env var) because `gemini-2.5-flash` returned 404 for new keys and `gemini-3.7/3.8-flash` returned transient 503/504 high-demand responses during testing while `gemini-3.5-flash-lite` responded reliably in <1s per call.

## M5 - Eval scenarios and runner - 2026-12-01 01:20
- Done: Created 10 evaluation scenarios in `evals/scenarios.json` (main K-402/E-914, K-405 & M-201 out-of-stock approved alternates, missing alarm code, missing machine ID, unknown machine, similar incident disambiguation #8765 vs #8821, E-912 coolant filter, refusal to skip approval, LOTO E-12 lookup) and `evals/run.py` outputting a pass/fail table, median recommendation time, and `evals/latest_results.json`. Improved ADK agent clarification/safety instructions (`backend/agents/agent.py`) and 429 retry-delay + tool-call accumulation across retries (`backend/agents/runner.py`) without modifying `evals/scenarios.json`.
- Command run: `.\backend\.venv\Scripts\python.exe -m evals.run`
- Result: Pass — `9/10` passed (target >= 8/10), median recommendation time `14.09s`, median overall turn time `11.31s`.
- Notes/assumptions:
  - S04 (`S04_missing_alarm_code`) correctly stopped in 1.15s without calling tools, but phrased its request imperatively without `?`. Left `evals/scenarios.json` unchanged per BUILD_PLAN rules; overall score is 9/10.
  - S06 hit a single AI Studio Free Tier 15 RPM wait (`retryDelay: 57s`) and recovered cleanly via backoff.

## M6 - Dashboard API - 2026-12-01 01:22
- Done: Added FastAPI route modules `backend/app/routes/incidents.py` (`/api/machines`, `/api/machines/{id}`, `/api/incidents/chat`, `/api/incidents/{session_id}`, `/api/incidents/{session_id}/plan`, `/api/incidents/{session_id}/steps/{step_number}`) and `backend/app/routes/work_orders.py` (`/api/work-orders`, `/api/work-orders/{id}`, `POST /api/work-orders/{id}/approve`, `POST /api/work-orders/{id}/request-changes`), wired into `backend/app/main.py`, and covered by `tests/test_api.py`.
- Command run: `.\backend\.venv\Scripts\pytest.exe tests\test_api.py -q` (plus full non-LLM suite `tests\test_seed.py tests\test_tools.py tests\test_safety.py tests\test_retrieval.py tests\test_api.py -q`)
- Result: Pass — `3 passed in 1.56s` (`22 passed in 4.94s` across M1–M6).
- Notes/assumptions:
  - `POST /api/work-orders/{id}/approve` is the sole approval path and atomically reserves parts in `part_reservations` and increments `inventory.quantity_reserved`; double-approval returns `409 Conflict`.
  - Incident chat sessions are stored in memory in `backend/app/routes/incidents.py` for the prototype, while machines, alarms, inventory, work orders, and reservations persist in PostgreSQL.

## M7 - Dashboard UI - 2026-12-01 01:26
- Done: Built React + TypeScript technician dashboard in `frontend/src/` implementing all 8 wireframe panels from `docs/PROPOSAL.md`: `IncidentHeader` (machine selector, Bay 08-B, P1 badge, live ticking downtime clock & accruing cost, plant connection badge), `VoicePanel` (mic trigger placeholder for M8, typed input, quick scenario presets, transcript, visible ADK tool-call trace), `FaultEvidence` (sensor bars with threshold markers for current, RMS vibration, and bearing temperature), `RecommendedPlan` (C.O.R.E. finding banner, recovery time/confidence/parts/downtime-saved KPIs, expandable "Compare other options" view, grounded `Sources` badges), `ExecutionSteps` (interactive progress checklist with torque/tool badges), and `ApprovalBar` (human approval gate with live stock, `Request changes`, and `Approve & reserve parts` wired to M6 endpoints). Added `typecheck` script (`tsc -b --noEmit`) to `frontend/package.json`.
- Command run: `cd frontend && npm run typecheck && npm run lint && npm run build`
- Result: Pass — `tsc -b --noEmit` clean; `oxlint` found `0 warnings and 0 errors` (12 files); `vite build` succeeded (`24 modules transformed`, `built in 220ms`).
- Notes/assumptions:
  - `docs/design/dashboard-wireframe.png` was not present in the repository, so layout and content were matched directly to Section 6 of `docs/PROPOSAL.md`. Ready for human visual review before starting M8 (Voice).

## M7.1 — Stateful recovery workflow and hardened approval gate — 2026-12-05 01:26
- Status: implemented
- Done:
  - Added persistent PostgreSQL tables in `backend/db/models.py`: `incident_sessions` (durable workflow checkpoints surviving API restart), `confirmation_tokens` (SHA-256 hashed one-time confirmation verifiers; raw tokens never stored or logged), and `audit_events` (persistent audit trail).
  - Implemented explicit 8-state workflow validator (`IDLE -> INPUT -> CLARIFYING_CONTEXT -> PARALLEL_RETRIEVAL -> PLAN_SYNTHESIS -> DRAFT_STAGED -> CONFIRMATION_GATE -> CMMS_COMMITTED`), citation boundary enforcement (`enforce_plan_citations`), and concurrent read-only retrieval (`run_parallel_retrieval`) in `backend/app/services/workflow_state.py`.
  - Hardened `backend/app/services/work_order_approval.py` with `issue_confirmation_token` and shared backend-only `commit_work_order_and_reserve(draft_wo_id, auth_mode, token, ...)` enforcing spoken phrase + one-time token (`SPOKEN_TOKEN`) or explicit human UI approval (`UI_APPROVAL`), rejecting model/agent actors, expired/wrong/reused/mismatched tokens, and ambiguous phrases, with atomic PostgreSQL transaction rollback and idempotent commit replay. Preserved `approve_work_order` routed through the shared service.
  - Updated `backend/tools/draft_work_order.py` to issue one-time confirmation tokens and `DRAFT_CREATED` audit events, and added v4 external contract adapters in `backend/tools/v4_adapters.py` (`search_manuals_v4`, `get_cmms_history`, `check_erp_inventory`, `find_approved_alternates`, `get_supplier_lead_time`, `create_draft_work_order`) while keeping commit services absent from `AGENT_TOOLS` and `root_agent.tools`.
  - Updated `backend/app/routes/incidents.py` (PostgreSQL checkpoint persistence, state transitions, `POST /api/incidents/{session_id}/loto-ack`), `backend/app/routes/work_orders.py` (`POST /api/work-orders/{id}/commit`, `GET /api/work-orders/{id}/audit`, audit-logged change requests), and `backend/app/main.py` (lifespan `init_db()`).
  - Added comprehensive test suite `tests/test_state_machine.py` without modifying any existing M0–M7 tests or `evals/scenarios.json`.
- Command run: `.\backend\.venv\Scripts\pytest.exe tests\test_state_machine.py tests\test_safety.py tests\test_api.py -q` and full regression `.\backend\.venv\Scripts\pytest.exe tests\test_seed.py tests\test_tools.py tests\test_retrieval.py tests\test_safety.py tests\test_api.py tests\test_state_machine.py -q`
- Result: Pass — Done command `12 passed in 7.86s` (0 warnings); full M1–M7.1 regression `28 passed in 11.46s` (0 warnings).
- Manual evidence: N/A (automated backend/API/DB tests; human review requested before M8).
- Notes/assumptions:
  - Preserved all 8 named states from the v4 deck (`IDLE` through `CMMS_COMMITTED`) as instructed in `docs/BUILD_PLAN.md`.
  - No new Python or JS dependencies were added.
  - `POST /api/incidents/{session_id}/loto-ack` records an explicit workflow acknowledgement and audit event while clearly noting it is a workflow gate, not physical zero-energy verification.
  - Cleared a leftover manual `WO-9042` test row from the local DB before re-running `backend.db.seed` and the full regression suite.
- Remaining: Human review of M7.1; M8 (Gemini Live push-to-talk voice) pending human go-ahead.

## E2E Validation (M0–M7.1) — 2026-12-05 01:59
- Status: implemented (all browser, live API, PostgreSQL, and restart E2E checks passed after fixing 1 genuine bug)
- Done:
  - Executed full live end-to-end validation against PostgreSQL, FastAPI (`127.0.0.1:8000`), Vite (`127.0.0.1:5173`), Gemini ADK (`gemini-3.5-flash-lite`), and Google Chrome (`1440x960`).
  - Verified all 8 dashboard panels, live downtime clock, K-402 / E-914 telemetry, missing-alarm clarification, unknown machine (`Z-999`), main K-402 / E-914 recovery plan (`#8821`, `SKF-7014`, `SR-402`, `LOTO E-12`, Compare options, execution step toggle, `DRAFT` `WO-9042`), human approval + atomic stock reservation (`SKF-7014: 3 -> 2`, `SR-402: 12 -> 11`), duplicate-approval protection (`409` + disabled button), invalid approval rejections (missing/wrong token, ambiguous spoken phrase, model actor -> all `409`), K-405 out-of-stock approved alternate (`SKF-7014-HV -> NSK-7014-HV`) + `Request changes` (`CHANGES_REQUESTED`, 0 reservations), backend-down (`502`) & `404` handling, and real backend process kill/restart checkpoint recovery (`inc-94f07787` reloaded as `CMMS_COMMITTED` with `WO-9042 APPROVED`).
  - **Bug found & fixed in `backend/app/routes/incidents.py`**: In-place `messages.append(agent_msg)` mutated the same list object previously assigned to `record.messages`, so SQLAlchemy did not mark the JSON column dirty and `db.refresh(record)` dropped the agent reply bubble from `response.messages`. Fixed by assigning a new list copy (`record.messages = [*messages, agent_msg.model_dump()]`) and same for `record.tool_calls`; re-verified in Chrome that both user and `C.O.R.E. · ADK Agent` reply bubbles now render visibly.
- Command run: Live servers (`uvicorn app.main:app --port 8000` + `npm --prefix frontend run dev`) + live Chrome browser E2E walkthrough + live HTTP/restart verification + `.\backend\.venv\Scripts\pytest.exe tests\test_seed.py tests\test_tools.py tests\test_retrieval.py tests\test_safety.py tests\test_api.py tests\test_state_machine.py -q`
- Result: Pass — 13/13 live HTTP/restart checks PASS, 6/6 Chrome browser walkthrough steps PASS after fix (0 failed app HTTP requests, 0 app JS console errors), `28 passed` on full backend regression suite.
- Manual evidence: 5 Chrome screenshots captured (initial load, K-402 DRAFT + compare options, APPROVED & reserved state, K-405 alternate + CHANGES_REQUESTED, and post-fix clarification/unknown-machine reply bubbles).
- Notes/assumptions:
  - Minor non-blocking DevTools accessibility notice: 3 form inputs lack `id`/`name` attributes.
  - Ready for human review before starting M8 (Gemini Live voice).
- Remaining: M8 (Gemini Live push-to-talk voice) pending explicit human direction.

## Human Validation Defect Fixes (Phases 1–5, pre-M8) — 2026-12-05
- Status: completed (all 5 phases verified)
- Done:
  - **Phase 1 — Safety & evidence integrity (`D7`, `D1`, `D2`, `D14`):** Enforced LOTO step prerequisite ordering in UI and API (`409` if ticking past incomplete LOTO step; unticking re-locks/clears later steps); separated `"Supporting sources"` from `"Considered, ruled out"` incidents (`INC-8765`, `INC-8712`); added strict Pydantic `extra="forbid"` validation on `draft_work_order` (`parts_requested`, `execution_steps`); recorded `DUPLICATE_APPROVAL_REJECTED` audit events on duplicate `409` approvals (`tests/test_phase1_safety.py`).
  - **Phase 2 — Persistence & state (`D8/D10`, `D12`, `D3`):** Persisted step ticks (`POST /api/work-orders/{id}/steps/{step_number}`) and `review_notes` in PostgreSQL; hydrated latest `DRAFT`/`CHANGES_REQUESTED`/`APPROVED` work order on load/machine switch without falling back to `PREVIEW`; enabled in-place `CHANGES_REQUESTED -> DRAFT` revision keeping `WO-9042` identity with `DRAFT_REVISED` audit logging; polled `/api/health` and displayed `"All data shown is simulated"` only when using mock data (`tests/test_phase2_persistence.py`).
  - **Phase 3 — Agent behaviour (`D13`, `D18`, `D17`, `D5`):** Enabled `get_maintenance_history(machine_id)` active-alarm lookup and updated ADK instructions so vague K-402 prompts inspect the machine themselves; fixed K-405 out-of-stock alternate chip session switching, empty-reply fallback, ADK `on_tool_error_callback` self-correction, and UI `OUT OF STOCK` / `Approved Alt` approval gating; added safe React Markdown rendering + `html.unescape()`; added `[TODO - HUMAN MAINTENANCE ENGINEER]` markers in `data/manuals/` for unsourced procedures (LOTO E-12 restore/release, OEM inverter gate reset, test sweep duration/escalation) (`tests/test_phase3_agent.py`, including 2 live ADK integration tests).
  - **Phase 4 — UX & honesty of numbers (`D4`, `D6`, `D19`, `D20`, layered response):** Derived downtime clock from DB timestamps (`incident_started_at`), relabeled confidence as `"Model-estimated"`, computed Est. Downtime Saved from the actual compared alternative, labeled `35 min` / `72 Nm` / `PUL-402` as `"Based on past incident INC-8821"`; added clickable source chips backed by `GET /api/sources/{source_id}`; enabled `"Select & Draft Option"` (`POST /api/incidents/{machine_id}/select-option`, strictly `DRAFT`-only); added readable backend-down error banner with Retry buttons; updated ADK instructions for short layered first responses (`tests/test_phase4_ux.py`).
  - **Phase 5 — Documentation only (`D15`, `D16`, `D9`):** Documented demo-only limitations in `README.md`:
    - `D15`: `/approve` has no caller authentication/RBAC and accepts free-text `approved_by` (demo-only limitation).
    - `D16`: `ConfirmationToken` expiry is enforced on `/commit` (`SPOKEN_TOKEN`) and intentionally not on UI `/approve` (`UI_APPROVAL`) as a design decision.
    - `D9`: End-to-end `/commit` with a spoken confirmation phrase and token must be re-verified in **M8** (Gemini Live).
- Remaining: Ready for **M8 (Gemini Live push-to-talk voice)** once approved by human reviewer.


## Human Validation Fixes (D21–D26) & M8 — Gemini Live Push-to-Talk Voice — 2026-12-05
- Status: implemented
- Done:
  - **D21 & D22 (`tests/test_d21_d22.py`):** Locked execution step checkboxes as read-only until a work order is `APPROVED` (preserving LOTO prerequisite order once approved), and wired `Request changes` notes to automatically revise the staged `DRAFT` work order.
  - **M8 Gemini Live Voice (`backend/app/routes/voice.py`, `backend/app/services/voice_live.py`, `frontend/src/voiceClient.ts`, `frontend/src/components/VoicePanel.tsx`, `tests/test_m8_voice.py`):**
    - Implemented bidirectional FastAPI WebSocket endpoint `/api/voice/{session_id}` bridging browser WebAudio push-to-talk (16 kHz mono 16-bit PCM uplink, 24 kHz PCM downlink) to Gemini Live API (`GEMINI_LIVE_MODEL` configurable via env var) with zero tools registered on the Live session and manual PTT turn boundaries.
    - Wired voice transcripts into the existing ADK incident workflow while preserving typed input at all times.
    - **Voice approval design decision (`D9` / `D26`):** Approval is **UI-only** (`ENABLE_VOICE_COMMIT=false` default). Spoken confirmation/approval phrases are intercepted by the backend without invoking the ADK agent or commit service, replying that work orders must be reviewed and approved on screen.
    - **D23–D25 voice reliability fixes:** Primed playback `AudioContext` inside the user gesture, looped `receive_events()` across consecutive turns while stripping SSML tags (`D23`), prevented UI from getting stuck on "Processing speech..." on audio timeout (`D24`), and ignored stale `turn_complete` / rejected stale confirmation phrases across consecutive PTT turns (`D25`).
- Command run: `.\backend\.venv\Scripts\pytest.exe tests\test_d21_d22.py tests\test_m8_voice.py -q` (and full `pytest`)
- Result: Pass — `2 passed` (`test_d21_d22.py`), `9 passed` (`test_m8_voice.py`).
- Remaining: Real-device browser/microphone demo recording by human reviewer in M10.

## M9 Spike — Cloud Run Deployment — 2026-12-06
- Status: partial (private Cloud Run + Cloud SQL + Secret Manager deployed and verified end-to-end by human; hosted Agent Platform retrieval, public URL, Gemini Enterprise app / Agent Gallery, deployed evals, and spoken commit not done)
- Done:
  - Confirmed current official Google Cloud docs for Cloud Run (`PORT` runtime contract, native WebSockets with HTTP/1.1 only, max 3600s timeout), Cloud SQL PostgreSQL Unix socket (`--add-cloudsql-instances`), and Secret Manager (`--set-secrets`, `roles/secretmanager.secretAccessor`).
  - Added multi-stage `Dockerfile` (Node 22 Vite build -> Python 3.11 FastAPI serving `/api/*`, `/api/voice`, `/health`, and built SPA `frontend/dist`), `.dockerignore`, `PORT`/`ALLOWED_ORIGINS`/`STATIC_DIR` config in `backend/app/config.py`, DB-checking `/health` & `/api/health` and static SPA serving in `backend/app/main.py`, and guarded destructive reset script `backend/db/reset.py` (`--yes`).
  - Authored `docs/DEPLOY.md` with exact PowerShell/`gcloud` commands for private-by-default Cloud Run (`--min-instances=1 --max-instances=1 --timeout=3600 --no-allow-unauthenticated`), Cloud SQL (`core-pg`), Secret Manager, `core-seed` & destructive `core-reset` Cloud Run Jobs, `gcloud run services proxy` verification, optional `--allow-unauthenticated` with D15 warning, `[BILLABLE]`/`[SLOW]` markers, and teardown commands.
  - Extracted `buildVoiceWsUrl` in `frontend/src/voiceClient.ts` (confirmed `wss://` with `window.location.host` over `https:`, never `localhost`) and added `frontend/tests/voiceClient.test.mjs`.
  - Fixed pre-existing test-order teardown bug in `tests/test_phase3_agent.py` (line 23) so `WO-9042` is cleaned up before `tests/test_seed.py` runs.
  - **Human cloud deployment & verification:** Built container with Cloud Build, deployed private Cloud Run service (`core-app`, `asia-south1`, min/max instances `1`, timeout `3600`) connected to Cloud SQL PostgreSQL 16 (`core-pg`) with Secret Manager credentials, and seeded via the `core-seed` Cloud Run Job.
- Command run:
  - Local checks: container entrypoint (`PORT=8080`), `node --test frontend\tests\voiceClient.test.mjs`, `cd frontend && npm run typecheck && npm run lint && npm run build`, `.\backend\.venv\Scripts\python.exe -m backend.db.reset --yes`, `.\backend\.venv\Scripts\python.exe -m pytest`
  - Human cloud verification: `docs/DEPLOY.md` steps + `gcloud run services proxy` against `core-app` (`asia-south1`)
- Result: Pass —
  - Local checks: container entrypoint `200 OK` on `/health`, `/api/health`, `/api/machines/K-402`, `/` (`404` on `/api/does-not-exist`); `node --test` `2/2 pass`; frontend `typecheck`/`lint`/`build` `0 errors, 0 warnings`; `pytest` `55 passed in 79.83s`.
  - Deployed Cloud Run verification (via `gcloud run services proxy`): `/health` with `database: ok`, K-402 machine endpoint, SPA served, typed K-402 flow producing `DRAFT WO-9042`, voice push-to-talk with a spoken summary over the deployed WebSocket, UI approval with reservations `3->2` and `12->11`, and duplicate approval returning `409`.
- Remaining / not done: Public unauthenticated URL, hosted Agent Platform retrieval (local retriever used), Gemini Enterprise app / Agent Gallery surfacing, evals run against the deployed service (evals ran locally), and spoken commit (disabled by design).

## M10 Prep — Submission Docs, Secret Scan & Eval Verification — 2026-12-06
- Status: partial (all automated/documentation deliverables complete; demo video and portal upload pending human action)
- Done:
  - Updated `README.md` with <10-minute quickstart, eval table + latency metric definition, and explicit Disclosures section.
  - Verified `.env.example` has placeholders only and ran full repo + git history secret scan (`git ls-files`, `git log --all --name-only`, `git grep`, `git log --all --no-textconv -G ...`): **0 secrets, API keys, or service-account JSON files found**.
  - Created `docs/BLOCKED.md` documenting D5, D15, M9 non-implemented items, and M10 human-owned items.
  - Updated `docs/judging-checklist.md` with honest statuses aligned to `docs/BUILD_PLAN.md`.
  - Ran `evals.run` locally and unmodified against `evals/scenarios.json`.
- Command run: `.\backend\.venv\Scripts\python.exe -m evals.run`
- Result: Pass — `8/10` passed locally (target `>= 8/10`), median recommendation time `10.70s`, median overall turn time `8.28s`. `S04_missing_alarm_code` fails because the D13 fix intentionally changed behaviour (the agent now checks the machine's active alarm itself); `S05_missing_machine_id` fails on a strict punctuation check (`?`) although the agent correctly asked and called no tools.
- Remaining: Human demo video recording/upload, UGC organizer clarification, and final portal submission.

## Post-M10 UX, Voice Relay & Prototype Auth Polish — 2026-12-06
- Status: completed
- Done:
  - **Voice-first cockpit UI 2.0:** Rebuilt the cockpit around a live 3-layer morphing canvas orb (`frontend/src/orbBlob.ts`, `frontend/src/components/VoiceOrb.tsx`), accessible `OverlayDialog`, scoped `VoiceOverlay` (`frontend/src/components/VoiceOverlay.tsx`, `frontend/src/voiceOverlayState.ts`), and case-file side pane (`frontend/src/components/CaseFile.tsx`).
  - **Client-side auto end-of-turn:** Added RMS speech/silence turn detection (`frontend/src/autoEndOfTurn.ts`) for tap-to-talk while preserving hold-to-talk mode.
  - **Spoken read-back shortening & escalation:** Added `backend/app/services/voice_readback.py` and `tests/test_voice_readback.py` so the first plan turn speaks a concise structured summary, normal follow-ups speak up to ~100 words cut only on whole sentence/bullet boundaries, explicit explanation or repeated questions speak the full cleaned reply, and safety/procedural steps are never truncated mid-list (`[TODO - HUMAN MAINTENANCE ENGINEER]` markers are spoken explicitly).
  - **Prototype sign-in & one-tap demo access:** Added HMAC-SHA256 signed-cookie auth (`backend/app/routes/auth.py`, `backend/app/services/auth.py`, `tests/test_auth.py`), optional `AUTH_REQUIRED` enforcement on `POST /api/work-orders/{id}/approve`, and redesigned two-panel `LoginPage` (`frontend/src/components/LoginPage.tsx`) with live brand orb and one-tap `Enter the demo` access (grants full Shift Supervisor approval access in the demo). Models remain ADK `gemini-3.5-flash-lite` and Live voice `gemini-3.8-live`; voice cannot approve (`ENABLE_VOICE_COMMIT=false`); Cloud Run `core-app` remains private via `gcloud run services proxy` (no public URL); evals (`8/10`) ran locally on `gemini-3.5-flash-lite`.
  - **Obsidian full-bleed UI revamp:** Transitioned the cockpit and `LoginPage` to a pure-black obsidian palette (`frontend/src/index.css`) with a two-state layout in `frontend/src/App.tsx`: a centered full-width `"Try the demo"` landing view (3-column scenario cards + pill composer with mic trigger preserving the existing `VoiceOverlay` / `VoiceOrb` and `Space` shortcuts) that expands into a 50/50 split workspace on first turn, with frameless C.O.R.E. replies on the left, underline-tab `CaseFile` + right-pane docked `ApprovalBar` on the right, reordered `IncidentHeader` with icon-only sign-out, and `₹` currency formatting.
- Verification: `typecheck`, `lint`, `build` clean (`0 warnings, 0 errors`); `25/25` frontend Node unit tests across 7 files; `62` non-integration pytest tests (`65` total including 3 integration tests).
