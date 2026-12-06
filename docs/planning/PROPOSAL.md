> Historical planning document. See [README.md](../../README.md) for the current state.

# C.O.R.E. — Contextual Operations & Recovery Engine

> **Document status:** Updated technical proposal aligned to the submitted Team Flame C.O.R.E. v4 idea submission.  
> **Implementation status:** M0–M7 are implemented according to `docs/PROGRESS.md`; M7.1, Live voice, cloud deployment and final demo remain pending unless separately evidenced.  
> **Source precedence:** The submitted v4 PDF is the product-design reference. `docs/PROGRESS.md` is the implementation-status reference. Where the design promises a capability not yet built, this proposal labels it as planned or pending rather than claiming completion.

- **Team:** Team Flame
- **Team leader:** Divesh Shetty
- **Problem statement:** Voice-Powered Enterprise Knowledge & Decision Agent
- **One-liner:** A voice-first, stateful AI recovery agent for industrial machine breakdowns.
- **Pitch line:** From machine breakdown to recovery decision, through one voice-first, safety-gated agent.

---

## 1. Idea overview

### The problem

Unplanned CNC downtime can cost thousands of dollars per minute; this prototype models an illustrative impact of approximately **$4,200 per minute**. During a breakdown, technicians lose critical time switching between OEM manuals, lockout/tagout (LOTO) safety procedures, maintenance logs, ERP spare-parts inventory and supplier portals. This context switching is especially difficult on noisy shop floors, where technicians may be wearing gloves or have their hands occupied.

### The solution

C.O.R.E. (Contextual Operations & Recovery Engine) is a voice-first, stateful AI recovery agent built around Google Gemini, the Gemini Live API and Google Agent Development Kit (ADK).

A technician reports a machine breakdown through voice or text. C.O.R.E.:

1. Extracts the asset, alarm code and symptoms; asks follow-up questions when required information is missing.
2. Retrieves relevant OEM manuals, LOTO SOPs and historical maintenance records.
3. Checks simulated CMMS/ERP inventory, approved replacement alternatives and supplier lead times.
4. Evaluates candidate recovery paths using safety, technical compatibility, stock availability and estimated Mean Time to Restore (MTTR).
5. Presents a ranked, evidence-backed recovery recommendation.
6. Stages a DRAFT work order and part reservation request for human review.
7. Commits the work order and reserves parts only after a verified spoken confirmation token or explicit UI approval.

### Vision

Turn breakdown response from fragmented manual coordination into an evidence-backed recovery workflow that puts a cited recommendation in front of the technician in under a minute.

The under-one-minute figure is a product target, not a measured guarantee. The current evaluation runner reports a 14.09-second median recommendation-time metric on its test scenarios; this is not the same as end-to-end live voice incident latency.

---

## 2. Differentiators and USP

### How is C.O.R.E. different?

Conventional maintenance chatbots are often passive text-based retrieval tools. They may summarise documents but do not necessarily combine noisy-floor voice interaction, maintenance history, live inventory, approved alternates, recovery ranking and a controlled work-order workflow.

C.O.R.E. combines these into one stateful recovery process:

- Voice-first incident intake, with push-to-talk for noisy bays and typed fallback.
- Grounded retrieval from manuals, LOTO procedures and historical repair records.
- Parallel CMMS/ERP-style lookups for inventory, alternates and supplier lead times.
- Recovery-path comparison and ranking by safety, compatibility, stock and MTTR.
- Draft work-order staging with a mandatory backend-enforced human confirmation gate.

### USP

**“From machine breakdown to recovery decision, through one voice-first, safety-gated agent.”**

C.O.R.E. does not only explain what may have gone wrong. It recommends what to do next, why the recommendation is supported by cited evidence, whether required parts are available and how execution can be safely staged for an authorised person.

---

## 3. Key features

