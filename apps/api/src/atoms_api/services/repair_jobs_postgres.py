from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from atoms_api.domain.models import BuildRepairJobResponse, BuildRepairRunResponse
from atoms_api.services.db import Database

if TYPE_CHECKING:
    from atoms_api.services.repair_jobs import RepairJobRecord

_COLUMNS = (
    "id, tenant_id, project_id, expected_version, command, timeout_seconds, max_attempts, "
    "status, run, error, created_at, updated_at"
)
INTERRUPTED_STATUS = "failed"
INTERRUPTED_ERROR = "Interrupted by an API restart; submit the repair again"


def _to_response(row: Any) -> BuildRepairJobResponse:
    record = dict(row)
    run = record["run"]
    return BuildRepairJobResponse(
        id=record["id"],
        tenant_id=record["tenant_id"],
        project_id=record["project_id"],
        status=record["status"],
        run=BuildRepairRunResponse.model_validate(json.loads(run)) if run else None,
        error=record["error"],
        created_at=record["created_at"],
        updated_at=record["updated_at"],
    )


class PostgresRepairJobRepository:
    """Durable job history plus honest recovery after a restart."""

    def __init__(self, database: Database) -> None:
        self._database = database

    async def upsert(self, record: RepairJobRecord) -> None:
        pool = await self._database.pool()
        await pool.execute(
            f"""
            insert into atoms_repair_jobs ({_COLUMNS})
            values ($1, $2, $3, $4, $5::jsonb, $6, $7, $8, $9::jsonb, $10, $11, $12)
            on conflict (id) do update set
              status = excluded.status,
              run = excluded.run,
              error = excluded.error,
              updated_at = excluded.updated_at
            """,
            record.id,
            record.tenant_id,
            record.project_id,
            record.expected_version,
            json.dumps(record.command, ensure_ascii=False),
            record.timeout_seconds,
            record.max_attempts,
            record.status,
            json.dumps(record.run.model_dump(mode="json"), ensure_ascii=False)
            if record.run
            else None,
            record.error,
            record.created_at,
            record.updated_at,
        )

    async def get(self, job_id: str, tenant_id: str) -> BuildRepairJobResponse | None:
        pool = await self._database.pool()
        row = await pool.fetchrow(
            f"select {_COLUMNS} from atoms_repair_jobs where id = $1 and tenant_id = $2",
            job_id,
            tenant_id,
        )
        return _to_response(row) if row else None

    async def list_for_tenant(
        self, tenant_id: str, limit: int
    ) -> list[BuildRepairJobResponse]:
        pool = await self._database.pool()
        rows = await pool.fetch(
            f"select {_COLUMNS} from atoms_repair_jobs where tenant_id = $1 "
            "order by created_at desc limit $2",
            tenant_id,
            limit,
        )
        return [_to_response(row) for row in rows]

    async def recover_interrupted(self) -> int:
        """Close out jobs whose asyncio task died with the previous process.

        A repair cannot be resumed mid-flight, so leaving it `queued`/`running` would make
        the UI poll forever. The row is failed with an explicit reason instead.
        """
        pool = await self._database.pool()
        rows = await pool.fetch(
            """
            update atoms_repair_jobs set status = $1, error = $2, updated_at = $3
            where status in ('queued', 'running', 'cancelling')
            returning id
            """,
            INTERRUPTED_STATUS,
            INTERRUPTED_ERROR,
            datetime.now(UTC),
        )
        return len(rows)
