"""Key-less visual review generator: run.json -> review.html.

Zero dependency on any API/key — pure stdlib, reads only run.json (+ the
brand logo and palette, both static repo assets) and writes one self-contained
review.html into the run directory. Works offline, opened directly via
file:// (no server, no external stylesheet/script/font/image).

Mirrors the visual language of the React frontend (frontend/src/components/
results/mockups/*): Google search result, LinkedIn feed card (150-char fold),
email client window, and the LP hero A/B pair. Every variant gets a
segmented Approved / Needs review / Disapproved control; a fixed "Export
review (n)" button downloads review-<run_id>.json in the exact shape POST
/api/runs/{id}/review accepts.

CLI: python -m src.review_html --run runs/<timestamp>
"""

import argparse
import base64
import html
import json
import re
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
LOGO_PATH = ROOT / "assets" / "brand" / "nebius-academy-icon.png"
PALETTE_PATH = ROOT / "kb" / "brand_palette.json"

ASSET_ORDER = ["google_rsa", "linkedin", "nurture_email", "lp_hero"]

ASSET_LABELS = {
    "google_rsa": "Google Search",
    "linkedin": "LinkedIn",
    "nurture_email": "Nurture email",
    "lp_hero": "Landing page hero",
}
STATUS_LABELS = {
    "ready_for_review": "Ready for review",
    "needs_human_edit": "Needs human edit",
    "approved": "Approved",
}
# Mirrors frontend/src/components/results/AssetSection.tsx STATUS_TONE.
STATUS_TONE = {
    "ready_for_review": "primary",
    "needs_human_edit": "warning",
    "approved": "success",
}
LEAD_LABEL = {"pain": "Option A — Pain-led", "outcome": "Option B — Outcome-led"}
LEAD_SHORT_LABEL = {"pain": "Option A", "outcome": "Option B"}

NO_SOURCE_DOMAIN = "academy.nebius.com"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
         "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
RUN_ID_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})$")
FOLD_SENTENCE_RE = re.compile(r"[.!?]")

# Base-run advertiser identity (unchanged from before the out-of-base fix).
BASE_BRAND_NAME = "Nebius Academy"
BASE_EMAIL = "academy@nebius.com"

# Out-of-base, brief-only fallback (no source_url, no scraped page — nothing
# to derive a name or domain from). CompanyKB (src/schemas.py) never carries
# a company/brand-name field, only positioning/products/claims, so this is
# not a "last resort" — it's the only path when there's no URL at all.
FALLBACK_OOB_NAME = "Your brand"
FALLBACK_OOB_DOMAIN = "your-brand.com"

# ccTLDs where the registrable label sits one level deeper (globalbot.com.br
# -> "globalbot", not "com"). Extend if new fixtures need it.
TWO_PART_TLDS = {
    "co.uk", "com.br", "com.au", "co.jp", "com.mx", "co.nz", "com.co", "co.in", "co.za",
}


# ---------- small formatting helpers (mirror frontend/src/lib/format.ts + limits.ts) ----------

def _esc(value) -> str:
    """Escape for HTML text content (used to place asset copy, labels and
    issue messages between tags). quote=False deliberately leaves straight
    quotes/apostrophes literal so ad copy like "AI-native" or a validator
    message quoting a 'word' reads naturally, while & < > are still escaped
    for safety. Never use this to build a quoted attribute value — use
    _esc_attr() there instead."""
    return html.escape("" if value is None else str(value), quote=False)


def _esc_attr(value) -> str:
    """Escape for a double-quoted HTML attribute value. The one field this
    matters for is variant status: ReviewItem.status is an unconstrained str
    server-side, so a run.json written via the review API could in
    principle carry an arbitrary string into data-status="..."; this keeps
    that safe even though normal flow only ever sets approved/needs_review/
    disapproved."""
    return html.escape("" if value is None else str(value), quote=True)


def _extract_domain(url: str | None) -> str:
    """Mirrors format.ts extractDomain(): fallback to the base domain when
    there is no source_url (brief/file-only runs never scraped a page)."""
    if not url:
        return NO_SOURCE_DOMAIN
    try:
        netloc = urlparse(url).netloc
        if netloc:
            return netloc.removeprefix("www.")
    except ValueError:
        pass
    return url.removeprefix("https://").removeprefix("http://").removeprefix("www.").split("/")[0]


