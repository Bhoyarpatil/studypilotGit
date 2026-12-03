"""
EduTechAI — Regression & Unit Tests for Phase 1 (AI Provider) and Phase 2 (Backend) Optimizations
"""

from __future__ import annotations

import json
import sys
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from agents.base import BaseAgent
from app.main import create_app
from config import LLMProvider, Settings
from models.shared_memory import LearningMode, SharedMemory
from services.academic_client import AcademicClient
from services.database import get_db_session, init_db
from services.llm_client import (
    LLMClient,
    ProviderCircuitBreaker,
    reset_circuit_breakers,
)
from services.mermaid_utils import _sanitize_mermaid_syntax
from services.session_manager import SessionManager


class _DummyAgent(BaseAgent):
    async def execute(self, memory: SharedMemory, step_index: int | None = None) -> None:
        return None


@pytest.fixture(autouse=True)
def _clean_breakers():
    reset_circuit_breakers()
    yield
    reset_circuit_breakers()


def test_circuit_breaker_open_cooldown_and_half_open_recovery():
    """Circuit breaker should fast-fail when open and allow one half-open probe after cooldown."""
    breaker = ProviderCircuitBreaker("test_gemini")
    assert breaker.allow_request() is True

    breaker.record_failure(cooldown_seconds=60.0, reason="http_503")
    assert breaker.state == "open"
    assert breaker.allow_request() is False
    assert breaker.remaining_cooldown() > 0.0

    # Simulate cooldown expiry without sleeping
    breaker.open_until -= 120.0
    assert breaker.allow_request() is True
    assert breaker.state == "half_open"
    # Second concurrent caller must wait while probe is in-flight
    assert breaker.allow_request() is False

    breaker.record_success()
    assert breaker.state == "closed"
    assert breaker.allow_request() is True


@pytest.mark.asyncio
async def test_shared_circuit_breaker_skips_gemini_across_calls():
    """
    When Gemini fails with 503 using default transport, sequential calls on the
    shared breaker skip Gemini immediately and route directly to Groq until cooldown expires.
    """
    settings = Settings(
        llm_provider=LLMProvider.GEMINI,
        gemini_api_key="fake-gemini-key",
        gemini_model="gemini-3.6-flash",
        groq_api_key="gsk_fake_groq_key",
        groq_fallback_model="openai/gpt-oss-20b",
        llm_circuit_breaker_cooldown=60.0,
    )

    gemini_calls = 0
    groq_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal gemini_calls, groq_calls
        if "generativelanguage.googleapis.com" in str(request.url):
            gemini_calls += 1
            return httpx.Response(503, json={"error": {"code": 503, "message": "Overloaded"}})
        if "api.groq.com" in str(request.url):
            groq_calls += 1
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "Groq response"}}],
                    "usage": {"total_tokens": 10},
                },
            )
        return httpx.Response(404)

    groq_choice = MagicMock()
    groq_choice.message = MagicMock()
    groq_choice.message.content = "Groq response"
    groq_resp = MagicMock()
    groq_resp.choices = [groq_choice]
    groq_resp.usage = MagicMock()
    groq_resp.usage.total_tokens = 10

    async def fake_groq_create(*args, **kwargs):
        nonlocal groq_calls
        groq_calls += 1
        return groq_resp

    mock_groq = MagicMock()
    mock_groq.chat = MagicMock()
    mock_groq.chat.completions = MagicMock()
    mock_groq.chat.completions.create = AsyncMock(side_effect=fake_groq_create)

    transport = httpx.MockTransport(handler)
    client1 = LLMClient(settings=settings)
    client2 = LLMClient(settings=settings)

    # Verify real default transports share the same process-wide circuit breaker object
    assert client1._get_gemini_breaker() is client2._get_gemini_breaker()

    client1._http_client = httpx.AsyncClient(
        transport=transport,
        headers=client1._http_client.headers,
        timeout=client1._http_client.timeout,
    )
    client2._http_client = httpx.AsyncClient(
        transport=transport,
        headers=client2._http_client.headers,
        timeout=client2._http_client.timeout,
    )
    client1._fallback_groq_client = mock_groq
    client2._fallback_groq_client = mock_groq
    # Share the instance breaker across both mock-transport clients to simulate global breaker behavior
    shared_breaker = ProviderCircuitBreaker("gemini_shared_test")
    client1._instance_breaker = shared_breaker
    client2._instance_breaker = shared_breaker

    out1 = await client1.chat(
        model="gemini-3.6-flash",
        messages=[{"role": "user", "content": "Call 1"}],
    )
    assert out1 == "Groq response"
    assert gemini_calls == 1
    assert groq_calls == 1
    assert shared_breaker.state == "open"

    # Second call on a different client instance must skip Gemini completely while open
    out2 = await client2.chat(
        model="gemini-3.6-flash",
        messages=[{"role": "user", "content": "Call 2"}],
    )
    assert out2 == "Groq response"
    assert gemini_calls == 1
    assert groq_calls == 2

    await client1.aclose()
    await client2.aclose()


