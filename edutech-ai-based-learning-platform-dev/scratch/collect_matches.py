import os
import re
import json

repo_root = r"e:\studypilotGit\edutech-ai-based-learning-platform-dev"

# Pattern to find any variant of EduTech / EduTechAI / Edu Tech AI
pattern = re.compile(r'edutech', re.IGNORECASE)

matches = []

for root, dirs, files in os.walk(repo_root):
    # filter directories
    dirs[:] = [d for d in dirs if d not in ['.git', '__pycache__', '.dart_tool', 'build', '.idea', 'scratch', 'node_modules', '.gradle', '.venv']]

    for f in files:
        if f.endswith(('.png', '.jpg', '.jpeg', '.gif', '.ico', '.pyc', '.db', '.sqlite', '.lock', '.zip', '.tar', '.gz')):
            continue
        filepath = os.path.join(root, f)
        relpath = os.path.relpath(filepath, repo_root).replace('\\', '/')
        try:
            with open(filepath, 'r', encoding='utf-8', errors='ignore') as fp:
                for idx, line in enumerate(fp, start=1):
                    if pattern.search(line):
                        matches.append({
                            'file': relpath,
                            'line': idx,
                            'content': line.rstrip('\r\n')
                        })
        except Exception as e:
            pass

print(f"Total non-venv matches: {len(matches)}")
with open(os.path.join(repo_root, "scratch", "non_venv_matches.json"), "w", encoding="utf-8") as out:
    json.dump(matches, out, indent=2)
