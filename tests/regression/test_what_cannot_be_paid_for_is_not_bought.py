"""An order the account cannot pay for when it fills ends, and the run goes on (ADR-0118).

An order is judged at the price there is when it is placed, and fills at another. After one night's
gap a book fully invested could not pay for what it had asked: until v4.5 the run stopped there, a
backtest or a paper session alike, though nobody had bought anything (V45-F49). A package in the
same place was refused and its strategy told. Found by experiment S45-03.

And an account that may not be short could buy a currency and never sell it, since a deal of two
currencies has no position for a sale to close (V45-F50). Found by the same experiment.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import AlgorithmAssignment, ExecutionPlan, RunSchedule
from alphalab.common.order_terms import MARKET, OrderTerms
from alphalab.execution.algorithms import TWAP, Urgency
from alphalab.execution.commission import FixedCommission
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.quote import Quote
from alphalab.portfolio.fx import FxRate
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg
from tests.integration.families import DAY, SID, bars, family, through_every_driver
from tests.integration.harness import START_CASH, equity
from tests.integration.test_fx_booking import CALENDARS, FORWARD, SPOT, WED

D = Decimal
ONE, TWO = equity("ONE"), equity("TWO")
type Asked = tuple[InstrumentRecord, str, OrderTerms]


class _Asks(KeepsState):
    """Asks for so much at the ``n``-th complete instant, and keeps what it was told."""

    KEEPS = ("seen", "told")

    def __init__(self, plan: Mapping[int, Sequence[Asked]], *, packed: bool = False) -> None:
        self.plan, self.packed = plan, packed
        self.seen = 0
        self.told: list[tuple[str, str, str]] = []

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        self.seen += 1
        asked, now = self.plan.get(self.seen, ()), event.timestamp
        if self.packed and asked:
            legs = tuple(Leg(record.asset_id, D(size)) for record, size, _ in asked)
            return (Intent(SID, "PAIR", D(1), kind=IntentKind.PACKAGE, legs=legs, timestamp=now),)
        return tuple(
            Intent(SID, record.asset_id, D(size), terms=terms, timestamp=now)
            for record, size, terms in asked
        )

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        self.told.append((event.instrument, event.status, event.reason))
        return ()


def _run(
    plan: Mapping[int, Sequence[Asked]],
    closes: Mapping[str, Sequence[float]],
    *,
    fee: str = "0",
    packed: bool = False,
    **drivers: Any,
) -> RunState:
    """Bars that open where the last closed: an order placed at one fills at the next one's open."""

    def charged(config: RunConfig) -> RunConfig:
        simulator = ExecutionSimulator(commission_model=FixedCommission(D(fee)))
        return replace(config, pipeline=replace(config.pipeline, simulator=simulator))

    data = [
        bar
        for record in (ONE, TWO)
        for bar in bars(record.asset_id, closes[record.symbol], opens=closes[record.symbol])
    ]
    inputs = family(
        [ONE, TWO], data, lambda: _Asks(plan, packed=packed), configure=charged,
        subscriptions=("slices", "orders"), **drivers,
    )  # fmt: skip
    return through_every_driver(inputs)


def _told(run: RunState) -> list[tuple[str, str, str]]:
    """What became of each order: where it ended, and what was said of it."""

    strategy: Any = run.pipeline.strategy.strategies[SID].instance
    return [each for each in strategy.told if each[1] in ("filled", "cancelled", "rejected")]


def _held(run: RunState) -> dict[str, int]:
    return {
        record.symbol: int(run.pipeline.portfolio.positions[record.asset_id].quantity)
        for record in (ONE, TWO)
        if record.asset_id in run.pipeline.portfolio.positions
    }


#: The whole million in ONE at 100, which opens the next day at 101; then a tenth of it.
GAP = {"ONE": [100, 101, 101, 101, 101], "TWO": [50, 50, 50, 50, 50]}


def test_the_order_ends_its_strategy_is_told_and_the_run_goes_on() -> None:
    run = _run({1: [(ONE, "10000", MARKET)], 3: [(ONE, "1000", MARKET)]}, GAP)
    assert _held(run) == {"ONE": 1000}
    refused, filled = _told(run)
    assert refused[:2] == (ONE.asset_id, "cancelled")
    assert refused[2].startswith("It came to more than the account can pay when it would have")
    assert "Cannot withdraw 1010000.00 USD. Available: 1000000" in refused[2]
    assert filled == (ONE.asset_id, "filled", "")
    # Nothing of the capital it held is left behind, and the cash is the one purchase's.
    assert not run.pipeline.allocation.reservations
    assert run.pipeline.portfolio.cash.balance("USD") == START_CASH - 101 * 1000


