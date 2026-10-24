"""
Tests for Socratic Tutor completeness validation, finish_reason tracking,
retry/recovery mechanisms, and unclosed Mermaid sanitization.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from agents.socratic_tutor import SocraticTutorAgent
from models.schemas import LearningMode, MilestoneStep, StepStatus
from models.shared_memory import SharedMemory
from services.export_service import _sanitize_mermaid_syntax


def _create_test_memory() -> SharedMemory:
    return SharedMemory(
        session_id="test_truncation_session",
        topic="Topological & Structural Taxonomy",
        student_level="undergraduate",
        learning_mode=LearningMode.VISUAL,
        steps=[
            MilestoneStep(
                index=0,
                title="Topological & Structural Taxonomy (N = 2)",
                description="Explore topological classification of 2D manifolds.",
                status=StepStatus.PENDING,
            )
        ],
        current_step_index=0,
    )


def test_completeness_validation_truncated_mermaid_node():
    """Verify that a response cut off at A[\" is detected as incomplete."""
    tutor = SocraticTutorAgent()
    truncated_response = (
        "Here is the topological explanation for 2D manifolds.\n\n"
        "```mermaid\n"
        "graph TD\n"
        "    A[\""
    )
    is_complete, reason = tutor._validate_response_completeness(truncated_response)
    assert not is_complete
    assert "Unbalanced markdown code fences" in reason or "Unclosed" in reason or "Mermaid" in reason


def test_completeness_validation_unclosed_mermaid_fence():
    """Verify that an unclosed ```mermaid block is rejected."""
    tutor = SocraticTutorAgent()
    response = (
        "Here is the explanation.\n\n"
        "```mermaid\n"
        "graph TD\n"
        "    A[\"Sphere\"] --> B[\"Torus\"]\n"
        "**Socratic Questions:**\n"
        "1. Why is the genus different?\n"
        "2. What other shapes share this genus?\n"
    )
    is_complete, reason = tutor._validate_response_completeness(response)
    assert not is_complete
    assert "Unclosed ```mermaid" in reason or "Unbalanced markdown code fences" in reason


def test_completeness_validation_missing_socratic_questions():
    """Verify that a response missing Socratic Questions is rejected."""
    tutor = SocraticTutorAgent()
    response = (
        "Here is a complete explanation with a diagram.\n\n"
        "```mermaid\n"
        "graph TD\n"
        "    A[\"Sphere\"] --> B[\"Torus\"]\n"
        "```\n"
        "This concludes the topology lesson without questions."
    )
    is_complete, reason = tutor._validate_response_completeness(response)
    assert not is_complete
    assert "Missing required Socratic Questions" in reason


def test_completeness_validation_finish_reason_length():
    """Verify that if finish_reason is length, response is rejected."""
    tutor = SocraticTutorAgent()
    tutor.llm.last_finish_reason = "length"
    response = (
        "Here is the explanation.\n\n"
        "```mermaid\n"
        "graph TD\n"
        "    A[\"Sphere\"] --> B[\"Torus\"]\n"
        "```\n\n"
        "**Socratic Questions:**\n"
        "1. What is the genus?\n"
        "2. How does Euler characteristic relate?\n"
    )
    is_complete, reason = tutor._validate_response_completeness(response)
    assert not is_complete
    assert "token limit" in reason


def test_completeness_validation_valid_response():
    """Verify that a well-formed response passes validation."""
    tutor = SocraticTutorAgent()
    tutor.llm.last_finish_reason = "stop"
    response = (
        "Here is the topological explanation for 2D manifolds.\n\n"
        "```mermaid\n"
        "graph TD\n"
        "    A[\"Sphere (g=0)\"] --> B[\"Torus (g=1)\"]\n"
        "```\n\n"
        "**Socratic Questions:**\n"
        "1. How does surgery change the genus of a surface?\n"
        "2. Can non-orientable surfaces like the Klein bottle be embedded in 3D?\n"
    )
    is_complete, reason = tutor._validate_response_completeness(response)
    assert is_complete
    assert reason == "Complete"


@pytest.mark.asyncio
async def test_execute_retries_incomplete_response_and_succeeds():
    """Test execute() automatically retries once when first attempt is incomplete."""
    tutor = SocraticTutorAgent()
    memory = _create_test_memory()

    incomplete_resp = (
        "Here is the explanation.\n\n"
        "```mermaid\n"
        "graph TD\n"
        "    A[\""
    )
    complete_resp = (
        "Here is the complete explanation.\n\n"
        "```mermaid\n"
        "graph TD\n"
        "    A[\"Sphere\"] --> B[\"Torus\"]\n"
        "```\n\n"
        "**Socratic Questions:**\n"
        "1. Why is genus topological?\n"
        "2. What is Euler characteristic?\n"
    )

    call_count = 0

    async def mock_chat(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            tutor.llm.last_finish_reason = "length"
            return incomplete_resp
        else:
            tutor.llm.last_finish_reason = "stop"
            return complete_resp

    with patch.object(tutor.llm, "chat", side_effect=mock_chat):
        await tutor.execute(memory, 0)

    assert call_count == 2
    step = memory.steps[0]
    assert "Here is the complete explanation" in step.tutor_explanation
    assert 'A["Sphere"]' in step.tutor_explanation
    assert 'A["\n' not in step.tutor_explanation
    assert len(step.socratic_questions) == 2


@pytest.mark.asyncio
async def test_execute_handles_persistent_incomplete_without_saving_broken_content():
    """Test execute() sets fallback and does not persist broken Mermaid if retry fails."""
    tutor = SocraticTutorAgent()
    memory = _create_test_memory()

    incomplete_resp = (
        "```mermaid\n"
        "graph TD\n"
        "    A[\""
    )

    async def mock_chat(*args, **kwargs):
        tutor.llm.last_finish_reason = "length"
        return incomplete_resp

    with patch.object(tutor.llm, "chat", side_effect=mock_chat):
        await tutor.execute(memory, 0)

    step = memory.steps[0]
    assert "AI Provider Temporarily Unavailable" in step.tutor_explanation
    assert 'A["' not in step.tutor_explanation
    assert step.status == StepStatus.PENDING


@pytest.mark.asyncio
async def test_stream_explanation_recovers_from_truncated_stream():
    """Test stream_explanation() performs recovery when stream ends truncated."""
    tutor = SocraticTutorAgent()
    memory = _create_test_memory()

    stream_chunks = [
        "Here is the topology lesson.\n\n",
        "```mermaid\n",
        "graph TD\n",
        "    A[\"",
    ]
    recovered_full = (
        "Here is the recovered complete lesson.\n\n"
        "```mermaid\n"
        "graph TD\n"
        "    A[\"Sphere\"] --> B[\"Torus\"]\n"
        "```\n\n"
        "**Socratic Questions:**\n"
        "1. What is the genus difference?\n"
        "2. Can you calculate Euler characteristic?\n"
    )

    async def mock_chat_stream(*args, **kwargs):
        tutor.llm.last_finish_reason = "length"
        for c in stream_chunks:
            yield c

    async def mock_chat(*args, **kwargs):
        tutor.llm.last_finish_reason = "stop"
        return recovered_full

    with patch.object(tutor.llm, "chat_stream", side_effect=mock_chat_stream), \
         patch.object(tutor.llm, "chat", side_effect=mock_chat):
        chunks_yielded = []
        async for chunk in tutor.stream_explanation(memory, 0):
            chunks_yielded.append(chunk)

    step = memory.steps[0]
    assert "Here is the recovered complete lesson" in step.tutor_explanation
    assert 'A["Sphere"]' in step.tutor_explanation
    assert 'A["\n' not in step.tutor_explanation
    assert len(step.socratic_questions) == 2


def test_sanitize_mermaid_syntax_removes_unclosed_stub():
    """Verify _sanitize_mermaid_syntax strips unclosed ```mermaid stubs."""
    raw = (
        "Here is the lesson text.\n\n"
        "```mermaid\n"
        "graph TD\n"
        "    A[\""
    )
    sanitized = _sanitize_mermaid_syntax(raw)
    assert "```mermaid" not in sanitized
    assert 'A["' not in sanitized
    assert "Here is the lesson text." in sanitized
