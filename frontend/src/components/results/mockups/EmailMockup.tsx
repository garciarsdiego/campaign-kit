import type { NurtureEmailContent } from '../../../api'
import { BrandMark } from '../../common/BrandMark'
import type { RunBrand } from '../../../lib/format'
import { renderParagraphs } from '../../../lib/inlineMarkdown'

export function EmailMockup({ content, brand }: { content: NurtureEmailContent; brand: RunBrand }) {
  return (
    <div className="overflow-hidden rounded-xl border border-border-strong bg-bg-inset">
      {/* Toolbar */}
      <div className="flex items-center gap-3 border-b border-border bg-bg-raised-2 px-4 py-2.5">
        <ToolbarIcon path="M15 6l-6 6 6 6" />
        <ToolbarIcon path="M4 7h16M4 12h16M4 17h10" />
        <div className="ml-auto flex items-center gap-3">
          <ToolbarIcon path="M3 7l5 5-5 5M21 7v10" small />
          <ToolbarIcon path="M6 7h12l-1 12a1 1 0 0 1-1 1H8a1 1 0 0 1-1-1L6 7ZM9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2" />
        </div>
      </div>

      {/* Sender */}
      <div className="flex items-center gap-3 border-b border-border px-4 py-3">
        <BrandMark brand={brand} size={36} logoSize={22} />
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium text-text">
            {brand.name} <span className="text-text-faint">&lt;{brand.email}&gt;</span>
          </p>
          <p className="text-xs text-text-faint">to me</p>
        </div>
        <span className="shrink-0 text-xs text-text-faint">Today</span>
      </div>

      {/* Subject + preheader */}
      <div className="border-b border-border px-4 py-3">
        <h3 className="text-base font-semibold text-text">{content.subject}</h3>
        <p className="mt-0.5 truncate text-sm text-text-faint">{content.preheader}</p>
      </div>

      {/* Body */}
      <div className="flex flex-col gap-3 px-4 py-4 text-sm leading-relaxed text-text-muted">
        {renderParagraphs(content.body_markdown)}
        <div className="pt-1">
          <span
            className={brand.primary ? 'inline-flex rounded-md px-4 py-2 text-sm font-medium' : 'inline-flex rounded-md bg-primary px-4 py-2 text-sm font-medium text-text'}
            style={brand.primary ? { background: brand.primary, color: brand.ctaText ?? undefined } : undefined}
          >
            {content.cta_label}
          </span>
        </div>
      </div>

      {/* Footer */}
      <div className="border-t border-border px-4 py-3 text-center text-[0.6875rem] text-text-faint">
        {brand.name} · Sent because you subscribed to product updates ·{' '}
        <span className="underline">Unsubscribe</span>
      </div>
    </div>
  )
}

function ToolbarIcon({ path, small = false }: { path: string; small?: boolean }) {
  const size = small ? 14 : 16
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" className="text-text-faint">
      <path d={path} stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}
