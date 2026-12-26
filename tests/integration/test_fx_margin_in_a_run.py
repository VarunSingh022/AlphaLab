"""FX forwards dealt on margin in a run: posted, called, paid, closed out (v4.4, ADR-0085).

By hand throughout. A dealer margins EUR/USD at 5% initially and 3% for
maintenance, beyond a threshold of 10,000 dollars, moving at least 5,000 in
multiples of 1,000. On Wednesday 2 July 2025 the account buys a million euros
three months forward at 1.1000, for Tuesday 7 October, and pays 25.00 of
commission. At each later day's rate:

=========  ======  ===========  ===========  ===========  ========  =======
At         Rate    Loss         Initial      Maintenance  Moved     Posted
=========  ======  ===========  ===========  ===========  ========  =======
2 July     1.1000  25.00        45,025.00    23,025.00    46,000    46,000
15 July    1.0800  20,025.00    64,025.00    42,425.00    --        46,000
30 July    1.0600  40,025.00    83,025.00    61,825.00    38,000    84,000
29 August  1.1200  -19,975.00   26,025.00    3,625.00     -57,000   27,000
8 October  --      settled      --           --           -27,000   0
=========  ======  ===========  ===========  ===========  ========  =======

A requirement is its rate of 1,000,000 euros at the day's rate, plus the loss,
less 10,000. Between the two nothing moves. Below the maintenance one the
difference to the initial one is called for, rounded up; above the initial one
the excess is returned, rounded down.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation.budget import CapitalBudget
from alphalab.allocation.engine import AllocationEngine
from alphalab.backtesting import (
    BacktestEngine,
    BacktestResult,
    Funding,
    MarketDataset,
    PausedReplay,
    ReplayBacktest,
    RunSchedule,
)
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.backtesting.replay_snapshot import restore as restore_replay
from alphalab.backtesting.schedule import DailyAccrual, DailyInterest, ScheduledInterest
from alphalab.backtesting.stress import stressed
from alphalab.common.order_terms import MARKET, OrderTerms, OrderType, TimeInForce
from alphalab.conventions.daycount import DayCount
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.lot import LotSpecification
from alphalab.core.enums import AssetType
from alphalab.execution.commission import FixedCommission
from alphalab.execution.policy import FillTiming
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.instrument.margin import MarginBasis, MarginTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxKind, FxLine, FxTerms
from alphalab.lifecycle import digest_run
from alphalab.oms.order import Order
from alphalab.oms.status import OrderStatus
from alphalab.oms.status import OrderType as OMSOrderType
from alphalab.persistence.serializer import deserialize, serialize
from alphalab.portfolio import (
    BalanceBasis,
    FinancingTier,
    FxCloseOut,
    FxMarginAgreement,
    FxMarginRate,
    FxNetting,
)
from alphalab.portfolio.engine import PortfolioEngine
from alphalab.portfolio.events import CollateralMoved
from alphalab.portfolio.exceptions import InsufficientFundsError
from alphalab.portfolio.fx import FxRate, FxRates
from alphalab.portfolio.settlement import FX_AGREEMENT
from alphalab.portfolio.types import TransactionType
from alphalab.risk import FxMarginCall
from alphalab.risk.events import MarginCall
from alphalab.risk.limits import MarginLimit, OrderSizeLimit, PositionLimit
from alphalab.runtime._pipeline.risk_sync import _sync_risk_from_portfolio
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.execution_pipeline import ExecutionPipeline, margin_position
from alphalab.runtime.run import RunConfig
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.scenario.paths import RateShock, StressScenario
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind, Leg, PackageRefused
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.runtime import create_runtime, register_strategy
from alphalab.strategy.state import RuntimeState
from tests.integration import test_forward_valuation_in_a_run as valued
from tests.integration import test_ndf_settlement as ndf
from tests.integration.harness import (
    backtest_config,
    context_factory,
    permissive_risk_limits,
    quote,
    registry_of,
    running_strategy_state,
)
from tests.integration.test_fx_booking import (
    CALENDARS,
    FORWARD,
    SPOT,
    THREE_MONTHS,
    WED,
    Trader,
    utc,
)

D = Decimal
WIDE = D("100000000")
MILLION = D("1000000")

AGREED = FxMarginAgreement(
    dealer="Dealer",
    currency="USD",
    rates=(FxMarginRate("EUR", "USD", initial=D("0.05"), maintenance=D("0.03")),),
    netting=FxNetting.PAIR,
    threshold=D("10000"),
    dealer_threshold=None,
    minimum_transfer=D("5000"),
    rounding=D("1000"),
    close_out=FxCloseOut.NONE,
)

MID, LATE, HALF, AUG = utc(15, 7), utc(30, 7), utc(15, 8), utc(29, 8)
SEP, OCT, AFTER = utc(15, 9), utc(1, 10), utc(8, 10)

#: The euros of the table above, and a rate it recovers from.
MARKS = {WED: "1.1000", MID: "1.0800", LATE: "1.0600", AUG: "1.1200", AFTER: "1.1200"}
#: Falling until a second call, on 29 August, is more than 100,000 dollars can pay.
FALLING = {
    WED: "1.1000",
    MID: "1.0800",
    LATE: "1.0600",
    HALF: "1.0400",
    AUG: "1.0300",
    SEP: "1.0350",
    OCT: "1.1000",
}
HEDGE = {(WED, FORWARD.asset_id): MILLION}
#: A share priced in dollars.
SHARE = InstrumentRecord("USSH", AssetType.EQUITY, "XFXV", "USD")

type Marks = Mapping[float, str]
#: An instrument and what it is quoted at.
type Priced = tuple[InstrumentRecord, Marks]


def dated(symbol: str, day: date) -> InstrumentRecord:
    """A EUR/USD forward to one outright date."""

    rule = replace(THREE_MONTHS, tenor=None, convention=None, end_of_month=None, outright=day)
    return InstrumentRecord(
        symbol,
        AssetType.FOREX,
        "XFXV",
        "USD",
        terms=FxTerms("EUR", "USD", FxKind.FORWARD, rule),
    )


#: 7 October, the table's own value date.
OCTOBER = dated("EURUSD7OCT", date(2025, 10, 7))


def config(
    cash: str,
    *records: InstrumentRecord,
    agreements: tuple[FxMarginAgreement, ...] = (AGREED,),
    strategies: Sequence[str] = ("S",),
    **changes: Any,
) -> RunConfig:
    """An account of ``cash`` dollars whose budget and risk limits admit any deal here."""

    base = backtest_config(
        "S",
        starting_cash=D(cash),
        simulator=ExecutionSimulator(commission_model=FixedCommission(D("25.00"))),
        risk_limits=replace(permissive_risk_limits(D("10000000")), margin=MarginLimit(WIDE)),
    )
    stated: dict[str, Any] = {
        "account": replace(base.pipeline.account, agreements=agreements),
        "budget": CapitalBudget(
            global_capital=WIDE,
            maximum_exposure=WIDE,
            cash_buffer=D("0"),
            strategy_budgets=dict.fromkeys(strategies, WIDE),
            currency="USD",
        ),
        "instruments": registry_of(*(records or (FORWARD,))),
        "calendars": CALENDARS,
        "also_settles": frozenset({"EUR"}),
        **changes,
    }
    return replace(base, pipeline=replace(base.pipeline, **stated))


def quotes(*priced: Priced) -> MarketDataset:
    every = [
        quote(record.asset_id, at, D(mid)) for record, marks in priced for at, mid in marks.items()
    ]
    return MarketDataset.of("FX", sorted(every, key=lambda q: (q.timestamp, q.asset_id)))


def inputs(euros: Marks, **more: Any) -> RunSchedule:
    """The euro's rate at each instant, and whatever else a run is given."""

    rates = [FxRate("EUR", "USD", D(rate), at, "test") for at, rate in euros.items()]
    return RunSchedule.of(rates=[*rates, *more.pop("rates", ())], **more)


def played(
    cash: str,
    plan: Mapping[tuple[float, str], Decimal] = HEDGE,
    marks: Marks = MARKS,
    *,
    also: Sequence[Priced] = (),
    spot: Marks | None = None,
    trader: Trader | None = None,
    more: Mapping[str, Any] | None = None,
    **stated: Any,
) -> tuple[BacktestResult, Trader]:
    """A run of ``plan`` over the forward at ``marks``, which are the euro's rates as well.

    ``also`` are other instruments' marks, ``spot`` the euro's rate at instants
    the forward is not quoted at, and ``more`` the schedule's other inputs.
    """

    deals = trader or Trader(dict(plan))
    result = BacktestEngine.run(
        config(cash, FORWARD, *(record for record, _ in also), **stated),
        quotes((FORWARD, marks), *also),
        running_strategy_state("S", deals),
        context_factory,
        schedule=inputs({**marks, **(spot or {})}, **(more or {})),
    )
    return result, deals


def moves(result: BacktestResult) -> list[tuple[float, Decimal, Decimal]]:
    """Each transfer: when, how much, and what the dealer then holds."""

    return [
        (e.timestamp, e.amount, e.posted)
        for e in result.state.portfolio.events
        if isinstance(e, CollateralMoved)
    ]


