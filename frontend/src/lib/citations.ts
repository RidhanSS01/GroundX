interface MdNode {
  type: string;
  value?: string;
  url?: string;
  children?: MdNode[];
}

const SKIP = new Set(["code", "inlineCode", "link", "linkReference", "definition", "html"]);
const CITATION = /\[(\d{1,2}(?:\s*,\s*\d{1,2})*)\]/g;

export const CITATION_PREFIX = "#source-";

function splitText(value: string, max: number): MdNode[] {
  const out: MdNode[] = [];
  let last = 0;
  for (const match of value.matchAll(CITATION)) {
    const numbers = match[1].split(",").map((n) => parseInt(n.trim(), 10));
    if (numbers.some((n) => n < 1 || n > max)) continue;
    if (match.index > last) out.push({ type: "text", value: value.slice(last, match.index) });
    for (const n of numbers) {
      out.push({
        type: "link",
        url: `${CITATION_PREFIX}${n}`,
        children: [{ type: "text", value: `[${n}]` }],
      });
    }
    last = match.index + match[0].length;
  }
  if (last === 0) return [{ type: "text", value }];
  if (last < value.length) out.push({ type: "text", value: value.slice(last) });
  return out;
}

function transform(node: MdNode, max: number) {
  if (!node.children || SKIP.has(node.type)) return;
  const next: MdNode[] = [];
  for (const child of node.children) {
    if (child.type === "text" && child.value) {
      next.push(...splitText(child.value, max));
    } else {
      transform(child, max);
      next.push(child);
    }
  }
  node.children = next;
}

export function remarkCitations({ max }: { max: number }) {
  return (tree: MdNode) => transform(tree, max);
}

export function citationNumber(href: string | undefined): number | null {
  if (!href || !href.startsWith(CITATION_PREFIX)) return null;
  const n = parseInt(href.slice(CITATION_PREFIX.length), 10);
  return Number.isNaN(n) ? null : n;
}
