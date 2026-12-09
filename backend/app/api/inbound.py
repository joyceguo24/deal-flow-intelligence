"""Inbound email: the email provider posts each message to this webhook.

- The request is signed: X-VCI-Signature = "sha256=" + HMAC-SHA256(secret, timestamp + "."
  + body), with X-VCI-Timestamp within five minutes. Anything else is refused.
- The recipient address names the firm: deals+<inbound token>@<domain>. The token is
  random, so a sender cannot reach another firm by guessing.
- The provider's message id is the idempotency key: a retried delivery is acknowledged and
  ignored, never a second deal.
- The signature proves the provider sent the request, not who wrote the email. A sender's
  domain picks the company (and so may join an existing deal) only when the provider says
  the sender passed DKIM or SPF for that domain (`sender_authenticated`). Otherwise the
  email becomes a deal of its own, flagged for the analyst to match, with the domain the
  sender or a link suggested kept as a note. A forged From line cannot add "founder
  material" to another company's deal.
- Intake only stores and queues; the response returns at once.

DocSend and other links are recorded on the deal but not fetched in v1: a headless fetcher
for viewer links is a later addition.
"""

import base64
import binascii
import hashlib
import hmac
import re
import time
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select

from app.api.deps import AppSettings
from app.db import session_scope, tenant_session
from app.errors import ApiError, forbidden, invalid
from app.models import Firm, InboundMessage
from app.parsing.decks import is_supported
from app.services.companies import (
    DomainError,
    canonical_domain,
    domain_from_sender,
    unresolved_domain,
)
from app.services.intake import IncomingFile, IntakeError, Submission, submit
from app.storage.blob import get_blob_store

router = APIRouter(tags=["inbound"])

SIGNATURE_HEADER = "x-vci-signature"
TIMESTAMP_HEADER = "x-vci-timestamp"
MAX_SKEW_SECONDS = 300
_RECIPIENT = re.compile(r"^deals\+([a-f0-9]{20})@(.+)$")
_URL = re.compile(r"https?://[^\s<>\"')]+", re.IGNORECASE)
LINK_HOSTS_TO_SKIP = ("docsend.com", "dropbox.com", "drive.google.com", "notion.so", "calendly.com")


class Attachment(BaseModel):
    filename: str = Field(max_length=300)
    content_base64: str


class InboundEmail(BaseModel):
    message_id: str = Field(min_length=1, max_length=500)
    sender: str = Field(default="", alias="from", max_length=500)
    to: list[str] = Field(min_length=1, max_length=50)
    subject: str = Field(default="", max_length=1000)
    text: str = Field(default="", max_length=200_000)
    attachments: list[Attachment] = Field(default_factory=list, max_length=20)
    # Set by the provider when DKIM or SPF passed, aligned with the From domain.
    sender_authenticated: bool = False


def _verify(request: Request, body: bytes, secret: str) -> None:
    stamp = request.headers.get(TIMESTAMP_HEADER, "")
    given = request.headers.get(SIGNATURE_HEADER, "")
    if not stamp.isdigit() or abs(time.time() - int(stamp)) > MAX_SKEW_SECONDS:
        raise forbidden("The webhook timestamp is missing or too old.")
    expected = (
        "sha256="
        + hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    )
    if not hmac.compare_digest(expected, given):
        raise forbidden("The webhook signature is not valid.")


def _firm_token(recipients: list[str], domain: str) -> str | None:
    for address in recipients:
        match = _RECIPIENT.match(address.strip().lower().rsplit("<", 1)[-1].rstrip(">"))
        if match and match.group(2) == domain.lower():
            return match.group(1)
    return None


def suggested_domain(email: InboundEmail) -> str | None:
    """The sender's company domain, else the first company-looking link in the message."""
    found = domain_from_sender(email.sender)
    if found:
        return found
    for url in _URL.findall(email.text):
        try:
            host = canonical_domain(url)
        except DomainError:
            continue
        if not any(host == skip or host.endswith("." + skip) for skip in LINK_HOSTS_TO_SKIP):
            return host
    return None


def company_domain(email: InboundEmail) -> tuple[str, str | None]:
    """The domain the deal is filed under, and a suggestion for the analyst when it is a
    placeholder. Only an authenticated sender's own domain is trusted."""
    sender = domain_from_sender(email.sender)
    if sender and email.sender_authenticated:
        return sender, None
    return unresolved_domain(email.message_id), suggested_domain(email)


def _attachments(email: InboundEmail) -> tuple[IncomingFile, ...]:
    files = []
    for item in email.attachments:
        if not is_supported(item.filename):
            continue
        try:
            data = base64.b64decode(item.content_base64, validate=True)
        except (binascii.Error, ValueError):
            continue
        files.append(IncomingFile(item.filename, data, "deck"))
    return tuple(files)


@router.post("/inbound/email")
async def inbound_email(request: Request, settings: AppSettings) -> dict[str, Any]:
    secret = settings.inbound_email_secret
    if secret is None:
        raise ApiError(503, "Inbound email is not configured.")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > settings.max_upload_bytes * 2:
        raise ApiError(413, "The message is too large.")
    body = await request.body()
    _verify(request, body, secret.get_secret_value())
    try:
        email = InboundEmail.model_validate_json(body)
    except ValidationError as exc:
        raise invalid("The message is not valid.") from exc
    token = _firm_token(email.to, settings.inbound_email_domain)
    with session_scope() as system:
        firm_id = (
            system.scalar(select(Firm.id).where(Firm.inbound_token == token)) if token else None
        )
    if firm_id is None:
        return {"status": "ignored", "reason": "unknown recipient"}
    return _accept(firm_id, email, settings)


def _accept(firm_id: Any, email: InboundEmail, settings: Any) -> dict[str, Any]:
    with tenant_session(firm_id) as db:
        seen = db.scalar(
            select(InboundMessage).where(InboundMessage.message_id == email.message_id)
        )
        if seen is not None:
            return {"status": "duplicate", "deal_id": str(seen.deal_id) if seen.deal_id else None}
        record = InboundMessage(
            firm_id=firm_id,
            message_id=email.message_id,
            sender=email.sender[:300] or None,
            subject=email.subject[:300] or None,
            status="accepted",
        )
        files = _attachments(email)
        if not files:
            record.status, record.detail = "rejected", "No supported attachment (PDF, PPTX, DOCX)."
            db.add(record)
            return {"status": "rejected", "reason": record.detail}
        domain, suggestion = company_domain(email)
        flags = ("domain_unresolved",) if domain.endswith(".unresolved") else ()
        if suggestion:
            record.detail = f"Suggested company domain: {suggestion}"
        try:
            result = submit(
                db,
                Submission(
                    firm_id=firm_id,
                    domain=domain,
                    company_name=None,
                    origin="email",
                    files=files,
                    flags=flags,
                ),
                settings,
                get_blob_store(),
            )
        except IntakeError as exc:
            record.status, record.detail = "rejected", str(exc)[:500]
            db.add(record)
            return {"status": "rejected", "reason": record.detail}
        record.deal_id = result.deal.id
        db.add(record)
        return {
            "status": "accepted",
            "deal_id": str(result.deal.id),
            "run_id": str(result.run_id) if result.run_id else None,
        }
