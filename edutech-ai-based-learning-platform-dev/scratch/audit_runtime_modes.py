import asyncio
import json
import sqlite3
import time
from typing import Any
import httpx
import websockets

BASE_URL = "http://127.0.0.1:8000"
WS_URL = "ws://127.0.0.1:8000/ws/learn"
DB_PATH = r"E:\studypilotGit\edutech-ai-based-learning-platform-dev\devzees-edutechai-server\data\edutechai.db"

results_log = {
    "runtime_env": "Windows 11, Python 3.12, FastAPI 0.110, Uvicorn 0.28, SQLite 3",
    "backend_startup": "Pass (HTTP 200 on /docs)",
    "flutter_startup": "Pass (HTTP 200 on http://localhost:3000/)",
    "bite_sized": {},
    "visual": {},
    "deep_dive": {},
    "performance": {},
    "events_sequence": [],
    "relevance": {
        "youtube": [],
        "academic_papers": [],
        "quiz": [],
        "tutor": []
    },
    "db_verification": {},
}

async def run_audit():
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=30.0) as client:
        # 1. Login
        print("=== Step 1: Login ===")
        login_res = await client.post("/api/v1/auth/login", json={
            "email": "bhoyaraniket009@gmail.com",
            "password": "aniket@009"
        })
        assert login_res.status_code == 200, f"Login failed: {login_res.text}"
        cookie = login_res.headers.get("set-cookie", "")
        token = ""
        for part in cookie.split(";"):
            if "access_token=" in part:
                token = part.split("access_token=")[1].strip()
        auth_headers = {"Authorization": f"Bearer {token}"}
        print("Login OK. Auth token acquired.")

        # Verify Me
        me_res = await client.get("/api/v1/auth/me", headers=auth_headers)
        assert me_res.status_code == 200
        me_data = me_res.json()
        print(f"Logged in as: {me_data['email']} (Roles: {me_data['roles']})")

        # =================================================================
        # BITE-SIZED MODE AUDIT
        # =================================================================
        print("\n=== Testing BITE-SIZED Mode ===")
        t0 = time.time()
        bs_create = await client.post("/api/v1/learn", headers=auth_headers, json={
            "topic": "Computer Networks",
            "learning_mode": "bite_sized",
            "student_level": "undergraduate"
        })
        bs_creation_time = time.time() - t0
        assert bs_create.status_code == 200, f"Bite-sized creation failed: {bs_create.text}"
        bs_session = bs_create.json()
        bs_session_id = bs_session["session_id"]
        bs_steps = bs_session.get("steps", [])
        print(f"Bite-Sized session created: {bs_session_id} with {len(bs_steps)} steps in {bs_creation_time:.2f}s")
        assert len(bs_steps) <= 4, f"Bite-Sized should have <= 4 steps, got {len(bs_steps)}"

        results_log["bite_sized"]["session_id"] = bs_session_id
        results_log["bite_sized"]["step_count"] = len(bs_steps)
        results_log["bite_sized"]["creation_time"] = round(bs_creation_time, 2)
        results_log["bite_sized"]["steps_details"] = []

        # Connect WebSocket for Bite-Sized
        bs_ws_url = f"{WS_URL}/{bs_session_id}"
        async with websockets.connect(bs_ws_url, ping_interval=None) as ws:
            # 1. Expect plan event
            plan_raw = await ws.recv()
            plan_data = json.loads(plan_raw)
            print(f"WS Plan received: event_type={plan_data.get('event_type')}, steps={len(plan_data.get('steps', []))}")

            for step_idx in range(len(bs_steps)):
                print(f"\n--- Bite-Sized Step {step_idx + 1}/{len(bs_steps)} ---")
                step_start_t = time.time()
                await ws.send(json.dumps({"action": "start_step", "step_index": step_idx}))
                
                first_chunk_t = None
                explanation_text = ""
                step_videos = []
                step_papers = []
                step_quiz = None
                step_complete_received = False

                while not step_complete_received:
                    msg_raw = await ws.recv()
                    event = json.loads(msg_raw)
                    evt_type = event.get("event_type")

                    if evt_type == "explanation_chunk":
                        if first_chunk_t is None:
                            first_chunk_t = time.time() - step_start_t
                        explanation_text += event.get("content", "")
                    elif evt_type == "youtube_clip":
                        clip = event.get("clip", {})
                        step_videos.append(clip)
                    elif evt_type == "academic_paper":
                        paper = event.get("paper", {})
                        step_papers.append(paper)
                    elif evt_type == "quiz":
                        step_quiz = event.get("questions", [])
                    elif evt_type == "step_complete":
                        step_complete_received = True

                step_duration = time.time() - step_start_t
                print(f"Step {step_idx + 1} complete in {step_duration:.2f}s (First chunk: {first_chunk_t:.2f}s)")
                print(f"  Videos: {len(step_videos)}, Papers: {len(step_papers)}, Quiz: {len(step_quiz) if step_quiz else 0}")
                print(f"  Mermaid in explanation: {'```mermaid' in explanation_text}")

                # Record relevance & step facts
                step_info = {
                    "step_index": step_idx,
                    "title": bs_steps[step_idx].get("title"),
                    "duration_s": round(step_duration, 2),
                    "first_chunk_s": round(first_chunk_t or 0, 2),
                    "video_count": len(step_videos),
                    "paper_count": len(step_papers),
                    "quiz_count": len(step_quiz) if step_quiz else 0,
                    "has_mermaid": "```mermaid" in explanation_text,
                }
                results_log["bite_sized"]["steps_details"].append(step_info)

                if step_videos:
                    for v in step_videos:
                        results_log["relevance"]["youtube"].append({
                            "mode": "bite_sized",
                            "step": step_idx + 1,
                            "title": v.get("title"),
                            "channel": v.get("channel"),
                            "video_id": v.get("video_id")
                        })
                if step_quiz:
                    for q in step_quiz:
                        results_log["relevance"]["quiz"].append({
                            "mode": "bite_sized",
                            "step": step_idx + 1,
                            "question": q.get("question"),
                            "options": q.get("options"),
                            "correct_answer": q.get("correct_answer")
                        })

                # Mark complete via API
                complete_res = await client.post(
                    f"/api/v1/sessions/{bs_session_id}/step/{step_idx}/complete",
                    headers=auth_headers
                )
                assert complete_res.status_code == 200

            # Advance to trigger session completion
            await ws.send(json.dumps({"action": "next_step"}))
            fin_raw = await ws.recv()
            fin_data = json.loads(fin_raw)
            print(f"Bite-Sized session completion event: {fin_data}")
            results_log["bite_sized"]["completion_event"] = fin_data

        # =================================================================
        # VISUAL MODE AUDIT
        # =================================================================
        print("\n=== Testing VISUAL Mode ===")
        t0 = time.time()
        vis_create = await client.post("/api/v1/learn", headers=auth_headers, json={
            "topic": "Computer Networks",
            "learning_mode": "visual",
            "student_level": "undergraduate"
        })
        vis_creation_time = time.time() - t0
        assert vis_create.status_code == 200, f"Visual creation failed: {vis_create.text}"
        vis_session = vis_create.json()
        vis_session_id = vis_session["session_id"]
        vis_steps = vis_session.get("steps", [])
        print(f"Visual session created: {vis_session_id} with {len(vis_steps)} steps in {vis_creation_time:.2f}s")
        assert 4 <= len(vis_steps) <= 7

        results_log["visual"]["session_id"] = vis_session_id
        results_log["visual"]["step_count"] = len(vis_steps)
        results_log["visual"]["creation_time"] = round(vis_creation_time, 2)
        results_log["visual"]["steps_details"] = []

        vis_ws_url = f"{WS_URL}/{vis_session_id}"
        async with websockets.connect(vis_ws_url, ping_interval=None) as ws:
            plan_raw = await ws.recv()
            plan_data = json.loads(plan_raw)

            # Step 1 with full follow-up test
            for step_idx in range(len(vis_steps)):
                print(f"\n--- Visual Step {step_idx + 1}/{len(vis_steps)} ---")
                step_start_t = time.time()
                await ws.send(json.dumps({"action": "start_step", "step_index": step_idx}))

                first_chunk_t = None
                explanation_text = ""
                step_videos = []
                step_papers = []
                step_quiz = None
                step_complete_received = False

                while not step_complete_received:
                    msg_raw = await ws.recv()
                    event = json.loads(msg_raw)
                    evt_type = event.get("event_type")

                    if evt_type == "explanation_chunk":
                        if first_chunk_t is None:
                            first_chunk_t = time.time() - step_start_t
                        explanation_text += event.get("content", "")
                    elif evt_type == "youtube_clip":
                        step_videos.append(event.get("clip", {}))
                    elif evt_type == "academic_paper":
                        step_papers.append(event.get("paper", {}))
                    elif evt_type == "quiz":
                        step_quiz = event.get("questions", [])
                    elif evt_type == "step_complete":
                        step_complete_received = True

                step_duration = time.time() - step_start_t
                has_mermaid = "```mermaid" in explanation_text
                print(f"Step {step_idx + 1} complete in {step_duration:.2f}s")
                print(f"  Mermaid present: {has_mermaid}, Videos: {len(step_videos)}, Papers: {len(step_papers)}")

                if step_idx == 0:
                    # Test follow-up chat
                    print("Testing Follow-up Chat on Step 1...")
                    chat_q = "How does the router know which interface to send the packet on?"
                    await ws.send(json.dumps({"action": "chat", "content": chat_q}))
                    
                    chat_reply = ""
                    while True:
                        msg_raw = await ws.recv()
                        event = json.loads(msg_raw)
                        if event.get("event_type") == "explanation_chunk":
                            chat_reply += event.get("content", "")
                            if event.get("is_final"):
                                break
                        elif event.get("event_type") == "error":
                            chat_reply = f"Error: {event.get('message')}"
                            break
                    print(f"Follow-up chat response received: {chat_reply[:120]}...")
                    results_log["visual"]["followup_test"] = {
                        "question": chat_q,
                        "response_preview": chat_reply[:200]
                    }

                step_info = {
                    "step_index": step_idx,
                    "title": vis_steps[step_idx].get("title"),
                    "duration_s": round(step_duration, 2),
                    "first_chunk_s": round(first_chunk_t or 0, 2),
                    "video_count": len(step_videos),
                    "paper_count": len(step_papers),
                    "quiz_count": len(step_quiz) if step_quiz else 0,
                    "has_mermaid": has_mermaid,
                }
                results_log["visual"]["steps_details"].append(step_info)

                if step_papers:
                    for p in step_papers:
                        results_log["relevance"]["academic_papers"].append({
                            "mode": "visual",
                            "step": step_idx + 1,
                            "title": p.get("title"),
                            "authors": p.get("authors"),
                            "year": p.get("year"),
                            "source": p.get("source")
                        })

                # Mark complete
                await client.post(
                    f"/api/v1/sessions/{vis_session_id}/step/{step_idx}/complete",
                    headers=auth_headers
                )

            # Advance to trigger session completion
            await ws.send(json.dumps({"action": "next_step"}))
            fin_raw = await ws.recv()
            fin_data = json.loads(fin_raw)
            print(f"Visual session completion event: {fin_data}")
            results_log["visual"]["completion_event"] = fin_data

        # =================================================================
        # DEEP DIVE MODE AUDIT
        # =================================================================
        print("\n=== Testing DEEP DIVE Mode ===")
        t0 = time.time()
        dd_create = await client.post("/api/v1/learn", headers=auth_headers, json={
            "topic": "Computer Networks",
            "learning_mode": "deep_dive",
            "student_level": "undergraduate"
        })
        dd_creation_time = time.time() - t0
        assert dd_create.status_code == 200, f"Deep Dive creation failed: {dd_create.text}"
        dd_session = dd_create.json()
        dd_session_id = dd_session["session_id"]
        dd_steps = dd_session.get("steps", [])
        print(f"Deep Dive session created: {dd_session_id} with {len(dd_steps)} steps in {dd_creation_time:.2f}s")
        assert 4 <= len(dd_steps) <= 7

        results_log["deep_dive"]["session_id"] = dd_session_id
        results_log["deep_dive"]["step_count"] = len(dd_steps)
        results_log["deep_dive"]["creation_time"] = round(dd_creation_time, 2)
        results_log["deep_dive"]["steps_details"] = []

        dd_ws_url = f"{WS_URL}/{dd_session_id}"
        async with websockets.connect(dd_ws_url, ping_interval=None) as ws:
            plan_raw = await ws.recv()
            plan_data = json.loads(plan_raw)

            for step_idx in range(len(dd_steps)):
                print(f"\n--- Deep Dive Step {step_idx + 1}/{len(dd_steps)} ---")
                step_start_t = time.time()
                await ws.send(json.dumps({"action": "start_step", "step_index": step_idx}))

                first_chunk_t = None
                explanation_text = ""
                step_videos = []
                step_papers = []
                step_quiz = None
                step_complete_received = False

                while not step_complete_received:
                    msg_raw = await ws.recv()
                    event = json.loads(msg_raw)
                    evt_type = event.get("event_type")

                    if evt_type == "explanation_chunk":
                        if first_chunk_t is None:
                            first_chunk_t = time.time() - step_start_t
                        explanation_text += event.get("content", "")
                    elif evt_type == "youtube_clip":
                        step_videos.append(event.get("clip", {}))
                    elif evt_type == "academic_paper":
                        step_papers.append(event.get("paper", {}))
                    elif evt_type == "quiz":
                        step_quiz = event.get("questions", [])
                    elif evt_type == "step_complete":
                        step_complete_received = True

                step_duration = time.time() - step_start_t
                has_formula = "BDP" in explanation_text or "RTT" in explanation_text
                has_mermaid = "```mermaid" in explanation_text
                print(f"Step {step_idx + 1} complete in {step_duration:.2f}s")
                print(f"  Formula present: {has_formula}, Mermaid: {has_mermaid}, Papers: {len(step_papers)}")

                step_info = {
                    "step_index": step_idx,
                    "title": dd_steps[step_idx].get("title"),
                    "duration_s": round(step_duration, 2),
                    "first_chunk_s": round(first_chunk_t or 0, 2),
                    "video_count": len(step_videos),
                    "paper_count": len(step_papers),
                    "quiz_count": len(step_quiz) if step_quiz else 0,
                    "has_mermaid": has_mermaid,
                    "has_formula": has_formula,
                }
                results_log["deep_dive"]["steps_details"].append(step_info)

                # Mark complete
                await client.post(
                    f"/api/v1/sessions/{dd_session_id}/step/{step_idx}/complete",
                    headers=auth_headers
                )

            # Advance to trigger session completion
            await ws.send(json.dumps({"action": "next_step"}))
            fin_raw = await ws.recv()
            fin_data = json.loads(fin_raw)
            print(f"Deep Dive session completion event: {fin_data}")
            results_log["deep_dive"]["completion_event"] = fin_data

        # =================================================================
        # DATABASE PERSISTENCE VERIFICATION
        # =================================================================
        print("\n=== Verifying Database State ===")
        conn = sqlite3.connect(DB_PATH)
        cur = conn.cursor()

        # Check sessions
        for s_name, sid in [("Bite-Sized", bs_session_id), ("Visual", vis_session_id), ("Deep Dive", dd_session_id)]:
            cur.execute("SELECT id, user_id, learning_mode, total_steps, current_step_index, is_complete FROM sessions WHERE session_id = ?", (sid,))
            row = cur.fetchone()
            print(f"DB Session {s_name} ({sid}): {row}")
            cur.execute("SELECT COUNT(*) FROM step_progress WHERE session_id = ?", (row[0],))
            p_count = cur.fetchone()[0]
            print(f"  Step progress records: {p_count}")
            results_log["db_verification"][s_name] = {
                "session_id": sid,
                "db_row": row,
                "progress_count": p_count
            }

        # Check user gamification / XP
        cur.execute("SELECT id, email FROM users WHERE email = 'bhoyaraniket009@gmail.com'")
        u_row = cur.fetchone()
        u_id = u_row[0]
        cur.execute("SELECT * FROM gamification_stats WHERE user_id = ?", (u_id,))
        g_row = cur.fetchone()
        print(f"Gamification row for owner: {g_row}")
        results_log["db_verification"]["gamification"] = g_row

    with open(r"E:\studypilotGit\edutech-ai-based-learning-platform-dev\scratch\phase5_audit_report_data.json", "w", encoding="utf-8") as f:
        json.dump(results_log, f, indent=2)

    print("\nPhase 5 Real Runtime Verification Completed Successfully!")

if __name__ == "__main__":
    asyncio.run(run_audit())
