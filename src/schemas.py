"""All data shapes of the pipeline (pydantic models) plus the converter that
turns them into strict JSON Schemas for the OpenAI structured-outputs API."""

from typing import Literal

from pydantic import BaseModel, Field


# ---------- Knowledge base (ingest stage) ----------

class Product(BaseModel):
    name: str
    what: str
    proof: str


class Claim(BaseModel):
    claim: str          # literal text, exactly as it can be used in copy
    source: str         # where it comes from (e.g. "MIT, The GenAI Divide, 2025")
    url: str            # source URL


class CompanyKB(BaseModel):
    positioning: str
    products: list[Product]
    claims: list[Claim]


# ---------- Campaign brief ----------

class Proof(BaseModel):
    claim: str
    source: str
    url: str


class CampaignBrief(BaseModel):
    offer: str
    product_context: str
    audience: str
    master_pain: str
    promise: str
    proofs: list[Proof]
    prohibited_notes: list[str]


# ---------- Message strategy ----------

class Angle(BaseModel):
    name: str
    frictions_removed: list[str]
    loss_framing: str
    proof_claims: list[str]
    next_step: str


class CadenceTouch(BaseModel):
    theme: str
    friction: str
    cta: str


class Strategy(BaseModel):
    angles: list[Angle] = Field(min_length=3, max_length=3)
    cadence: list[CadenceTouch] = Field(min_length=3, max_length=3)
    channel_notes: str


# ---------- Assets ----------

class GoogleRSAVariant(BaseModel):
    core_angle: str
    hook_headlines: list[str] = Field(min_length=5, max_length=5)
    argument_headlines: list[str] = Field(min_length=5, max_length=5)
    cta_headlines: list[str] = Field(min_length=5, max_length=5)
    descriptions: list[str] = Field(min_length=4, max_length=4)
    paths: list[str] = Field(min_length=2, max_length=2)


class GoogleRSASet(BaseModel):
    variants: list[GoogleRSAVariant] = Field(min_length=2, max_length=3)


class LinkedInVariant(BaseModel):
    core_angle: str
    intro_text: str
    headline: str
    cta_label: str


class LinkedInSet(BaseModel):
    variants: list[LinkedInVariant] = Field(min_length=2, max_length=3)


class NurtureEmail(BaseModel):
    subject: str
    preheader: str
    body_markdown: str
    cta_label: str
    cta_url: str


class LPHeroOption(BaseModel):
    lead_type: Literal["pain", "outcome"]
    headline: str
    subhead: str
    cta_label: str
    cta_url: str


class LPHero(BaseModel):
    options: list[LPHeroOption] = Field(min_length=2, max_length=2)


# ---------- Quality critic (LLM review stage, pre-display) ----------

class CriticNote(BaseModel):
    variant_index: int | None   # None = applies to the asset as a whole
    issue: str                  # what a senior reviewer would stop on, and why
    fix_direction: str          # the direction of the fix, not a full rewrite


class CriticVerdict(BaseModel):
    asset_type: str
    verdict: Literal["pass", "revise"]
    notes: list[CriticNote]     # empty when verdict == "pass"


# ---------- Review / bookkeeping (never sent to the LLM) ----------

class ValidationIssue(BaseModel):
    level: Literal["error", "warn", "critic"]
    rule: str
    message: str
    location: str


class AssetVersion(BaseModel):
    version: int
    author: str          # "agent" | "agent-regenerate" | "human-edit"
    timestamp: str
    content: dict


class FeedbackEntry(BaseModel):
    timestamp: str
    author: str
    text: str


class AssetRecord(BaseModel):
    id: str
    type: str            # google_rsa | linkedin | nurture_email | lp_hero
    content: dict
    status: str          # ready_for_review | needs_human_edit | approved
    issues: list[ValidationIssue] = []
    versions: list[AssetVersion] = []
    feedback: list[FeedbackEntry] = []


# ---------- Strict JSON Schema for the OpenAI API ----------

def strict_json_schema(model_class: type[BaseModel]) -> dict:
    """Pydantic schema → OpenAI strict schema: every object closes
    additionalProperties and requires every field, at every nesting level."""
    schema = model_class.model_json_schema()
    _make_strict(schema)
    return schema


def _make_strict(node) -> None:
    if isinstance(node, dict):
        if node.get("type") == "object" and "properties" in node:
            node["additionalProperties"] = False
            node["required"] = list(node["properties"].keys())
        node.pop("default", None)  # strict mode rejects defaults
        for value in node.values():
            _make_strict(value)
    elif isinstance(node, list):
        for item in node:
            _make_strict(item)
