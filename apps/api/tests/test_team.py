import json

import pytest

from atoms_api.core.errors import UpstreamTimeoutError
from atoms_api.domain.models import AgentRole, AgentTaskResponse, TaskStatus
from atoms_api.services.event_bus import MemoryEventPublisher, ResilientEventPublisher
from atoms_api.services.llm import DemoProvider
from atoms_api.services.shared_context import SharedContextStore
from atoms_api.services.team import TeamOrchestrator
from atoms_api.services.vfs import InMemoryVFS


@pytest.mark.asyncio
async def test_team_leader_routes_only_needed_roles_and_streams_patch() -> None:
    vfs = InMemoryVFS()
    project = await vfs.create_project("Team test")
    contexts = SharedContextStore()
    publisher = MemoryEventPublisher()
    orchestrator = TeamOrchestrator(
        vfs=vfs,
        provider=DemoProvider(),
        context_store=contexts,
        publisher=publisher,
    )

    output = "".join(
        [chunk async for chunk in orchestrator.stream_run(project.id, "Improve the hero")]
    )

    assert "event: team.started" in output
    assert output.count("event: task.created") == 4
    assert output.count("event: agent.started") == 4
    assert "event: patch.proposed" in output
    assert "event: team.answer" in output
    assert "event: team.done" in output
    assert "event: team.error" not in output
    assert {event["data"].get("role") for event in publisher.events if event["event"] == "agent.started"} == {
        "team_leader",
        "ui_designer",
        "engineer",
        "qa_engineer",
    }
    assert not any(event["event"] == "agent.message.delta" for event in publisher.events)

    started_frame = next(
        frame for frame in output.split("\n\n") if frame.startswith("event: team.started")
    )
    run_id = json.loads(started_frame.splitlines()[1].removeprefix("data: "))["run_id"]
    run = await contexts.get_run(run_id)
    assert run.status == "completed"
    assert all(task.status == "completed" for task in run.tasks)
    assert len(run.messages) == 4
    assert run.tasks[1].role == "ui_designer"
    assert run.tasks[2].dependencies == ["ui_design"]
    assert run.tasks[3].dependencies == ["implementation"]


class MissingEngineerAndPatchProvider:
    def __init__(self) -> None:
        self.engineer_calls = 0

    async def stream(self, *, prompt: str, context: dict[str, object]):
        del prompt
        stage = context.get("stage")
        role = context.get("role")
        if stage == "team_route":
            response = (
                "```atoms-route\n"
                '{"summary":"先完善界面方案","reason":"需要 UI 设计",'
                '"agents":["ui_designer"]}\n'
                "```"
            )
        elif role == "ui_designer":
            response = "界面方案已完成。"
        elif role == "engineer":
            self.engineer_calls += 1
            response = (
                "这里是实现思路，但没有补丁。"
                if self.engineer_calls == 1
                else (
                    "已补充可应用的增量修改。\n\n"
                    "```atoms-patch\n"
                    '{"base_version":1,"message":"实现 P1",'
                    '"operations":[{"type":"create","path":"src/p1.js",'
                    '"content":"export const p1 = true"}]}\n'
                    "```"
                )
            )
        else:
            response = "完成。"
        for start in range(0, len(response), 32):
            yield response[start : start + 32]


@pytest.mark.asyncio
async def test_implementation_intent_forces_engineer_and_retries_missing_patch() -> None:
    vfs = InMemoryVFS()
    project = await vfs.create_project("Delivery test")
    contexts = SharedContextStore()
    publisher = MemoryEventPublisher()
    provider = MissingEngineerAndPatchProvider()
    orchestrator = TeamOrchestrator(
        vfs=vfs,
        provider=provider,
        context_store=contexts,
        publisher=publisher,
    )

    output = "".join(
        [chunk async for chunk in orchestrator.stream_run(project.id, "继续做 P1 实现")]
    )

    assert provider.engineer_calls == 2
    assert '"role": "engineer"' in output
    assert "event: patch.proposed" in output
    assert "应用补丁" in output


class StallingEngineerProvider:
    """Every stage answers except the engineer, which times out with no output."""

    async def stream(self, *, prompt: str, context: dict[str, object]):
        del prompt
        stage = context.get("stage")
        role = context.get("role")
        if stage == "team_route":
            response = (
                "```atoms-route\n"
                '{"summary":"先出界面方案再实现","reason":"需要 UI 与实现",'
                '"agents":["ui_designer","engineer"]}\n'
                "```"
            )
        elif role == "engineer":
            raise UpstreamTimeoutError("The model provider sent no output for 180s")
        else:
            response = "界面方案已完成。"
        for start in range(0, len(response), 32):
            yield response[start : start + 32]


