from atoms_api.domain.models import UsageRecordResponse
from atoms_api.services.db import Database

_COLUMNS = (
    "id, tenant_id, project_id, provider, model, operation, input_tokens, output_tokens, "
    "total_tokens, estimated, created_at"
)


class PostgresUsageRepository:
    """Durable metering, so a restart cannot reset a tenant's monthly quota."""

    def __init__(self, database: Database) -> None:
        self._database = database

    async def insert(self, record: UsageRecordResponse) -> None:
        pool = await self._database.pool()
        await pool.execute(
            f"""
            insert into atoms_token_usage ({_COLUMNS})
            values ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
            on conflict (id) do nothing
            """,
            record.id,
            record.tenant_id,
            record.project_id,
            record.provider,
            record.model,
            record.operation,
            record.input_tokens,
            record.output_tokens,
            record.total_tokens,
            record.estimated,
            record.created_at,
        )

    async def month_totals(self, tenant_id: str, period: str) -> tuple[int, int]:
        pool = await self._database.pool()
        row = await pool.fetchrow(
            """
            select coalesce(sum(input_tokens), 0) as input_tokens,
                   coalesce(sum(output_tokens), 0) as output_tokens
            from atoms_token_usage
            where tenant_id = $1 and to_char(created_at at time zone 'UTC', 'YYYY-MM') = $2
            """,
            tenant_id,
            period,
        )
        return int(row["input_tokens"]), int(row["output_tokens"])

    async def recent(self, tenant_id: str, limit: int) -> list[UsageRecordResponse]:
        pool = await self._database.pool()
        rows = await pool.fetch(
            f"select {_COLUMNS} from atoms_token_usage where tenant_id = $1 "
            "order by created_at desc limit $2",
            tenant_id,
            limit,
        )
        return [UsageRecordResponse(**dict(row)) for row in rows]
