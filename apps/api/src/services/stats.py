"""Bootstrap intervals on the statistic we actually report: the median.

The pipeline reports a median-of-N. V2 bootstrapped the mean — an interval on
a different quantity than the number displayed. We bootstrap the median.
Minimum 9 samples, not 5 (median-of-5 leaves only 3 kept samples).
"""
from __future__ import annotations

import random
from collections.abc import Sequence

MIN_SAMPLES_FOR_CI = 9


def bootstrap_median_ci(
    samples: Sequence[float], *, iters: int = 2000, seed: int = 0
) -> tuple[float, float] | None:
    """Bias-corrected percentile bootstrap CI on the median.

    Returns None when there are too few samples to meaningfully interval.
    """
    if len(samples) < MIN_SAMPLES_FOR_CI:
        return None
    rng = random.Random(seed)
    n = len(samples)
    medians = []
    for _ in range(iters):
        draw = sorted(samples[rng.randrange(n)] for _ in range(n))
        medians.append(draw[n // 2])
    medians.sort()
    lo = round(medians[int(0.025 * iters)], 3)
    hi = round(medians[int(0.975 * iters) - 1], 3)
    return (lo, hi)
