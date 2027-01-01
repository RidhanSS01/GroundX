"use client";

import { useEffect, useState } from "react";
import { apiJson } from "@/lib/api";

interface State<T> {
  path: string | null;
  data: T | null;
  error: string | null;
}

/** Fetches an admin endpoint; `reload()` fetches again. `loading` is true until the current path has answered. */
export function useAdminData<T>(path: string | null) {
  const [state, setState] = useState<State<T>>({ path: null, data: null, error: null });
  const [key, setKey] = useState(0);

  useEffect(() => {
    if (!path) return;
    let cancelled = false;
    apiJson<T>(path)
      .then((res) => {
        if (cancelled) return;
        setState(res.ok ? { path, data: res.data, error: null } : { path, data: null, error: `The server answered ${res.status}.` });
      })
      .catch(() => !cancelled && setState({ path, data: null, error: "Could not reach the server." }));
    return () => {
      cancelled = true;
    };
  }, [path, key]);

  const current = state.path === path;
  return {
    data: current ? state.data : null,
    error: current ? state.error : null,
    loading: path !== null && !current,
    reload: () => setKey((k) => k + 1),
  };
}
