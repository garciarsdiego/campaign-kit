import type { ButtonHTMLAttributes, ReactNode } from 'react'

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger'
type Size = 'md' | 'sm'

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant
  size?: Size
  icon?: ReactNode
}

const VARIANT_CLASSES: Record<Variant, string> = {
  primary:
    'bg-primary text-text hover:bg-primary-hover disabled:hover:bg-primary shadow-[0_1px_0_0_rgba(0,0,0,0.15)]',
  secondary:
    'bg-bg-raised-2 text-text border border-border-strong hover:bg-bg-raised-2/70 hover:border-secondary-light/40',
  ghost: 'bg-transparent text-text-muted hover:text-text hover:bg-bg-raised',
  danger: 'bg-transparent text-danger border border-danger/30 hover:bg-danger/10',
}

const SIZE_CLASSES: Record<Size, string> = {
  md: 'h-10 px-4 text-[0.9375rem] gap-2',
  sm: 'h-8 px-3 text-sm gap-1.5',
}

export function Button({
  variant = 'secondary',
  size = 'md',
  icon,
  className = '',
  children,
  disabled,
  ...rest
}: ButtonProps) {
  return (
    <button
      className={[
        // Pill-shaped, matching the real site's .btn/.btn_main_wrap (corner
        // radius >= half the button height) rather than a soft rectangle.
        'inline-flex items-center justify-center rounded-full font-medium',
        'transition-[background-color,border-color,color] duration-300 ease-out',
        'disabled:cursor-not-allowed disabled:opacity-40',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-secondary-light/60 focus-visible:ring-offset-2 focus-visible:ring-offset-bg-base',
        VARIANT_CLASSES[variant],
        SIZE_CLASSES[size],
        className,
      ].join(' ')}
      disabled={disabled}
      {...rest}
    >
      {icon}
      {children}
    </button>
  )
}
