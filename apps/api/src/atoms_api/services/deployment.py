import asyncio
import re
from datetime import UTC, datetime
from io import BytesIO
from typing import Protocol
from uuid import uuid4

from atoms_api.core.errors import AtomsError, NotFoundError, VersionConflictError
from atoms_api.domain.models import DeploymentResponse
from atoms_api.services.degradation import DegradationLatch
from atoms_api.services.vfs import InMemoryVFS

PREVIEW_CSP = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "img-src data: blob:; font-src data:; connect-src 'none'; media-src data: blob:; "
    "frame-src 'none'; base-uri 'none'; form-action 'none'"
)


class ArtifactStore(Protocol):
    async def put(self, key: str, content: bytes) -> None: ...

    async def get(self, key: str) -> bytes: ...


class InMemoryArtifactStore:
    def __init__(self) -> None:
        self._objects: dict[str, bytes] = {}
        self._lock = asyncio.Lock()

    async def put(self, key: str, content: bytes) -> None:
        async with self._lock:
            self._objects[key] = content

    async def get(self, key: str) -> bytes:
        async with self._lock:
            try:
                return self._objects[key]
            except KeyError as error:
                raise NotFoundError("Deployment artifact not found") from error


class MinioArtifactStore:
    def __init__(
        self,
        *,
        endpoint: str,
        access_key: str,
        secret_key: str,
        bucket: str,
    ) -> None:
        from minio import Minio

        secure = endpoint.startswith("https://")
        host = endpoint.removeprefix("https://").removeprefix("http://").rstrip("/")
        self._client = Minio(
            host,
            access_key=access_key,
            secret_key=secret_key,
            secure=secure,
        )
        self._bucket = bucket
        self._bucket_ready = False
        self._lock = asyncio.Lock()

    async def _ensure_bucket(self) -> None:
        async with self._lock:
            if self._bucket_ready:
                return
            exists = await asyncio.to_thread(self._client.bucket_exists, self._bucket)
            if not exists:
                await asyncio.to_thread(self._client.make_bucket, self._bucket)
            self._bucket_ready = True

    async def put(self, key: str, content: bytes) -> None:
        await self._ensure_bucket()
        await asyncio.to_thread(
            self._client.put_object,
            self._bucket,
            key,
            BytesIO(content),
            len(content),
            content_type="text/html; charset=utf-8",
        )

    async def get(self, key: str) -> bytes:
        await self._ensure_bucket()

        def read_object() -> bytes:
            response = self._client.get_object(self._bucket, key)
            try:
                return response.read()
            finally:
                response.close()
                response.release_conn()

        return await asyncio.to_thread(read_object)


class ResilientArtifactStore:
    """Keeps deployments working during a storage outage without hiding it."""

    def __init__(
        self,
        *,
        primary: ArtifactStore,
        fallback: ArtifactStore,
        retry_after_seconds: float = 30.0,
    ) -> None:
        self._primary = primary
        self._fallback = fallback
        self._latch = DegradationLatch(
            "MinIO artifact store", retry_after_seconds=retry_after_seconds
        )

    @property
    def degraded(self) -> bool:
        return self._latch.degraded

    def status(self) -> dict[str, object]:
        return self._latch.status()

    async def put(self, key: str, content: bytes) -> None:
        await self._fallback.put(key, content)
        if not self._latch.should_try_primary():
            return
        try:
            await self._primary.put(key, content)
        except Exception as error:  # noqa: BLE001 - storage outage must preserve local development
            self._latch.record_failure(error)
            return
        self._latch.record_success()

    async def get(self, key: str) -> bytes:
        if self._latch.should_try_primary():
            try:
                content = await self._primary.get(key)
            except NotFoundError:
                # A missing object is an answer, not an outage.
                raise
            except Exception as error:  # noqa: BLE001 - storage outage must preserve local development
                self._latch.record_failure(error)
            else:
                self._latch.record_success()
                return content
        return await self._fallback.get(key)


def artifact_store_degraded(store: ArtifactStore) -> bool:
    return bool(getattr(store, "degraded", False))


class DeploymentRepository(Protocol):
    async def save(self, slug: str, deployment: DeploymentResponse) -> None: ...

    async def list_for_tenant(self, tenant_id: str) -> list[DeploymentResponse]: ...

    async def get_by_slug(self, slug: str) -> DeploymentResponse: ...


class InMemoryDeploymentRepository:
    """Development default; published slugs disappear when the process restarts."""

    def __init__(self) -> None:
        self._deployments: dict[str, DeploymentResponse] = {}
        self._lock = asyncio.Lock()

    async def save(self, slug: str, deployment: DeploymentResponse) -> None:
        async with self._lock:
            self._deployments[slug] = deployment

    async def list_for_tenant(self, tenant_id: str) -> list[DeploymentResponse]:
        async with self._lock:
            return [
                item.model_copy(deep=True)
                for item in sorted(
                    self._deployments.values(),
                    key=lambda record: record.created_at,
                    reverse=True,
                )
                if item.tenant_id == tenant_id
            ]

    async def get_by_slug(self, slug: str) -> DeploymentResponse:
        async with self._lock:
            try:
                return self._deployments[slug].model_copy(deep=True)
            except KeyError as error:
                raise NotFoundError("Deployment not found") from error


