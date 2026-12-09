"""The context a run's steps share, and the step contract."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from sqlalchemy import select

from app.config import Settings
from app.db import SessionFactory, session_scope
from app.llm.client import LLMClient
from app.models import Run, RunStep
from app.research.web_tools import WebAccess
from app.storage.blob import BlobStore


class StepFailed(Exception):
    """A step cannot continue. The run fails with this message, shown to the analyst."""


class RunCancelled(Exception):
    pass


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class RunContext:
    run_id: uuid.UUID
    firm_id: uuid.UUID
    deal_id: uuid.UUID
    company_id: uuid.UUID
    tier: str
    thesis_version: int | None
    template_version: int | None
    session_factory: SessionFactory  # confined to the run's firm
    llm: LLMClient
    settings: Settings
    config: dict[str, Any]
    blobs: BlobStore
    web: WebAccess | None = None

    def output_of(self, step: str) -> dict[str, Any]:
        """The saved output of an earlier step of this run."""
        with session_scope(self.session_factory) as db:
            output = db.scalar(
                select(RunStep.output).where(RunStep.run_id == self.run_id, RunStep.step == step)
            )
        if output is None:
            raise StepFailed(f"The {step} step has no saved output.")
        return dict(output)

    def check_cancelled(self) -> None:
        with session_scope(self.session_factory) as db:
            status = db.scalar(select(Run.status).where(Run.id == self.run_id))
        if status == "cancelled":
            raise RunCancelled()


class Step(Protocol):
    name: str

    def run(self, ctx: RunContext) -> dict[str, Any]:
        """Do the work and return the output to save as this step's checkpoint."""
        ...
