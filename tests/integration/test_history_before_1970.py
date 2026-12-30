"""A history that begins before 1970 is history (V45-F24).

Unix time is below zero there, and every check that an instant was above it refused the data,
the order, the fill or the replay. Real sessions of 1929 and of the days around the epoch trade
through every driver, with their venue's calendar and its settlement.

The Dow Jones Industrial Average fell 38.33 points to close at 260.64 on 28 October 1929, and
30.57 to 230.07 on the 29th, and closed at 258.47 on the 30th ("Wall Street crash of 1929",
Wikipedia, read on 30 December 2026; the Federal Reserve's own history gives the two falls as
nearly 13 and nearly 12 percent). The 25th's 298.97 is the 28th's close with its fall put back.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any

import pytest

from alphalab.analytics.exceptions import AnalyticsValidationError
from alphalab.backtesting import BacktestEngine
from alphalab.conventions.settlement import SettlementBasis, SettlementRule
from alphalab.core.enums import AssetType
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.execution.exceptions import ExecutionValidationError
from alphalab.execution.validation import validate_execution_parameters
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.exceptions import MarketValidationError
from alphalab.market.timestamp import is_valid_timestamp
from alphalab.market.validation import validate_bar
from alphalab.runtime import VenueCalendars
from alphalab.runtime.run import RunConfig, RunState
from alphalab.scheduler.exceptions import SchedulerValidationError
from alphalab.scheduler.schedule import ScheduleType
from alphalab.scheduler.timer import Timer
from alphalab.scheduler.validation import validate_timer
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, family, through_every_driver

D = Decimal


def _close(day: date) -> float:
    """Eight in the evening in Greenwich: an instant after New York's close, winter or summer."""

    return datetime.combine(day, time(21), tzinfo=UTC).timestamp()


class _Buys(BaseStrategy):
    """Buys ten at the first close and sells them at the ``n``-th."""

    def __init__(self, asset_id: str, sold: int) -> None:
        self._asset, self._sold, self._seen = asset_id, sold, 0

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        self._seen += 1
        sign = {1: 1, self._sold: -1}.get(self._seen)
        if sign is None:
            return ()
        return (Intent(SID, self._asset, D(10 * sign), timestamp=event.timestamp),)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return self._seen

    def restore_state(self, payload: Any, version: int) -> None:
        self._seen = payload


def _run(
    record: InstrumentRecord,
    sessions: Sequence[tuple[date, str]],
    sold: int,
    *,
    calendars: VenueCalendars | None = None,
) -> RunState:
    data = []
    for day, price in sessions:
        p = D(price)
        volume = D(100_000)
        data.append(Bar(record.asset_id, _close(day), p, p, p, p, volume, None, None, TimeFrame.D1))
    start = data[0].timestamp - 86_400

    def before_it(config: RunConfig) -> RunConfig:
        account = replace(config.pipeline.account, created_at=start)
        pipeline = replace(config.pipeline, account=account)
        if calendars is not None:
            pipeline = replace(pipeline, calendars=calendars)
        return replace(config, start_timestamp=start, pipeline=pipeline)

    return through_every_driver(
        family([record], data, lambda: _Buys(record.asset_id, sold), configure=before_it)
    )


CRASH = [
    (date(1929, 10, 25), "298.97"), (date(1929, 10, 28), "260.64"),
    (date(1929, 10, 29), "230.07"), (date(1929, 10, 30), "258.47"),
]  # fmt: skip


def test_october_1929_trades_as_any_month_does() -> None:
    """Ten bought at the 28th's 260.64 and sold at the 30th's 258.47: 21.70 lost."""

    record = InstrumentRecord("DJIA-UNIT", AssetType.EQUITY, "XNYS", "USD")
    run = _run(record, CRASH, 3)
    fills = run.pipeline.fills
    assert [fill.price for fill in fills] == [D("260.64"), D("258.47")]
    assert [fill.filled_at for fill in fills] == [_close(CRASH[1][0]), _close(CRASH[3][0])]
    assert run.pipeline.portfolio.cash.balance("USD") == D("999978.30")


NEW_YORK = MarketCalendar(
    "NEW-YORK-1969",
    "America/New_York",
    dict.fromkeys(range(5), (SessionWindow(time(10), time(15, 30)),)),
    frozenset({date(1969, 12, 25), date(1970, 1, 1)}),
)


def test_a_run_across_the_epoch_settles_by_its_venues_calendar() -> None:
    """Bought on 30 December 1969, and settled five sessions later, over New Year's Day."""

    rule = SettlementRule(SettlementBasis.TRADING_DAYS, 5)
    record = InstrumentRecord("ACROSS", AssetType.EQUITY, "XNYS", "USD", settlement=rule)
    days = [
        date(1969, 12, 29), date(1969, 12, 30), date(1969, 12, 31),
        date(1970, 1, 2), date(1970, 1, 5), date(1970, 1, 6), date(1970, 1, 7), date(1970, 1, 8),
    ]  # fmt: skip
    prices = ["100", "101", "102", "103", "104", "105", "106", "107"]
    calendars = VenueCalendars({"XNYS": NEW_YORK})
    run = _run(record, list(zip(days, prices, strict=True)), 4, calendars=calendars)
    bought, sold = run.pipeline.fills
    assert (bought.price, sold.price) == (D(101), D(104))
    assert bought.filled_at < 0 < sold.filled_at
    # Ten in the morning in New York of the 7th, five sessions after 30 December, and of the
    # 12th, five after the 5th.
    entries = [(entry.cash, entry.settles_at) for entry in run.pipeline.portfolio.unsettled]
    settled, pending = (datetime(1970, 1, day, 15, tzinfo=UTC).timestamp() for day in (7, 12))
    assert entries == [(D("-1010.00"), settled), (D("1040.00"), pending)]


def test_a_run_that_says_it_starts_after_its_data_is_told_so() -> None:
    record = InstrumentRecord("DJIA-UNIT", AssetType.EQUITY, "XNYS", "USD")
    p = D("298.97")
    data = [
        Bar(record.asset_id, _close(day), p, p, p, p, D(1), None, None, TimeFrame.D1)
        for day, _ in CRASH
    ]
    inputs = family([record], data, lambda: _Buys(record.asset_id, 3))
    with pytest.raises(AnalyticsValidationError, match=r"RunConfig\.start_timestamp"):
        BacktestEngine.run(inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts)


def test_an_instant_is_any_finite_one_but_the_one_nobody_set() -> None:
    assert is_valid_timestamp(-1_268_193_600.0)
    assert is_valid_timestamp(1.5)
    assert not any(map(is_valid_timestamp, (0.0, float("nan"), float("inf"), float("-inf"))))
    unset = Bar("A", 0.0, D(1), D(1), D(1), D(1), D(1), None, None, TimeFrame.D1)
    with pytest.raises(MarketValidationError, match="Invalid timestamp for bar"):
        validate_bar(unset)
    validate_execution_parameters(D(1), D(1), D(0), -1.0)
    with pytest.raises(ExecutionValidationError, match="finite instant"):
        validate_execution_parameters(D(1), D(1), D(0), float("nan"))
    early = Timer("t", -5.0, ScheduleType.ONE_SHOT)
    validate_timer(early, -10.0)
    with pytest.raises(SchedulerValidationError, match="finite instant"):
        validate_timer(replace(early, target_timestamp=float("nan")), -10.0)
