"""Centralized classification of upstream Gemini API errors into user-facing messages."""

from __future__ import annotations

import re
from dataclasses import dataclass

_RETRY_DELAY_RE = re.compile(r"retry in (\d+(?:\.\d+)?)s", re.IGNORECASE)


@dataclass(frozen=True)
class ClassifiedModelError:
    status_code: int
    code: str
    message: str
    retryable: bool
    retry_after_sec: int | None = None


def extract_retry_after_seconds(exc: Exception) -> int | None:
    """Parse an optional retry delay in seconds from a Gemini API error message."""
    match = _RETRY_DELAY_RE.search(str(exc))
    if not match:
        return None
    try:
        return max(1, int(round(float(match.group(1)))))
    except ValueError:
        return None


def classify_model_error(exc: Exception) -> ClassifiedModelError | None:
    """Map known Gemini API quota/billing/availability/auth errors to human-readable responses.

    Returns None for unrelated exceptions so unexpected server bugs still surface as 500.
    """
    status_code = getattr(exc, "code", None)
    if not isinstance(status_code, int):
        status_code = getattr(exc, "status_code", None)
    text = f"{type(exc).__name__}: {exc}".lower()

    # 1. Billing / prepayment credits depleted (non-transient; do not burn backoff retries)
    if status_code == 402 or any(
        marker in text
        for marker in (
            "402",
            "paymentrequired",
            "payment required",
            "prepayment credits",
            "credits are depleted",
            "billing",
        )
    ):
        return ClassifiedModelError(
            status_code=402,
            code="BILLING_CREDITS_DEPLETED",
            message="AI credits exhausted\nWe've run out of available API credits for this project.",
            retryable=False,
        )

    # 2. Invalid / unauthorized API key (non-transient)
    if status_code in (401, 403) or any(
        marker in text
        for marker in (
            "api_key_invalid",
            "api key not valid",
            "invalid api key",
            "permission_denied",
            "unauthenticated",
        )
    ):
        return ClassifiedModelError(
            status_code=502,
            code="API_AUTH_ERROR",
            message=(
                "AI service authentication failed. "
                "Check that the configured Gemini API key is valid and has access."
            ),
            retryable=False,
        )

    # 3. Quota / rate limit exhausted (429 / RESOURCE_EXHAUSTED)
    if status_code == 429 or any(
        marker in text
        for marker in (
            "429",
            "resource_exhausted",
            "rate limit",
            "quota",
            "too many requests",
        )
    ):
        retry_after = extract_retry_after_seconds(exc)
        return ClassifiedModelError(
            status_code=429,
            code="QUOTA_EXHAUSTED",
            message="AI credits exhausted\nWe've run out of available API credits for this project.",
            retryable=True,
            retry_after_sec=retry_after,
        )

    # 4. Temporary model overload / gateway timeout (503 / 504)
    if status_code in (503, 504) or any(
        marker in text
        for marker in (
            "503",
            "504",
            "deadline_exceeded",
            "unavailable",
            "high demand",
            "overloaded",
        )
    ):
        return ClassifiedModelError(
            status_code=503,
            code="MODEL_UNAVAILABLE",
            message="The AI service is temporarily busy or unavailable. Please wait a few seconds and click Retry.",
            retryable=True,
        )

    return None
