import asyncio
import json
import logging
import operator
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Annotated, Any, TypedDict
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field, field_validator

from atoms_api.core.errors import UpstreamTimeoutError, client_safe_message, error_code
from atoms_api.domain.models import (
    AgentRole,
    AgentTaskResponse,
    ConversationTurn,
    PatchRequest,
    TaskStatus,
)
from atoms_api.services.dag import DAGTask, TaskDAG, routed_team_dag
from atoms_api.services.event_bus import EventPublisher
from atoms_api.services.llm import ENGINEER_PROMPT, LLMProvider
from atoms_api.services.patch_parser import analyze_patch_proposal
from atoms_api.services.shared_context import SharedContextStore
from atoms_api.services.vfs import DEFAULT_TENANT_ID, InMemoryVFS

logger = logging.getLogger("atoms.team")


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
    selected_agents: list[str]
    conversation_history: list[dict[str, str]]
    # Specialists can run in parallel, so failures need a reducer; a stalled specialist
    # records itself here instead of aborting the whole run.
    failures: Annotated[list[dict[str, Any]], operator.add]


Emit = Callable[[str, dict[str, Any]], Awaitable[None]]


ROUTABLE_ROLES = {
    AgentRole.PRODUCT_MANAGER,
    AgentRole.ARCHITECT,
    AgentRole.UI_DESIGNER,
    AgentRole.ENGINEER,
    AgentRole.QA_ENGINEER,
}


