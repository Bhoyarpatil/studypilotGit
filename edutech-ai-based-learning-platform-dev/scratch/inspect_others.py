import json

with open(r'e:\studypilotGit\edutech-ai-based-learning-platform-dev\scratch\non_venv_matches.json', 'r', encoding='utf-8') as f:
    matches = json.load(f)

others = []
for m in matches:
    file = m['file']
    if any(file.endswith(suffix) for suffix in ['ui.py', 'home_ui.py', 'admin_ui.py', 'subscription_ui.py']) or '_ui.py' in file:
        continue
    if 'export_service.py' in file:
        continue
    if file.startswith('devzees-edutechai-client/lib/'):
        continue
    others.append(m)

by_file = {}
for m in others:
    by_file.setdefault(m['file'], []).append(m)

with open(r'e:\studypilotGit\edutech-ai-based-learning-platform-dev\scratch\others_summary.txt', 'w', encoding='utf-8') as out:
    for f, items in sorted(by_file.items()):
        out.write(f"=== {f} ({len(items)}) ===\n")
        for item in items:
            out.write(f"  Line {item['line']}: {item['content']}\n")

print(f"Summary written for {len(by_file)} other files ({len(others)} matches).")
