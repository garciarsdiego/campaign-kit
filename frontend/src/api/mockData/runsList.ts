// Mock "previous runs" list. run_ids are copied verbatim from the actual
// folders under runs/ on disk (read-only) so the timestamps are real; the
// domain/out_of_base fields are varied here only to give the "Open previous
// run" list something realistic to look at (two entries simulate an
// out-of-base run, matching what the badge/label look like in the wild).
import { parseRunId, formatRunLabel } from '../../lib/format'
import type { RunListItem } from '../types'

interface RunSeed {
  run_id: string
  source_url: string
  out_of_base: boolean
}

const RUN_SEEDS: RunSeed[] = [
  { run_id: '20260723-201513', source_url: 'https://globex-systems.com/platform', out_of_base: true },
  { run_id: '20260723-201139', source_url: 'https://academy.nebius.com/business', out_of_base: false },
  { run_id: '20260723-200225', source_url: 'https://academy.nebius.com/business', out_of_base: false },
  { run_id: '20260723-194235', source_url: 'https://academy.nebius.com/business/evolve', out_of_base: false },
  { run_id: '20260723-193552', source_url: 'https://acme-robotics.io/enterprise', out_of_base: true },
  { run_id: '20260723-184129', source_url: 'https://academy.nebius.com/business', out_of_base: false },
  { run_id: '20260723-184111', source_url: 'https://academy.nebius.com/business', out_of_base: false },
  { run_id: '20260723-183525', source_url: 'https://academy.nebius.com/business', out_of_base: false },
]

export const MOCK_RUNS_LIST: RunListItem[] = RUN_SEEDS.map((seed) => {
  const date = parseRunId(seed.run_id)
  return {
    run_id: seed.run_id,
    label: formatRunLabel(seed.run_id, seed.source_url, seed.out_of_base),
    out_of_base: seed.out_of_base,
    created_iso: (date ?? new Date()).toISOString(),
  }
})

export const RUN_SOURCE_BY_ID: Record<string, RunSeed> = Object.fromEntries(
  RUN_SEEDS.map((s) => [s.run_id, s]),
)
