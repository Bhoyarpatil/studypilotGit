"""
EduTechAI — Tests for Gemini Quota-Aware 429 Classification & Retry/Fallback Prevention

Verifies:
1. Daily quota 429 on chat() stops immediately with 1 HTTP attempt (no retries).
2. Daily quota 429 on chat_json() stops immediately with 1 HTTP attempt (no fallback chat, no retries).
3. Daily quota 429 on chat_stream() stops immediately with 1 HTTP attempt (no retries).
4. Transient rate limits (RPM/TPM) still retry with backoff and succeed.
5. Successful requests function normally with 1 HTTP attempt.
6. Orchestrator offline plan fallback functions correctly with 1 HTTP attempt (no duplicate requests).
7. Socratic Tutor and Quiz Agent offline fallbacks function correctly without request multiplication.
8. Sensitive credentials and API keys are never leaked in quota exhaustion logs.
"""

import json
import logging

import httpx
import pytest

from config import LLMProvider, Settings
from services.llm_client import LLMClient, QuotaExhaustedError
from models.shared_memory import SharedMemory
from models.schemas import MilestoneStep, LearningMode
from agents.orchestrator import OrchestratorAgent
from agents.socratic_tutor import SocraticTutorAgent
from agents.quiz_agent import QuizAgent

FAKE_KEY = "fake-gemini-quota-audit-key-999"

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
    max_retries: int = 3,
    retry_delay: float = 0.01,
) -> Settings:
    return Settings(
        llm_provider=LLMProvider.GEMINI,
        gemini_api_key=FAKE_KEY,
        llm_base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        groq_max_retries=max_retries,
        groq_retry_delay=retry_delay,
        _env_file=None,
    )


def _create_mocked_client(settings: Settings, transport: httpx.MockTransport) -> LLMClient:
    client = LLMClient(settings=settings)
    assert client._http_client is not None
    client._http_client = httpx.AsyncClient(
        transport=transport,
        headers=client._http_client.headers,
        timeout=httpx.Timeout(settings.llm_timeout, connect=15.0),
    )
    return client


# ─── TEST 1: Daily Quota 429 on chat() ───────────────────────────
@pytest.mark.asyncio
async def test_chat_daily_quota_single_attempt_no_retry():
    """Verify chat() on daily quota 429 makes exactly 1 HTTP attempt and raises QuotaExhaustedError."""
    call_count = 0

    def mock_handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(429, json=GEMINI_DAILY_429_PAYLOAD)

    settings = _build_test_settings(max_retries=3)
    client = _create_mocked_client(settings, httpx.MockTransport(mock_handler))

    with pytest.raises(QuotaExhaustedError) as exc_info:
        await client.chat(
            model="gemini-3.6-flash",
            messages=[{"role": "user", "content": "Explain OSI model"}],
        )

    # Exactly 1 HTTP attempt — ZERO retries!
    assert call_count == 1
    assert exc_info.value.quota_id == "GenerateRequestsPerDayPerProjectPerModel-FreeTier"
    assert exc_info.value.quota_metric == "generativelanguage.googleapis.com/generate_content_free_tier_requests"
    assert exc_info.value.retry_delay == 82948.0


# ─── TEST 2: Daily Quota 429 on chat_json() ──────────────────────
@pytest.mark.asyncio
async def test_chat_json_daily_quota_single_attempt_no_fallback():
    """Verify chat_json() on daily quota 429 makes exactly 1 HTTP attempt with NO fallback chat()."""
    call_count = 0

    def mock_handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(429, json=GEMINI_DAILY_429_PAYLOAD)

    settings = _build_test_settings(max_retries=3)
    client = _create_mocked_client(settings, httpx.MockTransport(mock_handler))

    with pytest.raises(QuotaExhaustedError) as exc_info:
        await client.chat_json(
            model="gemini-3.6-flash",
            messages=[{"role": "user", "content": "Generate JSON plan"}],
        )

    # Must be exactly 1 HTTP attempt — NOT 8! (NO retry, NO fallback)
    assert call_count == 1
    assert exc_info.value.retry_delay == 82948.0


