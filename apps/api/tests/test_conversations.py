from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from atoms_api.core.config import Settings
from atoms_api.core.errors import NotFoundError
from atoms_api.domain.models import ConversationMessageRecord
from atoms_api.main import create_app
from atoms_api.services.conversations import ConversationStore


@pytest.mark.asyncio
async def test_conversations_are_persisted_and_tenant_isolated(tmp_path) -> None:
    path = tmp_path / "conversations.json"
    store = ConversationStore(path)
    created = await store.create("构建 AI IDE", tenant_id="tenant-a")
    await store.update(
        created.id,
        tenant_id="tenant-a",
        title="构建 AI IDE",
        messages=[
            ConversationMessageRecord(
                id="m1",
                role="user",
                content="先实现 P0",
                created_at=datetime.now(UTC),
            )
        ],
    )

    restored = ConversationStore(path)
    items = await restored.list(tenant_id="tenant-a")
    assert items[0].messages[0].content == "先实现 P0"
    assert await restored.list(tenant_id="tenant-b") == []


@pytest.mark.asyncio
async def test_project_binding_survives_message_saves(tmp_path) -> None:
    store = ConversationStore(tmp_path / "conversations.json")
    created = await store.create("独立工作区", tenant_id="tenant-a", project_id="project-1")
    assert created.project_id == "project-1"

    # An ordinary message save omits project_id and must not unbind the workspace.
    saved = await store.update(
        created.id,
        tenant_id="tenant-a",
        title="独立工作区",
        messages=[],
    )
    assert saved.project_id == "project-1"

    rebound = await store.update(
        created.id,
        tenant_id="tenant-a",
        title="独立工作区",
        messages=[],
        project_id="project-2",
    )
    assert rebound.project_id == "project-2"


@pytest.mark.asyncio
async def test_delete_removes_the_conversation_from_disk(tmp_path) -> None:
    path = tmp_path / "conversations.json"
    store = ConversationStore(path)
    created = await store.create("待删除对话", tenant_id="tenant-a")

    await store.delete(created.id, tenant_id="tenant-a")

    assert await store.list(tenant_id="tenant-a") == []
    assert await ConversationStore(path).list(tenant_id="tenant-a") == []


@pytest.mark.asyncio
async def test_delete_hides_conversations_owned_by_another_tenant(tmp_path) -> None:
    store = ConversationStore(tmp_path / "conversations.json")
    created = await store.create("他人对话", tenant_id="tenant-a")

    with pytest.raises(NotFoundError):
        await store.delete(created.id, tenant_id="tenant-b")

    assert len(await store.list(tenant_id="tenant-a")) == 1


def test_delete_conversation_http_contract(tmp_path) -> None:
    app = create_app(
        Settings(
            llm_provider="demo",
            event_bus_mode="memory",
            conversation_store_path=str(tmp_path / "conversations.json"),
        )
    )
    with TestClient(app) as client:
        created = client.post("/api/v1/conversations", json={"title": "待删除"})
        assert created.status_code == 201
        conversation_id = created.json()["id"]

        deleted = client.delete(f"/api/v1/conversations/{conversation_id}")
        assert deleted.status_code == 204
        assert deleted.content == b""

        assert client.get("/api/v1/conversations").json() == []
        assert client.delete(f"/api/v1/conversations/{conversation_id}").status_code == 404
