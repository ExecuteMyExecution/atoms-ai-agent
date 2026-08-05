import json
from datetime import UTC, datetime
from typing import Any

from atoms_api.core.errors import NotFoundError
from atoms_api.domain.models import (
    AgentMessageResponse,
    AgentRole,
    AgentTaskResponse,
    TaskStatus,
    TeamRunResponse,
)
from atoms_api.services.vfs import DEFAULT_TENANT_ID

INTERRUPTED_STATUS = "failed"


class PostgresSharedContextStore:
    """Durable blackboard for team runs.

    Task transitions take a row lock so the tasks/messages documents cannot be clobbered
    by two concurrent updates, which the in-process dict could not guarantee across
    workers.
    """

    def __init__(self, database: Any) -> None:
        self._database = database

    async def create_run(
        self,
        *,
        run_id: str,
        tenant_id: str = DEFAULT_TENANT_ID,
        project_id: str,
        user_request: str,
        tasks: list[AgentTaskResponse],
    ) -> None:
        pool = await self._database.pool()
        await pool.execute(
            """
            insert into atoms_agent_runs
              (id, tenant_id, project_id, user_request, status, tasks, messages, created_at)
            values ($1, $2, $3, $4, 'running', $5::jsonb, '[]'::jsonb, $6)
            on conflict (id) do nothing
            """,
            run_id,
            tenant_id,
            project_id,
            user_request,
            _dump([task.model_dump(mode="json") for task in tasks]),
            datetime.now(UTC),
        )

    async def update_task(
        self, run_id: str, task_id: str, status: TaskStatus, result: str | None = None
    ) -> AgentTaskResponse:
        pool = await self._database.pool()
        async with pool.acquire() as connection, connection.transaction():
            tasks = await self._locked_tasks(connection, run_id)
            for index, raw in enumerate(tasks):
                if raw["id"] != task_id:
                    continue
                task = AgentTaskResponse.model_validate(raw)
                task.status = status
                if status is TaskStatus.RUNNING:
                    task.started_at = datetime.now(UTC)
                elif status in (TaskStatus.COMPLETED, TaskStatus.FAILED):
                    task.completed_at = datetime.now(UTC)
                if result is not None:
                    task.result = result
                tasks[index] = task.model_dump(mode="json")
                await connection.execute(
                    "update atoms_agent_runs set tasks = $2::jsonb where id = $1",
                    run_id,
                    _dump(tasks),
                )
                return task
        raise KeyError(task_id)

    async def add_tasks(self, run_id: str, tasks: list[AgentTaskResponse]) -> None:
        pool = await self._database.pool()
        async with pool.acquire() as connection, connection.transaction():
            existing = await self._locked_tasks(connection, run_id)
            known = {raw["id"] for raw in existing}
            existing.extend(
                task.model_dump(mode="json") for task in tasks if task.id not in known
            )
            await connection.execute(
                "update atoms_agent_runs set tasks = $2::jsonb where id = $1",
                run_id,
                _dump(existing),
            )

    async def append_message(
        self, *, run_id: str, role: AgentRole, task_id: str, content: str
    ) -> AgentMessageResponse:
        message = AgentMessageResponse(
            role=role, task_id=task_id, content=content, created_at=datetime.now(UTC)
        )
        pool = await self._database.pool()
        updated = await pool.fetchval(
            """
            update atoms_agent_runs
            set messages = messages || $2::jsonb
            where id = $1
            returning id
            """,
            run_id,
            _dump([message.model_dump(mode="json")]),
        )
        if updated is None:
            raise NotFoundError(f"Team run not found: {run_id}")
        return message

    async def finish_run(self, run_id: str, status: str) -> TeamRunResponse:
        pool = await self._database.pool()
        row = await pool.fetchrow(
            """
            update atoms_agent_runs set status = $2, completed_at = $3
            where id = $1
            returning *
            """,
            run_id,
            status,
            datetime.now(UTC),
        )
        if row is None:
            raise NotFoundError(f"Team run not found: {run_id}")
        return _to_response(row)

    async def get_run(
        self, run_id: str, *, tenant_id: str = DEFAULT_TENANT_ID
    ) -> TeamRunResponse:
        pool = await self._database.pool()
        row = await pool.fetchrow(
            "select * from atoms_agent_runs where id = $1 and tenant_id = $2",
            run_id,
            tenant_id,
        )
        if row is None:
            raise NotFoundError(f"Team run not found: {run_id}")
        return _to_response(row)

    async def recover_interrupted(self) -> int:
        """Close out runs whose owning process died.

        A run cannot be resumed: its LangGraph execution lived in the previous process.
        Leaving it as `running` forever would misreport reality, so the run and any task
        still mid-flight are both marked failed.
        """
        now = datetime.now(UTC)
        pool = await self._database.pool()
        async with pool.acquire() as connection, connection.transaction():
            rows = await connection.fetch(
                "select id, tasks from atoms_agent_runs where status = 'running' for update"
            )
            for row in rows:
                tasks = list(json.loads(row["tasks"]))
                for task in tasks:
                    if task.get("status") in ("pending", "running"):
                        task["status"] = TaskStatus.FAILED.value
                        task["completed_at"] = now.isoformat()
                await connection.execute(
                    """
                    update atoms_agent_runs
                    set status = $2, completed_at = $3, tasks = $4::jsonb
                    where id = $1
                    """,
                    row["id"],
                    INTERRUPTED_STATUS,
                    now,
                    _dump(tasks),
                )
        return len(rows)

    @staticmethod
    async def _locked_tasks(connection: Any, run_id: str) -> list[dict[str, Any]]:
        raw = await connection.fetchval(
            "select tasks from atoms_agent_runs where id = $1 for update", run_id
        )
        if raw is None:
            raise NotFoundError(f"Team run not found: {run_id}")
        return list(json.loads(raw))


def _dump(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, default=str)


def _to_response(row: Any) -> TeamRunResponse:
    record = dict(row)
    return TeamRunResponse(
        id=record["id"],
        tenant_id=record["tenant_id"],
        project_id=record["project_id"],
        user_request=record["user_request"],
        status=record["status"],
        tasks=[AgentTaskResponse.model_validate(item) for item in json.loads(record["tasks"])],
        messages=[
            AgentMessageResponse.model_validate(item)
            for item in json.loads(record["messages"])
        ],
        created_at=record["created_at"],
        completed_at=record["completed_at"],
    )
