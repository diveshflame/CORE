# Blocked & Unresolved Items

Last updated: 2026-12-06

This file tracks unresolved blockers, open safety/security gaps, and human-owned dependencies that cannot be closed by code alone.

---

## D5 — Unsourced Safety Procedure Steps (`[TODO - HUMAN MAINTENANCE ENGINEER]`) — 2026-12-05
- **What failed / gap:** Three safety-critical procedure sections are not backed by OEM source manuals in the simulated dataset: (1) LOTO #E-12 energy restore/release sequence, (2) OEM inverter gate reset sequence, and (3) 1,000 RPM spindle test sweep duration and failure escalation criteria.
- **Tried:** Audited all generated manuals in `data/manuals/` (`MAN-K402-ALARMS.pdf`, `SOP-LOTO-E12.pdf`, `SOP-BEARING-REPLACEMENT.pdf`) and replaced unsourced steps with explicit `[TODO - HUMAN MAINTENANCE ENGINEER]` placeholders rather than inventing safety instructions (verified in `tests/test_phase3_agent.py`).
- **Needed from human:** Real OEM manuals and sign-off from a qualified maintenance/safety engineer before any real plant use.
- **Safe fallback:** For the hackathon prototype, C.O.R.E. surfaces the `[TODO - HUMAN MAINTENANCE ENGINEER]` markers honestly and discloses that all factory data and manuals are simulated.

---

## D15 — Enterprise SSO/RBAC & Full-API Auth Scope — 2026-12-06
- **What is implemented vs. remaining gap:** A prototype HMAC-SHA256 signed-cookie sign-in flow (`backend/app/routes/auth.py`, `backend/app/services/auth.py`, `frontend/src/components/LoginPage.tsx`) gates the cockpit UI. With `AUTH_REQUIRED=true`, **only `POST /api/work-orders/{id}/approve`** requires the session cookie (`401` without it, `403` for the `technician` role, and binds `approved_by` to the signed session user). Chat (`POST /api/incidents/chat`), the voice WebSocket (`/api/voice/{session_id}`), step ticks, `request-changes`, and read endpoints do **not** require sign-in. The one-tap judge login (`Enter the demo` / `POST /api/auth/judge-login`) gives the `Shift Supervisor` role (full approval rights) to anyone who clicks it. **This sign-in is a demo convenience, not security**, and a public link lets anyone use the demo's Gemini quota as well as approve work orders (`AUTH_REQUIRED` also defaults to `false` locally, and accounts are configured via env vars rather than an enterprise IdP).
- **Tried:** Added signed `HttpOnly` / `SameSite=Lax` / `Secure`-on-HTTPS session cookies, role-based approval gating (`tests/test_auth.py`), backend actor-string guardrails, audit logging (`UI_APPROVAL`), and atomic/idempotent commit logic (`tests/test_safety.py`, `tests/test_state_machine.py`). Full enterprise SSO/OIDC + RBAC integration is out of scope for the hackathon prototype.
- **Needed from human:** For production, put the entire API and WebSocket behind enterprise SSO/OIDC + RBAC (e.g., licensed shift supervisor role) and set `AUTH_REQUIRED=true` + a strong `AUTH_SECRET`. For Cloud Run demo deployment, keep the service private (`--no-allow-unauthenticated`) and use `gcloud run services proxy` as documented in [docs/DEPLOY.md](DEPLOY.md).
- **Safe fallback:** Disclosed explicitly in [README.md](../README.md), [docs/DEPLOY.md](DEPLOY.md), and demo narration.

---

## M9 — Hosted Agent Platform Retrieval, Public URL & Gemini Enterprise Surfacing — 2026-12-06
- **What is done (human-executed & verified):** Private Cloud Run service (`core-app`, `asia-south1`, `--min-instances=1 --max-instances=1`, `--timeout=3600`) + Cloud SQL PostgreSQL 16 (`core-pg`) + Secret Manager, built with Cloud Build and seeded via the `core-seed` Job. Verified end-to-end by the human through `gcloud run services proxy`: `/health` (`database: ok`), K-402 machine endpoint, SPA served, typed K-402 flow producing `DRAFT WO-9042`, voice push-to-talk with a spoken summary over the deployed WebSocket (`gemini-3.8-live`), UI approval with reservations `3->2` and `12->11`, and duplicate approval returning `409`. **Public link status:** private (no public unauthenticated URL).
- **What is not done / not demonstrated:**
  1. **Public unauthenticated URL:** Intentionally kept private behind `gcloud run services proxy` (no `--allow-unauthenticated`, given D15).
  2. **Hosted Agent Platform retrieval:** Not implemented; `search_manuals` runs on `LocalManualRetriever` (hybrid Gemini `gemini-embedding-001` + lexical TF-IDF over `data/manuals/`).
  3. **Gemini Enterprise app / Agent Gallery surfacing:** Not implemented (access-dependent / out of scope for M9).
  4. **Evals against deployed service:** The 10-scenario eval suite (`python -m evals.run`, `8/10` passed) was run locally against `gemini-3.5-flash-lite`, not against the deployed Cloud Run service.
  5. **Spoken commit:** Disabled by design (`ENABLE_VOICE_COMMIT=false`; voice cannot approve work orders; UI-only approval). Voice overlay, auto end-of-turn, and rule-based spoken reply shortening are implemented.
- **Needed from human:** None required for the private Cloud Run demo; only needed if a public demo URL (accepting D15 risk) or hosted Agent Platform / Gemini Enterprise Gallery surfacing is required.
- **Safe fallback:** Present the verified private Cloud Run deployment (via `gcloud run services proxy`) or local prototype honestly, disclosing all items above.

---

## M10 — Demo Video, UGC Clarification & Portal Submission — 2026-12-06
- **What is pending:** Recording and uploading the final demo video, clarifying the 10% User Generated Content (UGC) requirement with hackathon organizers, and completing final portal submission.
- **Needed from human:** Record/upload demo video, confirm UGC criteria with organizers, and submit before the deadline.