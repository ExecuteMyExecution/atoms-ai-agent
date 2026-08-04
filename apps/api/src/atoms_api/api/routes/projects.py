from fastapi import APIRouter, Request

from atoms_api.api.dependencies import CurrentPrincipal
from atoms_api.domain.models import (
    CreateProjectRequest,
    FileRecord,
    PatchRequest,
    ProjectResponse,
    ProjectSummary,
    SnapshotResponse,
)

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post("", response_model=ProjectResponse, status_code=201)
async def create_project(
    payload: CreateProjectRequest, request: Request, principal: CurrentPrincipal
) -> ProjectResponse:
    return await request.app.state.vfs.create_project(payload.name, tenant_id=principal.tenant_id)


@router.get("", response_model=list[ProjectSummary])
async def list_projects(request: Request, principal: CurrentPrincipal) -> list[ProjectSummary]:
    return await request.app.state.vfs.list_projects(tenant_id=principal.tenant_id)


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_id: str, request: Request, principal: CurrentPrincipal
) -> ProjectResponse:
    return await request.app.state.vfs.get_project(project_id, tenant_id=principal.tenant_id)


@router.get("/{project_id}/files/{path:path}", response_model=FileRecord)
async def get_file(
    project_id: str, path: str, request: Request, principal: CurrentPrincipal
) -> FileRecord:
    return await request.app.state.vfs.get_file(
        project_id, path, tenant_id=principal.tenant_id
    )


@router.post("/{project_id}/patches", response_model=ProjectResponse)
async def apply_patch(
    project_id: str,
    payload: PatchRequest,
    request: Request,
    principal: CurrentPrincipal,
) -> ProjectResponse:
    return await request.app.state.vfs.apply_patch(
        project_id, payload, tenant_id=principal.tenant_id
    )


@router.get("/{project_id}/snapshots", response_model=list[SnapshotResponse])
async def list_snapshots(
    project_id: str, request: Request, principal: CurrentPrincipal
) -> list[SnapshotResponse]:
    return await request.app.state.vfs.list_snapshots(
        project_id, tenant_id=principal.tenant_id
    )


@router.post("/{project_id}/snapshots/{snapshot_id}/rollback", response_model=ProjectResponse)
async def rollback(
    project_id: str,
    snapshot_id: str,
    request: Request,
    principal: CurrentPrincipal,
) -> ProjectResponse:
    return await request.app.state.vfs.rollback(
        project_id, snapshot_id, tenant_id=principal.tenant_id
    )
