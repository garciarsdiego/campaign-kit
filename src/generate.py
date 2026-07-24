"""Asset generation: one plugin per asset type (prompt file + schema), a
generate → validate → regenerate loop, and the human "request changes" path."""

import time
from datetime import datetime, timezone
from pathlib import Path

import yaml

from . import llm, validate
from .schemas import (AssetRecord, AssetVersion, CriticVerdict, FeedbackEntry,
                      GoogleRSASet, LinkedInSet, LPHero, NurtureEmail,
                      ValidationIssue)

ROOT = Path(__file__).resolve().parents[1]

# The plugin table: asset type → (prompt file, schema, platform spec section).
ASSET_TYPES = {
    "google_rsa": ("google_rsa.md", GoogleRSASet, "google_rsa"),
    "linkedin": ("linkedin.md", LinkedInSet, "linkedin_single_image"),
    "nurture_email": ("nurture_email.md", NurtureEmail, "nurture_email"),
    "lp_hero": ("lp_hero.md", LPHero, "lp_hero"),
}

# Voice for out-of-base runs: neutral defaults, zero Nebius vocabulary.
NEUTRAL_VOICE = {
    "descriptors": ["clear", "direct", "confident"],
    "register": ("Short declarative sentences. Business outcomes over feature "
                 "lists. Only use numbers that exist in the knowledge base — "
                 "and state them as direct brand assertions, never citing "
                 "where they came from. No exclamation marks."),
}

# Appended (at runtime, prompts stay untouched) to every prompt in
# out-of-base mode so the Nebius-specific instructions do not leak.
OUT_OF_BASE_ADDENDUM = """

## OUT-OF-BASE MODE (overrides any company-specific instruction above)
The company, offer and audience come ONLY from the knowledge base provided in
the input. Ignore any Nebius Academy-specific reference in the instructions
above. Never use a fact that is not in the provided knowledge base.

VOICE FIREWALL — the single most important rule of this mode:
You write AS the brand, speaking directly to its customer. Provenance
tracking (assumptions, sources) lives in metadata that reviewers see — it
must NEVER appear in the copy itself. Forbidden in any customer-facing text:
"according to the page", "the page states/declares/reports", "the site
says", "segundo a página", "a página declara/afirma/relata", naming the
brand in detached third person as if reporting on it, or any hedging that
reveals the copy was written from research. Wrong: "Segundo a página, a
plataforma processa 300 mil conversas por dia." Right: "Mais de 300 mil
conversas por dia em uma única tela." The claims are the brand's own — state
them with the brand's confidence."""


def build_overrides(out_of_base: bool, source_url: str, adhoc_claims: list) -> dict:
    """Generation/validation context for an out-of-base run ({} in base mode)."""
    if not out_of_base:
        return {}
    return {
        "claims": adhoc_claims,
        "voice": NEUTRAL_VOICE,
        "offer": {"name": "Primary offer on the provided page", "url": source_url,
                  "product_context": "out-of-base run: only the provided page is known"},
        "prompt_addendum": OUT_OF_BASE_ADDENDUM,
    }


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def critic_stage_key(asset_type: str) -> str:
    """The on_stage() key for one asset's LLM critic review phase, e.g.
    'critic_google_rsa'. Must stay in sync with src/pipeline.py's own
    critic_stage_key() (same f"critic_{asset_type}" format) — duplicated
    rather than imported to avoid a pipeline<->generate circular import."""
    return f"critic_{asset_type}"


def _notify(on_stage, stage: str, state: str) -> None:
    """Best-effort UI hook, same contract as pipeline._notify — a callback
    failure must never break a run."""
    if on_stage is None:
        return
    try:
        on_stage(stage, state)
    except Exception:
        pass


def _read_prompt(filename: str) -> str:
    return (ROOT / "prompts" / filename).read_text(encoding="utf-8")


def _brand() -> dict:
    return yaml.safe_load((ROOT / "config" / "brand.yml").read_text(encoding="utf-8"))


def _specs() -> dict:
    return yaml.safe_load((ROOT / "config" / "platform_specs.yml").read_text(encoding="utf-8"))


def _generation_payload(asset_type: str, brief: dict, strategy: dict,
                        overrides: dict) -> dict:
    brand = _brand()
    _, _, spec_section = ASSET_TYPES[asset_type]
    return {
        "brief": brief,
        "strategy": strategy,
        "brand_voice": overrides.get("voice") or brand["voice"],
        "allowed_claims": overrides.get("claims") or brand["allowed_claims"],
        "offer": overrides.get("offer") or brand["offer"],
        "platform_spec": _specs()[spec_section],
    }


