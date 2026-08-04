from fastapi import APIRouter, Request

from atoms_api.api.dependencies import CurrentPrincipal
from atoms_api.domain.models import BuildRepairJobResponse, CreateBuildRepairRequest

router = APIRouter(tags=["build-repair-jobs"])


@router.post("/build-repair-jobs", response_model=BuildRepairJobResponse, status_code=202)
async def create_build_repair_job(
    payload: CreateBuildRepairRequest,
    request: Request,
    principal: CurrentPrincipal,
) -> BuildRepairJobResponse:
    return await request.app.state.build_repair_jobs.submit(
        tenant_id=principal.tenant_id,
        project_id=payload.project_id,
        expected_version=payload.expected_version,
        command=payload.command,
        timeout_seconds=payload.timeout_seconds,
        max_attempts=payload.max_attempts,
    )


@router.get("/build-repair-jobs", response_model=list[BuildRepairJobResponse])
async def list_build_repair_jobs(
    request: Request,
    principal: CurrentPrincipal,
) -> list[BuildRepairJobResponse]:
    return await request.app.state.build_repair_jobs.list(tenant_id=principal.tenant_id)


@router.get("/build-repair-jobs/{job_id}", response_model=BuildRepairJobResponse)
async def get_build_repair_job(
    job_id: str,
    request: Request,
    principal: CurrentPrincipal,
) -> BuildRepairJobResponse:
    return await request.app.state.build_repair_jobs.get(
        job_id,
        tenant_id=principal.tenant_id,
    )


@router.delete("/build-repair-jobs/{job_id}", response_model=BuildRepairJobResponse)
async def cancel_build_repair_job(
    job_id: str,
    request: Request,
    principal: CurrentPrincipal,
) -> BuildRepairJobResponse:
    return await request.app.state.build_repair_jobs.cancel(
        job_id,
        tenant_id=principal.tenant_id,
    )
