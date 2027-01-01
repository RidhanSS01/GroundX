import { describe, expect, it, vi } from "vitest";
import { createApiClient } from "./apiClient";

const json = (status: number, body: unknown = {}) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const delay = (ms: number) => new Promise((r) => setTimeout(r, ms));

function setup(handler: (path: string, init: RequestInit, calls: string[]) => Response | Promise<Response>, cookie: string | null = "csrf-cookie") {
  const calls: string[] = [];
  const inits: { path: string; init: RequestInit }[] = [];
  const fetchImpl = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const path = String(input).replace("http://api", "");
    calls.push(`${(init?.method ?? "GET").toUpperCase()} ${path}`);
    inits.push({ path, init: init ?? {} });
    return handler(path, init ?? {}, calls);
  }) as unknown as typeof fetch;
  const clock = { t: 1_000_000 };
  const client = createApiClient({
    baseUrl: "http://api",
    fetchImpl,
    getCookie: (name) => (name === "gx_csrf" ? cookie : null),
    now: () => clock.t,
  });
  return { client, calls, inits, clock, fetchImpl };
}

describe("single-flight refresh", () => {
  it("two parallel 401s trigger exactly one /refresh call, and both requests are retried", async () => {
    let accessValid = false;
    const { client, calls } = setup(async (path) => {
      if (path === "/api/auth/refresh") {
        await delay(20);
        accessValid = true;
        return json(200, { user: {} });
      }
      return accessValid ? json(200, { path }) : json(401, { detail: "not signed in" });
    });

    const [a, b] = await Promise.all([client.request("/api/me/usage"), client.request("/api/logs")]);

    expect(a.status).toBe(200);
    expect(b.status).toBe(200);
    expect(calls.filter((c) => c === "POST /api/auth/refresh")).toHaveLength(1);
    expect(calls.filter((c) => c === "GET /api/me/usage")).toHaveLength(2); // original + one retry
    expect(calls.filter((c) => c === "GET /api/logs")).toHaveLength(2);
  });

  it("a failed refresh signs out once, does not retry, and returns the 401", async () => {
    const { client, calls } = setup(async (path) => {
      if (path === "/api/auth/refresh") {
        await delay(10);
        return json(401, { detail: "session expired" });
      }
      return json(401, {});
    });
    const signedOut = vi.fn();
    client.onSignedOut(signedOut);

    const [a, b] = await Promise.all([client.request("/api/logs"), client.request("/api/me/usage")]);

    expect([a.status, b.status]).toEqual([401, 401]);
    expect(calls.filter((c) => c === "POST /api/auth/refresh")).toHaveLength(1);
    expect(calls.filter((c) => c === "GET /api/logs")).toHaveLength(1); // no retry
    expect(signedOut).toHaveBeenCalledTimes(2); // once per request that ended signed out
  });

  it("a 409 from refresh (another tab rotated first) is retried once", async () => {
    let refreshCalls = 0;
    let valid = false;
    const { client } = setup((path) => {
      if (path === "/api/auth/refresh") {
        refreshCalls += 1;
        if (refreshCalls === 1) return json(409, { error: "retry" });
        valid = true;
        return json(200);
      }
      return valid ? json(200) : json(401);
    });
    expect((await client.request("/api/logs")).status).toBe(200);
    expect(refreshCalls).toBe(2);
  });

  it("gives up after a second 409", async () => {
    let refreshCalls = 0;
    const { client } = setup((path) => {
      if (path === "/api/auth/refresh") {
        refreshCalls += 1;
        return json(409, { error: "retry" });
      }
      return json(401);
    });
    expect((await client.request("/api/logs")).status).toBe(401);
    expect(refreshCalls).toBe(2);
  });

  it("retries a request only once, even if it is still 401 after a good refresh", async () => {
    const { client, calls } = setup((path) => (path === "/api/auth/refresh" ? json(200) : json(401)));
    expect((await client.request("/api/logs")).status).toBe(401);
    expect(calls.filter((c) => c === "GET /api/logs")).toHaveLength(2);
    expect(calls.filter((c) => c === "POST /api/auth/refresh")).toHaveLength(1);
  });

  it("does not refresh again when a refresh just succeeded (late 401 from a parallel request)", async () => {
    const { client, calls, clock } = setup((path) => (path === "/api/auth/refresh" ? json(200) : json(401)));
    await client.request("/api/logs");
    clock.t += 1000;
    await client.request("/api/me/usage");
    expect(calls.filter((c) => c === "POST /api/auth/refresh")).toHaveLength(1);
    clock.t += 5000;
    await client.request("/api/logs");
    expect(calls.filter((c) => c === "POST /api/auth/refresh")).toHaveLength(2);
  });

  it("noRefresh (login, signup) returns the 401 untouched", async () => {
    const { client, calls } = setup(() => json(401, { detail: "invalid email or password" }));
    const resp = await client.request("/api/auth/login", { method: "POST", body: "{}", noRefresh: true });
    expect(resp.status).toBe(401);
    expect(calls.some((c) => c.includes("refresh"))).toBe(false);
  });
});

