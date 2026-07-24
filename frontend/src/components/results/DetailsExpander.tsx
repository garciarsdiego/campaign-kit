import { useState } from 'react'
import type { AssetRecord } from '../../api'
import { Chip } from '../common/Chip'
import { computeCountChips } from '../../lib/limits'
import { renderAssetMarkdown } from '../../lib/exportKit'
import { ISSUE_LEVEL_CLASS } from './AssetSection'

const LEVEL_TONE = { ok: 'neutral', warn: 'warning', error: 'danger' } as const

export function DetailsExpander({ record }: { record: AssetRecord }) {
  const [open, setOpen] = useState(false)
  const chips = computeCountChips(record)
  const errorCount = record.issues.filter((i) => i.level === 'error').length
  const criticCount = record.issues.filter((i) => i.level === 'critic').length
  const warnCount = record.issues.length - errorCount - criticCount

  return (
    <div className="rounded-lg border border-border">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between gap-3 px-4 py-2.5 text-left"
      >
        <span className="text-sm font-medium text-text-muted">Details & counts</span>
        <span className="flex items-center gap-2">
          {errorCount > 0 && <Chip tone="danger">{errorCount} error{errorCount === 1 ? '' : 's'}</Chip>}
          {warnCount > 0 && <Chip tone="warning">{warnCount} warn{warnCount === 1 ? '' : 's'}</Chip>}
          {criticCount > 0 && (
            <Chip tone="critic">{criticCount} critic note{criticCount === 1 ? '' : 's'}</Chip>
          )}
          {errorCount === 0 && warnCount === 0 && criticCount === 0 && <Chip tone="success">clean</Chip>}
          <ChevronIcon open={open} />
        </span>
      </button>

      {open && (
        <div className="border-t border-border px-4 py-3">
          {record.issues.length > 0 && (
            <div className="mb-3 flex flex-col gap-1.5">
              {record.issues.map((issue, i) => (
                <p key={i} className="text-xs text-text-muted">
                  <span className={ISSUE_LEVEL_CLASS[issue.level]}>[{issue.level}]</span>{' '}
                  {issue.rule} <span className="text-text-faint">@ {issue.location}</span> — {issue.message}
                </p>
              ))}
            </div>
          )}

          <div className="mb-3 flex flex-wrap gap-1.5">
            {chips.map((chip) => (
              <Chip key={chip.label} tone={LEVEL_TONE[chip.level]}>
                {chip.label}: {chip.count}
              </Chip>
            ))}
          </div>

          <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded-md bg-bg-base p-3 font-mono text-xs leading-relaxed text-text-muted">
            {renderAssetMarkdown(record)}
          </pre>
        </div>
      )}
    </div>
  )
}

function ChevronIcon({ open }: { open: boolean }) {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      className={`text-text-faint transition-transform duration-200 ${open ? 'rotate-180' : ''}`}
    >
      <path d="M6 9l6 6 6-6" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}
