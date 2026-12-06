"""Speakable read-back formatting and length rules for Gemini Live verbatim relay.

Relay-text presentation only: does not alter ADK agent, schemas, prompts, evals,
voice WebSocket protocol, voice guard, or approval logic.
"""

from __future__ import annotations

import re
from typing import Any

NORMAL_FOLLOWUP_MAX_WORDS = 100

_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_HEADING_RE = re.compile(r"(?m)^\s*#{1,6}\s+")
_MD_BULLET_LINE_RE = re.compile(r"^\s*(?:[-*+•]|\d+[.)])\s+")
_OPTION_PREFIX_RE = re.compile(r"^\s*option\s+[a-z0-9]+\s*[:.-]\s*", re.IGNORECASE)
_INC_CODE_RE = re.compile(r"\bINC-(\d+)\b", re.IGNORECASE)
_HASH_INC_RE = re.compile(r"(?i)(?:incident\s+)?#(\d{3,})\b")

_TODO_ENGINEER_RE = re.compile(
    r"\[\s*TODO\s*[-—:]\s*HUMAN\s+MAINTENANCE\s+ENGINEER[^\]]*\]",
    re.IGNORECASE,
)

# Long source-ID list patterns (e.g. "Sources: INC-8821, MAN-K402-E914, LOTO-E-12, ...")
_SOURCE_ID_TOKEN = r"(?:INC-\d+|MAN-[A-Z0-9-]+|LOTO-[A-Z0-9-]+|SOP-[A-Z0-9-]+|INV-[A-Z0-9-]+|SUP-[A-Z0-9-]+|ENG-ALT-[A-Z0-9-]+)"
_SOURCES_LIST_RE = re.compile(
    rf"(?i)\b(?:supporting\s+)?sources?\s*:\s*{_SOURCE_ID_TOKEN}(?:\s*[,;/]\s*{_SOURCE_ID_TOKEN})*\.?"
)
_INLINE_MANY_SOURCES_RE = re.compile(
    rf"(?i)\(?\b{_SOURCE_ID_TOKEN}(?:\s*[,;/]\s*{_SOURCE_ID_TOKEN}){{2,}}\)?\.?"
)

_EXPLANATION_REQUEST_RE = re.compile(
    r"\b(?:explain|don'?t\s+understand|do\s+not\s+understand|tell\s+me\s+more|"
    r"more\s+detail(?:s)?|read\s+it|repeat|say\s+again|step\s+by\s+step|in\s+detail)\b",
    re.IGNORECASE,
)

_PROCEDURAL_RE = re.compile(
    r"\b(?:loto|lock[- ]?out|tag[- ]?out|zero[- ]energy|torque|\d+\s*nm|step\s*\d|"
    r"execution\s+steps?|steps|puller|pul-\d+|tool\s*#?\w*|tools|procedure)\b",
    re.IGNORECASE,
)

_NORM_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)

_ABBREVIATIONS = frozenset(
    {
        "approx",
        "dr",
        "e.g",
        "est",
        "fig",
        "i.e",
        "min",
        "mr",
        "mrs",
        "ms",
        "no",
        "p",
        "pp",
        "ref",
        "sec",
        "st",
        "vs",
    }
)


def _ensure_period(text: str) -> str:
    stripped = text.strip()
    if not stripped:
        return ""
    if stripped[-1] in ".!?।॥":
        return stripped
    return f"{stripped}."


def strip_markdown(text: str) -> str:
    """Strip markdown formatting and convert bullet lines into clean sentences."""
    # Replace [TODO - HUMAN MAINTENANCE ENGINEER] markers before stripping brackets/markdown
    text = _TODO_ENGINEER_RE.sub("this step still needs a site engineer's procedure", text)
    text = _MD_LINK_RE.sub(r"\1", text)

    lines_out: list[str] = []
    for raw_line in text.splitlines():
        line = _MD_HEADING_RE.sub("", raw_line).strip()
        if not line:
            continue
        is_bullet = bool(_MD_BULLET_LINE_RE.match(line))
        if is_bullet:
            line = _MD_BULLET_LINE_RE.sub("", line).strip()
        for token in ("**", "__", "`", "*", "#"):
            line = line.replace(token, "")
        line = " ".join(line.split()).strip()
        if not line:
            continue
        if is_bullet or (len(lines_out) > 0 and line[-1] not in ".!?:।॥"):
            line = _ensure_period(line)
        lines_out.append(line)

    return " ".join(lines_out).strip()


