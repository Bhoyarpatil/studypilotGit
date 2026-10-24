import sqlite3
import json
import sys
sys.path.insert(0, ".")
from services.export_service import _sanitize_mermaid_syntax

conn = sqlite3.connect(r'data/edutechai.db')
c = conn.cursor()
c.execute('SELECT state_json FROM sessions WHERE session_id = "e3769c3ccf1f"')
row = c.fetchone()
data = json.loads(row[0])
exp = data['steps'][1]['tutor_explanation']
print("ORIGINAL EXPLANATION TAIL:")
print(repr(exp[-200:]))

sanitized = _sanitize_mermaid_syntax(exp)
print("\nSANITIZED EXPLANATION TAIL:")
print(repr(sanitized[-200:]))
print(f"\nOriginal length: {len(exp)}, Sanitized length: {len(sanitized)}")
print(f"Contains 'A[\"': {'A[\"' in sanitized}")
print(f"Odd backticks: {sanitized.count('```') % 2 != 0}")
