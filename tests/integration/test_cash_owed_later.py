"""Cash a pair's line owes only later is there for every payment made before then (V44-F22).

ADR-0077's settled point 6: a leg dealt on a line is owed at its value date, and
every other payment in the currency counts it back until then. Until v4.4 a
purchase and a funded FX deal did, and these did not:

* **a conversion** (:meth:`ExecutionPipeline.convert_cash`), which was refused;
* **a delivery** paid for in cash -- an exercised option's, a package's, a
  forward's -- which was refused as one the account could not pay;
* **a purchase beside a deal still working**. One on a line was taken out of the
  purchase's cash, though once dealt it is counted back. A funded sale of the
  purchase's own currency was not taken out, so both passed, and the second to
  fill stopped the run.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import (
    BacktestEngine,
    BacktestResult,
    RunSchedule,
    ScheduledDelivery,
    ScheduledExercise,
)
from alphalab.common.order_terms import OrderTerms, OrderType, TimeInForce
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxLine
from alphalab.portfolio.corporate_actions import Exercise, ForwardDelivery
from alphalab.portfolio.exceptions import InsufficientFundsError
from alphalab.portfolio.fx import FxRate
from alphalab.risk.limits import MarginLimit
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.execution_pipeline import ExecutionPipeline
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent
from tests.integration import test_advanced_contract_terms as packages
from tests.integration import test_forward_delivery as forwards
from tests.integration import test_option_lifecycle as options
from tests.integration.harness import (
    context_factory,
    quote,
    registry_of,
    running_strategy_state,
)
from tests.integration.test_fx_booking import CALENDARS, CASH, RATES, SPOT, WED, Trader
from tests.integration.test_fx_lines import SHARE as EUROS
from tests.integration.test_fx_lines import on_a_line
from tests.integration.test_pending_cash_by_date import DOLLARS, LATER, euro_book, pipeline

D = Decimal
#: A forward buying euros for dollars owed on a line until October.
ON_CREDIT = on_a_line(FxLine("USD", D("5000000")))
BOTH_WAYS = RATES.with_rate(FxRate("USD", "EUR", D("0.9"), WED, "test"))


# --------------------------------------------------------------------------- #
# A conversion
# --------------------------------------------------------------------------- #


def test_dollars_a_line_owes_only_in_october_can_be_converted_in_july() -> None:
    """2,000,000 dollars held, and 1,091,225.00 of them owed for the euros bought."""

    result, _ = euro_book(
        {(WED, ON_CREDIT.asset_id): D("1000000")}, [(ON_CREDIT, WED, "1.0912")], "0", ON_CREDIT
    )
    state = result.state
    assert state.portfolio.cash.balance("USD") == D("908775.00")
    converted, _ = ExecutionPipeline.convert_cash(state, CASH, "USD", "EUR", BOTH_WAYS, LATER)
    # Every dollar is converted now, and what the line owes is still owed.
    assert converted.portfolio.cash.balance("USD") == D("-1091225.00")
    assert converted.portfolio.cash.balance("EUR") == D("1000000") + D("1800000.00")
    with pytest.raises(InsufficientFundsError):
        ExecutionPipeline.convert_cash(state, CASH + D("0.01"), "USD", "EUR", BOTH_WAYS, LATER)


def test_dollars_a_funded_deal_pays_are_not_there_to_convert() -> None:
    # Bought spot, the euros are paid for: 2,000,000 less 545,025.00.
    result, _ = euro_book({(WED, SPOT.asset_id): D("500000")}, [(SPOT, WED, "1.0900")], "0", SPOT)
    left = D("1454975.00")
    assert result.state.portfolio.cash.balance("USD") == left
    ExecutionPipeline.convert_cash(result.state, left, "USD", "EUR", BOTH_WAYS, LATER)
    with pytest.raises(InsufficientFundsError):
        ExecutionPipeline.convert_cash(
            result.state, left + D("0.01"), "USD", "EUR", BOTH_WAYS, LATER
        )


# --------------------------------------------------------------------------- #
# A delivery
# --------------------------------------------------------------------------- #

EURO = [FxRate("EUR", "USD", D("1"), 1.0, "test")]


def delivered(
    contract: InstrumentRecord,
    contracts: str,
    others: tuple[InstrumentRecord, ...],
    mids: Mapping[str, dict[float, str]],
    schedule: Mapping[str, Any],
    line: InstrumentRecord | None,
    cash: str,
) -> BacktestResult:
    """``contracts`` of ``contract`` held to its delivery, and 20,000 euros bought at 1.0000.

    On ``line``'s own terms; ``None`` buys no euros.
    """

    plan = {(2.0, contract.asset_id): D(contracts)}
    records = (contract, *others)
    prices = dict(mids)
    if line is not None:
        plan[(2.0, line.asset_id)] = D("20000")
        records = (*records, line)
        prices[line.asset_id] = {2.0: "1"}
    configured = options.config(records, {"S": plan}, cash=D(cash))
    pipeline = replace(
        configured.pipeline,
        calendars=CALENDARS,
        also_settles=frozenset({"EUR"}),
        budget=replace(
            configured.pipeline.budget,
            global_capital=D("10000000"),
            maximum_exposure=D("10000000"),
            strategy_budgets={"S": D("10000000")},
            currency="USD",
        ),
    )
    return BacktestEngine.run(
        replace(configured, pipeline=pipeline),
        options.data(prices),
        options.runtime({"S": plan}),
        context_factory,
        schedule=RunSchedule.of(rates=EURO, **schedule),
    )


def exercised(contract: InstrumentRecord) -> dict[str, Any]:
    return {"exercises": [ScheduledExercise(Exercise(contract.asset_id, D("2")), 4.0)]}


OPTION_MIDS = options.series("5", "6", "8", "9")
BETA = packages.BETA
BASKET = packages.BASKET_CALL
CALL = options.AM_CALL
SHARE = options.SHARE
FORWARD = forwards.PHYSICAL_FORWARD


@pytest.mark.parametrize(
    ("contract", "others", "mids", "schedule", "left"),
    [
        # Two calls at 5 are 1,000; 200 shares at the 100 strike are 20,000.
        (
            CALL,
            (SHARE,),
            {SHARE.asset_id: options.SHARE_MIDS, CALL.asset_id: OPTION_MIDS},
            exercised(CALL),
            "4000",
        ),
        # The same, of a package: 20,000 less the 400 of cash it delivers.
        (
            BASKET,
            (SHARE, BETA),
            {
                SHARE.asset_id: options.SHARE_MIDS,
                BETA.asset_id: packages.BETA_MIDS,
                BASKET.asset_id: OPTION_MIDS,
            },
            exercised(BASKET),
            "4400",
        ),
        # Two forwards struck at nothing: 200 shares at the 105 delivery price.
        (
            FORWARD,
            (forwards.SHARE,),
            {forwards.SHARE.asset_id: forwards.SHARE_MIDS, FORWARD.asset_id: forwards.FORWARD_MIDS},
            {
                "deliveries": [
                    ScheduledDelivery(
                        ForwardDelivery(FORWARD.asset_id, D("112")), forwards.DELIVERS
                    )
                ]
            },
            "4000",
        ),
    ],
    ids=["an option", "a package", "a forward"],
)
def test_a_delivery_may_be_paid_with_cash_a_line_owes_later(
    contract: InstrumentRecord,
    others: tuple[InstrumentRecord, ...],
    mids: Mapping[str, dict[float, str]],
    schedule: Mapping[str, Any],
    left: str,
) -> None:
    """Of 25,000 dollars, 20,000 are owed on the line three months on: the delivery comes first."""

    assert contract.asset_id in mids
    alone = delivered(contract, "2", others, mids, schedule, None, "25000")
    assert alone.state.portfolio.cash.balance("USD") == D(left)
    result = delivered(contract, "2", others, mids, schedule, ON_CREDIT, "25000")
    assert result.state.portfolio.cash.balance("USD") == D(left) - D("20000")
    for record in others:
        held, once = (
            run.state.portfolio.positions[record.asset_id].quantity for run in (result, alone)
        )
        assert held == once > 0
    # A dollar short of the cost, the line lends nothing.
    short = D("25000") - D(left) - 1
    with pytest.raises(RuntimeValidationError, match="is financed only when"):
        delivered(contract, "2", others, mids, schedule, ON_CREDIT, str(short))


# --------------------------------------------------------------------------- #
# A purchase beside a deal still working
# --------------------------------------------------------------------------- #


class Waits(Trader):
    """Its first deal waits at a limit; the rest are its plan's."""

    def __init__(self, plan: dict[tuple[float, str], Decimal], limit: str) -> None:
        super().__init__(plan)
        self._limit = D(limit)

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        terms = OrderTerms(OrderType.LIMIT, self._limit, time_in_force=TimeInForce.GTC)
        for intent in super().on_quote(context, event):
            yield replace(intent, terms=terms) if intent.timestamp == WED else intent