def _brand_name_from_domain(domain: str) -> str:
    """Best-effort advertiser display name derived from a bare domain, e.g.
    "globalbot.com.br" -> "Globalbot", "tripleten.com" -> "Tripleten". There is
    no company/brand-name field anywhere in CompanyKB (src/schemas.py) — the
    domain is genuinely all an out-of-base run has to name its advertiser."""
    parts = [p for p in domain.split(".") if p]
    if len(parts) >= 3 and ".".join(parts[-2:]) in TWO_PART_TLDS:
        parts = parts[:-2]
    elif len(parts) >= 2:
        parts = parts[:-1]
    label = parts[-1] if parts else domain
    words = [w for w in re.split(r"[-_]+", label) if w]
    if not words:
        return domain
    return " ".join(w[0].upper() + w[1:] for w in words)


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _relative_luminance(rgb: tuple[int, int, int]) -> float:
    def chan(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * chan(r) + 0.7152 * chan(g) + 0.0722 * chan(b)


def _contrast_ratio(rgb1: tuple[int, int, int], rgb2: tuple[int, int, int]) -> float:
    l1, l2 = _relative_luminance(rgb1), _relative_luminance(rgb2)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def _contrast_text_color(bg_hex: str) -> str:
    """White text on the brand color if that hits WCAG AA (>=4.5:1),
    otherwise a dark, near-page-background text color."""
    try:
        rgb = _hex_to_rgb(bg_hex)
    except (ValueError, IndexError):
        return "#ffffff"
    white_contrast = _contrast_ratio(rgb, (255, 255, 255))
    return "#ffffff" if white_contrast >= 4.5 else "#0e0a17"


def _shade_hex(hex_color: str, amount: float) -> str:
    """Lighten (amount > 0) or darken (amount < 0) a hex color, amount in
    [-1, 1]. Used to build a subtle gradient around one brand primary color."""
    try:
        r, g, b = _hex_to_rgb(hex_color)
    except (ValueError, IndexError):
        return hex_color
    if amount >= 0:
        r = round(r + (255 - r) * amount)
        g = round(g + (255 - g) * amount)
        b = round(b + (255 - b) * amount)
    else:
        f = 1 + amount
        r, g, b = round(r * f), round(g * f), round(b * f)
    r, g, b = (max(0, min(255, v)) for v in (r, g, b))
    return f"#{r:02x}{g:02x}{b:02x}"


class RunBrand:
    """Resolved advertiser identity for one run's mockups (Google/LinkedIn/
    email). Mirrors frontend/src/lib/format.ts resolveRunBrand(). When a real
    run_brand (Context.dev Brand API result) is available for an out-of-base
    run, `primary`/`logo_data_uri` carry the real brand color/logo and
    `cta_text` is the contrast-safe text color for CTAs painted in that
    color; both are None for the base brand and for any out-of-base run
    without resolved brand data (fallback: initial-square avatar, neutral
    palette)."""

    __slots__ = ("name", "domain", "email", "initial", "is_base",
                "primary", "logo_data_uri", "cta_text")

    def __init__(self, name: str, domain: str, email: str, is_base: bool,
                primary: str | None = None, logo_data_uri: str | None = None):
        self.name = name
        self.domain = domain
        self.email = email
        self.is_base = is_base
        self.initial = (name.strip()[:1] or domain[:1] or "?").upper()
        self.primary = primary
        self.logo_data_uri = logo_data_uri
        self.cta_text = _contrast_text_color(primary) if primary else None


def _resolve_run_brand(source_url: str | None, out_of_base: bool,
                       run_brand: dict | None = None) -> RunBrand:
    """The advertiser shown in mockups must always be the run's own brand,
    never the Nebius Academy base brand, once out_of_base is true (the bug:
    an out-of-base run's mockups showed "Nebius Academy" + its logo as the
    advertiser regardless of which brand the run was actually about). The UI
    chrome itself stays Nebius violet regardless — only run_brand's real
    name/colors/logo dress up the out-of-base mockups; the base brand never
    uses run_brand even when one happens to exist on disk."""
    if not out_of_base:
        return RunBrand(BASE_BRAND_NAME, NO_SOURCE_DOMAIN, BASE_EMAIL, is_base=True)
    if run_brand:
        domain = run_brand.get("domain") or (_extract_domain(source_url) if source_url
                                             else FALLBACK_OOB_DOMAIN)
        name = run_brand.get("name") or _brand_name_from_domain(domain)
        colors = run_brand.get("colors") or {}
        return RunBrand(name, domain, f"contato@{domain}", is_base=False,
                        primary=colors.get("primary"),
                        logo_data_uri=run_brand.get("logo_data_uri"))
    if source_url:
        domain = _extract_domain(source_url)
        name = _brand_name_from_domain(domain)
        return RunBrand(name, domain, f"contato@{domain}", is_base=False)
    return RunBrand(FALLBACK_OOB_NAME, FALLBACK_OOB_DOMAIN,
                    f"contato@{FALLBACK_OOB_DOMAIN}", is_base=False)


def _format_run_timestamp(run_id: str) -> str:
    m = RUN_ID_RE.match(run_id)
    if not m:
        return run_id
    _, mo, d, h, mi, _s = m.groups()
    return f"{d} {MONTHS[int(mo) - 1]} {h}:{mi}"


def _format_run_label(run_id: str, source_url: str | None, out_of_base: bool) -> str:
    parts = [_format_run_timestamp(run_id), _extract_domain(source_url) if source_url else "brief-only"]
    if out_of_base:
        parts.append("out-of-base")
    return " · ".join(parts)


def _fold_ends_cleanly(intro_text: str, fold_at: int = 150) -> bool:
    """Mirrors limits.ts foldEndsCleanly(): a complete sentence must end
    within the first `fold_at` chars, or LinkedIn's mobile truncation always
    lands mid-thought."""
    if len(intro_text) <= fold_at:
        return True
    return bool(FOLD_SENTENCE_RE.search(intro_text[:fold_at]))


def _render_inline(text: str) -> str:
    """Mirrors inlineMarkdown.tsx renderInline(): minimal **bold** / *italic*."""
    parts = re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*)", text)
    out = []
    for part in parts:
        if part.startswith("**") and part.endswith("**"):
            out.append(f"<strong>{_esc(part[2:-2])}</strong>")
        elif part.startswith("*") and part.endswith("*"):
            out.append(f"<em>{_esc(part[1:-1])}</em>")
        else:
            out.append(_esc(part))
    return "".join(out)


def _render_paragraphs(markdown: str) -> str:
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", markdown or "") if p.strip()]
    return "".join(f"<p>{_render_inline(p)}</p>" for p in paragraphs)


