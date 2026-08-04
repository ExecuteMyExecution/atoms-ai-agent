import asyncio
import re
from collections.abc import AsyncIterator
from typing import Any, Protocol


class LLMProvider(Protocol):
    async def stream(self, *, prompt: str, context: dict[str, Any]) -> AsyncIterator[str]: ...


class DemoProvider:
    """Offline provider that proves the complete streaming/patch flow without credentials."""

    async def stream(self, *, prompt: str, context: dict[str, Any]) -> AsyncIterator[str]:
        del prompt
        version = context["version"]
        role = context.get("role")
        stage = context.get("stage")
        if stage == "leader_plan":
            response = "Plan: confirm the user outcome, protect the sandbox boundary, make one focused UI change, and verify the resulting patch."
        elif role == "product_manager":
            response = "Outcome: the requested improvement is visible immediately. Acceptance: intent is clear, existing interactions remain intact, and no server execution is introduced."
        elif role == "architect":
            response = "Design: keep the API contract stable, edit only the unique hero text fragment, reuse the shared VFS, and require explicit user approval before applying."
        elif role == "ui_designer":
            response = "UI/UX: preserve the current hierarchy and responsive layout, make the requested outcome visible in the primary heading, retain keyboard behavior, and reuse existing typography and color tokens."
        elif role == "engineer":
            source = context.get("files", {}).get("src/main.js", "")
            heading = re.search(r"<h1>(.*?)</h1>", source, re.DOTALL)
            old_heading = heading.group(1) if heading else "Build at the speed of thought."
            new_heading = "Built by a coordinated AI team."
            response = (
                "I prepared the smallest unique text replacement requested by the team.\n\n"
                "```atoms-patch\n"
                f'{{"base_version":{version},"message":"Team: refine hero message",'
                '"operations":[{"type":"replace","path":"src/main.js",'
                f'"old_text":{json_string(old_heading)},'
                f'"new_text":{json_string(new_heading)}}}]}}\n'
                "```"
            )
        elif role == "qa_engineer":
            response = "PASS: the proposal satisfies the visible-copy acceptance criterion, changes one unique fragment, preserves the version guard and snapshot rollback, and introduces no executable or accessibility regression."
        elif stage == "leader_review":
            response = "Approved: architecture and UI guidance are aligned, QA passed the acceptance criteria, and the incremental proposal remains version-guarded, reversible, and sandbox-safe."
        else:
            response = (
                "I prepared a small, incremental visual update. Review it before applying.\n\n"
                "```atoms-patch\n"
                f'{{"base_version":{version},"message":"AI: refine hero copy",'
                '"operations":[{"type":"replace","path":"src/main.js",'
                '"old_text":"Build at the speed of thought.",'
                '"new_text":"Turn ideas into working software."}]}\n'
                "```"
            )
        for start in range(0, len(response), 28):
            await asyncio.sleep(0)
            yield response[start : start + 28]


class OpenAIResponsesProvider:
    def __init__(self, *, api_key: str, model: str) -> None:
        from openai import AsyncOpenAI

        self._client = AsyncOpenAI(api_key=api_key)
        self._model = model

    async def stream(self, *, prompt: str, context: dict[str, Any]) -> AsyncIterator[str]:
        stream = await self._client.responses.create(
            model=self._model,
            instructions=str(context.get("instructions") or SYSTEM_PROMPT),
            input=prompt,
            stream=True,
        )
        async for event in stream:
            if getattr(event, "type", None) == "response.output_text.delta":
                delta = getattr(event, "delta", "")
                if delta:
                    yield delta


class DeepSeekChatProvider:
    """Stream DeepSeek's OpenAI-compatible Chat Completions response."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str = "https://api.deepseek.com",
        client: Any | None = None,
    ) -> None:
        if client is None:
            from openai import AsyncOpenAI

            client = AsyncOpenAI(api_key=api_key, base_url=base_url)
        self._client = client
        self._model = model

    async def stream(self, *, prompt: str, context: dict[str, Any]) -> AsyncIterator[str]:
        stream = await self._client.chat.completions.create(
            model=self._model,
            messages=[
                {
                    "role": "system",
                    "content": str(context.get("instructions") or SYSTEM_PROMPT),
                },
                {"role": "user", "content": prompt},
            ],
            stream=True,
        )
        async for chunk in stream:
            if not getattr(chunk, "choices", None):
                continue
            delta = getattr(chunk.choices[0].delta, "content", None)
            if delta:
                yield delta


SYSTEM_PROMPT = """You are the single engineering agent inside Atoms.
Explain the intended change briefly. If files should change, finish with exactly one fenced
```atoms-patch JSON block. Never claim that a change was already applied.

The JSON shape is:
{
  "base_version": <current integer>,
  "message": "short snapshot message",
  "operations": [
    {"type":"create", "path":"relative/path", "content":"..."},
    {"type":"replace", "path":"relative/path", "old_text":"exact unique fragment", "new_text":"..."},
    {"type":"delete", "path":"relative/path", "expected_sha256":"optional"}
  ]
}

For existing files, use replace operations with the smallest stable unique old_text fragment.
Do not rewrite an entire existing file. Do not use absolute paths or parent traversal.
"""

ENGINEER_PROMPT = SYSTEM_PROMPT.replace("single engineering agent", "Engineer in a multi-agent team")


def json_string(value: str) -> str:
    import json

    return json.dumps(value, ensure_ascii=False)
