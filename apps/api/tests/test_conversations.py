from datetime import UTC, datetime

import pytest

from atoms_api.domain.models import ConversationMessageRecord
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
