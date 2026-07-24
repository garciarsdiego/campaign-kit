// Shared contract types — mirrors the fixed API described in the project
// brief (prefix /api, JSON). Both the real client (client.ts) and the mock
// adapter (mock.ts) implement `Api` from this file, so swapping VITE_MOCK
// never touches component code.

export type AssetType = 'google_rsa' | 'linkedin' | 'nurture_email' | 'lp_hero'

export const ASSET_ORDER: AssetType[] = ['google_rsa', 'linkedin', 'nurture_email', 'lp_hero']

export type AssetStatus = 'ready_for_review' | 'needs_human_edit' | 'approved'

export type VariantStatus = 'approved' | 'needs_review' | 'disapproved'

// '+'-joined, in url/brief/file order — mirrors src/pipeline.py's _input_kind().
// Absent on runs saved before this field existed (reads as unknown/legacy).
export type InputKind = 'url' | 'brief' | 'file' | 'url+brief' | 'url+file' | 'brief+file' | 'url+brief+file'

// ---------- Brief / strategy (read-only context, shown in "How it works" / details) ----------

export interface Proof {
  claim: string
  source: string
  url: string
}

export interface CampaignBrief {
  offer: string
  product_context: string
  audience: string
  master_pain: string
  promise: string
  proofs: Proof[]
  prohibited_notes: string[]
}

export interface Angle {
  name: string
  frictions_removed: string[]
  loss_framing: string
  proof_claims: string[]
  next_step: string
}

export interface CadenceTouch {
  theme: string
  friction: string
  cta: string
}

export interface Strategy {
  angles: Angle[]
  cadence: CadenceTouch[]
  channel_notes: string
}

// ---------- Asset content shapes ----------

export interface GoogleRSAVariant {
  core_angle: string
  hook_headlines: string[]
  argument_headlines: string[]
  cta_headlines: string[]
  descriptions: string[]
  paths: string[]
}

export interface GoogleRSAContent {
  variants: GoogleRSAVariant[]
}

export interface LinkedInVariant {
  core_angle: string
  intro_text: string
  headline: string
  cta_label: string
}

export interface LinkedInContent {
  variants: LinkedInVariant[]
}

export interface NurtureEmailContent {
  subject: string
  preheader: string
  body_markdown: string
  cta_label: string
  cta_url: string
}

export interface LPHeroOption {
  lead_type: 'pain' | 'outcome'
  headline: string
  subhead: string
  cta_label: string
  cta_url: string
}

export interface LPHeroContent {
  options: LPHeroOption[]
}

export type AssetContent = GoogleRSAContent | LinkedInContent | NurtureEmailContent | LPHeroContent

// ---------- Review / bookkeeping ----------

export interface ValidationIssue {
  level: 'error' | 'warn' | 'critic'
  rule: string
  message: string
  location: string
}

export interface AssetVersion {
  version: number
  author: string
  timestamp: string
  content: AssetContent
}

export interface FeedbackEntry {
  timestamp: string
  author: string
  text: string
}

export interface AssetRecord {
  id: string
  type: AssetType
  content: AssetContent
  status: AssetStatus
  issues: ValidationIssue[]
  versions: AssetVersion[]
  feedback: FeedbackEntry[]
}

// ---------- Usage / timings ----------

export interface UsageEvent {
  stage: string
  asset: string | null
  model: string
  usage: { input_tokens: number; output_tokens: number; total_tokens: number }
  duration_s: number
}

export interface UsageTotals {
  input_tokens: number
  output_tokens: number
  total_tokens: number
  cost_usd_estimate: number
}

// ---------- Run ----------

export type VariantStatusMap = Record<AssetType, Record<string, VariantStatus>>

// Quality/speed dial result persisted on the run — see src/llm.py
// resolve_profile(). Absent on runs saved before the dial existed.
export interface RunProfile {
  level: string // "1".."5"
  label: string // "Turbo" | "Fast" | "Balanced" | "Quality" | "Max"
}

export interface Run {
  run_id: string
  mode: 'live' | 'fixtures'
  out_of_base: boolean
  // null exactly when the run had no target URL at all (brief/file-only
  // input) — see src/pipeline.py run_pipeline: out_of_base=true, source_url=
  // null in that case, never a plain empty string.
  source_url: string | null
  input_kind?: InputKind
  short_brief: string
  started: string
  duration_s: number
  brief: CampaignBrief
  strategy: Strategy
  assets: AssetRecord[]
  usage: { events: UsageEvent[]; totals: UsageTotals }
  timings: Record<string, number>
  variant_status?: VariantStatusMap
  profile?: RunProfile
  // Present on GET /api/runs/{id} only (src/api.py get_run merges it in from
  // run_brand.json on read — never persisted inside run.json itself). null
  // when the run had no URL or brand resolution found nothing; absent on
  // adapters that don't model it yet (treated the same as null).
  run_brand?: RunBrandInfo | null
}

