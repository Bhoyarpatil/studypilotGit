import os
import re
import json

repo_root = r"e:\studypilotGit\edutech-ai-based-learning-platform-dev"

# Match any variation: EduTechAI, EduTech AI, Edu Tech AI, edutech, edu tech, etc.
pattern = re.compile(r'\b(edu\s*tech(?:\s*ai)?|edutechai)\b', re.IGNORECASE)

results = []
for root, dirs, files in os.walk(repo_root):
    # Exclude non-source or generated folders
    for d in list(dirs):
        if d in ['.git', '__pycache__', '.dart_tool', 'build', '.idea', 'scratch', 'node_modules', '.gradle']:
            dirs.remove(d)

    for f in files:
        if f.endswith(('.png', '.jpg', '.jpeg', '.gif', '.ico', '.pyc', '.db', '.sqlite', '.lock', '.zip', '.tar', '.gz')):
            continue
        filepath = os.path.join(root, f)
        relpath = os.path.relpath(filepath, repo_root).replace('\\', '/')
        try:
            with open(filepath, 'r', encoding='utf-8', errors='ignore') as fp:
                for idx, line in enumerate(fp, start=1):
                    match = pattern.search(line)
                    if match:
                        results.append({
                            'file': relpath,
                            'line': idx,
                            'match': match.group(0),
                            'content': line.strip()
                        })
        except Exception as e:
            pass

print(f"Total occurrences found across repository: {len(results)}")

with open(os.path.join(repo_root, "scratch", "all_occurrences.json"), "w", encoding="utf-8") as out:
    json.dump(results, out, indent=2)

print("Saved to scratch/all_occurrences.json")
