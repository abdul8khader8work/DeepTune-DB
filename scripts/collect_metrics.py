"""Refresh the test counts in artifacts/metrics.json from the live suites.

Quality metrics (rho, MAE, Q-error, smearing, parameters) come from the trained
checkpoint and are only updated by a real `make ml-eval`/`ml-export` run. This
script owns just the `tests` block, so the numbers in the README cannot drift
from the suites that CI actually executes.

Counts use ``pytest --collect-only -q``: cheap, no fixtures, no database.
"""

import json
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
METRICS = ROOT / "artifacts" / "metrics.json"
API_DIR = ROOT / "apps" / "api"
ML_DIR = ROOT / "packages" / "ml-engine"


def _venv_python(suite: pathlib.Path) -> str:
    if os.name == "nt":
        candidate = suite / ".venv" / "Scripts" / "python.exe"
    else:
        candidate = suite / ".venv" / "bin" / "python"
    return str(candidate) if candidate.exists() else sys.executable


def _count(suite: pathlib.Path, env: dict[str, str]) -> int:
    result = subprocess.run(
        [
            _venv_python(suite),
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            # Neutralise pytest.ini's addopts, or a second -q collapses the
            # output to per-file totals instead of one id per test.
            "-o",
            "addopts=",
        ],
        cwd=suite,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode not in (0, 5):
        raise SystemExit(
            f"Could not collect tests in {suite}:\n{result.stdout}\n{result.stderr}"
        )
    # `--collect-only -q` prints one `<path>::<test>` per collected test.
    return sum(1 for line in result.stdout.splitlines() if "::" in line)


def main() -> int:
    api_env = dict(os.environ, PYTHONPATH="src")
    ml_env = dict(os.environ, PYTHONPATH="src")
    metrics = json.loads(METRICS.read_text(encoding="utf-8-sig"))
    metrics["tests"] = {
        "api": _count(API_DIR, api_env),
        "ml_engine": _count(ML_DIR, ml_env),
    }
    METRICS.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    print(f"tests: api={metrics['tests']['api']} ml-engine={metrics['tests']['ml_engine']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
