from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from atoms_api.core.errors import NotFoundError
from atoms_api.domain.models import (
    ConversationMessageRecord,
    ConversationResponse,
)


class ConversationStore:
    """Small durable local store; the API boundary can later move to PostgreSQL unchanged."""

    def __init__(self, path: str | Path | None = None) -> None:
        self._path = Path(path) if path else None
        self._items: dict[str, ConversationResponse] = {}
        self._loaded = False
        self._lock = asyncio.Lock()

    async def list(self, *, tenant_id: str) -> list[ConversationResponse]:
        async with self._lock:
            await self._load()
            return sorted(
                [item.model_copy(deep=True) for item in self._items.values() if item.tenant_id == tenant_id],
                key=lambda item: item.updated_at,
                reverse=True,
            )

    async def create(
        self, title: str, *, tenant_id: str, project_id: str | None = None
    ) -> ConversationResponse:
        async with self._lock:
            await self._load()
            now = datetime.now(UTC)
            item = ConversationResponse(
                id=uuid4().hex,
                tenant_id=tenant_id,
                title=title,
                project_id=project_id,
                messages=[],
                created_at=now,
                updated_at=now,
            )
            self._items[item.id] = item
            await self._save()
            return item.model_copy(deep=True)

    async def get(self, conversation_id: str, *, tenant_id: str) -> ConversationResponse:
        async with self._lock:
            await self._load()
            return self._owned(conversation_id, tenant_id).model_copy(deep=True)

    async def update(
        self,
        conversation_id: str,
        *,
        tenant_id: str,
        title: str,
        messages: list[ConversationMessageRecord],
        project_id: str | None = None,
    ) -> ConversationResponse:
        async with self._lock:
            await self._load()
            current = self._owned(conversation_id, tenant_id)
            changes: dict[str, object] = {
                "title": title,
                "messages": [message.model_copy(deep=True) for message in messages],
                "updated_at": datetime.now(UTC),
            }
            if project_id is not None:
                changes["project_id"] = project_id
            updated = current.model_copy(update=changes)
            self._items[conversation_id] = updated
            await self._save()
            return updated.model_copy(deep=True)

    async def delete(self, conversation_id: str, *, tenant_id: str) -> None:
        async with self._lock:
            await self._load()
            self._owned(conversation_id, tenant_id)
            del self._items[conversation_id]
            await self._save()

    def _owned(self, conversation_id: str, tenant_id: str) -> ConversationResponse:
        item = self._items.get(conversation_id)
        if item is None or item.tenant_id != tenant_id:
            raise NotFoundError("Conversation not found")
        return item

    async def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if self._path is None or not self._path.exists():
            return
        payload = await asyncio.to_thread(self._path.read_text, encoding="utf-8")
        for raw in json.loads(payload):
            item = ConversationResponse.model_validate(raw)
            self._items[item.id] = item

    async def _save(self) -> None:
        if self._path is None:
            return
        payload = json.dumps(
            [item.model_dump(mode="json") for item in self._items.values()],
            ensure_ascii=False,
            indent=2,
        )
        path = self._path
        temporary = path.with_suffix(f"{path.suffix}.tmp")

        def write() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(payload, encoding="utf-8")
            temporary.replace(path)

        await asyncio.to_thread(write)
