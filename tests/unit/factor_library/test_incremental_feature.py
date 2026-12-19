"""An incremental evaluator is the batch, observation by observation (v4.3, WS-25, GAP-47).

The plan's equality test, literally: for every time-series kind, every
observation of a series is read by :class:`IncrementalFeature` and the value it
returns is compared with :func:`compute_feature` over a frame holding the
observations up to that one -- the same bits, ``None`` where the batch has no
value, and the same exception with the same message where the batch raises.
The series are built to reach every branch: prices, signed values, zeros of
both signs, constant runs, magnitudes from 1e-30 to 1e30 and near the float
range.

The exact window sum is held to ``sum`` where ``sum`` is *not* the correctly
rounded sum -- windows a seeded search finds, where Neumaier's compensation
misses -- and shown to take its constant-time path on market data.
"""

from __future__ import annotations

import json
import math
import random
from collections.abc import Callable, Sequence
from typing import Any

import pytest

from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.data.exceptions import DataValidationError
from alphalab.factor_library.compute import compute_feature
from alphalab.factor_library.definition import (
    KIND_REQUIREMENTS,
    FeatureDefinition,
    FeatureField,
    FeatureKind,
    FeatureScope,
    MissingPolicy,
)
from alphalab.factor_library.exceptions import FactorComputationError, FactorInputError
from alphalab.factor_library.incremental import (
    INCREMENTAL_STATE_SCHEME,
    IncrementalFeature,
    _ExactWindowSum,
    _WindowSum,
)
from alphalab.factor_library.observations import ObservationFrame, ObservationSeries
from alphalab.factor_library.primitives import compute_time_series

ZONE = "America/New_York"
START = 1_700_000_000.0
#: Seven hours apart, so the calendar kinds cross days and weekends.
STEP = 7 * 3600.0
TIME_SERIES_KINDS = [
    kind for kind in FeatureKind if KIND_REQUIREMENTS[kind].scope is FeatureScope.TIME_SERIES
]
SHAPES = ("prices", "signed", "zeros", "wild", "constant", "huge")

Outcome = tuple[str, ...]


def _definition(
    kind: FeatureKind, window: int, missing: MissingPolicy = MissingPolicy.SKIP
) -> FeatureDefinition:
    requirement = KIND_REQUIREMENTS[kind]
    parameters: dict[str, float] = {}
    if kind is FeatureKind.VOLATILITY_REGIME:
        parameters["long_window"] = float(window + 3)
    if kind is FeatureKind.MOMENTUM:
        parameters["skip_periods"] = 1.0
    if kind is FeatureKind.REALIZED_VOLATILITY:
        parameters["periods_per_year"] = 252.0
    return FeatureDefinition(
        feature_id=kind.name.lower(),
        kind=kind,
        source_field=FeatureField.CLOSE,
        window=window if requirement.needs_window else None,
        parameters=parameters,
        missing=missing,
        scope=requirement.scope,
    )


def _windows(kind: FeatureKind) -> list[int]:
    requirement = KIND_REQUIREMENTS[kind]
    if not requirement.needs_window:
        return [1]
    return sorted({requirement.minimum_window, 3, 6})


def _series(rng: random.Random, shape: str, count: int) -> list[float]:
    if shape == "prices":
        level, prices = 100.0, []
        for _ in range(count):
            level *= math.exp(rng.gauss(0.0003, 0.02))
            prices.append(level)
        return prices
    if shape == "signed":
        return [rng.gauss(0.0, 1.0) for _ in range(count)]
    if shape == "zeros":
        return [rng.choice([0.0, -0.0, 1.0, 2.0, -1.0, 0.5]) for _ in range(count)]
    if shape == "wild":
        return [rng.choice([1.0, -1.0]) * 10 ** rng.uniform(-30.0, 30.0) for _ in range(count)]
    if shape == "constant":
        half = count // 2
        return [5.0] * half + [5.0 + rng.random() for _ in range(count - half)]
    if shape == "huge":
        return [rng.choice([1.0, -1.0]) * 10 ** rng.uniform(150.0, 307.0) for _ in range(count)]
    raise AssertionError(shape)


def _stamps(count: int) -> list[float]:
    return [START + STEP * index for index in range(count)]


def _bits(value: float | None) -> str:
    """A value as its bits: -0.0 is not 0.0 here."""

    return "none" if value is None else value.hex()


