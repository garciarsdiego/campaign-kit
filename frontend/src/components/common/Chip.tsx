import type { ReactNode } from 'react'

type Tone = 'neutral' | 'success' | 'warning' | 'danger' | 'primary' | 'critic'

const TONE_CLASSES: Record<Tone, string> = {
  neutral: 'bg-bg-raised-2 text-text-muted',
  success: 'bg-success/15 text-success',
  warning: 'bg-warning/15 text-warning',
  danger: 'bg-danger/15 text-danger',
  primary: 'bg-primary/20 text-secondary-light',
  // LLM quality-critic notes — deliberately distinct from warning/danger so
  // a critic finding never reads as a validator error or warn.
  critic: 'bg-critic/15 text-critic',
}

export function Chip({ tone = 'neutral', children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span
      className={[
        'inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-medium leading-none',
        TONE_CLASSES[tone],
      ].join(' ')}
    >
      {children}
    </span>
  )
}
