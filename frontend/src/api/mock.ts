// Mock adapter -- a small in-memory "backend" so the whole flow (generate ->
// review -> approve -> export) can be exercised and visually validated with
// VITE_MOCK=1, before the real FastAPI service is wired up. Seed content is
// copied verbatim from runs/20260723-200225/run.json (see mockData/).
//
// The stage/weight model below mirrors src/api.py + src/pipeline.py exactly
// (same stage keys, same weights, same "reading_page omitted when there is
// no URL" rule) so the Generating overlay behaves identically against the
// mock and the real backend.
import {
  ApiError,
  ASSET_ORDER,
  type AssetType,
  type Api,
  type AuditEntry,
  type ExportFile,
  type ExportResponse,
  type GenerateRequest,
  type GenerateResponse,
  type HowItWorks,
  type InputKind,
  type ProgressResponse,
  type ProgressStage,
  type QualityProfilesResponse,
  type ReviewRequest,
  type ReviewResponse,
  type Run,
  type RunListItem,
  type StageState,
  type UploadOnePagerResponse,
  type ValidationIssue,
  type VariantStatusMap,
} from './types'
import { FALLBACK_QUALITY_PROFILES } from './qualityProfiles'
import {
  SEED_RUN,
  SEED_AUDIT,
  MOCK_RUNS_LIST,
  RUN_SOURCE_BY_ID,
  MOCK_PROMPTS,
  MOCK_PLATFORM_SPECS_YAML,
  MOCK_QUALITY_RULES_YAML,
  MOCK_BRAND_YAML,
  MOCK_FLOW_MD,
  MOCK_KB_CLAIMS,
} from './mockData'
import { extractDomain, formatRunLabel } from '../lib/format'
import {
  buildKitMd,
  buildKitJson,
  buildGoogleAdsCsv,
  buildLinkedInCsv,
  unapprovedAssets,
} from '../lib/exportKit'

const delay = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

function clone<T>(value: T): T {
  return structuredClone(value)
}

function pad2(n: number): string {
  return String(n).padStart(2, '0')
}

function makeRunId(): string {
  const d = new Date()
  return (
    `${d.getFullYear()}${pad2(d.getMonth() + 1)}${pad2(d.getDate())}-` +
    `${pad2(d.getHours())}${pad2(d.getMinutes())}${pad2(d.getSeconds())}`
  )
}

/** Mirrors src/pipeline.py's _input_kind(): '+'-joined, url/brief/file order. */
function inputKind(hasUrl: boolean, hasBrief: boolean, hasFile: boolean): InputKind | undefined {
  const parts: string[] = []
  if (hasUrl) parts.push('url')
  if (hasBrief) parts.push('brief')
  if (hasFile) parts.push('file')
  return (parts.join('+') || undefined) as InputKind | undefined
}

// ---------- stage choreography (mirrors src/api.py's STAGE_WEIGHTS_* + _stage_list) ----------

// Simulated wall-clock durations per stage, tuned only for a pleasant demo
// pace -- NOT the source of the progress percentage (that comes from the
// same weight table the real backend uses, below).
const ASSET_FINISH_MS: Record<AssetType, number> = {
  lp_hero: 600,
  nurture_email: 700,
  linkedin: 850,
  google_rsa: 1150,
}
const ASSETS_DURATION_MS = Math.max(...Object.values(ASSET_FINISH_MS))

interface StageTiming {
  key: string
  startMs: number
  durationMs: number
}

function stageTimings(expectsReadingPage: boolean): StageTiming[] {
  let cursor = 0
  const timings: StageTiming[] = []
  const push = (key: string, durationMs: number) => {
    timings.push({ key, startMs: cursor, durationMs })
    cursor += durationMs
  }
  if (expectsReadingPage) push('reading_page', 450)
  push('building_knowledge', expectsReadingPage ? 550 : 750)
  push('brief', 950)
  push('strategy', 850)
  push('assets', ASSETS_DURATION_MS)
  push('validation', 400)
  push('save', 300)
  return timings
}

// Same weight budget as STAGE_WEIGHTS_WITH_URL / STAGE_WEIGHTS_NO_URL +
// ASSETS_WEIGHT in src/api.py (sums to 1.0 either way).
const STAGE_WEIGHTS_WITH_URL: Record<string, number> = {
  reading_page: 0.04,
  building_knowledge: 0.06,
  brief: 0.16,
  strategy: 0.16,
  validation: 0.03,
  save: 0.07,
}
const STAGE_WEIGHTS_NO_URL: Record<string, number> = {
  building_knowledge: 0.1,
  brief: 0.16,
  strategy: 0.16,
  validation: 0.03,
  save: 0.07,
}
const ASSETS_WEIGHT = 0.48

