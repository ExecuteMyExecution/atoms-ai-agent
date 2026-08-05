import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime

from atoms_api.core.errors import NotFoundError
from atoms_api.domain.models import (
    AgentMessageResponse,
    AgentRole,
    AgentTaskResponse,
    TaskStatus,
    TeamRunResponse,
)
from atoms_api.services.vfs import DEFAULT_TENANT_ID


@dataclass
class RunContext:
    id: str
    tenant_id: str
    project_id: str
    user_request: str
    status: str = "running"
    tasks: dict[str, AgentTaskResponse] = field(default_factory=dict)
    messages: list[AgentMessageResponse] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    completed_at: datetime | None = None


class SharedContextStore:
    """Process-local blackboard; its interface is ready for a Postgres adapter."""

    def __init__(self) -> None:
        self._runs: dict[str, RunContext] = {}
        self._lock = asyncio.Lock()

    async def create_run(
        self,
        *,
        run_id: str,
        tenant_id: str = DEFAULT_TENANT_ID,
        project_id: str,
        user_request: str,
        tasks: list[AgentTaskResponse],
    ) -> None:
        async with self._lock:
            self._runs[run_id] = RunContext(
                id=run_id,
                tenant_id=tenant_id,
                project_id=project_id,
                user_request=user_request,
                tasks={task.id: task.model_copy(deep=True) for task in tasks},
            )

    async def update_task(
        self, run_id: str, task_id: str, status: TaskStatus, result: str | None = None
    ) -> AgentTaskResponse:
        async with self._lock:
            run = self._get(run_id)
            task = run.tasks[task_id]
            task.status = status
            if status is TaskStatus.RUNNING:
                task.started_at = datetime.now(UTC)
            elif status in (TaskStatus.COMPLETED, TaskStatus.FAILED):
                task.completed_at = datetime.now(UTC)
            if result is not None:
                task.result = result
            return task.model_copy(deep=True)

    async def add_tasks(
        self,
        run_id: str,
        tasks: list[AgentTaskResponse],
    ) -> None:
        async with self._lock:
            run = self._get(run_id)
            for task in tasks:
                if task.id in run.tasks:
                    continue
                run.tasks[task.id] = task.model_copy(deep=True)

    async def append_message(
        self, *, run_id: str, role: AgentRole, task_id: str, content: str
    ) -> AgentMessageResponse:
        message = AgentMessageResponse(
            role=role,
            task_id=task_id,
            content=content,
            created_at=datetime.now(UTC),
        )
        async with self._lock:
            self._get(run_id).messages.append(message)
        return message

    async def finish_run(self, run_id: str, status: str) -> TeamRunResponse:
        async with self._lock:
            run = self._get(run_id)
            run.status = status
            run.completed_at = datetime.now(UTC)
            return self._response(run)

    async def get_run(
        self, run_id: str, *, tenant_id: str = DEFAULT_TENANT_ID
    ) -> TeamRunResponse:
        async with self._lock:
            run = self._get(run_id)
            if run.tenant_id != tenant_id:
                raise NotFoundError(f"Team run not found: {run_id}")
            return self._response(run)

    def _get(self, run_id: str) -> RunContext:
        try:
            return self._runs[run_id]
        except KeyError as error:
            raise NotFoundError(f"Team run not found: {run_id}") from error

    @staticmethod
    def _response(run: RunContext) -> TeamRunResponse:
        return TeamRunResponse(
            id=run.id,
            tenant_id=run.tenant_id,
            project_id=run.project_id,
            user_request=run.user_request,
            status=run.status,  # type: ignore[arg-type]
            tasks=[task.model_copy(deep=True) for task in run.tasks.values()],
            messages=[message.model_copy(deep=True) for message in run.messages],
            created_at=run.created_at,
            completed_at=run.completed_at,
        )