def beside(
    working: InstrumentRecord,
    quantity: str,
    limit: str,
    share: InstrumentRecord,
    shares: str,
    euros: str = "0",
    then: str | None = None,
) -> tuple[Any, Trader]:
    """An order resting at ``limit``, then a purchase of ``share`` at 100, then ``working`` at
    ``then``."""

    trader = Waits(
        {(WED, working.asset_id): D(quantity), (LATER, share.asset_id): D(shares)}, limit
    )
    configured = pipeline(trader).config
    # The cash is what binds here, not the notional of what rests.
    wide = replace(configured.risk_limits, margin=MarginLimit(D("100")))
    state = ExecutionPipeline.initialize(
        replace(configured, instruments=registry_of(working, share), risk_limits=wide),
        running_strategy_state("S", trader),
        1.0,
    )
    if D(euros):
        state = ExecutionPipeline.fund(state, D(euros), "EUR", WED, RATES)
    marks = [(working, WED, "1.0900"), (share, LATER, "100")]
    if then is not None:
        marks.append((working, LATER + 60, then))
    result = None
    for record, at, mid in marks:
        result = ExecutionPipeline.process_quote(
            state, quote(record.asset_id, at, D(mid)), context_factory, rates=RATES
        )
        state = result.state
    return result, trader


