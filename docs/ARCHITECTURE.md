# Architecture

Campaign Kit turns one product page into a validated B2B mini-campaign
(Google RSAs, LinkedIn ads, nurture email, LP hero). One rule shapes the whole
design: **the model does judgment, code does everything that must never depend
on a model** — character counts, banned phrases, evidence checks, export
formats, approval gates.

## The flow

```mermaid
flowchart TD
    IN["Input: product page URL<br/>+ optional short brief"] --> SCOPE{"Scope<br/>domain = academy.nebius.com?"}
    SCOPE -- "yes (base mode)" --> KB["Curated KB<br/>kb/company_kb.json + config/brand.yml"]
    SCOPE -- "no (out-of-base)" --> ADHOC["Ad-hoc KB from that page only<br/>every claim assumption=true"]
    KB --> BRIEF["Brief<br/>prompts/brief.md → CampaignBrief"]
    ADHOC --> BRIEF
    BRIEF --> STRAT["Strategy<br/>prompts/strategy.md → 3 angles + 3-touch cadence"]
    STRAT --> GEN
    subgraph GEN["4 generators, parallel (ThreadPoolExecutor)"]
        RSA["google_rsa"]
        LI["linkedin"]
        EM["nurture_email"]
        LP["lp_hero"]
    end
    GEN --> VAL{"Deterministic validator<br/>src/validate.py — zero LLM"}
    VAL -- "errors or warns" --> REGEN["Regenerate with violations in context<br/>prompts/regenerate.md, max 2/asset"]
    REGEN --> VAL
    VAL -- "0 errors and 0 warns" --> CRITIC{"LLM quality critic<br/>prompts/critic.md — config/models.yml stage 'critic'"}
    VAL -- "attempts exhausted" --> REVIEW["Human review — key-less review.html<br/>or web app (src/api.py + frontend/) or chat<br/>approve · request changes · edit"]
    CRITIC -- "pass" --> REVIEW
    CRITIC -- "revise (1 bounded fix)" --> REGEN
    REVIEW -- "all 4 approved" --> EXPORT["Export — src/export.py<br/>kit.md · kit.json · google_ads_editor.csv · linkedin_ads.csv (UTM-tagged)"]
    EXPORT --> SEAM["Webhook seam — src/webhook_stub.py<br/>POST /lead · Track A inbound engine attaches here"]
```

Every run lands in `runs/<YYYYMMDD-HHMMSS>/` as `run.json` + `audit.jsonl` +
`assets/*.md` + a key-less `review.html` (real mockups dressed in that run's
own brand) (format: [docs/run-format.md](run-format.md)). Regeneration is
bounded: after `max_regenerations_per_asset: 2` (config/models.yml) the asset
is flagged `needs_human_edit` instead of looping. Only a deterministically
clean asset reaches the critic; a `revise` verdict gets exactly one fix
attempt (`limits.critic_fix_attempts`) before it too escalates to
`needs_human_edit`, with the critic's notes attached as `level: critic`
issues. Export stays locked until a human approves all four assets.

Three layers gate every asset before export: the validator (code, always),
the critic (LLM, only once the validator is clean), and the human (always
last). A **quality×speed dial** (`config/models.yml`
`quality_speed_profiles`, 5 profiles selectable 1–5 on the web slider or
`--profile` CLI flag) swaps models/effort on the `brief`, `strategy`,
`generate` and `regenerate` stages only — it never downgrades the validator
or the critic, so trust does not scale down with speed.

## Where everything lives