# ---------- logo + palette (read once, embedded a single time via CSS var) ----------

def _logo_data_uri() -> str:
    data = LOGO_PATH.read_bytes()
    return f"data:image/png;base64,{base64.b64encode(data).decode('ascii')}"


def _load_palette() -> dict:
    try:
        data = json.loads(PALETTE_PATH.read_text(encoding="utf-8"))
        secondary = data.get("secondary") or []
        return {
            "primary": data.get("primary") or "#7554c4",
            "secondary_light": secondary[0] if len(secondary) > 0 else "#ac9cdc",
            "secondary_dark": secondary[1] if len(secondary) > 1 else "#1f2784",
        }
    except (OSError, json.JSONDecodeError, KeyError, IndexError):
        return {"primary": "#7554c4", "secondary_light": "#ac9cdc", "secondary_dark": "#1f2784"}


def _logo_icon(size: int, circle: int | None = None) -> str:
    inner = f'<span class="logo-icon" style="width:{size}px;height:{size}px"></span>'
    if circle is None:
        return inner
    return f'<span class="badge-circle" style="width:{circle}px;height:{circle}px">{inner}</span>'


def _brand_mark(brand: "RunBrand", size: int, circle: int | None = None) -> str:
    """Advertiser avatar mark: the real Nebius Academy logo for base runs;
    the run's own real logo (from run_brand.json) when the Brand API
    resolved one; otherwise a plain initial square on a neutral background,
    so the run's own brand never gets shown wearing Nebius' logo."""
    if brand.logo_data_uri:
        inner = (f'<span class="logo-icon" style="width:{size}px;height:{size}px;'
                f"background-image:url('{_esc_attr(brand.logo_data_uri)}')\">"
                f'</span>')
        if circle is None:
            return inner
        return f'<span class="badge-circle" style="width:{circle}px;height:{circle}px">{inner}</span>'
    if brand.is_base:
        return _logo_icon(size, circle=circle)
    box = circle if circle is not None else size
    font_size = max(11, round(box * 0.46))
    return (f'<span class="badge-initial" style="width:{box}px;height:{box}px;'
           f'font-size:{font_size}px">{_esc(brand.initial)}</span>')


def _brand_cta_style(brand: "RunBrand") -> str:
    """Inline style for a CTA button painted in the run's real brand color
    (LinkedIn/email CTAs), contrast-safe text; empty string (falls back to
    the static Nebius-violet CSS class) when there's no resolved brand
    color."""
    if not brand.primary:
        return ""
    return f' style="background:{_esc_attr(brand.primary)};color:{_esc_attr(brand.cta_text)}"'


def _brand_gradient_style(brand: "RunBrand") -> str:
    """Inline style for a brand-colored gradient band (LinkedIn hero strip,
    LP hero panel); empty string (falls back to the static Nebius gradient)
    when there's no resolved brand color."""
    if not brand.primary:
        return ""
    dark = _shade_hex(brand.primary, -0.35)
    light = _shade_hex(brand.primary, 0.35)
    gradient = f"linear-gradient(135deg,{dark},{brand.primary},{light})"
    return f' style="background:{_esc_attr(gradient)}"'


# ---------- per-asset mockups (mirror frontend/src/components/results/mockups/*.tsx) ----------

def _google_mockup(variant: dict, domain: str, brand: "RunBrand") -> str:
    headline1 = variant["hook_headlines"][0]
    headline2 = variant["cta_headlines"][0]
    description = variant["descriptions"][0]
    path = "/".join(variant.get("paths", []))

    groups = ""
    for label, items in (("Hook headlines", variant["hook_headlines"]),
                        ("Argument headlines", variant["argument_headlines"]),
                        ("CTA headlines", variant["cta_headlines"])):
        rows = "".join(f'<li><span>{_esc(h)}</span><span class="chip chip-neutral">{len(h)}</span></li>'
                      for h in items)
        groups += f'<p class="g-group-label">{_esc(label)}</p><ul class="g-list">{rows}</ul>'
    desc_rows = "".join(f'<li><span>{_esc(d)}</span><span class="chip chip-neutral">{len(d)}</span></li>'
                        for d in variant["descriptions"])
    groups += f'<p class="g-group-label">Descriptions</p><ul class="g-list">{desc_rows}</ul>'

    return f'''<div class="mockup mockup-google">
  <div class="g-top">
    {_brand_mark(brand, 16, circle=24)}
    <span class="g-brand">{_esc(brand.name)}</span>
    <span class="g-badge">Sponsored</span>
  </div>
  <p class="g-breadcrumb">{_esc(domain)} &rsaquo; {_esc(path)}</p>
  <p class="g-headline">{_esc(headline1)} | {_esc(headline2)}</p>
  <p class="g-desc">{_esc(description)}</p>
  <details class="g-details">
    <summary>See all headlines (15) &amp; descriptions (4)</summary>
    <div class="g-details-body">{groups}</div>
  </details>
</div>'''


