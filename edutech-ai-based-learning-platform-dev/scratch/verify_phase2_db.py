import sqlite3
import os

db_path = r"E:\studypilotGit\edutech-ai-based-learning-platform-dev\devzees-edutechai-server\data\edutechai.db"
conn = sqlite3.connect(db_path)
cursor = conn.cursor()

# 1. Tables list
cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;")
tables = [row[0] for row in cursor.fetchall()]
print(f"=== TABLES COUNT: {len(tables)} ===")
for t in tables:
    print(f" - {t}")

# 2. Check alembic_version
try:
    cursor.execute("SELECT version_num FROM alembic_version;")
    print(f"\n=== ALEMBIC VERSION: {cursor.fetchall()} ===")
except Exception as e:
    print(f"\n=== ALEMBIC VERSION ERROR: {e} ===")

# 3. Roles
cursor.execute("SELECT id, name, retired FROM roles ORDER BY id;")
roles = cursor.fetchall()
print(f"\n=== ROLES ({len(roles)}) ===")
for r in roles:
    print(f" - ID: {r[0]}, Name: {r[1]}, Retired: {r[2]}")

# 4. Total privileges & ET_VIEW_LEARNING_HISTORY
cursor.execute("SELECT count(*) FROM privileges;")
print(f"\n=== TOTAL PRIVILEGES: {cursor.fetchone()[0]} ===")

cursor.execute("SELECT id, code, name FROM privileges WHERE code = 'ET_VIEW_LEARNING_HISTORY';")
history_priv = cursor.fetchall()
print(f"ET_VIEW_LEARNING_HISTORY: {history_priv}")

# 5. Role privilege mappings
cursor.execute("""
    SELECT r.name, p.code 
    FROM role_privileges rp
    JOIN roles r ON rp.role_id = r.id
    JOIN privileges p ON rp.privilege_id = p.id
    WHERE p.code = 'ET_VIEW_LEARNING_HISTORY';
""")
print(f"Roles with ET_VIEW_LEARNING_HISTORY: {[row[0] for row in cursor.fetchall()]}")

# 6. Check privileges per role
for r in roles:
    cursor.execute("""
        SELECT count(p.id) 
        FROM role_privileges rp
        JOIN privileges p ON rp.privilege_id = p.id
        WHERE rp.role_id = ?;
    """, (r[0],))
    cnt = cursor.fetchone()[0]
    print(f"Role '{r[1]}' has {cnt} privileges assigned.")

# 7. Check users and their assigned roles
cursor.execute("""
    SELECT u.id, u.first_name, u.last_name, u.email, r.name, u.retired
    FROM users u
    LEFT JOIN user_roles ur ON u.id = ur.user_id
    LEFT JOIN roles r ON ur.role_id = r.id;
""")
users = cursor.fetchall()
print(f"\n=== USERS ({len(users)}) ===")
for u in users:
    print(f" - User ID: {u[0]}, Name: {u[1]} {u[2]}, Email: {u[3]}, Role: {u[4]}, Retired: {u[5]}")
