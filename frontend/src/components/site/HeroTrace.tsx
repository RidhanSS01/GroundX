const STEPS = [
  { name: "L1 intent", result: "miss", on: false },
  { name: "L2 anchor", result: "miss · best 0.86", on: false },
  { name: "L3 hybrid search", result: "BM25 + vectors · 40", on: true },
  { name: "rerank", result: "top 0.91", on: true },
  { name: "answer", result: "2 sources · databases", on: true },
];

/** Static illustration of the retrieval trace. It is labelled "Example" because its values are not live. */
export default function HeroTrace() {
  return (
    <figure aria-label="Example retrieval trace" className="flex min-w-0 flex-col gap-3.5 rounded-2xl border border-divider bg-panel p-5">
      <figcaption className="flex items-center gap-2">
        <span className="size-2 rounded-full bg-brand" aria-hidden />
        <span className="font-mono text-xs text-text-muted">retrieval trace</span>
        <span className="ml-auto rounded-md border border-warning-border px-2 py-px font-mono text-[11px] text-warning">Example</span>
      </figcaption>
      <div className="rounded-[10px] border border-border bg-card-2 px-3 py-2.5 text-sm">
        When should I use a B-tree index instead of a hash index?
      </div>
      <ol className="flex flex-col gap-2.5">
        {STEPS.map((s) => (
          <li key={s.name} className="flex items-center gap-2.5 font-mono text-xs">
            <span className={`size-2 shrink-0 rounded-full ${s.on ? "bg-brand" : "border border-trace-arrow"}`} aria-hidden />
            <span className="w-[132px] shrink-0 text-text">{s.name}</span>
            <span className="min-w-0 text-text-muted">{s.result}</span>
          </li>
        ))}
      </ol>
      <p className="border-t border-divider pt-3 text-sm text-code-text">
        Use a B-tree when you need <strong>range queries or sorting</strong>; a hash index only answers exact matches{" "}
        <span className="font-mono text-xs text-brand">[1]</span> <span className="font-mono text-xs text-brand">[2]</span>
      </p>
      <div className="flex flex-wrap gap-2">
        {["[1] indexing.md › B-tree indexes", "[2] indexing.md › Hash indexes"].map((s) => (
          <span key={s} className="rounded-md border border-border px-2 py-0.5 font-mono text-[11px] text-text-2">{s}</span>
        ))}
      </div>
    </figure>
  );
}