class StaticDeploymentService:
    """Publishes browser-only artifacts; it never executes project code on the server."""

    def __init__(
        self,
        *,
        vfs: InMemoryVFS,
        artifacts: ArtifactStore,
        base_url: str,
        repository: DeploymentRepository | None = None,
        max_artifact_bytes: int = 2_000_000,
    ) -> None:
        self._vfs = vfs
        self._artifacts = artifacts
        self._base_url = base_url.rstrip("/")
        self._max_artifact_bytes = max_artifact_bytes
        self._repository = repository or InMemoryDeploymentRepository()

    async def deploy(
        self, *, tenant_id: str, project_id: str, expected_version: int
    ) -> DeploymentResponse:
        project = await self._vfs.get_project(project_id, tenant_id=tenant_id)
        if project.version != expected_version:
            raise VersionConflictError(expected_version, project.version)
        html = self._build_html({item.path: item.content for item in project.files})
        payload = html.encode("utf-8")
        if len(payload) > self._max_artifact_bytes:
            raise AtomsError(
                "Static deployment artifact exceeds the 2 MB development limit",
                code="artifact_too_large",
                status_code=413,
            )

        deployment_id = uuid4().hex
        slug = f"{project.id[:10]}-v{project.version}-{deployment_id[:6]}"
        artifact_key = f"{tenant_id}/{project.id}/{deployment_id}/index.html"
        await self._artifacts.put(artifact_key, payload)
        deployment = DeploymentResponse(
            id=deployment_id,
            tenant_id=tenant_id,
            project_id=project.id,
            project_version=project.version,
            status="published",
            artifact_durable=not artifact_store_degraded(self._artifacts),
            domain=f"{slug}.atoms.local",
            url=f"{self._base_url}/{slug}",
            artifact_key=artifact_key,
            created_at=datetime.now(UTC),
        )
        await self._repository.save(slug, deployment)
        return deployment.model_copy(deep=True)

    async def list_deployments(self, tenant_id: str) -> list[DeploymentResponse]:
        return await self._repository.list_for_tenant(tenant_id)

    async def get_public_artifact(self, slug: str) -> tuple[DeploymentResponse, bytes]:
        deployment = await self._repository.get_by_slug(slug)
        content = await self._artifacts.get(deployment.artifact_key)
        return deployment, content

    @staticmethod
    def _resolve_ref(ref: str, from_path: str, paths: list[str]) -> str | None:
        clean = re.split(r"[?#]", ref.removeprefix("./"))[0]
        directory = from_path.rsplit("/", 1)[0] + "/" if "/" in from_path else ""
        for candidate in (clean, f"{directory}{clean}", clean.lstrip("/")):
            if candidate in paths:
                return candidate
        return None

    @classmethod
    def _build_html(cls, files: dict[str, str]) -> str:
        # The entry document, styles and scripts used to be the fixed paths index.html /
        # src/styles.css / src/main.js, so an agent that named files differently published
        # a blank page. The HTML's own references decide now.
        if not files:
            return "<!doctype html><html><head></head><body></body></html>"
        paths = sorted(files)
        html_path = (
            "index.html"
            if "index.html" in files
            else next((path for path in paths if path.endswith(".html")), None)
        )
        html = files.get(html_path, "") if html_path else ""

        def referenced(pattern: str) -> list[str]:
            found: list[str] = []
            for ref in re.findall(pattern, html, re.IGNORECASE):
                if not ref or re.match(r"^(https?:|//|data:|#)", ref, re.IGNORECASE):
                    continue
                resolved = cls._resolve_ref(ref, html_path or "", paths)
                if resolved and resolved not in found:
                    found.append(resolved)
            return found

        styles = referenced(r"<link[^>]+href=[\"']([^\"']+)[\"'][^>]*>") or [
            path for path in paths if path.endswith(".css")
        ]
        scripts = referenced(r"<script[^>]+src=[\"']([^\"']+)[\"'][^>]*>") or [
            path for path in paths if path.endswith(".js")
        ]

        def drop_if_local(match: re.Match[str]) -> str:
            ref = match.group(1)
            if re.match(r"^(https?:|//|data:|#)", ref, re.IGNORECASE):
                return match.group(0)
            return "" if cls._resolve_ref(ref, html_path or "", paths) else match.group(0)

        html = html or "<!doctype html><html><head></head><body></body></html>"
        # Inlined files are already in the document; their tags would only make the
        # published page request assets that were never uploaded.
        html = re.sub(
            r"<link[^>]+href=[\"']([^\"']+)[\"'][^>]*>", drop_if_local, html, flags=re.IGNORECASE
        )
        html = re.sub(
            r"<script[^>]+src=[\"']([^\"']+)[\"'][^>]*>(?:\s*</script>)?",
            drop_if_local,
            html,
            flags=re.IGNORECASE,
        )

        style_text = "\n".join(
            files.get(path, "").replace("</style", "<\\/style") for path in styles
        )
        script_text = "\n".join(
            files.get(path, "").replace("</script", "<\\/script") for path in scripts
        )
        head = f'<meta http-equiv="Content-Security-Policy" content="{PREVIEW_CSP}"><style>{style_text}</style>'
        body = f"<script>{script_text}</script>"
        html = html.replace("</head>", f"{head}</head>", 1) if "</head>" in html else head + html
        return html.replace("</body>", f"{body}</body>", 1) if "</body>" in html else html + body
