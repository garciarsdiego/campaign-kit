import { useEffect, useState } from 'react'
import { api, type QualityProfileLevel } from '../../api'
import { FALLBACK_QUALITY_PROFILES } from '../../api/qualityProfiles'
import { Tooltip } from '../common/Tooltip'

interface QualitySpeedSliderProps {
  value: number
  onChange: (value: number) => void
}

const TOOLTIP_LABEL =
  'Generation speed vs quality. Validation and the quality critic never change.'

/** Quality x speed dial — a discrete 5-stop slider styled after the Claude
 * effort control: horizontal track, "Faster"/"Smarter" extremes, a dynamic
 * profile-name label. Levels/labels come from GET /api/meta/quality-profiles
 * (mirrors config/models.yml quality_speed_profiles) so this control can
 * never drift from what the backend actually applies; falls back to a
 * hardcoded mirror (qualityProfiles.ts) if that request fails. */
export function QualitySpeedSlider({ value, onChange }: QualitySpeedSliderProps) {
  const [levels, setLevels] = useState<QualityProfileLevel[]>(FALLBACK_QUALITY_PROFILES.levels)

  useEffect(() => {
    let cancelled = false
    api
      .getQualityProfiles()
      .then((res) => {
        if (!cancelled && res.levels.length > 0) setLevels(res.levels)
      })
      .catch(() => {
        // Keep the hardcoded fallback already in state — a slider with
        // slightly-stale labels beats no slider at all.
      })
    return () => {
      cancelled = true
    }
  }, [])

  const min = Number(levels[0]?.level ?? 1)
  const max = Number(levels[levels.length - 1]?.level ?? 5)
  const current = levels.find((l) => l.level === String(value))

  return (
    <div className="rounded-lg border border-border-strong bg-bg-inset px-3 py-2.5">
      <div className="mb-2.5 flex items-center justify-between gap-2">
        <Tooltip label={TOOLTIP_LABEL}>
          <span className="cursor-help text-sm font-medium text-text decoration-text-faint decoration-dotted underline-offset-4 hover:underline">
            Generation speed
          </span>
        </Tooltip>
        <span className="rounded-full bg-bg-raised-2 px-2.5 py-1 text-xs font-medium leading-none text-text-muted">
          {current?.label ?? '—'}
        </span>
      </div>
      <div className="flex items-center gap-3">
        <span className="text-xs text-text-faint">Faster</span>
        <input
          type="range"
          min={min}
          max={max}
          step={1}
          value={value}
          onChange={(e) => onChange(Number(e.target.value))}
          className="qs-range"
          aria-label={TOOLTIP_LABEL}
          aria-valuetext={current?.label}
        />
        <span className="text-xs text-text-faint">Smarter</span>
      </div>
    </div>
  )
}
