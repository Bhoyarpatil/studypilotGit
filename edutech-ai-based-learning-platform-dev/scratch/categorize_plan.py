import json
from collections import defaultdict

with open(r'e:\studypilotGit\edutech-ai-based-learning-platform-dev\scratch\non_venv_matches.json', 'r', encoding='utf-8') as f:
    matches = json.load(f)

# Candidate UI files according to prompt:
# - ui.py, home_ui.py, admin_ui.py, subscription_ui.py (and any other *_ui.py)
# - export_service.py (only text inside generated PDF/Markdown/HTML docs shown to student)
# - Flutter UI files under devzees-edutechai-client (only visible widget text)

visible_ui = []
internal_identifiers = []

for m in matches:
    file = m['file']
    line = m['line']
    content = m['content']

    # Server UI files
    if file == 'devzees-edutechai-server/admin_ui.py':
        if line in [112, 414]:
            visible_ui.append((file, line, content, 'Admin Console header & page title'))
        else:
            internal_identifiers.append((file, line, content, 'File header / internal comment'))

    elif file == 'devzees-edutechai-server/home_ui.py':
        if line in [3146, 3200, 3298, 3366, 3390, 3399, 3493, 3512, 3554, 3597, 3618]:
            visible_ui.append((file, line, content, 'Landing page brand logo, section titles, body copy, footer, auth flow title'))
        else:
            internal_identifiers.append((file, line, content, 'File docstring, CSS selectors/comments'))

    elif file == 'devzees-edutechai-server/ui.py':
        if line in [32, 4744, 5060, 5213]:
            visible_ui.append((file, line, content, 'Page title, sidebar logo, hero heading, input placeholder'))
        elif line == 5308:
            internal_identifiers.append((file, line, content, 'JavaScript fallback DOM querySelector referencing placeholder'))
        else:
            internal_identifiers.append((file, line, content, 'Docstrings, CSS IDs, JS DOM selectors/debounces, mock email addresses'))

    elif file == 'devzees-edutechai-server/services/subscription_ui.py':
        if line == 33:
            visible_ui.append((file, line, content, 'Subscription upgrade dialog title'))
        else:
            internal_identifiers.append((file, line, content, 'Docstring / fallback email'))

    elif file == 'devzees-edutechai-server/services/export_service.py':
        if line in [720, 887, 1321, 1873, 2213, 2804, 2874]:
            visible_ui.append((file, line, content, 'Exported Markdown/PDF/HTML document title, header logo, and footer notes'))
        else:
            internal_identifiers.append((file, line, content, 'File docstring / internal comment'))

    # Flutter client lib files
    elif file.startswith('devzees-edutechai-client/lib/'):
        if 'import ' in content or 'package:devzees_edutechai_client' in content:
            internal_identifiers.append((file, line, content, 'Dart package import'))
        elif file == 'devzees-edutechai-client/lib/main.dart' and line == 25:
            visible_ui.append((file, line, content, 'MaterialApp window/tab title'))
        elif file == 'devzees-edutechai-client/lib/presentation/pages/admin/admin_page.dart' and line == 158:
            visible_ui.append((file, line, content, 'Admin Console header Text'))
        elif file == 'devzees-edutechai-client/lib/presentation/pages/auth/widgets/auth_canvas.dart' and line == 118:
            visible_ui.append((file, line, content, 'Auth canvas flow title Text'))
        elif file == 'devzees-edutechai-client/lib/presentation/pages/auth/widgets/auth_intro_header.dart' and line == 53:
            visible_ui.append((file, line, content, 'Auth subtitle paragraph Text'))
        elif file == 'devzees-edutechai-client/lib/presentation/pages/auth/widgets/auth_top_navbar.dart' and line == 33:
            visible_ui.append((file, line, content, 'Auth navbar brand logo GradientText'))
        elif file == 'devzees-edutechai-client/lib/presentation/pages/home/widgets/about_section.dart' and line in [17, 71, 91]:
            visible_ui.append((file, line, content, 'About section heading & descriptive paragraphs'))
        elif file == 'devzees-edutechai-client/lib/presentation/pages/home/widgets/cta_footer.dart' and line in [31, 62, 64]:
            visible_ui.append((file, line, content, 'Footer CTA text, brand text, copyright notice'))
        elif file == 'devzees-edutechai-client/lib/presentation/pages/home/widgets/features_section.dart' and line == 18:
            visible_ui.append((file, line, content, 'Why section heading GradientText'))
        elif file == 'devzees-edutechai-client/lib/presentation/pages/home/widgets/home_navbar.dart' and line == 49:
            visible_ui.append((file, line, content, 'Home navbar brand logo GradientText'))
        elif file == 'devzees-edutechai-client/lib/presentation/pages/learning/widgets/export/export_session_modal.dart' and line == 482:
            visible_ui.append((file, line, content, 'Export session modal card description Text'))
        elif file == 'devzees-edutechai-client/lib/presentation/pages/learning/widgets/main_content/journey_prompt_card.dart' and line == 326:
            visible_ui.append((file, line, content, 'Journey prompt card hintText (placeholder)'))
        elif file == 'devzees-edutechai-client/lib/presentation/pages/learning/widgets/main_content/learning_main_content.dart' and line == 146:
            visible_ui.append((file, line, content, 'Learning workspace hero title Text'))
        elif file == 'devzees-edutechai-client/lib/presentation/pages/learning/widgets/sidebar/sidebar_header.dart' and line == 39:
            visible_ui.append((file, line, content, 'Sidebar header brand logo GradientText'))
        elif file == 'devzees-edutechai-client/lib/presentation/widgets/n8n_canvas.dart' and line == 125:
            visible_ui.append((file, line, content, 'n8n workflow canvas title Text'))
        else:
            internal_identifiers.append((file, line, content, 'Dart doc comment / internal code'))

    else:
        # All other files: docs, configs, platform runners, backend routers, db models, tests, etc.
        internal_identifiers.append((file, line, content, 'Internal configuration, doc, script, test, or backend logic'))

print(f"Total Visible UI Text matches: {len(visible_ui)}")
print(f"Total Internal Identifier matches: {len(internal_identifiers)}")

with open(r'e:\studypilotGit\edutech-ai-based-learning-platform-dev\scratch\categorized_plan.json', 'w', encoding='utf-8') as out:
    json.dump({
        'visible_ui': visible_ui,
        'internal_identifiers': internal_identifiers
    }, out, indent=2)
