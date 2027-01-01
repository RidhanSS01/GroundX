"use client";

import "./globals.css";

/** Last resort: the root layout itself failed, so this page brings its own <html> and uses no providers. */
export default function GlobalError({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <html lang="en">
      <body className="min-h-dvh bg-bg text-text">
        <main className="mx-auto flex max-w-[520px] flex-col items-center gap-4 px-4 py-24 text-center">
          <h1 className="text-[32px] font-semibold tracking-tight">GroundX hit a problem.</h1>
          <p className="text-text-2">Reload the page. If it keeps happening, come back in a few minutes.</p>
          <button type="button" onClick={reset} className="h-10 rounded-lg bg-brand px-4 font-semibold text-on-brand">Reload</button>
        </main>
      </body>
    </html>
  );
}
