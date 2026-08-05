import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from atoms_api.core.errors import NotFoundError, VersionConflictError
from atoms_api.domain.models import (
    FileRecord,
    PatchRequest,
    ProjectResponse,
    ProjectSummary,
    SnapshotResponse,
)
from atoms_api.services.db import Database
from atoms_api.services.vfs import (
    DEFAULT_FILES,
    DEFAULT_TENANT_ID,
    apply_operations,
    content_hash,
    normalize_path,
    project_response,
)


class PostgresVFS:
    """Durable VFS with the same contract as InMemoryVFS.

    Patches take a row lock on the project instead of an in-process asyncio lock, so
    concurrent workers cannot interleave two versions of the same project.
    """

    def __init__(self, database: Database) -> None:
        self._database = database

    async def create_project(
        self, name: str, *, tenant_id: str = DEFAULT_TENANT_ID
    ) -> ProjectResponse:
        project_id = uuid4().hex
        files = dict(DEFAULT_FILES)
        pool = await self._database.pool()
        async with pool.acquire() as connection, connection.transaction():
            await connection.execute(
                "insert into atoms_projects (id, tenant_id, name, version) values ($1, $2, $3, 1)",
                project_id,
                tenant_id,
                name,
            )
            await self._write_files(connection, project_id, files)
            await self._insert_snapshot(
                connection,
                project_id=project_id,
                tenant_id=tenant_id,
                version=1,
                message="Initial project",
                files=files,
            )
        return project_response(
            project_id=project_id, tenant_id=tenant_id, name=name, version=1, files=files
        )

    async def list_projects(
        self, *, tenant_id: str = DEFAULT_TENANT_ID
    ) -> list[ProjectSummary]:
        pool = await self._database.pool()
        rows = await pool.fetch(
            """
            select p.id, p.tenant_id, p.name, p.version,
                   (select count(*) from atoms_project_files f where f.project_id = p.id) as file_count
            from atoms_projects p
            where p.tenant_id = $1
            order by p.created_at
            """,
            tenant_id,
        )
        return [
            ProjectSummary(
                id=row["id"],
                tenant_id=row["tenant_id"],
                name=row["name"],
                version=row["version"],
                file_count=row["file_count"],
            )
            for row in rows
        ]

    async def get_project(
        self, project_id: str, *, tenant_id: str = DEFAULT_TENANT_ID
    ) -> ProjectResponse:
        pool = await self._database.pool()
        async with pool.acquire() as connection:
            row = await self._owned_project(connection, project_id, tenant_id)
            files = await self._read_files(connection, project_id)
        return project_response(
            project_id=project_id,
            tenant_id=tenant_id,
            name=row["name"],
            version=row["version"],
            files=files,
        )

    async def get_file(
        self, project_id: str, path: str, *, tenant_id: str = DEFAULT_TENANT_ID
    ) -> FileRecord:
        safe_path = normalize_path(path)
        pool = await self._database.pool()
        async with pool.acquire() as connection:
            await self._owned_project(connection, project_id, tenant_id)
            content = await connection.fetchval(
                "select content from atoms_project_files where project_id = $1 and path = $2",
                project_id,
                safe_path,
            )
        if content is None:
            raise NotFoundError(f"File not found: {safe_path}")
        return FileRecord(path=safe_path, content=content, sha256=content_hash(content))

    async def apply_patch(
        self,
        project_id: str,
        patch: PatchRequest,
        *,
        tenant_id: str = DEFAULT_TENANT_ID,
    ) -> ProjectResponse:
        pool = await self._database.pool()
        async with pool.acquire() as connection, connection.transaction():
            row = await self._owned_project(connection, project_id, tenant_id, for_update=True)
            if patch.base_version != row["version"]:
                raise VersionConflictError(patch.base_version, row["version"])
            files = await self._read_files(connection, project_id)
            next_files = apply_operations(files, patch.operations)
            version = row["version"] + 1
            await self._write_files(connection, project_id, next_files, replace=True)
            await connection.execute(
                "update atoms_projects set version = $2, updated_at = now() where id = $1",
                project_id,
                version,
            )
            await self._insert_snapshot(
                connection,
                project_id=project_id,
                tenant_id=tenant_id,
                version=version,
                message=patch.message,
                files=next_files,
            )
        return project_response(
            project_id=project_id,
            tenant_id=tenant_id,
            name=row["name"],
            version=version,
            files=next_files,
        )

    async def list_snapshots(
        self, project_id: str, *, tenant_id: str = DEFAULT_TENANT_ID
    ) -> list[SnapshotResponse]:
        pool = await self._database.pool()
        async with pool.acquire() as connection:
            await self._owned_project(connection, project_id, tenant_id)
            rows = await connection.fetch(
                """
                select id, version, message, created_at
                from atoms_project_snapshots
                where project_id = $1
                order by version desc
                """,
                project_id,
            )
        return [
            SnapshotResponse(
                id=row["id"],
                version=row["version"],
                message=row["message"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    async def rollback(
        self,
        project_id: str,
        snapshot_id: str,
        *,
        tenant_id: str = DEFAULT_TENANT_ID,
    ) -> ProjectResponse:
        pool = await self._database.pool()
        async with pool.acquire() as connection, connection.transaction():
            row = await self._owned_project(connection, project_id, tenant_id, for_update=True)
            target = await connection.fetchrow(
                "select version, files from atoms_project_snapshots where id = $1 and project_id = $2",
                snapshot_id,
                project_id,
            )
            if target is None:
                raise NotFoundError(f"Snapshot not found: {snapshot_id}")
            files: dict[str, str] = json.loads(target["files"])
            version = row["version"] + 1
            await self._write_files(connection, project_id, files, replace=True)
            await connection.execute(
                "update atoms_projects set version = $2, updated_at = now() where id = $1",
                project_id,
                version,
            )
            await self._insert_snapshot(
                connection,
                project_id=project_id,
                tenant_id=tenant_id,
                version=version,
                message=f"Rollback to version {target['version']}",
                files=files,
            )
        return project_response(
            project_id=project_id,
            tenant_id=tenant_id,
            name=row["name"],
            version=version,
            files=files,
        )

    @staticmethod
    async def _owned_project(
        connection: Any, project_id: str, tenant_id: str, *, for_update: bool = False
    ) -> Any:
        query = "select tenant_id, name, version from atoms_projects where id = $1"
        if for_update:
            query += " for update"
        row = await connection.fetchrow(query, project_id)
        # A cross-tenant id must look identical to a missing one.
        if row is None or row["tenant_id"] != tenant_id:
            raise NotFoundError(f"Project not found: {project_id}")
        return row

    @staticmethod
    async def _read_files(connection: Any, project_id: str) -> dict[str, str]:
        rows = await connection.fetch(
            "select path, content from atoms_project_files where project_id = $1",
            project_id,
        )
        return {row["path"]: row["content"] for row in rows}

    @staticmethod
    async def _write_files(
        connection: Any, project_id: str, files: dict[str, str], *, replace: bool = False
    ) -> None:
        if replace:
            await connection.execute(
                "delete from atoms_project_files where project_id = $1", project_id
            )
        await connection.executemany(
            "insert into atoms_project_files (project_id, path, content) values ($1, $2, $3)",
            [(project_id, path, content) for path, content in files.items()],
        )

    @staticmethod
    async def _insert_snapshot(
        connection: Any,
        *,
        project_id: str,
        tenant_id: str,
        version: int,
        message: str,
        files: dict[str, str],
    ) -> None:
        await connection.execute(
            """
            insert into atoms_project_snapshots
              (id, project_id, tenant_id, version, message, files, created_at)
            values ($1, $2, $3, $4, $5, $6::jsonb, $7)
            """,
            uuid4().hex,
            project_id,
            tenant_id,
            version,
            message,
            json.dumps(files, ensure_ascii=False),
            datetime.now(UTC),
        )
