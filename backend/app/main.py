"""FastAPI app factory. The API never waits on a model for a memo: work that calls a model
is queued and the request returns 202 with a run id. Only chat streams a model answer."""

from fastapi import APIRouter, Depends, FastAPI

from app.api import admin, auth, chat, deals, evidence, health, inbound
from app.api.deps import csrf_guard
from app.api.upload_guard import upload_guard
from app.config import get_settings
from app.errors import install_error_handlers
from app.log import configure_logging, request_logging_middleware

API_PREFIX = "/api/v1"

ROUTERS: tuple[APIRouter, ...] = (
    health.router,
    auth.router,
    deals.router,
    evidence.router,
    chat.router,
    admin.router,
)
# Signed by the email provider instead of carrying the browser CSRF header.
WEBHOOK_ROUTERS: tuple[APIRouter, ...] = (inbound.router,)


def create_app() -> FastAPI:
    configure_logging()
    docs = get_settings().api_docs_enabled
    app = FastAPI(
        title="VC Intelligence",
        version="0.1.0",
        docs_url="/api/docs" if docs else None,
        openapi_url="/api/openapi.json" if docs else None,
        redoc_url=None,
    )
    install_error_handlers(app)
    app.middleware("http")(upload_guard)
    app.middleware("http")(request_logging_middleware)
    for router in ROUTERS:
        app.include_router(router, prefix=API_PREFIX, dependencies=[Depends(csrf_guard)])
    for router in WEBHOOK_ROUTERS:
        app.include_router(router, prefix=API_PREFIX)
    return app


app = create_app()
