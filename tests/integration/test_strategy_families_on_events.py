"""A strategy of each event-driven family that no other test trades (v4.4, W34).

``docs/audit/STRATEGY_FAMILY_COVERAGE.md`` lists the families and what holds each. These
two trade what was published: an earnings surprise held for its drift, and a crop's
health read from orbit. Each trades through every driver, and each of its positions is
worked out here from what had been published by then.
"""

from __future__ import annotations

import random
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

import pytest

from alphalab.alt_data import (
    ExternalObservation,
    InformationEvent,
    ObservationSource,
    build_observation_set,
    delivery_schedule,
    surprise,
)
from alphalab.backtesting import RunSchedule
from alphalab.common.point_in_time import AvailabilityBasis, PointInTimeStamp, VisibilityRule
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.lot import LotSpecification
from alphalab.core.enums import AssetType
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.bar import TimeFrame
from alphalab.strategy import ObservationReceived
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind, SliceClosed
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import (
    CAPITAL,
    DAY,
    SID,
    T0,
    bars,
    equity_of,
    family,
    held_after,
    through_every_driver,
)
from tests.integration.harness import equity

D = Decimal
HOUR = 3_600.0
SOURCE = ObservationSource("synthetic", None, None, None)


def _published(observed_at: float, available_at: float) -> PointInTimeStamp:
    return PointInTimeStamp(observed_at, available_at, AvailabilityBasis.DECLARED)


# --------------------------------------------------------------------------- #
# Post-earnings drift
# --------------------------------------------------------------------------- #

NAMES = {symbol: equity(symbol) for symbol in ("ERN1", "ERN2", "ERN3")}
#: Name, day it reported (after the close), what it earned a share, and what was expected.
REPORTS = (
    ("ERN1", 5, "1.20", "1.00"),
    ("ERN2", 9, "0.70", "0.90"),
    ("ERN3", 12, "2.02", "2.00"),
    ("ERN2", 30, "1.10", "0.80"),
    ("ERN1", 33, "0.95", "1.10"),
    ("ERN3", 40, "2.40", "2.10"),
)
HELD_FOR = 10


class _EarningsDrift(BaseStrategy):
    """Holds a name the way it surprised by more than a twentieth, for ten closes."""

    def __init__(self) -> None:
        self._left: dict[str, int] = {}

    def on_observation(
        self, context: StrategyContext, event: ObservationReceived
    ) -> Iterable[Intent]:
        record = event.record
        assert isinstance(record, InformationEvent)
        gap = surprise(record, "eps", "consensus") / record.measurement("consensus")
        if abs(gap) <= D("0.05"):
            return ()
        self._left[record.subject] = HELD_FOR
        side = D("0.2") if gap > 0 else D("-0.2")
        return (self._hold(record.subject, side, event.timestamp),)

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        done = [name for name, left in self._left.items() if left == 1]
        self._left = {name: left - 1 for name, left in self._left.items() if left > 1}
        return tuple(self._hold(name, D(0), event.timestamp) for name in done)

    def _hold(self, name: str, weight: Decimal, at: float) -> Intent:
        asset = NAMES[name].asset_id
        return Intent(SID, asset, weight, timestamp=at, kind=IntentKind.TARGET_WEIGHT)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return dict(self._left)

    def restore_state(self, payload: Any, version: int) -> None:
        self._left = dict(payload)


def test_a_surprise_is_held_for_its_drift_from_the_first_open_after_it() -> None:
    draws, days = random.Random(17), 60
    opens: dict[str, list[float]] = {}
    closes: dict[str, list[float]] = {}
    for name in NAMES:
        last, opens[name], closes[name] = 50.0, [], []
        for _ in range(days):
            opens[name].append(round(last * (1.0 + 0.004 * draws.gauss(0.0, 1.0)), 2))
            last = round(opens[name][-1] * (1.0 + 0.008 * draws.gauss(0.0, 1.0)), 2)
            closes[name].append(last)
    # A session of four hours that ends at 21:00; a report an hour after it.
    data = [
        bar
        for name, record in NAMES.items()
        for bar in bars(record.asset_id, closes[name], opens=opens[name], timeframe=TimeFrame.H4)
    ]
    events = [
        InformationEvent(
            "earnings",
            name,
            _published(T0 + (day - 1) * DAY, T0 + day * DAY + HOUR),
            SOURCE,
            {"eps": D(eps), "consensus": D(expected)},
            {},
            1,
        )
        for name, day, eps, expected in REPORTS
    ]
    schedule = RunSchedule.of(
        observations=delivery_schedule(
            build_observation_set("reports", events, SOURCE), VisibilityRule.PUBLICATION
        )
    )
    run = through_every_driver(
        family(
            NAMES.values(),
            data,
            _EarningsDrift,
            subscriptions=("observations", "slices"),
            schedule=schedule,
        )
    )

    # Bought or sold at the open after the report, and out at the open ten closes later.
    instants = [T0 + day * DAY for day in range(days)]
    earned = 0.0
    for name, record in NAMES.items():
        expected_held = [0.0] * days
        for subject, day, eps, consensus in REPORTS:
            gap = float(eps) / float(consensus) - 1.0
            if subject != name or abs(gap) < 0.05:
                continue
            size = (0.2 if gap > 0 else -0.2) * CAPITAL / closes[name][day]
            for held_day in range(day + 1, day + 1 + HELD_FOR):
                expected_held[held_day] = size
            earned += size * (opens[name][day + 1 + HELD_FOR] - opens[name][day + 1])
        held = [float(q) for q in held_after(run, record.asset_id, instants)]
        assert held == pytest.approx(expected_held, abs=1e-6)
    traded = {fill.asset_id for fill in run.pipeline.fills if fill.filled_at < T0 + 25 * DAY}
    assert NAMES["ERN3"].asset_id not in traded, "a surprise of one percent is not traded"
    worth = equity_of(run, {record.asset_id: closes[name][-1] for name, record in NAMES.items()})
    assert worth - CAPITAL == pytest.approx(earned, abs=0.05)


