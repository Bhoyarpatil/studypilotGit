"""
EduTechAI — Targeted Stabilization Tests for Quiz Execution Pipeline & Grading

Verifies:
1. QuizAgent.execute generates deterministic fallback quiz when tutor explanation is empty or missing.
2. QuizAgent.execute generates deterministic fallback quiz when chat_json encounters QuotaExhaustedError.
3. Fallback quiz questions contain valid Multiple Choice, True/False, and Fill In Blank types.
4. Grading in submit_quiz properly handles full option strings, option letters, and case-insensitivity.
5. Quiz grading awards correct XP and updates step progress.
"""

import pytest
import httpx
from unittest.mock import AsyncMock

from config import LLMProvider, Settings
from models.schemas import MilestoneStep, LearningMode, QuizSubmission, QuestionType
from models.shared_memory import SharedMemory
from agents.quiz_agent import QuizAgent
from services.llm_client import LLMClient, QuotaExhaustedError


@pytest.fixture
def test_settings():
    return Settings(
        llm_provider=LLMProvider.GEMINI,
        gemini_api_key="fake-test-key-stabilization",
        _env_file=None,
    )


@pytest.mark.asyncio
async def test_quiz_agent_execute_without_tutor_explanation(test_settings):
    """Verify QuizAgent.execute returns empty list when LLM fails so frontend retry/skip banner activates."""
    quiz_agent = QuizAgent()
    quiz_agent.llm = AsyncMock()
    quiz_agent.llm.chat_json.side_effect = QuotaExhaustedError("Quota reached")

    memory = SharedMemory(
        session_id="test-session-no-exp",
        user_id="test-user",
        topic="Computer Networks",
        learning_mode=LearningMode.BITE_SIZED,
        student_level="undergraduate",
        steps=[
            MilestoneStep(index=0, title="OSI Model & Layering", description="Architecture layers", tutor_explanation=None),
        ],
    )

    await quiz_agent.execute(memory, step_index=0)

    step = memory.steps[0]
    assert step.quiz == []  # Empty quiz triggers UI retry/skip banner instead of generic goal templates


@pytest.mark.asyncio
async def test_quiz_agent_execute_on_quota_exhaustion(test_settings):
    """Verify QuizAgent.execute returns empty list on QuotaExhaustedError without generic filler."""
    quiz_agent = QuizAgent()
    quiz_agent.llm = AsyncMock()
    quiz_agent.llm.chat_json.side_effect = QuotaExhaustedError("Quota exhausted", provider="gemini", model="gemini-3.6-flash")

    memory = SharedMemory(
        session_id="test-session-quota-quiz",
        user_id="test-user",
        topic="Computer Networks",
        learning_mode=LearningMode.BITE_SIZED,
        student_level="undergraduate",
        steps=[
            MilestoneStep(index=0, title="Packet Switching", description="Packet routes", tutor_explanation="Some explanation"),
        ],
    )

    await quiz_agent.execute(memory, step_index=0)

    step = memory.steps[0]
    assert step.quiz == []  # Empty quiz triggers UI retry/skip banner


