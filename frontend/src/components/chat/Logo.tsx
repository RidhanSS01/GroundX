export default function Logo({ size = 22, className }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 22 22" aria-hidden="true" className={className}>
      <rect x="3" y="3" width="16" height="12" rx="3" fill="none" stroke="var(--text)" strokeWidth="1.6" />
      <line x1="3" y1="19" x2="19" y2="19" stroke="var(--accent)" strokeWidth="2.2" strokeLinecap="round" />
    </svg>
  );
}
