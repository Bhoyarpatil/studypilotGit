with open(r'e:\studypilotGit\edutech-ai-based-learning-platform-dev\scratch\flutter_matches.txt', 'r', encoding='utf-8') as f:
    lines = f.readlines()

for line in lines:
    file_part, rest = line.split(':', 1)
    if not file_part.startswith('devzees-edutechai-client/lib/'):
        print(f"[NON-LIB] {line.strip()}")
    else:
        # Check if it's an import or a package reference
        if 'package:devzees_edutechai_client' in rest or 'import ' in rest:
            print(f"[IMPORT] {line.strip()}")
        else:
            print(f"[LIB] {line.strip()}")
