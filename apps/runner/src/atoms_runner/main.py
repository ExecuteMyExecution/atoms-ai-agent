import hmac

from fastapi import Depends, FastAPI, Header, HTTPException

from atoms_runner.config import RunnerSettings
from atoms_runner.executor import DisabledExecutor, DockerExecutor, Executor
from atoms_runner.models import RunRequest, RunResponse
from atoms_runner.policy import SandboxPolicyError, validate_request


def create_app(
    settings: RunnerSettings | None = None,
    executor: Executor | None = None,
) -> FastAPI:
    active_settings = settings or RunnerSettings()
    if active_settings.executor_mode == "docker" and not active_settings.shared_token:
        raise RuntimeError("RUNNER_SHARED_TOKEN is required")
    active_executor = executor
    if active_executor is None:
        active_executor = (
            DockerExecutor(active_settings)
            if active_settings.executor_mode == "docker"
            else DisabledExecutor()
        )

    app = FastAPI(title="Atoms Isolated Runner", version="0.1.0")

    async def authorize(authorization: str | None = Header(default=None)) -> None:
        if not active_settings.shared_token:
            raise HTTPException(status_code=503, detail="Runner credential is not configured")
        expected = f"Bearer {active_settings.shared_token}"
        if authorization is None or not hmac.compare_digest(authorization, expected):
            raise HTTPException(status_code=401, detail="Invalid runner credential")

    @app.get("/health")
    async def health() -> dict[str, str | bool]:
        return {
            "status": "ok",
            "executor": active_settings.executor_mode,
            "ready": active_settings.executor_mode == "docker",
        }

    @app.post("/v1/runs", response_model=RunResponse, dependencies=[Depends(authorize)])
    async def run(payload: RunRequest) -> RunResponse:
        try:
            validate_request(payload, active_settings)
        except SandboxPolicyError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        try:
            return await active_executor.run(payload)
        except RuntimeError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    return app


app = create_app()
