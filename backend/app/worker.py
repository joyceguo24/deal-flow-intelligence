"""The worker process: claim a job, run it, send heartbeats.

    python -m app.worker                 # serves WORKER_QUEUES (triage,deep,sync)
    WORKER_QUEUES=triage python -m app.worker

Queues are served in the configured order, so a worker listing triage first never starts
deep research while a deck waits for triage. Separate worker pools per queue scale each
tier on its own.
"""

import os
import signal
import socket
import threading
import time
import uuid
from collections.abc import Callable

from app.config import Settings, get_settings
from app.db import SessionFactory, get_session_factory, session_scope, tenant_factory
from app.llm.client import Provider
from app.log import configure_logging, get_logger
from app.pipeline import jobs
from app.pipeline.orchestrator import LockLost, OverBudget, execute_run, fail_run
from app.research.web_tools import WebAccess
from app.services import crm
from app.services.retention import purge_expired
from app.storage.blob import BlobStore

log = get_logger("worker")

RECOVERY_INTERVAL_SECONDS = 60
MAINTENANCE_INTERVAL_SECONDS = 24 * 60 * 60
OUT_OF_ATTEMPTS = "The worker stopped while running this job, and it ran out of attempts."
REPEATED_FAILURE = "The run failed repeatedly. The details are in the server log."
RUN_LOCKED = "Another worker is still running this run."


class RetryLater(Exception):
    """Put the job back without counting an attempt."""

    def __init__(self, seconds: float, reason: str) -> None:
        super().__init__(reason)
        self.seconds = seconds


JobHandler = Callable[["Worker", jobs.ClaimedJob], None]


def _run(worker: "Worker", job: jobs.ClaimedJob) -> None:
    if job.firm_id is None:
        raise ValueError("A run job must belong to a firm.")
    run_id = uuid.UUID(job.payload["run_id"])

    # The lock session stays open for the whole run; closing it releases the lock.
    with worker.session_factory() as lock:

        def still_owner() -> bool:
            # If the lock's connection dropped, Postgres released the lock with it.
            if not jobs.lock_alive(lock):
                return False
            with worker.session_factory() as db:
                return jobs.still_owned(db, job.id, worker.worker_id)

        if not jobs.try_lock_run(lock, run_id):
            # A worker whose job was recovered from it may still be finishing this run.
            raise RetryLater(worker.settings.job_heartbeat_seconds, RUN_LOCKED)
        try:
            execute_run(
                run_id,
                job.firm_id,
                settings=worker.settings,
                session_factory=worker.session_factory,
                provider=worker.provider,
                blobs=worker.blobs,
                web=worker.web_access(),
                still_owner=still_owner,
            )
        except OverBudget as exc:
            raise RetryLater(worker.settings.budget_retry_seconds, str(exc)) from exc
        except LockLost:
            pass  # the job is another worker's now; finishing it below is a no-op


def _crm_sync(worker: "Worker", job: jobs.ClaimedJob) -> None:
    if job.firm_id is None:
        raise ValueError("A CRM job must belong to a firm.")
    with session_scope(tenant_factory(job.firm_id, worker.session_factory)) as db:
        status = crm.run_sync(
            db, uuid.UUID(job.payload["deal_id"]), worker.app_url, worker.crm_sender
        )
    if status == "failed":
        raise crm.CrmError("The CRM sync failed; see the deal's sync status.")


def _handlers() -> dict[str, JobHandler]:
    handlers: dict[str, JobHandler] = {"run": _run, crm.SYNC_JOB: _crm_sync}
    try:
        from app.evals.runner import eval_job

        handlers["eval"] = eval_job
    except ImportError:  # pragma: no cover - evals are optional in a slim image
        pass
    return handlers


