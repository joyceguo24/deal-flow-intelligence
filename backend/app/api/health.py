"""Liveness and readiness."""

from fastapi import APIRouter
from sqlalchemy import text

from app.api.deps import SystemDb
from app.errors import ApiError

router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz")
def readyz(db: SystemDb) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise ApiError(503, "The database is not reachable.") from exc
    return {"status": "ready"}
