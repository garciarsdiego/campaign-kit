// Mirrors src/export.py (read-only) so the mock adapter can hand back real,
// openable export files without a backend. UTM constants below are
// transcribed from config/platform_specs.yml → utm (also read-only).
import type {
  Run,
  AssetRecord,
  GoogleRSAContent,
  LinkedInContent,
  NurtureEmailContent,
  LPHeroContent,
} from '../api/types'
import { assetLabel, assetStatusLabel } from './format'

const CAMPAIGN_NAME = 'Evolve — AI Readiness (Prospecting)'
const AD_TYPE = 'Responsive search ad'

const UTM = {
  base_url: 'https://academy.nebius.com/business/ai-adoption-assessment/en',
  utm_campaign: 'evolve_ai_readiness_2026q3',
  by_channel: {
    google_rsa: { utm_source: 'google', utm_medium: 'cpc' },
    linkedin: { utm_source: 'linkedin', utm_medium: 'paid_social' },
    nurture_email: { utm_source: 'email', utm_medium: 'nurture' },
    lp_hero: { utm_source: 'direct', utm_medium: 'lp' },
  },
} as const

type Channel = keyof typeof UTM.by_channel

// `baseUrl` follows runBaseUrl()'s three-way contract (mirrors utm_url):
//   null/undefined -> no explicit base resolved; Nebius base_url (base runs only)
//   ''             -> no destination known; Final URL stays empty, never Nebius
//   non-empty      -> used verbatim
function utmUrl(channel: Channel, assetId: string, baseUrl?: string | null): string {
  if (baseUrl === '') return ''
  const base = baseUrl ?? UTM.base_url
  const params = new URLSearchParams({
    utm_campaign: UTM.utm_campaign,
    utm_source: UTM.by_channel[channel].utm_source,
    utm_medium: UTM.by_channel[channel].utm_medium,
    utm_content: assetId,
  })
  const separator = base.includes('?') ? '&' : '?'
  return `${base}${separator}${params.toString()}`
}

