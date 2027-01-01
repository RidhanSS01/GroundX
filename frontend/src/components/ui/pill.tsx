import { cn } from "cn";

const TONES = {
  neutral: "border-border-strong text-text-2",
  ok: "border-reviewed-border text-reviewed-fg",
  warn: "border-warning-border text-warning",
  danger: "border-danger-border text-danger-fg",
  brand: "border-reviewed-border text-brand",
} as const;

export type PillTone = keyof typeof TONES;

/** Small mono label used for states (reviewed, circuit state, reasons). */
export function Pill({ tone = "neutral", className, children }: { tone?: PillTone; className?: string; children: React.ReactNode }) {
  return (
    <span className={cn("inline-flex items-center rounded-[5px] border px-[7px] py-px font-mono text-[11px] leading-[1.5] whitespace-nowrap", TONES[tone], className)}>
      {children}
    </span>
  );
}
