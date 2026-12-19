"""A pending debit is paid at its date, by every credit arrived by then (v4.3, ADR-0077 point 8).

Every payment in a currency reads the currency's pending entries along their
dates: added at their settlement instants, their running sum falls lowest at
or after the payment, and that lowest is what they leave it of the cash
settled now. The EUR/USD harness is ``test_fx_booking.py``'s, struck on
Wednesday 2 July 2025: spot is Monday 7 July, the Fourth of July moving it,
three months is Tuesday 7 October and six months Wednesday 7 January. Each
forward selling euros is on a euro line (``test_fx_lines.py``).

* **Paid by credits due the same day**, a debit holds nothing back. A hedge
  cut back buys euros for dollars on 7 October, and its first sale's dollars
  arrive that day: a share's purchase may spend every settled dollar.
* **Due before the credit that would pay it**, a debit holds its whole amount
  back. A spot deal's dollars leave on 7 July, before October's arrive.
* **An FX deal reads its value date's path.** A forward's dollars, due in
  January, are paid by October's: they hold nothing back from a spot deal
  paying in July.
* **A credit still pays nothing before it arrives**, so proceeds not yet
  received are not spent (FUT-015).
* **Buying power reads the same path**, in the base currency, by hand.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

from alphalab.allocation.budget import CapitalBudget
from alphalab.conventions.business_days import Tenor, TenorUnit
from alphalab.core.enums import AssetType
from alphalab.execution.commission import FixedCommission
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxKind, FxTerms
from alphalab.portfolio.engine import PortfolioEngine
from alphalab.runtime.execution_pipeline import (
    ExecutionPipeline,
    ExecutionPipelineResult,
    ExecutionPipelineState,
)
from tests.integration.harness import (
    context_factory,
    permissive_risk_limits,
    pipeline_config,
    quote,
    registry_of,
    running_strategy_state,
)
from tests.integration.test_fx_booking import (
    CALENDARS,
    CASH,
    RATES,
    SPOT,
    THREE_MONTHS,
    WED,
    Trader,
    legs,
)
from tests.integration.test_fx_lines import on_a_line

D = Decimal
#: A share priced in dollars.
DOLLARS = InstrumentRecord("USSH", AssetType.EQUITY, "XFXV", "USD")
#: Euros sold three months forward, owed on a line of a million.
SOLD = on_a_line()
SIX_MONTHS = InstrumentRecord(
    "EURUSD6M",
    AssetType.FOREX,
    "XFXV",
    "USD",
    terms=FxTerms(
        "EUR", "USD", FxKind.FORWARD, replace(THREE_MONTHS, tenor=Tenor(6, TenorUnit.MONTHS))
    ),
)
LATER, LAST = WED + 60, WED + 120


def value_date(day: int, month: int, year: int = 2025) -> float:
    """A value date's first open on the harness's venue: midnight UTC."""

    return datetime(year, month, day, tzinfo=UTC).timestamp()


def pipeline(trader: Trader) -> ExecutionPipelineState:
    """``test_fx_booking.py``'s pipeline, its allocation budget ample: the cash is what binds."""

    base = pipeline_config(
        "S",
        CASH,
        ExecutionSimulator(commission_model=FixedCommission(D("25.00"))),
        permissive_risk_limits(D("10000000")),
    )
    ample = D("10000000")
    config = replace(
        base,
        budget=CapitalBudget(
            global_capital=ample,
            maximum_exposure=ample,
            cash_buffer=D("0"),
            strategy_budgets={"S": ample},
            currency="USD",
        ),
        instruments=registry_of(SOLD, SPOT, SIX_MONTHS, DOLLARS),
        calendars=CALENDARS,
        also_settles=frozenset({"EUR"}),
    )
    return ExecutionPipeline.initialize(config, running_strategy_state("S", trader), 1.0)


def played(
    plan: dict[tuple[float, str], Decimal], marks: list[tuple[InstrumentRecord, float, str]]
) -> tuple[ExecutionPipelineResult, Trader]:
    trader = Trader(plan)
    state = pipeline(trader)
    result = None
    for record, at, mid in marks:
        result = ExecutionPipeline.process_quote(
            state, quote(record.asset_id, at, D(mid)), context_factory, rates=RATES
        )
        state = result.state
    assert result is not None
    return result, trader


def cut_back(shares: str | None) -> tuple[ExecutionPipelineResult, Trader]:
    """A million euros sold forward, 600,000 bought back, then dollar shares at 100."""

    plan = {(WED, SOLD.asset_id): D("-1000000"), (LATER, SOLD.asset_id): D("600000")}
    if shares is not None:
        plan[(LAST, DOLLARS.asset_id)] = D(shares)
    marks = [(SOLD, WED, "1.0912"), (SOLD, LATER, "1.0912"), (DOLLARS, LAST, "100")]
    return played(plan, marks)


