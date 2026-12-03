"""
EduTechAI — Phase 3 Multi-Agent Orchestration Tests

Verifies:
1. Immediate delivery of YouTube and Academic results without waiting behind Tutor/Quiz gather barrier.
2. Immediate streaming of Socratic Tutor chunks and Socratic questions before Quiz finishes.
3. Tutor -> Quiz dependency preserved (Quiz receives tutor_explanation).
4. Partial failure resilience (YouTube/Academic/Tutor errors do not hang the step or break persistence).
5. Cancellation cleanup and WebSocket disconnect race safety.
"""

from __future__ import annotations

import asyncio
import time
from unittest.mock import AsyncMock, patch

import pytest

from agents.synthesizer import SynthesizerAgent
from app.routers.websocket import _process_step, manager, step_guard
from models.schemas import AcademicPaper, LearningMode, MilestoneStep, QuizQuestion, QuestionType, StepStatus, YouTubeClip
from models.shared_memory import SharedMemory


class _RecordingWebSocket:
    def __init__(self) -> None:
        self.events: list[tuple[float, dict]] = []
        self.accepted = False

    async def accept(self) -> None:
        self.accepted = True

    async def send_json(self, data: dict) -> None:
        self.events.append((time.perf_counter(), data))


@pytest.fixture(autouse=True)
def _reset_ws_state():
    step_guard.clear()
    manager.active_connections.clear()
    manager._send_locks.clear()
    yield
    step_guard.clear()
    manager.active_connections.clear()
    manager._send_locks.clear()


def _make_memory(session_id: str = "phase3-sess") -> SharedMemory:
    mem = SharedMemory(
        session_id=session_id,
        topic="Binary Search",
        learning_mode=LearningMode.VISUAL,
        student_level="undergraduate",
    )
    mem.steps = [
        MilestoneStep(
            index=0,
            title="Divide and Conquer",
            description="Halve the search space each iteration.",
            status=StepStatus.PENDING,
        )
    ]
    return mem


@pytest.mark.asyncio
async def test_phase3_incremental_delivery_without_gather_barrier():
    """
    YouTube (20ms) and Academic (40ms) must arrive BEFORE slow Tutor (160ms) completes
    and well before Quiz (160ms) completes; Quiz must still run strictly AFTER Tutor completes.
    """
    session_id = "p3-incremental"
    memory = _make_memory(session_id)
    ws = _RecordingWebSocket()
    await manager.connect(session_id, ws)
    synthesizer = SynthesizerAgent()

    timeline: dict[str, float] = {}
    tutor_done_at = 0.0

    async def fake_youtube(self, mem, step_idx):
        await asyncio.sleep(0.02)
        mem.steps[step_idx].videos = [
            YouTubeClip(
                video_id="vid12345678",
                title="Binary Search Visualized",
                channel="CS Explained",
                thumbnail_url="https://example.com/thumb.jpg",
                start_time=0,
                end_time=60,
                relevance_snippet="Visual walkthrough",
            )
        ]

    async def fake_academic(self, mem, step_idx):
        await asyncio.sleep(0.04)
        mem.steps[step_idx].papers = [
            AcademicPaper(
                title="Optimal Binary Search Trees",
                authors=["Knuth"],
                year=1971,
                abstract="Classic analysis.",
                source="openalex",
                relevance_score=0.95,
            )
        ]

    async def fake_tutor_stream(self, mem, step_idx):
        nonlocal tutor_done_at
        yield "First chunk "
        await asyncio.sleep(0.08)
        yield "Second chunk"
        await asyncio.sleep(0.08)
        mem.steps[step_idx].tutor_explanation = "First chunk Second chunk"
        mem.steps[step_idx].socratic_questions = ["Why is mid = low + (high - low) // 2 safer?"]
        tutor_done_at = time.perf_counter()

    async def fake_quiz(self, mem, step_idx):
        timeline["quiz_started_at"] = time.perf_counter()
        assert mem.steps[step_idx].tutor_explanation == "First chunk Second chunk"
        await asyncio.sleep(0.15)
        mem.steps[step_idx].quiz = [
            QuizQuestion(
                index=0,
                question_type=QuestionType.MULTIPLE_CHOICE,
                question="What is the time complexity of Binary Search?",
                options=["O(log n)", "O(n)", "O(n^2)", "O(1)"],
                correct_answer="O(log n)",
                explanation="Search space halves each step.",
            )
        ]

    with patch("agents.youtube_curator.YouTubeCuratorAgent.execute", new=fake_youtube), \
         patch("agents.academic_researcher.AcademicResearcherAgent.execute", new=fake_academic), \
         patch("agents.socratic_tutor.SocraticTutorAgent.stream_explanation", new=fake_tutor_stream), \
         patch("agents.quiz_agent.QuizAgent.execute", new=fake_quiz), \
         patch("services.session_manager.SessionManager.update_session", new_callable=AsyncMock) as mock_save:
        await _process_step(session_id, memory, 0, synthesizer)
        mock_save.assert_awaited_once()

    by_type = [(ts, ev["event_type"], ev) for ts, ev in ws.events]
    types_in_order = [t for _, t, _ in by_type]

    yt_ts = next(ts for ts, t, _ in by_type if t == "youtube_clip")
    ac_ts = next(ts for ts, t, _ in by_type if t == "academic_paper")
    final_chunk_ts = next(ts for ts, t, ev in by_type if t == "explanation_chunk" and ev.get("is_final") is True)
    sq_ts = next(ts for ts, t, _ in by_type if t == "socratic_questions")
    quiz_ts = next(ts for ts, t, _ in by_type if t == "quiz")
    complete_ts = next(ts for ts, t, _ in by_type if t == "step_complete")

    # Independent agents delivered BEFORE Tutor & Quiz finished!
    assert yt_ts < tutor_done_at
    assert ac_ts < tutor_done_at
    # Socratic questions delivered immediately after Tutor final chunk, BEFORE Quiz finished!
    assert final_chunk_ts <= sq_ts < quiz_ts
    # Tutor -> Quiz dependency preserved
    assert timeline["quiz_started_at"] >= tutor_done_at
    # step_complete is strictly last
    assert types_in_order[-1] == "step_complete"
    assert complete_ts >= quiz_ts


