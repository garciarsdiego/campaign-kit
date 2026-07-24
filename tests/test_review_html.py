"""review_html.py regression tests — run: python -m pytest -q

Renders review.html from runs built entirely in tmp_path, so the suite runs
green in a completely fresh clone with zero dependency on the gitignored
runs/ directory:

  - clean_run_dir is a copy of the committed examples/sample-run/ (a real,
    non-out-of-base run with 4 approved-looking assets and no
    needs_human_edit status).
  - needs_edit_run_dir / oob_run_dir / oob_brief_only_run_dir are synthesized
    programmatically here, matching the AssetRecord / run.json shape from
    docs/run-format.md — small and deterministic, exercising exactly the
    needs_human_edit and out-of-base branches review_html.py handles.

Checks: variants present, export button, the logo data-URI, zero leaked
secrets, and that a needs_human_edit run surfaces its issues."""

import json
import shutil
from pathlib import Path

import pytest

from src import review_html

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_RUN_DIR = ROOT / "examples" / "sample-run"


# ---------- synthetic run/asset builders (docs/run-format.md shape) ----------

def _google_rsa_content(prefix: str) -> dict:
    def variant(tag: str, angle: str) -> dict:
        return {
            "core_angle": angle,
            "hook_headlines": [f"{prefix} {tag} Hook {i}" for i in range(1, 6)],
            "argument_headlines": [f"{prefix} {tag} Argument {i}" for i in range(1, 6)],
            "cta_headlines": [f"{prefix} {tag} CTA {i}" for i in range(1, 6)],
            "descriptions": [f"{prefix} {tag} description number {i} of real substance."
                             for i in range(1, 5)],
            "paths": ["assess", "priority"],
        }
    return {"variants": [variant("A", f"{prefix} angle one"), variant("B", f"{prefix} angle two")]}


def _linkedin_content(prefix: str) -> dict:
    def variant(tag: str, angle: str) -> dict:
        return {
            "core_angle": angle,
            "intro_text": f"{prefix} {tag} intro text making the case for the offer.",
            "headline": f"{prefix} {tag} headline",
            "cta_label": f"{prefix} {tag} CTA",
        }
    return {"variants": [variant("A", f"{prefix} angle one"), variant("B", f"{prefix} angle two")]}


def _nurture_email_content(prefix: str) -> dict:
    return {
        "subject": f"{prefix} subject line",
        "preheader": f"{prefix} preheader text",
        "body_markdown": f"{prefix} body copy explaining the offer.",
        "cta_label": f"{prefix} CTA",
        "cta_url": "https://example.com/offer",
    }


def _lp_hero_content(prefix: str) -> dict:
    return {"options": [
        {"lead_type": "pain", "headline": f"{prefix} pain headline",
         "subhead": f"{prefix} pain subhead", "cta_label": f"{prefix} CTA",
         "cta_url": "https://example.com/offer"},
        {"lead_type": "outcome", "headline": f"{prefix} outcome headline",
         "subhead": f"{prefix} outcome subhead", "cta_label": f"{prefix} CTA",
         "cta_url": "https://example.com/offer"},
    ]}


_ASSET_CONTENT_BUILDERS = {
    "google_rsa": _google_rsa_content,
    "linkedin": _linkedin_content,
    "nurture_email": _nurture_email_content,
    "lp_hero": _lp_hero_content,
}


def _asset_record(asset_type: str, prefix: str = "Test", status: str = "ready_for_review",
                  issues: list[dict] | None = None) -> dict:
    return {
        "id": asset_type,
        "type": asset_type,
        "content": _ASSET_CONTENT_BUILDERS[asset_type](prefix),
        "status": status,
        "issues": issues or [],
        "versions": [],
        "feedback": [],
    }


def _write_run(tmp_path: Path, run_id: str, run: dict) -> Path:
    run_dir = tmp_path / run_id
    run_dir.mkdir()
    (run_dir / "run.json").write_text(json.dumps(run, ensure_ascii=False), encoding="utf-8")
    return run_dir


