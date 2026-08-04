import hmac
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException

from atoms_runner.config import RunnerSettings
from atoms_runner.executor import DisabledExecutor, DockerExecutor, Executor
from atoms_runner.jobs import RunnerJobManager
from atoms_runner.models import RunJobResponse, RunRequest, RunResponse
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

    jobs = RunnerJobManager(active_executor)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        await jobs.close()

    app = FastAPI(title="Atoms Isolated Runner", version="0.2.0", lifespan=lifespan)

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

    @app.post(
        "/v1/jobs",
        response_model=RunJobResponse,
        status_code=202,
        dependencies=[Depends(authorize)],
    )
    async def submit_job(payload: RunRequest) -> RunJobResponse:
        try:
            validate_request(payload, active_settings)
        except SandboxPolicyError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return await jobs.submit(payload)

    @app.get(
        "/v1/jobs/{job_id}",
        response_model=RunJobResponse,
        dependencies=[Depends(authorize)],
    )
    async def get_job(job_id: str) -> RunJobResponse:
        try:
            return await jobs.get(job_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="Runner job not found") from error

    @app.delete(
        "/v1/jobs/{job_id}",
        response_model=RunJobResponse,
        dependencies=[Depends(authorize)],
    )
    async def cancel_job(job_id: str) -> RunJobResponse:
        try:
            return await jobs.cancel(job_id)
        except KeyError as error:
            raise HTTPException(status_code=404, detail="Runner job not found") from error

    return app


app = create_app()