def generate_asset(asset_type: str, brief: dict, strategy: dict,
                   audit=None, overrides: dict | None = None,
                   on_stage=None, profile: str | int | None = None
                   ) -> tuple[AssetRecord, list[dict]]:
    """Generate one asset, validate it, regenerate on any issue — error OR
    warn (bounded). Policy: 'ready_for_review' requires ZERO errors AND ZERO
    warns; anything left after max_regenerations_per_asset attempts escalates
    to 'needs_human_edit' with the remaining issues attached.

    Only once the deterministic validator has left the asset genuinely clean
    (zero issues) does the LLM quality critic run (config/models.yml stage
    'critic', prompts/critic.md) — code always judges first. 'pass' keeps
    the asset 'ready_for_review'; 'revise' gets exactly one regeneration
    attempt using the critic's notes as context (limits.critic_fix_attempts),
    then a fresh deterministic re-validation and re-critique. Still 'revise'
    after that (or any deterministic issue reappearing from the fix) escalates
    to 'needs_human_edit', with the critic's notes attached as issues with
    level='critic', rule='critic_review'.

    Returns the AssetRecord plus a list of usage events for the run log.
    `audit` is an optional callable(dict) appending to audit.jsonl.
    `overrides` comes from build_overrides() on out-of-base runs.
    `on_stage` is an optional callable(stage, state) fired around the critic
    phase as critic_stage_key(asset_type) — 'start'/'done' when the critic
    actually runs, 'done' only (never 'start') when it's skipped because
    deterministic issues remain, so a progress UI still reaches n-of-4.
    `profile` selects the quality/speed dial — see llm.resolve_profile();
    it never affects the critic stage itself.
    """
    overrides = overrides or {}
    prompt_file, schema, _ = ASSET_TYPES[asset_type]
    payload = _generation_payload(asset_type, brief, strategy, overrides)
    claims = overrides.get("claims")
    addendum = overrides.get("prompt_addendum", "")
    max_regens = llm.resolve_profile(profile)["limits"]["max_regenerations_per_asset"]
    events: list[dict] = []
    audit = audit or (lambda event: None)

    content, usage = _call(events, "generate", asset_type,
                           _read_prompt(prompt_file) + addendum, payload, schema, profile)
    audit({"event": "generated", "asset": asset_type, "usage": usage})

    issues = validate.validate_asset(asset_type, content, claims)
    errors = [i for i in issues if i.level == "error"]
    audit({"event": "validated", "asset": asset_type,
           "errors": len(errors), "warns": len(issues) - len(errors)})

    versions = [AssetVersion(version=1, author="agent", timestamp=_now(), content=content)]

    regen_count = 0
    while issues and regen_count < max_regens:
        regen_count += 1
        regen_payload = {
            "original_asset": content,
            # Both errors and warns go in as violations — the zero-warns
            # policy regenerates on either, so both must be visible context.
            "validator_violations": [i.model_dump() for i in issues],
            "generation_context": payload,
        }
        content, usage = _call(events, "regenerate", asset_type,
                               _read_prompt("regenerate.md") + addendum, regen_payload, schema,
                               profile)
        issues = validate.validate_asset(asset_type, content, claims)
        errors = [i for i in issues if i.level == "error"]
        versions.append(AssetVersion(version=len(versions) + 1, author="agent-regenerate",
                                     timestamp=_now(), content=content))
        audit({"event": "regenerated", "asset": asset_type, "attempt": regen_count,
               "remaining_errors": len(errors), "remaining_warns": len(issues) - len(errors),
               "usage": usage})

    status = "needs_human_edit" if issues else "ready_for_review"
    record = AssetRecord(id=asset_type, type=asset_type, content=content,
                         status=status, issues=issues, versions=versions)

    critic_key = critic_stage_key(asset_type)
    if issues:
        # The critic NEVER runs over an asset that still carries a
        # deterministic issue — code judges first, always. Still notify
        # 'done' so a per-asset progress UI reaches n-of-4 either way.
        _notify(on_stage, critic_key, "done")
        return record, events

    _notify(on_stage, critic_key, "start")
    record = _critic_review(record, asset_type, payload, claims, addendum, schema, events, audit,
                            profile)
    _notify(on_stage, critic_key, "done")
    return record, events


def _critic_payload(asset_type: str, generation_payload: dict, content: dict) -> dict:
    return {
        "asset_type": asset_type,
        "brief": generation_payload["brief"],
        "strategy": generation_payload["strategy"],
        "voice": generation_payload["brand_voice"],
        "asset": content,
    }


def _call_critic(events: list, asset_type: str, payload: dict) -> tuple[dict, dict]:
    # No `profile` passed here, deliberately — the critic stage is never
    # affected by the quality/speed dial (llm.resolve_profile guards it too,
    # this is defense in depth, not the only place it's enforced).
    start = time.monotonic()
    result = llm.call_stage("critic", _read_prompt("critic.md"), payload, CriticVerdict)
    duration = round(time.monotonic() - start, 1)
    events.append({"stage": "critic", "asset": asset_type, "model": result["model"],
                   "usage": result["usage"], "duration_s": duration})
    return result["data"], result["usage"]


def _critic_notes_to_issues(notes: list[dict]) -> list[ValidationIssue]:
    issues = []
    for note in notes:
        variant_index = note.get("variant_index")
        location = "asset" if variant_index is None else f"variant {variant_index}"
        issues.append(ValidationIssue(level="critic", rule="critic_review", location=location,
                                      message=f"{note['issue']} — {note['fix_direction']}"))
    return issues


