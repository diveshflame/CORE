# C.O.R.E. Build Plan

**Project:** C.O.R.E. — Contextual Operations & Recovery Engine  
**Team:** Team Flame  
**Team leader:** Divesh Shetty  
**Submission deadline:** December 6, 2026  
**Product source of truth:** `docs/PROPOSAL.md`, aligned to the submitted Team Flame C.O.R.E. v4 PDF  
**Implementation status source:** `docs/PROGRESS.md`

This plan preserves the completed M0–M7 implementation history. It distinguishes what has been demonstrated by the progress log from what the v4 submission describes as target behaviour. A feature appearing in the submission is not evidence that it has been implemented.

---

## 1. Product objective

Build a voice-first, stateful AI recovery agent for industrial machine breakdowns. A technician reports a fault by voice or text. C.O.R.E. clarifies missing context, retrieves grounded procedures and maintenance history, checks inventory and approved alternatives, ranks recovery options by safety, compatibility, stock and Mean Time to Restore (MTTR), and stages a draft work order.

**Hard safety invariant:** the agent may stage a DRAFT work order only. A CMMS/ERP commit and part reservation can happen only after a verified spoken confirmation token or an explicit UI approval, enforced by backend code. The model itself must never be able to commit.

## 2. Delivery principles

1. Preserve M0–M7; do not rebuild working functionality merely to match new names in the v4 deck.
2. Work one milestone at a time. Do not start the next milestone until its Done command or manual acceptance check passes.
3. A milestone is complete only when its command output or documented manual evidence is recorded in `docs/PROGRESS.md`.
4. Never change tests or `evals/scenarios.json` merely to make a test pass. If a test appears wrong, document the concern and stop for review.
5. Do not add dependencies or change architecture without recording why in `docs/PROGRESS.md`.
6. Stop after three failed attempts on the same blocker; write it to `docs/BLOCKED.md` and request human input.
7. Keep secrets out of Git. All provider/model/project settings belong in environment-backed configuration.
8. Before using a Google model/API identifier or feature that may have changed, verify it against current official documentation and record the verification date. Do not silently substitute model names.
9. Prefer a reliable typed fallback and a working end-to-end K-402 demonstration over optional audio polish or app surfacing.
10. The simulated factory data is the source of truth for the prototype. Do not imply live SAP, Maximo or plant integration.

### Owner labels

- **Agent:** implementation and tests can be performed by the coding agent.
- **Human:** requires Divesh for credentials, hardware/microphone tests, cloud access, safety judgement, organizer clarification or final approval.
- **Shared:** agent can implement; human must review or perform a real-device check.

---

## 3. Current implementation baseline (M0–M7)

The following status is based on the supplied `docs/PROGRESS.md` entries dated December 1, 2026. It is not a fresh repository inspection.

| Milestone | Progress-log evidence | Status |
|---|---|---|
| M0 — Project skeleton | FastAPI health endpoint and Vite build passed | **Implemented / command passed** |
| M1 — Seed data and database | PostgreSQL schema, store abstraction, seed data; 5 tests passed; idempotency run twice | **Implemented / command passed** |
| M2 — Agent tools and approval rule | Six agent tools, separate API approval service; 10 tests passed | **Implemented / command passed** |
| M3 — Manuals and retrieval | Three generated PDFs; local hybrid Gemini-embedding/lexical retriever; tests passed | **Implemented / command passed** |
| M4 — ADK agent | Root ADK `LlmAgent`, structured plan, retries; integration smoke test passed | **Implemented / integration command passed** |
| M5 — Evals | 10 scenarios; 9/10 passed; median recommendation time 14.09 s | **Implemented / target met** |
| M6 — Dashboard API | Incident, plan, steps and work-order endpoints; 22 non-LLM tests passed across M1–M6 | **Implemented / command passed** |
| M7 — Dashboard UI | Eight dashboard panels; typecheck, lint and build passed | **Implemented / commands passed; human visual review pending** |

### M0–M7 implementation details to retain

