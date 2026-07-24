"""Asset generation: one plugin per asset type (prompt file + schema), a
generate → validate → regenerate loop, and the human "request changes" path."""

import time
from datetime import datetime, timezone
from pathlib import Path

import yaml

from . import llm, validate
from .schemas import (AssetRecord, AssetVersion, FeedbackEntry, GoogleRSASet,
                      LinkedInSet, LPHero, NurtureEmail)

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


def _read_prompt(filename: str) -> str:
    return (ROOT / "prompts" / filename).read_text(encoding="utf-8")


def _config() -> dict:
    return yaml.safe_load((ROOT / "config" / "models.yml").read_text(encoding="utf-8"))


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
                   audit=None, overrides: dict | None = None) -> tuple[AssetRecord, list[dict]]:
    """Generate one asset, validate it, regenerate on any issue — error OR
    warn (bounded). Policy: 'ready_for_review' requires ZERO errors AND ZERO
    warns; anything left after max_regenerations_per_asset attempts escalates
    to 'needs_human_edit' with the remaining issues attached.

    Returns the AssetRecord plus a list of usage events for the run log.
    `audit` is an optional callable(dict) appending to audit.jsonl.
    `overrides` comes from build_overrides() on out-of-base runs.
    """
    overrides = overrides or {}
    prompt_file, schema, _ = ASSET_TYPES[asset_type]
    payload = _generation_payload(asset_type, brief, strategy, overrides)
    claims = overrides.get("claims")
    addendum = overrides.get("prompt_addendum", "")
    max_regens = _config()["limits"]["max_regenerations_per_asset"]
    events: list[dict] = []
    audit = audit or (lambda event: None)

    content, usage = _call(events, "generate", asset_type,
                           _read_prompt(prompt_file) + addendum, payload, schema)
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
                               _read_prompt("regenerate.md") + addendum, regen_payload, schema)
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
    return record, events


def regenerate_with_feedback(record_dict: dict, feedback_text: str, brief: dict,
                             strategy: dict, audit=None,
                             overrides: dict | None = None) -> tuple[AssetRecord, list[dict]]:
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
                           payload, schema)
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
          payload: dict, schema) -> tuple[dict, dict]:
    """One LLM call: returns normalized content + usage, logging the event."""
    start = time.monotonic()
    result = llm.call_stage(stage, prompt, payload, schema)
    duration = round(time.monotonic() - start, 1)
    content = validate.normalize_content(result["data"])
    events.append({"stage": stage, "asset": asset_type, "model": result["model"],
                   "usage": result["usage"], "duration_s": duration})
    return content, result["usage"]
