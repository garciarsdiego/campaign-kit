"""src/contextdev.py brand_retrieve() tests — fixture-first, per-domain cache,
never raises. Run: python -m pytest -q"""

import json

import httpx
import pytest

from src import contextdev


@pytest.fixture
def fixtures_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(contextdev, "FIXTURES", tmp_path)
    return tmp_path


def test_base_domain_uses_legacy_fixture_name():
    assert contextdev._brand_fixture_name("academy.nebius.com") == "brand_retrieve"


def test_other_domain_gets_sanitized_per_domain_fixture_name():
    assert contextdev._brand_fixture_name("globalbot.com.br") == "brand_globalbot_com_br"
    assert contextdev._brand_fixture_name("Acme-Robotics.io") == "brand_acme_robotics_io"


def test_brand_retrieve_no_fixture_no_live_returns_none(fixtures_dir):
    assert contextdev.brand_retrieve("unknown-brand.example", live=False) is None


def test_brand_retrieve_reads_existing_fixture(fixtures_dir):
    (fixtures_dir / "brand_globalbot_com_br.json").write_text(
        json.dumps({"brand": {"title": "Globalbot"}}), encoding="utf-8")
    result = contextdev.brand_retrieve("globalbot.com.br", live=False)
    assert result is not None
    assert result["source"] == "fixture"
    assert result["data"]["brand"]["title"] == "Globalbot"


def test_brand_retrieve_live_caches_fixture(fixtures_dir, monkeypatch):
    payload = {"brand": {"title": "Acme", "colors": [{"hex": "#111111"}]}}

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return payload

    def fake_post(url, json=None, headers=None, timeout=None):
        assert json == {"domain": "acme.example"}
        return FakeResponse()

    monkeypatch.setattr(contextdev.httpx, "post", fake_post)
    monkeypatch.setenv("CONTEXT_API_KEY", "test-key")

    result = contextdev.brand_retrieve("acme.example", live=True)
    assert result["source"] == "live"
    assert result["data"] == payload

    cached = json.loads((fixtures_dir / "brand_acme_example.json").read_text(encoding="utf-8"))
    assert cached == payload


def test_brand_retrieve_live_failure_falls_back_to_stale_fixture(fixtures_dir, monkeypatch):
    (fixtures_dir / "brand_acme_example.json").write_text(
        json.dumps({"brand": {"title": "Acme (stale)"}}), encoding="utf-8")

    def fake_post(*args, **kwargs):
        raise httpx.ConnectError("network down")

    monkeypatch.setattr(contextdev.httpx, "post", fake_post)
    monkeypatch.setenv("CONTEXT_API_KEY", "test-key")

    result = contextdev.brand_retrieve("acme.example", live=True)
    assert "stale fixture used" in result["source"]
    assert result["data"]["brand"]["title"] == "Acme (stale)"


def test_brand_retrieve_live_failure_no_fixture_returns_none(fixtures_dir, monkeypatch):
    def fake_post(*args, **kwargs):
        raise httpx.ConnectError("network down")

    monkeypatch.setattr(contextdev.httpx, "post", fake_post)
    monkeypatch.setenv("CONTEXT_API_KEY", "test-key")

    assert contextdev.brand_retrieve("nobody-home.example", live=True) is None
