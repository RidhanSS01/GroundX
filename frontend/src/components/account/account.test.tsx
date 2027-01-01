// @vitest-environment jsdom
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { User } from "@/lib/types";
import DataSection, { emailMatches } from "./DataSection";
import SessionsSection from "./SessionsSection";
import SignInMethodsSection from "./SignInMethodsSection";
import { UsageBars } from "./UsageSection";

const replace = vi.fn();
const logout = vi.fn(async () => {});
const refreshUser = vi.fn(async () => null);
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace, push: vi.fn(), refresh: vi.fn() }), useSearchParams: () => new URLSearchParams() }));
vi.mock("@/components/AuthProvider", () => ({ useAuth: () => ({ logout, refreshUser, user: null, loading: false }) }));

const apiFetch = vi.fn();
const apiJson = vi.fn();
vi.mock("@/lib/api", () => ({
  API_BASE: "http://api.test",
  apiFetch: (...a: unknown[]) => apiFetch(...a),
  apiJson: (...a: unknown[]) => apiJson(...a),
  jsonBody: (v: unknown) => ({ body: JSON.stringify(v) }),
}));

const USER: User = {
  id: "u1", email: "ada@example.com", display_name: "Ada", avatar_url: null, role: "user", plan: "free",
  email_verified: true, has_password: true, identities: [],
};
const NOW = new Date().toISOString();
const SESSIONS = [
  { id: "f1", created_at: NOW, last_used_at: NOW, device: "Chrome on macOS", ip: "203.0.113.0/24", current: true },
  { id: "f2", created_at: NOW, last_used_at: NOW, device: "Safari on iOS", ip: null, current: false },
];

beforeEach(() => {
  for (const m of [replace, logout, refreshUser, apiFetch, apiJson]) m.mockReset();
  logout.mockResolvedValue(undefined);
});

