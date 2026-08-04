import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import uuid4

from atoms_api.core.errors import QuotaExceededError
from atoms_api.domain.models import UsageRecordResponse, UsageSummaryResponse
from atoms_api.services.llm import LLMProvider


def estimate_tokens(text: str) -> int:
    """Provider-neutral conservative estimate used until exact usage is reconciled."""

    return max(1, (len(text) + 3) // 4)


class UsageMeter:
    def __init__(self, *, monthly_limit: int) -> None:
        self.monthly_limit = monthly_limit
        self._records: list[UsageRecordResponse] = []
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
            self._records.append(record)
        return record

    async def summary(self, tenant_id: str) -> UsageSummaryResponse:
        period = datetime.now(UTC).strftime("%Y-%m")
        async with self._lock:
            records = [
                item
                for item in self._records
                if item.tenant_id == tenant_id and item.created_at.strftime("%Y-%m") == period
            ]
        input_tokens = sum(item.input_tokens for item in records)
        output_tokens = sum(item.output_tokens for item in records)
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
        async with self._lock:
            return [
                item.model_copy(deep=True)
                for item in reversed(self._records)
                if item.tenant_id == tenant_id
            ]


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
