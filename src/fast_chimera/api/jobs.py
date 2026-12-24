from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class Job:
    id: str
    kind: str
    status: str = "queued"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    started_at: str | None = None
    finished_at: str | None = None
    result: dict[str, Any] | None = None
    error: str | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    condition: asyncio.Condition = field(default_factory=asyncio.Condition, repr=False)

    async def emit(self, event: str, **data: Any) -> None:
        self.emit_nowait(event, **data)
        async with self.condition:
            self.condition.notify_all()

    def emit_nowait(self, event: str, **data: Any) -> None:
        self.events.append({"event": event, "timestamp": datetime.now(timezone.utc).isoformat(), **data})
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._notify())
        except RuntimeError:
            pass

    async def _notify(self) -> None:
        async with self.condition:
            self.condition.notify_all()

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id, "kind": self.kind, "status": self.status,
            "created_at": self.created_at, "started_at": self.started_at,
            "finished_at": self.finished_at, "result": self.result, "error": self.error,
        }


class JobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}

    def create(self, kind: str) -> Job:
        job = Job(id=uuid.uuid4().hex, kind=kind)
        self._jobs[job.id] = job
        return job

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)


class JobReporter:
    def __init__(self, job: Job) -> None:
        self.job = job

    def phase_started(self, index, total, phase) -> None:
        self._send("phase_started", index=index, total=total, phase=phase.outline.name)

    def phase_planned(self, phase, batches) -> None:
        self._send("phase_planned", phase=phase.outline.name, batches=len(batches), files=len(phase.files))

    def file_started(self, spec) -> None:
        self._send("file_started", path=spec.path)

    def file_done(self, spec) -> None:
        self._send("file_done", path=spec.path)

    def file_skipped(self, spec, reason) -> None:
        self._send("file_skipped", path=spec.path, reason=reason)

    def check(self, label, ok, detail="") -> None:
        self._send("check", label=label, ok=ok, detail=detail)

    def warning(self, message) -> None:
        self._send("warning", message=message)

    def info(self, message) -> None:
        self._send("info", message=message)

    def close(self) -> None:
        self._send("reporter_closed")

    def _send(self, event: str, **data: Any) -> None:
        # Engine reporter callbacks are synchronous; queue the event for async subscribers.
        self.job.emit_nowait(event, **data)