def calls(result: BacktestResult) -> list[FxMarginCall]:
    return [e for e in result.state.risk.events if isinstance(e, FxMarginCall)]


def placed(result: BacktestResult) -> list[Order]:
    """The orders the calls placed."""

    named = {order_id for call in calls(result) for order_id in call.orders}
    return [o for o in result.state.oms.orders.orders() if str(o.order_id.value) in named]


def equity(result: BacktestResult) -> dict[float, Decimal]:
    """Each instant's last equity point, from the first deal's on."""

    points = {p.timestamp: p.total_equity for p in result.state.portfolio_snapshots}
    return {at: value for at, value in points.items() if at >= WED}


def dollars(*amounts: str) -> list[Decimal]:
    return [D(amount) for amount in amounts]


# --------------------------------------------------------------------------- #
# Posted, called and returned
# --------------------------------------------------------------------------- #


def test_a_hedge_ties_up_its_margin_is_called_as_it_loses_and_gets_it_back() -> None:
    result, trader = played("200000")
    assert trader.rejections == [] and len(result.fills) == 1
    assert moves(result) == [
        (WED, D("46000"), D("46000")),
        (LATE, D("38000"), D("84000")),
        (AUG, D("-57000"), D("27000")),
        (AFTER, D("-27000"), D("0")),
    ]
    (call,) = calls(result)
    assert (call.timestamp, call.dealer, call.currency) == (LATE, "Dealer", "USD")
    assert [call.initial_requirement, call.maintenance_requirement] == dollars("83025", "61825")
    assert [call.posted, call.called, call.paid] == dollars("46000", "38000", "38000")
    assert call.orders == ()
    # The ledger says each transfer, and with whom.
    entries = [
        t
        for t in result.state.portfolio.ledger.transactions
        if t.type is TransactionType.COLLATERAL
    ]
    assert [t.quantity for t in entries] == dollars("46000", "38000", "-57000", "-27000")
    assert {t.metadata[FX_AGREEMENT] for t in entries} == {"Dealer"}


def test_posting_spends_nothing_so_the_equity_is_the_forwards_own_profit() -> None:
    margined, _ = played("200000")
    assert equity(margined) == {
        WED: D("199975.00"),
        MID: D("179975.00"),
        LATE: D("159975.00"),
        AUG: D("219975.00"),
        AFTER: D("219975.00"),
    }
    # The same deals owed on a line, which asks for nothing, make the same equity.
    terms = FORWARD.terms
    assert isinstance(terms, FxTerms)
    line = replace(FORWARD, terms=replace(terms, line=FxLine("USD", D("5000000"))))
    owed = BacktestEngine.run(
        config("200000", line, agreements=()),
        quotes((line, MARKS)),
        running_strategy_state("S", Trader({(WED, line.asset_id): MILLION})),
        context_factory,
        schedule=inputs(MARKS),
    )
    assert equity(owed) == equity(margined)
    assert owed.state.portfolio.cash.balances == margined.state.portfolio.cash.balances
    assert owed.state.portfolio.cash.posted == margined.state.portfolio.cash.posted == {}


@pytest.mark.parametrize(
    ("close_out", "offset", "posted", "ends"),
    [
        (FxCloseOut.NONE, None, "46000", "99975.00"),
        (FxCloseOut.REDUCE, "223787", "48000", "85403.84"),
        (FxCloseOut.ALL, "1000000", "56000", "34950.00"),
    ],
)
def test_a_call_the_cash_cannot_pay_is_followed_by_what_the_agreement_states(
    close_out: FxCloseOut, offset: str | None, posted: str, ends: str
) -> None:
    """On 29 August, at 1.0300, the account has 16,000 of the 28,000 called for.

    The requirement is 51,500 + 70,025 - 10,000 = 111,525 against 84,000 posted.
    With the 16,000, 100,000 is posted, which covers a claim of 110,000. The
    claim is 121,525. A euro offset frees 5% of 1.0300, so 11,525 / 0.0515 =
    223,787 euros, rounded up, bring it down. They deal at the forward's next
    quote, 1.0350.
    """

    result, _ = played("100000", marks=FALLING, agreements=(replace(AGREED, close_out=close_out),))
    first, second = calls(result)
    assert (first.timestamp, first.paid) == (LATE, D("38000"))
    assert (second.timestamp, second.called, second.paid) == (AUG, D("28000"), D("16000"))
    assert [second.initial_requirement, second.posted] == dollars("111525", "84000")
    assert len(second.orders) == (0 if offset is None else 1)
    assert moves(result)[:3] == [
        (WED, D("46000"), D("46000")),
        (LATE, D("38000"), D("84000")),
        (AUG, D("16000"), D("100000")),
    ]
    if offset is None:
        assert len(result.fills) == 1
    else:
        (order,) = placed(result)
        assert (order.quantity, order.order_type) == (D(offset), OMSOrderType.MARKET)
        assert (result.fills[1].quantity, result.fills[1].price) == (D(offset), D("1.0350"))
        # Each strategy's own share is what is left of its deal.
        shares = dict(AllocationEngine.shares_of(result.state.allocation, FORWARD.asset_id))
        assert shares.get("S", D("0")) == MILLION - D(offset)
    assert result.state.portfolio.cash.posted == {"Dealer": D(posted)}
    assert equity(result)[OCT] == D(ends)


def test_a_partly_offset_deal_exchanges_its_currencies_all_the_same() -> None:
    """Both deals of a reduced hedge are the dealer's to settle, and are."""

    result, _ = played(
        "100000", marks=FALLING, agreements=(replace(AGREED, close_out=FxCloseOut.REDUCE),)
    )
    cash = result.state.portfolio.cash
    # 1,000,000 bought and 223,787 sold for 231,619.54.
    assert cash.balance("EUR") == D("776213.00")
    assert cash.balance("USD") == D("100000") - D("1100025.00") + D("231619.54") - D("25.00")


MONDAY, TUESDAY = utc(1, 9), utc(2, 9)


def test_one_offset_works_at_a_time_and_cash_that_arrives_still_pays_the_call() -> None:
    """The share is quoted twice between the call and the forward's next quote, at 1.0100.

    The requirement is then 50,500 + 90,025 - 10,000 = 130,525, against the
    100,000 posted, and 31,000 is called for. On Monday there is no cash and an
    offset is working: it is the same call. On Tuesday 20,000 more dollars have
    arrived, and are paid.
    """

    result, _ = played(
        "100000",
        marks={**FALLING, SEP: "1.0100", OCT: "1.0100"},
        also=[(SHARE, {MONDAY: "100", TUESDAY: "100"})],
        spot={MONDAY: "1.0100", TUESDAY: "1.0100"},
        more={"fundings": [Funding(D("20000"), "USD", TUESDAY - 1)]},
        agreements=(replace(AGREED, close_out=FxCloseOut.ALL),),
    )
    assert [(c.timestamp, c.paid, len(c.orders)) for c in calls(result)] == [
        (LATE, D("38000"), 0),
        (AUG, D("16000"), 1),
        (TUESDAY, D("20000"), 0),
    ]
    assert calls(result)[2].called == D("31000")
    assert len(list(result.state.oms.orders.orders())) == 2
    assert [f.quantity for f in result.fills] == [MILLION, MILLION]


def test_a_limit_the_strategy_waits_at_is_no_close_out() -> None:
    """A million euros are for sale at 1.2000 all along, and the unpaid call deals them out."""

    seller = Patient({**HEDGE, (MID, FORWARD.asset_id): -MILLION}, {MID: "1.2000"})
    result, _ = played(
        "100000",
        marks=FALLING,
        trader=seller,
        agreements=(replace(AGREED, close_out=FxCloseOut.ALL),),
    )
    (order,) = placed(result)
    assert (order.quantity, order.order_type) == (MILLION, OMSOrderType.MARKET)
    assert [f.price for f in result.fills] == dollars("1.1000", "1.0350")


def test_an_order_that_adds_to_the_deals_is_no_close_out() -> None:
    """Every order here deals at its instrument's next quote, so 100,000 more still wait.

    At 1.0200 the requirement is 51,000 + 80,025 - 10,000 = 121,025, against
    46,000 posted; there are 54,000 of the 76,000 called for.
    """

    soon = WED + 60
    result, _ = played(
        "100000",
        {**HEDGE, (MID, FORWARD.asset_id): D("100000")},
        {WED: "1.1000", soon: "1.1000", MID: "1.1000", AUG: "1.0200"},
        also=[(SHARE, {LATE: "100"})],
        spot={LATE: "1.0200"},
        fill_timing=FillTiming.NEXT_EVENT,
        agreements=(replace(AGREED, close_out=FxCloseOut.ALL),),
    )
    unpaid = calls(result)[0]
    assert (unpaid.timestamp, unpaid.called, unpaid.paid) == (LATE, D("76000"), D("54000"))
    assert len(unpaid.orders) == 1
    assert [o.quantity for o in placed(result)][:1] == [MILLION]