# --------------------------------------------------------------------------- #
# A physical measurement: crop health read from orbit
# --------------------------------------------------------------------------- #

CORN = InstrumentRecord(
    "ZCZ4",
    AssetType.FUTURE,
    "XCBT",
    "USD",
    economics=InstrumentEconomics(
        D(50), SettlementModel.FUTURES_VARIATION, lot=LotSpecification(D(1), D(1))
    ),
)
#: Day flown over, day released, and the index read; the fourth week was flown under cloud,
#: and the sixth's reading was reprocessed eleven days after it was first released.
PASSES = (
    (0, 3, "0.700"),
    (7, 10, "0.702"),
    (14, 17, "0.698"),
    (28, 31, "0.700"),
    (35, 38, "0.640"),
    (42, 45, "0.655"),
    (35, 49, "0.701"),
    (49, 52, "0.720"),
    (56, 59, "0.735"),
)


class _CropHealth(BaseStrategy):
    """Buys corn when the newest pass reads three percent under the three before it, and back."""

    def __init__(self) -> None:
        self._read: dict[float, Decimal] = {}

    def on_observation(
        self, context: StrategyContext, event: ObservationReceived
    ) -> Iterable[Intent]:
        record = event.record
        assert isinstance(record, ExternalObservation)
        self._read[record.stamp.observed_at] = record.value
        if len(self._read) < 4:
            return ()
        *before, latest = (self._read[flown] for flown in sorted(self._read)[-4:])
        usual = sum(before, D(0)) / 3
        side = 0
        if latest < usual * D("0.97"):
            side = 10
        elif latest > usual * D("1.03"):
            side = -10
        kind = IntentKind.TARGET_QUANTITY
        return (Intent(SID, CORN.asset_id, D(side), timestamp=event.timestamp, kind=kind),)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return [[flown, str(value)] for flown, value in self._read.items()]

    def restore_state(self, payload: Any, version: int) -> None:
        self._read = {flown: D(value) for flown, value in payload}


def test_a_reading_from_orbit_is_traded_when_it_is_released_and_never_when_it_was_taken() -> None:
    draws, days = random.Random(18), 70
    last, opens, closes = 450.0, [], []
    for _ in range(days):
        opens.append(round(last * (1.0 + 0.003 * draws.gauss(0.0, 1.0)) * 4) / 4)
        last = round(opens[-1] * (1.0 + 0.01 * draws.gauss(0.0, 1.0)) * 4) / 4
        closes.append(last)
    data = bars(CORN.asset_id, closes, opens=opens, timeframe=TimeFrame.H4)
    flown: dict[int, int] = {}
    records = []
    for taken, released, value in PASSES:
        flown[taken] = flown.get(taken, 0) + 1
        records.append(
            ExternalObservation(
                "satellite",
                "IOWA-CORN",
                "crop_health_index",
                D(value),
                "index",
                _published(T0 + taken * DAY - 6 * HOUR, T0 + released * DAY + HOUR),
                SOURCE,
                None,
                flown[taken],
            )
        )
    schedule = RunSchedule.of(
        observations=delivery_schedule(
            build_observation_set("passes", records, SOURCE), VisibilityRule.PUBLICATION
        )
    )
    run = through_every_driver(
        family([CORN], data, _CropHealth, subscriptions=("observations",), schedule=schedule)
    )

    # What was out by each evening, and what it said to hold at the next open.
    def wanted(evening: int) -> int:
        out: dict[int, float] = {}
        for taken, released, value in PASSES:
            if released <= evening:
                out[taken] = float(value)
        if len(out) < 4:
            return 0
        newest = sorted(out)[-4:]
        usual = sum(out[taken] for taken in newest[:3]) / 3.0
        return 10 if out[newest[3]] < 0.97 * usual else -10 if out[newest[3]] > 1.03 * usual else 0

    expected = [0, *(wanted(day) for day in range(days - 1))]
    instants = [T0 + day * DAY for day in range(days)]
    assert held_after(run, CORN.asset_id, instants) == expected
    # The late reprocessing of the fifth pass changed what the seventh was measured against.
    assert expected[39] == 10 and set(expected) == {-10, 0, 10}
    moves = [closes[0] - opens[0], *(closes[d] - closes[d - 1] for d in range(1, days))]
    gained = sum(
        50 * (held * move + (held - before) * (closes[day - 1] - opens[day]))
        for day, (before, held, move) in enumerate(
            zip([0, *expected[:-1]], expected, moves, strict=True)
        )
        if day
    )
    assert equity_of(run, {}) - CAPITAL == pytest.approx(gained, abs=0.01)
