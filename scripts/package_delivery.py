"""Package the repo for delivery: dist/campaign-kit-<YYYYMMDD>.zip.

Includes everything in the repo (examples/, kb/, prompts/, config/, src/,
docs/, agent/, .claude/, tests/, app.py, ...) EXCEPT secrets and local noise:
.env, .venv/, runs/, dist/, __pycache__/, .git/, .pytest_cache/.

The archive unpacks into a single top-level folder ("campaign-kit/").
After writing, the script re-opens the zip and fails hard if any excluded
path leaked in (in particular .env). Run:

    .venv\\Scripts\\python.exe scripts\\package_delivery.py
"""

import sys
import zipfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
ARCHIVE_PREFIX = "campaign-kit"

# Directory NAMES pruned at any depth.
EXCLUDED_DIRS = {".git", ".venv", "venv", "runs", "dist", "__pycache__",
                 ".pytest_cache"}
# File NAMES skipped at any depth (exact match — ".env.example" stays in).
EXCLUDED_FILES = {".env", ".DS_Store", "Thumbs.db"}
EXCLUDED_SUFFIXES = {".pyc"}


def _included_files() -> list[Path]:
    """Every file to ship, sorted for a deterministic archive."""
    files = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT)
        if any(part in EXCLUDED_DIRS for part in rel.parts):
            continue
        if rel.name in EXCLUDED_FILES or rel.suffix in EXCLUDED_SUFFIXES:
            continue
        files.append(path)
    return sorted(files)


def build_zip() -> Path:
    DIST.mkdir(exist_ok=True)
    out = DIST / f"campaign-kit-{date.today():%Y%m%d}.zip"
    files = _included_files()
    if not files:
        raise RuntimeError("nothing to package — is the repo root correct?")

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            arcname = f"{ARCHIVE_PREFIX}/{path.relative_to(ROOT).as_posix()}"
            zf.write(path, arcname)
    return out


def verify(out: Path) -> list[str]:
    """Fail if any excluded name leaked into the archive. Returns the names."""
    with zipfile.ZipFile(out) as zf:
        names = zf.namelist()

    problems = []
    for name in names:
        parts = name.split("/")
        if any(part in EXCLUDED_DIRS for part in parts):
            problems.append(f"excluded directory leaked: {name}")
        if parts[-1] in EXCLUDED_FILES:
            problems.append(f"excluded file leaked: {name}")
    if not any(name.endswith("/.env.example") for name in names):
        problems.append(".env.example missing — expected in the delivery")
    if not any("/kb/" in name for name in names):
        problems.append("kb/ missing — expected in the delivery")
    if problems:
        raise RuntimeError("; ".join(problems))
    return names


def main() -> int:
    out = build_zip()
    names = verify(out)
    size_kb = out.stat().st_size / 1024
    print(f"[package] {out} — {len(names)} files, {size_kb:.0f} KB")
    print(f"[package] .env excluded: OK · .env.example included: OK")
    for name in names:
        print(f"  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
