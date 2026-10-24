/// Robust sanitizer for Mermaid flowchart diagrams.
/// Fixes common LLM syntax irregularities such as:
/// 1. Unquoted node labels containing parentheses, slashes, brackets or colons (e.g. `D[Inverter (PWM)]` -> `D["Inverter (PWM)"]`).
/// 2. Unclosed edge pipes (e.g. `-->|"text" B` -> `-->|"text"| B`).
/// 3. Unescaped double quotes inside node labels (e.g. `id["Hello "World""]` -> `id["Hello 'World'"]`).
class MermaidSanitizer {
  MermaidSanitizer._();

  static String sanitize(String source) {
    if (source.trim().isEmpty) return source;

    // If source contains an unclosed ```mermaid block, strip the incomplete trailing stub
    var sanitizedSource = source;
    if ('```'.allMatches(sanitizedSource).length % 2 != 0) {
      final unclosedMatch = RegExp(r'```mermaid\b[\s\S]*$').firstMatch(sanitizedSource);
      if (unclosedMatch != null) {
        sanitizedSource = sanitizedSource.substring(0, unclosedMatch.start).trimRight();
      }
    }

    // 1. Fix unclosed pipe edge syntax: A -->|"text" B (missing closing pipe)
    var res = sanitizedSource.replaceAllMapped(
      RegExp(r'(-->\|"[^"]+")(?!\s*\|)(\s+[A-Za-z0-9_]+)'),
      (match) => '${match.group(1)}|${match.group(2)}',
    );

    // Also fix unclosed edge pipes without quotes: A -->|text B
    res = res.replaceAllMapped(
      RegExp(r'(-->\|[A-Za-z0-9_ -]+)(?!\s*\|)(\s+[A-Za-z0-9_]+)'),
      (match) {
        final p1 = match.group(1)!;
        final p2 = match.group(2)!;
        if (!p1.endsWith('|')) {
          return '$p1|$p2';
        }
        return match.group(0)!;
      },
    );

    final lines = res.split('\n');
    final sanitizedLines = <String>[];

    for (final line in lines) {
      var l = line;

      // Don't modify header lines, subgraphs, styling, class declarations or comments
      final trimmed = l.trimLeft();
      if (RegExp(
        r'^(%%|graph\b|flowchart\b|sequenceDiagram\b|classDiagram\b|stateDiagram\b|erDiagram\b|gantt\b|pie\b|mindmap\b|gitGraph\b|subgraph\b|end\b|style\b|classDef\b|class\b|click\b)',
        caseSensitive: false,
      ).hasMatch(trimmed)) {
        sanitizedLines.add(l);
        continue;
      }

      // Cylinder: id[(content)]
      l = l.replaceAllMapped(
        RegExp(r'([A-Za-z0-9_]+)\[\((?!")(.*?)\)\](?=\s*(?:-->|---|-.->|==>|$))'),
        (m) => '${m.group(1)}[("${_cleanInner(m.group(2)!)}")]',
      );

      // Subroutine: id[[content]]
      l = l.replaceAllMapped(
        RegExp(r'([A-Za-z0-9_]+)\[\[(?!")(.*?)\]\](?=\s*(?:-->|---|-.->|==>|$))'),
        (m) => '${m.group(1)}[["${_cleanInner(m.group(2)!)}"]]',
      );

      // Stadium: id([content])
      l = l.replaceAllMapped(
        RegExp(r'([A-Za-z0-9_]+)\(\[(?!")(.*?)\]\)(?=\s*(?:-->|---|-.->|==>|$))'),
        (m) => '${m.group(1)}(["${_cleanInner(m.group(2)!)}"])',
      );

      // Circle: id((content))
      l = l.replaceAllMapped(
        RegExp(r'([A-Za-z0-9_]+)\(\((?!")(.*?)\)\)(?=\s*(?:-->|---|-.->|==>|$))'),
        (m) => '${m.group(1)}(("${_cleanInner(m.group(2)!)}"))',
      );

      // Hexagon: id{{content}}
      l = l.replaceAllMapped(
        RegExp(r'([A-Za-z0-9_]+)\{\{(?!")(.*?)\}\}(?=\s*(?:-->|---|-.->|==>|$))'),
        (m) => '${m.group(1)}{{"${_cleanInner(m.group(2)!)}"}}',
      );

      // Asymmetric: id>content]
      l = l.replaceAllMapped(
        RegExp(r'([A-Za-z0-9_]+)>(?!")(.*?)\](?=\s*(?:-->|---|-.->|==>|$))'),
        (m) => '${m.group(1)}>"${_cleanInner(m.group(2)!)}"]',
      );

      // Rhombus / Diamond: id{content} - avoid matching {{
      l = l.replaceAllMapped(
        RegExp(r'([A-Za-z0-9_]+)\{(?![{"])(.*?)\}(?=\s*(?:-->|---|-.->|==>|$))'),
        (m) => '${m.group(1)}{"${_cleanInner(m.group(2)!)}"}',
      );

      // Rectangle: id[content] - avoid matching [[ or [( or already quoted ["
      l = l.replaceAllMapped(
        RegExp(r'([A-Za-z0-9_]+)\[(?![\[\("])(.*?)[\]](?=\s*(?:-->|---|-.->|==>|$))'),
        (m) => '${m.group(1)}["${_cleanInner(m.group(2)!)}"]',
      );

      // Repair truncated node definitions e.g. A[" or ["
      if (RegExp(r'\[\s*"[^"]*$').hasMatch(trimmed)) {
        l = '${l.trimRight()}"]';
      } else if ('"'.allMatches(trimmed).length % 2 != 0) {
        l = '${l.trimRight()}"';
      }

      sanitizedLines.add(l);
    }

    return sanitizedLines.join('\n');
  }

  static String _cleanInner(String content) {
    var cleaned = content.trim();
    if (cleaned.startsWith('"') && cleaned.endsWith('"') && cleaned.length >= 2) {
      cleaned = cleaned.substring(1, cleaned.length - 1);
    }
    return cleaned.replaceAll('"', "'");
  }
}
