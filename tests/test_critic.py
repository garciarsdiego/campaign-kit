"""Fast deterministic tests for the LLM quality critic stage in
src/generate.py — no real LLM calls (llm.call_stage is monkeypatched with a
canned, stage-keyed script). Covers:
  - a clean asset that passes the critic straight away -> ready_for_review
  - revise -> one critic-notes fix attempt -> pass -> ready, with the right
    audit events
  - revise -> revise (fix attempt exhausted) -> needs_human_edit with the
    critic's notes attached as level='critic' issues
  - the critic NEVER runs when the deterministic validator still has issues
    (code judges first, always)
"""

from src import generate

# Clean LinkedIn content: proven zero-errors/zero-warns in tests/test_generate.py.
CLEAN_INTRO = ("Teams keep deploying AI tools and waiting for outcomes while "
              "capability stays unmeasured for months.")

# LinkedIn's soft_char_limit warn was retired (config/platform_specs.yml:
# soft_max_chars is now a display/fold marker, not a defect — see
# tests/test_validate.py), so the "deterministic warn blocks the critic" test
# below uses nurture_email's subject soft_char_limit instead (max_chars 60,
# hard_max_chars 78). 69 chars: over the soft max, under the hard max.
EMAIL_WARN_SUBJECT = "Where your team stands on AI readiness before the next planning cycle"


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


def _linkedin_set(intro_text: str = CLEAN_INTRO) -> dict:
    return {"variants": [_variant(intro_text, "a"), _variant(CLEAN_INTRO, "b")]}


def _pass_verdict() -> dict:
    return {"asset_type": "linkedin", "verdict": "pass", "notes": []}


def _revise_verdict(issue="Hook reads generic, not distinct from variant b",
                    fix="Lead with the specific readiness-gap number from the brief") -> dict:
    return {
        "asset_type": "linkedin",
        "verdict": "revise",
        "notes": [{"variant_index": 0, "issue": issue, "fix_direction": fix}],
    }


class _StageScript:
    """Routes llm.call_stage by stage name, each stage's own queue consumed
    in order (the last entry repeats once a queue is exhausted). Lets one
    fake exercise 'generate'/'regenerate' (asset schema) and 'critic'
    (CriticVerdict schema) with independent, ordered canned answers."""

    def __init__(self, scripts: dict[str, list[dict]]):
        self.scripts = {stage: list(entries) for stage, entries in scripts.items()}
        self.calls: list[str] = []

    def __call__(self, stage_name, prompt_text, input_payload, schema_model, profile=None):
        self.calls.append(stage_name)
        queue = self.scripts.get(stage_name)
        if not queue:
            raise AssertionError(f"no canned response scripted for stage {stage_name!r}")
        data = queue.pop(0) if len(queue) > 1 else queue[0]
        validated = schema_model.model_validate(data).model_dump()
        return {"data": validated,
               "usage": {"input_tokens": 10, "output_tokens": 10, "total_tokens": 20},
               "model": "fake-model"}


def _audit_recorder():
    events: list[dict] = []
    return events, (lambda event: events.append(event))


def test_clean_asset_passes_critic_straight_away(monkeypatch):
    fake = _StageScript({
        "generate": [_linkedin_set()],
        "critic": [_pass_verdict()],
    })
    monkeypatch.setattr(generate.llm, "call_stage", fake)
    events, audit = _audit_recorder()

    record, _usage_events = generate.generate_asset("linkedin", brief={}, strategy={}, audit=audit)

    assert fake.calls == ["generate", "critic"]
    assert record.status == "ready_for_review"
    assert record.issues == []
    assert any(e["event"] == "critic_pass" for e in events)
    assert not any(e["event"] in ("critic_revise", "critic_escalated") for e in events)


def test_revise_then_fix_then_pass_reaches_ready_with_audit_events(monkeypatch):
    fake = _StageScript({
        "generate": [_linkedin_set()],
        "critic": [_revise_verdict(), _pass_verdict()],
        "regenerate": [_linkedin_set()],   # the critic-notes fix attempt
    })
    monkeypatch.setattr(generate.llm, "call_stage", fake)
    events, audit = _audit_recorder()

    record, _usage_events = generate.generate_asset("linkedin", brief={}, strategy={}, audit=audit)

    assert fake.calls == ["generate", "critic", "regenerate", "critic"]
    assert record.status == "ready_for_review"
    assert record.issues == []
    # exactly one revise -> fix -> pass cycle, in order, on the audit trail
    event_names = [e["event"] for e in events]
    assert "critic_revise" in event_names
    assert "critic_pass" in event_names
    assert event_names.index("critic_revise") < event_names.index("critic_pass")
    assert not any(e["event"] == "critic_escalated" for e in events)
    # the fix attempt is a real new version, preserving history
    assert len(record.versions) == 2


def test_revise_twice_escalates_to_needs_human_edit_with_critic_issues(monkeypatch):
    fake = _StageScript({
        "generate": [_linkedin_set()],
        "critic": [_revise_verdict(), _revise_verdict(
            issue="Still generic after the fix", fix="Name the specific proof point")],
        "regenerate": [_linkedin_set()],
    })
    monkeypatch.setattr(generate.llm, "call_stage", fake)
    events, audit = _audit_recorder()

    record, _usage_events = generate.generate_asset("linkedin", brief={}, strategy={}, audit=audit)

    # critic_fix_attempts is 1 (config/models.yml) -> one regenerate, then escalate
    assert fake.calls == ["generate", "critic", "regenerate", "critic"]
    assert record.status == "needs_human_edit"
    assert len(record.issues) == 1
    issue = record.issues[0]
    assert issue.level == "critic"
    assert issue.rule == "critic_review"
    assert "Still generic after the fix" in issue.message
    assert "Name the specific proof point" in issue.message
    assert issue.location == "variant 0"

    event_names = [e["event"] for e in events]
    assert event_names.count("critic_revise") == 1
    assert "critic_escalated" in event_names
    assert "critic_pass" not in event_names


def test_critic_never_runs_when_deterministic_issues_remain(monkeypatch):
    # Every call — generate and both regenerations — returns the same
    # warn-only content, so the deterministic loop never clears it and
    # escalates to needs_human_edit on its own, before the critic ever fires.
    fake = _StageScript({
        "generate": [_email(EMAIL_WARN_SUBJECT)],
        "regenerate": [_email(EMAIL_WARN_SUBJECT)],
    })
    monkeypatch.setattr(generate.llm, "call_stage", fake)
    events, audit = _audit_recorder()

    record, _usage_events = generate.generate_asset("nurture_email", brief={}, strategy={}, audit=audit)

    assert "critic" not in fake.calls
    assert record.status == "needs_human_edit"
    assert all(i.level == "warn" for i in record.issues)
    assert not any(e["event"].startswith("critic_") for e in events)


def test_critic_stage_key_notifies_on_stage_even_when_skipped():
    seen: list[tuple[str, str]] = []
    generate._notify(lambda stage, state: seen.append((stage, state)),
                     generate.critic_stage_key("linkedin"), "done")
    assert seen == [("critic_linkedin", "done")]


def test_generate_critic_stage_key_matches_pipeline_format():
    from src import pipeline
    assert generate.critic_stage_key("google_rsa") == pipeline.critic_stage_key("google_rsa")
    assert generate.critic_stage_key("lp_hero") == "critic_lp_hero"
