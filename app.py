"""Streamlit review UI — one page. Open a run, review each asset, approve /
request changes / edit, then export the campaign kit.
Run: streamlit run app.py"""

import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import streamlit as st
import yaml
from pydantic import ValidationError

from src import export, generate, pipeline, validate
from src.schemas import AssetRecord

ROOT = Path(__file__).resolve().parent
RUNS_DIR = ROOT / "runs"

ASSET_LABELS = {
    "google_rsa": "Google Search — Responsive Search Ads",
    "linkedin": "LinkedIn — Sponsored Content",
    "nurture_email": "Nurture Email — touch 1",
    "lp_hero": "Landing Page Hero",
}

st.set_page_config(page_title="Campaign Kit — Review", layout="wide")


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


# ---------- sidebar: inputs, pipeline trigger, run selector ----------

with st.sidebar:
    st.header("Inputs")
    target_url = st.text_input("Target page URL", value=pipeline.DEFAULT_URL,
                               help="A non-Nebius domain switches to out-of-base "
                                    "mode: ad-hoc KB from that page, all claims "
                                    "treated as assumptions.")
    short_brief = st.text_area("Short brief (optional)", height=90,
                               placeholder="Extra context for the brief stage — "
                                           "offer emphasis, region, timing...")
    live_mode = st.toggle("Live scrape (Context.dev)", value=False,
                          help="Off = cached fixtures. LLM calls are always real.")
    if st.button("Run pipeline", type="primary", use_container_width=True):
        status_box = st.status("Running pipeline...", expanded=True)
        try:
            run_dir = pipeline.run_pipeline(live=live_mode, url=target_url,
                                            short_brief=short_brief.strip() or None,
                                            progress=status_box.write)
            status_box.update(label="Pipeline finished", state="complete")
            load_run(run_dir.name)
        except Exception as exc:
            status_box.update(label="Pipeline failed", state="error")
            st.error(str(exc))

    st.divider()
    st.header("Review queue")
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
        st.caption("No runs yet — click Run pipeline.")

    if "run" in st.session_state:
        st.divider()
        st.header("Status")
        for record in st.session_state.run["assets"]:
            errors = sum(1 for i in record["issues"] if i["level"] == "error")
            marker = {"approved": "approved", "ready_for_review": "ready",
                      "needs_human_edit": "needs edit"}.get(record["status"], record["status"])
            st.write(f"{ASSET_LABELS[record['type']]}: **{marker}**"
                     + (f" ({errors} errors)" if errors else ""))


# ---------- header ----------

st.title("Campaign Kit")
if "run" not in st.session_state:
    st.info("No run loaded. Use **Run pipeline** in the sidebar, or select an existing run.")
    st.stop()

run = st.session_state.run
badge_color = "#c0392b" if run["mode"] == "live" else "#7554c4"
badge_text = "REAL RUN" if run["mode"] == "live" else "CACHED SCRAPE · LIVE LLM"
st.markdown(
    f"Run **{run['run_id']}** &nbsp; "
    f"<span style='background:{badge_color};color:white;padding:2px 10px;"
    f"border-radius:10px;font-size:0.8em'>{badge_text}</span>",
    unsafe_allow_html=True,
)
st.caption(f"Offer: {run['brief']['offer']} · Audience: {run['brief']['audience'][:120]}")

if run.get("out_of_base"):
    adhoc_file = Path(st.session_state.run_dir) / "adhoc_kb.json"
    claim_count = len(json.loads(adhoc_file.read_text(encoding="utf-8"))["claims"]) \
        if adhoc_file.exists() else 0
    st.warning(f"**Out-of-base input** — claims sourced only from the provided page "
               f"({run.get('source_url', '?')}); all {claim_count} claims treated as assumptions.")


# ---------- per-asset renderers ----------

def char_badge(text: str, limit: int) -> str:
    n = len(text)
    color = "#2e7d32" if n <= limit else "#c0392b"
    return f"<span style='color:{color};font-size:0.8em'>({n}/{limit})</span>"


def render_rsa(record: dict) -> None:
    for vi, variant in enumerate(record["content"]["variants"], 1):
        st.markdown(f"**Variant {vi} — {variant['core_angle']}**")
        columns = st.columns(3)
        for column, (group, label) in zip(columns, [("hook_headlines", "Hook"),
                                                    ("argument_headlines", "Argument"),
                                                    ("cta_headlines", "CTA")]):
            with column:
                st.caption(label)
                for headline in variant[group]:
                    st.markdown(f"{headline} {char_badge(headline, 30)}",
                                unsafe_allow_html=True)
        st.caption("Descriptions")
        for description in variant["descriptions"]:
            st.markdown(f"{description} {char_badge(description, 90)}",
                        unsafe_allow_html=True)
        # join instead of [0]/[1]: a run edited outside the UI may carry a
        # wrong path count — render it (the validator flags it) instead of crashing
        st.caption("Paths: /" + "/".join(variant.get("paths", [])))
        st.divider()


