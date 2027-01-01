import Link from "next/link";
import { REPO_URL } from "@/lib/site";

export default function SiteFooter() {
  return (
    <footer className="border-t border-divider">
      <div className="mx-auto flex max-w-[1200px] flex-wrap gap-x-6 gap-y-2 px-4 py-7 text-[13px] text-text-subtle sm:px-6">
        <span>GroundX</span>
        <Link href="/library" className="hover:text-text">Library</Link>
        <a href={REPO_URL} className="hover:text-text" rel="noopener noreferrer">Source code</a>
        <Link href="/login" className="hover:text-text">Sign in</Link>
        <span className="sm:ml-auto">Built as an open learning project</span>
      </div>
    </footer>
  );
}
