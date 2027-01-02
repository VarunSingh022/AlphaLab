"""A margin call reduces what is listed where a market is open (V45-F73).

An account holds contracts in two cities, and one is shut for a week's holiday. The call took the
positions in their own order, whoever was open. It placed its order where the market was shut, and
that order, about to trade in a week, put off every later call. So the account ran below its
maintenance for the week with something it could have sold. V44-F54 had settled the same for a
position its venue had halted. Found by experiment S45-24.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.execution.policy import FillTiming
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import declare_margin_model
from alphalab.market.quote import Quote
from alphalab.risk.events import MarginCall
from alphalab.runtime import JudgedAt, VenueCalendars
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.integration.families import SID, family, through_every_driver
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
MONDAY = date(2025, 9, 29)
#: The venue in Shanghai shuts from the Wednesday for a week, and the other in Chicago does not.
HOLIDAY = frozenset(date(2025, 10, 1) + timedelta(days=n) for n in range(8))


def _calendar(venue: str, holidays: frozenset[date] = frozenset()) -> MarketCalendar:
    noon = (SessionWindow(datetime(2025, 1, 1, 9).time(), datetime(2025, 1, 1, 17).time()),)
    return MarketCalendar(venue, "UTC", dict.fromkeys(range(5), noon), holidays=holidays)


def _contract(name: str, venue: str, asks: int) -> InstrumentRecord:
    return InstrumentRecord(
        name, AssetType.FUTURE, venue, "USD",
        economics=InstrumentEconomics(D(100), SettlementModel.FUTURES_VARIATION),
        margin=MarginTerms(MarginBasis.PER_CONTRACT, D(asks), D(asks) * 9 // 10),
    )  # fmt: skip


#: The first asks for more, so a call takes it first.
AWAY, HOME = _contract("AWAY", "XSGE", 1100), _contract("HOME", "XCBT", 1000)


class _Both(KeepsState):
    """Ten of each, at the first day's prices."""

    KEEPS = ("done",)

    def __init__(self) -> None:
        self.done = False

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if self.done or event.quote.asset_id != HOME.asset_id:
            return ()
        self.done = True
        now = event.quote.timestamp
        return [Intent(SID, each.asset_id, D(10), timestamp=now) for each in (AWAY, HOME)]


def _noon(day: date) -> float:
    return datetime(day.year, day.month, day.day, 12, tzinfo=UTC).timestamp()


def _inputs(home: Iterable[int], *, calendars: bool = True) -> Inputs:
    def configured(config: RunConfig) -> RunConfig:
        pipeline = config.pipeline
        assert pipeline.instruments is not None
        venues = {"XSGE": _calendar("XSGE", HOLIDAY), "XCBT": _calendar("XCBT")}
        return replace(config, pipeline=replace(
            pipeline, starting_cash=D(24_000), judged_at=JudgedAt.WHOLE_INSTANT,
            instruments=declare_margin_model(pipeline.instruments, PerPositionMargin()),
            calendars=VenueCalendars(venues if calendars else {}),
        ))  # fmt: skip

    size, quotes, day = D(10**6), [], MONDAY
    for price in home:
        while day.weekday() > 4:
            day += timedelta(days=1)
        for each in (AWAY, HOME):
            shown = D(50) if each is AWAY else D(price)
            if each is HOME or day not in HOLIDAY:
                quotes.append(Quote(each.asset_id, _noon(day), shown, shown, size, size,
                                    each.exchange, "USD"))  # fmt: skip
        day += timedelta(days=1)
    return family(
        [AWAY, HOME], quotes, _Both, configure=configured, subscriptions=("quotes",),
        timing=FillTiming.SAME_EVENT,
    )  # fmt: skip


#: Seven dollars a unit are lost on the Wednesday Shanghai shuts, and it opens on the ninth.
PRICES = (50, 50, 43, 43, 43, 43, 43, 43, 43, 43)


def _forced(run: RunState) -> list[tuple[str, date, Decimal]]:
    names = {AWAY.asset_id: "AWAY", HOME.asset_id: "HOME"}
    return [
        (names[fill.asset_id], datetime.fromtimestamp(fill.filled_at, UTC).date(), fill.quantity)
        for fill in run.pipeline.fills.to_tuple()[2:]
    ]


def _calls(run: RunState) -> list[MarginCall]:
    return [each for each in run.pipeline.risk.events if isinstance(each, MarginCall)]


def test_what_can_trade_today_is_sold_today() -> None:
    """17,000 are left against 21,000, and 18,900 to be let be: four contracts in Chicago."""

    run = through_every_driver(_inputs(PRICES))
    assert [call.deficit for call in _calls(run)] == [4_000]
    assert _forced(run) == [("HOME", date(2025, 10, 2), D(4))]


def test_what_is_lost_while_it_waits_is_called_for_as_it_goes() -> None:
    """Nine of Chicago's ten go at once. A day later the last cannot restore it, so Shanghai is
    asked too, for when it opens."""

    run = through_every_driver(_inputs((50, 50, 38, 33, 33, 33, 33, 33, 33, 33)))
    assert _forced(run) == [
        ("HOME", date(2025, 10, 2), D(9)),
        ("HOME", date(2025, 10, 3), D(1)),
        ("AWAY", date(2025, 10, 9), D(4)),
    ]


def test_with_no_calendar_nothing_says_a_market_is_shut() -> None:
    run = through_every_driver(_inputs(PRICES, calendars=False))
    assert _forced(run) == [("AWAY", date(2025, 10, 9), D(4))]


def test_where_neither_is_open_each_has_its_turn_as_ever() -> None:
    """Both are called after hours, and the first is the one that asks for more."""

    inputs = _inputs(PRICES)
    late = [replace(record.payload, timestamp=record.payload.timestamp + 6 * 3600)
            for record in inputs.dataset.records]  # fmt: skip
    after = family(
        [AWAY, HOME], late, _Both, configure=lambda config: replace(
            config, pipeline=inputs.config.pipeline
        ),
        subscriptions=("quotes",), timing=FillTiming.SAME_EVENT,
    )  # fmt: skip
    run = after.uninterrupted().run
    assert [name for name, _, _ in _forced(run)][:1] == ["AWAY"]