| # | Feature | Description |
|---|---|---|
| 01 | Noisy-floor voice reporting | Gemini Live voice interaction with push-to-talk for noisy CNC bays, tuned VAD for quieter zones where supported, live synced transcripts and a persistent typed fallback. |
| 02 | Citation-backed grounding | Retrieves OEM manuals, LOTO safety SOPs and past maintenance logs. Diagnostic claims and recommendations must link to verifiable source records or document passages. |
| 03 | Real-time spare-parts lookup | Checks simulated ERP stock levels, warehouse bin locations, part status and supplier lead times before recommending a repair path. |
| 04 | Approved-alternates check | Retrieves only organisation-approved replacements from engineering compatibility records. C.O.R.E. must never improvise an unverified substitute. |
| 05 | MTTR-ranked recovery plan | Evaluates candidate paths against LOTO/safety requirements, technical compatibility, stock availability and estimated restoration time. |
| 06 | Safety-gated CMMS staging | Creates a DRAFT work order and stages the requested parts. Backend code blocks commit until a valid one-time spoken confirmation token or explicit UI approval is received. |

---

## 4. System architecture

The submitted architecture has four logical layers. The prototype begins with local services and simulated enterprise data; hosted Google Cloud services are intended deployment targets.

### Layer 1 — Shop-floor client (React + TypeScript)

- React + TypeScript dashboard built with Vite.
- WebAudio microphone capture and audio playback.
- Target uplink: 16 kHz mono PCM, 16-bit.
- Target downlink: 24 kHz PCM.
- Push-to-talk for noisy environments; tuned VAD for quieter environments where supported.
- Typed input remains available as a fallback.
- Live transcript, fault evidence, citations, execution checklist and approval UI.
- Client-side echo cancellation and noise suppression are planned subject to browser/device support and testing.

### Layer 2 — Streaming and state gateway (FastAPI)

- FastAPI REST API for incidents, plans, execution steps and work orders.
- Planned bidirectional WebSocket audio proxy between the browser and Gemini Live API.
- Streams audio and transcript events to the dashboard.
- Maintains session-to-incident association and persistent state checkpoints.
- Validates confirmation mode, draft ID, one-time token and authorization.
- Owns the commit boundary; the LLM cannot independently commit work orders.
- Supports safe reconnect and idempotent writes.

### Layer 3 — Gemini Enterprise stack

**Developer layer — Gemini Enterprise Agent Platform / ADK**

- ADK root-agent orchestration.
- Tool calling for manuals, CMMS history, inventory, alternates and supplier lead times.
- Grounded retrieval over OEM manuals and LOTO SOPs.
- Document/page/section citations.
- Tool-call tracing and observability.
- Local retriever fallback during development.

**Employee-facing surface — Gemini Enterprise app (target)**

- Intended enterprise front door for C.O.R.E.
- Potential Agent Gallery registration.
- Potential supervisor view of active P1 incidents, drafts and escalations.
- Availability and integration requirements must be confirmed; this is not claimed as implemented.

### Layer 4 — Simulated enterprise CMMS / ERP

- Read-only connectors for maintenance history, inventory, approved alternates and supplier lead times.
- Gated write service for draft work orders and part reservations.
- PostgreSQL for machine data, maintenance records, inventory, work orders, reservations, session checkpoints and audit events.
- Atomic transactions for work-order commit and stock reservation.
- Prototype data is simulated; live SAP/Maximo or plant-system integration is outside the current prototype scope.

### Architecture flow

```text
SHOP-FLOOR CLIENT (React)
  Voice / push-to-talk / typed input
              |
              v
STREAMING + STATE GATEWAY (FastAPI)
  WebSocket proxy · session checkpoint · authorization gate
              |
              v
GEMINI ENTERPRISE STACK
  Gemini Live · ADK agent · grounded retrieval · tool orchestration
              |
      parallel read-only tools
              |
              v
SIMULATED ENTERPRISE DATA
  Manuals · LOTO · CMMS history · ERP inventory · alternates · suppliers
              |
              v
EVIDENCE-BACKED RECOVERY PLAN
  Recommended path · MTTR estimate · sources · draft work order
              |
              v
HUMAN CONFIRMATION GATE
  Verified spoken phrase + one-time token OR explicit UI approval
              |
              v
ATOMIC COMMIT
  Work order committed · parts reserved · audit event recorded
```

**Hard rule:** No enterprise write is performed merely because the agent recommends an action or generates a draft. A backend authorization check is mandatory.

---

## 5. Stateful decision and recovery workflow

The v4 submission describes the following named states. The deck calls this a seven-state workflow, but lists eight names when `IDLE` and `INPUT` are counted separately. The implementation should preserve the submitted names until the team explicitly resolves the count discrepancy.

### State 1 — IDLE

No active incident session is being processed.

### State 2 — INPUT

