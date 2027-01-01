// Server-side reads of public API endpoints (landing stats, library, sitemap). Browser calls go
// through lib/api.ts instead, which carries cookies and refreshes the session.
import { cacheLife } from "next/cache";

export interface CacheLife {
  stale: number;
  revalidate: number;
  expire: number;
}

/** Where the Next server reaches the API. API_INTERNAL_URL lets a container use a private address. */
export const SERVER_API_URL = process.env.API_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Fetched<T> = { ok: true; data: T } | { ok: false; status: number };

/**
 * One GET of the API, as a value (never a throw). Call it from inside a `"use cache"` function.
 *
 * A throw inside a cache fill is a fatal prerender error, so `next build` would fail whenever the
 * API is down (CI has no API). Instead a failure comes back as `{ok: false}` and the cache entry is
 * given a very short life: under 5 minutes makes it a dynamic hole resolved at request time, so
 * the outage is neither baked into the build nor remembered for an hour once the API is back.
 * A 404 is a real answer and is cached normally.
 */
export async function fetchCached<T>(path: string, life: CacheLife): Promise<Fetched<T>> {
  try {
    const resp = await fetch(`${SERVER_API_URL}${path}`, { headers: { Accept: "application/json" }, signal: AbortSignal.timeout(8000) });
    if (resp.ok) {
      cacheLife(life);
      return { ok: true, data: (await resp.json()) as T };
    }
    cacheLife(resp.status === 404 ? life : { stale: 10, revalidate: 20, expire: 60 });
    return { ok: false, status: resp.status };
  } catch {
    cacheLife({ stale: 10, revalidate: 20, expire: 60 });
    return { ok: false, status: 0 };
  }
}
