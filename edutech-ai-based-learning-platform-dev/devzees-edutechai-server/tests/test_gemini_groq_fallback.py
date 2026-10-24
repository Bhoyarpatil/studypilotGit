"""
EduTechAI — Tests for Automatic Gemini-to-Groq Fallback Mechanism

Verifies:
1. Gemini success: Groq fallback is not called.
2. Gemini quota exhaustion (429 Daily Quota): Groq fallback is called with verified default model (openai/gpt-oss-20b).
3. Gemini eligible transient failure:
   - HTTP 500 / 503 Service Unavailable triggers Groq fallback.
   - Network timeout (httpx.ConnectTimeout) triggers Groq fallback.
4. Gemini non-eligible errors (no fallback):
   - HTTP 401 Unauthorized: Groq is NOT called.
   - HTTP 403 Forbidden: Groq is NOT called.
   - HTTP 400 Bad Request: Groq is NOT called.
   - HTTP 404 Not Found: Groq is NOT called.
   - HTTP 422 Unprocessable Entity: Groq is NOT called.
5. Groq failure after Gemini failure: clear error is propagated with cause preserved.
6. JSON requests (chat_json):
   - Falls back to Groq with response_format={"type": "json_object"} and parses valid JSON.
   - Does not perform redundant standard-chat retries when primary quota is exhausted and fallback fails.
7. Streaming fallback (chat_stream):
   - Error before any chunk: falls back safely to Groq stream.
   - Error after partial output: raises error and does NOT restart with Groq.
8. Missing Groq key: fallback client is None and Gemini behavior remains unchanged.
9. Non-Gemini providers:
   - Groq primary works without Gemini.
   - Ollama works without Groq fallback.
10. Model configuration & selection:
   - Fallback uses configured GROQ_FALLBACK_MODEL (e.g. custom or default openai/gpt-oss-20b).
   - Handles Groq HTTP 404 model_not_found errors with clear diagnostics and without retry loops.
11. Credential safety: secrets/keys are not leaked in logs during fallback.
"""

import json
import logging
from unittest.mock import AsyncMock, MagicMock
import httpx
import pytest

from config import LLMProvider, Settings
from services.llm_client import LLMClient, QuotaExhaustedError

FAKE_GEMINI_KEY = "fake-gemini-test-key-abc123xyz"
FAKE_GROQ_KEY = "gsk_fake_groq_key_def456uvw789xyz"

GEMINI_DAILY_429_PAYLOAD = {
    "error": {
        "code": 429,
        "message": "Resource has been exhausted (e.g. check quota).",
        "status": "RESOURCE_EXHAUSTED",
        "details": [
            {
                "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                "reason": "RESOURCE_EXHAUSTED",
                "domain": "generativelanguage.googleapis.com",
                "metadata": {
                    "service": "generativelanguage.googleapis.com",
                    "quota_metric": "generativelanguage.googleapis.com/generate_content_free_tier_requests",
                    "quota_id": "GenerateRequestsPerDayPerProjectPerModel-FreeTier",
                    "quota_value": "20",
                },
            },
            {
                "@type": "type.googleapis.com/google.rpc.RetryInfo",
                "retryDelay": "82948s",
            },
        ],
    }
}


def _build_test_settings(
    llm_provider: LLMProvider = LLMProvider.GEMINI,
    gemini_api_key: str = FAKE_GEMINI_KEY,
    groq_api_key: str = FAKE_GROQ_KEY,
    groq_fallback_model: str = "openai/gpt-oss-20b",
    llm_base_url: str | None = None,
    groq_max_retries: int = 2,
    groq_retry_delay: float = 0.001,
) -> Settings:
    """Helper to construct Settings with _env_file=None and fake test keys only."""
    return Settings(
        llm_provider=llm_provider,
        gemini_api_key=gemini_api_key,
        groq_api_key=groq_api_key,
        groq_fallback_model=groq_fallback_model,
        llm_base_url=llm_base_url,
        groq_max_retries=groq_max_retries,
        groq_retry_delay=groq_retry_delay,
        _env_file=None,
    )


