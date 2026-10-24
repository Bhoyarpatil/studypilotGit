import asyncio
import json
import sqlite3
import time
import httpx
import websockets

BACKEND_BASE = "http://127.0.0.1:8000"
WS_BASE = "ws://127.0.0.1:8000"
DB_PATH = "devzees-edutechai-server/data/edutechai.db"

OWNER_EMAIL = "bhoyaraniket009@gmail.com"
OWNER_PASS = "aniket@009"

async def run_step(ws, step_idx, mode, is_first=False):
    print(f"       [Step {step_idx+1}] Sending start_step...", flush=True)
    await ws.send(json.dumps({"action": "start_step", "step_index": step_idx}))

    step_events = []
    received_papers = []
    received_clips = []
    has_mermaid = False

    while True:
        try:
            msg = await asyncio.wait_for(ws.recv(), timeout=20.0)
        except asyncio.TimeoutError:
            print(f"       [Step {step_idx+1}] Timeout waiting for events!", flush=True)
            break

        event = json.loads(msg)
        etype = event.get("event_type")
        step_events.append(etype)

        if etype == "explanation_chunk":
            content = event.get("content", "")
            if "graph TD" in content or "graph LR" in content or "flowchart" in content:
                has_mermaid = True
        elif etype == "academic_paper":
            received_papers.append(event)
        elif etype == "youtube_clip":
            received_clips.append(event)
        elif etype == "step_complete":
            break

    print(f"       [Step {step_idx+1}] Done. Clips: {len(received_clips)} | Papers: {len(received_papers)} | Mermaid: {has_mermaid}", flush=True)

    # Follow-up chat test on Step 1 of Visual or Deep Dive
    if is_first and mode in ["visual", "deep_dive"]:
        print(f"       [Step {step_idx+1}] Testing follow-up chat...", flush=True)
        await ws.send(json.dumps({"action": "chat", "content": "Explain packets simply"}))
        chat_tokens = []
        while True:
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=15.0)
            except asyncio.TimeoutError:
                break
            event = json.loads(msg)
            if event.get("event_type") == "explanation_chunk":
                chat_tokens.append(event.get("content", ""))
                if event.get("is_final"):
                    break
        print(f"       [Step {step_idx+1}] Follow-up chat received ({len(chat_tokens)} chunks streamed)", flush=True)

    return {
        "clips": received_clips,
        "papers": received_papers,
        "mermaid": has_mermaid,
        "events": step_events
    }

async def run_mode_test(client, headers, mode_name, topic="Computer Networks"):
    print(f"\n==================================================", flush=True)
    print(f"TESTING MODE: {mode_name.upper()} ('{topic}')", flush=True)
    print(f"==================================================", flush=True)
    t0 = time.time()

    create_resp = await client.post("/api/v1/learn", json={
        "topic": topic,
        "learning_mode": mode_name,
        "student_level": "undergraduate"
    }, headers=headers)
    assert create_resp.status_code == 200, f"Create failed: {create_resp.text}"
    session_data = create_resp.json()
    session_id = session_data["session_id"]
    print(f"Session Created: {session_id}", flush=True)

    ws_url = f"{WS_BASE}/ws/learn/{session_id}"
    async with websockets.connect(ws_url) as ws:
        # Receive plan
        init_msg = await asyncio.wait_for(ws.recv(), timeout=10.0)
        plan_data = json.loads(init_msg)
        assert plan_data["event_type"] == "plan"
        steps = plan_data.get("steps", [])
        step_count = len(steps)
        print(f"Plan generated with {step_count} steps", flush=True)

        if mode_name == "bite_sized":
            assert step_count <= 4, f"Bite-Sized steps {step_count} > 4"
        else:
            assert 4 <= step_count <= 7, f"{mode_name} steps {step_count} not in [4, 7]"

        for idx in range(step_count):
            print(f"--- Starting Step {idx+1}/{step_count}: '{steps[idx]['title']}' ---", flush=True)
            res = await run_step(ws, idx, mode_name, is_first=(idx == 0))

            # Policy checks
            if mode_name == "bite_sized":
                assert len(res["clips"]) == 1, f"Expected 1 clip in bite_sized, got {len(res['clips'])}"
                assert len(res["papers"]) == 0, f"Expected 0 papers in bite_sized, got {len(res['papers'])}"
            elif mode_name == "visual":
                assert len(res["papers"]) <= 3, f"Visual papers {len(res['papers'])} > 3"
                for p in res["papers"]:
                    assert p.get("title") != "Computer Networks As Social Networks", f"Sociology leak: {p.get('title')}"
            elif mode_name == "deep_dive":
                assert len(res["papers"]) <= 4, f"Deep Dive papers {len(res['papers'])} > 4"
                for p in res["papers"]:
                    assert p.get("title") != "Computer Networks As Social Networks", f"Sociology leak: {p.get('title')}"

            # Complete step via REST
            comp_resp = await client.post(f"/api/v1/sessions/{session_id}/step/{idx}/complete", headers=headers)
            assert comp_resp.status_code == 200, f"Complete step {idx} failed: {comp_resp.text}"
            comp_data = comp_resp.json()
            print(f"       [Step {idx+1}] Completed via API. XP awarded: {comp_data.get('xp_earned')}, Total XP: {comp_data.get('total_xp')}", flush=True)

        # After all steps completed, send next_step to trigger session_complete event
        print("Sending next_step to finalize session...", flush=True)
        await ws.send(json.dumps({"action": "next_step"}))
        final_msg = await asyncio.wait_for(ws.recv(), timeout=10.0)
        final_event = json.loads(final_msg)
        print(f"Session Complete Event: {final_event}", flush=True)
        assert final_event.get("event_type") == "session_complete"

    elapsed = time.time() - t0
    print(f"Mode {mode_name} PASSED in {elapsed:.2f}s", flush=True)
    return session_id, step_count