def naturalize_spoken_ids(text: str) -> str:
    """Speak incident references naturally ('incident 8821') while keeping part/alarm/torque IDs exact."""
    text = _INC_CODE_RE.sub(r"incident \1", text)
    text = _HASH_INC_RE.sub(r"incident \1", text)
    text = re.sub(r"\bincident\s+incident\s+", "incident ", text, flags=re.IGNORECASE)
    return " ".join(text.split()).strip()


def make_speakable(text: str) -> str:
    """Clean markdown, turn bullets into sentences, naturalize incident IDs, and drop long source lists."""
    had_source_list = False

    def _drop_sources(_match: re.Match[str]) -> str:
        nonlocal had_source_list
        had_source_list = True
        return ""

    cleaned = strip_markdown(text)
    cleaned = _SOURCES_LIST_RE.sub(_drop_sources, cleaned)
    cleaned = _INLINE_MANY_SOURCES_RE.sub(_drop_sources, cleaned)
    cleaned = naturalize_spoken_ids(cleaned)
    # Collapse any leftover double punctuation or trailing semicolons from removed source lists
    cleaned = re.sub(r"\s*;\s*\.", ".", cleaned)
    cleaned = re.sub(r"\s+([.,!?])", r"\1", cleaned)
    cleaned = " ".join(cleaned.split()).strip()

    if had_source_list and "sources are on the screen" not in cleaned.lower():
        if cleaned:
            cleaned = f"{_ensure_period(cleaned)} Sources are on the screen."
        else:
            cleaned = "Sources are on the screen."
    return cleaned


def split_sentences(text: str) -> list[str]:
    """Split plain text into sentences without breaking on decimals, units, IDs, or initials."""
    normalized = " ".join(text.split()).strip()
    if not normalized:
        return []

    sentences: list[str] = []
    start = 0
    length = len(normalized)
    i = 0

    while i < length:
        ch = normalized[i]
        if ch in ".!?।॥":
            end_punct = i + 1
            while end_punct < length and normalized[end_punct] in ".!?।॥":
                end_punct += 1

            is_boundary = False
            if end_punct == length:
                is_boundary = True
            elif normalized[end_punct] == " ":
                if ch != ".":
                    is_boundary = True
                else:
                    tok_start = i - 1
                    while tok_start >= 0 and normalized[tok_start] not in " ([{\"'":
                        tok_start -= 1
                    token_before = normalized[tok_start + 1 : i]
                    next_char = normalized[end_punct + 1] if end_punct + 1 < length else ""

                    is_decimal = token_before.isdigit() and next_char.isdigit()
                    is_initial = len(token_before) == 1 and token_before.isalpha() and token_before.isupper()
                    is_dotted_acronym = "." in token_before and all(
                        len(seg) == 1 and seg.isalpha() for seg in token_before.split(".") if seg
                    )
                    is_abbrev = token_before.lower() in _ABBREVIATIONS

                    if not (is_decimal or is_initial or is_dotted_acronym or is_abbrev):
                        is_boundary = True

            if is_boundary:
                chunk = normalized[start:end_punct].strip()
                if chunk:
                    sentences.append(chunk)
                start = end_punct
                while start < length and normalized[start] == " ":
                    start += 1
                i = start
                continue
        i += 1

    if start < length:
        tail = normalized[start:].strip()
        if tail:
            sentences.append(tail)

    return sentences


def is_explanation_request(user_prompt: str) -> bool:
    """Return True when the user explicitly asks for a full/detailed explanation or repeat."""
    return bool(user_prompt and _EXPLANATION_REQUEST_RE.search(user_prompt))


def is_repeated_question(user_prompt: str, prior_user_prompt: str = "") -> bool:
    """Return True when the user asks essentially the same question twice in a row."""
    curr_words = _NORM_WORD_RE.findall(user_prompt.lower())
    prev_words = _NORM_WORD_RE.findall(prior_user_prompt.lower())
    if not curr_words or not prev_words:
        return False
    if curr_words == prev_words:
        return True
    if len(curr_words) >= 3 and len(prev_words) >= 3:
        curr_set, prev_set = set(curr_words), set(prev_words)
        overlap = len(curr_set & prev_set) / len(curr_set | prev_set)
        return overlap >= 0.8
    return False


def is_procedural_followup(reply: str, user_prompt: str = "") -> bool:
    """Return True when a follow-up turn discusses steps, torque, tools, or LOTO procedure."""
    combined = f"{user_prompt} {reply}"
    return bool(_PROCEDURAL_RE.search(combined))


