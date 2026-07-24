export function ProgressBar({ pct }: { pct: number }) {
  const clamped = Math.max(0, Math.min(1, pct))
  return (
    <div
      role="progressbar"
      aria-valuenow={Math.round(clamped * 100)}
      aria-valuemin={0}
      aria-valuemax={100}
      className="h-1.5 w-full overflow-hidden rounded-full bg-bg-inset"
    >
      <div
        className="h-full rounded-full bg-gradient-to-r from-secondary-dark via-primary to-secondary-light transition-[width] duration-500 ease-out"
        style={{ width: `${clamped * 100}%` }}
      />
    </div>
  )
}
