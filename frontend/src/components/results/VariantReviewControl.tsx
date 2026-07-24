import { useState, type ReactNode } from 'react'
import type { VariantStatus } from '../../api'
import { SegmentedControl } from '../common/SegmentedControl'
import { Textarea } from '../common/Textarea'
import { Chip } from '../common/Chip'

export interface DraftEntry {
  status?: VariantStatus
  comment?: string
}

interface VariantReviewControlProps {
  label: string
  persistedStatus: VariantStatus | undefined
  draft: DraftEntry | undefined
  onChange: (next: DraftEntry) => void
  children: ReactNode
  /** Forces the comment box open — used by AssetSection's "Edit" action on a
   * needs_human_edit asset so every variant is ready to receive edit notes
   * without the operator hunting for a hidden affordance first. */
  forceShowComment?: boolean
}

const STATUS_OPTIONS: { value: VariantStatus; label: string }[] = [
  { value: 'approved', label: 'Approved' },
  { value: 'needs_review', label: 'Needs review' },
  { value: 'disapproved', label: 'Disapproved' },
]

/** Wraps one variant mockup with its status control — and the "cut" look
 * when disapproved (dimmed content + a corner tag, never a colored border
 * accent). */
export function VariantReviewControl({
  label,
  persistedStatus,
  draft,
  onChange,
  children,
  forceShowComment = false,
}: VariantReviewControlProps) {
  const status = draft?.status ?? persistedStatus
  const comment = draft?.comment ?? ''
  const [showComment, setShowComment] = useState(status === 'needs_review')
  const commentVisible = showComment || forceShowComment

  return (
    <div className="flex flex-col gap-2.5">
      <div>
        {status === 'disapproved' && (
          <div className="mb-2 flex justify-end">
            <Chip tone="danger">Cut — disapproved</Chip>
          </div>
        )}
        <div
          className={[
            'rounded-xl transition-[opacity,box-shadow] duration-200',
            status === 'disapproved' ? 'opacity-50 saturate-[0.6] ring-1 ring-danger/40' : '',
          ].join(' ')}
        >
          {children}
        </div>
      </div>

      <div className="flex items-center justify-between gap-3">
        <span className="text-xs font-medium text-text-faint">{label}</span>
        <SegmentedControl
          options={STATUS_OPTIONS}
          value={status ?? null}
          onChange={(next) => {
            setShowComment(next === 'needs_review' || showComment)
            onChange({ status: next, comment: draft?.comment })
          }}
        />
      </div>

      {status === 'disapproved' && !commentVisible && (
        <button
          type="button"
          onClick={() => setShowComment(true)}
          className="self-start text-xs text-text-faint underline decoration-dotted transition-colors hover:text-text-muted"
        >
          + add a comment (optional)
        </button>
      )}

      {(commentVisible || status === 'needs_review') && (
        <Textarea
          rows={2}
          placeholder={
            status === 'needs_review'
              ? 'What should change?'
              : forceShowComment
                ? 'What should change in this variant? (leave blank to skip it)'
                : 'Optional: why is this variant off? (helps regeneration)'
          }
          value={comment}
          onChange={(e) => onChange({ status, comment: e.target.value })}
        />
      )}
    </div>
  )
}
