"""
EduTechAI — WebSocket Streaming Endpoint

Real-time streaming of agent outputs to the client.

Protocol:
    1. Client connects to /ws/learn/{session_id}
    2. Server streams events as agents complete their work:
       - plan: The learning plan from the Orchestrator
       - explanation_chunk: Streamed tokens from the Socratic Tutor
       - youtube_clip: Found video clips
       - academic_paper: Found papers
       - quiz: Quiz questions
       - step_complete: All agents done for this step
       - xp_update: XP earned
       - error: Error occurred
    3. Client sends messages to control the flow:
       - {"action": "start_step", "step_index": 0}
       - {"action": "next_step"}
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
import logging
import time

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from agents.orchestrator import OrchestratorAgent
from agents.socratic_tutor import SocraticTutorAgent
from agents.synthesizer import SynthesizerAgent
from models.schemas import ErrorEvent
from models.shared_memory import SharedMemory
from services.perf_tracer import record_perf_event, set_trace_id, reset_trace_id

logger = logging.getLogger(__name__)
router = APIRouter()

# Import the session store from learning router
from app.routers.learning import _sessions
from services.session_manager import SessionManager


class StepGenerationGuard:
    """
    In-memory concurrency guard to prevent duplicate or overlapping
    step generation for the same session and step index.
    """

    def __init__(self):
        self._active: set[tuple[str, int]] = set()
        self._lock = asyncio.Lock()

    async def acquire(self, session_id: str, step_index: int) -> bool:
        """
        Attempt to acquire generation rights for (session_id, step_index).
        Returns True if acquired, False if generation is already active.
        """
        async with self._lock:
            key = (session_id, step_index)
            if key in self._active:
                return False
            self._active.add(key)
            return True

    async def release(self, session_id: str, step_index: int) -> None:
        """Release generation rights for (session_id, step_index)."""
        async with self._lock:
            self._active.discard((session_id, step_index))

    def is_active(self, session_id: str, step_index: int) -> bool:
        """Check if generation is currently in-flight."""
        return (session_id, step_index) in self._active

    def active_count(self) -> int:
        """Return number of currently active generations."""
        return len(self._active)

    def clear(self) -> None:
        """Clear all active generations (for testing / cleanup)."""
        self._active.clear()

    @asynccontextmanager
    async def lock_step(self, session_id: str, step_index: int):
        """
        Async context manager for safe generation locking with guaranteed cleanup.
        Yields True if lock acquired, False if already active.
        """
        acquired = await self.acquire(session_id, step_index)
        try:
            yield acquired
        finally:
            if acquired:
                await self.release(session_id, step_index)


step_guard = StepGenerationGuard()


class ConnectionManager:
    """Manages active WebSocket connections and per-session send serialization."""

    def __init__(self):
        self.active_connections: dict[str, WebSocket] = {}
        self._send_locks: dict[str, asyncio.Lock] = {}

    def _get_lock(self, session_id: str) -> asyncio.Lock:
        lock = self._send_locks.get(session_id)
        if lock is None:
            lock = asyncio.Lock()
            self._send_locks[session_id] = lock
        return lock

    async def connect(self, session_id: str, websocket: WebSocket):
        await websocket.accept()
        self.active_connections[session_id] = websocket
        self._send_locks.setdefault(session_id, asyncio.Lock())
        logger.info(f"WebSocket connected: session={session_id}")

    def disconnect(self, session_id: str, websocket: WebSocket | None = None):
        if websocket is not None and self.active_connections.get(session_id) is not websocket:
            return
        self.active_connections.pop(session_id, None)
        self._send_locks.pop(session_id, None)
        logger.info(f"WebSocket disconnected: session={session_id}")

    async def send_event(self, session_id: str, event):
        """Send a typed event as JSON to the client safely across concurrent tasks."""
        ws = self.active_connections.get(session_id)
        if not ws:
            return
        async with self._get_lock(session_id):
            ws = self.active_connections.get(session_id)
            if ws:
                try:
                    await ws.send_json(event.model_dump(mode="json"))
                except Exception as e:
                    logger.error(f"Failed to send event to {session_id}: {e}")


manager = ConnectionManager()


@router.websocket("/ws/learn/{session_id}")
async def learning_websocket(websocket: WebSocket, session_id: str):
    """
    WebSocket endpoint for real-time learning session streaming.

    Flow:
    1. Connect and validate session exists
    2. Stream the learning plan
    3. For each step, run agents and stream their outputs
    4. Wait for client to advance to next step
    """
    await manager.connect(session_id, websocket)

    try:
        # Get or create session
        memory = _sessions.get(session_id)
        if memory is None:
            from services.session_manager import SessionManager
            memory = await SessionManager().get_session(session_id)
            if memory:
                _sessions[session_id] = memory

        if memory is None:
            await websocket.send_json({
                "event_type": "error",
                "message": f"Session '{session_id}' not found. Create one first via POST /api/learn.",
            })
            await websocket.close()
            return

        synthesizer = SynthesizerAgent()

        # Send the learning plan
        plan_event = synthesizer.create_plan_event(memory)
        await manager.send_event(session_id, plan_event)

        active_step_tasks: set[asyncio.Task] = set()

        def _spawn_step(target_step_index: int) -> None:
            task = asyncio.create_task(
                _process_step(session_id, memory, target_step_index, synthesizer)
            )
            active_step_tasks.add(task)
            task.add_done_callback(active_step_tasks.discard)

        try:
            # Main event loop — wait for client commands
            while True:
                try:
                    raw = await websocket.receive_text()
                    message = json.loads(raw)
                    action = message.get("action", "")

                    if action == "start_step":
                        step_index = message.get("step_index", memory.current_step_index)
                        _spawn_step(step_index)

                    elif action == "next_step":
                        if memory.is_complete:
                            await websocket.send_json({
                                "event_type": "session_complete",
                                "session_id": session_id,
                                "total_xp": memory.xp_earned,
                                "message": "Congratulations! You've completed all steps!",
                            })
                        else:
                            _spawn_step(memory.current_step_index)

                    elif action == "chat":
                        # Handle follow-up student questions
                        student_message = message.get("content", "")
                        if student_message:
                            await _handle_chat(session_id, memory, student_message)

                    else:
                        await websocket.send_json({
                            "event_type": "error",
                            "message": f"Unknown action: '{action}'. Use 'start_step', 'next_step', or 'chat'.",
                        })

                except json.JSONDecodeError:
                    await websocket.send_json({
                        "event_type": "error",
                        "message": "Invalid JSON. Send: {\"action\": \"start_step\", \"step_index\": 0}",
                    })
        finally:
            for t in list(active_step_tasks):
                if not t.done():
                    t.cancel()
            if active_step_tasks:
                await asyncio.gather(*active_step_tasks, return_exceptions=True)

    except WebSocketDisconnect:
        manager.disconnect(session_id, websocket)
    except Exception as e:
        logger.error(f"WebSocket error for session {session_id}: {e}")
        manager.disconnect(session_id, websocket)


async def _process_step(
    session_id: str,
    memory: SharedMemory,
    step_index: int,
    synthesizer: SynthesizerAgent,
):
    """
    Run all agents for a given step and stream their outputs incrementally.

    Execution order (non-blocking independent fan-out):
    1. YouTube Curator + Academic Researcher start concurrently and emit events immediately on completion.
    2. Socratic Tutor streams chunks immediately, followed immediately by its is_final marker & Socratic questions.
    3. Quiz Agent starts as soon as Tutor explanation completes (Tutor -> Quiz dependency preserved) and emits quiz immediately.
    4. Session state is persisted and step_complete is emitted strictly last.
    """
    ws = manager.active_connections.get(session_id)
    if not ws:
        return

    if step_index >= len(memory.steps):
        await ws.send_json({
            "event_type": "error",
            "message": f"Step {step_index} does not exist.",
        })
        return

    async with step_guard.lock_step(session_id, step_index) as acquired:
        if not acquired:
            logger.warning(
                f"Step generation already in progress for session={session_id}, step={step_index}. "
                f"Ignoring duplicate start_step request."
            )
            try:
                await ws.send_json({
                    "event_type": "status",
                    "status": f"Step {step_index + 1} generation is already in progress.",
                })
            except Exception:
                pass
            return

        memory.current_step_index = step_index
        logger.info(f"Processing step {step_index} for session {session_id}")
        step_start_perf = time.perf_counter()
        trace_token = set_trace_id(f"{session_id}:s{step_index}")

        async def _timed_execute(agent, mem, idx, name):
            t0 = time.perf_counter()
            try:
                res = await agent.execute(mem, idx)
                logger.info(f"[{name}] finished in {time.perf_counter() - t0:.2f}s")
                return res
            except asyncio.CancelledError:
                logger.info(f"[{name}] cancelled for session={session_id}, step={idx}")
                raise
            except Exception as e:
                logger.error(f"[{name}] failed in {time.perf_counter() - t0:.2f}s: {e}")
                raise

        step = memory.steps[step_index] if step_index < len(memory.steps) else None
        youtube_task: asyncio.Task | None = None
        academic_task: asyncio.Task | None = None
        quiz_task: asyncio.Task | None = None

        async def _run_and_emit_youtube():
            try:
                if step and not step.videos:
                    from agents.youtube_curator import YouTubeCuratorAgent
                    youtube_agent = YouTubeCuratorAgent()
                    await _timed_execute(youtube_agent, memory, step_index, "YouTubeCuratorAgent")
                for ev in synthesizer.create_youtube_clip_events(memory, step_index):
                    await manager.send_event(session_id, ev)
                record_perf_event(
                    "ws.youtube_delivered",
                    duration_ms=(time.perf_counter() - step_start_perf) * 1000,
                    extra={"clips": len(step.videos) if step else 0},
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(f"[YouTubeCuratorAgent] Non-fatal failure: {exc}")

        async def _run_and_emit_academic():
            try:
                if step and not step.papers:
                    from agents.academic_researcher import AcademicResearcherAgent
                    academic_agent = AcademicResearcherAgent()
                    await _timed_execute(academic_agent, memory, step_index, "AcademicResearcherAgent")
                for ev in synthesizer.create_academic_paper_events(memory, step_index):
                    await manager.send_event(session_id, ev)
                record_perf_event(
                    "ws.academic_delivered",
                    duration_ms=(time.perf_counter() - step_start_perf) * 1000,
                    extra={"papers": len(step.papers) if step else 0},
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(f"[AcademicResearcherAgent] Non-fatal failure: {exc}")

        async def _run_and_emit_quiz():
            try:
                from agents.quiz_agent import QuizAgent
                quiz_agent = QuizAgent()
                await _timed_execute(quiz_agent, memory, step_index, "QuizAgent")
                q_event = synthesizer.create_quiz_event(memory, step_index)
                if q_event:
                    await manager.send_event(session_id, q_event)
                record_perf_event(
                    "ws.quiz_delivered",
                    duration_ms=(time.perf_counter() - step_start_perf) * 1000,
                    extra={"questions": len(step.quiz) if step and step.quiz else 0},
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(f"[QuizAgent] Non-fatal failure: {exc}")

        try:
            # ─── 1. Start independent agents concurrently (deliver immediately when ready) ─
            youtube_task = asyncio.create_task(_run_and_emit_youtube())
            academic_task = asyncio.create_task(_run_and_emit_academic())

            # ─── 2. Stream Socratic Tutor explanation directly to client ────────────────
            tutor_start = time.perf_counter()
            first_chunk_logged = False
            tutor = SocraticTutorAgent()
            try:
                async for chunk in tutor.stream_explanation(memory, step_index):
                    if not first_chunk_logged and chunk:
                        first_chunk_logged = True
                        record_perf_event(
                            "ws.tutor_first_token",
                            duration_ms=(time.perf_counter() - step_start_perf) * 1000,
                        )
                    event = synthesizer.create_explanation_chunk_event(
                        memory, step_index, chunk, is_final=False
                    )
                    await manager.send_event(session_id, event)

                # Send final chunk marker + Socratic questions immediately on tutor completion
                final_event = synthesizer.create_explanation_chunk_event(
                    memory, step_index, "", is_final=True
                )
                await manager.send_event(session_id, final_event)
                logger.info(
                    f"[SocraticTutorAgent] finished streaming in {time.perf_counter() - tutor_start:.2f}s"
                )
                record_perf_event(
                    "ws.tutor_complete",
                    duration_ms=(time.perf_counter() - step_start_perf) * 1000,
                )
            except Exception as e:
                logger.error(f"Tutor streaming failed: {e}")
                error_event = ErrorEvent(
                    session_id=session_id,
                    message=f"Tutor error: {e}",
                    agent="SocraticTutor",
                )
                await manager.send_event(session_id, error_event)
                final_event = synthesizer.create_explanation_chunk_event(
                    memory, step_index, "", is_final=True
                )
                await manager.send_event(session_id, final_event)

            # Emit Socratic questions immediately without waiting for Quiz/YouTube/Academic
            sq_event = synthesizer.create_socratic_questions_event(memory, step_index)
            if sq_event:
                await manager.send_event(session_id, sq_event)

            # ─── 3. Start Quiz Agent (preserves Tutor -> Quiz dependency) ──────────────
            quiz_task = asyncio.create_task(_run_and_emit_quiz())

            # ─── 4. Wait only at final boundary before DB persistence + step_complete ─
            pending_tasks = [
                t for t in (youtube_task, academic_task, quiz_task)
                if t is not None
            ]
            if pending_tasks:
                await asyncio.gather(*pending_tasks, return_exceptions=True)

            # ─── 5. Persist step state BEFORE emitting step_complete ─────────────────
            persist_t0 = time.perf_counter()
            try:
                await SessionManager().update_session(memory)
                record_perf_event(
                    "ws.persist_complete",
                    duration_ms=(time.perf_counter() - persist_t0) * 1000,
                )
            except Exception as e:
                logger.error(f"Failed to persist step {step_index} for session {session_id}: {e}")

            # ─── 6. Step complete ───────────────────────────────────────────────────
            step_complete = synthesizer.create_step_complete_event(memory, step_index)
            await manager.send_event(session_id, step_complete)

            total_time = time.perf_counter() - step_start_perf
            record_perf_event(
                "ws.step_complete",
                duration_ms=total_time * 1000,
                extra={"step_index": step_index},
            )
            logger.info(f"[SynthesizerAgent] Total time taken to render step {step_index}: {total_time:.2f}s")
            logger.info(f"Step {step_index} fully processed for session {session_id}")
        finally:
            # Ensure background tasks cannot leak if _process_step is cancelled/aborted
            for task in (youtube_task, academic_task, quiz_task):
                if task is not None and not task.done():
                    task.cancel()
            await asyncio.gather(
                *[t for t in (youtube_task, academic_task, quiz_task) if t is not None],
                return_exceptions=True,
            )
            reset_trace_id(trace_token)


async def _handle_chat(session_id: str, memory: SharedMemory, question: str):
    """Handle a follow-up question from the student during a step."""
    ws = manager.active_connections.get(session_id)
    if not ws:
        return

    synthesizer = SynthesizerAgent()

    # Boundary check for step_index
    if not memory.steps:
        logger.warning(f"No steps available in session {session_id} for chat.")
        return

    step_index = memory.current_step_index
    if step_index >= len(memory.steps):
        step_index = max(0, len(memory.steps) - 1)
    step = memory.steps[step_index]

    try:
        # ─── Enforce Follow-up Limits ───
        from services.database import get_db_session
        from sqlalchemy.orm import selectinload
        from sqlalchemy import select
        from models.db_models import User, Role
        from app.dependencies import has_privilege
        from app.privileges_config import ET_UNLIMITED_FOLLOW_UPS
        
        is_unlimited = False
        user_roles = []
        if memory.user_id:
            try:
                async with get_db_session() as db:
                    res = await db.execute(
                        select(User).options(selectinload(User.roles).selectinload(Role.privileges))
                        .where(User.id == memory.user_id)
                    )
                    user = res.scalar_one_or_none()
                if user:
                    is_unlimited = has_privilege(user, ET_UNLIMITED_FOLLOW_UPS)
                    user_roles = [r.name for r in user.roles if not r.retired]
            except Exception as e:
                logger.warning(f"Failed to check user privileges for chat: {e}")
            
        from config import get_settings
        settings = get_settings()
        
        limit = settings.free_followup_limit
        if "Pro" in user_roles:
            limit = settings.pro_followup_limit
            
        if not is_unlimited and step.follow_up_count >= limit:
            await ws.send_json({
                "event_type": "error",
                "message": f"Follow-up limit reached for this step. Upgrade for more questions.",
            })
            # Also send final event so client loading spinner stops
            final_event = synthesizer.create_explanation_chunk_event(
                memory, step_index, "", is_final=True
            )
            await manager.send_event(session_id, final_event)
            return
                
        memory.add_conversation_turn("student", question, step_index=step_index)

        tutor = SocraticTutorAgent()
        has_valid_content = False
        interrupted = False

        async for chunk in tutor.stream_followup(question, memory, step_index):
            if "(Follow-up interrupted:" in chunk:
                interrupted = True
            elif chunk.strip():
                has_valid_content = True

            event = synthesizer.create_explanation_chunk_event(
                memory, step_index, chunk, is_final=False
            )
            await manager.send_event(session_id, event)

        if has_valid_content and not interrupted:
            step.follow_up_count += 1

        final_event = synthesizer.create_explanation_chunk_event(
            memory, step_index, "", is_final=True
        )
        await manager.send_event(session_id, final_event)
        
        try:
            await SessionManager().update_session(memory)
        except Exception as e:
            logger.error(f"Failed to persist chat response for session {session_id}: {e}")

    except Exception as e:
        logger.error(f"Chat response failed: {e}")
        error_event = ErrorEvent(
            session_id=session_id,
            message=f"Tutor chat failed: {e}",
            agent="SocraticTutor",
        )
        await manager.send_event(session_id, error_event)
        final_event = synthesizer.create_explanation_chunk_event(
            memory, step_index, "", is_final=True
        )
        await manager.send_event(session_id, final_event)
