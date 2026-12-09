"""The deals API: submit, pipeline, detail, runs, memo, sources, feedback."""

import io

from app.config import get_settings
from tests.integration.helpers import drain
from tests.support.decks import ACME_PAGES, pdf_deck
from tests.support.scripts import ARR_QUOTE, acme_script

DECK = pdf_deck(ACME_PAGES)


def _submit(client, *, domain="https://www.acme-robotics.example/", key=None, data=DECK):
    headers = {"Idempotency-Key": key} if key else {}
    return client.post(
        "/api/v1/deals",
        data={"company_domain": domain, "company_name": "Acme Robotics"},
        files={"files": ("acme.pdf", io.BytesIO(data), "application/pdf")},
        headers=headers,
    )


def test_login_and_me(member):
    analyst = member()
    me = analyst.client.get("/api/v1/me").json()
    assert me["user"]["email"] == analyst.user.email
    assert me["firm_id"] == str(analyst.firm.id)


def test_wrong_password_is_refused(anon_client, make_firm, make_user):
    user = make_user(make_firm())
    response = anon_client.post(
        "/api/v1/auth/login", json={"email": user.email, "password": "wrong-password-1"}
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"


def test_submit_returns_202_and_the_deck_is_triaged(member):
    analyst = member()
    response = _submit(analyst.client)
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["deal_created"] and body["run_id"]
    drain(acme_script())

    deal = analyst.client.get(f"/api/v1/deals/{body['deal_id']}").json()
    assert deal["domain"] == "acme-robotics.example"
    assert deal["fit_label"] == "prioritize"
    assert deal["triage_status"] == "succeeded"
    assert deal["documents"][0]["status"] == "parsed"
    assert deal["documents"][0]["page_count"] == 4

    memo = analyst.client.get(f"/api/v1/deals/{body['deal_id']}/memo?kind=triage").json()
    arr = next(c for c in memo["claims"] if "ARR" in c["text"])
    assert arr["status"] == "founder_reported"
    citation = arr["citations"][0]
    assert citation["quote"] == ARR_QUOTE and citation["page"] == 2

    source = analyst.client.get(f"/api/v1/sources/{citation['source_id']}").json()
    assert source["text"][citation["char_start"] : citation["char_end"]] == ARR_QUOTE

    document_id = deal["documents"][0]["id"]
    download = analyst.client.get(f"/api/v1/documents/{document_id}/file")
    assert download.status_code == 200 and download.content == DECK


def test_idempotency_key_replays_the_first_answer(member):
    analyst = member()
    first = _submit(analyst.client, key="abc-123").json()
    again = _submit(analyst.client, key="abc-123").json()
    assert again == first
    different = _submit(analyst.client, key="abc-123", domain="other.example")
    assert different.status_code == 409


def test_bad_domain_and_bad_file_are_refused(member):
    analyst = member()
    assert _submit(analyst.client, domain="not a domain").status_code == 422
    response = analyst.client.post(
        "/api/v1/deals",
        data={"company_domain": "acme.example"},
        files={"files": ("deck.key", io.BytesIO(b"x"), "application/octet-stream")},
    )
    assert response.status_code == 422
    assert "not supported" in response.json()["error"]["message"]


def test_pipeline_filters_and_cursor(member):
    analyst = member()
    for index in range(3):
        _submit(analyst.client, domain=f"company{index}.example", data=pdf_deck(ACME_PAGES))
    drain(acme_script("consider"))
    _submit(analyst.client, domain="late.example")
    page = analyst.client.get("/api/v1/deals?limit=2").json()
    assert len(page["items"]) == 2 and page["next_cursor"]
    rest = analyst.client.get(f"/api/v1/deals?limit=2&cursor={page['next_cursor']}").json()
    names = {d["domain"] for d in page["items"] + rest["items"]}
    assert len(names) == 4 and rest["next_cursor"] is None
    consider = analyst.client.get("/api/v1/deals?fit=consider").json()["items"]
    assert len(consider) == 3
    untriaged = analyst.client.get("/api/v1/deals?fit=untriaged").json()["items"]
    assert [d["domain"] for d in untriaged] == ["late.example"]
    assert untriaged[0]["triage_status"] == "queued"
    found = analyst.client.get("/api/v1/deals?q=company1").json()["items"]
    assert [d["domain"] for d in found] == ["company1.example"]
    assert analyst.client.get("/api/v1/deals?cursor=garbage").status_code == 422


def test_queued_runs_show_an_eta(member):
    analyst = member()
    body = _submit(analyst.client).json()
    deal = analyst.client.get(f"/api/v1/deals/{body['deal_id']}").json()
    run = deal["runs"][0]
    assert run["status"] == "queued" and run["eta_minutes"] >= 1


def test_deep_run_memo_feedback_and_stage(member):
    analyst = member()
    deal_id = _submit(analyst.client).json()["deal_id"]
    drain(acme_script())
    assert analyst.client.get(f"/api/v1/deals/{deal_id}/memo?kind=deep").status_code == 404
    started = analyst.client.post(f"/api/v1/deals/{deal_id}/runs", json={"tier": "deep"})
    assert started.status_code == 202 and started.json()["created"]
    again = analyst.client.post(f"/api/v1/deals/{deal_id}/runs", json={"tier": "deep"}).json()
    assert again == {"run_id": started.json()["run_id"], "created": False}
    drain(acme_script())

    run = analyst.client.get(f"/api/v1/runs/{started.json()['run_id']}").json()
    assert run["status"] == "succeeded"
    assert [s["step"] for s in run["steps"]] == [
        "parse",
        "research",
        "synthesize",
        "verify",
        "deliver",
    ]
    memo = analyst.client.get(f"/api/v1/deals/{deal_id}/memo?kind=deep").json()
    assert memo["template_version"] == 1 and memo["founder_questions"]
    claim_id = memo["claims"][0]["id"]
    assert (
        analyst.client.put(
            f"/api/v1/claims/{claim_id}/feedback", json={"verdict": "incorrect", "note": "Old data"}
        ).status_code
        == 204
    )
    memo = analyst.client.get(f"/api/v1/deals/{deal_id}/memo?kind=deep").json()
    assert memo["claims"][0]["my_feedback"] == "incorrect"
    history = analyst.client.get(f"/api/v1/deals/{deal_id}/memos").json()
    assert [m["kind"] for m in history] == ["deep", "triage"]

    updated = analyst.client.patch(f"/api/v1/deals/{deal_id}", json={"stage": "diligence"}).json()
    assert updated["stage"] == "diligence"


def test_cancel_a_queued_run(member):
    analyst = member()
    run_id = _submit(analyst.client).json()["run_id"]
    cancelled = analyst.client.post(f"/api/v1/runs/{run_id}/cancel").json()
    assert cancelled["status"] == "cancelled"
    assert analyst.client.post(f"/api/v1/runs/{run_id}/cancel").status_code == 409
    drain(acme_script())
    assert analyst.client.get(f"/api/v1/runs/{run_id}").json()["status"] == "cancelled"


def test_adding_documents_queues_triage(member):
    analyst = member()
    deal_id = _submit(analyst.client).json()["deal_id"]
    drain(acme_script())
    response = analyst.client.post(
        f"/api/v1/deals/{deal_id}/documents",
        data={"kind": "call_notes"},
        files={
            "files": ("call.txt", io.BytesIO(b"Founder said churn is 3% monthly."), "text/plain")
        },
    )
    assert response.status_code == 202 and response.json()["run_id"]
    drain(acme_script())
    kinds = {d["kind"] for d in analyst.client.get(f"/api/v1/deals/{deal_id}").json()["documents"]}
    assert kinds == {"deck", "call_notes"}


def test_upload_limit(member, monkeypatch):
    analyst = member()
    assert get_settings().max_upload_mb >= 1
    huge = b"%PDF-" + b"0" * (get_settings().max_upload_bytes + 10)
    assert _submit(analyst.client, data=huge).status_code == 413
