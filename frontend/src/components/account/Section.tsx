export default function Section({
  id, title, description, children, tone = "default",
}: {
  id: string;
  title: string;
  description?: string;
  children: React.ReactNode;
  tone?: "default" | "danger";
}) {
  return (
    <section
      aria-labelledby={`${id}-title`} id={id}
      className={`scroll-mt-6 rounded-[14px] border p-5 sm:p-6 ${tone === "danger" ? "border-danger-border" : "border-divider bg-panel"}`}
    >
      <h2 id={`${id}-title`} className="text-lg font-semibold">{title}</h2>
      {description && <p className="mt-1 max-w-[640px] text-sm text-text-muted">{description}</p>}
      <div className="mt-5 flex flex-col gap-4">{children}</div>
    </section>
  );
}

export function Notice({ tone, children }: { tone: "ok" | "error"; children: React.ReactNode }) {
  return (
    <p
      role={tone === "error" ? "alert" : "status"}
      className={`rounded-lg border px-3 py-2 text-sm ${tone === "error" ? "border-danger-border bg-danger-bg text-danger-fg" : "border-reviewed-border bg-accent-soft text-reviewed-fg"}`}
    >
      {children}
    </p>
  );
}
