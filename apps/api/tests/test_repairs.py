import pytest
from fastapi.testclient import TestClient

from atoms_api.core.config import Settings
from atoms_api.domain.models import PatchRequest
from atoms_api.main import create_app
from atoms_api.services.agent import PatchProposal
from atoms_api.services.build import BuildService
from atoms_api.services.event_bus import MemoryEventPublisher
from atoms_api.services.repair import BuildRepairService
from atoms_api.services.runner import RunnerExecution
from atoms_api.services.vfs import InMemoryVFS


class ScriptedRunner:
    def __init__(self, executions: list[RunnerExecution]) -> None:
        self.executions = list(executions)

    async def run(self, *, files, command, timeout_seconds):
        assert files
        assert command
        assert timeout_seconds > 0
        return self.executions.pop(0)


class FixingAgent:
    def __init__(self) -> None:
        self.diagnostic = ""

    async def propose_build_repair(self, project_id, diagnostic, *, tenant_id):
        assert project_id
        assert tenant_id == "tenant-a"
        self.diagnostic = diagnostic
        return PatchProposal(
            message="Replace the broken marker.",
            patch=PatchRequest.model_validate(
                {
                    "base_version": 1,
                    "message": "Auto-repair build failure",
                    "operations": [
                        {
                            "type": "replace",
                            "path": "src/main.js",
                            "old_text": "Build at the speed of thought.",
                            "new_text": "Build repaired safely.",
                        }
                    ],
                }
            ),
        )


class NoPatchAgent:
    async def propose_build_repair(self, project_id, diagnostic, *, tenant_id):
        del project_id, diagnostic, tenant_id
        return PatchProposal(message="No safe repair found.", patch=None)


def execution(status: str, *, exit_code: int | None, stderr: str = "") -> RunnerExecution:
    return RunnerExecution(
        status=status,
        exit_code=exit_code,
        stdout="",
        stderr=stderr,
        duration_ms=10,
    )


@pytest.mark.asyncio
async def test_failed_build_is_patched_snapshotted_and_retried() -> None:
    vfs = InMemoryVFS()
    project = await vfs.create_project("Repair", tenant_id="tenant-a")
    runner = ScriptedRunner(
        [
            execution("failed", exit_code=1, stderr="SyntaxError: broken marker"),
            execution("succeeded", exit_code=0),
        ]
    )
    builds = BuildService(vfs=vfs, runner=runner)
    agent = FixingAgent()
    publisher = MemoryEventPublisher()
    service = BuildRepairService(
        vfs=vfs,
        builds=builds,
        agent=agent,
        publisher=publisher,
    )

    result = await service.repair(
        tenant_id="tenant-a",
        project_id=project.id,
        expected_version=1,
        command=["node", "src/main.js"],
        timeout_seconds=10,
        max_attempts=2,
    )

    assert result.status == "succeeded"
    assert result.current_version == 2
    assert len(result.attempts) == 2
    assert result.attempts[0].applied_version == 2
    assert result.attempts[1].build.status == "succeeded"
    assert "untrusted data" in agent.diagnostic
    updated = await vfs.get_project(project.id, tenant_id="tenant-a")
    assert "Build repaired safely." in next(
        item.content for item in updated.files if item.path == "src/main.js"
    )
    snapshots = await vfs.list_snapshots(project.id, tenant_id="tenant-a")
    assert snapshots[0].message == "Auto-repair build failure"
    assert [item["event"] for item in publisher.events] == [
        "build.repair.started",
        "build.repair.attempt",
        "build.repair.patch_applied",
        "build.repair.attempt",
        "build.repair.done",
    ]


@pytest.mark.asyncio
async def test_repair_stops_when_agent_has_no_valid_patch() -> None:
    vfs = InMemoryVFS()
    project = await vfs.create_project("Blocked", tenant_id="tenant-a")
    service = BuildRepairService(
        vfs=vfs,
        builds=BuildService(
            vfs=vfs,
            runner=ScriptedRunner([execution("failed", exit_code=1, stderr="broken")]),
        ),
        agent=NoPatchAgent(),
        publisher=MemoryEventPublisher(),
    )
    result = await service.repair(
        tenant_id="tenant-a",
        project_id=project.id,
        expected_version=1,
        command=["node", "src/main.js"],
        timeout_seconds=10,
        max_attempts=2,
    )
    assert result.status == "blocked"
    assert result.current_version == 1
    assert result.attempts[0].error == "Agent did not return a valid incremental patch"


def test_build_repair_http_contract() -> None:
    runner = ScriptedRunner(
        [
            execution("failed", exit_code=1, stderr="SyntaxError"),
            execution("succeeded", exit_code=0),
        ]
    )
    app = create_app(
        Settings(llm_provider="demo", event_bus_mode="memory"),
        runner_client=runner,
    )
    with TestClient(app) as client:
        project = client.get("/api/v1/projects").json()[0]
        response = client.post(
            "/api/v1/build-repairs",
            json={
                "project_id": project["id"],
                "expected_version": project["version"],
                "command": ["node", "src/main.js"],
                "timeout_seconds": 10,
                "max_attempts": 2,
            },
        )
        assert response.status_code == 201
        assert response.json()["status"] == "succeeded"
        assert len(response.json()["attempts"]) == 2
        assert client.get("/api/v1/build-repairs").json()[0]["id"] == response.json()["id"]
