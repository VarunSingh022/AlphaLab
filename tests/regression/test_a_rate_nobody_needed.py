"""A published rate that no open deal fixes on does nothing (V45-F62).

A non-deliverable forward is settled by a rate published on its fixing day, and the schedule
supplies it. One for a day on which no deal of the run's fixed stopped the run: whoever supplied a
source's rates had to know first which deals the strategy would make, and could not run one that
stayed out of a month. Found by experiment S45-18.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import RunSchedule, ScheduledFixing
from alphalab.conventions import BusinessDayConvention, Tenor
from alphalab.core.enums import AssetType
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.execution.policy import FillTiming
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxKind, FxTerms, FxValueDateRule, NdfFixing
from alphalab.market.quote import Quote
from alphalab.portfolio.fx import FxRate
from alphalab.runtime import VenueCalendars
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.run import RunConfig, RunEngine, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.integration.families import SID, family, through_every_driver
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
SOURCE, SOLD = "the central bank", D(100_000)
OPEN = dict.fromkeys(range(5), (SessionWindow(time(0), time(23, 59)),))
CALENDARS = VenueCalendars(
    {name: MarketCalendar(name, "UTC", OPEN) for name in ("XFXV", "USNY", "XBOM", "USD", "INR")}
)
RUPEE = InstrumentRecord(
    "USDINR2W", AssetType.FOREX, "XFXV", "INR",
    terms=FxTerms("USD", "INR", FxKind.NDF, FxValueDateRule(
        2, ("XBOM", "USNY"), ("XBOM", "USNY"), tenor=Tenor.parse("2W"),
        convention=BusinessDayConvention.FOLLOWING, end_of_month=False,
    ), NdfFixing("USD", 2, SOURCE)),
)  # fmt: skip
MONDAYS = [date(2026, 1, 5) + timedelta(weeks=n) for n in range(8)]


def noon(day: date) -> float:
    return datetime.combine(day, time(12), UTC).timestamp()


def _rate(week: int) -> Decimal:
    return D(90) + D(week) / 10


class _Deals(KeepsState):
    """Sells a hundred thousand dollars for rupees two weeks on, in the weeks it is told to."""

    KEEPS = ("seen",)

    def __init__(self, weeks: frozenset[int]) -> None:
        self.weeks, self.seen = weeks, -1

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        self.seen += 1
        if self.seen not in self.weeks:
            return ()
        return (Intent(SID, RUPEE.asset_id, -SOLD, timestamp=event.quote.timestamp),)


def _inputs(weeks: Iterable[int], *, late: int = 0) -> Inputs:
    """A rate every Monday, as a central bank publishes them; ``late`` dates each by days after."""

    def settled(config: RunConfig) -> RunConfig:
        pipeline = replace(
            config.pipeline, calendars=CALENDARS, also_settles=frozenset({"INR"}),
            budget=config.pipeline.budget.in_currency("USD"),
        )  # fmt: skip
        return replace(config, pipeline=pipeline)

    quotes = [
        Quote(RUPEE.asset_id, noon(day), _rate(n), _rate(n), D(10**8), D(10**8), "XFXV", "INR")
        for n, day in enumerate(MONDAYS)
    ]
    fixings = []
    for n, day in enumerate(MONDAYS[:-1]):
        when = noon(day + timedelta(days=late)) + 3600
        fixings.append(ScheduledFixing(
            RUPEE.asset_id, FxRate("USD", "INR", _rate(n), when, SOURCE), when
        ))  # fmt: skip
    rates = [
        each
        for n, day in enumerate(MONDAYS)
        for each in (FxRate("USD", "INR", _rate(n), noon(day) - 60, SOURCE),
                     FxRate("INR", "USD", 1 / _rate(n), noon(day) - 60, SOURCE))
    ]  # fmt: skip
    return family(
        [RUPEE], quotes, lambda: _Deals(frozenset(weeks)), configure=settled,
        subscriptions=("quotes",), timing=FillTiming.SAME_EVENT,
        schedule=RunSchedule.of(fixings=fixings, rates=rates),
    )  # fmt: skip


def _gained(run: RunState) -> Decimal:
    return run.pipeline.portfolio.cash.balance("USD") - 1_000_000


def test_a_strategy_may_deal_in_some_weeks_and_not_in_others() -> None:
    """Dealt in the first week and the fourth, fixed in the third and the sixth, paid by each."""

    run = through_every_driver(_inputs([0, 3]))
    # Sold at 90.0 and 90.3, bought back at 90.2 and 90.5.
    first = (SOLD * (D("90.0") - D("90.2")) / D("90.2")).quantize(D("0.01"))
    second = (SOLD * (D("90.3") - D("90.5")) / D("90.5")).quantize(D("0.01"))
    assert _gained(run) == first + second


def test_one_that_deals_nothing_reaches_the_end() -> None:
    run = _inputs([]).uninterrupted().run
    assert _gained(run) == 0 and not run.pipeline.fills


def test_a_rate_of_the_wrong_day_fixes_nothing_and_the_deal_says_so() -> None:
    with pytest.raises(RuntimeValidationError, match="no fixing booked"):
        _inputs([0], late=1).uninterrupted()


def test_a_rate_booked_by_name_is_still_held_to_a_deal() -> None:
    """What a host hands over one by one is for a deal it knows of."""

    run = _inputs([]).uninterrupted().run
    rate = FxRate("USD", "INR", D(90), run.current_timestamp, SOURCE)
    with pytest.raises(RuntimeValidationError, match="No open NDF"):
        RunEngine.fix_ndf(run, RUPEE.asset_id, rate)
