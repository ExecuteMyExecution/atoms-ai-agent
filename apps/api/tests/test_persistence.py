import os
from datetime import UTC, datetime

import pytest

from atoms_api.core.errors import NotFoundError, QuotaExceededError, VersionConflictError
from atoms_api.domain.models import (
    AgentRole,
    AgentTaskResponse,
    BuildResponse,
    ConversationMessageRecord,
    PatchRequest,
    TaskStatus,
)
from atoms_api.services.build_postgres import PostgresBuildRepository
from atoms_api.services.conversations_postgres import PostgresConversationStore
from atoms_api.services.db import Database
from atoms_api.services.deployment import (
    InMemoryArtifactStore,
    StaticDeploymentService,
)
from atoms_api.services.deployment_postgres import PostgresDeploymentRepository
from atoms_api.services.repair_jobs import RepairJobRecord
from atoms_api.services.repair_jobs_postgres import PostgresRepairJobRepository
from atoms_api.services.shared_context_postgres import PostgresSharedContextStore
from atoms_api.services.usage import UsageMeter
from atoms_api.services.usage_postgres import PostgresUsageRepository
from atoms_api.services.vfs_postgres import PostgresVFS

DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL", "postgresql+asyncpg://atoms:atoms@localhost:5432/atoms"
)


async def _database() -> Database:
    database = Database(DATABASE_URL, max_size=2)
    try:
        await database.migrate()
    except Exception as error:  # noqa: BLE001 - the suite must pass without a database
        await database.close()
        pytest.skip(f"PostgreSQL is not reachable at {DATABASE_URL}: {error}")
    return database


@pytest.mark.asyncio
async def test_projects_snapshots_and_patches_survive_a_new_process() -> None:
    database = await _database()
    try:
        vfs = PostgresVFS(database)
        project = await vfs.create_project("Durable", tenant_id="tenant-persist")

        patched = await vfs.apply_patch(
            project.id,
            PatchRequest(
                base_version=project.version,
                message="Add a file",
                operations=[{"type": "create", "path": "src/added.js", "content": "// new"}],
            ),
            tenant_id="tenant-persist",
        )
        assert patched.version == project.version + 1

        with pytest.raises(VersionConflictError):
            await vfs.apply_patch(
                project.id,
                PatchRequest(
                    base_version=project.version,
                    message="Stale",
                    operations=[{"type": "create", "path": "src/other.js", "content": "//"}],
                ),
                tenant_id="tenant-persist",
            )

        # A second adapter stands in for a restarted process against the same database.
        reopened = PostgresVFS(database)
        restored = await reopened.get_project(project.id, tenant_id="tenant-persist")
        assert {file.path for file in restored.files} >= {"src/added.js", "index.html"}
        assert restored.version == patched.version

        snapshots = await reopened.list_snapshots(project.id, tenant_id="tenant-persist")
        assert [item.version for item in snapshots] == [2, 1]
        rolled_back = await reopened.rollback(
            project.id, snapshots[-1].id, tenant_id="tenant-persist"
        )
        assert "src/added.js" not in {file.path for file in rolled_back.files}

        with pytest.raises(NotFoundError):
            await reopened.get_project(project.id, tenant_id="other-tenant")
    finally:
        await _cleanup(database, "tenant-persist")
        await database.close()


@pytest.mark.asyncio
async def test_deployment_slugs_are_resolvable_after_a_restart() -> None:
    database = await _database()
    try:
        vfs = PostgresVFS(database)
        artifacts = InMemoryArtifactStore()
        project = await vfs.create_project("Deploy", tenant_id="tenant-deploy")
        service = StaticDeploymentService(
            vfs=vfs,
            artifacts=artifacts,
            base_url="http://test/api/v1/sites",
            repository=PostgresDeploymentRepository(database),
        )
        deployment = await service.deploy(
            tenant_id="tenant-deploy", project_id=project.id, expected_version=1
        )
        slug = deployment.url.rsplit("/", 1)[-1]

        # Fresh service instances share only the database, as two API processes would.
        restarted = StaticDeploymentService(
            vfs=vfs,
            artifacts=artifacts,
            base_url="http://test/api/v1/sites",
            repository=PostgresDeploymentRepository(database),
        )
        found, _ = await restarted.get_public_artifact(slug)
        assert found.id == deployment.id
        assert [item.id for item in await restarted.list_deployments("tenant-deploy")] == [
            deployment.id
        ]
        assert await restarted.list_deployments("other-tenant") == []
    finally:
        await _cleanup(database, "tenant-deploy")
        await database.close()


@pytest.mark.asyncio
async def test_team_run_context_survives_and_interrupted_runs_are_closed_out() -> None:
    database = await _database()
    try:
        store = PostgresSharedContextStore(database)
        task = AgentTaskResponse(
            id="leader_plan",
            title="Route request",
            role=AgentRole.TEAM_LEADER,
            dependencies=[],
        )
        await store.create_run(
            run_id="run-persist",
            tenant_id="tenant-run",
            project_id="project-run",
            user_request="build a page",
            tasks=[task],
        )
        await store.update_task("run-persist", "leader_plan", TaskStatus.RUNNING)
        await store.append_message(
            run_id="run-persist",
            role=AgentRole.TEAM_LEADER,
            task_id="leader_plan",
            content="routing",
        )
        await store.add_tasks(
            "run-persist",
            [
                AgentTaskResponse(
                    id="implementation",
                    title="Write the patch",
                    role=AgentRole.ENGINEER,
                    dependencies=["leader_plan"],
                )
            ],
        )

        reopened = PostgresSharedContextStore(database)
        run = await reopened.get_run("run-persist", tenant_id="tenant-run")
        assert [item.id for item in run.tasks] == ["leader_plan", "implementation"]
        assert run.tasks[0].started_at is not None
        assert [item.content for item in run.messages] == ["routing"]
        assert run.status == "running"
        with pytest.raises(NotFoundError):
            await reopened.get_run("run-persist", tenant_id="other-tenant")

        # The previous process died, so the run must not stay "running" forever.
        assert await reopened.recover_interrupted() >= 1
        closed = await reopened.get_run("run-persist", tenant_id="tenant-run")
        assert closed.status == "failed"
        # A task left mid-flight must not keep claiming it is running either.
        assert {item.status for item in closed.tasks} == {TaskStatus.FAILED}
    finally:
        pool = await database.pool()
        await pool.execute("delete from atoms_agent_runs where tenant_id = $1", "tenant-run")
        await database.close()