def _make_run(run_id: str, out_of_base: bool, source_url: str | None,
             assets: list[dict], mode: str = "fixtures") -> dict:
    return {
        "run_id": run_id,
        "mode": mode,
        "out_of_base": out_of_base,
        "source_url": source_url,
        "assets": assets,
    }


@pytest.fixture
def clean_run_dir(tmp_path):
    # examples/sample-run/ is committed: a real, non-out-of-base run with 4
    # assets, none needs_human_edit. Copied so the committed fixture is never
    # mutated (render() writes review.html into the run dir).
    dst = tmp_path / "clean-run"
    shutil.copytree(SAMPLE_RUN_DIR, dst)
    return dst


@pytest.fixture
def needs_edit_run_dir(tmp_path):
    # google_rsa needs_human_edit, carrying exactly one validator error.
    google = _asset_record(
        "google_rsa", status="needs_human_edit",
        issues=[{"level": "error", "rule": "headline_char_limit",
                "message": "Hook headline exceeds 30 characters.",
                "location": "variants[0].hook_headlines[0]"}])
    run = _make_run("20990101-000001", out_of_base=True,
                    source_url="https://example.com/product", assets=[google])
    return _write_run(tmp_path, "20990101-000001", run)


@pytest.fixture
def oob_run_dir(tmp_path):
    # out_of_base, source_url=globalbot.com.br
    assets = [_asset_record(t, prefix="Globalbot") for t in _ASSET_CONTENT_BUILDERS]
    run = _make_run("20990101-000002", out_of_base=True,
                    source_url="https://globalbot.com.br/", assets=assets)
    return _write_run(tmp_path, "20990101-000002", run)


@pytest.fixture
def oob_brief_only_run_dir(tmp_path):
    # out_of_base, source_url=None (brief/file-only run — nothing was scraped)
    assets = [_asset_record(t, prefix="Brief") for t in _ASSET_CONTENT_BUILDERS]
    run = _make_run("20990101-000003", out_of_base=True, source_url=None, assets=assets)
    return _write_run(tmp_path, "20990101-000003", run)


def _run_json(run_dir: Path) -> dict:
    return json.loads((run_dir / "run.json").read_text(encoding="utf-8"))


# ---------- render() / CLI plumbing ----------

def test_render_writes_review_html_in_run_dir(clean_run_dir):
    out_path = review_html.render(clean_run_dir)
    assert out_path == clean_run_dir / "review.html"
    assert out_path.exists()
    assert out_path.read_text(encoding="utf-8").startswith("<!doctype html>")


def test_render_accepts_str_path(clean_run_dir):
    out_path = review_html.render(str(clean_run_dir))
    assert out_path.exists()


def test_cli_main(clean_run_dir, monkeypatch, capsys):
    import sys
    monkeypatch.setattr(sys, "argv", ["review_html", "--run", str(clean_run_dir)])
    review_html.main()
    assert (clean_run_dir / "review.html").exists()
    captured = capsys.readouterr()
    assert "review.html" in captured.out


# ---------- content: variants, export button, logo data-URI ----------

def test_html_contains_every_asset_and_variant_copy(clean_run_dir):
    run = _run_json(clean_run_dir)
    html_text = review_html.render(clean_run_dir).read_text(encoding="utf-8")

    assert "Google Search" in html_text
    assert "LinkedIn" in html_text
    assert "Nurture email" in html_text
    assert "Landing page hero" in html_text

    google = next(a for a in run["assets"] if a["type"] == "google_rsa")
    for variant in google["content"]["variants"]:
        # headline1 | headline2 combination should appear verbatim
        assert variant["hook_headlines"][0] in html_text
        assert variant["cta_headlines"][0] in html_text

    linkedin = next(a for a in run["assets"] if a["type"] == "linkedin")
    for variant in linkedin["content"]["variants"]:
        assert variant["headline"] in html_text

    email = next(a for a in run["assets"] if a["type"] == "nurture_email")
    assert email["content"]["subject"] in html_text

    hero = next(a for a in run["assets"] if a["type"] == "lp_hero")
    for option in hero["content"]["options"]:
        assert option["headline"] in html_text


