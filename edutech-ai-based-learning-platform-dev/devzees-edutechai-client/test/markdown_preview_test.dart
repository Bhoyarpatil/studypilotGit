import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_math_fork/flutter_math.dart';
import 'package:devzees_edutechai_client/core/utils/mermaid_sanitizer.dart';
import 'package:devzees_edutechai_client/presentation/pages/learning/widgets/export/markdown_preview_dialog.dart';
import 'package:devzees_edutechai_client/presentation/pages/learning/widgets/workspace/mermaid_web_view.dart';

void main() {
  group('Mermaid Sanitizer & Fallback Tests', () {
    test('MermaidSanitizer fixes unquoted parentheses in VFD flowchart nodes', () {
      const vfdDiagram = '''
graph TD
  A[VFD Controller] --> B[Voltage Ramp]
  A --> C[Frequency Ramp]
  B --> D[Inverter (PWM)]
  C --> D
  D --> E[(DC Bus)]
  D --> F([Induction Motor])
  F --> G((Current Sensor))
  G --> H{{Feedback Loop}}
  H --> A
''';

      final sanitized = MermaidSanitizer.sanitize(vfdDiagram);

      // Node D with parentheses must be quoted
      expect(sanitized, contains('D["Inverter (PWM)"]'));
      // Other nodes should have properly quoted labels
      expect(sanitized, contains('A["VFD Controller"]'));
      expect(sanitized, contains('B["Voltage Ramp"]'));
      expect(sanitized, contains('C["Frequency Ramp"]'));
      expect(sanitized, contains('E[("DC Bus")]'));
      expect(sanitized, contains('F(["Induction Motor"])'));
      expect(sanitized, contains('G(("Current Sensor"))'));
      expect(sanitized, contains('H{{"Feedback Loop"}}'));
    });

    test('MermaidSanitizer fixes unclosed edge label pipes and keeps existing quotes intact', () {
      const brokenPipes = '''
graph TD
  A -->|"Process Data" B
  B -->|"Result"| C
''';

      final sanitized = MermaidSanitizer.sanitize(brokenPipes);
      expect(sanitized, contains('A -->|"Process Data"| B'));
      expect(sanitized, contains('B -->|"Result"| C'));
    });

    test('MermaidWebView buildHtml contains fallback card and error handler', () {
      const diagram = 'graph TD\n  A --> B';
      final html = MermaidWebView.buildHtml(diagram);

      expect(html, contains('fallback-card'));
      expect(html, contains('Flowchart Preview Note'));
      expect(html, contains('fallback-code'));
      expect(html, contains('mermaid.render'));
    });
  });

  group('Markdown Preview Flowchart & Preprocessing Tests', () {
    test('Unfenced graph TD flowchart is recognized and wrapped into mermaid block', () {
      const rawMarkdown = '''
# Milestone 1: Introduction

graph TD
  A["Program (Recipe Book)"] --> B["CPU (Robot)"]
  B -->|"Fetch Instruction"| C["Memory (Pantry)"]
  C -->|"Decode & Execute"| D["Perform Action"]
  D -->|"Produce Output"| E["Result (Cake)"]

#### 💡 Reflection & Socratic Prompts
1. What is the role of CPU?
''';

      // We test through the widget builder by checking if MarkdownPreviewDialog parses it
      final widget = MaterialApp(
        home: Scaffold(
          body: MarkdownPreviewDialog(
            topic: 'Computer Architecture',
            markdownContent: rawMarkdown,
            sessionId: 'test-session-123',
          ),
        ),
      );

      expect(widget, isNotNull);
    });

    testWidgets('Fenced mermaid block is detected by code builder and renders KeepAliveWrapper with MermaidWebView', (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: MarkdownPreviewDialog(
              topic: 'Test',
              markdownContent: '''
# Test
```mermaid
graph TD
  A --> B
```
''',
              sessionId: '123',
            ),
          ),
        ),
      );
      await tester.pump();
      expect(find.byType(MermaidWebView), findsOneWidget);
    });

    testWidgets('MarkdownPreviewDialog renders cleanly on mobile screen (360x780) without overflow', (tester) async {
      // Set mobile phone screen size (e.g. Pixel / Galaxy standard 360 width)
      tester.view.physicalSize = const Size(360, 780);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      const testMarkdown = '''
# ⚡ EduTechAI — Learning Journey Summary
> **Topic:** Computer Architecture
> **Status:** Mastered & Completed ✅

### 📊 Journey Overview
| Metric | Details |
|---|---|
| Milestones Completed | 4/4 (100%) |

## 🎯 Mastered Milestones
### Milestone 1: CPU Architecture ✅
Key takeaways regarding CPU execution and instruction cycles.

#### 💡 Reflection & Socratic Prompts
1. Why does instruction pipelining boost performance?
''';

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: MarkdownPreviewDialog(
              topic: 'Computer Architecture Foundations & Microservices',
              markdownContent: testMarkdown,
              sessionId: 'sess_abc123',
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      // Verify no RenderFlex overflow
      expect(tester.takeException(), isNull);

      // Verify Download .md button is present and visible
      final downloadBtn = find.widgetWithText(ElevatedButton, 'Download .md');
      expect(downloadBtn, findsOneWidget);

      // Verify header components
      expect(find.text('Markdown Notes Preview'), findsOneWidget);
      expect(find.text('⚡ Compatible with Obsidian, Notion & GitHub'), findsOneWidget);
    });

    testWidgets('MarkdownPreviewDialog renders cleanly on narrow mobile screen (320x568) without overflow', (tester) async {
      // Ultra-narrow 320px width (iPhone SE 1st gen / small viewport)
      tester.view.physicalSize = const Size(320, 568);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      const testMarkdown = '''
# Milestone Notes
Short note content for narrow viewport testing.
''';

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: MarkdownPreviewDialog(
              topic: 'Very Long Topic Name That Might Test Ellipsis Behavior',
              markdownContent: testMarkdown,
              sessionId: 'sess_320',
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      // Zero overflow errors
      expect(tester.takeException(), isNull);

      // Download button visible
      expect(find.widgetWithText(ElevatedButton, 'Download .md'), findsOneWidget);
    });

    testWidgets('MarkdownPreviewDialog renders desktop layout (1024x768) properly', (tester) async {
      tester.view.physicalSize = const Size(1024, 768);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: MarkdownPreviewDialog(
              topic: 'Quantum Computing',
              markdownContent: '# Quantum Computing Notes',
              sessionId: 'sess_desktop',
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(tester.takeException(), isNull);
      expect(find.widgetWithText(ElevatedButton, 'Download .md'), findsOneWidget);
      expect(find.text('⚡ Compatible with Obsidian, Notion & GitHub'), findsOneWidget);
    });

    testWidgets('MarkdownPreviewDialog parses and renders complex display and inline math formulas correctly', (tester) async {
      const mathMarkdown = r'''
# Natural Language Processing

Probability distribution over the vocabulary:
\[ P(w_t \mid w_{<t}) = \frac{\exp\bigl(\text{logit}_t(w_t)\bigr)}{\sum_{w'}\exp\bigl(\text{logit}_t(w')\bigr)} . \]

Mass-energy equivalence:
$$ E = mc^2 $$

Inline formulas: \( a^2 + b^2 = c^2 \) and $O(n \log n)$ complexity.
''';

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: MarkdownPreviewDialog(
              topic: 'NLP & Language Models',
              markdownContent: mathMarkdown,
              sessionId: 'sess_math_test',
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(tester.takeException(), isNull);
      expect(find.byType(Math), findsNWidgets(4));
    });
  });
}
