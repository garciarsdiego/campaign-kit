// Display-only mirror of config/platform_specs.yml's character limits (that
// file is the single source of truth enforced server-side by the
// deterministic validator; these constants only drive the count *chips* in
// the UI — they never gate anything here).
import type {
  AssetRecord,
  GoogleRSAContent,
  LinkedInContent,
  NurtureEmailContent,
  LPHeroContent,
} from '../api/types'

export type ChipLevel = 'ok' | 'warn' | 'error'

export function levelForCount(count: number, softMax: number | null, hardMax: number): ChipLevel {
  if (count > hardMax) return 'error'
  if (softMax !== null && count > softMax) return 'warn'
  return 'ok'
}

export const LIMITS = {
  google_rsa: {
    headline: { hardMax: 30, softMax: null as number | null },
    description: { hardMax: 90, softMax: null as number | null },
    path: { hardMax: 15, softMax: null as number | null },
  },
  linkedin: {
    introText: { hardMax: 600, softMax: 150 },
    headline: { hardMax: 200, softMax: 70 },
  },
  nurture_email: {
    subject: { hardMax: 78, softMax: 60 },
    preheader: { hardMax: 90, softMax: null as number | null },
    bodyWords: { hardMax: 999, softMax: 180 }, // "warn"-only per quality_rules.yml
  },
  lp_hero: {
    headline: { hardMax: 80, softMax: null as number | null },
    subhead: { hardMax: 200, softMax: null as number | null },
    ctaLabel: { hardMax: 25, softMax: null as number | null },
  },
}

export function wordCount(text: string): number {
  const trimmed = text.trim()
  if (!trimmed) return 0
  return trimmed.split(/\s+/).length
}

/** LinkedIn mobile fold check: a complete sentence must end within the first
 * 150 chars — i.e. at least one [.!?] appears by that point — otherwise the
 * "…see more" cut always lands mid-thought no matter where LinkedIn's hard
 * truncation falls. */
export function foldEndsCleanly(introText: string, foldAt = 150): boolean {
  if (introText.length <= foldAt) return true
  const head = introText.slice(0, foldAt)
  return /[.!?]/.test(head)
}

export function truncateAtFold(text: string, foldAt = 150): { visible: string; hasMore: boolean } {
  if (text.length <= foldAt) return { visible: text, hasMore: false }
  return { visible: text.slice(0, foldAt), hasMore: true }
}

export interface CountChip {
  label: string
  count: number
  level: ChipLevel
}

/** One chip per field the validator actually measures, for the "Details &
 * counts" expander. */
export function computeCountChips(record: AssetRecord): CountChip[] {
  switch (record.type) {
    case 'google_rsa': {
      const content = record.content as GoogleRSAContent
      const chips: CountChip[] = []
      content.variants.forEach((variant, vi) => {
        const allHeadlines = [...variant.hook_headlines, ...variant.argument_headlines, ...variant.cta_headlines]
        allHeadlines.forEach((h, i) => {
          chips.push({
            label: `V${vi + 1} headline ${i + 1}`,
            count: h.length,
            level: levelForCount(h.length, null, LIMITS.google_rsa.headline.hardMax),
          })
        })
        variant.descriptions.forEach((d, i) => {
          chips.push({
            label: `V${vi + 1} description ${i + 1}`,
            count: d.length,
            level: levelForCount(d.length, null, LIMITS.google_rsa.description.hardMax),
          })
        })
      })
      return chips
    }
    case 'linkedin': {
      const content = record.content as LinkedInContent
      const chips: CountChip[] = []
      content.variants.forEach((variant, vi) => {
        chips.push({
          label: `V${vi + 1} intro`,
          count: variant.intro_text.length,
          level: levelForCount(variant.intro_text.length, LIMITS.linkedin.introText.softMax, LIMITS.linkedin.introText.hardMax),
        })
        chips.push({
          label: `V${vi + 1} headline`,
          count: variant.headline.length,
          level: levelForCount(variant.headline.length, LIMITS.linkedin.headline.softMax, LIMITS.linkedin.headline.hardMax),
        })
      })
      return chips
    }
    case 'nurture_email': {
      const content = record.content as NurtureEmailContent
      const words = wordCount(content.body_markdown)
      return [
        {
          label: 'Subject',
          count: content.subject.length,
          level: levelForCount(content.subject.length, LIMITS.nurture_email.subject.softMax, LIMITS.nurture_email.subject.hardMax),
        },
        {
          label: 'Preheader',
          count: content.preheader.length,
          level: levelForCount(content.preheader.length, null, LIMITS.nurture_email.preheader.hardMax),
        },
        {
          label: 'Body words',
          count: words,
          level: levelForCount(words, LIMITS.nurture_email.bodyWords.softMax, LIMITS.nurture_email.bodyWords.hardMax),
        },
      ]
    }
    case 'lp_hero': {
      const content = record.content as LPHeroContent
      const chips: CountChip[] = []
      content.options.forEach((option, oi) => {
        chips.push({
          label: `${oi === 0 ? 'A' : 'B'} headline`,
          count: option.headline.length,
          level: levelForCount(option.headline.length, null, LIMITS.lp_hero.headline.hardMax),
        })
        chips.push({
          label: `${oi === 0 ? 'A' : 'B'} subhead`,
          count: option.subhead.length,
          level: levelForCount(option.subhead.length, null, LIMITS.lp_hero.subhead.hardMax),
        })
        chips.push({
          label: `${oi === 0 ? 'A' : 'B'} CTA`,
          count: option.cta_label.length,
          level: levelForCount(option.cta_label.length, null, LIMITS.lp_hero.ctaLabel.hardMax),
        })
      })
      return chips
    }
    default:
      return []
  }
}
