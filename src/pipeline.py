"""End-to-end pipeline: KB → brief → strategy → 4 assets in parallel →
validate/regenerate → runs/<timestamp>/ with run.json, readable assets and an
append-only audit log. Run: python -m src.pipeline [--live]"""

import argparse
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import yaml

from . import export, generate, ingest, llm, review_html
from .schemas import CampaignBrief, Strategy

ROOT = Path(__file__).resolve().parents[1]
RUNS_DIR = ROOT / "runs"

ASSET_ORDER = ["google_rsa", "linkedin", "nurture_email", "lp_hero"]

_audit_lock = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def append_audit(run_dir: Path, event: dict) -> None:
    """Append one event to the run's audit.jsonl (thread-safe)."""
    entry = {"ts": _now(), **event}
    with _audit_lock:
        with (run_dir / "audit.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


BASE_DOMAIN = "academy.nebius.com"
DEFAULT_URL = "https://academy.nebius.com/business"


def _notify(on_stage, stage: str, state: str) -> None:
    """Best-effort UI hook — a callback failure must never break a run."""
    if on_stage is None:
        return
    try:
        on_stage(stage, state)
    except Exception:
        pass


def _compose_short_brief(brief: str | None, attachment_text: str | None) -> str | None:
    parts = []
    if brief and brief.strip():
        parts.append(brief.strip())
    if attachment_text and attachment_text.strip():
        parts.append(f"[Attached one-pager]\n{attachment_text.strip()}")
    return "\n\n".join(parts) or None


def _input_kind(has_url: bool, has_brief: bool, has_attachment: bool) -> str:
    parts = []
    if has_url:
        parts.append("url")
    if has_brief:
        parts.append("brief")
    if has_attachment:
        parts.append("file")
    return "+".join(parts)


def _build_knowledge(target_url, out_of_base, live, short_brief, input_kind,
                     run_dir, audit, progress, on_stage, timings):
    """Stages 'reading_page' (only when a URL is actually scraped) and
    'building_knowledge' (always runs, one way or another). Returns
    (kb, brand_context)."""
    if target_url and out_of_base:
        _notify(on_stage, "reading_page", "start")
        progress(f"[ingest] OUT-OF-BASE url {target_url} — reading the page")
        start = time.monotonic()
        page = ingest.scrape_for_kb(target_url, live=live)  # friendly RuntimeError on cache miss
        timings["reading_page"] = round(time.monotonic() - start, 1)
        progress(f"[ingest] {target_url} <- {page['source']}")
        _notify(on_stage, "reading_page", "done")

        _notify(on_stage, "building_knowledge", "start")
        start = time.monotonic()
        kb = ingest.build_adhoc_kb_from_markdown(target_url, page["markdown"])
        timings["building_knowledge"] = round(time.monotonic() - start, 1)
        (run_dir / "adhoc_kb.json").write_text(
            json.dumps(kb, ensure_ascii=False, indent=2), encoding="utf-8")
        audit({"event": "adhoc_kb_built", "url": target_url, "claims": len(kb["claims"]),
               "note": "all marked assumptions"})
        progress(f"[ingest] adhoc_kb_built: {len(kb['claims'])} claims, all marked assumptions")
        # Neutral context only — the Nebius brand claims never enter this run.
        brand_context = {"voice": generate.NEUTRAL_VOICE}

    elif target_url:  # in-base: curated KB, no per-run scrape/build work happens
        _notify(on_stage, "reading_page", "start")
        _notify(on_stage, "reading_page", "done")

        _notify(on_stage, "building_knowledge", "start")
        kb_path = ROOT / "kb" / "company_kb.json"
        if not kb_path.exists():
            progress("[ingest] company_kb.json missing — building it")
            ingest.run(live=live)
        kb = json.loads(kb_path.read_text(encoding="utf-8"))
        brand_context = yaml.safe_load((ROOT / "config" / "brand.yml").read_text(encoding="utf-8"))
        progress(f"[ingest] knowledge base ready — {len(kb['claims'])} claims")
        _notify(on_stage, "building_knowledge", "done")

    else:  # no URL at all — brief and/or attachment text only, reading_page never runs
        _notify(on_stage, "building_knowledge", "start")
        progress(f"[ingest] NO URL — building ad-hoc KB from operator-provided text ({input_kind})")
        start = time.monotonic()
        kb = ingest.build_adhoc_kb_from_text(short_brief)
        timings["building_knowledge"] = round(time.monotonic() - start, 1)
        (run_dir / "adhoc_kb.json").write_text(
            json.dumps(kb, ensure_ascii=False, indent=2), encoding="utf-8")
        audit({"event": "adhoc_kb_built", "url": None, "claims": len(kb["claims"]),
               "note": "all marked assumptions"})
        progress(f"[ingest] adhoc_kb_built: {len(kb['claims'])} claims, all marked assumptions")
        brand_context = {"voice": generate.NEUTRAL_VOICE}
        _notify(on_stage, "building_knowledge", "done")

    return kb, brand_context


def run_pipeline(live: bool = False, url: str | None = None, brief: str | None = None,
                 attachment_text: str | None = None, progress=print,
                 on_stage=None) -> Path:
    """Full run. Returns the run directory. `progress` gets one line per stage.

    Inputs — at least one of url / brief / attachment_text is required:
    url: any page. On the base domain, the curated KB + brand.yml apply.
    Anywhere else = OUT-OF-BASE mode: an ad-hoc KB is built from that page
    alone, every claim marked as assumption, and validation uses only it.
    brief / attachment_text: optional operator-provided text. Without a url,
    these are the ONLY source of knowledge — an ad-hoc KB is built directly
    from them (no scrape happens; the 'reading_page' stage never fires) and
    the run is marked out_of_base with source_url=null.
    on_stage: optional callable(stage, state) with state 'start'|'done',
    fired at the boundaries of: reading_page, building_knowledge, brief,
    strategy, each asset type as 'asset_<type>' (from executor threads),
    validation, save. reading_page only fires when a URL is actually
    scraped. Default None = no-op; any exception it raises is swallowed
    (see _notify).
    """
    started = time.monotonic()
    target_url = (url or "").strip() or None
    brief_clean = (brief or "").strip() or None
    attachment_clean = (attachment_text or "").strip() or None
    if not target_url and not brief_clean and not attachment_clean:
        raise ValueError("At least one of url, brief, or attachment_text is required.")

    short_brief = _compose_short_brief(brief_clean, attachment_clean)
    input_kind = _input_kind(bool(target_url), bool(brief_clean), bool(attachment_clean))

    if target_url:
        domain = urlparse(target_url).netloc.lower().removeprefix("www.")
        out_of_base = domain != BASE_DOMAIN
        source_url = target_url
    else:
        out_of_base = True
        source_url = None

    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = RUNS_DIR / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "assets").mkdir()
    audit = lambda event: append_audit(run_dir, event)

    usage_events: list[dict] = []
    timings: dict = {}

    try:
        # 1. Knowledge base
        kb, brand_context = _build_knowledge(target_url, out_of_base, live, short_brief,
                                             input_kind, run_dir, audit, progress, on_stage,
                                             timings)

        overrides = generate.build_overrides(out_of_base, source_url or "", kb["claims"])
        addendum = overrides.get("prompt_addendum", "")

        # 2. Brief
        _notify(on_stage, "brief", "start")
        brief_payload = {"company_kb": kb, "brand": brand_context}
        if short_brief:
            brief_payload["operator_short_brief"] = short_brief
        campaign_brief, seconds = _timed_stage("brief", "brief.md", brief_payload,
                                               CampaignBrief, usage_events, addendum)
        timings["brief"] = seconds
        audit({"event": "stage_completed", "stage": "brief"})
        progress(f"[brief] done in {seconds}s")
        _notify(on_stage, "brief", "done")

        # 3. Strategy
        _notify(on_stage, "strategy", "start")
        strategy, seconds = _timed_stage("strategy", "strategy.md",
                                         {"brief": campaign_brief, "brand": brand_context},
                                         Strategy, usage_events, addendum)
        timings["strategy"] = seconds
        audit({"event": "stage_completed", "stage": "strategy"})
        progress(f"[strategy] done in {seconds}s — angles: "
                 + "; ".join(a["name"] for a in strategy["angles"]))
        _notify(on_stage, "strategy", "done")

        # 4. Four assets in parallel — each reports on_stage("asset_<type>", ...)
        progress("[assets] generating google_rsa, linkedin, nurture_email, lp_hero in parallel")
        records = {}
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {asset_type: pool.submit(_generate_one, asset_type, campaign_brief,
                                               strategy, audit, usage_events, timings,
                                               overrides, on_stage)
                       for asset_type in ASSET_ORDER}
            for asset_type, future in futures.items():
                records[asset_type] = future.result()
                record = records[asset_type]
                errors = sum(1 for i in record.issues if i.level == "error")
                warns = len(record.issues) - errors
                progress(f"[{asset_type}] {record.status} — {errors} error(s), {warns} warn(s), "
                         f"{len(record.versions)} version(s)")

        # Validation runs inside each asset's generate→validate→regenerate loop;
        # this stage marker only tells the UI the consolidated results are in.
        _notify(on_stage, "validation", "start")
        _notify(on_stage, "validation", "done")

        # 5. Persist the run
        _notify(on_stage, "save", "start")
        duration = round(time.monotonic() - started, 1)
        totals = _usage_totals(usage_events)
        run_data = {
            "run_id": run_id,
            "mode": "live" if live else "fixtures",
            "out_of_base": out_of_base,
            "source_url": source_url,
            "input_kind": input_kind,
            "short_brief": short_brief or "",
            "started": _now(),
            "duration_s": duration,
            "brief": campaign_brief,
            "strategy": strategy,
            "assets": [records[t].model_dump() for t in ASSET_ORDER],
            "usage": {"events": usage_events, "totals": totals},
            "timings": timings,
        }
        (run_dir / "run.json").write_text(json.dumps(run_data, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
        for asset_type in ASSET_ORDER:
            (run_dir / "assets" / f"{asset_type}.md").write_text(
                export.render_asset_markdown(records[asset_type].model_dump()), encoding="utf-8")

        # Key-less visual review, born with every run regardless of surface.
        # A render failure must never break a run — best-effort, logged either way.
        try:
            review_html.render(run_dir)
            audit({"event": "review_html_generated", "file": "review.html"})
        except Exception as exc:
            audit({"event": "review_html_generation_failed", "warning": str(exc)})

        audit({"event": "run_completed", "duration_s": duration, "totals": totals})
        _notify(on_stage, "save", "done")
        progress(f"[run] {run_dir.name} finished in {duration}s — "
                 f"{totals['total_tokens']} tokens, ~${totals['cost_usd_estimate']} (estimate)")
        return run_dir
    except Exception:
        # Zero silent failure: nothing here is swallowed, this only keeps a
        # failed run from leaving a half-written folder with no run.json.
        if not (run_dir / "run.json").exists():
            _cleanup_empty_run_dir(run_dir)
        raise


def _timed_stage(stage, prompt_file, payload, schema, usage_events, addendum=""):
    start = time.monotonic()
    prompt = (ROOT / "prompts" / prompt_file).read_text(encoding="utf-8") + addendum
    result = llm.call_stage(stage, prompt, payload, schema)
    seconds = round(time.monotonic() - start, 1)
    usage_events.append({"stage": stage, "asset": None, "model": result["model"],
                         "usage": result["usage"], "duration_s": seconds})
    return result["data"], seconds


def asset_stage_key(asset_type: str) -> str:
    """The on_stage() key for one asset's generation phase, e.g.
    'asset_google_rsa' — distinct from AssetRecord.type (bare 'google_rsa'),
    which export.py / schemas.py / the review UI key off of unchanged."""
    return f"asset_{asset_type}"


def _generate_one(asset_type, brief, strategy, audit, usage_events, timings, overrides,
                  on_stage=None):
    # Runs on an executor thread — on_stage implementations must be thread-safe.
    stage_key = asset_stage_key(asset_type)
    _notify(on_stage, stage_key, "start")
    start = time.monotonic()
    record, events = generate.generate_asset(asset_type, brief, strategy,
                                             audit=audit, overrides=overrides)
    usage_events.extend(events)
    timings[asset_type] = round(time.monotonic() - start, 1)
    _notify(on_stage, stage_key, "done")
    return record


def _usage_totals(usage_events: list[dict]) -> dict:
    totals = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    cost = 0.0
    for event in usage_events:
        for key in totals:
            totals[key] += event["usage"].get(key, 0)
        cost += llm.estimate_cost(event["usage"])
    totals["cost_usd_estimate"] = round(cost, 4)
    return totals


def _cleanup_empty_run_dir(run_dir: Path) -> None:
    for child in sorted(run_dir.rglob("*"), reverse=True):
        child.rmdir() if child.is_dir() else child.unlink()
    run_dir.rmdir()


def latest_run_dir() -> Path | None:
    """Newest runs/<ts> that contains a run.json (used by the review app)."""
    if not RUNS_DIR.exists():
        return None
    candidates = sorted((d for d in RUNS_DIR.iterdir()
                         if d.is_dir() and (d / "run.json").exists()), reverse=True)
    return candidates[0] if candidates else None


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the campaign pipeline end-to-end")
    parser.add_argument("--live", action="store_true",
                        help="scrape sources live via Context.dev (default: fixtures)")
    parser.add_argument("--url", default=None,
                        help="target page (non-Nebius domain = out-of-base mode)")
    parser.add_argument("--short-brief", default=None,
                        help="optional operator context for the brief stage")
    args = parser.parse_args()
    # CLI convenience only: bare `python -m src.pipeline` (no flags at all)
    # keeps defaulting to the base Nebius page, as documented in README.md.
    # run_pipeline() itself does not default a URL — it requires at least
    # one of url / brief / attachment_text, matching the API contract.
    url = args.url
    if not url and not args.short_brief:
        url = DEFAULT_URL
    try:
        run_pipeline(live=args.live, url=url, brief=args.short_brief)
    except (RuntimeError, ValueError) as exc:
        print(f"[pipeline] stopped: {exc}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
