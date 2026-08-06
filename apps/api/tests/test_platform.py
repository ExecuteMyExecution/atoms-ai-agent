from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient

from atoms_api.core.config import Settings
from atoms_api.core.errors import NotFoundError, QuotaExceededError, VersionConflictError
from atoms_api.main import create_app
from atoms_api.services.deployment import (
    InMemoryArtifactStore,
    ResilientArtifactStore,
    StaticDeploymentService,
)
from atoms_api.services.usage import UsageMeter
from atoms_api.services.vfs import InMemoryVFS


@pytest.mark.asyncio
async def test_vfs_hides_projects_from_other_tenants() -> None:
    vfs = InMemoryVFS()
    project = await vfs.create_project("Private", tenant_id="tenant-a")

    assert [item.id for item in await vfs.list_projects(tenant_id="tenant-a")] == [project.id]
    assert await vfs.list_projects(tenant_id="tenant-b") == []
    with pytest.raises(NotFoundError):
        await vfs.get_project(project.id, tenant_id="tenant-b")


@pytest.mark.asyncio
async def test_usage_meter_enforces_monthly_quota() -> None:
    meter = UsageMeter(monthly_limit=10)
    await meter.record(
        tenant_id="tenant-a",
        project_id="project-a",
        provider="demo",
        model="demo",
        operation="engineer",
        input_tokens=6,
        output_tokens=3,
    )

    summary = await meter.summary("tenant-a")
    assert summary.total_tokens == 9
    assert summary.remaining_tokens == 1
    with pytest.raises(QuotaExceededError):
        await meter.ensure_capacity("tenant-a", 2)


@pytest.mark.asyncio
async def test_static_deployment_is_versioned_and_never_executes_server_code(
    seed_workspace,
) -> None:
    vfs = InMemoryVFS()
    project = await vfs.create_project("Deploy", tenant_id="tenant-a")
    seeded = await seed_workspace(vfs, project, tenant_id="tenant-a")
    artifacts = InMemoryArtifactStore()
    service = StaticDeploymentService(
        vfs=vfs,
        artifacts=artifacts,
        base_url="http://test/api/v1/sites",
    )

    deployment = await service.deploy(
        tenant_id="tenant-a", project_id=project.id, expected_version=seeded.version
    )
    _, content = await service.get_public_artifact(deployment.url.rsplit("/", 1)[-1])
    assert deployment.status == "published"
    assert b"Content-Security-Policy" in content
    assert b"Build at the speed of thought" in content
    # The script and stylesheet are inlined, so the published page must not also ask for
    # files that were never uploaded.
    assert b'src="src/main.js"' not in content
    assert b'href="src/styles.css"' not in content
    with pytest.raises(VersionConflictError):
        await service.deploy(
            tenant_id="tenant-a", project_id=project.id, expected_version=seeded.version + 1
        )


@pytest.mark.asyncio
async def test_artifact_store_degradation_is_reported_and_recovers() -> None:
    class FlakyStore:
        def __init__(self) -> None:
            self.fail = True
            self.objects: dict[str, bytes] = {}

        async def put(self, key: str, content: bytes) -> None:
            if self.fail:
                raise OSError("minio unreachable")
            self.objects[key] = content

        async def get(self, key: str) -> bytes:
            if self.fail:
                raise OSError("minio unreachable")
            return self.objects[key]

    primary = FlakyStore()
    store = ResilientArtifactStore(
        primary=primary,
        fallback=InMemoryArtifactStore(),
        retry_after_seconds=0.0,
    )

    await store.put("a", b"first")
    assert store.degraded is True
    assert store.status()["last_error"] == "OSError: minio unreachable"
    assert await store.get("a") == b"first"

    # A zero cooldown means the next call re-probes the primary, so recovery is automatic.
    primary.fail = False
    await store.put("b", b"second")
    assert store.degraded is False
    assert store.status()["recoveries"] == 1
    assert primary.objects["b"] == b"second"