def test_reducing_takes_the_pairs_in_the_agreements_order_and_only_what_is_left() -> None:
    """200,000 euros at 1.1000 and a million pounds at 1.3000, at 5% and no threshold.

    11,000 and 65,000, and 50.00 of commission, are posted: 76,050 of 100,000.
    With the pound at 1.2500 the dealer claims 11,000 + 62,500 + 50,050, and the
    23,950 left leave it 23,550 short. The euros free 0.0550 each, 11,000 in all;
    the pounds 0.0625, so 200,800 of them free the other 12,550.
    """

    both = replace(
        STERLING,
        rates=(AGREED.rates[0], STERLING.rates[0]),
        close_out=FxCloseOut.REDUCE,
    )
    pounds = [
        FxRate("GBP", "USD", D(rate), at, "test")
        for at, rate in ((WED, "1.3000"), (LATE, "1.2500"))
    ]
    result, trader = played(
        "100000",
        {(WED, FORWARD.asset_id): D("200000"), (WED, POUND.asset_id): MILLION},
        {WED: "1.1000", LATE: "1.1000", AUG: "1.1000"},
        also=[(POUND, {WED: "1.3000", AUG: "1.2500"})],
        more={"rates": pounds},
        agreements=(both,),
        also_settles=frozenset({"EUR", "GBP"}),
    )
    assert trader.rejections == []
    (call,) = calls(result)
    assert [call.posted, call.called, call.paid] == dollars("76050", "47500", "23950")
    assert {o.asset_id: o.quantity for o in placed(result)} == {
        FORWARD.asset_id: D("200000"),
        POUND.asset_id: D("200800"),
    }


def test_a_step_returns_the_orders_its_calls_placed() -> None:
    state = ExecutionPipeline.initialize(
        config("60000", agreements=(replace(AGREED, close_out=FxCloseOut.ALL),)).pipeline,
        running_strategy_state("S", Trader(dict(HEDGE))),
        1.0,
    )
    returned = []
    for at, rate in ((WED, "1.1000"), (LATE, "1.0600")):
        step = ExecutionPipeline.process_quote(
            state,
            quote(FORWARD.asset_id, at, D(rate)),
            context_factory,
            rates=FxRates.of([FxRate("EUR", "USD", D(rate), at, "test")]),
        )
        state = step.state
        returned.append(step.oms_orders)
    (dealt,), (offset,) = returned
    (call,) = [e for e in state.risk.events if isinstance(e, FxMarginCall)]
    assert call.orders == (str(offset.order_id.value),) and offset.quantity == dealt.quantity


def test_an_offset_risk_refuses_leaves_the_call_recorded_and_is_asked_again() -> None:
    """Two deals of 500,000, and no position over 900,000: one offset of a million cannot pass."""

    limits = permissive_risk_limits()
    result, _ = played(
        "100000",
        {(WED, FORWARD.asset_id): MILLION / 2, (WED + 60, FORWARD.asset_id): MILLION / 2},
        {**FALLING, WED + 60: "1.1000", SEP: "1.0100", OCT: "1.0100"},
        agreements=(replace(AGREED, close_out=FxCloseOut.ALL),),
        risk_limits=replace(
            limits,
            margin=MarginLimit(WIDE),
            order_size=OrderSizeLimit(WIDE, WIDE),
            position=PositionLimit(D("900000"), WIDE),
        ),
    )
    unpaid = [c for c in calls(result) if c.paid < c.called]
    assert [c.timestamp for c in unpaid] == [AUG, SEP, OCT]
    assert all(c.orders == () for c in unpaid)
    assert len(result.fills) == 2
    refused = {v.rule for d in result.state.risk.history for v in d.violations}
    assert refused == {"PositionLimit"}


def test_an_offset_over_the_largest_order_is_dealt_at_the_calls_after() -> None:
    """The same deals on 104,000, and no order over 500,000: half goes with each call.

    At par the halves have lost 50,000 each. With three commissions and what the second
    still ties up, 25,000 at first and 15,000 to keep, less 10,000, that is more than there
    is. Until v4.4's release every call was refused whole, and the deals stood (V44-F54).
    """

    result, _ = played(
        "104000",
        {(WED, FORWARD.asset_id): MILLION / 2, (WED + 60, FORWARD.asset_id): MILLION / 2},
        {**FALLING, WED + 60: "1.1000", SEP: "1.0000", OCT: "1.0000"},
        agreements=(replace(AGREED, close_out=FxCloseOut.ALL),),
        risk_limits=replace(
            permissive_risk_limits(),
            margin=MarginLimit(WIDE),
            order_size=OrderSizeLimit(MILLION / 2, WIDE),
        ),
    )
    unpaid = [c for c in calls(result) if c.paid < c.called]
    assert [(c.timestamp, len(c.orders)) for c in unpaid] == [(AUG, 1), (SEP, 1)]
    assert unpaid[1].initial_requirement == D("115075")
    assert [(o.quantity, o.status) for o in placed(result)] == [
        (MILLION / 2, OrderStatus.FILLED),
        (MILLION / 2, OrderStatus.FILLED),
    ]
    assert [(f.filled_at, f.price) for f in result.fills[2:]] == [
        (SEP, D("1.0000")),
        (OCT, D("1.0000")),
    ]
    assert all(d.approved for d in result.state.risk.history)


@pytest.mark.parametrize(
    ("traded_in", "pounds"),
    [
        (None, "200800"),
        ({"lot": LotSpecification(D("50000"), D("50000"))}, "250000"),
        ({"lot": LotSpecification(D("1000"), D("300000"))}, "300000"),
        ({"minimum_notional": D("500000")}, "384616"),
    ],
    ids=["any", "lots", "least", "worth"],
)
def test_an_offset_is_one_its_instrument_trades(
    traded_in: Mapping[str, Any] | None, pounds: str
) -> None:
    """Of a million pounds 200,800 would do. 500,000 dollars are worth 384,616 at the last quote."""

    pound = POUND
    if traded_in is not None:
        stated = InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY, **traded_in)
        pound = replace(POUND, economics=stated)
    both = replace(
        STERLING, rates=(AGREED.rates[0], STERLING.rates[0]), close_out=FxCloseOut.REDUCE
    )
    rates = [
        FxRate("GBP", "USD", D(rate), at, "test")
        for at, rate in ((WED, "1.3000"), (LATE, "1.2500"))
    ]
    result, trader = played(
        "100000",
        {(WED, FORWARD.asset_id): D("200000"), (WED, pound.asset_id): MILLION},
        {WED: "1.1000", LATE: "1.1000", AUG: "1.1000"},
        also=[(pound, {WED: "1.3000", AUG: "1.2500"})],
        more={"rates": rates},
        agreements=(both,),
        also_settles=frozenset({"EUR", "GBP"}),
    )
    assert trader.rejections == []
    assert {o.asset_id: o.quantity for o in placed(result)} == {
        FORWARD.asset_id: D("200000"),
        pound.asset_id: D(pounds),
    }


def test_deals_two_strategies_share_are_offset_as_one_order_in_the_instruments_lots() -> None:
    """Half a million each, in lots of a million: neither has one to sell on its own."""

    lots = InstrumentEconomics(
        D(1), SettlementModel.CASH_EQUITY, lot=LotSpecification(MILLION, MILLION)
    )
    forward = replace(FORWARD, economics=lots)
    marks = {WED: "1.1000", MID: "1.0800", LATE: "1.0600", AUG: "1.0600"}
    result = BacktestEngine.run(
        config(
            "60000",
            forward,
            agreements=(replace(AGREED, close_out=FxCloseOut.ALL),),
            strategies=("A", "B"),
        ),
        quotes((forward, marks)),
        several({sid: {(WED, forward.asset_id): MILLION / 2} for sid in ("A", "B")}),
        context_factory,
        schedule=inputs(marks),
    )
    (offset,) = placed(result)
    assert (offset.quantity, offset.status) == (MILLION, OrderStatus.FILLED)
    dealt = result.state.trade_records[-1]
    assert {c.strategy_id: c.quantity for c in dealt.contributions} == {
        "A": -MILLION / 2,
        "B": -MILLION / 2,
    }


class Rolls(Trader):
    """Asks at one instant to sell its forward and buy another date's, both or neither."""

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at, asset = event.quote.timestamp, event.quote.asset_id
        if (at, asset) != (MID, FORWARD.asset_id):
            return super().on_quote(context, event)
        legs = (Leg(FORWARD.asset_id, D(-1)), Leg(OCTOBER.asset_id, D(1)))
        terms = OrderTerms(time_in_force=TimeInForce.GTC)
        return (
            Intent(
                "S", "ROLL", MILLION, timestamp=at, kind=IntentKind.PACKAGE, legs=legs, terms=terms
            ),
        )