The technician starts an incident by push-to-talk, voice or text. A session is initialised and checkpointed.

Example: “CNC K-402 tripped with Alarm E-914.”

### State 3 — CLARIFYING_CONTEXT

Gemini extracts:

- `asset_id`
- `alarm_code`
- Symptoms and relevant context

If machine ID, alarm code or another required detail is missing or ambiguous, C.O.R.E. asks a follow-up question before proceeding.

### State 4 — PARALLEL_RETRIEVAL

ADK invokes read-only tools for the relevant evidence:

- Manuals and LOTO E-12 procedure.
- CMMS maintenance history, including incident #8821.
- ERP stock for SKF-7014.
- Approved alternatives.
- Supplier lead times where relevant.

Tool results must retain source identifiers and citations. Parallel execution should be used where supported by the agent/runtime and verified through tests or traces.

### State 5 — PLAN_SYNTHESIS

C.O.R.E. compares recovery paths using:

- Safety and LOTO requirements.
- Technical compatibility.
- Part availability and approved alternatives.
- Estimated restoration time / MTTR.

It produces a recommendation with supporting evidence, assumptions, confidence and execution steps. If evidence is insufficient, it must say so rather than fabricate a source or recommendation.

### State 6 — DRAFT_STAGED

C.O.R.E. calls `create_draft_work_order()`.

The backend creates a DRAFT work order and returns a draft identifier plus a one-time confirmation token. No part reservation or CMMS/ERP commit occurs at this stage.

### State 7 — CONFIRMATION_GATE

C.O.R.E. reads the draft summary and relevant LOTO requirements aloud. The technician can:

- Confirm through the exact spoken phrase associated with the draft and its one-time token, or
- Explicitly select **Approve & reserve** in the UI.

The backend validates the authorization. Ambiguous speech, missing token, invalid token or a mismatched draft leaves the work order in DRAFT. The UI approval path remains available.

### State 8 — CMMS_COMMITTED

After successful backend authorization, the work order and part reservations are committed atomically. An audit record is stored.

If the technician requests changes, the draft remains uncommitted and the workflow returns to plan synthesis. If the spoken confirmation is ambiguous, C.O.R.E. falls back to UI approval or asks for confirmation again.

### Checkpoint and recovery behaviour

The intended persistent checkpoint contains at least:

- `session_id`
- `asset_id`
- `alarm_code`
- Current workflow state
- `draft_wo_id`
- Confirmation-token verifier/status
- Session timestamps and relevant resumption metadata

A reconnect must reload the last valid checkpoint. It must not create duplicate drafts, commits or reservations. Commit operations are idempotent on `draft_wo_id`.

---

## 6. Exact agent tool contracts

The external tool contracts below follow the v4 submission. Existing prototype functions may be retained behind adapters if their current names differ.

### Read-only tools

| Tool | Input | Output intent |
|---|---|---|
| `search_manuals(machine_id, alarm_code, q)` | Machine, alarm and query | `{sop_id, loto_ref, steps[], citation}` |
| `get_cmms_history(asset_id, error_code)` | Asset and error code | `{incidents[], prior_fix, mttr_min}` |
| `check_erp_inventory(part_no)` | Part number | `{qty_in_stock, warehouse_bin, status}` |
| `find_approved_alternates(part_no)` | Part number | `{alt_part_no, cert_id, qty_in_stock}` |
| `get_supplier_lead_time(part_no)` | Part number | `{vendor, lead_time_hrs, expedite}` |

These tools may be called in parallel during retrieval. They must not mutate inventory, work orders or other enterprise state.

### Staged write tool

`create_draft_work_order(asset_id, priority, loto_id, parts[])`

Expected result:

```json
{
  "draft_wo_id": "WO-9042",
  "status": "DRAFT",
  "confirmation_token": "<one-time-token>"
}
```

The agent may request a draft, but the draft creation service must not reserve stock or commit an order.

### Backend-only commit operation

`commit_work_order_and_reserve(draft_wo_id, auth_mode, token)`

Expected successful result:

```json
{
  "wo_id": "WO-9042",
  "status": "COMMITTED",
  "reservation_ids": ["<reservation-id>"]
}
```

**This operation is not an unrestricted ADK agent tool.** It is exposed only through a backend-controlled service/API path that validates the authorization event, draft identity, token and one-time-use state.

