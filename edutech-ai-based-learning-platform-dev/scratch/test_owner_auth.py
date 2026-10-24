import asyncio
import sqlite3
import bcrypt

db_path = r"E:\studypilotGit\edutech-ai-based-learning-platform-dev\devzees-edutechai-server\data\edutechai.db"
conn = sqlite3.connect(db_path)
cur = conn.cursor()
cur.execute("SELECT id, email, password_hash, created_at FROM users WHERE email = 'bhoyaraniket009@gmail.com'")
row = cur.fetchone()
print("Owner row:", row)
if row:
    pw_hash = row[2]
    print("Hash repr:", repr(pw_hash))
    print("Hash length:", len(pw_hash))
    # Test checking password
    for candidate in ["Admin@123", "Password123!", "Admin123!", "password", "12345678", "Aniket@123", "aniket", "StudyPilot123!"]:
        try:
            if bcrypt.checkpw(candidate.encode("utf-8"), pw_hash.encode("utf-8")):
                print(f"MATCH: {candidate}")
                break
        except Exception as e:
            print(f"Error testing {candidate}: {type(e)} {e}")
            break
