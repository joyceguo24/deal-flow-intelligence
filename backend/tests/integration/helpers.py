"""Helpers for pipeline tests: submit a deck and drain the queue with a scripted model."""

import uuid

from app.config import get_settings
from app.db import get_session_factory, tenant_session
from app.llm.fake_client import FakeProvider
from app.services.intake import IncomingFile, Submission, submit
from app.storage.blob import get_blob_store
from app.worker import Worker
from tests.support.decks import ACME_PAGES, pdf_deck


def submit_deck(
    firm_id: uuid.UUID,
    *,
    domain: str = "acme-robotics.example",
    data: bytes | None = None,
    filename: str = "acme.pdf",
    kind: str = "deck",
    hidden: str | None = None,
):
    with tenant_session(firm_id) as db:
        return submit(
            db,
            Submission(
                firm_id=firm_id,
                domain=domain,
                company_name="Acme Robotics",
                origin="upload",
                files=(IncomingFile(filename, data or pdf_deck(ACME_PAGES, hidden=hidden), kind),),
            ),
            get_settings(),
            get_blob_store(),
        )


def drain(script=None, *, queues=("triage", "deep", "sync"), crm_sender=None, web=None, limit=20):
    """Run jobs until every queue is empty. Returns the provider (for its requests)."""
    provider = FakeProvider(script=script)
    worker = Worker(
        get_settings(),
        get_session_factory(),
        worker_id="test-worker",
        provider=provider,
        crm_sender=crm_sender,
        web=web,
        queues=queues,
    )
    for _ in range(limit):
        if not worker.run_once():
            break
    return provider
