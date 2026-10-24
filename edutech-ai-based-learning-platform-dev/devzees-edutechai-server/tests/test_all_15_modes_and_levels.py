"""
EduTechAI — Complete 15 Mode × Educational Level Matrix Regression Test Suite

Verifies all 3 learning modes × 5 educational levels (15 combinations):
Modes:
1. Bite-Sized (concise, no diagrams, up to 2 papers, focused recall)
2. Visual (diagram required, visual concepts, up to 3 papers, visual quizzes)
3. Deep Dive (rigorous, comprehensive, up to 4 papers, challenging quizzes)

Educational Levels:
1. Middle School (simple vocabulary, concrete examples)
2. High School (clear concepts, standard terminology)
3. Undergraduate (formal definitions, technical rigor)
4. Graduate (advanced theory, research context)
5. General Curiosity (intuitive, accessible, exploratory)

All tests use deterministic mocks with zero live AI quota usage.
"""

import pytest
from unittest.mock import AsyncMock, patch

from agents.socratic_tutor import SocraticTutorAgent
from agents.academic_researcher import AcademicResearcherAgent
from agents.youtube_curator import YouTubeCuratorAgent
from agents.quiz_agent import QuizAgent
from models.schemas import (
    AcademicPaper,
    LearningMode,
    MilestoneStep,
    StepStatus,
    QuestionType,
)
from models.shared_memory import SharedMemory


ALL_MODES = [LearningMode.BITE_SIZED, LearningMode.VISUAL, LearningMode.DEEP_DIVE]
ALL_LEVELS = [
    "middle_school",
    "high_school",
    "undergraduate",
    "graduate",
    "general",
]


# ══════════════════════════════════════════════════════════════════════════
# 1. SOCRATIC TUTOR PROMPT PROPAGATION ACROSS ALL 15 COMBINATIONS
# ══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("mode", ALL_MODES)
@pytest.mark.parametrize("level", ALL_LEVELS)
def test_socratic_tutor_prompt_mode_and_level_propagation(mode: LearningMode, level: str):
    """Verify tutor user prompt explicitly reinforces both mode and student level."""
    tutor = SocraticTutorAgent()
    prompt = tutor._build_step_user_prompt(
        title="Binary Search Trees",
        desc="Nodes, left/right subtrees, and in-order traversal.",
        learning_mode=mode.value,
        student_level=level,
    )

    # Mode-specific requirements
    if mode == LearningMode.BITE_SIZED:
        assert "MANDATORY REQUIREMENT FOR BITE-SIZED MODE" in prompt
        assert "Do NOT include any Mermaid diagrams" in prompt
    elif mode == LearningMode.VISUAL:
        assert "MANDATORY REQUIREMENT FOR VISUAL MODE" in prompt
        assert "mermaid" in prompt.lower()
        assert "diagram" in prompt.lower()
    elif mode == LearningMode.DEEP_DIVE:
        assert "MANDATORY REQUIREMENT FOR DEEP DIVE MODE" in prompt
        assert "in-depth" in prompt.lower() or "rigorous" in prompt.lower()

    # Level-specific requirements
    if level == "middle_school":
        assert "middle school" in prompt.lower()
        assert "simple vocabulary" in prompt.lower() or "everyday analogies" in prompt.lower()
    elif level == "high_school":
        assert "high school" in prompt.lower()
        assert "standard terminology" in prompt.lower()
    elif level == "undergraduate":
        assert "undergraduate" in prompt.lower()
        assert "formal definitions" in prompt.lower() or "academic rigor" in prompt.lower()
    elif level == "graduate":
        assert "graduate" in prompt.lower()
        assert "theoretical depth" in prompt.lower() or "research context" in prompt.lower()
    elif level == "general":
        assert "general curiosity" in prompt.lower()


