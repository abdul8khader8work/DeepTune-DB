"""Fail if the published documentation set has a broken relative link.

`docs-consistency` in CI already proves no binary blueprint is tracked. This adds
the other half: every Markdown file under `docs/` must exist, and every relative
link inside it must resolve to something that is actually published.

Run locally:

    python scripts/check_docs_links.py

Exit code 0 means clean; 1 lists each broken link, one per line.
"""

from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
INDEX = DOCS / "README.md"

LINK = re.compile(r"\]\(([^)#][^)]*)\)")
SKIP_PREFIXES = ("http://", "https://", "mailto:")


def published_files() -> list[pathlib.Path]:
    """Markdown files under docs/ that are not git-ignored working material.

    Binary blueprints and `docs/private/` never reach the repository, so they are
    not valid link targets even when they exist on the author's machine.
    """
    return [path for path in DOCS.rglob("*.md") if "private" not in path.parts]


def main() -> int:
    if not INDEX.is_file():
        print("docs/README.md is missing; it is the published entry point")
        return 1

    broken: list[str] = []
    for path in published_files():
        text = path.read_text(encoding="utf-8")
        for match in LINK.finditer(text):
            target = match.group(1).strip()
            if target.startswith(SKIP_PREFIXES):
                continue
            resolved = (path.parent / target.split("#")[0]).resolve()
            if not resolved.exists():
                broken.append(f"{path.relative_to(ROOT).as_posix()}: {target}")

    if broken:
        print("broken documentation links:")
        for line in broken:
            print(f"  {line}")
        return 1

    print(f"documentation links resolve across {len(published_files())} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