def test_a_roll_waiting_for_its_other_leg_puts_a_close_out_off_for_one_instant() -> None:
    """October is not quoted again, so the roll never deals. It might have, on 29 August."""

    result, _ = played(
        "100000",
        marks={**FALLING, SEP: "1.0100", OCT: "1.0100"},
        also=[(OCTOBER, {WED: "1.1000"})],
        trader=Rolls(dict(HEDGE)),
        agreements=(replace(AGREED, close_out=FxCloseOut.ALL),),
    )
    unpaid = [(c.timestamp, len(c.orders)) for c in calls(result) if c.paid < c.called]
    assert unpaid[:2] == [(AUG, 0), (SEP, 1)]
    (offset,) = placed(result)
    assert (offset.quantity, offset.status) == (MILLION, OrderStatus.FILLED)
    assert [f.filled_at for f in result.fills] == [WED, OCT]


# --------------------------------------------------------------------------- #
# What an order may take on
# --------------------------------------------------------------------------- #


def test_an_order_the_account_could_not_margin_is_refused_before_it_exists() -> None:
    # 1,000,000 x 1.1000 x 5% less 10,000 is 45,000.
    result, trader = played("44999")
    (reason,) = trader.rejections
    assert "raise the margin Dealer requires, for a call of 45000 USD" in reason
    assert "the book can post 44999.00 USD" in reason and "Fund the currency first" in reason
    assert not list(result.state.oms.orders.orders()) and moves(result) == []
    assert result.state.portfolio.unsettled == ()
    # One dollar more margins it. Its commission makes 45,025, and 46,000 to post:
    # what there is, is posted, and nothing is called for above the maintenance.
    result, trader = played("45000", marks={WED: "1.1000"})
    assert trader.rejections == [] and calls(result) == []
    assert moves(result) == [(WED, D("45000"), D("45000"))]


def test_what_a_waiting_purchase_would_lend_margins_no_deal() -> None:
    """A dealer is posted cash. A purchase on margin takes 60,000 of 100,000, and lends half.

    45,000 are asked for a million euros, and 40,000 would be left.
    """

    levered = replace(
        SHARE,
        margin=MarginTerms(MarginBasis.VALUE_RATE, D("0.5"), D("0.3"), purchase_on_margin=True),
    )
    trader = Patient(
        {(WED, levered.asset_id): D("600"), (WED + 60, FORWARD.asset_id): MILLION}, {WED: "100"}
    )
    result, _ = played(
        "100000",
        marks={WED + 60: "1.1000"},
        spot={WED: "1.1000"},
        also=[(levered, {WED: "101"})],
        trader=trader,
    )
    (reason,) = trader.rejections
    assert "for a call of 45000 USD, and the book can post 40000.0" in reason
    assert result.fills == ()


def test_a_smaller_deal_the_same_cash_can_margin_is_dealt() -> None:
    # 800,000 x 1.1000 x 5% + 25 - 10,000 = 34,025.
    plan = {(WED, FORWARD.asset_id): D("800000")}
    result, trader = played("40000", plan, {WED: "1.1000"})
    assert trader.rejections == []
    assert moves(result) == [(WED, D("35000"), D("35000"))]
    assert result.state.risk.buying_power == D("5000.00")


@pytest.mark.parametrize(
    ("quantity", "posted"),
    [("-400000", "87000"), ("-2000000", "100000"), ("-2100000", None), ("100000", None)],
    ids=["reduces", "turns it round", "beyond it, the other way", "adds"],
)
def test_a_book_with_no_cash_left_can_always_deal_its_way_out(
    quantity: str, posted: str | None
) -> None:
    """On 15 September every dollar is posted. Only what raises the requirement is refused.

    400,000 euros sold leave 600,000: 31,050 + 65,050 - 10,000 = 86,100, and
    13,000 of the 13,900 beyond it is returned.
    """

    plan = {**HEDGE, (SEP, FORWARD.asset_id): D(quantity)}
    result, trader = played("100000", plan, {at: FALLING[at] for at in (WED, LATE, AUG, SEP)})
    assert result.state.portfolio.cash.posted == {"Dealer": D(posted or "100000")}
    assert len(result.fills) == (1 if posted is None else 2)
    assert ["can post 0" in r for r in trader.rejections] == [True] * (posted is None)


class Patient(Trader):
    """Follows its plan, waiting at a limit at the instants that state one."""

    def __init__(
        self, plan: dict[tuple[float, str], Decimal], limits: Mapping[float, str] | None = None
    ) -> None:
        super().__init__(plan)
        self._limits = {WED: "1.0700"} if limits is None else limits

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        for intent in super().on_quote(context, event):
            limit = self._limits.get(event.quote.timestamp)
            if limit is not None:
                terms = OrderTerms(OrderType.LIMIT, D(limit), time_in_force=TimeInForce.GTC)
                intent = replace(intent, terms=terms)
            yield intent


@pytest.mark.parametrize(
    ("side", "refused"), [("1", True), ("-1", False)], ids=["the same way", "against it"]
)
def test_an_order_working_is_margined_as_if_dealt(side: str, refused: bool) -> None:
    """A million euros wait at 1.0700. With another million, 110,000 - 10,000 would be required.

    Of 60,000 dollars. A sale is not refused: it would leave a million either way.
    """

    plan = {**HEDGE, (WED + 60, FORWARD.asset_id): MILLION * D(side)}
    result, trader = played(
        "60000", marks={WED: "1.1000", WED + 60: "1.1000"}, trader=Patient(plan)
    )
    assert ["for a call of 100000 USD" in r for r in trader.rejections] == [True] * refused
    assert len(result.fills) == (0 if refused else 1)


def test_a_deal_leaves_an_order_waiting_for_shares_its_cash() -> None:
    """600 shares wait at 95 dollars, and at 90: 43,000 of 100,000 are left, and 46,000.

    The deal needs 45,000.
    """

    early = WED - 60
    plan = {(early, SHARE.asset_id): D("600"), **HEDGE}
    shares = [(SHARE, {early: "100"})]
    for limit, dealt in (("95", False), ("90", True)):
        result, trader = played(
            "100000", marks={WED: "1.1000"}, also=shares, trader=Patient(plan, {early: limit})
        )
        assert len(result.fills) == dealt
        assert ["can post 43000.0" in r for r in trader.rejections] == [True] * (not dealt)


def test_an_order_that_waits_posts_its_margin_when_it_deals() -> None:
    # It fills on 30 July at 1.0700, the euro at 1.0600: 53,000 + 10,025 - 10,000.
    result, _ = played("60000", marks={WED: "1.1000", LATE: "1.0600"}, trader=Patient(dict(HEDGE)))
    assert [f.price for f in result.fills] == [D("1.0700")]
    assert moves(result) == [(LATE, D("54000"), D("54000"))]


def test_a_deal_struck_far_from_the_market_is_called_for_at_once() -> None:
    """Decided on 2 July and dealt on 15 July at 1.1500, with the euro at 1.0800.

    The requirement is 54,000 + 70,025 - 10,000 = 114,025, and at maintenance
    92,425: 80,000 is posted at the deal, and 35,000 more is called for.
    """

    result, _ = played(
        "80000",
        marks={WED: "1.1000", MID: "1.1500"},
        spot={MID: "1.0800"},
        fill_timing=FillTiming.NEXT_EVENT,
    )
    assert moves(result) == [(MID, D("80000"), D("80000"))]
    (call,) = calls(result)
    assert (call.timestamp, call.called, call.paid) == (MID, D("35000"), D("0"))


# --------------------------------------------------------------------------- #
# Everything else the cash pays
# --------------------------------------------------------------------------- #

BEFORE = LATE - 60


@pytest.mark.parametrize(
    ("record", "mid", "quantity", "why"),
    [
        (SHARE, "100", "1161", "The purchase costs 116100.000000 USD and the book can pay 116000"),
        (SPOT, "1.0600", "109434", "pays 116000.0400000000 USD, and the book can pay 116000.00"),
        (SHARE, "100", "1159", None),
    ],
    ids=["shares", "a funded spot deal", "within what is left"],
)
def test_any_other_payment_leaves_the_dealer_what_it_is_about_to_call_for(
    record: InstrumentRecord, mid: str, quantity: str, why: str | None
) -> None:
    """At 1.0600 the dealer is owed 38,000 more, before the step has ended.

    Of 200,000 dollars 46,000 is posted, so another payment may take 116,000.
    """

    result, trader = played(
        "200000",
        {**HEDGE, (BEFORE, record.asset_id): D(quantity)},
        {WED: "1.1000", LATE: "1.0600"},
        also=[(record, {BEFORE: mid})],
        spot={BEFORE: "1.0600"},
    )
    assert [why in r for r in trader.rejections if why] == ([True] if why else [])
    assert len(result.fills) == (1 if why else 2)
    (call,) = calls(result)
    assert (call.timestamp, call.called, call.paid) == (BEFORE, D("38000"), D("38000"))


def test_a_call_in_dollars_holds_back_no_euros() -> None:
    """The same 38,000 dollars are about to be called for, and 100,000 euros are all there."""

    result, trader = played(
        "200000",
        {**HEDGE, (BEFORE, SPOT.asset_id): D("-100000")},
        {WED: "1.1000", LATE: "1.0600"},
        also=[(SPOT, {BEFORE: "1.0600"})],
        spot={BEFORE: "1.0600"},
        more={"fundings": [Funding(D("100000"), "EUR", WED + 1)]},
    )
    assert trader.rejections == [] and len(result.fills) == 2


