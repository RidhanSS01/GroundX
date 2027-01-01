// @vitest-environment jsdom
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { User } from "@/lib/types";
import AdminPage from "./AdminPage";
import FeedbackPanel from "./FeedbackPanel";
import KpiCards from "./KpiCards";
import ProvidersPanel from "./ProvidersPanel";
import UsersPanel from "./UsersPanel";

let currentUser: User | null = null;
let loading = false;
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: vi.fn(), push: vi.fn(), refresh: vi.fn() }), usePathname: () => "/admin", useSearchParams: () => new URLSearchParams() }));
vi.mock("@/components/AuthProvider", () => ({ useAuth: () => ({ user: currentUser, loading, logout: vi.fn(), refreshUser: vi.fn() }) }));

const apiJson = vi.fn();
const apiFetch = vi.fn();
vi.mock("@/lib/api", () => ({
  API_BASE: "http://api.test", jsonBody: (v: unknown) => ({ body: JSON.stringify(v) }),
  apiJson: (...a: unknown[]) => apiJson(...a), apiFetch: (...a: unknown[]) => apiFetch(...a),
}));

const ok = (data: unknown) => ({ ok: true, status: 200, data, headers: new Headers() });
const ADMIN: User = { id: "a1", email: "root@example.com", display_name: "Root", avatar_url: null, role: "admin", plan: "admin", email_verified: true, has_password: true, identities: [] };
const OVERVIEW = {
  range: "today", since: "", questions: 1284,
  answered_without_llm: { count: 400, share: 0.3115 }, fallback: { count: 4, of: 95, rate: 0.0421 },
  thumbs_down: { count: 17, untriaged: 9 }, first_token_ms: { p50: 410, p95: 1900, n: 80 },
  voice: { questions: 12, ttfa_ms: { p50: 1480, p95: 2300, n: 11 } },
};
const PROVIDERS = {
  providers: [
    { provider: "groq", enabled: true, disabled_reason: null, disabled_models: [], limits: {}, circuit: { status: "closed", consecutive_failures: 0, open_until: null, last_error: null }, quota_usage: { rpm_used: 12, rpd_used: 340, blocked_until: null }, ewma_ttft_ms: 410 },
    { provider: "gemini", enabled: true, disabled_reason: null, disabled_models: [], limits: { rpm: 5 }, circuit: { status: "open", consecutive_failures: 3, open_until: 1, last_error: "503 service unavailable" }, quota_usage: { rpm_used: 2, rpd_used: 9, blocked_until: null }, ewma_ttft_ms: 0 },
  ],
  rate_limiter: { fail_open_count: 0 },
};
const MODELS = { models: [{ name: "groq-large", provider: "groq", model_id: "x", available: true, limits: { rpm: 30, tpm: 8000 } }, { name: "gemini-flash", provider: "gemini", model_id: "y", available: false, limits: { rpm: 5 } }] };
const FEEDBACK = {
  items: [
    { query_id: "q1", rating: "down", reason: "should_refuse", note: "Out of scope", created_at: new Date().toISOString(), status: "untriaged", admin_note: "", question: "How does garbage collection work in Java?", answer_preview: "Java uses…", layer: "full_search", refused: false, top_rerank_score: 0.65, who: "guest" },
    { query_id: "q2", rating: "down", reason: "wrong_sources", note: "", created_at: new Date().toISOString(), status: "untriaged", admin_note: "", question: "Consistent hashing?", answer_preview: "", layer: "full_search", refused: false, top_rerank_score: 0.31, who: "a@example.com" },
  ],
  next_cursor: null,
};

function route(path: string, init?: { method?: string; body?: string }) {
  if (path.startsWith("/api/admin/overview")) return ok(OVERVIEW);
  if (path.startsWith("/api/admin/providers")) return ok(PROVIDERS);
  if (path.startsWith("/api/admin/models")) return ok(MODELS);
  if (path.startsWith("/api/admin/feedback")) return init?.method === "PATCH" ? ok({}) : ok(FEEDBACK);
  if (path.startsWith("/api/admin/kb-reports")) return ok({ items: [], next_cursor: null });
  if (path.startsWith("/api/admin/ratelimits")) return ok({ days: [{ date: "2026-10-24", burst: 3, daily: 1, concurrency: 0, edge: 2, total: 6 }], totals: { burst: 42, daily: 6, concurrency: 3, edge: 11, total: 62 } });
  if (path.startsWith("/api/admin/kb")) return ok({ kb_version: "e6b830310a567fb8", documents: 66, reviewed: 38, unreviewed: 28, env: "dev", review_enabled: true, llm_mode: "real", chaos: { enabled: false } });
  if (path.startsWith("/api/admin/users")) {
    if (init?.method === "PATCH") return ok({ ...USERS.users[1], status: "disabled" });
    return ok(USERS);
  }
  return { ok: false, status: 404, data: null, headers: new Headers() };
}
const USERS = { users: [
  { id: "a1", email: "root@example.com", display_name: "Root", created_at: new Date().toISOString(), last_login_at: new Date().toISOString(), plan: "admin", role: "admin", status: "active", email_verified: true, question_count: 3 },
  { id: "u2", email: "ann@example.com", display_name: "Ann", created_at: new Date().toISOString(), last_login_at: null, plan: "free", role: "user", status: "active", email_verified: true, question_count: 12 },
], next_cursor: null };

