with open(r'e:\studypilotGit\edutech-ai-based-learning-platform-dev\scratch\flutter_matches.txt', 'r', encoding='utf-8') as f:
    lines = f.readlines()

for line in lines:
    file_part, rest = line.split(':', 1)
    if file_part.startswith('devzees-edutechai-client/lib/'):
        if 'package:devzees_edutechai_client' not in rest and 'import ' not in rest:
            print(f"{line.strip()}")