@pytest.mark.parametrize("sides", [1, 2], ids=["to buy", "to buy, and as many to sell"])
def test_a_purchase_leaves_a_waiting_deal_the_margin_it_may_need(sides: int) -> None:
    """A million euros wait at 1.0700, and then a million more, to be sold at 1.1500.

    Either deals without the other, so 45,000 of 100,000 dollars may margin them:
    neither nothing, as if the two would offset, nor the 1,070,000 the euros cost.
    """

    last = WED + 120
    plan = {**HEDGE, (WED + 60, FORWARD.asset_id): -MILLION}
    marks = dict.fromkeys((WED, WED + 60)[:sides], "1.1000")
    for shares, bought in (("551", False), ("550", True)):
        waiting = Patient(
            {**plan, (last, SHARE.asset_id): D(shares)}, {WED: "1.0700", WED + 60: "1.1500"}
        )
        result, trader = played(
            "100000", marks=marks, also=[(SHARE, {last: "100"})], trader=waiting
        )
        assert [f.asset_id for f in result.fills] == [SHARE.asset_id] * bought
        assert ["can pay 55000.00 USD" in r for r in trader.rejections] == [True] * (not bought)


def test_cash_a_margined_forward_owes_only_in_october_is_there_until_then() -> None:
    """The deal's 1,100,025 dollars are out of trade-date cash, and not yet paid.

    So all but what is posted can be converted, and no more.
    """

    table = FxRates.of(
        [FxRate("EUR", "USD", D("1.1"), WED, "t"), FxRate("USD", "EUR", D("0.9"), WED, "t")]
    )
    result, _ = played("200000", marks={WED: "1.1000"})
    state = result.state
    moved, _ = ExecutionPipeline.convert_cash(state, D("154000"), "USD", "EUR", table, WED + 1)
    assert moved.portfolio.cash.balance("EUR") == MILLION + D("138600.00")
    assert moved.portfolio.cash.balance("USD") == D("-900025.00") - D("154000.00")
    with pytest.raises(InsufficientFundsError):
        ExecutionPipeline.convert_cash(state, D("154000.01"), "USD", "EUR", table, WED + 1)


def test_buying_power_is_without_what_is_posted_and_with_what_is_not_yet_paid() -> None:
    result, _ = played("200000", marks={WED: "1.1000"})
    assert result.state.risk.buying_power == D("154000.00")
    assert result.state.portfolio.cash.available_cash("USD") == D("-900025.00") - D("46000")


def test_what_is_posted_is_out_of_buying_power_with_every_deal_settled_too() -> None:
    """A fill clears the settled deal, and only the step's end returns what margined it."""

    configured = config("200000").pipeline
    started = ExecutionPipeline.initialize(configured, running_strategy_state("S", Trader({})), 1.0)
    posted = PortfolioEngine.move_collateral(started.portfolio, AGREED, D("46000"), WED)
    assert posted.unsettled == ()
    synced = _sync_risk_from_portfolio(
        started.risk, posted, configured.instruments, FxRates.of([]), as_of=WED
    )
    assert synced.buying_power == D("154000.00")


def test_a_dealer_that_posts_its_side_leaves_cash_the_account_may_use() -> None:
    """At 1.2000 the deal has made 99,975, and the dealer's threshold is 10,000 too.

    60,000 - 99,975 + 10,000 = -29,975: the 46,000 comes back, and 29,000 of the
    dealer's with it. Back at 1.1000 the account returns both.
    """

    both = replace(AGREED, dealer_threshold=D("10000"))
    marks = {WED: "1.1000", MID: "1.2000"}
    result, _ = played("200000", marks=marks, agreements=(both,))
    assert moves(result)[-1] == (MID, D("-75000"), D("-29000"))
    assert result.state.risk.buying_power == D("229000.00")
    result, _ = played("200000", marks={**marks, LATE: "1.1000"}, agreements=(both,))
    assert moves(result)[-1] == (LATE, D("75000"), D("46000"))
    assert [(c.called, c.paid) for c in calls(result)] == [(D("75000"), D("75000"))]


BORROWED = InstrumentRecord(
    "ACME",
    AssetType.EQUITY,
    "XFXV",
    "USD",
    margin=MarginTerms(MarginBasis.VALUE_RATE, D("1"), D("1")),
)


def test_what_a_dealer_holds_is_not_the_brokers_to_count() -> None:
    """1,200 shares sold short at 100 need 120,000 of the account's own equity.

    200,000 less 25.00 of commission less the dealer's 46,000 covers it. On 30
    July the dealer takes 38,000 more, and 115,975 does not. The forward's own
    loss is the dealer's to margin, and is not counted twice.
    """

    marks = {WED: "1.1000", LATE: "1.0600"}
    result, _ = played(
        "200000",
        {**HEDGE, (WED, BORROWED.asset_id): D("-1200")},
        marks,
        also=[(BORROWED, dict.fromkeys(marks, "100"))],
    )
    broker = [e for e in result.state.risk.events if isinstance(e, MarginCall)]
    assert [(e.timestamp, e.equity) for e in broker] == [(LATE, D("115975.00"))]
    assert broker[0].maintenance_requirement == D("120000.00")
    (dealer,) = calls(result)
    assert (dealer.timestamp, dealer.paid) == (LATE, D("38000"))
    late = FxRates.of([FxRate("EUR", "USD", D("1.0600"), LATE, "test")])
    margin = margin_position(result.state, late, LATE)
    assert margin is not None and margin.equity == D("115975.00")
    # Its net asset value is 159,950.00: the difference is the deal and its margin.
    assert equity(result)[LATE] == D("159950.00")


@pytest.mark.parametrize(
    ("quantity", "dealt"), [("-400000", True), ("100000", False)], ids=["offsets", "adds"]
)
def test_short_of_its_brokers_margin_an_account_may_offset_a_forward_and_add_none(
    quantity: str, dealt: bool
) -> None:
    """The 30 July breach of the test above still stands a minute later."""

    after = LATE + 60
    result, trader = played(
        "200000",
        {
            **HEDGE,
            (WED, BORROWED.asset_id): D("-1200"),
            (after, FORWARD.asset_id): D(quantity),
        },
        {WED: "1.1000", LATE: "1.0600", after: "1.0600"},
        also=[(BORROWED, {WED: "100", LATE: "100"})],
    )
    assert [f.asset_id == FORWARD.asset_id for f in result.fills].count(True) == 1 + dealt
    assert ["below its maintenance margin" in r for r in trader.rejections] == [True] * (not dealt)


TEN_DAYS = (date(2025, 7, 3), date(2025, 7, 13))
#: 3.6% a year on any debit.
TIERS = (FinancingTier(None, D("0.036")),)


@pytest.mark.parametrize(
    ("basis", "paid"),
    [
        (BalanceBasis.SETTLED, "154.00"),  # 200,000 less the 46,000 posted
        (BalanceBasis.COLLATERAL, "46.00"),
        (BalanceBasis.TRADE_DATE, "-946.02"),  # less the 1,100,025 owed in October too
    ],
)
def test_interest_is_on_the_cash_kept_or_on_the_cash_posted(basis: BalanceBasis, paid: str) -> None:
    """Ten days at 3.6% on 360: a thousandth of the balance."""

    period = ScheduledInterest(
        "USD",
        *TEN_DAYS,
        utc(13, 7),
        DayCount.ACT_360,
        TIERS,
        D("0.036"),
        basis=basis,
    )
    result, _ = played("200000", marks={WED: "1.1000", MID: "1.1000"}, more={"interest": [period]})
    interest = [
        t.quantity
        for t in result.state.portfolio.ledger.transactions
        if t.type is TransactionType.INTEREST
    ]
    assert interest == [D(paid)]


def test_interest_accrued_daily_follows_what_is_posted_each_day() -> None:
    # 46,000 on 29 July and 84,000 on the 30th and the 31st, at 0.01% a day.
    period = ScheduledInterest(
        "USD",
        date(2025, 7, 29),
        date(2025, 8, 1),
        utc(1, 8, 0),
        DayCount.ACT_360,
        TIERS,
        D("0.036"),
        basis=BalanceBasis.COLLATERAL,
    )
    daily = DailyInterest(period, DailyAccrual("UTC", time(17, 0)))
    result, _ = played("200000", more={"interest": [daily]})
    interest = [
        t.quantity
        for t in result.state.portfolio.ledger.transactions
        if t.type is TransactionType.INTEREST
    ]
    assert interest == [D("4.60") + D("8.40") + D("8.40")]


# --------------------------------------------------------------------------- #
# What offsets what
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("netting", "posted"), [(FxNetting.PAIR, "11000"), (FxNetting.VALUE_DATE, "119000")]
)
def test_deals_for_two_dates_offset_only_where_the_agreement_nets_the_pair(
    netting: FxNetting, posted: str
) -> None:
    """A million bought for 7 October and, on 15 July at 1.0800, sold for 17 October.

    The two have lost 20,050 between them. Netted, that is all the dealer claims:
    10,050 beyond the threshold, of the 46,000 posted, and 35,000 is returned.
    Date by date it claims 5% of each, 108,000, as well: 118,050.
    """

    plan = {**HEDGE, (MID, FORWARD.asset_id): -MILLION}
    result, _ = played(
        "200000",
        plan,
        {WED: "1.1000", MID: "1.0800"},
        agreements=(replace(AGREED, netting=netting),),
    )
    assert result.state.portfolio.cash.posted == {"Dealer": D(posted)}


