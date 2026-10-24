import os
import re

repo_root = r"e:\studypilotGit\edutech-ai-based-learning-platform-dev"

pattern = re.compile(r'edutech', re.IGNORECASE)

ui_files = [
    'devzees-edutechai-server/ui.py',
    'devzees-edutechai-server/home_ui.py',
    'devzees-edutechai-server/admin_ui.py',
    'devzees-edutechai-server/services/subscription_ui.py',
    'devzees-edutechai-server/services/export_service.py',
    'devzees-edutechai-client/lib/main.dart',
    'devzees-edutechai-client/lib/presentation/pages/admin/admin_page.dart',
    'devzees-edutechai-client/lib/presentation/pages/auth/widgets/auth_canvas.dart',
    'devzees-edutechai-client/lib/presentation/pages/auth/widgets/auth_intro_header.dart',
    'devzees-edutechai-client/lib/presentation/pages/auth/widgets/auth_top_navbar.dart',
    'devzees-edutechai-client/lib/presentation/pages/home/widgets/about_section.dart',
    'devzees-edutechai-client/lib/presentation/pages/home/widgets/cta_footer.dart',
    'devzees-edutechai-client/lib/presentation/pages/home/widgets/features_section.dart',
    'devzees-edutechai-client/lib/presentation/pages/home/widgets/home_navbar.dart',
    'devzees-edutechai-client/lib/presentation/pages/learning/widgets/export/export_session_modal.dart',
    'devzees-edutechai-client/lib/presentation/pages/learning/widgets/main_content/journey_prompt_card.dart',
    'devzees-edutechai-client/lib/presentation/pages/learning/widgets/main_content/learning_main_content.dart',
    'devzees-edutechai-client/lib/presentation/pages/learning/widgets/sidebar/sidebar_header.dart',
    'devzees-edutechai-client/lib/presentation/widgets/n8n_canvas.dart',
]

print("=== REMAINING EDUTECH MATCHES IN THE 19 MODIFIED FILES ===")
for u in ui_files:
    full_path = os.path.join(repo_root, u.replace('/', '\\'))
    with open(full_path, 'r', encoding='utf-8', errors='ignore') as f:
        for idx, line in enumerate(f, 1):
            if pattern.search(line):
                print(f"{u}:{idx}: {line.strip()}")
