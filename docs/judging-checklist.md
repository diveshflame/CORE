# Judging checklist

Prototype is scored on five weighted criteria. Tick items as they are built and
verified, and use this file to plan the demo video.

Last updated: <27-11-2026>

## 1. Gemini Enterprise capability (25%)

| Done | Item | Shown in demo as |
|---|---|---|
| [ ] | Agent built with ADK on Gemini models | Agent dev UI or code walkthrough |
| [ ] | Agent calls tools (manuals, history, inventory, alternates, work order draft) | Tool calls visible in the UI |
| [ ] | Grounded retrieval over manuals with source references | Sources panel on the recommendation |
| [ ] | Voice conversation via Gemini Live API | Technician speaks, agent answers aloud |
| [ ] | Agent running on Agent Platform / deployed on Cloud Run | Cloud console view |
| [ ] | Agent surfaced in the Gemini Enterprise app (if access is available) | Agent opened inside the app |

Open question: what the organizers count as "on Gemini Enterprise" (confirm before Dec 3).

## 2. Product quality & execution (25%)

| Done | Item | Shown in demo as |
|---|---|---|
| [ ] | K-402 / E-914 scenario works end to end with no errors | One uninterrupted run |
| [ ] | Dashboard matches the wireframe (header, voice, plan, sources, steps, approval) | Full-screen walkthrough |
| [ ] | Approval step works: nothing is created until a human approves | Click "Approve & reserve parts", work order appears |
| [ ] | Typed-input fallback if voice fails | Not shown unless needed |
| [ ] | Eval run passes on the test scenarios | Results table shown briefly |
| [ ] | Public or hosted demo link works | Link in the submission |
| [ ] | README lets someone run it in under 10 minutes | Repo page |

## 3. Use case & business impact (20%)

| Done | Item | Shown in demo as |
|---|---|---|
| [ ] | Problem stated with downtime cost ($4,200/min in the wireframe) | Opening 15 seconds |
| [ ] | Before/after: time to a recovery decision, manual vs C.O.R.E. | One comparison line from eval timings |
| [ ] | Who adopts it: technician, maintenance lead, inventory team | Closing slide or narration |
| [ ] | Prototype uses simulated data, with a clear path to CMMS/ERP integration | Stated honestly in the video |

## 4. Innovation & presentation (20%)

| Done | Item | Shown in demo as |
|---|---|---|
| [ ] | Decision support, not a chatbot: options compared, one recommended, reasons given | "Compare other options" view |
| [ ] | Approved alternates when the original part is out of stock | Scenario variant in the demo |
| [ ] | Safety by design: human approval, source-backed answers | Called out in narration |
| [ ] | Demo video is tight and scripted, audio is clear | Final video |
| [ ] | One-line pitch repeated at start and end | "From machine breakdown to recovery decision, through one intelligent agent." |

## 5. User generated content (10%)

Unclear what this requires; confirm with the organizers before Dec 3.

| Done | Item | Notes |
|---|---|---|
| [ ] | Find out what counts (public video, social posts, user-submitted data?) | Ask organizers |
| [ ] | Do whatever it requires | TBD |

## Demo video checklist (Dec 5)

- [ ] Script written with a time per section
- [ ] Fresh seed data loaded, app in a clean state
- [ ] Backup recording of the voice flow in case it fails live
- [ ] Final cut under the length limit (check the limit)
- [ ] Uploaded and link tested in a private window

## Submission checklist (Dec 6)

- [ ] Demo video link 
- [ ] Repo link, with no secrets committed
- [ ] Hosted prototype link (if required)
- [ ] Any form or one-pager the portal asks for
- [ ] Submitted with buffer time before the deadline