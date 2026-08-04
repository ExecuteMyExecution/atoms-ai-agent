import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any, TypedDict
from uuid import uuid4

from langgraph.graph import END, START, StateGraph

from atoms_api.domain.models import (
    AgentRole,
    AgentTaskResponse,
    PatchRequest,
    TaskStatus,
)
from atoms_api.services.dag import DAGTask, default_team_dag
from atoms_api.services.event_bus import EventPublisher
from atoms_api.services.llm import ENGINEER_PROMPT, LLMProvider
from atoms_api.services.patch_parser import parse_patch_proposal
from atoms_api.services.shared_context import SharedContextStore
from atoms_api.services.vfs import DEFAULT_TENANT_ID, InMemoryVFS


class TeamState(TypedDict, total=False):
    run_id: str
    tenant_id: str
    project_id: str
    user_request: str
    version: int
    files: dict[str, str]
    leader_plan: str
    product_spec: str
    architecture: str
    ui_design: str
    implementation: str
    qa_validation: str
    leader_review: str
    patch: dict[str, Any] | None


Emit = Callable[[str, dict[str, Any]], Awaitable[None]]


ROLE_METADATA = [
    {
        "id": AgentRole.TEAM_LEADER,
        "name": "Team Leader",
        "description": "Plans delivery, coordinates handoffs, and performs final review.",
        "color": "violet",
    },
    {
        "id": AgentRole.PRODUCT_MANAGER,
        "name": "Product Manager",
        "description": "Turns the request into acceptance criteria and product constraints.",
        "color": "amber",
    },
    {
        "id": AgentRole.ARCHITECT,
        "name": "Architect",
        "description": "Designs boundaries, data flow, security, and implementation strategy.",
        "color": "cyan",
    },
    {
        "id": AgentRole.UI_DESIGNER,
        "name": "UI/UX Designer",
        "description": "Defines interaction states, visual hierarchy, accessibility, and component guidance.",
        "color": "pink",
    },
    {
        "id": AgentRole.ENGINEER,
        "name": "Engineer",
        "description": "Produces the smallest safe incremental code patch.",
        "color": "acid",
    },
    {
        "id": AgentRole.QA_ENGINEER,
        "name": "QA Engineer",
        "description": "Validates acceptance criteria, patch safety, regressions, and test coverage.",
        "color": "blue",
    },
]


def encode_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


