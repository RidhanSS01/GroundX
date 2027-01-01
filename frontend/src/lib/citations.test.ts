import { describe, expect, it } from "vitest";
import { citationNumber, remarkCitations } from "./citations";

type N = { type: string; value?: string; url?: string; children?: N[] };
const run = (text: string, max = 5): N[] => {
  const tree: N = { type: "root", children: [{ type: "paragraph", children: [{ type: "text", value: text }] }] };
  remarkCitations({ max })(tree);
  return tree.children![0].children!;
};

describe("remarkCitations", () => {
  it("turns [n] into links to the matching source", () => {
    const nodes = run("Binary search halves the range [1][3].");
    const links = nodes.filter((n) => n.type === "link");
    expect(links.map((l) => l.url)).toEqual(["#source-1", "#source-3"]);
    expect(nodes[0]).toEqual({ type: "text", value: "Binary search halves the range " });
    expect(nodes[nodes.length - 1]).toEqual({ type: "text", value: "." });
  });
  it("handles comma lists", () => {
    expect(run("see [1, 2]").filter((n) => n.type === "link").map((l) => l.url)).toEqual(["#source-1", "#source-2"]);
  });
  it("leaves out-of-range numbers as plain text", () => {
    expect(run("array[9] and [0]", 3).every((n) => n.type === "text")).toBe(true);
  });
  it("does not touch inline code", () => {
    const tree: N = { type: "root", children: [{ type: "paragraph", children: [{ type: "inlineCode", value: "a[1]" }] }] };
    remarkCitations({ max: 5 })(tree);
    expect(tree.children![0].children).toEqual([{ type: "inlineCode", value: "a[1]" }]);
  });
  it("parses citation hrefs", () => {
    expect(citationNumber("#source-4")).toBe(4);
    expect(citationNumber("https://x.dev")).toBeNull();
  });
});
