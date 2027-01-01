/** Only same-site relative paths are allowed as a post-login destination (no open redirect). */
export function safeNext(value: string | null | undefined): string {
  if (!value || !value.startsWith("/") || value.startsWith("//")) return "/";
  if (value.includes("\\") || /[\u0000-\u001f]/.test(value) || value.split("?")[0].includes("://")) return "/";
  return value;
}

export const GITHUB_ERRORS: Record<string, string> = {
  github_denied: "GitHub sign-in was cancelled.",
  github_failed: "GitHub sign-in failed. Please try again.",
  github_no_verified_email: "Your GitHub account has no verified primary email address.",
  link_requires_password_login:
    "An account with this email already exists but its email is not verified. Sign in with your password and verify your email first, then link GitHub.",
  account_disabled: "This account is disabled.",
};