- Python 3.11, FastAPI, SQLAlchemy and PostgreSQL.
- `FactoryStore` protocol and `PostgresFactoryStore`.
- Existing `WorkOrder` and `PartReservation` schema and approval service.
- Existing `Retriever` abstraction and local PDF retriever.
- Existing ADK agent and `AGENT_TOOLS` registry.
- Existing structured recovery-plan schemas and evaluation runner.
- Existing incident/chat and work-order API routes.
- Existing React + TypeScript dashboard and its eight panels.
- Existing test suite and `evals/scenarios.json`.

### Known limitations in the M0–M7 baseline

These are explicitly recorded in the progress log:

- M2's existing tool names differ from the exact v4 deck contracts.
- `search_manuals` uses local retrieval, not Agent Platform / Cloud Storage retrieval.
- Incident chat sessions are currently stored in memory; persistent session checkpoints are not yet implemented.
- The M6 approval endpoint atomically approves a DRAFT and reserves stock, but the progress log does not demonstrate a one-time confirmation token or spoken verification.
- M7's microphone control is a placeholder for M8.
- The dashboard wireframe image was absent from the repository; M7 was matched to the proposal's written Section 6. Human visual review remains outstanding.
- The current eval score is 9/10. S04's clarification wording did not include a question mark; the scenario was not changed.
- The existing 14.09-second metric is a median recommendation-time metric from the eval runner. It must not be described as measured end-to-end voice latency or as proof that every live incident is resolved in under one minute.

---

## 4. Shared demo scenario — source of truth

Keep these values identical in seed data, manuals, tests, evals, UI, proposal and demo script.

