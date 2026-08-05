from fastapi import APIRouter, Request, Response

from atoms_api.api.dependencies import CurrentPrincipal
from atoms_api.domain.models import (
    ConversationResponse,
    CreateConversationRequest,
    UpdateConversationRequest,
)

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationResponse])
async def list_conversations(
    request: Request, principal: CurrentPrincipal
) -> list[ConversationResponse]:
    return await request.app.state.conversations.list(tenant_id=principal.tenant_id)


@router.post("", response_model=ConversationResponse, status_code=201)
async def create_conversation(
    payload: CreateConversationRequest,
    request: Request,
    principal: CurrentPrincipal,
) -> ConversationResponse:
    return await request.app.state.conversations.create(
        payload.title, tenant_id=principal.tenant_id, project_id=payload.project_id
    )


@router.get("/{conversation_id}", response_model=ConversationResponse)
async def get_conversation(
    conversation_id: str, request: Request, principal: CurrentPrincipal
) -> ConversationResponse:
    return await request.app.state.conversations.get(
        conversation_id, tenant_id=principal.tenant_id
    )


@router.put("/{conversation_id}", response_model=ConversationResponse)
async def update_conversation(
    conversation_id: str,
    payload: UpdateConversationRequest,
    request: Request,
    principal: CurrentPrincipal,
) -> ConversationResponse:
    return await request.app.state.conversations.update(
        conversation_id,
        tenant_id=principal.tenant_id,
        title=payload.title,
        messages=payload.messages,
        project_id=payload.project_id,
    )


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: str, request: Request, principal: CurrentPrincipal
) -> Response:
    await request.app.state.conversations.delete(
        conversation_id, tenant_id=principal.tenant_id
    )
    return Response(status_code=204)
