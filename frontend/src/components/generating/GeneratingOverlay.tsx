import { useEffect } from 'react'
import type { ProgressResponse, Run } from '../../api'
import { Button } from '../common/Button'
import { ProgressBar } from '../common/ProgressBar'
import { Spinner } from '../common/Spinner'
import { formatNumber, formatSeconds, formatUsd } from '../../lib/format'

interface GeneratingOverlayProps {
  progress: ProgressResponse | null
  error: string | null
  pendingRun: Run | null
  onCancel: () => void
  onViewResults: () => void
}

const AUTO_ADVANCE_MS = 1800

export function GeneratingOverlay({
  progress,
  error,
  pendingRun,
  onCancel,
  onViewResults,
}: GeneratingOverlayProps) {
  useEffect(() => {
    if (!pendingRun) return
    const t = window.setTimeout(onViewResults, AUTO_ADVANCE_MS)
    return () => window.clearTimeout(t)
  }, [pendingRun, onViewResults])

  return (
    <div className="fixed inset-0 z-overlay flex items-center justify-center bg-bg-base/80 p-4 backdrop-blur-[2px] motion-safe:animate-fade-in">
      <div className="w-full max-w-md rounded-2xl border border-border-strong bg-bg-raised p-6 shadow-2xl motion-safe:animate-fade-up">
        {error ? (
          <>
            <h2 className="text-base font-semibold text-text">Something went wrong</h2>
            <p className="mt-2 text-sm text-danger">{error}</p>
            <Button variant="secondary" className="mt-5 w-full" onClick={onCancel}>
              Back to start
            </Button>
          </>
        ) : pendingRun ? (
          <>
            <div className="mb-4 flex items-center gap-2 text-success">
              <CheckIcon />
              <h2 className="text-base font-semibold text-text">Campaign ready</h2>
            </div>
            {progress?.summary && (
              <dl className="grid grid-cols-3 gap-3 rounded-lg bg-bg-inset px-4 py-3">
                <SummaryStat label="Duration" value={formatSeconds(progress.summary.duration_s)} />
                <SummaryStat label="Tokens" value={formatNumber(progress.summary.tokens)} />
                <SummaryStat label="Cost" value={formatUsd(progress.summary.cost_usd)} />
              </dl>
            )}
            <Button variant="primary" className="mt-5 w-full" onClick={onViewResults}>
              View results
            </Button>
          </>
        ) : (
          <>
            <h2 className="text-base font-semibold text-text">Generating your campaign…</h2>
            <p className="mt-1 text-sm text-text-muted">
              This takes about a minute — brief, strategy, then four assets in parallel.
            </p>

            <div className="mt-5">
              <ProgressBar pct={progress?.pct ?? 0} />
            </div>

            <ul className="mt-4 flex flex-col gap-2.5">
              {progress?.stages && progress.stages.length > 0 ? (
                progress.stages.map((stage) => <StageRow key={stage.key} label={stage.label} state={stage.state} />)
              ) : (
                <StageRow label="Starting…" state="running" />
              )}
            </ul>

            <button
              type="button"
              onClick={onCancel}
              className="mt-6 text-sm text-text-faint transition-colors hover:text-text-muted"
            >
              Cancel
            </button>
          </>
        )}
      </div>
    </div>
  )
}

function StageRow({ label, state }: { label: string; state: 'pending' | 'running' | 'done' }) {
  return (
    <li className="flex items-center gap-2.5 text-sm">
      <span className="flex h-5 w-5 shrink-0 items-center justify-center">
        {state === 'done' && (
          <span className="flex h-4 w-4 items-center justify-center rounded-full bg-success/20 text-success">
            <CheckIcon small />
          </span>
        )}
        {state === 'running' && <Spinner size={16} />}
        {state === 'pending' && <span className="h-1.5 w-1.5 rounded-full bg-text-faint/50" />}
      </span>
      <span className={state === 'pending' ? 'text-text-faint' : 'text-text'}>{label}</span>
    </li>
  )
}

function SummaryStat({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col items-center text-center">
      <span className="text-sm font-semibold text-text">{value}</span>
      <span className="text-[0.6875rem] uppercase tracking-wide text-text-faint">{label}</span>
    </div>
  )
}

function CheckIcon({ small = false }: { small?: boolean }) {
  const size = small ? 10 : 16
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none">
      <path d="M5 13l5 5L19 7" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}
