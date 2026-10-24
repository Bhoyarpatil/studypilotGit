import json

with open(r'e:\studypilotGit\edutech-ai-based-learning-platform-dev\scratch\categorized_plan.json', 'r', encoding='utf-8') as f:
    data = json.load(f)

for idx, (f, l, c, d) in enumerate(data['visible_ui'], 1):
    print(f"{idx:2d}. {f}:{l}\n    Content: {c}\n    Context: {d}\n")