beforeEach(() => {
  currentUser = ADMIN;
  loading = false;
  apiJson.mockReset();
  apiFetch.mockReset();
  apiJson.mockImplementation(async (path: string, init?: { method?: string; body?: string }) => route(path, init));
});

describe("AdminPage gate", () => {
  it("shows the 404 page to guests and ordinary users, and loads nothing", () => {
    for (const who of [null, { ...ADMIN, role: "user" as const }]) {
      currentUser = who;
      const { unmount } = render(<AdminPage />);
      expect(screen.getByRole("heading", { name: "This page does not exist." })).toBeInTheDocument();
      expect(apiJson).not.toHaveBeenCalled();
      unmount();
    }
  });

  it("renders the dashboard sections for an admin", async () => {
    render(<AdminPage />);
    expect(await screen.findByRole("heading", { name: "Provider health" })).toBeInTheDocument();
    for (const name of ["Feedback to triage", "Library reports", "Rate limits", "Users"]) expect(screen.getByRole("heading", { name })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Admin sections" })).toBeInTheDocument();
  });

  it("waits quietly while the session is loading", () => {
    loading = true;
    render(<AdminPage />);
    expect(screen.queryByRole("heading", { name: "This page does not exist." })).toBeNull();
  });
});

describe("KpiCards", () => {
  it("shows the numbers from the API and nothing invented", async () => {
    render(<KpiCards />);
    expect(await screen.findByText("1,284")).toBeInTheDocument();
    expect(screen.getByText("31%")).toBeInTheDocument();
    expect(screen.getByText("4.2%")).toBeInTheDocument();
    expect(screen.getByText("17")).toBeInTheDocument();
    expect(screen.getByText(/9 not yet triaged/)).toBeInTheDocument();
    expect(screen.getByText("410 ms / 1.9 s")).toBeInTheDocument();
    expect(screen.getByText("1.5 s / 2.3 s")).toBeInTheDocument();
    expect(screen.getByText(/11 spoken answers/)).toBeInTheDocument();
  });

  it("says there are no spoken answers instead of showing zero", async () => {
    apiJson.mockImplementation(async (path: string) => path.startsWith("/api/admin/overview")
      ? ok({ ...OVERVIEW, voice: { questions: 0, ttfa_ms: { p50: null, p95: null, n: 0 } } }) : route(path));
    render(<KpiCards />);
    expect(await screen.findByText("Voice: time to first audio (p50 / p95)")).toBeInTheDocument();
    expect(screen.getByText("— / —", { selector: "span.font-mono" })).toBeInTheDocument();
    expect(screen.getByText("no spoken answers yet")).toBeInTheDocument();
  });

  it("switches range and asks the API for it", async () => {
    render(<KpiCards />);
    await screen.findByText("1,284");
    await userEvent.click(screen.getByRole("button", { name: "7 days" }));
    await waitFor(() => expect(apiJson).toHaveBeenCalledWith("/api/admin/overview?range=7d"));
  });

  it("shows dashes for an empty window instead of zeros", async () => {
    apiJson.mockImplementation(async (path: string) => path.startsWith("/api/admin/overview")
      ? ok({ ...OVERVIEW, questions: 0, answered_without_llm: { count: 0, share: null }, fallback: { count: 0, of: 0, rate: null }, first_token_ms: { p50: null, p95: null, n: 0 } })
      : route(path));
    render(<KpiCards />);
    expect(await screen.findByText("— / —")).toBeInTheDocument();
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(2);
  });

  it("shows an error with retry when the API fails", async () => {
    apiJson.mockResolvedValue({ ok: false, status: 500, data: null, headers: new Headers() });
    render(<KpiCards />);
    expect(await screen.findByRole("alert")).toHaveTextContent("500");
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });
});

describe("ProvidersPanel", () => {
  it("shows circuit state, usage, models with limits and the last error", async () => {
    render(<ProvidersPanel />);
    const row = (await screen.findByRole("rowheader", { name: /groq/ })).closest("tr")!;
    expect(within(row).getByText("CLOSED")).toBeInTheDocument();
    expect(within(row).getByText("12")).toBeInTheDocument();
    expect(within(row).getByText("410 ms")).toBeInTheDocument();
    expect(within(row).getByText(/groq-large/)).toBeInTheDocument();
    const gemini = screen.getByRole("rowheader", { name: /gemini/ }).closest("tr")!;
    expect(within(gemini).getByText("OPEN")).toBeInTheDocument();
    expect(within(gemini).getByText("2 / 5")).toBeInTheDocument();
    expect(within(gemini).getByText("503 service unavailable")).toBeInTheDocument();
    expect(within(gemini).queryByText("0 ms")).toBeNull();            // no samples is a dash, not "0 ms"
    expect(within(gemini).getByText(/unavailable/, { selector: "span" })).toBeInTheDocument();
  });

  it("reload config asks first, then posts", async () => {
    apiJson.mockImplementation(async (path: string, init?: { method?: string }) =>
      path === "/api/admin/reload-config" ? ok({ models_count: 9, routes_count: 8, providers_enabled: 5 }) : route(path, init));
    render(<ProvidersPanel />);
    await userEvent.click(await screen.findByRole("button", { name: "Reload config" }));
    expect(apiJson).not.toHaveBeenCalledWith("/api/admin/reload-config", expect.anything());
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Reload" }));
    await waitFor(() => expect(apiJson).toHaveBeenCalledWith("/api/admin/reload-config", { method: "POST" }));
  });
});

describe("FeedbackPanel", () => {
  it("lists thumbs-down with reason, route and who", async () => {
    render(<FeedbackPanel />);
    expect(await screen.findByText("How does garbage collection work in Java?")).toBeInTheDocument();
    expect(screen.getByText("should_refuse")).toBeInTheDocument();
    expect(screen.getByText("L3 · top 0.65")).toBeInTheDocument();
    expect(apiJson).toHaveBeenCalledWith(expect.stringContaining("status=untriaged"));
  });

  it("triage sends the note and status, and the item leaves the untriaged list", async () => {
    render(<FeedbackPanel />);
    const item = (await screen.findByText("How does garbage collection work in Java?")).closest("li")!;
    await userEvent.click(within(item).getByText("How does garbage collection work in Java?"));
    await userEvent.type(within(item).getByLabelText("Admin note"), "on the content list");
    await userEvent.click(within(item).getByRole("button", { name: "Mark triaged" }));
    await waitFor(() => expect(apiJson).toHaveBeenCalledWith("/api/admin/feedback/q1", { method: "PATCH", body: JSON.stringify({ status: "triaged", admin_note: "on the content list" }) }));
    await waitFor(() => expect(screen.queryByText("How does garbage collection work in Java?")).toBeNull());
    expect(screen.getByText("Consistent hashing?")).toBeInTheDocument();
  });

  it("exports only the selected rows", async () => {
    apiFetch.mockResolvedValue(new Response("eval_queries: []", { status: 200, headers: { "x-candidate-count": "1", "content-disposition": 'attachment; filename="eval-candidates-2026-10-24.yaml"' } }));
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    render(<FeedbackPanel />);
    await screen.findByText("Consistent hashing?");
    const exportBtn = screen.getByRole("button", { name: /Export as eval candidates/ });
    expect(exportBtn).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: /Consistent hashing/ }));
    expect(exportBtn).toBeEnabled();
    await userEvent.click(exportBtn);
    await waitFor(() => expect(apiFetch).toHaveBeenCalled());
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe("/api/admin/feedback/export");
    expect(JSON.parse(init.body)).toEqual({ ids: ["q2"] });
  });

  it("says so when there is nothing to triage", async () => {
    apiJson.mockImplementation(async (path: string) => path.startsWith("/api/admin/feedback") ? ok({ items: [], next_cursor: null }) : route(path));
    render(<FeedbackPanel />);
    expect(await screen.findByText(/Nothing to triage/)).toBeInTheDocument();
  });
});

