import { useMemo, useState } from 'react'
import type { GenerateRequest } from '../../api'
import { Logo } from '../common/Logo'
import { Button } from '../common/Button'
import { Textarea } from '../common/Textarea'
import { Dropzone } from './Dropzone'
import { PreviousRunsModal } from './PreviousRunsModal'
import { QualitySpeedSlider } from './QualitySpeedSlider'
import { FALLBACK_QUALITY_PROFILES } from '../../api/qualityProfiles'

interface HomeScreenProps {
  onGenerate: (req: GenerateRequest) => void
  onOpenRun: (runId: string) => void
  disabled: boolean
  error: string | null
}

function isLikelyUrl(value: string): boolean {
  try {
    const parsed = new URL(value.trim())
    return parsed.protocol === 'http:' || parsed.protocol === 'https:'
  } catch {
    return false
  }
}

export function HomeScreen({ onGenerate, onOpenRun, disabled, error }: HomeScreenProps) {
  const [url, setUrl] = useState('')
  const [brief, setBrief] = useState('')
  const [live, setLive] = useState(false)
  const [qualitySpeed, setQualitySpeed] = useState(Number(FALLBACK_QUALITY_PROFILES.default_level))
  const [attachmentText, setAttachmentText] = useState<string | null>(null)
  const [attachmentName, setAttachmentName] = useState<string | null>(null)
  const [showPrevious, setShowPrevious] = useState(false)
  const [touched, setTouched] = useState(false)

  // Inputs are individually optional — url and/or brief and/or an attached
  // one-pager, minimum one of the three (mirrors src/api.py generate_campaign's
  // own "provide at least one" check). A URL that IS provided must still look
  // like a real URL.
  const urlProvided = url.trim().length > 0
  const urlValid = useMemo(() => !urlProvided || isLikelyUrl(url), [url, urlProvided])
  const hasAnyInput = urlProvided || brief.trim().length > 0 || Boolean(attachmentText)
  const canSubmit = hasAnyInput && urlValid

  function handleSubmit() {
    setTouched(true)
    if (!canSubmit || disabled) return
    const req: GenerateRequest = { live, quality_speed: qualitySpeed }
    if (urlProvided) req.url = url.trim()
    if (brief.trim()) req.brief = brief.trim()
    if (attachmentText) req.attachment_text = attachmentText
    onGenerate(req)
  }

  return (
    <div className="flex min-h-svh flex-col items-center justify-center px-4 py-16">
      <div className="w-full max-w-md motion-safe:animate-fade-up">
        <div className="mb-9 flex flex-col items-center text-center">
          <Logo size={44} />
          <h1 className="mt-4 text-2xl font-semibold tracking-tight text-text">Campaign Kit</h1>
          <p className="mt-1.5 text-sm text-text-muted">
            One page in, a launch-ready mini-campaign out.
          </p>
        </div>

        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault()
            handleSubmit()
          }}
        >
          <p className="-mt-1 text-xs text-text-faint">
            Provide at least one — a page URL, a brief, or a file.
          </p>

          <div>
            <label htmlFor="target-url" className="mb-1.5 block text-sm font-medium text-text">
              Target page URL <span className="text-text-faint font-normal">— optional</span>
            </label>
            <input
              id="target-url"
              type="text"
              inputMode="url"
              placeholder="https://academy.nebius.com/business"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              onBlur={() => setTouched(true)}
              className={[
                'w-full rounded-lg border bg-bg-inset px-3 py-2.5 text-sm text-text placeholder:text-text-faint',
                'focus:outline-none focus:ring-2 focus:ring-secondary-light/50',
                touched && !urlValid ? 'border-danger/50 focus:border-danger/50' : 'border-border-strong focus:border-secondary-light/40',
              ].join(' ')}
            />
            {touched && !urlValid && (
              <p className="mt-1.5 text-xs text-danger">Enter a full URL, including https://</p>
            )}
          </div>

          <div>
            <label htmlFor="short-brief" className="mb-1.5 block text-sm font-medium text-text">
              Short brief <span className="text-text-faint font-normal">— optional</span>
            </label>
            <Textarea
              id="short-brief"
              rows={3}
              placeholder="Anything the assistant should know: offer, audience, hard constraints…"
              value={brief}
              onChange={(e) => setBrief(e.target.value)}
            />
          </div>

          <div>
            <span className="mb-1.5 block text-sm font-medium text-text">
              Attach a one-pager <span className="text-text-faint font-normal">— optional</span>
            </span>
            <Dropzone
              live={live}
              fileName={attachmentName}
              onExtracted={(text, name) => {
                setAttachmentText(text)
                setAttachmentName(name)
              }}
              onClear={() => {
                setAttachmentText(null)
                setAttachmentName(null)
              }}
            />
          </div>

          <label className="flex items-center justify-between rounded-lg border border-border-strong bg-bg-inset px-3 py-2.5">
            <span className="flex flex-col">
              <span className="text-sm font-medium text-text">Live extraction</span>
              <span className="text-xs text-text-faint">Fetch the page fresh instead of using the cached copy</span>
            </span>
            <span className="relative inline-flex shrink-0 items-center">
              <input
                type="checkbox"
                checked={live}
                onChange={(e) => setLive(e.target.checked)}
                className="peer sr-only"
              />
              <span className="h-6 w-10 rounded-full bg-bg-raised-2 transition-colors duration-150 ease-out peer-checked:bg-primary" />
              <span className="absolute left-1 h-4 w-4 rounded-full bg-text-muted transition-transform duration-150 ease-out peer-checked:translate-x-4 peer-checked:bg-text" />
            </span>
          </label>

          <QualitySpeedSlider value={qualitySpeed} onChange={setQualitySpeed} />

          {error && (
            <p className="rounded-lg border border-danger/30 bg-danger/10 px-3 py-2.5 text-sm text-danger">
              {error}
            </p>
          )}

          <Button
            type="submit"
            variant="primary"
            size="md"
            disabled={disabled || !canSubmit}
            className="mt-1 w-full"
          >
            {disabled ? 'Starting…' : 'Generate campaign'}
          </Button>
        </form>

        <div className="mt-5 text-center">
          <button
            type="button"
            onClick={() => setShowPrevious(true)}
            className="text-sm text-text-faint underline decoration-transparent underline-offset-4 transition-colors duration-150 hover:text-text-muted hover:decoration-text-muted"
          >
            Open previous run
          </button>
        </div>
      </div>

      <PreviousRunsModal
        open={showPrevious}
        onClose={() => setShowPrevious(false)}
        onSelect={(runId) => {
          setShowPrevious(false)
          onOpenRun(runId)
        }}
      />
    </div>
  )
}
