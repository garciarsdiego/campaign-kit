# Run format — the contract between surfaces

A "run" is one folder under `runs/<YYYYMMDD-HHMMSS>/`, produced by
`python -m src.pipeline` (CLI / agent pack) or by the **Run pipeline** button in
`app.py`. Both surfaces read and write the exact same files, so a run created
by one opens normally in the other.

```
runs/20260723-183525/
  run.json          # the whole run — single source of truth
  audit.jsonl       # append-only event log
  assets/*.md       # human-readable rendering of each asset
  adhoc_kb.json     # OUT-OF-BASE runs only: the ad-hoc knowledge base
  export/           # written on export: kit.md, kit.json, *.csv
```

## run.json

| Field | Type | Meaning |
|---|---|---|
| `run_id` | str | Folder name, `YYYYMMDD-HHMMSS`. |
| `mode` | `"live"` \| `"fixtures"` | Whether Context.dev was scraped live. LLM calls are always real. |
| `out_of_base` | bool | `true` when the target URL is not on `academy.nebius.com`. |
| `source_url` | str | The page the run was pointed at. |
| `short_brief` | str | Optional operator context injected into the brief stage (may be empty). |
| `started` / `duration_s` | str / float | UTC ISO timestamp and total wall time. |
| `brief` | CampaignBrief | offer, product_context, audience, master_pain, promise, proofs[], prohibited_notes[]. |
| `strategy` | Strategy | angles[3], cadence[3], channel_notes. |
| `assets` | AssetRecord[] | The four assets, in order: google_rsa, linkedin, nurture_email, lp_hero. |
| `usage` | object | `events[]` (one per LLM call: stage, asset, model, usage tokens, duration_s) and `totals` (input/output/total tokens + `cost_usd_estimate`). |
| `timings` | object | Seconds per stage/asset. |
| `profile` | object | The quality/speed dial actually applied: `{level, label}` — `level` is `"1"`..`"5"`, `label` one of `Turbo`/`Fast`/`Balanced`/`Quality`/`Max` (`config/models.yml` → `quality_speed_profiles`). Set by `src/pipeline.py` from `llm.resolve_profile()`; unaffected by (and never overrides) the `critic`/`kb_build` stages. |

Runs created before `out_of_base` / `source_url` / `short_brief` / `profile` existed simply lack those keys — absence reads as `false` / empty / no-dial-applied (equivalent to the default profile, "4"/Quality).

## AssetRecord

| Field | Type | Meaning |
|---|---|---|
| `id` / `type` | str | One of `google_rsa`, `linkedin`, `nurture_email`, `lp_hero`. |
| `content` | dict | The asset payload in its schema (see `src/schemas.py`). Always normalized (straight quotes, ASCII dashes). |
| `status` | str | See states below. |
| `issues` | ValidationIssue[] | `{level: error|warn, rule, message, location}` from the deterministic validator. |
| `versions` | AssetVersion[] | Full history: `{version, author, timestamp, content}`. `content` at the top level always equals the newest version's content. |
| `feedback` | FeedbackEntry[] | Human "request changes" texts: `{timestamp, author, text}`. |

### Asset states

| Status | Meaning | Set by |
|---|---|---|
| `ready_for_review` | Validator errors = 0 (warns allowed). | pipeline / regeneration |
| `needs_human_edit` | Errors remained after `max_regenerations_per_asset` attempts. | pipeline / regeneration |
| `approved` | A human approved it in the review UI. | app.py |

Export unlocks only when every asset is `approved`.

### Version authors

`agent` (first generation) · `agent-regenerate` (validator-violation loop or
human "request changes") · `human-edit` (direct edit in the UI).

## audit.jsonl

Append-only, one JSON object per line, every line has `ts` (UTC ISO) and
`event`. Events written today:

- `stage_completed` — `{stage}` for brief / strategy
- `adhoc_kb_built` — out-of-base only: `{url, claims, note}`
- `generated` — `{asset, usage}`
- `validated` — `{asset, errors, warns}`
- `regenerated` — `{asset, attempt|trigger, remaining_errors, usage}`;
  `trigger: "human_feedback"` carries the feedback text
- `run_completed` — `{duration_s, totals}`
- `approved` / `human_edit` — review actions from app.py

## Out-of-base runs

When `out_of_base` is true: `adhoc_kb.json` sits next to `run.json` and is the
ONLY evidence source for that run — every claim carries `assumption: true` and
`source: "provided page only"`. The validator CLI and the app both pick it up
automatically; brand.yml claims are never mixed in, and the curated Nebius KB
(`kb/company_kb.json`) is never overwritten.

## Validating and exporting from outside the app

```
python -m src.validate --file runs/<ts>/run.json   # exit 1 if any error
python -m src.export   --run  runs/<ts>            # writes runs/<ts>/export/
```
