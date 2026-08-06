import asyncio
import logging
import re
from collections.abc import AsyncIterator
from typing import Any, Protocol

from atoms_api.core.errors import UpstreamTimeoutError

logger = logging.getLogger("atoms.llm")


class LLMProvider(Protocol):
    async def stream(self, *, prompt: str, context: dict[str, Any]) -> AsyncIterator[str]: ...


class TimeBoundedProvider:
    """Aborts a stalled provider stream instead of holding the request open.

    The OpenAI SDK's own default is a 600s request timeout, which for an interactive SSE
    stream is indistinguishable from a hang. This wrapper bounds both the wait for the
    first token and the gap between tokens.
    """

    def __init__(
        self,
        provider: LLMProvider,
        *,
        first_token_timeout: float = 60.0,
        idle_timeout: float = 45.0,
    ) -> None:
        self._provider = provider
        self._first_token_timeout = first_token_timeout
        self._idle_timeout = idle_timeout

    async def stream(self, *, prompt: str, context: dict[str, Any]) -> AsyncIterator[str]:
        iterator = self._provider.stream(prompt=prompt, context=context).__aiter__()
        timeout = self._first_token_timeout
        while True:
            try:
                chunk = await asyncio.wait_for(iterator.__anext__(), timeout=timeout)
            except StopAsyncIteration:
                return
            except TimeoutError as error:
                logger.warning(
                    "model stream timed out",
                    extra={"timeout_seconds": timeout, "role": context.get("role")},
                )
                raise UpstreamTimeoutError(
                    f"The model provider sent no output for {timeout:.0f}s"
                ) from error
            timeout = self._idle_timeout
            yield chunk


DEMO_SCAFFOLD = {
    "index.html": (
        "<!doctype html>\n<html lang=\"en\">\n  <head><meta charset=\"UTF-8\" />"
        "<link rel=\"stylesheet\" href=\"styles.css\" /></head>\n"
        "  <body><main id=\"app\"></main><script src=\"main.js\"></script></body>\n</html>\n"
    ),
    "main.js": (
        "document.querySelector('#app').innerHTML = "
        "'<h1>Built by a coordinated AI team.</h1>';\n"
    ),
    "styles.css": "body { margin: 0; display: grid; place-items: center; min-height: 100vh; }\n",
}


def demo_patch_block(version: int, files: dict[str, Any], message: str) -> str:
    """Build the demo patch.

    A new project is empty now, so the offline provider creates the scaffold on the first
    run and only edits an existing script once one is there.
    """
    script = next((path for path in sorted(files) if path.endswith(".js")), None)
    heading = re.search(r"<h1>(.*?)</h1>", files.get(script, ""), re.DOTALL) if script else None
    if heading and heading.group(1):
        operations = (
            f'{{"type":"replace","path":{json_string(script)},'
            f'"old_text":{json_string(heading.group(1))},'
            f'"new_text":{json_string("Built by a coordinated AI team.")}}}'
        )
    else:
        operations = ",".join(
            f'{{"type":"create","path":{json_string(path)},"content":{json_string(content)}}}'
            for path, content in DEMO_SCAFFOLD.items()
            if path not in files
        )
        if not operations:
            return ""
    return (
        "```atoms-patch\n"
        f'{{"base_version":{version},"message":{json_string(message)},'
        f'"operations":[{operations}]}}\n'
        "```"
    )


class DemoProvider:
    """Offline provider that proves the complete streaming/patch flow without credentials."""

    async def stream(self, *, prompt: str, context: dict[str, Any]) -> AsyncIterator[str]:
        del prompt
        version = context["version"]
        role = context.get("role")
        stage = context.get("stage")
        if stage == "team_route":
            response = (
                "```atoms-route\n"
                '{"summary":"I will use only the roles needed for this visible change.",'
                '"reason":"This request needs interface guidance, implementation, and focused validation.",'
                '"agents":["ui_designer","engineer","qa_engineer"]}\n'
                "```"
            )
        elif stage == "leader_plan":
            response = "Plan: confirm the user outcome, protect the sandbox boundary, make one focused UI change, and verify the resulting patch."
        elif role == "product_manager":
            response = "Outcome: the requested improvement is visible immediately. Acceptance: intent is clear, existing interactions remain intact, and no server execution is introduced."
        elif role == "architect":
            response = "Design: keep the API contract stable, edit only the unique hero text fragment, reuse the shared VFS, and require explicit user approval before applying."
        elif role == "ui_designer":
            response = "UI/UX: preserve the current hierarchy and responsive layout, make the requested outcome visible in the primary heading, retain keyboard behavior, and reuse existing typography and color tokens."
        elif role == "engineer":
            patch = demo_patch_block(
                version, context.get("files", {}), "Team: deliver the requested change"
            )
            response = (
                "I prepared the smallest safe patch requested by the team.\n\n" + patch
                if patch
                else "The workspace already matches the request, so no patch is needed."
            )
        elif role == "qa_engineer":
            response = "PASS: the proposal satisfies the visible-copy acceptance criterion, changes one unique fragment, preserves the version guard and snapshot rollback, and introduces no executable or accessibility regression."
        elif stage == "leader_review":
            response = "Approved: architecture and UI guidance are aligned, QA passed the acceptance criteria, and the incremental proposal remains version-guarded, reversible, and sandbox-safe."
        else:
            patch = demo_patch_block(
                version, context.get("files", {}), "AI: deliver the requested change"
            )
            response = (
                "I prepared a small, incremental update. Review it before applying.\n\n" + patch
                if patch
                else "The workspace already matches the request, so no patch is needed."
            )
        for start in range(0, len(response), 28):
            await asyncio.sleep(0)
            yield response[start : start + 28]


