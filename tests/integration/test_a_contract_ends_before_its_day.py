"""A contract that ends early says so from the day that is known, and not before (V45-F61).

Insurance against a company's failure runs for three years, or until the company fails. What closes
it is a settlement, and a settlement asks that the contract has stopped trading. That instant could
be stated only in the contract's record, whole from the start of the run: so a record of insurance
that would pay in its second month said, in the first, that it traded until the second. A strategy
that read its instruments knew which company would fail, and when. Found by experiment S45-16.

``TermsRevision.last_trade_at`` states it from the instant it was published.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.contract_payments import CreditEvent, credit_default_payments
from alphalab.backtesting.rates_payments import PaymentTime
from alphalab.backtesting.schedule import ScheduleValidationError
from alphalab.conventions import BusinessDayConvention, DayCount, Tenor
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.tick import TickSchedule
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming
from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.revision import TermsRevision
from alphalab.instrument.snapshot import capture, from_primitives, restore
from alphalab.market.quote import Quote
from alphalab.persistence import deserialize, serialize
from alphalab.rates import CreditDefaultSwapTerms, FixedLeg, LegSchedule
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.integration.families import SID, family, through_every_driver
from tests.integration.harness import equity, registry_of

D = Decimal
NY = ZoneInfo("America/New_York")


def ny(day: date, hour: int) -> float:
    return datetime.combine(day, time(hour), tzinfo=NY).timestamp()


class _Weekdays:
    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5


CALENDARS = {"USNY": _Weekdays()}
START = date(2025, 1, 6)
#: Three years, and a company that is found to have failed on a Thursday in February.
ENDS = ny(date(2028, 1, 6), 17)
FAILED = CreditEvent("FIRM", date(2025, 2, 13), D("0.35"), date(2025, 2, 18),
                     ny(date(2025, 2, 13), 18))  # fmt: skip
PAID = PaymentTime("America/New_York", time(12))
QUARTERLY = LegSchedule(Tenor.parse("3M"), BusinessDayConvention.MODIFIED_FOLLOWING, ("USNY",),
                        False)  # fmt: skip
WHOLE = InstrumentRecord(
    "FIRM-3Y", AssetType.CREDIT_DEFAULT_SWAP, "XOTC", "USD", last_trade_at=ENDS,
    economics=InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY, allows_negative_prices=True),
    terms=CreditDefaultSwapTerms(
        "USD", START, Tenor.parse("3Y"), "FIRM",
        FixedLeg(D(1), D("0.05"), DayCount.ACT_360, QUARTERLY),
    ),
)  # fmt: skip
SETTLED = ny(FAILED.settled_on, 12)
CUT = replace(WHOLE, revisions=(TermsRevision(FAILED.at, last_trade_at=SETTLED),))
OTHER = equity("OTHER")
MONDAYS = [START + timedelta(weeks=n) for n in range(9)]


class _Reads(KeepsState):
    """Buys a hundred thousand, writes down each week when it is told the contract ends, and tries
    to buy more once it has."""

    KEEPS = ("read", "refused")

    def __init__(self) -> None:
        self.read: list[float] = []
        self.refused: list[str] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        """At the other instrument's price, which goes on after the contract has ended."""

        now = event.quote.timestamp
        if event.quote.asset_id != OTHER.asset_id:
            return ()
        known = context.universe.instrument(WHOLE.asset_id)
        assert known.revisions == ()
        self.read.append(known.last_trade_at)
        week = len(self.read)
        size = {1: 100_000, 8: 50_000}.get(week)
        if size is None:
            return ()
        return (Intent(SID, WHOLE.asset_id, D(size), timestamp=now),)

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.status == "rejected":
            self.refused.append(event.reason)
        return ()


def _run(record: InstrumentRecord) -> RunState:
    placed = credit_default_payments(
        record, CALENDARS, PAID, start=ny(START, 1), end=ny(MONDAYS[-1], 23), events=[FAILED]
    )
    quotes = [
        Quote(each.asset_id, ny(day, 10), price, price, D(10**6), D(10**6), "XOTC", "USD")
        for day in MONDAYS
        for each, price in ((record, D("0.02")), (OTHER, D(10)))
    ]
    return through_every_driver(family(
        [record, OTHER], quotes, _Reads, subscriptions=("quotes", "orders"),
        timing=FillTiming.SAME_EVENT, schedule=RunSchedule.of(
            distributions=placed.distributions, settlements=placed.settlements
        ),
    ))  # fmt: skip


def test_a_strategy_learns_that_it_ends_when_everyone_does() -> None:
    run = _run(CUT)
    strategy: Any = run.pipeline.strategy.strategies[SID].instance
    before = [day for day in MONDAYS if ny(day, 10) < FAILED.at]
    assert strategy.read == [ENDS] * len(before) + [SETTLED] * (len(MONDAYS) - len(before))
    # Paid sixty-five cents, less five percent a year for the 38 days until the company failed.
    gained = D(100_000) * (D("0.65") - D("0.02")) - (D(100_000) * D("0.05") * 38 / 360)
    assert run.pipeline.portfolio.cash.balance("USD") == 1_000_000 + gained.quantize(D("0.01"))
    assert not run.pipeline.portfolio.positions
    (why,) = strategy.refused
    assert f"stopped trading at {SETTLED!r}" in why


def test_an_end_in_the_record_itself_is_read_from_the_first_day() -> None:
    """As it had to be stated until v4.5: the run is the same, and the strategy knew."""

    run = _run(replace(WHOLE, last_trade_at=SETTLED))
    strategy: Any = run.pipeline.strategy.strategies[SID].instance
    assert strategy.read == [SETTLED] * len(MONDAYS)
    assert run.pipeline.portfolio.cash.balance("USD") == (
        _run(CUT).pipeline.portfolio.cash.balance("USD")
    )


def test_an_end_nobody_states_is_asked_for() -> None:
    with pytest.raises(ScheduleValidationError, match=r"TermsRevision\.last_trade_at"):
        _run(WHOLE)


def test_what_cannot_be_an_end_is_refused() -> None:
    with pytest.raises(InstrumentInputError, match="last trading instant is one at"):
        TermsRevision(FAILED.at, last_trade_at=FAILED.at - 1)
    for wrong in (True, float("nan"), "soon"):
        with pytest.raises(InstrumentInputError, match="last trading instant is one at"):
            TermsRevision(1.0, last_trade_at=wrong)  # type: ignore[arg-type]


def test_it_is_written_and_read_back() -> None:
    registry = registry_of(CUT)
    payload = deserialize(serialize(capture(registry)))
    assert payload["schema_version"] == 6
    (entry,) = payload["instruments"][0]["revisions"]
    assert entry == {"effective_at": FAILED.at, "last_trade_at": SETTLED}
    assert restore(from_primitives(payload)).instruments == registry.instruments
    assert json.loads(serialize(capture(registry_of(WHOLE))))["schema_version"] == 4


def test_another_term_leaves_its_end_as_it_was() -> None:
    other = TermsRevision(FAILED.at - 5, tick=TickSchedule.flat(D("0.001")))
    both = replace(CUT, revisions=(other, *CUT.revisions))
    assert both.as_of(FAILED.at - 1).last_trade_at == ENDS
    assert both.as_of(FAILED.at).last_trade_at == SETTLED
