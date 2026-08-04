from dataclasses import dataclass
from typing import Protocol

import httpx

from atoms_api.core.errors import RunnerRejectedError, RunnerUnavailableError
from atoms_api.domain.models import FileRecord


@dataclass(frozen=True)
class RunnerExecution:
    status: str
    exit_code: int | None
    stdout: str
    stderr: str
    duration_ms: int


class RunnerClient(Protocol):
    async def run(
        self,
        *,
        files: list[FileRecord],
        command: list[str],
        timeout_seconds: int,
    ) -> RunnerExecution: ...


class DisabledRunnerClient:
    async def run(
        self,
        *,
        files: list[FileRecord],
        command: list[str],
        timeout_seconds: int,
    ) -> RunnerExecution:
        del files, command, timeout_seconds
        raise RunnerUnavailableError(
            "The isolated runner is disabled; configure RUNNER_URL to enable builds"
        )


class HttpRunnerClient:
    def __init__(self, *, base_url: str, token: str, request_timeout: float) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = token
        self._request_timeout = request_timeout

    async def run(
        self,
        *,
        files: list[FileRecord],
        command: list[str],
        timeout_seconds: int,
    ) -> RunnerExecution:
        payload = {
            "files": [{"path": item.path, "content": item.content} for item in files],
            "command": command,
            "timeout_seconds": timeout_seconds,
        }
        try:
            async with httpx.AsyncClient(timeout=self._request_timeout) as client:
                response = await client.post(
                    f"{self._base_url}/v1/runs",
                    headers={"Authorization": f"Bearer {self._token}"},
                    json=payload,
                )
        except httpx.HTTPError as error:
            raise RunnerUnavailableError() from error

        if response.status_code == 503:
            raise RunnerUnavailableError()
        if response.status_code >= 400:
            detail = response.json().get("detail", "Runner rejected the build request")
            raise RunnerRejectedError(str(detail))
        data = response.json()
        return RunnerExecution(
            status=data["status"],
            exit_code=data.get("exit_code"),
            stdout=data.get("stdout", ""),
            stderr=data.get("stderr", ""),
            duration_ms=data["duration_ms"],
        )
