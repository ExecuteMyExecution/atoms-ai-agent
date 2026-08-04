import json
from collections.abc import AsyncIterator

from atoms_api.services.llm import SYSTEM_PROMPT, LLMProvider
from atoms_api.services.patch_parser import parse_patch_proposal
from atoms_api.services.vfs import DEFAULT_TENANT_ID, InMemoryVFS


def encode_sse(event: str, data: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


class AgentService:
    def __init__(self, *, vfs: InMemoryVFS, provider: LLMProvider) -> None:
        self._vfs = vfs
        self._provider = provider

    async def stream_chat(
        self,
        project_id: str,
        message: str,
        *,
        tenant_id: str = DEFAULT_TENANT_ID,
    ) -> AsyncIterator[str]:
        project = await self._vfs.get_project(project_id, tenant_id=tenant_id)
        context = {
            "project_id": project.id,
            "tenant_id": tenant_id,
            "version": project.version,
            "files": {file.path: file.content for file in project.files},
        }
        file_context = "\n\n".join(
            f"--- {path}\n{content}" for path, content in context["files"].items()
        )
        prompt = (
            f"Current project version: {project.version}\n"
            f"User request: {message}\n\n"
            f"Current files:\n{file_context[:60_000]}\n\n"
            f"Patch rules:\n{SYSTEM_PROMPT}"
        )

        yield encode_sse("stream.started", {"project_id": project.id, "version": project.version})
        full_response = ""
        try:
            async for delta in self._provider.stream(prompt=prompt, context=context):
                full_response += delta
                yield encode_sse("message.delta", {"delta": delta})
            patch = parse_patch_proposal(full_response)
            if patch:
                yield encode_sse("patch.proposed", patch.model_dump(mode="json"))
            yield encode_sse("stream.done", {"has_patch": patch is not None})
        except Exception as error:  # noqa: BLE001 - provider failures must become terminal SSE events
            yield encode_sse(
                "stream.error",
                {"code": "provider_error", "message": str(error) or "LLM provider failed"},
            )
