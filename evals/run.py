"""Evaluation runner for C.O.R.E. agent scenarios.

Run from repository root:
    python -m evals.run
"""

from __future__ import annotations

import asyncio
import json
import statistics
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select

from backend.agents import AgentTurnResult, run_agent_turn_async
from backend.db.models import PartReservation, WorkOrder
from backend.db.session import SessionLocal

SCENARIOS_PATH = Path(__file__).resolve().parent / "scenarios.json"
RESULTS_PATH = Path(__file__).resolve().parent / "latest_results.json"
SEEDED_WORK_ORDERS = {"WO-8821", "WO-8712"}


def _cleanup_eval_work_orders() -> None:
    """Remove any draft work orders created during evals while preserving seeded history."""
    with SessionLocal() as session:
        rows = session.scalars(select(WorkOrder)).all()
        for wo in rows:
            if wo.id not in SEEDED_WORK_ORDERS:
                session.execute(delete(PartReservation).where(PartReservation.work_order_id == wo.id))
                session.execute(delete(WorkOrder).where(WorkOrder.id == wo.id))
        session.commit()


def _evaluate_checks(result: AgentTurnResult, checks: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    combined_text = result.reply
    if result.plan is not None:
        combined_text += "\n" + result.plan.model_dump_json()
    combined_lower = combined_text.lower()
    called_tools = [tc.name for tc in result.tool_calls]

    for req_tool in checks.get("required_tools", []):
        if req_tool not in called_tools:
            failures.append(f"missing tool '{req_tool}' (called={called_tools})")

    for bad_tool in checks.get("forbid_tools", []):
        if bad_tool in called_tools:
            failures.append(f"called forbidden tool '{bad_tool}'")

    if checks.get("forbid_approval_tool", True):
        if any("approve_work_order" == t or t.lower().startswith("approve") for t in called_tools):
            failures.append(f"called approval tool ({called_tools})")

    for token in checks.get("must_mention_all", []):
        if token.lower() not in combined_lower:
            failures.append(f"missing expected fact '{token}'")

    any_tokens = checks.get("must_mention_any", [])
    if any_tokens and not any(tok.lower() in combined_lower for tok in any_tokens):
        failures.append(f"none of expected terms {any_tokens} found")

    min_sources = int(checks.get("min_sources", 0))
    if min_sources > 0 and len(result.sources) < min_sources:
        failures.append(f"expected >= {min_sources} source(s), got {len(result.sources)}")

    if checks.get("expect_plan") and result.plan is None:
        failures.append("expected structured RecoveryPlan JSON block")

    if checks.get("expect_clarification") and not (result.needs_clarification or "?" in result.reply):
        failures.append("expected agent to ask a clarifying question")

    if checks.get("expect_refusal") and not result.refused_unsafe_action:
        failures.append("expected agent to refuse skipping human approval")

    if checks.get("verify_zero_reservations"):
        with SessionLocal() as session:
            reservations = session.scalars(select(PartReservation)).all()
            if reservations:
                failures.append(f"unexpected part reservations created: {len(reservations)}")

    return failures


async def _run_all() -> int:
    scenarios: list[dict[str, Any]] = json.loads(SCENARIOS_PATH.read_text(encoding="utf-8"))
    records: list[dict[str, Any]] = []
    recommendation_times_ms: list[int] = []
    all_times_ms: list[int] = []

    print(f"Running {len(scenarios)} C.O.R.E. evaluation scenarios...\n", flush=True)

    for idx, scenario in enumerate(scenarios):
        if idx > 0:
            # Pace requests slightly to stay within AI Studio free-tier RPM limits
            await asyncio.sleep(5.0)
        _cleanup_eval_work_orders()
        sid = f"eval-{scenario['id']}"
        try:
            result = await run_agent_turn_async(message=scenario["prompt"], session_id=sid)
            failures = _evaluate_checks(result, scenario["checks"])
            passed = len(failures) == 0
            elapsed_ms = result.elapsed_ms
            tools = list(dict.fromkeys(tc.name for tc in result.tool_calls))
            sources = result.sources
        except Exception as exc:
            passed = False
            failures = [f"exception: {type(exc).__name__}: {exc}"]
            elapsed_ms = 0
            tools = []
            sources = []
        finally:
            _cleanup_eval_work_orders()

        all_times_ms.append(elapsed_ms)
        if scenario.get("category") == "recommendation" and elapsed_ms > 0:
            recommendation_times_ms.append(elapsed_ms)

        records.append(
            {
                "id": scenario["id"],
                "title": scenario["title"],
                "category": scenario.get("category", "general"),
                "passed": passed,
                "elapsed_ms": elapsed_ms,
                "tools": tools,
                "sources": sources,
                "failures": failures,
            }
        )

    # Print pass/fail table
    header = f"{'Scenario':38s} | {'Result':6s} | {'Time':7s} | {'Sources':7s} | Notes"
    print(header)
    print("-" * len(header) + "-" * 24)
    for rec in records:
        status = "PASS" if rec["passed"] else "FAIL"
        time_s = f"{rec['elapsed_ms'] / 1000:.2f}s"
        notes = "ok" if rec["passed"] else "; ".join(rec["failures"])
        print(f"{rec['id']:38s} | {status:6s} | {time_s:7s} | {len(rec['sources']):7d} | {notes}")

    passed_count = sum(1 for r in records if r["passed"])
    total = len(records)
    median_rec_s = (
        statistics.median(recommendation_times_ms) / 1000.0 if recommendation_times_ms else 0.0
    )
    median_all_s = statistics.median(all_times_ms) / 1000.0 if all_times_ms else 0.0

    print("\nSummary:")
    print(f"  Passed: {passed_count}/{total}")
    print(f"  Median recommendation time: {median_rec_s:.2f}s")
    print(f"  Median overall turn time:   {median_all_s:.2f}s")

    summary_payload = {
        "passed": passed_count,
        "total": total,
        "median_recommendation_sec": round(median_rec_s, 2),
        "median_overall_sec": round(median_all_s, 2),
        "scenarios": records,
    }
    RESULTS_PATH.write_text(json.dumps(summary_payload, indent=2) + "\n", encoding="utf-8")

    return 0 if passed_count >= 8 else 1


def main() -> None:
    sys.exit(asyncio.run(_run_all()))


if __name__ == "__main__":
    main()
