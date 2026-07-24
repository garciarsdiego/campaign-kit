"""Fast deterministic tests for src/validate.py — run: python -m pytest -q"""

import copy

from src.validate import normalize_text, validate_asset


def clean_rsa():
    """One RSA variant that passes every rule (no numbers, no banned phrases)."""
    return {
        "variants": [{
            "core_angle": "Paying for AI without results",
            "hook_headlines": [
                "AI budget spent, results flat",
                "Tools deployed, impact flat",
                "AI pilots stuck in pilot mode",
                "Adoption is not transformation",
                "Your AI rollout stalled",
            ],
            "argument_headlines": [
                "Built on the human layer",
                "Verified skills baseline",
                "Backed by Nebius Group",
                "Capability, engineered",
                "Learning in the flow of work",
            ],
            "cta_headlines": [
                "Take the AI assessment",
                "Get your readiness map",
                "Start with a baseline",
                "Map your AI readiness",
                "See where teams stand",
            ],
            "descriptions": [
                "Find out why AI investment is not moving results. Take the readiness assessment.",
                "A verified baseline of AI capability by team, function, and role. Clear priorities.",
                "Nebius Academy builds capability at the human layer, inside real workflows.",
                "Get a readiness baseline and a roadmap for what comes next. No pitch, just proof.",
            ],
            "paths": ["assessment", "ai-readiness"],
        }]
    }


def errors_of(issues):
    return [i for i in issues if i.level == "error"]


def test_clean_asset_has_no_errors():
    assert errors_of(validate_asset("google_rsa", clean_rsa())) == []


def test_headline_over_30_chars_is_error():
    content = copy.deepcopy(clean_rsa())
    content["variants"][0]["hook_headlines"][0] = "A" * 15 + "b" * 16  # 31 chars
    errors = errors_of(validate_asset("google_rsa", content))
    assert any(e.rule == "char_limit" and "31 chars" in e.message for e in errors)


def test_ai_slop_phrase_is_error():
    content = copy.deepcopy(clean_rsa())
    content["variants"][0]["descriptions"][0] = "Unlock the power of AI for your enterprise."
    errors = errors_of(validate_asset("google_rsa", content))
    assert any(e.rule == "ai_slop" for e in errors)


def test_vague_claim_without_number_is_error():
    content = copy.deepcopy(clean_rsa())
    content["variants"][0]["descriptions"][0] = "Teams get significantly better at applying AI."
    errors = errors_of(validate_asset("google_rsa", content))
    assert any(e.rule == "vague_claim" for e in errors)


def test_number_not_in_allowlist_is_error():
    content = copy.deepcopy(clean_rsa())
    content["variants"][0]["descriptions"][0] = "87% of AI pilots fail to deliver impact."
    errors = errors_of(validate_asset("google_rsa", content))
    assert any(e.rule == "unsourced_number" and "87%" in e.message for e in errors)


def test_allowlisted_number_passes():
    content = copy.deepcopy(clean_rsa())
    content["variants"][0]["descriptions"][0] = \
        "95% of enterprise AI pilots fail to deliver measurable P&L impact, says MIT."
    errors = errors_of(validate_asset("google_rsa", content))
    assert not any(e.rule == "unsourced_number" for e in errors)


def test_banned_product_name_is_evidence_error():
    content = copy.deepcopy(clean_rsa())
    content["variants"][0]["descriptions"][0] = "Try Skillcheck, our AI Learning Platform."
    errors = errors_of(validate_asset("google_rsa", content))
    assert sum(1 for e in errors if e.rule == "evidence_policy") == 2


def test_spaced_em_dash_becomes_spaced_hyphen():
    # paid-media typo guard: the hyphen must keep its surrounding spaces
    assert normalize_text("tasks — not") == "tasks - not"
    assert normalize_text("tasks – not") == "tasks - not"


def test_glued_em_dash_between_words_never_glues():
    # LLMs echo the KB's glued em dash ("real tasks—not simulations");
    # collapsing it to "tasks-not" shipped as a typo in paid assets
    assert normalize_text("real tasks—not simulations") == "real tasks - not simulations"


