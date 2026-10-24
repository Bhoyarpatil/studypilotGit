import sqlite3
import json

db_path = r"E:\studypilotGit\edutech-ai-based-learning-platform-dev\devzees-edutechai-server\data\edutechai.db"
conn = sqlite3.connect(db_path)
c = conn.cursor()

c.execute("SELECT session_id, topic, state_json FROM sessions")
rows = c.fetchall()
print(f"Total sessions: {len(rows)}")

found_truncated = []
for sid, topic, state_json in rows:
    if not state_json:
        continue
    if 'A["' in state_json or '```mermaid' in state_json:
        data = json.loads(state_json)
        for i, step in enumerate(data.get("steps", [])):
            exp = step.get("tutor_explanation") or ""
            if "```mermaid" in exp:
                fences = exp.count("```")
                has_trunc = 'A["\n' in exp or '["\n' in exp or fences % 2 != 0
                if has_trunc:
                    found_truncated.append((sid, topic, i, fences))
                    print(f"Truncated session found: sid={sid}, topic={topic}, step={i}, fences={fences}")

print(f"Total truncated sessions found in DB: {len(found_truncated)}")
