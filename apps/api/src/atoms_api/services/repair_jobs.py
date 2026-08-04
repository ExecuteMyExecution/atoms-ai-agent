import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from atoms_api.core.errors import AtomsError, NotFoundError
from atoms_api.domain.models import BuildRepairJobResponse, BuildRepairRunResponse
from atoms_api.services.event_bus import EventPublisher
from atoms_api.services.repair import BuildRepairService

logger = logging.getLogger(__name__)
TERMINAL_STATUSES = {"cancelled", "succeeded", "exhausted", "blocked", "failed"}


@dataclass
class RepairJobRecord:
    id: str
    tenant_id: str
    project_id: str
    expected_version: int
    command: list[str]
    timeout_seconds: int
    max_attempts: int
    status: str
    run: BuildRepairRunResponse | None
    error: str | None
    created_at: datetime
    updated_at: datetime
    task: asyncio.Task[None] | None = None


class BuildRepairJobManager:
    def __init__(
        self,
        *,
        repairs: BuildRepairService,
        publisher: EventPublisher,
    ) -> None:
        self._repairs = repairs
        self._publisher = publisher
        self._jobs: dict[str, RepairJobRecord] = {}
        self._lock = asyncio.Lock()

    async def submit(
        self,
        *,
        tenant_id: str,
        project_id: str,
        expected_version: int,
        command: list[str],
        timeout_seconds: int,
        max_attempts: int,
    ) -> BuildRepairJobResponse:
        now = datetime.now(UTC)
        record = RepairJobRecord(
            id=uuid4().hex,
            tenant_id=tenant_id,
            project_id=project_id,
            expected_version=expected_version,
            command=list(command),
            timeout_seconds=timeout_seconds,
            max_attempts=max_attempts,
            status="queued",
            run=None,
            error=None,
            created_at=now,
            updated_at=now,
        )
        async with self._lock:
            self._jobs[record.id] = record
            record.task = asyncio.create_task(self._execute(record.id))
        return self._response(record)

    async def get(self, job_id: str, *, tenant_id: str) -> BuildRepairJobResponse:
        async with self._lock:
            record = self._jobs.get(job_id)
            if record is None or record.tenant_id != tenant_id:
                raise NotFoundError("Build repair job not found")
            return self._response(record)

    async def list(self, *, tenant_id: str) -> list[BuildRepairJobResponse]:
        async with self._lock:
            return [
                self._response(record)
                for record in reversed(list(self._jobs.values()))
                if record.tenant_id == tenant_id
            ]

    async def cancel(self, job_id: str, *, tenant_id: str) -> BuildRepairJobResponse:
        async with self._lock:
            record = self._jobs.get(job_id)
            if record is None or record.tenant_id != tenant_id:
                raise NotFoundError("Build repair job not found")
            task = record.task
            if record.status in TERMINAL_STATUSES or task is None:
                return self._response(record)
            record.status = "cancelling"
            record.updated_at = datetime.now(UTC)
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        publish_cancelled = False
        async with self._lock:
            record = self._jobs[job_id]
            if record.status not in TERMINAL_STATUSES:
                record.status = "cancelled"
                record.error = "Repair cancelled"
                record.updated_at = datetime.now(UTC)
                publish_cancelled = True
        if publish_cancelled:
            await self._publish_cancelled(job_id)
        return await self.get(job_id, tenant_id=tenant_id)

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
                record = self._jobs[job_id]
                arguments = {
                    "tenant_id": record.tenant_id,
                    "project_id": record.project_id,
                    "expected_version": record.expected_version,
                    "command": list(record.command),
                    "timeout_seconds": record.timeout_seconds,
                    "max_attempts": record.max_attempts,
                }
            run = await self._repairs.repair(**arguments)
            await self._update(job_id, status=run.status, run=run)
        except asyncio.CancelledError:
            await self._update(job_id, status="cancelled", error="Repair cancelled")
            await self._publish_cancelled(job_id)
        except AtomsError as error:
            await self._update(job_id, status="failed", error=error.message)
        except Exception:
            logger.exception("Build repair job failed", extra={"job_id": job_id})
            await self._update(job_id, status="failed", error="Build repair failed")

    async def _publish_cancelled(self, job_id: str) -> None:
        async with self._lock:
            record = self._jobs[job_id]
            tenant_id = record.tenant_id
            project_id = record.project_id
        await self._publisher.publish(
            tenant_id=tenant_id,
            project_id=project_id,
            run_id=job_id,
            event="build.repair.cancelled",
            data={"job_id": job_id},
        )

    async def _update(
        self,
        job_id: str,
        *,
        status: str,
        run: BuildRepairRunResponse | None = None,
        error: str | None = None,
    ) -> None:
        async with self._lock:
            record = self._jobs[job_id]
            record.status = status
            record.run = run.model_copy(deep=True) if run else None
            record.error = error
            record.updated_at = datetime.now(UTC)

    @staticmethod
    def _response(record: RepairJobRecord) -> BuildRepairJobResponse:
        return BuildRepairJobResponse(
            id=record.id,
            tenant_id=record.tenant_id,
            project_id=record.project_id,
            status=record.status,
            run=record.run.model_copy(deep=True) if record.run else None,
            error=record.error,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )
