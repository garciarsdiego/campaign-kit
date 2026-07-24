"""FastAPI surface tests — run: python -m pytest -q

Fast and deterministic: no real LLM calls. Generation is exercised with a
monkeypatched pipeline.run_pipeline (real pipeline runs are covered by
tests/test_export.py + tests/test_validate.py on the core, and by manual
integration runs). pipeline.RUNS_DIR is monkeypatched to a tmp_path for every
test so nothing here ever touches the project's real runs/ folder.
"""

import json
import time

import pytest
from fastapi.testclient import TestClient

from src import api as api_module
from src import pipeline


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "RUNS_DIR", tmp_path)
    # Progress registry is module-global; keep tests isolated from each other.
    monkeypatch.setattr(api_module, "PROGRESS", {})
    return TestClient(api_module.app)


def _variant(n: int) -> dict:
    return {
        "core_angle": f"angle {n}",
        "hook_headlines": [f"hook {n}-{i}" for i in range(5)],
        "argument_headlines": [f"argument {n}-{i}" for i in range(5)],
        "cta_headlines": [f"cta {n}-{i}" for i in range(5)],
        "descriptions": [f"description {n}-{i}" for i in range(4)],
        "paths": ["assessment", "ai-readiness"],
    }


def _make_run(tmp_path, run_id: str, statuses: dict | None = None):
    statuses = statuses or {t: "ready_for_review" for t in pipeline.ASSET_ORDER}
    run_dir = tmp_path / run_id
    (run_dir / "assets").mkdir(parents=True)

    assets = [
        {"id": "google_rsa", "type": "google_rsa", "status": statuses["google_rsa"],
         "issues": [], "versions": [], "feedback": [],
         "content": {"variants": [_variant(1), _variant(2)]}},
        {"id": "linkedin", "type": "linkedin", "status": statuses["linkedin"],
         "issues": [], "versions": [], "feedback": [],
         "content": {"variants": [
             {"core_angle": "a1", "intro_text": "Intro one.", "headline": "Headline one",
              "cta_label": "Take the assessment"},
             {"core_angle": "a2", "intro_text": "Intro two.", "headline": "Headline two",
              "cta_label": "Get your map"},
         ]}},
        {"id": "nurture_email", "type": "nurture_email", "status": statuses["nurture_email"],
         "issues": [], "versions": [], "feedback": [],
         "content": {"subject": "Subject", "preheader": "Preheader",
                     "body_markdown": "Body copy.", "cta_label": "Take the assessment",
                     "cta_url": "https://example.com"}},
        {"id": "lp_hero", "type": "lp_hero", "status": statuses["lp_hero"],
         "issues": [], "versions": [], "feedback": [],
         "content": {"options": [
             {"lead_type": "pain", "headline": "h1", "subhead": "s1",
              "cta_label": "Take the assessment", "cta_url": "https://example.com"},
             {"lead_type": "outcome", "headline": "h2", "subhead": "s2",
              "cta_label": "Get your map", "cta_url": "https://example.com"},
         ]}},
    ]
    run_data = {
        "run_id": run_id, "mode": "fixtures", "out_of_base": False,
        "source_url": "https://academy.nebius.com/business", "short_brief": "",
        "started": "2026-07-23T20:00:00+00:00", "duration_s": 12.3,
        "brief": {"offer": "AI Readiness Assessment", "product_context": "x",
                  "audience": "Enterprise CLO", "master_pain": "pain", "promise": "promise",
                  "proofs": [], "prohibited_notes": []},
        "strategy": {"angles": [], "cadence": [], "channel_notes": "n"},
        "assets": assets,
        "usage": {"events": [], "totals": {"input_tokens": 1, "output_tokens": 2,
                                           "total_tokens": 3, "cost_usd_estimate": 0.001}},
        "timings": {},
    }
    (run_dir / "run.json").write_text(json.dumps(run_data), encoding="utf-8")
    return run_dir


# ---------- health / listing ----------

def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True}


def test_runs_list_and_get_real_run_on_disk(client, tmp_path):
    _make_run(tmp_path, "20260101-010101")
    r = client.get("/api/runs")
    assert r.status_code == 200
    runs = r.json()
    assert len(runs) == 1
    assert runs[0]["run_id"] == "20260101-010101"
    assert runs[0]["out_of_base"] is False
    assert "academy.nebius.com" in runs[0]["label"]

    r2 = client.get("/api/runs/20260101-010101")
    assert r2.status_code == 200
    assert r2.json()["brief"]["offer"] == "AI Readiness Assessment"

    r3 = client.get("/api/runs/does-not-exist")
    assert r3.status_code == 404


# ---------- generation (mocked pipeline) ----------

def _fake_run_data(run_id, url, short_brief, out_of_base, input_kind):
    return {
        "run_id": run_id, "mode": "fixtures", "out_of_base": out_of_base,
        "source_url": url, "input_kind": input_kind, "short_brief": short_brief or "",
        "duration_s": 1.2,
        "brief": {"offer": "o", "product_context": "p", "audience": "a",
                  "master_pain": "m", "promise": "pr", "proofs": [], "prohibited_notes": []},
        "strategy": {"angles": [], "cadence": [], "channel_notes": ""},
        "assets": [{"id": t, "type": t, "status": "ready_for_review", "issues": [],
                   "versions": [], "feedback": [], "content": {}}
                  for t in pipeline.ASSET_ORDER],
        "usage": {"events": [], "totals": {"input_tokens": 10, "output_tokens": 20,
                                           "total_tokens": 30, "cost_usd_estimate": 0.01}},
        "timings": {},
    }


def test_generate_reports_progress_via_mocked_pipeline(client, tmp_path, monkeypatch):
    def fake_run_pipeline(live=False, url=None, brief=None, attachment_text=None,
                          progress=print, on_stage=None, profile=None):
        run_id = "20990101-000000"
        run_dir = tmp_path / run_id
        (run_dir / "assets").mkdir(parents=True)
        # reading_page + building_knowledge fire as two SEPARATE events now.
        for stage in ("reading_page", "building_knowledge", "brief", "strategy"):
            on_stage(stage, "start")
            on_stage(stage, "done")
        for asset_type in pipeline.ASSET_ORDER:
            on_stage(pipeline.asset_stage_key(asset_type), "start")
            on_stage(pipeline.asset_stage_key(asset_type), "done")
        on_stage("validation", "start")
        on_stage("validation", "done")
        on_stage("save", "start")
        run_data = _fake_run_data(run_id, url, brief, False, "url")
        (run_dir / "run.json").write_text(json.dumps(run_data), encoding="utf-8")
        on_stage("save", "done")
        return run_dir

    monkeypatch.setattr(api_module.pipeline, "run_pipeline", fake_run_pipeline)

    r = client.post("/api/generate",
                    json={"url": "https://academy.nebius.com/business", "live": False})
    assert r.status_code == 200
    run_id = r.json()["run_id"]
    assert run_id == "20990101-000000"

    body = None
    for _ in range(50):
        pr = client.get(f"/api/generate/{run_id}/progress")
        assert pr.status_code == 200
        body = pr.json()
        if body["done"]:
            break
        time.sleep(0.02)

    assert body["done"] is True
    assert body["error"] is None
    assert body["pct"] == 1.0
    assert body["summary"]["tokens"] == 30
    assert any(s["key"] == "assets" and s["state"] == "done" for s in body["stages"])
    assert any(s["key"] == "reading_page" for s in body["stages"])
    assert any(s["key"] == "building_knowledge" for s in body["stages"])

    # the run created by the (mocked) pipeline is now a real, listable run
    r2 = client.get(f"/api/runs/{run_id}")
    assert r2.status_code == 200


def test_generate_propagates_quality_speed_as_profile_to_pipeline(client, tmp_path, monkeypatch):
    captured = {}

    def fake_run_pipeline(live=False, url=None, brief=None, attachment_text=None,
                          progress=print, on_stage=None, profile=None):
        captured["profile"] = profile
        run_id = "20990101-000002"
        run_dir = tmp_path / run_id
        (run_dir / "assets").mkdir(parents=True)
        on_stage("save", "start")
        run_data = _fake_run_data(run_id, url, brief, False, "url")
        (run_dir / "run.json").write_text(json.dumps(run_data), encoding="utf-8")
        on_stage("save", "done")
        return run_dir

    monkeypatch.setattr(api_module.pipeline, "run_pipeline", fake_run_pipeline)

    r = client.post("/api/generate", json={
        "url": "https://academy.nebius.com/business", "live": False, "quality_speed": 2})
    assert r.status_code == 200
    assert captured["profile"] == 2


