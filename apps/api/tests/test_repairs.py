import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from atoms_api.core.config import Settings
from atoms_api.domain.models import PatchRequest
from atoms_api.main import create_app
from atoms_api.services.agent import PatchProposal
from atoms_api.services.build import BuildService
from atoms_api.services.event_bus import MemoryEventPublisher
from atoms_api.services.repair import BuildRepairService
from atoms_api.services.repair_jobs import BuildRepairJobManager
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


def seeded_project(client: TestClient) -> dict:
    """Give the app's starting project some files; a new project is empty."""
    project = client.get("/api/v1/projects").json()[0]
    response = client.post(
        f"/api/v1/projects/{project['id']}/patches",
        json={
            "base_version": project["version"],
            "message": "Seed workspace",
            "operations": [
                {
                    "type": "create",
                    "path": "src/main.js",
                    "content": "document.querySelector('#app').textContent = 'ok';",
                }
            ],
        },
    )
    assert response.status_code in (200, 201)
    return response.json()


class BlockingRunner:
    def __init__(self) -> None:
        self.started = False
        self.cancelled = False

    async def run(self, *, files, command, timeout_seconds):
        del files, command, timeout_seconds
        self.started = True
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            self.cancelled = True
            raise


class BlockingRepairService:
    async def repair(self, **kwargs):
        del kwargs
        await asyncio.sleep(3600)


class FixingAgent:
    def __init__(self, base_version: int = 1) -> None:
        self.diagnostic = ""
        self.base_version = base_version

    async def propose_build_repair(self, project_id, diagnostic, *, tenant_id):
        assert project_id
        assert tenant_id == "tenant-a"
        self.diagnostic = diagnostic
        return PatchProposal(
            message="Replace the broken marker.",
            patch=PatchRequest.model_validate(
                {
                    "base_version": self.base_version,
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
async def test_immediate_repair_cancel_converges_before_job_coroutine_starts() -> None:
    manager = BuildRepairJobManager(
        repairs=BlockingRepairService(),  # type: ignore[arg-type]
        publisher=MemoryEventPublisher(),
    )
    job = await manager.submit(
        tenant_id="tenant-a",
        project_id="project-a",
        expected_version=1,
        command=["node", "src/main.js"],
        timeout_seconds=10,
        max_attempts=2,
    )
    cancelled = await manager.cancel(job.id, tenant_id="tenant-a")
    assert cancelled.status == "cancelled"


@pytest.mark.asyncio
async def test_failed_build_is_patched_snapshotted_and_retried(seed_workspace) -> None:
    vfs = InMemoryVFS()
    project = await vfs.create_project("Repair", tenant_id="tenant-a")
    seeded = await seed_workspace(vfs, project, tenant_id="tenant-a")
    runner = ScriptedRunner(
        [
            execution("failed", exit_code=1, stderr="SyntaxError: broken marker"),
            execution("succeeded", exit_code=0),
        ]
    )
    builds = BuildService(vfs=vfs, runner=runner)
    agent = FixingAgent(seeded.version)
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
        expected_version=seeded.version,
        command=["node", "src/main.js"],
        timeout_seconds=10,
        max_attempts=2,
    )

    assert result.status == "succeeded"
    assert result.current_version == seeded.version + 1
    assert len(result.attempts) == 2
    assert result.attempts[0].applied_version == seeded.version + 1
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
async def test_repair_stops_when_agent_has_no_valid_patch(seed_workspace) -> None:
    vfs = InMemoryVFS()
    project = await vfs.create_project("Blocked", tenant_id="tenant-a")
    seeded = await seed_workspace(vfs, project, tenant_id="tenant-a")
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
        expected_version=seeded.version,
        command=["node", "src/main.js"],
        timeout_seconds=10,
        max_attempts=2,
    )
    assert result.status == "blocked"
    assert result.current_version == seeded.version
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
        project = seeded_project(client)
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


def test_background_build_repair_job_completes() -> None:
    app = create_app(
        Settings(llm_provider="demo", event_bus_mode="memory"),
        runner_client=ScriptedRunner([execution("succeeded", exit_code=0)]),
    )
    with TestClient(app) as client:
        project = seeded_project(client)
        response = client.post(
            "/api/v1/build-repair-jobs",
            json={
                "project_id": project["id"],
                "expected_version": project["version"],
                "command": ["node", "src/main.js"],
                "timeout_seconds": 10,
                "max_attempts": 2,
            },
        )
        assert response.status_code == 202
        job_id = response.json()["id"]
        for _ in range(50):
            job = client.get(f"/api/v1/build-repair-jobs/{job_id}").json()
            if job["status"] == "succeeded":
                break
            time.sleep(0.01)
        assert job["run"]["status"] == "succeeded"
        assert client.get("/api/v1/build-repair-jobs").json()[0]["id"] == job_id


def test_background_build_repair_job_cancels_active_runner() -> None:
    runner = BlockingRunner()
    app = create_app(
        Settings(llm_provider="demo", event_bus_mode="memory"),
        runner_client=runner,
    )
    with TestClient(app) as client:
        project = seeded_project(client)
        job_id = client.post(
            "/api/v1/build-repair-jobs",
            json={
                "project_id": project["id"],
                "expected_version": project["version"],
                "command": ["node", "src/main.js"],
                "timeout_seconds": 30,
                "max_attempts": 2,
            },
        ).json()["id"]
        for _ in range(50):
            if runner.started:
                break
            time.sleep(0.01)
        response = client.delete(f"/api/v1/build-repair-jobs/{job_id}")
        assert response.status_code == 200
        assert response.json()["status"] == "cancelled"
        assert runner.cancelled is True
