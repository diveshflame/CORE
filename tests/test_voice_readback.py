"""Unit tests for speakable voice read-back length, escalation, and full-step rules."""

from __future__ import annotations

from backend.app.services.voice_live import readback_matches
from backend.app.services.voice_readback import (
    NORMAL_FOLLOWUP_MAX_WORDS,
    build_plan_spoken_summary,
    build_readback_text,
    is_explanation_request,
    is_repeated_question,
    make_speakable,
    split_sentences,
)


def test_split_sentences_preserves_decimals_units_ids_and_abbreviations() -> None:
    text = (
        "M. Vasquez reported CNC K-402 alarm E-914 with vibration at 8.4 mm/s matching INC-8821. "
        "Torque is 72 Nm using parts from Bay 14-B. "
        "Full details are available in the manual."
    )
    sentences = split_sentences(text)
    assert len(sentences) == 3
    assert "M. Vasquez" in sentences[0]
    assert "8.4 mm/s" in sentences[0]
    assert "E-914" in sentences[0]
    assert "INC-8821" in sentences[0]
    assert "72 Nm" in sentences[1]
    assert "Bay 14-B" in sentences[1]
    assert sentences[2] == "Full details are available in the manual."


def test_first_plan_turn_keeps_short_structured_spoken_summary() -> None:
    plan = {
        "machine_id": "K-402",
        "alarm_code": "E-914",
        "finding": "Matches past incident #8821 (spindle bearing seizure).",
        "matched_incident_number": 8821,
        "recommended_option": "Option A: Express bearing replacement",
        "estimated_recovery_min": 35,
        "loto_procedure_id": "E-12",
    }
    spoken = build_readback_text(
        "### Very long markdown reply\n- Lots of text...",
        draft_wo={"id": "WO-9042", "status": "DRAFT"},
        plan=plan,
        prior_plan=None,
    )
    assert "K-402" in spoken
    assert "E-914" in spoken
    assert "based on past incident 8821" in spoken
    assert "35 minutes" in spoken
    assert "Lock-out E-12" in spoken
    assert "Draft work order WO-9042 is ready on screen for approval." in spoken
    assert 20 <= len(spoken.split()) <= 45


def test_normal_followup_converts_bullets_drops_source_lists_and_caps_at_sentence_boundary() -> None:
    long_followup = (
        "- **Diagnosis**: CNC K-402 alarm E-914 had vibration 8.4 mm/s matching INC-8821, reported by M. Vasquez\n"
        "- **Stock**: SKF-7014 has 3 units in Bay 14-B and SR-402 has 12 units ready for immediate pull\n"
        "- **Supplier**: Primary supplier lead time is 5 days if warehouse stock is depleted during the shift\n"
        "- **Comparison**: Express replacement takes 35 minutes compared with 4 hours for a full spindle frame dismount and bench rebuild in the maintenance shop\n"
        "- **Extra context**: Historical logs from the previous two quarters show thermal drift only when bearing grease degrades past 105 C under continuous heavy cutting loads on high-speed passes\n"
        "- **Additional note**: Secondary backup warehouse Bay 14-C also stocks 2 approved alternates for contingency planning\n"
        "Sources: INC-8821, MAN-K402-E914, LOTO-E-12, SOP-BRG-7014, INV-SKF-7014."
    )
    spoken = build_readback_text(
        long_followup,
        plan=None,
        prior_plan=None,
        user_prompt="Why is express replacement faster?",
    )
    assert "**" not in spoken and "`" not in spoken and "#" not in spoken
    assert "8.4 mm/s" in spoken
    assert "E-914" in spoken
    assert "M. Vasquez" in spoken
    assert "SKF-7014" in spoken
    assert "Bay 14-B" in spoken
    assert "incident 8821" in spoken
    assert "MAN-K402-E914" not in spoken
    assert spoken.endswith("I can keep going if you'd like.")
    # Content before closing prompt respects ~100-word boundary without cutting mid-sentence
    content_before_prompt = spoken.removesuffix("I can keep going if you'd like.").strip()
    assert content_before_prompt.endswith(".")
    assert len(content_before_prompt.split()) <= NORMAL_FOLLOWUP_MAX_WORDS


