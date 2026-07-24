import type { Run } from '../../api'
import { formatRunLabel } from '../../lib/format'
import { Chip } from '../common/Chip'
import { Button } from '../common/Button'
import { Tooltip } from '../common/Tooltip'
import { Logo } from '../common/Logo'
import { Spinner } from '../common/Spinner'

interface ResultsHeaderProps {
  run: Run
  onOpenHowItWorks: () => void
  onNewCampaign: () => void
  onExport: () => void
  missingAssets: string[]
  exporting: boolean
}

export function ResultsHeader({
  run,
  onOpenHowItWorks,
  onNewCampaign,
  onExport,
  missingAssets,
  exporting,
}: ResultsHeaderProps) {
  const label = formatRunLabel(run.run_id, run.source_url, run.out_of_base)
  const canExport = missingAssets.length === 0

  const exportButton = (
    <Button variant="primary" onClick={onExport} disabled={!canExport || exporting}>
      {exporting ? (
        <>
          <Spinner size={14} /> Exporting…
        </>
      ) : (
        'Export campaign'
      )}
    </Button>
  )

  return (
    <header className="sticky top-0 z-sticky flex flex-wrap items-center justify-between gap-3 border-b border-border bg-bg-base/90 px-6 py-3.5 backdrop-blur">
      <div className="flex min-w-0 items-center gap-3">
        <Logo size={24} />
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <span className="truncate text-sm font-medium text-text">{label}</span>
          <Chip tone={run.mode === 'live' ? 'primary' : 'neutral'}>
            {run.mode === 'live' ? 'Live' : 'Cached'}
          </Chip>
          {run.profile && <Chip tone="neutral">{run.profile.label}</Chip>}
        </div>
      </div>

      <div className="flex items-center gap-2.5">
        <Button variant="ghost" size="sm" onClick={onOpenHowItWorks}>
          How it works
        </Button>
        <Button variant="ghost" size="sm" onClick={onNewCampaign}>
          New campaign
        </Button>
        {canExport ? (
          exportButton
        ) : (
          <Tooltip label={`Approve all assets first — missing: ${missingAssets.join(', ')}`}>
            {exportButton}
          </Tooltip>
        )}
      </div>
    </header>
  )
}
