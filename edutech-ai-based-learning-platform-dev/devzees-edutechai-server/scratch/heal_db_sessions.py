import sqlite3
import json
import sys
sys.path.insert(0, ".")
from services.export_service import _sanitize_mermaid_syntax

db_path = r"E:\studypilotGit\edutech-ai-based-learning-platform-dev\devzees-edutechai-server\data\edutechai.db"
conn = sqlite3.connect(db_path)
c = conn.cursor()

c.execute("SELECT session_id, state_json FROM sessions")
rows = c.fetchall()

healed_count = 0
for sid, state_json in rows:
    if not state_json:
        continue
    if "```mermaid" in state_json:
        data = json.loads(state_json)
        changed = False
        for step in data.get("steps", []):
            exp = step.get("tutor_explanation") or ""
            if "```mermaid" in exp:
                sanitized = _sanitize_mermaid_syntax(exp)
                if sanitized != exp:
                    step["tutor_explanation"] = sanitized
                    changed = True
        if changed:
            new_json = json.dumps(data)
            c.execute("UPDATE sessions SET state_json = ? WHERE session_id = ?", (new_json, sid))
            healed_count += 1
            print(f"Healed session {sid}")

conn.commit()
conn.close()
print(f"Total sessions healed on disk: {healed_count}")
