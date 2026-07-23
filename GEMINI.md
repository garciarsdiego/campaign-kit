# Campaign Kit — Gemini CLI Instructions

This repo is an agent pack. To produce a campaign from a URL, one-pager or
brief, follow [agent/PLAYBOOK.md](agent/PLAYBOOK.md) exactly: scope
questions (max 4) → scope stated back → brief → strategy → assets per
[prompts/](prompts) and [config/](config) → run
`python -m src.validate --file <run.json>` and fix errors (max 2
regenerations) → save per [docs/run-format.md](docs/run-format.md) → human
approval → `python -m src.export --run <dir>`. Claims outside
`config/brand.yml` allowed_claims do not exist; never state pricing; never
fabricate validator output. For maintenance tasks, work normally and treat
`config/`, `prompts/` and `agent/PLAYBOOK.md` as the intellectual core.
