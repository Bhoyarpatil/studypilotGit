import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_markdown/flutter_markdown.dart';
import 'package:devzees_edutechai_client/core/utils/mermaid_sanitizer.dart';
import 'package:devzees_edutechai_client/presentation/pages/learning/widgets/workspace/mermaid_web_view.dart';
import 'package:devzees_edutechai_client/presentation/pages/learning/widgets/workspace/socratic_tutor_chat.dart';

void main() {
  group('Step 7 & 10: Flutter Streaming Mermaid Guard Tests', () {
    testWidgets('Streaming incomplete Mermaid fence displays placeholder and does NOT create MermaidWebView', (tester) async {
      const streamingMarkdown = '''
Here is the architecture:
```mermaid
graph TD
  A["Incomplete node
''';

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: MarkdownBody(
              data: streamingMarkdown,
              builders: {
                'code': CustomCodeBlockBuilder(isStreaming: true),
              },
            ),
          ),
        ),
      );
      await tester.pump();

      // Verify MermaidWebView was NOT created during streaming
      expect(find.byType(MermaidWebView), findsNothing);

      // Verify lightweight loading placeholder is displayed
      expect(find.text('Diagram loading...'), findsOneWidget);
      expect(find.byType(CircularProgressIndicator), findsOneWidget);
    });

    testWidgets('Completed Mermaid fence creates MermaidWebView when not streaming', (tester) async {
      const completedMarkdown = '''
Here is the architecture:
```mermaid
graph TD
  A["Complete Node"] --> B["Second Node"]
```
''';

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: MarkdownBody(
              data: completedMarkdown,
              builders: {
                'code': CustomCodeBlockBuilder(isStreaming: false),
              },
            ),
          ),
        ),
      );
      await tester.pump();

      // Verify MermaidWebView IS created now that streaming is finished
      expect(find.byType(MermaidWebView), findsOneWidget);
      expect(find.text('Diagram loading...'), findsNothing);
    });
  });

  group('Step 8 & 10: Mermaid Render State Machine and Indefinite Retry Guard', () {
    test('MermaidWebView HTML contains state machine and terminal failure clearInterval', () {
      const diagram = '''
graph TD
  A --> B
''';
      final html = MermaidWebView.buildHtml(diagram);

      // State machine presence
      expect(html, contains("let renderState = 'idle'"));
      expect(html, contains("renderState = 'loading'"));
      expect(html, contains("renderState = 'rendered'"));
      expect(html, contains("renderState = 'failed'"));

      // Guard preventing multiple renders or infinite retry loops
      expect(html, contains("if (renderState === 'rendered' || renderState === 'failed') return;"));

      // Clearing polling interval on terminal failure
      expect(html, contains('clearInterval(window._mermaidPollInterval)'));

      // DOM cleanup of invalid Mermaid error SVG
      expect(html, contains("document.querySelectorAll('[id^=\"dmermaid\"], [id^=\"mermaid_svg\"], [id^=\"mermaid-\"]').forEach"));

      // Fallback UI
      expect(html, contains('fallback-card'));
      expect(html, contains('Flowchart Preview Note'));
    });
  });

  group('Step 9 & 10: Quote-Aware Mermaid Sanitizer Tests', () {
    test('Preserves already quoted labels without double-quoting or alteration', () {
      const quotedDiagram = '''
graph TD
  A["Topological & Structural Taxonomy (N = 2)"] --> B["Inverter (PWM)"]
  B --> C["Complex: [x] & (y) > z"]
''';
      final sanitized = MermaidSanitizer.sanitize(quotedDiagram);

      expect(sanitized, contains('A["Topological & Structural Taxonomy (N = 2)"]'));
      expect(sanitized, contains('B["Inverter (PWM)"]'));
      expect(sanitized, contains('C["Complex: [x] & (y) > z"]'));
      // Must not introduce nested double quotes like A[""...""]
      expect(sanitized, isNot(contains('[""')));
    });

    test('Sanitizes unquoted (N = 2) and complex characters into valid quoted labels', () {
      const unquotedDiagram = '''
graph TD
  A[Topological & Structural Taxonomy (N = 2)] --> B[DC Bus (400V)]
  B --> C[Status: Running & OK > 90%]
''';
      final sanitized = MermaidSanitizer.sanitize(unquotedDiagram);

      expect(sanitized, contains('A["Topological & Structural Taxonomy (N = 2)"]'));
      expect(sanitized, contains('B["DC Bus (400V)"]'));
      expect(sanitized, contains('C["Status: Running & OK > 90%"]'));
    });

    test('Sanitizes all Mermaid node shapes (circle, stadium, cylinder, subroutine, hexagon, diamond)', () {
      const allShapes = '''
graph TD
  A[(Database Bus (Main))]
  B[[Subroutine (Calc)]]
  C([Stadium (Start)])
  D((Circle (State 1)))
  E{{Hexagon (Condition)}}
  F{Diamond (Branch)}
  G>Asymmetric (Flag)]
''';
      final sanitized = MermaidSanitizer.sanitize(allShapes);

      expect(sanitized, contains('A[("Database Bus (Main)")]'));
      expect(sanitized, contains('B[["Subroutine (Calc)"]]'));
      expect(sanitized, contains('C(["Stadium (Start)"])'));
      expect(sanitized, contains('D(("Circle (State 1)"))'));
      expect(sanitized, contains('E{{"Hexagon (Condition)"}}'));
      expect(sanitized, contains('F{"Diamond (Branch)"}'));
      expect(sanitized, contains('G>"Asymmetric (Flag)"]'));
    });

    test('Repairs truncated node definitions such as A[" or ["', () {
      const truncated = '''
graph TD
  A["
''';
      final sanitized = MermaidSanitizer.sanitize(truncated);
      expect(sanitized, contains('A[""]'));
    });

    test('Strips incomplete unclosed mermaid stubs if backtick count is odd', () {
      const unclosedStub = '''
Some regular explanation before the diagram.

```mermaid
graph TD
  A["
''';
      final sanitized = MermaidSanitizer.sanitize(unclosedStub);
      expect(sanitized, isNot(contains('```mermaid')));
      expect(sanitized, contains('Some regular explanation before the diagram.'));
    });

    test('Preserves subgraphs, comments, classDefs and styles intact', () {
      const structure = '''
graph TD
  %% This is a comment
  subgraph Cluster1 [Main Pipeline]
    A["Step 1"] --> B["Step 2"]
  end
  classDef accent fill:#f9f,stroke:#333,stroke-width:4px;
  class A accent;
''';
      final sanitized = MermaidSanitizer.sanitize(structure);

      expect(sanitized, contains('%% This is a comment'));
      expect(sanitized, contains('subgraph Cluster1 [Main Pipeline]'));
      expect(sanitized, contains('classDef accent fill:#f9f,stroke:#333,stroke-width:4px;'));
      expect(sanitized, contains('class A accent;'));
    });
  });
}
