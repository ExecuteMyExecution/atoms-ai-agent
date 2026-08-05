from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from atoms_api.core.errors import NotFoundError
from atoms_api.domain.models import (
    ConversationMessageRecord,
    ConversationResponse,
)
from atoms_api.services.db import Database

logger = logging.getLogger("atoms.conversations")

_COLUMNS = "id, tenant_id, title, project_id, messages, created_at, updated_at"


def _to_response(row: Any) -> ConversationResponse:
    record = dict(row)
    record["messages"] = json.loads(record["messages"])
    return ConversationResponse(**record)


class PostgresConversationStore:
    """Durable conversation history that is safe for more than one API worker.

    The JSON-file store rewrote the whole file under a process-local lock, so two workers
    could overwrite each other's conversations.
    """

    def __init__(self, database: Database) -> None:
        self._database = database

    async def list(self, *, tenant_id: str) -> list[ConversationResponse]:
        pool = await self._database.pool()
        rows = await pool.fetch(
            f"select {_COLUMNS} from atoms_conversations where tenant_id = $1 "
            "order by updated_at desc",
            tenant_id,
        )
        return [_to_response(row) for row in rows]

    async def create(
        self, title: str, *, tenant_id: str, project_id: str | None = None
    ) -> ConversationResponse:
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
        pool = await self._database.pool()
        await pool.execute(
            f"insert into atoms_conversations ({_COLUMNS}) "
            "values ($1, $2, $3, $4, $5::jsonb, $6, $7)",
            item.id,
            tenant_id,
            title,
            project_id,
            "[]",
            now,
            now,
        )
        return item

    async def get(self, conversation_id: str, *, tenant_id: str) -> ConversationResponse:
        pool = await self._database.pool()
        row = await pool.fetchrow(
            f"select {_COLUMNS} from atoms_conversations where id = $1 and tenant_id = $2",
            conversation_id,
            tenant_id,
        )
        if row is None:
            raise NotFoundError("Conversation not found")
        return _to_response(row)

    async def update(
        self,
        conversation_id: str,
        *,
        tenant_id: str,
        title: str,
        messages: list[ConversationMessageRecord],
        project_id: str | None = None,
    ) -> ConversationResponse:
        payload = json.dumps(
            [message.model_dump(mode="json") for message in messages], ensure_ascii=False
        )
        pool = await self._database.pool()
        row = await pool.fetchrow(
            f"""
            update atoms_conversations set
              title = $3,
              messages = $4::jsonb,
              project_id = coalesce($5, project_id),
              updated_at = $6
            where id = $1 and tenant_id = $2
            returning {_COLUMNS}
            """,
            conversation_id,
            tenant_id,
            title,
            payload,
            project_id,
            datetime.now(UTC),
        )
        if row is None:
            raise NotFoundError("Conversation not found")
        return _to_response(row)

    async def delete(self, conversation_id: str, *, tenant_id: str) -> None:
        pool = await self._database.pool()
        deleted = await pool.fetchval(
            "delete from atoms_conversations where id = $1 and tenant_id = $2 returning id",
            conversation_id,
            tenant_id,
        )
        if deleted is None:
            raise NotFoundError("Conversation not found")

    async def import_legacy_file(self, path: str | Path) -> int:
        """Adopt history written by the JSON store so switching modes loses nothing.

        Runs only while the table is still empty, which makes it safe on every boot.
        """
        file = Path(path)
        if not file.exists():
            return 0
        pool = await self._database.pool()
        if await pool.fetchval("select exists (select 1 from atoms_conversations)"):
            return 0
        try:
            raw_items = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            logger.warning("could not read the legacy conversation file at %s", file)
            return 0
        imported = 0
        for raw in raw_items:
            item = ConversationResponse.model_validate(raw)
            await pool.execute(
                f"insert into atoms_conversations ({_COLUMNS}) "
                "values ($1, $2, $3, $4, $5::jsonb, $6, $7) on conflict (id) do nothing",
                item.id,
                item.tenant_id,
                item.title,
                item.project_id,
                json.dumps(
                    [message.model_dump(mode="json") for message in item.messages],
                    ensure_ascii=False,
                ),
                item.created_at,
                item.updated_at,
            )
            imported += 1
        logger.info("imported %d conversations from %s", imported, file)
        return imported
