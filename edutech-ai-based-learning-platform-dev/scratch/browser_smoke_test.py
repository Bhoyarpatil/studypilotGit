import asyncio
import json
import base64
import httpx
import websockets

BACKEND_BASE = "http://127.0.0.1:8000"

async def get_active_page_ws():
    async with httpx.AsyncClient() as client:
        targets = (await client.get("http://127.0.0.1:9222/json")).json()
        for t in targets:
            if t.get("type") == "page" and "localhost:3000" in t.get("url", ""):
                return t["webSocketDebuggerUrl"], t["url"]
        for t in targets:
            if t.get("type") == "page":
                return t["webSocketDebuggerUrl"], t["url"]
    return None, None

async def main():
    print("1. Authenticating via backend REST...", flush=True)
    async with httpx.AsyncClient(base_url=BACKEND_BASE) as client:
        login_res = await client.post("/api/v1/auth/login", json={
            "email": "bhoyaraniket009@gmail.com",
            "password": "aniket@009"
        })
        cookie = login_res.cookies.get("access_token")
        user_info = (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {cookie}"})).json()
        print(f"   Logged in as {user_info['email']} (ID: {user_info['id']})", flush=True)

    ws_url, page_url = await get_active_page_ws()
    print(f"2. Connecting to Chrome DevTools CDP...", flush=True)

    async with websockets.connect(ws_url) as ws:
        msg_id = 1

        async def send_cmd(method, params=None):
            nonlocal msg_id
            mid = msg_id
            msg_id += 1
            await ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
            while True:
                raw = await ws.recv()
                data = json.loads(raw)
                if data.get("id") == mid:
                    return data.get("result", {})

        await send_cmd("Runtime.enable")
        await send_cmd("Page.enable")

        # Set localStorage session
        setup_script = f"""
        localStorage.setItem('access_token', '{cookie}');
        localStorage.setItem('user', JSON.stringify({json.dumps(user_info)}));
        document.cookie = 'access_token={cookie}; path=/';
        window.location.hash = '#/learning';
        """
        await send_cmd("Runtime.evaluate", {"expression": setup_script})
        print("3. Navigated to #/learning in browser. Waiting for UI paint...", flush=True)
        await asyncio.sleep(4.0)

        # Diagnostics check
        diag = await send_cmd("Runtime.evaluate", {
            "expression": """
            (() => {
                return JSON.stringify({
                    hash: window.location.hash,
                    title: document.title,
                    hasFlutter: typeof window._flutter !== 'undefined',
                    bodyChildNodes: document.body.childNodes.length
                });
            })()
            """
        })
        print("4. Page State:", diag.get("result", {}).get("value"), flush=True)

        # Capture live screenshot
        shot = await send_cmd("Page.captureScreenshot")
        if "data" in shot:
            with open("scratch/live_learning_page_screenshot.png", "wb") as f:
                f.write(base64.b64decode(shot["data"]))
            print("5. Saved screenshot to scratch/live_learning_page_screenshot.png", flush=True)

    print("\n>>> SMOKE TEST COMPLETE <<<", flush=True)

if __name__ == "__main__":
    asyncio.run(main())
