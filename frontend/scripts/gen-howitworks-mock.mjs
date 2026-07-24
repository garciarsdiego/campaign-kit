// Dev-time generator: embeds verbatim, READ-ONLY copies of prompts/*.md and
// config/*.yml into a TS module so the mock adapter can serve realistic
// "How it works" content in the browser (which cannot read the filesystem).
// Run manually with `node scripts/gen-howitworks-mock.mjs` after any of the
// source files change. Never edits the source files themselves.
import { readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const here = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(here, '..', '..') // campaign-agent/

const PROMPT_ORDER = [
  'brief.md',
  'strategy.md',
  'google_rsa.md',
  'linkedin.md',
  'nurture_email.md',
  'lp_hero.md',
  'regenerate.md',
]

function read(relPath) {
  return readFileSync(path.join(ROOT, relPath), 'utf-8')
}

function tsString(value) {
  return JSON.stringify(value)
}

const prompts = {}
for (const name of PROMPT_ORDER) {
  prompts[name] = read(path.join('prompts', name))
}

const platformSpecs = read(path.join('config', 'platform_specs.yml'))
const qualityRules = read(path.join('config', 'quality_rules.yml'))
const brandYaml = read(path.join('config', 'brand.yml'))

const flowMd = `1. **Input** — target page URL (+ optional short brief / one-pager). A non-Nebius domain switches the run to out-of-base mode.
2. **Knowledge** — base runs read the curated \`kb/company_kb.json\`; out-of-base runs build \`adhoc_kb.json\` from the provided page only, every claim marked as an assumption.
3. **Brief** — \`prompts/brief.md\` grounds offer, audience, master pain and proofs in the knowledge base.
4. **Strategy** — \`prompts/strategy.md\` sets three angles, the nurture cadence and channel notes.
5. **Generate** — the four assets (Google RSA, LinkedIn, nurture email, LP hero) from their prompts, honoring the schemas in \`src/schemas.py\`.
6. **Validate** — deterministic code (\`src/validate.py\`) enforces \`config/platform_specs.yml\`, \`config/quality_rules.yml\` and the evidence allowlist in \`config/brand.yml\`; errors trigger \`prompts/regenerate.md\` (max 2 attempts, then \`needs_human_edit\`).
7. **Review** — a human approves, requests changes or edits on this page; every decision is appended to the run's \`audit.jsonl\`.
8. **Export** — once every asset is approved: kit.md, kit.json and the Google Ads / LinkedIn CSVs, UTM taxonomy applied to every final URL.

Canonical definition of the agent — shared by the Claude Code skill, AGENTS.md CLIs and this pipeline: see \`agent/PLAYBOOK.md\` at the repo root.`

let out = `// GENERATED FILE — do not edit by hand.
// Produced by scripts/gen-howitworks-mock.mjs from the repo's own prompts/
// and config/ (both read-only). Regenerate after those files change.

export const PROMPT_ORDER = ${tsString(PROMPT_ORDER)} as const

export const MOCK_PROMPTS: Record<string, string> = {
`
for (const name of PROMPT_ORDER) {
  out += `  ${tsString(name)}: ${tsString(prompts[name])},\n`
}
out += `}

export const MOCK_PLATFORM_SPECS_YAML = ${tsString(platformSpecs)}

export const MOCK_QUALITY_RULES_YAML = ${tsString(qualityRules)}

export const MOCK_BRAND_YAML = ${tsString(brandYaml)}

export const MOCK_FLOW_MD = ${tsString(flowMd)}
`

writeFileSync(path.join(here, '..', 'src', 'api', 'mockData', 'howItWorks.generated.ts'), out)
console.log('wrote src/api/mockData/howItWorks.generated.ts')
