import Link from "next/link";

/** A section that could not load: says so, and offers a way on. Never an empty page. */
export default function ErrorPanel({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div role="alert" className="rounded-xl border border-danger-border bg-danger-bg p-6 text-danger-fg">
      <p className="font-semibold">{title}</p>
      <p className="mt-1 text-sm">{children ?? "Please try again in a moment."}</p>
      <div className="mt-4 flex gap-3 text-sm">
        <Link href="/" className="underline underline-offset-3">Home</Link>
        <Link href="/chat" className="underline underline-offset-3">Open the chat</Link>
      </div>
    </div>
  );
}