def _outcome(work: Callable[..., float | None], *arguments: object) -> Outcome:
    """What ``work(*arguments)`` gives: its value's bits, or its exception and message."""

    try:
        return ("value", _bits(work(*arguments)))
    except (FactorComputationError, FactorInputError, AlphaLabValidationError) as error:
        return ("error", type(error).__name__, str(error))


def _batch_at(
    definition: FeatureDefinition, values: Sequence[float], stamps: Sequence[float]
) -> float | None:
    """compute_feature's value at the last observation of a frame holding these."""

    frame = ObservationFrame(
        FeatureField.CLOSE,
        {"S": ObservationSeries("S", tuple(stamps), tuple(values))},
        ZONE,
    )
    (series,) = compute_feature(definition, frame)
    if series.timestamps and series.timestamps[-1] == stamps[-1]:
        return series.values[-1]
    return None


def _incremental(
    definition: FeatureDefinition, values: Sequence[float], stamps: Sequence[float]
) -> list[Outcome]:
    feature = IncrementalFeature(definition, ZONE)
    return [
        _outcome(feature.update, stamp, value) for stamp, value in zip(stamps, values, strict=True)
    ]


# --------------------------------------------------------------------------- #
# Equality at every instant
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("kind", TIME_SERIES_KINDS, ids=lambda kind: kind.name)
def test_every_update_is_compute_feature_over_the_history_to_it(kind: FeatureKind) -> None:
    rng = random.Random(f"incremental-{kind.name}")
    count = 30
    stamps = _stamps(count)
    compared = raised = 0
    for window in _windows(kind):
        definition = _definition(kind, window)
        for shape in SHAPES:
            values = _series(rng, shape, count)
            got = _incremental(definition, values, stamps)
            for index in range(count):
                want = _outcome(_batch_at, definition, values[: index + 1], stamps[: index + 1])
                assert got[index] == want, (kind.name, window, shape, index)
                compared += 1
                raised += want[0] == "error"
    assert compared == count * len(SHAPES) * len(_windows(kind))
    undefined_somewhere = {
        FeatureKind.RETURN,
        FeatureKind.LOG_RETURN,
        FeatureKind.MOMENTUM,
        FeatureKind.ROLLING_ZSCORE,
        FeatureKind.MEAN_REVERSION,
        FeatureKind.ROLLING_RATIO,
        FeatureKind.REALIZED_VOLATILITY,
        FeatureKind.VOLATILITY_REGIME,
    }
    if kind in undefined_somewhere:
        assert raised > 0, f"{kind.name}: no series reached an undefined value"


@pytest.mark.parametrize("kind", TIME_SERIES_KINDS, ids=lambda kind: kind.name)
@pytest.mark.parametrize("window", [20, 252])
def test_a_long_series_is_the_batch_position_for_position(kind: FeatureKind, window: int) -> None:
    # compute_time_series is trailing -- its value at a position does not
    # change when later observations are added (the look-ahead regression
    # test holds that) -- so one batch over the whole series is the batch
    # over every prefix.
    if not KIND_REQUIREMENTS[kind].needs_window:
        window = 1
    definition = _definition(kind, window)
    rng = random.Random(f"long-{kind.name}-{window}")
    values = _series(rng, "prices", 3_000)
    stamps = _stamps(len(values))
    batch = compute_time_series(definition, values, stamps, ZONE)
    feature = IncrementalFeature(definition, ZONE)
    for index, (stamp, value) in enumerate(zip(stamps, values, strict=True)):
        assert _bits(feature.update(stamp, value)) == _bits(batch[index]), (kind.name, index)
    assert feature.observations == len(values)


def test_the_volatility_regime_raises_the_short_windows_undefined_return_first() -> None:
    # Returns undefined at observations 2 (long window only) and 8 (both
    # windows) by observation 8: the batch computes the short window first, so
    # it names observation 8, not the earlier 2.
    definition = FeatureDefinition(
        "regime",
        FeatureKind.VOLATILITY_REGIME,
        FeatureField.CLOSE,
        window=3,
        parameters={"long_window": 8.0},
    )
    values = [10.0, -1.0, 10.0, 11.0, 12.0, 11.0, 12.0, 0.0, 12.0, 13.0]
    stamps = _stamps(len(values))
    got = _incremental(definition, values, stamps)
    want = [
        _outcome(_batch_at, definition, values[: i + 1], stamps[: i + 1])
        for i in range(len(values))
    ]
    assert got == want
    assert (
        got[8]
        == want[8]
        == (
            "error",
            "FactorComputationError",
            "A simple return is undefined at observation 8: the previous value is 0.0. A series "
            "that reaches zero or below has no return at that point, and reporting one would "
            "invent a number.",
        )
    )