class TeamRoute(BaseModel):
    summary: str = Field(min_length=1, max_length=2_000)
    reason: str = Field(default="", max_length=1_000)
    agents: list[AgentRole] = Field(default_factory=list, max_length=5)

    @field_validator("agents")
    @classmethod
    def valid_unique_agents(cls, agents: list[AgentRole]) -> list[AgentRole]:
        result: list[AgentRole] = []
        for role in agents:
            if role in ROUTABLE_ROLES and role not in result:
                result.append(role)
        return result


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
        history: list[ConversationTurn] | None = None,
        tenant_id: str = DEFAULT_TENANT_ID,
    ) -> AsyncIterator[str]:
        run_id = uuid4().hex
        project = await self._vfs.get_project(project_id, tenant_id=tenant_id)
        leader_task = self._task_response(
            DAGTask("leader_plan", "Route the request", AgentRole.TEAM_LEADER)
        )
        await self._contexts.create_run(
            run_id=run_id,
            tenant_id=tenant_id,
            project_id=project_id,
            user_request=user_request,
            tasks=[leader_task],
        )

        queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()

        async def emit(event: str, data: dict[str, Any]) -> None:
            if event != "agent.message.delta":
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
                conversation_history=[
                    turn.model_dump(mode="json") for turn in (history or [])
                ],
                leader_task=leader_task,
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
        conversation_history: list[dict[str, str]],
        leader_task: AgentTaskResponse,
        emit: Emit,
        queue: asyncio.Queue[tuple[str, dict[str, Any]] | None],
    ) -> None:
        try:
            await emit(
                "team.started",
                {
                    "run_id": run_id,
                    "project_id": project_id,
                    "version": version,
                    "phase": "routing",
                },
            )
            await emit("task.created", leader_task.model_dump(mode="json"))
            initial_state = TeamState(
                run_id=run_id,
                tenant_id=tenant_id,
                project_id=project_id,
                user_request=user_request,
                version=version,
                files=files,
                conversation_history=conversation_history,
                patch=None,
                selected_agents=[],
            )
            route = await self._route_team(run_id, initial_state, emit)
            dag = routed_team_dag(route.agents)
            specialist_tasks = [
                self._task_response(task)
                for task in dag.topological_order()
                if task.id != "leader_plan"
            ]
            await self._contexts.add_tasks(run_id, specialist_tasks)
            for task in specialist_tasks:
                await emit("task.created", task.model_dump(mode="json"))

            routed_state = TeamState(
                **{
                    **initial_state,
                    "leader_plan": route.summary,
                    "selected_agents": [role.value for role in route.agents],
                }
            )
            if specialist_tasks:
                graph = self._build_graph(run_id, emit, dag)
                final_state = await graph.ainvoke(routed_state)
            else:
                final_state = routed_state
            patch = final_state.get("patch")
            if patch:
                await emit("patch.proposed", patch)
            failures = list(final_state.get("failures") or [])
            answer, answer_role = self._final_answer(final_state, route)
            if failures:
                answer = f"{answer}\n\n{self._failure_summary(failures, user_request)}".strip()
            await emit(
                "team.answer",
                {"content": answer, "role": answer_role, "run_id": run_id},
            )
            # A run with a failed stage stays "failed" even though it produced an answer,
            # so the record does not read as a clean delivery.
            summary = await self._contexts.finish_run(
                run_id, "failed" if failures else "completed"
            )
            await emit(
                "team.done",
                {
                    "run_id": run_id,
                    "has_patch": patch is not None,
                    "failed_tasks": [failure["task_id"] for failure in failures],
                    "tasks": [task.model_dump(mode="json") for task in summary.tasks],
                },
            )
        except Exception as error:
            # A workflow failure must terminate the SSE stream instead of hanging it.
            logger.exception(
                "team run failed",
                extra={"run_id": run_id, "project_id": project_id, "tenant_id": tenant_id},
            )
            await self._contexts.finish_run(run_id, "failed")
            await emit(
                "team.error",
                {
                    "run_id": run_id,
                    "code": error_code(error, fallback="team_workflow_error"),
                    "message": client_safe_message(error),
                },
            )
        finally:
            await queue.put(None)

    def _build_graph(self, run_id: str, emit: Emit, dag: TaskDAG):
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

        builder = StateGraph(TeamState)
        nodes = {
            "product_spec": product_spec,
            "architecture": architecture,
            "ui_design": ui_design,
            "implementation": implementation,
            "qa_validation": qa_validation,
        }
        specialist_tasks = [
            task for task in dag.topological_order() if task.id != "leader_plan"
        ]
        specialist_ids = {task.id for task in specialist_tasks}
        dependents = {task_id: 0 for task_id in specialist_ids}
        for task in specialist_tasks:
            builder.add_node(task.id, nodes[task.id])
            dependencies = [item for item in task.dependencies if item in specialist_ids]
            if not dependencies:
                builder.add_edge(START, task.id)
            elif len(dependencies) == 1:
                builder.add_edge(dependencies[0], task.id)
            else:
                builder.add_edge(dependencies, task.id)
            for dependency in dependencies:
                dependents[dependency] += 1
        for task_id, dependent_count in dependents.items():
            if dependent_count == 0:
                builder.add_edge(task_id, END)
        return builder.compile()

    async def _route_team(
        self,
        run_id: str,
        state: TeamState,
        emit: Emit,
    ) -> TeamRoute:
        task = await self._contexts.update_task(
            run_id,
            "leader_plan",
            TaskStatus.RUNNING,
        )
        await emit("task.status", task.model_dump(mode="json"))
        await emit(
            "agent.started",
            {"role": AgentRole.TEAM_LEADER, "task_id": "leader_plan"},
        )
        prompt = (
            f"User request:\n{state['user_request']}\n\n"
            f"Project version: {state['version']}\n"
            f"Available files: {', '.join(sorted(state['files']))}"
        )
        instructions = (
            "You are the Team Leader routing work. Select only specialists that materially improve "
            "this request. Avoid ceremonial handoffs. Use product_manager only for ambiguous product "
            "scope, architect for cross-component/data/security decisions, ui_designer for visible UX, "
            "engineer when files must change, and qa_engineer only for risky changes or explicit testing. "
            "For a direct question that needs no specialist, select no agents and answer it in summary. "
            "Requests to implement, continue building, finish a phase, fix, or change project files must "
            "include engineer. A project version number alone is never proof that a requested phase was "
            "implemented; inspect the current files and never claim delivery without an applicable patch. "
            "Return exactly one fenced atoms-route JSON object with this shape:\n"
            "```atoms-route\n"
            '{"summary":"concise user-facing plan or direct answer","reason":"why these roles",'
            '"agents":["engineer"]}\n'
            "```"
        )
        response = ""
        async for delta in self._provider.stream(
            prompt=prompt,
            context={
                "role": AgentRole.TEAM_LEADER,
                "tenant_id": state["tenant_id"],
                "project_id": state["project_id"],
                "stage": "team_route",
                "version": state["version"],
                "files": state["files"],
                "conversation_history": state.get("conversation_history", []),
                "latest_user_message": state["user_request"],
                "instructions": instructions,
            },
        ):
            response += delta
            await emit(
                "agent.message.delta",
                {
                    "role": AgentRole.TEAM_LEADER,
                    "task_id": "leader_plan",
                    "delta": delta,
                },
            )
        route = self._ensure_delivery_route(
            self._parse_team_route(response, state["user_request"]),
            state["user_request"],
        )
        visible = route.summary
        if route.reason:
            visible += f"\n\nRouting: {route.reason}"
        message = await self._contexts.append_message(
            run_id=run_id,
            role=AgentRole.TEAM_LEADER,
            task_id="leader_plan",
            content=visible,
        )
        await emit("agent.message", message.model_dump(mode="json"))
        completed = await self._contexts.update_task(
            run_id,
            "leader_plan",
            TaskStatus.COMPLETED,
            result=route.summary[:500],
        )
        await emit("task.status", completed.model_dump(mode="json"))
        for role in route.agents:
            await emit(
                "agent.communication",
                {
                    "from_role": AgentRole.TEAM_LEADER,
                    "to_role": role,
                    "task_id": "leader_plan",
                    "summary": route.reason or route.summary[:240],
                },
            )
        return route

    @classmethod
    def _parse_team_route(cls, response: str, user_request: str) -> TeamRoute:
        fenced = re.search(r"```atoms-route\s*(\{.*?\})\s*```", response, re.DOTALL)
        candidate = fenced.group(1) if fenced else ""
        if not candidate:
            start = response.find("{")
            end = response.rfind("}")
            if start >= 0 and end > start:
                candidate = response[start : end + 1]
        if candidate:
            try:
                return TeamRoute.model_validate(json.loads(candidate))
            except (ValueError, TypeError, json.JSONDecodeError):
                pass
        return cls._fallback_route(user_request)

    @staticmethod
    def _fallback_route(user_request: str) -> TeamRoute:
        text = user_request.lower()
        roles: list[AgentRole] = []
        if any(term in text for term in ("需求", "产品", "scope", "requirement", "acceptance")):
            roles.append(AgentRole.PRODUCT_MANAGER)
        if any(
            term in text
            for term in ("架构", "接口", "数据库", "安全", "性能", "architecture", "api", "database", "security")
        ):
            roles.append(AgentRole.ARCHITECT)
        if any(
            term in text
            for term in ("ui", "ux", "页面", "布局", "样式", "字体", "按钮", "design", "layout", "style")
        ):
            roles.append(AgentRole.UI_DESIGNER)
        if any(
            term in text
            for term in ("实现", "修改", "修复", "代码", "bug", "fix", "build", "change", "implement")
        ):
            roles.append(AgentRole.ENGINEER)
        if any(term in text for term in ("测试", "验证", "回归", "test", "verify", "regression")):
            roles.append(AgentRole.QA_ENGINEER)
        if not roles:
            roles.append(AgentRole.ENGINEER)
        return TeamRoute(
            summary="I selected the smallest specialist set needed for this request.",
            reason="The model route was invalid, so a conservative local fallback was used.",
            agents=roles,
        )

    @classmethod
    def _ensure_delivery_route(cls, route: TeamRoute, user_request: str) -> TeamRoute:
        if not cls._requires_engineer(user_request) or AgentRole.ENGINEER in route.agents:
            return route
        return route.model_copy(
            update={
                "agents": [*route.agents, AgentRole.ENGINEER],
                "reason": (
                    f"{route.reason} Engineer was added for implementation or delivery verification."
                ).strip(),
            }
        )

    @staticmethod
    def _is_delivery_status_query(user_request: str) -> bool:
        text = user_request.strip().lower()
        return any(
            term in text
            for term in ("做了吗", "完成了吗", "是否完成", "交付了吗", "did you", "is it done")
        )

    @classmethod
    def _requires_engineer(cls, user_request: str) -> bool:
        return cls._is_delivery_status_query(user_request) or cls._requires_patch(user_request)

    @classmethod
    def _requires_patch(cls, user_request: str) -> bool:
        text = user_request.strip().lower()
        if cls._is_delivery_status_query(user_request):
            return False
        return any(
            term in text
            for term in (
                "实现",
                "做",
                "开始",
                "执行",
                "写代码",
                "添加",
                "加上",
                "加个",
                "加一个",
                "新增",
                "修改",
                "修复",
                "换成",
                "改为",
                "改成",
                "调整",
                "优化",
                "重构",
                "支持",
                "去掉",
                "删掉",
                "删除",
                "开发",
                "落地",
                "完成",
                "继续",
                "剩下",
                "直接改",
                "p0",
                "p1",
                "p2",
                "implement",
                "build",
                "fix",
                "add",
                "support",
                "remove",
                "rename",
                "refactor",
                "update",
                "change",
                "finish",
                "continue",
            )
        )

    @staticmethod
    def _final_answer(state: TeamState, route: TeamRoute) -> tuple[str, AgentRole]:
        candidates = (
            ("implementation", AgentRole.ENGINEER),
            ("ui_design", AgentRole.UI_DESIGNER),
            ("architecture", AgentRole.ARCHITECT),
            ("product_spec", AgentRole.PRODUCT_MANAGER),
            ("qa_validation", AgentRole.QA_ENGINEER),
        )
        for key, role in candidates:
            content = str(state.get(key) or "").split("```atoms-patch")[0].strip()
            if content:
                return content, role
        return route.summary, AgentRole.TEAM_LEADER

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
        try:
            async for delta in self._provider.stream(
                prompt=prompt,
                context={
                    "role": role,
                    "tenant_id": state["tenant_id"],
                    "project_id": state["project_id"],
                    "stage": task_id,
                    "version": state["version"],
                    "files": state["files"],
                    "conversation_history": state.get("conversation_history", []),
                    "latest_user_message": state["user_request"],
                    "instructions": instructions,
                },
            ):
                response += delta
                await emit(
                    "agent.message.delta",
                    {"role": role, "task_id": task_id, "delta": delta},
                )

            patch: PatchRequest | None = None
            patch_problem: str | None = None
            if role == AgentRole.ENGINEER:
                patch, patch_problem = analyze_patch_proposal(response)
                # The Engineer's output is a patch. Gating this retry on a keyword list meant
                # a request like "加上暗色模式" got a confident delivery report and no patch.
                if patch is None:
                    retry_prompt = (
                        f"{prompt}\n\n"
                        f"Your previous response produced no usable patch ({patch_problem}). "
                        "No files were changed. Return exactly one fenced ```atoms-patch block whose "
                        "body is strict JSON: every newline inside a string must be written as \\n and "
                        "every quote as \\\". Re-check the current files first; if the requested outcome "
                        "is already present, cite exact file evidence and do not claim a new delivery."
                    )
                    retry_response = ""
                    async for delta in self._provider.stream(
                        prompt=retry_prompt,
                        context={
                            "role": role,
                            "tenant_id": state["tenant_id"],
                            "project_id": state["project_id"],
                            "stage": "implementation_patch_retry",
                            "version": state["version"],
                            "files": state["files"],
                            "conversation_history": state.get("conversation_history", []),
                            "latest_user_message": state["user_request"],
                            "instructions": instructions,
                        },
                    ):
                        retry_response += delta
                        await emit(
                            "agent.message.delta",
                            {"role": role, "task_id": task_id, "delta": delta},
                        )
                    response = f"{response}\n\n{retry_response}".strip()
                    patch, patch_problem = analyze_patch_proposal(response)
        except UpstreamTimeoutError as error:
            # One stalled specialist used to abort the graph and discard every earlier
            # handoff. The stage is reported as failed and the run continues with what
            # the other specialists already produced.
            return await self._stage_failed(
                run_id, task_id, role, output_key, state, emit, error, response
            )

        visible_response = response.split("```atoms-patch")[0].strip()
        # The model writes a confident delivery report either way, so the platform states
        # what actually reached the workspace. A "no patch" verdict goes in front: appending
        # it left a screen of false claims above the one line that contradicted them.
        if role == AgentRole.ENGINEER:
            chinese = bool(re.search(r"[\u3400-\u9fff]", state["user_request"]))
            if patch and chinese:
                visible_response = (
                    f"{visible_response}\n\n"
                    "已生成增量代码补丁，需在下方卡片点击「应用补丁」后才会写入工作区。"
                ).strip()
            elif patch:
                visible_response = (
                    f"{visible_response}\n\nAn incremental code patch was generated. "
                    "Nothing is written until it is applied in the review card."
                ).strip()
            elif chinese:
                reason = f"（原因：{patch_problem}）" if patch_problem else ""
                visible_response = (
                    f"> **平台判定：本轮没有修改任何项目文件{reason}。**\n"
                    "> 下面这段是 Agent 的自述，其中关于「已完成 / 已应用」的说法不成立。\n\n"
                    f"{visible_response}"
                ).strip()
            else:
                reason = f" ({patch_problem})" if patch_problem else ""
                visible_response = (
                    f"> **Platform verdict: no project file was changed in this run{reason}.**\n"
                    "> The report below is the agent's own account; its delivery claims do not hold.\n\n"
                    f"{visible_response}"
                ).strip()

        message = await self._contexts.append_message(
            run_id=run_id,
            role=role,
            task_id=task_id,
            content=visible_response or response,
        )
        await emit("agent.message", message.model_dump(mode="json"))

        result: dict[str, Any] = {output_key: visible_response or response}
        if role == AgentRole.ENGINEER:
            result["patch"] = patch.model_dump(mode="json") if patch else None

        completed = await self._contexts.update_task(
            run_id,
            task_id,
            TaskStatus.COMPLETED,
            result=(visible_response or "Completed")[:500],
        )
        await emit("task.status", completed.model_dump(mode="json"))
        selected_roles = {
            AgentRole(item) for item in state.get("selected_agents", [])
        }
        for next_role in self._next_roles(task_id, selected_roles):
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

    async def _stage_failed(
        self,
        run_id: str,
        task_id: str,
        role: AgentRole,
        output_key: str,
        state: TeamState,
        emit: Emit,
        error: Exception,
        partial: str,
    ) -> dict[str, Any]:
        reason = client_safe_message(error)
        logger.warning(
            "specialist stage failed",
            extra={
                "run_id": run_id,
                "task_id": task_id,
                "role": role.value,
                "project_id": state["project_id"],
                "tenant_id": state["tenant_id"],
                "reason": reason,
                "partial_chars": len(partial),
            },
        )
        note = self._stage_failure_note(role, reason, state["user_request"])
        visible = partial.split("```atoms-patch")[0].strip()
        message = await self._contexts.append_message(
            run_id=run_id,
            role=role,
            task_id=task_id,
            content=f"{visible}\n\n{note}".strip(),
        )
        await emit("agent.message", message.model_dump(mode="json"))
        failed = await self._contexts.update_task(
            run_id, task_id, TaskStatus.FAILED, result=note[:500]
        )
        await emit("task.status", failed.model_dump(mode="json"))
        result: dict[str, Any] = {
            output_key: visible,
            "failures": [{"task_id": task_id, "role": role.value, "message": reason}],
        }
        if role == AgentRole.ENGINEER:
            result["patch"] = None
        return result

    @staticmethod
    def _role_name(role: AgentRole) -> str:
        for item in ROLE_METADATA:
            if item["id"] == role:
                return str(item["name"])
        return role.value

    @classmethod
    def _stage_failure_note(cls, role: AgentRole, reason: str, user_request: str) -> str:
        name = cls._role_name(role)
        if re.search(r"[\u3400-\u9fff]", user_request):
            return (
                f"{name} 阶段未完成：{reason}。这一步没有产出，项目文件没有被修改；"
                "其他阶段的结果已保留，可以只重跑这一步。"
            )
        return (
            f"The {name} stage did not finish: {reason}. It produced no result and no project "
            "files were changed; the other stages are preserved, so only this step needs rerunning."
        )

    @classmethod
    def _failure_summary(cls, failures: list[dict[str, Any]], user_request: str) -> str:
        names = ", ".join(
            cls._role_name(AgentRole(failure["role"])) for failure in failures
        )
        if re.search(r"[\u3400-\u9fff]", user_request):
            return f"注意：本轮 {names} 未完成，上面的内容来自已完成的阶段。"
        return f"Note: {names} did not finish this run; the content above comes from the stages that did."

    @staticmethod
    def _task_response(task: DAGTask) -> AgentTaskResponse:        return AgentTaskResponse(
            id=task.id,
            title=task.title,
            role=task.role,
            dependencies=list(task.dependencies),
        )

    @staticmethod
    def _next_roles(
        task_id: str,
        selected_roles: set[AgentRole],
    ) -> tuple[AgentRole, ...]:
        candidates = {
            "leader_plan": (AgentRole.PRODUCT_MANAGER,),
            "product_spec": (AgentRole.ARCHITECT, AgentRole.UI_DESIGNER),
            "architecture": (AgentRole.ENGINEER,),
            "ui_design": (AgentRole.ENGINEER,),
            "implementation": (AgentRole.QA_ENGINEER,),
            "qa_validation": (AgentRole.TEAM_LEADER,),
        }.get(task_id, ())
        return tuple(role for role in candidates if role in selected_roles)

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
