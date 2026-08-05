import asyncio
import hashlib
from collections.abc import Iterable
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import PurePosixPath
from uuid import uuid4

from atoms_api.core.errors import NotFoundError, PatchConflictError, VersionConflictError
from atoms_api.domain.models import (
    FileRecord,
    PatchOperation,
    PatchRequest,
    ProjectResponse,
    ProjectSummary,
    SnapshotResponse,
)

DEFAULT_FILES = {
    "index.html": """<!doctype html>
<html lang=\"en\">
  <head><meta charset=\"UTF-8\" /><meta name=\"viewport\" content=\"width=device-width\" /></head>
  <body><main id=\"app\"></main></body>
</html>
""",
    "src/main.js": """const app = document.querySelector('#app');
app.innerHTML = `
  <section class=\"hero\">
    <span class=\"eyebrow\">ATOMS / LIVE</span>
    <h1>Build at the speed of thought.</h1>
    <p>Ask the AI agent to evolve this project, then preview every safe incremental change.</p>
    <button id=\"launch\">Create something</button>
  </section>
`;

document.querySelector('#launch').addEventListener('click', () => {
  document.querySelector('#launch').textContent = 'Ready to build';
});
""",
    "src/styles.css": """:root { color-scheme: dark; font-family: Inter, ui-sans-serif, system-ui, sans-serif; background: #090b0f; color: #f6f7fb; }
* { box-sizing: border-box; }
body { margin: 0; min-height: 100vh; display: grid; place-items: center; background: radial-gradient(circle at 70% 20%, #1d2641 0, #090b0f 42%); }
.hero { width: min(720px, 90vw); padding: 64px; border: 1px solid #293047; border-radius: 28px; background: rgba(13, 16, 24, .82); box-shadow: 0 40px 100px #0008; }
.eyebrow { font: 12px ui-monospace, monospace; letter-spacing: .16em; color: #8da2ff; }
h1 { margin: 18px 0; max-width: 600px; font-size: clamp(42px, 8vw, 76px); line-height: .96; letter-spacing: -.055em; }
p { max-width: 560px; color: #aeb6ca; font-size: 18px; line-height: 1.6; }
button { margin-top: 20px; padding: 14px 20px; border: 0; border-radius: 12px; background: #a8ff78; color: #10200a; font-weight: 700; cursor: pointer; }
""",
}

DEFAULT_TENANT_ID = "local-tenant"


def content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def normalize_path(raw_path: str) -> str:
    path = PurePosixPath(raw_path.replace("\\", "/"))
    if path.is_absolute() or not path.parts or any(part in {"", ".", ".."} for part in path.parts):
        raise PatchConflictError(f"Unsafe file path: {raw_path!r}")
    normalized = str(path)
    if normalized.startswith(".atoms/"):
        raise PatchConflictError("The .atoms namespace is reserved")
    return normalized


@dataclass
class Snapshot:
    id: str
    version: int
    message: str
    created_at: datetime
    files: dict[str, str]


def apply_operations(
    files: dict[str, str], operations: Iterable[PatchOperation]
) -> dict[str, str]:
    """Apply a patch to a file map, or raise without touching the input.

    Shared by the in-memory and PostgreSQL adapters so both enforce identical
    incremental-edit rules.
    """
    next_files = deepcopy(files)
    for operation in operations:
        path = normalize_path(operation.path)
        if operation.type == "create":
            if path in next_files:
                raise PatchConflictError(f"Cannot create existing file: {path}")
            next_files[path] = operation.content
        elif operation.type == "replace":
            if path not in next_files:
                raise PatchConflictError(f"Cannot edit missing file: {path}")
            occurrences = next_files[path].count(operation.old_text)
            if occurrences != 1:
                raise PatchConflictError(
                    f"Expected exactly one matching fragment in {path}, found {occurrences}"
                )
            next_files[path] = next_files[path].replace(
                operation.old_text, operation.new_text, 1
            )
        else:
            if path not in next_files:
                raise PatchConflictError(f"Cannot delete missing file: {path}")
            if (
                operation.expected_sha256
                and content_hash(next_files[path]) != operation.expected_sha256
            ):
                raise PatchConflictError(f"Content hash mismatch for {path}")
            del next_files[path]
    return next_files


def project_response(
    *, project_id: str, tenant_id: str, name: str, version: int, files: dict[str, str]
) -> ProjectResponse:
    return ProjectResponse(
        id=project_id,
        tenant_id=tenant_id,
        name=name,
        version=version,
        files=[
            FileRecord(path=path, content=content, sha256=content_hash(content))
            for path, content in sorted(files.items())
        ],
    )


