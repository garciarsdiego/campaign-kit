import type { ReactNode } from 'react'

/** Minimal **bold** / *italic* inline renderer — just enough for the asset
 * copy the assistant produces (nurture email bodies). Not a full Markdown
 * parser by design; block structure (paragraphs) is handled by the caller. */
export function renderInline(text: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|\*[^*]+\*)/g)
  return parts.map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return <strong key={i}>{part.slice(2, -2)}</strong>
    }
    if (part.startsWith('*') && part.endsWith('*')) {
      return <em key={i}>{part.slice(1, -1)}</em>
    }
    return <span key={i}>{part}</span>
  })
}

export function renderParagraphs(markdown: string): ReactNode[] {
  return markdown
    .split(/\n{2,}/)
    .filter((p) => p.trim())
    .map((paragraph, i) => <p key={i}>{renderInline(paragraph.trim())}</p>)
}
