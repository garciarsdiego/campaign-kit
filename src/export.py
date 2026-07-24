"""Export an approved run: kit.md + kit.json + google_ads_editor.csv +
linkedin_ads.csv, with UTM-tagged final URLs from config/platform_specs.yml.
Run: python -m src.export --run runs/<timestamp>"""

import argparse
import csv
import io
import json
import sys
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import yaml

ROOT = Path(__file__).resolve().parents[1]

CAMPAIGN_NAME = "Evolve — AI Readiness (Prospecting)"
AD_TYPE = "Responsive search ad"


def _utm_config() -> dict:
    specs = yaml.safe_load((ROOT / "config" / "platform_specs.yml").read_text(encoding="utf-8"))
    return specs["utm"]


def utm_url(channel: str, asset_id: str, base_url: str | None = None) -> str:
    """Final URL = base URL + the channel's UTM parameters.

    `base_url` follows `run_base_url()`'s three-way contract:
      - None      -> no explicit base was resolved; fall back to the Nebius
                     assessment base_url in platform_specs.yml (base runs only).
      - ""        -> explicitly no destination is known (out-of-base run with
                     no source_url and no cta_url anywhere in its assets) —
                     Final URL must stay empty, never silently become the
                     Nebius URL.
      - non-empty -> use it verbatim as the base.
    """
    if base_url == "":
        return ""
    utm = _utm_config()
    base = base_url if base_url is not None else utm["base_url"]
    params = {
        "utm_campaign": utm["utm_campaign"],
        "utm_source": utm["by_channel"][channel]["utm_source"],
        "utm_medium": utm["by_channel"][channel]["utm_medium"],
        "utm_content": asset_id,
    }
    separator = "&" if "?" in base else "?"
    return f"{base}{separator}{urlencode(params)}"


def _usable_fallback_url(url) -> bool:
    """Only absolute http(s) URLs qualify — generated copy uses "#" or "" as
    placeholder CTAs — and never the Nebius base domain: an out-of-base run
    falling back onto that domain is the exact bug this module guards
    against."""
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return False
    return urlsplit(url).hostname != urlsplit(_utm_config()["base_url"]).hostname


def _first_asset_cta_url(run: dict) -> str | None:
    """First usable cta_url found among this run's assets, checked
    lp_hero (options[].cta_url) then nurture_email (cta_url) — the only two
    asset types that carry a destination URL. Used as the out-of-base
    fallback when the run itself has no source_url."""
    for asset_type in ("lp_hero", "nurture_email"):
        for record in run.get("assets", []):
            if record.get("type") != asset_type:
                continue
            content = record.get("content") or {}
            if asset_type == "lp_hero":
                for option in content.get("options", []):
                    url = option.get("cta_url")
                    if _usable_fallback_url(url):
                        return url
            else:
                url = content.get("cta_url")
                if _usable_fallback_url(url):
                    return url
    return None


def run_base_url(run: dict) -> str | None:
    """The final-URL base this run should use. Priority:

    (a) `run["source_url"]`, if present — the authoritative destination,
        for base and out-of-base runs alike.
    (b) out-of-base with no source_url: the first non-empty `cta_url` found
        among this run's assets (`_first_asset_cta_url`).
    (c) out-of-base with neither (a) nor (b): "" — explicitly no destination.
        Callers must not substitute the Nebius base_url here; they must
        surface a clear warning instead (see `build_kit_md` / CLI `main`).

    Base runs (`out_of_base` falsy) with no source_url return None, so
    `utm_url()` applies the Nebius `utm.base_url` from platform_specs.yml —
    the ONE case where that default may be used.
    """
    source_url = run.get("source_url")
    if source_url:
        return source_url
    if run.get("out_of_base"):
        return _first_asset_cta_url(run) or ""
    return None


def final_url_warning(run: dict) -> str | None:
    """Warning message when this run has no resolvable Final URL base
    (case (c) of `run_base_url`), else None."""
    if run_base_url(run) == "":
        return "Final URL not set — provide the destination before importing."
    return None


# ---------- readable markdown (also used for runs/<ts>/assets/*.md) ----------

