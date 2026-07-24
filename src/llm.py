"""OpenAI Responses API client. One entry point: call_stage() — picks the
model/effort/temperature for a pipeline stage from config/models.yml and
returns schema-validated JSON plus token usage."""

import json
import os
from pathlib import Path

import httpx
import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

from .schemas import strict_json_schema

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

API_URL = "https://api.openai.com/v1/responses"

# Estimated pricing (USD per 1M tokens). ASSUMPTION: gpt-5.6 list prices are
# not published in this environment; we use the gpt-5 published rates so the
# run log can show an order-of-magnitude cost. Clearly labeled "estimate".
PRICE_PER_1M_INPUT = 1.25
PRICE_PER_1M_OUTPUT = 10.00

# Process-level lesson: models that rejected the temperature parameter.
# Reasoning models may 400 on temperature — we retry without it and remember.
_temperature_rejected: set[str] = set()


def _models_config() -> dict:
    text = (ROOT / "config" / "models.yml").read_text(encoding="utf-8")
    return yaml.safe_load(text)


# Stages the quality/speed dial can NEVER touch, regardless of what a
# profile's config declares — the deterministic-quality trust layer
# (agent/PLAYBOOK.md) is not negotiable at any level of the dial. Enforced
# here in code, not just by convention in config/models.yml, so a future
# profile that tries to override either stage is silently ignored rather
# than silently trusted.
PROTECTED_STAGES = {"critic", "kb_build"}


def resolve_profile(profile: str | int | None) -> dict:
    """Resolve a quality/speed profile ("1".."5", or None for the config's
    own default_profile) into an effective models config: the base
    config/models.yml with that profile's stage/limit overrides merged in
    (shallow merge, per stage/limit key — a profile only needs to name the
    keys it changes).

    critic and kb_build are never overridden, even if a profile's config
    tried to (PROTECTED_STAGES) — checked explicitly here, not merely by
    omission in the yml.

    Returns the full config dict plus a "profile": {"level", "label"} key
    describing what was actually applied.
    """
    config = _models_config()
    profiles = config.get("quality_speed_profiles", {}) or {}
    default_level = str(config.get("default_profile", "4"))
    level = str(profile) if profile is not None else default_level
    if level not in profiles:
        raise ValueError(
            f"Unknown quality/speed profile {level!r} — must be one of "
            f"{sorted(profiles, key=int)}")

    chosen = profiles[level]

    resolved_stages = {name: dict(cfg) for name, cfg in config["stages"].items()}
    for stage_name, overrides in (chosen.get("stages") or {}).items():
        if stage_name in PROTECTED_STAGES:
            continue  # guarded — see PROTECTED_STAGES docstring above
        if stage_name not in resolved_stages:
            continue  # unknown stage name in a profile — ignore, don't invent one
        resolved_stages[stage_name] = {**resolved_stages[stage_name], **overrides}

    resolved_limits = dict(config.get("limits", {}))
    resolved_limits.update(chosen.get("limits") or {})

    resolved = dict(config)
    resolved["stages"] = resolved_stages
    resolved["limits"] = resolved_limits
    resolved["profile"] = {"level": level, "label": chosen.get("label", level)}
    return resolved


def estimate_cost(usage: dict) -> float:
    """Rough USD estimate for one call's token usage."""
    cost = usage.get("input_tokens", 0) / 1_000_000 * PRICE_PER_1M_INPUT
    cost += usage.get("output_tokens", 0) / 1_000_000 * PRICE_PER_1M_OUTPUT
    return round(cost, 6)


def call_stage(stage_name: str, prompt_text: str, input_payload: dict,
               schema_model: type[BaseModel], profile: str | int | None = None) -> dict:
    """Run one pipeline stage against the Responses API.

    `profile` selects the quality/speed dial ("1".."5"|None→config default);
    see resolve_profile(). critic and kb_build are never affected by it.

    Returns {"data": validated dict, "usage": token usage dict, "model": id}.
    On a JSON/schema validation failure, retries once with the error in context.
    """
    config = resolve_profile(profile)
    stage = config["stages"][stage_name]
    timeout = config["limits"]["request_timeout_seconds"]
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY missing — check .env")

    schema = strict_json_schema(schema_model)
    user_content = json.dumps(input_payload, ensure_ascii=False, indent=1)

    last_error = ""
    for attempt in (1, 2):  # attempt 2 = one retry with the error in context
        content = user_content
        if last_error:
            content += ("\n\nYour previous answer failed validation with this "
                        f"error — fix it and answer again:\n{last_error}")

        body = {
            "model": stage["model"],
            "store": False,  # never persist prompts/outputs on OpenAI's side
            "input": [
                {"role": "developer", "content": prompt_text},
                {"role": "user", "content": content},
            ],
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": schema_model.__name__,
                    "strict": True,
                    "schema": schema,
                }
            },
        }
        if "reasoning_effort" in stage:
            body["reasoning"] = {"effort": stage["reasoning_effort"]}
        if "temperature" in stage and stage["model"] not in _temperature_rejected:
            body["temperature"] = stage["temperature"]

        response = _post(body, api_key, timeout, stage["model"])
        raw_text = _extract_output_text(response)
        usage = response.get("usage", {})

        try:
            validated = schema_model.model_validate(json.loads(raw_text))
            return {
                "data": validated.model_dump(),
                "usage": {
                    "input_tokens": usage.get("input_tokens", 0),
                    "output_tokens": usage.get("output_tokens", 0),
                    "total_tokens": usage.get("total_tokens", 0),
                },
                "model": stage["model"],
            }
        except (json.JSONDecodeError, ValidationError) as exc:
            last_error = str(exc)[:2000]
            if attempt == 2:
                raise RuntimeError(
                    f"Stage '{stage_name}' failed schema validation twice: {last_error}"
                ) from exc


def _post(body: dict, api_key: str, timeout: int, model: str) -> dict:
    """POST with the temperature-rejection fallback for reasoning models."""
    headers = {"Authorization": f"Bearer {api_key}"}
    with httpx.Client(timeout=timeout) as client:
        r = client.post(API_URL, headers=headers, json=body)
        if r.status_code == 400 and "temperature" in r.text and "temperature" in body:
            # Lesson learned for the rest of the process: drop the parameter.
            _temperature_rejected.add(model)
            body = {k: v for k, v in body.items() if k != "temperature"}
            r = client.post(API_URL, headers=headers, json=body)
        if r.status_code != 200:
            raise RuntimeError(f"OpenAI API error {r.status_code}: {r.text[:800]}")
        return r.json()


def _extract_output_text(response: dict) -> str:
    """Pull the assistant's text out of the Responses API output list."""
    for item in response.get("output", []):
        if item.get("type") == "message":
            for part in item.get("content", []):
                if part.get("type") == "output_text":
                    return part.get("text", "")
    raise RuntimeError(
        f"No output_text in API response (status={response.get('status')}, "
        f"incomplete={response.get('incomplete_details')})"
    )
