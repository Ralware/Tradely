"""Bounded, process-local research work with cooperative cancellation."""
import asyncio
import hashlib
import json
import logging
import sqlite3
from _thread import RLock
from collections.abc import Awaitable, Callable
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event, Lock
from time import monotonic, time
from uuid import uuid4

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool


class JobCancelled(Exception):
    pass


@dataclass
class Job:
    identity: str
    key: str
    label: str
    created: float = field(default_factory=monotonic)
    cancel: Event = field(default_factory=Event)
    stage: str = "queued"
    finished: float | None = None
    result: dict | None = None
    error: dict | None = None
    trials_processed: int | None = None
    trials_planned: int | None = None
    trials_failed: int = 0
    trial_in_progress: bool = False
    trials_cancelled: int = 0
    future: Future[None] | None = None
    kind: str = "backtest"
    aliases: set[str] = field(default_factory=set)
    guard: RLock = field(default_factory=RLock)

    def snapshot(self) -> dict:
        with self.guard:
            return {
                "id": self.identity, "stage": self.stage, "label": self.label,
                "elapsed_seconds": round((self.finished or monotonic()) - self.created, 1),
                "result": self.result, "error": self.error, "trials_processed": self.trials_processed,
                "trials_planned": self.trials_planned, "trials_failed": self.trials_failed,
                "trials_remaining": (max(self.trials_planned - (self.trials_processed or 0), 0)
                                     if self.trials_planned is not None and self.finished is None else None),
                "trials_cancelled": self.trials_cancelled,
                "kind": self.kind,
            }


_current: ContextVar[Job | None] = ContextVar("research_job", default=None)
_PHASES = {stage: rank for rank, stage in enumerate((
    "queued", "preparing", "fetching_history", "repairing_history", "validating",
    "calculating_indicators", "simulating", "calculating_statistics", "saving_results",
))}


def check_cancelled(stage: str | None = None) -> None:
    job = _current.get()
    if job is None:
        return
    with job.guard:
        if job.cancel.is_set():
            raise JobCancelled
        if stage and (job.kind != "study" or stage in {"preparing", "research_trials"}):
            if job.kind == "study":
                if job.stage != "research_trials":
                    job.stage = stage
            elif _PHASES[stage] >= _PHASES[job.stage]:
                job.stage = stage


def record_trial_start() -> None:
    job = _current.get()
    if job is not None and job.kind == "study":
        check_cancelled("research_trials")
        with job.guard:
            job.trial_in_progress = True


def record_trial(*, failed: bool = False) -> None:
    job = _current.get()
    if job:
        with job.guard:
            job.trials_processed = (job.trials_processed or 0) + 1
            job.trials_failed += int(failed)
            job.trial_in_progress = False


