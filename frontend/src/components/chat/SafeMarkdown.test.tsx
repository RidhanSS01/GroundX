// @vitest-environment jsdom
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Source } from "@/lib/types";
import SafeMarkdown, { safeUrl } from "./SafeMarkdown";

const SOURCES: Source[] = [
  {
    source_file: "dsa/algorithms/graph-shortest-path.md", chunk_index: 2, heading_path: "Shortest paths > Bellman-Ford",
    domain: "dsa", reviewed: false, similarity_score: 0.94,
    text: "[Shortest paths > Bellman-Ford]\n\nBellman-Ford relaxes every edge V-1 times so a negative edge found later can still lower a distance. " + "More text. ".repeat(40),
  },
  { source_file: "databases/indexing.md", heading_path: "Indexing", domain: "databases", reviewed: true, text: "B-trees keep keys sorted." },
];

function renderMd(text: string, sources: Source[] = SOURCES, onSelect = vi.fn()) {
  const view = render(<SafeMarkdown text={text} sources={sources} onSelectSource={onSelect} />);
  return { ...view, onSelect };
}

describe("citations", () => {
  it("renders [n] as mono accent links and selects the source on click", async () => {
    const { onSelect } = renderMd("Bellman-Ford relaxes edges [1]. Indexes help [2].");
    const first = screen.getByRole("button", { name: /Source 1: dsa\/algorithms\/graph-shortest-path\.md/ });
    expect(first).toHaveTextContent("[1]");
    expect(first.className).toMatch(/font-mono/);
    expect(first.className).toMatch(/text-brand/);
    await userEvent.click(first);
    expect(onSelect).toHaveBeenCalledWith(1);
    await userEvent.click(screen.getByRole("button", { name: /Source 2/ }));
    expect(onSelect).toHaveBeenLastCalledWith(2);
  });

  it("shows file, heading path, domain, reviewed state and a trimmed snippet in the hover card", async () => {
    renderMd("See [1].");
    await userEvent.hover(screen.getByRole("button", { name: /Source 1/ }));
    expect(await screen.findByText("dsa/algorithms/graph-shortest-path.md", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.getByText("Shortest paths > Bellman-Ford")).toBeInTheDocument();
    expect(screen.getByText("dsa")).toBeInTheDocument();
    expect(screen.getByText("unreviewed")).toBeInTheDocument();
    const snippet = screen.getByText(/Bellman-Ford relaxes every edge/);
    expect(snippet.textContent!.startsWith("Bellman-Ford relaxes")).toBe(true); // the "[heading path]" prefix is dropped
    expect(snippet.textContent!.length).toBeLessThanOrEqual(241);
    expect(snippet.textContent!.endsWith("…")).toBe(true);
  });

  it("opens the hover card on keyboard focus too", async () => {
    renderMd("See [2].");
    await userEvent.tab();
    expect(await screen.findByText("databases/indexing.md", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.getByText("reviewed")).toBeInTheDocument();
  });

  it("leaves numbers without a matching source as plain text", () => {
    renderMd("Nothing here [7] and [0].");
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText(/\[7\] and \[0\]/)).toBeInTheDocument();
  });

  it("does not turn [n] inside code into a citation", () => {
    renderMd("Use `arr[1]` here.\n\n```\nx[2]\n```");
    expect(screen.queryByRole("button", { name: /Source/ })).toBeNull();
  });
});

describe("untrusted model output", () => {
  it("shows <img onerror> and <script> as text and creates no such elements", () => {
    const { container } = renderMd('Look <img src=x onerror=alert(1)> and <script>alert(2)</script> and <iframe src="https://evil"></iframe>');
    expect(container.querySelector("img, script, iframe")).toBeNull();
    expect(container.querySelector("[onerror]")).toBeNull();
    expect(container.textContent).toContain("<img src=x onerror=alert(1)>");
    expect(container.textContent).toContain("<script>alert(2)</script>");
  });

  it("shows a raw HTML block as text too", () => {
    const { container } = renderMd('<div onclick="alert(1)"><a href="javascript:alert(2)">x</a></div>\n\nafter');
    expect(container.querySelector("div[onclick], a[href^='javascript']")).toBeNull();
    expect(container.textContent).toContain('<div onclick="alert(1)">');
  });

  it.each([
    ["javascript:alert(1)"], ["JAVASCRIPT:alert(1)"], [" javascript:alert(1)"], ["data:text/html,<script>alert(1)</script>"],
    ["vbscript:msgbox(1)"], ["file:///etc/passwd"], ["//evil.example/x"], ["/relative/path"], ["mailto:a@b.c"], ["ftp://x.example/f"],
  ])("renders [text](%s) as plain text, not a link", (url) => {
    const { container } = renderMd(`[click me](${url})`);
    expect(container.querySelector("a")).toBeNull();
    expect(container.querySelector("[href]")).toBeNull();
    expect(screen.getByText("click me")).toBeInTheDocument();
  });

  it("keeps http(s) links, opened safely in a new tab", () => {
    const { container } = renderMd("[docs](https://example.com/docs?a=1) and <https://example.org/x>");
    const links = [...container.querySelectorAll("a")];
    expect(links.map((a) => a.getAttribute("href"))).toEqual(["https://example.com/docs?a=1", "https://example.org/x"]);
    for (const a of links) {
      expect(a.getAttribute("target")).toBe("_blank");
      expect(a.getAttribute("rel")).toBe("noopener noreferrer");
    }
  });

  it("never loads images from model output", () => {
    const { container } = renderMd("![tracking pixel](https://evil.example/p.png) and ![](https://evil.example/q.png)");
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("[image: tracking pixel]");
    expect(container.textContent).toContain("[image removed]");
  });

  it("does not execute anything: no alert, no event-handler attributes anywhere", () => {
    const alert = vi.spyOn(window, "alert").mockImplementation(() => {});
    const { container } = renderMd('<img src=x onerror=alert(1)>\n\n[x](javascript:alert(1))\n\n<svg onload=alert(1)>');
    expect(alert).not.toHaveBeenCalled();
    expect([...container.querySelectorAll("*")].some((el) => [...el.attributes].some((a) => /^on/i.test(a.name)))).toBe(false);
  });
});

describe("safeUrl", () => {
  it("allows only absolute http(s) URLs and citation anchors", () => {
    expect(safeUrl("https://example.com/a")).toBe("https://example.com/a");
    expect(safeUrl("HTTP://example.com")).toBe("HTTP://example.com");
    expect(safeUrl("#source-3")).toBe("#source-3");
    for (const bad of ["javascript:alert(1)", "data:text/html,x", "/x", "//x.y", "https://", "https:// space", "", "mailto:a@b.c"]) {
      expect(safeUrl(bad)).toBe("");
    }
  });
});

describe("code blocks", () => {
  it("highlight code and offer a copy button that copies the code", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    const { container } = renderMd("```python\nprint('hi')\n```");
    expect(container.querySelector("pre code.hljs, pre code[class*='language-']")).not.toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Copy code" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith("print('hi')"));
    expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
  });
});

