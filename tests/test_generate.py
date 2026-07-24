"""Fast deterministic tests for src/generate.py's generate→validate→regenerate
loop — no real LLM calls (llm.call_stage is monkeypatched with canned
content). Covers the zero-warns policy: an asset only reaches
'ready_for_review' with ZERO errors AND ZERO warns; the regeneration loop
fires on warns too (same max-attempts budget), and anything left after that
escalates to 'needs_human_edit' with the remaining issues attached.
"""

from src import generate


# 300 chars, first sentence ends at ~char 138 — passes the LinkedIn
# fold_sentence_end rule but still trips the soft_char_limit WARN (soft max
# is 150 chars). Zero errors, exactly one warn — same text proven clean-of-
# errors in tests/test_validate.py.
WARN_ONLY_INTRO = (
    "Teams keep deploying AI tools across every function and then wait for outcomes "
    "that never arrive because capability was not assessed first. A readiness baseline "
    "shows where each team stands and what to build next before the budget conversation "
    "moves into the next planning cycle for the organization.")

CLEAN_INTRO = ("Teams keep deploying AI tools and waiting for outcomes while "
              "capability stays unmeasured for months.")


def _variant(intro_text: str, tag: str) -> dict:
    return {
        "core_angle": f"angle {tag}",
        "intro_text": intro_text,
        "headline": f"AI readiness baseline {tag}",
        "cta_label": "Take the assessment",
    }


def _linkedin_set(intro_text: str) -> dict:
    # LinkedInSet requires 2-3 variants — pair the variant under test with a
    # second, always-clean one so any leftover issue is unambiguously about
    # the first variant's intro_text.
    return {"variants": [_variant(intro_text, "a"), _variant(CLEAN_INTRO, "b")]}


class _FakeCallStage:
    """Returns canned {"data", "usage", "model"} results in call order,
    repeating the last one if more calls happen than entries provided.

    'critic' calls are handled out of band with a fixed 'pass' verdict —
    this file only exercises the deterministic generate/validate/regenerate
    loop; the critic stage's own pass/revise/escalate behavior is covered by
    tests/test_critic.py."""

    def __init__(self, contents: list[dict]):
        self.contents = contents
        self.calls: list[str] = []
        self._content_calls = 0

    def __call__(self, stage_name, prompt_text, input_payload, schema_model, profile=None):
        self.calls.append(stage_name)
        if stage_name == "critic":
            data = schema_model.model_validate(
                {"asset_type": "linkedin", "verdict": "pass", "notes": []}).model_dump()
            return {"data": data, "usage": {"input_tokens": 10, "output_tokens": 10,
                                            "total_tokens": 20}, "model": "fake-model"}
        index = min(self._content_calls, len(self.contents) - 1)
        self._content_calls += 1
        data = schema_model.model_validate(self.contents[index]).model_dump()
        return {"data": data, "usage": {"input_tokens": 10, "output_tokens": 10,
                                        "total_tokens": 20}, "model": "fake-model"}


def test_clean_asset_is_ready_for_review_with_no_regeneration(monkeypatch):
    fake = _FakeCallStage([_linkedin_set(CLEAN_INTRO)])
    monkeypatch.setattr(generate.llm, "call_stage", fake)

    record, _events = generate.generate_asset("linkedin", brief={}, strategy={})

    assert record.status == "ready_for_review"
    assert record.issues == []
    assert len(record.versions) == 1
    # no regeneration attempted; the clean asset still goes through the critic
    assert fake.calls == ["generate", "critic"]


def test_warn_only_asset_regenerates_and_resolves_to_ready_for_review(monkeypatch):
    fake = _FakeCallStage([_linkedin_set(WARN_ONLY_INTRO),   # generate: 1 warn, 0 errors
                          _linkedin_set(CLEAN_INTRO)])        # regenerate: clean
    monkeypatch.setattr(generate.llm, "call_stage", fake)

    record, _events = generate.generate_asset("linkedin", brief={}, strategy={})

    assert fake.calls == ["generate", "regenerate", "critic"]
    assert record.status == "ready_for_review"
    assert record.issues == []
    assert len(record.versions) == 2


def test_persistent_warn_escalates_to_needs_human_edit_after_max_attempts(monkeypatch):
    # Every call — generate and both regenerations — returns the same
    # warn-only content, so it never clears.
    fake = _FakeCallStage([_linkedin_set(WARN_ONLY_INTRO)])
    monkeypatch.setattr(generate.llm, "call_stage", fake)

    record, _events = generate.generate_asset("linkedin", brief={}, strategy={})

    # max_regenerations_per_asset is 2 (config/models.yml) -> 1 generate + 2 regenerate
    assert fake.calls == ["generate", "regenerate", "regenerate"]
    assert record.status == "needs_human_edit"
    assert len(record.issues) >= 1
    assert any(i.rule == "soft_char_limit" for i in record.issues)
    assert all(i.level == "warn" for i in record.issues)  # zero errors, still blocked by the warn
    assert len(record.versions) == 3


