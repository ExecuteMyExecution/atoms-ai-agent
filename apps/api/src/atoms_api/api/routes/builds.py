from fastapi import APIRouter, Request

from atoms_api.api.dependencies import CurrentPrincipal
from atoms_api.domain.models import BuildResponse, CreateBuildRequest

router = APIRouter(tags=["builds"])


@router.post("/builds", response_model=BuildResponse, status_code=201)
async def create_build(
    payload: CreateBuildRequest,
    request: Request,
    principal: CurrentPrincipal,
) -> BuildResponse:
    return await request.app.state.builds.build(
        tenant_id=principal.tenant_id,
        project_id=payload.project_id,
        expected_version=payload.expected_version,
        command=payload.command,
        timeout_seconds=payload.timeout_seconds,
    )


@router.get("/builds", response_model=list[BuildResponse])
async def list_builds(request: Request, principal: CurrentPrincipal) -> list[BuildResponse]:
    return await request.app.state.builds.list_builds(principal.tenant_id)