class OpenAIResponsesProvider:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        request_timeout: float = 60.0,
        max_retries: int = 2,
    ) -> None:
        from openai import AsyncOpenAI

        self._client = AsyncOpenAI(
            api_key=api_key, timeout=request_timeout, max_retries=max_retries
        )
        self._model = model

    async def stream(self, *, prompt: str, context: dict[str, Any]) -> AsyncIterator[str]:
        history = conversation_history(context)
        stream = await self._client.responses.create(
            model=self._model,
            instructions=model_instructions(context),
            input=[*history, {"role": "user", "content": prompt}] if history else prompt,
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
        request_timeout: float = 60.0,
        max_retries: int = 2,
    ) -> None:
        if client is None:
            from openai import AsyncOpenAI

            client = AsyncOpenAI(
                api_key=api_key,
                base_url=base_url,
                timeout=request_timeout,
                max_retries=max_retries,
            )
        self._client = client
        self._model = model

    async def stream(self, *, prompt: str, context: dict[str, Any]) -> AsyncIterator[str]:
        stream = await self._client.chat.completions.create(
            model=self._model,
            messages=[
                {
                    "role": "system",
                    "content": model_instructions(context),
                },
                *conversation_history(context),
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

Several operations may target the same file, and they apply in array order: three separate
replace operations on one index.html is the right shape for three small edits. Each old_text only
has to be unique in the file as it stands when that operation runs.

A new project starts with no files at all. When the workspace is empty, choose the structure the
request actually needs and create those files; do not assume any particular file name exists.

The runtime is a single sandboxed iframe with no build step: the platform takes one HTML file and
inlines the stylesheets and scripts it references. Stay inside that boundary, because anything else
renders as a blank page:

- Plain HTML, CSS and JavaScript only. No JSX, TSX or TypeScript — the browser cannot compile them.
- No bundler, package.json, node_modules or npm dependencies. Nothing is installed or built.
- No `import`/`export` between files and no CDN URLs; the sandbox CSP blocks every network request.
  Share state through globals and rely on the script order in the HTML instead.
- The preview iframe has an opaque origin, so touching `localStorage`, `sessionStorage` or
  `document.cookie` throws immediately and kills the rest of that script. Wrap any persistence in
  try/catch and keep the feature working without it — a theme toggle must still toggle when the
  preference cannot be stored.
- Reference scripts and stylesheets with relative paths to files that exist in the workspace.

If the user explicitly asks for a framework project (React, Vue, Vite), you may still produce it,
but say plainly in your reply that the preview cannot run it and that the files are meant to be run
outside the platform.
"""

ENGINEER_PROMPT = SYSTEM_PROMPT.replace("single engineering agent", "Engineer in a multi-agent team")

CONVERSATION_PROMPT = """Use the prior conversation messages as context and continue from them when the
user refers to earlier work. Respond in the same language as the latest user message unless the user
explicitly requests another language. Keep code, identifiers, and protocol block names unchanged when
translation would make them invalid. Never claim that conversation context is unavailable when it was
provided."""

USER_FACING_FORMAT_PROMPT = """Do not reveal hidden chain-of-thought. Give the user a concise delivery
report in polished Markdown. Prefer short headings and bullet or numbered lists over dense paragraphs.
When applicable, structure the response as: a clear result headline, `## 已完成` with concrete outcomes,
`## 变更` with files or capabilities changed, and `## 下一步` with exactly one useful question or action.
Use equivalent headings in the user's language. Distinguish proposals from changes that were actually
applied, and never claim delivery based only on a project version number."""


def model_instructions(context: dict[str, Any]) -> str:
    base = str(context.get("instructions") or SYSTEM_PROMPT).rstrip()
    latest = str(context.get("latest_user_message") or "")
    language = (
        "The latest end-user message is in Chinese. You must respond in Simplified Chinese."
        if re.search(r"[\u3400-\u9fff]", latest)
        else "Match the language of the latest end-user message."
    )
    formatting = (
        ""
        if context.get("stage") == "team_route"
        else f"\n\n{USER_FACING_FORMAT_PROMPT}"
    )
    return f"{base}\n\n{CONVERSATION_PROMPT}\n{language}{formatting}"


def conversation_history(context: dict[str, Any]) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    for item in context.get("conversation_history") or []:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content")
        if role in {"user", "assistant"} and isinstance(content, str) and content.strip():
            result.append({"role": role, "content": content[:6_000]})
    return result[-16:]


def json_string(value: str) -> str:
    import json

    return json.dumps(value, ensure_ascii=False)