def _linkedin_mockup(variant: dict, domain: str, brand: "RunBrand") -> str:
    intro = variant["intro_text"]
    fold_at = 150
    has_more = len(intro) > fold_at
    clean = _fold_ends_cleanly(intro, fold_at)
    fold_tone = "success" if clean else "danger"
    fold_text = "✓ clean fold" if clean else "✗ cuts mid-thought"

    if has_more:
        visible = intro[:fold_at]
        intro_html = (
            f'<span class="li-short">{_esc(visible)}<span class="li-fade">&hellip; </span>'
            f'<button type="button" class="li-link" onclick="toggleIntro(this)">see more</button></span>'
            f'<span class="li-full" hidden>{_esc(intro)} '
            f'<button type="button" class="li-link" onclick="toggleIntro(this)">see less</button></span>'
        )
    else:
        intro_html = f'<span class="li-short">{_esc(intro)}</span>'

    return f'''<div class="mockup mockup-linkedin">
  <div class="li-top">
    {_brand_mark(brand, 26, circle=40)}
    <div class="li-id"><p class="li-name">{_esc(brand.name)}</p><p class="li-sub">Promoted</p></div>
    <span class="chip chip-{fold_tone}">{fold_text}</span>
  </div>
  <p class="li-intro">{intro_html}</p>
  <div class="li-hero"{_brand_gradient_style(brand)}>{_brand_mark(brand, 40)}</div>
  <div class="li-footer">
    <div class="li-footer-text"><p class="li-domain">{_esc(domain)}</p><p class="li-headline">{_esc(variant["headline"])}</p></div>
    <span class="li-cta"{_brand_cta_style(brand)}>{_esc(variant["cta_label"])}</span>
  </div>
</div>'''


def _email_mockup(content: dict, brand: "RunBrand") -> str:
    body_html = _render_paragraphs(content["body_markdown"])
    return f'''<div class="mockup mockup-email">
  <div class="email-toolbar"><span class="email-dot"></span><span class="email-dot"></span><span class="email-dot"></span></div>
  <div class="email-sender">
    {_brand_mark(brand, 22, circle=36)}
    <div class="email-sender-text">
      <p class="email-from">{_esc(brand.name)} <span class="faint">&lt;{_esc(brand.email)}&gt;</span></p>
      <p class="email-to">to me</p>
    </div>
    <span class="email-when">Today</span>
  </div>
  <div class="email-subject">
    <h3>{_esc(content["subject"])}</h3>
    <p class="email-preheader">{_esc(content["preheader"])}</p>
  </div>
  <div class="email-body">
    {body_html}
    <div class="email-cta-wrap"><span class="email-cta"{_brand_cta_style(brand)}>{_esc(content["cta_label"])}</span></div>
  </div>
  <div class="email-footer">{_esc(brand.name)} &middot; Sent because you subscribed to product updates &middot; <span class="underline">Unsubscribe</span></div>
</div>'''


def _hero_mockup(option: dict, brand: "RunBrand") -> str:
    label = LEAD_LABEL.get(option["lead_type"], option["lead_type"])
    return f'''<div class="mockup mockup-hero">
  <p class="hero-tag">{_esc(label)}</p>
  <div class="hero-panel"{_brand_gradient_style(brand)}>
    <h3 class="hero-headline">{_esc(option["headline"])}</h3>
    <p class="hero-subhead">{_esc(option["subhead"])}</p>
    <span class="hero-cta">{_esc(option["cta_label"])}</span>
  </div>
</div>'''


# ---------- variant review control (segmented Approved / Needs review / Disapproved) ----------

def _variant_control(asset_type: str, variant_index: int | None, label: str,
                     mockup_html: str, persisted_status: str | None) -> str:
    vi = "asset" if variant_index is None else str(variant_index)
    status = persisted_status or ""
    is_disapproved = status == "disapproved"
    is_needs_review = status == "needs_review"

    def seg(value: str, text: str) -> str:
        active = " active" if status == value else ""
        return (f'<button type="button" class="seg-btn{active}" data-value="{value}" '
               f'onclick="setStatus(this,\'{value}\')">{text}</button>')

    return f'''<div class="variant-control" data-asset="{asset_type}" data-variant="{vi}" data-status="{_esc_attr(status)}">
  <div class="mockup-wrap{' cut' if is_disapproved else ''}">
    <div class="cut-tag chip chip-danger"{'' if is_disapproved else ' hidden'}>Cut &mdash; disapproved</div>
    {mockup_html}
  </div>
  <div class="control-row">
    <span class="control-label">{_esc(label)}</span>
    <div class="segmented" role="radiogroup" aria-label="{_esc(label)} status">
      {seg("approved", "Approved")}
      {seg("needs_review", "Needs review")}
      {seg("disapproved", "Disapproved")}
    </div>
  </div>
  <button type="button" class="add-comment-link"{'' if is_disapproved else ' hidden'} onclick="showComment(this)">+ add a comment (optional)</button>
  <textarea class="comment-box" oninput="onCommentInput()" placeholder="{'What should change?' if is_needs_review else 'Optional: why is this variant off? (helps regeneration)'}"{'' if is_needs_review else ' hidden'}></textarea>
</div>'''


def _asset_variants_html(record: dict, domain: str, persisted: dict, brand: "RunBrand") -> str:
    asset_type = record["type"]
    content = record["content"]

    if asset_type == "google_rsa":
        return "".join(
            _variant_control(asset_type, i, f"Variant {i + 1}",
                            _google_mockup(v, domain, brand), persisted.get(str(i)))
            for i, v in enumerate(content["variants"]))

    if asset_type == "linkedin":
        return "".join(
            _variant_control(asset_type, i, f"Variant {i + 1}",
                            _linkedin_mockup(v, domain, brand), persisted.get(str(i)))
            for i, v in enumerate(content["variants"]))

    if asset_type == "nurture_email":
        return _variant_control(asset_type, None, "Touch 1",
                                _email_mockup(content, brand), persisted.get("asset"))

    # lp_hero
    return "".join(
        _variant_control(asset_type, i, LEAD_SHORT_LABEL.get(o["lead_type"], f"Option {i + 1}"),
                        _hero_mockup(o, brand), persisted.get(str(i)))
        for i, o in enumerate(content["options"]))


