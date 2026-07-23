"""Streamlit review UI — one page. Generate a campaign, review each asset as a
platform mockup, approve / request changes / edit, then export the campaign kit.
Run: streamlit run app.py"""

import base64
import json
import queue
import re
import threading
import time
from datetime import datetime, timezone
from html import escape as _esc
from pathlib import Path
from urllib.parse import urlparse

import streamlit as st
import yaml
from pydantic import ValidationError

from src import contextdev, export, generate, pipeline, validate
from src.schemas import AssetRecord

ROOT = Path(__file__).resolve().parent
RUNS_DIR = ROOT / "runs"
ICON_PATH = ROOT / "assets" / "brand" / "nebius-academy-icon.png"

# Nebius Academy identity (kb/brand_palette.json — Brand API extraction).
PRIMARY = "#7554c4"        # Fuchsia Blue
PRIMARY_SOFT = "#ac9cdc"   # Violet Velvet
DEEP_BLUE = "#1f2784"      # St. Patrick's Blue
MUTED = "#9b93ad"          # secondary text on the dark theme
SURFACE = "#17131f"        # matches secondaryBackgroundColor in config.toml

FOLD_LIMIT = 150           # LinkedIn mobile "see more" fold (platform_specs.yml)

ASSET_LABELS = {
    "google_rsa": "Google Search — Responsive Search Ads",
    "linkedin": "LinkedIn — Sponsored Content",
    "nurture_email": "Nurture Email — touch 1",
    "lp_hero": "Landing Page Hero",
}
SHORT_LABELS = {
    "google_rsa": "Google RSA",
    "linkedin": "LinkedIn",
    "nurture_email": "Nurture email",
    "lp_hero": "LP hero",
}

st.set_page_config(
    page_title="Campaign Kit — Review",
    page_icon=str(ICON_PATH) if ICON_PATH.exists() else None,
    layout="wide",
)

# Review comment fields queued for clearing (flag set after a review is
# applied; keys must be cleared before their widgets are instantiated).
for _t in st.session_state.pop("clear_review", []):
    st.session_state.pop(f"review_{_t}", None)

# Minimal, stable CSS: only our own chip/pill/header classes — no Streamlit
# internal selectors (those break between versions).
st.markdown("""
<style>
.ck-pill { display:inline-block; padding:2px 12px; border-radius:999px;
           font-size:0.72rem; font-weight:600; letter-spacing:0.4px;
           vertical-align:middle; white-space:nowrap; }
.ck-chip { display:inline-block; padding:0 7px; border-radius:6px;
           font-size:0.72rem; font-family:ui-monospace,monospace;
           margin-left:6px; vertical-align:middle; }
.ck-header { display:flex; align-items:center; gap:14px; }
.ck-header img { border-radius:10px; display:block; }
.ck-header h1 { margin:0; padding:0; font-size:1.85rem; line-height:1.15; }
.ck-sub { margin:4px 0 0 0; font-size:0.9rem; }
.ck-mock { border:1px solid rgba(255,255,255,0.07); border-radius:12px;
           background:#17131f; padding:16px 18px; max-width:600px;
           margin:6px 0 10px 0; }
</style>
""", unsafe_allow_html=True)


# ---------- brand helpers (pills, chips, logo) ----------