def test_a_debit_the_credits_due_the_same_day_pay_holds_no_cash_back() -> None:
    # By hand: 1,091,200.00 dollars arrive on 7 October for the euros sold, less
    # the 25.00 commission; 654,720.00 leave that day for the euros bought back,
    # with 25.00 more. They net to 436,430.00 received: nothing of the settled
    # 2,000,000 is held back, so 19,000 shares at 100 are bought.
    result, trader = cut_back("19000")
    assert trader.rejections == []
    held = result.state.portfolio.positions[DOLLARS.asset_id]
    assert held.quantity == D("19000")
    assert len(legs(result)) == 4
    dollars = PortfolioEngine.cash_position(result.state.portfolio, "USD", LAST)
    assert dollars.unsettled_credits - dollars.unsettled_debits == D("436430.00")
    # Beyond the settled dollars, a purchase is refused: by hand, the book can
    # pay 2,000,000.00 and 20,001 shares cost 2,000,100.
    _, refused = cut_back("20001")
    (reason,) = refused.rejections
    assert "costs 2000100.000000 USD and the book can pay 2000000.00 USD" in reason


def test_a_debit_due_before_the_credit_that_would_pay_it_holds_its_whole_amount_back() -> None:
    # A million euros sold forward for 7 October; 500,000 bought spot for 7 July,
    # paying 545,000.00 dollars and 25.00. The dollars leave in July, before
    # October's arrive: by hand the book can pay 2,000,000 - 545,025.00.
    plan = {
        (WED, SOLD.asset_id): D("-1000000"),
        (LATER, SPOT.asset_id): D("500000"),
        (LAST, DOLLARS.asset_id): D("15000"),
    }
    marks = [(SOLD, WED, "1.0912"), (SPOT, LATER, "1.0900"), (DOLLARS, LAST, "100")]
    result, trader = played(plan, marks)
    (reason,) = trader.rejections
    assert "costs 1500000.000000 USD and the book can pay 1454975.00 USD" in reason
    assert DOLLARS.asset_id not in result.state.portfolio.positions


def test_an_fx_deal_reads_the_path_from_its_own_value_date() -> None:
    # A million euros sold for October: 1,091,175.00 dollars arrive on 7 October.
    # 900,000 bought for January at 1.0950: 985,525.00 leave on 7 January, which
    # October's pay. So a spot deal paying in July may spend every settled
    # dollar: 1,800,000 euros at 1.0900 is 1,962,000.00, within 2,000,000.
    plan = {
        (WED, SOLD.asset_id): D("-1000000"),
        (LATER, SIX_MONTHS.asset_id): D("900000"),
        (LAST, SPOT.asset_id): D("1800000"),
    }
    marks = [(SOLD, WED, "1.0912"), (SIX_MONTHS, LATER, "1.0950"), (SPOT, LAST, "1.0900")]
    result, trader = played(plan, marks)
    assert trader.rejections == []
    assert len(legs(result)) == 6
    # The path never falls below nothing: July's 1,962,025.00 leaves 37,975.00,
    # October brings 1,091,175.00, January takes 985,525.00.
    portfolio = result.state.portfolio
    july, october, january = (
        PortfolioEngine.cash_position(portfolio, "USD", at).settled
        for at in (value_date(7, 7), value_date(7, 10), value_date(7, 1, 2026))
    )
    assert (july, october, january) == (D("37975.00"), D("1129150.00"), D("143625.00"))


def test_a_credit_pays_nothing_before_it_arrives() -> None:
    # October's dollars pay nothing now: the book can pay its settled 2,000,000.
    plan = {(WED, SOLD.asset_id): D("-1000000"), (LAST, DOLLARS.asset_id): D("20001")}
    _, trader = played(plan, [(SOLD, WED, "1.0912"), (DOLLARS, LAST, "100")])
    (reason,) = trader.rejections
    assert "costs 2000100.000000 USD and the book can pay 2000000.00 USD" in reason


def test_buying_power_reads_the_same_path_in_the_base_currency() -> None:
    # After the cut-back hedge, by hand at 1.0900: trade-date cash 2,436,430.00
    # dollars and -400,000 euros (-436,000.00); proceeds not yet received
    # 1,091,175.00 dollars and 600,000 euros (654,000.00); the line owes
    # 1,000,000 euros (1,090,000.00); and the dollars bought back, 654,745.00,
    # are paid by October's. Buying power is the settled 2,000,000.
    result, _ = cut_back(None)
    assert result.state.risk.buying_power == CASH
