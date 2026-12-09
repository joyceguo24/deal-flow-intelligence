"""Declarative base and column helpers.

The schema is created by the SQL in alembic/versions/. These models mirror it; a test
checks that they do not drift.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Uuid, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSONB, list[Any]: JSONB}


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )


def created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def fk(
    target: str, *, ondelete: str | None = None, constraint: str | None = None, **kwargs: Any
) -> Mapped[Any]:
    """A UUID foreign-key column. Pass `constraint` to name a key that closes a cycle."""
    key = ForeignKey(target, ondelete=ondelete, name=constraint, use_alter=constraint is not None)
    return mapped_column(Uuid, key, **kwargs)


def json_list() -> Mapped[list[Any]]:
    return mapped_column(JSONB, default=list, server_default=text("'[]'"))


def json_dict() -> Mapped[dict[str, Any]]:
    return mapped_column(JSONB, default=dict, server_default=text("'{}'"))
