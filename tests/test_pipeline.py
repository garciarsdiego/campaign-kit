"""Fast deterministic tests for src/pipeline.py's flexible-input plumbing —
no LLM calls, no network. Full end-to-end runs (real KB/brief/strategy/asset
generation) are covered by the mocked-pipeline tests in tests/test_api.py and
by manual live verification against the real OpenAI/Context.dev APIs."""

import sys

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


# ---------- quality/speed profile plumbing ----------

def test_run_pipeline_rejects_unknown_profile_before_creating_run_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "RUNS_DIR", tmp_path)
    with pytest.raises(ValueError):
        pipeline.run_pipeline(url=pipeline.DEFAULT_URL, profile="9")
    assert list(tmp_path.iterdir()) == []


def test_cli_accepts_profile_flag_and_passes_it_through(monkeypatch):
    captured = {}

    def fake_run_pipeline(**kwargs):
        captured.update(kwargs)
        return None

    monkeypatch.setattr(pipeline, "run_pipeline", fake_run_pipeline)
    monkeypatch.setattr(sys, "argv", ["pipeline", "--profile", "2", "--short-brief", "x"])
    pipeline.main()

    assert captured["profile"] == "2"


def test_cli_profile_defaults_to_none_when_flag_omitted(monkeypatch):
    captured = {}

    def fake_run_pipeline(**kwargs):
        captured.update(kwargs)
        return None

    monkeypatch.setattr(pipeline, "run_pipeline", fake_run_pipeline)
    monkeypatch.setattr(sys, "argv", ["pipeline", "--short-brief", "x"])
    pipeline.main()

    assert captured["profile"] is None


def test_cli_rejects_out_of_range_profile(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["pipeline", "--profile", "6", "--short-brief", "x"])
    with pytest.raises(SystemExit) as exc:
        pipeline.main()
    assert exc.value.code == 2  # argparse's own usage-error exit code


# ---------- run_brand resolution (Context.dev Brand API) ----------

def test_pick_logo_url_prefers_icon_type():
    logos = [
        {"type": "logo", "url": "https://x/wide.png"},
        {"type": "icon", "url": "https://x/icon.png"},
    ]
    assert pipeline._pick_logo_url(logos) == "https://x/icon.png"


def test_pick_logo_url_falls_back_to_first_when_no_icon():
    logos = [{"type": "logo", "url": "https://x/wide.png"}]
    assert pipeline._pick_logo_url(logos) == "https://x/wide.png"


def test_pick_logo_url_none_when_empty():
    assert pipeline._pick_logo_url([]) is None


def test_sniff_image_mime_detects_real_bytes_over_mislabeled_extension():
    # brand.dev has been observed serving a JPEG payload behind a .png URL —
    # the sniff must trust the actual bytes, not the URL/header.
    jpeg_bytes = b"\xff\xd8\xff\xe0" + b"\x00" * 20
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 20
    assert pipeline._sniff_image_mime(jpeg_bytes) == "image/jpeg"
    assert pipeline._sniff_image_mime(png_bytes) == "image/png"
    assert pipeline._sniff_image_mime(b"<svg xmlns='...'></svg>") == "image/svg+xml"
    assert pipeline._sniff_image_mime(b"not an image") is None


def test_download_logo_data_uri_none_when_no_url():
    assert pipeline._download_logo_data_uri(None) is None


def test_download_logo_data_uri_rejects_oversize(monkeypatch):
    class FakeResponse:
        headers = {"content-type": "image/png"}
        content = b"\x89PNG\r\n\x1a\n" + b"0" * (pipeline.MAX_LOGO_BYTES + 1)

        def raise_for_status(self):
            pass

    monkeypatch.setattr(pipeline.httpx, "get", lambda *a, **k: FakeResponse())
    assert pipeline._download_logo_data_uri("https://x/big.png") is None


def test_download_logo_data_uri_uses_sniffed_mime_over_mismatched_header(monkeypatch):
    class FakeResponse:
        headers = {"content-type": "image/png"}  # mislabeled — bytes are JPEG
        content = b"\xff\xd8\xff\xe0" + b"0" * 20

        def raise_for_status(self):
            pass

    monkeypatch.setattr(pipeline.httpx, "get", lambda *a, **k: FakeResponse())
    uri = pipeline._download_logo_data_uri("https://x/logo.png")
    assert uri.startswith("data:image/jpeg;base64,")


def test_download_logo_data_uri_none_on_network_failure(monkeypatch):
    def raise_error(*a, **k):
        raise OSError("network down")

    monkeypatch.setattr(pipeline.httpx, "get", raise_error)
    assert pipeline._download_logo_data_uri("https://x/logo.png") is None


def test_resolve_run_brand_writes_name_colors_and_logo(monkeypatch):
    fake_brand_data = {
        "brand": {
            "title": "Acme Corp",
            "colors": [{"hex": "#111111"}, {"hex": "#222222"}, {"hex": "#333333"}],
            "logos": [{"type": "icon", "url": "https://x/icon.png"}],
        }
    }
    monkeypatch.setattr(pipeline.contextdev, "brand_retrieve",
                        lambda domain, live=False: {"data": fake_brand_data, "source": "fixture"})
    monkeypatch.setattr(pipeline, "_download_logo_data_uri", lambda url: "data:image/png;base64,AAA=")

    events = []
    run_brand = pipeline._resolve_run_brand("https://acme.example/page", False, events.append)

    assert run_brand == {
        "name": "Acme Corp",
        "domain": "acme.example",
        "colors": {"primary": "#111111", "secondary": ["#222222", "#333333"]},
        "logo_data_uri": "data:image/png;base64,AAA=",
    }
    assert events[0]["event"] == "brand_resolved"
    assert events[0]["primary"] == "#111111"


def test_resolve_run_brand_unavailable_logs_and_returns_none(monkeypatch):
    monkeypatch.setattr(pipeline.contextdev, "brand_retrieve", lambda domain, live=False: None)
    events = []
    result = pipeline._resolve_run_brand("https://nobody.example/", False, events.append)
    assert result is None
    assert events[0] == {"event": "brand_unavailable", "domain": "nobody.example"}


def test_resolve_run_brand_never_raises_on_unexpected_exception(monkeypatch):
    def boom(domain, live=False):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(pipeline.contextdev, "brand_retrieve", boom)
    events = []
    result = pipeline._resolve_run_brand("https://nobody.example/", False, events.append)
    assert result is None
    assert events[0]["event"] == "brand_unavailable"
    assert "kaboom" in events[0]["warning"]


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