// Only absolute http(s) URLs qualify — generated copy uses '#'/'' placeholder
// CTAs — and never the Nebius base domain: an out-of-base run falling back
// onto that domain is the exact bug this module guards against.
function usableFallbackUrl(url: unknown): url is string {
  if (typeof url !== 'string' || !/^https?:\/\//.test(url)) return false
  try {
    return new URL(url).hostname !== new URL(UTM.base_url).hostname
  } catch {
    return false
  }
}

function firstAssetCtaUrl(run: Run): string | null {
  for (const type of ['lp_hero', 'nurture_email'] as const) {
    for (const record of run.assets) {
      if (record.type !== type) continue
      if (type === 'lp_hero') {
        for (const option of (record.content as LPHeroContent).options) {
          if (usableFallbackUrl(option.cta_url)) return option.cta_url
        }
      } else {
        const url = (record.content as NurtureEmailContent).cta_url
        if (usableFallbackUrl(url)) return url
      }
    }
  }
  return null
}

// Mirrors run_base_url(): (a) source_url wins; (b) out-of-base with no
// source_url falls back to the first usable asset cta_url; (c) neither -> ''
// (explicitly no destination — callers surface a warning, never the Nebius
// default). Base runs with no source_url return null -> config base_url.
function runBaseUrl(run: Run): string | null {
  if (run.source_url) return run.source_url
  if (run.out_of_base) return firstAssetCtaUrl(run) ?? ''
  return null
}

export function finalUrlWarning(run: Run): string | null {
  if (runBaseUrl(run) === '') {
    return 'Final URL not set — provide the destination before importing.'
  }
  return null
}

function findAsset(run: Run, type: string): AssetRecord {
  const found = run.assets.find((a) => a.type === type)
  if (!found) throw new Error(`run has no asset of type ${type}`)
  return found
}

function csvCell(value: string): string {
  if (/[",\n]/.test(value)) return `"${value.replace(/"/g, '""')}"`
  return value
}

function csvRow(values: string[]): string {
  return values.map(csvCell).join(',') + '\n'
}

// ---------- readable markdown (mirrors render_asset_markdown) ----------

function mdRsa(content: GoogleRSAContent): string {
  let out = ''
  content.variants.forEach((variant, idx) => {
    out += `## Variant ${idx + 1} — ${variant.core_angle}\n\n`
    const groups: [keyof GoogleRSAContent['variants'][number], string][] = [
      ['hook_headlines', 'Hook'],
      ['argument_headlines', 'Argument'],
      ['cta_headlines', 'CTA'],
    ]
    for (const [group, label] of groups) {
      out += `**${label} headlines**\n\n`
      for (const headline of variant[group] as string[]) {
        out += `- ${headline} (${headline.length})\n`
      }
      out += '\n'
    }
    out += '**Descriptions**\n\n'
    for (const description of variant.descriptions) {
      out += `- ${description} (${description.length})\n`
    }
    out += `\n**Paths**: /${variant.paths.join('/')}\n\n`
  })
  return out
}

function mdLinkedin(content: LinkedInContent): string {
  let out = ''
  content.variants.forEach((variant, idx) => {
    out +=
      `## Variant ${idx + 1} — ${variant.core_angle}\n\n` +
      `**Intro** (${variant.intro_text.length} chars):\n\n${variant.intro_text}\n\n` +
      `**Headline** (${variant.headline.length} chars): ${variant.headline}\n\n` +
      `**CTA**: ${variant.cta_label}\n\n`
  })
  return out
}

function mdEmail(content: NurtureEmailContent): string {
  return (
    `**Subject** (${content.subject.length} chars): ${content.subject}\n\n` +
    `**Preheader** (${content.preheader.length} chars): ${content.preheader}\n\n` +
    `**CTA**: ${content.cta_label} → ${content.cta_url}\n\n` +
    `---\n\n${content.body_markdown}\n`
  )
}

function mdHero(content: LPHeroContent): string {
  let out = ''
  for (const option of content.options) {
    out +=
      `## Option (${option.lead_type}-led)\n\n` +
      `**Headline**: ${option.headline}\n\n` +
      `**Subhead**: ${option.subhead}\n\n` +
      `**CTA**: ${option.cta_label} → ${option.cta_url}\n\n`
  }
  return out
}

export function renderAssetMarkdown(record: AssetRecord): string {
  const header = `# ${record.type}\n\nStatus: ${record.status} · Versions: ${record.versions.length}\n\n`
  let body = ''
  switch (record.type) {
    case 'google_rsa':
      body = mdRsa(record.content as GoogleRSAContent)
      break
    case 'linkedin':
      body = mdLinkedin(record.content as LinkedInContent)
      break
    case 'nurture_email':
      body = mdEmail(record.content as NurtureEmailContent)
      break
    case 'lp_hero':
      body = mdHero(record.content as LPHeroContent)
      break
  }
  if (record.issues.length) {
    body += '\n## Validation issues\n\n'
    for (const issue of record.issues) {
      body += `- [${issue.level}] ${issue.rule} @ ${issue.location}: ${issue.message}\n`
    }
  }
  return header + body
}

// ---------- kit + CSV builders ----------

export function buildKitMd(run: Run): string {
  let kit =
    `# Campaign kit — ${CAMPAIGN_NAME}\n\n` +
    `Run: ${run.run_id} · Mode: ${run.mode}\n\n` +
    `Offer: ${run.brief.offer}\n\nAudience: ${run.brief.audience}\n\n`
  const warning = finalUrlWarning(run)
  if (warning) kit += `> **Warning:** ${warning}\n\n`
  kit += '---\n\n'
  for (const record of run.assets) {
    kit += renderAssetMarkdown(record) + '\n---\n\n'
  }
  return kit
}

export function buildKitJson(run: Run): string {
  const base = runBaseUrl(run)
  const google = findAsset(run, 'google_rsa').content as GoogleRSAContent
  const linkedin = findAsset(run, 'linkedin').content as LinkedInContent
  const kit = {
    campaign: CAMPAIGN_NAME,
    run_id: run.run_id,
    brief: run.brief,
    strategy: run.strategy,
    assets: run.assets,
    final_urls: {
      google_rsa: google.variants.map((_, i) => utmUrl('google_rsa', `google_rsa-v${i + 1}`, base)),
      linkedin: linkedin.variants.map((_, i) => utmUrl('linkedin', `linkedin-v${i + 1}`, base)),
      nurture_email: utmUrl('nurture_email', 'nurture_email-t1', base),
      lp_hero: utmUrl('lp_hero', 'lp_hero', base),
    },
  }
  return JSON.stringify(kit, null, 2)
}

export function buildGoogleAdsCsv(run: Run): string {
  const columns = [
    'Campaign',
    'Ad group',
    'Ad type',
    ...Array.from({ length: 15 }, (_, i) => `Headline ${i + 1}`),
    ...Array.from({ length: 4 }, (_, i) => `Description ${i + 1}`),
    'Path 1',
    'Path 2',
    'Final URL',
  ]
  let out = csvRow(columns)
  const base = runBaseUrl(run)
  const content = findAsset(run, 'google_rsa').content as GoogleRSAContent
  content.variants.forEach((variant, idx) => {
    const i = idx + 1
    const headlines = [...variant.hook_headlines, ...variant.argument_headlines, ...variant.cta_headlines]
    const paddedHeadlines = [...headlines, ...Array(15).fill('')].slice(0, 15)
    const paddedDescriptions = [...variant.descriptions, ...Array(4).fill('')].slice(0, 4)
    const paddedPaths = [...variant.paths, ...Array(2).fill('')].slice(0, 2)
    out += csvRow([
      CAMPAIGN_NAME,
      variant.core_angle,
      AD_TYPE,
      ...paddedHeadlines,
      ...paddedDescriptions,
      ...paddedPaths,
      utmUrl('google_rsa', `google_rsa-v${i}`, base),
    ])
  })
  return out
}

export function buildLinkedInCsv(run: Run): string {
  let out = csvRow(['Intro text', 'Headline', 'CTA', 'Final URL'])
  const base = runBaseUrl(run)
  const content = findAsset(run, 'linkedin').content as LinkedInContent
  content.variants.forEach((variant, idx) => {
    out += csvRow([
      variant.intro_text,
      variant.headline,
      variant.cta_label,
      utmUrl('linkedin', `linkedin-v${idx + 1}`, base),
    ])
  })
  return out
}

export function unapprovedAssets(run: Run): string[] {
  return run.assets
    .filter((a) => a.status !== 'approved')
    .map((a) => `${assetLabel(a.type)} (${assetStatusLabel(a.status)})`)
}