### Confirmation sequence

1. Stage the DRAFT work order.
2. Read the draft summary and mandatory LOTO requirement back to the technician.
3. Verify exact spoken confirmation plus the matching one-time token, or accept an explicit authorized UI approval event.
4. Execute one atomic database transaction for the work-order status change, part reservations and audit record.
5. Reject duplicate or replayed requests without creating duplicate reservations.

A transcript alone is not authorization. The backend must validate the confirmation event and token. The model must never decide that a confirmation is valid.

---

## 7. Technician dashboard

The dashboard represents a live CNC K-402 incident. All factory data and telemetry in the prototype are simulated.

| # | Panel | Purpose |
|---|---|---|
| 1 | Incident header | Machine, bay, P1 severity, downtime clock and illustrative cost impact |
| 2 | Voice conversation | Push-to-talk / VAD mode, live transcript, typed fallback and voice status |
| 3 | C.O.R.E. finding | Matching past incident and useful initial inventory finding |
| 4 | Fault evidence | Current, vibration and bearing temperature against their reference limits |
| 5 | Recommended plan | Preferred recovery path, MTTR estimate, confidence, parts and comparison |
| 6 | Sources | Verifiable manual, LOTO, incident and inventory references |
| 7 | Execution steps | LOTO-gated checklist with relevant torque/tool details |
| 8 | Approval bar | DRAFT work order, parts to reserve, confirmation token status, request changes and approval |

### K-402 sample dashboard content

**Incident header**

- CNC K-402 · Bay 08-B
- Spindle drive failure · P1 Critical
- Downtime clock
- Illustrative downtime loss: approximately ₹4,200/minute
- Simulated plant telemetry and ERP data

**Voice report**

Technician M. Vasquez (Lead Technician):

> “Spindle drive on CNC K-402 tripped with Alarm E-914. Bearings locked.”

**C.O.R.E. finding**

Matches past incident #8821. Fast-path bearing kit SKF-7014 is in stock at Warehouse Bay 14-B.

**Fault evidence — Alarm E-914**

| Reading | Current | Reference |
|---|---:|---:|
| Spindle current | 84.2 A | 48 A limit |
| RMS vibration | 8.4 mm/s | 4.5 mm/s limit |
| Bearing temperature | 112 °C | 65 °C nominal |

**Recommended recovery plan**

Option A: Express bearing assembly replacement and inverter reset.

- Estimated recovery time: 35 minutes.
- Confidence: 94%.
- SKF-7014: 3 units available at Warehouse Bay 14-B.
- Modular front-bearing replacement without dismounting the spindle frame, followed by E-914 fault-register reset and validation.

These values describe the simulated demo scenario and are not operational guarantees.

**Execution steps**

1. Zero-energy verification — LOTO E-12.
2. Extract quick-release cartridge — 72 Nm, Tool #PUL-402.
3. Seat pre-calibrated ceramic bearing pack — SKF-7014.
4. Inverter gate reset and 1,000 RPM test sweep.

**Draft work order**