| Path | What it is | How to edit |
|---|---|---|
| `prompts/` | One .md per LLM stage: brief, strategy, the 4 assets, regenerate, critic | Edit the markdown. Read from disk at call time — next run picks it up, no code change. |
| `config/brand.yml` | Voice, offer, `allowed_claims` (the evidence allowlist), prohibited terms | Edit YAML. Every number in copy must exist here or the validator errors. |
| `config/platform_specs.yml` | Char limits, counts per asset, UTM taxonomy | Edit YAML. Validator and export read it at call time. |
| `config/quality_rules.yml` | AI-slop blocklist, vague-claim triggers, sensationalism patterns | Edit YAML. Applied to every string of every asset. |
| `config/models.yml` | Model/effort per stage, regeneration/timeout limits, and the 5 `quality_speed_profiles` (the dial) | Edit YAML. `src/llm.py` reads it per call; profiles never touch the critic or kb_build stages. |
| `kb/` | `company_kb.json` (curated claims), `brand_palette.json`, `fixtures/` (cached Context.dev scrapes) | Never hand-edit. Rebuild with `python -m src.ingest [--live]`. |
| `src/review_html.py` | Renders each run's key-less `review.html` — real Google/LinkedIn/email/LP mockups dressed in that run's own resolved brand, with per-variant comment export | Edit the module; regenerate a run's page with `python -m src.review_html --run runs/<ts>`. |
| `src/` | The deterministic core: pipeline, ingest, generate, validate, export, llm, contextdev, schemas, webhook_stub | Normal code edits; `tests/test_validate.py` covers the validator. |
| `src/api.py` | FastAPI backend: run pipeline in a background thread, review/approve/export JSON API, serves `frontend/dist` at `/` in production | Edit `src/api.py`; run with `run_app.bat` (`uvicorn src.api:app --port 8000`). |
| `frontend/` | React review UI (Vite + TypeScript): run pipeline, review, approve, export, talks to `src/api.py` over `/api/*` | Edit under `frontend/src`; `npm run build` writes `frontend/dist`, which `src/api.py` serves. |
| `agent/PLAYBOOK.md` | Canonical agent behavior for chat surfaces | Edit the markdown — skills and AGENTS.md/GEMINI.md point at it, so change it once. |
| `.claude/skills/campaign-kit/` | Claude Code skill entry point (thin wrapper over the PLAYBOOK) | Edit `SKILL.md` only for trigger/description; behavior lives in the PLAYBOOK. |
| `docs/run-format.md` | The run contract between surfaces | Update it whenever `run.json`'s shape changes — it is the interface. |

## Two surfaces, one run format

There are two ways to produce a campaign, and they meet in the same folder:

- **Pipeline** — `python -m src.pipeline [--live] [--url ...]`, or
  `POST /api/generate` in the FastAPI backend (`src/api.py`), which the React
  frontend calls when you click **Generate** in the web app
  (`run_app.bat` → `http://localhost:8000`). Deterministic Python
  orchestration: fixed stage order, parallel asset generation, validator loop
  in code.
- **Agent pack** — `agent/PLAYBOOK.md` driven from a chat surface
  (Claude Code skill `campaign-kit`, `AGENTS.md`, `GEMINI.md`). The model
  orchestrates, but it uses the same `prompts/*.md`, the same schemas, and
  calls the same code for everything deterministic:
  `python -m src.validate --file runs/<ts>/run.json` and
  `python -m src.export --run runs/<ts>`.

[docs/run-format.md](run-format.md) is the contract: both surfaces write
`runs/<ts>/run.json` + `audit.jsonl` in the exact same shape, so a run created
by the agent pack opens in the web app and vice versa. The web app is
therefore the single approval gate no matter where a run was generated.

## Out-of-base mode

Point the pipeline at any URL off `academy.nebius.com` and it switches modes
(`src/pipeline.py` detects this from the domain):

- An **ad-hoc KB** is built from that single page (`ingest.build_adhoc_kb`),
  saved as `adhoc_kb.json` next to `run.json`. Every claim is stamped
  `assumption: true`, `source: "provided page only"`.
- The Nebius brand voice is replaced by a **neutral voice**
  (`generate.NEUTRAL_VOICE`), and an addendum is appended to every prompt at
  runtime telling the model to ignore Nebius-specific instructions and use
  only the provided KB. The prompt files themselves are never touched.
- The **validator swaps its evidence source**: numbers are checked against the
  ad-hoc claims instead of `brand.yml:allowed_claims` — same mechanics,
  different allowlist. The CLI and the app detect `out_of_base` in `run.json`
  and pick up `adhoc_kb.json` automatically.
- The curated Nebius KB is never overwritten, and brand.yml claims never leak
  into the run.

Out-of-base requires a live scrape (there is no fixture for arbitrary URLs);
without it, the run stops with a clear error instead of inventing content.

## What is deliberately mocked

- **Webhook stub = SEAM.** `src/webhook_stub.py` receives `POST /lead` and
  appends to `runs/leads.jsonl` — nothing more. This is the intentional
  boundary where a Track A inbound engine (enrichment, qualification, routing
  on the lead's own assessment answers) would attach. Everything upstream of
  it is real.
- **Brand voice = assumption.** `config/brand.yml` voice and the color palette
  were inferred from the public site (Context.dev brand retrieval), not
  approved by a client. Treated as a labeled assumption, not ground truth.
- **Cost figures = estimates.** `src/llm.py` prices tokens at published gpt-5
  rates as a proxy; every total is labeled `cost_usd_estimate`.

Not mocked: **LLM calls are always real.** `mode: "fixtures"` refers only to
Context.dev scraping (cached pages under `kb/fixtures/`); brief, strategy and
all asset generation hit the live API in every run.
