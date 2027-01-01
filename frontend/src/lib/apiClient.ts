export interface ApiClientOptions {
  baseUrl: string;
  fetchImpl?: typeof fetch;
  getCookie?: (name: string) => string | null;
  now?: () => number;
}

export type RequestOptions = RequestInit & { noRefresh?: boolean };

const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);
const CSRF_COOKIE = "gx_csrf";
const RECENT_REFRESH_MS = 3000;

function browserCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.split("; ").find((c) => c.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
}

export function createApiClient(options: ApiClientOptions) {
  const doFetch: typeof fetch = options.fetchImpl ?? ((...args) => fetch(...args));
  const getCookie = options.getCookie ?? browserCookie;
  const now = options.now ?? Date.now;

  let csrfCache: string | null = null;
  let csrfInflight: Promise<string> | null = null;
  let refreshInflight: Promise<boolean> | null = null;
  let lastRefreshOk = -Infinity;
  const signedOutListeners = new Set<() => void>();

  async function csrfToken(force = false): Promise<string> {
    if (!force) {
      // The cookie is the freshest copy (it rotates on sign-in); fall back to the token the
      // server returned, which also works when the page and API are on different hosts.
      const fromCookie = getCookie(CSRF_COOKIE);
      if (fromCookie) return fromCookie;
      if (csrfCache) return csrfCache;
    }
    csrfInflight ??= (async () => {
      const resp = await doFetch(`${options.baseUrl}/api/auth/csrf`, { credentials: "include" });
      const body = (await resp.json()) as { csrf_token: string };
      csrfCache = body.csrf_token;
      return csrfCache;
    })().finally(() => {
      csrfInflight = null;
    });
    return csrfInflight;
  }

  async function raw(path: string, init: RequestOptions, forceCsrf = false): Promise<Response> {
    const method = (init.method ?? "GET").toUpperCase();
    const headers = new Headers(init.headers);
    if (UNSAFE.has(method)) headers.set("X-CSRF-Token", await csrfToken(forceCsrf));
    if (typeof init.body === "string" && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    const { noRefresh: _noRefresh, ...rest } = init;
    void _noRefresh;
    return doFetch(`${options.baseUrl}${path}`, { ...rest, method, headers, credentials: "include" });
  }

  async function isCsrfFailure(resp: Response): Promise<boolean> {
    if (resp.status !== 403) return false;
    try {
      return ((await resp.clone().json()) as { error?: string }).error === "csrf";
    } catch {
      return false;
    }
  }

  async function doRefresh(): Promise<boolean> {
    for (let attempt = 0; attempt < 2; attempt++) {
      const resp = await raw("/api/auth/refresh", { method: "POST" });
      if (resp.ok) {
        lastRefreshOk = now();
        return true;
      }
      // 409: another tab rotated the token a moment ago and its new cookie is already in the
      // browser, so one more try carries it.
      if (resp.status === 409 && attempt === 0) continue;
      return false;
    }
    return false;
  }

  // Single flight: every request that sees a 401 while a refresh is running waits for that one call.
  function refreshSession(): Promise<boolean> {
    refreshInflight ??= doRefresh()
      .catch(() => false)
      .finally(() => {
        refreshInflight = null;
      });
    return refreshInflight;
  }

  async function request(path: string, init: RequestOptions = {}): Promise<Response> {
    const unsafe = UNSAFE.has((init.method ?? "GET").toUpperCase());
    let resp = await raw(path, init);

    if (unsafe && (await isCsrfFailure(resp))) {
      csrfCache = null;
      resp = await raw(path, init, true);
    }

    if (resp.status === 401 && !init.noRefresh) {
      const recent = now() - lastRefreshOk < RECENT_REFRESH_MS;
      const ok = recent || (await refreshSession());
      if (!ok) {
        signedOutListeners.forEach((listener) => listener());
        return resp;
      }
      resp = await raw(path, init);
    }
    return resp;
  }

  return {
    request,
    refreshSession,
    onSignedOut(listener: () => void) {
      signedOutListeners.add(listener);
      return () => {
        signedOutListeners.delete(listener);
      };
    },
  };
}
