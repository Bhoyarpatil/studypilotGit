with open(r'e:\studypilotGit\edutech-ai-based-learning-platform-dev\scratch\others_summary.txt', 'r', encoding='utf-8') as f:
    text = f.read()

# Print the headers of the files
for line in text.splitlines():
    if line.startswith('==='):
        print(line)
