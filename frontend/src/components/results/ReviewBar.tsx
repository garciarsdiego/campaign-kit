import { Button } from '../common/Button'

export function ReviewBar({
  changeCount,
  onSend,
}: {
  changeCount: number
  onSend: () => void
}) {
  if (changeCount === 0) return null

  return (
    <div className="fixed inset-x-0 bottom-0 z-sticky flex justify-center px-4 pb-5 motion-safe:animate-fade-up">
      <div className="flex items-center gap-4 rounded-full border border-border-strong bg-bg-raised px-5 py-3 shadow-2xl">
        <span className="text-sm text-text-muted">
          {changeCount} change{changeCount === 1 ? '' : 's'} to review
        </span>
        <Button variant="primary" size="sm" onClick={onSend}>
          Send review ({changeCount})
        </Button>
      </div>
    </div>
  )
}
