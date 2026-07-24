"""CSV/kit export regression tests — run: python -m pytest -q"""

import copy
import csv
import io
import json
import sys

import pytest

from src.export import (build_google_ads_csv, render_asset_markdown,
                        unapproved_assets, run_base_url, final_url_warning,
                        build_kit_md, utm_url)
from src import export


def rsa_run(variant_overrides: dict | None = None) -> dict:
    variant = {
        "core_angle": "Paying for AI without results",
        "hook_headlines": [f"Hook {c}" for c in "ABCDE"],
        "argument_headlines": [f"Argument {c}" for c in "ABCDE"],
        "cta_headlines": [f"CTA {c}" for c in "ABCDE"],
        "descriptions": [f"Description {c}" for c in "ABCD"],
        "paths": ["assessment", "ai-readiness"],
    }
    variant.update(variant_overrides or {})
    return {
        "run_id": "test",
        "assets": [{
            "id": "google_rsa-1", "type": "google_rsa",
            "status": "approved", "issues": [], "versions": [],
            "content": {"variants": [variant]},
        }],
    }


def parse_csv(text: str) -> tuple[list[str], list[dict]]:
    rows = list(csv.reader(io.StringIO(text)))
    header = rows[0]
    return header, [dict(zip(header, row, strict=True)) for row in rows[1:]]


def test_full_variant_stays_aligned():
    header, rows = parse_csv(build_google_ads_csv(rsa_run()))
    assert len(header) == 25
    row = rows[0]
    assert row["Path 1"] == "assessment"
    assert row["Path 2"] == "ai-readiness"
    assert row["Final URL"].startswith("https://")


def test_three_descriptions_do_not_shift_columns():
    # 3 descriptions is valid per platform_specs.yml — the CSV must pad,
    # never let paths land in "Description 4" or drop the Final URL
    run = rsa_run({"descriptions": [f"Description {c}" for c in "ABC"]})
    header, rows = parse_csv(build_google_ads_csv(run))  # strict=True: no ragged row
    row = rows[0]
    assert row["Description 4"] == ""
    assert row["Path 1"] == "assessment"
    assert row["Path 2"] == "ai-readiness"
    assert row["Final URL"].startswith("https://")


def test_short_headline_list_is_padded():
    run = rsa_run({"hook_headlines": ["Hook A", "Hook B"],
                   "argument_headlines": ["Argument A", "Argument B"],
                   "cta_headlines": ["CTA A", "CTA B"]})  # 6 total — spec minimum
    header, rows = parse_csv(build_google_ads_csv(run))
    row = rows[0]
    assert row["Headline 6"] == "CTA B"
    assert row["Headline 7"] == ""
    assert row["Headline 15"] == ""
    assert row["Final URL"].startswith("https://")


def test_markdown_render_survives_wrong_path_count():
    record = rsa_run({"paths": ["assessment"]})["assets"][0]
    md = render_asset_markdown(record)  # must not raise IndexError
    assert "**Paths**: /assessment" in md


NEBIUS_DOMAIN = "academy.nebius.com"


def test_out_of_base_run_with_source_url_uses_it_end_to_end():
    run = rsa_run()
    run["out_of_base"] = True
    run["source_url"] = "https://routecerta.example/logistics"
    header, rows = parse_csv(build_google_ads_csv(run))
    assert rows[0]["Final URL"].startswith("https://routecerta.example/logistics?")
    assert NEBIUS_DOMAIN not in rows[0]["Final URL"]


def test_out_of_base_brief_only_run_never_exports_nebius_url():
    # regression: out_of_base=true + source_url=None used to silently fall
    # back to the Nebius assessment base_url — every Final URL in an
    # unrelated company's kit pointed at Nebius's landing page
    run = rsa_run()
    run["out_of_base"] = True
    run["source_url"] = None
    csv_text = build_google_ads_csv(run)
    header, rows = parse_csv(csv_text)
    assert rows[0]["Final URL"] == ""
    assert NEBIUS_DOMAIN not in csv_text
    assert export.final_url_warning(run) is not None


def test_out_of_base_hash_placeholder_cta_url_does_not_count():
    # real brief-only runs carry '#' placeholder CTAs (truthy!) — not a
    # usable Final URL base; only absolute http(s) URLs qualify
    run = rsa_run()
    run["out_of_base"] = True
    run["source_url"] = None
    run["assets"].append(_hero_asset("#"))
    assert export.run_base_url(run) == ""


def test_unapproved_assets_lists_only_non_approved():
    run = rsa_run()
    assert unapproved_assets(run) == []
    run["assets"][0]["status"] = "ready_for_review"
    assert unapproved_assets(run) == ["google_rsa (ready_for_review)"]


