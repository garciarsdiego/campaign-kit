import { useState } from 'react'
import type { LinkedInVariant } from '../../../api'
import { Chip } from '../../common/Chip'
import { BrandMark } from '../../common/BrandMark'
import { brandGradient, type RunBrand } from '../../../lib/format'
import { foldEndsCleanly, truncateAtFold } from '../../../lib/limits'

interface LinkedInMockupProps {
  variant: LinkedInVariant
  domain: string
  brand: RunBrand
}

export function LinkedInMockup({ variant, domain, brand }: LinkedInMockupProps) {
  const [expanded, setExpanded] = useState(false)
  const { visible, hasMore } = truncateAtFold(variant.intro_text)
  const cleanFold = foldEndsCleanly(variant.intro_text)

  return (
    <div className="overflow-hidden rounded-xl border border-border-strong bg-bg-inset">
      <div className="flex items-start justify-between px-4 pt-3.5">
        <div className="flex items-center gap-2.5">
          <BrandMark brand={brand} size={40} logoSize={26} />
          <div>
            <p className="text-sm font-semibold text-text">{brand.name}</p>
            <p className="text-xs text-text-faint">Promoted</p>
          </div>
        </div>
        <Chip tone={cleanFold ? 'success' : 'danger'}>
          {cleanFold ? '✓ clean fold' : '✗ cuts mid-thought'}
        </Chip>
      </div>

      <div className="px-4 pb-3 pt-2.5">
        <p className="text-sm leading-relaxed text-text">
          {expanded ? variant.intro_text : visible}
          {!expanded && hasMore && (
            <>
              …{' '}
              <button
                type="button"
                onClick={() => setExpanded(true)}
                className="font-medium text-text-faint transition-colors hover:text-secondary-light"
              >
                see more
              </button>
            </>
          )}
          {expanded && (
            <button
              type="button"
              onClick={() => setExpanded(false)}
              className="ml-1 font-medium text-text-faint transition-colors hover:text-secondary-light"
            >
              see less
            </button>
          )}
        </p>
      </div>

      <div
        className={
          brand.primary
            ? 'flex h-36 items-center justify-center'
            : 'flex h-36 items-center justify-center bg-gradient-to-br from-secondary-dark via-primary to-secondary-light'
        }
        style={brand.primary ? { background: brandGradient(brand.primary) } : undefined}
      >
        <BrandMark brand={brand} size={40} />
      </div>

      <div className="flex items-center justify-between gap-3 px-4 py-3">
        <div className="min-w-0">
          <p className="truncate text-xs text-text-faint">{domain}</p>
          <p className="truncate text-sm font-medium text-text">{variant.headline}</p>
        </div>
        <span
          className={brand.primary ? 'shrink-0 rounded-md px-3.5 py-1.5 text-sm font-medium' : 'shrink-0 rounded-md bg-primary px-3.5 py-1.5 text-sm font-medium text-text'}
          style={brand.primary ? { background: brand.primary, color: brand.ctaText ?? undefined } : undefined}
        >
          {variant.cta_label}
        </span>
      </div>
    </div>
  )
}
