"""Bootstrap CIs and paired differences (SPEC 10): seeded, so results are reproducible."""

from __future__ import annotations

import pytest

from indoground.stats import bootstrap_macro, bootstrap_mean, paired_difference


def test_constant_scores_have_a_zero_width_interval() -> None:
    estimate = bootstrap_mean([1.0] * 12)
    assert estimate is not None
    assert (estimate.value, estimate.low, estimate.high, estimate.n) == (1.0, 1.0, 1.0, 12)


def test_mean_and_interval_bracket_the_value() -> None:
    estimate = bootstrap_mean([1, 0, 1, 1, 0, 1, 0.5, 1, 0, 1])
    assert estimate is not None
    assert estimate.value == pytest.approx(0.65)
    assert estimate.low < estimate.value < estimate.high
    assert 0.0 <= estimate.low and estimate.high <= 1.0


def test_seeded_results_are_reproducible() -> None:
    scores = [1, 0, 1, 0, 0, 1, 1]
    assert bootstrap_mean(scores) == bootstrap_mean(scores)
    assert bootstrap_mean(scores, seed=1) != bootstrap_mean(scores, seed=0)


def test_empty_gives_none() -> None:
    assert bootstrap_mean([]) is None
    assert bootstrap_macro({"waktu": []}) is None
    assert paired_difference([], []) is None


def test_macro_average_weights_categories_equally() -> None:
    estimate = bootstrap_macro({"waktu": [1.0] * 30, "format": [0.0] * 3, "sumber": []})
    assert estimate is not None
    assert estimate.value == pytest.approx(0.5)  # not 30/33
    assert estimate.n == 33
    assert estimate.low == estimate.high == pytest.approx(0.5)


def test_paired_difference() -> None:
    a = [1, 1, 1, 0, 1, 1]
    b = [0, 1, 0, 0, 1, 0]
    estimate = paired_difference(a, b)
    assert estimate is not None
    assert estimate.value == pytest.approx(0.5)
    assert estimate.low <= 0.5 <= estimate.high
    assert estimate.low > 0  # every item moved the same way or not at all


def test_paired_difference_needs_aligned_scores() -> None:
    with pytest.raises(ValueError):
        paired_difference([1, 0], [1])
