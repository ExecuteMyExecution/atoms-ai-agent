import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from atoms_runner.executor import Executor
from atoms_runner.models import RunJobResponse, RunRequest, RunResponse

logger = logging.getLogger(__name__)
TERMINAL_STATUSES = {"succeeded", "failed", "timed_out", "cancelled"}


@dataclass
class JobRecord:
    id: str
    request: RunRequest
    status: str
    result: RunResponse | None
    error: str | None
    created_at: datetime
    updated_at: datetime
    task: asyncio.Task[None] | None = None


class RunnerJobManager:
    def __init__(self, executor: Executor) -> None:
        self._executor = executor
        self._jobs: dict[str, JobRecord] = {}
        self._lock = asyncio.Lock()

    async def submit(self, payload: RunRequest) -> RunJobResponse:
        now = datetime.now(UTC)
        record = JobRecord(
            id=uuid4().hex,
            request=payload.model_copy(deep=True),
            status="queued",
            result=None,
            error=None,
            created_at=now,
            updated_at=now,
        )
        async with self._lock:
            self._jobs[record.id] = record
            record.task = asyncio.create_task(self._execute(record.id))
        return self._response(record)

    async def get(self, job_id: str) -> RunJobResponse:
        async with self._lock:
            record = self._jobs.get(job_id)
            if record is None:
                raise KeyError(job_id)
            return self._response(record)

    async def cancel(self, job_id: str) -> RunJobResponse:
        async with self._lock:
            record = self._jobs.get(job_id)
            if record is None:
                raise KeyError(job_id)
            task = record.task
            if record.status in TERMINAL_STATUSES or task is None:
                return self._response(record)
            task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        async with self._lock:
            record = self._jobs[job_id]
            if record.status not in TERMINAL_STATUSES:
                record.status = "cancelled"
                record.error = "Execution cancelled"
                record.updated_at = datetime.now(UTC)
        return await self.get(job_id)

    async def close(self) -> None:
        async with self._lock:
            tasks = [
                record.task
                for record in self._jobs.values()
                if record.task is not None and not record.task.done()
            ]
            for task in tasks:
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _execute(self, job_id: str) -> None:
        await self._update(job_id, status="running")
        try:
            async with self._lock:
                payload = self._jobs[job_id].request.model_copy(deep=True)
            result = await self._executor.run(payload)
            await self._update(job_id, status=result.status, result=result)
        except asyncio.CancelledError:
            await self._update(job_id, status="cancelled", error="Execution cancelled")
        except Exception:
            logger.exception("Sandbox job failed", extra={"job_id": job_id})
            await self._update(job_id, status="failed", error="Sandbox execution failed")

    async def _update(
        self,
        job_id: str,
        *,
        status: str,
        result: RunResponse | None = None,
        error: str | None = None,
    ) -> None:
        async with self._lock:
            record = self._jobs[job_id]
            record.status = status
            record.result = result
            record.error = error
            record.updated_at = datetime.now(UTC)

    @staticmethod
    def _response(record: JobRecord) -> RunJobResponse:
        return RunJobResponse(
            id=record.id,
            status=record.status,
            result=record.result.model_copy(deep=True) if record.result else None,
            error=record.error,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )
