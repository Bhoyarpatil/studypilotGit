with open(r'e:\studypilotGit\edutech-ai-based-learning-platform-dev\scratch\others_summary.txt', 'r', encoding='utf-8') as f:
    content = f.read()

sections = content.split("=== ")
for s in sections[1:]:
    header, *body = s.strip().split("\n")
    print(f"FILE: {header}")
    for line in body[:3]:
        print(f"   {line}")
    if len(body) > 3:
        print(f"   ... ({len(body)-3} more)")