function leafState(elapsedMs: number, timing: StageTiming): StageState {
  const endMs = timing.startMs + timing.durationMs
  if (elapsedMs >= endMs) return 'done'
  if (elapsedMs >= timing.startMs) return 'running'
  return 'pending'
}

function computeProgress(elapsedMs: number, expectsReadingPage: boolean): { stages: ProgressStage[]; pct: number } {
  const timings = stageTimings(expectsReadingPage)
  const byKey = new Map(timings.map((t) => [t.key, t]))
  const weights = expectsReadingPage ? STAGE_WEIGHTS_WITH_URL : STAGE_WEIGHTS_NO_URL

  let pct = 0
  for (const [key, weight] of Object.entries(weights)) {
    const state = leafState(elapsedMs, byKey.get(key)!)
    if (state === 'done') pct += weight
    else if (state === 'running') pct += weight / 2
  }

  const assetsTiming = byKey.get('assets')!
  const assetElapsed = elapsedMs - assetsTiming.startMs
  const perAsset = ASSETS_WEIGHT / ASSET_ORDER.length
  let assetsDone = 0
  for (const type of ASSET_ORDER) {
    const finishMs = ASSET_FINISH_MS[type]
    if (assetElapsed >= finishMs) {
      pct += perAsset
      assetsDone += 1
    } else if (assetElapsed >= 0) {
      pct += perAsset / 2
    }
  }

  const stages: ProgressStage[] = []
  if (expectsReadingPage) {
    stages.push({ key: 'reading_page', label: 'Reading the page', state: leafState(elapsedMs, byKey.get('reading_page')!) })
  }
  stages.push({ key: 'building_knowledge', label: 'Building knowledge', state: leafState(elapsedMs, byKey.get('building_knowledge')!) })
  stages.push({ key: 'brief', label: 'Campaign brief', state: leafState(elapsedMs, byKey.get('brief')!) })
  stages.push({ key: 'strategy', label: 'Message strategy', state: leafState(elapsedMs, byKey.get('strategy')!) })
  const assetsState: StageState =
    assetsDone === ASSET_ORDER.length ? 'done' : assetElapsed >= 0 ? 'running' : 'pending'
  stages.push({ key: 'assets', label: `Writing assets (${assetsDone} of ${ASSET_ORDER.length})`, state: assetsState })
  stages.push({ key: 'validation', label: 'Validating', state: leafState(elapsedMs, byKey.get('validation')!) })
  stages.push({ key: 'save', label: 'Saved', state: leafState(elapsedMs, byKey.get('save')!) })

  return { stages, pct: Math.min(pct, 1) }
}

function totalDurationMs(expectsReadingPage: boolean): number {
  const timings = stageTimings(expectsReadingPage)
  const last = timings[timings.length - 1]
  return last.startMs + last.durationMs
}

// ---------- in-memory store ----------

function profileForLevel(level: number | undefined): Run['profile'] {
  const resolved = String(level ?? FALLBACK_QUALITY_PROFILES.default_level)
  const row = FALLBACK_QUALITY_PROFILES.levels.find((l) => l.level === resolved)
  return row ? { level: row.level, label: row.label } : undefined
}

function buildRunFromSeed(
  runId: string,
  sourceUrl: string | null,
  outOfBase: boolean,
  mode: 'live' | 'fixtures',
  shortBrief: string,
  kind?: InputKind,
  qualitySpeed?: number,
): Run {
  const run = clone(SEED_RUN)
  run.run_id = runId
  run.source_url = sourceUrl
  run.out_of_base = outOfBase
  run.mode = mode
  run.short_brief = shortBrief
  run.input_kind = kind
  run.started = new Date().toISOString()
  run.variant_status = undefined
  run.profile = profileForLevel(qualitySpeed)
  return run
}

function buildSyntheticAudit(_run: Run): AuditEntry[] {
  const entries: AuditEntry[] = clone(SEED_AUDIT)
  return entries.map((e) => ({ ...e }))
}

const runsById = new Map<string, Run>()
const auditByRunId = new Map<string, AuditEntry[]>()
let runsListStore: RunListItem[] = [...MOCK_RUNS_LIST]

