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
            "retry_delay_header": None,
        }

        try:
            response = await original_send(request, **kwargs)
            attempt_entry["status_code"] = response.status_code
            headers = dict(response.headers)
            attempt_entry["retry_delay_header"] = headers.get("retry-after")
            captured_requests.append(attempt_entry)
            print(f"[{call_time}] HTTP {method} -> Status: {response.status_code} | Caller: {caller_name} | Model: {model_requested} | Stream: {is_stream} | RespFormat: {resp_format}")
            return response
        except Exception as exc:
            attempt_entry["error"] = str(exc)
            captured_requests.append(attempt_entry)
            print(f"[{call_time}] HTTP {method} -> EXCEPTION: {exc} | Caller: {caller_name}")
            raise

    llm_client._http_client.send = spied_send

async def run_controlled_audit():
    print("============================================================")
    print("STARTING CONTROLLED MEASUREMENT AUDIT WITH LIVE WEBSOCKET")
    print("============================================================")
    
    settings = get_settings()
    print(f"Provider: {settings.llm_provider}")
    print(f"Orchestrator Model: {settings.orchestrator_model}")
    print(f"Socratic Model: {settings.socratic_tutor_model}")
    print(f"Quiz Model: {settings.quiz_agent_model}")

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
        # ── Step 1: Start new journey ──────────────────────────────
        print("\n--- ACTION 1: Start New Learning Journey (Bite-Sized, Undergraduate, Computer Networks) ---")
        req_start_idx = len(captured_requests)
        
        response = await client.post(
            "/api/v1/learn",
            headers=headers,
            json={
                "topic": "Computer Networks",
                "learning_mode": "bite_sized",
                "student_level": "undergraduate",
            }
        )
        print(f"POST /api/v1/learn HTTP Status: {response.status_code}")
        session_data = response.json()
        session_id = session_data["session_id"]
        print(f"Session ID: {session_id}")
        print(f"Steps created by Orchestrator: {len(session_data['steps'])}")
        journey_requests = captured_requests[req_start_idx:]
        print(f"HTTP attempts during Journey Creation: {len(journey_requests)}")

        # ── Step 2 & 3: WebSocket Connection & Step 1 and Step 2 Generation ──
        # Connect via WebSocket and process Step 1 (Index 0) and Step 2 (Index 1)
        # Using WebSocket client inside test environment
        from app.routers.websocket import manager, _process_step, _sessions
        from agents.synthesizer import SynthesizerAgent
        from services.session_manager import SessionManager

        # Create a mock WebSocket that receives JSON events and registers in manager
        class MockWebSocket:
            def __init__(self, sid):
                self.sid = sid
                self.events_received = []
            async def send_json(self, data):
                self.events_received.append(data)
                # print summary of event
                etype = data.get("event_type", "unknown")
                if etype == "step_complete":
                    print(f"    [WS Event] step_complete (Step {data.get('step_index')})")
                elif etype == "quiz":
                    print(f"    [WS Event] quiz generated with {len(data.get('quiz', []))} questions")
            async def send_text(self, text):
                pass
            async def close(self):
                pass

        mock_ws = MockWebSocket(session_id)
        manager.active_connections[session_id] = mock_ws

        sm = SessionManager()
        memory = await sm.get_session(session_id)
        assert memory is not None, "Memory not loaded"
        _sessions[session_id] = memory
        synthesizer = SynthesizerAgent()

        print("\n--- ACTION 2: Generate Step 1 (Index 0) ---")
        req_step1_idx = len(captured_requests)
        await _process_step(session_id, memory, 0, synthesizer)
        step1_requests = captured_requests[req_step1_idx:]
        print(f"HTTP attempts during Step 1 Generation: {len(step1_requests)}")

        print("\n--- ACTION 3: Generate Step 2 (Index 1) ---")
        # Mark Step 1 complete
        await client.post(f"/api/v1/sessions/{session_id}/step/0/complete", headers=headers)
        req_step2_idx = len(captured_requests)
        await _process_step(session_id, memory, 1, synthesizer)
        step2_requests = captured_requests[req_step2_idx:]
        print(f"HTTP attempts during Step 2 Generation: {len(step2_requests)}")

        # Clean up mock connection
        manager.disconnect(session_id)

        # ── Final Ledger Output ────────────────────────────────────
        print("\n============================================================")
        print("EXACT CAPTURED HTTP ATTEMPTS LEDGER")
        print("============================================================")
        print(f"TOTAL HTTP ATTEMPTS CAPTURED: {len(captured_requests)}")
        for idx, entry in enumerate(captured_requests):
            print(f"Attempt #{idx+1} | Time: {entry['timestamp']} | Caller: {entry['caller']} | Model: {entry['model']} | Stream: {entry['stream']} | Status: {entry['status_code']}")

    ledger_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "controlled_measurement_ledger.json"))
    with open(ledger_path, "w") as f:
        json.dump(captured_requests, f, indent=2)
    print(f"\nLedger saved to {ledger_path}")

if __name__ == "__main__":
    asyncio.run(run_controlled_audit())
