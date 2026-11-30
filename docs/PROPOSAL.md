# C.O.R.E. — Contextual Operations & Recovery Engine

> **Status of this file:** working source of truth for product intent. Text version of the original proposal PDF (`docs/proposal/CORE_Proposal.pdf`, kept unchanged for reference). If scope or design decisions change, update this file and log the change in the "Changes since original proposal" section at the bottom.

- **Team:** Team Flame
- **Team leader:** Divesh Shetty
- **Problem statement:** Voice-Powered Enterprise Knowledge & Decision Agent
- **One-liner:** A voice-first AI agent for intelligent industrial breakdown recovery.
- **Pitch line:** From machine breakdown to recovery decision, through one intelligent agent.

---

## 1. Idea overview

When a machine breaks down, technicians lose time jumping between manuals, SOPs, maintenance logs, inventory and procurement before they can decide how to restore production.

C.O.R.E. simplifies this through an intelligent, voice-first AI agent powered by Google Gemini.

A technician describes the failure by voice or text. The agent:

1. identifies the equipment and symptoms,
2. retrieves relevant troubleshooting procedures,
3. examines previous breakdown records,
4. checks spare-parts availability,
5. verifies approved replacement alternatives.

It then evaluates recovery options on **part availability, technical compatibility, estimated restoration time and operational constraints**, and produces an actionable recommendation, backed by references to the documents and records it used.

The agent also prepares **maintenance work orders, part reservations and escalation requests** for authorised personnel to review and approve.

**Vision:** Turn breakdown management from fragmented, manual coordination into an evidence-driven recovery workflow, helping maintenance teams make faster, safer decisions while minimising downtime.

---

## 2. Differentiators

**How is it different?**
Traditional maintenance chatbots mainly provide information or troubleshooting instructions. C.O.R.E. connects maintenance records, technical documentation, inventory and procurement data to recommend the best recovery path.

**How does it solve the problem?**
It automates breakdown investigation: identifying troubleshooting steps, checking spare-part availability, validating approved alternatives and comparing recovery options by estimated restoration time.

**USP:** From machine breakdown to recovery decision, through one intelligent agent. A voice-first agent that doesn't just tell technicians what went wrong, but helps them decide what to do next, why, and how to get production running faster.

---

## 3. Key features

| # | Feature | Description |
|---|---|---|
| 01 | Voice-first incident reporting | Report failures naturally by voice or text; the AI asks follow-up questions when information is missing. |
| 02 | Intelligent troubleshooting | Retrieves manuals, SOPs, error logs and past maintenance records to identify likely causes and procedures. |
| 03 | Real-time spare-parts lookup | Checks inventory availability, part specifications, warehouse locations and procurement lead times. |
| 04 | Approved alternative identification | Finds technically compatible, organisation-approved replacements when the original part is unavailable. |
| 05 | Intelligent recovery planning | Compares repair and replacement options on availability, compatibility and restoration time, then recommends the best path. |
| 06 | Automated workflow coordination | Prepares work orders, part reservation requests and escalation notices for authorised personnel to approve. |

---

## 4. System architecture

High-level, evidence-driven workflow (Figure 1 in the PDF):

```
INPUT         Technician reports machine failure (voice or text, on the shop floor)
                 │
REASONING     C.O.R.E. engine, powered by Google Gemini
              Understands · Investigates · Compares · Recommends
                 │   queries in parallel
ENTERPRISE    Manuals & SOPs (procedures, specs)
DATA          Maintenance history (past failures, fixes)
              Parts inventory (stock, location)
              Supplier data (alternates, lead times)
                 │
OUTPUT        Recommended recovery plan:
              best option · estimated recovery time · supporting evidence
                 │
ACTION        Human approval: authorised personnel review
              Work order & part reservation: created ONLY after approval
```

**Hard rule:** C.O.R.E. never acts on enterprise systems until a person approves the plan.

---

## 5. Decision & recovery flow

What happens, step by step, from the moment a machine stops.

1. **Machine breakdown:** production line stops.
2. **Technician reports the failure:** voice or text.
3. **Gemini identifies machine, symptoms & error codes:** asks clarifying questions if details are missing.
4. **Parallel information retrieval:**
   - machine manuals & SOPs
   - maintenance history & previous failures
   - inventory, approved alternatives & supplier lead times
5. **Correlate information & identify recovery options.**
6. **Compare options** on: safety, compatibility, availability, recovery time.
7. **Recommend the best recovery plan, with evidence.**
8. **Human approval:** an authorised person reviews the plan.
9. Outcome:
   - **If approved:** prepare work order, reserve parts and notify the team. Recovery process initiated.
   - **If changes needed:** revise the plan or escalate. Loops back to step 7.

---

## 6. Interface wireframe (technician dashboard)

Technician dashboard during a live breakdown. Sample scenario: CNC K-402 spindle failure. (Wireframe image: `docs/design/dashboard-wireframe.png`.) All data shown is simulated.

| # | Panel | Purpose |
|---|---|---|
| 1 | Incident header | Which machine, where, severity, and a live downtime clock so urgency is always visible. |
| 2 | Voice conversation | Hands-free talk with C.O.R.E. The technician's words are transcribed so nothing is misheard. |
| 3 | C.O.R.E. finding | The agent's first insight: a matching past incident and where the fix parts are. |
| 4 | Fault evidence | Live sensor readings against their limits, explaining why the machine tripped. |
| 5 | Recommended plan | The single best option with recovery time, confidence and part availability at a glance. |
| 6 | Sources | The records and procedures the recommendation is based on, so the technician can verify it. |
| 7 | Execution steps | A guided checklist with torque and tool details; progress updates as each step is done. |
| 8 | Approval bar | Nothing is booked until a person approves. One click creates the work order and reserves parts. |