# ---------- asset section (status chip + needs_human_edit issues box) ----------

def _issue_row(issue: dict) -> str:
    level = issue["level"]
    return (f'<li><span class="issue-level issue-{level}">[{level}]</span> {_esc(issue["rule"])} '
           f'<span class="faint">@ {_esc(issue["location"])}</span> &mdash; {_esc(issue["message"])}</li>')


def _asset_section(record: dict, domain: str, persisted: dict, brand: "RunBrand") -> str:
    asset_type = record["type"]
    status = record["status"]
    issues = record.get("issues") or []
    error_count = sum(1 for i in issues if i["level"] == "error")
    warn_count = len(issues) - error_count

    issues_html = ""
    if status == "needs_human_edit":
        title = f"Needs human edit &mdash; {error_count} error{'' if error_count == 1 else 's'}"
        if warn_count:
            title += f", {warn_count} warn{'' if warn_count == 1 else 's'}"
        rows = "".join(_issue_row(i) for i in issues)
        issues_html = (f'<div class="needs-edit-box"><p class="needs-edit-title">{title}</p>'
                      f'<ul class="needs-edit-list">{rows}</ul></div>')
    elif issues:
        rows = "".join(_issue_row(i) for i in issues)
        issues_html = (f'<details class="issues-details"><summary>{warn_count} warn'
                      f'{"" if warn_count == 1 else "s"}</summary>'
                      f'<ul class="needs-edit-list">{rows}</ul></details>')

    variants_html = _asset_variants_html(record, domain, persisted, brand)

    return f'''<section class="asset-section" id="asset-{asset_type}">
  <div class="asset-head">
    <h2>{_esc(ASSET_LABELS.get(asset_type, asset_type))}</h2>
    <span class="chip chip-{STATUS_TONE.get(status, 'neutral')}">{_esc(STATUS_LABELS.get(status, status))}</span>
  </div>
  {issues_html}
  <div class="variants-grid variants-grid-{asset_type}">{variants_html}</div>
</section>'''


# ---------- CSS + JS (static; palette values are the only variables) ----------

def _palette_css(palette: dict, logo_uri: str) -> str:
    return f''':root {{
  --logo-uri: url("{logo_uri}");
  --bg-base: #0e0a17;
  --bg-raised: #1a1329;
  --bg-raised-2: #241a38;
  --bg-inset: #150f22;
  --primary: {palette["primary"]};
  --primary-hover: #9b82d9;
  --secondary-light: {palette["secondary_light"]};
  --secondary-dark: {palette["secondary_dark"]};
  --text: #f0eef6;
  --text-muted: #bcb3d0;
  --text-faint: #8f86ab;
  --success: #7fd99a;
  --warning: #f0c05a;
  --danger: #f28b82;
  --border: rgba(240,238,246,0.10);
  --border-strong: rgba(240,238,246,0.18);
}}'''


