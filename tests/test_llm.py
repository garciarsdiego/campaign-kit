"""Tests for the quality/speed dial's resolution logic in src/llm.py
(resolve_profile). No real LLM calls — pure config merge logic against the
real config/models.yml (kept in sync deliberately: these tests are the
guardrail that the yml's shape stays exactly what resolve_profile expects).
"""

import pytest

from src import llm


def test_default_profile_is_4_when_none_given():
    resolved = llm.resolve_profile(None)
    assert resolved["profile"]["level"] == "4"
    assert resolved["profile"]["label"] == "Quality"


def test_default_profile_matches_config_default_profile_key():
    base = llm._models_config()
    resolved = llm.resolve_profile(None)
    assert resolved["profile"]["level"] == str(base["default_profile"])


def test_profile_accepts_int_or_str():
    assert llm.resolve_profile(2)["profile"]["level"] == "2"
    assert llm.resolve_profile("2")["profile"]["level"] == "2"


def test_unknown_profile_raises():
    with pytest.raises(ValueError):
        llm.resolve_profile("9")


def test_profile_1_overrides_generate_regenerate_brief_strategy_models():
    resolved = llm.resolve_profile("1")
    assert resolved["stages"]["generate"]["model"] == "gpt-5.6-luna"
    assert resolved["stages"]["regenerate"]["model"] == "gpt-5.6-luna"
    assert resolved["stages"]["brief"]["model"] == "gpt-5.6-terra"
    assert resolved["stages"]["brief"]["reasoning_effort"] == "low"
    assert resolved["stages"]["strategy"]["model"] == "gpt-5.6-terra"


def test_profile_4_baseline_leaves_every_stage_untouched():
    base = llm._models_config()
    resolved = llm.resolve_profile("4")
    for stage_name, stage_cfg in base["stages"].items():
        assert resolved["stages"][stage_name] == stage_cfg


def test_profile_override_is_shallow_merge_keeps_untouched_keys():
    # profile "2" only overrides brief.model — brief.reasoning_effort and
    # brief.temperature must survive unchanged from the base stage config.
    base = llm._models_config()
    resolved = llm.resolve_profile("2")
    assert resolved["stages"]["brief"]["model"] == "gpt-5.6-terra"
    assert resolved["stages"]["brief"]["reasoning_effort"] == base["stages"]["brief"]["reasoning_effort"]
    assert resolved["stages"]["brief"]["temperature"] == base["stages"]["brief"]["temperature"]


def test_profile_5_raises_critic_fix_attempts_limit_only():
    base = llm._models_config()
    resolved = llm.resolve_profile("5")
    assert resolved["limits"]["critic_fix_attempts"] == 2
    assert resolved["limits"]["max_regenerations_per_asset"] == \
        base["limits"]["max_regenerations_per_asset"]


def test_critic_and_kb_build_are_never_overridden_by_any_profile(monkeypatch):
    """Even if a profile's config tried to override critic/kb_build, the
    guard must ignore it — simulated here by monkeypatching a hostile
    profile onto a fresh copy of the config, since config/models.yml itself
    (correctly) never attempts this."""
    base = llm._models_config()
    hostile_profile = {
        "label": "Hostile",
        "stages": {
            "critic": {"model": "gpt-5.6-luna", "reasoning_effort": "low"},
            "kb_build": {"model": "gpt-5.6-luna"},
            "generate": {"model": "gpt-5.6-luna"},
        },
    }
    base["quality_speed_profiles"]["9"] = hostile_profile

    def fake_models_config():
        return base

    monkeypatch.setattr(llm, "_models_config", fake_models_config)

    resolved = llm.resolve_profile("9")
    assert resolved["stages"]["critic"] == base["stages"]["critic"]
    assert resolved["stages"]["kb_build"] == base["stages"]["kb_build"]
    # the non-protected override in the same hostile profile still applies —
    # proves the guard is specific to critic/kb_build, not a blanket no-op
    assert resolved["stages"]["generate"]["model"] == "gpt-5.6-luna"


def test_call_stage_never_overrides_critic_stage_even_with_explicit_profile(monkeypatch):
    """call_stage("critic", ..., profile=<anything>) must still resolve the
    critic stage config from the base — profile is accepted but inert for
    this stage, per the trust-layer guarantee."""
    captured = {}

    def fake_post(body, api_key, timeout, model):
        captured["model"] = body["model"]
        return {"output": [{"type": "message",
                            "content": [{"type": "output_text", "text": '{"x": 1}'}]}],
               "usage": {}}

    monkeypatch.setattr(llm, "_post", fake_post)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    from pydantic import BaseModel

    class _Dummy(BaseModel):
        x: int

    llm.call_stage("critic", "prompt", {}, _Dummy, profile="1")
    base = llm._models_config()
    assert captured["model"] == base["stages"]["critic"]["model"]