def test_html_has_variant_review_controls_and_export_button(clean_run_dir):
    html_text = review_html.render(clean_run_dir).read_text(encoding="utf-8")
    assert "variant-control" in html_text
    assert "Approved" in html_text
    assert "Needs review" in html_text
    assert "Disapproved" in html_text
    assert 'id="export-btn"' in html_text
    assert "Export review (0)" in html_text
    assert "Copy JSON" in html_text
    # exact API contract shape referenced by the export/collect logic
    assert "asset_type" in html_text
    assert "variant_index" in html_text


def test_html_embeds_logo_data_uri_exactly_once(clean_run_dir):
    html_text = review_html.render(clean_run_dir).read_text(encoding="utf-8")
    assert html_text.count("data:image/png;base64,") == 1


def test_html_has_zero_leaked_keys(clean_run_dir):
    html_text = review_html.render(clean_run_dir).read_text(encoding="utf-8")
    assert "sk-" not in html_text
    assert "ctxt_" not in html_text


def test_html_out_of_base_badge_only_when_applicable(clean_run_dir, needs_edit_run_dir):
    not_out_of_base = review_html.render(clean_run_dir).read_text(encoding="utf-8")
    assert "OUT-OF-BASE" not in not_out_of_base

    run = _run_json(needs_edit_run_dir)
    assert run.get("out_of_base") is True
    out_of_base_html = review_html.render(needs_edit_run_dir).read_text(encoding="utf-8")
    assert "OUT-OF-BASE" in out_of_base_html


# ---------- quality/speed profile badge ----------

def test_profile_badge_shown_when_present(tmp_path):
    assets = [_asset_record(t, prefix="Prof") for t in _ASSET_CONTENT_BUILDERS]
    run = _make_run("20990101-000004", out_of_base=False,
                    source_url="https://academy.nebius.com/business", assets=assets)
    run["profile"] = {"level": "2", "label": "Fast"}
    run_dir = _write_run(tmp_path, "20990101-000004", run)

    html = review_html.render(run_dir).read_text(encoding="utf-8")
    assert "Fast" in html


def test_profile_badge_absent_when_field_missing(clean_run_dir):
    run = _run_json(clean_run_dir)
    assert "profile" not in run
    html = review_html.render(clean_run_dir).read_text(encoding="utf-8")
    # None of the five known profile labels should appear as a stray badge
    for label in ("Turbo", "Fast", "Balanced", "Quality", "Max"):
        assert f'chip chip-neutral">{label}<' not in html


# ---------- needs_human_edit rendering ----------

def test_needs_human_edit_run_renders_its_issues(needs_edit_run_dir):
    run = _run_json(needs_edit_run_dir)
    google = next(a for a in run["assets"] if a["type"] == "google_rsa")
    assert google["status"] == "needs_human_edit"
    assert google["issues"], "fixture run must actually carry an issue to exercise this path"

    html_text = review_html.render(needs_edit_run_dir).read_text(encoding="utf-8")
    assert "needs-edit-box" in html_text
    assert "Needs human edit" in html_text
    for issue in google["issues"]:
        assert issue["rule"] in html_text
        assert issue["message"] in html_text
        assert issue["location"] in html_text


def test_clean_run_has_no_needs_edit_box(clean_run_dir):
    # The CSS rule for .needs-edit-box is always present (static stylesheet) —
    # what must be absent is the actual rendered box, i.e. the opening <div>.
    run = _run_json(clean_run_dir)
    assert all(a["status"] != "needs_human_edit" for a in run["assets"])
    html_text = review_html.render(clean_run_dir).read_text(encoding="utf-8")
    assert '<div class="needs-edit-box">' not in html_text


# ---------- out-of-base advertiser identity (the "Nebius Academy mockup on
# another brand's run" bug) ----------

def test_base_run_still_shows_nebius_as_advertiser(clean_run_dir):
    run = _run_json(clean_run_dir)
    assert run.get("out_of_base") is not True
    html_text = review_html.render(clean_run_dir).read_text(encoding="utf-8")
    assert "Nebius Academy" in html_text
    assert 'g-brand">Nebius Academy' in html_text
    assert 'li-name">Nebius Academy' in html_text


