const fs = require('fs');
const vm = require('vm');

const code = fs.readFileSync('scratch/mermaid.min.js', 'utf8');
const win = {
  addEventListener: () => {},
  removeEventListener: () => {},
  document: {
    createElement: () => ({ setAttribute: () => {}, appendChild: () => {}, style: {} }),
    head: { appendChild: () => {} },
    body: { appendChild: () => {} },
    compatMode: 'CSS1Compat',
    nodeType: 9
  },
  navigator: { userAgent: 'node' },
  console: console,
  setTimeout: setTimeout,
  clearTimeout: clearTimeout,
  Error: Error, Object: Object, Array: Array, String: String, Number: Number, Boolean: Boolean, RegExp: RegExp, Math: Math, Date: Date, Promise: Promise, Map: Map, Set: Set,
  structuredClone: (o) => JSON.parse(JSON.stringify(o)),
  Element: class Element {},
  HTMLTemplateElement: class HTMLTemplateElement {},
  Node: { ELEMENT_NODE: 1, DOCUMENT_NODE: 9 },
  DOMParser: class DOMParser {
    parseFromString() {
      return { body: { childNodes: [] } };
    }
  }
};
win.window = win;
win.self = win;
win.globalThis = win;

vm.createContext(win);
vm.runInContext(code, win);

const mermaid = win.mermaid;
mermaid.initialize({
  startOnLoad: false,
  securityLevel: 'loose'
});

function sanitizeMermaid(source) {
  if (!source) return source;

  // 1. Fix unclosed pipe edge syntax: A -->|"text" B (missing closing pipe before next node)
  let res = source.replace(/(-->\|"[^"]+")(?!\s*\|)(\s+[A-Za-z0-9_]+)/g, '$1|$2');

  const lines = res.split('\n');
  const sanitizedLines = lines.map(line => {
    let l = line;
    // Don't modify header lines, subgraphs, styling, or class declarations
    if (/^\s*(graph|flowchart|sequenceDiagram|classDiagram|stateDiagram|erDiagram|gantt|pie|mindmap|gitGraph|subgraph|end|style|classDef|class|click)\b/i.test(l)) {
      return l;
    }

    // Cylinder: id[(content)]
    l = l.replace(/([A-Za-z0-9_]+)\[\((?!")([^\)]+)\)\]/g, '$1[("$2")]');
    // Subroutine: id[[content]]
    l = l.replace(/([A-Za-z0-9_]+)\[\[(?!")([^\]]+)\]\]/g, '$1[["$2"]]');
    // Stadium: id([content])
    l = l.replace(/([A-Za-z0-9_]+)\(\[(?!")([^\]]+)\]\)/g, '$1(["$2"])');
    // Circle: id((content))
    l = l.replace(/([A-Za-z0-9_]+)\(\((?!")([^\)]+)\)\)/g, '$1(("$2"))');
    // Hexagon: id{{content}}
    l = l.replace(/([A-Za-z0-9_]+)\{\{(?!")([^\}]+)\}\}/g, '$1{{"$2"}}');
    // Asymmetric: id>content]
    l = l.replace(/([A-Za-z0-9_]+)>(?!")([^\]]+)\]/g, '$1>"$2"]');
    // Rhombus / Diamond: id{content} - avoid matching {{
    l = l.replace(/([A-Za-z0-9_]+)\{(?![{"])(\s*[^\}]+)\}/g, '$1{"$2"}');
    // Rectangle: id[content] - avoid matching [[ or [( or already quoted ["
    l = l.replace(/([A-Za-z0-9_]+)\[(?![\[\("])(\s*[^\]]+)\]/g, (match, id, content) => {
      const cleanContent = content.replace(/"/g, "'");
      return `${id}["${cleanContent}"]`;
    });

    return l;
  });

  return sanitizedLines.join('\n');
}

async function test(name, diag) {
  const sanitized = sanitizeMermaid(diag);
  try {
    await mermaid.parse(sanitized);
    console.log(`[PASS] ${name}`);
  } catch (err) {
    console.log(`[FAIL] ${name}: ${err.message.split('\n')[0]}`);
    console.log('Sanitized output was:\n' + sanitized);
  }
}

async function run() {
  await test('Already quoted labels', `graph TD
  A["Already (Quoted)"] --> B["Another One"]`);

  await test('VFD diagram unquoted', `graph TD
  A[VFD Controller] --> B[Voltage Ramp]
  A --> C[Frequency Ramp]
  B --> D[Inverter (PWM)]
  C --> D
  E[DC Bus] --> D
  D --> F[Induction Motor]
  F --> G[Current Sensor]
  G --> H[Feedback Loop]
  H --> A`);

  await test('Subgraph and styling', `graph TD
  subgraph VFD System
    A[VFD Controller] --> B[Voltage Ramp]
    B --> D[Inverter (PWM)]
  end
  style A fill:#1e293b,stroke:#3b82f6`);

  await test('Edge labels with special characters', `graph TD
  A[Controller] -->|"Voltage (0-10V)"| B[Drive]
  B -->|Frequency 60Hz| C[Motor]`);

  await test('Shapes: subroutine, hexagon, rhombus', `graph TD
  A[[Subroutine Call]] --> B{{Decision Hexagon}}
  B --> C{Check Status}
  C --> D([Complete])`);
}

run();
