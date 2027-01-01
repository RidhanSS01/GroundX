import { createApiClient } from "./apiClient";

export const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export const api = createApiClient({ baseUrl: API_BASE });

export const apiFetch = api.request;

export async function apiJson<T>(path: string, init?: Parameters<typeof apiFetch>[1]): Promise<{ ok: boolean; status: number; data: T; headers: Headers }> {
  const resp = await apiFetch(path, init);
  let data: unknown = null;
  try {
    data = await resp.json();
  } catch {
    // empty or non-JSON body
  }
  return { ok: resp.ok, status: resp.status, data: data as T, headers: resp.headers };
}

export function jsonBody(value: unknown): { body: string } {
  return { body: JSON.stringify(value) };
}