def test_out_of_base_run_shows_its_own_brand_not_nebius(oob_run_dir):
    run = _run_json(oob_run_dir)
    assert run.get("out_of_base") is True
    assert run.get("source_url") == "https://globalbot.com.br/"

    html_text = review_html.render(oob_run_dir).read_text(encoding="utf-8")

    # The whole point of the fix: no trace of the base brand anywhere in the
    # advertiser-identity surfaces of the mockups.
    assert "Nebius" not in html_text

    assert 'g-brand">Globalbot' in html_text
    assert 'li-name">Globalbot' in html_text
    assert "contato@globalbot.com.br" in html_text
    assert "globalbot.com.br" in html_text  # breadcrumb / footer domain

    # Avatar must be a plain initial square, never the Nebius logo image.
    assert 'badge-initial" style="width:24px;height:24px' in html_text
    assert html_text.count("data:image/png;base64,") == 1  # logo still embedded once (CSS var), just unused by badges


def test_out_of_base_brief_only_run_falls_back_to_your_brand(oob_brief_only_run_dir):
    run = _run_json(oob_brief_only_run_dir)
    assert run.get("out_of_base") is True
    assert run.get("source_url") is None

    html_text = review_html.render(oob_brief_only_run_dir).read_text(encoding="utf-8")
    assert "Nebius" not in html_text
    assert 'g-brand">Your brand' in html_text
    assert 'li-name">Your brand' in html_text
    assert "contato@your-brand.com" in html_text


def test_resolve_run_brand_base_run():
    brand = review_html._resolve_run_brand("https://academy.nebius.com/business", False)
    assert brand.name == "Nebius Academy"
    assert brand.is_base is True


def test_resolve_run_brand_out_of_base_with_url():
    brand = review_html._resolve_run_brand("https://globalbot.com.br/", True)
    assert brand.name == "Globalbot"
    assert brand.domain == "globalbot.com.br"
    assert brand.email == "contato@globalbot.com.br"
    assert brand.initial == "G"
    assert brand.is_base is False


def test_resolve_run_brand_out_of_base_brief_only():
    brand = review_html._resolve_run_brand(None, True)
    assert brand.name == "Your brand"
    assert brand.domain == "your-brand.com"
    assert brand.is_base is False


@pytest.mark.parametrize("domain,expected", [
    ("globalbot.com.br", "Globalbot"),
    ("tripleten.com", "Tripleten"),
    ("acme-robotics.io", "Acme Robotics"),
])
def test_brand_name_from_domain(domain, expected):
    assert review_html._brand_name_from_domain(domain) == expected


# ---------- helper functions (pure, no filesystem) ----------

@pytest.mark.parametrize("url,expected", [
    (None, "academy.nebius.com"),
    ("https://example.com/page", "example.com"),
    ("https://www.example.com/page", "example.com"),
])
def test_extract_domain(url, expected):
    assert review_html._extract_domain(url) == expected


def test_format_run_label_out_of_base_suffix():
    label = review_html._format_run_label("20260723-183525", "https://example.com", True)
    assert label == "23 Jul 18:35 · example.com · out-of-base"


def test_format_run_label_brief_only():
    label = review_html._format_run_label("20260723-183525", None, True)
    assert label.endswith("brief-only · out-of-base")


@pytest.mark.parametrize("text,fold_at,expected", [
    ("short text", 150, True),
    ("x" * 200, 150, False),                       # no punctuation before the fold
    ("Short sentence. " + "x" * 200, 150, True),    # sentence ends before the fold
])
def test_fold_ends_cleanly(text, fold_at, expected):
    assert review_html._fold_ends_cleanly(text, fold_at) is expected


def test_render_inline_bold_and_italic():
    out = review_html._render_inline("plain **bold** and *italic* text")
    assert "<strong>bold</strong>" in out
    assert "<em>italic</em>" in out
    assert "plain " in out


def test_esc_prevents_html_injection():
    out = review_html._esc('<script>alert(1)</script> & "quotes"')
    assert "<script>" not in out
    assert "&lt;script&gt;" in out


# ---------- run_brand (Context.dev Brand API) — real brand vs fallback ----------

