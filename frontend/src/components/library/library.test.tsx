// @vitest-environment jsdom
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { KbDocSummary, KbDomain } from "@/lib/types";
import LibraryBrowser from "./LibraryBrowser";
import ReportDialog from "./ReportDialog";
import ReviewBadge from "./ReviewBadge";

let search = "";
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(search),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
}));

const apiFetch = vi.fn();
vi.mock("@/lib/api", () => ({
  apiFetch: (...a: unknown[]) => apiFetch(...a),
  apiJson: vi.fn(),
  jsonBody: (v: unknown) => ({ body: JSON.stringify(v) }),
}));

const DOMAINS: KbDomain[] = [
  { id: "databases", display_name: "Databases", description: "SQL and more", doc_count: 2, reviewed_count: 1, reviewed_pct: 50 },
  { id: "dsa", display_name: "Data Structures & Algorithms", description: "Trees and graphs", doc_count: 1, reviewed_count: 0, reviewed_pct: 0 },
];
const doc = (o: Partial<KbDocSummary>): KbDocSummary => ({
  filename: "f.md", domain: "databases", topic: "t", title: "T", level: "intermediate", tags: [], reviewed: false,
  last_reviewed: null, word_count: 900, ...o,
});
const DOCS = [
  doc({ filename: "databases/indexing.md", topic: "indexing", title: "Database Indexing", tags: ["b-tree"], reviewed: true, last_reviewed: "2026-10-01" }),
  doc({ filename: "databases/transactions.md", topic: "transactions", title: "Transactions and ACID", level: "beginner" }),
  doc({ filename: "dsa/heaps.md", domain: "dsa", topic: "heaps", title: "Heaps", tags: ["priority-queue"] }),
];

beforeEach(() => {
  search = "";
  apiFetch.mockReset();
});

describe("LibraryBrowser", () => {
  it("shows each domain with its real document count and reviewed percentage", () => {
    render(<LibraryBrowser domains={DOMAINS} docs={DOCS} />);
    const databases = screen.getByRole("button", { name: /Databases/ });
    expect(databases).toHaveTextContent("2 documents");
    expect(databases).toHaveTextContent("50% reviewed");
    expect(screen.getByRole("button", { name: /Data Structures/ })).toHaveTextContent("0% reviewed");
    expect(screen.getByRole("status")).toHaveTextContent("3 documents");
  });

  it("filters by search over title and tags", async () => {
    render(<LibraryBrowser domains={DOMAINS} docs={DOCS} />);
    await userEvent.type(screen.getByRole("searchbox", { name: /Search documents/ }), "b-tree");
    expect(screen.getByRole("link", { name: /Database Indexing/ })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Heaps/ })).toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent("1 of 3 documents");
  });

  it("a domain card toggles the filter, and the link goes to the document", async () => {
    render(<LibraryBrowser domains={DOMAINS} docs={DOCS} />);
    const card = screen.getByRole("button", { name: /Data Structures/ });
    await userEvent.click(card);
    expect(card).toHaveAttribute("aria-pressed", "true");
    expect(screen.queryByRole("link", { name: /Database Indexing/ })).toBeNull();
    expect(screen.getByRole("link", { name: /Heaps/ })).toHaveAttribute("href", "/library/dsa/heaps");
    await userEvent.click(card);
    expect(screen.getAllByRole("link")).toHaveLength(3);
  });

  it("starts filtered by ?domain= and ignores unknown or unsafe values", () => {
    search = "domain=dsa";
    const { unmount } = render(<LibraryBrowser domains={DOMAINS} docs={DOCS} />);
    expect(screen.getAllByRole("link")).toHaveLength(1);
    unmount();
    search = "domain=../etc";
    render(<LibraryBrowser domains={DOMAINS} docs={DOCS} />);
    expect(screen.getAllByRole("link")).toHaveLength(3);
  });

  it("filters by review state and level, and offers a way out of an empty result", async () => {
    render(<LibraryBrowser domains={DOMAINS} docs={DOCS} />);
    await userEvent.selectOptions(screen.getByRole("combobox", { name: /Review/ }), "reviewed");
    expect(screen.getAllByRole("link")).toHaveLength(1);
    await userEvent.selectOptions(screen.getByRole("combobox", { name: /Level/ }), "beginner");
    expect(screen.queryAllByRole("link")).toHaveLength(0);
    expect(screen.getByText("No documents match.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(screen.getAllByRole("link")).toHaveLength(3);
  });

  it("shows reviewed and unreviewed badges", () => {
    render(<LibraryBrowser domains={DOMAINS} docs={DOCS} />);
    const row = screen.getByRole("link", { name: /Database Indexing/ });
    expect(within(row).getByText(/reviewed Oct 1, 2026/)).toBeInTheDocument();
    expect(within(screen.getByRole("link", { name: /Heaps/ })).getByText("unreviewed")).toBeInTheDocument();
  });
});

describe("ReviewBadge", () => {
  it("handles a reviewed document with no date", () => {
    render(<ReviewBadge reviewed lastReviewed={null} />);
    expect(screen.getByText("reviewed")).toBeInTheDocument();
  });
});

describe("ReportDialog", () => {
  const open = async () => {
    render(<ReportDialog domain="databases" topic="indexing" title="Database Indexing" />);
    await userEvent.click(screen.getByRole("button", { name: "Report a problem" }));
    return screen.findByRole("dialog");
  };

  it("needs a reason, then sends it with the note", async () => {
    apiFetch.mockResolvedValue(new Response("{}", { status: 200 }));
    const dialog = await open();
    const send = within(dialog).getByRole("button", { name: "Send report" });
    expect(send).toBeDisabled();
    await userEvent.click(within(dialog).getByRole("radio", { name: "It is out of date" }));
    await userEvent.type(within(dialog).getByRole("textbox", { name: /Details/ }), "B-trees section");
    await userEvent.click(send);
    await waitFor(() => expect(apiFetch).toHaveBeenCalledTimes(1));
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe("/api/kb/docs/databases/indexing/report");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ reason: "outdated", note: "B-trees section" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("explains a rate limit and keeps the dialog open", async () => {
    apiFetch.mockResolvedValue(new Response("{}", { status: 429 }));
    const dialog = await open();
    await userEvent.click(within(dialog).getByRole("radio", { name: "Something is wrong" }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Send report" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("a lot of reports");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("shows a network failure and lets the person retry", async () => {
    apiFetch.mockRejectedValueOnce(new TypeError("offline")).mockResolvedValueOnce(new Response("{}", { status: 200 }));
    const dialog = await open();
    await userEvent.click(within(dialog).getByRole("radio", { name: "It is hard to follow" }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Send report" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("Check your connection");
    await userEvent.click(within(dialog).getByRole("button", { name: "Send report" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});
