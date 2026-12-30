"""Async task queue manager serving REST, WebSocket progress/logs, and FastMCP polling."""

from __future__ import annotations

import asyncio
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Literal
from uuid import uuid4

from backend.core.runner import kill_process_tree
from backend.models import utc_now_iso

TaskStatus = Literal["queued", "running", "completed", "failed", "cancelled"]


@dataclass
class TaskRecord:
    task_id: str
    workflow_id: str
    status: TaskStatus = "queued"
    progress: float = 0.0
    step: str = "Queued"
    created_at: str = field(default_factory=utc_now_iso)
    elapsed_sec: float = 0.0
    summary: dict[str, Any] = field(default_factory=dict)
    artifacts: dict[str, str] = field(default_factory=dict)
    error: str | None = None
    _cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)
    _active_pid: int | None = field(default=None, repr=False)

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "workflow_id": self.workflow_id,
            "status": self.status,
            "progress": round(self.progress, 1),
            "step": self.step,
            "created_at": self.created_at,
            "elapsed_sec": round(self.elapsed_sec, 3),
            "summary": self.summary,
            "artifacts": self.artifacts,
            "error": self.error,
        }


EventBroadcaster = Callable[[str, dict[str, Any]], Any]


class TaskManager:
    """Thread-backed async task manager with cancellation & WebSocket event hooks."""

    def __init__(self, broadcaster: EventBroadcaster | None = None) -> None:
        self._tasks: dict[str, TaskRecord] = {}
        self._futures: dict[str, asyncio.Task[None]] = {}
        self._broadcaster = broadcaster
        self._lock = threading.Lock()

    def set_broadcaster(self, broadcaster: EventBroadcaster) -> None:
        self._broadcaster = broadcaster

    def _emit(self, loop: asyncio.AbstractEventLoop | None, event: str, payload: dict[str, Any]) -> None:
        if self._broadcaster is None:
            return
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(lambda: asyncio.create_task(self._call_broadcaster(event, payload)))

    async def _call_broadcaster(self, event: str, payload: dict[str, Any]) -> None:
        if self._broadcaster is None:
            return
        res = self._broadcaster(event, payload)
        if asyncio.iscoroutine(res):
            await res

    def submit(
        self,
        workflow_id: str,
        fn: Callable[..., dict[str, Any]],
        *args: Any,
        on_complete: Callable[[TaskRecord], None] | None = None,
        **kwargs: Any,
    ) -> TaskRecord:
        task_id = f"task_{uuid4().hex[:10]}"
        rec = TaskRecord(task_id=task_id, workflow_id=workflow_id)
        with self._lock:
            self._tasks[task_id] = rec

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        def _worker() -> dict[str, Any]:
            t0 = time.perf_counter()
            rec.status = "running"
            rec.step = "Running"
            self._emit(loop, "task.progress", {"task_id": task_id, "progress": 5.0, "step": "Running"})

            def progress_cb(pct: float, step: str) -> None:
                rec.progress = float(pct)
                rec.step = step
                self._emit(loop, "task.progress", {"task_id": task_id, "progress": rec.progress, "step": step})

            def log_cb(stream: str, line: str) -> None:
                self._emit(loop, "task.log", {"task_id": task_id, "stream": stream, "line": line})

            def register_pid(pid: int | None) -> None:
                rec._active_pid = pid

            result = fn(
                *args,
                progress_cb=progress_cb,
                log_cb=log_cb,
                cancel_event=rec._cancel_event,
                register_pid=register_pid,
                **kwargs,
            )
            rec.elapsed_sec = time.perf_counter() - t0
            return result

        async def _runner() -> None:
            try:
                res = await asyncio.to_thread(_worker)
                if rec._cancel_event.is_set():
                    rec.status = "cancelled"
                    rec.step = "Cancelled"
                else:
                    rec.status = "completed"
                    rec.progress = 100.0
                    rec.step = "Completed"
                    rec.summary = res.get("summary", {})
                    rec.artifacts = res.get("artifacts", {})
                    if on_complete:
                        on_complete(rec)
                    self._emit(
                        loop,
                        "task.completed",
                        {
                            "task_id": task_id,
                            "workflow_id": workflow_id,
                            "summary": rec.summary,
                            "artifacts": rec.artifacts,
                        },
                    )
            except Exception as exc:
                rec.status = "cancelled" if rec._cancel_event.is_set() else "failed"
                rec.error = str(exc)
                rec.step = "Failed" if rec.status == "failed" else "Cancelled"
                self._emit(
                    loop,
                    "task.failed",
                    {"task_id": task_id, "code": "TASK_FAILED", "message": str(exc)},
                )

        if loop is not None:
            self._futures[task_id] = loop.create_task(_runner())
        else:
            # Synchronous fallback for unit tests outside an event loop
            try:
                res = _worker()
                rec.status = "completed"
                rec.progress = 100.0
                rec.step = "Completed"
                rec.summary = res.get("summary", {})
                rec.artifacts = res.get("artifacts", {})
                if on_complete:
                    on_complete(rec)
            except Exception as exc:
                rec.status = "failed"
                rec.error = str(exc)
                rec.step = "Failed"

        return rec

    def get(self, task_id: str) -> TaskRecord | None:
        with self._lock:
            return self._tasks.get(task_id)

    def list_all(self) -> list[dict[str, Any]]:
        with self._lock:
            return [t.to_public_dict() for t in self._tasks.values()]

    def cancel(self, task_id: str) -> bool:
        rec = self.get(task_id)
        if rec is None:
            return False
        rec._cancel_event.set()
        if rec._active_pid is not None:
            kill_process_tree(rec._active_pid)
        rec.status = "cancelled"
        rec.step = "Cancelled"
        return True

    async def wait_for(self, task_id: str, timeout: float = 180.0) -> TaskRecord:
        fut = self._futures.get(task_id)
        if fut is not None:
            await asyncio.wait_for(asyncio.shield(fut), timeout=timeout)
        rec = self.get(task_id)
        if rec is None:
            raise KeyError(task_id)
        return rec
