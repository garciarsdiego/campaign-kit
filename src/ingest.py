"""Ingest: three scraped pages (business, home, evolve) → LLM kb_build stage →
kb/company_kb.json, plus the brand color palette → kb/brand_palette.json.
Run: python -m src.ingest [--live]"""

import argparse
import json
from pathlib import Path

import yaml

from . import contextdev, llm
from .schemas import CompanyKB

ROOT = Path(__file__).resolve().parents[1]
KB_DIR = ROOT / "kb"

PAGES = [
    "https://academy.nebius.com/business",
    "https://academy.nebius.com/",
    "https://academy.nebius.com/business/evolve",
]

# No prompts/kb_build.md exists in the repo, so this stage's instruction lives
# here (decision noted in the delivery report).
KB_BUILD_PROMPT = """\
You are building a structured company knowledge base for Nebius Academy from
scraped public pages. Output a CompanyKB.

Rules:
1. positioning: 2-4 sentences capturing what the company does and for whom,
   in the site's own register (no hype).
2. products: every distinct offering visible on the pages (e.g. Evolve /
   Evolve Coach, AI Skill Assessments, Transformation programs, AI Champions,
   AI Readiness Assessment). For each: name (exactly as the site writes it),
   what (one sentence), proof (a literal supporting quote from the pages).
3. claims: every usable proof point. Each claim MUST contain the literal text
   as it appears on the page (statistics verbatim — e.g. the MIT figure about
   enterprise AI pilots), source (who says it / which section), and url (the
   page it came from). Include every statistic present in the provided
   brand allowlist that also appears on the pages.
4. Never invent a fact, number, product name or institution. If it is not in
   the pages, it does not exist. Note: "AI Skill Assessments" is marked
   "Coming soon" on the site — reflect that in its "what".
"""


# kb_build instruction for out-of-base runs: any company, one page, zero
# assumptions beyond it.
ADHOC_KB_PROMPT = """\
You are building a structured company knowledge base from ONE scraped public
page of a company you know nothing else about. Output a CompanyKB.

Rules:
1. positioning: 1-3 sentences on what the page says the company/product does.
2. products: the offerings actually named on the page (name / what / a literal
   supporting quote as proof).
3. claims: every usable proof point, statistic or named fact ON THE PAGE, with
   the literal text, source (which part of the page), and the page URL.
4. Never invent anything. If the page does not state it, it does not exist.
   No pricing unless printed on the page.
"""


def scrape_for_kb(url: str, live: bool = False) -> dict:
    """The 'reading_page' step, isolated so callers can bracket it with its
    own on_stage boundary. Raises a human-actionable RuntimeError (not the
    raw FileNotFoundError) when the page has no cached fixture and live
    extraction is off — this is the exact failure behind "coloquei um site e
    não puxou nada": a non-base URL, live=false, no fixture."""
    try:
        return contextdev.scrape_markdown(url, live=live)
    except FileNotFoundError:
        raise RuntimeError(
            f"This page isn't cached yet ({url}). Turn on Live extraction to fetch it "
            "(the --live flag from the CLI, or the Live extraction toggle in the app)."
        ) from None


def _run_adhoc_kb_build(payload: dict, source_label: str, source_url: str | None) -> dict:
    """The 'building_knowledge' step: kb_build over already-gathered text.
    Shared by the URL-scrape path and the brief/attachment-text path — same
    mechanics, different source of text, every claim marked assumption=true."""
    result = llm.call_stage("kb_build", ADHOC_KB_PROMPT, payload, CompanyKB)
    kb = result["data"]
    for claim in kb["claims"]:
        claim["assumption"] = True
        claim["source"] = source_label
    kb["out_of_base"] = True
    kb["source_url"] = source_url
    return kb


def build_adhoc_kb_from_markdown(url: str, markdown: str) -> dict:
    """Out-of-base mode: KB from one already-scraped page. Every claim is
    marked assumption=true because only that one page backs it."""
    return _run_adhoc_kb_build({"pages": [{"url": url, "markdown": markdown}]},
                               "provided page only", url)


def build_adhoc_kb_from_text(text: str) -> dict:
    """No-URL out-of-base mode: KB built directly from operator-provided text
    (brief and/or attachment) — no scrape happens at all. Every claim is
    marked assumption=true, source "provided brief only"."""
    return _run_adhoc_kb_build({"pages": [{"url": None, "markdown": text}]},
                               "provided brief only", None)


def build_adhoc_kb(url: str, live: bool = False) -> dict:
    """Back-compat single-call helper (CLI / agent-pack callers): scrape then
    build, combined. The pipeline itself calls scrape_for_kb() and
    build_adhoc_kb_from_markdown() separately so it can emit distinct
    reading_page / building_knowledge stage events in between."""
    page = scrape_for_kb(url, live=live)
    print(f"[ingest] {url} <- {page['source']}")
    return build_adhoc_kb_from_markdown(url, page["markdown"])


def run(live: bool = False) -> dict:
    pages_payload = []
    for url in PAGES:
        page = contextdev.scrape_markdown(url, live=live)
        print(f"[ingest] {url} <- {page['source']}")
        pages_payload.append({"url": url, "markdown": page["markdown"]})

    brand = yaml.safe_load((ROOT / "config" / "brand.yml").read_text(encoding="utf-8"))
    payload = {
        "pages": pages_payload,
        "brand_allowlist": brand["allowed_claims"],
    }

    result = llm.call_stage("kb_build", KB_BUILD_PROMPT, payload, CompanyKB)
    kb = result["data"]

    out = KB_DIR / "company_kb.json"
    out.write_text(json.dumps(kb, ensure_ascii=False, indent=2), encoding="utf-8")
    usage = result["usage"]
    print(f"[ingest] wrote {out.relative_to(ROOT)} — {len(kb['claims'])} claims, "
          f"{len(kb['products'])} products ({usage['total_tokens']} tokens)")

    mit = [c for c in kb["claims"] if "95%" in c["claim"]]
    print(f"[ingest] MIT 95% claim present: {'yes — ' + mit[0]['url'] if mit else 'NO (check output)'}")

    _write_palette()
    return kb


def _write_palette() -> None:
    """Copy the color palette out of the brand_retrieve fixture."""
    brand = contextdev.brand_retrieve("academy.nebius.com", live=False)
    if not brand:
        print("[ingest] no brand fixture — skipping palette")
        return
    colors = brand["data"].get("brand", {}).get("colors", [])
    if not colors:
        print("[ingest] no colors in brand fixture — skipping palette")
        return
    palette = {
        "primary": colors[0]["hex"],
        "secondary": [c["hex"] for c in colors[1:]],
        "colors": colors,
    }
    out = KB_DIR / "brand_palette.json"
    out.write_text(json.dumps(palette, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[ingest] wrote {out.relative_to(ROOT)} — primary {palette['primary']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the company knowledge base")
    parser.add_argument("--live", action="store_true",
                        help="scrape via Context.dev instead of fixtures")
    args = parser.parse_args()
    run(live=args.live)


if __name__ == "__main__":
    main()
