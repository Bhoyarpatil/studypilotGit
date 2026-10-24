/// Result of structural validation and repair of a Mermaid diagram.
class MermaidValidationResult {
  final bool isValid;
  final bool isRepairable;
  final bool isAmbiguousOrTruncated;
  final String? repairedSource;
  final List<String> issues;

  const MermaidValidationResult({
    required this.isValid,
    required this.isRepairable,
    this.isAmbiguousOrTruncated = false,
    this.repairedSource,
    this.issues = const [],
  });
}

/// Robust sanitizer and structural validator for Mermaid flowchart diagrams.
/// Fixes common LLM syntax irregularities such as:
/// 1. Unquoted node labels containing parentheses, slashes, brackets or colons (e.g. `D[Inverter (PWM)]` -> `D["Inverter (PWM)"]`).
/// 2. Unclosed edge pipes (e.g. `-->|"text" B` -> `-->|"text"| B`).
/// 3. Malformed edges with extra natural-language tokens between closing pipe and destination node
///    (e.g. `CPU -->|Fetches| instruction| Cache` -> `CPU -->|Fetches| Cache`).
/// 4. Unescaped double quotes inside node labels (e.g. `id["Hello "World""]` -> `id["Hello 'World'"]`).
/// 5. Truncated node definitions and unclosed code fences.
class MermaidSanitizer {
  MermaidSanitizer._();

  static bool _isControlOrHeaderLine(String trimmed) {
    return RegExp(
      r'^(%%|graph\b|flowchart\b|sequenceDiagram\b|classDiagram\b|stateDiagram\b|erDiagram\b|gantt\b|pie\b|mindmap\b|gitGraph\b|subgraph\b|end\b|style\b|classDef\b|class\b|click\b)',
      caseSensitive: false,
    ).hasMatch(trimmed);
  }

  /// Performs structural validation of Mermaid diagrams to identify syntax defects,
  /// repairability, or truncation/ambiguity.
  static MermaidValidationResult validate(String source) {
    if (source.trim().isEmpty) {
      return const MermaidValidationResult(isValid: true, isRepairable: false);
    }

    // Check code fence matching
    if ('```'.allMatches(source).length % 2 != 0) {
      return const MermaidValidationResult(
        isValid: false,
        isRepairable: false,
        isAmbiguousOrTruncated: true,
        issues: ['Unclosed code fence'],
      );
    }

    final lines = source.split('\n');
    final declaredNodeIds = <String>{};
    final nodeDefRegex = RegExp(r'^\s*([A-Za-z0-9_]+)\s*(?:\[|\(|\{|\>|"|\x27)');
    for (final line in lines) {
      final trimmed = line.trim();
      if (_isControlOrHeaderLine(trimmed)) continue;
      final m = nodeDefRegex.firstMatch(trimmed);
      if (m != null) {
        declaredNodeIds.add(m.group(1)!);
      }
    }

    final issues = <String>[];
    var hasRepairableIssue = false;
    var isAmbiguousOrTruncated = false;

    for (final line in lines) {
      final trimmed = line.trim();
      if (_isControlOrHeaderLine(trimmed) || trimmed.isEmpty) continue;

      // Check for truncated node quote: e.g. A["
      if (RegExp(r'\[\s*"[^"]*$').hasMatch(trimmed) ||
          ('"' .allMatches(trimmed).length % 2 != 0 && !trimmed.contains('-->'))) {
        hasRepairableIssue = true;
        issues.add('Truncated node label quote in line: $trimmed');
        continue;
      }

      // Check for truncated edge: line ends with an edge connector e.g. A -->
      if (RegExp(r'(?:-->|---|-.->|-.-|==>|==|--o|--x|<-->|o--o|x--x)\s*$').hasMatch(trimmed)) {
        isAmbiguousOrTruncated = true;
        issues.add('Truncated edge connector without destination: $trimmed');
        continue;
      }

      // Check for edge with pipe label
      final pipeEdgeMatch = RegExp(
        r'^(\s*[A-Za-z0-9_]+(?:\s*(?:\[.*?\]|\(.*?\)|"\{.*?\}|">.*?\]))?\s*(?:-->|---|-.->|-.-|==>|==|--o|--x|<-->|o--o|x--x)\s*\|[^|\r\n]+\|)([\s\S]*)$',
      ).firstMatch(trimmed);

      if (pipeEdgeMatch != null) {
        final remainder = pipeEdgeMatch.group(2)!.trim();
        if (remainder.isEmpty) {
          // Truncated: A -->|label| with no destination
          isAmbiguousOrTruncated = true;
          issues.add('Missing destination after labeled edge: $trimmed');
          continue;
        }

        if (remainder.contains('|')) {
          final lastPipeIdx = remainder.lastIndexOf('|');
          final afterLastPipe = remainder.substring(lastPipeIdx + 1).trim();
          if (afterLastPipe.isEmpty) {
            // Line ends with a pipe: e.g. A -->|label| instruction|
            isAmbiguousOrTruncated = true;
            issues.add('Truncated malformed edge ending in pipe: $trimmed');
          } else {
            // Destination node exists after last pipe
            hasRepairableIssue = true;
            issues.add('Malformed edge with extra pipe tokens: $trimmed');
          }
          continue;
        }

        // Remainder has no pipe: check if multiple words
        final tokens = remainder.split(RegExp(r'\s+'));
        if (tokens.length > 1) {
          final lastToken = tokens.last;
          final lastIdM = RegExp(r'^([A-Za-z0-9_]+)').firstMatch(lastToken);
          if (lastIdM != null && declaredNodeIds.contains(lastIdM.group(1)!)) {
            hasRepairableIssue = true;
            issues.add('Malformed edge with extra natural language words before destination: $trimmed');
          } else {
            // Ambiguous destination
            isAmbiguousOrTruncated = true;
            issues.add('Ambiguous multi-word edge destination: $trimmed');
          }
        }
      }
    }

    final isValid = issues.isEmpty;
    final isRepairable = !isValid && !isAmbiguousOrTruncated && hasRepairableIssue;

    String? repairedSource;
    if (isRepairable) {
      repairedSource = repairEdges(source);
    }

    return MermaidValidationResult(
      isValid: isValid,
      isRepairable: isRepairable,
      isAmbiguousOrTruncated: isAmbiguousOrTruncated,
      repairedSource: repairedSource,
      issues: issues,
    );
  }

