import sqlite3
import bcrypt

conn = sqlite3.connect(r"E:\studypilotGit\edutech-ai-based-learning-platform-dev\devzees-edutechai-server\data\edutechai.db")
cur = conn.cursor()
cur.execute("SELECT email, password_hash, created_at, first_name, last_name FROM users WHERE created_at LIKE '2026-10-03 06:%'")
rows = cur.fetchall()
print(f"Found {len(rows)} rows:")
for r in rows:
    print(r[0], r[2], r[3], r[4])