STATIC_CSS = '''
* { box-sizing: border-box; }
html, body {
  margin: 0;
  background: var(--bg-base);
  color: var(--text);
  font-family: -apple-system, "Segoe UI", system-ui, ui-sans-serif, Roboto, sans-serif;
  -webkit-font-smoothing: antialiased;
}
h1, h2, h3 { font-weight: 600; margin: 0; }
p { margin: 0; }
a { color: inherit; }
.faint { color: var(--text-faint); }
.underline { text-decoration: underline; }

.logo-icon {
  display: inline-block;
  flex-shrink: 0;
  background-image: var(--logo-uri);
  background-size: cover;
  background-position: center;
  border-radius: 22%;
}
.badge-circle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  border-radius: 9999px;
  background: var(--bg-raised-2);
}
.badge-initial {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  border-radius: 6px;
  background: var(--bg-raised-2);
  color: var(--text);
  font-weight: 600;
}

.chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border-radius: 9999px;
  padding: 3px 10px;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.3;
  white-space: nowrap;
}
.chip-neutral { background: var(--bg-raised-2); color: var(--text-muted); }
.chip-primary { background: color-mix(in srgb, var(--primary) 20%, transparent); color: var(--secondary-light); }
.chip-success { background: color-mix(in srgb, var(--success) 15%, transparent); color: var(--success); }
.chip-warning { background: color-mix(in srgb, var(--warning) 15%, transparent); color: var(--warning); }
.chip-danger { background: color-mix(in srgb, var(--danger) 15%, transparent); color: var(--danger); }

.topbar {
  position: sticky;
  top: 0;
  z-index: 10;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 24px;
  border-bottom: 1px solid var(--border);
  background: color-mix(in srgb, var(--bg-base) 92%, transparent);
  backdrop-filter: blur(6px);
}
.run-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; min-width: 0; }
.run-label { font-size: 14px; font-weight: 500; color: var(--text); }
.subtitle { margin: 2px 0 0; font-size: 12px; color: var(--text-faint); }

.content {
  max-width: 1200px;
  margin: 0 auto;
  padding: 28px 24px 140px;
  display: flex;
  flex-direction: column;
  gap: 40px;
}

.asset-section { display: flex; flex-direction: column; gap: 16px; }
.asset-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.asset-head h2 { font-size: 18px; }

.needs-edit-box {
  border: 1px solid color-mix(in srgb, var(--warning) 40%, transparent);
  background: color-mix(in srgb, var(--warning) 10%, transparent);
  border-radius: 12px;
  padding: 14px 16px;
}
.needs-edit-title { font-size: 14px; font-weight: 500; color: var(--warning); margin-bottom: 8px; }
.needs-edit-list { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 6px; }
.needs-edit-list li { font-size: 12px; line-height: 1.6; color: var(--text-muted); }
.issue-level.issue-error { font-weight: 600; color: var(--danger); }
.issue-level.issue-warn { font-weight: 600; color: var(--warning); }

.issues-details {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 8px 14px;
  font-size: 13px;
}
.issues-details summary { cursor: pointer; color: var(--text-muted); }
.issues-details .needs-edit-list { margin-top: 10px; }

.variants-grid {
  display: grid;
  gap: 20px;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
}
.variants-grid-nurture_email { max-width: 480px; grid-template-columns: 1fr; }

.variant-control { display: flex; flex-direction: column; gap: 10px; }
.mockup-wrap { border-radius: 14px; position: relative; transition: opacity .15s, filter .15s; }
.mockup-wrap.cut .mockup { opacity: .5; filter: saturate(.6); outline: 1px solid color-mix(in srgb, var(--danger) 40%, transparent); }
.cut-tag { position: absolute; top: -12px; right: 8px; }

.mockup { border-radius: 12px; overflow: hidden; }

/* ---- Google search result ---- */
.mockup-google { border: 1px solid var(--border-strong); background: var(--bg-inset); padding: 16px; }
.g-top { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; }
.g-brand { font-size: 13px; color: var(--text); }
.g-badge { border: 1px solid color-mix(in srgb, var(--text-faint) 50%, transparent); border-radius: 3px; padding: 0 4px; font-size: 11px; font-weight: 500; color: var(--text-faint); }
.g-breadcrumb { font-size: 12px; color: var(--text-muted); margin-bottom: 4px; }
.g-headline { font-size: 18px; line-height: 1.35; color: #a8c7fa; }
.g-desc { margin-top: 4px; font-size: 14px; line-height: 1.4; color: var(--text-muted); }
.g-details { margin-top: 12px; border-top: 1px solid var(--border); padding-top: 12px; }
.g-details summary { cursor: pointer; font-size: 12px; font-weight: 500; color: var(--secondary-light); }
.g-details-body { display: flex; flex-direction: column; gap: 10px; margin-top: 10px; }
.g-group-label { font-size: 12px; font-weight: 500; color: var(--text-faint); margin-bottom: 4px; }
.g-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px; }
.g-list li { display: flex; align-items: center; justify-content: space-between; gap: 12px; font-size: 13px; color: var(--text); }

/* ---- LinkedIn feed card ---- */
.mockup-linkedin { border: 1px solid var(--border-strong); background: var(--bg-inset); }
.li-top { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; padding: 14px 16px 0; }
.li-id p { margin: 0; }
.li-name { font-size: 14px; font-weight: 600; }
.li-sub { font-size: 12px; color: var(--text-faint); }
.li-intro { padding: 10px 16px 12px; font-size: 14px; line-height: 1.55; color: var(--text); }
.li-link { background: none; border: none; padding: 0; font: inherit; font-weight: 500; color: var(--text-faint); cursor: pointer; }
.li-link:hover { color: var(--secondary-light); }
.li-hero { height: 144px; display: flex; align-items: center; justify-content: center; background: linear-gradient(135deg, var(--secondary-dark), var(--primary), var(--secondary-light)); }
.li-footer { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 16px; }
.li-footer-text { min-width: 0; }
.li-domain { font-size: 12px; color: var(--text-faint); }
.li-headline { font-size: 14px; font-weight: 500; }
.li-cta { flex-shrink: 0; border-radius: 6px; background: var(--primary); padding: 6px 14px; font-size: 14px; font-weight: 500; }

/* ---- Email client window ---- */
.mockup-email { border: 1px solid var(--border-strong); background: var(--bg-inset); }
.email-toolbar { display: flex; gap: 6px; padding: 10px 16px; border-bottom: 1px solid var(--border); background: var(--bg-raised-2); }
.email-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--text-faint); opacity: .5; }
.email-sender { display: flex; align-items: center; gap: 12px; padding: 12px 16px; border-bottom: 1px solid var(--border); }
.email-sender-text { min-width: 0; flex: 1; }
.email-from { font-size: 14px; font-weight: 500; }
.email-to { font-size: 12px; color: var(--text-faint); }
.email-when { flex-shrink: 0; font-size: 12px; color: var(--text-faint); }
.email-subject { padding: 12px 16px; border-bottom: 1px solid var(--border); }
.email-subject h3 { font-size: 16px; }
.email-preheader { margin-top: 3px; font-size: 14px; color: var(--text-faint); }
.email-body { display: flex; flex-direction: column; gap: 12px; padding: 16px; font-size: 14px; line-height: 1.6; color: var(--text-muted); }
.email-cta-wrap { padding-top: 4px; }
.email-cta { display: inline-flex; border-radius: 6px; background: var(--primary); padding: 8px 16px; font-size: 14px; font-weight: 500; color: var(--text); }
.email-footer { border-top: 1px solid var(--border); padding: 12px 16px; text-align: center; font-size: 11px; color: var(--text-faint); }

/* ---- LP hero A/B ---- */
.mockup-hero { border: 1px solid var(--border-strong); }
.hero-tag { border-bottom: 1px solid var(--border-strong); background: var(--bg-inset); padding: 8px 16px; font-size: 12px; font-weight: 500; color: var(--text-muted); }
.hero-panel { display: flex; flex-direction: column; align-items: flex-start; gap: 16px; padding: 40px 24px; background: linear-gradient(135deg, var(--secondary-dark), var(--primary), #3a2f66); }
.hero-headline { max-width: 60ch; font-size: 24px; line-height: 1.25; }
.hero-subhead { max-width: 60ch; font-size: 14px; line-height: 1.5; color: rgba(240,238,246,0.9); }
.hero-cta { display: inline-flex; border-radius: 8px; background: var(--text); padding: 8px 16px; font-size: 14px; font-weight: 600; color: var(--bg-base); }

/* ---- review controls ---- */
.control-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.control-label { font-size: 12px; font-weight: 500; color: var(--text-faint); }
.segmented { display: inline-flex; border: 1px solid var(--border-strong); background: var(--bg-inset); border-radius: 8px; padding: 2px; }
.seg-btn { border: none; background: none; border-radius: 6px; padding: 4px 10px; font-size: 12px; font-weight: 500; color: var(--text-faint); cursor: pointer; transition: background-color .15s, color .15s; }
.seg-btn:hover { color: var(--text-muted); }
.seg-btn.active { background: var(--bg-raised-2); color: var(--text); box-shadow: 0 1px 0 0 rgba(0,0,0,.1); }
.add-comment-link { align-self: flex-start; background: none; border: none; padding: 0; font-size: 12px; color: var(--text-faint); text-decoration: underline dotted; cursor: pointer; }
.add-comment-link:hover { color: var(--text-muted); }
.comment-box {
  width: 100%;
  resize: vertical;
  min-height: 52px;
  border-radius: 8px;
  border: 1px solid var(--border-strong);
  background: var(--bg-inset);
  color: var(--text);
  font: inherit;
  font-size: 13px;
  padding: 8px 10px;
}
.comment-box:focus { outline: none; border-color: color-mix(in srgb, var(--secondary-light) 50%, transparent); }
.comment-box::placeholder { color: var(--text-faint); }

.export-bar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 20;
  display: flex;
  justify-content: center;
  padding: 0 16px 20px;
  pointer-events: none;
}
.export-bar-inner {
  pointer-events: auto;
  display: flex;
  align-items: center;
  gap: 12px;
  border-radius: 9999px;
  border: 1px solid var(--border-strong);
  background: var(--bg-raised);
  padding: 10px 14px 10px 18px;
  box-shadow: 0 12px 32px rgba(0,0,0,.45);
}
.copy-status { font-size: 12px; color: var(--success); }
.btn { border: none; border-radius: 9999px; font: inherit; font-weight: 500; cursor: pointer; }
.btn-primary { background: var(--primary); color: var(--text); padding: 8px 16px; font-size: 14px; }
.btn-primary:hover { background: var(--primary-hover); }
.btn-secondary { background: var(--bg-raised-2); color: var(--text); border: 1px solid var(--border-strong); padding: 8px 14px; font-size: 14px; }
.btn-secondary:hover { border-color: color-mix(in srgb, var(--secondary-light) 40%, transparent); }

@media (max-width: 640px) {
  .content { padding: 20px 14px 150px; }
  .variants-grid { grid-template-columns: 1fr; }
}

/* Must win over any author rule above that also sets `display` on a chip/
   span/textarea carrying the `hidden` attribute (e.g. .chip's inline-flex) —
   otherwise the browser's UA [hidden]{display:none} loses the cascade and
   "hidden" elements (cut-tag, comment box, see-more/less spans) show anyway. */
[hidden] { display: none !important; }
'''