def _create_mocked_gemini_client(
    settings: Settings,
    transport: httpx.MockTransport,
) -> tuple[LLMClient, MagicMock]:
    """Helper to create LLMClient with mocked Gemini HTTP client and mocked Groq client."""
    client = LLMClient(settings=settings)
    assert client._http_client is not None
    client._http_client = httpx.AsyncClient(
        transport=transport,
        headers=client._http_client.headers,
        timeout=httpx.Timeout(settings.llm_timeout, connect=15.0),
    )

    mock_groq = MagicMock()
    mock_groq.chat = MagicMock()
    mock_groq.chat.completions = MagicMock()
    mock_groq.chat.completions.create = AsyncMock()

    client._fallback_groq_client = mock_groq
    return client, mock_groq


# ─── TEST 1: Gemini Success -> Groq is NOT called ────────────────
@pytest.mark.asyncio
async def test_gemini_success_groq_not_called():
    """When Gemini succeeds, Groq fallback is never called."""
    gemini_called = False

    def mock_handler(request: httpx.Request) -> httpx.Response:
        nonlocal gemini_called
        gemini_called = True
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Success from Gemini",
                        }
                    }
                ]
            },
        )

    settings = _build_test_settings()
    client, mock_groq = _create_mocked_gemini_client(settings, httpx.MockTransport(mock_handler))

    result = await client.chat(
        model="gemini-3.6-flash",
        messages=[{"role": "user", "content": "Explain DNS"}],
    )

    assert result == "Success from Gemini"
    assert gemini_called is True
    mock_groq.chat.completions.create.assert_not_called()


# ─── TEST 2: Gemini Quota Exhaustion -> Groq is called ────────────
@pytest.mark.asyncio
async def test_gemini_quota_exhaustion_falls_back_to_groq():
    """When Gemini returns 429 quota exhaustion, client falls back to Groq and maps the model."""
    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json=GEMINI_DAILY_429_PAYLOAD)

    settings = _build_test_settings()
    client, mock_groq = _create_mocked_gemini_client(settings, httpx.MockTransport(mock_handler))

    groq_resp = MagicMock()
    groq_resp.choices = [
        MagicMock(message=MagicMock(content="Fallback answer from Groq"))
    ]
    mock_groq.chat.completions.create.return_value = groq_resp

    result = await client.chat(
        model="gemini-3.6-flash",
        messages=[{"role": "user", "content": "Explain TCP/IP"}],
    )

    assert result == "Fallback answer from Groq"
    mock_groq.chat.completions.create.assert_called_once()
    call_kwargs = mock_groq.chat.completions.create.call_args.kwargs

    # Model was mapped from Gemini to configured Groq fallback model
    assert call_kwargs["model"] == "openai/gpt-oss-20b"
    assert call_kwargs["messages"] == [{"role": "user", "content": "Explain TCP/IP"}]


# ─── TEST 3: Gemini Eligible Transient Failures ─────────────────
@pytest.mark.asyncio
async def test_gemini_http_500_falls_back_to_groq():
    """HTTP 500 Internal Server Error on Gemini triggers fallback to Groq."""
    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="Internal Server Error")

    settings = _build_test_settings()
    client, mock_groq = _create_mocked_gemini_client(settings, httpx.MockTransport(mock_handler))

    groq_resp = MagicMock()
    groq_resp.choices = [
        MagicMock(message=MagicMock(content="Groq response after 500"))
    ]
    mock_groq.chat.completions.create.return_value = groq_resp

    result = await client.chat(
        model="gemini-3.6-flash",
        messages=[{"role": "user", "content": "Explain HTTP"}],
    )

    assert result == "Groq response after 500"
    mock_groq.chat.completions.create.assert_called_once()


@pytest.mark.asyncio
async def test_gemini_http_503_falls_back_to_groq():
    """HTTP 503 Service Unavailable on Gemini triggers fallback to Groq."""
    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Service Unavailable")

    settings = _build_test_settings()
    client, mock_groq = _create_mocked_gemini_client(settings, httpx.MockTransport(mock_handler))

    groq_resp = MagicMock()
    groq_resp.choices = [
        MagicMock(message=MagicMock(content="Groq response after 503"))
    ]
    mock_groq.chat.completions.create.return_value = groq_resp

    result = await client.chat(
        model="gemini-3.6-flash",
        messages=[{"role": "user", "content": "Explain Subnets"}],
    )

    assert result == "Groq response after 503"
    mock_groq.chat.completions.create.assert_called_once()