// Real advertiser brand for this run's source_url domain (Context.dev Brand
// API), resolved server-side and persisted next to run.json as
// run_brand.json — see src/pipeline.py _resolve_run_brand(). null whenever
// the run had no URL, or brand data simply wasn't available; never blocks a
// run either way.
export interface RunBrandInfo {
  name: string
  domain: string
  colors: { primary: string | null; secondary: string[] }
  logo_data_uri: string | null
}

export interface RunListItem {
  run_id: string
  label: string
  out_of_base: boolean
  created_iso: string
}

// ---------- Generate / progress ----------

export interface GenerateRequest {
  // Flexible input — at least one of url / brief / attachment_text is
  // required (enforced by the caller's UI and re-checked server-side; see
  // src/api.py generate_campaign). None of the three is individually
  // mandatory anymore.
  url?: string
  brief?: string
  attachment_text?: string
  live: boolean
  // Quality/speed dial, 1 (Turbo/fastest) .. 5 (Max/highest quality).
  // Optional — omitted/undefined resolves server-side to config/models.yml's
  // own default_profile ("4"/Quality). Never affects the deterministic
  // validator or the LLM quality critic, at any level.
  quality_speed?: number
}

export interface GenerateResponse {
  run_id: string
}

export type StageState = 'pending' | 'running' | 'done'

export interface ProgressStage {
  key: string
  label: string
  state: StageState
}

export interface ProgressSummary {
  duration_s: number
  tokens: number
  cost_usd: number
}

export interface ProgressResponse {
  stages: ProgressStage[]
  pct: number
  done: boolean
  error?: string
  summary?: ProgressSummary
}

// ---------- Review ----------

export interface ReviewItem {
  asset_type: AssetType
  variant_index: number | null
  status?: VariantStatus
  comment?: string
}

export interface ReviewRequest {
  items: ReviewItem[]
}

export interface ReviewResponse {
  regenerated: AssetType[]
  run: Run
}

// ---------- Export ----------

export interface ExportFile {
  name: string
  url: string
}

export interface ExportResponse {
  files: ExportFile[]
}

// ---------- Meta / quality-speed profiles ----------

// Mirrors config/models.yml's quality_speed_profiles + default_profile —
// fetched from GET /api/meta/quality-profiles so the slider's labels can
// never drift from what actually drives generation. See
// frontend/src/api/qualityProfiles.ts for the hardcoded fallback used only
// if that request fails (labels mirrored from the yml, kept in a comment
// there).
export interface QualityProfileLevel {
  level: string // "1".."5"
  label: string
}

export interface QualityProfilesResponse {
  levels: QualityProfileLevel[]
  default_level: string
}

// ---------- Meta / how it works ----------

export interface KbClaim {
  claim: string
  source: string
  url: string
  assumption?: boolean
}

export interface HowItWorks {
  flow_md: string
  prompts: Record<string, string>
  platform_specs_yaml: string
  quality_rules_yaml: string
  brand_yaml: string
  kb_claims: KbClaim[]
}

// ---------- Audit ----------

export interface AuditEntry {
  ts: string
  event: string
  [key: string]: unknown
}

// ---------- Upload ----------

export interface UploadOnePagerResponse {
  text: string
}

// ---------- Errors ----------

/** Typed error for non-2xx responses. `payload` carries the parsed JSON body
 * (e.g. `{missing: [...]}` on a 409 export conflict) when available. */
export class ApiError extends Error {
  status: number
  payload?: unknown

  constructor(message: string, status: number, payload?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.payload = payload
  }
}

export interface ExportConflictPayload {
  missing: string[]
}

// ---------- The client surface every adapter implements ----------

export interface Api {
  health(): Promise<{ ok: boolean }>
  listRuns(): Promise<RunListItem[]>
  getRun(runId: string): Promise<Run>
  generate(req: GenerateRequest): Promise<GenerateResponse>
  getProgress(runId: string): Promise<ProgressResponse>
  submitReview(runId: string, req: ReviewRequest): Promise<ReviewResponse>
  approveAsset(runId: string, assetType: AssetType): Promise<Run>
  exportRun(runId: string): Promise<ExportResponse>
  getAudit(runId: string): Promise<AuditEntry[]>
  getHowItWorks(): Promise<HowItWorks>
  uploadOnePager(file: File, opts: { live: boolean }): Promise<UploadOnePagerResponse>
  getQualityProfiles(): Promise<QualityProfilesResponse>
}
