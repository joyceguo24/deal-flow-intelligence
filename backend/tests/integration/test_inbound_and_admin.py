"""Inbound email intake, CRM sync, and firm administration."""

import base64
import hashlib
import hmac
import json
import time

import pytest
from sqlalchemy import select

from app.db import session_scope, tenant_session
from app.models import CrmSync, Deal, Firm, InboundMessage, Run
from app.services import crm
from tests.integration.helpers import drain, submit_deck
from tests.support.decks import ACME_PAGES, pdf_deck
from tests.support.scripts import acme_script

SECRET = "test-inbound-secret"
DECK = pdf_deck(ACME_PAGES)


def _post_email(
    client,
    firm: Firm,
    *,
    message_id="m-1",
    sender="dana@acme-robotics.example",
    attachments=None,
    secret=SECRET,
    stamp=None,
    to=None,
    authenticated=True,
):
    payload = {
        "message_id": message_id,
        "from": f"Dana <{sender}>",
        "to": to or [f"deals+{firm.inbound_token}@deals.example.com"],
        "subject": "Acme Robotics seed deck",
        "text": "Hi, attached is our deck. https://docsend.com/view/abc",
        "sender_authenticated": authenticated,
        "attachments": attachments
        if attachments is not None
        else [{"filename": "acme.pdf", "content_base64": base64.b64encode(DECK).decode()}],
    }
    body = json.dumps(payload).encode()
    stamp = stamp or str(int(time.time()))
    signature = (
        "sha256="
        + hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    )
    return client.post(
        "/api/v1/inbound/email",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-VCI-Timestamp": stamp,
            "X-VCI-Signature": signature,
        },
    )


# --- inbound email ----------------------------------------------------------------------------


def test_an_email_creates_a_deal_for_the_right_firm(anon_client, make_firm):
    firm, other = make_firm(), make_firm()
    response = _post_email(anon_client, firm)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "accepted" and body["run_id"]
    with tenant_session(firm.id) as db:
        deal = db.get(Deal, body["deal_id"])
        assert deal.origin == "email"
    with tenant_session(other.id) as db:
        assert db.scalars(select(Deal)).all() == []


def test_a_redelivered_email_is_acknowledged_once(anon_client, make_firm):
    firm = make_firm()
    first = _post_email(anon_client, firm).json()
    again = _post_email(anon_client, firm).json()
    assert again == {"status": "duplicate", "deal_id": first["deal_id"]}
    with tenant_session(firm.id) as db:
        assert len(db.scalars(select(Run)).all()) == 1


@pytest.mark.parametrize("problem", ["bad_secret", "old_stamp"])
def test_unsigned_or_stale_webhooks_are_refused(anon_client, make_firm, problem):
    firm = make_firm()
    kwargs = (
        {"secret": "wrong"} if problem == "bad_secret" else {"stamp": str(int(time.time()) - 3600)}
    )
    assert _post_email(anon_client, firm, **kwargs).status_code == 403


def test_unknown_recipient_and_no_attachment(anon_client, make_firm):
    firm = make_firm()
    unknown = _post_email(anon_client, firm, to=["deals+0000000000aaaaaaaaaa@deals.example.com"])
    assert unknown.json()["status"] == "ignored"
    rejected = _post_email(anon_client, firm, message_id="m-2", attachments=[])
    assert rejected.json()["status"] == "rejected"


def test_free_mail_senders_get_a_placeholder_company(anon_client, make_firm):
    firm = make_firm()
    body = _post_email(anon_client, firm, sender="founder@gmail.com").json()
    with tenant_session(firm.id) as db:
        deal = db.get(Deal, body["deal_id"])
        assert "domain_unresolved" in deal.flags


def test_an_unauthenticated_sender_cannot_join_an_existing_deal(anon_client, make_firm):
    firm = make_firm()
    real = _post_email(anon_client, firm).json()
    forged = _post_email(anon_client, firm, message_id="m-forged", authenticated=False).json()
    assert forged["status"] == "accepted" and forged["deal_id"] != real["deal_id"]
    with tenant_session(firm.id) as db:
        assert "domain_unresolved" in db.get(Deal, forged["deal_id"]).flags
        note = db.scalar(
            select(InboundMessage.detail).where(InboundMessage.message_id == "m-forged")
        )
        assert note == "Suggested company domain: acme-robotics.example"


# --- CRM sync -------------------------------------------------------------------------------


def test_triage_results_are_pushed_to_the_crm_webhook_once(make_firm):
    firm = make_firm()
    with session_scope() as db:
        db.get(Firm, firm.id).crm = {
            "kind": "webhook",
            "url": "https://crm.example/hook",
            "secret": "s" * 20,
        }
    sent = []

    def sender(url, body, headers):
        sent.append((url, json.loads(body), headers))
        return 200

    result = submit_deck(firm.id)
    drain(acme_script(), crm_sender=sender)
    assert len(sent) == 1
    url, payload, headers = sent[0]
    assert url == "https://crm.example/hook"
    assert payload["fields"]["vci_fit_label"] == "prioritize"
    assert set(payload["fields"]) == {
        "vci_company",
        "vci_fit_label",
        "vci_summary",
        "vci_stage",
        "vci_memo_url",
    }
    expected = crm.sign(
        "s" * 20,
        headers["X-VCI-Timestamp"],
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode(),
    )
    assert headers["X-VCI-Signature"] == expected
    with tenant_session(firm.id) as db:
        assert db.get(CrmSync, result.deal.id).status == "synced"
        deal = db.get(Deal, result.deal.id)
        firm_row = db.get(Firm, firm.id)
        crm.queue_sync(db, firm_row, deal)
    drain(acme_script(), crm_sender=sender)
    assert len(sent) == 1  # nothing changed, nothing re-sent