for (const item of MOCK_RUNS_LIST) {
  if (item.run_id === SEED_RUN.run_id) {
    runsById.set(item.run_id, clone(SEED_RUN))
    auditByRunId.set(item.run_id, clone(SEED_AUDIT))
    continue
  }
  const source = RUN_SOURCE_BY_ID[item.run_id]
  const run = buildRunFromSeed(item.run_id, source.source_url, source.out_of_base, 'fixtures', '', 'url')
  runsById.set(item.run_id, run)
  auditByRunId.set(item.run_id, buildSyntheticAudit(run))
}

// ---------- extra demo scenarios for VITE_MOCK review (not backed by any
// folder under runs/ -- synthetic, built here so the generated seed fixture
// never needs hand-editing) ----------

function makeNeedsHumanEditDemoRun(): Run {
  const run = buildRunFromSeed(
    '20260722-160000',
    'https://academy.nebius.com/business',
    false,
    'fixtures',
    '',
    'url',
  )
  const asset = run.assets.find((a) => a.type === 'google_rsa')
  if (asset) {
    const issues: ValidationIssue[] = [
      {
        level: 'error',
        rule: 'headline_max_chars',
        message: "hook headline is 34 chars — Google rejects RSA headlines above 30 ('Find what's blocking your AI ROI now')",
        location: 'variants[0].hook_headlines[2]',
      },
      {
        level: 'error',
        rule: 'evidence_policy',
        message: '"9 in 10 companies" has no matching entry in brand.yml:allowed_claims — every number must be sourced',
        location: 'variants[1].argument_headlines[1]',
      },
      {
        level: 'warn',
        rule: 'ai_slop_blocklist',
        message: '"unlock the power" matches the banned-phrase list — reads as generic AI copy',
        location: 'variants[1].descriptions[0]',
      },
    ]
    asset.issues = issues
    asset.status = 'needs_human_edit'
  }
  return run
}

function makeBriefOnlyDemoRun(): Run {
  // No URL at all -- demonstrates the brief/file-only path: source_url=null,
  // out_of_base=true, input_kind='brief', and the Generating overlay's
  // checklist never shows a "Reading the page" row for this kind of run.
  return buildRunFromSeed(
    '20260722-093000',
    null,
    true,
    'fixtures',
    'Same offer (AI Readiness Assessment / Evolve) but no page to crawl this ' +
      'time — written straight from this brief. Every claim below is marked ' +
      'assumption=true, source "provided brief only".',
    'brief',
  )
}

for (const demoRun of [makeNeedsHumanEditDemoRun(), makeBriefOnlyDemoRun()]) {
  runsById.set(demoRun.run_id, demoRun)
  auditByRunId.set(demoRun.run_id, buildSyntheticAudit(demoRun))
  runsListStore = [
    ...runsListStore,
    {
      run_id: demoRun.run_id,
      label: formatRunLabel(demoRun.run_id, demoRun.source_url, demoRun.out_of_base),
      out_of_base: demoRun.out_of_base,
      created_iso: new Date(demoRun.started).toISOString(),
    },
  ]
}

interface Job {
  startedAt: number
  expectsReadingPage: boolean
  /** Set for the sentinel "make this fail" demo -- see generate(). */
  failWith?: string
}
const jobsByRunId = new Map<string, Job>()

function summaryFor(run: Run) {
  return {
    duration_s: run.duration_s,
    tokens: run.usage.totals.total_tokens,
    cost_usd: run.usage.totals.cost_usd_estimate,
  }
}

function makeFile(name: string, content: string, mime: string): ExportFile {
  const blob = new Blob([content], { type: mime })
  return { name, url: URL.createObjectURL(blob) }
}

// Typing `trigger error` or `trigger-error` anywhere in the brief (VITE_MOCK
// only) simulates a pipeline failure so the actionable-error path in the
// Generating overlay can be reviewed without a real backend. Case-insensitive.
const ERROR_SENTINEL = /trigger[\s-]?error/i

// ---------- adapter ----------