# ─── TEST 3: Daily Quota 429 on chat_stream() ────────────────────
@pytest.mark.asyncio
async def test_chat_stream_daily_quota_single_attempt_no_retry():
    """Verify chat_stream() on daily quota 429 makes exactly 1 HTTP attempt and raises QuotaExhaustedError."""
    call_count = 0

    def mock_handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(429, json=GEMINI_DAILY_429_PAYLOAD)

    settings = _build_test_settings(max_retries=3)
    client = _create_mocked_client(settings, httpx.MockTransport(mock_handler))

    with pytest.raises(QuotaExhaustedError):
        async for _ in client.chat_stream(
            model="gemini-3.6-flash",
            messages=[{"role": "user", "content": "Stream explanation"}],
        ):
            pass

    # Exactly 1 HTTP attempt — ZERO retries!
    assert call_count == 1


# ─── TEST 4: Transient 429 Retries & Succeeds ────────────────────
@pytest.mark.asyncio
async def test_transient_429_retries_and_succeeds():
    """Verify short transient 429 (RPM/TPM) retries with backoff and succeeds."""
    call_count = 0
    transient_429 = {
        "error": {
            "code": 429,
            "message": "Rate limit exceeded. Try again in 2s.",
            "status": "RESOURCE_EXHAUSTED",
            "details": [
                {
                    "@type": "type.googleapis.com/google.rpc.RetryInfo",
                    "retryDelay": "2s",
                }
            ],
        }
    }
    success_200 = {
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": "Transient recovery successful.",
                }
            }
        ]
    }

    def mock_handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        if call_count < 3:
            return httpx.Response(429, json=transient_429)
        return httpx.Response(200, json=success_200)

    settings = _build_test_settings(max_retries=3, retry_delay=0.01)
    client = _create_mocked_client(settings, httpx.MockTransport(mock_handler))

    result = await client.chat(
        model="gemini-3.6-flash",
        messages=[{"role": "user", "content": "Hello"}],
    )

    assert result == "Transient recovery successful."
    assert call_count == 3  # 1 initial + 2 retries


# ─── TEST 5: Successful Request Normal Behavior ──────────────────
@pytest.mark.asyncio
async def test_successful_request_normal_behavior():
    """Verify normal successful calls make 1 HTTP attempt and return correct parsed results."""
    call_count = 0

    def mock_handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": json.dumps({"status": "ok", "topic": "Networking"}),
                        }
                    }
                ]
            },
        )

    settings = _build_test_settings()
    client = _create_mocked_client(settings, httpx.MockTransport(mock_handler))

    res_json = await client.chat_json(
        model="gemini-3.6-flash",
        messages=[{"role": "user", "content": "Get status"}],
    )

    assert res_json == {"status": "ok", "topic": "Networking"}
    assert call_count == 1


# ─── TEST 6: Orchestrator Provider Failure Stops Immediately ─────
@pytest.mark.asyncio
async def test_orchestrator_preserves_offline_fallback_without_duplicate_calls():
    """Verify Orchestrator on quota exhaustion stops immediately with 1 HTTP attempt and does not disguise generic step as success."""
    call_count = 0

    def mock_handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(429, json=GEMINI_DAILY_429_PAYLOAD)

    settings = _build_test_settings()
    client = _create_mocked_client(settings, httpx.MockTransport(mock_handler))

    orchestrator = OrchestratorAgent(llm_client=client)
    memory = SharedMemory(
        session_id="test-session-quota",
        user_id="test-user",
        topic="Computer Networks",
        learning_mode=LearningMode.BITE_SIZED,
        student_level="undergraduate",
    )

    # Execute orchestrator — must raise without retrying or disguising a fake plan
    with pytest.raises(QuotaExhaustedError):
        await orchestrator.execute(memory)

    # Must make exactly 1 HTTP call (NOT 8!)
    assert call_count == 1


