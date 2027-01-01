// @vitest-environment jsdom
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axe } from "vitest-axe";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AuthProvider from "@/components/AuthProvider";
import AppShell from "@/components/chat/AppShell";
import ChatScreen from "@/components/chat/ChatScreen";
import LoginForm from "@/components/LoginForm";
import SignupForm from "@/components/SignupForm";
import ThemeProvider from "@/components/ThemeProvider";
import { TooltipProvider } from "@/components/ui/tooltip";

let pathname = "/chat/conv-1";
let search = "";

vi.mock("next/navigation", () => ({
  usePathname: () => pathname,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), prefetch: vi.fn() }),
  useSearchParams: () => new URLSearchParams(search),
}));

const SOURCES = [
  { source_file: "dsa/algorithms/graph-shortest-path.md", chunk_id: "a:1", heading_path: "Shortest paths > Bellman-Ford", domain: "dsa", reviewed: false, similarity_score: 0.94, text: "Bellman-Ford relaxes every edge V-1 times." },
  { source_file: "dsa/concepts/space-complexity.md", chunk_id: "b:2", heading_path: "Graph algorithms", domain: "dsa", reviewed: true, similarity_score: 0.71, text: "Space is O(V)." },
];

const respond = (path: string) => {
  const ok = (data: unknown) => ({ ok: true, status: 200, data, headers: new Headers() });
  if (path.startsWith("/api/auth/me")) return { ok: false, status: 401, data: null, headers: new Headers() };
  if (path.startsWith("/api/me/usage")) return ok({ kind: "guest", plan: "guest", unlimited: false, bucket: { tokens: 8, capacity: 10, refill_per_minute: 2 }, daily: { used: 6, limit: 30 } });
  if (path.startsWith("/api/kb/domains")) return ok({ domains: [{ id: "dsa", display_name: "Data Structures & Algorithms", description: "" }] });
  if (path.startsWith("/api/conversations/conv-1")) {
    return ok({
      conversation: { id: "conv-1", title: "Shortest paths with negative edges", domains: ["dsa"], created_at: "2026-10-23T10:00:00+00:00", updated_at: "2026-10-23T10:05:00+00:00", archived: false, message_count: 4 },
      messages: [
        { id: "u1", role: "user", content: "How does Bellman-Ford handle negative edge weights?", rewritten_query: null, query_id: "q1", sources: [], route: null, partial: false, created_at: "" },
        { id: "a1", role: "assistant", content: "Bellman-Ford relaxes **every edge V-1 times** [1].\n\n```python\nfor _ in range(V - 1):\n    pass\n```\n\nSpace is O(V) [2].", rewritten_query: null, query_id: "q1", sources: SOURCES, partial: false, created_at: "",
          route: { retrieval: { layer: "full_search", anchor_best_similarity: 0.87, rerank_top_score: 0.94, chunks_used: 2, detected_domains: { dsa: 1 } }, gateway: { query_type: "default", final_model: "groq-large", ttft_ms: 412, was_fallback: false } } },
        { id: "u2", role: "user", content: "And its space complexity?", rewritten_query: "What is the space complexity of Bellman-Ford?", query_id: "q2", sources: [], route: null, partial: false, created_at: "" },
        { id: "a2", role: "assistant", content: "**O(V)**: one distance per vertex.", rewritten_query: null, query_id: "q2", sources: [], partial: false, created_at: "",
          route: { retrieval: { layer: "anchor" }, gateway: { query_type: "anchor", final_model: null, total_ms: 9 } } },
      ],
    });
  }
  if (path.startsWith("/api/conversations")) {
    return ok({ conversations: [{ id: "conv-1", title: "Shortest paths with negative edges", domains: ["dsa"], created_at: "2026-10-23T10:00:00+00:00", updated_at: new Date().toISOString(), archived: false, message_count: 4 }], next_cursor: null });
  }
  return { ok: false, status: 404, data: null, headers: new Headers() };
};

vi.mock("@/lib/api", () => ({
  API_BASE: "http://api.test",
  api: { onSignedOut: () => () => {} },
  apiFetch: vi.fn(async () => new Response("{}", { status: 200 })),
  apiJson: vi.fn(async (path: string) => respond(path)),
  jsonBody: (v: unknown) => ({ body: JSON.stringify(v) }),
}));

beforeEach(() => {
  pathname = "/chat/conv-1";
  search = "";
});

// Contrast needs real layout and CSS, which jsdom does not have; scripts/check_contrast.mjs covers it in CI.
const AXE_OPTIONS = { rules: { "color-contrast": { enabled: false } } };

async function seriousViolations(container: HTMLElement) {
  const results = await axe(container, AXE_OPTIONS);
  return results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
}

function Providers({ children }: { children: React.ReactNode }) {
  return (
    <ThemeProvider>
      <AuthProvider>
        <TooltipProvider>{children}</TooltipProvider>
      </AuthProvider>
    </ThemeProvider>
  );
}

describe("accessibility smoke", () => {
  it("the chat screen has no serious violations (conversation with sources, code, rewritten follow-up)", async () => {
    const { container } = render(<Providers><AppShell><ChatScreen /></AppShell></Providers>);
    await screen.findByText(/And its space complexity\?/);
    await screen.findByText("rewritten");
    const violations = await seriousViolations(container);
    expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
  });

  it("has no violations at all with the trace panel open", async () => {
    const { container } = render(<Providers><AppShell><ChatScreen /></AppShell></Providers>);
    const toggles = await screen.findAllByRole("button", { name: /How this was answered/ });
    await userEvent.click(toggles[0]);
    await screen.findByRole("list", { name: "Retrieval path" });
    const results = await axe(container, AXE_OPTIONS);
    expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
  });

  it("the empty new-chat screen has no serious violations", async () => {
    pathname = "/chat";
    const { container } = render(<Providers><AppShell><ChatScreen /></AppShell></Providers>);
    await screen.findByText("What do you want to study?");
    expect(await seriousViolations(container)).toEqual([]);
  });

  it("the login page has no serious violations", async () => {
    const { container } = render(<Providers><LoginForm /></Providers>);
    await screen.findByRole("heading", { name: "Sign in" });
    expect(await seriousViolations(container)).toEqual([]);
  });

  it("the signup page and the GitHub error state have no serious violations", async () => {
    search = "error=link_requires_password_login";
    const login = render(<Providers><LoginForm /></Providers>);
    await screen.findByRole("alert");
    expect(await seriousViolations(login.container)).toEqual([]);
    login.unmount();
    const { container } = render(<Providers><SignupForm /></Providers>);
    await screen.findByRole("heading", { name: "Create your account" });
    expect(await seriousViolations(container)).toEqual([]);
  });

  it("every form control on the login page has an accessible name", async () => {
    render(<Providers><LoginForm /></Providers>);
    expect(await screen.findByLabelText("Email")).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Continue with GitHub" })).toHaveAttribute("href", expect.stringContaining("/api/auth/github/start"));
  });
});