@pytest.mark.asyncio
async def test_stalled_specialist_keeps_the_other_stages() -> None:
    vfs = InMemoryVFS()
    project = await vfs.create_project("Timeout test")
    contexts = SharedContextStore()
    orchestrator = TeamOrchestrator(
        vfs=vfs,
        provider=StallingEngineerProvider(),
        context_store=contexts,
        publisher=MemoryEventPublisher(),
    )

    output = "".join(
        [chunk async for chunk in orchestrator.stream_run(project.id, "实现这个页面")]
    )

    # The run still answers with the UI stage's work instead of collapsing into team.error.
    assert "event: team.error" not in output
    assert "event: team.answer" in output
    assert "界面方案已完成" in output
    assert "event: patch.proposed" not in output

    started_frame = next(
        frame for frame in output.split("\n\n") if frame.startswith("event: team.started")
    )
    run_id = json.loads(started_frame.splitlines()[1].removeprefix("data: "))["run_id"]
    run = await contexts.get_run(run_id)
    assert run.status == "failed"
    statuses = {task.id: task.status for task in run.tasks}
    assert statuses["implementation"] == "failed"
    assert statuses["ui_design"] == "completed"

    done_frame = next(
        frame for frame in output.split("\n\n") if frame.startswith("event: team.done")
    )
    assert json.loads(done_frame.splitlines()[1].removeprefix("data: "))["failed_tasks"] == [
        "implementation"
    ]


class NeverPatchingEngineerProvider:
    """An Engineer that reports success in prose and never emits a patch."""

    def __init__(self) -> None:
        self.engineer_calls = 0

    async def stream(self, *, prompt: str, context: dict[str, object]):
        del prompt
        if context.get("stage") == "team_route":
            response = (
                "```atoms-route\n"
                '{"summary":"加上主题切换","reason":"需要实现","agents":["engineer"]}\n'
                "```"
            )
        elif context.get("role") == "engineer":
            self.engineer_calls += 1
            response = "## 已完成\n\n已在导航栏添加主题切换按钮，并写入 localStorage。"
        else:
            response = "完成。"
        for start in range(0, len(response), 32):
            yield response[start : start + 32]


@pytest.mark.asyncio
async def test_engineer_without_a_patch_is_contradicted_even_without_keywords() -> None:
    vfs = InMemoryVFS()
    project = await vfs.create_project("Honesty test")
    contexts = SharedContextStore()
    provider = NeverPatchingEngineerProvider()
    orchestrator = TeamOrchestrator(
        vfs=vfs,
        provider=provider,
        context_store=contexts,
        publisher=MemoryEventPublisher(),
    )

    # "加上…" matched no keyword before, so neither the retry nor the honest note ran and
    # the model's delivery claim reached the user unchallenged.
    output = "".join(
        [chunk async for chunk in orchestrator.stream_run(project.id, "加上暗色/亮色模式")]
    )

    assert provider.engineer_calls == 2
    assert "event: patch.proposed" not in output
    # The verdict leads the reply; appending it left the false claims on top.
    assert "平台判定：本轮没有修改任何项目文件" in output
    assert "没有 atoms-patch 补丁块" in output
    assert (await vfs.get_project(project.id)).version == 1


class FailingPublisher:
    async def publish(self, **_: object) -> None:
        raise OSError("redis unavailable")

    async def close(self) -> None:
        return None


@pytest.mark.asyncio
async def test_event_publisher_degrades_to_memory() -> None:
    fallback = MemoryEventPublisher()
    publisher = ResilientEventPublisher(
        primary=FailingPublisher(),
        fallback=fallback,
        timeout_seconds=0.01,
    )
    await publisher.publish(project_id="p", run_id="r", event="agent.started", data={})
    assert publisher.degraded is True
    assert fallback.events[0]["event"] == "agent.started"


@pytest.mark.asyncio
async def test_task_transitions_are_timestamped_for_thinking_time() -> None:
    contexts = SharedContextStore()
    task = AgentTaskResponse(
        id="leader_plan",
        title="Route request",
        role=AgentRole.TEAM_LEADER,
        dependencies=[],
    )
    await contexts.create_run(
        run_id="run-1",
        project_id="project-1",
        user_request="build a page",
        tasks=[task],
    )

    running = await contexts.update_task("run-1", "leader_plan", TaskStatus.RUNNING)
    assert running.started_at is not None
    assert running.completed_at is None

    completed = await contexts.update_task("run-1", "leader_plan", TaskStatus.COMPLETED)
    assert completed.completed_at is not None
    assert completed.completed_at >= running.started_at