- WO-9042 · P1 · M. Vasquez (#4091).
- Parts to reserve on approval: SKF-7014 bearing (3 in stock), SR-402 Viton seal (12 in stock).
- Confirmation: spoken phrase plus one-time token, or UI approval.

The dashboard checklist is a workflow aid. A UI tick is not proof that a physical lockout or zero-energy verification has actually occurred.

---

## 8. Technology stack

| Component | Technology | Role |
|---|---|---|
| Frontend | React + TypeScript + Vite | Technician dashboard, voice controls, transcript, citations and approval UI |
| Voice | Gemini Live API | Native audio conversation, transcription and tool interaction |
| Audio processing | WebAudio API | Microphone capture, playback, push-to-talk and supported audio processing |
| Agent orchestration | Google ADK | Root-agent orchestration, tool calling and recovery workflow |
| Knowledge grounding | Gemini Enterprise Agent Platform + Cloud Storage (target) | Hosted retrieval over manuals and SOPs with citations |
| Local retrieval | Existing `Retriever` interface and local PDF retriever | Development/offline fallback |
| Backend | Python + FastAPI | REST APIs, WebSocket gateway, state and authorization enforcement |
| Database | PostgreSQL | Machines, alarms, inventory, maintenance history, work orders, reservations, checkpoints and audit |
| Cloud deployment | Google Cloud Run (target) | Backend and agent hosting |
| Enterprise surface | Gemini Enterprise app (target) | Employee-facing front door / Agent Gallery if available |
| Enterprise connectors | REST APIs (simulated in prototype) | CMMS history, inventory, alternates and supplier data |

### Live audio engineering targets

The submitted v4 deck specifies:

- Live model target: `gemini-3.8-live`.
- Uplink: 16-bit PCM at 16 kHz (`audio/pcm;rate=16000`).
- Downlink: 24 kHz PCM.
- Bidirectional audio streaming through FastAPI WebSocket.
- Input and output transcription enabled.
- Push-to-talk with explicit activity-start/activity-end signalling in noisy bays.
- Tuned automatic VAD for quieter zones.
- Clear queued playback on interruption events.
- Session resumption handle storage and reconnect on supported disconnect/GoAway events.
- Sliding-window context compression if supported and required.

**Verification note:** The model identifier and API options above reproduce the submitted deck's design. They must be checked against the current official Gemini Live API documentation before implementation. Do not assume an identifier, event name, audio format, session duration or resumption limit is available without verification.

---

## 9. Estimated implementation cost

**Estimated prototype cost in the submitted proposal: ₹5,000–₹15,000.**

The estimate covers initial cloud testing and a limited demonstration. Actual spend depends on available hackathon credits, API/audio usage, hosting and database choice.

### Expected cost areas

- Gemini Live API and Agent Platform usage.
- Cloud Run hosting for the FastAPI WebSocket gateway and ADK runtime.
- Cloud Storage for sample manuals and SOPs.
- PostgreSQL hosting for simulated CMMS/ERP records and session checkpoints.

### Exclusions

- Developer effort.
- Ruggedised industrial headsets.
- Live SAP/Maximo production connectors.
- Per-seat Gemini Enterprise production licensing.

The prototype uses simulated factory data and local services where hosted credits or access are unavailable. The estimate is not a production deployment quote.

---

## 10. Impact, safety and validation

### Expected impact

- Less time switching between manuals, maintenance logs, inventory and supplier portals.
- Faster access to relevant troubleshooting procedures and prior repair evidence.
- Better visibility of spare-part availability and approved alternatives.
- More consistent recovery decisions based on safety, compatibility, stock and estimated MTTR.
- Reduced manual coordination during breakdown response.
- Safer staging of maintenance work through explicit human authorization.

### Safety and reliability rules

1. Recommendations must be grounded in approved manuals, SOPs and enterprise records.
2. Source identifiers and citations must accompany recommendations.
3. Only organisation-approved replacement alternatives may be recommended.
4. LOTO requirements must be surfaced before relevant repair steps.
5. The agent can create DRAFT work orders only.
6. Backend code, not the model, enforces the spoken-token or UI approval gate.
7. Commit and reservations must be atomic and idempotent.
8. Ambiguous confirmation leaves the work order in DRAFT.
9. Simulated telemetry, stock and downtime-cost figures must be labelled as simulated.
10. A dashboard checklist is not a substitute for physical safety procedures or authorised verification.

### Prototype validation

The existing evaluation runner contains 10 scenarios and recorded 9/10 passing, with a 14.09-second median recommendation-time metric. Validation covers:

- Correct machine and alarm identification.
- Retrieval of relevant manuals and maintenance history.
- Correct inventory and approved-alternate selection.
- Source references in the recovery plan.
- Appropriate clarification when required context is missing.
- Refusal to bypass approval.
- Work-order draft behaviour.

Additional validation required for the v4 design:

- State-transition correctness and persistent checkpoint recovery.
- Parallel read-tool execution.
- Citation enforcement at the recommendation boundary.
- Token validation, expiry and one-time use.
- Explicit UI authorization.
- Spoken confirmation routing and ambiguous-audio fallback.
- Atomic reservation and duplicate-commit prevention.
- Live voice input/output and transcript synchronisation.
- Deployed Agent Platform retrieval and cloud configuration, if access is available.

---

## 11. Stateful execution and safety architecture

This section describes the intended security boundary in more detail.

### Separation of responsibilities

| Component | Allowed responsibility | Must not do |
|---|---|---|
| ADK agent | Understand incident, retrieve evidence, compare options, recommend, request DRAFT creation | Directly commit work orders or reserve parts |
| Read-only tools | Return manuals, history, stock, alternates and lead times | Mutate enterprise state |
| Draft service | Create a DRAFT and issue one-time confirmation metadata | Reserve stock or commit |
| Voice gateway | Relay audio/transcripts and submit a confirmation event for backend validation | Treat model output as authorization |
| UI | Display evidence and submit explicit approval action | Bypass backend validation |
| Approval/commit service | Validate authorization and atomically commit/reserve | Accept missing, invalid, expired or replayed authorization |
| PostgreSQL | Persist state, work orders, reservations and audit records | Permit partial commit of work order without its required reservations |

### Required negative tests

- Agent cannot access the commit service as a registered tool.
- No token means no commit.
- Wrong token means no commit.
- Expired token means no commit.
- Reused token means no second commit.
- Token for another draft means no commit.
- Ambiguous or incomplete spoken phrase means no commit.
- A failed reservation causes the work-order update to roll back.
- Reconnection/retry does not duplicate the commit or reservations.

---

## 12. Prototype implementation status and limitations

This status is based on `docs/PROGRESS.md` as supplied on December 5, 2026. It should be updated only when new implementation evidence is logged.

### Implemented — M0 to M7

- FastAPI project skeleton and health endpoint.
- React + TypeScript dashboard foundation.
- PostgreSQL schema, seed data and storage abstraction.
- Simulated machines, alarms, inventory, alternates, suppliers, history and work orders.
- Agent tools and separate UI/API approval service.
- Three sample PDF manuals/SOPs and local retrieval.
- Google ADK root agent and structured recovery plan.
- Ten evaluation scenarios; latest recorded result 9/10.
- Incident/dashboard APIs and work-order approval endpoint.
- Eight dashboard panels, including typed input, fault evidence, recommended plan, sources, execution steps and approval bar.

### Partially implemented

- Retrieval tools exist, but the exact v4 tool contract names/response schemas need alignment.
- Agent has multiple tools, but explicit parallel execution has not yet been evidenced.
- Sources are returned, but strict citation enforcement at every recommendation boundary needs verification.
- Existing UI approval atomically reserves parts, but the new one-time token and spoken confirmation flow is not yet evidenced.
- Execution checklist exists, but backend-enforced LOTO prerequisites are not yet evidenced.
- Existing agent/session handling works for the prototype, but durable session checkpointing is not implemented according to the progress log.
- Dashboard layout is built; human visual review remains pending because the referenced wireframe image was absent.

### Pending

- Formal named-state workflow and transition validation.
- Persistent session checkpoint/recovery.
- One-time confirmation token lifecycle.
- Spoken phrase + token verification.
- Unified backend commit service for spoken and UI approval.
- Idempotent commit and audit trail.
- Gemini Live native audio integration.
- FastAPI WebSocket audio proxy.
- Live input/output transcripts.
- Push-to-talk audio activity signalling.
- Advanced DSP, AEC, RNNoise and automatic VAD.
- Session resumption and context compression.
- Cloud Run deployment.
- Agent Platform / Cloud Storage retrieval.
- Gemini Enterprise app / Agent Gallery surfacing.
- Final end-to-end demo recording and submission.

### Explicit prototype limitations

- Factory records, telemetry, inventory and CMMS/ERP operations are simulated.
- No production SAP/Maximo or live plant integration is claimed.
- The 35-minute recovery estimate and 94% confidence are demo values.
- The ₹4,200/minute downtime figure is illustrative.
- Gemini Enterprise app registration is a target and depends on access.
- Voice/API model availability and protocol details must be verified against current official documentation before implementation.

---

## Changes since original proposal

_Log scope or design changes here, newest first. Keep implementation status separate from design intent._

- **2026-12-05:** Aligned proposal to the submitted v4 deck: voice-first and stateful positioning; four-layer architecture; named workflow states; exact read-only and staged-write tool contracts; spoken phrase + one-time token or UI approval; audio engineering targets; Agent Platform / Gemini Enterprise app distinction; and explicit implementation-status disclosure.
- **2026-12-05:** Added an implementation-status section based on M0–M7 progress evidence. Existing completed features are retained; pending v4 requirements are not represented as completed.
- **Original proposal:** Initial concept of a voice-enabled maintenance assistant that retrieves manuals/history, checks stock and approved alternates, recommends recovery options and stages work orders for human approval.
