"""Fast deterministic tests for src/generate.py's generate→validate→regenerate
loop — no real LLM calls (llm.call_stage is monkeypatched with canned
content). Covers the zero-warns policy: an asset only reaches
'ready_for_review' with ZERO errors AND ZERO warns; the regeneration loop
fires on warns too (same max-attempts budget), and anything left after that
escalates to 'needs_human_edit' with the remaining issues attached.
"""

from src import generate


CLEAN_INTRO = ("Teams keep deploying AI tools and waiting for outcomes while "
              "capability stays unmeasured for months.")

# LinkedIn's soft_char_limit warn was retired (config/platform_specs.yml:
# soft_max_chars is now a display/fold marker, not a defect — see
# tests/test_validate.py). The warn-triggered regeneration/escalation tests
# below need a platform that still has a soft warn, so they use
# nurture_email's subject soft_char_limit (max_chars 60, hard_max_chars 78)
# instead. 69 chars: over the soft max, under the hard max — warn, no error.
EMAIL_WARN_SUBJECT = "Where your team stands on AI readiness before the next planning cycle"
EMAIL_CLEAN_SUBJECT = "See where your team stands on AI readiness"


def _email(subject: str) -> dict:
    return {
        "subject": subject,
        "preheader": "A readiness check before the next planning cycle.",
        "body_markdown": "Take a short assessment to see where your team stands today, "
                         "then use the results to plan the next quarter. "
                         "[Start the assessment](https://example.com/assessment).",
        "cta_label": "Take the assessment",
        "cta_url": "https://example.com/assessment",
    }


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
    fake = _FakeCallStage([_email(EMAIL_WARN_SUBJECT),   # generate: 1 warn, 0 errors
                          _email(EMAIL_CLEAN_SUBJECT)])   # regenerate: clean
    monkeypatch.setattr(generate.llm, "call_stage", fake)

    record, _events = generate.generate_asset("nurture_email", brief={}, strategy={})

    assert fake.calls == ["generate", "regenerate", "critic"]
    assert record.status == "ready_for_review"
    assert record.issues == []
    assert len(record.versions) == 2


def test_persistent_warn_escalates_to_needs_human_edit_after_max_attempts(monkeypatch):
    # Every call — generate and both regenerations — returns the same
    # warn-only content, so it never clears.
    fake = _FakeCallStage([_email(EMAIL_WARN_SUBJECT)])
    monkeypatch.setattr(generate.llm, "call_stage", fake)

    record, _events = generate.generate_asset("nurture_email", brief={}, strategy={})

    # max_regenerations_per_asset is 2 (config/models.yml) -> 1 generate + 2 regenerate
    assert fake.calls == ["generate", "regenerate", "regenerate"]
    assert record.status == "needs_human_edit"
    assert len(record.issues) >= 1
    assert any(i.rule == "soft_char_limit" for i in record.issues)
    assert all(i.level == "warn" for i in record.issues)  # zero errors, still blocked by the warn
    assert len(record.versions) == 3


def test_regenerate_with_feedback_needs_human_edit_when_warn_remains(monkeypatch):
    fake = _FakeCallStage([_email(EMAIL_WARN_SUBJECT)])
    monkeypatch.setattr(generate.llm, "call_stage", fake)

    original = {
        "id": "nurture_email", "type": "nurture_email", "status": "ready_for_review",
        "issues": [], "versions": [], "feedback": [],
        "content": _email(EMAIL_CLEAN_SUBJECT),
    }
    record, _events = generate.regenerate_with_feedback(
        original, "make the subject punchier", brief={}, strategy={})

    assert record.status == "needs_human_edit"
    assert len(record.issues) >= 1


def test_regenerate_with_feedback_ready_for_review_when_clean(monkeypatch):
    fake = _FakeCallStage([_email(EMAIL_CLEAN_SUBJECT)])
    monkeypatch.setattr(generate.llm, "call_stage", fake)

    original = {
        "id": "nurture_email", "type": "nurture_email", "status": "needs_human_edit",
        "issues": [], "versions": [], "feedback": [],
        "content": _email(EMAIL_WARN_SUBJECT),
    }
    record, _events = generate.regenerate_with_feedback(
        original, "tighten the subject", brief={}, strategy={})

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