def test_glued_dash_outside_words_stays_plain_hyphen():
    assert normalize_text("2024–2025") == "2024-2025"


def test_smart_quotes_are_normalized_before_counting():
    content = copy.deepcopy(clean_rsa())
    # 30 chars once the smart quote collapses to a straight one
    content["variants"][0]["hook_headlines"][0] = "Your team’s AI budget is idle"
    assert errors_of(validate_asset("google_rsa", content)) == []


def test_wrong_path_count_is_error():
    content = copy.deepcopy(clean_rsa())
    content["variants"][0]["paths"] = ["assessment"]  # renderers/CSV need 2
    errors = errors_of(validate_asset("google_rsa", content))
    assert any(e.rule == "path_count" for e in errors)


def test_digits_in_url_fields_are_not_unsourced_numbers():
    # out-of-base scenario: the operator's own URL contains digits — the
    # evidence policy must not condemn cta_url / paths to unfixable errors
    content = {
        "options": [
            {"lead_type": "pain",
             "headline": "AI budget spent, results flat",
             "subhead": "Find out where teams stand before the next quarter.",
             "cta_label": "Take the AI assessment",
             "cta_url": "https://example.com/launch-2026/v2"},
            {"lead_type": "outcome",
             "headline": "A verified baseline of AI capability",
             "subhead": "Clear priorities for what comes next.",
             "cta_label": "Get your readiness map",
             "cta_url": "https://example.com/launch-2026/v2"},
        ]
    }
    issues = validate_asset("lp_hero", content, allowed_claims=[])
    assert not any(i.rule == "unsourced_number" for i in issues)


def test_digits_in_inline_body_urls_are_not_unsourced_numbers():
    content = {
        "subject": "Where does your team stand on AI",
        "preheader": "A readiness baseline before the next planning cycle.",
        "body_markdown": "Take the assessment: "
                         "[start here](https://example.com/launch-2026/v2).",
        "cta_label": "Take the AI assessment",
        "cta_url": "https://example.com/launch-2026/v2",
    }
    issues = validate_asset("nurture_email", content, allowed_claims=[])
    assert not any(i.rule == "unsourced_number" for i in issues)


def linkedin_content(intro):
    return {"variants": [{"intro_text": intro, "headline": "AI readiness baseline"}]}


# 300 chars, first sentence ends at index 138 (~char 140) — above the fold.
INTRO_SENTENCE_ABOVE_FOLD = (
    "Teams keep deploying AI tools across every function and then wait for outcomes "
    "that never arrive because capability was not assessed first. A readiness baseline "
    "shows where each team stands and what to build next before the budget conversation "
    "moves into the next planning cycle for the organization.")

# 300 chars, first terminator only at index 240 — the fold cuts mid-thought.
INTRO_NO_SENTENCE_ABOVE_FOLD = (
    "Teams keep deploying AI tools across every function while waiting for outcomes "
    "that never arrive, and capability at the human layer stays unmeasured quarter "
    "after quarter while the budget conversation keeps moving forward without a "
    "baseline. The readiness picture stays blurry for everybody involved.")


def test_fold_sentence_end_within_150_passes():
    assert len(INTRO_SENTENCE_ABOVE_FOLD) == 300
    assert "." in INTRO_SENTENCE_ABOVE_FOLD[:150]
    issues = validate_asset("linkedin", linkedin_content(INTRO_SENTENCE_ABOVE_FOLD),
                            allowed_claims=[])
    assert not any(i.rule == "fold_sentence_end" for i in issues)


def test_no_sentence_end_before_fold_is_error():
    assert len(INTRO_NO_SENTENCE_ABOVE_FOLD) == 300
    assert not any(c in ".!?" for c in INTRO_NO_SENTENCE_ABOVE_FOLD[:150])
    issues = validate_asset("linkedin", linkedin_content(INTRO_NO_SENTENCE_ABOVE_FOLD),
                            allowed_claims=[])
    assert any(i.level == "error" and i.rule == "fold_sentence_end"
               and "intro_text" in i.location for i in issues)


