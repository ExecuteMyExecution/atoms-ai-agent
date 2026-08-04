import pytest

from atoms_runner.config import RunnerSettings
from atoms_runner.models import RunRequest
from atoms_runner.policy import SandboxPolicyError, validate_request


def settings() -> RunnerSettings:
    return RunnerSettings(shared_token="test-token", max_workspace_bytes=20)


def test_accepts_relative_files_and_allowlisted_argv() -> None:
    payload = RunRequest(
        files=[{"path": "src/main.js", "content": "console.log('ok')"}],
        command=["node", "src/main.js"],
    )
    validate_request(payload, settings())


@pytest.mark.parametrize("path", ["../secret", "/etc/passwd", "src/../../secret"])
def test_rejects_paths_that_escape_workspace(path: str) -> None:
    payload = RunRequest(files=[{"path": path, "content": "x"}], command=["node", "x.js"])
    with pytest.raises(SandboxPolicyError):
        validate_request(payload, settings())


def test_rejects_programs_outside_allowlist() -> None:
    payload = RunRequest(files=[], command=["sh", "-c", "id"])
    with pytest.raises(SandboxPolicyError, match="not allowlisted"):
        validate_request(payload, settings())


def test_rejects_oversized_workspace() -> None:
    payload = RunRequest(files=[{"path": "large.txt", "content": "x" * 21}], command=["node"])
    with pytest.raises(SandboxPolicyError, match="total size"):
        validate_request(payload, settings())