def render_linkedin(record: dict) -> None:
    for vi, variant in enumerate(record["content"]["variants"], 1):
        st.markdown(f"**Variant {vi} — {variant['core_angle']}**")
        intro = variant["intro_text"]
        # visual marker of the ~150-char mobile truncation point
        visible, hidden = intro[:150], intro[150:]
        st.markdown(f"{visible}<span style='opacity:0.45'>{hidden}</span> "
                    f"{char_badge(intro, 150)}", unsafe_allow_html=True)
        if hidden:
            st.caption("Dimmed part is below the mobile fold ('see more').")
        st.markdown(f"Headline: **{variant['headline']}** " + char_badge(variant["headline"], 70),
                    unsafe_allow_html=True)
        st.markdown(f"CTA: `{variant['cta_label']}`")
        st.divider()


def render_email(record: dict) -> None:
    content = record["content"]
    st.markdown(f"Subject: **{content['subject']}** " + char_badge(content["subject"], 60),
                unsafe_allow_html=True)
    st.markdown(f"Preheader: {content['preheader']} " + char_badge(content["preheader"], 90),
                unsafe_allow_html=True)
    st.markdown("---")
    st.markdown(content["body_markdown"])
    st.markdown(f"CTA: `{content['cta_label']}` → {content['cta_url']}")


def render_hero(record: dict) -> None:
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
                f"letter-spacing:1px'>{option['lead_type']}-led</div>"
                f"<h3 style='color:white;margin:10px 0'>{option['headline']}</h3>"
                f"<p style='opacity:0.92'>{option['subhead']}</p>"
                f"<span style='background:white;color:{primary};padding:8px 16px;"
                f"border-radius:6px;font-weight:600;display:inline-block'>"
                f"{option['cta_label']}</span></div>",
                unsafe_allow_html=True,
            )
            st.caption(f"CTA URL: {option['cta_url']}")


RENDERERS = {"google_rsa": render_rsa, "linkedin": render_linkedin,
             "nurture_email": render_email, "lp_hero": render_hero}


# ---------- asset cards with actions ----------

for record in run["assets"]:
    asset_type = record["type"]
    with st.container(border=True):
        status_labels = {"approved": ":green[approved]",
                         "ready_for_review": ":blue[ready for review]",
                         "needs_human_edit": ":red[needs human edit]"}
        st.subheader(ASSET_LABELS[asset_type])
        st.markdown(status_labels.get(record["status"], record["status"]))

        RENDERERS[asset_type](record)

        for issue in record["issues"]:
            line = f"{issue['rule']} @ {issue['location']}: {issue['message']}"
            if issue["level"] == "error":
                st.error(line)
            else:
                st.warning(line)

        action_columns = st.columns([1, 3, 1])

        with action_columns[0]:
            if record["status"] != "approved":
                if st.button("Approve", key=f"approve_{asset_type}"):
                    run["assets"][asset_index(asset_type)]["status"] = "approved"
                    save_run()
                    audit({"event": "approved", "asset": asset_type, "author": "human"})
                    st.rerun()
            else:
                st.button("Approved", key=f"approve_{asset_type}", disabled=True)

        with action_columns[1]:
            feedback = st.text_input("Request changes", key=f"feedback_{asset_type}",
                                     placeholder="e.g. variant 2 is too formal, tighten the hooks",
                                     label_visibility="collapsed")
            if st.button("Request changes", key=f"regen_{asset_type}"):
                if not feedback.strip():
                    st.warning("Write the change you want first.")
                else:
                    with st.spinner(f"Regenerating {asset_type} with your feedback..."):
                        updated, _ = generate.regenerate_with_feedback(
                            record, feedback, run["brief"], run["strategy"],
                            audit=audit, overrides=run_overrides())
                    run["assets"][asset_index(asset_type)] = updated.model_dump()
                    save_run()
                    st.rerun()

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


# ---------- inside the agent (read-only transparency panel) ----------

st.header("Inside the agent")
st.caption("Read-only panel: the flow, prompts, rules and evidence behind this run. "
           "By design, editing happens in the files themselves (config/, prompts/, kb/) "
           "— one source of truth shared by every surface, never forked in the UI.")


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


with st.expander("Flow — how a run is produced"):
    st.markdown(
        "1. **Input** — target page URL (+ optional short brief). A non-Nebius "
        "domain switches the run to out-of-base mode.\n"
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

with st.expander("Prompts — the instructions each stage receives"):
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

with st.expander("Rules & specs — what the deterministic validator enforces"):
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

with st.expander("Knowledge base — the claims copy can draw from"):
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

with st.expander("Audit trail — every event recorded for this run"):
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
