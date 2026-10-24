import os

repo_root = r"e:\studypilotGit\edutech-ai-based-learning-platform-dev"

# List of files modified and expected occurrences replaced
modified_files = {
    'devzees-edutechai-server/ui.py': '4 visible UI occurrences + 1 JS placeholder selector sync',
    'devzees-edutechai-server/home_ui.py': '11 visible UI occurrences',
    'devzees-edutechai-server/admin_ui.py': '2 visible UI occurrences',
    'devzees-edutechai-server/services/subscription_ui.py': '1 visible UI occurrence',
    'devzees-edutechai-server/services/export_service.py': '7 visible document occurrences',
    'devzees-edutechai-client/lib/main.dart': '1 visible MaterialApp title',
    'devzees-edutechai-client/lib/presentation/pages/admin/admin_page.dart': '1 visible header Text',
    'devzees-edutechai-client/lib/presentation/pages/auth/widgets/auth_canvas.dart': '1 visible flowchart title Text',
    'devzees-edutechai-client/lib/presentation/pages/auth/widgets/auth_intro_header.dart': '1 visible subtitle Text',
    'devzees-edutechai-client/lib/presentation/pages/auth/widgets/auth_top_navbar.dart': '1 visible logo GradientText (badge removed)',
    'devzees-edutechai-client/lib/presentation/pages/home/widgets/about_section.dart': '3 visible section & body Text occurrences',
    'devzees-edutechai-client/lib/presentation/pages/home/widgets/cta_footer.dart': '3 visible CTA, brand, and copyright Text occurrences',
    'devzees-edutechai-client/lib/presentation/pages/home/widgets/features_section.dart': '1 visible heading GradientText',
    'devzees-edutechai-client/lib/presentation/pages/home/widgets/home_navbar.dart': '1 visible logo GradientText (badge removed)',
    'devzees-edutechai-client/lib/presentation/pages/learning/widgets/export/export_session_modal.dart': '1 visible card description Text',
    'devzees-edutechai-client/lib/presentation/pages/learning/widgets/main_content/journey_prompt_card.dart': '1 visible input hintText',
    'devzees-edutechai-client/lib/presentation/pages/learning/widgets/main_content/learning_main_content.dart': '1 visible welcome title Text',
    'devzees-edutechai-client/lib/presentation/pages/learning/widgets/sidebar/sidebar_header.dart': '1 visible logo GradientText (badge removed)',
    'devzees-edutechai-client/lib/presentation/widgets/n8n_canvas.dart': '1 visible workflow canvas title Text'
}

total_studypilot = 0
print("=== FILE-BY-FILE SUMMARY OF STUDYPILOT REBRANDING ===")
for rel_path, desc in modified_files.items():
    full_path = os.path.join(repo_root, rel_path.replace('/', '\\'))
    with open(full_path, 'r', encoding='utf-8') as f:
        content = f.read()
    count = content.count('StudyPilot') + content.count('STUDYPILOT')
    total_studypilot += count
    print(f"- {rel_path}: {count} StudyPilot occurrences ({desc})")

print(f"\nTotal StudyPilot occurrences across modified files: {total_studypilot}")
