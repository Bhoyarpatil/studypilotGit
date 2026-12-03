"""
EduTechAI — Lightweight Mermaid Syntax Sanitization Utilities

Extracted from export_service.py so session_manager and agents can sanitize
Mermaid diagrams without importing heavy PDF/export dependencies (xhtml2pdf, reportlab).
"""

from __future__ import annotations

import re

_MERMAID_KEYWORDS = (
    r"graph\s+[A-Z]{2}",
    r"flowchart\s+[A-Z]{2}",
    r"sequenceDiagram",
    r"classDiagram",
    r"stateDiagram(?:-v2)?",
    r"erDiagram",
    r"gantt",
    r"pie",
    r"mindmap",
    r"gitGraph",
)
_MERMAID_KEYWORDS_RE = "|".join(_MERMAID_KEYWORDS)

_HEADER_RE = re.compile(
    r"^(%%|graph\b|flowchart\b|sequenceDiagram\b|classDiagram\b|stateDiagram\b|erDiagram\b|gantt\b|pie\b|mindmap\b|gitGraph\b|subgraph\b|end\b|style\b|classDef\b|class\b|click\b)",
    re.IGNORECASE,
)


def _clean_mermaid_inner_label(s: str) -> str:
    cleaned = s.strip()
    if cleaned.startswith('"') and cleaned.endswith('"') and len(cleaned) >= 2:
        inner = cleaned[1:-1]
        cleaned = inner.replace('"', "'")
    else:
        cleaned = cleaned.replace('"', "'")
    return cleaned


def _sanitize_single_mermaid_block(source: str) -> str:
    if not source or not source.strip():
        return source

    # 1. Fix unclosed pipe edge syntax: A -->|"text" B (missing closing pipe)
    res = re.sub(r'(-->\|"[^"]+")(?!\s*\|)(\s+[A-Za-z0-9_]+)', r'\1|\2', source)
    res = re.sub(
        r'(-->\|[A-Za-z0-9_ -]+)(?!\s*\|)(\s+[A-Za-z0-9_]+)',
        lambda m: f"{m.group(1)}|{m.group(2)}" if not m.group(1).endswith('|') else m.group(0),
        res,
    )

    lines = res.split('\n')
    sanitized_lines = []

    for line in lines:
        l = line
        trimmed = l.lstrip()
        if _HEADER_RE.match(trimmed):
            sanitized_lines.append(l)
            continue

        # Cylinder: id[(content)]
        l = re.sub(
            r'([A-Za-z0-9_]+)\[\((?!")(.*?)\)\](?=\s*(?:-->|---|-.->|==>|$))',
            lambda m: f'{m.group(1)}[("{_clean_mermaid_inner_label(m.group(2))}")]',
            l,
        )
        # Subroutine: id[[content]]
        l = re.sub(
            r'([A-Za-z0-9_]+)\[\[(?!")(.*?)\]\](?=\s*(?:-->|---|-.->|==>|$))',
            lambda m: f'{m.group(1)}[["{_clean_mermaid_inner_label(m.group(2))}"]]',
            l,
        )
        # Stadium: id([content])
        l = re.sub(
            r'([A-Za-z0-9_]+)\(\[(?!")(.*?)\]\)(?=\s*(?:-->|---|-.->|==>|$))',
            lambda m: f'{m.group(1)}(["{_clean_mermaid_inner_label(m.group(2))}"])',
            l,
        )
        # Circle: id((content))
        l = re.sub(
            r'([A-Za-z0-9_]+)\(\((?!")(.*?)\)\)(?=\s*(?:-->|---|-.->|==>|$))',
            lambda m: f'{m.group(1)}(("{_clean_mermaid_inner_label(m.group(2))}"))',
            l,
        )
        # Hexagon: id{{content}}
        l = re.sub(
            r'([A-Za-z0-9_]+)\{\{(?!")(.*?)\}\}(?=\s*(?:-->|---|-.->|==>|$))',
            lambda m: f'{m.group(1)}{{{{"{_clean_mermaid_inner_label(m.group(2))}"}}}}',
            l,
        )
        # Asymmetric: id>content]
        l = re.sub(
            r'([A-Za-z0-9_]+)>(?!")(.*?)\](?=\s*(?:-->|---|-.->|==>|$))',
            lambda m: f'{m.group(1)}>"{_clean_mermaid_inner_label(m.group(2))}"]',
            l,
        )
        # Rhombus / Diamond: id{content} - avoid matching {{
        l = re.sub(
            r'([A-Za-z0-9_]+)\{(?![{"])(.*?)\}(?=\s*(?:-->|---|-.->|==>|$))',
            lambda m: f'{m.group(1)}{{"{_clean_mermaid_inner_label(m.group(2))}"}}',
            l,
        )
        # Rectangle: id[content] - avoid matching [[ or [( or already quoted ["
        l = re.sub(
            r'([A-Za-z0-9_]+)\[(?![\[\("])(.*?)[\]](?=\s*(?:-->|---|-.->|==>|$))',
            lambda m: f'{m.group(1)}["{_clean_mermaid_inner_label(m.group(2))}"]',
            l,
        )

        # Repair truncated node definitions e.g. A[" or ["
        if re.search(r'\[\s*"[^"]*$', trimmed):
            l = l.rstrip() + '"]'
        elif trimmed.count('"') % 2 != 0:
            l = l.rstrip() + '"'

        sanitized_lines.append(l)

    return '\n'.join(sanitized_lines)


def _sanitize_mermaid_syntax(m_code: str) -> str:
    """Fix LLM hallucinated unclosed pipe strings and unquoted node shapes in Mermaid diagrams."""
    if not m_code:
        return m_code
    if "```mermaid" in m_code:
        # First sanitize all complete blocks
        res = re.sub(
            r'(```mermaid\s*\n)([\s\S]*?)(```)',
            lambda m: f"{m.group(1)}{_sanitize_single_mermaid_block(m.group(2))}\n{m.group(3)}",
            m_code,
        )
        # If an unclosed ```mermaid block remains, safely strip the broken incomplete stub
        if res.count("```") % 2 != 0:
            unclosed_match = re.search(r'```mermaid\b[\s\S]*$', res)
            if unclosed_match:
                res = res[:unclosed_match.start()].rstrip()
        return res
    return _sanitize_single_mermaid_block(m_code)
