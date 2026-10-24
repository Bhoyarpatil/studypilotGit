import os

repo_root = r"e:\studypilotGit\edutech-ai-based-learning-platform-dev"

ui_files = []
for root, dirs, files in os.walk(repo_root):
    for f in files:
        if f.endswith('_ui.py') or f == 'ui.py':
            ui_files.append(os.path.relpath(os.path.join(root, f), repo_root))

print("All UI Python files:")
for u in ui_files:
    print(" -", u)
