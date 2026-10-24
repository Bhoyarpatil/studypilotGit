import sqlite3
import os

db_path = os.path.join(os.path.dirname(__file__), "..", "data", "edutechai.db")
conn = sqlite3.connect(db_path)
cursor = conn.cursor()
cursor.execute("SELECT id, first_name, last_name, email, retired, retired_at, country, created_at FROM users WHERE email='bhoyaraniket009@gmail.com'")
results = cursor.fetchall()

if not results:
    print("User not found in the database.")
else:
    for row in results:
        print(f"ID: {row[0]}")
        print(f"Name: {row[1]} {row[2]}")
        print(f"Email: {row[3]}")
        print(f"Retired: {row[4]}")
        print(f"Retired At: {row[5]}")
        print(f"Country: {row[6]}")
        print(f"Created At: {row[7]}")
