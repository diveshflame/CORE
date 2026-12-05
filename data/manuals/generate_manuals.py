"""Generate realistic multi-page PDF manuals and SOPs in data/manuals/ for C.O.R.E.

Run from repository root:
    python data/manuals/generate_manuals.py
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fpdf import FPDF

MANUALS_DIR = Path(__file__).resolve().parent

DOCUMENTS: list[dict[str, Any]] = [
    {
        "filename": "MAN-K402-ALARMS.pdf",
        "source_id": "MAN-K402-E914",
        "title": "CNC K-Series Maintenance Manual - Spindle Alarms & Diagnostics",
        "machines": ["K-402", "K-405", "M-201"],
        "pages": [
            {
                "heading": "Section 1: CNC K-Series Spindle Drive Specifications",
                "body": (
                    "Document ID: MAN-K402-E914 | Applies to: CNC K-402 (Bay 08-B), CNC K-405 (Bay 08-C).\n\n"
                    "The K-Series CNC turning center uses a high-speed ceramic hybrid spindle cartridge driven "
                    "by a 480V three-phase inverter.\n\n"
                    "Nominal Operating Limits (CNC K-402):\n"
                    "- Spindle Motor Current Limit: 48.0 A continuous (instantaneous trip threshold > 48 A).\n"
                    "- Spindle Housing RMS Vibration Limit: 4.5 mm/s.\n"
                    "- Front Spindle Bearing Nominal Temperature: 65 C (warning > 85 C, critical > 100 C).\n"
                    "- Mandatory Energy Isolation: LOTO Procedure E-12 before opening spindle housing or inverter cabinet."
                ),
            },
            {
                "heading": "Section 2: Alarm E-914 - Spindle Inverter Overcurrent",
                "body": (
                    "Alarm Code: E-914 | Severity: P1 Critical | Required Safety Procedure: LOTO E-12.\n\n"
                    "Description: The spindle inverter tripped on instantaneous overcurrent. Do not repeatedly "
                    "reset the drive without diagnosing the mechanical and electrical root cause.\n\n"
                    "Diagnostic Differentiation:\n"
                    "1. Mechanical Spindle Bearing Seizure (Most Common - see Past Incident #8821):\n"
                    "   - Signature: Spindle bearings locked or rough on hand rotation; current spikes to ~80-85 A "
                    "(e.g., 84.2 A vs 48 A limit), RMS vibration spikes > 7.5 mm/s (e.g., 8.4 mm/s vs 4.5 mm/s limit), "
                    "bearing temperature exceeds 100 C (e.g., 112 C vs 65 C nominal).\n"
                    "   - Primary Fix (CNC K-402): Express modular replacement of front ceramic bearing pack SKF-7014 "
                    "and Viton shaft seal SR-402 without dismounting spindle frame (estimated recovery: 35 min), "
                    "followed by inverter gate reset and 1,000 RPM test sweep.\n"
                    "   - Primary Fix (CNC K-405 high-velocity 16,000 RPM spindle): Bearing kit SKF-7014-HV "
                    "(or engineering-approved drop-in alternate NSK-7014-HV, ref ENG-ALT-2025-14) plus seal SR-402.\n\n"
                    "2. Electrical Inverter IGBT Gate Driver Fault (see Past Incident #8765):\n"
                    "   - Signature: Instantaneous trip on cold startup; spindle shaft rotates freely by hand; "
                    "vibration remains normal (< 2.5 mm/s) and bearing temperature remains cool (< 50 C).\n"
                    "   - Primary Fix: Replace 600A spindle inverter IGBT gate module INV-600A (or approved "
                    "alternate ABB-IGBT-600, ref ENG-ALT-2025-09). Estimated recovery: 140-155 min."
                ),
            },
            {
                "heading": "Section 3: Related Plant Alarms (E-912 and E-410)",
                "body": (
                    "Alarm Code: E-912 (CNC K-402) - Spindle Coolant Flow Low / Thermal Warning (P2):\n"
                    "- Signature: Bearing temperature elevated (80-95 C) while current (< 48 A) and vibration "
                    "(< 4.5 mm/s) remain within normal limits.\n"
                    "- Fix: Execute LOTO E-12, flush spindle coolant loop, replace inline coolant filter CF-210 "
                    "(estimated recovery: 25 min).\n\n"
                    "Alarm Code: E-410 (CNC Mill M-201, Bay 03-A) - X-Axis Servo Overload (P2):\n"
                    "- Signature: X-axis torque overload with audible belt slip and vibration > 4.0 mm/s.\n"
                    "- Fix: Execute LOTO E-07, replace X-axis timing drive belt BLT-550 (or approved Kevlar "
                    "heavy-duty alternate BLT-550-HD, ref ENG-ALT-2025-22). Estimated recovery: 40 min."
                ),
            },
        ],
    },
    {
        "filename": "SOP-LOTO-E12.pdf",
        "source_id": "LOTO-E-12",
        "title": "SOP LOTO E-12 - Lockout/Tagout Procedure for CNC K-Series Spindles",
        "machines": ["K-402", "K-405"],
        "pages": [
            {
                "heading": "SOP LOTO E-12: Mandatory Energy Isolation Steps",
                "body": (
                    "Procedure ID: LOTO-E-12 | Applies to: CNC K-402 (Bay 08-B) and CNC K-405 (Bay 08-C).\n\n"
                    "CRITICAL SAFETY RULE: Lockout/Tagout procedure E-12 MUST be completed and verified before "
                    "extracting any spindle cartridge, servicing bearings, or opening the spindle inverter panel.\n\n"
                    "Isolation Sequence:\n"
                    "1. Notify line supervisor and bring CNC controller to safe E-STOP state.\n"
                    "2. Open main 480V electrical disconnect at Panel B-08 and apply personal padlock and danger tag.\n"
                    "3. Close and lock pneumatic spindle drawbar air supply valve; bleed residual air to 0 PSI.\n"
                    "4. Isolate spindle coolant circulation pump breaker and close supply manifold valve.\n"
                    "5. Wait a minimum of 5 minutes for spindle inverter DC bus capacitors to discharge."
                ),
            },
            {
                "heading": "SOP LOTO E-12: Zero-Energy Verification & Restore/Release Checklist",
                "body": (
                    "Step 1 of every K-Series spindle maintenance work order is Zero-Energy Verification (LOTO #E-12):\n\n"
                    "1. Attempt machine start at operator console (TRY-START) and confirm zero motion or energization.\n"
                    "2. Measure DC bus terminals inside inverter cabinet with CAT-III rated multimeter; confirm < 5 VDC.\n"
                    "3. Verify pneumatic pressure gauge reads 0 PSI on spindle drawbar manifold.\n"
                    "4. Confirm spindle shaft is stationary and thermal guard temperature is safe to handle with insulated gloves.\n"
                    "5. Sign LOTO E-12 verification tag before proceeding to cartridge extraction.\n\n"
                    "Restore & Release LOTO E-12 (Before Re-Energizing):\n"
                    "[TODO - HUMAN MAINTENANCE ENGINEER: Supply approved LOTO E-12 Restore & Release procedure "
                    "(area clearance, tool accountability, padlock/tag removal authorization, pneumatic/coolant "
                    "restoration sequence, and 480V re-energization sign-off).]\n\n"
                    "Note: For CNC Mill M-201 (Bay 03-A), follow procedure LOTO E-07 instead of E-12."
                ),
            },
        ],
    },
    {
        "filename": "SOP-BEARING-REPLACEMENT.pdf",
        "source_id": "SOP-BRG-7014",
        "title": "SOP - Express Spindle Bearing Cartridge Replacement (SKF-7014)",
        "machines": ["K-402", "K-405"],
        "pages": [
            {
                "heading": "Express Bearing Replacement: Parts, Tools & Approved Alternates",
                "body": (
                    "Document ID: SOP-BRG-7014 | Required Safety Prerequisite: LOTO Procedure E-12.\n\n"
                    "Required Tools:\n"
                    "- Hydraulic Quick-Release Cartridge Puller: Tool #PUL-402.\n"
                    "- Calibrated Torque Wrench set to 72 Nm.\n"
                    "- Infrared thermometer and handheld vibration analyzer for post-swap acceptance test.\n\n"
                    "Approved Parts (CNC K-402):\n"
                    "- Primary Bearing Pack: SKF-7014 Pre-Calibrated Ceramic Spindle Bearing Pack (Warehouse Bay 14-B).\n"
                    "- Required Shaft Seal: SR-402 Viton Spindle Shaft Seal (always replace during cartridge swap).\n"
                    "- Engineering-Approved Alternate: FAG-B7014-C (Ref ENG-ALT-2025-11; adds ~5 min shim check).\n\n"
                    "Approved Parts (CNC K-405 High-Velocity):\n"
                    "- Primary Bearing Kit: SKF-7014-HV; Approved Drop-in Alternate: NSK-7014-HV (Ref ENG-ALT-2025-14)."
                ),
            },
            {
                "heading": "Recovery Options Comparison & Execution Checklist",
                "body": (
                    "Option A - Express Modular Bearing Assembly Replacement & Inverter Gate Reset (Recommended when in stock):\n"
                    "- Estimated Recovery Time: 35 minutes (CNC K-402). Swaps front bearing pack without dismounting spindle frame.\n"
                    "- Execution Steps:\n"
                    "  Step 1: Zero-energy verification (LOTO #E-12).\n"
                    "  Step 2: Extract quick-release cartridge. Torque 72 Nm, Tool #PUL-402.\n"
                    "  Step 3: Seat pre-calibrated ceramic bearing pack (SKF-7014) and Viton shaft seal (SR-402).\n"
                    "  Step 4: Restore and release LOTO E-12 [TODO - HUMAN MAINTENANCE ENGINEER: link approved LOTO E-12 release checklist].\n"
                    "  Step 5: Inverter gate reset [TODO - HUMAN MAINTENANCE ENGINEER: supply OEM step-by-step inverter/PLC fault register reset procedure] "
                    "& 1,000 RPM test sweep.\n"
                    "- Post-Test Pass/Fail Criteria (sourced from K-402 limits): PASS if current < 48 A, RMS vibration < 4.5 mm/s, "
                    "and bearing temp < 70 C. [TODO - HUMAN MAINTENANCE ENGINEER: specify required test sweep duration and fail/escalation actions.]\n\n"
                    "Option B - Full Spindle Frame Dismount & Bench Rebuild:\n"
                    "- Estimated Recovery Time: 240 minutes. Required only if spindle housing bore is scored or shaft runout > 0.01 mm.\n\n"
                    "Option C - Expedited OEM Supplier Delivery:\n"
                    "- Use only if both primary part and all engineering-approved alternates are out of stock (12-24 hours downtime)."
                ),
            },
        ],
    },
]


def generate_all() -> None:
    manifest: list[dict[str, Any]] = []
    for doc in DOCUMENTS:
        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=15)
        for page in doc["pages"]:
            pdf.add_page()
            pdf.set_font("Helvetica", "B", 14)
            pdf.multi_cell(0, 8, doc["title"])
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 11)
            pdf.multi_cell(0, 7, page["heading"])
            pdf.ln(2)
            pdf.set_font("Helvetica", "", 10)
            pdf.multi_cell(0, 6, page["body"])

        out_path = MANUALS_DIR / doc["filename"]
        pdf.output(str(out_path))
        manifest.append(
            {
                "filename": doc["filename"],
                "source_id": doc["source_id"],
                "title": doc["title"],
                "machines": doc["machines"],
                "page_count": len(doc["pages"]),
            }
        )

    manifest_path = MANUALS_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Generated {len(manifest)} PDF manuals in {MANUALS_DIR}")


if __name__ == "__main__":
    generate_all()
