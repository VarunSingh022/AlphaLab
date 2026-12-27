"""A captured series read at each close of a declared calendar (v4.4, ADR-0055, W34).

``FixedInterval`` reads a series every so many seconds. A daily return is not that: a
market is shut at weekends and on holidays, closes early on a half day, and moves against
UTC twice a year. ``CalendarSessions`` reads at the sessions' own closes. Held here:

* the instants are the calendar's closes, worked out from the civil dates;
* each return is between two of them, by the equity points at or before each: a weekend
  adds none, and the grid of every day adds a zero for each;
* an overnight session closes the day after it opened, and a lunch break is not a close;
* a series paused anywhere, written down and taken up is the series that never paused;
* its identity covers the sessions, not the calendar's name;
* a run beyond what a calendar states is refused.
"""

from __future__ import annotations

import random
import statistics
from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from alphalab.backtesting import (
    CalendarSessions,
    CapturedReplay,
    CaptureError,
    CaptureSpec,
    CashFlows,
    Costs,
    FixedInterval,
    Insolvency,
    PausedReplay,
    ReturnExtractor,
    resume_captured_replay,
    run_captured,
    run_captured_replay,
)
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.persistence import deserialize, serialize
from alphalab.runtime.run import RunConfig
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind, SliceClosed
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, bars, family
from tests.integration.harness import equity
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
NEW_YORK = ZoneInfo("America/New_York")
SHARE = equity("SESS")
DAY = (SessionWindow(time(9, 30), time(16, 0)),)
HALF = (SessionWindow(time(9, 30), time(13, 0)),)
#: Twenty weeks of 2024 from Monday 26 February, over both kinds of day a week misses and
#: the clocks' change of 10 March; the day after a holiday closed early to have one.
FIRST, DAYS = date(2024, 2, 26), 140
HOLIDAYS = frozenset({date(2024, 3, 29), date(2024, 5, 27), date(2024, 6, 19), date(2024, 7, 4)})
EARLY = {date(2024, 7, 3): HALF}
XNYS = MarketCalendar("XNYS", "America/New_York", dict.fromkeys(range(5), DAY), HOLIDAYS, EARLY)


def _instant(day: date, clock: time) -> float:
    return datetime.combine(day, clock, tzinfo=NEW_YORK).timestamp()


#: Every trading day and its close, from the civil dates alone.
CLOSES = [
    (day, _instant(day, time(13, 0) if day in EARLY else time(16, 0)))
    for day in (FIRST + timedelta(days=n) for n in range(DAYS))
    if day.weekday() < 5 and day not in HOLIDAYS
]


class Holds(BaseStrategy):
    """Holds nine tenths of its capital."""

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        kind = IntentKind.TARGET_WEIGHT
        return (Intent(SID, SHARE.asset_id, D("0.9"), timestamp=event.timestamp, kind=kind),)


def _inputs(at: Iterable[float], start: float) -> Inputs:
    """A run over one share's bars at ``at``, beginning at ``start``."""

    draws, stamps = random.Random(55), list(at)
    prices, price = [], 100.0
    for _ in stamps:
        price *= 1.0 + 0.012 * draws.gauss(0.0, 1.0)
        prices.append(price)
    data = [
        replace(bar, timestamp=stamp)
        for bar, stamp in zip(bars(SHARE.asset_id, prices), stamps, strict=True)
    ]

    def begun(config: RunConfig) -> RunConfig:
        return replace(config, start_timestamp=start)

    return family([SHARE], data, Holds, configure=begun)


INPUTS = _inputs((close for _, close in CLOSES), _instant(FIRST, time(9, 30)))


def _spec(grid: Any, **changes: Any) -> CaptureSpec:
    stated: dict[str, Any] = {
        "costs": Costs.NET,
        "cash_flows": CashFlows.INCLUDED,
        "currency": "USD",
        "insolvency": Insolvency.REFUSE,
    }
    return CaptureSpec(ReturnExtractor(grid=grid, **{**stated, **changes}), trace=True)


def _captured(grid: Any, inputs: Inputs = INPUTS) -> Any:
    return run_captured(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts, capture=_spec(grid)
    )


def test_a_return_is_between_two_closes_and_a_day_shut_is_no_period() -> None:
    captured = _captured(CalendarSessions(XNYS))
    series = captured.record
    assert list(series.instants) == [close for _, close in CLOSES]
    # The run's own equity at each close, its last point at that instant.
    worth = {point.timestamp: point.total_equity for point in captured.result.equity_curve}
    equity_at = [worth[close] for _, close in CLOSES]
    assert list(series.returns) == [
        float((after - before) / before) for before, after in pairwise(equity_at)
    ]
    # Read every twenty-four hours from the first close, the same run reads a zero for
    # every weekend and holiday, and its deviation is that much smaller.
    daily = _captured(FixedInterval(86_400.0, CLOSES[0][1])).record
    assert len(daily.returns) > len(series.returns) + 40
    assert sum(1 for value in daily.returns if value == 0.0) >= 40
    assert statistics.stdev(daily.returns) < 0.9 * statistics.stdev(series.returns)


def test_a_half_day_closes_early_and_the_clocks_move_the_instant() -> None:
    read = _captured(CalendarSessions(XNYS)).record.instants
    hours = {
        day: datetime.fromtimestamp(close, UTC).hour
        for (day, _), close in zip(CLOSES, read, strict=True)
    }
    assert hours[date(2024, 3, 8)] == 21 and hours[date(2024, 3, 11)] == 20
    assert hours[date(2024, 7, 3)] == 17
    assert not HOLIDAYS & set(hours)


