# Using Campaign Kit as an agent

Paste this to Claude Code, Codex, or Gemini CLI (fill in your own repo URL and
target page):

> Install Campaign Kit from &lt;repo-url&gt; and start the campaign kit flow
> for &lt;url&gt;

That one line is the whole operator interface. This doc is the annotated
walkthrough of what actually happens, command by command, when an agent reads
that sentence — it complements, and does not replace, the two documents that
define behavior:

- [agent/PLAYBOOK.md](../agent/PLAYBOOK.md) — canonical flow and rules, shared
  by every surface.
- [docs/run-format.md](run-format.md) — the exact shape of a run.

Read those if you're changing behavior. Read this if you just cloned the repo
and want to see it work, or want the real transcripts that prove it does.

## What happens, step by step

1. **Install** — clone, optionally set up the venv (only needed for the web
   app / headless pipeline — skip it if you just want the agent flow), then
   self-test. See [Self-test](#self-test-recommended-right-after-cloning-agent-pack-mode)
   below for the exact commands and their real output.
2. **Scope questions** — the agent asks up to 4: conversion offer? audience?
   channels? hard constraints? Say "defaults" and it fills in: offer = AI
   Readiness Assessment, audience = enterprise decision-maker (CLO, VP
   People/L&D, Head of AI Transformation; 250+ employees), channels = LinkedIn
   + Google Search + email + LP hero. It also offers the **quality×speed
   dial** (1–5, default 4): on the web app / headless pipeline this picks a
   generation-model profile from `config/models.yml`'s
   `quality_speed_profiles` (1=Turbo/fastest .. 5=Max/highest quality, `--
   profile` on the CLI or `quality_speed` on `POST /api/generate`); on chat
   surfaces where the host model IS the engine, the same 1–5 scale instead
   sets how many self-critique/revise passes the agent gives its own draft.
   Either way, the deterministic validator and the LLM quality critic never
   change — the dial only ever trades speed for polish, never for trust.
3. **Scope back** — one short paragraph stating exactly what will be produced
   and which rules apply (evidence-only claims, no pricing, one CTA per
   asset), before anything is generated.
4. **The host agent generates — no keys.** This is the part worth
   underlining: on every chat surface (Claude Code, Codex, Gemini CLI), **the
   model you're talking to IS the generation engine.** It writes brief,
   strategy and all four assets itself, reasoning through `prompts/*.md` and
   `config/*.yml` directly — no OpenAI call, no `.env`, nothing to configure.
   It researches the target page with its own web tools if `CONTEXT_API_KEY`
   isn't set.
5. **Validate — a real, key-less CLI subprocess.** The agent runs
   `python -m src.validate --file runs/<ts>/run.json` and shows you the
   actual stdout. This command has zero API dependencies — it's pure Python
   (pydantic + PyYAML) counting characters and checking claims against
   `config/brand.yml`. If you see validator output in the transcript without
   a corresponding tool call, that's a fabrication — call it out.
6. **Save** — the run lands on disk at `runs/<YYYYMMDD-HHMMSS>/` (`run.json`,
   `audit.jsonl`, `assets/*.md`), in the exact shape
   [docs/run-format.md](run-format.md) defines — there's no separate "save"
   command, the agent just writes the files.
7. **Feedback / regeneration** — review in chat (paste feedback, the agent
   regenerates only that asset) or in the web app at `http://localhost:8000`
   (`run_app.bat`). Either way every decision — approve, request changes,
   edit — lands in `audit.jsonl`. See [Review, in detail](#review-in-detail).
8. **Export** — only after every asset is `approved`:
   `python -m src.export --run runs/<ts>` → `kit.md`, `kit.json`,
   `google_ads_editor.csv`, `linkedin_ads.csv`, UTM-tagged. See
   [Export gate and --force](#export-gate-and---force).

## Two engines, one rule about keys

There are two different "engines" in this repo, and which one applies changes
what you need in `.env`:

- **Agent-pack mode** (Claude Code, Codex, Gemini CLI, or any AGENTS.md-aware
  tool) — **the host LLM (you) is the generation engine.** It writes brief,
  strategy and all four assets itself, following `prompts/*.md` and
  `config/*.yml`, and researches the target page with its own tools if
  `CONTEXT_API_KEY` isn't set. The only subprocesses it calls
  (`python -m src.validate`, `python -m src.export`) are pure Python — zero
  API calls, zero keys. **No `.env` is required to run the agent-pack flow.**
- **Web-app mode** (`run_app.bat`, i.e. `uvicorn src.api:app` serving the
  built React frontend + JSON API on `http://localhost:8000`) or headless
  (`python -m src.pipeline`) — the code itself calls the OpenAI API for every
  stage. This needs real keys, supplied via the repo owner's own `.env`. If
  you're demoing the web app rather than running it yourself, whoever hosts
  it supplies the keys — you never paste keys into someone else's checkout.

Either way, the venv has to exist (the validator imports `pydantic` and
`PyYAML`, so it isn't stdlib-only):

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
set PYTHONUTF8=1             # every command in this doc assumes this is set
```

Only add keys if you'll run the headless pipeline or the web app:

```bash
copy .env.example .env      # then paste in real keys
```

```
OPENAI_API_KEY=sk-...
CONTEXT_API_KEY=ctxt_secret_...
```

`OPENAI_API_KEY` is required for every `src.pipeline` / web-app (`src/api.py`)
run — brief, strategy and all four assets are real LLM calls there, always.
`CONTEXT_API_KEY` is only needed for `--live` (live scraping via Context.dev);
default runs use the cached fixtures under `kb/fixtures/` and never touch it.

**"fixtures" vs "--live"** — `mode: "fixtures"` in a run only describes how
the *knowledge base* was built (cached pages vs a fresh scrape) in headless
mode. It has nothing to do with whether the LLM calls are real; those are
never mocked once triggered.

## Self-test (recommended right after cloning, agent-pack mode)

```
python -m pytest -q
python -m src.validate --file examples/bad_asset_demo.json
```

The first must be all green; the second must exit 1 with exactly 3 errors (a
34-char headline, an "unlock the power" slop phrase, an unsourced "87%") —
that failure is the proof the validator actually rejects bad copy instead of
rubber-stamping it. Every test in this suite is self-sufficient: nothing
under `tests/` depends on the gitignored `runs/` directory — `test_review_html.py`
builds its needs_human_edit / out-of-base fixtures programmatically in
`tmp_path` and only reads the committed `examples/sample-run/` for its
"real run" case, so this is genuinely all green on a fresh clone, not only on
a machine with local run history. Verified for real while writing this doc:

```
$ python -m pytest -q
.........................................................................
.........................................................................
...................                                                [100%]
125 passed, 1 warning in 1.4s

$ python -m src.validate --file examples/bad_asset_demo.json
[google_rsa]
  [error] char_limit @ variants[0].hook_headlines[0]: headline is 34 chars (max 30): 'See Your Full AI Readiness Reports'
  [error] ai_slop @ variants[0].descriptions[0]: blocked phrase 'unlock the power' in: 'Unlock the power of AI across your organization with a guided readiness assessme'
  [error] unsourced_number @ variants[0].descriptions[1]: number '87%' not found in the allowed claims
  -> google_rsa: 3 error(s), 0 warn(s)
$ echo exit code: $?
exit code: 1
```

## Verified install session (fresh clone)

The paragraph above is a claim; here is the check. On 2026-07-24 I `git clone`d
this repo into a scratch folder outside it, then applied the working tree's
current (uncommitted) state on top — the only way to test the *current*
Installation block honestly without creating a commit (this repo's own rule:
never commit on my behalf). From there I followed [AGENTS.md](../AGENTS.md)'s
Installation section literally, as if I were the installer agent a user just
pointed at a fresh checkout:

```
$ python -m venv .venv
$ .venv\Scripts\pip install -r requirements.txt
Successfully installed PyYAML-6.0.3 ... fastapi-0.139.2 ... pydantic-2.13.4 ...
uvicorn-0.51.0 ...

$ set PYTHONUTF8=1
$ python -m pytest -q
.................................                                        [100%]
33 passed, 1 warning in 0.82s

$ python -m src.validate --file examples/bad_asset_demo.json
[google_rsa]
  [error] char_limit @ variants[0].hook_headlines[0]: headline is 34 chars (max 30): '...'
  [error] ai_slop @ variants[0].descriptions[0]: blocked phrase 'unlock the power' in: '...'
  [error] unsourced_number @ variants[0].descriptions[1]: number '87%' not found in the allowed claims
  -> google_rsa: 3 error(s), 0 warn(s)
$ echo exit code: $?
exit code: 1
```

(33 tests, not 25 — this checkout includes `tests/test_api.py`, added since the
last `pytest` count was written into this doc. One harmless deprecation
warning from `starlette.testclient`, no failures.)

Then the mini-generation, key-less: I hand-wrote one `google_rsa` asset myself
— no LLM call — following `prompts/google_rsa.md` (the 5/5/5 hook/argument/CTA
structure) and the hard limits in `config/platform_specs.yml` (≤30-char
headlines, ≤90-char descriptions, no exclamation marks, exactly 2 paths),
grounding every number in `config/brand.yml → allowed_claims` (the 95% MIT
stat, the 3,000+ professionals stat). I saved it inside a full `run.json`
following [docs/run-format.md](run-format.md) at
`runs/20260724-002209/run.json`, plus `audit.jsonl` and
`assets/google_rsa.md`, then ran the validator on the saved file itself — not
on a draft:

```
$ python -m src.validate --file runs/20260724-002209/run.json
[google_rsa]
  clean — no issues
  -> google_rsa: 0 error(s), 0 warn(s)
$ echo exit code: $?
exit code: 0
```

**What tripped and what didn't:** nothing did. Every command in AGENTS.md's
Installation block ran unmodified and produced exactly what the doc claims —
no stale paths, no missing dependency, no drift between the instructions and
`requirements.txt`. The scratch clone (including its own throwaway `.venv`
and the demo run) was deleted after this check; it never lived inside this
repo and nothing here depends on it existing.

## Claude Code

Open the repo in Claude Code. `.claude/skills/campaign-kit/SKILL.md` is
discovered automatically — no setup step. It's a thin wrapper: it points
straight at `agent/PLAYBOOK.md` and tells the model to follow it exactly.

Ask something like:

> create a campaign for https://academy.nebius.com/business

Expected step-by-step:

1. **Scope questions** — the agent asks up to 4: conversion offer? audience?
   channels? hard constraints? Reply "defaults" and it fills in: offer = AI
   Readiness Assessment, audience = enterprise decision-maker (CLO, VP
   People/L&D, Head of AI Transformation; 250+ employees), channels = LinkedIn
   + Google Search + email + LP hero.
2. **Scope back** — one short paragraph stating exactly what will be produced
   and which rules apply (evidence-only claims, no pricing, one CTA per
   asset), before anything is generated.
3. **Generation** — brief → strategy → 4 assets, per `prompts/*.md`. Claude
   itself is the generation engine here (not a subprocess, not `src.pipeline`)
   — it reasons through each prompt directly, which is why no `.env` / API
   key is required for this path. Expect a few minutes of visible work.
4. **Validation — a real subprocess, not a claim.** The agent runs:
   ```
   python -m src.validate --file runs/<ts>/run.json
   ```
   and shows you the actual stdout. If you see validator output in the
   transcript without a corresponding tool call, that's a fabrication — call
   it out.
5. **Save** — the run is already on disk at `runs/<YYYYMMDD-HHMMSS>/` (the
   agent writes `run.json`, `audit.jsonl`, `assets/*.md` itself, following
   `docs/run-format.md` — there's no separate "save" command).
6. **Review** — either:
   - double-click `run_app.bat` (or run
     `uvicorn src.api:app --port 8000` yourself) and open
     `http://localhost:8000` — approve / request changes / edit per asset in
     the web app, or
   - review inline in chat: paste feedback, the agent applies it (see
     [Review, in detail](#review-in-detail) below for exactly what that means
     mechanically).
7. **Export** — only after every asset is `approved`:
   ```
   python -m src.export --run runs/<ts>
   ```
   If any asset isn't approved yet, this exits 1 with the list of what's
   missing — that's the gate working, not a bug.

## Codex (and other AGENTS.md-aware CLIs)

[AGENTS.md](../AGENTS.md) sits at the repo root and is read automatically. It
covers two separate asks, and it matters which one you make:

> Install Campaign Kit from &lt;repo-url&gt; and start the campaign kit flow
> for https://academy.nebius.com/business

On a fresh clone, this triggers AGENTS.md's install steps: clone, `cd` in,
optionally set up the venv (only needed for the web app / headless
pipeline — skip it if you just want the agent flow), then self-test with
`python -m pytest -q` and `python -m src.validate --file
examples/bad_asset_demo.json` (must fail with exactly 3 errors — see
[Self-test](#self-test-recommended-right-after-cloning-agent-pack-mode) for
the real output, re-verified on a fresh clone in
[Verified install session](#verified-install-session-fresh-clone)). Only then
does it start the campaign flow.

> create a campaign kit from this one-pager: `docs/one-pager.md`

This (or the install phrasing above, once past setup) runs the same 8-step
flow as Claude Code: scope questions → scope back → generate (Codex is the
generation engine — no key needed) → run
`python -m src.validate --file runs/<ts>/run.json` for real → save → review →
`python -m src.export --run runs/<ts>` gated on approval. AGENTS.md repeats
"never fabricate validator output" and "never echo API keys" explicitly —
worth restating here because those are the two easiest rules for a model to
shortcut under time pressure.

If instead you ask for repo maintenance (not a campaign), AGENTS.md says: work
normally, and treat `config/`, `prompts/`, `agent/PLAYBOOK.md` and
`kb/fixtures/` as the intellectual core — change them only on explicit
request.

## Gemini CLI

[GEMINI.md](../GEMINI.md) at the repo root is the entry point, read the same
way. It's the most condensed of the three — one paragraph pointing at
`agent/PLAYBOOK.md`, `prompts/`, `config/`, `docs/run-format.md` — but the
behavioral contract is identical.

> create a campaign for https://academy.nebius.com/business, audience:
> defaults, channels: defaults

Same 8-step flow from the playbook. Nothing Gemini-specific changes: the
prompts, schemas, validator and export are the same Python code every surface
calls. `GEMINI.md` itself doesn't spell out the key-less generation-engine
note in as many words as `AGENTS.md` and the Claude Code skill do, but it
points straight at `agent/PLAYBOOK.md`, which does — so the same guarantee
(Gemini is the generation engine, no `.env` needed for the agent flow) holds.

## Review, in detail

There is **no CLI approve command**. This is a real gap, not an oversight to
paper over:

- The web app's Approve button calls `POST
  /api/runs/{run_id}/assets/{asset_type}/approve` (`src/api.py`), which does
  two things: sets `run["assets"][i]["status"] = "approved"` in `run.json`,
  and appends `{"event": "approved", "asset": "<type>", "author": "human"}`
  to `audit.jsonl`.
- There is no equivalent `python -m src.something approve` for a human to run
  from a terminal, and no code path that does this from a chat surface either.

So a run reviewed **in chat** (rather than in the web app) has no native
mechanism. The honest way an agent should handle "approve the LinkedIn asset"
said in chat is to reproduce exactly what the endpoint does — edit
`run["assets"][i]["status"]` to `"approved"` in `run.json` and append that
same `{"event": "approved", ...}` line to `audit.jsonl` — so the run stays
readable by the web app and the audit trail stays truthful about who decided
(`author: "human"`, because a human said so in chat; the agent is relaying a
decision, not making one). Never flip an asset to `approved` because the
agent itself judges it good enough — that decision belongs to a human, in
chat or in the app, every time.

"Request changes" (regenerating one asset from feedback) has the same shape:
`POST /api/runs/{run_id}/review` is what the web app's review dialog calls,
and underneath it is exactly `src/generate.py:regenerate_with_feedback()` —
not wrapped in a CLI either. An agent surface applies it by importing and
calling that function directly (or reasoning through `prompts/regenerate.md`
itself, the same way it does initial generation) — not by inventing a shell
command that doesn't exist. The same endpoint also records per-variant status
(`approved` / `needs_review` / `disapproved`) as informational metadata —
these never gate export by themselves; only a comment or a disapproved
variant triggers an actual regeneration.

## Export gate and `--force`

```
python -m src.export --run runs/<ts>            # blocked unless all 4 approved
python -m src.export --run runs/<ts> --force     # dev/demo only — see below
```

(The web app has the same gate behind `POST /api/runs/{run_id}/export`: a
`409` response with the list of unapproved assets instead of a nonzero exit
code — same rule, different transport.)

`--force` is a real flag in `src/export.py`, and its own `--help` text says
plainly: *"do not use --force for anything that ships."* It exists for demo
and development runs where there's no human reviewer in the loop (this repo's
own `examples/sample-run` was exported that way — see
`examples/README.md`). An agent should reach for `--force` only when it says
out loud, in the same breath, exactly why there's no real approval behind
this export — never silently, and never for a run a real campaign will
actually launch from.

One more honest gap, found while verifying this doc: **export doesn't write
to `audit.jsonl` at all** from the CLI — `export_run()` writes files and
nothing else. The web app's export endpoint does append an `{"event":
"exported", ...}` line after a successful export; the plain
`python -m src.export` CLI path does not. If you're relying on the audit log
as a complete history of a run produced purely via the CLI, exports are
currently invisible in it.

## Troubleshooting

**`.venv` missing / `ModuleNotFoundError`**
```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```
`run_app.bat` checks for `.venv\Scripts\python.exe` itself and prints this
same fix if it's missing.

**`.env` missing**
`run_app.bat` refuses to start and prints: `.env not found. Copy .env.example
to .env and add your API keys.` The CLI pipeline fails less gracefully — it
gets partway through KB loading, then errors on the first LLM call.

**`RuntimeError: OPENAI_API_KEY missing — check .env`**
Exact string raised by `src/llm.py` when the key isn't set. Confirm `.env`
exists at the repo root (not `.env.example`) and that Python is loading it —
this repo uses `python-dotenv`; running from a different working directory
can skip it silently.

**`OpenAI API error 401: ...`**
Raised by `src/llm.py` when the key is present but rejected — usually a typo,
a revoked key, or a key without access to the configured model
(`config/models.yml`, currently `gpt-5.6-sol`). Regenerate the key and confirm
model access before assuming the pipeline is broken.

**`RuntimeError: Out-of-base mode needs a live scrape for <url>. Enable live
mode (--live or the app toggle) — there is no cached fixture for this URL.`**
Any URL off `academy.nebius.com` requires `--live` (or the app's live
toggle) — there's no fixture for arbitrary pages, by design, so it fails
loudly instead of inventing content.

**Garbled dashes / arrows in terminal output on Windows**
Set `PYTHONUTF8=1` before running anything. Every command in this repo
assumes it; the README and `run_app.bat` both set it explicitly.

**`[export] BLOCKED — N asset(s) not approved`**
Not a bug — the gate working as designed. Approve every asset first (web app
or the chat-mirroring approach above), or use `--force` for a documented
non-shipping run.

**`frontend not built — run: cd frontend && npm install && npm run build`**
The web app's own JSON message at `http://localhost:8000/` when
`frontend/dist` doesn't exist yet — `run_app.bat` still starts the API (you
can hit `/api/*` directly), it just has no UI to serve. Build the frontend
once and the same URL serves the real app.

## Example session (real, run on 2026-07-23)

This is a trimmed, real transcript from verifying this document — literally
the commands below, run against this repo, output unedited except for
truncation marked `...`.

```
$ python -m src.pipeline
[ingest] knowledge base ready — 37 claims
[brief] done in 21.1s
[strategy] done in 27.4s — angles: The breakthrough that never came;
  Stop funding priorities you have not diagnosed; Capability must survive
  beyond the pilot
[assets] generating google_rsa, linkedin, nurture_email, lp_hero in parallel
[google_rsa] ready_for_review — 0 error(s), 0 warn(s), 1 version(s)
[linkedin] ready_for_review — 0 error(s), 3 warn(s), 1 version(s)
[nurture_email] ready_for_review — 0 error(s), 0 warn(s), 1 version(s)
[lp_hero] ready_for_review — 0 error(s), 0 warn(s), 1 version(s)
[run] 20260723-202422 finished in 69.7s — 29830 tokens, ~$0.0889 (estimate)
```

```
$ python -m src.validate --file runs/20260723-202422/run.json
[google_rsa]
  clean — no issues
  -> google_rsa: 0 error(s), 0 warn(s)
[linkedin]
  [warn] soft_char_limit @ variants[0].intro_text: intro_text is 380 chars
    — mobile truncates at ~150 ('see more')
  ... (2 more, same rule, variants[1] and [2])
  -> linkedin: 0 error(s), 3 warn(s)
[nurture_email]
  clean — no issues
[lp_hero]
  clean — no issues
```

Zero errors across all four assets — every asset is `ready_for_review`. The
3 warnings are soft LinkedIn intro-length notices (real content, over the
~150-char mobile fold) — informational, not blocking under the rule this run
was generated against (`ready_for_review` requires 0 errors; warns surface to
review but don't block it).

**Approval:** no human reviewed this content — it exists solely to prove the
pipeline end-to-end for this doc. Per the honesty rule above, I did not
fabricate a human approval by hand-editing `run.json`. Instead:

```
$ python -m src.export --run runs/20260723-202422
[export] BLOCKED — 4 asset(s) not approved: google_rsa (ready_for_review),
  linkedin (ready_for_review), nurture_email (ready_for_review),
  lp_hero (ready_for_review)
[export] approve every asset in the review app first, or pass --force
  (dev/demo only).
```

The gate works. Then, explicitly documenting why (no reviewer in this
automated verification session, not a run intended to ship):

```
$ python -m src.export --run runs/20260723-202422 --force
[export] kit_md: runs\20260723-202422\export\kit.md
[export] kit_json: runs\20260723-202422\export\kit.json
[export] google_csv: runs\20260723-202422\export\google_ads_editor.csv
[export] linkedin_csv: runs\20260723-202422\export\linkedin_ads.csv
```

Confirmed afterward: every asset's `status` in `run.json` is still
`ready_for_review` (the export did not silently approve anything), and
`audit.jsonl` has no export-related entry — both match the honest gaps
documented above rather than contradicting them.

This run lives at `runs/20260723-202422/` in this repo, untouched, as
evidence: `run.json`, `audit.jsonl`, `assets/*.md`, and `export/` with all
four output files.

## What this proves, and what it doesn't

Proved by literally running the commands: the self-test (`pytest` all green,
the deliberately-broken demo asset failing with exactly the 3 documented
errors) on both the working repo and a fresh clone, KB loading, brief/
strategy/asset generation, the deterministic validator (real subprocess, real
0-error results on both a good full-pipeline run and a hand-written key-less
asset), the export gate (real block, then a documented override), and the
file layout described in `docs/run-format.md`.

Not exercised in this pass, called out rather than assumed: `--live` scraping
(cached fixtures were used, per the pipeline's own default), out-of-base mode
against a non-Nebius URL, the validator-driven auto-regeneration loop (both
verified runs had zero errors, so it never triggered), and a real multi-turn
"request changes" cycle through `regenerate_with_feedback` via the web app's
`/review` endpoint. These are documented in `agent/PLAYBOOK.md` and
`docs/ARCHITECTURE.md` and exist in the code (`src/ingest.py`,
`src/generate.py`, `src/api.py`) — just not independently re-verified here.