# ---------- run_base_url / Final URL priority: (a) source_url, (b) asset
# cta_url fallback for out-of-base runs with no source_url, (c) empty + warning
# ---------- (see docs/run-format.md and src/export.py run_base_url()) ----------

def _run_with(out_of_base, source_url, assets=None):
    return {
        "run_id": "test",
        "mode": "fixtures",
        "out_of_base": out_of_base,
        "source_url": source_url,
        "brief": {"offer": "AI Readiness Assessment", "audience": "CLOs"},
        "assets": assets if assets is not None else [],
    }


def _hero_asset(cta_url):
    return {"id": "lp_hero", "type": "lp_hero", "status": "approved",
           "issues": [], "versions": [],
           "content": {"options": [
               {"lead_type": "pain", "headline": "h", "subhead": "s",
                "cta_label": "Take it", "cta_url": cta_url},
               {"lead_type": "outcome", "headline": "h2", "subhead": "s2",
                "cta_label": "Take it", "cta_url": ""},
           ]}}


def _email_asset(cta_url):
    return {"id": "nurture_email", "type": "nurture_email", "status": "approved",
           "issues": [], "versions": [],
           "content": {"subject": "s", "preheader": "p", "body_markdown": "b",
                       "cta_label": "Take it", "cta_url": cta_url}}


def test_run_base_url_priority_a_source_url_wins_even_out_of_base():
    run = _run_with(True, "https://globalbot.com.br/",
                    assets=[_hero_asset("https://other-cta.example.com")])
    assert run_base_url(run) == "https://globalbot.com.br/"


def test_run_base_url_base_run_with_no_source_url_returns_none_for_config_default():
    run = _run_with(False, None)
    assert run_base_url(run) is None
    assert utm_url("google_rsa", "google_rsa-v1", run_base_url(run)).startswith(
        "https://academy.nebius.com/business/ai-adoption-assessment/en")


def test_run_base_url_priority_b_falls_back_to_hero_cta_url():
    run = _run_with(True, None, assets=[_hero_asset("https://globalbot.com.br/landing")])
    assert run_base_url(run) == "https://globalbot.com.br/landing"


def test_run_base_url_priority_b_falls_back_to_email_cta_url_when_no_hero():
    run = _run_with(True, None, assets=[_email_asset("https://globalbot.com.br/email-landing")])
    assert run_base_url(run) == "https://globalbot.com.br/email-landing"


def test_run_base_url_priority_c_empty_string_when_nothing_resolvable():
    run = _run_with(True, None, assets=[_hero_asset(""), _email_asset("")])
    assert run_base_url(run) == ""


def test_run_base_url_priority_b_never_falls_back_to_nebius_base_domain():
    # A cta_url pointing at the Nebius assessment domain is exactly the
    # placeholder/leftover value this fallback must reject — an out-of-base
    # run landing on that domain is the original bug.
    nebius_url = "https://academy.nebius.com/business/ai-adoption-assessment/en"
    run = _run_with(True, None, assets=[_hero_asset(nebius_url)])
    assert run_base_url(run) == ""


def test_utm_url_returns_empty_string_for_empty_base_never_the_nebius_default():
    assert utm_url("google_rsa", "google_rsa-v1", "") == ""


def test_final_url_warning_present_only_in_priority_c_case():
    unresolved = _run_with(True, None, assets=[_hero_asset("")])
    assert final_url_warning(unresolved) == (
        "Final URL not set — provide the destination before importing.")

    resolved = _run_with(True, "https://globalbot.com.br/")
    assert final_url_warning(resolved) is None

    base_run = _run_with(False, None)
    assert final_url_warning(base_run) is None


def test_kit_md_carries_the_warning_when_final_url_unresolved():
    run = rsa_run()
    run.update({"mode": "fixtures", "out_of_base": True, "source_url": None,
               "brief": {"offer": "Offer", "audience": "Audience"}})
    kit_md = build_kit_md(run)
    assert "Final URL not set" in kit_md


def test_kit_md_has_no_warning_for_base_run():
    run = rsa_run()
    run.update({"mode": "fixtures", "out_of_base": False, "source_url": None,
               "brief": {"offer": "Offer", "audience": "Audience"}})
    kit_md = build_kit_md(run)
    assert "Final URL not set" not in kit_md


def test_cli_export_blocked_without_force(tmp_path, monkeypatch):
    # the CLI mirrors the app's approval gate: no --force, no export
    run = rsa_run({"paths": ["assessment", "ai-readiness"]})
    run["assets"][0]["status"] = "ready_for_review"
    (tmp_path / "run.json").write_text(json.dumps(run), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["export", "--run", str(tmp_path)])
    with pytest.raises(SystemExit) as excinfo:
        export.main()
    assert excinfo.value.code == 1
    assert not (tmp_path / "export").exists()  # nothing was written
