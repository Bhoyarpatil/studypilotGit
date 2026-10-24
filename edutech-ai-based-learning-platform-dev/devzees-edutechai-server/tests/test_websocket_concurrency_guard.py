"""
EduTechAI — Tests for WebSocket Step-Generation Concurrency & Duplicate Guard

Verifies Phase 2 Requirements:
TEST 1: One start_step for session A / step 0 -> one _process_step execution.
TEST 2: Two simultaneous start_step events for session A / step 0 -> exactly one _process_step execution.
TEST 3: Three or more duplicate start_step events for the same session/step -> exactly one generation.
TEST 4: Session A / step 0 and Session B / step 0 simultaneously -> both generations run concurrently.
TEST 5: Generation raises an exception -> active-generation marker is cleared and subsequent start_step allowed.
TEST 6: Generation completes successfully -> active-generation marker is cleared and subsequent operation allowed.
TEST 7: Reconnect / duplicate plan event scenario -> no second concurrent generation for the same session/step.
GEMINI SAFETY: One legitimate step generation + duplicates does NOT produce duplicate LLM calls (mocked, 0 real quota used).
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from app.routers.websocket import StepGenerationGuard, _process_step, manager, step_guard
from models.schemas import LearningMode, MilestoneStep, StepStatus
from models.shared_memory import SharedMemory
from agents.synthesizer import SynthesizerAgent


class MockWebSocket:
    """Mock WebSocket for testing manager and event emissions."""

    def __init__(self):
        self.sent_json = []
        self.sent_text = []
        self.accepted = False
        self.closed = False

    async def accept(self):
        self.accepted = True

    async def send_json(self, data):
        self.sent_json.append(data)

    async def send_text(self, text):
        self.sent_text.append(text)

    async def close(self):
        self.closed = True


def _create_test_memory(session_id: str = "session-test-1", num_steps: int = 3) -> SharedMemory:
    """Create a minimal SharedMemory instance for testing."""
    memory = SharedMemory(
        session_id=session_id,
        topic="Computer Networks",
        learning_mode=LearningMode.BITE_SIZED,
        student_level="undergraduate",
    )
    memory.steps = [
        MilestoneStep(
            index=i,
            title=f"Step {i+1} Title",
            description=f"Step {i+1} Description",
            status=StepStatus.PENDING,
        )
        for i in range(num_steps)
    ]
    memory.current_step_index = 0
    return memory


@pytest.fixture(autouse=True)
def cleanup_guard():
    """Ensure step_guard and manager are cleared before and after every test."""
    step_guard.clear()
    manager.active_connections.clear()
    yield
    step_guard.clear()
    manager.active_connections.clear()


# ============================================================================
# UNIT TESTS: StepGenerationGuard Primitive
# ============================================================================

@pytest.mark.asyncio
async def test_guard_acquire_and_release():
    """Verify acquire, release, and is_active behavior."""
    guard = StepGenerationGuard()
    assert not guard.is_active("session_1", 0)

    # First acquisition succeeds
    assert await guard.acquire("session_1", 0) is True
    assert guard.is_active("session_1", 0) is True
    assert guard.active_count() == 1

    # Duplicate acquisition fails
    assert await guard.acquire("session_1", 0) is False

    # Different step on same session succeeds
    assert await guard.acquire("session_1", 1) is True
    assert guard.active_count() == 2

    # Different session on same step succeeds
    assert await guard.acquire("session_2", 0) is True
    assert guard.active_count() == 3

    # Release frees key
    await guard.release("session_1", 0)
    assert not guard.is_active("session_1", 0)
    assert guard.active_count() == 2

    # Re-acquire succeeds after release
    assert await guard.acquire("session_1", 0) is True


@pytest.mark.asyncio
async def test_guard_context_manager_guaranteed_cleanup_on_exception():
    """Verify lock_step async context manager guarantees release even on exception."""
    guard = StepGenerationGuard()

    with pytest.raises(ValueError):
        async with guard.lock_step("session_err", 0) as acquired:
            assert acquired is True
            assert guard.is_active("session_err", 0) is True
            raise ValueError("Simulated unexpected failure")

    # Marker must be cleared in finally block
    assert not guard.is_active("session_err", 0)
    assert guard.active_count() == 0

    # Can acquire again after failure
    assert await guard.acquire("session_err", 0) is True


# ============================================================================
# REQUIRED TEST 1: One start_step -> One execution
# ============================================================================

@pytest.mark.asyncio
async def test_1_single_start_step_executes_once():
    """TEST 1: One start_step for session A / step 0 -> one _process_step execution."""
    session_id = "session_A"
    memory = _create_test_memory(session_id)
    ws = MockWebSocket()
    await manager.connect(session_id, ws)

    synthesizer = SynthesizerAgent()
    execution_count = 0

    async def mock_stream_explanation(mem, step_idx):
        nonlocal execution_count
        execution_count += 1
        yield "Chunk 1"
        yield "Chunk 2"

    with patch("agents.socratic_tutor.SocraticTutorAgent.stream_explanation", side_effect=mock_stream_explanation), \
         patch("agents.quiz_agent.QuizAgent.execute", new_callable=AsyncMock), \
         patch("services.session_manager.SessionManager.update_session", new_callable=AsyncMock):

        await _process_step(session_id, memory, 0, synthesizer)

    assert execution_count == 1
    assert not step_guard.is_active(session_id, 0)
    assert step_guard.active_count() == 0


# ============================================================================
# REQUIRED TEST 2: Two simultaneous start_step events -> Exactly one execution
# ============================================================================

@pytest.mark.asyncio
async def test_2_two_simultaneous_start_steps_execute_exactly_once():
    """TEST 2: Two simultaneous start_step events for session A / step 0 -> exactly one _process_step execution."""
    session_id = "session_A"
    memory = _create_test_memory(session_id)
    ws = MockWebSocket()
    await manager.connect(session_id, ws)

    synthesizer = SynthesizerAgent()
    execution_count = 0

    async def mock_stream_explanation(mem, step_idx):
        nonlocal execution_count
        execution_count += 1
        await asyncio.sleep(0.05)  # Simulate generation latency
        yield "Explanation tokens..."

    with patch("agents.socratic_tutor.SocraticTutorAgent.stream_explanation", side_effect=mock_stream_explanation), \
         patch("agents.quiz_agent.QuizAgent.execute", new_callable=AsyncMock), \
         patch("services.session_manager.SessionManager.update_session", new_callable=AsyncMock):

        # Trigger 2 simultaneous calls
        t1 = asyncio.create_task(_process_step(session_id, memory, 0, synthesizer))
        t2 = asyncio.create_task(_process_step(session_id, memory, 0, synthesizer))
        await asyncio.gather(t1, t2)

    # Exactly one generation occurred
    assert execution_count == 1
    # Guard was cleared after completion
    assert not step_guard.is_active(session_id, 0)
    assert step_guard.active_count() == 0

    # The duplicate call sent a status warning to client
    status_events = [m for m in ws.sent_json if m.get("event_type") == "status"]
    assert any("already in progress" in s.get("status", "") for s in status_events)


# ============================================================================
# REQUIRED TEST 3: Three or more duplicate start_steps -> Exactly one execution
# ============================================================================

@pytest.mark.asyncio
async def test_3_multiple_duplicate_start_steps_execute_exactly_once():
    """TEST 3: Three or more duplicate start_step events for the same session/step -> exactly one generation."""
    session_id = "session_A"
    memory = _create_test_memory(session_id)
    ws = MockWebSocket()
    await manager.connect(session_id, ws)

    synthesizer = SynthesizerAgent()
    execution_count = 0

    async def mock_stream_explanation(mem, step_idx):
        nonlocal execution_count
        execution_count += 1
        await asyncio.sleep(0.05)
        yield "Streaming token..."

    with patch("agents.socratic_tutor.SocraticTutorAgent.stream_explanation", side_effect=mock_stream_explanation), \
         patch("agents.quiz_agent.QuizAgent.execute", new_callable=AsyncMock), \
         patch("services.session_manager.SessionManager.update_session", new_callable=AsyncMock):

        # Trigger 5 simultaneous calls
        tasks = [
            asyncio.create_task(_process_step(session_id, memory, 0, synthesizer))
            for _ in range(5)
        ]
        await asyncio.gather(*tasks)

    assert execution_count == 1
    assert not step_guard.is_active(session_id, 0)
    assert step_guard.active_count() == 0


# ============================================================================
# REQUIRED TEST 4: Session A and Session B simultaneously -> Both allowed
# ============================================================================

@pytest.mark.asyncio
async def test_4_different_sessions_run_concurrently():
    """TEST 4: Session A / step 0 and Session B / step 0 simultaneously -> both generations are allowed."""
    session_A = "session_A"
    session_B = "session_B"
    memory_A = _create_test_memory(session_A)
    memory_B = _create_test_memory(session_B)

    ws_A = MockWebSocket()
    ws_B = MockWebSocket()
    await manager.connect(session_A, ws_A)
    await manager.connect(session_B, ws_B)

    synthesizer = SynthesizerAgent()
    executed_sessions = []

    async def mock_stream_explanation(mem, step_idx):
        executed_sessions.append(mem.session_id)
        await asyncio.sleep(0.05)
        yield f"Tokens for {mem.session_id}"

    with patch("agents.socratic_tutor.SocraticTutorAgent.stream_explanation", side_effect=mock_stream_explanation), \
         patch("agents.quiz_agent.QuizAgent.execute", new_callable=AsyncMock), \
         patch("services.session_manager.SessionManager.update_session", new_callable=AsyncMock):

        t_A = asyncio.create_task(_process_step(session_A, memory_A, 0, synthesizer))
        t_B = asyncio.create_task(_process_step(session_B, memory_B, 0, synthesizer))
        await asyncio.gather(t_A, t_B)

    assert len(executed_sessions) == 2
    assert "session_A" in executed_sessions
    assert "session_B" in executed_sessions
    assert not step_guard.is_active(session_A, 0)
    assert not step_guard.is_active(session_B, 0)
    assert step_guard.active_count() == 0


# ============================================================================
# REQUIRED TEST 5: Exception cleans up marker -> subsequent attempt allowed
# ============================================================================

@pytest.mark.asyncio
async def test_5_exception_clears_active_marker_and_allows_subsequent_start():
    """TEST 5: Generation raises an exception -> active marker is cleared and later start_step allowed."""
    session_id = "session_A"
    memory = _create_test_memory(session_id)
    ws = MockWebSocket()
    await manager.connect(session_id, ws)

    synthesizer = SynthesizerAgent()

    # Case 1: An exception occurs during streaming
    async def mock_stream_failure(mem, step_idx):
        yield "Starting..."
        raise RuntimeError("LLM network disruption")

    with patch("agents.socratic_tutor.SocraticTutorAgent.stream_explanation", side_effect=mock_stream_failure), \
         patch("agents.quiz_agent.QuizAgent.execute", new_callable=AsyncMock), \
         patch("services.session_manager.SessionManager.update_session", new_callable=AsyncMock):

        await _process_step(session_id, memory, 0, synthesizer)

    # Active marker must be cleared despite the failure
    assert not step_guard.is_active(session_id, 0)
    assert step_guard.active_count() == 0

    # Case 2: Subsequent legitimate start_step for the same session/step succeeds
    second_execution_count = 0

    async def mock_stream_success(mem, step_idx):
        nonlocal second_execution_count
        second_execution_count += 1
        yield "Recovered token..."

    with patch("agents.socratic_tutor.SocraticTutorAgent.stream_explanation", side_effect=mock_stream_success), \
         patch("agents.quiz_agent.QuizAgent.execute", new_callable=AsyncMock), \
         patch("services.session_manager.SessionManager.update_session", new_callable=AsyncMock):

        await _process_step(session_id, memory, 0, synthesizer)

    assert second_execution_count == 1
    assert not step_guard.is_active(session_id, 0)


# ============================================================================
# REQUIRED TEST 6: Successful completion clears marker -> subsequent operation allowed
# ============================================================================

@pytest.mark.asyncio
async def test_6_successful_completion_clears_marker_and_allows_later_operations():
    """TEST 6: Generation completes successfully -> active marker is cleared; later operation not blocked."""
    session_id = "session_A"
    memory = _create_test_memory(session_id)
    ws = MockWebSocket()
    await manager.connect(session_id, ws)

    synthesizer = SynthesizerAgent()
    step_0_runs = 0
    step_1_runs = 0

    async def mock_stream(mem, step_idx):
        nonlocal step_0_runs, step_1_runs
        if step_idx == 0:
            step_0_runs += 1
        elif step_idx == 1:
            step_1_runs += 1
        yield f"Tokens for step {step_idx}"

    with patch("agents.socratic_tutor.SocraticTutorAgent.stream_explanation", side_effect=mock_stream), \
         patch("agents.quiz_agent.QuizAgent.execute", new_callable=AsyncMock), \
         patch("services.session_manager.SessionManager.update_session", new_callable=AsyncMock):

        # First run step 0
        await _process_step(session_id, memory, 0, synthesizer)
        assert step_0_runs == 1
        assert not step_guard.is_active(session_id, 0)

        # Later regenerate step 0 (e.g. user requested regeneration)
        await _process_step(session_id, memory, 0, synthesizer)
        assert step_0_runs == 2
        assert not step_guard.is_active(session_id, 0)

        # Proceed to step 1
        await _process_step(session_id, memory, 1, synthesizer)
        assert step_1_runs == 1
        assert not step_guard.is_active(session_id, 1)


# ============================================================================
# REQUIRED TEST 7: Reconnect / duplicate plan event scenario
# ============================================================================

@pytest.mark.asyncio
async def test_7_reconnect_duplicate_plan_event_no_second_generation():
    """TEST 7: Reconnect while step generation is in-flight -> duplicate start_step does NOT launch second generation."""
    session_id = "session_reconnect"
    memory = _create_test_memory(session_id)

    ws_1 = MockWebSocket()
    await manager.connect(session_id, ws_1)

    synthesizer = SynthesizerAgent()
    generation_started = asyncio.Event()
    generation_finish = asyncio.Event()
    execution_count = 0

    async def mock_long_generation(mem, step_idx):
        nonlocal execution_count
        execution_count += 1
        generation_started.set()
        await generation_finish.wait()  # Hold in flight until signaled
        yield "Chunk 1"

    with patch("agents.socratic_tutor.SocraticTutorAgent.stream_explanation", side_effect=mock_long_generation), \
         patch("agents.quiz_agent.QuizAgent.execute", new_callable=AsyncMock), \
         patch("services.session_manager.SessionManager.update_session", new_callable=AsyncMock):

        # 1. Connection 1 triggers start_step
        t1 = asyncio.create_task(_process_step(session_id, memory, 0, synthesizer))
        await generation_started.wait()

        assert step_guard.is_active(session_id, 0) is True

        # 2. Reconnect occurs: Connection 2 connects
        ws_2 = MockWebSocket()
        await manager.connect(session_id, ws_2)

        # 3. Connection 2 receives plan event and dispatches start_step for the same step 0
        t2 = asyncio.create_task(_process_step(session_id, memory, 0, synthesizer))
        await t2  # The duplicate call should immediately return without blocking

        # Assert duplicate was rejected immediately
        assert execution_count == 1
        assert any("already in progress" in s.get("status", "") for s in ws_2.sent_json)

        # 4. Finish the original generation
        generation_finish.set()
        await t1

        # Assert total executions is still exactly 1
        assert execution_count == 1
        assert not step_guard.is_active(session_id, 0)


# ============================================================================
# GEMINI REQUEST SAFETY VERIFICATION
# ============================================================================

@pytest.mark.asyncio
async def test_gemini_request_safety_mocked_no_duplicate_llm_calls():
    """
    Verify with mocked LLM transport that one legitimate step generation
    plus duplicate start_step events does NOT produce duplicate Tutor/Quiz LLM calls.
    Zero real Gemini API quota consumed.
    """
    session_id = "session_gemini_safety"
    memory = _create_test_memory(session_id)
    ws = MockWebSocket()
    await manager.connect(session_id, ws)

    synthesizer = SynthesizerAgent()

    tutor_llm_calls = 0
    quiz_llm_calls = 0

    async def mock_tutor_stream(messages, **kwargs):
        nonlocal tutor_llm_calls
        tutor_llm_calls += 1
        await asyncio.sleep(0.05)
        yield "This is a concept explanation.\n\nSocratic Questions:\n1. Why does this matter?\n2. What is next?"

    async def mock_quiz_chat_json(messages, **kwargs):
        nonlocal quiz_llm_calls
        quiz_llm_calls += 1
        return {
            "questions": [
                {
                    "question": "What is bandwidth?",
                    "options": ["Speed", "Capacity", "Latency", "Protocol"],
                    "correct_answer": 1,
                    "explanation": "Capacity of the link",
                }
            ]
        }

    # Patch the underlying LLM client methods directly
    with patch("services.llm_client.LLMClient.chat_stream", side_effect=mock_tutor_stream), \
         patch("services.llm_client.LLMClient.chat_json", side_effect=mock_quiz_chat_json), \
         patch("services.session_manager.SessionManager.update_session", new_callable=AsyncMock):

        # Launch 1 legitimate + 3 duplicate start_steps simultaneously
        tasks = [
            asyncio.create_task(_process_step(session_id, memory, 0, synthesizer))
            for _ in range(4)
        ]
        await asyncio.gather(*tasks)

    # In the architecture: 1 tutor chat_stream call + 1 quiz chat_json call per step
    assert tutor_llm_calls == 1, f"Expected 1 tutor LLM call, got {tutor_llm_calls}"
    assert quiz_llm_calls == 1, f"Expected 1 quiz LLM call, got {quiz_llm_calls}"
    assert not step_guard.is_active(session_id, 0)