def test_what_it_would_have_bought_is_there_for_the_order_beside_it() -> None:
    plan = {1: [(ONE, "9950", MARKET), (TWO, "50", MARKET)]}
    run = _run(plan, GAP)
    assert _held(run) == {"TWO": 50}


def test_the_fee_counts() -> None:
    """Ten thousand at 100 are all the cash, and there is none for the five dollars."""

    flat = {"ONE": [100] * 5, "TWO": [50] * 5}
    run = _run({1: [(ONE, "10000", MARKET)], 3: [(ONE, "9999", MARKET)]}, flat, fee="5")
    assert _held(run) == {"ONE": 9999}
    (_, status, why), _ = _told(run)
    assert status == "cancelled" and "Cannot withdraw 1000005.00 USD" in why


def test_a_package_one_leg_of_which_cannot_be_paid_for_fills_no_leg() -> None:
    closes = {"ONE": [100, 100, 108, 100, 100], "TWO": [50, 50, 50, 50, 50]}
    small = [(ONE, "10", MARKET), (TWO, "10", MARKET)]
    run = _run({2: [(ONE, "5000", MARKET), (TWO, "10000", MARKET)], 4: small}, closes, packed=True)
    assert _held(run) == {"ONE": 10, "TWO": 10}
    first, second = _told(run)[:2]
    assert (first[:2], second[:2]) == ((ONE.asset_id, "cancelled"), (TWO.asset_id, "cancelled"))
    assert "Cannot withdraw" in first[2] and first[2] == second[2]


def test_an_algorithms_child_that_cannot_be_paid_for_is_refused_and_the_rest_goes_on() -> None:
    """Nine thousand in four parts, one of them due the day the price is four times what it was."""

    closes = {"ONE": [100, 100, 100, 400, 100, 100, 100], "TWO": [50] * 7}
    work = AlgorithmAssignment(TWAP(4, Urgency.neutral()), 4 * DAY, D(1))
    plan = ExecutionPlan(by_asset=((ONE.asset_id, work),))
    run = _run({1: [(ONE, "9000", MARKET)]}, closes, execution=plan)
    # What was due that day is caught up with the day after, as whatever a slice left is.
    fills = [(int(fill.quantity), int(fill.price)) for fill in run.pipeline.fills]
    assert fills == [(4500, 100), (4500, 100)]
    assert _held(run) == {"ONE": 9000}


# -- a currency held is a currency that can be sold ----------------------------


class _RoundTrip(KeepsState):
    """Buys euros, and sells them again: all it has, and then what it has not."""

    KEEPS = ("step", "told")

    def __init__(self, pair: str) -> None:
        self.pair, self.step = pair, 0
        self.told: list[str] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        self.step += 1
        size = {1: "100000", 2: "-60000", 3: "-60000", 4: "-40000"}.get(self.step)
        if size is None:
            return ()
        return (Intent(SID, self.pair, D(size), timestamp=event.quote.timestamp),)

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.reason:
            self.told.append(event.reason)
        return ()


@pytest.mark.parametrize("record", [SPOT, FORWARD], ids=["spot", "forward"])
def test_an_account_that_may_not_be_short_sells_a_currency_it_holds(
    record: InstrumentRecord,
) -> None:
    def long_only(config: RunConfig) -> RunConfig:
        pipeline = config.pipeline
        return replace(
            config,
            pipeline=replace(
                pipeline, also_settles=frozenset({"EUR"}), calendars=CALENDARS,
                budget=pipeline.budget.in_currency("USD"),
                allocation_constraints=replace(
                    pipeline.allocation_constraints, allow_shorting=False
                ),
            ),
        )  # fmt: skip

    rate = D("1.09")
    quotes = [
        Quote(record.asset_id, WED + n * 60, rate, rate, D(10**7), D(10**7), "XFXV", "USD")
        for n in range(7)
    ]
    there = FxRate("EUR", "USD", rate, WED - 1, "t")
    back = FxRate("USD", "EUR", 1 / rate, WED - 1, "t")
    run = through_every_driver(
        family(
            [record], quotes, lambda: _RoundTrip(record.asset_id), configure=long_only,
            subscriptions=("quotes", "orders"), schedule=RunSchedule.of(rates=[there, back]),
        )
    )  # fmt: skip
    signed = [
        fill.quantity if fill.side.name == "BUY" else -fill.quantity for fill in run.pipeline.fills
    ]
    assert signed == [100_000, -60_000, -40_000]
    assert run.pipeline.portfolio.cash.balance("EUR") == 0
    strategy: Any = run.pipeline.strategy.strategies[SID].instance
    (why,) = strategy.told
    assert "pays 60000" in why and "by the deal's value date" in why