def render_asset_markdown(record: dict) -> str:
    renderers = {"google_rsa": _md_rsa, "linkedin": _md_linkedin,
                 "nurture_email": _md_email, "lp_hero": _md_hero}
    header = (f"# {record['type']}\n\nStatus: {record['status']} · "
              f"Versions: {len(record.get('versions', []))}\n\n")
    body = renderers[record["type"]](record["content"])
    issues = record.get("issues", [])
    if issues:
        body += "\n## Validation issues\n\n"
        for issue in issues:
            body += f"- [{issue['level']}] {issue['rule']} @ {issue['location']}: {issue['message']}\n"
    return header + body


def _md_rsa(content: dict) -> str:
    out = ""
    for i, variant in enumerate(content["variants"], 1):
        out += f"## Variant {i} — {variant['core_angle']}\n\n"
        for group, label in (("hook_headlines", "Hook"), ("argument_headlines", "Argument"),
                             ("cta_headlines", "CTA")):
            out += f"**{label} headlines**\n\n"
            for headline in variant[group]:
                out += f"- {headline} ({len(headline)})\n"
            out += "\n"
        out += "**Descriptions**\n\n"
        for description in variant["descriptions"]:
            out += f"- {description} ({len(description)})\n"
        out += "\n**Paths**: /" + "/".join(variant.get("paths", [])) + "\n\n"
    return out


def _md_linkedin(content: dict) -> str:
    out = ""
    for i, variant in enumerate(content["variants"], 1):
        out += (f"## Variant {i} — {variant['core_angle']}\n\n"
                f"**Intro** ({len(variant['intro_text'])} chars):\n\n{variant['intro_text']}\n\n"
                f"**Headline** ({len(variant['headline'])} chars): {variant['headline']}\n\n"
                f"**CTA**: {variant['cta_label']}\n\n")
    return out


def _md_email(content: dict) -> str:
    return (f"**Subject** ({len(content['subject'])} chars): {content['subject']}\n\n"
            f"**Preheader** ({len(content['preheader'])} chars): {content['preheader']}\n\n"
            f"**CTA**: {content['cta_label']} → {content['cta_url']}\n\n"
            f"---\n\n{content['body_markdown']}\n")


def _md_hero(content: dict) -> str:
    out = ""
    for option in content["options"]:
        out += (f"## Option ({option['lead_type']}-led)\n\n"
                f"**Headline**: {option['headline']}\n\n"
                f"**Subhead**: {option['subhead']}\n\n"
                f"**CTA**: {option['cta_label']} → {option['cta_url']}\n\n")
    return out


# ---------- kit + CSV builders (strings; caller writes/downloads) ----------

def build_kit_md(run: dict) -> str:
    kit = (f"# Campaign kit — {CAMPAIGN_NAME}\n\n"
           f"Run: {run['run_id']} · Mode: {run['mode']}\n\n"
           f"Offer: {run['brief']['offer']}\n\nAudience: {run['brief']['audience']}\n\n")
    warning = final_url_warning(run)
    if warning:
        kit += f"> **Warning:** {warning}\n\n"
    kit += "---\n\n"
    for record in run["assets"]:
        kit += render_asset_markdown(record) + "\n---\n\n"
    return kit


def build_kit_json(run: dict) -> str:
    base = run_base_url(run)
    kit = {
        "campaign": CAMPAIGN_NAME,
        "run_id": run["run_id"],
        "brief": run["brief"],
        "strategy": run["strategy"],
        "assets": run["assets"],
        "final_urls": {
            "google_rsa": [utm_url("google_rsa", f"google_rsa-v{i + 1}", base)
                           for i in range(len(_asset(run, "google_rsa")["content"]["variants"]))],
            "linkedin": [utm_url("linkedin", f"linkedin-v{i + 1}", base)
                         for i in range(len(_asset(run, "linkedin")["content"]["variants"]))],
            "nurture_email": utm_url("nurture_email", "nurture_email-t1", base),
            "lp_hero": utm_url("lp_hero", "lp_hero", base),
        },
    }
    return json.dumps(kit, ensure_ascii=False, indent=2)


