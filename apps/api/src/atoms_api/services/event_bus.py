import asyncio
import json
from datetime import UTC, datetime
from typing import Any, Protocol

from redis.exceptions import RedisError

from atoms_api.services.degradation import DegradationLatch


class EventPublisher(Protocol):
    async def publish(
        self,
        *,
        project_id: str,
        run_id: str,
        event: str,
        data: dict[str, Any],
        tenant_id: str = "local-tenant",
    ) -> None: ...

    async def close(self) -> None: ...


class MemoryEventPublisher:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    async def publish(
        self,
        *,
        project_id: str,
        run_id: str,
        event: str,
        data: dict[str, Any],
        tenant_id: str = "local-tenant",
    ) -> None:
        self.events.append(
            {
                "project_id": project_id,
                "tenant_id": tenant_id,
                "run_id": run_id,
                "event": event,
                "data": data,
                "published_at": datetime.now(UTC).isoformat(),
            }
        )

    async def close(self) -> None:
        return None


class RedisEventPublisher:
    """Publish team traffic to project and run channels for workers and observers."""

    def __init__(self, redis_url: str) -> None:
        from redis.asyncio import Redis

        self._redis = Redis.from_url(redis_url, decode_responses=True)

    async def publish(
        self,
        *,
        project_id: str,
        run_id: str,
        event: str,
        data: dict[str, Any],
        tenant_id: str = "local-tenant",
    ) -> None:
        payload = json.dumps(
            {
                "project_id": project_id,
                "tenant_id": tenant_id,
                "run_id": run_id,
                "event": event,
                "data": data,
                "published_at": datetime.now(UTC).isoformat(),
            },
            ensure_ascii=False,
        )
        await self._redis.publish(
            f"atoms:tenants:{tenant_id}:projects:{project_id}:agents", payload
        )
        await self._redis.publish(f"atoms:tenants:{tenant_id}:runs:{run_id}", payload)

    async def close(self) -> None:
        await self._redis.aclose()


class ResilientEventPublisher:
    """Use Redis when healthy while keeping the workflow available during local outages."""

    def __init__(
        self,
        *,
        primary: EventPublisher,
        fallback: EventPublisher,
        timeout_seconds: float,
        retry_after_seconds: float = 30.0,
    ) -> None:
        self._primary = primary
        self._fallback = fallback
        self._timeout_seconds = timeout_seconds
        self._latch = DegradationLatch(
            "Redis event bus", retry_after_seconds=retry_after_seconds
        )

    @property
    def degraded(self) -> bool:
        return self._latch.degraded

    def status(self) -> dict[str, object]:
        return self._latch.status()

    async def publish(
        self,
        *,
        project_id: str,
        run_id: str,
        event: str,
        data: dict[str, Any],
        tenant_id: str = "local-tenant",
    ) -> None:
        if self._latch.should_try_primary():
            try:
                await asyncio.wait_for(
                    self._primary.publish(
                        project_id=project_id,
                        run_id=run_id,
                        event=event,
                        data=data,
                        tenant_id=tenant_id,
                    ),
                    timeout=self._timeout_seconds,
                )
            except (TimeoutError, OSError, RedisError) as error:
                self._latch.record_failure(error)
            else:
                self._latch.record_success()
                return
        await self._fallback.publish(
            project_id=project_id,
            run_id=run_id,
            event=event,
            data=data,
            tenant_id=tenant_id,
        )

    async def close(self) -> None:
        await self._primary.close()
        await self._fallback.close()