| Field | Value |
|---|---|
| Machine | CNC K-402 |
| Location | Bay 08-B |
| Alarm | E-914 — spindle inverter overcurrent |
| Failure | Spindle bearing failure |
| Historical incident | #8821 |
| Primary part | SKF-7014 |
| SKF-7014 stock | 3 |
| SKF-7014 location | Warehouse Bay 14-B |
| Seal | SR-402 |
| SR-402 stock | 12 |
| Safety procedure | LOTO E-12 |
| Draft work order | WO-9042 |
| Assignee | M. Vasquez, Lead Technician (#4091) |
| Current reading | 84.2 A; limit 48 A |
| RMS vibration | 8.4 mm/s; limit 4.5 mm/s |
| Bearing temperature | 112 °C; nominal 65 °C |
| Recommended option | Option A — express bearing assembly replacement and inverter reset |
| Illustrative recovery estimate | 35 minutes |
| Illustrative confidence | 94% |
| Illustrative downtime cost | $4,200/minute |

The recovery estimate, confidence and downtime cost are simulated/demo assumptions, not independently validated industrial guarantees. The proposal must label simulated values clearly.

---

## 5. Target architecture

The v4 submission describes four logical layers. Implement the minimum reliable local version first, then replace local adapters with Google-hosted services when access is available.

### Layer 1 — Shop-floor client (React)

- WebAudio microphone capture.
- Target audio uplink: 16 kHz mono, 16-bit PCM.
- Audio playback target: 24 kHz PCM.
- Push-to-talk for noisy bays; typed fallback always available.
- Tuned VAD for quieter environments, if feasible.
- Client-side echo cancellation/noise suppression/high-pass filtering only where supported and tested.
- Live transcript, citations, fault telemetry, LOTO checklist and approval control.

### Layer 2 — Streaming and state gateway (FastAPI)

- Bidirectional WebSocket audio proxy to Gemini Live.
- Streams audio/transcript events to the client.
- Owns session mapping and persisted checkpoints.
- Validates the confirmation token and approval mode.
- Owns commit/idempotency boundary; the model cannot call an unrestricted commit.
- Recovers from disconnects without duplicate enterprise writes.

### Layer 3 — Gemini Enterprise stack

- Google ADK root agent and tool orchestration.
- Grounded retrieval over manuals/SOPs with document and page/section citations.
- Local `Retriever` remains the fallback until Agent Platform retrieval is available.
- Cloud Storage and Agent Platform are the intended hosted retrieval path.
- Gemini Enterprise app / Agent Gallery surfacing is a target integration, dependent on access and organizer requirements.

### Layer 4 — Simulated enterprise CMMS/ERP

- Read-only connectors for maintenance history, stock, alternates and supplier lead times.
- Gated write service for draft work orders and reservations.
- PostgreSQL transactions, session checkpoints and audit records.
- All data remains simulated unless a separately authorized real integration is built.

---

## 6. Milestone plan

## M7.1 — Stateful recovery workflow and hardened approval gate | Shared | Critical

**Why this milestone exists:** The v4 submission promises a seven-state workflow, PostgreSQL checkpointing, one-time confirmation tokens, spoken/UI approval and idempotent commit. M0–M7 do not demonstrate these behaviours yet. Complete the safety/state foundation before adding voice.

### Goal

Extend the existing database, API and approval service to implement the seven-state incident workflow and a single backend-controlled commit boundary. Reuse existing models and services where possible.

### Seven states

1. `IDLE` — no active incident session.
2. `INPUT` — a voice or text report has started a session; persist the initial checkpoint.
3. `CLARIFYING_CONTEXT` — machine, alarm and symptoms are extracted; request missing required context.
4. `PARALLEL_RETRIEVAL` — run relevant manual, CMMS, inventory, alternate and supplier lookups.
5. `PLAN_SYNTHESIS` — compare candidate recovery paths and produce a source-backed plan.
6. `DRAFT_STAGED` — create a DRAFT work order and issue a one-time confirmation token. No stock reservation or CMMS commit occurs.
7. `CONFIRMATION_GATE` — read back the draft and await verified spoken confirmation or explicit UI approval.
8. `CMMS_COMMITTED` — successful backend transaction commits the work order, reserves parts and records the audit event.

**State-count note:** The submitted v4 deck calls this a seven-state workflow but enumerates `IDLE → INPUT → CLARIFYING_CONTEXT → PARALLEL_RETRIEVAL → PLAN_SYNTHESIS → DRAFT_STAGED → CONFIRMATION_GATE → CMMS_COMMITTED`, which is eight named states if `IDLE` and `INPUT` are counted separately. Preserve the deck's named states in code and docs; do not silently omit one. If the team wants exactly seven, resolve that discrepancy explicitly with the team before changing the submitted terminology.

### Required behaviour

- Persist at minimum `session_id`, `asset_id`, `alarm_code`, current state, `draft_wo_id`, confirmation-token metadata and update timestamps.
- Validate allowed state transitions in backend code; reject invalid transitions.
- Clarification must not trigger retrieval or writes until required context is available.
- Retrieval calls must be read-only. Use concurrent execution where the ADK/runtime supports it; tests must prove concurrency or document why the implementation is sequential.
- Every recommended plan must have source references. If required evidence is absent, return an explicit insufficient-evidence outcome rather than inventing a citation.
- Preserve the existing UI approval route but route it through a shared backend commit service.
- Generate a cryptographically unpredictable, one-time confirmation token for each staged draft. Store only a secure verifier/hash where practical; never expose tokens in logs.
- Spoken confirmation requires both the exact phrase tied to the draft (for example, `Confirm WO-9042`) and the matching one-time token. The transcript is input data, not proof by itself; the backend must receive and validate the token and the confirmation event.
- UI approval is a distinct explicit authorization event. It must identify the intended draft and authenticated/authorized UI action; it must not accept a model-generated approval.
- Ambiguous or partial voice confirmation leaves the work order in `DRAFT` and offers UI approval or retry.
- Commit and part reservation occur in one PostgreSQL transaction. On any failure, roll back both.
- Repeated commit requests for the same `draft_wo_id` must not duplicate reservations or audit events. Return the existing committed result or a conflict response deterministically.
- Record an audit event for draft creation, failed/ambiguous confirmation, successful commit and reservation.
- LOTO prerequisites must be represented explicitly. Do not claim the UI checklist is a safety interlock until backend enforcement is implemented and tested. A checklist tick must not be treated as proof of physical zero-energy verification.
- Never let the ADK agent register or invoke the commit service as an unrestricted tool.

### Tool contract alignment

Adapt existing tool interfaces to the v4 external contracts without rewriting working storage logic unnecessarily.

| v4 contract | Existing implementation / adaptation |
|---|---|
| `search_manuals(machine_id, alarm_code, q)` | Existing `search_manuals`; add/normalize inputs and response schema |
| `get_cmms_history(asset_id, error_code)` | Existing `get_maintenance_history`; add contract adapter or rename safely |
| `check_erp_inventory(part_no)` | Existing `check_inventory`; add contract adapter or rename safely |
| `find_approved_alternates(part_no)` | Existing tool; align response fields |
| `get_supplier_lead_time(part_no)` | Existing tool; align response fields |
| `create_draft_work_order(asset_id, priority, loto_id, parts[])` | Existing `draft_work_order`; return `draft_wo_id`, `status: DRAFT` and one-time token metadata |
| `commit_work_order_and_reserve(draft_wo_id, auth_mode, token)` | Backend service only; **not an ADK agent tool** |

Expected read-tool response fields from the submitted deck:

- `search_manuals` → `{sop_id, loto_ref, steps[], citation}`
- `get_cmms_history` → `{incidents[], prior_fix, mttr_min}`
- `check_erp_inventory` → `{qty_in_stock, warehouse_bin, status}`
- `find_approved_alternates` → `{alt_part_no, cert_id, qty_in_stock}`
- `get_supplier_lead_time` → `{vendor, lead_time_hrs, expedite}`
- `create_draft_work_order` → `{draft_wo_id, status: "DRAFT", confirmation_token}`
- `commit_work_order_and_reserve` → `{wo_id, status: "COMMITTED", reservation_ids[]}`

### Files likely to change

- `backend/db/models.py`, `backend/db/storage.py`, `backend/db/seed.py` or migration files
- `backend/app/services/work_order_approval.py`
- `backend/app/routes/work_orders.py`, `backend/app/routes/incidents.py`
- `backend/agents/` and `backend/tools/` only for contract adapters and state orchestration
- `tests/test_safety.py`, `tests/test_api.py`, new state/approval tests
- `docs/PROGRESS.md`

### Done command

```powershell
.\backend\.venv\Scripts\pytest.exe tests\test_state_machine.py tests\test_safety.py tests\test_api.py -q
```

If the project uses a different test filename, use the actual committed test path and record the exact command.

### Acceptance tests

- All named states and permitted transitions are tested.
- Session checkpoint survives API process restart.
- A new session with missing machine/alarm context enters clarification.
- Draft creation produces `DRAFT` and does not reserve stock.
- Agent tool registry contains no commit/approval tool.
- Commit without token is rejected.
- Wrong token, expired token, reused token, wrong draft ID and ambiguous phrase are rejected.
- Explicit UI approval is accepted only through the backend authorization path.
- Successful commit changes work-order status and reserves all required parts atomically.
- Repeated commit cannot double-reserve.
- Failed transaction leaves both work order and inventory reservation state unchanged.
- Audit events are persisted.
- Existing M0–M7 tests and 10 eval scenarios remain unchanged and pass.

### Priority

- **Critical:** persistent session state, state validation, DRAFT-only agent, secure backend commit, token/UI gate, atomic reservation, idempotency, regression tests.
- **Important:** audit event coverage and LOTO prerequisite enforcement.
- **Stretch:** rich state-transition visualisation in the dashboard.

---

## M8 — Gemini Live voice integration | Human-led / Shared | Critical core, advanced features optional

### Goal

Replace the M7 microphone placeholder with a working voice path. Preserve typed input as a reliable fallback. Start with push-to-talk because the submitted use case includes noisy CNC bays.

### Critical scope

1. Verify the currently available Gemini Live API model identifier and supported audio/session options against current official Google documentation before coding. The v4 PDF names `gemini-3.8-live`; treat that exact identifier as a submitted target, not as verified runtime availability.
2. Keep model name and Live API configuration in environment-backed settings.
3. Add a FastAPI WebSocket endpoint that authenticates/associates the client session and proxies bidirectional audio/events.
4. Capture microphone audio in the browser and send the supported PCM format. The v4 target is 16-bit mono PCM at 16 kHz uplink and 24 kHz PCM downlink; verify API requirements before implementing.
5. Add push-to-talk controls. In explicit-turn mode, send activity-start/activity-end events only as supported by the current API.
6. Stream model audio to the browser and play it without waiting for the full response.
7. Stream input/output transcription events to the dashboard.
8. Connect the voice conversation to the existing incident session and ADK recovery workflow.
9. Allow typed input at all times.
10. Ensure voice-originated approval goes through the M7.1 backend confirmation service; the model cannot commit.

### Required error and interruption handling

- Handle connection close, timeout, quota/rate limit and API errors with visible UI feedback.
- On an interruption event, stop/clear queued playback where supported by the API.
- Do not replay an old confirmation phrase after reconnect.
- Do not infer successful confirmation from partial transcript text.
- Reconnect must restore the incident checkpoint without duplicating a draft or commit.
- Keep microphone permission denied/unavailable as a supported typed-only path.

### Stretch scope

- Automatic VAD with tuned low sensitivity for quiet environments.
- Client-side AEC, high-pass filtering and RNNoise/noise suppression, after testing browser/device support.
- Separate quiet-zone and noisy-zone audio modes.
- Session resumption handle storage and reconnect on GoAway/drop.
- Context-window sliding compression, only if supported by the selected Live API model and needed by the demo.
- Target audio-turn latency under 800 ms. Treat as a performance target, not a guaranteed API property.

### Files likely to change

- `backend/app/routes/` — WebSocket route
- `backend/app/services/` — Live API session/proxy service
- `backend/app/config.py`
- `frontend/src/` — microphone, audio playback, transcript and voice status
- `backend/requirements.txt` only if a dependency is necessary
- `.env.example`, README and tests

### Done command / manual check

Automated checks:

```powershell
.\backend\.venv\Scripts\pytest.exe -q
cd frontend
npm run typecheck
npm run lint
npm run build
```

Manual acceptance (Human):

1. Start backend and frontend with documented commands.
2. Open the K-402 incident.
3. Press and hold the voice control; report the K-402 / E-914 breakdown.
4. Receive a spoken response and see the transcript.
5. Obtain the same grounded recovery plan as the typed flow.
6. Hear/read the DRAFT WO-9042 read-back.
7. Verify that no commit occurs without the valid confirmation gate.
8. Verify typed fallback still works when microphone access is denied.

Record browser, OS, microphone/headset and model/API configuration in `docs/PROGRESS.md`. Capture a backup demo clip.

### Priority

- **Critical:** push-to-talk, audio request/response, transcript, agent integration, typed fallback, safe confirmation handoff.
- **Important:** robust disconnect/interruption behaviour.
- **Stretch:** advanced DSP, automatic VAD, session resumption, context compression and sub-800 ms latency.

---

## M9 — Google Cloud and Gemini Enterprise | Human-led | Important, access-dependent

### Goal

Move the local prototype to Google Cloud and demonstrate the Gemini Enterprise developer-side capability. App/Gallery surfacing is a target if account access and organizer interpretation permit.

### Pre-deployment preparation

- Keep provider settings behind configuration switches.
- Prepare backend Dockerfile and deployment notes.
- Ensure local PostgreSQL and local retrieval remain runnable.
- Prepare manuals for Cloud Storage.
- Document environment variables and secret handling.
- Do not commit API keys, service-account JSON or deployment credentials.

### Deployment order

1. Confirm shortlist/credit status and available project permissions.
2. Confirm current Agent Platform deployment and retrieval setup from official Google documentation.
3. Deploy backend/API and ADK runtime to Cloud Run.
4. Configure Cloud Storage for manuals/SOPs.
5. Implement or configure Agent Platform retrieval behind the existing `Retriever` abstraction.
6. Verify document/section/page citations survive the hosted retrieval path.
7. Verify the deployed agent can call the simulated CMMS/ERP tools.
8. Verify the approval gate and idempotent commit on the deployed database.
9. If available, surface C.O.R.E. in the Gemini Enterprise app / Agent Gallery.
10. Record what was actually demonstrated versus what remains a target.

### Done command / acceptance

```powershell
python -m evals.run
```

Run against the deployed configuration where possible. Also verify:

- Cloud Run health endpoint returns healthy.
- WebSocket/voice route is reachable if M8 is complete.
- Agent Platform retrieval returns cited passages.
- No local-only path is accidentally required by the deployed service.
- Work-order commit remains blocked without valid authorization.
- Secrets are configured through the platform's secret mechanism, not source files.

### Priority

- **Critical if access is available:** deploy a working API/agent and demonstrate the hosted ADK/Agent Platform path.
- **Important:** Cloud Storage retrieval with citations.
- **Stretch / access-dependent:** Gemini Enterprise app registration, Agent Gallery and supervisor-facing enterprise surface.
- If cloud credits, permissions or product access are unavailable, document the blocker and demo the local AI Studio + ADK version honestly. Do not fake an Enterprise deployment.

---

## M10 — Demo, validation and submission | Human-led | Critical

### Goal

Deliver a reproducible, honest, end-to-end demonstration and submission by December 6.

### Required K-402 demo flow

1. Open dashboard and show CNC K-402, Bay 08-B, P1 severity and illustrative downtime cost.
2. Report spindle failure / Alarm E-914 by push-to-talk; use typed fallback if voice is unavailable.
3. Show extracted machine/alarm context and any clarification.
4. Show manuals/LOTO, incident #8821 and inventory/approved-alternate tool results.
5. Show source-backed recovery plan and compare options.
6. Show fault readings: 84.2 A / 48 A, 8.4 mm/s / 4.5 mm/s, 112 °C / 65 °C.
7. Show SKF-7014 stock (3) at Warehouse Bay 14-B and SR-402 stock (12).
8. Show WO-9042 staged as DRAFT.
9. Show spoken read-back and confirmation token flow, or explicitly demonstrate the UI approval route.
10. Show the successful atomic commit and reservation only after valid approval.
11. Show that a second commit cannot duplicate reservations.
12. Show evaluation results and clarify what is simulated.

### Submission checklist

- README starts the local prototype in under 10 minutes.
- `.env.example` contains names/placeholders only.
- No secrets committed.
- `docs/PROGRESS.md` has exact commands and results.
- `docs/BLOCKED.md` records unresolved blockers.
- Eval table and latency metric are captured with measurement definition.
- Demo video recorded, reviewed and uploaded.
- `docs/judging-checklist.md` completed.
- Any unavailable Gemini Enterprise app integration or advanced voice features are explicitly disclosed.

### Done check

Human review of the recorded video, README, eval output, safety behaviour and submission package. Record the final checks in `docs/PROGRESS.md`.

---

## 7. Prioritisation matrix

| Requirement | Priority | Status at start of revised plan |
|---|---|---|
| Existing M0–M7 foundation | Preserve | Implemented per progress log |
| K-402 simulated data | Critical | Implemented |
| ADK tools and grounded plan | Critical | Implemented; contract alignment partial |
| Parallel retrieval | Important | Agent tools exist; concurrency not proven in progress log |
| Explicit seven/eight named workflow states | Critical | Pending |
| Persistent session checkpoint | Critical | Pending; sessions currently in memory |
| DRAFT-only agent | Critical | Implemented |
| One-time confirmation token | Critical | Pending |
| Spoken phrase + token verification | Critical | Pending |
| UI approval through shared commit service | Critical | Existing UI approval exists; token-gated shared path pending |
| Atomic reservation | Critical | Existing approval service reports atomic reservation |
| Idempotent commit | Critical | Pending |
| Audit trail | Important | Pending |
| Backend LOTO gate | Important | Pending; UI checklist exists |
| Push-to-talk Live audio | Critical | Pending |
| Typed fallback | Critical | Implemented in M7 |
| Live transcript | Critical for voice demo | Pending |
| Advanced DSP / RNNoise / AEC | Stretch | Pending |
| Automatic VAD | Stretch | Pending |
| Session resumption / GoAway recovery | Stretch | Pending |
| Cloud Run deployment | Important, access-dependent | Pending |
| Agent Platform retrieval | Important, access-dependent | Pending |
| Gemini Enterprise app / Agent Gallery | Stretch, access-dependent | Pending |
| Demo video and final submission | Critical | Pending |

## 8. Schedule and cut line

The original schedule targeted December 1–6. This revised plan is being applied with the December 5–6 deadline in view.

| Window | Target |
|---|---|
| Dec 5 — first priority | M7.1 safety/state gate and regression tests |
| Dec 5 — second priority | M8 minimum push-to-talk voice path |
| Dec 5 — if access and time permit | M9 deployment spike |
| Dec 6 — first priority | M10 end-to-end K-402 demo, video and submission |
| Dec 6 — buffer | Fix only demo-blocking defects; no new features |

### If time runs short, cut in this order

1. Gemini Enterprise app / Agent Gallery surfacing.
2. Advanced DSP, RNNoise and automatic VAD.
3. Session resumption and context compression, provided the short demo session is stable.
4. Nonessential UI polish and extra evaluation scenarios.
5. Full Cloud Storage retrieval if cloud access is blocked; retain the local retriever and clearly label the deployment limitation.

**Do not cut:** end-to-end K-402 flow, source-backed plan, DRAFT staging, human approval gate, atomic reservation, typed fallback, safety tests or honest demo disclosure.

---

## 9. Progress log template

Append after each milestone; do not rewrite historical entries.

```text
## M<n> — <name> — <date/time>
- Status: <implemented / partial / blocked>
- Done: <what was built>
- Command run: <exact command>
- Result: <pass/fail output summary>
- Manual evidence: <if applicable>
- Notes/assumptions: <anything the human should check>
- Remaining: <known gaps>
```

## 10. Blocker template

```text
## M<n> — <short title> — <date/time>
- What failed: <error or behaviour>
- Tried: <three attempts, briefly>
- Needed from human: <decision, credential, hardware, clarification>
- Safe fallback: <how the demo can proceed without this>
```

---

## 11. Antigravity kickoff prompt

```text
Read AGENTS.md, docs/PROPOSAL.md, docs/BUILD_PLAN.md and docs/PROGRESS.md.

M0–M7 are already implemented according to the progress log. Do not rebuild
them. Start with M7.1 (stateful recovery workflow and hardened approval gate).

Work one milestone at a time. Inspect the current repository before editing.
Preserve existing APIs and storage logic where possible. Align the external
tool contracts to the v4 proposal using adapters rather than needless rewrites.

The agent may create DRAFT work orders only. The commit operation must not be
registered as an ADK tool. FastAPI must validate the one-time confirmation
token or explicit UI approval. Commit and reservations must be atomic and
idempotent. Never weaken or bypass this boundary.

Do not edit tests or evals/scenarios.json to make them pass. Run the exact Done
command, show output, commit on the appropriate build branch, and append a
progress entry. After three failed attempts on one blocker, write
docs/BLOCKED.md and stop.

After M7.1 passes, stop for human review before M8. Do not access, create or
deploy Google Cloud resources or use credentials without explicit human
direction. Verify current Google API/model details against official docs
before implementing Live API or Agent Platform features. Keep the typed
fallback working throughout.
```
