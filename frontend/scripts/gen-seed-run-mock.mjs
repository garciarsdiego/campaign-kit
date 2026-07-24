// Dev-time generator: embeds a verbatim, READ-ONLY copy of
// runs/20260723-221541/run.json and its audit.jsonl as the mock adapter's
// seed run — realistic content for VITE_MOCK=1 without ever touching runs/.
// This is the current reference run (see examples/sample-run/): fixtures
// mode, base Nebius URL, all 4 assets ready_for_review with zero issues.
import { readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const here = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(here, '..', '..')
const RUN_DIR = path.join(ROOT, 'runs', '20260723-221541')

const runJson = readFileSync(path.join(RUN_DIR, 'run.json'), 'utf-8')
const auditLines = readFileSync(path.join(RUN_DIR, 'audit.jsonl'), 'utf-8')
  .split('\n')
  .filter((l) => l.trim())
  .map((l) => JSON.parse(l))

const out = `// GENERATED FILE — do not edit by hand.
// Produced by scripts/gen-seed-run-mock.mjs from runs/20260723-221541/
// (read-only source). Regenerate if that fixture run changes.
import type { Run, AuditEntry } from '../types'

export const SEED_RUN: Run = ${JSON.stringify(JSON.parse(runJson), null, 2)}

export const SEED_AUDIT: AuditEntry[] = ${JSON.stringify(auditLines, null, 2)}
`

writeFileSync(path.join(here, '..', 'src', 'api', 'mockData', 'seedRun.generated.ts'), out)
console.log('wrote src/api/mockData/seedRun.generated.ts')
