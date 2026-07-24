import type { RunBrand } from '../../lib/format'
import { Logo } from './Logo'

interface BrandMarkProps {
  brand: RunBrand
  /** Diameter/side of the whole mark. */
  size: number
  /** Inner logo size when `brand.isBase` — ignored for the initial badge. */
  logoSize?: number
}

/** Advertiser avatar shown in the Google/LinkedIn/email mockups: the real
 * Nebius Academy logo for base runs, the run's own real logo (Context.dev
 * Brand API, via `brand.logoDataUri`) when one was resolved for an
 * out-of-base run, otherwise a plain initial square on a neutral background.
 * Never renders the Nebius logo for a brand that isn't Nebius Academy. */
export function BrandMark({ brand, size, logoSize }: BrandMarkProps) {
  if (brand.logoDataUri) {
    return (
      <span
        className="flex shrink-0 items-center justify-center overflow-hidden rounded-full bg-bg-raised-2"
        style={{ width: size, height: size }}
      >
        <img
          src={brand.logoDataUri}
          alt={brand.name}
          width={logoSize ?? Math.round(size * 0.65)}
          height={logoSize ?? Math.round(size * 0.65)}
          className="object-contain"
          style={{ width: logoSize ?? Math.round(size * 0.65), height: logoSize ?? Math.round(size * 0.65) }}
        />
      </span>
    )
  }
  if (brand.isBase) {
    return (
      <span
        className="flex shrink-0 items-center justify-center overflow-hidden rounded-full bg-bg-raised-2"
        style={{ width: size, height: size }}
      >
        <Logo size={logoSize ?? Math.round(size * 0.65)} />
      </span>
    )
  }
  return (
    <span
      className="flex shrink-0 items-center justify-center rounded-md bg-bg-raised-2 font-semibold text-text"
      style={{ width: size, height: size, fontSize: Math.max(11, Math.round(size * 0.46)) }}
      aria-hidden="true"
    >
      {brand.initial}
    </span>
  )
}
