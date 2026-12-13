"""In-process background worker: an asyncio.Queue drained by N tasks; each run executes in a thread.

Single-instance by design (documented limitation). On startup, runs left 'queued' or 'running' are re-enqueued and
resume from their last finished step. A scheduler task creates runs for active workflows with a schedule trigger.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from sqlalchemy import select

from ..config import Settings
from ..db import session_factory
from ..models import Workflow, WorkflowRun
from . import engine

log = logging.getLogger("wfstudio.worker")


class Worker:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.queue: asyncio.Queue[int] | None = None
        self.tasks: list[asyncio.Task] = []
        self.processed = 0

    async def start(self) -> None:
        self.queue = asyncio.Queue()
        self.tasks = [asyncio.create_task(self._loop()) for _ in range(self.settings.worker_concurrency)]
        if self.settings.scheduler_enabled:
            self.tasks.append(asyncio.create_task(self._scheduler()))
        with session_factory()() as s:
            for rid in s.scalars(select(WorkflowRun.id).where(WorkflowRun.status.in_(("queued", "running")))):
                self.queue.put_nowait(rid)

    async def stop(self) -> None:
        for t in self.tasks:
            t.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks = []

    def enqueue(self, run_id: int) -> None:
        if self.queue is not None:
            self.queue.put_nowait(run_id)

    async def _loop(self) -> None:
        assert self.queue is not None
        while True:
            rid = await self.queue.get()
            try:
                await asyncio.to_thread(self._execute, rid)
            except Exception:  # noqa: BLE001 - a broken run must not kill the worker
                log.error("run_crashed", extra={"entity_type": "run"})
            finally:
                self.processed += 1
                self.queue.task_done()

    def _execute(self, rid: int) -> None:
        with session_factory()() as s:
            engine.execute_run(s, rid, self.settings)

    async def _scheduler(self) -> None:
        while True:
            await asyncio.sleep(self.settings.scheduler_tick_s)
            for rid in await asyncio.to_thread(schedule_tick):
                self.enqueue(rid)


def schedule_tick() -> list[int]:
    """Create a run for every active schedule-triggered workflow that is due. Returns the new run ids."""
    created = []
    with session_factory()() as s:
        now = engine.now()
        for wf in s.scalars(select(Workflow).where(Workflow.status == "active")):
            trig = next((n for n in wf.definition.get("nodes", []) if n.get("type") == "trigger"), None)
            cfg = (trig or {}).get("config") or {}
            if cfg.get("kind") != "schedule":
                continue
            interval = timedelta(minutes=int(cfg.get("interval_minutes") or 60))
            if wf.next_scheduled_at is None or wf.next_scheduled_at <= now:
                if wf.next_scheduled_at is not None:
                    run, _ = engine.create_run(s, wf, "schedule", {"scheduled_for": wf.next_scheduled_at.isoformat()}, None,
                                               idempotency_key=f"schedule-{wf.next_scheduled_at.isoformat()}")
                    created.append(run.id)
                wf.next_scheduled_at = now + interval
                s.commit()
    return created
