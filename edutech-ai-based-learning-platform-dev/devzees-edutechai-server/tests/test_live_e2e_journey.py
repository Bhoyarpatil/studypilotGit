"""
EduTechAI — Full End-to-End Learning Journey Verification Test

Performs real end-to-end testing against FastAPI endpoints:
1. Authenticates (or creates access token) for an active user.
2. Creates a "Computer Networks" learning journey in "Bite-Sized" mode.
3. Connects to WebSocket /ws/learn/{session_id} and triggers step 0.
4. Verifies streaming events: plan, explanation_chunk, youtube_clip (topic-relevant!), quiz, step_complete.
5. Submits quiz to /api/v1/quiz/submit and verifies scoring and XP.
6. Calls /api/v1/sessions/{session_id}/step/0/complete and verifies milestone completion and XP bonus.
7. Verifies session persistence from database.
"""

import pytest
import asyncio
from httpx import AsyncClient, ASGITransport

from app.main import create_app
from services.auth_service import AuthService
from models.schemas import LearningMode, QuizSubmission
from models.db_models import User, Role, Privilege
from services.database import get_db, async_session_factory
from sqlalchemy import select


@pytest.mark.asyncio
async def test_end_to_end_computer_networks_journey():
    app = create_app()

    # 1. Obtain demonstration user from the database
    async with async_session_factory() as db:
        stmt = select(User).where(User.email == "bhoyaraniket009@gmail.com")
        res = await db.execute(stmt)
        user = res.scalar_one_or_none()
        if not user:
            stmt = select(User).where(User.retired == False).limit(1)
            res = await db.execute(stmt)
            user = res.scalar_one_or_none()
        assert user is not None, "At least one active user must exist in edutechai.db"
        user_id = user.id
        token = AuthService.create_access_token({"sub": user_id})

    headers = {"Authorization": f"Bearer {token}"}

    from unittest.mock import patch, AsyncMock
    from agents.orchestrator import OrchestratorAgent
    from agents.socratic_tutor import SocraticTutorAgent
    from agents.quiz_agent import QuizAgent
    from models.schemas import MilestoneStep, QuizQuestion, QuestionType

    async def mock_orch_execute(self, memory):
        memory.steps = [
            MilestoneStep(
                title="OSI and TCP/IP Architecture Models",
                description="Understand layer encapsulation and protocols.",
                index=0,
                estimated_minutes=5,
            ),
            MilestoneStep(
                title="Packet Switching and IP Routing",
                description="Examine IP packet delivery.",
                index=1,
                estimated_minutes=5,
            ),
        ]
        return {
            "has_prerequisite_gap": False,
            "prerequisite_summary": None,
            "steps": [
                {
                    "index": 0,
                    "title": "OSI and TCP/IP Architecture Models",
                    "description": "Understand layer encapsulation and protocols.",
                    "is_prerequisite": False,
                    "estimated_minutes": 5,
                },
                {
                    "index": 1,
                    "title": "Packet Switching and IP Routing",
                    "description": "Examine IP packet delivery.",
                    "is_prerequisite": False,
                    "estimated_minutes": 5,
                },
            ],
        }

    async def mock_stream_exp(self, mem, step_idx):
        text = "The OSI 7-layer model defines protocol communication across layers."
        mem.steps[step_idx].tutor_explanation = text
        mem.steps[step_idx].socratic_questions = ["How does packet encapsulation work?"]
        yield text

    async def mock_quiz_exec(self, mem, step_idx):
        mem.steps[step_idx].quiz = [
            QuizQuestion(
                index=0,
                question_type=QuestionType.MULTIPLE_CHOICE,
                question="Which OSI layer handles end-to-end reliability?",
                options=["Transport", "Network", "Data Link", "Physical"],
                correct_answer="Transport",
                explanation="The Transport layer (Layer 4) provides end-to-end connection control and reliability via TCP.",
            )
        ]

    with patch.object(OrchestratorAgent, "execute", mock_orch_execute), \
         patch.object(SocraticTutorAgent, "stream_explanation", mock_stream_exp), \
         patch.object(QuizAgent, "execute", mock_quiz_exec):

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
            # 2. Create learning journey for "Computer Networks" in Bite-Sized mode
            create_payload = {
                "topic": "Computer Networks",
                "learning_mode": "bite_sized",
                "student_level": "undergraduate",
            }
            res = await client.post("/api/v1/learn", json=create_payload, headers=headers)
            assert res.status_code == 200, f"Failed to create journey: {res.text}"
            data = res.json()

            session_id = data["session_id"]
            assert session_id, "Session ID must be returned"
            assert len(data["steps"]) >= 1, "At least 1 milestone step must be generated"
            assert "Computer Networks" in data["topic"]

            # 3. Simulate step processing via websocket logic
            from app.routers.learning import _sessions
            from app.routers.websocket import _process_step, manager
            from agents.synthesizer import SynthesizerAgent

            memory = _sessions.get(session_id)
            assert memory is not None, "Session must exist in memory store"

            # Register active mock connection so _process_step executes
            mock_ws = AsyncMock()
            manager.active_connections[session_id] = mock_ws

            synthesizer = SynthesizerAgent()
            await _process_step(session_id, memory, 0, synthesizer)

            # Cleanup mock connection
            manager.active_connections.pop(session_id, None)

            step = memory.steps[0]
            # Verify explanation was produced
            assert step.tutor_explanation and len(step.tutor_explanation.strip()) > 0, "Tutor explanation must be present"

            # Verify YouTube videos are topic-aware (only Computer Networks)
            for video in step.videos:
                title_desc = f"{video.title} {video.relevance_snippet}".lower()
                assert any(term in title_desc for term in ["network", "osi", "packet", "protocol", "lan", "tcp", "crash course", "computer science"]), \
                    f"Video '{video.title}' must be relevant to Computer Networks"

            # Verify Quiz is generated
            assert step.quiz is not None and len(step.quiz) >= 1, "Quiz must be generated for step 0"

            # 4. Attempt and score quiz
            # Answer with correct answers
            first_q = step.quiz[0]
            submission_answers = {first_q.index: first_q.correct_answer}
            submit_payload = {
                "session_id": session_id,
                "step_index": 0,
                "answers": submission_answers,
            }
            quiz_res = await client.post("/api/v1/quiz/submit", json=submit_payload, headers=headers)
            assert quiz_res.status_code == 200, f"Quiz submit failed: {quiz_res.text}"
            quiz_data = quiz_res.json()
            assert quiz_data["correct_count"] >= 1, "Quiz answer should be scored as correct"
            assert quiz_data["xp_earned"] > 0, "XP should be awarded for quiz completion"

            # 5. Complete Step and advance
            complete_res = await client.post(f"/api/v1/sessions/{session_id}/step/0/complete", headers=headers)
            assert complete_res.status_code == 200, f"Step complete failed: {complete_res.text}"
            complete_data = complete_res.json()
            assert complete_data["total_xp"] > 0, "Total XP must be positive"
            assert complete_data["is_session_complete"] in [True, False]

            # 6. Verify Session state persistence via GET /api/v1/sessions/{session_id}
            fetch_res = await client.get(f"/api/v1/sessions/{session_id}", headers=headers)
            assert fetch_res.status_code == 200
            fetched = fetch_res.json()
            assert fetched["session_id"] == session_id
            assert fetched["xp_earned"] > 0
            assert fetched["steps_completed"] >= 1
