"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useAuth } from "@/components/AuthProvider";

/** The landing page is static and public; a signed-in visitor is sent on to the app. */
export default function RedirectIfSignedIn({ to = "/chat" }: { to?: string }) {
  const { user, loading } = useAuth();
  const router = useRouter();
  useEffect(() => {
    if (!loading && user) router.replace(to);
  }, [loading, user, router, to]);
  return null;
}
