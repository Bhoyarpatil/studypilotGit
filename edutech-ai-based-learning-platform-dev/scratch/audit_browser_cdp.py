import asyncio
import json
import subprocess
import time
import urllib.request
import websockets

CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
TARGET_URL = "http://localhost:3000/"

async def audit_browser():
    # 1. Launch headless Chrome with remote debugging
    cmd = [
        CHROME_PATH,
        "--headless=new",
        "--remote-debugging-port=9222",
        "--disable-gpu",
        "--no-sandbox",
        TARGET_URL
    ]
    proc = subprocess.Popen(cmd)
    print(f"Chrome launched with PID {proc.pid}")
    await asyncio.sleep(2.0)

    try:
        # 2. Get WebSocket debugger URL
        req = urllib.request.urlopen("http://127.0.0.1:9222/json")
        targets = json.loads(req.read().decode("utf-8"))
        page_target = next((t for t in targets if t.get("type") == "page"), targets[0])
        ws_url = page_target["webSocketDebuggerUrl"]
        print(f"Connecting to CDP WebSocket: {ws_url}")

        console_messages = []
        exceptions = []

        async with websockets.connect(ws_url) as ws:
            # Enable domains
            await ws.send(json.dumps({"id": 1, "method": "Runtime.enable"}))
            await ws.send(json.dumps({"id": 2, "method": "Log.enable"}))
            await ws.send(json.dumps({"id": 3, "method": "Page.enable"}))

            # Wait 8 seconds for Flutter web and CanvasKit / scripts to initialize
            t_end = time.time() + 8.0
            while time.time() < t_end:
                try:
                    msg = await asyncio.wait_for(ws.recv(), timeout=1.0)
                    data = json.loads(msg)
                    method = data.get("method", "")

                    if method == "Runtime.consoleAPICalled":
                        params = data.get("params", {})
                        args = [str(a.get("value", a.get("description", ""))) for a in params.get("args", [])]
                        log_entry = f"[{params.get('type')}] {' '.join(args)}"
                        console_messages.append(log_entry)
                        print(f"CONSOLE: {log_entry}")

                    elif method == "Runtime.exceptionThrown":
                        details = data.get("params", {}).get("exceptionDetails", {})
                        text = details.get("text", "")
                        desc = details.get("exception", {}).get("description", "")
                        exc_entry = f"EXCEPTION: {text} - {desc}"
                        exceptions.append(exc_entry)
                        print(f"BROWSER EXCEPTION: {exc_entry}")

                    elif method == "Log.entryAdded":
                        entry = data.get("params", {}).get("entry", {})
                        log_entry = f"[{entry.get('level')}] {entry.get('text')}"
                        console_messages.append(log_entry)
                        print(f"LOG: {log_entry}")

                except asyncio.TimeoutError:
                    continue

        print(f"\nAudit complete. Collected {len(console_messages)} logs, {len(exceptions)} exceptions.")
        with open(r"E:\studypilotGit\edutech-ai-based-learning-platform-dev\scratch\browser_console_audit.json", "w", encoding="utf-8") as f:
            json.dump({
                "console_messages": console_messages,
                "exceptions": exceptions
            }, f, indent=2)

    finally:
        proc.terminate()
        proc.wait()
        print("Chrome terminated.")

if __name__ == "__main__":
    asyncio.run(audit_browser())
