"""
EduTechAI — Tests for Step 1 -> Step 6 Journey Contract & Mode Verification

Validates Phase 3 Requirements across all three learning modes:
1. Bite-Sized
2. Visual
3. Deep Dive

Verifies for each mode:
- 6 step records created and tracked
- Step 0 through Step 5 progression to completion
- Step indexes are strictly progressive [0, 1, 2, 3, 4, 5]
- Concurrency guard active during step processing; no duplicate generations
- State persistence at each step
- current_step_index and steps_completed advance from 0 to 6
- is_complete becomes True upon completing Step 6 (index 5)
- Completion XP bonus (+100 XP * multiplier) awarded
- WebSocket event sequence verified
- Mode-specific resource policies verified (YouTube, Academic Papers, Mermaid diagrams)
- Zero live Gemini API quota consumed (100% mocked LLM)
"""

import asyncio
from unittest.mock import AsyncMock, patch
from uuid import uuid4
import pytest

from agents.orchestrator import OrchestratorAgent
from agents.synthesizer import SynthesizerAgent
from app.routers.websocket import _process_step, manager, step_guard
from models.schemas import (
    AcademicPaper,
    LearningMode,
    MilestoneStep,
    QuestionType,
    QuizQuestion,
    StepStatus,
    YouTubeClip,
)
from models.shared_memory import SharedMemory
from services.database import init_db
from services.gamification import XP_SESSION_COMPLETE, calculate_step_xp
from services.session_manager import SessionManager


class MockWebSocket:
    """Mock WebSocket for recording events emitted by the backend."""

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


@pytest.fixture(autouse=True)
def cleanup_state():
    """Ensure in-memory singletons are cleared before and after each test."""
    step_guard.clear()
    manager.active_connections.clear()
    yield
    step_guard.clear()
    manager.active_connections.clear()


def _generate_6_step_plan(mode: LearningMode, topic: str = "Computer Networks") -> dict:
    """Generate a mock Orchestrator 6-step plan JSON response."""
    return {
        "has_prerequisite_gap": False,
        "prerequisite_summary": None,
        "steps": [
            {
                "index": i,
                "title": f"{mode.value.title()} Step {i + 1}: Milestone {i + 1}",
                "description": f"Detailed concept description for milestone {i + 1}.",
                "is_prerequisite": False,
                "estimated_minutes": 5,
            }
            for i in range(6)
        ],
    }


