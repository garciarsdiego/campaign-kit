import { useEffect, useMemo, useState } from 'react'
import { marked } from 'marked'
import { api, ApiError, type AuditEntry, type HowItWorks } from '../../api'
import { Modal } from '../common/Modal'
import { Spinner } from '../common/Spinner'

interface HowItWorksModalProps {
  open: boolean
  onClose: () => void
  runId: string | null
}

type Tab = 'flow' | 'prompts' | 'rules' | 'kb' | 'audit'

const TABS: { key: Tab; label: string }[] = [
  { key: 'flow', label: 'Flow' },
  { key: 'prompts', label: 'Prompts' },
  { key: 'rules', label: 'Rules' },
  { key: 'kb', label: 'Knowledge base' },
  { key: 'audit', label: 'Audit' },
]

const PROSE_CLASSES =
  '[&_h1]:text-base [&_h1]:font-semibold [&_h1]:text-text [&_h1]:mb-2 ' +
  '[&_p]:mb-3 [&_p]:leading-relaxed ' +
  '[&_ol]:list-decimal [&_ol]:pl-5 [&_ol]:mb-3 [&_ol>li]:mb-2 [&_ol>li]:leading-relaxed ' +
  '[&_ul]:list-disc [&_ul]:pl-5 [&_ul]:mb-3 ' +
  '[&_strong]:font-semibold [&_strong]:text-text ' +
  '[&_code]:rounded [&_code]:bg-bg-inset [&_code]:px-1 [&_code]:py-0.5 [&_code]:font-mono [&_code]:text-[0.85em] [&_code]:text-secondary-light'

export function HowItWorksModal({ open, onClose, runId }: HowItWorksModalProps) {
  const [tab, setTab] = useState<Tab>('flow')
  const [data, setData] = useState<HowItWorks | null>(null)
  const [audit, setAudit] = useState<AuditEntry[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [promptFile, setPromptFile] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    setError(null)
    api
      .getHowItWorks()
      .then((res) => {
        setData(res)
        setPromptFile((current) => current ?? Object.keys(res.prompts)[0] ?? null)
      })
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Could not load How it works.'))
  }, [open])

  useEffect(() => {
    if (!open || tab !== 'audit' || !runId) return
    api
      .getAudit(runId)
      .then(setAudit)
      .catch((err) => setError(err instanceof ApiError ? err.message : 'Could not load the audit trail.'))
  }, [open, tab, runId])

  const flowHtml = useMemo(() => (data ? (marked.parse(data.flow_md) as string) : ''), [data])

  return (
    <Modal open={open} onClose={onClose} width="xl" labelledBy="how-it-works-title">
      <div className="flex items-center justify-between border-b border-border px-6 py-4">
        <h2 id="how-it-works-title" className="text-lg font-semibold text-text">
          How it works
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

      <div className="flex gap-1 border-b border-border px-4">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => setTab(t.key)}
            className={[
              'border-b-2 px-3 py-2.5 text-sm font-medium transition-colors duration-150',
              tab === t.key
                ? 'border-secondary-light text-text'
                : 'border-transparent text-text-faint hover:text-text-muted',
            ].join(' ')}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div className="max-h-[65vh] overflow-y-auto px-6 py-5">
        {error && <p className="text-sm text-danger">{error}</p>}
        {!error && !data && (
          <div className="flex items-center gap-2 py-8 text-sm text-text-muted">
            <Spinner size={16} /> Loading…
          </div>
        )}

        {!error && data && (
          <>
            {tab === 'flow' && (
              <div className={`text-sm text-text-muted ${PROSE_CLASSES}`} dangerouslySetInnerHTML={{ __html: flowHtml }} />
            )}

            {tab === 'prompts' && (
              <div>
                <select
                  value={promptFile ?? ''}
                  onChange={(e) => setPromptFile(e.target.value)}
                  className="mb-3 rounded-lg border border-border-strong bg-bg-inset px-3 py-1.5 text-sm text-text"
                >
                  {Object.keys(data.prompts).map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                </select>
                <pre className="overflow-auto whitespace-pre-wrap rounded-lg bg-bg-inset p-4 font-mono text-xs leading-relaxed text-text-muted">
                  {promptFile ? data.prompts[promptFile] : ''}
                </pre>
              </div>
            )}

            {tab === 'rules' && <RulesTab data={data} />}

            {tab === 'kb' && (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[560px] border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-border text-left text-xs uppercase tracking-wide text-text-faint">
                      <th className="py-2 pr-4 font-medium">Claim</th>
                      <th className="py-2 pr-4 font-medium">Source</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.kb_claims.map((claim, i) => (
                      <tr key={i} className="border-b border-border/60 align-top">
                        <td className="py-2.5 pr-4 text-text">{claim.claim}</td>
                        <td className="py-2.5 pr-4 text-text-faint">
                          <a href={claim.url} target="_blank" rel="noreferrer" className="hover:text-secondary-light hover:underline">
                            {claim.source}
                          </a>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {tab === 'audit' && (
              <div className="flex flex-col gap-2">
                {!runId && <p className="text-sm text-text-muted">Open a run to see its audit trail.</p>}
                {runId && !audit && (
                  <div className="flex items-center gap-2 py-4 text-sm text-text-muted">
                    <Spinner size={16} /> Loading audit trail…
                  </div>
                )}
                {audit?.map((entry, i) => (
                  <div key={i} className="rounded-lg bg-bg-inset px-3 py-2 text-xs">
                    <span className="font-mono text-text-faint">{entry.ts}</span>{' '}
                    <span className="font-medium text-secondary-light">{entry.event}</span>
                    <pre className="mt-1 whitespace-pre-wrap font-mono text-text-muted">
                      {JSON.stringify(
                        Object.fromEntries(Object.entries(entry).filter(([k]) => k !== 'ts' && k !== 'event')),
                      )}
                    </pre>
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </Modal>
  )
}

function RulesTab({ data }: { data: HowItWorks }) {
  const [sub, setSub] = useState<'platform' | 'quality' | 'brand'>('platform')
  const content =
    sub === 'platform' ? data.platform_specs_yaml : sub === 'quality' ? data.quality_rules_yaml : data.brand_yaml

  return (
    <div>
      <div className="mb-3 flex gap-1.5">
        {(['platform', 'quality', 'brand'] as const).map((key) => (
          <button
            key={key}
            type="button"
            onClick={() => setSub(key)}
            className={[
              'rounded-md px-2.5 py-1 text-xs font-medium transition-colors',
              sub === key ? 'bg-bg-raised-2 text-text' : 'text-text-faint hover:text-text-muted',
            ].join(' ')}
          >
            {key === 'platform' ? 'platform_specs.yml' : key === 'quality' ? 'quality_rules.yml' : 'brand.yml'}
          </button>
        ))}
      </div>
      <pre className="overflow-auto whitespace-pre-wrap rounded-lg bg-bg-inset p-4 font-mono text-xs leading-relaxed text-text-muted">
        {content}
      </pre>
    </div>
  )
}
