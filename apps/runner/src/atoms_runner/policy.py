from pathlib import PurePosixPath

from atoms_runner.config import RunnerSettings
from atoms_runner.models import RunRequest


class SandboxPolicyError(ValueError):
    pass


def validate_request(payload: RunRequest, settings: RunnerSettings) -> None:
    if len(payload.files) > settings.max_files:
        raise SandboxPolicyError(f"File count exceeds the limit of {settings.max_files}")

    seen: set[str] = set()
    total_bytes = 0
    for item in payload.files:
        path = PurePosixPath(item.path.replace("\\", "/"))
        if path.is_absolute() or not path.parts or any(part in {"", ".", ".."} for part in path.parts):
            raise SandboxPolicyError(f"Unsafe workspace path: {item.path}")
        normalized = path.as_posix()
        if normalized in seen:
            raise SandboxPolicyError(f"Duplicate workspace path: {normalized}")
        seen.add(normalized)
        size = len(item.content.encode("utf-8"))
        if size > settings.max_file_bytes:
            raise SandboxPolicyError(f"File exceeds the size limit: {normalized}")
        total_bytes += size
    if total_bytes > settings.max_workspace_bytes:
        raise SandboxPolicyError("Workspace exceeds the total size limit")

    if payload.command[0] not in settings.allowed_program_set:
        raise SandboxPolicyError(f"Program is not allowlisted: {payload.command[0]}")
