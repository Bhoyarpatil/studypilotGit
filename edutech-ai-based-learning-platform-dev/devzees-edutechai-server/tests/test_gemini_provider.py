"""
EduTechAI — Tests for Google Gemini LLM Provider Integration

All tests use strictly mocked HTTP transports and explicit fake keys.
No live external API calls are made. Settings are loaded with _env_file=None.
"""

import json
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from config import LLMProvider, Settings
from services.llm_client import LLMClient

FAKE_GEMINI_KEY = "fake-gemini-test-key-abc123xyz"
FAKE_GROQ_KEY = "fake-groq-test-key-def456uvw"


def _build_test_settings(
    llm_provider: LLMProvider = LLMProvider.GEMINI,
    gemini_api_key: str = FAKE_GEMINI_KEY,
    groq_api_key: str = "",
    llm_base_url: str | None = None,
    groq_max_retries: int = 2,
    groq_retry_delay: float = 0.01,
) -> Settings:
    """Helper to construct Settings with _env_file=None and fake values only."""
    extra_kwargs: dict[str, Any] = {"_env_file": None}
    return Settings(
        llm_provider=llm_provider,
        gemini_api_key=gemini_api_key,
        groq_api_key=groq_api_key,
        llm_base_url=llm_base_url,
        groq_max_retries=groq_max_retries,
        groq_retry_delay=groq_retry_delay,
        **extra_kwargs,
    )


def _create_mocked_client(settings: Settings, transport: httpx.MockTransport) -> LLMClient:
    """Helper to create LLMClient with an injected mock transport."""
    client = LLMClient(settings=settings)
    assert client._http_client is not None
    client._http_client = httpx.AsyncClient(
        transport=transport,
        headers=client._http_client.headers,
        timeout=httpx.Timeout(settings.llm_timeout, connect=15.0),
    )
    return client


# ─── 1. Provider Selection ───────────────────────────────────────
def test_provider_selection_gemini():
    """Verify that LLM_PROVIDER=gemini selects Gemini provider."""
    settings = _build_test_settings(llm_provider=LLMProvider.GEMINI)
    client = LLMClient(settings=settings)

    assert client.settings.llm_provider == LLMProvider.GEMINI
    assert client._groq_client is None
    assert client._http_client is not None


# ─── 2. Default Base URL ─────────────────────────────────────────
def test_gemini_default_base_url():
    """Verify default base URL when LLM_BASE_URL is not configured."""
    settings = _build_test_settings(llm_base_url=None)
    client = LLMClient(settings=settings)

    assert client._base_url == "https://generativelanguage.googleapis.com/v1beta/openai"


# ─── 3. LLM_BASE_URL Override ────────────────────────────────────
def test_gemini_base_url_override():
    """Verify LLM_BASE_URL override replaces the Gemini default."""
    custom_url = "https://custom.gemini.proxy.internal/v1"
    settings = _build_test_settings(llm_base_url=custom_url)
    client = LLMClient(settings=settings)

    assert client._base_url == custom_url


# ─── 4. Gemini API Key & Authorization Header ───────────────────
def test_gemini_authorization_header():
    """Verify Authorization header uses gemini_api_key (fake key only)."""
    fake_key = "fake-specific-gemini-key-777"
    settings = _build_test_settings(
        gemini_api_key=fake_key,
        groq_api_key="different-fake-groq-key",
    )
    client = LLMClient(settings=settings)

    assert client._http_client is not None
    auth_header = client._http_client.headers.get("authorization")
    assert auth_header == f"Bearer {fake_key}"


# ─── 5. Normal Chat ──────────────────────────────────────────────
@pytest.mark.asyncio
async def test_normal_chat_mocked_gemini():
    """Verify normal chat completion returns expected content using mocked Gemini response."""
    received_requests: list[httpx.Request] = []

    def mock_handler(request: httpx.Request) -> httpx.Response:
        received_requests.append(request)
        body = json.loads(request.content.decode("utf-8"))
        assert body["model"] == "test-gemini-model"
        assert body["messages"] == [{"role": "user", "content": "Explain recursion"}]

        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-test-123",
                "object": "chat.completion",
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": "Recursion is a method where the solution depends on smaller instances of the same problem.",
                        },
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    settings = _build_test_settings()
    client = _create_mocked_client(settings, httpx.MockTransport(mock_handler))

    response = await client.chat(
        model="test-gemini-model",
        messages=[{"role": "user", "content": "Explain recursion"}],
    )

    assert response == "Recursion is a method where the solution depends on smaller instances of the same problem."
    assert len(received_requests) == 1
    assert received_requests[0].url.path == "/v1beta/openai/chat/completions"


