import asyncio
from types import SimpleNamespace

import httpx2
import pytest

from app import agent
from app.models import User


class FakeAPIError(Exception):
    def __init__(self, message: str, code: int | None = None, status: str | None = None, headers: dict | None = None):
        super().__init__(message)
        self.code = code
        self.status = status
        self.response = SimpleNamespace(headers=headers or {}) if headers is not None else None


def test_is_retryable_gemini_error_classification():
    assert agent._is_retryable_gemini_error(FakeAPIError("high demand", code=503, status="UNAVAILABLE")) is True
    assert agent._is_retryable_gemini_error(FakeAPIError("rate limited", code=429, status="RESOURCE_EXHAUSTED")) is True
    assert agent._is_retryable_gemini_error(httpx2.ConnectError("connection reset")) is True
    assert agent._is_retryable_gemini_error(httpx2.ReadTimeout("timed out")) is True
    assert agent._is_retryable_gemini_error(ConnectionResetError("reset")) is True

    # Non-retryable errors
    assert agent._is_retryable_gemini_error(FakeAPIError("bad request", code=400, status="INVALID_ARGUMENT")) is False
    assert agent._is_retryable_gemini_error(FakeAPIError("unauth", code=401, status="UNAUTHENTICATED")) is False
    assert agent._is_retryable_gemini_error(FakeAPIError("forbidden", code=403, status="PERMISSION_DENIED")) is False
    assert agent._is_retryable_gemini_error(FakeAPIError("model not found", code=404, status="NOT_FOUND")) is False
    assert agent._is_retryable_gemini_error(ValueError("Dish contains a user allergen: peanut")) is False
    assert agent._is_retryable_gemini_error(asyncio.CancelledError()) is False


def test_extract_retry_after_and_backoff_bounds():
    err = FakeAPIError("rate limited", code=429, headers={"Retry-After": "2.5"})
    assert agent._extract_retry_after_seconds(err) == 2.5
    assert agent._compute_retry_delay(1, 2.5) == 2.5

    # Clamped at GEMINI_RETRY_MAX_SECONDS
    err_huge = FakeAPIError("rate limited", code=429, headers={"retry-after": "120"})
    assert agent._extract_retry_after_seconds(err_huge) == agent.GEMINI_RETRY_MAX_SECONDS

    d1 = agent._compute_retry_delay(1, None)
    d2 = agent._compute_retry_delay(2, None)
    assert agent.GEMINI_RETRY_BASE_SECONDS <= d1 <= agent.GEMINI_RETRY_BASE_SECONDS * 1.5
    assert agent.GEMINI_RETRY_BASE_SECONDS * 2 <= d2 <= agent.GEMINI_RETRY_BASE_SECONDS * 3


def test_retry_succeeds_after_transient_503_without_replaying_mcp_tools(monkeypatch):
    from contextlib import asynccontextmanager

    sleep_calls = []

    async def fake_sleep(delay):
        sleep_calls.append(delay)

    monkeypatch.setattr(agent.asyncio, "sleep", fake_sleep)

    tool_executions = []

    class FakeSession:
        def __init__(self, r, w):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def initialize(self):
            return None

        async def list_tools(self):
            return SimpleNamespace(
                tools=[
                    SimpleNamespace(
                        name="view_cart",
                        description="View cart",
                        input_schema={"type": "object", "properties": {}},
                    )
                ]
            )

        async def call_tool(self, name, args):
            tool_executions.append(name)
            return SimpleNamespace(is_error=False, structured_content={"items": [], "total": 0}, content=[])

    @asynccontextmanager
    async def fake_transport(url, http_client=None):
        yield None, None

    monkeypatch.setattr(agent, "ClientSession", FakeSession)
    monkeypatch.setattr(agent, "streamable_http_client", fake_transport)

    attempts = {"count": 0}

    async def generate_content_stream(*, model, contents, config):
        attempts["count"] += 1
        # Turn 1: call view_cart once
        if attempts["count"] == 1:
            async def _g1():
                yield SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[
                    SimpleNamespace(text=None, function_call=SimpleNamespace(name="view_cart", args={}))
                ]))])
            return _g1()
        # Turn 2 attempt 1: transient 503 BEFORE any tokens emitted
        if attempts["count"] == 2:
            raise FakeAPIError("503 UNAVAILABLE", code=503, status="UNAVAILABLE", headers={"Retry-After": "1.2"})
        # Turn 2 attempt 2: succeeds cleanly
        async def _g2():
            yield SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[
                SimpleNamespace(text="Your cart is empty.", function_call=None)
            ]))])
        return _g2()

    fake_client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content_stream=generate_content_stream)))
    monkeypatch.setattr(agent, "_create_genai_client", lambda api_key: fake_client)

    user = User(id=1, diet="veg", allergens=[], city="Chennai", budget=500)

    async def _run():
        return [
            evt async for evt in agent.stream_agent_events(
                user=user,
                bearer_token="tok",
                message="check cart",
                api_key="test-key",
                model="gemini-3.5-flash-lite",
                mcp_url="http://example.invalid/mcp",
            )
        ]

    events = asyncio.run(_run())
    assert attempts["count"] == 3
    assert tool_executions == ["view_cart"]  # MCP tool NOT replayed!
    assert sleep_calls == [1.2]  # Retry-After honored
    assert not any(e["event"] == "error" for e in events)
    done = next(e["data"] for e in events if e["event"] == "done")
    assert done["message"] == "Your cart is empty."


def test_non_retryable_401_fails_immediately(monkeypatch):
    from contextlib import asynccontextmanager

    sleep_calls = []

    async def fake_sleep(delay):
        sleep_calls.append(delay)

    monkeypatch.setattr(agent.asyncio, "sleep", fake_sleep)

    class FakeSession:
        def __init__(self, r, w):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def initialize(self):
            return None

        async def list_tools(self):
            return SimpleNamespace(tools=[])

    @asynccontextmanager
    async def fake_transport(url, http_client=None):
        yield None, None

    monkeypatch.setattr(agent, "ClientSession", FakeSession)
    monkeypatch.setattr(agent, "streamable_http_client", fake_transport)

    attempts = {"count": 0}

    async def generate_content_stream(*, model, contents, config):
        attempts["count"] += 1
        raise FakeAPIError("401 UNAUTHENTICATED invalid API key", code=401, status="UNAUTHENTICATED")

    fake_client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content_stream=generate_content_stream)))
    monkeypatch.setattr(agent, "_create_genai_client", lambda api_key: fake_client)

    user = User(id=1, diet="veg", allergens=[], city="Chennai", budget=500)

    async def _run():
        return [
            evt async for evt in agent.stream_agent_events(
                user=user,
                bearer_token="tok",
                message="hi",
                api_key="bad-key",
                model="gemini-3.5-flash-lite",
                mcp_url="http://example.invalid/mcp",
            )
        ]

    events = asyncio.run(_run())
    assert attempts["count"] == 1
    assert sleep_calls == []
    assert any(e["event"] == "error" for e in events)
