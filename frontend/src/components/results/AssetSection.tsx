import { useState } from 'react'
import type {
  AssetRecord,
  GoogleRSAContent,
  LinkedInContent,
  NurtureEmailContent,
  LPHeroContent,
  VariantStatus,
} from '../../api'
import { assetLabel, assetStatusLabel, type RunBrand } from '../../lib/format'
import { Chip } from '../common/Chip'
import { Button } from '../common/Button'
import { Spinner } from '../common/Spinner'
import { DetailsExpander } from './DetailsExpander'
import { VariantReviewControl, type DraftEntry } from './VariantReviewControl'
import { GoogleMockup } from './mockups/GoogleMockup'
import { LinkedInMockup } from './mockups/LinkedInMockup'
import { EmailMockup } from './mockups/EmailMockup'
import { HeroMockup } from './mockups/HeroMockup'

// Rigid policy (see agent/PLAYBOOK.md + src/generate.py): 'ready_for_review'
// only happens with zero errors AND zero warns left, so it renders clean —
// no warning badges survive onto a "ready" asset. 'needs_human_edit' is the
// one status that still carries issues, and it must never read as done —
// amber, not the danger red used for a disapproved variant elsewhere on this
// screen (that red is reserved for a human's own "cut" verdict).
const STATUS_TONE = {
  ready_for_review: 'primary',
  needs_human_edit: 'warning',
  approved: 'success',
} as const

// Shared with DetailsExpander.tsx: 'critic' (level='critic', rule=
// 'critic_review' — the LLM quality gate's notes) gets its own color, kept
// visually distinct from a validator 'error'/'warn' so the operator never
// mistakes a critic's stylistic call for a hard rule violation.
export const ISSUE_LEVEL_CLASS: Record<'error' | 'warn' | 'critic', string> = {
  error: 'font-medium text-danger',
  warn: 'font-medium text-warning',
  critic: 'font-medium text-critic',
}

interface AssetSectionProps {
  record: AssetRecord
  domain: string
  brand: RunBrand
  statusMap: Record<string, VariantStatus> | undefined
  draftMap: Record<string, DraftEntry>
  onDraftChange: (variantKey: string, next: DraftEntry) => void
  onApprove: () => void
  approving: boolean
  onRegenerate: () => void
  regenerating: boolean
}

export function AssetSection({
  record,
  domain,
  brand,
  statusMap,
  draftMap,
  onDraftChange,
  onApprove,
  approving,
  onRegenerate,
  regenerating,
}: AssetSectionProps) {
  const [editMode, setEditMode] = useState(false)
  const needsEdit = record.status === 'needs_human_edit'
  const errorCount = record.issues.filter((i) => i.level === 'error').length
  const criticCount = record.issues.filter((i) => i.level === 'critic').length
  const warnCount = record.issues.length - errorCount - criticCount

  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <h2 className="text-lg font-semibold text-text">{assetLabel(record.type)}</h2>
          <Chip tone={STATUS_TONE[record.status]}>{assetStatusLabel(record.status)}</Chip>
        </div>
        <Button
          variant={record.status === 'approved' ? 'secondary' : 'primary'}
          size="sm"
          disabled={record.status === 'approved' || approving || needsEdit}
          onClick={onApprove}
        >
          {approving ? (
            <>
              <Spinner size={14} /> Approving…
            </>
          ) : record.status === 'approved' ? (
            'Asset approved'
          ) : (
            'Approve asset'
          )}
        </Button>
      </div>

      {needsEdit && (
        <div className="rounded-xl border border-warning/40 bg-warning/10 px-4 py-3.5">
          <div className="flex items-start gap-2.5">
            <WarningIcon />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium text-warning">
                Needs human edit — {errorCount} error{errorCount === 1 ? '' : 's'}
                {warnCount > 0 ? `, ${warnCount} warn${warnCount === 1 ? '' : 's'}` : ''}
                {criticCount > 0 ? `, ${criticCount} critic note${criticCount === 1 ? '' : 's'}` : ''}
              </p>
              <ul className="mt-2 flex flex-col gap-1.5">
                {record.issues.map((issue, i) => (
                  <li key={i} className="text-xs leading-relaxed text-text-muted">
                    <span className={ISSUE_LEVEL_CLASS[issue.level]}>[{issue.level}]</span>{' '}
                    {issue.rule} <span className="text-text-faint">@ {issue.location}</span> — {issue.message}
                  </li>
                ))}
              </ul>
              <div className="mt-3 flex flex-wrap gap-2">
                <Button size="sm" variant="secondary" onClick={() => setEditMode((v) => !v)}>
                  {editMode ? 'Hide edit notes' : 'Edit'}
                </Button>
                <Button size="sm" variant="primary" disabled={regenerating} onClick={onRegenerate}>
                  {regenerating ? (
                    <>
                      <Spinner size={14} /> Regenerating…
                    </>
                  ) : (
                    'Regenerate'
                  )}
                </Button>
              </div>
              {editMode && (
                <p className="mt-2 text-xs text-text-faint">
                  Add a note on any variant below describing what to change, then send it from the review bar —
                  or use Regenerate above to retry against the issues listed here as-is.
                </p>
              )}
            </div>
          </div>
        </div>
      )}

      <AssetVariants
        record={record}
        domain={domain}
        brand={brand}
        statusMap={statusMap}
        draftMap={draftMap}
        onDraftChange={onDraftChange}
        forceShowComment={editMode}
      />

      <DetailsExpander record={record} />
    </section>
  )
}

