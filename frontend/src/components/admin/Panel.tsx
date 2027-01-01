import { Skeleton } from "@/components/ui/skeleton";

export function Panel({
  id, title, subtitle, actions, children,
}: { id: string; title: string; subtitle?: string; actions?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="min-w-0 scroll-mt-6 overflow-hidden rounded-xl border border-divider bg-panel">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-2 border-b border-divider px-4 py-4 sm:px-[18px]">
        <h2 id={`${id}-title`} className="text-[15px] font-semibold">{title}</h2>
        {subtitle && <span className="text-xs text-text-muted">{subtitle}</span>}
        {actions && <div className="flex flex-wrap items-center gap-2 sm:ml-auto">{actions}</div>}
      </div>
      {children}
    </section>
  );
}

export function PanelState({ loading, error, empty, emptyText, onRetry }: {
  loading: boolean; error: string | null; empty?: boolean; emptyText?: string; onRetry?: () => void;
}) {
  if (loading) {
    return (
      <div className="space-y-2 p-4" role="status" aria-label="Loading">
        <Skeleton className="h-10 bg-card-2" /><Skeleton className="h-10 bg-card-2" /><Skeleton className="h-10 bg-card-2" />
      </div>
    );
  }
  if (error) {
    return (
      <div role="alert" className="m-4 rounded-lg border border-danger-border bg-danger-bg px-3 py-2.5 text-sm text-danger-fg">
        {error}{" "}
        {onRetry && <button type="button" onClick={onRetry} className="underline underline-offset-3">Retry</button>}
      </div>
    );
  }
  if (empty) return <p className="p-6 text-center text-sm text-text-muted">{emptyText ?? "Nothing here."}</p>;
  return null;
}

export const FIELD = "h-9 rounded-lg border border-border-strong bg-card px-2.5 text-sm text-text";