# ─── 6. Streaming SSE ────────────────────────────────────────────
@pytest.mark.asyncio
async def test_streaming_mocked_gemini_sse():
    """Verify streaming handles Gemini OpenAI-compatible SSE chunks and yields tokens."""
    sse_lines = [
        'data: {"choices": [{"delta": {"content": "Gemini "}}]}',
        'data: {"choices": [{"delta": {"content": "streaming "}}]}',
        'data: {"choices": [{"delta": {"content": "tokens."}}]}',
        'data: [DONE]',
    ]
    raw_sse_bytes = "\n\n".join(sse_lines).encode("utf-8") + b"\n\n"

    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=raw_sse_bytes)

    settings = _build_test_settings()
    client = _create_mocked_client(settings, httpx.MockTransport(mock_handler))

    tokens = [
        token
        async for token in client.chat_stream(
            model="test-gemini-model",
            messages=[{"role": "user", "content": "Stream me a response"}],
        )
    ]

    assert tokens == ["Gemini ", "streaming ", "tokens."]
    assert "".join(tokens) == "Gemini streaming tokens."


# ─── 7. Streaming 429 Retry ──────────────────────────────────────
@pytest.mark.asyncio
async def test_streaming_initial_429_retry():
    """Verify initial HTTP 429 during stream opening is retried and succeeds."""
    call_count = 0
    sse_content = b'data: {"choices": [{"delta": {"content": "Recovered chunk"}}]}\n\ndata: [DONE]\n\n'

    def mock_handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return httpx.Response(
                429,
                json={"error": {"message": "RESOURCE_EXHAUSTED: Rate limit exceeded"}},
            )
        return httpx.Response(200, content=sse_content)

    settings = _build_test_settings(groq_max_retries=2, groq_retry_delay=0.01)
    client = _create_mocked_client(settings, httpx.MockTransport(mock_handler))

    tokens = [
        token
        async for token in client.chat_stream(
            model="test-gemini-model",
            messages=[{"role": "user", "content": "Test rate limit retry"}],
        )
    ]

    assert tokens == ["Recovered chunk"]
    assert call_count == 2


# ─── 8. Plain JSON Parsing ───────────────────────────────────────
@pytest.mark.asyncio
async def test_chat_json_plain():
    """Verify chat_json correctly parses plain valid JSON."""
    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": json.dumps({"question": "What is TCP?"}),
                        }
                    }
                ]
            },
        )

    settings = _build_test_settings()
    client = _create_mocked_client(settings, httpx.MockTransport(mock_handler))

    result = await client.chat_json(
        model="test-gemini-model",
        messages=[{"role": "user", "content": "Return json"}],
    )

    assert result == {"question": "What is TCP?"}


# ─── 9. Markdown-Fenced JSON Parsing ─────────────────────────────
@pytest.mark.asyncio
async def test_chat_json_fenced_markdown():
    """Verify chat_json and _extract_json correctly parse markdown-fenced JSON."""
    raw_payload = '```json\n{"question": "What is TCP?", "options": ["A", "B"]}\n```'

    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": raw_payload,
                        }
                    }
                ]
            },
        )

    settings = _build_test_settings()
    client = _create_mocked_client(settings, httpx.MockTransport(mock_handler))

    result = await client.chat_json(
        model="test-gemini-model",
        messages=[{"role": "user", "content": "Return fenced json"}],
    )

    assert result == {"question": "What is TCP?", "options": ["A", "B"]}


# ─── 10. Startup Validation ──────────────────────────────────────
def test_startup_validation_gemini_success():
    """Verify startup succeeds with llm_provider=gemini, empty groq key, and valid fake gemini key."""
    settings = _build_test_settings(
        llm_provider=LLMProvider.GEMINI,
        groq_api_key="",
        gemini_api_key="valid-fake-gemini-key",
    )
    client = LLMClient(settings=settings)
    assert client.settings.llm_provider == LLMProvider.GEMINI
    assert client.settings.gemini_api_key == "valid-fake-gemini-key"


def test_startup_validation_gemini_missing_key_fails_cleanly():
    """Verify startup fails with a clear error when llm_provider=gemini and gemini_api_key is empty."""
    with pytest.raises(ValidationError) as exc_info:
        _build_test_settings(
            llm_provider=LLMProvider.GEMINI,
            gemini_api_key="",
        )

    error_msg = str(exc_info.value)
    assert "GEMINI_API_KEY is required when LLM_PROVIDER is 'gemini'" in error_msg


def test_startup_validation_groq_unchanged():
    """Verify groq provider behavior remains completely unchanged."""
    settings = _build_test_settings(
        llm_provider=LLMProvider.GROQ,
        groq_api_key=FAKE_GROQ_KEY,
        gemini_api_key="",
    )
    client = LLMClient(settings=settings)
    assert client.settings.llm_provider == LLMProvider.GROQ
    assert client._groq_client is not None


# ─── 11. Secret Safety in Logs ───────────────────────────────────
@pytest.mark.asyncio
async def test_secret_safety_not_in_logs(caplog):
    """Verify fake authorization key does not leak into logs or debug messages."""
    secret_sentinel = "super-secret-sentinel-key-never-log"
    settings = _build_test_settings(gemini_api_key=secret_sentinel)

    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"role": "assistant", "content": "Safe content"}}]},
        )

    with caplog.at_level("DEBUG"):
        client = _create_mocked_client(settings, httpx.MockTransport(mock_handler))
        await client.chat(model="test-gemini-model", messages=[{"role": "user", "content": "hi"}])

    for record in caplog.records:
        assert secret_sentinel not in record.message
        assert f"Bearer {secret_sentinel}" not in record.message
