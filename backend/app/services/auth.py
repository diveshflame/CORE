"""Stateless HMAC-SHA256 cookie authentication service for the C.O.R.E. prototype."""

from __future__ import annotations

import base64
from dataclasses import asdict, dataclass
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

from fastapi import Request

from backend.app.config import settings

SESSION_COOKIE_NAME = "core_session"

# Ephemeral per-process fallback secret if AUTH_SECRET env var is unset (never hardcoded)
_EPHEMERAL_SECRET = secrets.token_hex(32)


@dataclass(frozen=True)
class AuthUser:
    username: str
    display_name: str
    role: str
    can_approve: bool
    auth_mode: str  # "password" | "judge_one_tap"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _signing_key() -> bytes:
    configured = settings.auth_secret.strip()
    return (configured if configured else _EPHEMERAL_SECRET).encode("utf-8")


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode((encoded + padding).encode("ascii"))


def authenticate_credentials(username: str, password: str) -> AuthUser | None:
    """Validate username and password against configured demo accounts using constant-time comparison."""
    norm_user = username.strip().lower()
    if not norm_user or not password:
        return None

    accounts = [
        (
            settings.demo_supervisor_username.strip().lower(),
            settings.demo_supervisor_password,
            AuthUser(
                username=settings.demo_supervisor_username.strip().lower(),
                display_name="K. Nakamura (Shift Supervisor)",
                role="Shift Supervisor",
                can_approve=True,
                auth_mode="password",
            ),
        ),
        (
            settings.demo_technician_username.strip().lower(),
            settings.demo_technician_password,
            AuthUser(
                username=settings.demo_technician_username.strip().lower(),
                display_name="M. Vasquez (Lead Technician #4091)",
                role="Lead Technician",
                can_approve=False,
                auth_mode="password",
            ),
        ),
    ]

    for expected_user, expected_pass, user_obj in accounts:
        user_ok = hmac.compare_digest(norm_user, expected_user)
        pass_ok = hmac.compare_digest(password, expected_pass)
        if user_ok and pass_ok:
            return user_obj
    return None


def create_judge_user() -> AuthUser:
    """Build the one-tap hackathon judge evaluation identity (Shift Supervisor role)."""
    return AuthUser(
        username="judge",
        display_name="K. Nakamura (Judge · Shift Supervisor)",
        role="Shift Supervisor",
        can_approve=True,
        auth_mode="judge_one_tap",
    )


def issue_session_token(user: AuthUser, ttl_sec: int | None = None) -> str:
    """Create an HMAC-SHA256 signed session token containing user claims and expiry."""
    lifetime = settings.auth_session_ttl_sec if ttl_sec is None else ttl_sec
    payload = {
        **user.to_dict(),
        "exp": int(time.time()) + max(60, int(lifetime)),
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = _b64url_encode(payload_bytes)
    sig = hmac.new(_signing_key(), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}"


def verify_session_token(token: str | None) -> AuthUser | None:
    """Verify HMAC signature and expiry, returning AuthUser or None."""
    if not token or "." not in token:
        return None
    parts = token.split(".", 1)
    if len(parts) != 2:
        return None
    payload_b64, sig_b64 = parts
    expected_sig = hmac.new(_signing_key(), payload_b64.encode("ascii"), hashlib.sha256).digest()
    try:
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(actual_sig, expected_sig):
            return None
        data = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:
        return None

    exp = data.get("exp")
    if not isinstance(exp, int) or exp < int(time.time()):
        return None

    try:
        return AuthUser(
            username=str(data["username"]),
            display_name=str(data["display_name"]),
            role=str(data["role"]),
            can_approve=bool(data["can_approve"]),
            auth_mode=str(data.get("auth_mode", "password")),
        )
    except (KeyError, TypeError):
        return None


def get_optional_session_user(request: Request) -> AuthUser | None:
    """Extract and verify the signed session cookie from an incoming FastAPI request."""
    cookie_val = request.cookies.get(SESSION_COOKIE_NAME)
    return verify_session_token(cookie_val)