describe("documents (the library renders KB markdown through the same component)", () => {
  const DOC = "# Title\n\nIntro with <b>raw html</b> and <img src=x onerror=alert(1)>.\n\n## How It Works\n\nText.\n\n```sql\nSELECT 1;\n```\n\n## `B-Tree` Indexes\n\n### Range **queries**\n\n## How It Works\n\n[bad](javascript:alert(1)) [good](https://example.com) ![pixel](https://tracker.example/p.png)";

  it("renders no HTML elements from the text and no citation links without sources", () => {
    const { container } = render(<SafeMarkdown text={DOC + " See [1]."} headingAnchors />);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("b")).toBeNull();
    expect(container.textContent).toContain("<b>raw html</b>");
    expect(container.textContent).toContain("<img src=x onerror=alert(1)>");
    expect(screen.queryByRole("button", { name: /Source 1/ })).toBeNull();
    expect(container.textContent).toContain("[1]");
  });

  it("gives h2 to h4 GitHub-style ids with a link to the section, and repeated headings get -1", () => {
    const { container } = render(<SafeMarkdown text={DOC} headingAnchors />);
    expect([...container.querySelectorAll("h2, h3")].map((h) => h.id)).toEqual(["how-it-works", "b-tree-indexes", "range-queries", "how-it-works-1"]);
    const link = container.querySelector("#how-it-works a.heading-anchor")!;
    expect(link.getAttribute("href")).toBe("#how-it-works");
    expect(link.getAttribute("aria-label")).toBe("Link to this section");
  });

  it("keeps links http(s)-only, opens them safely, and never loads images", () => {
    const { container } = render(<SafeMarkdown text={DOC} headingAnchors />);
    expect(container.querySelector('a[href^="javascript"]')).toBeNull();
    const good = screen.getByRole("link", { name: "good" });
    expect(good).toHaveAttribute("rel", "noopener noreferrer");
    expect(good).toHaveAttribute("target", "_blank");
    expect(container.querySelector("img")).toBeNull();
    expect(container.textContent).toContain("[image: pixel]");
  });

  it("highlights code and keeps headings unanchored when anchors are off", () => {
    const { container } = render(<SafeMarkdown text={DOC} />);
    expect(container.querySelector("pre code")).not.toBeNull();
    expect(container.querySelector("h2")!.id).toBe("");
    expect(container.querySelector(".heading-anchor")).toBeNull();
  });
});
