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

## D15 — No Approver Authentication / RBAC on `/approve` — 2026-12-05
- **What failed / gap:** `POST /api/work-orders/{id}/approve` does not authenticate the HTTP caller or verify role/session identity. `approved_by` is accepted as free text from the request body (only model/agent actor strings are rejected by backend code).
- **Tried:** Added backend actor-string guardrails, audit logging (`UI_APPROVAL`), and atomic/idempotent commit logic (`tests/test_safety.py`, `tests/test_state_machine.py`). Full SSO/RBAC identity provider integration is out of scope for the hackathon prototype.
- **Needed from human:** For production, put `/approve` behind authenticated SSO/OIDC + RBAC (e.g., licensed shift supervisor role). For Cloud Run demo deployment, keep the service private (`--no-allow-unauthenticated`) and use `gcloud run services proxy` as documented in `docs/DEPLOY.md` (do not expose `--allow-unauthenticated` publicly unless accepted as a temporary demo risk).
- **Safe fallback:** Disclosed explicitly in `README.md`, `docs/DEPLOY.md`, and demo narration.

---

## M9 — Cloud Run Deployment & Gemini Enterprise / Agent Platform Surfacing — 2026-12-06
- **What failed / gap:**
  1. **Cloud Run deployment pending human execution:** `Dockerfile`, `.dockerignore`, `backend/db/reset.py`, and `docs/DEPLOY.md` are prepared and locally verified against the container entrypoint (`uvicorn` on `PORT=8080` serving API + built SPA + DB health check). Live GCP provisioning (`gcloud` commands in `docs/DEPLOY.md`) has not been run yet because cloud-creating commands are human-run only (and `docker`/`gcloud` are not installed on this local machine).
  2. **Hosted Agent Platform retrieval & Gemini Enterprise App / Agent Gallery:** Not implemented (explicitly out of scope for the M9 spike and dependent on GCP Enterprise / Agent Gallery account access). `search_manuals` currently runs on `LocalManualRetriever` (hybrid Gemini `gemini-embedding-001` + lexical TF-IDF over `data/manuals/`).
- **Tried:** Verified official Cloud Run, Cloud SQL Unix socket, and Secret Manager docs; built multi-stage container config and private-by-default PowerShell deployment runbook; verified container entrypoint locally on `PORT=8080`.
- **Needed from human:** Run the ordered commands in `docs/DEPLOY.md` from a machine with `gcloud` authenticated to the GCP project, or present the verified local prototype honestly.
- **Safe fallback:** Local FastAPI + PostgreSQL + Vite + ADK + Gemini Live prototype runs end-to-end with zero errors and is fully demoable locally.

---

## M10 — Human-Owned Submission Items (Demo Video & Organizer UGC Clarification) — 2026-12-06
- **What failed / gap:**
  1. **Demo video:** Recording, reviewing, and uploading the K-402 demo video requires human execution.
  2. **User generated content (10% judging criterion):** Organizer definition of what counts for this 10% weight has not been confirmed in the repository.
- **Tried:** Completed `docs/judging-checklist.md` with honest statuses and verified the full local K-402 flow and test/eval suites.
- **Needed from human:** Confirm the UGC requirement with organizers, record and upload the demo video, and submit the portal form before the deadline.
- **Safe fallback:** Demo script, eval table, disclosures, and reproducible <10-minute README setup are ready for recording.