describe("UsersPanel", () => {
  it("lists users and blocks the admin from disabling themselves", async () => {
    render(<UsersPanel />);
    expect(await screen.findByText("ann@example.com")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Disable root@example.com" })).toBeDisabled();
    expect(screen.getByLabelText("Plan for root@example.com")).toBeDisabled();
    expect(screen.getByText("you")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Disable ann@example.com" })).toBeEnabled();
  });

  it("disabling asks for confirmation, then patches", async () => {
    render(<UsersPanel />);
    await userEvent.click(await screen.findByRole("button", { name: "Disable ann@example.com" }));
    const dialog = await screen.findByRole("dialog");
    expect(apiJson).not.toHaveBeenCalledWith("/api/admin/users/u2", expect.anything());
    await userEvent.click(within(dialog).getByRole("button", { name: "Disable account" }));
    await waitFor(() => expect(apiJson).toHaveBeenCalledWith("/api/admin/users/u2", { method: "PATCH", body: JSON.stringify({ status: "disabled" }) }));
    expect(await screen.findByText("disabled")).toBeInTheDocument();
  });

  it("searches after a pause, with the typed text", async () => {
    render(<UsersPanel />);
    await screen.findByText("ann@example.com");
    await userEvent.type(screen.getByRole("searchbox", { name: /Search users/ }), "ann");
    await waitFor(() => expect(apiJson).toHaveBeenCalledWith(expect.stringContaining("query=ann")), { timeout: 2000 });
  });
});
