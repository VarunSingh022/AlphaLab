"""Incremental feature evaluation against recomputation (WS-25's 10x, GAP-47).

WS-25 asks for incremental evaluation in constant time an update for rolling
kinds, and at least ten times the speed on feature-heavy strategies [PR]. The
workload, stated here as the plan leaves it to implementation: a strategy
reading twelve features of one asset -- a return, a log return, momentum, two
rolling means, a rolling standard deviation, a z-score, a rolling minimum and
maximum, an exponential mean, realized volatility and a volatility regime,
windows of 1 to 126 periods -- at every bar of five years of daily closes,
1,260 bars.

Three ways to have each feature's value at each bar, held equal before any
time counts:

* **recomputed** -- ``compute_feature`` over every close shown so far, as
  ``docs/COMPOSING_STRATEGIES.md`` section 6 and example 73 did before v4.3;
* **trimmed** -- ``compute_feature`` over only the trailing closes each
  feature reads (the whole history for the exponential mean, whose value
  depends on all of it): the most a careful caller could save by hand;
* **incremental** -- one ``IncrementalFeature`` a definition, updated once a
  bar.

Then the per-update cost of each kind at windows of 20 and 2,520 over 20,000
closes: constant time shows as a ratio near one, linear as one near the
windows' ratio.

Each time is judged through ``_stable_timing``: CPU time, the collector
paused, the workloads interleaved, the fastest of three -- the recomputed case
included, since a slower sample of it would only flatter the ratio. The
reference machine's figures are recorded in the register (TD-120).

``python benchmarks/benchmark_incremental_features.py`` -- about four minutes.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable

from _stable_timing import fastest

from alphalab.factor_library import (
    KIND_REQUIREMENTS,
    FeatureDefinition,
    FeatureField,
    FeatureKind,
    FeatureScope,
    IncrementalFeature,
    ObservationFrame,
    ObservationSeries,
    compute_feature,
)

DAY = 86_400.0
START = 1_577_923_200.0
BARS = 1_260
ZONE = "UTC"
#: The least speed-up over recomputation accepted.
REQUIRED = 10.0

FEATURES = (
    FeatureDefinition("ret_1", FeatureKind.RETURN, FeatureField.CLOSE, window=1),
    FeatureDefinition("logret_5", FeatureKind.LOG_RETURN, FeatureField.CLOSE, window=5),
    FeatureDefinition(
        "mom_21_1",
        FeatureKind.MOMENTUM,
        FeatureField.CLOSE,
        window=21,
        parameters={"skip_periods": 1.0},
    ),
    FeatureDefinition("sma_20", FeatureKind.ROLLING_MEAN, FeatureField.CLOSE, window=20),
    FeatureDefinition("sma_63", FeatureKind.ROLLING_MEAN, FeatureField.CLOSE, window=63),
    FeatureDefinition("std_20", FeatureKind.ROLLING_STD, FeatureField.CLOSE, window=20),
    FeatureDefinition("z_63", FeatureKind.ROLLING_ZSCORE, FeatureField.CLOSE, window=63),
    FeatureDefinition("min_63", FeatureKind.ROLLING_MIN, FeatureField.CLOSE, window=63),
    FeatureDefinition("max_63", FeatureKind.ROLLING_MAX, FeatureField.CLOSE, window=63),
    FeatureDefinition("ema_21", FeatureKind.EXPONENTIAL_MEAN, FeatureField.CLOSE, window=21),
    FeatureDefinition(
        "rvol_21",
        FeatureKind.REALIZED_VOLATILITY,
        FeatureField.CLOSE,
        window=21,
        parameters={"periods_per_year": 252.0},
    ),
    FeatureDefinition(
        "regime_21_126",
        FeatureKind.VOLATILITY_REGIME,
        FeatureField.CLOSE,
        window=21,
        parameters={"long_window": 126.0},
    ),
)


def closes(count: int, seed: int = 20261205) -> list[float]:
    """A geometric random walk from 100: daily closes."""

    rng = random.Random(seed)
    level, out = 100.0, []
    for _ in range(count):
        level *= math.exp(rng.gauss(0.0003, 0.015))
        out.append(level)
    return out


def _span(definition: FeatureDefinition) -> int | None:
    """The trailing closes a feature reads at a bar; ``None`` for the whole history."""

    if definition.kind is FeatureKind.EXPONENTIAL_MEAN:
        return None
    return definition.warmup_periods + 1


def _value_at(
    definition: FeatureDefinition, stamps: list[float], values: list[float]
) -> float | None:
    frame = ObservationFrame(
        FeatureField.CLOSE, {"S": ObservationSeries("S", tuple(stamps), tuple(values))}, ZONE
    )
    (series,) = compute_feature(definition, frame)
    if series.timestamps and series.timestamps[-1] == stamps[-1]:
        return series.values[-1]
    return None


def recomputed(stamps: list[float], values: list[float]) -> list[tuple[float | None, ...]]:
    return [
        tuple(_value_at(d, stamps[: t + 1], values[: t + 1]) for d in FEATURES)
        for t in range(len(values))
    ]


def trimmed(stamps: list[float], values: list[float]) -> list[tuple[float | None, ...]]:
    spans = [_span(definition) for definition in FEATURES]
    out = []
    for t in range(len(values)):
        row = []
        for definition, span in zip(FEATURES, spans, strict=True):
            first = 0 if span is None else max(0, t + 1 - span)
            row.append(_value_at(definition, stamps[first : t + 1], values[first : t + 1]))
        out.append(tuple(row))
    return out


def incremental(stamps: list[float], values: list[float]) -> list[tuple[float | None, ...]]:
    features = [IncrementalFeature(definition, ZONE) for definition in FEATURES]
    return [
        tuple(feature.update(stamp, value) for feature in features)
        for stamp, value in zip(stamps, values, strict=True)
    ]


def _updates(kind: FeatureKind, window: int, values: list[float]) -> Callable[[], object]:
    """One evaluator of ``kind`` at ``window``, updated with every one of ``values``."""

    parameters: dict[str, float] = {}
    if kind is FeatureKind.VOLATILITY_REGIME:
        parameters["long_window"] = float(window * 2)
    if kind is FeatureKind.REALIZED_VOLATILITY:
        parameters["periods_per_year"] = 252.0
    requirement = KIND_REQUIREMENTS[kind]
    definition = FeatureDefinition(
        "probe",
        kind,
        FeatureField.CLOSE,
        window=window if requirement.needs_window else None,
        parameters=parameters,
    )
    stamps = [START + DAY * index for index in range(len(values))]

    def work() -> None:
        feature = IncrementalFeature(definition, ZONE)
        update = feature.update
        for stamp, value in zip(stamps, values, strict=True):
            update(stamp, value)

    return work


def main() -> int:
    values = closes(BARS)
    stamps = [START + DAY * index for index in range(BARS)]
    print(
        f"A feature-heavy strategy: {len(FEATURES)} features of one asset at every bar of "
        f"{BARS} daily closes"
    )
    expected = incremental(stamps, values)
    if trimmed(stamps, values) != expected or recomputed(stamps, values) != expected:
        print("  the three ways disagree: no time counts")
        return 1
    print("  recomputed, trimmed and incremental equal at every bar, every feature")

    slow, careful, fast = fastest(
        [
            lambda: recomputed(stamps, values),
            lambda: trimmed(stamps, values),
            lambda: incremental(stamps, values),
        ]
    )
    ratio = slow / fast
    verdict = "met" if ratio >= REQUIRED else "NOT MET"
    print(f"  recomputed   {slow:8.3f} CPU s  {slow / BARS * 1e3:8.3f} ms a bar")
    print(
        f"  trimmed      {careful:8.3f} CPU s  {careful / BARS * 1e3:8.3f} ms a bar  "
        f"({careful / fast:.0f}x the incremental time)"
    )
    print(f"  incremental  {fast:8.3f} CPU s  {fast / BARS * 1e3:8.3f} ms a bar")
    print(f"  {ratio:.0f}x over recomputation against {REQUIRED:.0f}x, {verdict}")

    print("\nMicroseconds an update, by kind, at windows of 20 and 2,520 over 20,000 closes")
    long_values = closes(20_000, seed=7)
    for kind in FeatureKind:
        if KIND_REQUIREMENTS[kind].scope is not FeatureScope.TIME_SERIES:
            continue
        per_update = 1e6 / len(long_values)
        if not KIND_REQUIREMENTS[kind].needs_window:
            (cost,) = fastest([_updates(kind, 1, long_values)])
            print(f"  {kind.name:20s} {cost * per_update:8.2f}            (no window)")
            continue
        small, large = fastest(
            [_updates(kind, 20, long_values), _updates(kind, 2_520, long_values)]
        )
        print(
            f"  {kind.name:20s} {small * per_update:8.2f} {large * per_update:8.2f}   "
            f"x{large / small:.2f}"
        )
    return 0 if ratio >= REQUIRED else 1


if __name__ == "__main__":
    raise SystemExit(main())