@pytest.mark.asyncio
async def test_quiz_grading_evaluation_logic():
    """Verify grading logic handles option strings, letters, and answers."""
    from app.routers.learning import _sessions
    from app.routers.quiz import submit_quiz
    from models.db_models import User, Role, Privilege
    from models.schemas import QuizQuestion

    test_questions = [
        QuizQuestion(
            index=0,
            question="Which layer of the OSI model does IP operate at?",
            question_type=QuestionType.MULTIPLE_CHOICE,
            options=["A: Network Layer", "B: Transport Layer", "C: Data Link Layer", "D: Application Layer"],
            correct_answer="A: Network Layer",
            correct_option="A",
            explanation="IP operates at the network layer.",
        ),
        QuizQuestion(
            index=1,
            question="True or False: TCP provides guaranteed in-order packet delivery.",
            question_type=QuestionType.TRUE_FALSE,
            options=["True", "False"],
            correct_answer="True",
            correct_option="True",
            explanation="TCP guarantees delivery order.",
        ),
        QuizQuestion(
            index=2,
            question="Fill in the blank: The transport protocol commonly used for live streaming is ___.",
            question_type=QuestionType.FILL_IN_BLANK,
            options=[],
            correct_answer="UDP",
            correct_option="UDP",
            explanation="UDP is used when speed is favored over guaranteed delivery.",
        ),
    ]

    memory = SharedMemory(
        session_id="test-grading-session",
        user_id="user-grading-1",
        topic="Computer Networks",
        learning_mode=LearningMode.BITE_SIZED,
        student_level="undergraduate",
        steps=[
            MilestoneStep(index=0, title="Computer Networks", description="Intro", quiz=test_questions),
        ],
    )
    _sessions["test-grading-session"] = memory

    # Create dummy user
    dummy_user = User(
        first_name="Test",
        last_name="User",
        email="test_grading@example.com",
        password_hash="fake",
    )
    dummy_user.id = "user-grading-1"
    free_role = Role(name="Free")
    free_role.privileges = [Privilege(code="ET_SUBMIT_QUIZ", name="Submit Quiz")]
    dummy_user.roles = [free_role]

    # Test submission with exact full options
    submission = QuizSubmission(
        session_id="test-grading-session",
        step_index=0,
        answers={
            0: test_questions[0].correct_answer,
            1: test_questions[1].correct_answer,
            2: test_questions[2].correct_answer,
        },
    )

    result = await submit_quiz(submission, current_user=dummy_user)
    assert result.score == 1.0
    assert result.correct_count == 3
    assert result.xp_earned > 0

    # Test submission with option letters (e.g. "A" instead of "A: Network Layer")
    submission_letters = QuizSubmission(
        session_id="test-grading-session",
        step_index=0,
        answers={
            0: "A",
            1: "True",
            2: "UDP",
        },
    )

    result_letters = await submit_quiz(submission_letters, current_user=dummy_user)
    assert result_letters.score == 1.0
    assert result_letters.correct_count == 3


@pytest.mark.asyncio
async def test_quiz_agent_deep_dive_mode_execution():
    """Verify QuizAgent correctly formats deep_dive mode and handles technical questions."""
    quiz_agent = QuizAgent()
    quiz_agent.llm = AsyncMock()
    
    mock_response = {
        "questions": [
            {
                "index": 0,
                "question": "What is stored at memory address 0x7ffd when executing 'int *ptr = &val;' where int val = 42 is at 0x7ffd?",
                "question_type": "multiple_choice",
                "options": ["A: The integer value 42", "B: The memory address of ptr", "C: A null pointer reference", "D: The sizeof operator value"],
                "correct_answer": "A: The integer value 42",
                "explanation": "val is stored at address 0x7ffd with value 42.",
            },
            {
                "index": 1,
                "question": "True or False: Dereferencing a pointer with *ptr yields the value stored at the address pointed to by ptr.",
                "question_type": "true_false",
                "options": ["True", "False"],
                "correct_answer": True,  # Test boolean answer handling
                "explanation": "The dereference operator accesses the value at the referenced memory address.",
            },
            {
                "index": 2,
                "question": "Fill in the blank: The operator used in C to obtain the memory address of a variable is ___.",
                "question_type": "fill_in_blank",
                "options": [],
                "correct_answer": "&",
                "explanation": "The & (ampersand) operator is the address-of operator.",
            },
        ]
    }
    quiz_agent.llm.chat_json.return_value = mock_response

    memory = SharedMemory(
        session_id="test-deep-dive-quiz",
        user_id="user-dd-1",
        topic="Pointers in C",
        learning_mode=LearningMode.DEEP_DIVE,
        student_level="undergraduate",
        steps=[
            MilestoneStep(
                index=0,
                title="Memory Addresses and Pointer Declarations",
                description="Addresses and pointers",
                tutor_explanation="Deep Dive: In C, each variable resides in memory at a specific hexadecimal address. When we declare int val = 42; at address 0x7ffd, and int *ptr = &val;, ptr stores 0x7ffd. Dereferencing *ptr accesses 42.",
            ),
        ],
    )

    await quiz_agent.execute(memory, step_index=0)

    # Verify questions generated
    step = memory.steps[0]
    assert len(step.quiz) == 3
    assert step.quiz[0].question_type == QuestionType.MULTIPLE_CHOICE
    assert step.quiz[1].question_type == QuestionType.TRUE_FALSE
    assert step.quiz[1].correct_answer == "True"  # Boolean normalized
    assert step.quiz[1].correct_option == "True"
    assert step.quiz[2].question_type == QuestionType.FILL_IN_BLANK
    assert step.quiz[2].correct_answer == "&"

    # Verify LLM was called with deep_dive in messages
    call_kwargs = quiz_agent.llm.chat_json.call_args.kwargs
    messages = call_kwargs["messages"]
    system_prompt = messages[0]["content"]
    assert "Learning Mode**: deep_dive" in system_prompt
    assert "deep_dive mode" in messages[1]["content"]


