import { useEffect, useRef, useState } from 'react'
import {
  api,
  ApiError,
  ASSET_ORDER,
  type AssetType,
  type ExportConflictPayload,
  type ExportFile,
  type Run,
} from '../../api'
import { extractDomain, resolveRunBrand } from '../../lib/format'
import { unapprovedAssets } from '../../lib/exportKit'
import { ResultsHeader } from './ResultsHeader'
import { AssetSection } from './AssetSection'
import { ReviewBar } from './ReviewBar'
import { ExportPanel } from './ExportPanel'
import { BusyOverlay } from '../common/BusyOverlay'
import { Toast } from '../common/Toast'
import { HowItWorksModal } from '../howItWorks/HowItWorksModal'
import type { DraftEntry } from './VariantReviewControl'

type Draft = Record<AssetType, Record<string, DraftEntry>>

function emptyDraft(): Draft {
  return { google_rsa: {}, linkedin: {}, nurture_email: {}, lp_hero: {} }
}

function isActionable(entry: DraftEntry | undefined): boolean {
  if (!entry) return false
  return Boolean(entry.comment?.trim()) || entry.status === 'disapproved'
}

interface ResultsScreenProps {
  run: Run
  onRunUpdate: (run: Run) => void
  onNewCampaign: () => void
}

