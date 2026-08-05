import json
from typing import Any

from atoms_api.domain.models import BuildResponse
from atoms_api.services.db import Database

_COLUMNS = (
    "id, tenant_id, project_id, project_version, status, command, exit_code, stdout, "
    "stderr, duration_ms, created_at"
)


def _to_response(row: Any) -> BuildResponse:
    record = dict(row)
    record["command"] = json.loads(record["command"])
    return BuildResponse(**record)


class PostgresBuildRepository:
    """Keeps build logs after a restart so a past failure stays debuggable."""

    def __init__(self, database: Database) -> None:
        self._database = database

    async def insert(self, build: BuildResponse) -> None:
        pool = await self._database.pool()
        await pool.execute(
            f"""
            insert into atoms_builds ({_COLUMNS})
            values ($1, $2, $3, $4, $5, $6::jsonb, $7, $8, $9, $10, $11)
            on conflict (id) do nothing
            """,
            build.id,
            build.tenant_id,
            build.project_id,
            build.project_version,
            build.status,
            json.dumps(build.command, ensure_ascii=False),
            build.exit_code,
            build.stdout,
            build.stderr,
            build.duration_ms,
            build.created_at,
        )

    async def list_for_tenant(self, tenant_id: str, limit: int) -> list[BuildResponse]:
        pool = await self._database.pool()
        rows = await pool.fetch(
            f"select {_COLUMNS} from atoms_builds where tenant_id = $1 "
            "order by created_at desc limit $2",
            tenant_id,
            limit,
        )
        return [_to_response(row) for row in rows]