### Sample scenario content shown in the wireframe

**Header:** CNC K-402 · Bay 08-B · Spindle drive failure · P1 Critical · Downtime 00:34:12 · $4,200 / min lost · "Connected to plant systems" · "All data shown is simulated".

**Voice panel:** "Hold Space or tap to talk". Technician M. Vasquez (Lead technician) says: *"Spindle drive on CNC K-402 tripped with Alarm E-914. Bearings locked."*

**C.O.R.E. finding:** "This matches past incident #8821. A fast-path bearing kit is in stock at Warehouse Bay 14-B."

**Fault evidence (Alarm E-914):** spindle inverter tripped on instantaneous overcurrent.

| Reading | Current | Limit |
|---|---|---|
| Current | 84.2 A | 48 A |
| RMS vibration | 8.4 mm/s | 4.5 mm/s |
| Bearing temperature | 112 °C | 65 °C nominal |

**Recommended recovery plan:** *Option A: Express bearing assembly replacement & inverter gate reset.*
- Estimated recovery time: 35 min
- Confidence: 94%
- Parts: in stock (all parts available)
- Modular swap of the front bearing pack without dismounting the spindle frame; clears E-914 fault registers in the PLC and validates thermal dissipation.
- "Compare other options" is available.
- Based on: Incident #8821 · LOTO procedure E-12 · Inventory SKF-7014.

**Execution steps:**
1. Zero-energy verification (LOTO #E-12): done
2. Extract quick-release cartridge. Torque 72 Nm, Tool #PUL-402 (next)
3. Seat pre-calibrated ceramic bearing pack (SKF-7014)
4. Inverter gate reset & 1,000 RPM test sweep

**Approval bar:** Draft work order WO-9042 · P1 · Assignee M. Vasquez (#4091). Parts to reserve on approval: SKF-7014 bearing (3 in stock), SR-402 Viton seal (12 in stock). Buttons: **Request changes** / **Approve & reserve parts**.

---

## 7. Technologies

| Component | Technology | Purpose |
|---|---|---|
| Frontend | React.js + TypeScript | Technician dashboard |
| AI model | Google Gemini | Reasoning, understanding and decision-making |
| Agent orchestration | Google Agent Development Kit (ADK) | Multi-step agent workflows and tool calling |
| Voice interaction | Gemini Live API | Real-time voice conversations |
| Knowledge retrieval (RAG) | Gemini Enterprise Agent Platform | Retrieval from technical documents and enterprise knowledge |
| Backend & APIs | Python + FastAPI | Business logic and enterprise system integrations |
| Database | PostgreSQL | Machine records, inventory, maintenance history and work orders |
| Document storage | Google Cloud Storage | Manuals, SOPs and technical documentation |
| Cloud deployment | Google Cloud Run | Hosting backend and agent services |
| Enterprise integration | REST APIs | CMMS, ERP, inventory and supplier systems |

**Prototype approach:** The prototype uses simulated factory data, sample maintenance records, inventory datasets and technical documents. Integration with live enterprise systems can follow in later deployments.

**Gemini Enterprise integration:** Gemini Enterprise is the intelligent foundation, giving secure access to enterprise knowledge, technical documentation and connected business systems. The agent uses Gemini's reasoning, document understanding and tool-calling to coordinate the recovery workflow.

---

## 8. Agent workflow

A continuous reasoning-and-action cycle that moves beyond information retrieval to decision support and workflow automation.

| Step | Name | What it does |
|---|---|---|
| 01 | Understand | Receives voice or text input and identifies the machine, symptoms and error codes. Asks clarifying questions when information is incomplete. |
| 02 | Retrieve | Searches connected enterprise sources for manuals, SOPs, troubleshooting procedures and previous maintenance records. |
| 03 | Investigate | Uses integrated tools and APIs to check spare-parts inventory, approved alternatives and supplier availability. |
| 04 | Analyse & recommend | Evaluates recovery options on technical compatibility, safety, availability and estimated restoration time. |
| 05 | Take action | Presents an evidence-backed plan and prepares work orders, part reservations and notifications for human approval. |

---

## 9. Estimated implementation cost

**Estimated prototype cost: ₹5–15k.** Covers initial cloud infrastructure, API usage and prototype testing for a limited demonstration.

**Excludes:** developer effort, hardware procurement, production-grade integrations and Gemini Enterprise licensing.

**The prototype will use:**
- Google Gemini API and available usage credits for AI reasoning and voice
- Google Cloud Run for backend and agent deployment
- Cloud Storage for sample manuals, SOPs and technical documents
- PostgreSQL for sample machine, inventory and maintenance records
- Simulated enterprise data instead of costly live ERP/CMMS integrations

Free-tier services and Google Cloud credits will be used wherever eligible. Production costs will be evaluated based on usage, integrations and infrastructure needs.

---

## 10. Impact, safety & validation

### Expected impact
- Less time spent searching across multiple systems during breakdowns.
- Faster, evidence-based maintenance and recovery decisions.
- Less production downtime through better spare-parts visibility and recovery planning.
- Less manual coordination between maintenance, inventory and procurement teams.

### Safety & reliability (design rules)
- Recommendations are grounded in approved manuals, SOPs and enterprise records.
- Only organisation-approved replacement alternatives are suggested.
- Source references support every AI-generated recommendation.
- Human approval is required before work orders, part reservations or operational actions are executed.

### Prototype validation
Evaluated on simulated breakdown scenarios, measuring:
- accuracy of troubleshooting information
- correctness of spare-parts availability and alternatives
- quality of recommended recovery plans
- time taken to produce an actionable recommendation

---

## Changes since original proposal

_Log scope or design changes here, newest first. Format: `YYYY-MM-DD: what changed and why`._

- _(none yet)_
