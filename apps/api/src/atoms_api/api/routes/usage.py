from fastapi import APIRouter, Request

from atoms_api.api.dependencies import CurrentPrincipal
from atoms_api.domain.models import UsageRecordResponse, UsageSummaryResponse

router = APIRouter(prefix="/usage", tags=["usage"])


@router.get("", response_model=UsageSummaryResponse)
async def get_usage(request: Request, principal: CurrentPrincipal) -> UsageSummaryResponse:
    return await request.app.state.usage_meter.summary(principal.tenant_id)


@router.get("/records", response_model=list[UsageRecordResponse])
async def list_usage_records(
    request: Request, principal: CurrentPrincipal
) -> list[UsageRecordResponse]:
    return await request.app.state.usage_meter.list_records(principal.tenant_id)
