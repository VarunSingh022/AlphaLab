"""A capture's writing and its series made cheaper, every output the same (v4.3, WS-15, TD-143).

M11 made the spine faster; a capture's own cost stayed where it was, so its
share of a run -- PC-07 holds series and trace together to 15 percent -- rose
with every speed-up, and a hosted Linux runner read 16.2 percent under CPython
3.12 at 0299dd9. TD-143 makes the capture's own work cheaper, output for output:

* an exact float decides it is finite by one subtraction;
* a mapping's text key, a one-field record's field, a log of one entry and a
  step that adds only an equity point are written without the generic calls;
* a period whose equity did not move returns +0.0 without the arithmetic;
* the series' id is written once: the record checks the very tuples ``finish``
  just identified;
* the step loop tells the observer of a slice close only when one ran.

Each is held here to what it replaced. The writer as a whole is held to
``serialize`` by test_capture_writer, and the chain to the one computed step by
step.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from itertools import pairwise
from typing import Any

import pytest

import alphalab.backtesting.capture as capture
from alphalab.analytics.engine import PortfolioSnapshot
from alphalab.backtesting import MarketDataset
from alphalab.backtesting.capture import (
    EVERY_INSTANT,
    CaptureError,
    CaptureRecord,
    CaptureSpec,
    CashFlows,
    Costs,
    Insolvency,
    ReturnExtractor,
    canonical_captured_series_key,
    run_captured,
)
from alphalab.persistence.exceptions import SerializationError
from alphalab.persistence.serializer import serialize
from alphalab.portfolio.fx import FxRates
from alphalab.runtime.run import RunConfig, RunEngine, RunState
from alphalab.strategy.state import RuntimeState as StrategyRuntimeState
from tests.integration.harness import context_factory, scripted_run
from tests.integration.test_package_intents import QUOTED, Pair, _config, _data
from tests.integration.test_package_intents import _strategies as _pair_strategies

STRATEGY_ID = "4b8e2f71-0c3d-4a5e-9f16-7d2c8b1e5a90"
ASSET_ID = "e1a7c3d5-9b2f-4e8a-8c61-3f0d5b7a9e24"
NET = ReturnExtractor(EVERY_INSTANT, Costs.NET, CashFlows.INCLUDED, "USD", Insolvency.REFUSE)
EXCLUDED = ReturnExtractor(EVERY_INSTANT, Costs.NET, CashFlows.EXCLUDED, "USD", Insolvency.REFUSE)

FLOATS = [
    0.0,
    -0.0,
    5e-324,
    -5e-324,
    1e300,
    -1e300,
    1.7976931348623157e308,
    1.5,
    -2.25,
    1e-7,
    -1.0000008e-07,
    123456789.125,
]


@pytest.mark.parametrize("value", FLOATS)
def test_an_exact_float_is_written_as_json_writes_it(value: float) -> None:
    assert capture._exact_float(value) == capture._float(value) == json.dumps(value)


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_a_float_json_cannot_hold_is_refused_as_it_was(value: float) -> None:
    with pytest.raises(ValueError) as fast:
        capture._exact_float(value)
    with pytest.raises(ValueError) as general:
        capture._float(value)
    assert str(fast.value) == str(general.value)


def test_only_the_exact_float_takes_the_subtraction() -> None:
    class Measured(float):
        pass

    assert capture._WRITERS[float] is capture._exact_float
    assert capture._writer(Measured) is capture._float


def _reference(*logs: list[Any]) -> str:
    return serialize([[[type(entry).__name__, entry] for entry in log] for log in logs])


def test_a_step_that_adds_only_equity_points_is_written_as_serialize_writes_it() -> None:
    point = PortfolioSnapshot(
        timestamp=7.0,
        total_equity=Decimal("10000000.00"),
        cash=Decimal("9999893.995"),
        long_exposure=Decimal("106.005"),
        short_exposure=Decimal("0"),
    )
    later = PortfolioSnapshot(
        timestamp=7.5,
        total_equity=Decimal("9999999.5"),
        cash=Decimal("-0"),
        long_exposure=Decimal("1E+3"),
        short_exposure=Decimal("-0.000001"),
    )
    for points in ([point], [point, later], [later, point, later], []):
        assert capture._payload((), (), (), points) == _reference([], [], [], points)


class Key(str):
    pass


@pytest.mark.parametrize(
    "mapping",
    [
        {"b": Decimal("1.50"), "a": None, "c": [1.5, "text"]},
        {"reference_price": Decimal("106.005")},
        {Key("k"): 1, Key("j"): -0.0},
        {2: "two", 1: "one"},
        {0.5: True, -1.0: False},
        {True: "t", False: "f"},
        {"nested": {"z": {"y": [None, 3]}}},
    ],
)
def test_a_mapping_is_written_as_serialize_writes_it_whatever_its_keys(
    mapping: dict[Any, Any],
) -> None:
    assert capture._object(mapping) == serialize(mapping)


@dataclass(frozen=True)
class One:
    value: Any


@pytest.mark.parametrize(
    "value",
    ["text", 'quote " and \\', Decimal("-1.50"), None, 2.5, -0.0, 7, True, One("inner"), [1, "a"]],
)
def test_a_one_field_record_is_written_as_serialize_writes_it(value: Any) -> None:
    record = One(value)
    assert capture._WRITERS[One](record) == serialize(record)


def test_a_log_of_one_entry_is_written_as_a_log_of_many_is() -> None:
    entries = [One("a"), One(Decimal("1")), One(None)]
    for log in ([entries[0]], entries, entries[1:]):
        assert capture._entries(log) == serialize([[type(e).__name__, e] for e in log])


def _flat_run() -> tuple[RunConfig, MarketDataset, StrategyRuntimeState]:
    """A run whose equity stands still for most periods and moves for some."""

    mids = (
        [Decimal("100")] * 5
        + [Decimal("101")] * 3
        + [Decimal("100.5")] * 4
        + [Decimal("99.75")] * 3
    )
    plan = {4.0: Decimal(2), 9.0: Decimal(-3), 14.0: Decimal(1)}
    return scripted_run(plan, mids, STRATEGY_ID, ASSET_ID)


def test_a_period_whose_equity_did_not_move_returns_positive_zero() -> None:
    config, dataset, strategies = _flat_run()
    captured = run_captured(
        config, dataset, strategies, context_factory, capture=CaptureSpec(NET, False)
    )
    last: dict[float, Decimal] = {}
    for snapshot in captured.result.state.portfolio_snapshots:
        last[snapshot.timestamp] = snapshot.total_equity
    equities = list(last.values())
    arithmetic = capture._ACCOUNTING
    expected = [
        float(arithmetic.divide(arithmetic.subtract(now, before), before))
        for before, now in pairwise(equities)
    ]
    returns = captured.record.returns
    # repr tells +0.0 from -0.0, which == does not.
    assert [repr(value) for value in returns] == [repr(value) for value in expected]
    assert 0.0 in returns and any(value != 0.0 for value in returns), "both kinds of period"
    assert all(math.copysign(1.0, value) == 1.0 for value in returns if value == 0.0)


def test_the_series_context_rounds_half_even_which_the_zero_return_relies_on() -> None:
    # E - E is -0 only under ROUND_FLOOR; a change of rounding must revisit TD-143.
    assert capture._ACCOUNTING.rounding == ROUND_HALF_EVEN


def test_unmoved_equity_with_a_flow_between_is_not_a_zero_return() -> None:
    series = capture._Series(EXCLUDED)
    series.bind(None)
    rates = FxRates()
    series.point((1.0, Decimal("1000.00"), {}, rates))
    series.point((2.0, Decimal("1000.00"), {"USD": Decimal("100.00")}, rates))
    series.end()
    assert series.returns == [-0.1]


def test_unmoved_equity_that_is_not_a_finite_decimal_takes_the_arithmetic() -> None:
    rates = FxRates()
    whole = capture._Series(NET)
    whole.bind(None)
    five: Any = 5  # an int, which the series' arithmetic accepts
    whole.point((1.0, five, {}, rates))
    whole.point((2.0, five, {}, rates))
    whole.end()
    assert whole.returns == [0.0]
    infinite = capture._Series(NET)
    infinite.bind(None)
    infinite.point((1.0, Decimal("Infinity"), {}, rates))
    infinite.point((2.0, Decimal("Infinity"), {}, rates))
    with pytest.raises(InvalidOperation):
        infinite.end()


def _record(instants: tuple[float, ...], returns: tuple[float, ...], series_id: str) -> Any:
    return CaptureRecord(
        extractor_id=NET.extractor_id,
        instants=instants,
        returns=returns,
        series_id=series_id,
        insolvent_at=None,
        steps=len(instants),
        configuration_id=None,
        trace_id=None,
        traced=None,
    )


def test_a_record_checks_its_series_id_against_its_own_series_whatever_was_identified() -> None:
    # Built at run time: equal tuple displays in one function can be one constant.
    instants, returns = tuple(map(float, (1, 2, 3))), tuple(map(float, ("0.5", "-0.25")))
    other_instants = tuple(map(float, (1, 2, 3)))
    other_returns = tuple(map(float, ("0.5", "-0.25")))
    true_id = capture._sha256(canonical_captured_series_key(instants, returns, None))
    fake = "0" * 64
    for held in (
        (other_instants, returns, None, fake),
        (instants, other_returns, None, fake),
        (instants, returns, 3.0, fake),
    ):
        capture._IDENTIFIED[0] = held
        try:
            with pytest.raises(CaptureError, match="series_id is not this series"):
                _record(instants, returns, fake)
        finally:
            capture._IDENTIFIED[0] = None
    capture._IDENTIFIED[0] = (instants, returns, None, true_id)
    try:
        assert _record(instants, returns, true_id).series_id == true_id
    finally:
        capture._IDENTIFIED[0] = None
    assert _record(other_instants, other_returns, true_id).series_id == true_id


def test_a_capture_leaves_no_series_identified() -> None:
    config, dataset, strategies = _flat_run()
    captured = run_captured(
        config, dataset, strategies, context_factory, capture=CaptureSpec(NET, True)
    )
    record = captured.record
    assert capture._IDENTIFIED[0] is None
    assert record.series_id == capture._sha256(
        canonical_captured_series_key(record.instants, record.returns, record.insolvent_at)
    )


def test_the_loop_tells_the_observer_of_no_state_it_was_last_told_of(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    told: list[bool] = []
    last: RunState | None = None
    real = capture._Capture.seen

    def seen(self: capture._Capture, state: RunState, rates: FxRates) -> None:
        # Kept here: the capture reads what it is told in batches (FUT-054).
        nonlocal last
        told.append(state is last)
        last = state
        real(self, state, rates)

    monkeypatch.setattr(capture._Capture, "seen", seen)
    config, dataset, strategies = _flat_run()
    run_captured(config, dataset, strategies, context_factory, capture=CaptureSpec(NET, True))
    # Every record was told of once, after it ran; before TD-143 each was also
    # told, before it ran, of the state it had last been told of. The end of
    # the data closes its last slice whether or not anything is left open, and
    # may hand the observer the state it holds: once a run, never once a record.
    assert len(told) > len(dataset.records)
    assert sum(told) <= 1


@dataclass(frozen=True)
class Measures:
    amount: Decimal
    at: float
    count: int


def test_a_record_of_numbers_is_written_by_one_template_as_serialize_writes_it() -> None:
    """By one function that writes the Decimals and floats in place, since v4.4 (FUT-054)."""

    assert capture._declared(Measures) == {"amount": [Decimal], "at": [float], "count": []}
    assert capture._declared(One) == {"value": []}
    numbers: Any = [
        Measures(Decimal("-1.50"), 2.5, 7),
        Measures(Decimal("NaN"), -0.0, -(10**30)),
        Measures(Decimal("1E+3"), 5e-324, 0),
    ]
    # A value not of its declared exact type is written by its own type's writer.
    five: Any = 5
    two: Any = 2.0
    numbers += [
        Measures(five, 2.5, 7),
        Measures(Decimal(1), 3, True),
        Measures(Decimal(1), 1.5, two),
    ]
    for record in numbers:
        assert capture._WRITERS[Measures](record) == serialize(record)


@pytest.mark.parametrize("bad", [math.inf, -math.inf, math.nan])
def test_an_equity_point_at_a_float_json_cannot_hold_fails_as_serialize_fails(bad: float) -> None:
    point = PortfolioSnapshot(
        timestamp=bad,
        total_equity=Decimal("1"),
        cash=Decimal("1"),
        long_exposure=Decimal("0"),
        short_exposure=Decimal("0"),
    )
    with pytest.raises(SerializationError) as written:
        capture._payload((), (), (), [point])
    with pytest.raises(SerializationError) as serialized:
        _reference([], [], [], [point])
    assert str(written.value) == str(serialized.value)


GROSS = ReturnExtractor(EVERY_INSTANT, Costs.GROSS, CashFlows.INCLUDED, "USD", Insolvency.REFUSE)


def test_a_gross_capture_of_a_package_filled_at_its_close_is_the_net_one() -> None:
    """A package fills at its instant's close (ADR-0062); commission-free, GROSS is NET."""

    config, dataset, strategies = _config(), _data(QUOTED), _pair_strategies(Pair())
    gross = run_captured(
        config, dataset, strategies, context_factory, capture=CaptureSpec(GROSS, False)
    )
    net = run_captured(
        config, dataset, strategies, context_factory, capture=CaptureSpec(NET, False)
    )
    assert [fill.filled_at for fill in net.result.fills] == [1.0, 1.0]
    assert gross.record.returns == net.record.returns
    assert gross.record.instants == net.record.instants


def test_every_state_a_slice_close_leaves_is_told_to_the_observer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The loop's contract (ADR-0055): the observer is told after every operation.

    A close books no equity point today, so a capture would read the same if it
    were not told; the contract is what keeps that true when one does.
    """

    told: list[RunState] = []
    real_seen = capture._Capture.seen

    def seen(self: capture._Capture, state: RunState, rates: FxRates) -> None:
        told.append(state)
        real_seen(self, state, rates)

    closed: list[RunState] = []
    real_close = RunEngine.close_slice

    def close_slice(state: RunState, *args: Any, **kwargs: Any) -> RunState:
        after = real_close(state, *args, **kwargs)
        if after is not state:
            closed.append(after)
        return after

    monkeypatch.setattr(capture._Capture, "seen", seen)
    monkeypatch.setattr(RunEngine, "close_slice", staticmethod(close_slice))
    config, dataset, strategies = _config(), _data(QUOTED), _pair_strategies(Pair())
    run_captured(config, dataset, strategies, context_factory, capture=CaptureSpec(NET, False))
    assert closed, "the package's instant closes, and fills it"
    assert all(any(state is after for state in told) for after in closed)
