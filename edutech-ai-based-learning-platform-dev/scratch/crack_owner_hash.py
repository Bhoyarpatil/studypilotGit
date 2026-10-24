import sqlite3
import bcrypt

conn = sqlite3.connect(r"E:\studypilotGit\edutech-ai-based-learning-platform-dev\devzees-edutechai-server\data\edutechai.db")
cur = conn.cursor()
cur.execute("SELECT password_hash FROM users WHERE email = 'bhoyaraniket009@gmail.com'")
h = cur.fetchone()[0].encode('utf-8')

bases = [
    "devansh", "Devansh", "DEVANSH",
    "more", "More", "MORE",
    "devanshmore", "DevanshMore", "devansh.more",
    "aniket", "Aniket", "ANIKET",
    "bhoyar", "Bhoyar", "BHOYAR",
    "aniketbhoyar", "AniketBhoyar",
    "studypilot", "StudyPilot", "StudyPilotAI",
    "edutech", "EduTech", "EduTechAI",
    "admin", "Admin",
    "password", "Password",
    "welcome", "Welcome"
]

suffixes = [
    "", "1", "12", "123", "1234", "12345", "123456", "009", "165", "2024", "2025", "2026",
    "!", "@", "#", "$",
    "@1", "@12", "@123", "@1234", "@009", "@165", "@2024", "@2025", "@2026",
    "#123", "#009", "!123", "123!", "123@", "009!", "009@"
]

found = None
count = 0
for b in bases:
    for s in suffixes:
        for pwd in [b + s, s + b]:
            count += 1
            if bcrypt.checkpw(pwd.encode('utf-8'), h):
                found = pwd
                break
        if found:
            break
    if found:
        break

print(f"Tested {count} candidates. Result: {found}")