function AssetVariants({
  record,
  domain,
  brand,
  statusMap,
  draftMap,
  onDraftChange,
  forceShowComment,
}: Omit<AssetSectionProps, 'onApprove' | 'approving' | 'onRegenerate' | 'regenerating'> & {
  forceShowComment: boolean
}) {
  if (record.type === 'google_rsa') {
    const content = record.content as GoogleRSAContent
    return (
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 xl:grid-cols-3">
        {content.variants.map((variant, i) => (
          <VariantReviewControl
            key={i}
            label={`Variant ${i + 1}`}
            persistedStatus={statusMap?.[String(i)]}
            draft={draftMap[String(i)]}
            onChange={(next) => onDraftChange(String(i), next)}
            forceShowComment={forceShowComment}
          >
            <GoogleMockup variant={variant} domain={domain} brand={brand} />
          </VariantReviewControl>
        ))}
      </div>
    )
  }

  if (record.type === 'linkedin') {
    const content = record.content as LinkedInContent
    return (
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 xl:grid-cols-3">
        {content.variants.map((variant, i) => (
          <VariantReviewControl
            key={i}
            label={`Variant ${i + 1}`}
            persistedStatus={statusMap?.[String(i)]}
            draft={draftMap[String(i)]}
            onChange={(next) => onDraftChange(String(i), next)}
            forceShowComment={forceShowComment}
          >
            <LinkedInMockup variant={variant} domain={domain} brand={brand} />
          </VariantReviewControl>
        ))}
      </div>
    )
  }

  if (record.type === 'nurture_email') {
    const content = record.content as NurtureEmailContent
    return (
      <div className="max-w-xl">
        <VariantReviewControl
          label="Touch 1"
          persistedStatus={statusMap?.['asset']}
          draft={draftMap['asset']}
          onChange={(next) => onDraftChange('asset', next)}
          forceShowComment={forceShowComment}
        >
          <EmailMockup content={content} brand={brand} />
        </VariantReviewControl>
      </div>
    )
  }

  const content = record.content as LPHeroContent
  return (
    <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
      {content.options.map((option, i) => (
        <VariantReviewControl
          key={i}
          label={option.lead_type === 'pain' ? 'Option A' : 'Option B'}
          persistedStatus={statusMap?.[String(i)]}
          draft={draftMap[String(i)]}
          onChange={(next) => onDraftChange(String(i), next)}
          forceShowComment={forceShowComment}
        >
          <HeroMockup option={option} brand={brand} />
        </VariantReviewControl>
      ))}
    </div>
  )
}

function WarningIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" className="mt-0.5 shrink-0 text-warning">
      <path
        d="M12 9v4m0 4h.01M10.29 3.86 1.82 18a1 1 0 0 0 .86 1.5h18.64a1 1 0 0 0 .86-1.5L13.71 3.86a1 1 0 0 0-1.72 0Z"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}
