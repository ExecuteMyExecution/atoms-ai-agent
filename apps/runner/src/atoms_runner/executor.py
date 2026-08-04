import asyncio
import io
import logging
import tarfile
from time import monotonic
from typing import Protocol

from atoms_runner.config import RunnerSettings
from atoms_runner.models import RunRequest, RunResponse

logger = logging.getLogger(__name__)


class Executor(Protocol):
    async def run(self, payload: RunRequest) -> RunResponse: ...


class DisabledExecutor:
    async def run(self, payload: RunRequest) -> RunResponse:
        del payload
        raise RuntimeError("Docker sandbox execution is disabled")


def _workspace_archive(payload: RunRequest) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for item in payload.files:
            content = item.content.encode("utf-8")
            info = tarfile.TarInfo(item.path.replace("\\", "/"))
            info.size = len(content)
            info.mode = 0o600
            info.uid = 1000
            info.gid = 1000
            archive.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


def _decode_output(value: bytes | None, limit: int) -> str:
    if not value:
        return ""
    truncated = len(value) > limit
    output = value[:limit].decode("utf-8", errors="replace")
    return output + ("\n[output truncated]" if truncated else "")


class DockerExecutor:
    def __init__(self, settings: RunnerSettings) -> None:
        import docker

        self._settings = settings
        self._client = docker.from_env()

    async def run(self, payload: RunRequest) -> RunResponse:
        started = monotonic()
        workspace_megabytes = max(16, self._settings.max_workspace_bytes // (1024 * 1024) + 8)
        container = await asyncio.to_thread(
            self._client.containers.create,
            self._settings.sandbox_image,
            command=["sh", "-c", "while true; do sleep 3600; done"],
            user="1000:1000",
            working_dir="/workspace",
            network_disabled=True,
            read_only=True,
            cap_drop=["ALL"],
            security_opt=["no-new-privileges:true"],
            mem_limit=self._settings.memory_bytes,
            nano_cpus=self._settings.nano_cpus,
            pids_limit=self._settings.pids_limit,
            init=True,
            environment={"HOME": "/tmp", "CI": "1"},
            tmpfs={
                "/workspace": (
                    f"rw,nosuid,nodev,noexec,size={workspace_megabytes}m,mode=0700,uid=1000,gid=1000"
                ),
                "/tmp": "rw,nosuid,nodev,noexec,size=64m,mode=0700,uid=1000,gid=1000",
            },
            labels={"atoms.sandbox": "true"},
            detach=True,
            stdin_open=False,
            tty=False,
        )
        try:
            await asyncio.to_thread(container.start)
            archive = _workspace_archive(payload)
            uploaded = await asyncio.to_thread(container.put_archive, "/workspace", archive)
            if not uploaded:
                raise RuntimeError("Could not upload workspace to sandbox")

            execution = asyncio.create_task(
                asyncio.to_thread(
                    container.exec_run,
                    payload.command,
                    workdir="/workspace",
                    user="1000:1000",
                    demux=True,
                    environment={"HOME": "/tmp", "CI": "1"},
                )
            )
            try:
                result = await asyncio.wait_for(execution, timeout=payload.timeout_seconds)
            except TimeoutError:
                await asyncio.to_thread(container.kill)
                return RunResponse(
                    status="timed_out",
                    exit_code=None,
                    stdout="",
                    stderr=f"Execution exceeded {payload.timeout_seconds} seconds",
                    duration_ms=int((monotonic() - started) * 1000),
                )

            stdout, stderr = result.output
            return RunResponse(
                status="succeeded" if result.exit_code == 0 else "failed",
                exit_code=result.exit_code,
                stdout=_decode_output(stdout, self._settings.max_output_bytes),
                stderr=_decode_output(stderr, self._settings.max_output_bytes),
                duration_ms=int((monotonic() - started) * 1000),
            )
        finally:
            try:
                await asyncio.to_thread(container.remove, force=True)
            except Exception:
                logger.warning("Could not remove sandbox container", exc_info=True)
