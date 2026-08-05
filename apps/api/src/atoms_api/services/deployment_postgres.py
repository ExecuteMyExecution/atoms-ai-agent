from atoms_api.core.errors import NotFoundError
from atoms_api.domain.models import DeploymentResponse
from atoms_api.services.db import Database

_COLUMNS = (
    "slug, id, tenant_id, project_id, project_version, status, artifact_durable, "
    "domain, url, artifact_key, created_at"
)


def _to_response(row: object) -> DeploymentResponse:
    record = dict(row)  # type: ignore[call-overload]
    record.pop("slug", None)
    return DeploymentResponse(**record)


class PostgresDeploymentRepository:
    """Durable slug index, so published sites survive an API restart."""

    def __init__(self, database: Database) -> None:
        self._database = database

    async def save(self, slug: str, deployment: DeploymentResponse) -> None:
        pool = await self._database.pool()
        await pool.execute(
            f"""
            insert into atoms_deployments ({_COLUMNS})
            values ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
            on conflict (slug) do update set
              status = excluded.status,
              artifact_durable = excluded.artifact_durable,
              artifact_key = excluded.artifact_key,
              created_at = excluded.created_at
            """,
            slug,
            deployment.id,
            deployment.tenant_id,
            deployment.project_id,
            deployment.project_version,
            deployment.status,
            deployment.artifact_durable,
            deployment.domain,
            deployment.url,
            deployment.artifact_key,
            deployment.created_at,
        )

    async def list_for_tenant(self, tenant_id: str) -> list[DeploymentResponse]:
        pool = await self._database.pool()
        rows = await pool.fetch(
            f"select {_COLUMNS} from atoms_deployments where tenant_id = $1 "
            "order by created_at desc",
            tenant_id,
        )
        return [_to_response(row) for row in rows]

    async def get_by_slug(self, slug: str) -> DeploymentResponse:
        pool = await self._database.pool()
        row = await pool.fetchrow(
            f"select {_COLUMNS} from atoms_deployments where slug = $1", slug
        )
        if row is None:
            raise NotFoundError("Deployment not found")
        return _to_response(row)
