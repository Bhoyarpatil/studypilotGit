"""
EduTechAI — Quiz REST Endpoints

Handles quiz submission and grading.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends

from app.dependencies import get_current_user, require_privilege
from app.exceptions import AppException, BadRequestException, NotFoundException
from app.privileges_config import ET_GENERATE_QUIZ, ET_SUBMIT_QUIZ
from models.db_models import User
from models.schemas import QuestionFeedback, Quiz, QuizResult, QuizSubmission
from services.gamification import calculate_quiz_xp, update_streak

logger = logging.getLogger(__name__)
router = APIRouter()

# Import session store & database manager
from app.routers.learning import _sessions, get_session
from services.session_manager import SessionManager

session_manager = SessionManager()


@router.post(
    "/quiz/submit",
    response_model=QuizResult,
    dependencies=[Depends(require_privilege(ET_SUBMIT_QUIZ))],
)
async def submit_quiz(
    submission: QuizSubmission,
    current_user: User = Depends(get_current_user),
):
    """
    Submit quiz answers and get grading results with XP.

    The quiz must have been generated for the specified step.
    """
    memory = await get_session(submission.session_id)

    # Validate step has a quiz
    step = memory.steps[submission.step_index] if 0 <= submission.step_index < len(memory.steps) else None
    if not step or not step.quiz:
        raise BadRequestException(
            error_code="QUIZ_NOT_FOUND",
            errors=f"No quiz found for step {submission.step_index}.",
        )

    quiz_questions = step.quiz
    feedback: list[QuestionFeedback] = []
    correct_count = 0

    for question in quiz_questions:
        student_answer = str(submission.answers.get(question.index, "")).strip()
        correct_answer = str(question.correct_answer).strip()
        correct_option = str(question.correct_option or "").strip()

        ans_lower = student_answer.lower()
        corr_lower = correct_answer.lower()
        opt_lower = correct_option.lower()

        is_correct = False
        if ans_lower == corr_lower:
            is_correct = True
        elif opt_lower and (ans_lower == opt_lower or ans_lower.startswith(f"{opt_lower}:") or ans_lower.startswith(f"{opt_lower}.") or ans_lower.startswith(f"{opt_lower})")):
            is_correct = True
        elif opt_lower in {"true", "false"} and ans_lower in {"t", "f"}:
            is_correct = (opt_lower == "true" and ans_lower == "t") or (opt_lower == "false" and ans_lower == "f")
        elif not is_correct and opt_lower and question.options:
            for opt in question.options:
                opt_str = str(opt).strip()
                if opt_str.lower().startswith(f"{opt_lower}:") or opt_str.lower().startswith(f"{opt_lower}."):
                    target_text = opt_str[2:].strip().lower()
                    if ans_lower == target_text or (len(ans_lower) >= 3 and (ans_lower in target_text or target_text in ans_lower)):
                        is_correct = True
                        break
        elif corr_lower and len(ans_lower) >= 3 and (ans_lower in corr_lower or corr_lower in ans_lower):
            is_correct = True

        if is_correct:
            correct_count += 1

        feedback.append(
            QuestionFeedback(
                question_index=question.index,
                is_correct=is_correct,
                student_answer=student_answer,
                correct_answer=question.correct_answer,
                explanation=question.explanation,
            )
        )

    total = len(quiz_questions)
    score = correct_count / total if total > 0 else 0.0

    # Calculate role multiplier (Ultra=2.0x, Pro=1.5x, Free=1.0x)
    user_roles = [r.name for r in current_user.roles if not r.retired] if current_user and hasattr(current_user, "roles") else []
    multiplier = 1.0
    if "Ultra" in user_roles or "Admin" in user_roles or getattr(current_user, "is_owner", False):
        multiplier = 2.0
    elif "Pro" in user_roles:
        multiplier = 1.5

    # Calculate XP according to specification (20 XP per correct question, +30 XP strictly for 100% accuracy)
    xp_earned = calculate_quiz_xp(
        correct_count=correct_count,
        total_questions=total,
        multiplier=multiplier,
    )

    # Update memory XP, quiz scores, and streak
    memory.quiz_scores[submission.step_index] = score
    memory.xp_earned += xp_earned
    memory.streak_count = update_streak(
        memory.created_at,
        getattr(memory, "streak_count", 0),
    )

    # Persist quiz score & user answers directly onto the MilestoneStep so that
    # when the session is re-serialized to state_json (and later re-fetched by
    # the client), the step carries its quiz results and the user's selections.
    if 0 <= submission.step_index < len(memory.steps):
        step_obj = memory.steps[submission.step_index]
        step_obj.quiz_score = score
        step_obj.user_answers = submission.answers
        step_obj.user_full_answers = submission.answers

    # Persist session & step progress to Supabase DB
    try:
        await session_manager.update_session(memory)
        await session_manager.save_step_progress(
            session_id=submission.session_id,
            step_index=submission.step_index,
            status="complete",
            quiz_score=score,
        )
    except Exception as e:
        logger.warning(f"Failed to persist quiz result to DB: {e}")

    # Broadcast XPUpdateEvent
    try:
        from models.schemas import XPUpdateEvent
        from services.gamification import calculate_level
        from app.routers.websocket import manager as ws_manager
        
        level_info = calculate_level(memory.xp_earned)
        xp_event = XPUpdateEvent(
            xp_earned=xp_earned,
            total_xp=memory.xp_earned,
            level=level_info["level"],
            level_title=level_info["title"],
        )
        await ws_manager.send_event(submission.session_id, xp_event)
    except Exception as e:
        logger.error(f"Failed to broadcast XPUpdateEvent: {e}")

    logger.info(
        f"Quiz submitted: session={submission.session_id}, "
        f"step={submission.step_index}, score={score:.0%}, xp={xp_earned}"
    )

    return QuizResult(
        step_index=submission.step_index,
        total_questions=total,
        correct_count=correct_count,
        score=score,
        xp_earned=xp_earned,
        feedback=feedback,
    )


@router.get(
    "/quiz/{session_id}/{step_index}",
    dependencies=[Depends(require_privilege(ET_GENERATE_QUIZ))],
)
async def get_quiz(session_id: str, step_index: int):
    """Get the quiz for a specific step (if generated)."""
    memory = await get_session(session_id)

    step = memory.steps[step_index] if 0 <= step_index < len(memory.steps) else None
    if not step or not step.quiz:
        raise NotFoundException(
            error_code="QUIZ_NOT_AVAILABLE",
            errors=f"No quiz available for step {step_index}.",
        )

    from models.schemas import Quiz
    return Quiz(step_index=step_index, questions=step.quiz)


@router.post(
    "/quiz/{session_id}/{step_index}/retry",
    response_model=Quiz,
    dependencies=[Depends(require_privilege(ET_GENERATE_QUIZ))],
)
async def retry_quiz(
    session_id: str,
    step_index: int,
    current_user: User = Depends(get_current_user),
):
    """
    Retry generating the comprehension quiz for a specific step.
    Does NOT wipe the lesson explanation or other step media.
    Broadcasts the newly generated quiz via WebSocket if successful.
    """
    memory = await get_session(session_id)
    if step_index < 0 or step_index >= len(memory.steps):
        raise BadRequestException(
            error_code="INVALID_STEP_INDEX",
            errors=f"Step index {step_index} out of range [0, {len(memory.steps) - 1}]",
        )

    step = memory.steps[step_index]
    from agents.quiz_agent import QuizAgent
    quiz_agent = QuizAgent()
    await quiz_agent.execute(memory, step_index)

    if not step.quiz:
        raise AppException(
            status_code=503,
            error_code="QUIZ_GENERATION_FAILED",
            errors="Quiz generation could not be completed. Please try again.",
        )

    # Persist updated session to DB
    try:
        await session_manager.update_session(memory)
    except Exception as e:
        logger.warning(f"Failed to persist retried quiz to DB: {e}")

    # Broadcast via WebSocket so active client workspace receives it immediately
    try:
        from agents.synthesizer import SynthesizerAgent
        from app.routers.websocket import manager as ws_manager
        synth = SynthesizerAgent()
        quiz_event = synth.create_quiz_event(memory, step_index)
        if quiz_event:
            await ws_manager.send_event(session_id, quiz_event)
    except Exception as e:
        logger.warning(f"Failed to broadcast retried quiz event: {e}")

    return Quiz(step_index=step_index, questions=step.quiz)
