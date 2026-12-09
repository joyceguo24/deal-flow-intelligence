"""Sign-in, sign-out and the current user."""

from functools import lru_cache

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from app.api.deps import (
    SESSION_COOKIE,
    AppSettings,
    CurrentPrincipal,
    SystemDb,
    TenantDb,
    client_ip,
)
from app.config import get_settings
from app.errors import ApiError
from app.models import Firm
from app.schemas.api import MeOut, UserOut
from app.services import audit, auth

router = APIRouter(tags=["auth"])


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)


@lru_cache
def get_login_limiter() -> auth.LoginRateLimiter:
    settings = get_settings()
    return auth.LoginRateLimiter(
        limit=settings.login_attempts_per_minute,
        ip_limit=settings.login_attempts_per_ip_per_minute,
    )


@router.post("/auth/login", response_model=UserOut)
def login(body: LoginIn, request: Request, response: Response, db: SystemDb, settings: AppSettings):
    ip = client_ip(request)
    if not get_login_limiter().allow(body.email, ip or "unknown"):
        raise ApiError(429, "Too many sign-in attempts. Wait a minute and try again.")
    user = auth.authenticate(db, body.email, body.password)
    if user is None:
        raise ApiError(401, "Wrong email or password.", code="invalid_credentials")
    token = auth.create_session(db, user, settings)
    audit.record(
        db,
        firm_id=user.firm_id,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        actor_id=user.id,
        ip=ip,
    )
    db.commit()
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_max_days * 24 * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return user


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, db: SystemDb) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        auth.end_session(db, token)
        db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/me", response_model=MeOut)
def me(principal: CurrentPrincipal, db: TenantDb):
    firm = db.get(Firm, principal.firm_id)
    if firm is None:  # pragma: no cover - a user always belongs to a firm
        raise ApiError(401, "Sign in to continue.")
    return MeOut(
        user=UserOut(
            id=principal.user_id, email=principal.email, name=principal.name, role=principal.role
        ),
        firm_id=firm.id,
        firm_name=firm.name,
    )
