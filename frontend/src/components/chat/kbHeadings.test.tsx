// @vitest-environment node
import fs from "node:fs";
import path from "node:path";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import snapshot from "@/test/kb_headings.json";
import SafeMarkdown from "./SafeMarkdown";

const KB_ROOT = path.resolve(__dirname, "../../../../data/kb");

function* walk(dir: string): Generator<string> {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) yield* walk(full);
    else if (entry.name.endsWith(".md")) yield full;
  }
}

function parse(file: string): { key: string; body: string } {
  const text = fs.readFileSync(file, "utf8");
  const m = /^---\s*\n([\s\S]*?)\n---\s*\n/.exec(text)!;
  const domain = /^domain:\s*(.+)$/m.exec(m[1])![1].trim();
  const topic = /^topic:\s*(.+)$/m.exec(m[1])![1].trim();
  return { key: `${domain}/${topic}`, body: text.slice(m[0].length) };
}

describe("library table of contents", () => {
  const docs = [...walk(KB_ROOT)].map(parse);

  it("covers every document in the KB", () => {
    expect(docs.map((d) => d.key).sort()).toEqual(Object.keys(snapshot).sort());
  });

  it("links to the heading ids the page renders, for all documents (same order, same slugs)", () => {
    const mismatches: string[] = [];
    for (const doc of docs) {
      const html = renderToStaticMarkup(<SafeMarkdown text={doc.body} headingAnchors />);
      const ids = [...html.matchAll(/<h[1-6][^>]*\sid="([^"]*)"/g)].map((m) => m[1]);
      const expected = (snapshot as Record<string, string[]>)[doc.key];
      if (JSON.stringify(ids) !== JSON.stringify(expected)) mismatches.push(doc.key);
    }
    expect(mismatches).toEqual([]);
  });
});
