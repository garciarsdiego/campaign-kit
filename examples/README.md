# Examples

- `sample-run/` — real reference run (`runs/20260723-221541`, fixtures mode, base Nebius URL, all 4 assets `ready_for_review` with zero validation issues): `run.json`, `audit.jsonl`, readable `assets/*.md`, the key-less `review.html` visual review (see `src/review_html.py`) and the exported kit in `export/` (kit.md, kit.json, Google/LinkedIn CSVs). Format documented in `docs/run-format.md`. The `export/` files here were generated with `--force` for demonstration purposes; in the app, export only unlocks after a human approves every asset.
- `bad_asset_demo.json` — deliberately broken RSA asset for demoing the deterministic validator: a 34-char headline (max 30), an "unlock the power" AI-slop phrase, and an unsourced "87%" statistic.
- Try it: `python -m src.validate --file examples/bad_asset_demo.json` → exits 1 with exactly those 3 errors.
- No secrets: both examples (including `sample-run/review.html`) were grep-checked for keys (`sk-`, `ctxt_`) and request headers before being committed here.
