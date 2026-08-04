import json

import pytest

from atoms_api.services.event_bus import MemoryEventPublisher, ResilientEventPublisher
from atoms_api.services.llm import DemoProvider
from atoms_api.services.shared_context import SharedContextStore
from atoms_api.services.team import TeamOrchestrator
from atoms_api.services.vfs import InMemoryVFS


@pytest.mark.asyncio
async def test_team_workflow_streams_all_roles_tasks_handoffs_and_patch() -> None:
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
    assert output.count("event: task.created") == 7
    assert output.count("event: agent.started") == 7
    assert output.count("event: agent.communication") == 7
    assert "event: patch.proposed" in output
    assert "event: team.done" in output
    assert "event: team.error" not in output
    assert {event["data"].get("role") for event in publisher.events if event["event"] == "agent.started"} == {
        "team_leader",
        "product_manager",
        "architect",
        "ui_designer",
        "engineer",
        "qa_engineer",
    }

    started_frame = next(
        frame for frame in output.split("\n\n") if frame.startswith("event: team.started")
    )
    run_id = json.loads(started_frame.splitlines()[1].removeprefix("data: "))["run_id"]
    run = await contexts.get_run(run_id)
    assert run.status == "completed"
    assert all(task.status == "completed" for task in run.tasks)
    assert len(run.messages) == 7
    assert run.tasks[3].dependencies == ["product_spec"]
    assert run.tasks[4].dependencies == ["architecture", "ui_design"]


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