def test_after_a_failure_every_update_raises_it_again() -> None:
    definition = _definition(FeatureKind.RETURN, 2)
    feature = IncrementalFeature(definition, ZONE)
    for stamp, value in zip(_stamps(3), [0.0, 1.0, 2.0], strict=True):
        last = _outcome(feature.update, stamp, value)
    assert last[:2] == ("error", "FactorComputationError")
    for stamp in _stamps(6)[3:]:
        assert _outcome(feature.update, stamp, 5.0) == last
    assert feature.observations == 3


def test_a_variance_out_of_the_float_range_raises_as_the_batch_does() -> None:
    definition = _definition(FeatureKind.ROLLING_STD, 2)
    values = [1e200, -1e200, 1.0]
    stamps = _stamps(len(values))
    got = _incremental(definition, values, stamps)
    assert got[1][:2] == ("error", "AlphaLabValidationError")
    assert got == [
        _outcome(_batch_at, definition, values[: i + 1], stamps[: i + 1])
        for i in range(len(values))
    ]


@pytest.mark.parametrize("kind", [FeatureKind.ROLLING_MIN, FeatureKind.ROLLING_MAX])
def test_the_minimum_and_maximum_are_the_earliest_of_equal_values(kind: FeatureKind) -> None:
    definition = _definition(kind, 3)
    values = [0.0, -0.0, 0.0, -0.0, -0.0, 0.0, 1.0, -0.0, 0.0, -1.0, -0.0, 0.0]
    stamps = _stamps(len(values))
    batch = compute_time_series(definition, values, stamps, ZONE)
    got = _incremental(definition, values, stamps)
    assert got == [("value", _bits(value)) for value in batch]
    assert {outcome[1] for outcome in got} >= {"0x0.0p+0", "-0x0.0p+0"}


# --------------------------------------------------------------------------- #
# The exact window sum
# --------------------------------------------------------------------------- #


def _miss_windows(count: int) -> list[list[float]]:
    """Windows whose ``sum`` is not the correctly rounded sum, found by a seeded search."""

    rng = random.Random(20261205)
    magnitudes = [1e16, 1.0, 1e-16, 3.0, 2.0**53, 2.0**-53, 0.1, 1e8]
    found: list[list[float]] = []
    while len(found) < count:
        window = [
            rng.choice([1.0, -1.0]) * rng.choice(magnitudes) * rng.uniform(0.5, 2.0)
            for _ in range(rng.randint(3, 8))
        ]
        if sum(window) != math.fsum(window):
            found.append(window)
    return found


@pytest.mark.parametrize("kind", [FeatureKind.ROLLING_SUM, FeatureKind.ROLLING_MEAN])
def test_a_window_whose_sum_misses_the_correct_rounding_gets_sums_float(
    kind: FeatureKind,
) -> None:
    for window in _miss_windows(25):
        definition = _definition(kind, len(window))
        stamps = _stamps(len(window))
        feature = IncrementalFeature(definition, ZONE)
        outcomes = [
            feature.update(stamp, value) for stamp, value in zip(stamps, window, strict=True)
        ]
        expected = compute_time_series(definition, window, stamps, ZONE)[-1]
        assert _bits(outcomes[-1]) == _bits(expected)
        if kind is FeatureKind.ROLLING_SUM:
            assert outcomes[-1] == sum(window) != math.fsum(window)


def test_a_sliding_window_through_misses_is_sum_at_every_position() -> None:
    values = [value for window in _miss_windows(40) for value in window]
    for width in (3, 5, 8):
        definition = _definition(FeatureKind.ROLLING_SUM, width)
        stamps = _stamps(len(values))
        batch = compute_time_series(definition, values, stamps, ZONE)
        got = _incremental(definition, values, stamps)
        assert got == [("value", _bits(value)) for value in batch]


def test_market_data_takes_the_constant_time_path() -> None:
    values = _series(random.Random("market"), "prices", 5_000)
    exact = _WindowSum(_definition(FeatureKind.ROLLING_MEAN, 63), 63)
    for index, value in enumerate(values):
        exact.step(index, START + index, value)
    assert exact._sum.fallbacks == 0


def _rounded(window: list[float]) -> tuple[float, int]:
    exact = _ExactWindowSum()
    for value in window:
        exact.add(value)
    return exact.rounded(window), exact.fallbacks


