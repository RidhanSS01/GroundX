"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, apiFetch, apiJson } from "@/lib/api";
import type { Usage, User } from "@/lib/types";

interface AuthState {
  user: User | null;
  loading: boolean;
  usage: Usage | null;
  refreshUser: () => Promise<User | null>;
  refreshUsage: () => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}

export default function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [usage, setUsage] = useState<Usage | null>(null);

  const refreshUser = useCallback(async () => {
    const res = await apiJson<User>("/api/auth/me");
    const next = res.ok ? res.data : null;
    setUser(next);
    return next;
  }, []);

  const refreshUsage = useCallback(async () => {
    const res = await apiJson<Usage>("/api/me/usage", { noRefresh: true });
    setUsage(res.ok ? res.data : null);
  }, []);

  const logout = useCallback(async () => {
    await apiFetch("/api/auth/logout", { method: "POST", noRefresh: true });
    setUser(null);
    await refreshUsage();
  }, [refreshUsage]);

  useEffect(() => api.onSignedOut(() => setUser(null)), []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const [me, use] = await Promise.all([
        apiJson<User>("/api/auth/me"),
        apiJson<Usage>("/api/me/usage", { noRefresh: true }),
      ]);
      if (cancelled) return;
      setUser(me.ok ? me.data : null);
      setUsage(use.ok ? use.data : null);
      setLoading(false);
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const value = useMemo(
    () => ({ user, loading, usage, refreshUser, refreshUsage, logout }),
    [user, loading, usage, refreshUser, refreshUsage, logout],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