def build_google_ads_csv(run: dict) -> str:
    """Exact Google Ads Editor import columns."""
    columns = (["Campaign", "Ad group", "Ad type"]
               + [f"Headline {i}" for i in range(1, 16)]
               + [f"Description {i}" for i in range(1, 5)]
               + ["Path 1", "Path 2", "Final URL"])
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    base = run_base_url(run)
    for i, variant in enumerate(_asset(run, "google_rsa")["content"]["variants"], 1):
        headlines = (variant["hook_headlines"] + variant["argument_headlines"]
                     + variant["cta_headlines"])
        # Pad (and cap) each block to the fixed column grid: the validator
        # accepts 6-15 headlines and 3-4 descriptions, but the header declares
        # exactly 15/4/2 columns — short lists would silently shift every
        # following cell (paths into Description 4, Final URL dropped).
        headlines = (headlines + [""] * 15)[:15]
        descriptions = (variant["descriptions"] + [""] * 4)[:4]
        paths = (variant.get("paths", []) + [""] * 2)[:2]
        writer.writerow([CAMPAIGN_NAME, variant["core_angle"], AD_TYPE]
                        + headlines + descriptions + paths
                        + [utm_url("google_rsa", f"google_rsa-v{i}", base)])
    return buffer.getvalue()


def build_linkedin_csv(run: dict) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["Intro text", "Headline", "CTA", "Final URL"])
    base = run_base_url(run)
    for i, variant in enumerate(_asset(run, "linkedin")["content"]["variants"], 1):
        writer.writerow([variant["intro_text"], variant["headline"], variant["cta_label"],
                         utm_url("linkedin", f"linkedin-v{i}", base)])
    return buffer.getvalue()


def _asset(run: dict, asset_type: str) -> dict:
    for record in run["assets"]:
        if record["type"] == asset_type:
            return record
    raise KeyError(f"run has no asset of type {asset_type}")


# ---------- write everything to runs/<ts>/export/ ----------

def export_run(run_dir: Path) -> dict:
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    out_dir = run_dir / "export"
    out_dir.mkdir(exist_ok=True)

    paths = {}
    paths["kit_md"] = out_dir / "kit.md"
    paths["kit_md"].write_text(build_kit_md(run), encoding="utf-8")
    paths["kit_json"] = out_dir / "kit.json"
    paths["kit_json"].write_text(build_kit_json(run), encoding="utf-8")
    # utf-8-sig: Ads Editor accepts UTF-8 and the BOM keeps Excel from mojibake
    paths["google_csv"] = out_dir / "google_ads_editor.csv"
    paths["google_csv"].write_text(build_google_ads_csv(run), encoding="utf-8-sig", newline="")
    paths["linkedin_csv"] = out_dir / "linkedin_ads.csv"
    paths["linkedin_csv"].write_text(build_linkedin_csv(run), encoding="utf-8-sig", newline="")
    return paths


def unapproved_assets(run: dict) -> list[str]:
    """'type (status)' for every asset not yet approved — the CLI gate refuses
    to export while this list is non-empty (same rule the app enforces)."""
    return [f"{a['type']} ({a.get('status', 'unknown')})"
            for a in run.get("assets", []) if a.get("status") != "approved"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Export a run's campaign kit")
    parser.add_argument("--run", required=True, help="path to runs/<timestamp>")
    parser.add_argument("--force", action="store_true",
                        help="dev/demo shortcut: export even when assets are not "
                             "approved. In the app, export only unlocks after a "
                             "human approves every asset — do not use --force "
                             "for anything that ships.")
    args = parser.parse_args()

    run_dir = Path(args.run)
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    blocked = unapproved_assets(run)
    if blocked and not args.force:
        print(f"[export] BLOCKED — {len(blocked)} asset(s) not approved: "
              + ", ".join(blocked), file=sys.stderr)
        print("[export] approve every asset in the review app first, or pass "
              "--force (dev/demo only).", file=sys.stderr)
        raise SystemExit(1)

    warning = final_url_warning(run)
    if warning:
        print(f"[export] WARNING — {warning}", file=sys.stderr)

    paths = export_run(run_dir)
    for name, path in paths.items():
        print(f"[export] {name}: {path}")


if __name__ == "__main__":
    main()
