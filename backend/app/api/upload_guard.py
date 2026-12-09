"""Refuse an upload from a caller who is not signed in before its body is read.

FastAPI parses a multipart body (spooling it to disk) before it resolves a route's
dependencies, so without this an anonymous client could make the server store 20 MB per
request only to be told 401 afterwards.
"""

from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.api.deps import CSRF_HEADER, CSRF_VALUE, SESSION_COOKIE
from app.config import get_settings
from app.db import session_scope
from app.errors import ApiError, error_response, forbidden
from app.services import auth

# Multipart framing and the other form fields, on top of the file itself.
FRAMING_ALLOWANCE = 1024 * 1024


def _refusal(request: Request) -> ApiError | None:
    """Why this upload is not accepted, or None."""
    settings = get_settings()
    if request.headers.get(CSRF_HEADER, "").lower() != CSRF_VALUE:
        return forbidden("Missing or wrong X-Requested-With header.")
    token = request.cookies.get(SESSION_COOKIE)
    with session_scope() as db:
        user = auth.user_for_token(db, token, settings) if token else None
    if user is None:
        return ApiError(401, "Sign in to continue.")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > settings.max_upload_bytes + FRAMING_ALLOWANCE:
        return ApiError(413, f"The file is larger than {settings.max_upload_mb} MB.")
    return None


async def upload_guard(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    content_type = request.headers.get("content-type", "").lower()
    if request.method in ("POST", "PUT", "PATCH") and content_type.startswith("multipart/"):
        problem = await run_in_threadpool(_refusal, request)
        if problem is not None:
            refused: JSONResponse = error_response(problem)
            return refused
    return await call_next(request)