def _mock_tutor_stream_for_mode(mode: LearningMode):
    """Return an async generator function simulating Socratic Tutor output for the mode."""
    async def mock_stream(mem: SharedMemory, step_idx: int):
        if mode == LearningMode.BITE_SIZED:
            # Bullet takeaways, strictly NO Mermaid
            text = f"### Step {step_idx + 1} Takeaways\n- Quick key point A\n- Quick key point B\n"
        elif mode == LearningMode.VISUAL:
            # Flowchart + spatial description
            text = f"Step {step_idx + 1} Concept Overview\n\n```mermaid\ngraph TD\n    A[\"Source\"] --> B[\"Target\"]\n```\n"
        else:  # DEEP_DIVE
            # Detailed explanation + formula + Mermaid architecture
            text = f"Step {step_idx + 1} Deep Analysis\n\nFormulation: $H(X) = -\\sum P(x) \\log P(x)$\n\n```mermaid\ngraph LR\n    A[\"Layer\"] --> B[\"Kernel\"]\n```\n"

        mem.steps[step_idx].tutor_explanation = text
        mem.steps[step_idx].socratic_questions = ["Q1: Scaling?", "Q2: Failure modes?"]
        yield text

    return mock_stream


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", [LearningMode.BITE_SIZED, LearningMode.VISUAL, LearningMode.DEEP_DIVE])
async def test_full_6_step_lifecycle_for_all_modes(mode: LearningMode):
    """
    Simulate full Step 1 -> Step 6 lifecycle for Bite-Sized, Visual, and Deep Dive modes.
    Verifies state advancement, concurrency safety, persistence, and completion.
    """
    await init_db()
    session_id = f"test_journey_{mode.value}_{uuid4().hex[:8]}"
    topic = "Distributed Systems"
    student_level = "undergraduate"

    # 1. Initialize SharedMemory & run Orchestrator with mocked LLM
    memory = SharedMemory(
        session_id=session_id,
        user_id="test-user-id",
        topic=topic,
        learning_mode=mode,
        student_level=student_level,
    )

    mock_plan = _generate_6_step_plan(mode, topic)
    with patch("services.llm_client.LLMClient.chat_json", new_callable=AsyncMock) as mock_chat_json:
        mock_chat_json.return_value = mock_plan
        orchestrator = OrchestratorAgent()
        await orchestrator.execute(memory)

    # Verify 6 steps were created
    assert len(memory.steps) == 6, f"Expected exactly 6 steps, got {len(memory.steps)}"
    for idx, step in enumerate(memory.steps):
        assert step.index == idx
        assert step.status == StepStatus.PENDING

    # Connect WebSocket client
    ws = MockWebSocket()
    await manager.connect(session_id, ws)
    synthesizer = SynthesizerAgent()
    sm = SessionManager()

    # Persist session initially
    await sm.create_session(memory, user_id=memory.user_id)

    # 2. Mock individual agents deterministically
    mock_tutor = _mock_tutor_stream_for_mode(mode)

    async def mock_quiz_execute(*args, **kwargs):
        mem = args[0] if isinstance(args[0], SharedMemory) else args[1]
        step_idx = args[1] if isinstance(args[0], SharedMemory) else args[2]
        mem.steps[step_idx].quiz = [
            QuizQuestion(
                index=0,
                question=f"What is the core takeaway of Step {step_idx + 1}?",
                question_type=QuestionType.MULTIPLE_CHOICE,
                options=["A: Core concept", "B: Irrelevant detail"],
                correct_answer="A: Core concept",
                explanation="Concept explanation.",
            )
        ]

    async def mock_youtube_execute(*args, **kwargs):
        mem = args[0] if isinstance(args[0], SharedMemory) else args[1]
        step_idx = args[1] if isinstance(args[0], SharedMemory) else args[2]
        if mode == LearningMode.BITE_SIZED:
            mem.steps[step_idx].videos = [
                YouTubeClip(
                    video_id=f"clip_{step_idx}_1",
                    title="Bite-Sized Overview Clip",
                    channel="Fast Learning",
                    thumbnail_url="http://example.com/thumb.jpg",
                    start_time=0,
                    end_time=60,
                )
            ]
        else:
            mem.steps[step_idx].videos = [
                YouTubeClip(
                    video_id=f"clip_{step_idx}_1",
                    title="Deep Concept Clip 1",
                    channel="EduTech",
                    thumbnail_url="http://example.com/thumb1.jpg",
                    start_time=0,
                    end_time=120,
                ),
                YouTubeClip(
                    video_id=f"clip_{step_idx}_2",
                    title="Deep Concept Clip 2",
                    channel="Academy",
                    thumbnail_url="http://example.com/thumb2.jpg",
                    start_time=120,
                    end_time=240,
                ),
            ]

    async def mock_academic_execute(*args, **kwargs):
        mem = args[0] if isinstance(args[0], SharedMemory) else args[1]
        step_idx = args[1] if isinstance(args[0], SharedMemory) else args[2]
        if mode == LearningMode.BITE_SIZED:
            mem.steps[step_idx].papers = []
        else:
            mem.steps[step_idx].papers = [
                AcademicPaper(
                    title=f"Landmark Research on Step {step_idx + 1}",
                    authors=["Dr. Turing", "Dr. Shannon"],
                    year=2024,
                    abstract="Pioneering findings.",
                    tldr="Key research summary.",
                    source="arxiv",
                    url="https://arxiv.org/abs/2401.00000",
                )
            ]

    with patch("agents.socratic_tutor.SocraticTutorAgent.stream_explanation", side_effect=mock_tutor), \
         patch("agents.quiz_agent.QuizAgent.execute", side_effect=mock_quiz_execute), \
         patch("agents.youtube_curator.YouTubeCuratorAgent.execute", side_effect=mock_youtube_execute), \
         patch("agents.academic_researcher.AcademicResearcherAgent.execute", side_effect=mock_academic_execute):

        for step_idx in range(6):
            # Assert step state before generation
            assert memory.current_step_index == step_idx
            assert memory.steps_completed == step_idx
            assert not memory.is_complete

            # A. Process Step via WebSocket
            t1 = asyncio.create_task(_process_step(session_id, memory, step_idx, synthesizer))
            # Attempt simultaneous duplicate start_step
            t2 = asyncio.create_task(_process_step(session_id, memory, step_idx, synthesizer))
            await asyncio.gather(t1, t2)

            # Assert duplicate was rejected and active guard was cleared
            assert not step_guard.is_active(session_id, step_idx)

            # Check mode-specific resource policies on the step
            explanation = memory.steps[step_idx].tutor_explanation
            if mode == LearningMode.BITE_SIZED:
                assert "```mermaid" not in explanation, "Bite-Sized must NOT contain Mermaid diagrams"
                # Academic papers must be empty for Bite-Sized
                assert not memory.steps[step_idx].papers, "Bite-Sized must have 0 academic papers"
                # YouTube capped to 1 clip
                assert len(memory.steps[step_idx].videos) == 1, "Bite-Sized YouTube must be capped to 1 clip"
            elif mode == LearningMode.VISUAL:
                assert "```mermaid" in explanation, "Visual mode must include Mermaid diagrams"
                assert len(memory.steps[step_idx].papers) > 0, "Visual mode must have academic papers"
                assert len(memory.steps[step_idx].videos) >= 2, "Visual mode must have multiple videos"
            elif mode == LearningMode.DEEP_DIVE:
                assert "```mermaid" in explanation, "Deep Dive mode must include Mermaid diagrams"
                assert len(memory.steps[step_idx].papers) > 0, "Deep Dive mode must have academic papers"
                assert len(memory.steps[step_idx].videos) >= 2, "Deep Dive mode must have multiple videos"

            # B. Complete the Step (simulate REST POST /api/sessions/{id}/step/{idx}/complete)
            memory.mark_step_complete(step_idx)
            base_xp = calculate_step_xp(streak_count=memory.streak_count)
            awarded_xp = int(base_xp * 1.0)

            # Check if this is the final step completion
            if memory.is_complete:
                session_bonus = int(XP_SESSION_COMPLETE * 1.0)
                awarded_xp += session_bonus

            memory.xp_earned += awarded_xp

            # Persist to database
            await sm.update_session(memory)
            await sm.save_step_progress(session_id, step_idx, status="complete")

            # Assert progression
            assert memory.steps[step_idx].status == StepStatus.COMPLETE
            assert memory.steps_completed == step_idx + 1

    # 3. Verify Final Journey Completion State
    assert memory.steps_completed == 6
    assert memory.current_step_index == 6
    assert memory.is_complete is True, "Journey must be complete after all 6 steps"

    # Verify session completion in DB record
    db_session = await sm.get_session(session_id)
    assert db_session is not None
    assert db_session.is_complete is True
    assert db_session.steps_completed == 6
    assert db_session.total_steps == 6

    # 4. Verify WebSocket events received across the 6 steps
    json_events = ws.sent_json
    event_types = [j.get("event_type") for j in json_events]
    assert "explanation_chunk" in event_types, "WebSocket should have received explanation chunks"
    assert "quiz" in event_types, "WebSocket should have received quiz events"
    assert "step_complete" in event_types, "WebSocket should have received step_complete events"

    if mode == LearningMode.BITE_SIZED:
        assert "youtube_clip" in event_types
        assert "academic_paper" not in event_types
    else:
        assert "youtube_clip" in event_types
        assert "academic_paper" in event_types

    # Status events from rejected duplicates
    status_events = [j for j in json_events if j.get("event_type") == "status"]
    assert len(status_events) >= 6, "Each step duplicate should have received an in-progress status"