SAMPLE_RUN_BRAND = {
    "name": "Globalbot",
    "domain": "globalbot.com.br",
    "colors": {"primary": "#fc6505", "secondary": ["#edb47a", "#269eee"]},
    "logo_data_uri": "data:image/jpeg;base64,AAAA",
}


def test_resolve_run_brand_out_of_base_with_run_brand_uses_real_identity():
    brand = review_html._resolve_run_brand(
        "https://globalbot.com.br/", True, SAMPLE_RUN_BRAND)
    assert brand.name == "Globalbot"
    assert brand.domain == "globalbot.com.br"
    assert brand.primary == "#fc6505"
    assert brand.logo_data_uri == "data:image/jpeg;base64,AAAA"
    assert brand.is_base is False


def test_resolve_run_brand_out_of_base_without_run_brand_falls_back():
    brand = review_html._resolve_run_brand("https://globalbot.com.br/", True, None)
    assert brand.name == "Globalbot"  # still derived from the domain
    assert brand.primary is None
    assert brand.logo_data_uri is None


def test_resolve_run_brand_base_run_ignores_run_brand_even_if_present():
    # The base Nebius identity must never be swapped out, even if a
    # run_brand.json happens to exist on disk for that run.
    brand = review_html._resolve_run_brand(
        "https://academy.nebius.com/business", False, SAMPLE_RUN_BRAND)
    assert brand.name == "Nebius Academy"
    assert brand.is_base is True
    assert brand.primary is None


def test_out_of_base_run_with_run_brand_shows_real_name_color_and_logo(oob_run_dir):
    run = _run_json(oob_run_dir)
    assert run["source_url"] == "https://globalbot.com.br/"
    (oob_run_dir / "run_brand.json").write_text(
        json.dumps(SAMPLE_RUN_BRAND), encoding="utf-8")

    html_text = review_html.render(oob_run_dir).read_text(encoding="utf-8")
    assert 'g-brand">Globalbot' in html_text
    assert 'li-name">Globalbot' in html_text
    assert "#fc6505" in html_text
    assert "data:image/jpeg;base64,AAAA" in html_text
    # The initial-square badge element is no longer rendered once a real
    # logo exists (the static .badge-initial CSS rule is always present).
    assert 'class="badge-initial"' not in html_text


def test_out_of_base_run_without_run_brand_still_falls_back_to_initial_badge(oob_run_dir):
    # No run_brand.json alongside run.json (the pre-existing behavior).
    assert not (oob_run_dir / "run_brand.json").exists()
    html_text = review_html.render(oob_run_dir).read_text(encoding="utf-8")
    assert "badge-initial" in html_text
    assert "#fc6505" not in html_text


def test_base_run_ignores_run_brand_json_if_present(clean_run_dir):
    # Even if a run_brand.json exists for a base (non out-of-base) run, the
    # base identity/logo must render exactly as before.
    (clean_run_dir / "run_brand.json").write_text(
        json.dumps(SAMPLE_RUN_BRAND), encoding="utf-8")
    html_text = review_html.render(clean_run_dir).read_text(encoding="utf-8")
    assert 'g-brand">Nebius Academy' in html_text
    assert "#fc6505" not in html_text
    assert html_text.count("data:image/png;base64,") == 1


# ---------- contrast / shading helpers ----------

@pytest.mark.parametrize("hex_color,expected", [
    ("#000000", "#ffffff"),   # black background -> white text
    ("#fc6505", "#0e0a17"),   # Globalbot orange, contrast vs white < 4.5 -> dark text
    ("#f1e9f0", "#0e0a17"),   # near-white background -> dark text
])
def test_contrast_text_color(hex_color, expected):
    assert review_html._contrast_text_color(hex_color) == expected


def test_shade_hex_lightens_and_darkens():
    assert review_html._shade_hex("#808080", 0.5) != "#808080"
    lighter = review_html._shade_hex("#808080", 0.5)
    darker = review_html._shade_hex("#808080", -0.5)
    # lighter should have a higher luminance than darker
    l1 = review_html._relative_luminance(review_html._hex_to_rgb(lighter))
    l2 = review_html._relative_luminance(review_html._hex_to_rgb(darker))
    assert l1 > l2
