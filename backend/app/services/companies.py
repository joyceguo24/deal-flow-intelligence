"""Company identity: one Company per canonical web domain, shared by every firm.

A Company holds nothing private, only its domain, name and aliases. Each firm's view of a
company is its Deal.
"""

import hashlib
import re
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Company

_DOMAIN = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
UNRESOLVED_SUFFIX = ".unresolved"
# Mailbox providers: a founder writing from one of these says nothing about the company.
FREE_MAIL = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "outlook.com",
        "hotmail.com",
        "live.com",
        "yahoo.com",
        "icloud.com",
        "me.com",
        "aol.com",
        "proton.me",
        "protonmail.com",
        "gmx.com",
        "fastmail.com",
    }
)


class DomainError(ValueError):
    pass


def canonical_domain(value: str) -> str:
    """`https://www.Acme.io/about` -> `acme.io`. Raises DomainError if it is not a domain."""
    raw = value.strip().lower()
    if not raw:
        raise DomainError("A company domain is required.")
    if "@" in raw and "/" not in raw:
        raw = raw.rsplit("@", 1)[1]
    host = urlsplit(raw if "//" in raw else f"//{raw}").hostname or ""
    host = host.rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    if not _DOMAIN.match(host):
        raise DomainError(f"'{value.strip()[:80]}' is not a company web domain.")
    return host


def domain_from_sender(sender: str | None) -> str | None:
    """The company domain implied by a sender address, unless it is a mailbox provider."""
    if not sender or "@" not in sender:
        return None
    try:
        domain = canonical_domain(sender.rsplit("<", 1)[-1].rstrip(">"))
    except DomainError:
        return None
    return None if domain in FREE_MAIL else domain


def unresolved_domain(seed: str) -> str:
    """A placeholder identity for a company whose domain is not known yet. The analyst
    sets the real one later; until then each such submission is its own deal."""
    return f"pending-{hashlib.sha256(seed.encode()).hexdigest()[:16]}{UNRESOLVED_SUFFIX}"


def is_unresolved(domain: str) -> bool:
    return domain.endswith(UNRESOLVED_SUFFIX)


def display_name(domain: str) -> str:
    return domain.split(".")[0].replace("-", " ").title()


def resolve_company(db: Session, domain: str) -> Company:
    """The company for a domain, created if new. Safe under concurrent intake.

    Companies are shared by every firm, so nothing a firm typed is stored here: the name
    comes from the domain alone. A firm's own label for the deal lives on its Deal."""
    display = display_name(domain)
    statement = (
        insert(Company)
        .values(domain=domain, name=display)
        .on_conflict_do_nothing(index_elements=["domain"])
    )
    db.execute(statement)
    company = db.scalar(select(Company).where(Company.domain == domain))
    assert company is not None
    return company
