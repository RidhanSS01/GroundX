import Link from "next/link";
import PublicShell from "./PublicShell";

/** The one 404 page. Also shown for /admin to anyone who is not an admin (the page should look like it does not exist). */
export default function NotFoundView() {
  return (
    <PublicShell>
      <div className="mx-auto flex max-w-[520px] flex-col items-center gap-4 py-16 text-center">
        <p className="font-mono text-sm tracking-wide text-brand">404</p>
        <h1 className="text-[32px] font-semibold tracking-tight">This page does not exist.</h1>
        <p className="text-text-2">The link may be old, or the page may have moved.</p>
        <nav aria-label="Where to go next" className="mt-2 flex flex-wrap justify-center gap-3 text-sm">
          <Link href="/" className="flex h-10 items-center rounded-lg bg-brand px-4 font-semibold text-on-brand hover:bg-brand/90">Home</Link>
          <Link href="/library" className="flex h-10 items-center rounded-lg border border-border-strong px-4 hover:bg-card-2">Library</Link>
          <Link href="/chat" className="flex h-10 items-center rounded-lg border border-border-strong px-4 hover:bg-card-2">Open the chat</Link>
        </nav>
      </div>
    </PublicShell>
  );
}