@pytest.mark.asyncio
async def test_gemini_connect_timeout_falls_back_to_groq():
    """Network connection timeout on Gemini triggers fallback to Groq."""
    def mock_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("Connection timed out", request=request)

    settings = _build_test_settings()
    client, mock_groq = _create_mocked_gemini_client(settings, httpx.MockTransport(mock_handler))

    groq_resp = MagicMock()
    groq_resp.choices = [
        MagicMock(message=MagicMock(content="Groq response after timeout"))
    ]
    mock_groq.chat.completions.create.return_value = groq_resp

    result = await client.chat(
        model="gemini-3.6-flash",
        messages=[{"role": "user", "content": "Explain BGP"}],
    )

    assert result == "Groq response after timeout"
    mock_groq.chat.completions.create.assert_called_once()


# ─── TEST 4: Gemini Ineligible Errors -> Groq is NOT called ──────
@pytest.mark.parametrize("status_code", [400, 401, 403, 404, 422])
@pytest.mark.asyncio
async def test_gemini_client_error_does_not_fall_back(status_code: int):
    """Client errors (400, 401, 403, 404, 422) raise immediately and DO NOT call Groq."""
    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, text=f"Client error {status_code}")

    settings = _build_test_settings()
    client, mock_groq = _create_mocked_gemini_client(settings, httpx.MockTransport(mock_handler))

    with pytest.raises(httpx.HTTPStatusError) as exc_info:
        await client.chat(
            model="gemini-3.6-flash",
            messages=[{"role": "user", "content": "Test"}],
        )

    assert exc_info.value.response.status_code == status_code
    mock_groq.chat.completions.create.assert_not_called()


# ─── TEST 5: Groq Failure after Gemini Failure -> Error Propagated
@pytest.mark.asyncio
async def test_groq_failure_after_gemini_failure_propagates_error():
    """When Gemini fails and Groq fallback also fails, the error is propagated with cause preserved."""
    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json=GEMINI_DAILY_429_PAYLOAD)

    settings = _build_test_settings()
    client, mock_groq = _create_mocked_gemini_client(settings, httpx.MockTransport(mock_handler))

    mock_groq.chat.completions.create.side_effect = RuntimeError("Groq service completely unavailable")

    with pytest.raises(RuntimeError) as exc_info:
        await client.chat(
            model="gemini-3.6-flash",
            messages=[{"role": "user", "content": "Explain OSI"}],
        )

    assert "Groq service completely unavailable" in str(exc_info.value)
    # The cause is the original QuotaExhaustedError from Gemini
    assert isinstance(exc_info.value.__cause__, QuotaExhaustedError)


# ─── TEST 6: JSON Requests (chat_json) Fallback ───────────────────
@pytest.mark.asyncio
async def test_chat_json_falls_back_to_groq_and_parses():
    """chat_json successfully falls back to Groq and parses the structured JSON payload."""
    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json=GEMINI_DAILY_429_PAYLOAD)

    settings = _build_test_settings()
    client, mock_groq = _create_mocked_gemini_client(settings, httpx.MockTransport(mock_handler))

    json_content = json.dumps({"topic": "OSI Model", "steps": [{"index": 0, "title": "Physical Layer"}]})
    groq_resp = MagicMock()
    groq_resp.choices = [
        MagicMock(message=MagicMock(content=json_content))
    ]
    mock_groq.chat.completions.create.return_value = groq_resp

    result = await client.chat_json(
        model="gemini-3.6-flash",
        messages=[{"role": "user", "content": "Generate plan"}],
    )

    assert isinstance(result, dict)
    assert result["topic"] == "OSI Model"
    assert len(result["steps"]) == 1
    mock_groq.chat.completions.create.assert_called_once()
    call_kwargs = mock_groq.chat.completions.create.call_args.kwargs
    assert call_kwargs["response_format"] == {"type": "json_object"}


# ─── TEST 7: Streaming Fallback ──────────────────────────────────
@pytest.mark.asyncio
async def test_streaming_fallback_before_yielding_succeeds():
    """Streaming falls back to Groq stream when Gemini fails before any chunk is yielded."""
    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json=GEMINI_DAILY_429_PAYLOAD)

    settings = _build_test_settings()
    client, mock_groq = _create_mocked_gemini_client(settings, httpx.MockTransport(mock_handler))

    async def fake_stream_chunks():
        for token in ["Streaming ", "from ", "Groq."]:
            chunk = MagicMock()
            chunk.choices = [MagicMock(delta=MagicMock(content=token))]
            yield chunk

    mock_groq.chat.completions.create.return_value = fake_stream_chunks()

    collected = []
    async for chunk in client.chat_stream(
        model="gemini-3.6-flash",
        messages=[{"role": "user", "content": "Stream explanation"}],
    ):
        collected.append(chunk)

    assert "".join(collected) == "Streaming from Groq."
    mock_groq.chat.completions.create.assert_called_once()