def test_a_deal_waiting_to_be_owed_on_a_line_takes_nothing_from_a_purchase() -> None:
    """A million euros wait at 1.0500, to be owed in October; 1,900,000 dollars buy shares now."""

    result, trader = beside(ON_CREDIT, "1000000", "1.0500", DOLLARS, "19000")
    assert trader.rejections == []
    assert result.state.portfolio.positions[DOLLARS.asset_id].quantity == D("19000")


def test_euros_a_sale_is_waiting_to_pay_do_not_pay_for_a_share_as_well() -> None:
    """500,000 euros held, and 400,000 of them waiting to be sold at 1.2000.

    So 100,000 may buy shares: a thousand, and not one more.
    """

    _, trader = beside(SPOT, "-400000", "1.2000", EUROS, "1001", euros="500000")
    (reason,) = trader.rejections
    assert "costs 100100.000000 EUR and the book can pay 100000.00" in reason
    result, trader = beside(SPOT, "-400000", "1.2000", EUROS, "1000", euros="500000")
    assert trader.rejections == []
    assert result.state.portfolio.positions[EUROS.asset_id].quantity == D("1000")
    # Then the euro reaches 1.2000 and the sale is paid: 500,000 - 400,000, and the
    # 999 shares with their 25.00 of commission. A thousand and one, which v4.3 took
    # beside it, left 399,875 to pay it with and stopped the run.
    result, _ = beside(SPOT, "-400000", "1.2000", EUROS, "999", euros="500000", then="1.2000")
    assert result.state.portfolio.cash.balance("EUR") == D("75.00")
    result, _ = beside(SPOT, "-400000", "1.2000", EUROS, "1001", euros="500000", then="1.2000")
    assert result.state.portfolio.cash.balance("EUR") == D("100000.00")
