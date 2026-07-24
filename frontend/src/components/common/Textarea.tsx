import { useEffect, useRef, type TextareaHTMLAttributes } from 'react'

/** Fixed starting height (rows, default 3) that grows with the content as the
 * operator types — never a manual drag-handle as the only way to see the
 * whole comment/brief. Height is recalculated from scrollHeight on every
 * keystroke and whenever the value changes from outside (e.g. cleared after
 * submit), so the box never gets stuck too short. */
export function Textarea({
  className = '',
  rows = 3,
  value,
  onChange,
  ...rest
}: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const ref = useRef<HTMLTextAreaElement>(null)

  function autoResize(el: HTMLTextAreaElement) {
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px`
  }

  useEffect(() => {
    if (ref.current) autoResize(ref.current)
  }, [value])

  return (
    <textarea
      ref={ref}
      rows={rows}
      value={value}
      onChange={(e) => {
        autoResize(e.currentTarget)
        onChange?.(e)
      }}
      className={[
        'w-full rounded-lg border border-border-strong bg-bg-inset px-3 py-2 text-sm text-text',
        'placeholder:text-text-faint resize-none overflow-hidden',
        'focus:outline-none focus:ring-2 focus:ring-secondary-light/50 focus:border-secondary-light/40',
        'transition-colors duration-150 ease-out',
        className,
      ].join(' ')}
      {...rest}
    />
  )
}