class ResearchJobs:
    def __init__(self, database_path: Path | None = None) -> None:
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tradely-research")
        self._jobs: dict[str, Job] = {}
        self._aliases: dict[str, str] = {}
        self._lock = Lock()
        self._journal = (database_path.with_name(database_path.name + ".research-jobs.sqlite3")
                         if database_path is not None else None)
        if self._journal:
            with closing(sqlite3.connect(self._journal)) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, request TEXT, data TEXT, updated REAL)")
                db.execute("CREATE TABLE IF NOT EXISTS job_aliases (id TEXT PRIMARY KEY, job_id TEXT NOT NULL)")
                db.execute("DELETE FROM jobs WHERE updated < ?", (time() - 86400,))
                db.execute("DELETE FROM job_aliases WHERE job_id NOT IN (SELECT id FROM jobs)")

    def _record(self, job: Job) -> None:
        if self._journal is None or job.kind == "compatibility":
            return
        snapshot = job.snapshot()
        result = snapshot.pop("result")
        if result:
            snapshot["experiment_id"] = result.get("experiment_id")
            if result.get("kind") == "research_dataset":
                snapshot["registered_dataset"] = result
        with closing(sqlite3.connect(self._journal)) as db, db:
            db.execute("INSERT OR REPLACE INTO jobs VALUES (?, ?, ?, ?)",
                       (job.identity, hashlib.sha256(job.key.encode()).hexdigest(), json.dumps(snapshot), time()))
            db.execute("DELETE FROM jobs WHERE id IN (SELECT id FROM jobs ORDER BY updated DESC LIMIT -1 OFFSET 128)")
            db.execute("DELETE FROM job_aliases WHERE job_id NOT IN (SELECT id FROM jobs)")

    def _stored(self, identity: str, key: str | None = None, kind: str | None = None,
                legacy_key: str | None = None) -> dict | None:
        if self._journal is None:
            return None
        with closing(sqlite3.connect(self._journal)) as db:
            row = db.execute(
                "SELECT request,data FROM jobs WHERE id=coalesce((SELECT job_id FROM job_aliases WHERE id=?), ?) AND updated >= ?",
                (identity, identity, time() - 86400),
            ).fetchone()
        if row is None:
            return None
        snapshot = json.loads(row[1])
        snapshot["id"] = identity
        if key is not None and (row[0] not in {
            hashlib.sha256(value.encode()).hexdigest() for value in (key, legacy_key) if value is not None
        } or snapshot.get("kind") != kind):
            raise HTTPException(409, "Request identifier belongs to a different job")
        if snapshot["stage"] not in {"completed", "partially_completed", "failed", "cancelled"}:
            snapshot.update(stage="interrupted", error={"status": 409, "detail": "The local server restarted. Resubmit the run or resume its study checkpoints."})
        snapshot["result"] = snapshot.pop("registered_dataset", None)
        return snapshot

    def start(self, key: str, label: str, run: Callable[[], dict], *,
              request_id: str | None = None, kind: str = "backtest", trials_planned: int | None = None,
              legacy_key: str | None = None) -> dict:
        with self._lock:
            now = monotonic()
            self._jobs = {key: job for key, job in self._jobs.items()
                          if job.kind == "compatibility" or job.finished is None or now - job.finished < 1800}
            self._aliases = {alias: target for alias, target in self._aliases.items() if target in self._jobs}
            active = [job for job in self._jobs.values() if job.finished is None]
            if request_id and (prior := self._jobs.get(self._aliases.get(request_id, request_id))):
                if prior.key != key or prior.kind != kind:
                    raise HTTPException(409, "Request identifier was already used for a different configuration")
                return {**prior.snapshot(), "id": request_id}
            if request_id and (stored := self._stored(request_id, key, kind, legacy_key)):
                return stored
            duplicate = next((job for job in active if job.kind == kind and job.key == key and not job.cancel.is_set()), None)
            if duplicate and kind != "compatibility":
                if request_id is None:
                    return duplicate.snapshot()
                if len(duplicate.aliases) >= 16:
                    raise HTTPException(429, {"code": "duplicate_request_limit",
                                             "message": "This run already has too many attached requests."},
                                        headers={"Retry-After": "2"})
                if self._journal:
                    try:
                        with closing(sqlite3.connect(self._journal)) as db, db:
                            db.execute("INSERT INTO job_aliases VALUES (?, ?)", (request_id, duplicate.identity))
                    except sqlite3.Error as exc:
                        raise self._journal_unavailable() from exc
                duplicate.aliases.add(request_id)
                self._aliases[request_id] = duplicate.identity
                return {**duplicate.snapshot(), "id": request_id}
            if len(active) >= 4:
                raise HTTPException(429, {"code": "research_queue_full", "message": "Research queue is full"},
                                    headers={"Retry-After": "2"})
            if len(self._jobs) >= 128:
                oldest = next((key for key, job in self._jobs.items()
                               if job.finished is not None and job.kind != "compatibility"), None)
                if oldest:
                    del self._jobs[oldest]
            job = Job(request_id or uuid4().hex, key, label, kind=kind, trials_planned=trials_planned)
            try:
                self._record(job)
            except (OSError, sqlite3.Error, ValueError) as exc:
                raise self._journal_unavailable() from exc
            self._jobs[job.identity] = job
            job.future = self._worker.submit(self._execute, job, run)
            return job.snapshot()

    @staticmethod
    def _journal_unavailable() -> HTTPException:
        return HTTPException(503, {"code": "research_journal_unavailable",
                                   "message": "Could not record the research job. Check local storage."})

    def _execute(self, job: Job, run: Callable[[], dict]) -> None:
        token = _current.set(job)
        error = None
        result = None
        try:
            check_cancelled("preparing")
            result = run()
            stage = "completed"
            if job.kind == "study" and result.get("study_status") == "partially_completed":
                stage = "partially_completed"
            elif job.kind == "study" and result.get("study_status") == "no_valid_trials":
                stage = "failed"
                error = {"status": 422, "detail": {"code": "no_valid_trials",
                         "message": "No study input produced a qualifying out-of-sample evaluation."}}
        except JobCancelled:
            stage = "cancelled"
        except HTTPException as exc:
            stage = "failed"
            error = {"status": exc.status_code, "detail": exc.detail}
        except Exception:
            logging.getLogger(__name__).exception("Research job failed")
            stage = "failed"
            error = {"status": 500, "detail": "Research processing failed. Check the local server log."}
        finally:
            _current.reset(token)
        with job.guard:
            if job.cancel.is_set() and job.stage != "saving_results":
                stage, result, error = "cancelled", None, None
            if stage == "cancelled" and job.trial_in_progress:
                job.trials_cancelled += 1
            job.stage, job.finished, job.result, job.error = stage, monotonic(), result, error
            try:
                self._record(job)
            except (OSError, sqlite3.Error, ValueError):
                logging.getLogger(__name__).exception("Could not persist research job status")
                if stage in {"completed", "partially_completed"}:
                    job.stage, job.result = "failed", None
                    job.error = {"status": 503, "detail": {"code": "research_journal_unavailable",
                        "message": "Could not record completion. Check saved experiments or resume the study."}}

    def get(self, identity: str, *, cancel: bool = False) -> dict:
        with self._lock:
            job = self._jobs.get(self._aliases.get(identity, identity))
            if job is not None and job.finished is not None and monotonic() - job.finished >= 1800:
                del self._jobs[job.identity]
                job = None
        if job is None:
            if stored := self._stored(identity):
                return stored
            raise HTTPException(404, "Research job expired or was not found")
        if cancel:
            with job.guard:
                if job.finished is None and job.stage != "saving_results":
                    self._cancel(job)
                    if job.finished is not None:
                        self._record_cancellation(job)
        return {**job.snapshot(), "id": identity}

    @staticmethod
    def _cancel(job: Job) -> None:
        job.cancel.set()
        if job.future and job.future.cancel():
            job.stage, job.finished = "cancelled", monotonic()
        else:
            job.stage = "cancellation_requested"

    def _record_cancellation(self, job: Job) -> None:
        try:
            self._record(job)
        except (OSError, sqlite3.Error, ValueError):
            logging.getLogger(__name__).exception("Could not persist research cancellation")

    def active(self, kind: str | None = None) -> list[dict]:
        with self._lock:
            return [job.snapshot() for job in self._jobs.values()
                    if job.finished is None and job.kind != "compatibility" and (kind is None or job.kind == kind)]

    async def run_compatibility(self, run: Callable[[], dict], disconnected: Callable[[], Awaitable[bool]]) -> dict:
        """Serve a blocking API contract through the same bounded worker."""
        identity = uuid4().hex
        await run_in_threadpool(self.start, identity, "Compatibility request", run,
                                request_id=identity, kind="compatibility")
        with self._lock:
            job = self._jobs[identity]
        assert job.future is not None
        future = asyncio.wrap_future(job.future)

        def release() -> None:
            with self._lock:
                self._jobs.pop(identity, None)

        loop = asyncio.get_running_loop()

        def release_when_done(_future: Future[None]) -> None:
            if not loop.is_closed():
                loop.call_soon_threadsafe(release)

        try:
            while not future.done():
                if await disconnected():
                    raise HTTPException(499, "Research request disconnected")
                await asyncio.wait({future}, timeout=0.25)
            if future.cancelled() or job.stage == "cancelled":
                raise HTTPException(409, "Research request cancelled")
            if job.error is not None:
                raise HTTPException(job.error["status"], job.error["detail"])
            assert job.result is not None
            return job.result
        finally:
            with job.guard:
                if job.finished is None and job.stage != "saving_results":
                    self._cancel(job)
            job.future.add_done_callback(release_when_done)

    def close(self) -> None:
        cancelled: list[Job] = []
        with self._lock:
            for job in self._jobs.values():
                with job.guard:
                    if job.finished is None and job.stage != "saving_results":
                        self._cancel(job)
                        if job.finished is not None:
                            cancelled.append(job)
        for job in cancelled:
            self._record_cancellation(job)
        self._worker.shutdown(wait=True, cancel_futures=True)
