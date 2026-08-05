import pytest
from fastapi.testclient import TestClient

from atoms_api.core.config import Settings
from atoms_api.core.errors import VersionConflictError
from atoms_api.main import create_app
from atoms_api.services.build import BuildService
from atoms_api.services.runner import RunnerExecution
from atoms_api.services.vfs import InMemoryVFS


class FakeRunnerClient:
    def __init__(self) -> None:
        self.files = []
        self.command: list[str] = []

    async def run(self, *, files, command, timeout_seconds):
        self.files = files
        self.command = command
        assert timeout_seconds <= 120
        return RunnerExecution(
            status="succeeded",
            exit_code=0,
            stdout="build ok\n",
            stderr="",
            duration_ms=15,
        )


@pytest.mark.asyncio
async def test_build_service_applies_tenant_and_version_boundary(seed_workspace) -> None:
    vfs = InMemoryVFS()
    project = await vfs.create_project("Build", tenant_id="tenant-a")
    seeded = await seed_workspace(vfs, project, tenant_id="tenant-a")
    runner = FakeRunnerClient()
    service = BuildService(vfs=vfs, runner=runner)

    result = await service.build(
        tenant_id="tenant-a",
        project_id=project.id,
        expected_version=seeded.version,
        command=["node", "src/main.js"],
        timeout_seconds=10,
    )
    assert result.status == "succeeded"
    assert result.project_version == seeded.version
    assert runner.command == ["node", "src/main.js"]
    assert runner.files
    with pytest.raises(VersionConflictError):
        await service.build(
            tenant_id="tenant-a",
            project_id=project.id,
            expected_version=seeded.version + 1,
            command=["node", "src/main.js"],
            timeout_seconds=10,
        )


def test_build_http_contract_and_disabled_default() -> None:
    fake = FakeRunnerClient()
    app = create_app(
        Settings(llm_provider="demo", event_bus_mode="memory"),
        runner_client=fake,
    )
    with TestClient(app) as client:
        project = client.get("/api/v1/projects").json()[0]
        response = client.post(
            "/api/v1/builds",
            json={
                "project_id": project["id"],
                "expected_version": project["version"],
                "command": ["node", "src/main.js"],
                "timeout_seconds": 10,
            },
        )
        assert response.status_code == 201
        assert response.json()["stdout"] == "build ok\n"
        assert client.get("/api/v1/builds").json()[0]["id"] == response.json()["id"]

    disabled = create_app(Settings(llm_provider="demo", event_bus_mode="memory"))
    with TestClient(disabled) as client:
        project = client.get("/api/v1/projects").json()[0]
        response = client.post(
            "/api/v1/builds",
            json={
                "project_id": project["id"],
                "expected_version": project["version"],
                "command": ["node", "src/main.js"],
            },
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "runner_unavailable"