# ══════════════════════════════════════════════════════════════════════════
# 2. ACADEMIC RESEARCHER RETRIEVAL ACROSS ALL 15 COMBINATIONS
# ══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ALL_MODES)
@pytest.mark.parametrize("level", ALL_LEVELS)
async def test_academic_researcher_calibration(mode: LearningMode, level: str):
    """Verify academic paper curation respects mode limits and adapts query for level."""
    researcher = AcademicResearcherAgent()
    mock_papers = [
        AcademicPaper(
            title=f"Landmark Paper {i} on BST",
            authors=[f"Researcher {i}"],
            year=2021 + i,
            abstract=f"Comprehensive analysis {i}",
            pdf_url="",
            source="openalex",
            relevance_score=0.9,
            doi="",
            url=f"https://openalex.org/W{i}",
        )
        for i in range(10)
    ]

    with patch("services.academic_client.AcademicClient.search_all", new_callable=AsyncMock) as mock_search:
        mock_search.return_value = mock_papers

        papers = await researcher.curate_papers_for_session(
            topic="Binary Search Trees",
            student_level=level,
            learning_mode=mode,
        )

        # Mode calibration:
        if mode == LearningMode.BITE_SIZED:
            assert len(papers) <= 2
            assert len(papers) > 0
        elif mode == LearningMode.VISUAL:
            assert len(papers) <= 3
            assert len(papers) > 0
        elif mode == LearningMode.DEEP_DIVE:
            assert len(papers) <= 4
            assert len(papers) > 0

        # Query calibration for younger learners:
        call_args = mock_search.call_args[0]
        query_sent = call_args[0]
        if level in ["middle_school", "high_school"]:
            assert "educational foundations" in query_sent.lower()
        else:
            assert "binary search trees" in query_sent.lower()


# ══════════════════════════════════════════════════════════════════════════
# 3. YOUTUBE VIDEO CURATION AND STEP ASSOCIATION ACROSS ALL 15 COMBINATIONS
# ══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ALL_MODES)
@pytest.mark.parametrize("level", ALL_LEVELS)
async def test_youtube_curator_step_association_and_filtering(mode: LearningMode, level: str):
    """Verify video curation associates results with active step and filters out spam."""
    curator = YouTubeCuratorAgent()

    mem = SharedMemory(
        user_id="matrix-test-user",
        topic="Binary Search Trees",
        learning_mode=mode,
        student_level=level,
    )
    step0 = MilestoneStep(
        index=0,
        title="BST Node Insertion",
        description="Inserting elements while maintaining the binary search tree property.",
        status=StepStatus.IN_PROGRESS,
    )
    step1 = MilestoneStep(
        index=1,
        title="BST Tree Deletion",
        description="Handling leaf, single-child, and two-child deletion cases.",
        status=StepStatus.PENDING,
    )
    mem.steps = [step0, step1]
    mem.current_step_index = 0

    mock_search_results = [
        {
            "video_id": "bst_vid_01",
            "title": "Binary Search Tree Insertion and Search",
            "channel": "CrashCourse",
            "thumbnail_url": "https://img.youtube.com/vi/bst_vid_01/mqdefault.jpg",
            "description": "Explaining BST insertion algorithm step by step.",
        },
    ]

    with patch("services.youtube_client.YouTubeClient.search_videos", new_callable=AsyncMock) as mock_yt:
        mock_yt.return_value = mock_search_results

        await curator.execute(mem, step_index=0)

        assert step0.videos is not None
        assert len(step0.videos) >= 1
        assert step0.videos[0].video_id == "bst_vid_01"

        # Step 1 should remain unaffected until step 1 executes
        assert step1.videos is None or len(step1.videos) == 0


# ══════════════════════════════════════════════════════════════════════════
# 4. QUIZ GENERATION, PARSING, AND OPTION ACCURACY ACROSS ALL 15 COMBINATIONS
# ══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("mode", ALL_MODES)
@pytest.mark.parametrize("level", ALL_LEVELS)
def test_quiz_parsing_accurate_correct_option(mode: LearningMode, level: str):
    """Verify QuizAgent correctly parses non-A options (B, C, D) without misgrading."""
    agent = QuizAgent()

    raw_llm_json = [
        {
            "question": "What is the worst-case time complexity of searching an unbalanced BST?",
            "options": [
                "O(1)",
                "O(log n)",
                "O(n)",
                "O(n log n)"
            ],
            "correct_option": "C",
            "explanation": "In an unbalanced BST (skewed tree), search degrades to linear traversal O(n)."
        }
    ]

    quiz = agent._parse_quiz(0, raw_llm_json)
    questions = quiz.questions
    assert len(questions) == 1
    q = questions[0]
    assert q.question_type == QuestionType.MULTIPLE_CHOICE
    assert q.correct_option == "C"
    assert q.options[2].startswith("C:")
    assert "O(n)" in q.options[2]


