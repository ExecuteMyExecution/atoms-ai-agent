import asyncio
import logging
from dataclasses import dataclass
from typing import Protocol

import httpx

from atoms_api.core.errors import RunnerRejectedError, RunnerUnavailableError
from atoms_api.domain.models import FileRecord

logger = logging.getLogger(__name__)
RUNNER_TERMINAL_STATUSES = {"succeeded", "failed", "timed_out", "cancelled"}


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
        job_id: str | None = None
        try:
            async with httpx.AsyncClient(timeout=self._request_timeout) as client:
                response = await client.post(
                    f"{self._base_url}/v1/jobs",
                    headers={"Authorization": f"Bearer {self._token}"},
                    json=payload,
                )
                self._raise_for_runner_error(response)
                job_id = str(response.json()["id"])
                while True:
                    await asyncio.sleep(0.2)
                    response = await client.get(
                        f"{self._base_url}/v1/jobs/{job_id}",
                        headers={"Authorization": f"Bearer {self._token}"},
                    )
                    self._raise_for_runner_error(response)
                    data = response.json()
                    if data["status"] not in RUNNER_TERMINAL_STATUSES:
                        continue
                    if data["status"] == "cancelled":
                        raise RunnerUnavailableError("The sandbox job was cancelled")
                    result = data.get("result")
                    if not result:
                        raise RunnerUnavailableError(str(data.get("error") or "Runner job failed"))
                    return RunnerExecution(
                        status=result["status"],
                        exit_code=result.get("exit_code"),
                        stdout=result.get("stdout", ""),
                        stderr=result.get("stderr", ""),
                        duration_ms=result["duration_ms"],
                    )
        except asyncio.CancelledError:
            if job_id:
                try:
                    async with httpx.AsyncClient(timeout=5.0) as client:
                        await client.delete(
                            f"{self._base_url}/v1/jobs/{job_id}",
                            headers={"Authorization": f"Bearer {self._token}"},
                        )
                except httpx.HTTPError:
                    logger.warning("Could not cancel remote sandbox job", exc_info=True)
            raise
        except httpx.HTTPError as error:
            raise RunnerUnavailableError() from error

    @staticmethod
    def _raise_for_runner_error(response: httpx.Response) -> None:
        if response.status_code == 503:
            raise RunnerUnavailableError()
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", "Runner rejected the build request")
            except ValueError:
                detail = "Runner rejected the build request"
            raise RunnerRejectedError(str(detail))