export const mock: Api = {
  async health() {
    await delay(50)
    return { ok: true }
  },

  async listRuns() {
    await delay(150)
    return [...runsListStore]
  },

  async getRun(runId) {
    await delay(150)
    const run = runsById.get(runId)
    if (!run) throw new ApiError(`Run ${runId} not found.`, 404)
    return clone(run)
  },

  async generate(req: GenerateRequest): Promise<GenerateResponse> {
    await delay(250)
    const url = req.url?.trim() || null
    const briefText = req.brief?.trim() || null
    const attachmentText = req.attachment_text?.trim() || null
    if (!url && !briefText && !attachmentText) {
      throw new ApiError('Provide at least one of: url, brief, or attachment_text.', 400)
    }

    const runId = makeRunId()
    const outOfBase = url ? extractDomain(url) !== 'academy.nebius.com' : true
    const sourceUrl = url
    const kind = inputKind(Boolean(url), Boolean(briefText), Boolean(attachmentText))
    const run = buildRunFromSeed(
      runId,
      sourceUrl,
      outOfBase,
      req.live ? 'live' : 'fixtures',
      briefText ?? '',
      kind,
      req.quality_speed,
    )
    runsById.set(runId, run)
    auditByRunId.set(runId, buildSyntheticAudit(run))
    runsListStore = [
      {
        run_id: runId,
        label: formatRunLabel(runId, sourceUrl, outOfBase),
        out_of_base: outOfBase,
        created_iso: new Date().toISOString(),
      },
      ...runsListStore,
    ]

    const failWith = ERROR_SENTINEL.test(briefText ?? '') || ERROR_SENTINEL.test(url ?? '')
      ? 'Could not build the campaign brief — the knowledge base for this page came back empty. Try a different URL, or add a short brief so there is something to work from.'
      : undefined

    jobsByRunId.set(runId, { startedAt: Date.now(), expectsReadingPage: Boolean(url), failWith })
    return { run_id: runId }
  },

  async getProgress(runId): Promise<ProgressResponse> {
    const run = runsById.get(runId)
    if (!run) throw new ApiError(`Run ${runId} not found.`, 404)
    const job = jobsByRunId.get(runId)
    if (!job) {
      const { stages } = computeProgress(Number.POSITIVE_INFINITY, true)
      return {
        stages: stages.map((s) => ({ ...s, state: 'done' as const })),
        pct: 1,
        done: true,
        summary: summaryFor(run),
      }
    }
    const elapsed = Date.now() - job.startedAt
    const total = totalDurationMs(job.expectsReadingPage)

    // The sentinel failure surfaces partway through, once a couple of stages
    // have visibly progressed -- not instantly, so the checklist itself is
    // still reviewable before the error card takes over.
    if (job.failWith && elapsed >= total * 0.4) {
      jobsByRunId.delete(runId)
      return { stages: computeProgress(elapsed, job.expectsReadingPage).stages, pct: 0.4, done: true, error: job.failWith }
    }

    const { stages, pct } = computeProgress(elapsed, job.expectsReadingPage)
    if (elapsed >= total) {
      jobsByRunId.delete(runId)
      return {
        stages: stages.map((s) => ({ ...s, state: 'done' as const })),
        pct: 1,
        done: true,
        summary: summaryFor(run),
      }
    }
    return { stages, pct, done: false }
  },

  async submitReview(runId, req: ReviewRequest): Promise<ReviewResponse> {
    await delay(500)
    const run = runsById.get(runId)
    if (!run) throw new ApiError(`Run ${runId} not found.`, 404)
    if (!run.variant_status) run.variant_status = {} as VariantStatusMap
    const variantStatus = run.variant_status

    const byAsset = new Map<AssetType, typeof req.items>()
    for (const item of req.items) {
      const bucket = byAsset.get(item.asset_type) ?? []
      bucket.push(item)
      byAsset.set(item.asset_type, bucket)
    }

    const regenerated: AssetType[] = []
    const now = new Date().toISOString()
    const newAuditEntries: AuditEntry[] = []

    for (const [assetType, items] of byAsset) {
      const asset = run.assets.find((a) => a.type === assetType)
      if (!asset) continue

      const withComment = items.filter((i) => i.comment && i.comment.trim())
      let feedbackText: string | null = null
      let trigger = ''

      if (withComment.length) {
        feedbackText = withComment
          .map((i) =>
            i.variant_index == null
              ? i.comment!.trim()
              : `Variant ${i.variant_index + 1}: ${i.comment!.trim()}`,
          )
          .join(' ')
        trigger = 'human_feedback'
      } else {
        const disapprovedNoComment = items.filter(
          (i) => i.status === 'disapproved' && !(i.comment && i.comment.trim()),
        )
        if (disapprovedNoComment.length) {
          const labels = disapprovedNoComment.map((i) =>
            i.variant_index == null ? 'the asset' : String(i.variant_index + 1),
          )
          feedbackText = `Replace variant ${labels.join(', ')} with a genuinely different angle; keep the others`
          trigger = 'disapproved_variant'
        }
      }

      if (feedbackText) {
        // Regeneration produces new content for this asset -- any variant
        // review labels a human left on the OLD content do not carry over.
        // (Rigid policy: labels never survive a regenerate.)
        delete variantStatus[assetType]

        asset.feedback.push({ timestamp: now, author: 'human', text: feedbackText })
        asset.versions.push({
          version: asset.versions.length + 1,
          author: 'agent-regenerate',
          timestamp: now,
          content: clone(asset.content),
        })
        // Simulated regenerate: the loop resolves the issues that prompted
        // it (rigid policy -- ready_for_review only with zero errors AND zero
        // warns; unresolved issues after the retry budget stay
        // needs_human_edit with the remaining issues attached).
        asset.issues = []
        asset.status = 'ready_for_review'
        regenerated.push(assetType)
        const inputTokens = 900 + Math.round(Math.random() * 400)
        const outputTokens = 150 + Math.round(Math.random() * 150)
        newAuditEntries.push({
          ts: now,
          event: 'regenerated',
          asset: assetType,
          trigger,
          remaining_errors: 0,
          usage: { input_tokens: inputTokens, output_tokens: outputTokens, total_tokens: inputTokens + outputTokens },
          ...(trigger === 'human_feedback' ? { feedback: feedbackText } : {}),
        })
      } else {
        // No regeneration triggered -- just persist the submitted human
        // review labels (approve / needs_review with no comment) as-is.
        const statusBucket = (variantStatus[assetType] ??= {})
        for (const item of items) {
          if (item.status) statusBucket[String(item.variant_index ?? 'asset')] = item.status
        }
      }
    }

    auditByRunId.set(runId, [...(auditByRunId.get(runId) ?? []), ...newAuditEntries])
    return { regenerated, run: clone(run) }
  },

  async approveAsset(runId, assetType) {
    await delay(200)
    const run = runsById.get(runId)
    if (!run) throw new ApiError(`Run ${runId} not found.`, 404)
    const asset = run.assets.find((a) => a.type === assetType)
    if (!asset) throw new ApiError(`Unknown asset type ${assetType}.`, 400)
    asset.status = 'approved'
    auditByRunId.set(runId, [
      ...(auditByRunId.get(runId) ?? []),
      { ts: new Date().toISOString(), event: 'approved', asset: assetType },
    ])
    return clone(run)
  },

  async exportRun(runId): Promise<ExportResponse> {
    await delay(600)
    const run = runsById.get(runId)
    if (!run) throw new ApiError(`Run ${runId} not found.`, 404)
    const missing = unapprovedAssets(run)
    if (missing.length) {
      throw new ApiError(`Cannot export — ${missing.length} asset(s) not approved yet.`, 409, { missing })
    }
    const files: ExportFile[] = [
      makeFile('kit.md', buildKitMd(run), 'text/markdown;charset=utf-8'),
      makeFile('kit.json', buildKitJson(run), 'application/json;charset=utf-8'),
      makeFile('google_ads_editor.csv', buildGoogleAdsCsv(run), 'text/csv;charset=utf-8'),
      makeFile('linkedin_ads.csv', buildLinkedInCsv(run), 'text/csv;charset=utf-8'),
    ]
    auditByRunId.set(runId, [
      ...(auditByRunId.get(runId) ?? []),
      { ts: new Date().toISOString(), event: 'exported', files: files.map((f) => f.name) },
    ])
    return { files }
  },

  async getAudit(runId): Promise<AuditEntry[]> {
    await delay(150)
    return clone(auditByRunId.get(runId) ?? [])
  },

  async getHowItWorks(): Promise<HowItWorks> {
    await delay(150)
    return {
      flow_md: MOCK_FLOW_MD,
      prompts: MOCK_PROMPTS,
      platform_specs_yaml: MOCK_PLATFORM_SPECS_YAML,
      quality_rules_yaml: MOCK_QUALITY_RULES_YAML,
      brand_yaml: MOCK_BRAND_YAML,
      kb_claims: MOCK_KB_CLAIMS,
    }
  },

  async getQualityProfiles(): Promise<QualityProfilesResponse> {
    await delay(50)
    return clone(FALLBACK_QUALITY_PROFILES)
  },

  async uploadOnePager(file, opts): Promise<UploadOnePagerResponse> {
    const ext = file.name.split('.').pop()?.toLowerCase() ?? ''
    if (ext === 'txt' || ext === 'md') {
      await delay(200)
      const text = await file.text()
      return { text }
    }
    if (!opts.live) {
      await delay(150)
      throw new ApiError(
        'PDF and DOCX parsing needs Live extraction turned on. Enable the toggle above, or upload a .txt/.md file instead.',
        400,
      )
    }
    await delay(700)
    return {
      text:
        `[Extracted from ${file.name}]\n\n` +
        'One-pager content would be extracted here and folded into the brief stage as operator context.',
    }
  },
}
