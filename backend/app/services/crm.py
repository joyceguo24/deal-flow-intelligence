"""Write results back to the firm's CRM.

v1 ships one adapter, a signed webhook: the firm (or its integration platform) receives
`deal.updated` events and maps them into Affinity, Salesforce or anything else. Native
Affinity and Salesforce adapters plug in behind the same `CrmAdapter` interface.

Rules that keep analysts' work safe:
- Only fields this system owns are sent (`vci_*`), never fields people edit.
- A payload identical to the last one delivered is not sent again.
- The webhook goes only to an https address on the public internet, pinned to the address
  that was checked (the same rules as the research fetcher), with no redirects.

The signing secret is stored with the firm's CRM settings and never returned by the API.
In a deployed system it belongs in a secrets manager, referenced from here.
"""

import hashlib
import hmac
import json
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import CrmSync, Deal, Firm, Job
from app.pipeline import jobs
from app.research import web_fetch

SYNC_JOB = "crm_sync"
TIMEOUT_SECONDS = 10.0
SIGNATURE_HEADER = "X-VCI-Signature"
TIMESTAMP_HEADER = "X-VCI-Timestamp"


class CrmError(Exception):
    pass


class CrmAdapter(Protocol):
    def push(self, payload: dict[str, Any]) -> None: ...


Sender = Callable[[str, bytes, dict[str, str]], int]


def sign(secret: str, timestamp: str, body: bytes) -> str:
    mac = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256)
    return f"sha256={mac.hexdigest()}"


def https_post(url: str, body: bytes, headers: dict[str, str]) -> int:
    """POST to a public https address, pinned to the checked IP, without redirects."""
    target = web_fetch.parse_target(url)
    if target.scheme != "https":
        raise CrmError("Webhook addresses must use https.")
    try:
        address = web_fetch.checked_address(
            target.host, web_fetch.system_resolver, time.monotonic() + TIMEOUT_SECONDS
        )
    except web_fetch.FetchRefused as exc:
        raise CrmError(str(exc)) from exc
    connection = web_fetch._PinnedHTTPSConnection(target.host, address, TIMEOUT_SECONDS)
    try:
        connection.request("POST", target.path, body=body, headers=headers)
        response = connection.getresponse()
        response.read(4096)
        return response.status
    except OSError as exc:
        raise CrmError(f"The webhook could not be delivered: {exc}") from exc
    finally:
        connection.close()


@dataclass
class WebhookAdapter:
    url: str
    secret: str
    send: Sender = https_post

    def push(self, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        timestamp = str(int(time.time()))
        status = self.send(
            self.url,
            body,
            {
                "Content-Type": "application/json",
                TIMESTAMP_HEADER: timestamp,
                SIGNATURE_HEADER: sign(self.secret, timestamp, body),
            },
        )
        if not 200 <= status < 300:
            raise CrmError(f"The webhook answered HTTP {status}.")


def adapter_for(firm: Firm, sender: Sender | None = None) -> CrmAdapter | None:
    config = firm.crm or {}
    if config.get("kind") == "webhook" and config.get("url") and config.get("secret"):
        return WebhookAdapter(str(config["url"]), str(config["secret"]), sender or https_post)
    return None


def payload_for(deal: Deal, memo_id: str | None, app_url: str) -> dict[str, Any]:
    """Fields owned by this system. Nothing an analyst edits in the CRM is ever sent."""
    return {
        "event": "deal.updated",
        "deal_id": str(deal.id),
        "crm_record_id": deal.crm_record_id,
        "fields": {
            "vci_company": deal.name,
            "vci_fit_label": deal.fit_label,
            "vci_summary": deal.summary,
            "vci_stage": deal.stage,
            "vci_memo_url": f"{app_url}/deals/{deal.id}" if memo_id else None,
        },
    }


def queue_sync(db: Session, firm: Firm, deal: Deal) -> bool:
    """Mark the deal for sync and queue one job (in the caller's transaction)."""
    if adapter_for(firm) is None:
        return False
    db.execute(
        insert(CrmSync)
        .values(deal_id=deal.id, firm_id=deal.firm_id, status="pending")
        .on_conflict_do_update(index_elements=["deal_id"], set_={"status": "pending"})
    )
    waiting = db.scalar(
        select(Job.id).where(
            Job.kind == SYNC_JOB,
            Job.status == "queued",
            Job.payload["deal_id"].astext == str(deal.id),
        )
    )
    if waiting is None:
        jobs.enqueue(
            db, queue="sync", kind=SYNC_JOB, payload={"deal_id": str(deal.id)}, firm_id=firm.id
        )
    return True


def run_sync(db: Session, deal_id: uuid.UUID, app_url: str, sender: Sender | None = None) -> str:
    """Deliver the deal's current fields (tenant session). Returns the sync status:
    synced, skipped (no CRM configured) or failed (with the error kept on the row)."""
    deal = db.get(Deal, deal_id)
    state = db.get(CrmSync, deal_id, with_for_update=True)
    if deal is None or state is None:
        return "skipped"
    firm = db.get(Firm, deal.firm_id)
    adapter = adapter_for(firm, sender) if firm else None
    if adapter is None:
        state.status = "skipped"
        return state.status
    from app.services.memos import latest_memo

    memo = latest_memo(db, deal.id)
    payload = payload_for(deal, str(memo.id) if memo else None, app_url)
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    if digest == state.payload_hash:  # delivered before, unchanged since
        state.status, state.error = "synced", None
        return state.status
    try:
        adapter.push(payload)
    except (CrmError, web_fetch.FetchRefused) as exc:
        # Recorded, not raised, so the status survives this transaction; the worker
        # retries the job when the status is "failed".
        state.status, state.error = "failed", str(exc)[:500]
        return state.status
    state.status, state.error = "synced", None
    state.payload_hash, state.synced_at = digest, datetime.now(UTC)
    return state.status
