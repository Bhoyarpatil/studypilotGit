import asyncio
import json
import websockets
import httpx

async def test_bite_sized():
    # Login
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8000") as client:
        login_res = await client.post("/api/v1/auth/login", json={"email": "bhoyaraniket009@gmail.com", "password": "SecurePassword123!"})
        print("Login cookies:", dict(login_res.cookies))
        token = login_res.cookies.get("access_token")
        headers = {"Authorization": f"Bearer {token}"} if token else {}

        # Start journey
        req = {"topic": "Computer Networks", "learning_mode": "bite_sized", "student_level": "beginner"}
        start_res = await client.post("/api/v1/learn", json=req, headers=headers, cookies=login_res.cookies)
        print("Start res:", start_res.status_code, start_res.text)
        session_data = start_res.json()
        session_id = session_data["session_id"]
        print("Created session:", session_id, "mode:", session_data["learning_mode"], "steps:", len(session_data["steps"]))
        for i, s in enumerate(session_data["steps"]):
            print(f"Initial step {i}: {s['title']}, videos={len(s.get('videos') or [])}")

    # Connect WS
    ws_url = f"ws://127.0.0.1:8000/ws/learn/{session_id}?token={token}"
    async with websockets.connect(ws_url) as ws:
        await ws.send(json.dumps({"action": "start_step", "step_index": 0}))
        print("Sent start_step for step 0")

        events_received = []
        while True:
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=30.0)
                evt = json.loads(msg)
                etype = evt.get("event_type")
                print("WS Event:", etype)
                if etype == "youtube_clip":
                    print("-> YOUTUBE CLIP RECEIVED:", evt.get("clip"))
                elif etype == "step_complete":
                    print("-> STEP COMPLETE!")
                    break
                elif etype == "error":
                    print("-> ERROR:", evt)
                    break
            except asyncio.TimeoutError:
                print("WS Timeout waiting for events!")
                break

    # Check session state via API after step complete
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8000") as client:
        get_res = await client.get(f"/api/v1/sessions/{session_id}", headers=headers, cookies=login_res.cookies)
        after_data = get_res.json()
        step0 = after_data["steps"][0]
        print("Post-step0 API data: videos count =", len(step0.get("videos") or []))
        if step0.get("videos"):
            print("Post-step0 video:", step0["videos"][0])

if __name__ == "__main__":
    asyncio.run(test_bite_sized())
