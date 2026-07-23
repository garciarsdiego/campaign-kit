"""CSV/kit export regression tests — run: python -m pytest -q"""

import copy
import csv
import io
import json
import sys

import pytest

from src.export import build_google_ads_csv, render_asset_markdown, unapproved_assets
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


def test_unapproved_assets_lists_only_non_approved():
    run = rsa_run()
    assert unapproved_assets(run) == []
    run["assets"][0]["status"] = "ready_for_review"
    assert unapproved_assets(run) == ["google_rsa (ready_for_review)"]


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
