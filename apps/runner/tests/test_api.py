import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from atoms_runner.config import RunnerSettings
from atoms_runner.jobs import RunnerJobManager
from atoms_runner.main import create_app
from atoms_runner.models import RunRequest, RunResponse


class FakeExecutor:
    def __init__(self) -> None:
        self.request: RunRequest | None = None

    async def run(self, payload: RunRequest) -> RunResponse:
        self.request = payload
        return RunResponse(
            status="succeeded",
            exit_code=0,
            stdout="ok\n",
            stderr="",
            duration_ms=12,
        )


class SlowExecutor:
    def __init__(self) -> None:
        self.started = False
        self.cancelled = False

    async def run(self, payload: RunRequest) -> RunResponse:
        del payload
        self.started = True
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            self.cancelled = True
            raise


@pytest.mark.asyncio
async def test_immediate_cancel_converges_before_job_coroutine_starts() -> None:
    manager = RunnerJobManager(SlowExecutor())
    job = await manager.submit(
        RunRequest(files=[], command=["node", "main.js"], timeout_seconds=5)
    )
    cancelled = await manager.cancel(job.id)
    assert cancelled.status == "cancelled"


def test_runner_requires_service_credential_and_returns_structured_result() -> None:
    executor = FakeExecutor()
    app = create_app(
        RunnerSettings(shared_token="test-token", executor_mode="fake"),
        executor=executor,
    )
    with TestClient(app) as client:
        payload = {
            "files": [{"path": "main.js", "content": "console.log('ok')"}],
            "command": ["node", "main.js"],
            "timeout_seconds": 5,
        }
        assert client.post("/v1/runs", json=payload).status_code == 401
        response = client.post(
            "/v1/runs",
            headers={"Authorization": "Bearer test-token"},
            json=payload,
        )
        assert response.status_code == 200
        assert response.json()["status"] == "succeeded"
        assert executor.request is not None


def test_runner_rejects_shell_escape_command_before_execution() -> None:
    executor = FakeExecutor()
    app = create_app(RunnerSettings(shared_token="test-token"), executor=executor)
    with TestClient(app) as client:
        response = client.post(
            "/v1/runs",
            headers={"Authorization": "Bearer test-token"},
            json={"files": [], "command": ["sh", "-c", "id"]},
        )
        assert response.status_code == 422
        assert executor.request is None


def test_background_runner_job_completes_and_exposes_result() -> None:
    app = create_app(
        RunnerSettings(shared_token="test-token", executor_mode="fake"),
        executor=FakeExecutor(),
    )
    headers = {"Authorization": "Bearer test-token"}
    payload = {
        "files": [{"path": "main.js", "content": "console.log('ok')"}],
        "command": ["node", "main.js"],
        "timeout_seconds": 5,
    }
    with TestClient(app) as client:
        response = client.post("/v1/jobs", headers=headers, json=payload)
        assert response.status_code == 202
        job_id = response.json()["id"]
        for _ in range(50):
            job = client.get(f"/v1/jobs/{job_id}", headers=headers).json()
            if job["status"] == "succeeded":
                break
            time.sleep(0.01)
        assert job["result"]["stdout"] == "ok\n"


def test_background_runner_job_can_be_cancelled() -> None:
    executor = SlowExecutor()
    app = create_app(
        RunnerSettings(shared_token="test-token", executor_mode="fake"),
        executor=executor,
    )
    headers = {"Authorization": "Bearer test-token"}
    payload = {
        "files": [{"path": "main.js", "content": "while (true) {}"}],
        "command": ["node", "main.js"],
        "timeout_seconds": 30,
    }
    with TestClient(app) as client:
        job_id = client.post("/v1/jobs", headers=headers, json=payload).json()["id"]
        for _ in range(50):
            if executor.started:
                break
            time.sleep(0.01)
        response = client.delete(f"/v1/jobs/{job_id}", headers=headers)
        assert response.status_code == 200
        assert response.json()["status"] == "cancelled"
        assert executor.cancelled is True
