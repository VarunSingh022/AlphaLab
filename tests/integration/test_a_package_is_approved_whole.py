"""A package is asked what its orders would be, and judged as the one trade it is (ADR-0106).

Until v4.5 a package's legs were asked nothing a single order is: a leg sold short shares nobody
had to lend, and a leg bought what the account was being called for (V45-F40). And each was
judged as if the others were not there, though it was documented otherwise: two legs of 60,000
passed on an account of 100,000, and the run stopped at the fill (V45-F41).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import replace
from datetime import time
from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation.budget import CapitalBudget
from alphalab.backtesting import BacktestEngine, RunSchedule
from alphalab.conventions.daycount import DayCount
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.settlement import SettlementBasis, SettlementRule
from alphalab.core.enums import AssetType
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.execution.policy import FillTiming
from alphalab.instrument.borrow import BorrowAvailability, BorrowTerms
from alphalab.instrument.margin import MarginBasis, MarginTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.bar import Bar, TimeFrame
from alphalab.portfolio.fx import FxRate
from alphalab.risk.limits import ExposureLimit, MarginLimit
from alphalab.runtime import VenueCalendars
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy.events import Intent, IntentKind, Leg, PackageRefused
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, family, through_every_driver

D = Decimal
CASH = InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY)
A, B, C = (
    InstrumentRecord(name, AssetType.EQUITY, "XSYN", "USD", economics=CASH) for name in "ABC"
)
type Said = Callable[[float], tuple[Intent, ...]]


def _package(size: int, *legs: tuple[InstrumentRecord, int]) -> Said:
    return lambda at: (
        Intent(
            SID, "PACKAGE", D(size), timestamp=at, kind=IntentKind.PACKAGE,
            legs=tuple(Leg(record.asset_id, D(ratio)) for record, ratio in legs),
        ),
    )  # fmt: skip


def _orders(size: int, *legs: tuple[InstrumentRecord, int]) -> Said:
    return lambda at: tuple(
        Intent(SID, record.asset_id, D(size * ratio), timestamp=at) for record, ratio in legs
    )


class _Says(BaseStrategy):
    """Says each thing of its plan once, at the slice it names, when every asset is priced."""

    def __init__(self, plan: dict[int, Said]) -> None:
        self._plan, self._seen = plan, 0

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        self._seen += 1
        said = self._plan.get(self._seen)
        return () if said is None else said(event.timestamp)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return self._seen

    def restore_state(self, payload: Any, version: int) -> None:
        self._seen = payload


def _account(cash: int, **limits: Any) -> Callable[[RunConfig], RunConfig]:
    budget = 10**7

    def change(config: RunConfig) -> RunConfig:
        held = config.pipeline
        pipeline = replace(
            held,
            starting_cash=D(cash),
            budget=CapitalBudget(D(budget), D(budget), strategy_budgets={SID: D(budget)}),
            risk_limits=replace(held.risk_limits, **limits),
        )
        return replace(config, pipeline=pipeline)

    return change


def _run(
    records: Sequence[InstrumentRecord],
    plan: dict[int, Said],
    change: Callable[[RunConfig], RunConfig],
    prices: Sequence[str] = ("10",) * 6,
) -> RunState:
    data = [
        Bar(r.asset_id, 60.0 * n, *(D(price),) * 4, D(10**7), None, None, TimeFrame.parse("1m"))
        for n, price in enumerate(prices, 1)
        for r in records
    ]
    inputs = family(
        records, data, lambda: _Says(plan), subscriptions=("slices",),
        timing=FillTiming.NEXT_EVENT, configure=change,
    )  # fmt: skip
    run = BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts
    ).run
    return through_every_driver(inputs) if run.pipeline.fills else run


def _bought(run: RunState) -> dict[str, int]:
    held = run.pipeline.portfolio.positions
    names = {r.asset_id: r.symbol for r in (A, B, C)}
    return {names.get(asset, asset): int(p.quantity) for asset, p in held.items()}


def _why(run: RunState) -> list[str]:
    return [e.reason for e in run.pipeline.strategy.events if isinstance(e, PackageRefused)]


# --------------------------------------------------------------------------- #
# V45-F41: judged with the legs before it
# --------------------------------------------------------------------------- #


def test_two_legs_the_cash_cannot_pay_for_together_are_refused_and_the_run_goes_on() -> None:
    """60,000 of each on 100,000: refused when it is asked, where the run stopped at the fill."""

    run = _run((A, B), {1: _package(6000, (A, 1), (B, 1))}, _account(100_000))
    assert not run.pipeline.fills
    (reason,) = _why(run)
    assert f"Risk refused leg {B.asset_id}" in reason or f"Risk refused leg {A.asset_id}" in reason
    within = _run((A, B), {1: _package(5000, (A, 1), (B, 1))}, _account(100_000))
    assert _bought(within) == {"A": 5000, "B": 5000}
    assert within.pipeline.portfolio.cash.available_cash("USD") == 0


@pytest.mark.parametrize(("limit", "placed"), [(119_999, False), (120_000, True)])
def test_a_limit_on_the_book_reads_every_leg(limit: int, placed: bool) -> None:
    """A gross exposure of 120,000: under a limit a dollar below it a package passed whole."""

    gross = _account(1_000_000, exposure=ExposureLimit(D(limit), D(10**9)))
    run = _run((A, B), {1: _package(6000, (A, 1), (B, -1))}, gross)
    assert _bought(run) == ({"A": 6000, "B": -6000} if placed else {})
    # As two orders one after the other are.
    apart = _run((A, B), {1: _orders(6000, (A, 1), (B, -1))}, gross)
    assert len(_bought(apart)) == (2 if placed else 1)


PAIR, OTHER_WAY = ((A, 1), (B, -1)), ((A, -1), (B, 1))
TWO_FOR_ONE, THREE = ((A, 2), (B, -1)), ((A, 1), (B, 1), (C, -1))


@pytest.mark.parametrize(
    ("legs", "limit", "placed"),
    [
        (PAIR, 1, True), (OTHER_WAY, 1, True),  # whichever is named first
        (TWO_FOR_ONE, 9_999, False), (TWO_FOR_ONE, 10_000, True),
        (THREE, 9_999, False), (THREE, 10_000, True),
    ],
)  # fmt: skip
def test_a_limit_on_net_exposure_reads_what_the_legs_come_to(
    legs: tuple[tuple[InstrumentRecord, int], ...], limit: int, placed: bool
) -> None:
    """Ten thousand a leg. A book that is to be neutral was refused every pair (V45-F106)."""

    neutral = _account(1_000_000, exposure=ExposureLimit(D(10**9), D(limit)))
    run = _run((A, B, C), {1: _package(1000, *legs)}, neutral)
    assert _bought(run) == ({r.symbol: 1000 * ratio for r, ratio in legs} if placed else {})
    assert all("Risk refused leg" in reason for reason in _why(run)) and bool(_why(run)) != placed


def test_a_leg_abroad_counts_at_what_it_is_worth_here() -> None:
    """A thousand at 10 dollars bought, and at 10 euros of 1.10 sold: a thousand dollars net."""

    abroad = InstrumentRecord("E", AssetType.EQUITY, "XSYN", "EUR", economics=CASH)

    def account(limit: int) -> Callable[[RunConfig], RunConfig]:
        def change(config: RunConfig) -> RunConfig:
            held = _account(1_000_000, exposure=ExposureLimit(D(10**9), D(limit)))(config)
            budget = held.pipeline.budget.in_currency("USD")
            both = replace(held.pipeline, also_settles=frozenset({"EUR"}), budget=budget)
            return replace(held, pipeline=both)

        return change

    for limit, placed in ((999, False), (1_000, True)):
        data = [
            Bar(r.asset_id, 60.0 * n, *(D(10),) * 4, D(10**7), None, None, TimeFrame.parse("1m"))
            for n in range(1, 5)
            for r in (A, abroad)
        ]
        inputs = family(
            (A, abroad), data, lambda: _Says({1: _package(1000, (A, 1), (abroad, -1))}),
            subscriptions=("slices",), timing=FillTiming.NEXT_EVENT, configure=account(limit),
            schedule=RunSchedule.of(rates=[FxRate("EUR", "USD", D("1.10"), 1.0, "stated")]),
        )  # fmt: skip
        run = inputs.uninterrupted().run
        assert len(run.pipeline.fills) == (2 if placed else 0)


def test_a_pair_is_no_way_round_a_limit_the_book_is_past() -> None:
    """Twenty thousand net under a limit of ten: what leaves it there or nearer is placed."""

    held = {1: _orders(1000, (A, 2))}
    wide = _account(1_000_000, exposure=ExposureLimit(D(10**9), D(20_000)))
    for package, placed in ((PAIR, True), (((B, -1), (C, -1)), True), (((B, 1), (C, 1)), False)):
        run = _run((A, B, C), {**held, 3: _package(1000, *package)}, wide)
        assert bool(_why(run)) != placed


def test_a_fully_invested_book_goes_from_one_holding_to_another() -> None:
    """The sale pays for the purchase that fills with it: refused until v4.5, whatever its order."""

    plan = {1: _orders(10_000, (A, 1)), 3: _package(10_000, (A, -1), (C, 1))}
    run = _run((A, C), plan, _account(100_000))
    assert _bought(run) == {"C": 10_000}
    assert _why(run) == []


def test_the_run_records_each_leg_as_it_always_did_and_nothing_of_the_book_it_imagined() -> None:
    """Two judgements on the book as it stood, which a run saved by v4.4 goes on to record."""

    run = _run((A, B), {1: _package(1000, (A, 1), (B, 1))}, _account(100_000))
    first, second = run.pipeline.risk.history
    assert first.remaining_buying_power == second.remaining_buying_power == D(90_000)
    approved = [e for e in run.pipeline.risk.events if type(e).__name__ == "RiskApproved"]
    assert len(approved) == 2


def test_a_leg_that_stands_only_beside_the_others_is_recorded_as_it_stands_there() -> None:
    """The purchase of a switch: refused on the book as it is, not on the one the sale leaves."""

    plan = {1: _orders(10_000, (A, 1)), 3: _package(10_000, (A, -1), (C, 1))}
    run = _run((A, C), plan, _account(100_000))
    _, sale, purchase = run.pipeline.risk.history
    assert sale.approved and purchase.approved
    assert purchase.remaining_buying_power == 0
    assert not [e for e in run.pipeline.risk.events if type(e).__name__ == "RiskRejected"]


# --------------------------------------------------------------------------- #
# V45-F40: asked what an order is
# --------------------------------------------------------------------------- #


def test_a_short_leg_needs_shares_to_borrow() -> None:
    def lent(units: int) -> InstrumentRecord:
        terms = BorrowAvailability(1.0, D(units), D("0.01"))
        return replace(B, borrow=BorrowTerms((terms,), DayCount.ACT_365_FIXED))

    pair = {1: _package(100, (A, 1), (B, -1))}
    refused = _run((A, lent(99)), pair, _account(100_000))
    assert not refused.pipeline.fills
    assert "99 is available to borrow" in _why(refused)[0]
    assert _bought(_run((A, lent(100)), pair, _account(100_000))) == {"A": 100, "B": -100}


def test_a_leg_does_not_sell_what_was_bought_too_recently() -> None:
    always = MarketCalendar(
        "ALWAYS", "UTC", dict.fromkeys(range(7), (SessionWindow(time(0), time(23, 59)),)),
        frozenset(),
    )  # fmt: skip
    held = replace(B, resale=SettlementRule(SettlementBasis.TRADING_DAYS, 1))

    def dated(config: RunConfig) -> RunConfig:
        pipeline = replace(config.pipeline, calendars=VenueCalendars({"XSYN": always}))
        return _account(100_000)(replace(config, pipeline=pipeline))

    plan = {1: _orders(100, (B, 1)), 3: _package(100, (A, 1), (B, -1))}
    run = _run((A, held), plan, dated)
    assert _bought(run) == {"B": 100}
    assert "bought too recently" in _why(run)[0]


def _future(name: str) -> InstrumentRecord:
    terms = MarginTerms(MarginBasis.PER_CONTRACT, D(5000), D(4000))
    economics = InstrumentEconomics(D(100), SettlementModel.FUTURES_VARIATION)
    return InstrumentRecord(
        name, AssetType.FUTURE, "XSYN", "USD", economics=economics, margin=terms
    )


NEAR, FAR = _future("NEAR"), _future("FAR")
LOOSE = {"margin": MarginLimit(D(1000))}


def test_a_roll_needs_no_more_margin_than_it_frees() -> None:
    """Four contracts of 5,000 on 20,000: rolled whole, though the far leg alone needs as much."""

    plan = {1: _orders(4, (NEAR, 1)), 3: _package(4, (NEAR, -1), (FAR, 1))}
    run = _run((NEAR, FAR), plan, _account(20_000, **LOOSE))
    assert {k: int(p.quantity) for k, p in run.pipeline.portfolio.positions.items()} == {
        FAR.asset_id: 4
    }


def test_a_package_the_margin_cannot_carry_is_refused_whole() -> None:
    plan = {1: _package(2, (NEAR, 1), (FAR, 1))}
    run = _run((NEAR, FAR), plan, _account(20_000, **LOOSE))
    assert len(run.pipeline.fills) == 2
    over = _run((NEAR, FAR), plan, _account(19_999, **LOOSE))
    assert not over.pipeline.fills
    assert len(_why(over)) == 1


def test_a_package_grows_nothing_while_a_margin_call_is_open() -> None:
    """Three contracts of a hundred units on 15,100: down 11, 11,800 is left against 12,000."""

    plan = {1: _orders(3, (NEAR, 1)), 3: _package(1, (NEAR, -1), (FAR, 1))}
    called = _run((NEAR, FAR), plan, _account(15_100, **LOOSE), ("100", "100", "89", "89", "89"))
    assert "below its maintenance margin" in _why(called)[0]
    calm = _run((NEAR, FAR), plan, _account(15_100, **LOOSE), ("100", "100", "91", "91", "91"))
    assert _why(calm) == []
    assert {k: int(p.quantity) for k, p in calm.pipeline.portfolio.positions.items()} == {
        NEAR.asset_id: 2, FAR.asset_id: 1,
    }  # fmt: skip