STATIC_JS = '''
function setStatus(btn, value) {
  var wrap = btn.closest('.variant-control');
  wrap.dataset.status = value;
  wrap.querySelectorAll('.seg-btn').forEach(function (b) {
    b.classList.toggle('active', b === btn);
  });

  var mockupWrap = wrap.querySelector('.mockup-wrap');
  var cutTag = wrap.querySelector('.cut-tag');
  var addLink = wrap.querySelector('.add-comment-link');
  var textarea = wrap.querySelector('.comment-box');

  var disapproved = value === 'disapproved';
  mockupWrap.classList.toggle('cut', disapproved);
  cutTag.hidden = !disapproved;

  if (value === 'needs_review') {
    textarea.hidden = false;
    textarea.placeholder = 'What should change?';
    addLink.hidden = true;
  } else if (disapproved) {
    textarea.placeholder = 'Optional: why is this variant off? (helps regeneration)';
    if (textarea.hidden) { addLink.hidden = false; }
  } else {
    addLink.hidden = true;
    textarea.hidden = true;
  }
  updateExportCount();
}

function showComment(link) {
  var wrap = link.closest('.variant-control');
  link.hidden = true;
  wrap.querySelector('.comment-box').hidden = false;
}

function onCommentInput() {
  updateExportCount();
}

function toggleIntro(btn) {
  var p = btn.closest('.li-intro');
  var shortEl = p.querySelector('.li-short');
  var fullEl = p.querySelector('.li-full');
  shortEl.hidden = !shortEl.hidden;
  fullEl.hidden = !fullEl.hidden;
}

function collectItems() {
  var items = [];
  document.querySelectorAll('.variant-control').forEach(function (wrap) {
    var assetType = wrap.dataset.asset;
    var viRaw = wrap.dataset.variant;
    var status = wrap.dataset.status || '';
    var textarea = wrap.querySelector('.comment-box');
    var comment = (textarea && textarea.value ? textarea.value : '').trim();
    if (status || comment) {
      items.push({
        asset_type: assetType,
        variant_index: viRaw === 'asset' ? null : Number(viRaw),
        status: status || null,
        comment: comment
      });
    }
  });
  return items;
}

function reviewPayload() {
  return JSON.stringify({ items: collectItems() }, null, 2);
}

function updateExportCount() {
  var n = collectItems().length;
  var btn = document.getElementById('export-btn');
  if (btn) btn.textContent = 'Export review (' + n + ')';
}

function exportReview() {
  var payload = reviewPayload();
  var filename = 'review-' + RUN_ID + '.json';
  var a = document.createElement('a');
  a.href = 'data:application/json;charset=utf-8,' + encodeURIComponent(payload);
  a.setAttribute('download', filename);
  document.body.appendChild(a);
  a.click();
  a.remove();
}

function flashCopyStatus(msg) {
  var el = document.getElementById('copy-status');
  if (!el) return;
  el.textContent = msg;
  el.hidden = false;
  window.clearTimeout(window.__copyStatusTimer);
  window.__copyStatusTimer = window.setTimeout(function () { el.hidden = true; }, 2500);
}

function copyReviewJson() {
  var payload = reviewPayload();
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(payload).then(
      function () { flashCopyStatus('Copied!'); },
      function () { fallbackCopy(payload); }
    );
  } else {
    fallbackCopy(payload);
  }
}

function fallbackCopy(text) {
  var ta = document.createElement('textarea');
  ta.value = text;
  ta.style.position = 'fixed';
  ta.style.opacity = '0';
  document.body.appendChild(ta);
  ta.focus();
  ta.select();
  try {
    document.execCommand('copy');
    flashCopyStatus('Copied!');
  } catch (err) {
    flashCopyStatus('Copy failed — select and copy manually');
  }
  ta.remove();
}

updateExportCount();
'''