class Worker:
    def __init__(
        self,
        settings: Settings,
        session_factory: SessionFactory,
        *,
        worker_id: str | None = None,
        provider: Provider | None = None,
        blobs: BlobStore | None = None,
        web: WebAccess | None = None,
        crm_sender: crm.Sender | None = None,
        queues: tuple[str, ...] | None = None,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.provider = provider
        self.blobs = blobs
        self._web = web
        self.crm_sender = crm_sender
        self.queues = queues or settings.queues
        self.app_url = os.environ.get("APP_URL", "http://localhost:8080").rstrip("/")
        self.worker_id = worker_id or f"{socket.gethostname()}:{os.getpid()}"
        self._handlers = _handlers()
        self._last_recovery = 0.0
        self._last_maintenance = float("-inf")

    def web_access(self) -> WebAccess | None:
        if self._web is not None or not self.settings.research_web_enabled:
            return self._web
        from app.research.web_search import SearchNotConfigured
        from app.research.web_tools import build_web_access

        try:
            self._web = build_web_access(self.settings)
        except SearchNotConfigured:
            log.warning("web_research_not_configured")
        return self._web

    # --- recovery -------------------------------------------------------------------

    def recover(self) -> int:
        with self.session_factory() as db:
            recovered = jobs.recover_stale(db, self.settings.job_lock_timeout_seconds)
        for job in recovered:
            log.warning("job_recovered", job_id=job["id"], status=job["status"])
            if job["status"] == "failed" and job["kind"] == "run" and job["firm_id"]:
                fail_run(
                    job["firm_id"],
                    uuid.UUID(job["payload"]["run_id"]),
                    OUT_OF_ATTEMPTS,
                    self.session_factory,
                )
        return len(recovered)

    # --- one job --------------------------------------------------------------------

    def _heartbeat(self, job_id: int, stop: threading.Event) -> None:
        while not stop.wait(self.settings.job_heartbeat_seconds):
            try:
                with self.session_factory() as db:
                    if not jobs.heartbeat(db, job_id, self.worker_id):
                        log.warning("job_lock_lost", job_id=job_id)
                        return
            except Exception:
                log.exception("heartbeat_failed", job_id=job_id)

    def _execute(self, job: jobs.ClaimedJob) -> tuple[str | None, RetryLater | None]:
        handler = self._handlers.get(job.kind)
        try:
            if handler is None:
                raise ValueError(f"No handler for job kind '{job.kind}'")
            handler(self, job)
        except RetryLater as later:
            return None, later
        except Exception as exc:
            log.exception("job_failed", job_id=job.id, kind=job.kind)
            return f"{type(exc).__name__}: {exc}", None
        return None, None

    def run_once(self) -> bool:
        """Claim and run one job. Returns False when every queue is empty."""
        with self.session_factory() as db:
            job = jobs.claim(db, self.worker_id, self.queues)
        if job is None:
            return False
        stop = threading.Event()
        beat = threading.Thread(target=self._heartbeat, args=(job.id, stop), daemon=True)
        beat.start()
        try:
            error, later = self._execute(job)
        finally:
            stop.set()
            beat.join(timeout=5)
        with self.session_factory() as db:
            if later is not None:
                jobs.defer(db, job.id, self.worker_id, later.seconds, str(later))
                return True
            held = jobs.finish(
                db,
                job.id,
                self.worker_id,
                error=error,
                retry=not job.last_attempt,
                retry_after_seconds=min(60 * job.attempts, 600),
            )
        if held and error and job.last_attempt and job.kind == "run" and job.firm_id:
            fail_run(
                job.firm_id,
                uuid.UUID(job.payload["run_id"]),
                REPEATED_FAILURE,
                self.session_factory,
            )
        return True

    # --- the loop -------------------------------------------------------------------

    def _maintain(self) -> None:
        if time.monotonic() - self._last_maintenance < MAINTENANCE_INTERVAL_SECONDS:
            return
        with session_scope(self.session_factory) as db:
            result = purge_expired(db, self.settings, self.blobs)
        self._last_maintenance = time.monotonic()
        if any(result.values()):
            log.info("retention_purge", **result)

    def run_forever(self, stop: threading.Event) -> None:
        log.info("worker_started", worker_id=self.worker_id, queues=list(self.queues))
        while not stop.is_set():
            try:
                if time.monotonic() - self._last_recovery >= RECOVERY_INTERVAL_SECONDS:
                    self._last_recovery = time.monotonic()
                    self.recover()
                self._maintain()
                if not self.run_once():
                    stop.wait(self.settings.job_poll_seconds)
            except Exception:
                log.exception("worker_loop_error")
                stop.wait(self.settings.job_poll_seconds)
        log.info("worker_stopped", worker_id=self.worker_id)


def main() -> None:
    configure_logging()
    stop = threading.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())
    Worker(get_settings(), get_session_factory()).run_forever(stop)


if __name__ == "__main__":
    main()
