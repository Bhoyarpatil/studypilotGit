import json
from collections import defaultdict

with open(r'e:\studypilotGit\edutech-ai-based-learning-platform-dev\scratch\non_venv_matches.json', 'r', encoding='utf-8') as f:
    matches = json.load(f)

by_file = defaultdict(list)
for m in matches:
    by_file[m['file']].append(m)

with open(r'e:\studypilotGit\edutech-ai-based-learning-platform-dev\scratch\by_file_summary.txt', 'w', encoding='utf-8') as out:
    for fname, items in sorted(by_file.items()):
        out.write(f"=== {fname} ({len(items)} matches) ===\n")
        for item in items:
            out.write(f"  Line {item['line']}: {item['content']}\n")
        out.write("\n")

print(f"Summary written for {len(by_file)} files.")
