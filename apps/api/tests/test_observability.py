import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atoms_api.core.config import Settings
from atoms_api.core.errors import UpstreamTimeoutError, client_safe_message
from atoms_api.core.observability import JsonFormatter, request_id_var
from atoms_api.main import create_app
from atoms_api.services.llm import TimeBoundedProvider


class StalledProvider:
    async def stream(self, *, prompt: str, context: dict[str, Any]) -> AsyncIterator[str]:
        del prompt, context
        yield "first token"
        await asyncio.sleep(10)
        yield "never arrives"


@pytest.mark.asyncio
async def test_a_stalled_model_stream_fails_instead_of_hanging() -> None:
    provider = TimeBoundedProvider(
        StalledProvider(), first_token_timeout=1.0, idle_timeout=0.05
    )

    received: list[str] = []
    with pytest.raises(UpstreamTimeoutError):
        async for chunk in provider.stream(prompt="hi", context={}):
            received.append(chunk)

    assert received == ["first token"]


def test_unexpected_errors_do_not_leak_internals_to_the_client() -> None:
    assert client_safe_message(UpstreamTimeoutError("provider went away")) == (
        "provider went away"
    )
    assert "logs" in client_safe_message(RuntimeError("psycopg: password=hunter2"))
    assert "hunter2" not in client_safe_message(RuntimeError("psycopg: password=hunter2"))


def test_json_logs_carry_the_request_id() -> None:
    token = request_id_var.set("req-123")
    try:
        record = logging.LogRecord(
            name="atoms.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="hello",
            args=(),
            exc_info=None,
        )
        record.project_id = "p-1"
        payload = JsonFormatter().format(record)
    finally:
        request_id_var.reset(token)

    assert '"request_id": "req-123"' in payload
    assert '"project_id": "p-1"' in payload
    assert '"message": "hello"' in payload


def test_responses_echo_a_request_id_header() -> None:
    app = create_app(Settings(llm_provider="demo", event_bus_mode="memory"))
    with TestClient(app) as client:
        generated = client.get("/api/v1/health")
        assert generated.headers["x-request-id"]
        propagated = client.get("/api/v1/health", headers={"X-Request-ID": "caller-id"})
        assert propagated.headers["x-request-id"] == "caller-id"