def test_explanation_request_and_repeated_question_escalate_to_full_reply() -> None:
    long_reply = " ".join(
        [
            f"Detail sentence {i} explains how CNC K-402 alarm E-914 relates to SKF-7014 in Bay 14-B with reading 8.4 mm/s."
            for i in range(1, 12)
        ]
    )
    assert len(long_reply.split()) > NORMAL_FOLLOWUP_MAX_WORDS

    assert is_explanation_request("I still don't understand, explain it properly")
    full_on_explain = build_readback_text(
        long_reply,
        user_prompt="I still don't understand, explain it properly",
    )
    assert "Detail sentence 11" in full_on_explain
    assert "I can keep going" not in full_on_explain

    assert is_repeated_question("Why did bearing temperature spike?", "Why did bearing temperature spike?")
    full_on_repeat = build_readback_text(
        long_reply,
        user_prompt="Why did bearing temperature spike?",
        prior_user_prompt="Why did bearing temperature spike?",
    )
    assert "Detail sentence 11" in full_on_repeat
    assert "I can keep going" not in full_on_repeat


def test_steps_torque_tools_and_loto_are_never_truncated_and_todo_marker_is_spoken() -> None:
    steps_reply = (
        "1. Zero-energy verification using LOTO E-12 before opening the guard.\n"
        "2. Extract quick-release cartridge with Tool PUL-402 and torque fasteners to 72 Nm per INC-8821.\n"
        "3. Install SKF-7014 ceramic bearing pack and SR-402 seal from Bay 14-B and inspect spindle runout carefully across all mounting surfaces.\n"
        "4. Inverter gate reset sequence: [TODO - HUMAN MAINTENANCE ENGINEER].\n"
        "5. Verify coolant flow, log final temperature below 65 C, check vibration under 4.5 mm/s, and confirm supervisor sign-off before releasing CNC K-402 back to production.\n"
        "6. Final step six: document spindle serial number, bearing lot code, and post-repair baseline spectrum in the CMMS maintenance log for future shift reference.\n"
        "Sources: LOTO-E-12, SOP-BRG-7014, INC-8821."
    )
    assert len(steps_reply.split()) > NORMAL_FOLLOWUP_MAX_WORDS
    spoken = build_readback_text(
        steps_reply,
        user_prompt="Read me the repair steps and torque specs",
    )
    # Never truncated mid-list — final step 6 is present
    assert "Final step six" in spoken
    assert "72 Nm" in spoken
    assert "PUL-402" in spoken
    assert "E-12" in spoken
    assert "this step still needs a site engineer's procedure" in spoken
    assert "[TODO" not in spoken
    assert "I can keep going" not in spoken
    assert spoken.count("Sources are on the screen.") == 1


def test_readback_mismatch_does_not_fire_for_correctly_spoken_reply() -> None:
    plan = {
        "machine_id": "K-402",
        "alarm_code": "E-914",
        "finding": "Spindle bearing seizure matching INC-8821.",
        "matched_incident_number": 8821,
        "recommended_option": "Option A: Express bearing replacement",
        "estimated_recovery_min": 35,
        "loto_procedure_id": "E-12",
    }
    expected_summary = build_plan_spoken_summary(plan, draft_wo={"id": "WO-9042", "status": "DRAFT"})
    assert readback_matches(expected_summary, expected_summary.replace(":", ",")) is True

    expected_followup = make_speakable(
        "- Torque cartridge to 72 Nm with PUL-402\n- Confirm SKF-7014 in Bay 14-B\nSources: INC-8821, MAN-K402-E914, LOTO-E-12."
    )
    assert readback_matches(expected_followup, expected_followup) is True