def test_short_intro_without_period_passes_fold_rule():
    # 118 chars, no terminator at all — fits entirely above the fold, so the
    # fold rule must not demand punctuation.
    intro = ("Teams keep deploying AI tools and waiting for outcomes while "
             "capability at the human layer stays unmeasured for months")
    assert len(intro) <= 150 and not any(c in ".!?" for c in intro)
    issues = validate_asset("linkedin", linkedin_content(intro), allowed_claims=[])
    assert not any(i.rule == "fold_sentence_end" for i in issues)


def test_soft_char_limit_no_longer_emitted_when_fold_passes():
    # soft_max_chars is a display/fold marker, not a defect: a 300-char intro
    # with a complete sentence above the fold now yields zero issues.
    issues = validate_asset("linkedin", linkedin_content(INTRO_SENTENCE_ABOVE_FOLD),
                            allowed_claims=[])
    assert not any(i.rule == "soft_char_limit" for i in issues)
    assert not issues


def test_151_char_intro_with_sentence_before_fold_is_clean():
    # The case that used to escalate to needs_human_edit: a 151-char intro
    # with a complete sentence before char 150 must yield zero issues.
    intro = ("Teams keep deploying AI tools and waiting for outcomes, but capability "
             "was never assessed first. This part sits below the mobile fold and "
             "does not need")
    assert len(intro) == 151
    assert "." in intro[:150]
    issues = validate_asset("linkedin", linkedin_content(intro), allowed_claims=[])
    assert not issues


def test_601_char_intro_is_hard_char_limit_error():
    intro = "A" * 600 + "."
    assert len(intro) == 601
    issues = validate_asset("linkedin", linkedin_content(intro), allowed_claims=[])
    assert any(i.level == "error" and i.rule == "char_limit"
               and "intro_text" in i.location for i in issues)


def test_headline_over_soft_max_no_longer_warns():
    # headline soft_max_chars (70) is also a display marker now — only the
    # hard_max_chars (200) error and no separate soft warn.
    content = linkedin_content("Short intro.")
    content["variants"][0]["headline"] = "H" * 80
    issues = validate_asset("linkedin", content, allowed_claims=[])
    assert not any(i.rule == "soft_char_limit" for i in issues)


def test_digits_outside_urls_still_require_allowlist():
    content = copy.deepcopy(clean_rsa())
    content["variants"][0]["descriptions"][0] = "87% of AI pilots fail."
    content["variants"][0]["paths"] = ["assessment", "q3-2026"]
    errors = errors_of(validate_asset("google_rsa", content))
    assert any(e.rule == "unsourced_number" and "87%" in e.message for e in errors)
    assert not any(e.rule == "unsourced_number" and "paths" in e.location for e in errors)


# ---------- verb_first: PT-BR CTAs must not be flagged as missing a verb ----------

def hero_content(cta_label):
    return {
        "options": [
            {"lead_type": "pain",
             "headline": "AI budget spent, results flat",
             "subhead": "Find out where teams stand before the next quarter.",
             "cta_label": cta_label,
             "cta_url": "https://example.com/launch"},
            {"lead_type": "outcome",
             "headline": "A verified baseline of AI capability",
             "subhead": "Clear priorities for what comes next.",
             "cta_label": "Take the assessment",
             "cta_url": "https://example.com/launch"},
        ]
    }


def verb_first_warns(cta_label):
    issues = validate_asset("lp_hero", hero_content(cta_label), allowed_claims=[])
    return [i for i in issues if i.rule == "verb_first" and "options[0]" in i.location]


def test_verb_first_pt_imperative_with_cedilla_is_not_flagged():
    assert verb_first_warns("Faça o Radar GEO") == []


def test_verb_first_en_imperative_is_not_flagged():
    assert verb_first_warns("Get the assessment") == []


def test_verb_first_en_non_verb_first_word_still_warns():
    assert len(verb_first_warns("The best platform")) == 1


def test_verb_first_pt_conheca_with_cedilla_is_not_flagged():
    assert verb_first_warns("Conheça a plataforma") == []