@pytest.mark.asyncio
async def test_streaming_does_not_fall_back_after_partial_yield():
    """When Gemini fails after yielding partial content, Groq is NOT called to prevent corrupted output."""
    class StreamingTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            async def failing_stream():
                yield b'data: {"choices": [{"delta": {"content": "First partial chunk"}}]}\n\n'
                # Mid-stream error after yielding
                raise httpx.ReadTimeout("Mid-stream read timeout", request=request)

            return httpx.Response(200, content=failing_stream(), request=request)

    settings = _build_test_settings()
    client = LLMClient(settings=settings)
    client._http_client = httpx.AsyncClient(
        transport=StreamingTransport(),
        headers=client._http_client.headers,
        timeout=httpx.Timeout(settings.llm_timeout, connect=15.0),
    )

    mock_groq = MagicMock()
    mock_groq.chat = MagicMock()
    mock_groq.chat.completions = MagicMock()
    mock_groq.chat.completions.create = AsyncMock()
    client._fallback_groq_client = mock_groq

    collected = []
    with pytest.raises(httpx.ReadTimeout):
        async for chunk in client.chat_stream(
            model="gemini-3.6-flash",
            messages=[{"role": "user", "content": "Stream partial"}],
        ):
            collected.append(chunk)

    # Exactly 1 partial chunk was yielded before the exception
    assert collected == ["First partial chunk"]
    # Groq was NOT called!
    mock_groq.chat.completions.create.assert_not_called()


# ─── TEST 8: Missing Groq Key -> Existing Gemini Behavior ─────────
@pytest.mark.asyncio
async def test_missing_groq_key_preserves_existing_behavior():
    """When GROQ_API_KEY is empty/missing, _fallback_groq_client is None and QuotaExhaustedError is raised."""
    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json=GEMINI_DAILY_429_PAYLOAD)

    settings = _build_test_settings(groq_api_key="")
    client = LLMClient(settings=settings)
    assert client._fallback_groq_client is None

    client._http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(mock_handler),
        headers=client._http_client.headers,
        timeout=httpx.Timeout(settings.llm_timeout, connect=15.0),
    )

    with pytest.raises(QuotaExhaustedError):
        await client.chat(
            model="gemini-3.6-flash",
            messages=[{"role": "user", "content": "Explain firewalls"}],
        )


# ─── TEST 9: Non-Gemini Providers Remain Unchanged ────────────────
def test_groq_primary_initialization_unchanged():
    """LLM_PROVIDER=groq initializes primary _groq_client with no fallback client."""
    settings = _build_test_settings(llm_provider=LLMProvider.GROQ, groq_api_key=FAKE_GROQ_KEY)
    client = LLMClient(settings=settings)

    assert client.settings.llm_provider == LLMProvider.GROQ
    assert client._groq_client is not None
    assert client._fallback_groq_client is None
    assert client._http_client is None


def test_ollama_provider_unchanged():
    """LLM_PROVIDER=ollama initializes HTTP client with Ollama URL and no Groq fallback."""
    settings = _build_test_settings(llm_provider=LLMProvider.OLLAMA, llm_base_url="http://localhost:11434/v1")
    client = LLMClient(settings=settings)

    assert client.settings.llm_provider == LLMProvider.OLLAMA
    assert client._groq_client is None
    assert client._fallback_groq_client is None
    assert client._http_client is not None
    assert client._base_url == "http://localhost:11434/v1"


# ─── TEST 10: Model Selection & Model Not Found Handling ──────────
@pytest.mark.asyncio
async def test_fallback_uses_configured_groq_model():
    """Verify fallback uses the model specified by GROQ_FALLBACK_MODEL."""
    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json=GEMINI_DAILY_429_PAYLOAD)

    custom_model = "openai/gpt-oss-120b"
    settings = _build_test_settings(groq_fallback_model=custom_model)
    client, mock_groq = _create_mocked_gemini_client(settings, httpx.MockTransport(mock_handler))

    groq_resp = MagicMock()
    groq_resp.choices = [MagicMock(message=MagicMock(content="120b answer"))]
    mock_groq.chat.completions.create.return_value = groq_resp

    result = await client.chat(
        model="gemini-3.6-flash",
        messages=[{"role": "user", "content": "Test"}],
    )

    assert result == "120b answer"
    call_kwargs = mock_groq.chat.completions.create.call_args.kwargs
    assert call_kwargs["model"] == custom_model


