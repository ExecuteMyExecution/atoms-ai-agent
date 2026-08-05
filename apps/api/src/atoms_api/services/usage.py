import asyncio
from collections import deque
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Protocol
from uuid import uuid4

from atoms_api.core.errors import QuotaExceededError
from atoms_api.domain.models import UsageRecordResponse, UsageSummaryResponse
from atoms_api.services.llm import LLMProvider


def estimate_tokens(text: str) -> int:
    """Provider-neutral conservative estimate used until exact usage is reconciled."""

    return max(1, (len(text) + 3) // 4)


def usage_period(moment: datetime) -> str:
    return moment.strftime("%Y-%m")


class UsageRepository(Protocol):
    async def insert(self, record: UsageRecordResponse) -> None: ...

    async def month_totals(self, tenant_id: str, period: str) -> tuple[int, int]: ...

    async def recent(self, tenant_id: str, limit: int) -> list[UsageRecordResponse]: ...


class InMemoryUsageRepository:
    """Development store that keeps exact monthly totals without growing forever.

    Totals are aggregated per tenant and period, while only the newest records are kept
    for the detail endpoint; the previous implementation appended every record to an
    unbounded list.
    """

    def __init__(self, *, max_records: int = 500) -> None:
        self._totals: dict[tuple[str, str], list[int]] = {}
        self._recent: deque[UsageRecordResponse] = deque(maxlen=max_records)

    async def insert(self, record: UsageRecordResponse) -> None:
        key = (record.tenant_id, usage_period(record.created_at))
        totals = self._totals.setdefault(key, [0, 0])
        totals[0] += record.input_tokens
        totals[1] += record.output_tokens
        self._recent.append(record)

    async def month_totals(self, tenant_id: str, period: str) -> tuple[int, int]:
        totals = self._totals.get((tenant_id, period), [0, 0])
        return totals[0], totals[1]

    async def recent(self, tenant_id: str, limit: int) -> list[UsageRecordResponse]:
        matching = [item for item in reversed(self._recent) if item.tenant_id == tenant_id]
        return [item.model_copy(deep=True) for item in matching[:limit]]


class UsageMeter:
    def __init__(
        self,
        *,
        monthly_limit: int,
        repository: UsageRepository | None = None,
        record_page_size: int = 200,
    ) -> None:
        self.monthly_limit = monthly_limit
        self._repository = repository or InMemoryUsageRepository()
        self._record_page_size = record_page_size
        self._lock = asyncio.Lock()

    async def ensure_capacity(self, tenant_id: str, pending_tokens: int) -> None:
        summary = await self.summary(tenant_id)
        if summary.total_tokens + pending_tokens > self.monthly_limit:
            raise QuotaExceededError(self.monthly_limit)

    async def record(
        self,
        *,
        tenant_id: str,
        project_id: str | None,
        provider: str,
        model: str,
        operation: str,
        input_tokens: int,
        output_tokens: int,
        estimated: bool = True,
    ) -> UsageRecordResponse:
        record = UsageRecordResponse(
            id=uuid4().hex,
            tenant_id=tenant_id,
            project_id=project_id,
            provider=provider,
            model=model,
            operation=operation,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            estimated=estimated,
            created_at=datetime.now(UTC),
        )
        async with self._lock:
            await self._repository.insert(record)
        return record

    async def summary(self, tenant_id: str) -> UsageSummaryResponse:
        period = usage_period(datetime.now(UTC))
        input_tokens, output_tokens = await self._repository.month_totals(tenant_id, period)
        total = input_tokens + output_tokens
        return UsageSummaryResponse(
            tenant_id=tenant_id,
            period=period,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total,
            monthly_limit=self.monthly_limit,
            remaining_tokens=max(0, self.monthly_limit - total),
        )

    async def list_records(self, tenant_id: str) -> list[UsageRecordResponse]:
        return await self._repository.recent(tenant_id, self._record_page_size)


class MeteredLLMProvider:
    def __init__(
        self,
        *,
        provider: LLMProvider,
        meter: UsageMeter,
        provider_name: str,
        model: str,
        default_output_budget: int,
    ) -> None:
        self._provider = provider
        self._meter = meter
        self._provider_name = provider_name
        self._model = model
        self._default_output_budget = default_output_budget

    async def stream(self, *, prompt: str, context: dict[str, object]) -> AsyncIterator[str]:
        tenant_id = str(context.get("tenant_id") or "local-tenant")
        project_id = str(context["project_id"]) if context.get("project_id") else None
        operation = str(context.get("stage") or "single_agent")
        input_tokens = estimate_tokens(prompt)
        await self._meter.ensure_capacity(
            tenant_id,
            input_tokens + min(self._default_output_budget, 256),
        )

        output = ""
        try:
            async for delta in self._provider.stream(prompt=prompt, context=context):
                output += delta
                await self._meter.ensure_capacity(
                    tenant_id,
                    input_tokens + estimate_tokens(output),
                )
                yield delta
        finally:
            await self._meter.record(
                tenant_id=tenant_id,
                project_id=project_id,
                provider=self._provider_name,
                model=self._model,
                operation=operation,
                input_tokens=input_tokens,
                output_tokens=estimate_tokens(output) if output else 0,
                estimated=True,
            )