APART = replace(AGREED, netting=FxNetting.VALUE_DATE, close_out=FxCloseOut.ALL)
#: Two instruments that deal to 7 October, by asset id.
TWINS = sorted((OCTOBER, dated("EURUSD7OCTB", date(2025, 10, 7))), key=lambda r: r.asset_id)


@pytest.mark.parametrize(
    ("also", "offset"),
    [
        ([(TWINS[0], {}), (TWINS[1], {AUG - 60: "1.0300", SEP: "1.0350"})], True),
        ([(TWINS[0], {})], False),
        ([], False),
    ],
    ids=["the second is priced", "never priced", "not declared"],
)
def test_a_date_netted_apart_is_offset_only_in_a_priced_instrument_that_deals_to_it(
    also: Sequence[Priced], offset: bool
) -> None:
    """By 29 August three months forward is 2 December: only an outright 7 October offsets it."""

    result, trader = played(
        "100000", marks=FALLING, also=also, spot={AUG - 60: "1.0400"}, agreements=(APART,)
    )
    assert trader.rejections == []
    second = calls(result)[1]
    assert (second.timestamp, second.called, second.paid) == (AUG, D("28000"), D("16000"))
    assert len(second.orders) == offset
    assert [f.asset_id for f in result.fills[1:]] == [TWINS[1].asset_id] * offset


def test_a_spot_deal_offsets_no_forward_though_it_settles_the_same_day() -> None:
    """On Friday 3 October spot is for Tuesday the 7th, the forward's date, and is paid for.

    38,000 is called for, and there is 14,000. Nothing else deals to the 7th.
    """

    result, _ = played(
        "60000",
        marks={WED: "1.1000"},
        also=[(SPOT, {ROLL: "1.0600", ROLL + 60: "1.0600"})],
        spot={ROLL: "1.0600"},
        agreements=(APART,),
    )
    (first, again) = calls(result)
    assert (first.timestamp, first.called, first.paid) == (ROLL, D("38000"), D("14000"))
    assert (again.called, again.paid, first.orders, again.orders) == (D("24000"), D("0"), (), ())
    assert len(result.fills) == 1 and len(list(result.state.oms.orders.orders())) == 1


def test_an_offset_is_dealt_where_most_of_the_side_was() -> None:
    """600,000 bought and 300,000 sold in one forward, and 700,000 bought in the other.

    The second has most of what is long, though more has been dealt in the first,
    whose asset id comes first as well.
    """

    first, second = sorted((FORWARD, OCTOBER), key=lambda record: record.asset_id)
    instants = (WED, WED + 60, WED + 120)
    marks = {**dict.fromkeys(instants, "1.1000"), LATE: "1.0600", AUG: "1.0600"}
    result, _ = played(
        "60000",
        {
            (instants[0], first.asset_id): D("600000"),
            (instants[1], first.asset_id): D("-300000"),
            (instants[2], second.asset_id): D("700000"),
        },
        marks,
        also=[(OCTOBER, marks)],
        agreements=(replace(AGREED, close_out=FxCloseOut.ALL),),
    )
    (offset,) = placed(result)
    assert (offset.asset_id, offset.quantity) == (second.asset_id, MILLION)


class Roller(BaseStrategy):
    """Buys the forward on 2 July and, once every leg is priced on 3 October, rolls it."""

    def __init__(self, near: InstrumentRecord) -> None:
        self._near = near

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        seen = event.quote
        if (seen.timestamp, seen.asset_id) == (WED, FORWARD.asset_id):
            return (Intent("S", FORWARD.asset_id, MILLION, timestamp=WED),)
        if seen.timestamp == ROLL and seen.asset_id == max(self._near.asset_id, FORWARD.asset_id):
            swap = (Leg(self._near.asset_id, D("-1")), Leg(FORWARD.asset_id, D("1")))
            return (
                Intent(
                    "S",
                    "ROLL",
                    MILLION,
                    terms=MARKET,
                    timestamp=ROLL,
                    kind=IntentKind.PACKAGE,
                    legs=swap,
                ),
            )
        return ()


ROLL = utc(3, 10)


def rolled(near: InstrumentRecord) -> BacktestResult:
    return BacktestEngine.run(
        config("60000", FORWARD, near),
        quotes((FORWARD, {WED: "1.1000", ROLL: "1.1040"}), (near, {ROLL: "1.1000"})),
        running_strategy_state("S", Roller(near)),
        context_factory,
        schedule=inputs({WED: "1.1000", ROLL: "1.1000"}),
    )


def test_a_roll_dealt_to_the_forwards_own_date_needs_no_more_margin() -> None:
    """Sold for 7 October and bought for 7 January in one package: the dealer's million is the same.

    Leg by leg either would need 45,000 more than the 14,000 there is.
    """

    result = rolled(OCTOBER)
    assert not [e for e in result.state.strategy.events if isinstance(e, PackageRefused)]
    assert len(result.fills) == 3
    assert moves(result) == [(WED, D("46000"), D("46000"))] and calls(result) == []


def test_a_roll_against_spot_is_margined_as_a_second_deal() -> None:
    """A spot deal is paid for, not margined, so it offsets nothing the dealer holds.

    2,000,000 euros at 5% less 10,000 is 100,000, and the first deal's 25.00 of
    loss: 54,025 more than is posted.
    """

    result = rolled(SPOT)
    (refused,) = [e for e in result.state.strategy.events if isinstance(e, PackageRefused)]
    assert "for a call of 55000 USD, and the book can post 14000.00 USD" in refused.reason
    assert len(result.fills) == 1


class Swapper(BaseStrategy):
    """Once both are priced, buys a million euros spot and sells them forward, as one package."""

    def __init__(self) -> None:
        self.rejections: list[str] = []

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != max(SPOT.asset_id, FORWARD.asset_id):
            return ()
        legs = (Leg(SPOT.asset_id, D("1")), Leg(FORWARD.asset_id, D("-1")))
        return (
            Intent(
                "S",
                "SWAP",
                MILLION,
                terms=MARKET,
                timestamp=event.quote.timestamp,
                kind=IntentKind.PACKAGE,
                legs=legs,
            ),
        )


@pytest.mark.parametrize(("cash", "dealt"), [("1120000", False), ("1150000", True)])
def test_a_packages_margin_is_not_posted_with_what_its_spot_leg_pays(
    cash: str, dealt: bool
) -> None:
    """The euros cost 1,100,000 dollars, and margining their sale needs 45,000 more."""

    result = BacktestEngine.run(
        config(cash, SPOT, FORWARD),
        quotes((SPOT, {WED: "1.1000"}), (FORWARD, {WED: "1.1000"})),
        running_strategy_state("S", Swapper()),
        context_factory,
        schedule=inputs({WED: "1.1000"}),
    )
    refused = [e.reason for e in result.state.strategy.events if isinstance(e, PackageRefused)]
    assert ["the book can post 20000.0" in reason for reason in refused] == [True] * (not dealt)
    assert len(result.fills) == 2 * dealt
    assert moves(result) == ([(WED, D("46000"), D("46000"))] if dealt else [])


def several(plans: Mapping[str, Mapping[tuple[float, str], Decimal]]) -> RuntimeState:
    """One running strategy an entry, each dealing its own plan."""

    running = create_runtime()
    entries = {}
    for name, plan in plans.items():
        running = register_strategy(running, name, Named(name, dict(plan)))
        entries[name] = running_strategy_state(name, Named(name, dict(plan))).strategies[name]
    return replace(running, strategies=entries)


class Named(Trader):
    """A :class:`Trader` under its own name."""

    def __init__(self, name: str, plan: dict[tuple[float, str], Decimal]) -> None:
        super().__init__(plan)
        self._name = name

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return [replace(i, strategy_id=self._name) for i in super().on_quote(context, event)]


