"""Bounded, process-local research work with cooperative cancellation."""
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import Event, Lock
from time import monotonic
from uuid import uuid4

from fastapi import HTTPException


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
    guard: Lock = field(default_factory=Lock)

    def snapshot(self) -> dict:
        with self.guard:
            return {
                "id": self.identity, "stage": self.stage, "label": self.label,
                "elapsed_seconds": round((self.finished or monotonic()) - self.created, 1),
                "result": self.result, "error": self.error, "trials_processed": self.trials_processed,
            }


_current: ContextVar[Job | None] = ContextVar("research_job", default=None)


def check_cancelled(stage: str | None = None) -> None:
    job = _current.get()
    if job is None:
        return
    with job.guard:
        if job.cancel.is_set():
            raise JobCancelled
        if stage:
            job.stage = stage


def record_trial() -> None:
    job = _current.get()
    if job:
        with job.guard:
            job.trials_processed = (job.trials_processed or 0) + 1


class ResearchJobs:
    def __init__(self) -> None:
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tradely-research")
        self._jobs: dict[str, Job] = {}
        self._lock = Lock()

    def start(self, key: str, label: str, run: Callable[[], dict]) -> dict:
        with self._lock:
            now = monotonic()
            self._jobs = {key: job for key, job in self._jobs.items()
                          if job.finished is None or now - job.finished < 1800}
            active = [job for job in self._jobs.values() if job.finished is None]
            duplicate = next((job for job in active if job.key == key and not job.cancel.is_set()), None)
            if duplicate:
                return duplicate.snapshot()
            if len(active) >= 4:
                raise HTTPException(429, "Research queue is full")
            if len(self._jobs) >= 128:
                oldest = next((key for key, job in self._jobs.items() if job.finished is not None), None)
                if oldest:
                    del self._jobs[oldest]
            job = Job(uuid4().hex, key, label)
            self._jobs[job.identity] = job
            self._worker.submit(self._execute, job, run)
            return job.snapshot()

    @staticmethod
    def _execute(job: Job, run: Callable[[], dict]) -> None:
        token = _current.set(job)
        error = None
        result = None
        try:
            check_cancelled("preparing")
            result = run()
            stage = "completed"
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
            job.stage, job.finished, job.result, job.error = stage, monotonic(), result, error

    def get(self, identity: str, *, cancel: bool = False) -> dict:
        with self._lock:
            job = self._jobs.get(identity)
            if job is not None and job.finished is not None and monotonic() - job.finished >= 1800:
                del self._jobs[identity]
                job = None
        if job is None:
            raise HTTPException(404, "Research job expired or was not found")
        if cancel:
            with job.guard:
                if job.finished is None and job.stage != "saving_results":
                    job.cancel.set()
        return job.snapshot()

    def close(self) -> None:
        with self._lock:
            for job in self._jobs.values():
                with job.guard:
                    if job.stage != "saving_results":
                        job.cancel.set()
        self._worker.shutdown(wait=True, cancel_futures=True)
