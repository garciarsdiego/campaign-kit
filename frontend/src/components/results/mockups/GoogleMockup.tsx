import { useState } from 'react'
import type { GoogleRSAVariant } from '../../../api'
import { Chip } from '../../common/Chip'
import { LIMITS, levelForCount } from '../../../lib/limits'
import { Logo } from '../../common/Logo'

interface GoogleMockupProps {
  variant: GoogleRSAVariant
  domain: string
}

const LEVEL_TONE = { ok: 'neutral', warn: 'warning', error: 'danger' } as const

export function GoogleMockup({ variant, domain }: GoogleMockupProps) {
  const [expanded, setExpanded] = useState(false)
  const headline1 = variant.hook_headlines[0]
  const headline2 = variant.cta_headlines[0]
  const description = variant.descriptions[0]
  const path = variant.paths.join('/')

  return (
    <div className="rounded-xl border border-border-strong bg-bg-inset p-4">
      <div className="mb-1.5 flex items-center gap-2">
        <span className="flex h-6 w-6 items-center justify-center overflow-hidden rounded-full bg-bg-raised-2">
          <Logo size={16} />
        </span>
        <span className="text-sm text-text">Nebius Academy</span>
        <span className="rounded-[3px] border border-text-faint/50 px-1 text-[0.6875rem] font-medium text-text-faint">
          Ad
        </span>
      </div>
      <p className="mb-1 truncate text-xs text-text-muted">
        {domain} › {path}
      </p>
      <p className="text-lg leading-snug text-[#a8c7fa]">
        {headline1} | {headline2}
      </p>
      <p className="mt-1 text-sm leading-snug text-text-muted">{description}</p>

      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="mt-3 text-xs font-medium text-secondary-light transition-colors hover:text-text"
      >
        {expanded ? 'Hide full ad copy' : `See all headlines (15) & descriptions (4)`}
      </button>

      {expanded && (
        <div className="mt-3 flex flex-col gap-3 border-t border-border pt-3">
          <HeadlineGroup label="Hook" items={variant.hook_headlines} />
          <HeadlineGroup label="Argument" items={variant.argument_headlines} />
          <HeadlineGroup label="CTA" items={variant.cta_headlines} />
          <div>
            <p className="mb-1 text-xs font-medium text-text-faint">Descriptions</p>
            <ul className="flex flex-col gap-1">
              {variant.descriptions.map((d, i) => (
                <CountedItem key={i} text={d} hardMax={LIMITS.google_rsa.description.hardMax} />
              ))}
            </ul>
          </div>
        </div>
      )}
    </div>
  )
}

function HeadlineGroup({ label, items }: { label: string; items: string[] }) {
  return (
    <div>
      <p className="mb-1 text-xs font-medium text-text-faint">{label} headlines</p>
      <ul className="flex flex-col gap-1">
        {items.map((h, i) => (
          <CountedItem key={i} text={h} hardMax={LIMITS.google_rsa.headline.hardMax} />
        ))}
      </ul>
    </div>
  )
}

function CountedItem({ text, hardMax }: { text: string; hardMax: number }) {
  const level = levelForCount(text.length, null, hardMax)
  return (
    <li className="flex items-center justify-between gap-3 text-sm text-text">
      <span>{text}</span>
      <Chip tone={LEVEL_TONE[level]}>{text.length}</Chip>
    </li>
  )
}
