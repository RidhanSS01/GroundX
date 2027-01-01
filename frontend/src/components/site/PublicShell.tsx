import SiteFooter from "./SiteFooter";
import SiteHeader from "./SiteHeader";

/** Header, main landmark and footer for the public pages (landing has its own sections). */
export default function PublicShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col">
      <SiteHeader />
      <main id="main" className="mx-auto w-full max-w-[1200px] flex-1 px-4 py-10 sm:px-6">{children}</main>
      <SiteFooter />
    </div>
  );
}
