import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:devzees_edutechai_client/core/utils/mermaid_sanitizer.dart';
import 'package:devzees_edutechai_client/presentation/pages/learning/widgets/workspace/mermaid_web_view.dart';

void main() {
  group('Mermaid Edge Syntax Validation & Safe Repair Regression Tests', () {
    // 1. Valid normal edge: CPU --> Cache
    test('1. Valid normal edge remains unchanged and validates as valid', () {
      const diagram = '''graph TD
    CPU --> Cache''';

      final validation = MermaidSanitizer.validate(diagram);
      expect(validation.isValid, isTrue);
      expect(validation.isRepairable, isFalse);

      final sanitized = MermaidSanitizer.sanitize(diagram);
      expect(sanitized, contains('CPU --> Cache'));
    });

    // 2. Valid labeled edge: CPU -->|Fetches| Cache
    test('2. Valid labeled edge remains unchanged and validates as valid', () {
      const diagram = '''graph TD
    CPU -->|Fetches| Cache''';

      final validation = MermaidSanitizer.validate(diagram);
      expect(validation.isValid, isTrue);
      expect(validation.isRepairable, isFalse);

      final sanitized = MermaidSanitizer.sanitize(diagram);
      expect(sanitized, contains('CPU -->|Fetches| Cache'));
    });

    // 3. The malformed edge: CPU -->|Fetches| instruction| Cache
    test('3. Malformed edge with extra natural language tokens is safely repaired', () {
      const diagram = '''graph TD
    CPU -->|Fetches| instruction| Cache''';

      final validation = MermaidSanitizer.validate(diagram);
      expect(validation.isValid, isFalse);
      expect(validation.isRepairable, isTrue);

      final sanitized = MermaidSanitizer.sanitize(diagram);
      expect(sanitized, contains('CPU -->|Fetches| Cache'));
      expect(sanitized, isNot(contains('instruction|')));

      // Repaired diagram must validate as valid
      final postValidation = MermaidSanitizer.validate(sanitized);
      expect(postValidation.isValid, isTrue);
    });

    // 4. All malformed examples from the provided diagram
    test('4. All malformed examples from the provided diagram are safely repaired', () {
      const fullMalformedDiagram = '''graph TD
    CPU["CPU\\n(Control Unit, ALU, Registers)"]
    Cache["Cache\\n(L1, L2)"]
    RAM["RAM\\n(Main Memory)"]
    Disk["Disk\\n(Secondary Storage)"]
    IO["I/O Devices\\n(Keyboard, Display, Network)"]
    Bus["System Bus\\n(Address, Data, Control)"]

    CPU -->|Fetches| instruction| Cache
    Cache -->|Cache| hit| RAM
    Cache -->|Cache| miss| RAM
    CPU -->|Reads/Writes| RAM
    RAM -->|Stores| program/data| Disk
    CPU -->|Handles| I/O via| Bus
    Bus -->|Transfers| data| IO
    IO -->|Provides| data| to| CPU''';

      final sanitized = MermaidSanitizer.sanitize(fullMalformedDiagram);

      // Verify node definitions preserved with labels
      expect(sanitized, contains('CPU["CPU\\n(Control Unit, ALU, Registers)"]'));
      expect(sanitized, contains('Cache["Cache\\n(L1, L2)"]'));
      expect(sanitized, contains('RAM["RAM\\n(Main Memory)"]'));
      expect(sanitized, contains('Disk["Disk\\n(Secondary Storage)"]'));
      expect(sanitized, contains('IO["I/O Devices\\n(Keyboard, Display, Network)"]'));
      expect(sanitized, contains('Bus["System Bus\\n(Address, Data, Control)"]'));

      // Verify each edge is repaired according to structural rules
      expect(sanitized, contains('CPU -->|Fetches| Cache'));
      expect(sanitized, contains('Cache -->|Cache| RAM'));
      expect(sanitized, contains('CPU -->|Reads/Writes| RAM'));
      expect(sanitized, contains('RAM -->|Stores| Disk'));
      expect(sanitized, contains('CPU -->|Handles| Bus'));
      expect(sanitized, contains('Bus -->|Transfers| IO'));
      expect(sanitized, contains('IO -->|Provides| CPU'));

      // Verify all malformed fragments are gone
      expect(sanitized, isNot(contains('instruction|')));
      expect(sanitized, isNot(contains('hit|')));
      expect(sanitized, isNot(contains('miss|')));
      expect(sanitized, isNot(contains('program/data|')));
      expect(sanitized, isNot(contains('I/O via|')));
      expect(sanitized, isNot(contains('data|')));
      expect(sanitized, isNot(contains('to| CPU')));

      // Verify final sanitized diagram is structurally valid
      final validation = MermaidSanitizer.validate(sanitized);
      expect(validation.isValid, isTrue);
    });

    // 5. Valid labels containing words such as "Cache hit", "Cache miss", "Provides data to CPU"
    test('5. Valid multi-word labels remain intact and unchanged', () {
      const diagram = '''graph TD
    Cache -->|Cache hit| RAM
    Cache -->|Cache miss| RAM
    IO -->|Provides data to CPU| CPU
    Cache -->|"Cache hit"| RAM
    Cache -->|"Cache miss"| RAM''';

      final validation = MermaidSanitizer.validate(diagram);
      expect(validation.isValid, isTrue);

      final sanitized = MermaidSanitizer.sanitize(diagram);
      expect(sanitized, contains('Cache -->|Cache hit| RAM'));
      expect(sanitized, contains('Cache -->|Cache miss| RAM'));
      expect(sanitized, contains('IO -->|Provides data to CPU| CPU'));
      expect(sanitized, contains('Cache -->|"Cache hit"| RAM'));
      expect(sanitized, contains('Cache -->|"Cache miss"| RAM'));
    });

    // 6. Valid node labels containing parentheses, brackets, slashes, colons, mathematical expressions
    test('6. Valid node labels with complex symbols are properly handled and quoted', () {
      const diagram = '''graph TD
    A[Node (Detail)] --> B[Node [Detail]]
    B --> C[Node / Slashes]
    C --> D[Status: Running & OK]
    D --> E[E = mc^2]
    E --> F[x > y & z < w]''';

      final sanitized = MermaidSanitizer.sanitize(diagram);
      expect(sanitized, contains('A["Node (Detail)"]'));
      expect(sanitized, contains('B["Node [Detail]"]'));
      expect(sanitized, contains('C["Node / Slashes"]'));
      expect(sanitized, contains('D["Status: Running & OK"]'));
      expect(sanitized, contains('E["E = mc^2"]'));
      expect(sanitized, contains('F["x > y & z < w"]'));

      // If already quoted, must not be double quoted
      const alreadyQuoted = '''graph TD
    A["Node (Detail)"] --> B["Node [Detail]"]
    B --> C["Node: Detail / Formula"]''';
      final sanitizedQuoted = MermaidSanitizer.sanitize(alreadyQuoted);
      expect(sanitizedQuoted, contains('A["Node (Detail)"]'));
      expect(sanitizedQuoted, contains('B["Node [Detail]"]'));
      expect(sanitizedQuoted, contains('C["Node: Detail / Formula"]'));
      expect(sanitizedQuoted, isNot(contains('[""')));
    });

    // 7. Truncated Mermaid: graph TD \n A["
    test('7. Truncated Mermaid node definition is safely repaired by closing quote', () {
      const truncatedNode = '''graph TD
    A["''';

      final sanitized = MermaidSanitizer.sanitize(truncatedNode);
      expect(sanitized, contains('A[""]'));

      // Truncated edge connector without destination is flagged as ambiguous/truncated
      const truncatedEdge = '''graph TD
    CPU -->|Fetches|''';
      final edgeValidation = MermaidSanitizer.validate(truncatedEdge);
      expect(edgeValidation.isValid, isFalse);
      expect(edgeValidation.isAmbiguousOrTruncated, isTrue);
      expect(edgeValidation.isRepairable, isFalse);
    });

    // 8. Unclosed code fence
    test('8. Incomplete unclosed mermaid code fence is stripped', () {
      const unclosedStub = '''
Explanation before diagram.

```mermaid
graph TD
    A["Incomplete
''';

      final sanitized = MermaidSanitizer.sanitize(unclosedStub);
      expect(sanitized, isNot(contains('```mermaid')));
      expect(sanitized, contains('Explanation before diagram.'));
    });

    // 9. A valid complex diagram must remain unchanged
    test('9. A valid complex diagram remains unchanged', () {
      const complexDiagram = '''graph TD
    %% Comment line
    subgraph Storage [Storage Subsystem]
        Disk["Hard Disk Drive"]
        SSD["Solid State Drive"]
    end
    CPU["Host CPU"] -->|PCIe Gen 4| Storage
    classDef storageStyle fill:#1e293b,stroke:#3b82f6,stroke-width:2px;
    class Storage storageStyle;''';

      final sanitized = MermaidSanitizer.sanitize(complexDiagram);
      expect(sanitized, contains('%% Comment line'));
      expect(sanitized, contains('subgraph Storage [Storage Subsystem]'));
      expect(sanitized, contains('Disk["Hard Disk Drive"]'));
      expect(sanitized, contains('SSD["Solid State Drive"]'));
      expect(sanitized, contains('CPU["Host CPU"] -->|PCIe Gen 4| Storage'));
      expect(sanitized, contains('classDef storageStyle fill:#1e293b,stroke:#3b82f6,stroke-width:2px;'));
      expect(sanitized, contains('class Storage storageStyle;'));
    });

    // 10. Verify the exact malformed diagram no longer reaches MermaidWebView in invalid form
    testWidgets('10. Exact malformed diagram is sanitized before reaching MermaidWebView and widget renders', (tester) async {
      const rawMalformedDiagram = '''graph TD
    CPU["CPU\\n(Control Unit, ALU, Registers)"]
    Cache["Cache\\n(L1, L2)"]
    RAM["RAM\\n(Main Memory)"]
    Disk["Disk\\n(Secondary Storage)"]
    IO["I/O Devices\\n(Keyboard, Display, Network)"]
    Bus["System Bus\\n(Address, Data, Control)"]

    CPU -->|Fetches| instruction| Cache
    Cache -->|Cache| hit| RAM
    Cache -->|Cache| miss| RAM
    CPU -->|Reads/Writes| RAM
    RAM -->|Stores| program/data| Disk
    CPU -->|Handles| I/O via| Bus
    Bus -->|Transfers| data| IO
    IO -->|Provides| data| to| CPU''';

      // Pass raw diagram through sanitizer
      final cleanDiagram = MermaidSanitizer.sanitize(rawMalformedDiagram);

      // Verify the code no longer has invalid edge syntax
      expect(cleanDiagram, isNot(contains('instruction| Cache')));
      expect(cleanDiagram, isNot(contains('hit| RAM')));
      expect(cleanDiagram, isNot(contains('miss| RAM')));
      expect(cleanDiagram, isNot(contains('program/data| Disk')));
      expect(cleanDiagram, isNot(contains('I/O via| Bus')));
      expect(cleanDiagram, isNot(contains('data| IO')));
      expect(cleanDiagram, isNot(contains('data| to| CPU')));

      // Build MermaidWebView with sanitized code
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: MermaidWebView(code: cleanDiagram),
          ),
        ),
      );
      await tester.pump();

      // Verify MermaidWebView is mounted without errors
      expect(find.byType(MermaidWebView), findsOneWidget);

      // Also verify buildHtml contains the structural validation and safe repair routines
      final html = MermaidWebView.buildHtml(rawMalformedDiagram);
      expect(html, contains('repairMermaidEdges'));
      expect(html, contains('mermaid.parse'));
      expect(html, contains('showFallbackCard'));
      expect(html, contains('fallback-card'));
    });
  });
}