@pytest.mark.asyncio
async def test_groq_model_not_found_handling_chat():
    """Verify Groq HTTP 404 model_not_found error is logged with clear diagnostic and propagated."""
    class FakeGroqNotFoundError(Exception):
        status_code = 404
        def __str__(self):
            return "Error code: 404 - {'error': {'message': 'The model `llama-3.1-8b-instant` does not exist', 'type': 'invalid_request_error', 'code': 'model_not_found'}}"

    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json=GEMINI_DAILY_429_PAYLOAD)

    settings = _build_test_settings(groq_fallback_model="non-existent-model")
    client, mock_groq = _create_mocked_gemini_client(settings, httpx.MockTransport(mock_handler))

    mock_groq.chat.completions.create.side_effect = FakeGroqNotFoundError()

    with pytest.raises(FakeGroqNotFoundError) as exc_info:
        await client.chat(
            model="gemini-3.6-flash",
            messages=[{"role": "user", "content": "Explain OSI"}],
        )

    assert exc_info.value.status_code == 404
    assert isinstance(exc_info.value.__cause__, QuotaExhaustedError)


@pytest.mark.asyncio
async def test_groq_model_not_found_handling_chat_json_no_retry():
    """Verify chat_json aborts immediately when Groq fallback fails with model_not_found (no redundant retry)."""
    class FakeGroqNotFoundError(Exception):
        status_code = 404
        def __str__(self):
            return "Error code: 404 - model_not_found"

    gemini_calls = 0
    def mock_handler(request: httpx.Request) -> httpx.Response:
        nonlocal gemini_calls
        gemini_calls += 1
        return httpx.Response(429, json=GEMINI_DAILY_429_PAYLOAD)

    settings = _build_test_settings(groq_fallback_model="non-existent-model")
    client, mock_groq = _create_mocked_gemini_client(settings, httpx.MockTransport(mock_handler))

    mock_groq.chat.completions.create.side_effect = FakeGroqNotFoundError()

    with pytest.raises(FakeGroqNotFoundError):
        await client.chat_json(
            model="gemini-3.6-flash",
            messages=[{"role": "user", "content": "Generate JSON"}],
        )

    # Exactly 1 Gemini call — NO redundant standard chat retry!
    assert gemini_calls == 1
    # Exactly 1 Groq fallback attempt
    assert mock_groq.chat.completions.create.call_count == 1


# ─── TEST 11: Credential Safety in Logging ────────────────────────
@pytest.mark.asyncio
async def test_credential_safety_during_fallback_logs():
    """Verify that provider fallback logs do not leak Gemini API key or Groq API key."""
    class LogCaptureHandler(logging.Handler):
        def __init__(self):
            super().__init__()
            self.records = []

        def emit(self, record):
            self.records.append(self.format(record))

    log_handler = LogCaptureHandler()
    logger = logging.getLogger("services.llm_client")
    logger.addHandler(log_handler)

    def mock_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json=GEMINI_DAILY_429_PAYLOAD)

    settings = _build_test_settings()
    client, mock_groq = _create_mocked_gemini_client(settings, httpx.MockTransport(mock_handler))

    groq_resp = MagicMock()
    groq_resp.choices = [MagicMock(message=MagicMock(content="Groq fallback output"))]
    mock_groq.chat.completions.create.return_value = groq_resp

    try:
        await client.chat(
            model="gemini-3.6-flash",
            messages=[{"role": "user", "content": "Explain DNS"}],
        )
    finally:
        logger.removeHandler(log_handler)

    all_logs = " ".join(log_handler.records)
    # Ensure neither key appears in log output
    assert FAKE_GEMINI_KEY not in all_logs
    assert FAKE_GROQ_KEY not in all_logs
    # Ensure fallback was logged cleanly with verified model
    assert "Falling back to Groq provider with model 'openai/gpt-oss-20b'" in all_logs
