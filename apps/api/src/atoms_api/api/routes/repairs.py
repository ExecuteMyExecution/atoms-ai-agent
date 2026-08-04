from fastapi import APIRouter, Request

from atoms_api.api.dependencies import CurrentPrincipal
from atoms_api.domain.models import BuildRepairRunResponse, CreateBuildRepairRequest

router = APIRouter(tags=["build-repairs"])


@router.post("/build-repairs", response_model=BuildRepairRunResponse, status_code=201)
async def create_build_repair(
    payload: CreateBuildRepairRequest,
    request: Request,
    principal: CurrentPrincipal,
) -> BuildRepairRunResponse:
    return await request.app.state.build_repairs.repair(
        tenant_id=principal.tenant_id,
        project_id=payload.project_id,
        expected_version=payload.expected_version,
        command=payload.command,
        timeout_seconds=payload.timeout_seconds,
        max_attempts=payload.max_attempts,
    )


@router.get("/build-repairs", response_model=list[BuildRepairRunResponse])
async def list_build_repairs(
    request: Request,
    principal: CurrentPrincipal,
) -> list[BuildRepairRunResponse]:
    return await request.app.state.build_repairs.list_runs(principal.tenant_id)
