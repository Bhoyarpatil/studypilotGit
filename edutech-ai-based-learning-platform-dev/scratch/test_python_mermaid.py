import re

def _clean_inner(s: str) -> str:
    cleaned = s.strip()
    if cleaned.startswith('"') and cleaned.endswith('"') and len(cleaned) >= 2:
        inner = cleaned[1:-1]
        cleaned = inner.replace('"', "'")
    else:
        cleaned = cleaned.replace('"', "'")
    return cleaned

def _sanitize_single_mermaid_diagram(source: str) -> str:
    if not source or not source.strip():
        return source

    # 1. Fix unclosed pipe edge syntax: A -->|"text" B (missing closing pipe)
    res = re.sub(r'(-->\|"[^"]+")(?!\s*\|)(\s+[A-Za-z0-9_]+)', r'\1|\2', source)
    
    lines = res.split('\n')
    sanitized_lines = []

    header_re = re.compile(
        r'^(%%|graph\b|flowchart\b|sequenceDiagram\b|classDiagram\b|stateDiagram\b|erDiagram\b|gantt\b|pie\b|mindmap\b|gitGraph\b|subgraph\b|end\b|style\b|classDef\b|class\b|click\b)',
        re.IGNORECASE
    )

    for line in lines:
        l = line
        trimmed = l.lstrip()
        if header_re.match(trimmed):
            sanitized_lines.append(l)
            continue

        # Cylinder: id[(content)]
        l = re.sub(
            r'([A-Za-z0-9_]+)\[\((?!")([^\)]+)\)\]',
            lambda m: f'{m.group(1)}[("{_clean_inner(m.group(2))}")]',
            l
        )

        # Subroutine: id[[content]]
        l = re.sub(
            r'([A-Za-z0-9_]+)\[\[(?!")([^\]]+)\]\]',
            lambda m: f'{m.group(1)}[["{_clean_inner(m.group(2))}"]]',
            l
        )

        # Stadium: id([content])
        l = re.sub(
            r'([A-Za-z0-9_]+)\(\[(?!")([^\]]+)\]\)',
            lambda m: f'{m.group(1)}(["{_clean_inner(m.group(2))}"])',
            l
        )

        # Circle: id((content))
        l = re.sub(
            r'([A-Za-z0-9_]+)\(\((?!")([^\)]+)\)\)',
            lambda m: f'{m.group(1)}((("{_clean_inner(m.group(2))}")))',
            l
        )

        # Hexagon: id{{content}}
        l = re.sub(
            r'([A-Za-z0-9_]+)\{\{(?!")([^\}]+)\}\}',
            lambda m: f'{m.group(1)}{{("{_clean_inner(m.group(2))}")}}',
            l
        )

        # Asymmetric: id>content]
        l = re.sub(
            r'([A-Za-z0-9_]+)>(?!")([^\]]+)\]',
            lambda m: f'{m.group(1)}>"${_clean_inner(m.group(2))}"]',
            l
        )

        # Rhombus / Diamond: id{content} - avoid matching {{
        l = re.sub(
            r'([A-Za-z0-9_]+)\{(?![{"])(\s*[^\}]+)\}',
            lambda m: f'{m.group(1)}{{"{_clean_inner(m.group(2))}"}}',
            l
        )

        # Rectangle: id[content] - avoid matching [[ or [( or already quoted ["
        l = re.sub(
            r'([A-Za-z0-9_]+)\[(?![\[\("])(\s*[^\]]+)\]',
            lambda m: f'{m.group(1)}["{_clean_inner(m.group(2))}"]',
            l
        )

        sanitized_lines.append(l)

    return '\n'.join(sanitized_lines)

test_input = '''graph TD
    A[VFD Controller] --> B[Voltage Ramp]
    A --> C[Frequency Ramp]
    B --> D[Inverter (PWM)]
    C --> D
    D --> E[(DC Bus)]
    E --> F([Induction Motor])
    F --> G[Current Sensor]
    G -->|"Feedback (V/Hz)" A
'''

sanitized = _sanitize_single_mermaid_diagram(test_input)
print("Sanitized:")
print(sanitized)