def test_generate_rejects_quality_speed_out_of_range(client):
    r = client.post("/api/generate", json={
        "url": "https://academy.nebius.com/business", "live": False, "quality_speed": 7})
    assert r.status_code == 422


def test_quality_profiles_endpoint_mirrors_config(client):
    from src import llm
    r = client.get("/api/meta/quality-profiles")
    assert r.status_code == 200
    body = r.json()
    config = llm._models_config()
    assert body["default_level"] == str(config["default_profile"])
    levels = {row["level"]: row["label"] for row in body["levels"]}
    assert levels["4"] == "Quality"
    assert set(levels) == set(config["quality_speed_profiles"])


def test_run_json_profile_exposed_on_get_run(client, tmp_path):
    run_id = "20260101-050505"
    run_dir = _make_run(tmp_path, run_id)
    run_data = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    run_data["profile"] = {"level": "2", "label": "Fast"}
    (run_dir / "run.json").write_text(json.dumps(run_data), encoding="utf-8")

    r = client.get(f"/api/runs/{run_id}")
    assert r.status_code == 200
    assert r.json()["profile"] == {"level": "2", "label": "Fast"}


def test_generate_rejects_when_no_input_given(client):
    r = client.post("/api/generate", json={"live": False})
    assert r.status_code == 400
    assert "url" in r.json()["detail"].lower()


def test_generate_brief_only_skips_reading_page_and_marks_out_of_base(
        client, tmp_path, monkeypatch):
    """Contract: no URL -> reading_page never fires, out_of_base=true,
    source_url=null, input_kind='brief'. The /progress checklist must not
    even list a reading_page row (only what actually executes)."""
    captured = {}

    def fake_run_pipeline(live=False, url=None, brief=None, attachment_text=None,
                          progress=print, on_stage=None, profile=None):
        captured["url"] = url
        captured["brief"] = brief
        captured["attachment_text"] = attachment_text
        run_id = "20990101-000001"
        run_dir = tmp_path / run_id
        (run_dir / "assets").mkdir(parents=True)
        # no url at all -> no reading_page event, ever
        for stage in ("building_knowledge", "brief", "strategy"):
            on_stage(stage, "start")
            on_stage(stage, "done")
        for asset_type in pipeline.ASSET_ORDER:
            on_stage(pipeline.asset_stage_key(asset_type), "start")
            on_stage(pipeline.asset_stage_key(asset_type), "done")
        on_stage("validation", "start")
        on_stage("validation", "done")
        on_stage("save", "start")
        run_data = _fake_run_data(run_id, None, brief, True, "brief")
        (run_dir / "run.json").write_text(json.dumps(run_data), encoding="utf-8")
        on_stage("save", "done")
        return run_dir

    monkeypatch.setattr(api_module.pipeline, "run_pipeline", fake_run_pipeline)

    r = client.post("/api/generate",
                    json={"brief": "A short operator brief.", "live": False})
    assert r.status_code == 200
    run_id = r.json()["run_id"]
    assert captured["url"] is None
    assert captured["brief"] == "A short operator brief."

    body = None
    for _ in range(50):
        pr = client.get(f"/api/generate/{run_id}/progress")
        body = pr.json()
        if body["done"]:
            break
        time.sleep(0.02)

    assert body["done"] is True
    assert body["pct"] == 1.0
    assert not any(s["key"] == "reading_page" for s in body["stages"])
    assert any(s["key"] == "building_knowledge" for s in body["stages"])

    run_after = client.get(f"/api/runs/{run_id}").json()
    assert run_after["out_of_base"] is True
    assert run_after["source_url"] is None
    assert run_after["input_kind"] == "brief"


# ---------- approve / export gate ----------

