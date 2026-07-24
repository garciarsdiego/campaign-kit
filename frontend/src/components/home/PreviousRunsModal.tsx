import { useEffect, useState } from 'react'
import { api, ApiError, type RunListItem } from '../../api'
import { Modal } from '../common/Modal'
import { Chip } from '../common/Chip'
import { Spinner } from '../common/Spinner'

interface PreviousRunsModalProps {
  open: boolean
  onClose: () => void
  onSelect: (runId: string) => void
}

export function PreviousRunsModal({ open, onClose, onSelect }: PreviousRunsModalProps) {
  const [runs, setRuns] = useState<RunListItem[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [openingId, setOpeningId] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    setRuns(null)
    setError(null)
    api
      .listRuns()
      .then(setRuns)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Could not load runs.'))
  }, [open])

  async function handleSelect(runId: string) {
    setOpeningId(runId)
    try {
      onSelect(runId)
    } finally {
      setOpeningId(null)
    }
  }

  return (
    <Modal open={open} onClose={onClose} width="md" labelledBy="previous-runs-title">
      <div className="flex items-center justify-between border-b border-border px-5 py-4">
        <h2 id="previous-runs-title" className="text-base font-semibold text-text">
          Open previous run
        </h2>
        <button
          type="button"
          onClick={onClose}
          className="rounded-md p-1 text-text-faint transition-colors hover:bg-bg-raised-2 hover:text-text"
          aria-label="Close"
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none">
            <path d="M6 6l12 12M18 6L6 18" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
          </svg>
        </button>
      </div>

      <div className="max-h-[60vh] overflow-y-auto px-2 py-2">
        {error && <p className="px-3 py-4 text-sm text-danger">{error}</p>}
        {!error && !runs && (
          <div className="flex items-center gap-2 px-3 py-6 text-sm text-text-muted">
            <Spinner size={16} /> Loading runs…
          </div>
        )}
        {!error && runs?.length === 0 && (
          <p className="px-3 py-6 text-sm text-text-muted">No runs yet — generate your first campaign.</p>
        )}
        {!error &&
          runs?.map((r) => (
            <button
              key={r.run_id}
              type="button"
              onClick={() => handleSelect(r.run_id)}
              disabled={openingId !== null}
              className="flex w-full items-center justify-between gap-3 rounded-lg px-3 py-3 text-left transition-colors duration-150 ease-out hover:bg-bg-raised-2 disabled:opacity-60"
            >
              <span className="truncate text-sm text-text">
                {r.label.replace(/ · out-of-base$/, '')}
              </span>
              <span className="flex shrink-0 items-center gap-2">
                {r.out_of_base && <Chip tone="warning">out-of-base</Chip>}
                {openingId === r.run_id && <Spinner size={14} />}
              </span>
            </button>
          ))}
      </div>
    </Modal>
  )
}