@pytest.mark.parametrize(
    ("first", "other", "sold", "falls_to", "left"),
    [
        ("600000", "400000", None, "1.0600", {"A": "-600000", "B": "-400000"}),
        ("600000", "400000", "-600000", "1.0000", {"B": "-400000"}),
        ("1000000", "-300000", None, "1.0300", {"A": "-700000"}),
    ],
    ids=["both", "one has dealt out", "one is on the other side"],
)
def test_each_strategy_offsets_its_own_part_of_the_deals(
    first: str, other: str, sold: str | None, falls_to: str, left: Mapping[str, str]
) -> None:
    """A and B deal together on 60,000 dollars, and A may sell its own again.

    When they are on opposite sides the account holds the difference, and it is
    the side it holds that offsets it: B has nothing of it to sell.
    """

    dealt_by_a = {(WED, FORWARD.asset_id): D(first)}
    if sold is not None:
        dealt_by_a[(MID, FORWARD.asset_id)] = D(sold)
    plans = {"A": dealt_by_a, "B": {(WED, FORWARD.asset_id): D(other)}}
    marks = {WED: "1.1000", MID: "1.0800", LATE: falls_to, AUG: falls_to}
    result = BacktestEngine.run(
        config(
            "60000",
            FORWARD,
            agreements=(replace(AGREED, close_out=FxCloseOut.ALL),),
            strategies=("A", "B"),
        ),
        quotes((FORWARD, marks)),
        several(plans),
        context_factory,
        schedule=inputs(marks),
    )
    (offset,) = placed(result)
    assert offset.quantity == -sum(D(part) for part in left.values())
    dealt = result.state.trade_records[-1]
    assert {c.strategy_id: c.quantity for c in dealt.contributions} == {
        name: D(part) for name, part in left.items()
    }
    booked = dict(AllocationEngine.shares_of(result.state.allocation, FORWARD.asset_id))
    assert sum(booked.values()) == 0
    kept = {name: share for name, share in booked.items() if share}
    assert kept == ({"A": D("300000"), "B": D("-300000")} if other == "-300000" else {})


POUND = InstrumentRecord(
    "GBPUSD3M",
    AssetType.FOREX,
    "XFXV",
    "USD",
    terms=FxTerms("GBP", "USD", FxKind.FORWARD, THREE_MONTHS),
)
STERLING = FxMarginAgreement(
    dealer="Another",
    currency="USD",
    rates=(FxMarginRate("GBP", "USD", initial=D("0.05"), maintenance=D("0.03")),),
    netting=FxNetting.PAIR,
    threshold=D("0"),
    dealer_threshold=None,
    minimum_transfer=D("0"),
    rounding=D("1"),
    close_out=FxCloseOut.NONE,
)


@pytest.mark.parametrize(("euros", "dealt"), [("1000000", False), ("500000", True)])
def test_one_dealers_margin_is_not_posted_with_another(euros: str, dealt: bool) -> None:
    """500,000 pounds at 1.3000 post 32,525 of 100,000 dollars with one dealer.

    At 1.2000 they have lost 50,025, and it will call for 47,500 more: of the
    67,475 left, 19,975 may margin euros with the other. A million need 45,000
    and half a million 17,500.
    """

    pound = [
        FxRate("GBP", "USD", D(rate), at, "test") for at, rate in ((WED, "1.3000"), (MID, "1.2000"))
    ]
    result, trader = played(
        "100000",
        {(WED, POUND.asset_id): D("500000"), (MID, FORWARD.asset_id): D(euros)},
        {MID: "1.1000"},
        also=[(POUND, {WED: "1.3000"})],
        spot={WED: "1.1000"},
        more={"rates": pound},
        agreements=(AGREED, STERLING),
        also_settles=frozenset({"EUR", "GBP"}),
    )
    assert [
        "the margin Dealer requires" in r and "can post 19975.00 USD" in r
        for r in trader.rejections
    ] == ([] if dealt else [True])
    held = {"Another": D("80025")} | ({"Dealer": D("18000")} if dealt else {})
    assert result.state.portfolio.cash.posted == held


@pytest.mark.parametrize("returns_last", [True, False])
def test_what_one_dealer_returns_pays_what_another_calls_for(returns_last: bool) -> None:
    """The euro falls to 1.0600 and the pound rises to 1.3600, on the same day.

    A million euros want 83,025, so 38,000 beyond the 46,000 posted. 21,475 is
    left of 100,000. The pounds have made 29,975 and want 4,025 of their 32,525:
    the 28,500 that returns pays the rest, whichever agreement is stated first.
    """

    pound = [
        FxRate("GBP", "USD", D(rate), at, "test") for at, rate in ((WED, "1.3000"), (MID, "1.3600"))
    ]
    stated = (AGREED, STERLING) if returns_last else (STERLING, AGREED)
    result, _ = played(
        "100000",
        {(WED, FORWARD.asset_id): MILLION, (WED, POUND.asset_id): D("500000")},
        {WED: "1.1000", MID: "1.0600"},
        also=[(POUND, {WED: "1.3000"})],
        more={"rates": pound},
        agreements=stated,
        also_settles=frozenset({"EUR", "GBP"}),
    )
    assert moves(result)[2:] == [
        (MID, D("-28500"), D("4025")),
        (MID, D("38000"), D("84000")),
    ]
    assert [(c.dealer, c.called, c.paid) for c in calls(result)] == [
        ("Dealer", D("38000"), D("38000"))
    ]


# --------------------------------------------------------------------------- #
# A non-deliverable forward
# --------------------------------------------------------------------------- #

RUPEE = FxMarginAgreement(
    dealer="Dealer",
    currency="USD",
    rates=(FxMarginRate("USD", "INR", initial=D("0.01"), maintenance=D("0.005")),),
    netting=FxNetting.PAIR,
    threshold=D("0"),
    dealer_threshold=None,
    minimum_transfer=D("0"),
    rounding=D("1"),
    close_out=FxCloseOut.NONE,
)


def undelivered(
    agreement: FxMarginAgreement, *, settles: frozenset[str] = frozenset({"INR"})
) -> tuple[BacktestResult, valued.Buyer]:
    """The forward-valuation tests' NDF run, 20,000 dollars, under ``agreement``."""

    base = valued.config(valued.FACE)
    account = replace(base.pipeline.account, agreements=(agreement,))
    wide = replace(
        base.pipeline.budget,
        global_capital=WIDE,
        maximum_exposure=WIDE,
        strategy_budgets={"S": WIDE},
    )
    pipeline = replace(
        base.pipeline,
        account=account,
        starting_cash=D("20000"),
        budget=wide,
        also_settles=settles,
        risk_limits=replace(base.pipeline.risk_limits, margin=MarginLimit(WIDE)),
    )
    buyer = valued.Buyer()
    dealt = settles == frozenset({"INR"})
    result = BacktestEngine.run(
        replace(base, pipeline=pipeline),
        valued.DATASET,
        running_strategy_state("S", buyer),
        context_factory,
        schedule=valued.schedule(fixed=dealt),
    )
    return result, buyer


def test_an_ndf_is_margined_on_what_its_curve_says_until_it_is_fixed() -> None:
    """A million dollars of rupees at 1%, and the curve's marks of ADR-0084's tests.

    Dealt at the curve: 10,000, and 6.00 for the 500 rupees of commission. Worth
    6,322.05 in mid-July, so 6,322 is returned. Worth -6,024.10 on 30 July:
    16,030.10 against 3,684 posted. Fixed on 5 August, it is a payment owed to
    the account, and everything is returned.
    """

    result, buyer = undelivered(RUPEE)
    assert buyer.rejections == []
    assert moves(result) == [
        (ndf.WED, D("10006"), D("10006")),
        (valued.MID, D("-6322"), D("3684")),
        (valued.LATE, D("12347"), D("16031")),
        (valued.FIXED, D("-16031"), D("0")),
    ]
    (call,) = calls(result)
    assert [call.initial_requirement, call.maintenance_requirement] == dollars(
        "16030.10", "11030.10"
    )


RUPEES = InstrumentRecord("INSH", AssetType.EQUITY, "XFXV", "INR")
#: The rupee's own dealer: the NDF is settled, and margined, in rupees.
AT_HOME = replace(RUPEE, currency="INR")


def rupee_book(at: float, shares: str) -> tuple[BacktestResult, Trader]:
    """Ten million rupees, the only currency: the NDF bought on 2 July, and shares at ``at``."""

    terms = ndf.NDF.terms
    assert isinstance(terms, FxTerms) and terms.fixing is not None
    home = replace(
        ndf.NDF, terms=replace(terms, fixing=replace(terms.fixing, settlement_currency="INR"))
    )
    base = config(
        "10000000",
        home,
        RUPEES,
        agreements=(AT_HOME,),
        also_settles=frozenset(),
        calendars=ndf.CALENDARS,
        simulator=ExecutionSimulator(commission_model=FixedCommission(D("500"))),
    )
    pipeline = replace(
        base.pipeline,
        currency="INR",
        account=replace(base.pipeline.account, base_currency="INR", forwards=valued.FACE),
        budget=base.pipeline.budget.in_currency("INR"),
    )
    assert not pipeline.is_multi_currency
    trader = Trader({(ndf.WED, home.asset_id): MILLION, (at, RUPEES.asset_id): D(shares)})
    spot = [
        FxRate("USD", "INR", D(rate), known, "test")
        for known, rate in ((ndf.WED, "83.50"), (valued.LATE, "83.00"))
    ]
    result = BacktestEngine.run(
        replace(base, pipeline=pipeline),
        quotes((home, {ndf.WED: "83.50"}), (RUPEES, {at: "100"})),
        running_strategy_state("S", trader),
        context_factory,
        schedule=RunSchedule.of(rates=spot, forwards=valued.CURVES),
    )
    return result, trader