def test_export_blocked_then_succeeds_after_approval(client, tmp_path):
    run_id = "20260101-020202"
    _make_run(tmp_path, run_id)

    r = client.post(f"/api/runs/{run_id}/export")
    assert r.status_code == 409
    missing = r.json()["missing"]
    assert any("google_rsa" in m for m in missing)

    for asset_type in pipeline.ASSET_ORDER:
        r_appr = client.post(f"/api/runs/{run_id}/assets/{asset_type}/approve")
        assert r_appr.status_code == 200
        assert r_appr.json()["run"]["assets"] is not None

    r2 = client.post(f"/api/runs/{run_id}/export")
    assert r2.status_code == 200
    names = {f["name"] for f in r2.json()["files"]}
    assert {"kit.md", "kit.json", "google_ads_editor.csv", "linkedin_ads.csv"} <= names

    r3 = client.get(f"/api/runs/{run_id}/export/kit.md")
    assert r3.status_code == 200
    assert b"AI Readiness Assessment" in r3.content


# ---------- review batch: disapproved-without-comment auto feedback ----------

def test_review_disapproved_variant_without_comment_generates_auto_feedback(
        client, tmp_path, monkeypatch):
    run_id = "20260101-030303"
    _make_run(tmp_path, run_id)
    captured = {}

    def fake_regenerate_with_feedback(record_dict, feedback_text, brief, strategy,
                                      audit=None, overrides=None, profile=None):
        captured["feedback_text"] = feedback_text
        from src.schemas import AssetRecord
        updated = dict(record_dict)
        updated["status"] = "ready_for_review"
        return AssetRecord.model_validate(updated), []

    monkeypatch.setattr(api_module.generate, "regenerate_with_feedback",
                        fake_regenerate_with_feedback)

    body = {"items": [
        {"asset_type": "google_rsa", "variant_index": 1, "status": "disapproved"},
        {"asset_type": "linkedin", "variant_index": 0, "status": "approved"},  # no regen expected
    ]}
    r = client.post(f"/api/runs/{run_id}/review", json=body)
    assert r.status_code == 200
    data = r.json()
    assert data["regenerated"] == ["google_rsa"]
    assert "Replace variant 2" in captured["feedback_text"]

    # informational status persisted for the asset that did NOT regenerate...
    run_after = client.get(f"/api/runs/{run_id}").json()
    assert run_after["variant_status"]["linkedin"]["0"] == "approved"
    # ...but regeneration resets variant_status for the asset it touched: the
    # "1": "disapproved" label was about content that no longer exists.
    assert run_after["variant_status"]["google_rsa"] == {}


def test_review_comment_cites_variant_number(client, tmp_path, monkeypatch):
    run_id = "20260101-040404"
    _make_run(tmp_path, run_id)
    captured = {}

    def fake_regenerate_with_feedback(record_dict, feedback_text, brief, strategy,
                                      audit=None, overrides=None, profile=None):
        captured["feedback_text"] = feedback_text
        from src.schemas import AssetRecord
        updated = dict(record_dict)
        updated["status"] = "ready_for_review"
        return AssetRecord.model_validate(updated), []

    monkeypatch.setattr(api_module.generate, "regenerate_with_feedback",
                        fake_regenerate_with_feedback)

    body = {"items": [
        {"asset_type": "nurture_email", "variant_index": None,
         "comment": "too formal, loosen it up"},
    ]}
    r = client.post(f"/api/runs/{run_id}/review", json=body)
    assert r.status_code == 200
    assert r.json()["regenerated"] == ["nurture_email"]
    assert "too formal" in captured["feedback_text"]


# ---------- upload one-pager ----------

def test_upload_onepager_pdf_without_live_returns_400(client):
    r = client.post("/api/upload-onepager",
                    files={"file": ("doc.pdf", b"%PDF-1.4 fake bytes", "application/pdf")})
    assert r.status_code == 400
    assert "live" in r.json()["detail"].lower()


def test_upload_onepager_txt_is_read_directly(client):
    r = client.post("/api/upload-onepager",
                    files={"file": ("note.txt", b"hello from a one-pager", "text/plain")})
    assert r.status_code == 200
    assert r.json()["text"] == "hello from a one-pager"
