from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from atoms_api.api.dependencies import CurrentPrincipal
from atoms_api.domain.models import ChatRequest, TeamRunRequest, TeamRunResponse
from atoms_api.services.team import ROLE_METADATA

router = APIRouter(prefix="/agent", tags=["agent"])


@router.post("/chat")
async def chat(
    payload: ChatRequest, request: Request, principal: CurrentPrincipal
) -> StreamingResponse:
    # Resolve the project before the stream starts; raising inside the generator would
    # abort an already-committed response and surface to the browser as a network error.
    await request.app.state.vfs.get_project(
        payload.project_id, tenant_id=principal.tenant_id
    )
    return StreamingResponse(
        request.app.state.agent.stream_chat(
            payload.project_id,
            payload.message,
            history=payload.history,
            tenant_id=principal.tenant_id,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/roles")
async def roles() -> list[dict[str, object]]:
    return ROLE_METADATA


@router.post("/team")
async def team(
    payload: TeamRunRequest, request: Request, principal: CurrentPrincipal
) -> StreamingResponse:
    await request.app.state.vfs.get_project(
        payload.project_id, tenant_id=principal.tenant_id
    )
    return StreamingResponse(
        request.app.state.team.stream_run(
            payload.project_id,
            payload.message,
            history=payload.history,
            tenant_id=principal.tenant_id,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/runs/{run_id}", response_model=TeamRunResponse)
async def get_run(
    run_id: str, request: Request, principal: CurrentPrincipal
) -> TeamRunResponse:
    return await request.app.state.context_store.get_run(
        run_id, tenant_id=principal.tenant_id
    )
