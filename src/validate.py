"""Deterministic copy validator — zero LLM. Counts characters and applies the
rules from config/platform_specs.yml and config/quality_rules.yml, returning
ValidationIssue objects. Also runnable standalone:
    python -m src.validate --file <run.json | asset.json>"""

import argparse
import json
import re
import sys
from pathlib import Path

import yaml

from .schemas import ValidationIssue

ROOT = Path(__file__).resolve().parents[1]

# Smart typography -> ASCII. Applied to the CONTENT itself, not only counting.
# En/em dashes are handled separately by DASH_RE below — they need context.
REPLACEMENTS = {
    "‘": "'", "’": "'",   # smart single quotes
    "“": '"', "”": '"',   # smart double quotes
    "…": "...",                 # ellipsis
    " ": " ",                   # non-breaking space
    "​": "", "‍": "",     # zero-width characters
}

# En/em dash -> ASCII hyphen, never gluing words. "tasks — not" and the
# typographically glued "tasks—not" both become "tasks - not" (hyphen WITH
# spaces); a glued dash that is not between letters (e.g. the range
# "2024–2025") collapses to a plain "-".
DASH_RE = re.compile(r"[ \t]*[–—][ \t]*")


def _dash_replacement(match: re.Match) -> str:
    if match.group() not in ("–", "—"):          # whitespace on either side
        return " - "
    prev_ch = match.string[match.start() - 1] if match.start() > 0 else ""
    next_ch = match.string[match.end()] if match.end() < len(match.string) else ""
    if prev_ch.isalpha() and next_ch.isalpha():  # tasks—not -> tasks - not
        return " - "
    return "-"                                   # 2024–2025 -> 2024-2025


# Emoji blocks: pictographs/emoticons/flags (1F1E6-1FAFF), misc symbols and
# dingbats (2600-27BF), misc symbols/arrows (2B00-2BFF), variation selector.
# Plain typographic arrows (the site's own "→") are NOT flagged.
EMOJI_RE = re.compile("[🇦-🫿☀-➿⬀-⯿️]")
NUMBER_RE = re.compile(r"\d[\d,.]*\+?%?")
URL_RE = re.compile(r"https?://\S+")
REPEATED_PUNCT_RE = re.compile(r"[!?.,]{2}")
SENTENCE_END_RE = re.compile(r"[.!?]")

# CSV export and renderers assume the two-slot Google Ads path grid
# (GoogleRSAVariant.paths: min_length=2, max_length=2 in src/schemas.py).
RSA_PATH_COUNT = 2

# Product names / terms that do NOT exist publicly — mirrors brand.yml
# "prohibited" (verified 2026-07-23). Any occurrence = evidence_policy error.
BANNED_TERMS = ["skillcheck", "ai learning platform", "real-time dashboards",
                "mlops", "llm engineering"]

# mystery_ban heuristic: a CTA must name what the reader gets — these do not.
GENERIC_CTA_LABELS = {"learn more", "submit", "click here", "read more",
                      "see more", "find out more", "get started", "sign up",
                      "start now", "continue"}

# verb_first heuristic for hero CTA labels (warn only if first word not here).
CTA_VERBS_EN = {"take", "get", "see", "start", "book", "run", "find", "map",
                "measure", "assess", "discover", "download", "request", "check",
                "benchmark", "reveal", "begin", "explore", "claim", "build"}

# Common PT-BR CTA imperatives (accented and unaccented spellings both
# accepted — copy decks are typed inconsistently on accents).
CTA_VERBS_PT = {"faca", "faça", "conheca", "conheça", "agende", "baixe",
                "descubra", "solicite", "teste", "veja", "comece",
                "experimente", "acesse", "garanta", "fale", "peca", "peça",
                "explore", "avalie", "receba", "entenda"}

CTA_VERBS = CTA_VERBS_EN | CTA_VERBS_PT

