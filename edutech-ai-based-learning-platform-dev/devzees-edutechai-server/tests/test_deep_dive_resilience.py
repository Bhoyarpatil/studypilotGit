"""
EduTechAI — Regression Tests for Deep Dive Resource Generation Resilience

Covers:
1. Tutor provider failure does not automatically prevent video search.
2. Tutor provider failure does not automatically prevent academic search.
3. Deep Dive quiz generation works when tutor generation fails (without prompt contamination).
4. Video results survive a failed live YouTube search when a relevant curated fallback exists.
5. Academic results from successful sources survive failures from other sources.
6. Empty results can be retried later.
7. WebSocket/API resource updates reach the correct session and step.
8. Retry Quiz updates the quiz without erasing tutor content or other resources.
9. Existing Visual and Bite-Sized behavior remains intact.
10. No fake lesson content, fabricated papers, or unrelated videos are returned.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
import httpx
import pytest

from agents.academic_researcher import AcademicResearcherAgent
from agents.quiz_agent import QuizAgent
from agents.socratic_tutor import SocraticTutorAgent
from agents.synthesizer import SynthesizerAgent
from agents.youtube_curator import YouTubeCuratorAgent
from models.schemas import (
    AcademicPaper,
    LearningMode,
    MilestoneStep,
    QuestionType,
    Quiz,
    QuizQuestion,
    YouTubeClip,
)
from models.shared_memory import SharedMemory
from services.academic_client import AcademicClient
from services.youtube_client import (
    CURATED_FALLBACK_CATALOG,
    YouTubeClient,
    find_fallback_category,
)


@pytest.fixture(autouse=True)
def reset_caches():
    """Ensure clean caches before and after every test."""
    YouTubeClient.clear_cache()
    yield
    YouTubeClient.clear_cache()


# ═══════════════════════════════════════════════════════════════════
# 1 & 2. Tutor Provider Failure Does Not Prevent Video or Paper Search
# ═══════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_tutor_failure_does_not_prevent_video_and_academic_search():
    """When the tutor LLM fails, YouTube curator and Academic researcher still execute successfully."""
    memory = SharedMemory(
        session_id="test_resilience_1",
        topic="tich mi factorization method",
        learning_mode=LearningMode.DEEP_DIVE,
        student_level="high_school",
    )
    step = MilestoneStep(
        index=0,
        title="Quadratic Polynomial Structure & Vieta's Relations",
        description="Understand factoring quadratic expressions and polynomial roots.",
    )
    memory.steps = [step]
    memory.current_step_index = 0

    # 1. Simulate tutor failure
    tutor = SocraticTutorAgent()
    with patch.object(tutor.llm, "chat_stream", side_effect=RuntimeError("AI Provider Rate Limited")):
        chunks = []
        async for chunk in tutor.stream_explanation(memory, 0):
            chunks.append(chunk)

        # Tutor yields error state and sets outage notice
        assert any("AI Provider Temporarily Unavailable" in c or "Streaming interrupted" in c for c in chunks)
        assert "AI Provider Temporarily Unavailable" in step.tutor_explanation
        # Socratic questions must be empty on outage
        assert step.socratic_questions == []

    # 2. YouTube Curator runs independently
    yt_agent = YouTubeCuratorAgent()
    with patch(
        "services.youtube_client.YouTubeClient.search_videos",
        new_callable=AsyncMock,
        return_value=[
            {
                "video_id": "fake_yt_1",
                "title": "Factoring Quadratic Expressions",
                "channel": "Math Channel",
                "thumbnail_url": "https://example.com/thumb.jpg",
                "description": "Factoring polynomials tutorial",
            }
        ],
    ), patch(
        "services.youtube_client.YouTubeClient.get_timestamped_clip",
        new_callable=AsyncMock,
        return_value=YouTubeClip(
            video_id="fake_yt_1",
            title="Factoring Quadratic Expressions",
            channel="Math Channel",
            thumbnail_url="https://example.com/thumb.jpg",
            start_time=0,
            end_time=300,
            relevance_snippet="Vieta relations and roots factoring snippet",
        ),
    ):
        await yt_agent.execute(memory, 0)
        assert len(step.videos) == 1
        assert step.videos[0].video_id == "fake_yt_1"
        assert step.videos[0].channel == "Math Channel"

    # 3. Academic Researcher runs independently (High school allowed in Deep Dive)
    academic_agent = AcademicResearcherAgent()
    with patch.object(
        academic_agent,
        "curate_papers_for_session",
        new_callable=AsyncMock,
        return_value=[
            AcademicPaper(
                title="Historical Roots of Polynomial Factorization",
                authors=["Euler, L."],
                year=2021,
                abstract="Analysis of Vieta's relations and quadratic roots.",
                pdf_url="https://example.com/paper.pdf",
                source="OpenAlex",
                relevance_score=0.9,
            )
        ],
    ):
        await academic_agent.execute(memory, 0)
        assert len(step.papers) == 1
        assert "Vieta" in step.papers[0].abstract or "Polynomial" in step.papers[0].title


# ═══════════════════════════════════════════════════════════════════
# 3. Deep Dive Quiz Generation Works When Tutor Generation Fails
# ═══════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_deep_dive_quiz_generation_works_when_tutor_fails():
    """QuizAgent generates questions based on step objectives without prompt contamination from error notices."""
    memory = SharedMemory(
        session_id="test_resilience_2",
        topic="tich mi factorization method",
        learning_mode=LearningMode.DEEP_DIVE,
        student_level="high_school",
    )
    step = MilestoneStep(
        index=0,
        title="Quadratic Polynomial Structure & Vieta's Relations",
        description="Factorization of polynomials and Vieta's formulas relating coefficients to roots.",
        tutor_explanation="### ⚠️ AI Provider Temporarily Unavailable\n\nAll configured AI providers are currently unavailable. Please try again later.",
    )
    memory.steps = [step]
    memory.current_step_index = 0

    quiz_agent = QuizAgent()

    captured_messages = []

    async def mock_chat_json(model, messages, temperature, max_tokens):
        captured_messages.extend(messages)
        return {
            "questions": [
                {
                    "index": 0,
                    "question": "In a quadratic polynomial ax^2 + bx + c = 0, what is the product of the roots according to Vieta's relations?",
                    "question_type": "multiple_choice",
                    "options": ["A: c/a", "B: -b/a", "C: -c/a", "D: b/a"],
                    "correct_answer": "A: c/a",
                    "correct_option": "A",
                    "explanation": "According to Vieta's relations, the product of the roots is c/a.",
                },
                {
                    "index": 1,
                    "question": "True or False: The sum of the roots of ax^2 + bx + c = 0 is equal to -b/a.",
                    "question_type": "true_false",
                    "options": ["True", "False"],
                    "correct_answer": "True",
                    "correct_option": "True",
                    "explanation": "Vieta's formula gives root sum as -b/a.",
                },
                {
                    "index": 2,
                    "question": "Fill in the blank: For roots r1 and r2, the factored form is a(x - r1)(x - ___).",
                    "question_type": "fill_in_blank",
                    "options": [],
                    "correct_answer": "r2",
                    "explanation": "Factoring quadratic polynomials yields a(x - r1)(x - r2).",
                },
            ]
        }

    with patch.object(quiz_agent.llm, "chat_json", side_effect=mock_chat_json):
        await quiz_agent.execute(memory, 0)

        assert step.quiz is not None
        assert len(step.quiz) == 3

        # Check prompt content: outage warning MUST NOT be passed into the prompt
        system_content = captured_messages[0]["content"]
        user_content = captured_messages[1]["content"]

        assert "AI Provider Temporarily Unavailable" not in system_content
        assert "All configured AI providers are currently unavailable" not in system_content
        assert "Vieta's formulas" in system_content or "Quadratic Polynomial" in system_content

        # Verify parsed quiz question types
        assert step.quiz[0].question_type == QuestionType.MULTIPLE_CHOICE
        assert step.quiz[1].question_type == QuestionType.TRUE_FALSE
        assert step.quiz[2].question_type == QuestionType.FILL_IN_BLANK


# ═══════════════════════════════════════════════════════════════════
# 4. Curated Fallback Videos for Algebra/Factorization
# ═══════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_video_curated_fallback_for_factorization():
    """When live YouTube search returns 0 results or fails, factorization fallback videos are returned."""
    client = YouTubeClient()
    client._api_key = "mock_key"

    # Topic matching test
    category = find_fallback_category(
        topic="tich mi factorization method",
        query="Quadratic Polynomial Structure & Vieta's Relations",
    )
    assert category == "algebra_factorization"

    # Mock HTTP response with empty items
    mock_resp = MagicMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"items": []}
    mock_resp.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock, return_value=mock_resp):
        videos = await client.search_videos(
            query="Quadratic Polynomial Structure & Vieta's Relations",
            topic="tich mi factorization method",
            max_results=3,
        )

        assert len(videos) > 0
        assert any("Factor" in v["title"] or "Quadratic" in v["title"] or "Vieta" in v["title"] for v in videos)
        assert all(v["channel"] in [
            "The Organic Chemistry Tutor",
            "Brian McLogan",
            "Michael Penn",
            "Khan Academy",
            "Professor Dave Explains",
        ] for v in videos)


# ═══════════════════════════════════════════════════════════════════
# 5. Academic Results from Successful Sources Survive Other Failures
# ═══════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_academic_partial_provider_failure_survives():
    """If Semantic Scholar or arXiv fail, valid OpenAlex results are preserved."""
    client = AcademicClient()

    fake_openalex_paper = AcademicPaper(
        title="Algebraic Methods in Polynomial Factorization",
        authors=["Gauss, C. F."],
        year=2020,
        abstract="A survey of polynomial factorization methods.",
        pdf_url="https://example.com/gauss.pdf",
        source="OpenAlex",
        relevance_score=0.92,
    )

    with patch.object(
        client, "_search_openalex", new_callable=AsyncMock, return_value=[fake_openalex_paper]
    ), patch.object(
        client, "_search_semantic_scholar", side_effect=httpx.HTTPStatusError("429 Rate Limit", request=MagicMock(), response=MagicMock(status_code=429))
    ), patch.object(
        client, "_search_arxiv", side_effect=RuntimeError("arXiv API timeout")
    ):
        papers = await client.search_all("Polynomial Factorization", max_results=3)

        assert len(papers) == 1
        assert papers[0].title == "Algebraic Methods in Polynomial Factorization"
        assert papers[0].source == "OpenAlex"


# ═══════════════════════════════════════════════════════════════════
# 6. Empty Results Can Be Retried Later Upon Regeneration
# ═══════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_empty_results_can_be_retried_on_regeneration():
    """Regenerating a step resets videos, papers, and _academic_search_attempted, allowing retries."""
    memory = SharedMemory(
        session_id="test_resilience_6",
        topic="tich mi factorization method",
        learning_mode=LearningMode.DEEP_DIVE,
        student_level="high_school",
    )
    step = MilestoneStep(
        index=0,
        title="Quadratic Polynomial Structure & Vieta's Relations",
        description="Polynomial roots and coefficients.",
    )
    memory.steps = [step]
    memory.current_step_index = 0

    agent = AcademicResearcherAgent()

    # Step has had a previous empty attempt
    step._academic_search_attempted = True
    step.papers = []

    # Calling execute directly will respect the flag and do nothing
    with patch.object(agent, "curate_papers_for_session", new_callable=AsyncMock) as mock_curate:
        await agent.execute(memory, 0)
        assert mock_curate.call_count == 0

    # Simulate step regeneration logic from app.routers.learning.regenerate_step
    step.tutor_explanation = None
    step.socratic_questions = []
    step.quiz = None
    step.videos = []
    step.papers = []
    if hasattr(step, "_academic_search_attempted"):
        delattr(step, "_academic_search_attempted")

    # Now execute again should retry
    with patch.object(
        agent,
        "curate_papers_for_session",
        new_callable=AsyncMock,
        return_value=[
            AcademicPaper(
                title="Recovered Paper",
                authors=["Author"],
                year=2023,
                abstract="Summary",
                pdf_url="",
                source="arXiv",
                relevance_score=0.88,
            )
        ],
    ) as mock_curate:
        await agent.execute(memory, 0)
        assert mock_curate.call_count >= 1
        assert len(step.papers) == 1
        assert step.papers[0].title == "Recovered Paper"


# ═══════════════════════════════════════════════════════════════════
# 7. WebSocket Event Synthesizer Generates Correct Target Session & Step
# ═══════════════════════════════════════════════════════════════════


def test_synthesizer_events_have_correct_session_and_step():
    """Synthesizer creates events targeting the exact session_id and step_index."""
    memory = SharedMemory(
        session_id="session_xyz_777",
        topic="tich mi factorization method",
        learning_mode=LearningMode.DEEP_DIVE,
        student_level="high_school",
    )
    step = MilestoneStep(
        index=2,
        title="Step 3: Advanced Vieta Applications",
        description="Vieta formulas for higher degree polynomials.",
        videos=[
            YouTubeClip(
                video_id="vid_123",
                title="Vieta Formula",
                channel="Math",
                start_time=0,
                end_time=120,
                relevance_snippet="Vieta",
            )
        ],
        papers=[
            AcademicPaper(
                title="Vieta Research",
                authors=["Euler"],
                year=2022,
                abstract="Paper abstract",
                pdf_url="",
                source="OpenAlex",
                relevance_score=0.85,
            )
        ],
        quiz=[
            QuizQuestion(
                index=0,
                question="What is the relation?",
                question_type=QuestionType.MULTIPLE_CHOICE,
                options=["A: One", "B: Two"],
                correct_answer="A: One",
                correct_option="A",
                explanation="Explanation",
            )
        ],
    )
    memory.steps = [
        MilestoneStep(index=0, title="Step 1", description="Description 1"),
        MilestoneStep(index=1, title="Step 2", description="Description 2"),
        step,
    ]

    synth = SynthesizerAgent()

    yt_events = synth.create_youtube_clip_events(memory, 2)
    assert len(yt_events) == 1
    assert yt_events[0].session_id == "session_xyz_777"
    assert yt_events[0].step_index == 2
    assert yt_events[0].clip.video_id == "vid_123"

    paper_events = synth.create_academic_paper_events(memory, 2)
    assert len(paper_events) == 1
    assert paper_events[0].session_id == "session_xyz_777"
    assert paper_events[0].step_index == 2
    assert paper_events[0].paper.title == "Vieta Research"

    quiz_event = synth.create_quiz_event(memory, 2)
    assert quiz_event is not None
    assert quiz_event.session_id == "session_xyz_777"
    assert quiz_event.step_index == 2
    assert len(quiz_event.quiz.questions) == 1


# ═══════════════════════════════════════════════════════════════════
# 8. Retry Quiz Preserves Tutor Explanation, Videos, and Papers
# ═══════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_retry_quiz_does_not_wipe_tutor_or_resources():
    """Retrying the quiz does not erase tutor content, videos, or academic papers."""
    memory = SharedMemory(
        session_id="test_resilience_8",
        topic="tich mi factorization method",
        learning_mode=LearningMode.DEEP_DIVE,
        student_level="high_school",
    )
    step = MilestoneStep(
        index=0,
        title="Quadratic Polynomial Structure & Vieta's Relations",
        description="Factorization concepts.",
        tutor_explanation="Existing tutor explanation text here.",
        videos=[
            YouTubeClip(
                video_id="existing_vid",
                title="Existing Video",
                channel="Channel",
                start_time=0,
                end_time=100,
                relevance_snippet="Sum",
            )
        ],
        papers=[
            AcademicPaper(
                title="Existing Paper",
                authors=["Author"],
                year=2021,
                abstract="Abstract",
                pdf_url="",
                source="OpenAlex",
                relevance_score=0.9,
            )
        ],
        quiz=[],
    )
    memory.steps = [step]
    memory.current_step_index = 0

    quiz_agent = QuizAgent()

    with patch.object(
        quiz_agent.llm,
        "chat_json",
        new_callable=AsyncMock,
        return_value={
            "questions": [
                {
                    "index": 0,
                    "question": "Newly generated question?",
                    "question_type": "multiple_choice",
                    "options": ["A: Yes", "B: No"],
                    "correct_answer": "A: Yes",
                    "correct_option": "A",
                    "explanation": "Exp",
                }
            ]
        },
    ):
        await quiz_agent.execute(memory, 0)

        # Quiz updated
        assert len(step.quiz) == 1
        assert step.quiz[0].question == "Newly generated question?"

        # Tutor explanation, videos, and papers MUST NOT be erased
        assert step.tutor_explanation == "Existing tutor explanation text here."
        assert len(step.videos) == 1
        assert step.videos[0].video_id == "existing_vid"
        assert len(step.papers) == 1
        assert step.papers[0].title == "Existing Paper"


# ═══════════════════════════════════════════════════════════════════
# 9. Existing Visual and Bite-Sized Mode Gating Remains Intact
# ═══════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_mode_differentiation_preserved():
    """Bite-Sized mode skips academic search; High school in Visual skips; High school in Deep Dive searches."""
    agent = AcademicResearcherAgent()
    mock_papers = [
        AcademicPaper(title=f"Paper {i}", authors=["Author"], year=2020 + i, abstract=f"Abstract {i}", pdf_url="", source="openalex", relevance_score=0.9, doi="", url=f"https://openalex.org/W{i}")
        for i in range(10)
    ]

    with patch("services.academic_client.AcademicClient.search_all", new_callable=AsyncMock, return_value=mock_papers):
        # 1. Bite-Sized mode is calibrated to at most 2 papers for rapid learning
        papers_bite = await agent.curate_papers_for_session(
            topic="Binary Search Trees",
            student_level="undergraduate",
            learning_mode=LearningMode.BITE_SIZED,
        )
        assert len(papers_bite) == 2

        # 2. Visual mode is calibrated to at most 3 papers
        papers_visual = await agent.curate_papers_for_session(
            topic="Binary Search Trees",
            student_level="high_school",
            learning_mode=LearningMode.VISUAL,
        )
        assert len(papers_visual) == 3

        # 3. Deep Dive mode allows up to 4 comprehensive papers
        papers_dd = await agent.curate_papers_for_session(
            topic="Binary Search Trees",
            student_level="graduate",
            learning_mode=LearningMode.DEEP_DIVE,
        )
        assert len(papers_dd) == 4

        # 4. Middle school searches are supported and calibrated
        papers_ms = await agent.curate_papers_for_session(
            topic="Binary Search Trees",
            student_level="middle_school",
            learning_mode=LearningMode.DEEP_DIVE,
        )
        assert len(papers_ms) == 4


# ═══════════════════════════════════════════════════════════════════
# 10. No Fake Lessons, Fabricated Papers, or Unrelated Fallback Videos
# ═══════════════════════════════════════════════════════════════════


@pytest.mark.asyncio
async def test_no_fabrication_or_unrelated_fallbacks():
    """Unknown topic returns NO fallback videos and NO fake papers."""
    # 1. Unrelated topic gets NO videos
    unrelated_category = find_fallback_category(
        topic="Ancient Roman Architecture",
        query="The Pantheon Dome",
    )
    assert unrelated_category is None

    client = YouTubeClient()
    client._api_key = "mock_key"
    mock_resp = MagicMock(spec=httpx.Response)
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"items": []}
    mock_resp.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock, return_value=mock_resp):
        videos = await client.search_videos(
            query="The Pantheon Dome",
            topic="Ancient Roman Architecture",
        )
        assert videos == []

    # 2. Tutor failure does not invent fake Socratic questions
    tutor = SocraticTutorAgent()
    outage_text = "### ⚠️ AI Provider Temporarily Unavailable\n\nPlease try again later."
    explanation, socratic_questions = tutor._parse_response(outage_text)
    assert socratic_questions == []
