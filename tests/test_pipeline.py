"""Fast deterministic tests for src/pipeline.py's flexible-input plumbing —
no LLM calls, no network. Full end-to-end runs (real KB/brief/strategy/asset
generation) are covered by the mocked-pipeline tests in tests/test_api.py and
by manual live verification against the real OpenAI/Context.dev APIs."""

import pytest

from src import pipeline


def test_run_pipeline_raises_when_nothing_provided(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "RUNS_DIR", tmp_path)
    with pytest.raises(ValueError):
        pipeline.run_pipeline(url=None, brief=None, attachment_text=None)
    # no orphan run folder left behind — the guard fires before mkdir
    assert list(tmp_path.iterdir()) == []


def test_compose_short_brief_joins_brief_and_attachment():
    combined = pipeline._compose_short_brief("Main brief text.", "One-pager content.")
    assert "Main brief text." in combined
    assert "One-pager content." in combined
    assert "[Attached one-pager]" in combined


def test_compose_short_brief_none_when_both_empty():
    assert pipeline._compose_short_brief(None, None) is None
    assert pipeline._compose_short_brief("  ", "") is None


def test_compose_short_brief_brief_only():
    assert pipeline._compose_short_brief("Just a brief.", None) == "Just a brief."


def test_input_kind_combinations():
    assert pipeline._input_kind(True, False, False) == "url"
    assert pipeline._input_kind(False, True, False) == "brief"
    assert pipeline._input_kind(False, False, True) == "file"
    assert pipeline._input_kind(False, True, True) == "brief+file"
    assert pipeline._input_kind(True, True, True) == "url+brief+file"


def test_asset_stage_key_prefixes_bare_type():
    assert pipeline.asset_stage_key("google_rsa") == "asset_google_rsa"
    assert pipeline.asset_stage_key("lp_hero") == "asset_lp_hero"


def test_unknown_url_without_live_raises_friendly_runtime_error(tmp_path, monkeypatch):
    """Reproduces the reported bug ('coloquei um site e não puxou nada'): a
    non-base URL with live=False and no cached fixture must fail loudly with
    an actionable message, and must not leave an orphan run folder."""
    monkeypatch.setattr(pipeline, "RUNS_DIR", tmp_path)
    with pytest.raises(RuntimeError) as excinfo:
        pipeline.run_pipeline(
            url="https://totally-unknown-test-domain-zzz.example/no-fixture-here",
            live=False)
    message = str(excinfo.value).lower()
    assert "live" in message
    assert "cached" in message or "fixture" in message
    # the failure happened before run.json was ever written — no debris left
    assert list(tmp_path.iterdir()) == []