def _critic_review(record: AssetRecord, asset_type: str, payload: dict, claims,
                   addendum: str, schema, events: list, audit,
                   profile: str | int | None = None) -> AssetRecord:
    """Runs only once `record` is already clean of deterministic issues (see
    generate_asset). Mutates and returns `record`. `profile` only affects
    the regenerate-from-critic-notes fix attempt, never the critic verdict
    call itself (see _call_critic) nor critic_fix_attempts (limits.critic_
    fix_attempts still comes from the resolved profile, since profile "5"
    legitimately raises it — that's a limit, not a stage model/effort)."""
    max_fix_attempts = llm.resolve_profile(profile)["limits"]["critic_fix_attempts"]
    verdict, _usage = _call_critic(events, asset_type,
                                   _critic_payload(asset_type, payload, record.content))

    attempt = 0
    while verdict["verdict"] == "revise" and attempt < max_fix_attempts:
        attempt += 1
        audit({"event": "critic_revise", "asset": asset_type, "attempt": attempt,
              "notes": len(verdict["notes"])})
        fix_payload = {
            "original_asset": record.content,
            "critic_notes": verdict["notes"],
            "generation_context": payload,
        }
        content, _usage = _call(events, "regenerate", asset_type,
                                _read_prompt("regenerate.md") + addendum, fix_payload, schema,
                                profile)
        record.content = content
        record.versions.append(AssetVersion(version=len(record.versions) + 1,
                                            author="agent-regenerate", timestamp=_now(),
                                            content=content))

        det_issues = validate.validate_asset(asset_type, content, claims)
        if det_issues:
            # A critic-triggered fix that reintroduces a deterministic
            # violation escalates on THAT — code judges first, always, so
            # the critic never gets to re-review copy the validator would
            # already reject.
            record.status = "needs_human_edit"
            record.issues = det_issues
            audit({"event": "critic_escalated", "asset": asset_type,
                  "reason": "deterministic_issue_after_fix"})
            return record

        verdict, _usage = _call_critic(events, asset_type,
                                       _critic_payload(asset_type, payload, record.content))

    if verdict["verdict"] == "pass":
        audit({"event": "critic_pass", "asset": asset_type, "attempt": attempt})
        record.status = "ready_for_review"
        record.issues = []
        return record

    record.status = "needs_human_edit"
    record.issues = _critic_notes_to_issues(verdict["notes"])
    audit({"event": "critic_escalated", "asset": asset_type,
          "notes": len(verdict["notes"])})
    return record


def regenerate_with_feedback(record_dict: dict, feedback_text: str, brief: dict,
                             strategy: dict, audit=None,
                             overrides: dict | None = None,
                             profile: str | int | None = None
                             ) -> tuple[AssetRecord, list[dict]]:
    """Human 'request changes': same mechanics, feedback instead of violations.
    Increments the version and preserves the full history. Same zero-warns
    policy as generate_asset: 'ready_for_review' only with zero errors AND
    zero warns left; otherwise 'needs_human_edit' with the issues attached.
    Caller (api.py review handler) resets that asset's variant_status — old
    approve/disapprove labels never survive a content swap."""
    overrides = overrides or {}
    record = AssetRecord.model_validate(record_dict)
    _, schema, _ = ASSET_TYPES[record.type]
    claims = overrides.get("claims")
    payload = {
        "original_asset": record.content,
        "human_feedback": feedback_text,
        "generation_context": _generation_payload(record.type, brief, strategy, overrides),
    }
    events: list[dict] = []
    audit = audit or (lambda event: None)

    content, usage = _call(events, "regenerate", record.type,
                           _read_prompt("regenerate.md") + overrides.get("prompt_addendum", ""),
                           payload, schema, profile)
    issues = validate.validate_asset(record.type, content, claims)
    errors = [i for i in issues if i.level == "error"]

    record.feedback.append(FeedbackEntry(timestamp=_now(), author="human", text=feedback_text))
    record.versions.append(AssetVersion(version=len(record.versions) + 1,
                                        author="agent-regenerate", timestamp=_now(),
                                        content=content))
    record.content = content
    record.issues = issues
    record.status = "needs_human_edit" if issues else "ready_for_review"
    audit({"event": "regenerated", "asset": record.type, "trigger": "human_feedback",
           "feedback": feedback_text, "remaining_errors": len(errors),
           "remaining_warns": len(issues) - len(errors), "usage": usage})
    return record, events


def _call(events: list, stage: str, asset_type: str, prompt: str,
          payload: dict, schema, profile: str | int | None = None) -> tuple[dict, dict]:
    """One LLM call: returns normalized content + usage, logging the event."""
    start = time.monotonic()
    result = llm.call_stage(stage, prompt, payload, schema, profile=profile)
    duration = round(time.monotonic() - start, 1)
    content = validate.normalize_content(result["data"])
    events.append({"stage": stage, "asset": asset_type, "model": result["model"],
                   "usage": result["usage"], "duration_s": duration})
    return content, result["usage"]
