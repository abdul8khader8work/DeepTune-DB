"""Ops: the published documentation set is Markdown-only and internally linked.

The documentation is published so a reviewer can read the design specifications
next to the code without opening a binary. That only holds if three things stay
true, so each gets an assertion:

1. the curated files are actually present,
2. no `.docx` / `.pdf` / `.xlsx` / `.html` file is tracked anywhere,
3. every relative link in `docs/` resolves.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DOCS = ROOT / "docs"

PUBLISHED = (
    "README.md",
    "patch-4-report.md",
    "phase-1-ui-skeleton.md",
    "phase-2-backend-api.md",
    "phase-3-ml-engine.md",
    "phase-4-integration.md",
    "blueprints/PATCHFILE_2.0.md",
    "blueprints/PATCHFILE_3.0.md",
    "blueprints/PATCHFILE_FINAL_DEMO.md",
    "blueprints/PATCHFILE_MEASUREMENT.md",
    "blueprints/PATCHFILE_MODELLING.md",
    "blueprints/PATCHFILE_OPS.md",
)

BINARY_SUFFIXES = (".docx", ".pdf", ".xlsx", ".html")


def test_curated_documentation_is_present() -> None:
    missing = [name for name in PUBLISHED if not (DOCS / name).is_file()]
    assert missing == [], f"missing documentation: {missing}"


def test_no_binary_blueprint_is_published() -> None:
    tracked = subprocess.run(
        ["git", "ls-files"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    binaries = [
        line for line in tracked.splitlines() if line.lower().endswith(BINARY_SUFFIXES)
    ]
    assert binaries == [], f"binary blueprint tracked: {binaries}"


def test_relative_documentation_links_resolve() -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_docs_links.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
