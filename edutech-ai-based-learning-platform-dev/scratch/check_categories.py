import json

with open(r'e:\studypilotGit\edutech-ai-based-learning-platform-dev\scratch\non_venv_matches.json', 'r', encoding='utf-8') as f:
    matches = json.load(f)

# Let's inspect each file and lines in devzees-edutechai-server and devzees-edutechai-client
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

print(f"Server UI matches: {len(server_ui)}")
print(f"Export service matches: {len(export_serv)}")
print(f"Flutter lib matches: {len(flutter_ui)}")
print(f"Others: {len(others)}")
