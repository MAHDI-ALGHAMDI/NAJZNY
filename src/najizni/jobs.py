"""Background jobs: long work runs in threads while the user keeps working.

* At most `max_parallel` jobs run at the same time; the rest wait in order.
* Some tasks have their own limit: only one transcription runs at a time,
  because two Whisper models would not fit in 16 GB of memory.
* Pause stops a job at its next checkpoint. Since every task saves its
  progress, Resume simply runs it again and it continues where it was.

The job manager knows nothing about the interface: it calls `on_change`
whenever something changes, and the app redraws.
"""

from __future__ import annotations

import itertools
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

WAITING, RUNNING, PAUSED, DONE, FAILED, STOPPED = (
    "waiting", "running", "paused", "done", "failed", "stopped")
FINISHED = (DONE, FAILED, STOPPED)
TASK_LIMITS = {"transcribe": 1}
log = logging.getLogger(__name__)


@dataclass
class Job:
    id: int
    title: str
    task: str  # "transcribe", "summarize", "chat", "exam"
    item_id: str
    run: Callable[[Job], Any] = field(repr=False)
    state: str = WAITING
    done: float = 0.0
    total: float = 0.0
    started: float | None = None
    error: str = ""
    result: Any = field(default=None, repr=False)
    _stop: str | None = field(default=None, repr=False)  # PAUSED or STOPPED when asked

    # --- used by the task while it runs ---

    def progress(self, done: float, total: float) -> None:
        self.done, self.total = done, total
        if self._manager:
            self._manager._changed()

    def should_stop(self) -> bool:
        return self._stop is not None

    # --- read by the interface ---

    @property
    def fraction(self) -> float:
        return 0.0 if self.total <= 0 else min(1.0, self.done / self.total)

    def eta_seconds(self, now: float | None = None) -> float | None:
        """Time left, once there is enough progress to guess it."""
        if self.state != RUNNING or self.started is None:
            return None
        frac = self.fraction
        elapsed = (now or time.monotonic()) - self.started
        if frac <= 0.02 or frac >= 1 or elapsed < 5:
            return None
        return elapsed / frac - elapsed

    _manager: JobManager | None = field(default=None, repr=False)


class JobManager:
    def __init__(self, max_parallel: int = 2, on_change: Callable[[], None] | None = None,
                 on_done: Callable[[Job], None] | None = None):
        self.max_parallel = max_parallel
        self.on_change = on_change
        self.on_done = on_done  # called after a job finishes well (for the automatic workflow)
        self._jobs: list[Job] = []
        self._ids = itertools.count(1)
        self._lock = threading.RLock()
        self._threads: dict[int, threading.Thread] = {}

    # ----- reading -----

    @property
    def jobs(self) -> list[Job]:
        with self._lock:
            return list(self._jobs)

    def active(self, task: str | None = None) -> list[Job]:
        """Running and waiting jobs, optionally of one task."""
        return [j for j in self.jobs if j.state in (RUNNING, WAITING)
                and (task is None or j.task == task)]

    def overall_progress(self) -> float | None:
        """Average progress of the running jobs, or None when nothing runs (for the logo ring)."""
        running = [j for j in self.jobs if j.state == RUNNING]
        if not running:
            return None
        return sum(j.fraction for j in running) / len(running)

    # ----- changing -----

    def submit(self, title: str, task: str, item_id: str, run: Callable[[Job], Any]) -> Job:
        """Queue a job. If the same task is already queued or running for this file,
        that job is returned instead of starting a second copy."""
        with self._lock:
            for j in self._jobs:
                if j.item_id == item_id and j.task == task and j.state in (RUNNING, WAITING):
                    return j
            job = Job(next(self._ids), title, task, item_id, run)
            job._manager = self
            self._jobs.append(job)
        self._schedule()
        return job

    def pause(self, job_id: int) -> None:
        self._halt(job_id, PAUSED)

    def stop(self, job_id: int) -> None:
        self._halt(job_id, STOPPED)

    def resume(self, job_id: int) -> None:
        with self._lock:
            job = self._get(job_id)
            if job.state not in (PAUSED, STOPPED, FAILED):
                return
            job.state, job._stop, job.error = WAITING, None, ""
        self._schedule()

    def remove(self, job_id: int) -> None:
        """Take a finished or paused job off the list."""
        with self._lock:
            job = self._get(job_id)
            if job.state in (RUNNING, WAITING):
                return
            self._jobs.remove(job)
        self._changed()

    def clear_finished(self) -> None:
        with self._lock:
            self._jobs = [j for j in self._jobs if j.state not in FINISHED]
        self._changed()

    def set_max_parallel(self, n: int) -> None:
        self.max_parallel = max(1, n)
        self._schedule()

    def wait(self, timeout: float = 10.0) -> None:
        """Block until no job is running or waiting (for tests and shutdown)."""
        end = time.monotonic() + timeout
        while (self.active() or self._threads) and time.monotonic() < end:
            time.sleep(0.01)

    # ----- inside -----

    def _get(self, job_id: int) -> Job:
        return next(j for j in self._jobs if j.id == job_id)

    def _halt(self, job_id: int, how: str) -> None:
        with self._lock:
            job = self._get(job_id)
            if job.state == WAITING:
                job.state = how
            elif job.state == RUNNING:
                job._stop = how  # the task stops at its next checkpoint
            else:
                return
        self._changed()

    def _changed(self) -> None:
        if self.on_change:
            try:
                self.on_change()
            except Exception:
                log.exception("Redrawing after a job change failed")

    def _schedule(self) -> None:
        with self._lock:
            running = [j for j in self._jobs if j.state == RUNNING]
            for job in self._jobs:
                if len(running) >= self.max_parallel:
                    break
                if job.state != WAITING:
                    continue
                limit = TASK_LIMITS.get(job.task)
                if limit is not None and sum(j.task == job.task for j in running) >= limit:
                    continue
                job.state, job.started, job.done = RUNNING, time.monotonic(), 0.0
                running.append(job)
                t = threading.Thread(target=self._run, args=(job,), daemon=True,
                                     name=f"job-{job.id}-{job.task}")
                self._threads[job.id] = t
                t.start()
        self._changed()

    def _run(self, job: Job) -> None:
        try:
            result = job.run(job)
            with self._lock:
                if job._stop:
                    job.state = job._stop
                elif result is None and job.should_stop():
                    job.state = STOPPED
                else:
                    job.state, job.result = DONE, result
        except Exception as exc:
            log.exception("Job %s (%s) failed", job.id, job.task)
            with self._lock:
                job.state, job.error = FAILED, str(exc) or exc.__class__.__name__
        finally:
            with self._lock:
                job._stop = None
        if job.state == DONE and self.on_done:
            try:
                self.on_done(job)  # may queue the next step for this file
            except Exception:
                log.exception("Queuing the next step after job %s failed", job.id)
        # Only now is the job's work over: `wait()` watches this, so it never
        # returns between "done" and the next step being queued.
        with self._lock:
            self._threads.pop(job.id, None)
        self._schedule()
