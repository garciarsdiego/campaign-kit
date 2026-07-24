"""Context.dev REST client, fixture-first: reads kb/fixtures/ by default and
only hits the live API with live=True. Every live response is cached back as a
fixture; if a live call fails, the stale fixture is used with a clear warning."""

import json
import os
import re
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

BASE_URL = "https://api.context.dev/v1"
FIXTURES = ROOT / "kb" / "fixtures"

# Known pages → fixture file names (kept human-readable on purpose).
KNOWN_PAGES = {
    "https://academy.nebius.com/business": "business",
    "https://academy.nebius.com/": "home",
    "https://academy.nebius.com/business/evolve": "evolve",
}


def _fixture_name(url: str) -> str:
    if url in KNOWN_PAGES:
        return KNOWN_PAGES[url]
    slug = re.sub(r"[^a-z0-9]+", "_", url.lower()).strip("_")
    return slug[-60:]


def _headers() -> dict:
    key = os.environ.get("CONTEXT_API_KEY", "")
    if not key:
        raise RuntimeError("CONTEXT_API_KEY missing — check .env")
    return {"Authorization": f"Bearer {key}"}


def scrape_markdown(url: str, live: bool = False) -> dict:
    """Page markdown for a URL. Returns {"markdown": str, "source": str}."""
    fixture = FIXTURES / f"{_fixture_name(url)}.md"

    if not live:
        if not fixture.exists():
            raise FileNotFoundError(f"No fixture for {url} — run with --live once")
        return {"markdown": fixture.read_text(encoding="utf-8"), "source": "fixture"}

    try:
        r = httpx.get(f"{BASE_URL}/web/scrape/markdown", params={"url": url},
                      headers=_headers(), timeout=120)
        r.raise_for_status()
        if "json" in r.headers.get("content-type", ""):
            markdown = r.json().get("markdown", "")
        else:
            markdown = r.text
        if not markdown:
            raise RuntimeError("live scrape returned empty markdown")
        fixture.write_text(markdown, encoding="utf-8")  # cache as fixture
        return {"markdown": markdown, "source": "live"}
    except Exception as exc:
        if fixture.exists():
            return {
                "markdown": fixture.read_text(encoding="utf-8"),
                "source": f"stale fixture used (live call failed: {exc})",
            }
        raise


def parse_document(data: bytes, extension: str) -> str:
    """Extract markdown from an uploaded document (pdf, docx, ...) via the
    Parse API: POST /v1/parse with the raw file bytes as the body and an
    ?extension= hint (docs.context.dev/api-reference/utility/parse.md).
    Live-only: operator attachments are ad-hoc input, so there is no fixture
    layer. Returns GitHub-flavored markdown; raises on any failure."""
    r = httpx.post(f"{BASE_URL}/parse",
                   params={"extension": extension},
                   content=data,
                   headers={**_headers(), "Content-Type": "application/octet-stream"},
                   timeout=120)
    r.raise_for_status()
    payload = r.json()
    markdown = payload.get("markdown", "")
    if not payload.get("success") or not markdown:
        raise RuntimeError(f"parse returned no content (type={payload.get('type')})")
    return markdown


# academy.nebius.com keeps using the original, human-named fixture (predates
# the per-domain cache below) so existing Nebius runs/tests never need a
# rename or a second copy of the same payload.
_BASE_BRAND_DOMAIN = "academy.nebius.com"
_BASE_BRAND_FIXTURE = "brand_retrieve"


def _brand_fixture_name(domain: str) -> str:
    if domain == _BASE_BRAND_DOMAIN:
        return _BASE_BRAND_FIXTURE
    slug = re.sub(r"[^a-z0-9]+", "_", domain.lower()).strip("_")
    return f"brand_{slug}"


def brand_retrieve(domain: str, live: bool = False) -> dict | None:
    """Brand kit for a domain, fixture-first and cached per-domain (kb/fixtures/
    brand_<sanitized-domain>.json; academy.nebius.com keeps the original
    brand_retrieve.json name). Returns {"data": dict, "source": str} on
    success. Never raises: with no fixture and live=False, or a live call that
    fails with no fixture to fall back on, returns None — brand resolution is
    always best-effort and must never break a run."""
    fixture = FIXTURES / f"{_brand_fixture_name(domain)}.json"

    if not live:
        if not fixture.exists():
            return None
        try:
            return {"data": json.loads(fixture.read_text(encoding="utf-8")),
                    "source": "fixture"}
        except (OSError, json.JSONDecodeError):
            return None

    try:
        r = httpx.post(f"{BASE_URL}/brand/retrieve", json={"domain": domain},
                       headers=_headers(), timeout=60)
        r.raise_for_status()
        data = r.json()
        fixture.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                           encoding="utf-8")  # cache as fixture
        return {"data": data, "source": "live"}
    except Exception as exc:
        if fixture.exists():
            try:
                return {
                    "data": json.loads(fixture.read_text(encoding="utf-8")),
                    "source": f"stale fixture used (live call failed: {exc})",
                }
            except (OSError, json.JSONDecodeError):
                return None
        return None
