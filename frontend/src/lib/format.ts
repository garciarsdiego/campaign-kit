// Formatting helpers shared by the mock adapter and the results header, so
// a run opened via "Open previous run" and a run just generated render an
// identical label: "23 Jul 20:02 · academy.nebius.com · out-of-base".

const MONTHS = [
  'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
]

/** run_id is `YYYYMMDD-HHMMSS`, the server's local clock — parsed as plain
 * numeric fields (no timezone math) so the label matches what's on disk. */
export function parseRunId(runId: string): Date | null {
  const m = /^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})$/.exec(runId)
  if (!m) return null
  const [, y, mo, d, h, mi, s] = m
  return new Date(Number(y), Number(mo) - 1, Number(d), Number(h), Number(mi), Number(s))
}

export function formatRunTimestamp(runId: string): string {
  const date = parseRunId(runId)
  if (!date) return runId
  const day = String(date.getDate()).padStart(2, '0')
  const month = MONTHS[date.getMonth()]
  const hh = String(date.getHours()).padStart(2, '0')
  const mm = String(date.getMinutes()).padStart(2, '0')
  return `${day} ${month} ${hh}:${mm}`
}

// Fallback used whenever there is no source_url to read a domain from — a
// brief/file-only run never scraped a page (source_url is null, not ''; see
// src/pipeline.py run_pipeline). Falls back to the base domain rather than
// showing a broken "null"/empty string in labels and ad-mockup previews.
const NO_SOURCE_DOMAIN = 'academy.nebius.com'

export function extractDomain(url: string | null | undefined): string {
  if (!url) return NO_SOURCE_DOMAIN
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url.replace(/^https?:\/\//, '').replace(/^www\./, '').split('/')[0]
  }
}

export function formatRunLabel(runId: string, sourceUrl: string | null, outOfBase: boolean): string {
  const parts = [formatRunTimestamp(runId), sourceUrl ? extractDomain(sourceUrl) : 'brief-only']
  if (outOfBase) parts.push('out-of-base')
  return parts.join(' · ')
}

export function formatNumber(n: number): string {
  return new Intl.NumberFormat('en-US').format(n)
}

export function formatUsd(n: number): string {
  return `$${n.toFixed(2)}`
}

export function formatSeconds(s: number): string {
  if (s < 60) return `${s.toFixed(0)}s`
  const m = Math.floor(s / 60)
  const rem = Math.round(s % 60)
  return `${m}m ${rem}s`
}

const ASSET_LABELS: Record<string, string> = {
  google_rsa: 'Google Search',
  linkedin: 'LinkedIn',
  nurture_email: 'Nurture email',
  lp_hero: 'Landing page hero',
}

export function assetLabel(type: string): string {
  return ASSET_LABELS[type] ?? type
}

const STATUS_LABELS: Record<string, string> = {
  ready_for_review: 'Ready for review',
  needs_human_edit: 'Needs human edit',
  approved: 'Approved',
}

export function assetStatusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status
}
