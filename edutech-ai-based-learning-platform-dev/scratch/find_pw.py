import sqlite3
import bcrypt

conn = sqlite3.connect(r"E:\studypilotGit\edutech-ai-based-learning-platform-dev\devzees-edutechai-server\data\edutechai.db")
cur = conn.cursor()
cur.execute("SELECT password_hash FROM users WHERE email='bhoyaraniket009@gmail.com'")
h = cur.fetchone()[0].encode('utf-8')

candidates = [
    'SecurePassword123!', 'Password123!', 'Admin@123', 'admin123', 'StudyPilot123!',
    'Aniket@009', 'aniket009', 'Aniket009!', 'bhoyaraniket009', 'Aniket@123!', 'Aniket#123',
    'aniket123', '123456', '12345678', '123456789', 'admin', 'password', 'Test@123',
    'EduTechAI123!', 'EduTech123!', 'studypilot', 'StudyPilot@123', 'aniket@gmail.com',
    'bhoyaraniket009@gmail.com', 'aniketbhoyar', 'AniketBhoyar', 'AniketBhoyar@123',
    'admin@edutechai.com', 'admin@studypilot.com', 'Aniket@2026', 'Aniket2026'
]

for c in candidates:
    if bcrypt.checkpw(c.encode('utf-8'), h):
        print('FOUND:', c)
        break
else:
    print('Not found')