  /// Safely repairs unambiguous malformed Mermaid edge statements where extra
  /// natural language tokens or extra pipes were inserted between the edge label
  /// and the destination node.
  static String repairEdges(String source) {
    if (source.trim().isEmpty) return source;

    final lines = source.split('\n');

    // 1. Collect all declared node IDs in the diagram
    final declaredNodeIds = <String>{};
    final nodeDefRegex = RegExp(r'^\s*([A-Za-z0-9_]+)\s*(?:\[|\(|\{|\>|"|\x27)');
    for (final line in lines) {
      final trimmed = line.trim();
      if (_isControlOrHeaderLine(trimmed)) continue;
      final m = nodeDefRegex.firstMatch(trimmed);
      if (m != null) {
        declaredNodeIds.add(m.group(1)!);
      }
    }

    // 2. Also collect node IDs from clean edge statements
    final cleanEdgeRegex = RegExp(r'([A-Za-z0-9_]+)\s*(?:-->|---|-.->|-.-|==>|==|--o|--x|<-->|o--o|x--x)');
    for (final line in lines) {
      final trimmed = line.trim();
      if (_isControlOrHeaderLine(trimmed)) continue;
      final m = cleanEdgeRegex.firstMatch(trimmed);
      if (m != null) {
        declaredNodeIds.add(m.group(1)!);
      }
    }

    // 3. Process each line
    final repairedLines = <String>[];
    for (final line in lines) {
      var l = line;
      final trimmed = l.trim();
      if (_isControlOrHeaderLine(trimmed)) {
        repairedLines.add(l);
        continue;
      }

      // Check for malformed labeled edge:
      // Prefix: Source [optional shape] Connector |Label|
      // Remainder: extra tokens + destination
      final malformedMatch = RegExp(
        r'^(\s*[A-Za-z0-9_]+(?:\s*(?:\[.*?\]|\(.*?\)|"\{.*?\}|">.*?\]))?\s*(?:-->|---|-.->|-.-|==>|==|--o|--x|<-->|o--o|x--x)\s*\|[^|\r\n]+\|)([\s\S]+)$',
      ).firstMatch(l);

      if (malformedMatch != null) {
        final prefix = malformedMatch.group(1)!;
        final remainder = malformedMatch.group(2)!;

        // If remainder contains one or more extra pipes: e.g. " instruction| Cache" or " data| to| CPU"
        if (remainder.contains('|')) {
          final lastPipeIndex = remainder.lastIndexOf('|');
          final afterLastPipe = remainder.substring(lastPipeIndex + 1).trim();

          if (afterLastPipe.isNotEmpty) {
            final destMatch = RegExp(
              r'^([A-Za-z0-9_]+(?:\s*(?:\[.*?\]|\(.*?\)|"\{.*?\}|">.*?\]))?)([\s\S]*)$',
            ).firstMatch(afterLastPipe);

            if (destMatch != null && destMatch.group(1) != null) {
              final destNode = destMatch.group(1)!;
              final trailing = destMatch.group(2) ?? '';
              l = '$prefix $destNode$trailing';
            }
          }
        } else {
          // If remainder does not contain a pipe, check if it contains extra tokens before a known destination node
          final tokens = remainder.trim().split(RegExp(r'\s+'));
          if (tokens.length > 1) {
            final lastToken = tokens.last;
            final lastNodeIdMatch = RegExp(r'^([A-Za-z0-9_]+)').firstMatch(lastToken);
            if (lastNodeIdMatch != null) {
              final candidateId = lastNodeIdMatch.group(1)!;
              if (declaredNodeIds.contains(candidateId)) {
                final precedingAreNodes = tokens.sublist(0, tokens.length - 1).any((t) {
                  final idM = RegExp(r'^([A-Za-z0-9_]+)').firstMatch(t);
                  return idM != null && declaredNodeIds.contains(idM.group(1)!);
                });
                if (!precedingAreNodes) {
                  l = '$prefix $lastToken';
                }
              }
            }
          }
        }
      }

      repairedLines.add(l);
    }

    return repairedLines.join('\n');
  }