@pytest.mark.parametrize(("shares", "bought"), [("86700", False), ("86690", True)])
def test_a_book_of_one_currency_leaves_the_dealer_its_call_too(shares: str, bought: bool) -> None:
    """1% of 83,500,000 rupees and the 500 of commission, 835,500, are posted on 2 July.

    At 83.00 on 30 July the deal has lost 500,500: 830,000 + 500,500 is 495,000
    more, so shares may take 8,669,500 of the 9,164,500 left.
    """

    result, trader = rupee_book(valued.LATE, shares)
    assert ["can pay 8669500.00 INR" in r for r in trader.rejections] == [True] * (not bought)
    (call,) = calls(result)
    assert (call.posted, call.called, call.paid) == (D("835500"), D("495000"), D("495000"))


def test_a_book_of_one_currency_may_spend_what_its_forward_owes_in_august() -> None:
    """The NDF's 500 of commission is owed on 7 August, and is there to pay for shares."""

    result, trader = rupee_book(ndf.WED + 60, "91640")
    assert trader.rejections == [] and len(result.fills) == 2
    cash = result.state.portfolio.cash
    # 10,000,000 less 500, less 9,164,000 and 500 more: 500 less than is posted.
    assert (cash.balance("INR"), cash.posted) == (D("835000.00"), {"Dealer": D("835500")})
    assert result.state.risk.buying_power == D("0")


def test_collateral_in_a_currency_with_no_rate_refuses_the_order_and_not_the_run() -> None:
    """The dollar has a rupee rate here and no euro one, and none is worked out for it."""

    result, buyer = undelivered(replace(RUPEE, currency="EUR"), settles=frozenset({"INR", "EUR"}))
    (reason,) = buyer.rejections
    assert "under Dealer's margin agreement, and what it would require cannot be known" in reason
    assert "USD/EUR" in reason
    assert result.fills == () and calls(result) == []


# --------------------------------------------------------------------------- #
# What a run cannot keep is refused before it starts, and on a restore
# --------------------------------------------------------------------------- #


def on_a_line() -> InstrumentRecord:
    terms = FORWARD.terms
    assert isinstance(terms, FxTerms)
    return replace(FORWARD, terms=replace(terms, line=FxLine("USD", D("5000000"))))


def turned_round() -> FxMarginAgreement:
    return replace(AGREED, rates=(FxMarginRate("USD", "EUR", D("0.05"), D("0.03")),))


@pytest.mark.parametrize(
    ("stated", "why"),
    [
        ({"instruments": None}, "declares no instrument registry"),
        (
            {"agreements": (replace(AGREED, currency="JPY"),)},
            "collateralized in JPY, and this pipeline settles in EUR, USD",
        ),
        ({"records": (on_a_line(),)}, "dealt on a line and under Dealer's margin agreement"),
        ({"agreements": (turned_round(),)}, "quoted EUR/USD, and Dealer's .* states USD/EUR"),
        (
            {"records": (ndf.NDF,), "agreements": (RUPEE,)},
            "non-deliverable and under Dealer's margin agreement",
        ),
    ],
    ids=["no registry", "unsettled currency", "on a line", "turned round", "ndf unvalued"],
)
def test_an_agreement_the_run_could_not_keep_is_refused_before_it_starts(
    stated: dict[str, Any], why: str
) -> None:
    records = stated.pop("records", (FORWARD,))
    with pytest.raises(RuntimeValidationError, match=why):
        ExecutionPipeline.initialize(
            config("200000", *records, **stated).pipeline,
            running_strategy_state("S", Trader({})),
            1.0,
        )


@pytest.mark.parametrize("close_out", list(FxCloseOut))
def test_a_run_that_sells_nothing_it_does_not_hold_cannot_close_a_deal_out(
    close_out: FxCloseOut,
) -> None:
    held = config("200000", agreements=(replace(AGREED, close_out=close_out),)).pipeline
    pipeline = replace(
        held, allocation_constraints=replace(held.allocation_constraints, allow_shorting=False)
    )
    strategy = running_strategy_state("S", Trader({}))
    if close_out is FxCloseOut.NONE:
        ExecutionPipeline.initialize(pipeline, strategy, 1.0)
        return
    with pytest.raises(RuntimeValidationError, match="closes deals out by dealing against them"):
        ExecutionPipeline.initialize(pipeline, strategy, 1.0)


# --------------------------------------------------------------------------- #
# Paused, restored, stated and stressed
# --------------------------------------------------------------------------- #

CLOSED = replace(AGREED, close_out=FxCloseOut.REDUCE)


def replayed(pause_at: int | None = None) -> Any:
    return ReplayBacktest.run(
        config("100000", agreements=(CLOSED,)),
        quotes((FORWARD, FALLING)),
        running_strategy_state("S", Trader(dict(HEDGE))),
        context_factory,
        schedule=inputs(FALLING),
        pause_when=lambda progress: progress.records_replayed == pause_at,
    )


def objects(instruments: Any = None) -> RunObjects:
    configured = config("100000", agreements=(CLOSED,))
    return RunObjects(
        pipeline=RuntimeObjects(
            sizing_model=configured.pipeline.sizing_model,
            simulator=configured.pipeline.simulator,
            strategies={"S": Trader(dict(HEDGE))},
            instruments=instruments or configured.pipeline.instruments,
        ),
        fill_policy=configured.fill_policy,
    )


@pytest.mark.parametrize("records", range(1, len(FALLING)))
def test_a_run_paused_with_its_margin_posted_continues_to_the_same_result(records: int) -> None:
    """Paused after the first deal, after each call, and with the offset still working."""

    whole = replayed().backtest
    paused = replayed(records)
    assert isinstance(paused, PausedReplay)
    text = serialize(capture_replay(paused))
    payload = deserialize(text)
    assert payload["run"]["pipeline"]["schema_version"] == 10
    book = payload["run"]["pipeline"]["portfolio"]
    held = "46000.00" if records < 3 else "84000.00" if records < 5 else "100000.00"
    assert book["schema_version"] == 6 and book["posted"] == {"Dealer": held}
    restored = restore_replay(
        replay_from_primitives(payload),
        objects(),
        quotes((FORWARD, FALLING)),
        schedule=inputs(FALLING),
    )
    assert serialize(capture_replay(restored)) == text
    finished = ReplayBacktest.resume(restored, context_factory).backtest
    assert digest_run(finished).result_id == digest_run(whole).result_id
    assert calls(finished) == calls(whole) and moves(finished) == moves(whole)
    assert finished.state.portfolio == whole.state.portfolio


def test_a_restore_is_refused_what_a_start_is() -> None:
    payload = deserialize(serialize(capture_replay(replayed(2))))
    payload["run"]["pipeline"]["config"]["allocation_constraints"]["allow_shorting"] = False
    with pytest.raises(RuntimeValidationError, match="closes deals out by dealing against them"):
        restore_replay(
            replay_from_primitives(payload),
            objects(),
            quotes((FORWARD, FALLING)),
            schedule=inputs(FALLING),
        )


def test_a_replay_calls_deals_and_returns_as_the_backtest_does() -> None:
    backtest, _ = played("100000", marks=FALLING, agreements=(CLOSED,))
    replay = replayed().backtest
    assert replay.fills == backtest.fills and equity(replay) == equity(backtest)
    assert calls(replay) == calls(backtest) and moves(replay) == moves(backtest)


def test_a_result_states_the_agreement_its_figures_rest_on() -> None:
    margined, _ = played("200000")
    (sentence,) = margined.execution_assumptions.venue_conditions
    assert sentence == AGREED.statement
    assert "EUR/USD at 0.05 initial and 0.03 maintenance" in sentence
    assert "declared by the caller, not verified against a dealer" in sentence
    # Another agreement is another experiment, and another result.
    other, _ = played("200000", agreements=(replace(AGREED, threshold=D("0")),))
    assert digest_run(other).configuration_id != digest_run(margined).configuration_id


def test_a_stress_that_moves_the_rate_is_called_for() -> None:
    """The euro a tenth lower on 15 July is 0.9720, and the deal has lost 128,025.

    48,600 + 128,025 - 10,000 = 166,625, against 46,000 posted.
    """

    shock = RateShock("EUR", "USD", MID, MID, D("-0.10"))
    data, moved = stressed(
        quotes((FORWARD, MARKS)), inputs(MARKS), StressScenario("the euro falls", (shock,))
    )
    result = BacktestEngine.run(
        config("200000"),
        data,
        running_strategy_state("S", Trader(dict(HEDGE))),
        context_factory,
        schedule=moved,
    )
    (call,) = calls(result)
    assert (call.timestamp, call.called, call.paid) == (MID, D("121000"), D("121000"))
    assert equity(result)[MID] == D("71975.00")


def test_a_forward_ends_as_the_two_amounts_it_exchanged() -> None:
    """On 7 October the euros arrive and the dollars leave, whatever was posted meanwhile."""

    result, _ = played("200000")
    cash = result.state.portfolio.cash
    assert cash.balance("EUR") == MILLION
    assert cash.balance("USD") == D("200000") - D("1100025.00")
    assert cash.available_cash("USD") == cash.balance("USD")
    settles = datetime(2025, 10, 7, tzinfo=UTC).timestamp()
    assert {entry.settles_at for entry in result.state.portfolio.unsettled} <= {settles}
