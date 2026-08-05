"""
Bounded async job queue with backpressure.

Same core idea as the ingest queue in Pulse: cap in-flight work, reject or
queue past that cap instead of letting memory grow unbounded, and measure
queue wait time separately from processing time so you can tell whether
you're slow because of the model or slow because of your own scheduling.
"""

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Awaitable, Optional


class JobStatus(str, Enum):
    QUEUED = "queued"
    GENERATING = "generating"
    DONE = "done"
    FAILED = "failed"
    REJECTED = "rejected"


@dataclass
class Job:
    id: str
    prompt: str
    status: JobStatus = JobStatus.QUEUED
    created_at: float = field(default_factory=time.monotonic)
    queue_wait_ms: Optional[float] = None
    generation_ms: Optional[float] = None
    total_ms: Optional[float] = None
    result_url: Optional[str] = None
    error: Optional[str] = None


class BoundedGenerationQueue:
    """
    Caps concurrent in-flight generation requests. Extra requests wait in
    an asyncio.Queue up to max_queue_depth; beyond that, jobs are rejected
    immediately (status=REJECTED) rather than piling up unbounded.
    """

    def __init__(
        self,
        max_concurrent: int = 4,
        max_queue_depth: int = 50,
    ):
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._max_queue_depth = max_queue_depth
        self._in_flight = 0
        self._queued = 0
        self._lock = asyncio.Lock()
        self.jobs: dict[str, Job] = {}

    async def submit(
        self,
        prompt: str,
        worker: Callable[[Job], Awaitable[None]],
        on_update: Callable[[Job], Awaitable[None]],
    ) -> Job:
        job = Job(id=str(uuid.uuid4()), prompt=prompt)
        self.jobs[job.id] = job

        async with self._lock:
            if self._queued >= self._max_queue_depth:
                job.status = JobStatus.REJECTED
                job.error = "queue at capacity, try again shortly"
                await on_update(job)
                return job
            self._queued += 1

        await on_update(job)  # tell the client it's queued

        asyncio.create_task(self._run(job, worker, on_update))
        return job

    async def _run(self, job: Job, worker, on_update) -> None:
        submit_time = job.created_at
        async with self._semaphore:
            async with self._lock:
                self._queued -= 1
                self._in_flight += 1

            job.queue_wait_ms = (time.monotonic() - submit_time) * 1000
            job.status = JobStatus.GENERATING
            await on_update(job)

            gen_start = time.monotonic()
            try:
                await worker(job)
                job.status = JobStatus.DONE
            except Exception as e:
                job.status = JobStatus.FAILED
                job.error = str(e)
            finally:
                job.generation_ms = (time.monotonic() - gen_start) * 1000
                job.total_ms = (time.monotonic() - submit_time) * 1000
                async with self._lock:
                    self._in_flight -= 1
                await on_update(job)

    def stats(self) -> dict:
        return {
            "in_flight": self._in_flight,
            "queued": self._queued,
            "total_jobs_seen": len(self.jobs),
        }