class TeamOrchestrator:
    def __init__(
        self,
        *,
        vfs: InMemoryVFS,
        provider: LLMProvider,
        context_store: SharedContextStore,
        publisher: EventPublisher,
    ) -> None:
        self._vfs = vfs
        self._provider = provider
        self._contexts = context_store
        self._publisher = publisher

    async def stream_run(
        self,
        project_id: str,
        user_request: str,
        *,
        tenant_id: str = DEFAULT_TENANT_ID,
    ) -> AsyncIterator[str]:
        run_id = uuid4().hex
        project = await self._vfs.get_project(project_id, tenant_id=tenant_id)
        dag = default_team_dag()
        tasks = [self._task_response(task) for task in dag.topological_order()]
        await self._contexts.create_run(
            run_id=run_id,
            tenant_id=tenant_id,
            project_id=project_id,
            user_request=user_request,
            tasks=tasks,
        )

        queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()

        async def emit(event: str, data: dict[str, Any]) -> None:
            await self._publisher.publish(
                project_id=project_id,
                run_id=run_id,
                tenant_id=tenant_id,
                event=event,
                data=data,
            )
            await queue.put((event, data))

        runner = asyncio.create_task(
            self._execute(
                run_id=run_id,
                tenant_id=tenant_id,
                project_id=project_id,
                user_request=user_request,
                version=project.version,
                files={file.path: file.content for file in project.files},
                tasks=tasks,
                emit=emit,
                queue=queue,
            )
        )
        while True:
            item = await queue.get()
            if item is None:
                break
            event, data = item
            yield encode_sse(event, data)
        await runner

    async def _execute(
        self,
        *,
        run_id: str,
        tenant_id: str,
        project_id: str,
        user_request: str,
        version: int,
        files: dict[str, str],
        tasks: list[AgentTaskResponse],
        emit: Emit,
        queue: asyncio.Queue[tuple[str, dict[str, Any]] | None],
    ) -> None:
        try:
            await emit(
                "team.started",
                {"run_id": run_id, "project_id": project_id, "version": version},
            )
            for task in tasks:
                await emit("task.created", task.model_dump(mode="json"))

            graph = self._build_graph(run_id, emit)
            final_state = await graph.ainvoke(
                TeamState(
                    run_id=run_id,
                    tenant_id=tenant_id,
                    project_id=project_id,
                    user_request=user_request,
                    version=version,
                    files=files,
                    patch=None,
                )
            )
            patch = final_state.get("patch")
            if patch:
                await emit("patch.proposed", patch)
            summary = await self._contexts.finish_run(run_id, "completed")
            await emit(
                "team.done",
                {
                    "run_id": run_id,
                    "has_patch": patch is not None,
                    "tasks": [task.model_dump(mode="json") for task in summary.tasks],
                },
            )
        except Exception as error:  # noqa: BLE001 - workflow failures must terminate the SSE stream
            await self._contexts.finish_run(run_id, "failed")
            await emit(
                "team.error",
                {"run_id": run_id, "code": "team_workflow_error", "message": str(error)},
            )
        finally:
            await queue.put(None)

    def _build_graph(self, run_id: str, emit: Emit):
        async def leader_plan(state: TeamState) -> dict[str, Any]:
            return await self._run_agent(
                run_id, "leader_plan", AgentRole.TEAM_LEADER, "leader_plan", state, emit
            )

        async def product_spec(state: TeamState) -> dict[str, Any]:
            return await self._run_agent(
                run_id,
                "product_spec",
                AgentRole.PRODUCT_MANAGER,
                "product_spec",
                state,
                emit,
            )

        async def architecture(state: TeamState) -> dict[str, Any]:
            return await self._run_agent(
                run_id, "architecture", AgentRole.ARCHITECT, "architecture", state, emit
            )

        async def ui_design(state: TeamState) -> dict[str, Any]:
            return await self._run_agent(
                run_id, "ui_design", AgentRole.UI_DESIGNER, "ui_design", state, emit
            )

        async def implementation(state: TeamState) -> dict[str, Any]:
            return await self._run_agent(
                run_id, "implementation", AgentRole.ENGINEER, "implementation", state, emit
            )

        async def qa_validation(state: TeamState) -> dict[str, Any]:
            return await self._run_agent(
                run_id,
                "qa_validation",
                AgentRole.QA_ENGINEER,
                "qa_validation",
                state,
                emit,
            )

        async def leader_review(state: TeamState) -> dict[str, Any]:
            return await self._run_agent(
                run_id,
                "leader_review",
                AgentRole.TEAM_LEADER,
                "leader_review",
                state,
                emit,
            )

        builder = StateGraph(TeamState)
        builder.add_node("leader_plan", leader_plan)
        builder.add_node("product_spec", product_spec)
        builder.add_node("architecture", architecture)
        builder.add_node("ui_design", ui_design)
        builder.add_node("implementation", implementation)
        builder.add_node("qa_validation", qa_validation)
        builder.add_node("leader_review", leader_review)
        builder.add_edge(START, "leader_plan")
        builder.add_edge("leader_plan", "product_spec")
        builder.add_edge("product_spec", "architecture")
        builder.add_edge("product_spec", "ui_design")
        builder.add_edge(["architecture", "ui_design"], "implementation")
        builder.add_edge("implementation", "qa_validation")
        builder.add_edge("qa_validation", "leader_review")
        builder.add_edge("leader_review", END)
        return builder.compile()

    async def _run_agent(
        self,
        run_id: str,
        task_id: str,
        role: AgentRole,
        output_key: str,
        state: TeamState,
        emit: Emit,
    ) -> dict[str, Any]:
        task = await self._contexts.update_task(run_id, task_id, TaskStatus.RUNNING)
        await emit("task.status", task.model_dump(mode="json"))
        await emit("agent.started", {"role": role, "task_id": task_id})

        prompt, instructions = self._role_prompt(role, task_id, state)
        response = ""
        async for delta in self._provider.stream(
            prompt=prompt,
            context={
                "role": role,
                "tenant_id": state["tenant_id"],
                "project_id": state["project_id"],
                "stage": task_id,
                "version": state["version"],
                "files": state["files"],
                "instructions": instructions,
            },
        ):
            response += delta
            await emit(
                "agent.message.delta",
                {"role": role, "task_id": task_id, "delta": delta},
            )

        visible_response = response.split("```atoms-patch")[0].strip()
        message = await self._contexts.append_message(
            run_id=run_id,
            role=role,
            task_id=task_id,
            content=visible_response or response,
        )
        await emit("agent.message", message.model_dump(mode="json"))

        result: dict[str, Any] = {output_key: response}
        patch: PatchRequest | None = None
        if role == AgentRole.ENGINEER:
            patch = parse_patch_proposal(response)
            result["patch"] = patch.model_dump(mode="json") if patch else None

        completed = await self._contexts.update_task(
            run_id,
            task_id,
            TaskStatus.COMPLETED,
            result=(visible_response or "Completed")[:500],
        )
        await emit("task.status", completed.model_dump(mode="json"))
        for next_role in self._next_roles(task_id):
            await emit(
                "agent.communication",
                {
                    "from_role": role,
                    "to_role": next_role,
                    "task_id": task_id,
                    "summary": (visible_response or "Task completed")[:240],
                },
            )
        return result

    @staticmethod
    def _task_response(task: DAGTask) -> AgentTaskResponse:
        return AgentTaskResponse(
            id=task.id,
            title=task.title,
            role=task.role,
            dependencies=list(task.dependencies),
        )

    @staticmethod
    def _next_roles(task_id: str) -> tuple[AgentRole, ...]:
        return {
            "leader_plan": (AgentRole.PRODUCT_MANAGER,),
            "product_spec": (AgentRole.ARCHITECT, AgentRole.UI_DESIGNER),
            "architecture": (AgentRole.ENGINEER,),
            "ui_design": (AgentRole.ENGINEER,),
            "implementation": (AgentRole.QA_ENGINEER,),
            "qa_validation": (AgentRole.TEAM_LEADER,),
        }.get(task_id, ())

    @staticmethod
    def _role_prompt(role: AgentRole, task_id: str, state: TeamState) -> tuple[str, str]:
        shared = (
            f"User request: {state['user_request']}\n"
            f"Project version: {state['version']}\n"
            f"File paths: {', '.join(sorted(state['files']))}\n"
        )
        if task_id == "leader_plan":
            return shared, (
                "You are the Team Leader. Produce a concise execution plan, identify risk, and "
                "state what each specialist must deliver. Do not produce code or a patch."
            )
        if role == AgentRole.PRODUCT_MANAGER:
            return shared + f"Leader plan:\n{state.get('leader_plan', '')}", (
                "You are the Product Manager. Define user outcome, scope, acceptance criteria, "
                "edge cases, and explicit non-goals. Do not produce code or a patch."
            )
        if role == AgentRole.ARCHITECT:
            return shared + f"Product specification:\n{state.get('product_spec', '')}", (
                "You are the Architect. Propose the smallest sound design, interfaces, data flow, "
                "security constraints, and verification plan. Do not produce a patch."
            )
        if role == AgentRole.UI_DESIGNER:
            return shared + f"Product specification:\n{state.get('product_spec', '')}", (
                "You are the UI/UX Designer. Define the information hierarchy, interaction states, "
                "responsive behavior, accessibility requirements, and reusable component guidance. "
                "Stay consistent with the existing visual language. Do not produce code or a patch."
            )
        if role == AgentRole.ENGINEER:
            file_context = "\n\n".join(
                f"--- {path}\n{content}" for path, content in state["files"].items()
            )
            return (
                shared
                + f"Product specification:\n{state.get('product_spec', '')}\n"
                + f"Architecture:\n{state.get('architecture', '')}\n"
                + f"UI/UX specification:\n{state.get('ui_design', '')}\n"
                + f"Current files:\n{file_context[:60_000]}"
            ), ENGINEER_PROMPT
        if role == AgentRole.QA_ENGINEER:
            return (
                shared
                + f"Acceptance criteria:\n{state.get('product_spec', '')}\n"
                + f"UI/UX specification:\n{state.get('ui_design', '')}\n"
                + f"Engineer proposal:\n{state.get('implementation', '')}\n"
                + f"Parsed patch:\n{json.dumps(state.get('patch'), ensure_ascii=False)}"
            ), (
                "You are the QA Engineer. Validate acceptance criteria, incremental-edit safety, "
                "version guards, accessibility, likely regressions, and necessary tests. Report a "
                "clear pass/fail verdict with evidence. Do not emit a patch."
            )
        return (
            shared
            + f"Architecture:\n{state.get('architecture', '')}\n"
            + f"UI/UX specification:\n{state.get('ui_design', '')}\n"
            + f"Engineer proposal:\n{state.get('implementation', '')}\n"
            + f"QA validation:\n{state.get('qa_validation', '')}"
        ), (
            "You are the Team Leader performing final review. Check alignment, safety, incremental "
            "editing, and testability. Give a clear approve/reject recommendation. Do not emit a patch."
        )
