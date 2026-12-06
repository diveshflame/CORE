"""Authentication endpoints: password login, one-tap judge login, session check, and sign out."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from backend.app.config import settings
from backend.app.services.auth import (
    SESSION_COOKIE_NAME,
    AuthUser,
    authenticate_credentials,
    create_judge_user,
    get_optional_session_user,
    issue_session_token,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


def _set_session_cookie(request: Request, response: Response, user: AuthUser) -> None:
    token = issue_session_token(user)
    is_https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=is_https,
        max_age=settings.auth_session_ttl_sec,
        path="/",
    )


@router.get("/me")
def get_current_session(request: Request) -> dict[str, Any]:
    user = get_optional_session_user(request)
    return {
        "authenticated": user is not None,
        "user": user.to_dict() if user is not None else None,
        "judge_one_tap_enabled": settings.enable_judge_one_tap_login,
    }


@router.post("/login")
def login_with_password(
    payload: LoginRequest, request: Request, response: Response
) -> dict[str, Any]:
    user = authenticate_credentials(payload.username, payload.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    _set_session_cookie(request, response, user)
    return {"authenticated": True, "user": user.to_dict()}


@router.post("/judge-login")
def login_as_judge(request: Request, response: Response) -> dict[str, Any]:
    if not settings.enable_judge_one_tap_login:
        raise HTTPException(
            status_code=403,
            detail="One-tap judge login is disabled in this environment.",
        )
    user = create_judge_user()
    _set_session_cookie(request, response, user)
    return {"authenticated": True, "user": user.to_dict()}


@router.post("/logout")
def logout(response: Response) -> dict[str, str]:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"status": "signed_out"}
