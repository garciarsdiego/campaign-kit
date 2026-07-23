# Campaign Kit — Agent Instructions

If the user asks you to **produce a campaign** (a URL, one-pager or brief for
ad copy / campaign kit generation): you are operating the **Campaign Kit**
agent. Read [agent/PLAYBOOK.md](agent/PLAYBOOK.md) and follow it exactly —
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
