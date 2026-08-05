import asyncio
from datetime import UTC, datetime
from typing import Protocol
from uuid import uuid4

from atoms_api.core.errors import VersionConflictError
from atoms_api.domain.models import BuildResponse
from atoms_api.services.runner import RunnerClient
from atoms_api.services.vfs import InMemoryVFS


class BuildRepository(Protocol):
    async def insert(self, build: BuildResponse) -> None: ...

    async def list_for_tenant(self, tenant_id: str, limit: int) -> list[BuildResponse]: ...


class InMemoryBuildRepository:
    def __init__(self, *, max_records: int = 500) -> None:
        self._builds: list[BuildResponse] = []
        self._max_records = max_records
        self._lock = asyncio.Lock()

    async def insert(self, build: BuildResponse) -> None:
        async with self._lock:
            self._builds.append(build)
            # Development mode keeps only recent history instead of growing forever.
            del self._builds[: max(0, len(self._builds) - self._max_records)]

    async def list_for_tenant(self, tenant_id: str, limit: int) -> list[BuildResponse]:
        async with self._lock:
            matching = [item for item in reversed(self._builds) if item.tenant_id == tenant_id]
            return [item.model_copy(deep=True) for item in matching[:limit]]


class BuildService:
    def __init__(
        self,
        *,
        vfs: InMemoryVFS,
        runner: RunnerClient,
        repository: BuildRepository | None = None,
        page_size: int = 200,
    ) -> None:
        self._vfs = vfs
        self._runner = runner
        self._repository = repository or InMemoryBuildRepository()
        self._page_size = page_size

    async def build(
        self,
        *,
        tenant_id: str,
        project_id: str,
        expected_version: int,
        command: list[str],
        timeout_seconds: int,
    ) -> BuildResponse:
        project = await self._vfs.get_project(project_id, tenant_id=tenant_id)
        if project.version != expected_version:
            raise VersionConflictError(expected_version, project.version)
        execution = await self._runner.run(
            files=project.files,
            command=command,
            timeout_seconds=timeout_seconds,
        )
        build = BuildResponse(
            id=uuid4().hex,
            tenant_id=tenant_id,
            project_id=project.id,
            project_version=project.version,
            status=execution.status,
            command=list(command),
            exit_code=execution.exit_code,
            stdout=execution.stdout,
            stderr=execution.stderr,
            duration_ms=execution.duration_ms,
            created_at=datetime.now(UTC),
        )
        await self._repository.insert(build)
        return build.model_copy(deep=True)

    async def list_builds(self, tenant_id: str) -> list[BuildResponse]:
        return await self._repository.list_for_tenant(tenant_id, self._page_size)