def build_plan_spoken_summary(
    plan: dict[str, Any],
    draft_wo: dict[str, Any] | None = None,
) -> str:
    """Build a concise ~12-15s (2-3 sentence) spoken summary from structured plan fields."""
    machine_id = strip_markdown(str(plan.get("machine_id") or "")).strip()
    alarm_code = strip_markdown(str(plan.get("alarm_code") or "")).strip()
    finding = naturalize_spoken_ids(strip_markdown(str(plan.get("finding") or "")))
    finding_first = split_sentences(finding)[0] if finding else ""
    if len(finding_first.split()) > 12:
        finding_first = ""

    raw_option = strip_markdown(str(plan.get("recommended_option") or ""))
    rec_option = _OPTION_PREFIX_RE.sub("", raw_option).strip() or raw_option
    est_min = plan.get("estimated_recovery_min")
    matched_inc = plan.get("matched_incident_number")
    loto_id = strip_markdown(str(plan.get("loto_procedure_id") or "E-12")).strip() or "E-12"

    sentences: list[str] = []

    if machine_id and alarm_code:
        if finding_first:
            sentences.append(_ensure_period(f"{machine_id}, alarm {alarm_code}: {finding_first.rstrip('.')}"))
        else:
            sentences.append(f"{machine_id}, alarm {alarm_code}.")
    elif finding_first:
        sentences.append(_ensure_period(finding_first))

    if rec_option:
        if est_min and matched_inc:
            time_part = f"estimated {est_min} minutes based on past incident {matched_inc}"
        elif est_min:
            time_part = f"estimated {est_min} minutes"
        else:
            time_part = ""
        if time_part:
            sentences.append(f"Recommended: {rec_option}, {time_part}.")
        else:
            sentences.append(_ensure_period(f"Recommended: {rec_option}"))

    wo_id = (
        str(draft_wo.get("id")).strip()
        if draft_wo and draft_wo.get("status") == "DRAFT" and draft_wo.get("id")
        else ""
    )
    if wo_id:
        sentences.append(
            f"Lock-out {loto_id} comes first. Draft work order {wo_id} is ready on screen for approval."
        )
    else:
        sentences.append(f"Lock-out {loto_id} comes first.")

    return " ".join(s for s in sentences if s).strip()


def build_readback_text(
    reply: str,
    draft_wo: dict[str, Any] | None = None,
    *,
    plan: dict[str, Any] | None = None,
    prior_plan: dict[str, Any] | None = None,
    user_prompt: str = "",
    prior_user_prompt: str = "",
) -> str:
    """Produce speakable read-back text used identically for caption, READ_ALOUD, and mismatch checks.

    Rules:
    1. First/updated plan turn -> structured short spoken_summary (~12-15s).
    2. Explicit explanation request or repeated question -> full speakable reply, no cap.
    3. Steps / torque / tools / LOTO -> complete speakable steps from reply, never truncated mid-list.
    4. Normal follow-up -> speakable reply up to ~100 words (~40s) cut only at whole sentence/bullet
       boundaries, then "I can keep going if you'd like."
    """
    plan_updated = plan is not None and plan != prior_plan and bool(plan.get("recommended_option"))
    if plan_updated and plan is not None and not is_explanation_request(user_prompt):
        return build_plan_spoken_summary(plan, draft_wo)

    speakable = make_speakable(reply)
    if not speakable:
        return ""

    # Rule 3: explicit explanation request or repeated question -> full explanation, no cap
    if is_explanation_request(user_prompt) or is_repeated_question(user_prompt, prior_user_prompt):
        return speakable

    # Rule 4: procedural replies (steps, torque, tools, LOTO) -> complete steps, never truncated mid-list
    # Check against `speakable` so dropped source-ID lists like "Sources: LOTO-E-12" do not false-trigger.
    if is_procedural_followup(speakable, user_prompt):
        return speakable

    # Rule 2: normal follow-up -> up to ~100 words (~40s), cut only at whole sentence/bullet boundaries
    if len(speakable.split()) <= NORMAL_FOLLOWUP_MAX_WORDS:
        return speakable

    sentences = split_sentences(speakable)
    if not sentences:
        return speakable

    selected: list[str] = []
    word_count = 0
    for sentence in sentences:
        s_words = len(sentence.split())
        if selected and word_count + s_words > NORMAL_FOLLOWUP_MAX_WORDS:
            break
        selected.append(_ensure_period(sentence))
        word_count += s_words

    if len(selected) >= len(sentences):
        return " ".join(selected)

    return f"{' '.join(selected)} I can keep going if you'd like."
