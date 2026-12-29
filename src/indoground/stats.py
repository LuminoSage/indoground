"""Bootstrap confidence intervals, paired differences and Cohen's kappa (SPEC 9, 10).

All resampling is over items, 10,000 resamples, with a fixed seed so every report is
reproducible. Intervals are percentile intervals (2.5th and 97.5th percentiles).
"""

from __future__ import annotations

from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np

N_RESAMPLES = 10_000
SEED = 0
ALPHA = 0.05


@dataclass(frozen=True)
class Estimate:
    value: float
    low: float
    high: float
    n: int


def _interval(samples: np.ndarray, alpha: float) -> tuple[float, float]:
    low, high = np.percentile(samples, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return float(low), float(high)


def bootstrap_mean(
    scores: Sequence[float], n_resamples: int = N_RESAMPLES, seed: int = SEED, alpha: float = ALPHA
) -> Estimate | None:
    if not scores:
        return None
    data = np.asarray(scores, dtype=float)
    rng = np.random.default_rng(seed)
    index = rng.integers(0, len(data), size=(n_resamples, len(data)))
    low, high = _interval(data[index].mean(axis=1), alpha)
    return Estimate(float(data.mean()), low, high, len(data))


def bootstrap_macro(
    scores_by_category: Mapping[str, Sequence[float]],
    n_resamples: int = N_RESAMPLES,
    seed: int = SEED,
    alpha: float = ALPHA,
) -> Estimate | None:
    """Macro average over categories: items are resampled within each category."""
    groups = [np.asarray(v, dtype=float) for _, v in sorted(scores_by_category.items()) if v]
    if not groups:
        return None
    rng = np.random.default_rng(seed)
    means = np.zeros(n_resamples)
    for data in groups:
        index = rng.integers(0, len(data), size=(n_resamples, len(data)))
        means += data[index].mean(axis=1)
    means /= len(groups)
    low, high = _interval(means, alpha)
    value = float(np.mean([g.mean() for g in groups]))
    return Estimate(value, low, high, sum(len(g) for g in groups))


def paired_difference(
    a: Sequence[float],
    b: Sequence[float],
    n_resamples: int = N_RESAMPLES,
    seed: int = SEED,
    alpha: float = ALPHA,
) -> Estimate | None:
    """Mean of a - b over the same items (aligned by position), with a paired bootstrap CI."""
    if len(a) != len(b):
        raise ValueError("paired scores must have the same length")
    if not a:
        return None
    diff = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    rng = np.random.default_rng(seed)
    index = rng.integers(0, len(diff), size=(n_resamples, len(diff)))
    low, high = _interval(diff[index].mean(axis=1), alpha)
    return Estimate(float(diff.mean()), low, high, len(diff))


def _kappas(first: np.ndarray, second: np.ndarray, classes: int) -> np.ndarray:
    """Cohen's kappa per row; not a number where chance alone explains full agreement."""
    observed = (first == second).mean(axis=1)
    chance = sum((first == c).mean(axis=1) * (second == c).mean(axis=1) for c in range(classes))
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(chance < 1, (observed - chance) / (1 - chance), np.nan)


def bootstrap_kappa(
    first: Sequence[Hashable],
    second: Sequence[Hashable],
    n_resamples: int = N_RESAMPLES,
    seed: int = SEED,
    alpha: float = ALPHA,
) -> Estimate | None:
    """Agreement of two raters beyond chance. None when both only ever used one same verdict."""
    if len(first) != len(second):
        raise ValueError("both raters must have the same length")
    if not first:
        return None
    names = {name: i for i, name in enumerate(dict.fromkeys([*first, *second]))}
    a, b = (np.asarray([names[v] for v in rater])[None, :] for rater in (first, second))
    value = float(_kappas(a, b, len(names))[0])
    if np.isnan(value):
        return None
    index = np.random.default_rng(seed).integers(0, len(first), size=(n_resamples, len(first)))
    samples = _kappas(a[0][index], b[0][index], len(names))
    low, high = _interval(samples[~np.isnan(samples)], alpha)
    return Estimate(value, low, high, len(first))