describe("CSRF and credentials", () => {
  it("adds X-CSRF-Token to state-changing calls only, and always sends credentials", async () => {
    const { client, inits } = setup(() => json(200));
    await client.request("/api/logs");
    await client.request("/api/feedback/q1", { method: "POST", body: JSON.stringify({ rating: "up" }) });
    await client.request("/api/me", { method: "DELETE", body: "{}" });
    const [get, post, del] = inits;
    expect(new Headers(get.init.headers).has("X-CSRF-Token")).toBe(false);
    expect(new Headers(post.init.headers).get("X-CSRF-Token")).toBe("csrf-cookie");
    expect(new Headers(post.init.headers).get("Content-Type")).toBe("application/json");
    expect(new Headers(del.init.headers).get("X-CSRF-Token")).toBe("csrf-cookie");
    expect(inits.every((c) => c.init.credentials === "include")).toBe(true);
  });

  it("fetches the token once when the cookie is not readable (different host in production)", async () => {
    const { client, calls, inits } = setup((path) => (path === "/api/auth/csrf" ? json(200, { csrf_token: "from-server" }) : json(200)), null);
    await Promise.all([
      client.request("/api/a", { method: "POST", body: "{}" }),
      client.request("/api/b", { method: "POST", body: "{}" }),
    ]);
    expect(calls.filter((c) => c === "GET /api/auth/csrf")).toHaveLength(1);
    const posts = inits.filter((c) => c.init.method === "POST");
    expect(posts.map((p) => new Headers(p.init.headers).get("X-CSRF-Token"))).toEqual(["from-server", "from-server"]);
  });

  it("re-fetches the token and retries once after a CSRF 403 (the token rotates at sign-in)", async () => {
    let csrfFetches = 0;
    const { client, calls, inits } = setup((path, init) => {
      if (path === "/api/auth/csrf") {
        csrfFetches += 1;
        return json(200, { csrf_token: csrfFetches === 1 ? "stale" : "fresh" });
      }
      return new Headers(init.headers).get("X-CSRF-Token") === "fresh"
        ? json(200, { ok: true })
        : json(403, { error: "csrf" });
    }, null);

    const resp = await client.request("/api/x", { method: "POST", body: "{}" });

    expect(resp.status).toBe(200);
    expect(csrfFetches).toBe(2);
    expect(calls.filter((c) => c === "POST /api/x")).toHaveLength(2);
    expect(new Headers(inits.filter((c) => c.path === "/api/x")[1].init.headers).get("X-CSRF-Token")).toBe("fresh");
  });

  it("does not retry a non-CSRF 403", async () => {
    const { client, calls } = setup(() => json(403, { detail: "admin only" }));
    expect((await client.request("/api/admin/x", { method: "POST", body: "{}" })).status).toBe(403);
    expect(calls.filter((c) => c === "POST /api/admin/x")).toHaveLength(1);
  });
});