describe("SessionsSection", () => {
  beforeEach(() => apiJson.mockResolvedValue({ ok: true, status: 200, data: { sessions: SESSIONS } }));

  it("lists devices, marks this one, and masks the network", async () => {
    render(<SessionsSection />);
    expect(await screen.findByText("Chrome on macOS")).toBeInTheDocument();
    expect(screen.getByText("this device")).toBeInTheDocument();
    expect(screen.getByText("203.0.113.0/24")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Revoke Safari on iOS/ })).toBeInTheDocument();
  });

  it("revokes another device and reloads the list", async () => {
    apiFetch.mockResolvedValue(new Response("{}", { status: 200 }));
    render(<SessionsSection />);
    await userEvent.click(await screen.findByRole("button", { name: /Revoke Safari on iOS/ }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/api/me/sessions/f2", { method: "DELETE" }));
    await waitFor(() => expect(apiJson).toHaveBeenCalledTimes(2));
    expect(replace).not.toHaveBeenCalled();
  });

  it("signing this device out leaves for the sign-in page", async () => {
    apiFetch.mockResolvedValue(new Response("{}", { status: 200 }));
    render(<SessionsSection />);
    await userEvent.click(await screen.findByRole("button", { name: /Sign out of this device \(Chrome on macOS\)/ }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/login"));
    expect(logout).toHaveBeenCalled();
  });

  it("sign out everywhere calls logout-all and leaves", async () => {
    apiFetch.mockResolvedValue(new Response("{}", { status: 200 }));
    render(<SessionsSection />);
    await userEvent.click(await screen.findByRole("button", { name: "Sign out everywhere" }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/api/auth/logout-all", { method: "POST" }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/login"));
  });

  it("shows an error instead of an empty list when loading fails", async () => {
    apiJson.mockResolvedValue({ ok: false, status: 500, data: null });
    render(<SessionsSection />);
    expect(await screen.findByRole("alert")).toHaveTextContent("could not be loaded");
  });
});

describe("UsageBars", () => {
  it("shows each day's real count, today last, scaled to the daily cap", () => {
    const history = [{ date: "2026-10-22", used: 30 }, { date: "2026-10-23", used: 150 }, { date: "2026-10-24", used: 0 }];
    render(<UsageBars history={history} limit={300} />);
    const items = within(screen.getByRole("list", { name: /last 7 days/ })).getAllByRole("listitem");
    expect(items.map((i) => i.textContent)).toEqual(["Thu30 units", "Fri150 units", "Today0 units"]);
    expect(items[1].querySelector("span[style]")).toHaveStyle({ width: "50%" });
  });
});

describe("DataSection", () => {
  const open = async (user: User = USER) => {
    render(<DataSection user={user} />);
    await userEvent.click(screen.getByRole("button", { name: /Delete my account/ }));
    return screen.findByRole("dialog");
  };

  it("only accepts the exact email, case-insensitively", () => {
    expect(emailMatches(" ADA@example.com ", "ada@example.com")).toBe(true);
    expect(emailMatches("ada@example.co", "ada@example.com")).toBe(false);
  });

  it("keeps delete disabled until the email and password are given, then deletes and leaves", async () => {
    apiFetch.mockResolvedValue(new Response("{}", { status: 200 }));
    const dialog = await open();
    const del = within(dialog).getByRole("button", { name: "Delete account forever" });
    expect(del).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText("Your email"), "ada@example.com");
    expect(del).toBeDisabled();
    await userEvent.type(within(dialog).getByLabelText("Password"), "hunter2 hunter2");
    expect(del).toBeEnabled();
    await userEvent.click(del);
    await waitFor(() => expect(apiFetch).toHaveBeenCalled());
    const [path, init] = apiFetch.mock.calls[0];
    expect(path).toBe("/api/me");
    expect(init.method).toBe("DELETE");
    expect(JSON.parse(init.body)).toEqual({ password: "hunter2 hunter2" });
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/"));
  });

  it("a wrong password is reported and nothing leaves the page", async () => {
    apiFetch.mockResolvedValue(new Response(JSON.stringify({ detail: "password required to delete the account" }), { status: 403 }));
    const dialog = await open();
    await userEvent.type(within(dialog).getByLabelText("Your email"), "ada@example.com");
    await userEvent.type(within(dialog).getByLabelText("Password"), "wrong wrong");
    await userEvent.click(within(dialog).getByRole("button", { name: "Delete account forever" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("not right");
    expect(replace).not.toHaveBeenCalled();
  });

  it("a GitHub-only account has no password field, and an old sign-in is sent to sign in again", async () => {
    apiFetch.mockResolvedValue(new Response(JSON.stringify({ detail: "sign in again to delete the account" }), { status: 403 }));
    const dialog = await open({ ...USER, has_password: false });
    expect(within(dialog).queryByLabelText("Password")).toBeNull();
    await userEvent.type(within(dialog).getByLabelText("Your email"), "ada@example.com");
    await userEvent.click(within(dialog).getByRole("button", { name: "Delete account forever" }));
    expect(await within(dialog).findByRole("button", { name: "Sign in again" })).toBeInTheDocument();
  });

  it("downloads the export", async () => {
    apiFetch.mockResolvedValue(new Response("{}", { status: 200, headers: { "content-disposition": 'attachment; filename="groundx-export-2026-10-24.json"' } }));
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    render(<DataSection user={USER} />);
    await userEvent.click(screen.getByRole("button", { name: "Export my data" }));
    await waitFor(() => expect(click).toHaveBeenCalled());
    expect(apiFetch).toHaveBeenCalledWith("/api/me/export");
  });
});

describe("SignInMethodsSection", () => {
  const none = { linked: false, error: null };

  it("changing a password needs the current one and sends both", async () => {
    apiJson.mockResolvedValue({ ok: true, status: 200, data: { user: USER } });
    render(<SignInMethodsSection user={USER} linkResult={none} />);
    const submit = screen.getByRole("button", { name: "Change password" });
    expect(submit).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Current password"), "old old old old");
    await userEvent.type(screen.getByLabelText("New password"), "a brand new password");
    await userEvent.click(submit);
    await waitFor(() => expect(apiJson).toHaveBeenCalled());
    const [path, init] = apiJson.mock.calls[0];
    expect(path).toBe("/api/me/password");
    expect(JSON.parse(init.body)).toEqual({ current_password: "old old old old", new_password: "a brand new password" });
    expect(await screen.findByRole("status")).toHaveTextContent("other devices were signed out");
  });

  it("a GitHub-only account sets a first password without a current one", async () => {
    render(<SignInMethodsSection user={{ ...USER, has_password: false, identities: [{ provider: "github", login: "octo" }] }} linkResult={none} />);
    expect(screen.queryByLabelText("Current password")).toBeNull();
    expect(screen.getByText(/linked as octo/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Unlink GitHub" })).toBeDisabled();
    expect(screen.getByText(/Set a password first/)).toBeInTheDocument();
  });

  it("offers Link GitHub (to the API's link flow) and shows the result of a link attempt", () => {
    const { rerender } = render(<SignInMethodsSection user={USER} linkResult={none} />);
    expect(screen.getByRole("link", { name: "Link GitHub" })).toHaveAttribute("href", "http://api.test/api/auth/github/start?link=1");
    rerender(<SignInMethodsSection user={USER} linkResult={{ linked: false, error: "github_already_linked" }} />);
    expect(screen.getByRole("alert")).toHaveTextContent("already linked");
    rerender(<SignInMethodsSection user={USER} linkResult={{ linked: true, error: null }} />);
    expect(screen.getByRole("status")).toHaveTextContent("GitHub is now linked");
  });

  it("unlinks when a password exists", async () => {
    apiJson.mockResolvedValue({ ok: true, status: 200, data: USER });
    render(<SignInMethodsSection user={{ ...USER, identities: [{ provider: "github", login: "octo" }] }} linkResult={none} />);
    await userEvent.click(screen.getByRole("button", { name: "Unlink GitHub" }));
    await waitFor(() => expect(apiJson).toHaveBeenCalledWith("/api/me/identities/github/unlink", { method: "POST" }));
    expect(refreshUser).toHaveBeenCalled();
  });
});