@dataclass
class Project:
    id: str
    tenant_id: str
    name: str
    version: int = 1
    files: dict[str, str] = field(default_factory=dict)
    snapshots: list[Snapshot] = field(default_factory=list)


class InMemoryVFS:
    """Transactional stage-one VFS; replace with a Postgres/S3 adapter later."""

    def __init__(self) -> None:
        self._projects: dict[str, Project] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def create_project(
        self, name: str, *, tenant_id: str = DEFAULT_TENANT_ID
    ) -> ProjectResponse:
        project_id = uuid4().hex
        project = Project(
            id=project_id,
            tenant_id=tenant_id,
            name=name,
            files=deepcopy(DEFAULT_FILES),
        )
        project.snapshots.append(self._snapshot(project, "Initial project"))
        self._projects[project_id] = project
        self._locks[project_id] = asyncio.Lock()
        return self._response(project)

    async def list_projects(
        self, *, tenant_id: str = DEFAULT_TENANT_ID
    ) -> list[ProjectSummary]:
        return [
            ProjectSummary(
                id=project.id,
                tenant_id=project.tenant_id,
                name=project.name,
                version=project.version,
                file_count=len(project.files),
            )
            for project in self._projects.values()
            if project.tenant_id == tenant_id
        ]

    async def get_project(
        self, project_id: str, *, tenant_id: str = DEFAULT_TENANT_ID
    ) -> ProjectResponse:
        return self._response(self._get(project_id, tenant_id))

    async def get_file(
        self, project_id: str, path: str, *, tenant_id: str = DEFAULT_TENANT_ID
    ) -> FileRecord:
        project = self._get(project_id, tenant_id)
        safe_path = normalize_path(path)
        if safe_path not in project.files:
            raise NotFoundError(f"File not found: {safe_path}")
        content = project.files[safe_path]
        return FileRecord(path=safe_path, content=content, sha256=content_hash(content))

    async def apply_patch(
        self,
        project_id: str,
        patch: PatchRequest,
        *,
        tenant_id: str = DEFAULT_TENANT_ID,
    ) -> ProjectResponse:
        project = self._get(project_id, tenant_id)
        async with self._locks[project_id]:
            if patch.base_version != project.version:
                raise VersionConflictError(patch.base_version, project.version)

            next_files = apply_operations(project.files, patch.operations)

            project.files = next_files
            project.version += 1
            project.snapshots.append(self._snapshot(project, patch.message))
            return self._response(project)

    async def list_snapshots(
        self, project_id: str, *, tenant_id: str = DEFAULT_TENANT_ID
    ) -> list[SnapshotResponse]:
        project = self._get(project_id, tenant_id)
        return [
            SnapshotResponse(
                id=snapshot.id,
                version=snapshot.version,
                message=snapshot.message,
                created_at=snapshot.created_at,
            )
            for snapshot in reversed(project.snapshots)
        ]

    async def rollback(
        self,
        project_id: str,
        snapshot_id: str,
        *,
        tenant_id: str = DEFAULT_TENANT_ID,
    ) -> ProjectResponse:
        project = self._get(project_id, tenant_id)
        async with self._locks[project_id]:
            target = next((item for item in project.snapshots if item.id == snapshot_id), None)
            if target is None:
                raise NotFoundError(f"Snapshot not found: {snapshot_id}")
            project.files = deepcopy(target.files)
            project.version += 1
            project.snapshots.append(self._snapshot(project, f"Rollback to version {target.version}"))
            return self._response(project)

    def _get(self, project_id: str, tenant_id: str) -> Project:
        try:
            project = self._projects[project_id]
        except KeyError as error:
            raise NotFoundError(f"Project not found: {project_id}") from error
        if project.tenant_id != tenant_id:
            raise NotFoundError(f"Project not found: {project_id}")
        return project

    @staticmethod
    def _snapshot(project: Project, message: str) -> Snapshot:
        return Snapshot(
            id=uuid4().hex,
            version=project.version,
            message=message,
            created_at=datetime.now(UTC),
            files=deepcopy(project.files),
        )

    @staticmethod
    def _response(project: Project) -> ProjectResponse:
        return project_response(
            project_id=project.id,
            tenant_id=project.tenant_id,
            name=project.name,
            version=project.version,
            files=project.files,
        )
