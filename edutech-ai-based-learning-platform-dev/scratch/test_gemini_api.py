import asyncio
import os
import sys
sys.path.insert(0, os.path.abspath("."))
from config import get_settings
import httpx

async def main():
    settings = get_settings()
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {settings.gemini_api_key}",
    }
    base_url = "https://generativelanguage.googleapis.com/v1beta/openai"

    test_models = [
        "gemini-3-flash-preview",
        "gemini-3.1-flash-lite-preview",
        "gemini-3.1-pro-preview",
    ]

    async with httpx.AsyncClient(timeout=30.0) as client:
        for m in test_models:
            print(f"\nTesting model: '{m}'...")
            payload = {
                "model": m,
                "messages": [{"role": "user", "content": "Hi"}],
                "max_tokens": 10,
            }
            try:
                r = await client.post(f"{base_url}/chat/completions", headers=headers, json=payload)
                print(f"Status: {r.status_code}")
                if r.status_code == 200:
                    print("SUCCESS! Body:", r.json())
                else:
                    print("Error:", r.text[:300])
            except Exception as e:
                print("Exception:", e)

if __name__ == "__main__":
    asyncio.run(main())
