"""A dealer may give credit in both of a pair's currencies (V45-F64, ADR-0124).

A pair's line let its deals leave one named currency owing: what a hedge needs, which only ever
sells. A book that trades a pair both ways owes euros when it is short of them and dollars when it
is long, and could state a line for one of the two: the other side was dealt from cash, or
refused. Found by experiment S45-19.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import RunSchedule
from alphalab.conventions import BusinessDayConvention, Tenor
from alphalab.core.enums import AssetType
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.execution.policy import FillTiming
from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.instrument.snapshot import capture as capture_registry
from alphalab.instrument.snapshot import from_primitives as registry_from
from alphalab.instrument.snapshot import restore as restore_registry
from alphalab.instrument.terms import FxKind, FxLine, FxTerms, FxValueDateRule, NdfFixing
from alphalab.market.quote import Quote
from alphalab.persistence import deserialize, serialize
from alphalab.portfolio.fx import FxRate
from alphalab.risk.limits import LeverageLimit, MarginLimit
from alphalab.runtime import VenueCalendars
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.integration.families import SID, family, through_every_driver
from tests.integration.harness import permissive_risk_limits
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
OPEN = dict.fromkeys(range(5), (SessionWindow(time(0), time(23, 59)),))
CALENDARS = VenueCalendars(
    {name: MarketCalendar(name, "UTC", OPEN) for name in ("XFXV", "EUR", "USD")}
)
DATES = FxValueDateRule(2, ("EUR", "USD"), ("EUR", "USD"))
EUROS, DOLLARS = FxLine("EUR", D(10_000)), FxLine("USD", D(11_000))
MONDAY = date(2026, 1, 5)
DAYS = [MONDAY + timedelta(days=n) for n in range(12) if (MONDAY + timedelta(days=n)).weekday() < 5]
CASH = D(100)
#: What is dealt is a hundred times the account's own money, which is what the lines are for.
LENT = replace(
    permissive_risk_limits(D(10**9)), margin=MarginLimit(D(1000)), leverage=LeverageLimit(D(1000))
)


def _pair(line: FxLine | None, other: FxLine | None = None) -> InstrumentRecord:
    terms = FxTerms("EUR", "USD", FxKind.SPOT, DATES, None, line, other)
    return InstrumentRecord("EURUSD", AssetType.FOREX, "XFXV", "USD", terms=terms)


def _noon(day: date) -> float:
    return datetime.combine(day, time(12), UTC).timestamp()


class _Trades(KeepsState):
    """Buys so many euros, or sells them, on each of the days it is told to."""

    KEEPS = ("day", "refused")

    def __init__(self, pair: InstrumentRecord, plan: Mapping[int, int]) -> None:
        self.pair, self.plan, self.day = pair, plan, -1
        self.refused: list[str] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        self.day += 1
        units = self.plan.get(self.day)
        if units is None:
            return ()
        return (Intent(SID, self.pair.asset_id, D(units), timestamp=event.quote.timestamp),)

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.status == "rejected":
            self.refused.append(event.reason)
        return ()


def _inputs(pair: InstrumentRecord, plan: Mapping[int, int], *, shorts: bool = True) -> Inputs:
    def configured(config: RunConfig) -> RunConfig:
        pipeline = config.pipeline
        return replace(config, pipeline=replace(
            pipeline, calendars=CALENDARS, also_settles=frozenset({"EUR"}), starting_cash=CASH,
            budget=pipeline.budget.in_currency("USD"), risk_limits=LENT,
            allocation_constraints=replace(pipeline.allocation_constraints, allow_shorting=shorts),
        ))  # fmt: skip

    # A euro is a dollar and a tenth, and a tenth of a cent more each day.
    quotes = [Quote(pair.asset_id, _noon(day), _price(n), _price(n), D(10**8), D(10**8), "XFXV",
                    "USD") for n, day in enumerate(DAYS)]  # fmt: skip
    rates = [
        each for n, day in enumerate(DAYS)
        for each in (FxRate("EUR", "USD", _price(n), _noon(day) - 60, "the dealer"),
                     FxRate("USD", "EUR", 1 / _price(n), _noon(day) - 60, "the dealer"))
    ]  # fmt: skip
    return family(
        [pair], quotes, lambda: _Trades(pair, plan), configure=configured,
        subscriptions=("quotes", "orders"), timing=FillTiming.SAME_EVENT,
        schedule=RunSchedule.of(rates=rates),
    )  # fmt: skip


def _price(day: int) -> Decimal:
    return D("1.10") + D(day) / 1000


def _filled(run: RunState) -> list[int]:
    return [int(f.quantity if f.side.name == "BUY" else -f.quantity) for f in run.pipeline.fills]


def _refused(run: RunState) -> list[str]:
    held: _Trades = run.pipeline.strategy.strategies[SID].instance  # type: ignore[assignment]
    return held.refused


def test_a_book_is_either_way_round_in_a_pair() -> None:
    """Long ten thousand on a hundred dollars of its own, then out; short of nine, then out.

    Bought at 1.100 and sold at 1.101, then sold at 1.103 and bought back at 1.104.
    """

    run = through_every_driver(_inputs(_pair(DOLLARS, EUROS), {0: 10_000, 1: -10_000,
                                                                3: -9_000, 4: 9_000}))  # fmt: skip
    assert _filled(run) == [10_000, -10_000, -9_000, 9_000] and _refused(run) == []
    cash = run.pipeline.portfolio.cash
    assert cash.balance("EUR") == 0
    assert cash.balance("USD") == CASH + 10_000 * D("0.001") - 9_000 * D("0.001")
    # One line of the two is what there was before: the side it is not in has to be paid for.
    for line, first in ((EUROS, 10_000), (DOLLARS, -10_000)):
        alone = _inputs(_pair(line), {0: first}).uninterrupted().run
        assert _filled(alone) == []
        (why,) = _refused(alone)
        assert "pays" in why and "the book can pay" in why


@pytest.mark.parametrize(
    ("plan", "filled", "why"),
    [
        ({0: 10_001}, [], "owes 0 USD on its line of 11000 USD"),
        ({0: -10_001}, [], "owes 0 EUR on its line of 10000 EUR"),
        # Six thousand of each owed, and as many again is beyond a line in either.
        ({0: -6_000, 1: -6_000}, [-6_000], "owes 6000.00 EUR on its line"),
        ({0: 6_000, 1: 6_000}, [6_000], "owes 6600.00 USD on its line"),
        # Paid on the third day from then, and there is room again.
        ({0: 6_000, 1: -6_000, 4: 6_000, 5: -6_000},
         [6_000, -6_000, 6_000, -6_000], None),
    ],
)  # fmt: skip
def test_each_line_bounds_its_own_currency(
    plan: dict[int, int], filled: list[int], why: str | None
) -> None:
    inputs = _inputs(_pair(EUROS, DOLLARS), plan)
    run = through_every_driver(inputs) if filled else inputs.uninterrupted().run
    assert _filled(run) == filled
    assert (why is None and not _refused(run)) or why in _refused(run)[0]  # type: ignore[operator]


def test_what_is_owed_in_either_is_not_yet_spent() -> None:
    """Both of a deal's currencies are on lines: neither its euros nor its dollars are gone until
    its value date, so what buying power there was is there still."""

    run = _inputs(_pair(EUROS, DOLLARS), {0: 9_000}).paused(1).run
    assert run.pipeline.risk.buying_power == CASH
    sold = _inputs(_pair(EUROS, DOLLARS), {0: -9_000}).paused(1).run
    assert sold.pipeline.risk.buying_power == CASH


def test_a_long_only_account_sells_a_currency_it_holds_and_no_other() -> None:
    """A line in the dollar alone lets no euro be owed: a sale of euros pays them from cash, and
    is no short. Until v4.5 any line made every sale of its pair one."""

    plan = {0: 90, 4: -90}
    bought = through_every_driver(_inputs(_pair(DOLLARS), plan, shorts=False))
    assert _filled(bought) == [90, -90]
    short = _inputs(_pair(EUROS), {0: -90}, shorts=False).uninterrupted().run
    assert _filled(short) == []


def test_it_is_written_only_where_it_is_stated() -> None:
    for pair, version in ((_pair(EUROS), 4), (_pair(EUROS, DOLLARS), 6)):
        registry = register_instruments(InstrumentRegistry(), [pair])
        payload = json.loads(serialize(capture_registry(registry)))
        (written,) = payload["instruments"]
        assert ("other_line" in written["terms"]) is (version == 6)
        assert payload["schema_version"] == version or version == 4
        back = restore_registry(registry_from(deserialize(serialize(capture_registry(registry)))))
        assert back.record_for(pair.asset_id) == pair


def test_a_second_line_is_in_the_other_currency() -> None:
    for line, other in ((None, EUROS), (EUROS, EUROS), (EUROS, FxLine("GBP", D(1)))):
        with pytest.raises(InstrumentInputError, match="the currency that line is not"):
            _pair(line, other)
    with pytest.raises(InstrumentInputError, match="other_line is an FxLine"):
        _pair(EUROS, D(5))  # type: ignore[arg-type]
    month = FxValueDateRule(
        2, ("EUR", "USD"), ("EUR", "USD"), tenor=Tenor.parse("1M"),
        convention=BusinessDayConvention.FOLLOWING, end_of_month=False,
    )  # fmt: skip
    with pytest.raises(InstrumentInputError, match="exchanges nothing"):
        FxTerms("EUR", "USD", FxKind.NDF, month, NdfFixing("USD", 2, "a source"), EUROS, DOLLARS)
    both = _pair(EUROS, DOLLARS).terms
    assert isinstance(both, FxTerms)
    assert (both.line_in("EUR"), both.line_in("USD"), both.line_in("GBP")) == (
        D(10_000), D(11_000), None,
    )  # fmt: skip
