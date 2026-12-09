"""The job queue: a table in Postgres, claimed with FOR UPDATE SKIP LOCKED.

Queues are separated by tier (triage, deep, sync, eval), and a worker serves the queues it
is configured for in priority order, so a backlog of deep research never delays triage.

Fair share: within a queue, the next job goes to the firm with the fewest jobs already
running, then to the oldest job. A firm that drops 500 decks on Demo Day gets its share of
the workers, not all of them; the other firms' decks keep moving.

Jobs are written in the same transaction as the rows they act on, so the table doubles as
the outbox: a job exists if and only if that transaction committed.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models import Job

_CLAIM = text(
    """
    WITH running AS (
        SELECT firm_id, count(*) AS n FROM jobs
         WHERE status = 'running' AND queue = :queue
         GROUP BY firm_id
    ), candidate AS (
        SELECT j.id FROM jobs j
          LEFT JOIN running r ON r.firm_id IS NOT DISTINCT FROM j.firm_id
         WHERE j.status = 'queued' AND j.queue = :queue AND j.run_after <= now()
         ORDER BY coalesce(r.n, 0), j.id
         FOR UPDATE OF j SKIP LOCKED
         LIMIT 1
    )
    UPDATE jobs
       SET status = 'running', locked_by = :worker_id, locked_at = now(), attempts = attempts + 1
      FROM candidate
     WHERE jobs.id = candidate.id
    RETURNING jobs.id, jobs.firm_id, jobs.queue, jobs.kind, jobs.payload, jobs.attempts,
              jobs.max_attempts
    """
)

_RECOVER = text(
    """
    UPDATE jobs
       SET status = CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'queued' END,
           last_error = CASE WHEN attempts >= max_attempts
                             THEN 'The worker stopped responding and the job ran out of attempts.'
                             ELSE last_error END,
           locked_by = NULL,
           locked_at = NULL
     WHERE status = 'running'
       AND locked_at < now() - make_interval(secs => :timeout)
    RETURNING id, firm_id, kind, payload, status
    """
)


@dataclass(frozen=True)
class ClaimedJob:
    id: int
    firm_id: uuid.UUID | None
    queue: str
    kind: str
    payload: dict[str, Any]
    attempts: int
    max_attempts: int

    @property
    def last_attempt(self) -> bool:
        return self.attempts >= self.max_attempts


def enqueue(
    db: Session,
    *,
    queue: str,
    kind: str,
    payload: dict[str, Any],
    firm_id: uuid.UUID | None,
    max_attempts: int | None = None,
    delay_seconds: float = 0,
) -> Job:
    job = Job(queue=queue, kind=kind, payload=payload, firm_id=firm_id)
    if max_attempts is not None:
        job.max_attempts = max_attempts
    if delay_seconds:
        job.run_after = datetime.now(UTC) + timedelta(seconds=delay_seconds)
    db.add(job)
    db.flush()
    return job


def claim(db: Session, worker_id: str, queues: tuple[str, ...]) -> ClaimedJob | None:
    """The next job from the first queue (in the given order) that has one."""
    for queue in queues:
        row = db.execute(_CLAIM, {"worker_id": worker_id, "queue": queue}).first()
        db.commit()
        if row is not None:
            return ClaimedJob(
                id=row.id,
                firm_id=row.firm_id,
                queue=row.queue,
                kind=row.kind,
                payload=row.payload,
                attempts=row.attempts,
                max_attempts=row.max_attempts,
            )
    return None


def heartbeat(db: Session, job_id: int, worker_id: str) -> bool:
    """Extend the lock. False when this worker no longer holds the job."""
    held = db.execute(
        text(
            "UPDATE jobs SET locked_at = now() WHERE id = :id AND locked_by = :worker RETURNING id"
        ),
        {"id": job_id, "worker": worker_id},
    ).first()
    db.commit()
    return held is not None


def still_owned(db: Session, job_id: int, worker_id: str) -> bool:
    """True while this worker holds the job. Checked before every model call of a run, so a
    worker whose job was recovered and handed to another stops instead of running on."""
    owner = db.scalar(text("SELECT locked_by FROM jobs WHERE id = :id"), {"id": job_id})
    db.rollback()
    return bool(owner == worker_id)


def try_lock_run(db: Session, run_id: uuid.UUID) -> bool:
    """Take the run's advisory lock for the rest of `db`'s transaction. False when another
    worker holds it. Postgres releases it when the transaction or the connection ends, so a
    crashed worker never leaves it behind."""
    return bool(
        db.scalar(
            text("SELECT pg_try_advisory_xact_lock(hashtextextended('run:' || :id, 0))"),
            {"id": str(run_id)},
        )
    )


def lock_alive(lock: Session) -> bool:
    """False once the connection holding a run lock is gone (and the lock with it)."""
    try:
        lock.execute(text("SELECT 1"))
    except DBAPIError:
        return False
    return True


def finish(
    db: Session,
    job_id: int,
    worker_id: str,
    *,
    error: str | None = None,
    retry: bool = False,
    retry_after_seconds: float = 0,
) -> bool:
    """Mark a job done, failed, or queued again. Only the worker that holds the job can
    finish it; returns False when another worker has taken it over."""
    status = "done" if error is None else ("queued" if retry else "failed")
    held = db.execute(
        text(
            "UPDATE jobs SET status = :status, last_error = :error, locked_by = NULL, "
            "locked_at = NULL, run_after = now() + make_interval(secs => :delay) "
            "WHERE id = :id AND locked_by = :worker RETURNING id"
        ),
        {
            "id": job_id,
            "worker": worker_id,
            "status": status,
            "error": error[:4000] if error else None,
            "delay": retry_after_seconds,
        },
    ).first()
    db.commit()
    return held is not None


def defer(db: Session, job_id: int, worker_id: str, seconds: float, reason: str) -> bool:
    """Put a job back without spending an attempt (backpressure, not failure)."""
    held = db.execute(
        text(
            "UPDATE jobs SET status = 'queued', attempts = greatest(attempts - 1, 0), "
            "last_error = :reason, locked_by = NULL, locked_at = NULL, "
            "run_after = now() + make_interval(secs => :delay) "
            "WHERE id = :id AND locked_by = :worker RETURNING id"
        ),
        {"id": job_id, "worker": worker_id, "delay": seconds, "reason": reason[:500]},
    ).first()
    db.commit()
    return held is not None


def recover_stale(db: Session, timeout_seconds: int) -> list[dict[str, Any]]:
    """Re-queue jobs whose worker stopped sending heartbeats. Returns the affected jobs."""
    rows = db.execute(_RECOVER, {"timeout": timeout_seconds}).all()
    db.commit()
    return [
        {"id": r.id, "firm_id": r.firm_id, "kind": r.kind, "payload": r.payload, "status": r.status}
        for r in rows
    ]


_QUEUE_POSITION = text(
    """
    SELECT count(*) FROM jobs
     WHERE queue = :queue AND status = 'queued' AND id < :id
    """
)


def queue_position(db: Session, queue: str, job_id: int) -> int:
    """How many jobs of the queue are ahead of this one, across all firms (system session)."""
    return int(db.execute(_QUEUE_POSITION, {"queue": queue, "id": job_id}).scalar_one())