async def main():
    print("STARTING FULL PHASE 7 RUNTIME SUITE", flush=True)
    async with httpx.AsyncClient(base_url=BACKEND_BASE, timeout=30.0) as client:
        # Login
        login_resp = await client.post("/api/v1/auth/login", json={"email": OWNER_EMAIL, "password": OWNER_PASS})
        assert login_resp.status_code == 200, f"Login failed: {login_resp.status_code}"
        token = login_resp.cookies.get("access_token")
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        print("Logged in successfully as Owner", flush=True)

        # 1. Bite-Sized
        bs_id, bs_steps = await run_mode_test(client, headers, "bite_sized")

        # 2. Visual
        vis_id, vis_steps = await run_mode_test(client, headers, "visual")

        # 3. Deep Dive
        dd_id, dd_steps = await run_mode_test(client, headers, "deep_dive")

        # 4. Verify Phase 2 Concurrency Guard explicitly with two concurrent connections
        print("\n==================================================", flush=True)
        print("TESTING PHASE 2 CONCURRENCY GUARD EXPLICITLY", flush=True)
        print("==================================================", flush=True)
        cg_create = await client.post("/api/v1/learn", json={
            "topic": "Computer Networks",
            "learning_mode": "bite_sized",
            "student_level": "undergraduate"
        }, headers=headers)
        cg_id = cg_create.json()["session_id"]
        
        guard_triggered = False

        async def conn1_task():
            async with websockets.connect(f"{WS_BASE}/ws/learn/{cg_id}") as ws1:
                await ws1.recv() # plan
                await ws1.send(json.dumps({"action": "start_step", "step_index": 0}))
                await asyncio.sleep(2.5)

        async def conn2_task():
            await asyncio.sleep(0.2) # wait for conn1 to begin generating
            nonlocal guard_triggered
            async with websockets.connect(f"{WS_BASE}/ws/learn/{cg_id}") as ws2:
                await ws2.recv() # plan
                await ws2.send(json.dumps({"action": "start_step", "step_index": 0}))
                for _ in range(5):
                    try:
                        m = await asyncio.wait_for(ws2.recv(), timeout=3.0)
                        ev = json.loads(m)
                        if ev.get("event_type") == "status" and "already in progress" in ev.get("status", ""):
                            guard_triggered = True
                            break
                    except asyncio.TimeoutError:
                        break

        await asyncio.gather(conn1_task(), conn2_task())
        assert guard_triggered, "Concurrency guard was not triggered for duplicate start_step!"
        print(f"Concurrency Guard Verified: successfully intercepted duplicate request!", flush=True)

        # 5. Database Verification
        print("\n==================================================", flush=True)
        print("VERIFYING DATABASE PERSISTENCE", flush=True)
        print("==================================================", flush=True)
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        for sid, mode, count in [(bs_id, "bite_sized", bs_steps), (vis_id, "visual", vis_steps), (dd_id, "deep_dive", dd_steps)]:
            cursor.execute("SELECT session_id, learning_mode, total_steps, current_step_index, is_complete FROM sessions WHERE session_id=?", (sid,))
            row = cursor.fetchone()
            assert row is not None
            assert row[1] == mode
            assert row[4] == 1, f"Session {sid} not marked complete!"
            cursor.execute("SELECT COUNT(*) FROM step_progress WHERE session_id=? AND status='complete'", (sid,))
            done = cursor.fetchone()[0]
            assert done == count, f"Session {sid} has {done}/{count} completed steps"
            cursor.execute("SELECT xp_earned, level, level_title FROM gamification WHERE session_id=?", (sid,))
            g = cursor.fetchone()
            assert g is not None and g[0] > 0
            print(f"DB Verified: {mode} ({sid}) -> {done}/{count} steps complete, XP: {g[0]}, Level: {g[2]}", flush=True)
        conn.close()

    print("\n>>> ALL PHASE 7 RUNTIME SUITE TESTS PASSED 100% <<<", flush=True)

if __name__ == "__main__":
    asyncio.run(main())
