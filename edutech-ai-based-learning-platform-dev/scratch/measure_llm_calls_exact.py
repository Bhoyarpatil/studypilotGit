import asyncio
import datetime
import json
import os
import sys
import traceback

sys.path.insert(0, os.path.abspath("."))

from config import get_settings
from services.llm_client import get_llm_client, LLMClient
from services.database import init_db, get_db_session
from services.auth_service import AuthService
from models.db_models import User
from app.main import create_app
from httpx import ASGITransport, AsyncClient
import httpx
from sqlalchemy import select

captured_requests = []

def install_http_spy(llm_client: LLMClient):
    original_send = llm_client._http_client.send

    async def spied_send(request: httpx.Request, **kwargs):
        call_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        url = str(request.url)
        method = request.method
        
        payload_data = {}
        try:
            content = request.content
            if content:
                payload_data = json.loads(content.decode("utf-8"))
        except Exception:
            pass

        model_requested = payload_data.get("model", "unknown")
        messages_count = len(payload_data.get("messages", []))
        is_stream = payload_data.get("stream", False)
        resp_format = payload_data.get("response_format")

        stack = traceback.format_stack()
        caller_name = "unknown"
        for frame in reversed(stack):
            if "orchestrator.py" in frame:
                caller_name = "orchestrator"
                break
            elif "socratic_tutor.py" in frame:
                if "stream_explanation" in frame:
                    caller_name = "tutor_stream_explanation"
                elif "stream_followup" in frame:
                    caller_name = "tutor_stream_followup"
                elif "answer_followup" in frame:
                    caller_name = "tutor_answer_followup"
                else:
                    caller_name = "socratic_tutor"
                break
            elif "quiz_agent.py" in frame:
                caller_name = "quiz_agent"
                break
            elif "websocket.py" in frame:
                caller_name = "websocket"
                break

        attempt_entry = {
            "timestamp": call_time,
            "url": url,
            "method": method,
            "caller": caller_name,
            "model": model_requested,
            "stream": is_stream,
            "response_format": resp_format,
            "messages_count": messages_count,
            "status_code": None,
            "error": None,
        }

        try:
            response = await original_send(request, **kwargs)
            attempt_entry["status_code"] = response.status_code
            captured_requests.append(attempt_entry)
            print(f"[{call_time}] HTTP {method} -> Status: {response.status_code} | Caller: {caller_name} | Model: {model_requested} | Stream: {is_stream} | RespFormat: {resp_format}")
            return response
        except Exception as exc:
            attempt_entry["error"] = str(exc)
            captured_requests.append(attempt_entry)
            print(f"[{call_time}] HTTP {method} -> EXCEPTION: {exc} | Caller: {caller_name}")
            raise

    llm_client._http_client.send = spied_send

async def run_audit():
    print("============================================================")
    print("CONTROLLED STEP-BY-STEP MEASUREMENT")
    print("============================================================")
    settings = get_settings()
    llm_client = get_llm_client()
    install_http_spy(llm_client)

    await init_db()
    app = create_app()

    async with get_db_session() as db:
        res = await db.execute(select(User).where(User.email == 'bhoyaraniket009@gmail.com'))
        user = res.scalar_one_or_none()
        user_id = user.id

    token = AuthService.create_access_token({"sub": user_id, "email": user.email})
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        # 1. Journey Creation
        print("\n--- 1. Testing POST /api/v1/learn ---")
        start_count = len(captured_requests)
        r = await client.post(
            "/api/v1/learn",
            headers=headers,
            json={
                "topic": "Computer Networks",
                "learning_mode": "bite_sized",
                "student_level": "undergraduate",
            }
        )
        print(f"Result Status: {r.status_code}")
        session_id = r.json().get("session_id")
        created_steps = r.json().get("steps", [])
        print(f"Session: {session_id}, Steps returned: {len(created_steps)}")
        print(f"HTTP calls during Journey creation: {len(captured_requests) - start_count}")

        # 2. Step 1 Generation (Tutor + Quiz)
        print("\n--- 2. Testing Step 1 Socratic Tutor stream_explanation ---")
        from models.shared_memory import SharedMemory
        from models.schemas import MilestoneStep, StepStatus, LearningMode
        from agents.socratic_tutor import SocraticTutorAgent
        from agents.quiz_agent import QuizAgent

        mem = SharedMemory(
            session_id=session_id,
            user_id=user_id,
            topic="Computer Networks",
            learning_mode=LearningMode.BITE_SIZED,
            student_level="undergraduate",
            steps=[
                MilestoneStep(index=0, title="Network Models", description="OSI and TCP/IP"),
                MilestoneStep(index=1, title="Physical & Data Link", description="Frames and Bits"),
            ]
        )

        tutor = SocraticTutorAgent()
        tutor_start_count = len(captured_requests)
        try:
            chunks = []
            async for chunk in tutor.stream_explanation(mem, 0):
                chunks.append(chunk)
            print(f"Tutor stream finished, total chunks: {len(chunks)}")
        except Exception as e:
            print(f"Tutor stream failed: {e}")
        print(f"HTTP calls during Step 1 Tutor stream: {len(captured_requests) - tutor_start_count}")

        print("\n--- 3. Testing Step 1 Quiz Agent ---")
        quiz_agent = QuizAgent()
        quiz_start_count = len(captured_requests)
        try:
            await quiz_agent.execute(mem, 0)
            print(f"Quiz execution finished, questions: {len(mem.steps[0].quiz or [])}")
        except Exception as e:
            print(f"Quiz execution failed: {e}")
        print(f"HTTP calls during Step 1 Quiz: {len(captured_requests) - quiz_start_count}")

        print("\n--- 4. Testing Step 2 Socratic Tutor stream_explanation ---")
        tutor2_start_count = len(captured_requests)
        try:
            chunks2 = []
            async for chunk in tutor.stream_explanation(mem, 1):
                chunks2.append(chunk)
            print(f"Tutor stream finished, total chunks: {len(chunks2)}")
        except Exception as e:
            print(f"Tutor stream failed: {e}")
        print(f"HTTP calls during Step 2 Tutor stream: {len(captured_requests) - tutor2_start_count}")

        print("\n--- 5. Testing Step 2 Quiz Agent ---")
        quiz2_start_count = len(captured_requests)
        try:
            await quiz_agent.execute(mem, 1)
            print(f"Quiz execution finished, questions: {len(mem.steps[1].quiz or [])}")
        except Exception as e:
            print(f"Quiz execution failed: {e}")
        print(f"HTTP calls during Step 2 Quiz: {len(captured_requests) - quiz2_start_count}")

    print("\n============================================================")
    print("DETAILED HTTP ATTEMPTS SUMMARY")
    print("============================================================")
    print(f"TOTAL HTTP ATTEMPTS: {len(captured_requests)}")
    for i, c in enumerate(captured_requests):
        print(f"[{i+1}] {c['timestamp']} | Caller: {c['caller']} | Model: {c['model']} | Stream: {c['stream']} | Status: {c['status_code']}")

    # Save to scratch/controlled_measurement_ledger.json
    out_file = os.path.join(os.path.dirname(__file__), "controlled_measurement_ledger.json")
    with open(out_file, "w") as f:
        json.dump(captured_requests, f, indent=2)
    print(f"\nLedger written to: {out_file}")

if __name__ == "__main__":
    asyncio.run(run_audit())
