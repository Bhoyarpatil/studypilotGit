import sqlite3
import json

conn = sqlite3.connect(r'data/edutechai.db')
c = conn.cursor()

for sid in ["71786b459fd3", "f46a109f0a66", "2214fe842b0b", "e3769c3ccf1f"]:
    c.execute('SELECT state_json FROM sessions WHERE session_id = ?', (sid,))
    row = c.fetchone()
    data = json.loads(row[0])
    for i, step in enumerate(data.get('steps', [])):
        exp = step.get('tutor_explanation') or ""
        if "```mermaid" in exp and exp.count("```") % 2 != 0:
            print(f"=== SID: {sid}, Step: {i} ===")
            print(repr(exp[-200:]))
            print("--------------------------------")
