import { describe, expect, it } from "vitest";
import { askAboutThisHref, excerpt, filterDocs, NO_FILTERS, readingMinutes, safeDomainParam, safeQuestionParam } from "./kb";
import type { KbDocSummary } from "./types";

const doc = (o: Partial<KbDocSummary>): KbDocSummary => ({
  filename: "x.md", domain: "databases", topic: "x", title: "X", level: "intermediate", tags: [], reviewed: false,
  last_reviewed: null, word_count: 1000, ...o,
});
const DOCS = [
  doc({ topic: "indexing", title: "Database Indexing", tags: ["b-tree", "performance"], reviewed: true }),
  doc({ topic: "transactions", title: "Transactions and ACID", tags: ["isolation"], level: "beginner" }),
  doc({ domain: "dsa", topic: "heaps", title: "Heaps & Priority Queues", tags: ["heap", "priority-queue"] }),
];
const topics = (r: KbDocSummary[]) => r.map((d) => d.topic);

describe("filterDocs", () => {
  it("returns everything with no filters", () => expect(filterDocs(DOCS, NO_FILTERS)).toHaveLength(3));
  it("searches title and tags, case- and accent-insensitively", () => {
    expect(topics(filterDocs(DOCS, { ...NO_FILTERS, query: "B-TREE" }))).toEqual(["indexing"]);
    expect(topics(filterDocs(DOCS, { ...NO_FILTERS, query: "acid transactions" }))).toEqual(["transactions"]);
    expect(topics(filterDocs(DOCS, { ...NO_FILTERS, query: "priority" }))).toEqual(["heaps"]);
    expect(filterDocs(DOCS, { ...NO_FILTERS, query: "kafka" })).toEqual([]);
  });
  it("combines domain, level and review filters with the search", () => {
    expect(topics(filterDocs(DOCS, { ...NO_FILTERS, domain: "databases" }))).toEqual(["indexing", "transactions"]);
    expect(topics(filterDocs(DOCS, { ...NO_FILTERS, level: "beginner" }))).toEqual(["transactions"]);
    expect(topics(filterDocs(DOCS, { ...NO_FILTERS, review: "reviewed" }))).toEqual(["indexing"]);
    expect(topics(filterDocs(DOCS, { ...NO_FILTERS, review: "unreviewed", domain: "databases" }))).toEqual(["transactions"]);
  });
  it("does not treat the search as a regular expression", () => {
    expect(filterDocs(DOCS, { ...NO_FILTERS, query: "(" })).toEqual([]);
  });
});

describe("helpers", () => {
  it("reading time is at least a minute", () => {
    expect(readingMinutes(10)).toBe(1);
    expect(readingMinutes(2200)).toBe(10);
  });
  it("excerpt takes the first prose paragraph without markdown syntax", () => {
    const md = "# Title\n\nAn **index** is a [data structure](https://x.y) that finds `rows` quickly without scanning the table.\n\n## Next\n\nMore.";
    expect(excerpt(md)).toBe("An index is a data structure that finds rows quickly without scanning the table.");
    expect(excerpt("# Only a heading\n\n```sql\nselect 1;\n```")).toBe("");
    const long = excerpt(`# T\n\n${"word ".repeat(100)}`, 60);
    expect(long.length).toBeLessThanOrEqual(60);
    expect(long.endsWith("…")).toBe(true);
  });
  it("ask-about-this links to the chat with the domain and a question", () => {
    const href = askAboutThisHref({ domain: "databases", title: "Database Indexing" });
    const url = new URL(href, "http://x");
    expect(url.pathname).toBe("/chat");
    expect(url.searchParams.get("domain")).toBe("databases");
    expect(url.searchParams.get("q")).toBe("Explain Database Indexing");
  });
  it("only accepts sane domain ids and bounded one-line questions from the URL", () => {
    expect(safeDomainParam("databases")).toBe("databases");
    for (const bad of ["../x", "A", "a b", "", null, "x".repeat(81)]) expect(safeDomainParam(bad)).toBeNull();
    expect(safeQuestionParam("  hi\nthere\u0000 ")).toBe("hi there");
    expect(safeQuestionParam("x".repeat(500))).toHaveLength(300);
    expect(safeQuestionParam(null)).toBe("");
  });
});
