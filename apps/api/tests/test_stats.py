"""Bootstrap median CI tests (A4a)."""

from src.services.stats import bootstrap_median_ci


def test_ci_absent_below_nine_samples():
    assert bootstrap_median_ci([1.0, 2.0, 3.0, 4.0, 5.0]) is None


def test_ci_present_for_nine_samples():
    ci = bootstrap_median_ci([float(i) for i in range(1, 10)])
    assert ci is not None and ci[0] <= ci[1]