# Signals that a CTA is written in Portuguese (or at least not English) even
# when its first word isn't one of the recognized imperatives above — used to
# SKIP the verb_first warn rather than mis-flag PT copy the English-only list
# doesn't recognize. Deliberately simple/deterministic: any accented Latin
# letter, or any common PT function word appearing anywhere in the CTA.
PT_ACCENT_RE = re.compile(r"[áàâãéêíóôõúüçÁÀÂÃÉÊÍÓÔÕÚÜÇ]")
PT_FUNCTION_WORDS = {"o", "a", "os", "as", "de", "do", "da", "dos", "das",
                     "para", "com", "seu", "sua", "seus", "suas", "e", "no",
                     "na", "nos", "nas", "um", "uma"}


def _load_yaml(name: str) -> dict:
    # Read at call time so config edits are picked up without restarts.
    return yaml.safe_load((ROOT / "config" / name).read_text(encoding="utf-8"))


def normalize_text(text: str) -> str:
    for bad, good in REPLACEMENTS.items():
        text = text.replace(bad, good)
    return DASH_RE.sub(_dash_replacement, text)


def normalize_content(obj):
    """Recursively normalize every string in an asset's content."""
    if isinstance(obj, str):
        return normalize_text(obj)
    if isinstance(obj, dict):
        return {k: normalize_content(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [normalize_content(v) for v in obj]
    return obj


def validate_asset(asset_type: str, content: dict,
                   allowed_claims: list[dict] | None = None) -> list[ValidationIssue]:
    """All checks for one asset. Content should be normalized first.

    allowed_claims overrides the evidence source: base mode uses
    brand.yml:allowed_claims (default); out-of-base runs pass their ad-hoc KB
    claims instead — same mechanics, different source."""
    content = normalize_content(content)
    specs = _load_yaml("platform_specs.yml")
    rules = _load_yaml("quality_rules.yml")
    if allowed_claims is None:
        allowed_claims = _load_yaml("brand.yml")["allowed_claims"]

    issues: list[ValidationIssue] = []
    if asset_type == "google_rsa":
        issues += _check_google_rsa(content, specs["google_rsa"])
    elif asset_type == "linkedin":
        issues += _check_linkedin(content, specs["linkedin_single_image"])
    elif asset_type == "nurture_email":
        issues += _check_email(content, specs["nurture_email"], rules)
    elif asset_type == "lp_hero":
        issues += _check_hero(content, specs["lp_hero"], rules)

    issues += _check_quality_rules(content, rules, allowed_claims)
    return issues


# ---------- helpers ----------

def _err(rule, message, location):
    return ValidationIssue(level="error", rule=rule, message=message, location=location)


def _warn(rule, message, location):
    return ValidationIssue(level="warn", rule=rule, message=message, location=location)


def _walk_strings(obj, path=""):
    """Yield (location, text) for every string in the content."""
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for key, value in obj.items():
            yield from _walk_strings(value, f"{path}.{key}" if path else key)
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            yield from _walk_strings(value, f"{path}[{i}]")


def _has_emoji(text: str) -> bool:
    return bool(EMOJI_RE.search(text))


def _is_url_location(location: str) -> bool:
    """Fields whose digits are addresses, not factual claims: cta_url / *_url
    fields and Google Ads display paths (e.g. options[0].cta_url, paths[1])."""
    field = location.rsplit(".", 1)[-1]
    return field == "url" or field.endswith("_url") or field.startswith("paths[")


# ---------- platform checks ----------

def _check_google_rsa(content, spec):
    issues = []
    caps_ok = set(spec["policy"]["allowed_caps_exceptions"])
    h_max = spec["headlines"]["max_chars"]
    d_max = spec["descriptions"]["max_chars"]
    p_max = spec["paths"]["max_chars"]

    for vi, variant in enumerate(content.get("variants", [])):
        headlines = []
        for group in ("hook_headlines", "argument_headlines", "cta_headlines"):
            for hi, headline in enumerate(variant.get(group, [])):
                loc = f"variants[{vi}].{group}[{hi}]"
                headlines.append(headline)
                if len(headline) > h_max:
                    issues.append(_err("char_limit",
                                       f"headline is {len(headline)} chars (max {h_max}): '{headline}'", loc))
                if "!" in headline:
                    issues.append(_err("no_exclamation", f"exclamation mark in headline: '{headline}'", loc))
                if REPEATED_PUNCT_RE.search(headline):
                    issues.append(_err("no_repeated_punctuation", f"repeated punctuation: '{headline}'", loc))
                issues += _caps_issues(headline, caps_ok, loc)

        count = len(headlines)
        if not spec["headlines"]["min_count"] <= count <= spec["headlines"]["max_count"]:
            issues.append(_err("headline_count", f"{count} headlines (need "
                               f"{spec['headlines']['min_count']}-{spec['headlines']['max_count']})",
                               f"variants[{vi}]"))

        descriptions = variant.get("descriptions", [])
        if not spec["descriptions"]["min_count"] <= len(descriptions) <= spec["descriptions"]["max_count"]:
            issues.append(_err("description_count", f"{len(descriptions)} descriptions (need "
                               f"{spec['descriptions']['min_count']}-{spec['descriptions']['max_count']})",
                               f"variants[{vi}]"))
        for di, description in enumerate(descriptions):
            loc = f"variants[{vi}].descriptions[{di}]"
            if len(description) > d_max:
                issues.append(_err("char_limit",
                                   f"description is {len(description)} chars (max {d_max})", loc))
            if REPEATED_PUNCT_RE.search(description):
                issues.append(_err("no_repeated_punctuation", f"repeated punctuation: '{description}'", loc))
            issues += _caps_issues(description, caps_ok, loc)

        paths = variant.get("paths", [])
        if len(paths) != RSA_PATH_COUNT:
            issues.append(_err("path_count", f"{len(paths)} paths (need exactly "
                               f"{RSA_PATH_COUNT})", f"variants[{vi}]"))
        for pi, path_text in enumerate(paths):
            loc = f"variants[{vi}].paths[{pi}]"
            if len(path_text) > p_max:
                issues.append(_err("char_limit", f"path is {len(path_text)} chars (max {p_max})", loc))
    return issues


def _caps_issues(text, caps_ok, location):
    issues = []
    for word in re.findall(r"[A-Za-z&][A-Za-z&'\-.]*", text):
        letters = re.sub(r"[^A-Za-z]", "", word)
        if len(letters) >= 2 and letters.isupper() and word.strip(".") not in caps_ok:
            issues.append(_err("no_all_caps", f"ALL-CAPS word '{word}' not in exceptions", location))
    return issues


def _check_linkedin(content, spec):
    issues = []
    fold_within = spec["intro_text"].get("fold_sentence_end_within")
    for vi, variant in enumerate(content.get("variants", [])):
        loc = f"variants[{vi}]"
        intro = variant.get("intro_text", "")
        if len(intro) > spec["intro_text"]["hard_max_chars"]:
            issues.append(_err("char_limit", f"intro_text is {len(intro)} chars "
                               f"(hard max {spec['intro_text']['hard_max_chars']})", f"{loc}.intro_text"))
        elif len(intro) > spec["intro_text"]["soft_max_chars"]:
            issues.append(_warn("soft_char_limit", f"intro_text is {len(intro)} chars — mobile "
                                f"truncates at ~{spec['intro_text']['soft_max_chars']} ('see more')",
                                f"{loc}.intro_text"))
        # fold quality (distinct from length): a truncated intro must complete
        # at least one sentence above the mobile fold. Intros that fit entirely
        # (len <= fold_within) pass automatically — nothing gets cut.
        if fold_within and len(intro) > fold_within \
                and not SENTENCE_END_RE.search(intro[:fold_within]):
            issues.append(_err("fold_sentence_end",
                               f"no sentence ends within the first {fold_within} chars — "
                               f"the mobile fold cuts mid-thought", f"{loc}.intro_text"))
        headline = variant.get("headline", "")
        if len(headline) > spec["headline"]["hard_max_chars"]:
            issues.append(_err("char_limit", f"headline is {len(headline)} chars "
                               f"(hard max {spec['headline']['hard_max_chars']})", f"{loc}.headline"))
        elif len(headline) > spec["headline"]["soft_max_chars"]:
            issues.append(_warn("soft_char_limit", f"headline is {len(headline)} chars — devices "
                                f"truncate at ~{spec['headline']['soft_max_chars']}", f"{loc}.headline"))
    return issues


def _check_email(content, spec, rules):
    issues = []
    subject = content.get("subject", "")
    if len(subject) > spec["subject"]["hard_max_chars"]:
        issues.append(_err("char_limit", f"subject is {len(subject)} chars "
                           f"(hard max {spec['subject']['hard_max_chars']})", "subject"))
    elif len(subject) > spec["subject"]["max_chars"]:
        issues.append(_warn("soft_char_limit", f"subject is {len(subject)} chars "
                            f"(recommended max {spec['subject']['max_chars']})", "subject"))

    for pattern in rules["sensationalism"]["banned_subject_patterns"]:
        if pattern.lower() in subject.lower():
            issues.append(_err("sensationalism", f"banned subject pattern '{pattern}'", "subject"))

    preheader = content.get("preheader", "")
    if len(preheader) > spec["preheader"]["max_chars"]:
        issues.append(_err("char_limit", f"preheader is {len(preheader)} chars "
                           f"(max {spec['preheader']['max_chars']})", "preheader"))

    body = content.get("body_markdown", "")
    word_count = len(body.split())
    if word_count > spec["body"]["max_words"]:
        issues.append(_warn("body_length", f"body is {word_count} words "
                            f"(recommended max {spec['body']['max_words']})", "body_markdown"))

    # single_cta: at most one DISTINCT link target in the body (may repeat).
    if spec["body"]["single_cta"]:
        urls = set(re.findall(r"\((https?://[^)\s]+)\)", body))
        urls |= set(re.findall(r"(?<!\()(?<!\]\()https?://[^)\s\]]+", body))
        if len(urls) > 1:
            issues.append(_err("single_cta", f"{len(urls)} distinct links in body — exactly one CTA allowed",
                               "body_markdown"))

    issues += _mystery_ban(content.get("cta_label", ""), "cta_label")
    return issues


def _check_hero(content, spec, rules):
    issues = []
    for oi, option in enumerate(content.get("options", [])):
        loc = f"options[{oi}]"
        for field in spec["required_fields"]:
            if not option.get(field):
                issues.append(_err("required_field", f"missing {field}", f"{loc}.{field}"))
        if len(option.get("headline", "")) > spec["headline"]["max_chars"]:
            issues.append(_err("char_limit", f"headline is {len(option['headline'])} chars "
                               f"(max {spec['headline']['max_chars']})", f"{loc}.headline"))
        if len(option.get("subhead", "")) > spec["subhead"]["max_chars"]:
            issues.append(_err("char_limit", f"subhead is {len(option['subhead'])} chars "
                               f"(max {spec['subhead']['max_chars']})", f"{loc}.subhead"))
        cta = option.get("cta_label", "")
        if len(cta) > spec["cta_label"]["max_chars"]:
            issues.append(_err("char_limit", f"cta_label is {len(cta)} chars "
                               f"(max {spec['cta_label']['max_chars']})", f"{loc}.cta_label"))
        if spec["cta_label"]["verb_first"] and cta:
            issues += _verb_first_check(cta, f"{loc}.cta_label")
        issues += _mystery_ban(cta, f"{loc}.cta_label")
    return issues


def _looks_non_english(text: str) -> bool:
    """True when `text` carries a clear PT-BR (or at least non-English)
    signal: an accented Latin letter, or a common PT function word. Used to
    avoid mis-flagging PT copy as missing an action verb just because its
    first word isn't in the (necessarily incomplete) verb lists."""
    if PT_ACCENT_RE.search(text):
        return True
    words = {w.strip(".,!?:;“”\"'").lower() for w in text.split()}
    return bool(words & PT_FUNCTION_WORDS)


def _verb_first_check(cta: str, location: str) -> list:
    first_word = cta.split()[0].strip(".,!?:;“”\"'").lower()
    if first_word in CTA_VERBS:
        return []
    if _looks_non_english(cta):
        return []  # can't confidently tell it's missing an action verb
    return [_warn("verb_first", f"cta_label '{cta}' should start with an action verb", location)]


def _mystery_ban(cta_label, location):
    if cta_label.strip().lower().rstrip(".!") in GENERIC_CTA_LABELS:
        return [_err("mystery_ban", f"generic CTA '{cta_label}' — name what the reader gets", location)]
    return []


# ---------- quality rules (all asset types) ----------

def _check_quality_rules(content, rules, allowed_claims):
    issues = []
    allowlist = _allowed_claims_blob(allowed_claims)

    for location, text in _walk_strings(content):
        lower = text.lower()

        for phrase in rules["ai_slop_blocklist"]:
            if phrase.lower() in lower:
                issues.append(_err("ai_slop", f"blocked phrase '{phrase}' in: '{text[:80]}'", location))

        for phrase in rules["adversarial_tone"]["banned_phrases"]:
            if phrase.lower() in lower:
                issues.append(_err("adversarial_tone", f"banned phrase '{phrase}'", location))

        for term in BANNED_TERMS:
            if re.search(rf"\b{re.escape(term)}\b", lower):
                issues.append(_err("evidence_policy",
                                   f"'{term}' is not a public product/term — not in allowlist", location))

        if _has_emoji(text):
            issues.append(_err("no_emoji", f"emoji found in: '{text[:60]}'", location))

        # vague claim words demand a number in the same sentence
        for trigger in rules["vague_claims"]["trigger_words"]:
            for sentence in re.split(r"[.!?\n]", text):
                if trigger in sentence.lower() and not re.search(r"\d", sentence):
                    issues.append(_err("vague_claim",
                                       f"'{trigger}' without a number in the same sentence: "
                                       f"'{sentence.strip()[:80]}'", location))

        # evidence policy: every numeric token must exist in the allowed claims.
        # URL fields/paths are skipped and inline URLs stripped first — digits in
        # an address (/launch-2026/v2) are not claims and can never be sourced.
        if rules["evidence_policy"]["numbers_require_allowlist"] \
                and not _is_url_location(location):
            for token in NUMBER_RE.findall(URL_RE.sub(" ", text)):
                clean = token.rstrip(".,")
                if clean and clean not in allowlist:
                    issues.append(_err("unsourced_number",
                                       f"number '{clean}' not found in the allowed claims", location))
    return issues


def _allowed_claims_blob(allowed_claims) -> str:
    parts = []
    for claim in allowed_claims or []:
        parts.append(normalize_text(claim.get("claim", "")))
        parts.append(normalize_text(claim.get("source", "")))
    return " | ".join(parts)


# ---------- standalone CLI (used by the agent-pack surface) ----------

def _print_issues(label: str, issues: list[ValidationIssue]) -> int:
    errors = 0
    for issue in issues:
        if issue.level == "error":
            errors += 1
        print(f"  [{issue.level}] {issue.rule} @ {issue.location}: {issue.message}")
    if not issues:
        print("  clean — no issues")
    print(f"  -> {label}: {errors} error(s), {len(issues) - errors} warn(s)")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a run.json or a single asset.json")
    parser.add_argument("--file", required=True, help="path to run.json or asset.json")
    args = parser.parse_args()

    file_path = Path(args.file)
    data = json.loads(file_path.read_text(encoding="utf-8"))
    total_errors = 0

    # Out-of-base runs carry their own claims source next to run.json.
    claims = None
    adhoc_file = file_path.parent / "adhoc_kb.json"
    if data.get("out_of_base") and adhoc_file.exists():
        claims = json.loads(adhoc_file.read_text(encoding="utf-8"))["claims"]
        print(f"(out-of-base run — validating numbers against {len(claims)} ad-hoc claims)")

    if "assets" in data:                       # a full run.json
        for asset in data["assets"]:
            print(f"[{asset['type']}]")
            total_errors += _print_issues(asset["type"],
                                          validate_asset(asset["type"], asset["content"], claims))
    elif "type" in data and "content" in data:  # a single AssetRecord
        print(f"[{data['type']}]")
        total_errors += _print_issues(data["type"],
                                      validate_asset(data["type"], data["content"], claims))
    else:
        print("Unrecognized file: expected run.json (with 'assets') or an asset record")
        return 2

    return 1 if total_errors else 0


if __name__ == "__main__":
    sys.exit(main())
