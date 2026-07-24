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

// ---------- run advertiser identity (mockup name / domain / avatar) ----------
//
// The mockups (Google SERP, LinkedIn card, email window — see
// components/results/mockups/*) must show the run's OWN brand as the
// advertiser, never the Nebius Academy base brand, once a run is
// out_of_base. There is no company/brand-name field anywhere in the backend
// KB (src/schemas.py CompanyKB only has positioning/products/claims), so an
// out-of-base run's display name is derived from its source_url domain —
// the only thing it actually has.

const BASE_BRAND_NAME = 'Nebius Academy'
const BASE_DOMAIN = 'academy.nebius.com'
const BASE_EMAIL = 'academy@nebius.com'

// Brief/file-only out-of-base runs (no source_url at all) have nothing to
// derive a name or domain from.
const FALLBACK_OOB_NAME = 'Your brand'
const FALLBACK_OOB_DOMAIN = 'your-brand.com'

// ccTLDs where the registrable label sits one level deeper than usual
// (globalbot.com.br -> "globalbot", not "com"). Extend as needed.
const TWO_PART_TLDS = new Set([
  'co.uk', 'com.br', 'com.au', 'co.jp', 'com.mx', 'co.nz', 'com.co', 'co.in', 'co.za',
])

function stripTld(domain: string): string {
  const parts = domain.split('.').filter(Boolean)
  if (parts.length <= 1) return domain
  const lastTwo = parts.slice(-2).join('.')
  if (parts.length >= 3 && TWO_PART_TLDS.has(lastTwo)) return parts.slice(0, -2).join('.')
  return parts.slice(0, -1).join('.')
}

/** Best-effort advertiser display name derived from a bare domain, e.g.
 * "globalbot.com.br" -> "Globalbot", "acme-robotics.io" -> "Acme Robotics". */
export function brandNameFromDomain(domain: string): string {
  const stripped = stripTld(domain)
  const label = stripped.split('.').filter(Boolean).pop() || stripped
  const words = label.split(/[-_]+/).filter(Boolean)
  if (words.length === 0) return domain
  return words.map((w) => w[0].toUpperCase() + w.slice(1)).join(' ')
}

export interface RunBrand {
  name: string
  domain: string
  email: string
  initial: string
  /** True only for the Nebius Academy base brand — the one case where the
   * real logo image is the correct advertiser mark. */
  isBase: boolean
}

export function resolveRunBrand(sourceUrl: string | null, outOfBase: boolean): RunBrand {
  if (!outOfBase) {
    return { name: BASE_BRAND_NAME, domain: BASE_DOMAIN, email: BASE_EMAIL, initial: 'N', isBase: true }
  }
  if (sourceUrl) {
    const domain = extractDomain(sourceUrl)
    const name = brandNameFromDomain(domain)
    return {
      name,
      domain,
      email: `contato@${domain}`,
      initial: (name[0] || domain[0] || '?').toUpperCase(),
      isBase: false,
    }
  }
  return {
    name: FALLBACK_OOB_NAME,
    domain: FALLBACK_OOB_DOMAIN,
    email: `contato@${FALLBACK_OOB_DOMAIN}`,
    initial: 'Y',
    isBase: false,
  }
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
