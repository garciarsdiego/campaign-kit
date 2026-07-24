import type { ReactNode } from 'react'

/** Hover-only tooltip. Works over disabled buttons too — disabled elements
 * still match `:hover` for styling purposes even though clicks don't fire. */
export function Tooltip({ label, children }: { label: string; children: ReactNode }) {
  return (
    <span className="group/tooltip relative inline-flex">
      {children}
      <span
        role="tooltip"
        className={[
          'pointer-events-none absolute bottom-full left-1/2 z-tooltip mb-2 -translate-x-1/2',
          'whitespace-nowrap rounded-md bg-bg-raised-2 px-2.5 py-1.5 text-xs text-text',
          'border border-border-strong shadow-lg',
          'opacity-0 translate-y-1 transition-all duration-150 ease-out',
          'group-hover/tooltip:opacity-100 group-hover/tooltip:translate-y-0',
        ].join(' ')}
      >
        {label}
      </span>
    </span>
  )
}