# ─── TEST 7: Socratic Tutor & Quiz Provider Failure Handling ──────
@pytest.mark.asyncio
async def test_tutor_and_quiz_fallback_on_quota_exhaustion():
    """Verify Tutor streaming yields error and Quiz returns empty list without generic filler questions."""
    tutor_calls = 0
    quiz_calls = 0

    def tutor_handler(request: httpx.Request) -> httpx.Response:
        nonlocal tutor_calls
        tutor_calls += 1
        return httpx.Response(429, json=GEMINI_DAILY_429_PAYLOAD)

    def quiz_handler(request: httpx.Request) -> httpx.Response:
        nonlocal quiz_calls
        quiz_calls += 1
        return httpx.Response(429, json=GEMINI_DAILY_429_PAYLOAD)

    settings = _build_test_settings()
    tutor_client = _create_mocked_client(settings, httpx.MockTransport(tutor_handler))
    quiz_client = _create_mocked_client(settings, httpx.MockTransport(quiz_handler))

    tutor = SocraticTutorAgent(llm_client=tutor_client)
    quiz = QuizAgent(llm_client=quiz_client)

    memory = SharedMemory(
        session_id="test-session",
        user_id="test-user",
        topic="Operating Systems",
        learning_mode=LearningMode.BITE_SIZED,
        student_level="undergraduate",
        steps=[
            MilestoneStep(index=0, title="Processes & Threads", description="Process models"),
        ],
    )

    # 1. Stream tutor explanation
    chunks = []
    async for chunk in tutor.stream_explanation(memory, 0):
        chunks.append(chunk)

    assert tutor_calls == 1  # Exactly 1 HTTP attempt
    combined = "".join(chunks)
    assert "Streaming interrupted:" in combined

    # 2. Quiz generation returns empty list to activate retry/skip UI
    step = memory.steps[0]
    questions = await quiz.generate_quiz(step, topic="Operating Systems", student_level="undergraduate")

    assert quiz_calls == 1  # Exactly 1 HTTP attempt (chat_json primary with no fallback/retry)
    assert questions == []  # Empty quiz returned on failure to activate frontend retry/skip banner


# ─── TEST 8: Credential Safety in Logging ────────────────────────
@pytest.mark.asyncio
async def test_credential_safety_in_quota_logs():
    """Verify that quota exhaustion logs contain diagnostics but NEVER leak API keys or Bearer tokens."""
    class LogCaptureHandler(logging.Handler):
        def __init__(self):
            super().__init__()
            self.records = []
            self.messages = []

        def emit(self, record):
            self.records.append(record)
            self.messages.append(record.getMessage())

    handler = LogCaptureHandler()
    llm_logger = logging.getLogger("services.llm_client")
    old_level = llm_logger.level
    old_disabled = llm_logger.disabled
    llm_logger.disabled = False
    llm_logger.setLevel(logging.DEBUG)
    llm_logger.addHandler(handler)

    try:
        def mock_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, json=GEMINI_DAILY_429_PAYLOAD)

        settings = _build_test_settings()
        client = _create_mocked_client(settings, httpx.MockTransport(mock_handler))

        with pytest.raises(QuotaExhaustedError):
            await client.chat(model="gemini-3.6-flash", messages=[{"role": "user", "content": "Test"}])

        all_logs = " ".join(handler.messages)

        # Diagnostic metadata must be present
        assert "Daily quota exhausted" in all_logs
        assert "GenerateRequestsPerDayPerProjectPerModel-FreeTier" in all_logs
        assert "82948" in all_logs

        # Sensitive credentials must NEVER be logged
        assert FAKE_KEY not in all_logs
        assert f"Bearer {FAKE_KEY}" not in all_logs
    finally:
        llm_logger.removeHandler(handler)
        llm_logger.setLevel(old_level)
        llm_logger.disabled = old_disabled