def test_an_overnight_session_closes_the_day_after_it_opened() -> None:
    # Sunday to Thursday evenings, each to the next afternoon.
    evenings = dict.fromkeys((6, 0, 1, 2, 3), (SessionWindow(time(18, 0), time(17, 0)),))
    futures = MarketCalendar("GLBX", "America/New_York", evenings)
    noon = [_instant(FIRST + timedelta(days=n), time(12, 0)) for n in range(14) if n % 7 < 5]
    series = _captured(CalendarSessions(futures), _inputs(noon, noon[0])).record
    # The session open at the first noon began on Sunday, before the run did.
    closes = [_instant(FIRST + timedelta(days=n), time(17, 0)) for n in range(14) if n % 7 < 5]
    assert list(series.instants) == closes[:-1], "the last closes after the run's last point"


def test_a_run_begun_in_the_week_reads_from_its_own_first_close() -> None:
    later = [close for _, close in CLOSES[3:12]]
    began = _instant(CLOSES[3][0], time(12, 0))
    series = _captured(CalendarSessions(XNYS), _inputs(later, began)).record
    assert list(series.instants) == later, "yesterday's close was before the run"


def test_a_lunch_break_is_not_a_close() -> None:
    halves = (SessionWindow(time(9, 30), time(11, 30)), SessionWindow(time(13, 0), time(15, 0)))
    broken = MarketCalendar("XTKS", "Asia/Tokyo", dict.fromkeys(range(5), halves))
    zone = ZoneInfo("Asia/Tokyo")
    stamps = [
        datetime.combine(FIRST + timedelta(days=n), clock, tzinfo=zone).timestamp()
        for n in range(5)
        for clock in (time(11, 30), time(15, 0))
    ]
    series = _captured(CalendarSessions(broken), _inputs(stamps, stamps[0] - 60.0)).record
    assert list(series.instants) == stamps[1::2]


def _replayed(pause_at: int | None, grid: Any = None) -> Any:
    return run_captured_replay(
        INPUTS.config,
        INPUTS.dataset,
        INPUTS.strategies(),
        INPUTS.contexts,
        capture=_spec(CalendarSessions(XNYS) if grid is None else grid),
        pause_when=lambda progress: progress.records_replayed == pause_at,
    )


@pytest.mark.parametrize("after", [1, 9, 10, 11, 50, 88, 90, len(CLOSES) - 1])
def test_a_series_paused_anywhere_is_the_series_that_never_paused(after: int) -> None:
    whole = _replayed(None)
    assert isinstance(whole, CapturedReplay)
    paused = _replayed(after)
    assert isinstance(paused, PausedReplay)
    read = INPUTS.restore(from_primitives(deserialize(serialize(capture_replay(paused)))))
    resumed = resume_captured_replay(read, INPUTS.contexts)
    assert isinstance(resumed, CapturedReplay)
    assert resumed.record == whole.record
    assert whole.record.series_id == _captured(CalendarSessions(XNYS)).record.series_id


def test_a_grid_whose_origin_is_still_to_come_is_read_back_too() -> None:
    """Its place is before the origin, so its number is negative (V44-F53)."""

    grid = FixedInterval(86_400.0, CLOSES[60][1])
    paused = _replayed(20, grid)
    read = INPUTS.restore(from_primitives(deserialize(serialize(capture_replay(paused)))))
    resumed = resume_captured_replay(read, INPUTS.contexts)
    assert isinstance(resumed, CapturedReplay)
    assert resumed.record == _replayed(None, grid).record


def test_two_grids_are_one_only_if_their_sessions_are() -> None:
    extractor = _spec(CalendarSessions(XNYS)).extractor
    renamed = CalendarSessions(replace(XNYS, calendar_id="NYSE"))
    open_on_juneteenth = CalendarSessions(replace(XNYS, holidays=HOLIDAYS - {date(2024, 6, 19)}))
    again = CalendarSessions(
        MarketCalendar("XNYS", "America/New_York", dict.fromkeys(range(5), DAY), HOLIDAYS, EARLY)
    )
    assert _spec(again).extractor.extractor_id == extractor.extractor_id
    others = {_spec(grid).extractor.extractor_id for grid in (renamed, open_on_juneteenth)}
    assert len(others | {extractor.extractor_id}) == 3


def test_a_run_beyond_what_the_calendar_states_is_refused() -> None:
    ends = replace(XNYS, coverage=(FIRST, FIRST + timedelta(days=DAYS)))
    assert _captured(CalendarSessions(ends)).record.instants == tuple(c for _, c in CLOSES)
    short = replace(XNYS, coverage=(FIRST, date(2024, 6, 1)))
    with pytest.raises(CaptureError, match=r"stated for \[2024-02-26, 2024-06-01\) and the run"):
        _captured(CalendarSessions(short))
    late = replace(XNYS, coverage=(date(2024, 3, 1), date(2025, 1, 1)))
    with pytest.raises(CaptureError, match="the run is at 2024-02-26"):
        _captured(CalendarSessions(late))


def test_a_grid_needs_a_calendar_with_a_session_in_it() -> None:
    with pytest.raises(CaptureError, match="must be a MarketCalendar"):
        CalendarSessions("XNYS")  # type: ignore[arg-type]
    for empty in ({}, {0: ()}):
        with pytest.raises(CaptureError, match="declares no session"):
            CalendarSessions(MarketCalendar("SHUT", "UTC", empty))
    # One festival evening and nothing after it for longer than a calendar is searched.
    once = MarketCalendar("ONCE", "UTC", {}, special_sessions={FIRST: DAY})
    with pytest.raises(CaptureError, match="declares no session in the 400 days"):
        _captured(CalendarSessions(once))
    with pytest.raises(CaptureError, match="EVERY_INSTANT, a FixedInterval or a CalendarSessions"):
        _spec(XNYS)
