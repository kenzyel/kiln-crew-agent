import asyncio
import time
import uuid
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.database.base import utc_now_iso


@dataclass(frozen=True)
class ActiveJobInfo:
    job_id: str
    conversation_id: str | None
    model_name: str
    started_at: str
    elapsed_ms: int
    agent_id: str | None = None
    agent_name: str | None = None


@dataclass(frozen=True)
class QueuedJobInfo:
    job_id: str
    conversation_id: str | None
    model_name: str
    position: int
    agent_id: str | None = None
    agent_name: str | None = None


@dataclass(frozen=True)
class SchedulerSnapshot:
    max_local_concurrency: int
    active_job: ActiveJobInfo | None
    queued_jobs: list[QueuedJobInfo]


@dataclass
class SchedulerJob:
    job_id: str
    conversation_id: str | None
    message_id: str | None
    model_name: str
    runner: Callable[[asyncio.Event, Callable[[str, dict[str, Any]], None]], Awaitable[None]]
    agent_id: str | None = None
    agent_name: str | None = None
    agent_run_id: str | None = None
    on_started: Callable[[], None] | None = None
    on_cancelled_queued: Callable[[], None] | None = None
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    started_at_iso: str | None = None
    started_monotonic: float | None = None
    subscribers: list[asyncio.Queue[tuple[str, dict[str, Any]] | None]] = field(
        default_factory=list
    )
    history_events: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    finished: bool = False
    task: asyncio.Task[None] | None = None
    runner_task: asyncio.Task[None] | None = None

    def publish(self, event_name: str, payload: dict[str, Any]) -> None:
        item = (event_name, payload)
        self.history_events.append(item)
        for q in list(self.subscribers):
            q.put_nowait(item)

    def finish(self) -> None:
        self.finished = True
        for q in list(self.subscribers):
            q.put_nowait(None)

    def subscribe(self) -> asyncio.Queue[tuple[str, dict[str, Any]] | None]:
        q: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()
        for item in self.history_events:
            q.put_nowait(item)
        if self.finished:
            q.put_nowait(None)
        else:
            self.subscribers.append(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[tuple[str, dict[str, Any]] | None]) -> None:
        if q in self.subscribers:
            self.subscribers.remove(q)


class LocalInferenceScheduler:
    def __init__(self, max_concurrency: int = 1) -> None:
        self._max_concurrency = max(1, max_concurrency)
        self._active: dict[str, SchedulerJob] = {}
        self._queued: deque[SchedulerJob] = deque()
        self._jobs: dict[str, SchedulerJob] = {}
        self._condition = asyncio.Condition()

    def set_max_concurrency(self, value: int) -> None:
        self._max_concurrency = max(1, value)

    def enqueue(
        self,
        conversation_id: str | None,
        message_id: str | None,
        model_name: str,
        runner: Callable[[asyncio.Event, Callable[[str, dict[str, Any]], None]], Awaitable[None]],
        *,
        agent_id: str | None = None,
        agent_name: str | None = None,
        agent_run_id: str | None = None,
        on_started: Callable[[], None] | None = None,
        on_cancelled_queued: Callable[[], None] | None = None,
    ) -> SchedulerJob:
        job = SchedulerJob(
            job_id=str(uuid.uuid4()),
            conversation_id=conversation_id,
            message_id=message_id,
            model_name=model_name,
            runner=runner,
            agent_id=agent_id,
            agent_name=agent_name,
            agent_run_id=agent_run_id,
            on_started=on_started,
            on_cancelled_queued=on_cancelled_queued,
        )
        self._jobs[job.job_id] = job
        self._queued.append(job)
        position = len(self._active) + len(self._queued) - 1
        job.publish(
            "job_queued",
            {
                "job_id": job.job_id,
                "message_id": job.message_id,
                "position": position,
                "agent_id": job.agent_id,
                "agent_run_id": job.agent_run_id,
            },
        )
        job.task = asyncio.create_task(self._execute(job))
        return job

    def _cancel_before_start(self, job: SchedulerJob) -> None:
        if job.on_cancelled_queued is not None:
            job.on_cancelled_queued()
        job.publish("cancelled", {"message_id": job.message_id, "partial_content": ""})

    async def _execute(self, job: SchedulerJob) -> None:
        acquired = False
        try:
            async with self._condition:
                while not (
                    len(self._active) < self._max_concurrency
                    and len(self._queued) > 0
                    and self._queued[0].job_id == job.job_id
                ):
                    if job.cancel_event.is_set():
                        if job in self._queued:
                            self._queued.remove(job)
                        self._cancel_before_start(job)
                        return
                    await self._condition.wait()

                self._queued.popleft()
                if job.cancel_event.is_set():
                    self._cancel_before_start(job)
                    self._condition.notify_all()
                    return

                job.started_at_iso = utc_now_iso()
                job.started_monotonic = time.monotonic()
                self._active[job.job_id] = job
                acquired = True

            if job.on_started is not None:
                job.on_started()
            job.publish(
                "job_started",
                {
                    "job_id": job.job_id,
                    "message_id": job.message_id,
                    "model_name": job.model_name,
                    "agent_id": job.agent_id,
                    "agent_run_id": job.agent_run_id,
                },
            )
            job.runner_task = asyncio.create_task(job.runner(job.cancel_event, job.publish))
            try:
                await job.runner_task
            except asyncio.CancelledError:
                pass
        finally:
            if acquired:
                async with self._condition:
                    self._active.pop(job.job_id, None)
                    self._condition.notify_all()
            else:
                async with self._condition:
                    if job in self._queued:
                        self._queued.remove(job)
                    self._condition.notify_all()
            job.finish()
            self._jobs.pop(job.job_id, None)

    async def cancel(self, job_id: str) -> bool:
        job = self._jobs.get(job_id)
        if job is None:
            return False
        job.cancel_event.set()
        if job.runner_task is not None and not job.runner_task.done():
            job.runner_task.cancel()
        async with self._condition:
            self._condition.notify_all()
        return True

    async def cancel_queued_only(self, job_id: str) -> bool:
        async with self._condition:
            job = self._jobs.get(job_id)
            if job is None or job_id in self._active or job not in self._queued:
                return False
            job.cancel_event.set()
            self._condition.notify_all()
            return True

    def snapshot(self) -> SchedulerSnapshot:
        active_info: ActiveJobInfo | None = None
        if self._active:
            first = next(iter(self._active.values()))
            elapsed_ms = (
                int((time.monotonic() - first.started_monotonic) * 1000)
                if first.started_monotonic is not None
                else 0
            )
            active_info = ActiveJobInfo(
                job_id=first.job_id,
                conversation_id=first.conversation_id,
                model_name=first.model_name,
                started_at=first.started_at_iso or utc_now_iso(),
                elapsed_ms=elapsed_ms,
                agent_id=first.agent_id,
                agent_name=first.agent_name,
            )
        queued = [
            QueuedJobInfo(
                job_id=j.job_id,
                conversation_id=j.conversation_id,
                model_name=j.model_name,
                position=idx + 1,
                agent_id=j.agent_id,
                agent_name=j.agent_name,
            )
            for idx, j in enumerate(self._queued)
        ]
        return SchedulerSnapshot(
            max_local_concurrency=self._max_concurrency,
            active_job=active_info,
            queued_jobs=queued,
        )

    async def shutdown(self) -> None:
        for job in list(self._jobs.values()):
            job.cancel_event.set()
            if job.runner_task is not None and not job.runner_task.done():
                job.runner_task.cancel()
        async with self._condition:
            self._condition.notify_all()
        tasks = [j.task for j in list(self._jobs.values()) if j.task is not None]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
