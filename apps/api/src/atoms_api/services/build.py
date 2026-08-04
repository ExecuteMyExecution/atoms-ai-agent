import asyncio
from datetime import UTC, datetime
from uuid import uuid4

from atoms_api.core.errors import VersionConflictError
from atoms_api.domain.models import BuildResponse
from atoms_api.services.runner import RunnerClient
from atoms_api.services.vfs import InMemoryVFS


class BuildService:
    def __init__(self, *, vfs: InMemoryVFS, runner: RunnerClient) -> None:
        self._vfs = vfs
        self._runner = runner
        self._builds: list[BuildResponse] = []
        self._lock = asyncio.Lock()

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
        async with self._lock:
            self._builds.append(build)
        return build.model_copy(deep=True)

    async def list_builds(self, tenant_id: str) -> list[BuildResponse]:
        async with self._lock:
            return [
                item.model_copy(deep=True)
                for item in reversed(self._builds)
                if item.tenant_id == tenant_id
            ]