@pytest.mark.asyncio
async def test_build_logs_outlive_the_process() -> None:
    database = await _database()
    try:
        repository = PostgresBuildRepository(database)
        await repository.insert(
            BuildResponse(
                id="build-1",
                tenant_id="tenant-build",
                project_id="project-build",
                project_version=2,
                status="failed",
                command=["node", "--check", "src/main.js"],
                exit_code=1,
                stdout="",
                stderr="SyntaxError: unexpected token",
                duration_ms=42,
                created_at=datetime.now(UTC),
            )
        )

        restored = await PostgresBuildRepository(database).list_for_tenant("tenant-build", 10)
        assert [item.id for item in restored] == ["build-1"]
        assert restored[0].command == ["node", "--check", "src/main.js"]
        assert restored[0].stderr.startswith("SyntaxError")
        assert await repository.list_for_tenant("other-tenant", 10) == []
    finally:
        pool = await database.pool()
        await pool.execute("delete from atoms_builds where tenant_id = $1", "tenant-build")
        await database.close()


@pytest.mark.asyncio
async def test_interrupted_repair_jobs_stop_polling_forever() -> None:
    database = await _database()
    try:
        repository = PostgresRepairJobRepository(database)
        now = datetime.now(UTC)
        record = RepairJobRecord(
            id="job-1",
            tenant_id="tenant-job",
            project_id="project-job",
            expected_version=3,
            command=["node", "--check", "src/main.js"],
            timeout_seconds=30,
            max_attempts=2,
            status="running",
            run=None,
            error=None,
            created_at=now,
            updated_at=now,
        )
        await repository.upsert(record)

        reopened = PostgresRepairJobRepository(database)
        assert (await reopened.get("job-1", "tenant-job")).status == "running"
        assert await reopened.get("job-1", "other-tenant") is None

        assert await reopened.recover_interrupted() >= 1
        recovered = await reopened.get("job-1", "tenant-job")
        assert recovered is not None
        assert recovered.status == "failed"
        assert "restart" in (recovered.error or "")
        assert [item.id for item in await reopened.list_for_tenant("tenant-job", 10)] == ["job-1"]
    finally:
        pool = await database.pool()
        await pool.execute("delete from atoms_repair_jobs where tenant_id = $1", "tenant-job")
        await database.close()


async def _cleanup(database: Database, tenant_id: str) -> None:
    pool = await database.pool()
    await pool.execute("delete from atoms_deployments where tenant_id = $1", tenant_id)
    await pool.execute("delete from atoms_projects where tenant_id = $1", tenant_id)
    await pool.execute("delete from atoms_token_usage where tenant_id = $1", tenant_id)
    await pool.execute("delete from atoms_conversations where tenant_id = $1", tenant_id)


@pytest.mark.asyncio
async def test_token_quota_is_not_reset_by_a_restart() -> None:
    database = await _database()
    try:
        meter = UsageMeter(
            monthly_limit=1_000, repository=PostgresUsageRepository(database)
        )
        await meter.record(
            tenant_id="tenant-usage",
            project_id=None,
            provider="demo",
            model="demo",
            operation="single_agent",
            input_tokens=400,
            output_tokens=100,
        )

        restarted = UsageMeter(
            monthly_limit=1_000, repository=PostgresUsageRepository(database)
        )
        summary = await restarted.summary("tenant-usage")
        assert summary.total_tokens == 500
        assert summary.remaining_tokens == 500
        assert [item.total_tokens for item in await restarted.list_records("tenant-usage")] == [
            500
        ]
        with pytest.raises(QuotaExceededError):
            await restarted.ensure_capacity("tenant-usage", 600)
        assert (await restarted.summary("other-tenant")).total_tokens == 0
    finally:
        await _cleanup(database, "tenant-usage")
        await database.close()


@pytest.mark.asyncio
async def test_conversations_are_durable_and_tenant_scoped() -> None:
    database = await _database()
    try:
        store = PostgresConversationStore(database)
        created = await store.create(
            "持久对话", tenant_id="tenant-chat", project_id="project-chat"
        )
        await store.update(
            created.id,
            tenant_id="tenant-chat",
            title="持久对话",
            messages=[
                ConversationMessageRecord(
                    id="m1", role="user", content="先做 P1", created_at=datetime.now(UTC)
                )
            ],
        )

        reopened = PostgresConversationStore(database)
        restored = await reopened.get(created.id, tenant_id="tenant-chat")
        assert restored.messages[0].content == "先做 P1"
        # An ordinary message save must not unbind the workspace.
        assert restored.project_id == "project-chat"
        assert await reopened.list(tenant_id="other-tenant") == []
        with pytest.raises(NotFoundError):
            await reopened.delete(created.id, tenant_id="other-tenant")

        await reopened.delete(created.id, tenant_id="tenant-chat")
        assert await reopened.list(tenant_id="tenant-chat") == []
    finally:
        await _cleanup(database, "tenant-chat")
        await database.close()