def _icon_data_uri() -> str | None:
    """Local icon as a data URI — the demo never depends on the network."""
    if not ICON_PATH.exists():
        return None
    encoded = base64.b64encode(ICON_PATH.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


ICON_URI = _icon_data_uri()

STATUS_PILLS = {
    "ready_for_review": ("ready for review", PRIMARY_SOFT, "rgba(172,156,220,0.16)"),
    "approved": ("approved", "#4ade80", "rgba(74,222,128,0.13)"),
    "needs_human_edit": ("needs human edit", "#fbbf24", "rgba(251,191,36,0.13)"),
}

CHIP_COLORS = {
    "ok": ("#4ade80", "rgba(74,222,128,0.12)"),
    "warn": ("#fbbf24", "rgba(251,191,36,0.14)"),
    "err": ("#f87171", "rgba(248,113,113,0.14)"),
}


def pill(label: str, color: str, background: str, title: str = "") -> str:
    title_attr = f" title='{_esc(title)}'" if title else ""
    return (f"<span class='ck-pill'{title_attr} style='color:{color};"
            f"background:{background};border:1px solid {color}55'>{label}</span>")


def status_pill(status: str) -> str:
    label, color, background = STATUS_PILLS.get(
        status, (status, "#f0eef6", "rgba(240,238,246,0.10)"))
    return pill(label, color, background)


def char_chip(text: str, limit: int, soft: int | None = None) -> str:
    """Inline character counter. `limit` mirrors the validator's error bound;
    `soft` (where platform_specs.yml defines one) marks the warn zone — same
    semantics as the validator, so chips never contradict the issues list."""
    n = len(text)
    if n > limit:
        state = "err"
    elif soft is not None and n > soft:
        state = "warn"
    else:
        state = "ok"
    color, background = CHIP_COLORS[state]
    return (f"<span class='ck-chip' style='color:{color};background:{background}'>"
            f"{n}/{soft or limit}</span>")


def fold_badge(intro: str) -> str:
    """Does a sentence end at or before the 150-char mobile fold? Same rule the
    validator's fold check enforces — this badge only mirrors it visually."""
    ok = len(intro) <= FOLD_LIMIT or re.search(r"[.!?…]", intro[:FOLD_LIMIT]) is not None
    if ok:
        return pill("fold ✓", "#4ade80", "rgba(74,222,128,0.13)",
                    title="A sentence ends before the 150-character mobile fold")
    return pill("fold ✗", "#f87171", "rgba(248,113,113,0.14)",
                title="No sentence ends before the 150-character mobile fold")


# ---------- state helpers (all state lives in st.session_state) ----------

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def list_runs() -> list[str]:
    if not RUNS_DIR.exists():
        return []
    return sorted((d.name for d in RUNS_DIR.iterdir()
                   if d.is_dir() and (d / "run.json").exists()), reverse=True)


def run_meta(run_id: str) -> dict:
    """Lightweight run.json read for selector labels and default selection."""
    try:
        return json.loads((RUNS_DIR / run_id / "run.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def run_label(run_id: str) -> str:
    """Human-readable selector label, e.g. '23 Jul 18:41 · example.com · out-of-base'.
    The selectbox value stays the raw run id — this only affects display."""
    try:
        when = datetime.strptime(run_id, "%Y%m%d-%H%M%S").strftime("%d %b %H:%M")
    except ValueError:
        when = run_id
    meta = run_meta(run_id)
    source = meta.get("source_url") or pipeline.DEFAULT_URL
    domain = urlparse(source).netloc or source
    label = f"{when} · {domain}"
    if meta.get("out_of_base"):
        label += " · out-of-base"
    return label


def load_run(run_id: str) -> None:
    run_dir = RUNS_DIR / run_id
    st.session_state.run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    st.session_state.run_dir = str(run_dir)


def save_run() -> None:
    run_dir = Path(st.session_state.run_dir)
    (run_dir / "run.json").write_text(
        json.dumps(st.session_state.run, ensure_ascii=False, indent=2), encoding="utf-8")


def audit(event: dict) -> None:
    pipeline.append_audit(Path(st.session_state.run_dir), event)


def asset_index(asset_type: str) -> int:
    for i, record in enumerate(st.session_state.run["assets"]):
        if record["type"] == asset_type:
            return i
    raise KeyError(asset_type)


def run_overrides() -> dict:
    """Regeneration context for the loaded run: out-of-base runs use their own
    ad-hoc claims (stored next to run.json), base runs use brand.yml."""
    run = st.session_state.run
    if not run.get("out_of_base"):
        return {}
    adhoc_file = Path(st.session_state.run_dir) / "adhoc_kb.json"
    claims = json.loads(adhoc_file.read_text(encoding="utf-8"))["claims"]
    return generate.build_overrides(True, run.get("source_url", ""), claims)


# ---------- progress modal machinery (thread-safe via a queue) ----------
# pipeline.run_pipeline fires on_stage/progress callbacks from a worker thread
# and its executor threads. Callbacks only enqueue events; every Streamlit
# call happens on the script thread, in the paint loop below.

# Phase weights for the progress bar (sum = 1.0). LLM stages dominate a run;
# the four assets generate in parallel and are the longest block (0.12 each).
STAGE_WEIGHTS = {"knowledge": 0.10, "brief": 0.16, "strategy": 0.16,
                 "validation": 0.03, "save": 0.07}
ASSETS_WEIGHT = 0.48


def _drain(events: queue.Queue, stage_state: dict, log_lines: list) -> bool:
    changed = False
    try:
        while True:
            kind, a, b = events.get_nowait()
            changed = True
            if kind == "stage":
                stage_state[a] = b
            else:
                log_lines.append(a)
    except queue.Empty:
        pass
    return changed


def _rows_markdown(rows: list[tuple[str, str]]) -> str:
    parts = []
    for state, label in rows:
        if state == "done":
            parts.append(f":green[✓] {label}")
        elif state == "active":
            parts.append(f"⏳ **{label}**")
        else:
            parts.append(f":gray[○ {label}]")
    return "  \n".join(parts)


def _gen_rows(stage_state: dict) -> list[tuple[str, str]]:
    """Layman-friendly checklist. 'Reading the page' and 'Building knowledge'
    both ride the pipeline's single knowledge stage; the 4 asset stages
    collapse into one aggregate 'Writing assets (n/4)' row."""
    know = stage_state.get("knowledge")
    rows = [
        ("done" if know == "done" else "active" if know == "start" else "todo",
         "Reading the page"),
        ("done" if know == "done" else "todo", "Building knowledge"),
    ]
    for key, label in (("brief", "Campaign brief"), ("strategy", "Message strategy")):
        state = stage_state.get(key)
        rows.append(("done" if state == "done"
                     else "active" if state == "start" else "todo", label))
    total = len(pipeline.ASSET_ORDER)
    done = sum(1 for a in pipeline.ASSET_ORDER if stage_state.get(a) == "done")
    if done == total:
        rows.append(("done", f"Writing assets ({total}/{total})"))
    elif any(a in stage_state for a in pipeline.ASSET_ORDER):
        rows.append(("active", f"Writing assets… ({done}/{total} done)"))
    else:
        rows.append(("todo", "Writing assets"))
    for key, label in (("validation", "Validating"), ("save", "Saved")):
        state = stage_state.get(key)
        rows.append(("done" if state == "done"
                     else "active" if state == "start" else "todo", label))
    return rows


def _gen_fraction(stage_state: dict) -> float:
    """Full weight for done phases, half credit while one runs; assets accrue
    per completed asset."""
    total = 0.0
    for key, weight in STAGE_WEIGHTS.items():
        state = stage_state.get(key)
        if state == "done":
            total += weight
        elif state == "start":
            total += weight / 2
    per_asset = ASSETS_WEIGHT / len(pipeline.ASSET_ORDER)
    for asset in pipeline.ASSET_ORDER:
        state = stage_state.get(asset)
        if state == "done":
            total += per_asset
        elif state == "start":
            total += per_asset / 2
    return min(total, 1.0)


def _paint_loop(worker: threading.Thread, events: queue.Queue,
                rows_fn, fraction_fn, text_fn) -> None:
    """Wait for the worker while painting progress on the script thread."""
    bar = st.progress(0.0, text="Starting…")
    steps_slot = st.empty()
    log_slot = st.empty()
    stage_state: dict[str, str] = {}
    log_lines: list[str] = []
    steps_slot.markdown(_rows_markdown(rows_fn(stage_state)))
    started = time.monotonic()
    worker.start()
    last_paint = 0.0
    while True:
        changed = _drain(events, stage_state, log_lines)
        now = time.monotonic()
        if changed or now - last_paint > 0.5:
            last_paint = now
            rows = rows_fn(stage_state)
            active = next((label for state, label in rows if state == "active"), None)
            bar.progress(fraction_fn(stage_state),
                         text=text_fn(active, int(now - started)))
            steps_slot.markdown(_rows_markdown(rows))
            if log_lines:
                log_slot.caption(log_lines[-1])
        if not worker.is_alive() and events.empty():
            break
        time.sleep(0.12)
    worker.join()
    _drain(events, stage_state, log_lines)
    bar.progress(fraction_fn(stage_state),
                 text=text_fn(None, int(time.monotonic() - started)))
    steps_slot.markdown(_rows_markdown(rows_fn(stage_state)))


@st.dialog("Generating campaign", width="large")
def generation_dialog(request: dict) -> None:
    events: queue.Queue = queue.Queue()
    outcome: dict = {}

    def on_stage(stage: str, state: str) -> None:
        events.put(("stage", stage, state))

    def on_log(message) -> None:
        events.put(("log", str(message), ""))

    def work() -> None:
        try:
            outcome["run_dir"] = pipeline.run_pipeline(
                live=request["live"], url=request["url"],
                short_brief=request["short_brief"],
                progress=on_log, on_stage=on_stage)
        except Exception as exc:  # surfaced on the script thread below
            outcome["error"] = exc

    worker = threading.Thread(target=work, daemon=True)
    _paint_loop(
        worker, events, _gen_rows, _gen_fraction,
        lambda active, secs: f"{active or 'Working'} · {secs}s")

    error = outcome.get("error")
    if error is not None:
        st.error(f"Generation failed: {error}")
        return

    run_dir = outcome["run_dir"]
    load_run(run_dir.name)
    meta = st.session_state.run
    totals = meta.get("usage", {}).get("totals", {})
    st.success(f"Campaign generated in {meta.get('duration_s', '?')}s · "
               f"{totals.get('total_tokens', '?')} tokens · "
               f"~${totals.get('cost_usd_estimate', '?')} estimated")
    st.button("View results", key="view_results", type="primary")
    # Any click closes the dialog (next run doesn't reopen it) — results below.


@st.dialog("Applying your review", width="large")
def review_dialog(comments: dict[str, str]) -> None:
    """Regenerate only the commented assets, sequentially, with progress.
    Everything session-bound is captured here, on the script thread — the
    worker never touches st.session_state."""
    run = st.session_state.run
    run_dir = Path(st.session_state.run_dir)
    overrides = run_overrides()
    brief, strategy = run["brief"], run["strategy"]
    records = {t: dict(run["assets"][asset_index(t)]) for t in comments}
    audit_fn = lambda event: pipeline.append_audit(run_dir, event)

    events: queue.Queue = queue.Queue()
    outcome: dict = {}

    def work() -> None:
        try:
            updated = {}
            for asset_type, text in comments.items():
                events.put(("stage", asset_type, "start"))
                record, _ = generate.regenerate_with_feedback(
                    records[asset_type], text, brief, strategy,
                    audit=audit_fn, overrides=overrides)
                updated[asset_type] = record
                events.put(("stage", asset_type, "done"))
            outcome["updated"] = updated
        except Exception as exc:
            outcome["error"] = exc

    order = list(comments)
    total = len(order)

    def rows_fn(stage_state: dict) -> list[tuple[str, str]]:
        rows = []
        for asset_type in order:
            state = stage_state.get(asset_type)
            rows.append(("done" if state == "done"
                         else "active" if state == "start" else "todo",
                         f"{SHORT_LABELS[asset_type]} — “{comments[asset_type][:60]}”"))
        return rows

    def fraction_fn(stage_state: dict) -> float:
        done = sum(1 for t in order if stage_state.get(t) == "done")
        active = sum(1 for t in order if stage_state.get(t) == "start")
        return min((done + active * 0.5) / total, 1.0)

    def text_fn(active, secs) -> str:
        return f"Applying your review… · {secs}s"

    worker = threading.Thread(target=work, daemon=True)
    _paint_loop(worker, events, rows_fn, fraction_fn, text_fn)

    error = outcome.get("error")
    if error is not None:
        st.error(f"Review failed: {error}")
        return

    for asset_type, record in outcome["updated"].items():
        run["assets"][asset_index(asset_type)] = record.model_dump()
    save_run()
    st.session_state.clear_review = order  # empty the comment boxes next run
    st.success(f"Review applied — {total} asset(s) regenerated and revalidated.")
    st.button("Back to review", key="close_review", type="primary")


# ---------- "How it works" (read-only transparency dialog) ----------

def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


@st.dialog("How it works", width="large")
def how_it_works_dialog() -> None:
    run = st.session_state.get("run")
    st.caption("Read-only: the flow, prompts, rules and evidence behind a run. "
               "By design, editing happens in the files themselves (config/, "
               "prompts/, kb/) — one source of truth shared by every surface, "
               "never forked in the UI.")
    flow_tab, prompts_tab, rules_tab, kb_tab, audit_tab = st.tabs(
        ["Flow", "Prompts", "Rules & specs", "Knowledge base", "Audit trail"])

    with flow_tab:
        st.markdown(
            "1. **Input** — target page URL (+ optional short brief / one-pager). "
            "A non-Nebius domain switches the run to out-of-base mode.\n"
            "2. **Knowledge** — base runs read the curated `kb/company_kb.json`; "
            "out-of-base runs build `adhoc_kb.json` from the provided page only, "
            "every claim marked as an assumption.\n"
            "3. **Brief** — `prompts/brief.md` grounds offer, audience, master pain "
            "and proofs in the knowledge base.\n"
            "4. **Strategy** — `prompts/strategy.md` sets three angles, the nurture "
            "cadence and channel notes.\n"
            "5. **Generate** — the four assets (Google RSA, LinkedIn, nurture email, "
            "LP hero) from their prompts, honoring the schemas in `src/schemas.py`.\n"
            "6. **Validate** — deterministic code (`src/validate.py`) enforces "
            "`config/platform_specs.yml`, `config/quality_rules.yml` and the evidence "
            "allowlist in `config/brand.yml`; errors trigger `prompts/regenerate.md` "
            "(max 2 attempts, then `needs_human_edit`).\n"
            "7. **Review** — a human approves, requests changes or edits on this page; "
            "every decision is appended to the run's `audit.jsonl`.\n"
            "8. **Export** — once every asset is approved: kit.md, kit.json and the "
            "Google Ads / LinkedIn CSVs, UTM taxonomy applied to every final URL."
        )
        st.markdown("Canonical definition of the agent — shared by the Claude Code "
                    "skill, AGENTS.md CLIs and this pipeline: see `agent/PLAYBOOK.md` "
                    "at the repo root.")

    with prompts_tab:
        PROMPT_ORDER = ["brief.md", "strategy.md", "google_rsa.md", "linkedin.md",
                        "nurture_email.md", "lp_hero.md", "regenerate.md"]
        prompts_dir = ROOT / "prompts"
        prompt_names = sorted(
            (p.name for p in prompts_dir.glob("*.md")),
            key=lambda n: (PROMPT_ORDER.index(n) if n in PROMPT_ORDER
                           else len(PROMPT_ORDER), n))
        if not prompt_names:
            st.caption("No prompt files found under prompts/.")
        else:
            chosen_prompt = st.selectbox("Prompt file (pipeline order)", prompt_names,
                                         key="inside_prompt_file")
            prompt_text = _read_text(prompts_dir / chosen_prompt)
            if prompt_text is None:
                st.caption(f"Could not read prompts/{chosen_prompt}.")
            else:
                st.caption(f"prompts/{chosen_prompt} — verbatim from disk, rendered as markdown.")
                with st.container(border=True):
                    st.markdown(prompt_text)

    with rules_tab:
        spec_tabs = st.tabs(["platform_specs.yml", "quality_rules.yml", "brand.yml"])
        with spec_tabs[0]:
            st.caption("Per-channel limits and platform policies — character counting "
                       "is code, not LLM. Level 'error' blocks the asset; 'warn' surfaces here.")
            specs_text = _read_text(ROOT / "config" / "platform_specs.yml")
            if specs_text is None:
                st.caption("config/platform_specs.yml not found.")
            else:
                st.code(specs_text, language="yaml")
        with spec_tabs[1]:
            st.caption("Copy-quality rules: AI-slop blocklist, vague-claim triggers, "
                       "sensationalism bans, evidence policy, single-CTA policy.")
            rules_text = _read_text(ROOT / "config" / "quality_rules.yml")
            if rules_text is None:
                st.caption("config/quality_rules.yml not found.")
            else:
                st.code(rules_text, language="yaml")
        with spec_tabs[2]:
            brand_text = _read_text(ROOT / "config" / "brand.yml")
            if brand_text is None:
                st.caption("config/brand.yml not found.")
            else:
                try:
                    brand_data = yaml.safe_load(brand_text)
                except yaml.YAMLError:
                    brand_data = None
                if isinstance(brand_data, dict) and brand_data.get("allowed_claims"):
                    allowed = brand_data["allowed_claims"]
                    st.markdown(f"**allowed_claims** — the only evidence usable in copy "
                                f"({len(allowed)} claims, each with its literal source):")
                    st.dataframe(
                        [{"claim": c.get("claim", ""), "source": c.get("source", ""),
                          "url": c.get("url", "")} for c in allowed],
                        hide_index=True, width="stretch",
                        column_config={"url": st.column_config.LinkColumn("url")})
                    st.markdown("**Voice, positioning, prohibitions, offer, persona:**")
                    rest = {k: v for k, v in brand_data.items() if k != "allowed_claims"}
                    st.code(yaml.safe_dump(rest, sort_keys=False, allow_unicode=True,
                                           width=88), language="yaml")
                else:
                    st.code(brand_text, language="yaml")

    with kb_tab:
        if run is None:
            st.caption("Load a run to see the knowledge base it used.")
        else:
            if run.get("out_of_base"):
                kb_file = Path(st.session_state.run_dir) / "adhoc_kb.json"
                kb_label = "ad-hoc KB built from the provided page (stored with the run)"
            else:
                kb_file = ROOT / "kb" / "company_kb.json"
                kb_label = "curated Nebius Academy KB"
            if not kb_file.exists():
                st.caption(f"Knowledge base file not found: {kb_file}")
            else:
                try:
                    kb_data = json.loads(kb_file.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    kb_data = None
                    st.caption(f"Could not parse {kb_file.name}: {exc}")
                if kb_data is not None:
                    kb_claims = kb_data.get("claims", [])
                    if run.get("out_of_base"):
                        st.markdown(":orange-badge[assumption] Out-of-base run — every claim "
                                    "comes from the provided page only and is treated as an "
                                    "assumption, never mixed with brand.yml claims.")
                    st.caption(f"{kb_label} — {kb_file.name} — {len(kb_claims)} claims.")
                    if run.get("out_of_base"):
                        kb_rows = [{"assumption": "assumption" if c.get("assumption") else "—",
                                    "claim": c.get("claim", ""), "source": c.get("source", ""),
                                    "url": c.get("url", "")} for c in kb_claims]
                    else:
                        kb_rows = [{"claim": c.get("claim", ""), "source": c.get("source", ""),
                                    "url": c.get("url", "")} for c in kb_claims]
                    st.dataframe(kb_rows, hide_index=True, width="stretch",
                                 column_config={"url": st.column_config.LinkColumn("url")})

    with audit_tab:
        if run is None:
            st.caption("Load a run to see its audit trail.")
        else:
            audit_file = Path(st.session_state.run_dir) / "audit.jsonl"
            if not audit_file.exists():
                st.caption("No audit.jsonl found for this run.")
            else:
                audit_rows = []
                for line in audit_file.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)
                    except json.JSONDecodeError:
                        audit_rows.append({"when (UTC)": "?", "event": "unparseable line",
                                           "details": line})
                        continue
                    extras = {k: v for k, v in entry.items() if k not in ("ts", "event")}
                    audit_rows.append({
                        "when (UTC)": str(entry.get("ts", "?")),
                        "event": str(entry.get("event", "?")),
                        "details": " · ".join(
                            f"{k}: {json.dumps(v, ensure_ascii=False)}"
                            if isinstance(v, (dict, list)) else f"{k}: {v}"
                            for k, v in extras.items()),
                    })
                st.caption(f"runs/{run['run_id']}/audit.jsonl — append-only, chronological "
                           f"({len(audit_rows)} events).")
                st.dataframe(audit_rows, hide_index=True, width="stretch")


# ---------- attachment handling (dumb-proof one-pager input) ----------

def attachment_text(uploaded, live: bool) -> tuple[str | None, str | None]:
    """Returns (text, error). .txt/.md read directly; .pdf/.docx go through
    the Context.dev Parse API and therefore need Live extraction ON."""
    if uploaded is None:
        return None, None
    suffix = Path(uploaded.name).suffix.lower().lstrip(".")
    if suffix in ("txt", "md"):
        return uploaded.getvalue().decode("utf-8", errors="replace"), None
    if suffix in ("pdf", "docx"):
        if not live:
            return None, ("PDF/DOCX extraction needs **Live extraction** — "
                          "attach .txt/.md or enable it.")
        try:
            with st.spinner(f"Reading {uploaded.name}…"):
                return contextdev.parse_document(uploaded.getvalue(), suffix), None
        except Exception as exc:
            return None, f"Could not read {uploaded.name}: {exc}"
    return None, (f"Unsupported file type .{suffix} — attach .txt/.md "
                  "(or .pdf/.docx with Live extraction).")


def compose_short_brief(typed: str, uploaded, attached_text: str | None) -> str | None:
    parts = []
    if typed.strip():
        parts.append(typed.strip())
    if attached_text:
        # Cap pathological attachments — this feeds an LLM prompt directly.
        parts.append(f"[Attached one-pager: {uploaded.name}]\n{attached_text[:8000]}")
    return "\n\n".join(parts) or None


# ---------- sidebar: brand, inputs, run selector, status ----------

def render_status_checklist() -> None:
    """Sidebar 'Status': per-asset review state for the loaded run."""
    if "run" not in st.session_state:
        st.caption("No run loaded yet.")
        return
    lines = []
    for record in st.session_state.run["assets"]:
        errors = sum(1 for i in record["issues"] if i["level"] == "error")
        label = SHORT_LABELS[record["type"]]
        if record["status"] == "approved":
            lines.append(f":green[✓] {label} — approved")
        elif record["status"] == "needs_human_edit":
            suffix = f" ({errors} errors)" if errors else ""
            lines.append(f":orange[!] {label} — needs edit{suffix}")
        else:
            lines.append(f":violet[○] {label} — ready for review")
    st.markdown("  \n".join(lines))


with st.sidebar:
    _logo_tag = (f"<img src='{ICON_URI}' width='26' height='26' alt='' "
                 f"style='border-radius:7px'>" if ICON_URI else "")
    st.markdown(
        f"<div style='display:flex;align-items:center;gap:10px'>{_logo_tag}"
        f"<span style='font-weight:700;font-size:1.05rem'>Campaign Kit</span></div>"
        f"<div style='color:{MUTED};font-size:0.75rem;margin-top:3px'>"
        f"Nebius Academy</div>",
        unsafe_allow_html=True,
    )
    st.divider()

    st.subheader("Inputs")
    target_url = st.text_input("Target page URL", value=pipeline.DEFAULT_URL,
                               help="A non-Nebius domain switches to out-of-base "
                                    "mode: ad-hoc knowledge from that page, all "
                                    "claims treated as assumptions.")
    short_brief = st.text_area("Short brief (optional)", height=90,
                               placeholder="Extra context for the brief stage — "
                                           "offer emphasis, region, timing...")
    one_pager = st.file_uploader("Attach a one-pager (optional)",
                                 type=["txt", "md", "pdf", "docx"],
                                 help="Its text is added to the short brief. "
                                      ".txt/.md are read directly; .pdf/.docx "
                                      "need Live extraction.")
    live_mode = st.toggle("Live extraction", value=False,
                          help="On: scrape pages and parse attachments live via "
                               "Context.dev. Off: cached page fixtures; "
                               "attachments limited to .txt/.md. "
                               "LLM calls are always real.")
    if (one_pager is not None and not live_mode
            and Path(one_pager.name).suffix.lower() in (".pdf", ".docx")):
        st.warning("PDF/DOCX extraction needs **Live extraction** — "
                   "attach .txt/.md or enable it.")
    if st.button("Generate campaign", key="generate", type="primary", width="stretch"):
        attached, attach_error = attachment_text(one_pager, live_mode)
        if attach_error:
            st.warning(attach_error)
        else:
            generation_dialog({
                "url": target_url,
                "short_brief": compose_short_brief(short_brief, one_pager, attached),
                "live": live_mode,
            })

    st.divider()
    st.subheader("Review queue")
    available_runs = list_runs()
    if available_runs:
        # Any run opens here — including runs created by other surfaces
        # (the agent pack). Default is the most recent on-brand run;
        # out-of-base test runs only win when no base run exists.
        current = st.session_state.get("run", {}).get("run_id")
        if current in available_runs:
            index = available_runs.index(current)
        else:
            index = next((i for i, rid in enumerate(available_runs)
                          if not run_meta(rid).get("out_of_base")), 0)
        selected = st.selectbox("Run", available_runs, index=index,
                                format_func=run_label)
        if selected != current:
            load_run(selected)
    else:
        st.caption("No runs yet — click Generate campaign.")

    st.divider()
    st.subheader("Status")
    render_status_checklist()


# ---------- header ----------

header_left, header_right = st.columns([0.82, 0.18], vertical_alignment="center")
with header_left:
    _logo_tag = f"<img src='{ICON_URI}' width='42' height='42' alt=''>" if ICON_URI else ""
    st.markdown(
        f"<div class='ck-header'>{_logo_tag}<h1>Campaign Kit</h1></div>"
        f"<p class='ck-sub' style='color:{MUTED}'>AI campaign production for "
        f"<span style='color:{PRIMARY_SOFT};font-weight:600'>Nebius Academy</span>"
        f" — generated, validated, human-approved</p>",
        unsafe_allow_html=True,
    )
with header_right:
    if st.button("How it works", key="how_it_works", width="stretch"):
        how_it_works_dialog()

if "run" not in st.session_state:
    st.info("No run loaded. Use **Generate campaign** in the sidebar, "
            "or select an existing run.")
    st.stop()

run = st.session_state.run
if run["mode"] == "live":
    mode_pill = pill("REAL RUN", "#f87171", "rgba(248,113,113,0.14)")
else:
    mode_pill = pill("CACHED SCRAPE · LIVE LLM", PRIMARY_SOFT, "rgba(172,156,220,0.16)")
st.markdown(f"Run **{run['run_id']}** &nbsp; {mode_pill}", unsafe_allow_html=True)
st.caption(f"Offer: {run['brief']['offer']} · Audience: {run['brief']['audience'][:120]}")

if run.get("out_of_base"):
    adhoc_file = Path(st.session_state.run_dir) / "adhoc_kb.json"
    claim_count = len(json.loads(adhoc_file.read_text(encoding="utf-8"))["claims"]) \
        if adhoc_file.exists() else 0
    st.warning(f"**Out-of-base input** — claims sourced only from the provided page "
               f"({run.get('source_url', '?')}); all {claim_count} claims treated as assumptions.")

RUN_DOMAIN = urlparse(run.get("source_url", "")).netloc or "academy.nebius.com"


# ---------- platform mockups (primary view per asset) ----------
# Stable inline HTML/CSS only — no Streamlit internal selectors. All copy is
# escaped; palette from kb/brand_palette.json; logo is the local file.

def _avatar_tag(size: int, radius: int = 8) -> str:
    if not ICON_URI:
        return (f"<div style='width:{size}px;height:{size}px;border-radius:{radius}px;"
                f"background:{PRIMARY}'></div>")
    return (f"<img src='{ICON_URI}' width='{size}' height='{size}' alt='' "
            f"style='border-radius:{radius}px'>")


def mock_google(record: dict) -> None:
    for vi, variant in enumerate(record["content"]["variants"], 1):
        hooks = variant.get("hook_headlines") or [""]
        args_ = variant.get("argument_headlines") or [""]
        descriptions = variant.get("descriptions") or [""]
        title = f"{hooks[0]} | {args_[0]}".strip(" |")
        paths = [p for p in variant.get("paths", []) if p]
        url_line = RUN_DOMAIN + ("".join(f" › {_esc(p)}" for p in paths))
        st.caption(f"Variant {vi} — {variant.get('core_angle', '')} · "
                   "as served (headline 1 + 2, description 1)")
        st.markdown(
            f"<div class='ck-mock'>"
            f"<div style='display:flex;align-items:center;gap:10px'>"
            f"{_avatar_tag(26, 13)}"
            f"<div><div style='font-size:0.85rem'>Nebius Academy</div>"
            f"<div style='font-size:0.75rem;color:{MUTED}'>{url_line}</div></div></div>"
            f"<div style='font-size:0.78rem;font-weight:700;margin-top:8px'>Sponsored</div>"
            f"<div style='color:#a8c7fa;font-size:1.15rem;font-weight:500;"
            f"margin:2px 0 4px 0'>{_esc(title)}</div>"
            f"<div style='color:#c9c4d6;font-size:0.85rem'>{_esc(descriptions[0])}</div>"
            f"</div>",
            unsafe_allow_html=True,
        )


def mock_linkedin(record: dict) -> None:
    for vi, variant in enumerate(record["content"]["variants"], 1):
        intro = variant.get("intro_text", "")
        visible = intro[:FOLD_LIMIT]
        see_more = ("<span style='color:#9b93ad;font-weight:600'>…see more</span>"
                    if len(intro) > FOLD_LIMIT else "")
        st.caption(f"Variant {vi} — {variant.get('core_angle', '')} · mobile feed, "
                   f"exact 150-char fold&nbsp;&nbsp;{fold_badge(intro)}",
                   unsafe_allow_html=True)
        st.markdown(
            f"<div class='ck-mock' style='padding:0;overflow:hidden'>"
            f"<div style='display:flex;align-items:center;gap:10px;padding:14px 16px 8px'>"
            f"{_avatar_tag(42)}"
            f"<div><div style='font-weight:600;font-size:0.9rem'>Nebius Academy</div>"
            f"<div style='font-size:0.75rem;color:{MUTED}'>Promoted</div></div></div>"
            f"<div style='padding:0 16px 12px;font-size:0.88rem;line-height:1.45'>"
            f"{_esc(visible)}{see_more}</div>"
            f"<div style='height:96px;background:linear-gradient(135deg,{PRIMARY},{DEEP_BLUE});"
            f"display:flex;align-items:center;justify-content:center'>{_avatar_tag(34)}</div>"
            f"<div style='display:flex;align-items:center;justify-content:space-between;"
            f"gap:12px;padding:10px 16px;background:#100d17'>"
            f"<div style='font-size:0.85rem;font-weight:600'>{_esc(variant.get('headline', ''))}</div>"
            f"<span style='background:{PRIMARY};color:white;padding:6px 14px;"
            f"border-radius:999px;font-size:0.8rem;font-weight:600;white-space:nowrap'>"
            f"{_esc(variant.get('cta_label', ''))}</span></div>"
            f"</div>",
            unsafe_allow_html=True,
        )


def mock_email(record: dict) -> None:
    content = record["content"]
    st.markdown(
        f"<div class='ck-mock'>"
        f"<div style='display:flex;align-items:center;gap:10px'>"
        f"{_avatar_tag(36, 18)}"
        f"<div><div style='font-weight:600;font-size:0.9rem'>Nebius Academy</div>"
        f"<div style='font-size:0.75rem;color:{MUTED}'>to you</div></div></div>"
        f"<div style='margin-top:10px;font-weight:700;font-size:1rem'>"
        f"{_esc(content.get('subject', ''))}</div>"
        f"<div style='color:{MUTED};font-size:0.85rem'>"
        f"{_esc(content.get('preheader', ''))}</div>"
        f"</div>",
        unsafe_allow_html=True,
    )
    with st.container(border=True):
        st.markdown(content.get("body_markdown", ""))
        st.markdown(
            f"<a style='background:{PRIMARY};color:white;padding:9px 18px;"
            f"border-radius:8px;font-weight:600;display:inline-block;"
            f"text-decoration:none'>{_esc(content.get('cta_label', ''))}</a>"
            f"<div style='color:{MUTED};font-size:0.75rem;margin-top:6px'>"
            f"→ {_esc(content.get('cta_url', ''))}</div>",
            unsafe_allow_html=True,
        )


def mock_hero(record: dict) -> None:
    palette_file = ROOT / "kb" / "brand_palette.json"
    if palette_file.exists():
        palette = json.loads(palette_file.read_text(encoding="utf-8"))
        primary = palette["primary"]
        secondary = (palette.get("secondary") or [primary])[0]
    else:
        primary, secondary = "#333333", "#555555"  # neutral fallback card
    columns = st.columns(2)
    for column, option in zip(columns, record["content"]["options"]):
        with column:
            st.markdown(
                f"<div style='background:linear-gradient(135deg,{primary},{secondary});"
                f"color:white;padding:28px;border-radius:12px;min-height:230px'>"
                f"<div style='opacity:0.75;font-size:0.75em;text-transform:uppercase;"
                f"letter-spacing:1px'>{_esc(option.get('lead_type', ''))}-led</div>"
                f"<h3 style='color:white;margin:10px 0'>{_esc(option.get('headline', ''))}</h3>"
                f"<p style='opacity:0.92'>{_esc(option.get('subhead', ''))}</p>"
                f"<span style='background:white;color:{primary};padding:8px 16px;"
                f"border-radius:6px;font-weight:600;display:inline-block'>"
                f"{_esc(option.get('cta_label', ''))}</span></div>",
                unsafe_allow_html=True,
            )
            st.caption(f"CTA URL: {option.get('cta_url', '')}")


MOCKUPS = {"google_rsa": mock_google, "linkedin": mock_linkedin,
           "nurture_email": mock_email, "lp_hero": mock_hero}


# ---------- raw views with counters (the "Details & counts" expander) ----------
# Chips mirror config/platform_specs.yml: hard limit = red (error),
# soft limit = amber (warn), inside = green.

def details_rsa(record: dict) -> None:
    for vi, variant in enumerate(record["content"]["variants"], 1):
        st.markdown(f"##### Variant {vi} — {variant['core_angle']}")
        columns = st.columns(3)
        for column, (group, label) in zip(columns, [("hook_headlines", "Hook"),
                                                    ("argument_headlines", "Argument"),
                                                    ("cta_headlines", "CTA")]):
            with column:
                st.caption(label)
                for headline in variant[group]:
                    st.markdown(f"{headline} {char_chip(headline, 30)}",
                                unsafe_allow_html=True)
        st.caption("Descriptions")
        for description in variant["descriptions"]:
            st.markdown(f"{description} {char_chip(description, 90)}",
                        unsafe_allow_html=True)
        # join instead of [0]/[1]: a run edited outside the UI may carry a
        # wrong path count — render it (the validator flags it) instead of crashing
        st.caption("Paths: /" + "/".join(variant.get("paths", [])))
        st.divider()


def details_linkedin(record: dict) -> None:
    for vi, variant in enumerate(record["content"]["variants"], 1):
        st.markdown(f"##### Variant {vi} — {variant['core_angle']}")
        intro = variant["intro_text"]
        # visual marker of the ~150-char mobile truncation point
        visible, hidden = intro[:FOLD_LIMIT], intro[FOLD_LIMIT:]
        st.markdown(f"{_esc(visible)}<span style='opacity:0.45'>{_esc(hidden)}</span> "
                    f"{char_chip(intro, 600, soft=150)}", unsafe_allow_html=True)
        if hidden:
            st.caption("Dimmed part is below the mobile fold ('see more').")
        st.markdown(f"Headline: **{variant['headline']}** "
                    + char_chip(variant["headline"], 200, soft=70),
                    unsafe_allow_html=True)
        st.markdown(f"CTA: `{variant['cta_label']}`")
        st.divider()


def details_email(record: dict) -> None:
    content = record["content"]
    st.markdown(f"Subject: **{content['subject']}** "
                + char_chip(content["subject"], 78, soft=60),
                unsafe_allow_html=True)
    st.markdown(f"Preheader: {content['preheader']} " + char_chip(content["preheader"], 90),
                unsafe_allow_html=True)
    st.markdown("---")
    st.markdown(content["body_markdown"])
    st.markdown(f"CTA: `{content['cta_label']}` → {content['cta_url']}")


def details_hero(record: dict) -> None:
    for oi, option in enumerate(record["content"]["options"], 1):
        st.markdown(f"##### Option {oi} — {option.get('lead_type', '')}-led")
        st.markdown(f"Headline: **{option.get('headline', '')}** "
                    + char_chip(option.get("headline", ""), 80), unsafe_allow_html=True)
        st.markdown(f"Subhead: {option.get('subhead', '')} "
                    + char_chip(option.get("subhead", ""), 200), unsafe_allow_html=True)
        st.markdown(f"CTA: `{option.get('cta_label', '')}` "
                    + char_chip(option.get("cta_label", ""), 25), unsafe_allow_html=True)
        st.caption(f"CTA URL: {option.get('cta_url', '')}")


DETAILS = {"google_rsa": details_rsa, "linkedin": details_linkedin,
           "nurture_email": details_email, "lp_hero": details_hero}


# ---------- asset cards with actions ----------

for record in run["assets"]:
    asset_type = record["type"]
    with st.container(border=True):
        st.markdown(
            f"<div style='display:flex;align-items:baseline;gap:12px;flex-wrap:wrap'>"
            f"<span style='font-size:1.3rem;font-weight:600'>{ASSET_LABELS[asset_type]}</span>"
            f"{status_pill(record['status'])}</div>",
            unsafe_allow_html=True,
        )

        MOCKUPS[asset_type](record)

        with st.expander("Details & counts"):
            DETAILS[asset_type](record)

        if record["issues"]:
            errors = sum(1 for i in record["issues"] if i["level"] == "error")
            with st.container(border=True):
                st.caption(f"Validator — {errors} error(s) · "
                           f"{len(record['issues']) - errors} warning(s)")
                for issue in record["issues"]:
                    line = f"**{issue['rule']}** @ `{issue['location']}` — {issue['message']}"
                    if issue["level"] == "error":
                        st.error(line)
                    else:
                        st.warning(line)

        action_columns = st.columns([1, 3, 1])

        with action_columns[0]:
            if record["status"] != "approved":
                if st.button("Approve", key=f"approve_{asset_type}", type="primary"):
                    run["assets"][asset_index(asset_type)]["status"] = "approved"
                    save_run()
                    audit({"event": "approved", "asset": asset_type, "author": "human"})
                    st.rerun()
            else:
                st.button("Approved", key=f"approve_{asset_type}", disabled=True)

        with action_columns[1]:
            st.text_input("Request a change", key=f"review_{asset_type}",
                          placeholder="Request a change… e.g. variant 2 is too "
                                      "formal, tighten the hooks",
                          label_visibility="collapsed")

        with action_columns[2]:
            with st.popover("Edit"):
                edited = st.text_area("Content (JSON)",
                                      value=json.dumps(record["content"], ensure_ascii=False, indent=2),
                                      height=300, key=f"edit_{asset_type}")
                if st.button("Save edit", key=f"save_{asset_type}"):
                    try:
                        content = validate.normalize_content(json.loads(edited))
                        # Gate on the asset's pydantic schema: syntactically valid
                        # JSON with the wrong shape (missing keys, wrong counts,
                        # another asset's structure) must never reach run.json —
                        # renderers and exporters index into this shape directly.
                        schema = generate.ASSET_TYPES[asset_type][1]
                        content = schema.model_validate(content).model_dump()
                    except json.JSONDecodeError as exc:
                        st.error(f"Not valid JSON: {exc}")
                    except ValidationError as exc:
                        st.error(f"JSON does not match the {asset_type} schema "
                                 f"— edit not saved:\n\n```\n{exc}\n```")
                    else:
                        index = asset_index(asset_type)
                        target = run["assets"][index]
                        issues = validate.validate_asset(asset_type, content,
                                                         run_overrides().get("claims"))
                        target["content"] = content
                        target["issues"] = [i.model_dump() for i in issues]
                        target["versions"].append({
                            "version": len(target["versions"]) + 1,
                            "author": "human-edit", "timestamp": _now(),
                            "content": content})
                        errors = [i for i in issues if i.level == "error"]
                        target["status"] = "needs_human_edit" if errors else "ready_for_review"
                        save_run()
                        audit({"event": "human_edit", "asset": asset_type,
                               "errors_after_edit": len(errors)})
                        st.rerun()


# ---------- batch review: one send button for all comments ----------

pending_comments = {
    r["type"]: st.session_state.get(f"review_{r['type']}", "").strip()
    for r in run["assets"]}
pending_comments = {t: c for t, c in pending_comments.items() if c}

send_left, send_right = st.columns([3, 1], vertical_alignment="center")
with send_left:
    if pending_comments:
        names = ", ".join(SHORT_LABELS[t] for t in pending_comments)
        st.caption(f"Review comments on: {names} — only these assets are regenerated.")
    else:
        st.caption("Write a comment on any asset above, then send the review in one go.")
with send_right:
    if st.button("Send review", key="send_review", type="primary", width="stretch"):
        if not pending_comments:
            st.warning("Write a comment on at least one asset first.")
        else:
            review_dialog(pending_comments)


# ---------- export (unlocked when every asset is approved) ----------

all_approved = all(r["status"] == "approved" for r in run["assets"])
st.header("Export")
if not all_approved:
    remaining = [ASSET_LABELS[r["type"]] for r in run["assets"] if r["status"] != "approved"]
    st.caption("Approve every asset to unlock export. Waiting on: " + ", ".join(remaining))
else:
    export_columns = st.columns(4)
    export_columns[0].download_button(
        "kit.md", export.build_kit_md(run).encode("utf-8"),
        file_name="kit.md", mime="text/markdown")
    export_columns[1].download_button(
        "kit.json", export.build_kit_json(run).encode("utf-8"),
        file_name="kit.json", mime="application/json")
    export_columns[2].download_button(
        "google_ads_editor.csv",
        export.build_google_ads_csv(run).encode("utf-8-sig"),
        file_name="google_ads_editor.csv", mime="text/csv")
    export_columns[3].download_button(
        "linkedin_ads.csv",
        export.build_linkedin_csv(run).encode("utf-8-sig"),
        file_name="linkedin_ads.csv", mime="text/csv")
    export.export_run(Path(st.session_state.run_dir))  # also saved under the run
    st.caption(f"Files also written to {st.session_state.run_dir}\\export")

    st.markdown("**Lead webhook seam** — landing page form posts would land here "
                "(Track A inbound engine picks up from this point):")
    st.code("python -m src.webhook_stub\n"
            'curl -X POST http://localhost:8808/lead -H "Content-Type: application/json" '
            '-d "{\\"email\\": \\"cmo@example.com\\", \\"company_size\\": \\"250-500\\"}"',
            language="bash")

# ---------- footer: run economics ----------

totals = run["usage"]["totals"]
st.caption(f"Run {run['run_id']} · {totals['total_tokens']} tokens "
           f"({totals['input_tokens']} in / {totals['output_tokens']} out) · "
           f"~${totals['cost_usd_estimate']} estimated · {run['duration_s']}s")