# ---------- top-level build ----------

def build_html(run: dict, run_brand: dict | None = None) -> str:
    run_id = run.get("run_id", "unknown")
    out_of_base = bool(run.get("out_of_base"))
    source_url = run.get("source_url")
    brand = _resolve_run_brand(source_url, out_of_base, run_brand)
    # The breadcrumb/footer domain always follows the run's own brand once
    # out_of_base is true — never the Nebius base domain (_extract_domain's
    # fallback exists for the base-run "no source_url" case only).
    domain = brand.domain if out_of_base else _extract_domain(source_url)
    label = _format_run_label(run_id, source_url, out_of_base)
    is_live = run.get("mode") == "live"
    variant_status_map = run.get("variant_status") or {}

    sections = []
    assets_by_type = {a["type"]: a for a in run.get("assets", [])}
    for asset_type in ASSET_ORDER:
        record = assets_by_type.get(asset_type)
        if record is None:
            continue
        persisted = variant_status_map.get(asset_type, {})
        sections.append(_asset_section(record, domain, persisted, brand))

    out_of_base_badge = ('<span class="chip chip-warning">OUT-OF-BASE</span>'
                        if run.get("out_of_base") else "")
    profile_label = (run.get("profile") or {}).get("label")
    profile_badge = (f'<span class="chip chip-neutral">{_esc(profile_label)}</span>'
                     if profile_label else "")

    palette = _load_palette()
    logo_uri = _logo_data_uri()
    css = _palette_css(palette, logo_uri) + STATIC_CSS
    js = f"var RUN_ID = {json.dumps(run_id)};\n" + STATIC_JS

    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Review — {_esc(run_id)}</title>
<style>{css}</style>
</head>
<body>
<header class="topbar">
  {_logo_icon(24)}
  <div class="run-meta">
    <span class="run-label">{_esc(label)}</span>
    <span class="chip chip-{'primary' if is_live else 'neutral'}">{'Live' if is_live else 'Cached'}</span>
    {profile_badge}
    {out_of_base_badge}
  </div>
</header>
<main class="content">
{"".join(sections)}
</main>
<div class="export-bar">
  <div class="export-bar-inner">
    <span id="copy-status" class="copy-status" hidden></span>
    <button type="button" class="btn btn-secondary" onclick="copyReviewJson()">Copy JSON</button>
    <button type="button" id="export-btn" class="btn btn-primary" onclick="exportReview()">Export review (0)</button>
  </div>
</div>
<script>
{js}
</script>
</body>
</html>
'''


def render(run_dir: Path | str) -> Path:
    """Render runs/<ts>/run.json into runs/<ts>/review.html. Returns the
    written path. Raises if run.json is missing/unreadable — callers that
    must never fail a run (src/pipeline.py) wrap this in try/except."""
    run_dir = Path(run_dir)
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    run_brand = None
    brand_path = run_dir / "run_brand.json"
    if brand_path.exists():
        try:
            run_brand = json.loads(brand_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            run_brand = None
    out_path = run_dir / "review.html"
    out_path.write_text(build_html(run, run_brand), encoding="utf-8")
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a run's key-less visual review.html")
    parser.add_argument("--run", required=True, help="path to runs/<timestamp>")
    args = parser.parse_args()
    out_path = render(Path(args.run))
    print(f"[review_html] wrote {out_path}")


if __name__ == "__main__":
    main()
