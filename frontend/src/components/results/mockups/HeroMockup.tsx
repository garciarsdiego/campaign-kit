import type { LPHeroOption } from '../../../api'

const LEAD_LABEL: Record<LPHeroOption['lead_type'], string> = {
  pain: 'Option A — Pain-led',
  outcome: 'Option B — Outcome-led',
}

export function HeroMockup({ option }: { option: LPHeroOption }) {
  return (
    <div className="overflow-hidden rounded-xl border border-border-strong">
      <p className="border-b border-border-strong bg-bg-inset px-4 py-2 text-xs font-medium text-text-muted">
        {LEAD_LABEL[option.lead_type]}
      </p>
      <div className="flex flex-col items-start gap-4 bg-gradient-to-br from-secondary-dark via-primary to-[oklch(45%_0.15_293)] px-6 py-10">
        <h3 className="measure text-2xl font-semibold leading-tight text-text">{option.headline}</h3>
        <p className="measure text-sm leading-relaxed text-text/90">{option.subhead}</p>
        <span className="inline-flex rounded-lg bg-text px-4 py-2 text-sm font-semibold text-bg-base">
          {option.cta_label}
        </span>
      </div>
    </div>
  )
}
