import json

with open(r'e:\studypilotGit\edutech-ai-based-learning-platform-dev\scratch\non_venv_matches.json', 'r', encoding='utf-8') as f:
    matches = json.load(f)

flutter_matches = [m for m in matches if m['file'].startswith('devzees-edutechai-client')]

with open(r'e:\studypilotGit\edutech-ai-based-learning-platform-dev\scratch\flutter_matches.txt', 'w', encoding='utf-8') as out:
    for m in flutter_matches:
        out.write(f"{m['file']}:{m['line']}: {m['content']}\n")

print(f"Written {len(flutter_matches)} Flutter matches.")