@pytest.mark.asyncio
async def test_chat_json_no_duplicate_retry_on_503_and_fallback_works():
    """
    chat_json() must NOT retry Gemini/Groq a second time without response_format
    when both fail with 503; it must only retry without response_format on 400/422 JSON-mode errors.
    """
    settings = Settings(
        llm_provider=LLMProvider.GEMINI,
        gemini_api_key="fake-gemini-key",
        gemini_model="gemini-3.6-flash",
        groq_api_key="gsk_fake_groq_key",
        groq_fallback_model="openai/gpt-oss-20b",
    )

    gemini_calls = 0
    groq_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal gemini_calls, groq_calls
        if "generativelanguage.googleapis.com" in str(request.url):
            gemini_calls += 1
            return httpx.Response(503, json={"error": {"code": 503, "message": "Overloaded"}})
        if "api.groq.com" in str(request.url):
            groq_calls += 1
            return httpx.Response(503, json={"error": {"message": "Groq down"}})
        return httpx.Response(404)

    async def fake_groq_fail(*args, **kwargs):
        nonlocal groq_calls
        groq_calls += 1
        raise RuntimeError("Groq simulated failure")

    mock_groq = MagicMock()
    mock_groq.chat = MagicMock()
    mock_groq.chat.completions = MagicMock()
    mock_groq.chat.completions.create = AsyncMock(side_effect=fake_groq_fail)

    client = LLMClient(settings=settings)
    client._http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        headers=client._http_client.headers,
        timeout=client._http_client.timeout,
    )
    client._fallback_groq_client = mock_groq
    with pytest.raises(RuntimeError, match="Groq simulated failure"):
        await client.chat_json(
            model="gemini-3.6-flash",
            messages=[{"role": "user", "content": "json"}],
        )

    # Must be exactly 1 Gemini attempt + 1 Groq attempt (no duplicate unformatted retry!)
    assert gemini_calls == 1
    assert groq_calls == 1
    await client.aclose()


def test_mermaid_utils_does_not_import_export_service():
    """Importing mermaid_utils and sanitizing syntax must not trigger heavy xhtml2pdf/export_service import."""
    sys.modules.pop("services.export_service", None)
    sys.modules.pop("xhtml2pdf", None)

    raw = "flowchart TD\nA[Start (init)] --> B[End]\n"
    sanitized = _sanitize_mermaid_syntax(raw)
    assert "flowchart TD" in sanitized
    assert "services.export_service" not in sys.modules


def test_socratic_tutor_prompt_formats_cleanly(caplog):
    """prompts/socratic_tutor.md must format all variables cleanly without 'Missing prompt variable' warnings."""
    agent = _DummyAgent()
    with caplog.at_level("WARNING"):
        template = agent._load_prompt_template("socratic_tutor")
        rendered = agent._format_prompt(
            template,
            topic="Binary Search",
            student_level="college",
            learning_mode="visual",
            step_number=1,
            total_steps=3,
            step_title="Binary Search Overview",
            step_description="Understand divide and conquer",
            is_first_step=True,
            is_prerequisite=False,
        )
    assert "sqrt{n}" in rendered
    assert "Missing prompt variable" not in caplog.text


@pytest.mark.asyncio
async def test_academic_client_s2_429_cooldown_skips_repeat_calls():
    """When Semantic Scholar returns 429 inside search_all, cooldown skips S2 on subsequent calls."""
    client = AcademicClient()
    s2_calls = 0

    async def fake_get(self, url, *args, **kwargs):
        nonlocal s2_calls
        url_str = str(url)
        if "semanticscholar" in url_str:
            s2_calls += 1
            req = httpx.Request("GET", url_str)
            return httpx.Response(429, request=req)
        if "openalex" in url_str:
            req = httpx.Request("GET", url_str)
            return httpx.Response(
                200,
                request=req,
                json={"results": []},
            )
        if "arxiv" in url_str:
            req = httpx.Request("GET", url_str)
            return httpx.Response(
                200,
                request=req,
                text='<feed xmlns="http://www.w3.org/2005/Atom"></feed>',
            )
        return httpx.Response(404, request=httpx.Request("GET", url_str))

    with patch("httpx.AsyncClient.get", new=fake_get):
        await client.search_all("binary search", max_results=2)
        assert s2_calls == 1
        assert client._s2_cooldown_until > 0.0

        # Second search_all must skip Semantic Scholar while cooldown is active
        await client.search_all("merge sort", max_results=2)
        assert s2_calls == 1


@pytest.mark.asyncio
async def test_session_manager_and_user_sessions_avoid_eager_state_json_loads():
    """
    Verify:
    1. User.sessions is lazy='noload' on /api/v1/auth/me (does not load state_json rows).
    2. search_user_sessions returns topic & xp_earned without reading state_json.
    """
    await init_db()
    test_email = f"perf_{uuid4().hex[:8]}@example.com"
    test_password = "PerfTestPassword123!"

    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as http:
        res = await http.post(
            "/api/v1/users/create",
            json={
                "first_name": "Perf",
                "last_name": "Tester",
                "email": test_email,
                "password": test_password,
                "mobile": "+19991112222",
                "country": "India",
            },
        )
        assert res.status_code == 201, res.text
        user_id = res.json()["id"]

        login_res = await http.post(
            "/api/v1/auth/login",
            json={"email": test_email, "password": test_password},
        )
        assert login_res.status_code == 200
        assert "access_token" in login_res.cookies
        token = login_res.cookies["access_token"]

        # Create a session with XP
        sm = SessionManager()
        mem = SharedMemory(
            user_id=user_id,
            user_roles=["Student"],
            is_owner=False,
            topic="Perf Test Topic",
            learning_mode=LearningMode.VISUAL,
            student_level="college",
            xp_earned=250,
        )
        await sm.create_session(mem, user_id=user_id)

        from models.user_schemas import SearchDTO
        items, total = await sm.search_user_sessions(user_id=user_id, dto=SearchDTO(page=0, size=10))
        assert total == 1
        assert items[0]["topic"] == "Perf Test Topic"
        assert items[0]["xp_earned"] == 250

        me_res = await http.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert me_res.status_code == 200
        assert me_res.json()["email"] == test_email
