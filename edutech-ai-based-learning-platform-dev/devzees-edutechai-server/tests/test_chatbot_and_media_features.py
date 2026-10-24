"""
EduTechAI — Comprehensive Chatbot, Academic Papers, and Media Features Test Suite

Verifies:
1. Socratic follow-up chatbot stream and fallback behavior on quota exhaustion.
2. Conversation continuity across multiple turns (question 1 -> answer 1 -> question 2 -> answer 2).
3. WebSocket chat action boundary protection and final-chunk termination.
4. Independent topic-aware YouTube curation (Computer Networks vs Python vs unsupported).
5. Academic Researcher curation for undergraduate/visual mode and bite-sized gating.
"""

import pytest
import asyncio
from unittest.mock import AsyncMock, patch

from agents.socratic_tutor import SocraticTutorAgent
from agents.academic_researcher import AcademicResearcherAgent
from agents.youtube_curator import YouTubeCuratorAgent
from models.schemas import LearningMode, MilestoneStep, StepStatus, YouTubeClip
from models.shared_memory import SharedMemory
from services.youtube_client import YouTubeClient, find_fallback_category
from app.routers.websocket import _handle_chat, manager


@pytest.fixture
def sample_memory():
    step = MilestoneStep(
        index=0,
        title="Introduction to Computer Networks",
        description="Foundational architecture of computer communication and the OSI model.",
        status=StepStatus.IN_PROGRESS,
    )
    mem = SharedMemory(
        user_id="test-user-id",
        topic="Computer Networks",
        learning_mode=LearningMode.BITE_SIZED,
        student_level="undergraduate",
    )
    mem.steps = [step]
    mem.current_step_index = 0
    return mem


@pytest.mark.asyncio
async def test_chatbot_fallback_returns_analogy_and_socratic_question(sample_memory):
    """Chatbot generates structured pedagogical fallback with analogy and question when LLM is unavailable."""
    tutor = SocraticTutorAgent()
    question = "Explain computer networks in simple language with an example."

    chunks = []
    # Mock LLM chat_stream to simulate quota exhaustion
    with patch.object(tutor.llm, "chat_stream", side_effect=Exception("429 RESOURCE_EXHAUSTED")):
        async for chunk in tutor.stream_followup(question, sample_memory, step_index=0):
            chunks.append(chunk)

    full_response = "".join(chunks)
    assert len(full_response) > 50
    # Must contain clear analogy
    assert any(term in full_response.lower() for term in ["postal", "packets", "addresses", "analogy", "system"])
    # Must contain guiding question
    assert any(term in full_response.lower() for term in ["socratic question", "why do you think", "question"])
    # Must contain honest offline attribution
    assert "StudyPilot Socratic Engine" in full_response or "Offline" in full_response

    # Verify conversation turn is recorded in memory
    assert len(sample_memory.conversation_history) >= 1
    tutor_turns = [t for t in sample_memory.conversation_history if t.role == "tutor"]
    assert len(tutor_turns) >= 1
    assert "postal" in tutor_turns[0].content.lower() or "packets" in tutor_turns[0].content.lower()


@pytest.mark.asyncio
async def test_chatbot_conversation_continuity_multiple_turns(sample_memory):
    """Chatbot preserves context across consecutive turns."""
    tutor = SocraticTutorAgent()

    with patch.object(tutor.llm, "chat_stream", side_effect=Exception("429 Quota Exhausted")):
        # Turn 1
        q1 = "Explain computer networks in simple language with an example."
        sample_memory.add_conversation_turn("student", q1, step_index=0)
        async for _ in tutor.stream_followup(q1, sample_memory, step_index=0):
            pass

        # Turn 2
        q2 = "What is the difference between TCP and UDP?"
        sample_memory.add_conversation_turn("student", q2, step_index=0)
        turn2_chunks = []
        async for chunk in tutor.stream_followup(q2, sample_memory, step_index=0):
            turn2_chunks.append(chunk)

    turn2_response = "".join(turn2_chunks)
    assert "TCP" in turn2_response and "UDP" in turn2_response
    assert any(term in turn2_response.lower() for term in ["handshake", "transport", "reliable", "letter", "broadcast"])

    # Both student questions and tutor answers must be preserved
    assert len(sample_memory.conversation_history) == 4
    assert sample_memory.conversation_history[0].role == "student"
    assert sample_memory.conversation_history[1].role == "tutor"
    assert sample_memory.conversation_history[2].role == "student"
    assert sample_memory.conversation_history[3].role == "tutor"


@pytest.mark.asyncio
async def test_websocket_chat_boundary_protection(sample_memory):
    """_handle_chat must safely handle completed sessions where current_step_index >= len(steps)."""
    session_id = sample_memory.session_id
    mock_ws = AsyncMock()
    manager.active_connections[session_id] = mock_ws

    # Advance step index beyond bounds (e.g. after milestone completion)
    sample_memory.current_step_index = 5  # only 1 step exists

    try:
        await _handle_chat(session_id, sample_memory, "Can you review what we learned?")
        # Must have sent explanation_chunk events including is_final=True
        assert mock_ws.send_json.called
        calls = [c.args[0] for c in mock_ws.send_json.call_args_list]
        is_final_events = [c for c in calls if c.get("event_type") == "explanation_chunk" and c.get("is_final") is True]
        assert len(is_final_events) >= 1, "Must emit final explanation chunk event to stop client loading spinner"
    finally:
        manager.active_connections.pop(session_id, None)


@pytest.mark.asyncio
async def test_youtube_video_topic_isolation():
    """Computer Networks and Python return isolated topic videos; unsupported topics return empty list."""
    client = YouTubeClient()

    # Computer networks query with topic
    net_videos = client._fallback_videos(query="Computer Networks Hubs and Switches", topic="Computer Networks")
    assert len(net_videos) >= 1
    for v in net_videos:
        assert v["category"] == "Computer Networks"
        assert "python" not in v["title"].lower()

    # Python programming query with topic
    py_videos = client._fallback_videos(query="Python Functions and Loops", topic="Python Programming")
    assert len(py_videos) >= 1
    for v in py_videos:
        assert v["category"] == "Python Programming"
        assert "network" not in v["title"].lower()

    # Unsupported topic
    hist_videos = client._fallback_videos(query="Feudal Castle Siege", topic="Medieval History")
    assert hist_videos == []


@pytest.mark.asyncio
async def test_academic_researcher_mode_gating(sample_memory):
    """Academic researcher gates search based on learning mode and student level."""
    researcher = AcademicResearcherAgent()

    # 1. Bite-Sized mode returns calibrated academic papers (up to 2)
    bite_sized_papers = await researcher.curate_papers_for_session(
        topic="Computer Networks",
        student_level="undergraduate",
        learning_mode="bite_sized",
    )
    assert 1 <= len(bite_sized_papers) <= 2
    for p in bite_sized_papers:
        assert p.title
        assert p.url

    # 2. Visual mode returns landmark academic papers
    visual_papers = await researcher.curate_papers_for_session(
        topic="Computer Networks",
        student_level="undergraduate",
        learning_mode="visual",
        max_results=3,
    )
    assert len(visual_papers) >= 1
    for p in visual_papers:
        assert p.title
        assert p.url
