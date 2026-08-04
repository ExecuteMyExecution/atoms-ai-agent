from fastapi.testclient import TestClient

from atoms_runner.config import RunnerSettings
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