def test_on_one_lattice_the_compensation_is_exact_and_a_tie_rounds_to_even() -> None:
    # Every term a multiple of 2**-1, the errors far below 2**52: sum() is the
    # exact sum 2**53 + 1, a tie, rounded once to the even 2**53.
    window = [2.0**53, 0.5, 0.5]
    assert _rounded(window) == (sum(window), 0) == (2.0**53, 0)


def test_across_magnitudes_the_bound_decides_and_a_clear_sum_is_kept() -> None:
    # 2**-60 puts the terms on a lattice too fine for the first tier; the sum,
    # 2**53 + 2 + 2**-60, is a whole unit from either rounding boundary.
    window = [2.0**53, 2.0, 2.0**-60]
    assert _rounded(window) == (sum(window), 0) == (2.0**53 + 2.0, 0)


def test_a_sum_within_the_bound_of_a_boundary_is_sums_own_and_not_the_correct_rounding() -> None:
    # The exact sum is 2**53 + 1 + 2**-60, just above a tie: correctly rounded
    # it is 2**53 + 2, but the compensation loses the 2**-60 and sum() rounds
    # the tie to 2**53. The window is within the bound of the boundary, so it
    # is summed by sum() -- and only that is equal to the batch.
    window = [2.0**53, 0.5, 0.5, 2.0**-60]
    assert math.fsum(window) == 2.0**53 + 2.0
    assert _rounded(window) == (sum(window), 1) == (2.0**53, 1)


def test_terms_large_enough_to_overflow_a_partial_sum_are_summed_by_sum() -> None:
    window = [1.7e308, 1.7e308, -1.7e308]
    exact = _ExactWindowSum()
    for value in window:
        exact.add(value)
    assert _bits(exact.rounded(window)) == _bits(sum(window))
    assert exact.fallbacks == 1


def test_a_term_leaving_is_subtracted_exactly() -> None:
    exact = _ExactWindowSum()
    for value in [1e-300, 1e300, 3.0]:
        exact.add(value)
    exact.remove_oldest()
    exact.remove_oldest()
    assert exact.rounded([3.0]) == 3.0
    assert exact.fallbacks == 0


# --------------------------------------------------------------------------- #
# What an evaluator refuses
# --------------------------------------------------------------------------- #


def test_a_cross_sectional_definition_is_refused() -> None:
    definition = FeatureDefinition(
        "rank",
        FeatureKind.CROSS_SECTIONAL_RANK,
        FeatureField.CLOSE,
        scope=FeatureScope.CROSS_SECTIONAL,
    )
    with pytest.raises(FactorInputError, match="compute_cross_section"):
        IncrementalFeature(definition, ZONE)


def test_a_calendar_kind_needs_a_zone_it_can_resolve_and_no_other_kind_reads_one() -> None:
    with pytest.raises(DataValidationError):
        IncrementalFeature(_definition(FeatureKind.TIME_OF_DAY, 1), "Mars/Olympus_Mons")
    feature = IncrementalFeature(_definition(FeatureKind.ROLLING_MEAN, 2), "Mars/Olympus_Mons")
    assert feature.update(START, 1.0) is None
    assert feature.update(START + 1, 2.0) == 1.5


@pytest.mark.parametrize(
    ("stamp", "value", "match"),
    [
        (START + 1, math.nan, "finite observations"),
        (START + 1, math.inf, "finite observations"),
        (START, 1.0, "in time order"),
        (START - 1, 1.0, "in time order"),
        (math.nan, 1.0, "in time order"),
    ],
)
def test_an_observation_out_of_order_or_not_finite_is_refused_and_not_read(
    stamp: float, value: float, match: str
) -> None:
    feature = IncrementalFeature(_definition(FeatureKind.ROLLING_SUM, 2), ZONE)
    assert feature.update(START, 1.0) is None
    with pytest.raises(FactorInputError, match=match):
        feature.update(stamp, value)
    assert feature.observations == 1
    assert feature.update(START + 2, 2.0) == 3.0


def test_under_refuse_the_warmup_is_none_and_the_values_are_the_batchs() -> None:
    definition = _definition(FeatureKind.ROLLING_MEAN, 3, MissingPolicy.REFUSE)
    values = [1.0, 2.0, 4.0, 8.0]
    feature = IncrementalFeature(definition, ZONE)
    got = [feature.update(stamp, value) for stamp, value in zip(_stamps(4), values, strict=True)]
    assert got == [None, None, *compute_time_series(definition, values, _stamps(4), ZONE)[2:]]


