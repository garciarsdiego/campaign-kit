"""Smoke test: validate both API keys live and capture the first extraction fixture.

Run once before building anything on top — Context.dev is the least-validated
dependency and must never be on the demo critical path without a cached fixture.
"""
import json
import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

OPENAI_KEY = os.environ.get("OPENAI_API_KEY", "")
CONTEXT_KEY = os.environ.get("CONTEXT_API_KEY", "")

FIXTURES = ROOT / "kb" / "fixtures"
FIXTURES.mkdir(parents=True, exist_ok=True)

TARGET_URL = "https://academy.nebius.com/business"


def check_openai() -> None:
    r = httpx.get(
        "https://api.openai.com/v1/models",
        headers={"Authorization": f"Bearer {OPENAI_KEY}"},
        timeout=30,
    )
    r.raise_for_status()
    ids = [m["id"] for m in r.json()["data"]]
    gpt56 = sorted(i for i in ids if "gpt-5.6" in i)
    print(f"[openai] OK — {len(ids)} models visible; gpt-5.6 family: {gpt56 or 'NOT FOUND'}")


def check_context_scrape() -> None:
    r = httpx.post(
        "https://api.context.dev/v1/web/scrape",
        headers={"Authorization": f"Bearer {CONTEXT_KEY}"},
        json={"url": TARGET_URL},
        timeout=120,
    )
    print(f"[context.dev scrape] HTTP {r.status_code}")
    if r.status_code != 200:
        print(r.text[:500])
        return
    data = r.json()
    out = FIXTURES / "business_scrape.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    # locate markdown-ish payload for a quick sanity read
    blob = json.dumps(data, ensure_ascii=False)
    print(f"[context.dev scrape] OK — payload {len(blob)} chars → {out.relative_to(ROOT)}")
    for key in ("markdown", "content", "text"):
        found = _find_key(data, key)
        if found:
            print(f"  · field '{key}': {len(found)} chars; head: {found[:200]!r}")
            break


def check_context_brand() -> None:
    r = httpx.post(
        "https://api.context.dev/v1/brand/retrieve",
        headers={"Authorization": f"Bearer {CONTEXT_KEY}"},
        json={"domain": "academy.nebius.com"},
        timeout=60,
    )
    print(f"[context.dev brand] HTTP {r.status_code}")
    if r.status_code == 200:
        out = FIXTURES / "brand_retrieve.json"
        out.write_text(json.dumps(r.json(), ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[context.dev brand] OK → {out.relative_to(ROOT)}")
    else:
        print(r.text[:300])


def _find_key(obj, key):
    if isinstance(obj, dict):
        if key in obj and isinstance(obj[key], str):
            return obj[key]
        for v in obj.values():
            found = _find_key(v, key)
            if found:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find_key(v, key)
            if found:
                return found
    return None


if __name__ == "__main__":
    ok = True
    for step in (check_openai, check_context_scrape, check_context_brand):
        try:
            step()
        except Exception as exc:  # noqa: BLE001 — smoke test reports and continues
            ok = False
            print(f"[FAIL] {step.__name__}: {exc}")
    sys.exit(0 if ok else 1)
