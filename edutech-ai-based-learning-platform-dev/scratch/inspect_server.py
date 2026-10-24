import json

with open(r'e:\studypilotGit\edutech-ai-based-learning-platform-dev\scratch\non_venv_matches.json', 'r', encoding='utf-8') as f:
    matches = json.load(f)

server_ui = []
export_serv = []
flutter_ui = []
others = []

for m in matches:
    file = m['file']
    if any(file.endswith(suffix) for suffix in ['ui.py', 'home_ui.py', 'admin_ui.py', 'subscription_ui.py']) or '_ui.py' in file:
        server_ui.append(m)
    elif 'export_service.py' in file:
        export_serv.append(m)
    elif file.startswith('devzees-edutechai-client/lib/'):
        flutter_ui.append(m)
    else:
        others.append(m)

print("=== SERVER UI MATCHES ===")
for m in server_ui:
    print(f"{m['file']}:{m['line']}: {m['content']}")

print("\n=== EXPORT SERVICE MATCHES ===")
for m in export_serv:
    print(f"{m['file']}:{m['line']}: {m['content']}")