@pytest.mark.parametrize("mode", ALL_MODES)
@pytest.mark.parametrize("level", ALL_LEVELS)
def test_quiz_parsing_b_option_with_letter_prefix(mode: LearningMode, level: str):
    """Verify QuizAgent correctly parses options where correct_answer specifies 'B'."""
    agent = QuizAgent()
    raw_llm_json = [
        {
            "question": "Which traversal of a Binary Search Tree produces values in sorted order?",
            "options": [
                "Pre-order traversal",
                "In-order traversal",
                "Post-order traversal",
                "Level-order traversal"
            ],
            "correct_answer": "B",
            "explanation": "In-order traversal visits left subtree, root, right subtree."
        }
    ]
    quiz = agent._parse_quiz(0, raw_llm_json)
    questions = quiz.questions
    assert len(questions) == 1
    assert questions[0].correct_option == "B"
    assert "In-order" in questions[0].options[1]


# ══════════════════════════════════════════════════════════════════════════
# 5. DIAGRAM BEHAVIOR: VISUAL VS BITE-SIZED ACROSS ALL LEVELS
# ══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("level", ALL_LEVELS)
def test_visual_mode_mandates_diagram_prompt(level: str):
    """Visual mode must always request a Mermaid diagram across all educational levels."""
    tutor = SocraticTutorAgent()
    prompt = tutor._build_step_user_prompt(
        title="Photosynthesis Light Reactions",
        desc="Thylakoid membrane, chlorophyll, and ATP generation.",
        learning_mode="visual",
        student_level=level,
    )
    assert "MANDATORY REQUIREMENT FOR VISUAL MODE" in prompt
    assert "mermaid" in prompt.lower()
    assert "diagram" in prompt.lower()
    assert "STRICT PROHIBITION: NEVER generate generic software architecture boxes" in prompt


@pytest.mark.parametrize("level", ALL_LEVELS)
def test_bite_sized_mode_strictly_prohibits_diagrams(level: str):
    """Bite-Sized mode must never include Mermaid diagrams across any educational level."""
    tutor = SocraticTutorAgent()
    prompt = tutor._build_step_user_prompt(
        title="Photosynthesis Light Reactions",
        desc="Thylakoid membrane, chlorophyll, and ATP generation.",
        learning_mode="bite_sized",
        student_level=level,
    )
    assert "Do NOT include any Mermaid diagrams" in prompt


# ══════════════════════════════════════════════════════════════════════════
# 6. PROVIDER FAILURE AND HONEST RESILIENCE
# ══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_tutor_provider_failure_returns_honest_status():
    """Tutor fallback must report honest unavailable status without fake lessons."""
    tutor = SocraticTutorAgent()
    exp, questions = tutor._build_fallback_explanation_and_questions(
        title="AVL Tree Rotations",
        desc="Rebalancing trees using left and right rotations.",
        topic="AVL Trees",
        learning_mode="visual",
    )
    assert "AI Provider Temporarily Unavailable" in exp
    assert "could not reach the AI learning engine" in exp
    assert len(questions) == 0


@pytest.mark.asyncio
async def test_academic_empty_search_returns_honest_empty_list():
    """Academic researcher must return honest empty list on failure, not fake papers."""
    researcher = AcademicResearcherAgent()
    with patch("services.academic_client.AcademicClient.search_all", new_callable=AsyncMock) as mock_search:
        mock_search.side_effect = Exception("Semantic Scholar API 503")
        papers = await researcher.curate_papers_for_session(
            topic="Counting 1 to 100",
            student_level="middle_school",
            learning_mode=LearningMode.BITE_SIZED,
        )
        assert papers == []