# --------------------------------------------------------------------------- #
# Capture and restore
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("kind", TIME_SERIES_KINDS, ids=lambda kind: kind.name)
def test_an_evaluator_restored_anywhere_continues_exactly(kind: FeatureKind) -> None:
    rng = random.Random(f"restore-{kind.name}")
    definition = _definition(kind, max(_windows(kind)))
    for shape in ("prices", "zeros"):
        values = _series(rng, shape, 24)
        stamps = _stamps(len(values))
        uninterrupted = _incremental(definition, values, stamps)
        for split in range(len(values) + 1):
            first = IncrementalFeature(definition, ZONE)
            for stamp, value in zip(stamps[:split], values[:split], strict=True):
                _outcome(first.update, stamp, value)
            state = json.loads(json.dumps(first.capture()))
            restored = IncrementalFeature.restore(definition, ZONE, state)
            assert restored.observations == first.observations
            assert restored.capture() == first.capture()
            rest = [
                _outcome(restored.update, stamp, value)
                for stamp, value in zip(stamps[split:], values[split:], strict=True)
            ]
            assert rest == uninterrupted[split:], (kind.name, shape, split)


def test_a_captured_state_says_what_it_holds() -> None:
    definition = _definition(FeatureKind.ROLLING_MEAN, 3)
    feature = IncrementalFeature(definition, ZONE)
    for stamp, value in zip(_stamps(5), [1.0, 2.0, 3.0, 4.0, 5.0], strict=True):
        feature.update(stamp, value)
    assert feature.capture() == {
        "scheme": INCREMENTAL_STATE_SCHEME,
        "feature_version": definition.feature_version,
        "timezone": ZONE,
        "observations": 5,
        "last_timestamp": _stamps(5)[-1],
        "retained": [3.0, 4.0, 5.0],
        "level": None,
        "failure": None,
    }


def _state(**changes: Any) -> dict[str, Any]:
    feature = IncrementalFeature(_definition(FeatureKind.EXPONENTIAL_MEAN, 3), ZONE)
    for stamp, value in zip(_stamps(4), [1.0, 2.0, 3.0, 4.0], strict=True):
        feature.update(stamp, value)
    state = feature.capture()
    state.update(changes)
    return state


@pytest.mark.parametrize(
    ("state", "match"),
    [
        ({"scheme": "alphalab.incremental_feature.v0"}, "its scheme"),
        ({"feature_version": "other@0"}, "captured for 'other@0'"),
        ({"timezone": "UTC"}, "captured in 'UTC'"),
        ({"observations": -1}, "reports -1 observations"),
        ({"observations": True}, "reports True observations"),
        ({"observations": 2}, "retain 2 finite observations after 2"),
        ({"last_timestamp": None}, "last timestamp"),
        ({"last_timestamp": math.inf}, "last timestamp"),
        ({"retained": [1.0]}, "retain 0 finite observations"),
        ({"level": None}, "exponential level"),
        ({"level": math.nan}, "exponential level"),
        ({"failure": {"error": "KeyError", "message": "x"}}, "not one a computation raises"),
        ({"failure": "broken"}, "not one a computation raises"),
        ({"extra": 1}, "must hold exactly"),
    ],
)
def test_a_state_that_does_not_fit_is_refused(state: dict[str, Any], match: str) -> None:
    with pytest.raises(FactorInputError, match=match):
        IncrementalFeature.restore(
            _definition(FeatureKind.EXPONENTIAL_MEAN, 3), ZONE, _state(**state)
        )


def test_a_state_missing_a_field_is_refused() -> None:
    state = _state()
    del state["level"]
    with pytest.raises(FactorInputError, match="must hold exactly"):
        IncrementalFeature.restore(_definition(FeatureKind.EXPONENTIAL_MEAN, 3), ZONE, state)


def test_a_retained_window_must_be_finite_floats() -> None:
    definition = _definition(FeatureKind.ROLLING_SUM, 2)
    feature = IncrementalFeature(definition, ZONE)
    for stamp, value in zip(_stamps(3), [1.0, 2.0, 3.0], strict=True):
        feature.update(stamp, value)
    for retained in ([2.0, math.inf], [2.0, 3], [2.0]):
        state = {**feature.capture(), "retained": retained}
        with pytest.raises(FactorInputError, match="retain 2 finite observations"):
            IncrementalFeature.restore(definition, ZONE, state)
