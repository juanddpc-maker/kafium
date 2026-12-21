/**
 * Placeholder Kafium mark: an abstract K whose strokes read as a coffee bean
 * split and a flow line. A proper logo exploration (brief §3.2) is a design task.
 */
export function KafiumLogo({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden="true" fill="none">
      <rect width="32" height="32" rx="8" className="fill-primary" />
      <path
        d="M11 8v16"
        className="stroke-primary-foreground"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
      <path
        d="M21.5 8C17 11 14 13.5 12.5 16c1.5 2.5 4.5 5 9 8"
        className="stroke-accent"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
    </svg>
  );
}