export function ResultsScreen({ run, onRunUpdate, onNewCampaign }: ResultsScreenProps) {
  const [draft, setDraft] = useState<Draft>(emptyDraft)
  const lastRunId = useRef(run.run_id)
  const [approvingAssetType, setApprovingAssetType] = useState<AssetType | null>(null)
  const [regeneratingAssetType, setRegeneratingAssetType] = useState<AssetType | null>(null)
  const [reviewBusy, setReviewBusy] = useState(false)
  const [exportBusy, setExportBusy] = useState(false)
  const [exportFiles, setExportFiles] = useState<ExportFile[] | null>(null)
  const [howItWorksOpen, setHowItWorksOpen] = useState(false)
  const [banner, setBanner] = useState<string | null>(null)
  const [exportError, setExportError] = useState<string | null>(null)

  useEffect(() => {
    if (lastRunId.current !== run.run_id) {
      lastRunId.current = run.run_id
      setDraft(emptyDraft())
    }
  }, [run.run_id])

  useEffect(() => {
    if (!banner) return
    const t = window.setTimeout(() => setBanner(null), 4000)
    return () => window.clearTimeout(t)
  }, [banner])

  const brand = resolveRunBrand(run.source_url, run.out_of_base, run.run_brand)
  const domain = run.out_of_base ? brand.domain : run.source_url ? extractDomain(run.source_url) : 'academy.nebius.com'
  const missingAssets = unapprovedAssets(run)
  const changeCount = ASSET_ORDER.reduce(
    (sum, type) => sum + Object.values(draft[type]).filter(isActionable).length,
    0,
  )

  function handleDraftChange(assetType: AssetType, variantKey: string, next: DraftEntry) {
    setDraft((prev) => ({ ...prev, [assetType]: { ...prev[assetType], [variantKey]: next } }))
  }

  async function handleApprove(assetType: AssetType) {
    setApprovingAssetType(assetType)
    try {
      const updated = await api.approveAsset(run.run_id, assetType)
      onRunUpdate(updated)
    } catch (err) {
      setBanner(err instanceof ApiError ? err.message : 'Could not approve this asset.')
    } finally {
      setApprovingAssetType(null)
    }
  }

  /** Quick "Regenerate" action on a needs_human_edit asset — re-runs the
   * asset against the validator's own issues (asset-level feedback,
   * variant_index: null) without requiring the operator to type anything.
   * Goes through the same review endpoint as a manual disapprove/comment;
   * there is no separate regenerate endpoint in the API contract. */
  async function handleRegenerate(assetType: AssetType, record: Run['assets'][number]) {
    const issueSummary = record.issues
      .map((issue) => `[${issue.level}] ${issue.rule} @ ${issue.location}: ${issue.message}`)
      .join(' | ')
    setRegeneratingAssetType(assetType)
    try {
      const res = await api.submitReview(run.run_id, {
        items: [
          {
            asset_type: assetType,
            variant_index: null,
            comment: `Resolve the outstanding validation issues: ${issueSummary}`,
          },
        ],
      })
      onRunUpdate(res.run)
      setDraft((prev) => ({ ...prev, [assetType]: {} }))
      if (res.regenerated.length > 0) {
        setBanner(`Regenerated: ${res.regenerated.join(', ')}`)
      }
    } catch (err) {
      setBanner(err instanceof ApiError ? err.message : 'Could not regenerate this asset.')
    } finally {
      setRegeneratingAssetType(null)
    }
  }

  async function handleSendReview() {
    const items = ASSET_ORDER.flatMap((assetType) =>
      Object.entries(draft[assetType]).map(([key, entry]) => ({
        asset_type: assetType,
        variant_index: key === 'asset' ? null : Number(key),
        status: entry.status,
        comment: entry.comment?.trim() || undefined,
      })),
    ).filter((item) => item.status || item.comment)

    if (items.length === 0) return

    setReviewBusy(true)
    try {
      const res = await api.submitReview(run.run_id, { items })
      onRunUpdate(res.run)
      setDraft(emptyDraft())
      if (res.regenerated.length > 0) {
        setBanner(`Regenerated: ${res.regenerated.join(', ')}`)
      }
    } catch (err) {
      setBanner(err instanceof ApiError ? err.message : 'Could not apply your review.')
    } finally {
      setReviewBusy(false)
    }
  }

  async function handleExport() {
    setExportBusy(true)
    setExportError(null)
    try {
      const res = await api.exportRun(run.run_id)
      setExportFiles(res.files)
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        const payload = err.payload as ExportConflictPayload | undefined
        setExportError(`Not ready yet — missing: ${payload?.missing?.join(', ') ?? 'some assets'}`)
      } else {
        setExportError(err instanceof ApiError ? err.message : 'Export failed.')
      }
    } finally {
      setExportBusy(false)
    }
  }

  const orderedAssets = [...run.assets].sort(
    (a, b) => ASSET_ORDER.indexOf(a.type) - ASSET_ORDER.indexOf(b.type),
  )

  return (
    <div className="flex min-h-svh flex-col">
      <ResultsHeader
        run={run}
        onOpenHowItWorks={() => setHowItWorksOpen(true)}
        onNewCampaign={onNewCampaign}
        onExport={handleExport}
        missingAssets={missingAssets}
        exporting={exportBusy}
      />

      <main className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-12 px-6 py-8 pb-32">
        {orderedAssets.map((record) => (
          <AssetSection
            key={record.id}
            record={record}
            domain={domain}
            brand={brand}
            statusMap={run.variant_status?.[record.type]}
            draftMap={draft[record.type]}
            onDraftChange={(variantKey, next) => handleDraftChange(record.type, variantKey, next)}
            onApprove={() => handleApprove(record.type)}
            approving={approvingAssetType === record.type}
            onRegenerate={() => handleRegenerate(record.type, record)}
            regenerating={regeneratingAssetType === record.type}
          />
        ))}
      </main>

      <ReviewBar changeCount={changeCount} onSend={handleSendReview} />

      {reviewBusy && <BusyOverlay label="Applying your review…" />}
      {exportBusy && <BusyOverlay label="Preparing your export…" />}
      {banner && <Toast message={banner} />}
      {exportError && (
        <div className="fixed inset-x-0 bottom-24 z-toast flex justify-center px-4">
          <div className="rounded-lg border border-danger/30 bg-bg-raised px-4 py-2.5 text-sm text-danger shadow-xl">
            {exportError}
            <button type="button" className="ml-3 text-text-faint hover:text-text" onClick={() => setExportError(null)}>
              Dismiss
            </button>
          </div>
        </div>
      )}

      <ExportPanel files={exportFiles} onClose={() => setExportFiles(null)} />
      <HowItWorksModal open={howItWorksOpen} onClose={() => setHowItWorksOpen(false)} runId={run.run_id} />
    </div>
  )
}
