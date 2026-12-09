"""Tenant isolation at the API: every route that takes an id answers 404 to another firm,
and every route refuses anonymous callers. A new route with an id is covered as soon as it
is added: the test fails until the route is listed below."""

import io
import re

import pytest
from sqlalchemy import select

from app.db import tenant_session
from app.main import app
from app.models import Claim, Conversation, Memo, Source
from tests.integration.helpers import drain, submit_deck
from tests.support.scripts import acme_script

ID_PARAMS = {
    "deal_id",
    "run_id",
    "document_id",
    "source_id",
    "claim_id",
    "conversation_id",
    "user_id",
}
BODIES = {
    ("PATCH", "/api/v1/deals/{deal_id}"): {"stage": "passed"},
    ("POST", "/api/v1/deals/{deal_id}/runs"): {"tier": "deep"},
    ("PUT", "/api/v1/claims/{claim_id}/feedback"): {"verdict": "correct"},
    ("POST", "/api/v1/conversations/{conversation_id}/messages"): {"content": "Revenue?"},
    ("PATCH", "/api/v1/admin/users/{user_id}"): {"role": "analyst"},
}
PUBLIC = {
    "/api/v1/healthz",
    "/api/v1/readyz",
    "/api/v1/auth/login",
    "/api/v1/auth/logout",
    "/api/v1/inbound/email",
}


def _routes():
    schema = app.openapi()
    for path, operations in schema["paths"].items():
        for method in operations:
            yield method.upper(), path


@pytest.fixture
def victim(member, make_firm):
    """A firm with a triaged deal, a conversation and a claim."""
    owner = member("admin")
    result = submit_deck(owner.firm.id)
    drain(acme_script())
    with tenant_session(owner.firm.id) as db:
        memo = db.scalar(select(Memo).where(Memo.deal_id == result.deal.id))
        claim = db.scalar(select(Claim).where(Claim.memo_id == memo.id))
        source = db.scalar(select(Source).where(Source.deal_id == result.deal.id))
        conversation = Conversation(
            firm_id=owner.firm.id, deal_id=result.deal.id, user_id=owner.user.id
        )
        db.add(conversation)
        db.flush()
        return {
            "deal_id": result.deal.id,
            "run_id": result.run_id,
            "document_id": result.documents_added[0],
            "source_id": source.id,
            "claim_id": claim.id,
            "conversation_id": conversation.id,
            "user_id": owner.user.id,
        }


def test_every_id_route_is_404_for_another_firm(victim, member):
    intruder = member("admin")  # an admin, of a different firm
    checked = 0
    for method, path in _routes():
        params = set(re.findall(r"{(\w+)}", path))
        if not params:
            continue
        assert params <= ID_PARAMS, f"add {path} to the access matrix"
        url = path.format(**{p: victim[p] for p in params})
        kwargs = {}
        if (method, path) in BODIES:
            kwargs["json"] = BODIES[(method, path)]
        if path.endswith("/documents"):
            kwargs["files"] = {"files": ("x.txt", io.BytesIO(b"notes"), "text/plain")}
        response = intruder.client.request(method, url, **kwargs)
        assert response.status_code == 404, f"{method} {path}: {response.status_code}"
        checked += 1
    assert checked >= 14


def test_every_private_route_needs_a_session(anon_client, victim):
    for method, path in _routes():
        if path in PUBLIC:
            continue
        url = re.sub(r"{(\w+)}", lambda m: str(victim[m.group(1)]), path)
        response = anon_client.request(method, url)
        assert response.status_code in (401, 403), f"{method} {path}: {response.status_code}"


def test_a_firms_pipeline_shows_only_its_own_deals(victim, member):
    other = member("analyst")
    assert other.client.get("/api/v1/deals").json()["items"] == []


def test_state_changes_need_the_csrf_header(member):
    analyst = member()
    analyst.client.headers.pop("X-Requested-With")
    response = analyst.client.post("/api/v1/auth/logout")
    assert response.status_code == 403


def test_admin_routes_need_the_admin_role(member):
    analyst = member("partner")
    for path in ("/api/v1/admin/users", "/api/v1/admin/settings", "/api/v1/admin/usage"):
        assert analyst.client.get(path).status_code == 403
