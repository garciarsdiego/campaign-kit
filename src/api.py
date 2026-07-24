"""FastAPI backend for Campaign Kit — same core as the CLI / former Streamlit
app (src/pipeline.py, src/generate.py, src/validate.py, src/export.py), no
logic duplicated. Serves the JSON API under /api and, in production, the
built frontend (frontend/dist) as static files at the root.

Run: uvicorn src.api:app --port 8000   (or double-click run_app.bat)
"""

import json
import threading
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import yaml
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import contextdev, export, generate, llm, pipeline

ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIST = ROOT / "frontend" / "dist"

# Text extracted from any uploaded one-pager is capped before it ever reaches
# a prompt — mirrors the old app's compose_short_brief() cap.
MAX_UPLOAD_CHARS = 8000

app = FastAPI(title="Campaign Kit API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------- in-memory generation progress registry ----------
# Keyed by run_id (the folder name pipeline.run_pipeline creates for itself).
# Written from the background worker thread + its on_stage callback (which
# also fires from the pipeline's own asset ThreadPoolExecutor threads), read
# from request threads — every access goes through _progress_lock.

PROGRESS: dict[str, dict] = {}
_progress_lock = threading.Lock()

# Same total weight budget the old Streamlit app used (sum = 1.0). LLM stages
# dominate a run; the four assets generate in parallel and are the longest
# single block. reading_page/building_knowledge replace the old single
# 'knowledge' stage as two SEPARATE events — when there is no URL at all
# (brief/attachment-only input), reading_page never fires, so its weight
# folds into building_knowledge and the checklist omits that row entirely.
# ASSETS_WEIGHT + CRITIC_WEIGHT together keep the same 0.48 budget the single
# assets block used to own — the new LLM critic stage (config/models.yml
# stage 'critic') carves out its own slice rather than growing the total.
STAGE_WEIGHTS_WITH_URL = {"reading_page": 0.04, "building_knowledge": 0.06,
                          "brief": 0.16, "strategy": 0.16, "validation": 0.03, "save": 0.07}
STAGE_WEIGHTS_NO_URL = {"building_knowledge": 0.10, "brief": 0.16, "strategy": 0.16,
                        "validation": 0.03, "save": 0.07}
ASSETS_WEIGHT = 0.40
CRITIC_WEIGHT = 0.08


def _fraction(stage_state: dict, expects_reading_page: bool) -> float:
    weights = STAGE_WEIGHTS_WITH_URL if expects_reading_page else STAGE_WEIGHTS_NO_URL
    total = 0.0
    for key, weight in weights.items():
        state = stage_state.get(key)
        if state == "done":
            total += weight
        elif state == "start":
            total += weight / 2
    per_asset = ASSETS_WEIGHT / len(pipeline.ASSET_ORDER)
    per_critic = CRITIC_WEIGHT / len(pipeline.ASSET_ORDER)
    for asset_type in pipeline.ASSET_ORDER:
        state = stage_state.get(pipeline.asset_stage_key(asset_type))
        if state == "done":
            total += per_asset
        elif state == "start":
            total += per_asset / 2
        critic_state = stage_state.get(pipeline.critic_stage_key(asset_type))
        if critic_state == "done":
            total += per_critic
        elif critic_state == "start":
            total += per_critic / 2
    return min(total, 1.0)


def _leaf_state(value) -> str:
    return "done" if value == "done" else "running" if value == "start" else "pending"


def _stage_list(stage_state: dict, expects_reading_page: bool) -> list[dict]:
    """Layman-friendly checklist for the progress modal — reading_page and
    building_knowledge are now genuinely separate events; reading_page is
    only included when this run actually has a URL to read (skipped for
    brief/attachment-only input, per the 'only what actually executes'
    rule). The 4 per-asset stages (asset_google_rsa etc.) still collapse
    into one aggregate row."""
    stages = []
    if expects_reading_page:
        stages.append({"key": "reading_page", "label": "Reading the page",
                       "state": _leaf_state(stage_state.get("reading_page"))})
    stages.append({"key": "building_knowledge", "label": "Building knowledge",
                   "state": _leaf_state(stage_state.get("building_knowledge"))})
    stages.append({"key": "brief", "label": "Campaign brief",
                   "state": _leaf_state(stage_state.get("brief"))})
    stages.append({"key": "strategy", "label": "Message strategy",
                   "state": _leaf_state(stage_state.get("strategy"))})

    asset_keys = [pipeline.asset_stage_key(a) for a in pipeline.ASSET_ORDER]
    total = len(asset_keys)
    done = sum(1 for k in asset_keys if stage_state.get(k) == "done")
    started = any(k in stage_state for k in asset_keys)
    if total and done == total:
        assets_state = "done"
    elif started:
        assets_state = "running"
    else:
        assets_state = "pending"
    stages.append({"key": "assets", "label": f"Writing assets ({done} of {total})",
                   "state": assets_state})

    critic_keys = [pipeline.critic_stage_key(a) for a in pipeline.ASSET_ORDER]
    critic_done = sum(1 for k in critic_keys if stage_state.get(k) == "done")
    critic_started = any(k in stage_state for k in critic_keys)
    if total and critic_done == total:
        critic_state = "done"
    elif critic_started:
        critic_state = "running"
    else:
        critic_state = "pending"
    stages.append({"key": "critic", "label": f"Reviewing quality ({critic_done} of {total})",
                   "state": critic_state})

    stages.append({"key": "validation", "label": "Validating",
                   "state": _leaf_state(stage_state.get("validation"))})
    stages.append({"key": "save", "label": "Saved", "state": _leaf_state(stage_state.get("save"))})
    return stages


# ---------- run helpers ----------

def _current_run_ids() -> set[str]:
    if not pipeline.RUNS_DIR.exists():
        return set()
    return {d.name for d in pipeline.RUNS_DIR.iterdir() if d.is_dir()}


def _list_run_ids() -> list[str]:
    if not pipeline.RUNS_DIR.exists():
        return []
    return [d.name for d in pipeline.RUNS_DIR.iterdir()
            if d.is_dir() and (d / "run.json").exists()]


def _run_dir(run_id: str) -> Path:
    return pipeline.RUNS_DIR / run_id


def _run_meta(run_id: str) -> dict:
    try:
        return json.loads((_run_dir(run_id) / "run.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _run_id_to_iso(run_id: str) -> str:
    try:
        return datetime.strptime(run_id, "%Y%m%d-%H%M%S").isoformat()
    except ValueError:
        return run_id


def _run_label(run_id: str, meta: dict) -> str:
    """'23 Jul 20:02 · academy.nebius.com · out-of-base' — display only, the
    run_id itself is always the machine key."""
    try:
        when = datetime.strptime(run_id, "%Y%m%d-%H%M%S").strftime("%d %b %H:%M")
    except ValueError:
        when = run_id
    source = meta.get("source_url") or pipeline.DEFAULT_URL
    domain = urlparse(source).netloc or source
    label = f"{when} · {domain}"
    if meta.get("out_of_base"):
        label += " · out-of-base"
    return label


def _load_run_json(run_id: str) -> dict:
    path = _run_dir(run_id) / "run.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"run '{run_id}' not found")
    return json.loads(path.read_text(encoding="utf-8"))


def _save_run_json(run_id: str, data: dict) -> None:
    (_run_dir(run_id) / "run.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _audit(run_id: str, event: dict) -> None:
    pipeline.append_audit(_run_dir(run_id), event)


def _asset_index(run: dict, asset_type: str) -> int:
    for i, record in enumerate(run.get("assets", [])):
        if record["type"] == asset_type:
            return i
    raise HTTPException(status_code=404, detail=f"asset type '{asset_type}' not in this run")


def _run_overrides(run: dict, run_id: str) -> dict:
    """Regeneration context for a loaded run: out-of-base runs use their own
    ad-hoc claims (stored next to run.json), base runs use brand.yml (the
    default generate.build_overrides() already falls back to)."""
    if not run.get("out_of_base"):
        return {}
    adhoc_file = _run_dir(run_id) / "adhoc_kb.json"
    if not adhoc_file.exists():
        return {}
    claims = json.loads(adhoc_file.read_text(encoding="utf-8"))["claims"]
    # source_url is None (not merely absent) for brief/attachment-only runs —
    # coalesce the same way pipeline.py does so regeneration context matches
    # the original generation context.
    return generate.build_overrides(True, run.get("source_url") or "", claims)


def _friendly_error(exc: Exception) -> str:
    """Zero silent failure: whatever reaches here becomes the /progress
    error field, so it must never be blank. Most exceptions on this path
    (ingest.scrape_for_kb's cache-miss RuntimeError, llm.call_stage's
    missing-API-key / schema-validation RuntimeErrors) already carry an
    actionable human message — this is just the last-resort fallback for the
    rare exception raised with no message at all."""
    text = str(exc).strip()
    return text or f"{type(exc).__name__} — generation failed with no further detail."


# ---------- request bodies ----------

class GenerateBody(BaseModel):
    url: str | None = None
    brief: str | None = None
    attachment_text: str | None = None
    live: bool = False
    # Quality/speed dial, 1 (Turbo/fastest) .. 5 (Max/highest quality).
    # Optional — None resolves to config/models.yml's own default_profile
    # ("4"/Quality). Never touches the critic or kb_build stages, at any
    # level (see src/llm.py resolve_profile / PROTECTED_STAGES).
    quality_speed: int | None = Field(default=None, ge=1, le=5)


class ReviewItem(BaseModel):
    asset_type: str
    variant_index: int | None = None   # None = the asset as a whole
    status: str | None = None          # 'approved' | 'needs_review' | 'disapproved'
    comment: str | None = None


class ReviewBody(BaseModel):
    items: list[ReviewItem]


# ---------- health ----------

@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


# ---------- runs ----------

@app.get("/api/runs")
def list_runs() -> list[dict]:
    rows = []
    for run_id in sorted(_list_run_ids(), reverse=True):
        meta = _run_meta(run_id)
        rows.append({
            "run_id": run_id,
            "label": _run_label(run_id, meta),
            "out_of_base": bool(meta.get("out_of_base", False)),
            "created_iso": meta.get("started") or _run_id_to_iso(run_id),
        })
    return rows


def _load_run_brand(run_id: str) -> dict | None:
    path = _run_dir(run_id) / "run_brand.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict:
    run = _load_run_json(run_id)
    run["run_brand"] = _load_run_brand(run_id)
    return run


# ---------- generation ----------

@app.post("/api/generate")
def generate_campaign(body: GenerateBody) -> dict:
    """Fires the pipeline in a background thread and returns as soon as its
    run_id is known (the moment pipeline.run_pipeline creates runs/<id>/ —
    the same instant it fires its first on_stage callback). Progress from
    then on is polled via /api/generate/{run_id}/progress.

    Input is flexible: url and/or brief and/or attachment_text, minimum one
    of the three — anything less is a friendly 400, not a background-thread
    failure."""
    url = (body.url or "").strip() or None
    brief_text = (body.brief or "").strip() or None
    attachment_text = (body.attachment_text or "").strip()[:MAX_UPLOAD_CHARS] or None
    if not url and not brief_text and not attachment_text:
        raise HTTPException(
            status_code=400,
            detail="Provide at least one of: url, brief, or attachment_text.")

    expects_reading_page = url is not None
    baseline = _current_run_ids()
    discovered = threading.Event()
    holder: dict = {}
    reg = {"stage_state": {}, "done": False, "error": None, "summary": None,
           "expects_reading_page": expects_reading_page}

    def on_stage(stage: str, state: str) -> None:
        with _progress_lock:
            reg["stage_state"][stage] = state
        if "run_id" not in holder:
            new_ids = _current_run_ids() - baseline
            if new_ids:
                run_id = sorted(new_ids)[-1]
                holder["run_id"] = run_id
                with _progress_lock:
                    PROGRESS[run_id] = reg
                discovered.set()

    def worker() -> None:
        try:
            run_dir = pipeline.run_pipeline(live=body.live, url=url, brief=brief_text,
                                            attachment_text=attachment_text, on_stage=on_stage,
                                            profile=body.quality_speed)
            run_data = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
            totals = run_data.get("usage", {}).get("totals", {})
            with _progress_lock:
                reg["done"] = True
                reg["summary"] = {"duration_s": run_data.get("duration_s"),
                                   "tokens": totals.get("total_tokens"),
                                   "cost_usd": totals.get("cost_usd_estimate")}
        except Exception as exc:  # zero silent failure: always surfaced via /progress
            with _progress_lock:
                reg["done"] = True
                reg["error"] = _friendly_error(exc)
        finally:
            discovered.set()  # never leave the request hanging even on early failure

    threading.Thread(target=worker, daemon=True).start()

    if not discovered.wait(timeout=60):
        raise HTTPException(status_code=504, detail="pipeline did not start in time")
    if "run_id" not in holder:
        raise HTTPException(status_code=500,
                            detail=reg.get("error") or "pipeline failed before creating a run")
    return {"run_id": holder["run_id"]}


@app.get("/api/generate/{run_id}/progress")
def generation_progress(run_id: str) -> dict:
    with _progress_lock:
        reg = PROGRESS.get(run_id)
        if reg is not None:
            stage_state = dict(reg["stage_state"])
            done, error, summary = reg["done"], reg["error"], reg["summary"]
            expects_reading_page = reg.get("expects_reading_page", True)
            pct = 1.0 if (done and not error) else _fraction(stage_state, expects_reading_page)
            return {"stages": _stage_list(stage_state, expects_reading_page), "pct": pct,
                    "done": done, "error": error, "summary": summary}

    # Fallback: a run that finished before this process started tracking it
    # (server restart, or created by the CLI / another surface) still opens.
    run_path = _run_dir(run_id) / "run.json"
    if run_path.exists():
        run_data = json.loads(run_path.read_text(encoding="utf-8"))
        totals = run_data.get("usage", {}).get("totals", {})
        expects_reading_page = bool(run_data.get("source_url"))
        weights = STAGE_WEIGHTS_WITH_URL if expects_reading_page else STAGE_WEIGHTS_NO_URL
        full_state = {key: "done" for key in weights}
        full_state.update({pipeline.asset_stage_key(a): "done" for a in pipeline.ASSET_ORDER})
        full_state.update({pipeline.critic_stage_key(a): "done" for a in pipeline.ASSET_ORDER})
        return {"stages": _stage_list(full_state, expects_reading_page), "pct": 1.0,
                "done": True, "error": None,
                "summary": {"duration_s": run_data.get("duration_s"),
                            "tokens": totals.get("total_tokens"),
                            "cost_usd": totals.get("cost_usd_estimate")}}
    raise HTTPException(status_code=404, detail=f"no generation found for '{run_id}'")


# ---------- review ----------

@app.post("/api/runs/{run_id}/review")
def review_run(run_id: str, body: ReviewBody) -> dict:
    """Batch apply: variant statuses are informational (persisted, never
    gate export); any comment (or a disapproved variant with none) triggers
    exactly one regenerate_with_feedback call per affected asset.

    Regenerating an asset clears its variant_status entirely: old
    approve/disapprove labels were about content that no longer exists, so
    they never survive onto the new versions."""
    run = _load_run_json(run_id)
    run_dir = _run_dir(run_id)
    overrides = _run_overrides(run, run_id)
    brief, strategy = run["brief"], run["strategy"]
    variant_status: dict = run.get("variant_status", {})
    # Regeneration keeps the run's own quality/speed profile — the level the
    # operator originally picked for this campaign, not the current default.
    run_profile = (run.get("profile") or {}).get("level")

    by_asset: dict[str, list[ReviewItem]] = {}
    for item in body.items:
        by_asset.setdefault(item.asset_type, []).append(item)

    regenerated: list[str] = []
    for asset_type, items in by_asset.items():
        idx = _asset_index(run, asset_type)
        incoming_statuses: dict[str, str] = {}
        feedback_lines: list[str] = []

        for item in items:
            key = str(item.variant_index) if item.variant_index is not None else "asset"
            if item.status:
                incoming_statuses[key] = item.status
                _audit(run_id, {"event": "variant_status_set", "asset": asset_type,
                                "variant_index": item.variant_index, "status": item.status})

            comment = (item.comment or "").strip()
            if comment:
                if item.variant_index is not None:
                    feedback_lines.append(f"Variant {item.variant_index + 1}: {comment}")
                else:
                    feedback_lines.append(comment)
            elif item.status == "disapproved" and item.variant_index is not None:
                feedback_lines.append(
                    f"Replace variant {item.variant_index + 1} with a genuinely "
                    "different angle; keep the others")

        if feedback_lines:
            feedback_text = "\n".join(feedback_lines)
            record, _events = generate.regenerate_with_feedback(
                run["assets"][idx], feedback_text, brief, strategy,
                audit=lambda event: pipeline.append_audit(run_dir, event), overrides=overrides,
                profile=run_profile)
            run["assets"][idx] = record.model_dump()
            regenerated.append(asset_type)
            # RESET (item 5): new content invalidates every old variant label
            # for this asset — none of the incoming statuses above apply to
            # variants that no longer exist, so they're discarded too.
            variant_status[asset_type] = {}
            _audit(run_id, {"event": "variant_status_reset", "asset": asset_type})
        else:
            asset_statuses = variant_status.setdefault(asset_type, {})
            asset_statuses.update(incoming_statuses)

    run["variant_status"] = variant_status
    _save_run_json(run_id, run)
    return {"regenerated": regenerated, "run": run}


@app.post("/api/runs/{run_id}/assets/{asset_type}/approve")
def approve_asset(run_id: str, asset_type: str) -> dict:
    run = _load_run_json(run_id)
    idx = _asset_index(run, asset_type)
    run["assets"][idx]["status"] = "approved"
    _save_run_json(run_id, run)
    _audit(run_id, {"event": "approved", "asset": asset_type, "author": "human"})
    return {"run": run}


# ---------- export ----------

@app.post("/api/runs/{run_id}/export")
def export_run_endpoint(run_id: str):
    run = _load_run_json(run_id)
    missing = export.unapproved_assets(run)
    if missing:
        return JSONResponse(status_code=409, content={"missing": missing})

    paths = export.export_run(_run_dir(run_id))
    _audit(run_id, {"event": "exported", "files": [p.name for p in paths.values()]})
    files = [{"name": p.name, "url": f"/api/runs/{run_id}/export/{p.name}"} for p in paths.values()]
    response = {"files": files}
    warning = export.final_url_warning(run)
    if warning:
        response["warning"] = warning
    return response


@app.get("/api/runs/{run_id}/export/{filename}")
def download_export(run_id: str, filename: str):
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="invalid filename")
    path = _run_dir(run_id) / "export" / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"'{filename}' not found for run '{run_id}'")
    return FileResponse(path, filename=filename)


# ---------- audit ----------

@app.get("/api/runs/{run_id}/audit")
def get_audit(run_id: str) -> list[dict]:
    run_dir = _run_dir(run_id)
    audit_path = run_dir / "audit.jsonl"
    if not audit_path.exists():
        if not (run_dir / "run.json").exists():
            raise HTTPException(status_code=404, detail=f"run '{run_id}' not found")
        return []
    events = []
    for line in audit_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            events.append({"ts": None, "event": "unparseable_line", "raw": line})
    return events


# ---------- meta / transparency ----------

FLOW_MD = """\
1. **Input** — target page URL (+ optional short brief / one-pager). A non-Nebius \
domain switches the run to out-of-base mode.
2. **Knowledge** — base runs read the curated `kb/company_kb.json`; out-of-base runs \
build `adhoc_kb.json` from the provided page only, every claim marked as an assumption.
3. **Brief** — `prompts/brief.md` grounds offer, audience, master pain and proofs in \
the knowledge base.
4. **Strategy** — `prompts/strategy.md` sets three angles, the nurture cadence and \
channel notes.
5. **Generate** — the four assets (Google RSA, LinkedIn, nurture email, LP hero) from \
their prompts, honoring the schemas in `src/schemas.py`.
6. **Validate** — deterministic code (`src/validate.py`) enforces \
`config/platform_specs.yml`, `config/quality_rules.yml` and the evidence allowlist in \
`config/brand.yml`; errors trigger `prompts/regenerate.md` (max 2 attempts, then \
`needs_human_edit`).
7. **Review** — a human approves, requests changes or edits in the review UI; every \
decision is appended to the run's `audit.jsonl`.
8. **Export** — once every asset is approved: kit.md, kit.json and the Google Ads / \
LinkedIn CSVs, UTM taxonomy applied to every final URL.

Canonical definition of the agent — shared by the Claude Code skill, AGENTS.md CLIs \
and this pipeline: see `agent/PLAYBOOK.md` at the repo root."""

PROMPT_ORDER = ["brief.md", "strategy.md", "google_rsa.md", "linkedin.md",
               "nurture_email.md", "lp_hero.md", "regenerate.md"]


@app.get("/api/meta/quality-profiles")
def quality_profiles() -> dict:
    """Quality/speed dial options for the frontend slider — sourced live from
    config/models.yml (quality_speed_profiles + default_profile) rather than
    duplicated in code, so the slider's labels can never drift from the
    config that actually drives generation."""
    config = llm._models_config()
    profiles = config.get("quality_speed_profiles", {}) or {}
    levels = sorted(profiles, key=int)
    return {
        "levels": [{"level": level, "label": profiles[level].get("label", level)}
                   for level in levels],
        "default_level": str(config.get("default_profile", "4")),
    }


@app.get("/api/meta/how-it-works")
def how_it_works() -> dict:
    prompts_dir = ROOT / "prompts"
    prompt_names = sorted(
        (p.name for p in prompts_dir.glob("*.md")),
        key=lambda n: (PROMPT_ORDER.index(n) if n in PROMPT_ORDER else len(PROMPT_ORDER), n))
    prompts = {name: (prompts_dir / name).read_text(encoding="utf-8") for name in prompt_names}

    platform_specs_yaml = (ROOT / "config" / "platform_specs.yml").read_text(encoding="utf-8")
    quality_rules_yaml = (ROOT / "config" / "quality_rules.yml").read_text(encoding="utf-8")
    brand_yaml = (ROOT / "config" / "brand.yml").read_text(encoding="utf-8")
    brand_data = yaml.safe_load(brand_yaml) or {}

    kb_claims = [
        {"claim": c.get("claim", ""), "source": c.get("source", ""),
         "url": c.get("url", ""), "assumption": False}
        for c in brand_data.get("allowed_claims", [])
    ]

    return {
        "flow_md": FLOW_MD,
        "prompts": prompts,
        "platform_specs_yaml": platform_specs_yaml,
        "quality_rules_yaml": quality_rules_yaml,
        "brand_yaml": brand_yaml,
        "kb_claims": kb_claims,
    }


# ---------- one-pager upload ----------

@app.post("/api/upload-onepager")
async def upload_onepager(file: UploadFile = File(...), live: bool = Query(False)) -> dict:
    """.txt/.md read directly; .pdf/.docx go through Context.dev Parse and
    therefore need live=true (no fixture layer for ad-hoc operator uploads)."""
    suffix = Path(file.filename or "").suffix.lower().lstrip(".")
    data = await file.read()

    if suffix in ("txt", "md"):
        text = data.decode("utf-8", errors="replace")
    elif suffix in ("pdf", "docx"):
        if not live:
            raise HTTPException(
                status_code=400,
                detail="PDF/DOCX extraction needs live=true — attach .txt/.md or enable live mode.")
        try:
            text = contextdev.parse_document(data, suffix)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not read {file.filename}: {exc}")
    else:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type .{suffix} — attach .txt/.md (or .pdf/.docx with live=true).")

    return {"text": text[:MAX_UPLOAD_CHARS]}


# ---------- frontend (production) ----------
# Registered last: Starlette matches routes in registration order, so every
# /api/* route above always wins before this catch-all is even considered.

if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
else:
    @app.get("/")
    def root_no_frontend() -> dict:
        return {"message": "frontend not built — run: cd frontend && npm install && npm run build"}
