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
 * Nebius Academy logo for base runs, a plain initial square on a neutral
 * background for every out-of-base run. Never renders the Nebius logo for a
 * brand that isn't Nebius Academy. */
export function BrandMark({ brand, size, logoSize }: BrandMarkProps) {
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