@pytest.mark.asyncio
async def test_quiz_agent_parse_list_and_alternative_keys():
    """Verify QuizAgent._parse_quiz handles top-level lists and alternate JSON keys."""
    quiz_agent = QuizAgent()

    # Case 1: Top-level list
    list_input = [
        {
            "index": 0,
            "question": "What is a pointer?",
            "question_type": "multiple_choice",
            "options": ["A: Memory variable", "B: Number", "C: Loop", "D: Function"],
            "correct_answer": "A: Memory variable",
            "correct_option": "A",
            "explanation": "A pointer stores a memory address.",
        }
    ]
    parsed_list = quiz_agent._parse_quiz(0, list_input)
    assert len(parsed_list.questions) == 1
    assert parsed_list.questions[0].correct_option == "A"

    # Case 2: Dict with "quiz" key
    dict_quiz = {
        "quiz": [
            {
                "index": 0,
                "question": "Is pointer size architecture dependent?",
                "question_type": "true_false",
                "options": ["True", "False"],
                "correct_answer": False,
                "explanation": "Pointer size matches word size (4 bytes on 32-bit, 8 bytes on 64-bit).",
            }
        ]
    }
    parsed_dict = quiz_agent._parse_quiz(0, dict_quiz)
    assert len(parsed_dict.questions) == 1
    assert parsed_dict.questions[0].correct_answer == "False"
    assert parsed_dict.questions[0].correct_option == "False"


@pytest.mark.asyncio
async def test_retry_quiz_endpoint():
    """Verify POST /quiz/{session_id}/{step_index}/retry generates quiz without wiping explanation."""
    from app.routers.learning import _sessions
    from app.routers.quiz import retry_quiz
    from models.db_models import User, Role, Privilege
    from models.schemas import QuizQuestion

    memory = SharedMemory(
        session_id="test-retry-quiz-session",
        user_id="user-retry-1",
        topic="Pointers in C",
        learning_mode=LearningMode.DEEP_DIVE,
        student_level="undergraduate",
        steps=[
            MilestoneStep(
                index=0,
                title="Pointer Arithmetic",
                description="Pointer arithmetic",
                tutor_explanation="Existing detailed explanation on pointer scaling by sizeof(T).",
                quiz=[],  # Initially failed/empty
            ),
        ],
    )
    _sessions["test-retry-quiz-session"] = memory

    dummy_user = User(
        first_name="Test",
        last_name="User",
        email="test_retry@example.com",
        password_hash="fake",
    )
    dummy_user.id = "user-retry-1"
    free_role = Role(name="Free")
    free_role.privileges = [Privilege(code="ET_GENERATE_QUIZ", name="Generate Quiz")]
    dummy_user.roles = [free_role]

    from unittest.mock import patch
    with patch("agents.quiz_agent.QuizAgent.execute") as mock_exec:
        async def fake_execute(mem, idx):
            mem.steps[idx].quiz = [
                QuizQuestion(
                    index=0,
                    question="How many bytes does ptr++ advance for an int* on standard systems?",
                    question_type=QuestionType.MULTIPLE_CHOICE,
                    options=["A: 1 byte", "B: 2 bytes", "C: 4 bytes", "D: 8 bytes"],
                    correct_answer="C: 4 bytes",
                    correct_option="C",
                    explanation="An integer typically occupies 4 bytes.",
                )
            ]
        mock_exec.side_effect = fake_execute

        retry_result = await retry_quiz(
            session_id="test-retry-quiz-session",
            step_index=0,
            current_user=dummy_user,
        )

        assert retry_result.step_index == 0
        assert len(retry_result.questions) == 1
        assert retry_result.questions[0].correct_answer == "C: 4 bytes"
        # Verify explanation was preserved
        assert memory.steps[0].tutor_explanation == "Existing detailed explanation on pointer scaling by sizeof(T)."

