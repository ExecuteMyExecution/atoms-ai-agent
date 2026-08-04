from fastapi import APIRouter, Request
from fastapi.responses import Response

from atoms_api.api.dependencies import CurrentPrincipal
from atoms_api.domain.models import CreateDeploymentRequest, DeploymentResponse
from atoms_api.services.deployment import PREVIEW_CSP

router = APIRouter(tags=["deployments"])


@router.post("/deployments", response_model=DeploymentResponse, status_code=201)
async def create_deployment(
    payload: CreateDeploymentRequest,
    request: Request,
    principal: CurrentPrincipal,
) -> DeploymentResponse:
    return await request.app.state.deployments.deploy(
        tenant_id=principal.tenant_id,
        project_id=payload.project_id,
        expected_version=payload.expected_version,
    )


@router.get("/deployments", response_model=list[DeploymentResponse])
async def list_deployments(
    request: Request, principal: CurrentPrincipal
) -> list[DeploymentResponse]:
    return await request.app.state.deployments.list_deployments(principal.tenant_id)


@router.get("/sites/{slug}", include_in_schema=False)
async def serve_deployment(slug: str, request: Request) -> Response:
    _, content = await request.app.state.deployments.get_public_artifact(slug)
    return Response(
        content=content,
        media_type="text/html",
        headers={
            "Content-Security-Policy": PREVIEW_CSP,
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "public, max-age=31536000, immutable",
        },
    )
