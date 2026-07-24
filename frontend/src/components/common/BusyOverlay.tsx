import { Spinner } from './Spinner'

export function BusyOverlay({ label }: { label: string }) {
  return (
    <div className="fixed inset-0 z-overlay flex items-center justify-center bg-bg-base/80 p-4 backdrop-blur-[2px] motion-safe:animate-fade-in">
      <div className="flex items-center gap-3 rounded-2xl border border-border-strong bg-bg-raised px-6 py-5 shadow-2xl motion-safe:animate-fade-up">
        <Spinner size={20} />
        <span className="text-sm font-medium text-text">{label}</span>
      </div>
    </div>
  )
}
