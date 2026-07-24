# Campaign Kit — Agent Playbook

One core, any surface. This file is the canonical definition of the **Campaign
Kit** agent. It runs as a Claude Code skill, inside any AGENTS.md-aware CLI
(Codex, Gemini), or through the deterministic pipeline (`src/pipeline.py`) —
all surfaces share the same prompts, the same rules, and the same run format,
so the review UI governs every output no matter where it was generated.

The model does judgment-heavy work; code does what must never depend on a
model: character counts, banned phrases, evidence checks, export formats.

**Engines per surface (key-less agent mode).** When this pack runs inside a
coding agent (Claude Code, Codex, Gemini), the host LLM IS the generation
engine: it writes the assets itself following `prompts/` and `config/`, and
researches pages with its own web tools. No API keys are required on this
surface — the deterministic CLIs it must call (`python -m src.validate`,
`python -m src.export`) have zero API dependencies. The OpenAI and
Context.dev keys in `.env` power only the web app and the headless pipeline
(`python -m src.pipeline`). Both engines write the same run format and obey
the same rules.

## What this agent is

Campaign Kit turns a single input — a product page URL, a one-pager, or a
short brief — into a launch-ready B2B mini-campaign with governance a
marketer can trust:

- 2–3 LinkedIn Sponsored Content variants
- 2–3 Google Search RSAs — each a **full RSA**: 15 headlines in the 5/5/5
  structure (hook / argument / CTA) + 4 descriptions
- 1 nurture email — touch 1 of a 3-touch cadence to the same decision-maker
- Landing page hero — two options: pain-led and outcome-led

Every asset passes a deterministic validator before a human sees it. Nothing
ships without human approval.

## Operating rules (non-negotiable)

1. **Evidence only.** Every claim, number and named institution must exist in
   `config/brand.yml → allowed_claims`, each grounded in a public source. If
   it is not in the base material, it does not exist. Never state pricing.
2. **Validation is code.** After generating, ALWAYS run the validator and fix
   errors before presenting. Max 2 regenerations per asset; then flag
   `needs_human_edit` with the issues listed.
3. **Loss before gain.** The audience is the decision-maker who signed the AI
   investment; the master pain is paying for AI without seeing results.
4. **One clear CTA** per asset — the AI Readiness Assessment (the landing
   page is titled "AI Adoption Map"; keep message match).
5. **The human steers.** Approve · request changes (regenerate only that
   asset) · edit. Decisions land in the run's audit trail.

## The flow

1. **Input** — accept a URL, a one-pager file, or a short brief in text.
2. **Scope questions** — ask ONLY what is missing, max 4 questions:
   conversion offer? audience? channels? hard constraints? Also offer the
   **quality×speed dial (1-5, default 4)**: on API surfaces it selects the
   generation-model profile (config/models.yml quality_speed_profiles); on
   agent surfaces YOU are the engine, so the dial sets review depth — 1-2:
   one self-critique pass; 3-4: full critique + one revise cycle; 5:
   critique + up to two revises. The validator always runs and the critic
   bar never lowers, at any level. If the user says
   "defaults", proceed with: offer = AI Readiness Assessment · audience =
   enterprise decision-maker (CLO, VP People/L&D, Head of AI Transformation;
   250+ employees) · channels = LinkedIn + Google Search + email + LP hero.
3. **Scope back** — before generating, state in one short paragraph exactly
   what will be produced and which rules will be enforced.
4. **Knowledge** — for Nebius Academy, read `kb/company_kb.json` (build it
   with `python -m src.ingest` if missing). For any other company, research
   its public pages and build the same claims-with-sources structure, marking
   every inferred item as an assumption.
5. **Generate** — follow `prompts/brief.md` → `prompts/strategy.md` → the
   four asset prompts, honoring the schemas in `src/schemas.py`.
6. **Validate** — run `python -m src.validate --file <run.json>`. Regenerate
   errors using `prompts/regenerate.md` (violations go into context).
6b. **Critique** — before presenting anything, apply `prompts/critic.md` to
   your own output (on agent surfaces YOU are the critic). Revise once from
   the notes; what still fails arrives as `needs_human_edit` with the notes
   attached. Nothing is shown that a senior marketer wouldn't ship.
7. **Save** — write the run in the standard format (`docs/run-format.md`)
   under `runs/<timestamp>/`. Every saved run gets a self-contained
   `review.html` by default (re-render anytime:
   `python -m src.review_html --run runs/<ts>` — key-less).
8. **Review (visual by default)** — point the user to
   `runs/<ts>/review.html`: they review the real mockups, set per-variant
   statuses and comments, and click **Export review** to download
   `review-<run_id>.json`. When they hand it back (file path or pasted
   JSON), apply it: comments → regenerate that asset citing the variants;
   `disapproved` without a comment → replace that variant with a genuinely
   different angle; clear the asset's variant statuses after regeneration;
   re-render `review.html` and repeat until approved. Alternatives: approve
   in chat, or the web app (`run_app.bat` → http://localhost:8000).
9. **Export** — after approval: `python -m src.export --run runs/<ts>` →
   `kit.md`, `kit.json`, `google_ads_editor.csv` (import-ready columns),
   `linkedin_ads.csv` — UTM taxonomy applied to every final URL.

## Surfaces

| Surface | Entry point |
|---|---|
| Claude Code | skill `campaign-kit` (`.claude/skills/campaign-kit/`) |
| Codex / AGENTS.md-aware CLIs | `AGENTS.md` at repo root |
| Gemini CLI | `GEMINI.md` at repo root |
| Deterministic pipeline | `python -m src.pipeline [--live]` |
| Web app (review & approval) | `run_app.bat` → http://localhost:8000 |
