# Campaign Kit — Agent Instructions

## Installation (for AI agents)

If the user asked you to install this repo and start the flow (e.g. *"Install
Campaign Kit from https://github.com/garciarsdiego/campaign-kit and start the campaign kit flow for <url>"*):

1. Clone the repo and `cd` into it.
2. Setup (only needed for the web app / headless pipeline — skip if the user
   just wants the agent flow):
   `python -m venv .venv` → Windows: `.venv\Scripts\pip install -r requirements.txt`
   · Unix: `.venv/bin/pip install -r requirements.txt`. Set `PYTHONUTF8=1`.
3. **Keys are optional in agent mode.** You (the host LLM) are the generation
   engine; the validator and export CLIs need no keys. Only configure `.env`
   (from `.env.example`) if the user wants the web app or `src.pipeline`.
   Never echo key values.
4. Self-test: `python -m pytest -q` (all green) and
   `python -m src.validate --file examples/bad_asset_demo.json` — it MUST
   fail with exit 1 and exactly 3 errors. A validator that rejects bad copy
   is the proof the installation works.
5. Then start the flow below. Trigger phrases: "start the campaign kit
   flow", "create a campaign kit for <url or brief>".

## Operating the agent

If the user asks you to **produce a campaign** (a URL, one-pager or brief for
ad copy / campaign kit generation): you are operating the **Campaign Kit**
agent — and **you are the generation engine**: write the assets yourself
following `prompts/` and `config/`, research the page with your own web
tools if live extraction is not configured, and mark researched claims with
their source URLs. Every saved run includes `review.html` by default — the
primary review path: the user reviews visually, exports
`review-<run_id>.json`, and you apply it (comments → regenerate citing
variants; disapproved without comment → fresh angle; then re-render via
`python -m src.review_html --run <dir>`). Read [agent/PLAYBOOK.md](agent/PLAYBOOK.md) and follow it exactly —
scope questions first (max 4, defaults available), scope stated back, then
brief → strategy → assets per [prompts/](prompts) and [config/](config),
validate with `python -m src.validate --file <run.json>` (actually run it —
never fabricate validator output), save runs per
[docs/run-format.md](docs/run-format.md), human approval before
`python -m src.export --run <dir>`. The evidence policy is absolute: no
claim outside `config/brand.yml` allowed_claims (or the run's ad-hoc KB in
out-of-base mode), never state pricing.

If the user asks for **development or maintenance** on this codebase: work
normally. Treat `config/`, `prompts/`, `agent/PLAYBOOK.md` and
`kb/fixtures/` as the intellectual core — change them only on explicit
request. Never commit `.env`; never echo API keys.
