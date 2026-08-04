import json
from types import SimpleNamespace

import pytest

from atoms_api.services.agent import AgentService
from atoms_api.services.llm import DeepSeekChatProvider, DemoProvider
from atoms_api.services.patch_parser import parse_patch_proposal
from atoms_api.services.vfs import InMemoryVFS


def test_patch_parser_uses_last_valid_patch_block() -> None:
    text = """Proposed update.
```atoms-patch
{"base_version":3,"message":"edit","operations":[{"type":"create","path":"a.txt","content":"hello"}]}
```"""
    patch = parse_patch_proposal(text)
    assert patch is not None
    assert patch.base_version == 3
    assert patch.operations[0].path == "a.txt"


@pytest.mark.asyncio
async def test_agent_stream_emits_deltas_patch_and_done() -> None:
    vfs = InMemoryVFS()
    project = await vfs.create_project("Agent test")
    service = AgentService(vfs=vfs, provider=DemoProvider())

    output = "".join([chunk async for chunk in service.stream_chat(project.id, "Improve copy")])

    assert "event: stream.started" in output
    assert "event: message.delta" in output
    assert "event: patch.proposed" in output
    assert "event: stream.done" in output
    patch_frame = next(
        frame for frame in output.split("\n\n") if frame.startswith("event: patch.proposed")
    )
    patch_line = next(line for line in patch_frame.splitlines() if line.startswith("data: "))
    assert json.loads(patch_line.removeprefix("data: "))["base_version"] == 1


class FakeDeepSeekCompletions:
    def __init__(self) -> None:
        self.request = {}

    async def create(self, **kwargs):
        self.request = kwargs

        async def chunks():
            yield SimpleNamespace(
                choices=[SimpleNamespace(delta=SimpleNamespace(content="hello "))]
            )
            yield SimpleNamespace(choices=[])
            yield SimpleNamespace(
                choices=[SimpleNamespace(delta=SimpleNamespace(content="world"))]
            )

        return chunks()


@pytest.mark.asyncio
async def test_deepseek_provider_streams_chat_completion_deltas() -> None:
    completions = FakeDeepSeekCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    provider = DeepSeekChatProvider(
        api_key="test-key",
        model="deepseek-v4-pro",
        client=client,
    )

    output = "".join(
        [
            chunk
            async for chunk in provider.stream(
                prompt="继续刚才的页面设计",
                context={
                    "instructions": "Return an incremental patch.",
                    "latest_user_message": "继续刚才的页面设计",
                    "conversation_history": [
                        {"role": "user", "content": "请用中文设计一个页面"},
                        {"role": "assistant", "content": "我会先给出方案。"},
                    ],
                },
            )
        ]
    )

    assert output == "hello world"
    assert completions.request["model"] == "deepseek-v4-pro"
    assert completions.request["stream"] is True
    assert "same language" in completions.request["messages"][0]["content"]
    assert "Simplified Chinese" in completions.request["messages"][0]["content"]
    assert completions.request["messages"][1:] == [
        {"role": "user", "content": "请用中文设计一个页面"},
        {"role": "assistant", "content": "我会先给出方案。"},
        {"role": "user", "content": "继续刚才的页面设计"},
    ]