@pytest.mark.asyncio
async def test_phase3_partial_agent_failures_do_not_block_step():
    """Failures in YouTube/Academic or Tutor must still complete the step and release the guard."""
    session_id = "p3-partial-fail"
    memory = _make_memory(session_id)
    ws = _RecordingWebSocket()
    await manager.connect(session_id, ws)
    synthesizer = SynthesizerAgent()

    async def fail_agent(self, mem, step_idx):
        raise RuntimeError("Upstream 503")

    async def fail_tutor(self, mem, step_idx):
        yield "Partial intro..."
        raise RuntimeError("Stream dropped")

    async def ok_quiz(self, mem, step_idx):
        mem.steps[step_idx].quiz = []

    with patch("agents.youtube_curator.YouTubeCuratorAgent.execute", new=fail_agent), \
         patch("agents.academic_researcher.AcademicResearcherAgent.execute", new=fail_agent), \
         patch("agents.socratic_tutor.SocraticTutorAgent.stream_explanation", new=fail_tutor), \
         patch("agents.quiz_agent.QuizAgent.execute", new=ok_quiz), \
         patch("services.session_manager.SessionManager.update_session", new_callable=AsyncMock) as mock_save:
        await _process_step(session_id, memory, 0, synthesizer)
        mock_save.assert_awaited_once()

    event_types = [ev["event_type"] for _, ev in ws.events]
    assert "error" in event_types
    assert any(ev["event_type"] == "explanation_chunk" and ev.get("is_final") is True for _, ev in ws.events)
    assert event_types[-1] == "step_complete"
    assert not step_guard.is_active(session_id, 0)


@pytest.mark.asyncio
async def test_phase3_cancellation_and_reconnect_disconnect_safety():
    """Cancelling _process_step cancels background agents & clears lock; old socket disconnect keeps new socket."""
    session_id = "p3-cancel"
    memory = _make_memory(session_id)
    ws_old = _RecordingWebSocket()
    ws_new = _RecordingWebSocket()
    await manager.connect(session_id, ws_old)

    yt_cancelled = asyncio.Event()
    started = asyncio.Event()

    async def slow_youtube(self, mem, step_idx):
        try:
            started.set()
            await asyncio.sleep(5.0)
        except asyncio.CancelledError:
            yt_cancelled.set()
            raise

    async def slow_tutor(self, mem, step_idx):
        await started.wait()
        yield "Waiting..."
        await asyncio.sleep(5.0)

    synthesizer = SynthesizerAgent()
    with patch("agents.youtube_curator.YouTubeCuratorAgent.execute", new=slow_youtube), \
         patch("agents.academic_researcher.AcademicResearcherAgent.execute", new_callable=AsyncMock), \
         patch("agents.socratic_tutor.SocraticTutorAgent.stream_explanation", new=slow_tutor), \
         patch("agents.quiz_agent.QuizAgent.execute", new_callable=AsyncMock):
        step_task = asyncio.create_task(_process_step(session_id, memory, 0, synthesizer))
        await started.wait()
        await asyncio.sleep(0.02)
        step_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await step_task

    assert yt_cancelled.is_set()
    assert not step_guard.is_active(session_id, 0)

    # New socket connects, old socket disconnects -> new socket stays connected!
    await manager.connect(session_id, ws_new)
    manager.disconnect(session_id, ws_old)
    assert manager.active_connections.get(session_id) is ws_new