  /// Sanitizes Mermaid diagrams by executing the full validation and repair pipeline:
  /// 1. Strips incomplete unclosed code fences
  /// 2. Fixes unclosed edge pipes and quotes
  /// 3. Normalizes and quotes special character node labels across all shapes
  /// 4. Structurally validates edges and repairs unambiguous malformed edge syntax
  /// 5. Validates again to ensure only valid Mermaid is emitted.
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

    final rawLines = sanitizedSource.split('\n');
    final processedLines = <String>[];
    for (final line in rawLines) {
      var l = line;
      final trimmed = l.trim();
      if (!_isControlOrHeaderLine(trimmed)) {
        final arrowMatch = RegExp(r'(?:-->|---|-.->|-.-|==>|==|--o|--x|<-->|o--o|x--x)').firstMatch(l);
        if (arrowMatch != null) {
          final afterArrow = l.substring(arrowMatch.end);
          final pipeCount = '|'.allMatches(afterArrow).length;
          if (pipeCount == 1) {
            // Exactly one pipe after arrow => unclosed edge pipe e.g. -->|"text" B or -->|text B
            l = l.replaceAllMapped(
              RegExp(r'((?:-->|---|-.->|-.-|==>|==|--o|--x|<-->|o--o|x--x)\s*\|(?:"[^"]*"|[^|\r\n]+?))\s+([A-Za-z0-9_]+(?:\s*(?:\[.*?\]|\(.*?\)|"\{.*?\}|">.*?\]))?)$'),
              (m) => '${m.group(1)}| ${m.group(2)}',
            );
          }
        }
      }
      processedLines.add(l);
    }

    final lines = processedLines;
    final sanitizedLines = <String>[];

    for (final line in lines) {
      var l = line;

      // Don't modify header lines, subgraphs, styling, class declarations or comments
      final trimmed = l.trimLeft();
      if (_isControlOrHeaderLine(trimmed)) {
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

    final sanitizedOutput = sanitizedLines.join('\n');

    // Structural Edge Validation & Safe Repair Pipeline:
    final validation = validate(sanitizedOutput);
    if (validation.isValid) {
      return sanitizedOutput;
    }

    if (validation.isRepairable) {
      final repaired = repairEdges(sanitizedOutput);
      final reValidation = validate(repaired);
      if (reValidation.isValid || !reValidation.isAmbiguousOrTruncated) {
        return repaired;
      }
    }

    // If ambiguous or truncated: do NOT invent content. Return un-invented source so safe fallback handles it.
    return sanitizedOutput;
  }

  static String _cleanInner(String content) {
    var cleaned = content.trim();
    if (cleaned.startsWith('"') && cleaned.endsWith('"') && cleaned.length >= 2) {
      cleaned = cleaned.substring(1, cleaned.length - 1);
    }
    return cleaned.replaceAll('"', "'");
  }
}