@pytest.mark.asyncio
async def test_deployment_reports_when_the_artifact_is_not_durable() -> None:
    class BrokenStore:
        async def put(self, key: str, content: bytes) -> None:
            raise OSError("minio unreachable")

        async def get(self, key: str) -> bytes:
            raise OSError("minio unreachable")

    vfs = InMemoryVFS()
    project = await vfs.create_project("Deploy", tenant_id="tenant-a")
    service = StaticDeploymentService(
        vfs=vfs,
        artifacts=ResilientArtifactStore(
            primary=BrokenStore(), fallback=InMemoryArtifactStore()
        ),
        base_url="http://test/api/v1/sites",
    )

    deployment = await service.deploy(
        tenant_id="tenant-a", project_id=project.id, expected_version=1
    )

    assert deployment.status == "published"
    assert deployment.artifact_durable is False


def test_non_development_environment_refuses_unsafe_defaults() -> None:
    with pytest.raises(RuntimeError, match="AUTH_MODE"):
        create_app(Settings(app_env="production", llm_provider="demo", event_bus_mode="memory"))


def test_unsafe_defaults_require_an_explicit_opt_in() -> None:
    app = create_app(
        Settings(
            app_env="production",
            llm_provider="demo",
            event_bus_mode="memory",
            allow_unsafe_defaults=True,
        )
    )
    assert app.state.authenticator is not None


def test_health_reports_dependency_degradation() -> None:
    app = create_app(Settings(llm_provider="demo", event_bus_mode="memory"))
    with TestClient(app) as client:
        assert client.get("/api/v1/health").json() == {"status": "ok", "dependencies": []}


def test_platform_http_usage_deployment_and_tenant_contracts() -> None:
    app = create_app(
        Settings(
            llm_provider="demo",
            event_bus_mode="memory",
            token_monthly_limit=1_000_000,
            deployment_base_url="http://testserver/api/v1/sites",
        )
    )
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/projects",
            headers={"X-Atoms-Tenant": "tenant-a"},
            json={"name": "Tenant A"},
        )
        assert created.status_code == 201
        project = created.json()
        assert project["tenant_id"] == "tenant-a"
        assert client.get(
            "/api/v1/projects", headers={"X-Atoms-Tenant": "tenant-b"}
        ).json() == []

        team = client.post(
            "/api/v1/agent/team",
            headers={"X-Atoms-Tenant": "tenant-a"},
            json={"project_id": project["id"], "message": "Improve the hero"},
        )
        assert team.status_code == 200
        usage = client.get(
            "/api/v1/usage", headers={"X-Atoms-Tenant": "tenant-a"}
        ).json()
        assert usage["total_tokens"] > 0

        published = client.post(
            "/api/v1/deployments",
            headers={"X-Atoms-Tenant": "tenant-a"},
            json={"project_id": project["id"], "expected_version": 1},
        )
        assert published.status_code == 201
        site_path = urlparse(published.json()["url"]).path
        site = client.get(site_path)
        assert site.status_code == 200
        assert "default-src 'none'" in site.headers["content-security-policy"]


def test_client_asserted_tenant_must_look_like_an_identifier() -> None:
    # Each visitor asserts its own tenant, and that value becomes a key in every table,
    # so anything that is not identifier-shaped is refused instead of stored.
    app = create_app(Settings(llm_provider="demo", event_bus_mode="memory"))
    with TestClient(app) as client:
        assert client.get(
            "/api/v1/projects", headers={"X-Atoms-Tenant": "v-9f2c1b7d4e6a8c0f"}
        ).status_code == 200
        for malformed in ("ab", "Tenant A", "tenant/../other", "x" * 80):
            response = client.get(
                "/api/v1/projects", headers={"X-Atoms-Tenant": malformed}
            )
            assert response.status_code == 403, malformed
