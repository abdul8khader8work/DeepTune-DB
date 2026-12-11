"""Render README metric blocks from artifacts/metrics.json.

``--check`` regenerates in memory and diffs against the committed README.
It verifies CONSISTENCY, not correctness: CI has no checkpoint and no database,
so it cannot confirm the numbers themselves. That is a local ``make metrics`` run.
"""

import json
import pathlib
import re
import sys

BEGIN = "<!-- BEGIN GENERATED METRICS -->"
END = "<!-- END GENERATED METRICS -->"


def render(metrics: dict) -> str:
    return (
        f"{BEGIN}\n"
        f"| metric | value |\n|---|---|\n"
        f"| Spearman ρ (test, {metrics['split_method']} split) "
        f"| {metrics['spearman_rho_test']} |\n"
        f"| Spearman ρ (tier 3) | {metrics['spearman_rho_tier3']} |\n"
        f"| MAE | {metrics['mae_ms']} ms |\n"
        f"| median Q-error | {metrics['median_q_error']} |\n"
        f"| Duan smearing S | {metrics['smearing_factor']} |\n"
        f"| parameters | {metrics['parameters']:,} |\n"
        f"| ONNX median inference | {metrics['onnx_median_ms']} ms |\n"
        f"| tests (api / ml-engine) "
        f"| {metrics['tests']['api']} / {metrics['tests']['ml_engine']} |\n"
        f"{END}"
    )


def main() -> int:
    readme = pathlib.Path("README.md")
    text = readme.read_text(encoding="utf-8")
    metrics = json.loads(
        pathlib.Path("artifacts/metrics.json").read_text(encoding="utf-8-sig")
    )
    block = render(metrics)
    new = re.sub(
        re.escape(BEGIN) + r".*?" + re.escape(END),
        lambda _match: block,
        text,
        flags=re.S,
    )

    if "--check" in sys.argv:
        if new != text:
            print(
                "README metrics are stale or edited by hand; "
                "run `python scripts/render_metrics.py`.",
                file=sys.stderr,
            )
            return 1
        return 0

    if new == text:
        print("README metrics already up to date.")
        return 0
    readme.write_text(new, encoding="utf-8")
    print("README metrics rendered from artifacts/metrics.json.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