def test_regenerate_with_feedback_needs_human_edit_when_warn_remains(monkeypatch):
    fake = _FakeCallStage([_linkedin_set(WARN_ONLY_INTRO)])
    monkeypatch.setattr(generate.llm, "call_stage", fake)

    original = {
        "id": "linkedin", "type": "linkedin", "status": "ready_for_review",
        "issues": [], "versions": [], "feedback": [],
        "content": _linkedin_set(CLEAN_INTRO),
    }
    record, _events = generate.regenerate_with_feedback(
        original, "make the first variant punchier", brief={}, strategy={})

    assert record.status == "needs_human_edit"
    assert len(record.issues) >= 1


def test_regenerate_with_feedback_ready_for_review_when_clean(monkeypatch):
    fake = _FakeCallStage([_linkedin_set(CLEAN_INTRO)])
    monkeypatch.setattr(generate.llm, "call_stage", fake)

    original = {
        "id": "linkedin", "type": "linkedin", "status": "needs_human_edit",
        "issues": [], "versions": [], "feedback": [],
        "content": _linkedin_set(WARN_ONLY_INTRO),
    }
    record, _events = generate.regenerate_with_feedback(
        original, "tighten the intro", brief={}, strategy={})

    assert record.status == "ready_for_review"
    assert record.issues == []


def test_generate_asset_passes_profile_through_to_call_stage(monkeypatch):
    """The 'profile' kwarg reaches every generate/regenerate call_stage call
    unchanged — proves src/generate.py threads it rather than dropping it."""
    seen_profiles = []

    class _ProfileSpy:
        def __call__(self, stage_name, prompt_text, input_payload, schema_model, profile=None):
            seen_profiles.append((stage_name, profile))
            if stage_name == "critic":
                data = schema_model.model_validate(
                    {"asset_type": "linkedin", "verdict": "pass", "notes": []}).model_dump()
                return {"data": data, "usage": {"input_tokens": 1, "output_tokens": 1,
                                                "total_tokens": 2}, "model": "fake-model"}
            data = schema_model.model_validate(_linkedin_set(CLEAN_INTRO)).model_dump()
            return {"data": data, "usage": {"input_tokens": 1, "output_tokens": 1,
                                            "total_tokens": 2}, "model": "fake-model"}

    monkeypatch.setattr(generate.llm, "call_stage", _ProfileSpy())
    generate.generate_asset("linkedin", brief={}, strategy={}, profile="2")

    assert ("generate", "2") in seen_profiles
    # the critic call is never given the operator's profile — the trust
    # layer stays independent of the quality/speed dial (see _call_critic).
    assert ("critic", None) in seen_profiles
    assert not any(stage == "critic" and profile == "2" for stage, profile in seen_profiles)


def test_generate_asset_uses_profile_5_higher_max_regenerations_unaffected_but_critic_fix_attempts_raised(
        monkeypatch):
    """Profile '5' raises limits.critic_fix_attempts to 2 (config/models.yml)
    — confirm generate.py actually reads that from the resolved profile, not
    the hardcoded base config, by forcing two consecutive 'revise' verdicts
    and checking a second fix attempt is actually made (base config only
    allows 1)."""
    calls = {"critic": 0}

    class _Script:
        def __call__(self, stage_name, prompt_text, input_payload, schema_model, profile=None):
            if stage_name == "critic":
                calls["critic"] += 1
                verdict = "revise" if calls["critic"] <= 2 else "pass"
                notes = [] if verdict == "pass" else [
                    {"variant_index": 0, "issue": "generic", "fix_direction": "be specific"}]
                data = schema_model.model_validate(
                    {"asset_type": "linkedin", "verdict": verdict, "notes": notes}).model_dump()
                return {"data": data, "usage": {"input_tokens": 1, "output_tokens": 1,
                                                "total_tokens": 2}, "model": "fake-model"}
            data = schema_model.model_validate(_linkedin_set(CLEAN_INTRO)).model_dump()
            return {"data": data, "usage": {"input_tokens": 1, "output_tokens": 1,
                                            "total_tokens": 2}, "model": "fake-model"}

    monkeypatch.setattr(generate.llm, "call_stage", _Script())
    record, _events = generate.generate_asset("linkedin", brief={}, strategy={}, profile="5")

    # 3 critic calls: initial + 2 fix-attempt re-reviews, ending in 'pass'
    assert calls["critic"] == 3
    assert record.status == "ready_for_review"
