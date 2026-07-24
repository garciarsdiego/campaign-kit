# Campaign Kit

An agent that turns a product page into a validated, launch-ready B2B
campaign kit — with guardrails a marketer can actually trust in production.

Built as the Track B take-home for Nebius Academy. Input: a product page URL,
a one-pager, or a short brief. Output: a coordinated mini-campaign —
**2–3 LinkedIn ad variants · 2–3 Google Search RSAs · 1 nurture email ·
a landing-page hero (A/B)** — generated, validated, critic-reviewed,
human-approved, and exported in platform-ready formats.

## Why trust it

Three layers of confidence stand between generation and export — most
"AI copy generators" skip straight to the third:

1. **Evidence only.** Every claim, number and name in generated copy must
   exist in [config/brand.yml](config/brand.yml) `allowed_claims` — each one
   a literal quote from the public site with its source URL. If the price
   isn't public, the copy doesn't state a price. If a product page says
   "Coming soon", the copy can't sell it as available today.
2. **Validation is code, not vibes.** A deterministic validator
   ([src/validate.py](src/validate.py)) counts characters, blocks AI-slop
   phrases, rejects unsourced numbers, and enforces platform rules (RSA
   30/90, LinkedIn truncation tiers, single CTA). LLMs don't count — code
   does. Failed assets regenerate automatically with the violations in
   context (max 2 attempts, then they're flagged for human editing).
3. **An LLM critic reviews what code can't check.** Only once an asset is
   deterministically clean does a second-pass quality critic
   (`prompts/critic.md`) read it for the things character counts can't
   catch — tone, persuasiveness, coherence with the strategy. `pass` ships
   as-is; `revise` gets exactly one regeneration with the critic's notes,
   then re-validates and re-critiques before ever reaching a human.
4. **A human steers.** Nothing exports without approval. Every run renders
   a key-less `review.html` with real ad/email/LP mockups dressed in that
   run's own brand; the reviewer can approve · request changes (regenerates
   only that asset) · edit inline, optionally leaving a comment per variant
   — every decision logged to an append-only audit trail.

A **quality×speed dial** (5 profiles, "Faster ↔ Smarter" on the web slider,
`--profile 1-5` on the CLI) trades model strength for generation time —
`config/models.yml` benchmarks run ~68s/kit on the fastest profile to ~195s
on the highest-quality one, $0.10–0.26 of inference. The dial only ever
touches the generation stages: the validator and the critic never downgrade.

## Quickstart

Double-click `run_app.bat` (after a one-time setup below) — it starts the
FastAPI backend and opens `http://localhost:8000` for you. Or, the same thing
as 3 commands:

```bash
python -m venv .venv && .venv\Scripts\pip install -r requirements.txt && copy .env.example .env
cd frontend && npm install && npm run build && cd ..
run_app.bat
```

(Add your OpenAI + Context.dev keys to `.env` before the last step —
`run_app.bat` refuses to start without it.)

Or run headless: `.venv\Scripts\python -m src.pipeline` (add `--live` to
scrape fresh instead of using cached fixtures; add `--url <any page>` for
out-of-base mode). A complete run is included in
[examples/sample-run](examples/sample-run) so you can inspect real output
without spending a token.

## One agent, many surfaces

The agent is not the code — it is the versioned knowledge in this repo:
prompts, specs, brand rules, and a playbook. Surfaces are interchangeable:

| Surface | Entry point |
|---|---|
| Claude Code | skill `campaign-kit` ([.claude/skills/campaign-kit](.claude/skills/campaign-kit/SKILL.md)) |
| Codex & AGENTS.md-aware CLIs | [AGENTS.md](AGENTS.md) |
| Gemini CLI | [GEMINI.md](GEMINI.md) |
| Deterministic pipeline | `python -m src.pipeline` |
| Web app — review & approval | `run_app.bat` → http://localhost:8000 |

Every surface writes the same run format
([docs/run-format.md](docs/run-format.md)), so the review UI governs any
output regardless of where it was generated. Full flow and file map:
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · canonical behavior:
[agent/PLAYBOOK.md](agent/PLAYBOOK.md) · step-by-step walkthrough with real
commands, example dialogue and troubleshooting per tool:
[docs/USING-THE-AGENT.md](docs/USING-THE-AGENT.md).

## Where the thinking lives

| Artifact | What it encodes | How to edit |
|---|---|---|
| [prompts/](prompts) | Messaging strategy: loss-aversion framing, the 5/5/5 RSA structure, channel voice | Any text editor — plain markdown |
| [config/platform_specs.yml](config/platform_specs.yml) | Hard platform limits + soft truncation tiers + UTM taxonomy | YAML |
| [config/quality_rules.yml](config/quality_rules.yml) | AI-slop blocklist, vague-claim rules, sensationalism bans, evidence policy | YAML |
| [config/brand.yml](config/brand.yml) | Voice, allowed claims (with sources), prohibitions, offer, persona | YAML |
| [config/models.yml](config/models.yml) | Model/effort per stage, the 5 quality×speed profiles, regeneration and critic limits | YAML |
| [kb/company_kb.json](kb/company_kb.json) | The knowledge base: claims extracted from public pages, each with source URL | Regenerate via `python -m src.ingest` |

## Out-of-base inputs

Any URL outside the knowledge base still works — deliberately, with extra
steps made visible: the pipeline builds an ad-hoc knowledge base from the
provided page, marks **every** claim as an assumption, validates numbers
against that ad-hoc base only, and the UI banners the run as out-of-base.
Cold starts are a trust feature, not an edge case.

## Marked seams & assumptions

- **Seam (mocked by design):** [src/webhook_stub.py](src/webhook_stub.py) —
  where the inbound engine would pick up the captured lead (enrichment,
  qualification, routing — using the lead's own assessment answers).
- **Assumption:** brand voice is inferred from the public site; no internal
  guideline was available. Stated in `config/brand.yml`.
- **Tradeoff:** no live push to ad platforms — the export produces a Google
  Ads Editor-ready CSV (exact import columns) and a LinkedIn-ready CSV, with
  UTM taxonomy applied. The production version would add platform APIs,
  queues, and idempotency.

## How this was built

This repo was built AI-native, the same pattern it implements: I directed
agents (Claude Code, multi-agent orchestration, voice dictation for the
strategy interviews, Context.dev for grounded extraction) working from specs
I wrote — the prompts, platform rules, brand guardrails and approval flow
above. My focused time went where judgment lives: scope, messaging strategy,
claim curation, copy review, and QA. That is also how I would operate this
role: build the system, keep the human on the wheel.
