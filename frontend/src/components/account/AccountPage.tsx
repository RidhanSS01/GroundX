"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect } from "react";
import { useAuth } from "@/components/AuthProvider";
import PublicShell from "@/components/site/PublicShell";
import { Skeleton } from "@/components/ui/skeleton";
import AppearanceSection from "./AppearanceSection";
import DataSection from "./DataSection";
import ProfileSection from "./ProfileSection";
import SessionsSection from "./SessionsSection";
import SignInMethodsSection from "./SignInMethodsSection";
import UsageSection from "./UsageSection";

const NAV = [
  ["profile", "Profile"], ["sign-in", "Sign-in methods"], ["sessions", "Sessions"], ["usage", "Usage"],
  ["data", "Your data"], ["appearance", "Appearance"], ["delete", "Delete account"],
] as const;

export default function AccountPage() {
  const { user, loading } = useAuth();
  const router = useRouter();
  const params = useSearchParams();

  useEffect(() => {
    if (!loading && !user) router.replace("/login?next=/account");
  }, [loading, user, router]);

  return (
    <PublicShell>
      <h1 className="mb-6 text-[32px] font-semibold tracking-tight">Account</h1>
      {!user ? (
        <div className="flex flex-col gap-4" role="status" aria-label="Loading your account">
          <Skeleton className="h-40 bg-card-2" />
          <Skeleton className="h-64 bg-card-2" />
        </div>
      ) : (
        <div className="grid gap-8 lg:grid-cols-[200px_minmax(0,1fr)]">
          <nav aria-label="Account sections" className="lg:sticky lg:top-6 lg:self-start">
            <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm lg:flex-col lg:gap-1">
              {NAV.map(([id, label]) => (
                <li key={id}><a href={`#${id}`} className="block rounded-md py-1 text-text-muted hover:text-text">{label}</a></li>
              ))}
            </ul>
          </nav>
          <div className="flex min-w-0 max-w-[760px] flex-col gap-6">
            <ProfileSection user={user} />
            <SignInMethodsSection user={user} linkResult={{ linked: params.get("linked") === "github", error: params.get("error") }} />
            <SessionsSection />
            <UsageSection />
            <DataSection user={user} />
            <AppearanceSection />
          </div>
        </div>
      )}
    </PublicShell>
  );
}
