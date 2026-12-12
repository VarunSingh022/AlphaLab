"""An incremental evaluator's update costs no more with a longer window or history (GAP-47).

WS-25 asks for incremental evaluation in constant time an update for rolling
kinds. ``benchmarks/benchmark_incremental_features.py`` prints the costs; this
file is the standing guard, in the shape ``test_research_complexity.py``
established: a growth ratio between two sizes, read with the one stabilized
method every guard shares (``tests/regression/_timing.py``), so the assertion is
about the algorithm and not the machine.

* The constant-time kinds -- the returns, momentum, the rolling sum, mean,
  ratio, minimum and maximum, and the exponential mean -- update a window five
  hundred times longer in about the same time. The sizes are chosen so that
  even a pass over the window in C, the built-in ``sum``, shows: at a window of
  10,000 it costs about twenty times an update's own work.
* Every kind, the dispersion kinds included, costs time linear in the number of
  updates: the history is never re-read.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable

import pytest

from alphalab.factor_library import (
    KIND_REQUIREMENTS,
    FeatureDefinition,
    FeatureField,
    FeatureKind,
    FeatureScope,
    IncrementalFeature,
)
from tests.regression._timing import growth

#: A window 500 times longer may cost at most this much more over the same
#: updates. Constant time is about 1x (less: a longer warmup returns early);
#: a pass over the window by the built-in sum is about 20x for these sizes,
#: one in Python far more.
CONSTANT_BOUND = 10.0
#: The windows compared, and the updates each reads.
SHORT_WINDOW, LONG_WINDOW, UPDATES = 20, 10_000, 40_000
#: Ten times the updates may cost at most this much more: linear is 10x, a
#: history re-read at each update 100x.
LINEAR_BOUND = 25.0

CONSTANT_KINDS = (
    FeatureKind.RETURN,
    FeatureKind.LOG_RETURN,
    FeatureKind.MOMENTUM,
    FeatureKind.ROLLING_SUM,
    FeatureKind.ROLLING_MEAN,
    FeatureKind.ROLLING_RATIO,
    FeatureKind.ROLLING_MIN,
    FeatureKind.ROLLING_MAX,
    FeatureKind.EXPONENTIAL_MEAN,
)
TIME_SERIES_KINDS = tuple(
    kind for kind in FeatureKind if KIND_REQUIREMENTS[kind].scope is FeatureScope.TIME_SERIES
)


def _prices(count: int) -> list[float]:
    rng = random.Random(f"complexity-{count}")
    level, prices = 100.0, []
    for _ in range(count):
        level *= math.exp(rng.gauss(0.0003, 0.015))
        prices.append(level)
    return prices


def _definition(kind: FeatureKind, window: int) -> FeatureDefinition:
    parameters: dict[str, float] = {}
    if kind is FeatureKind.VOLATILITY_REGIME:
        parameters["long_window"] = float(window * 2)
    if kind is FeatureKind.REALIZED_VOLATILITY:
        parameters["periods_per_year"] = 252.0
    return FeatureDefinition(
        kind.name.lower(),
        kind,
        FeatureField.CLOSE,
        window=window if KIND_REQUIREMENTS[kind].needs_window else None,
        parameters=parameters,
    )


def _updates(definition: FeatureDefinition, values: list[float]) -> Callable[[], object]:
    stamps = [1_700_000_000.0 + 86_400.0 * index for index in range(len(values))]

    def work() -> None:
        update = IncrementalFeature(definition, "UTC").update
        for stamp, value in zip(stamps, values, strict=True):
            update(stamp, value)

    return work


@pytest.mark.parametrize("kind", CONSTANT_KINDS, ids=lambda kind: kind.name)
def test_a_constant_time_kind_updates_five_hundred_times_the_window_as_fast(
    kind: FeatureKind,
) -> None:
    values = _prices(UPDATES)
    ratio = growth(
        _updates(_definition(kind, SHORT_WINDOW), values),
        _updates(_definition(kind, LONG_WINDOW), values),
        rounds=3,
    )
    assert ratio < CONSTANT_BOUND, (
        f"{kind.name}: a window {LONG_WINDOW // SHORT_WINDOW} times longer cost {ratio:.1f}x "
        "over the same updates; an update is reading its window."
    )


@pytest.mark.parametrize("kind", TIME_SERIES_KINDS, ids=lambda kind: kind.name)
def test_every_kind_costs_time_linear_in_its_updates(kind: FeatureKind) -> None:
    definition = _definition(kind, 20)
    ratio = growth(_updates(definition, _prices(1_000)), _updates(definition, _prices(10_000)))
    assert ratio < LINEAR_BOUND, (
        f"{kind.name}: ten times the updates cost {ratio:.1f}x; an update is reading the history."
    )