def test_a_failing_crm_is_recorded_and_retried(make_firm):
    firm = make_firm()
    with session_scope() as db:
        db.get(Firm, firm.id).crm = {
            "kind": "webhook",
            "url": "https://crm.example/hook",
            "secret": "s" * 20,
        }
    result = submit_deck(firm.id)
    drain(acme_script(), crm_sender=lambda *_: 500)
    with tenant_session(firm.id) as db:
        state = db.get(CrmSync, result.deal.id)
        assert state.status == "failed" and "HTTP 500" in state.error


# --- admin ----------------------------------------------------------------------------------


def test_publishing_a_thesis_versions_it_and_new_runs_use_it(member):
    admin = member("admin")
    criteria = {
        "summary": "Pre-seed climate software in Europe.",
        "stages": ["pre_seed"],
        "sectors": ["climate software"],
        "geographies": ["Europe"],
        "check_size": {"min_usd": 100000, "max_usd": 500000},
    }
    created = admin.client.post("/api/v1/admin/thesis", json={"criteria": criteria})
    assert created.status_code == 201 and created.json()["version"] == 2
    versions = admin.client.get("/api/v1/admin/thesis").json()
    assert [(v["version"], v["status"]) for v in versions] == [(2, "active"), (1, "retired")]
    result = submit_deck(admin.firm.id)
    provider = drain(acme_script())
    with tenant_session(admin.firm.id) as db:
        assert db.get(Run, result.run_id).thesis_version == 2
    triage = next(r for r in provider.requests if r.prompt_name == "triage")
    assert "climate software" in "\n".join(triage.system_blocks)


def test_invalid_thesis_and_template_are_refused(member):
    admin = member("admin")
    bad = {
        "summary": "x",
        "stages": ["moonshot"],
        "sectors": [],
        "geographies": [],
        "check_size": {"min_usd": 5, "max_usd": 1},
    }
    assert admin.client.post("/api/v1/admin/thesis", json={"criteria": bad}).status_code == 422
    sections = [{"key": "Team!", "title": "Team", "guidance": "x"}]
    assert (
        admin.client.post(
            "/api/v1/admin/template", json={"template": {"sections": sections}}
        ).status_code
        == 422
    )
    good = [{"key": "team", "title": "Team", "guidance": "Founders."}]
    created = admin.client.post("/api/v1/admin/template", json={"template": {"sections": good}})
    assert created.status_code == 201 and created.json()["version"] == 2


def test_users_settings_usage_and_audit(member):
    admin = member("admin")
    created = admin.client.post(
        "/api/v1/admin/users",
        json={
            "email": "new.analyst@example.test",
            "name": "New Analyst",
            "role": "analyst",
            "password": "a-long-password-1",
        },
    )
    assert created.status_code == 201
    duplicate = admin.client.post(
        "/api/v1/admin/users",
        json={
            "email": "new.analyst@example.test",
            "name": "Again",
            "role": "analyst",
            "password": "a-long-password-1",
        },
    )
    assert duplicate.status_code == 409
    user_id = created.json()["id"]
    assert (
        admin.client.patch(f"/api/v1/admin/users/{user_id}", json={"is_active": False}).json()[
            "is_active"
        ]
        is False
    )
    assert (
        admin.client.patch(
            f"/api/v1/admin/users/{admin.user.id}", json={"role": "analyst"}
        ).status_code
        == 409
    )

    settings = admin.client.patch(
        "/api/v1/admin/settings",
        json={
            "monthly_budget_usd": "250",
            "auto_deep_on_prioritize": True,
            "crm_url": "https://crm.example/hook",
            "crm_secret": "x" * 20,
        },
    ).json()
    assert settings["crm_secret_set"] and "crm_secret" not in settings
    assert settings["intake_address"].startswith("deals+")
    assert (
        admin.client.patch(
            "/api/v1/admin/settings", json={"crm_url": "http://insecure.example"}
        ).status_code
        == 422
    )

    submit_deck(admin.firm.id)
    drain(acme_script())  # auto deep is on: triage says prioritize, so deep runs too
    usage = admin.client.get("/api/v1/admin/usage").json()
    assert usage["runs_by_tier"] == {"triage": 1, "deep": 1}
    assert usage["citation_failure_rate"] is not None
    audit = admin.client.get("/api/v1/admin/audit").json()
    actions = {entry["action"] for entry in audit}
    assert {"user.created", "firm.settings_updated", "memo.deep_ready"} <= actions
