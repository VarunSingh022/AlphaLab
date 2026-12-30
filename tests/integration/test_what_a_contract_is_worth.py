"""What a unit is worth is stated once, and everything that needs it reads that (v4.5).

A contract's economics say what one unit is worth at a price and how large it is. Until v4.5
the position read them and the costs of a fill did not, so every proportional commission, fee
and tax on a contract was wrong by its multiplier (V45-F01), one at a negative price stopped
the run (V45-F02), and routing, shortfall, capacity and stress each compared a price with a
sum of money (V45-F03). And a contract worth no multiple of its price could not be stated at
all (V45-F12). Each is held here to arithmetic done outside the engine, or to figures an
exchange publishes, and a run to every driver.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any, NamedTuple

import pytest

from alphalab.backtesting import BacktestEngine, RunSchedule
from alphalab.backtesting.schedule import ScheduledExpiry, ScheduledFundingRate
from alphalab.broker import BrokerAdapter, BrokerEngine, BrokerOrderType, BrokerState, PaperBroker
from alphalab.broker.position import BrokerPosition
from alphalab.common.currency_units import CurrencyUnits
from alphalab.common.evolve import evolve
from alphalab.conventions import (
    DecimalRounding,
    InverseValue,
    Ties,
    YieldQuotedBill,
    YieldQuotedBond,
)
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType, OrderStatus, Side
from alphalab.core.order_request import OrderRequest
from alphalab.crypto.venue import (
    FeeSchedule,
    PriceSource,
    VenueSpecification,
    crypto_venue_execution,
)
from alphalab.execution import (
    CapacityModel,
    ExecutionBenchmarks,
    ExecutionReport,
    FixedHalfSpread,
    NoImpact,
    OrderExecution,
    ProportionalFee,
    ProportionalTax,
    ReferencePrice,
    VenueExecution,
    implementation_shortfall,
    measure_slippage,
)
from alphalab.execution.capacity import AssetLiquidity
from alphalab.execution.commission import PercentageCommission, PerShareCommission
from alphalab.execution.costs import FREE, ExecutionCostModel, NoSlippage, NoSpread, itemized
from alphalab.execution.fill import FillStatus
from alphalab.execution.latency import ConstantLatency
from alphalab.execution.simulator import ExecutionSimulator
from alphalab.execution.venue_models import CheapestVenue
from alphalab.instrument.margin import MarginBasis, MarginTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import (
    AutomaticExercise,
    Deliverable,
    OptionTerms,
)
from alphalab.market.bar import Bar, TimeFrame
from alphalab.options.enums import ExerciseStyle, OptionType
from alphalab.options.expiration import SettlementStyle
from alphalab.persistence import deserialize, serialize
from alphalab.portfolio.corporate_actions import ExchangeLeg, HoldingExchange, OptionExpiry
from alphalab.portfolio.exceptions import PortfolioError
from alphalab.portfolio.fx import NO_RATES, FxRate, FxRates
from alphalab.portfolio.position import Position
from alphalab.portfolio.snapshot import PORTFOLIO_SNAPSHOT_SCHEMA, from_primitives
from alphalab.portfolio.snapshot import capture as capture_book
from alphalab.portfolio.snapshot import restore as restore_book
from alphalab.rebalancing.capital import AccountEquity
from alphalab.risk.limits import OrderSizeLimit
from alphalab.runtime._pipeline.exchange import _exchange_plan
from alphalab.runtime._pipeline.packages import _package_plan
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.execution_pipeline import margin_position
from alphalab.runtime.run import RunConfig, RunEngine, RunState
from alphalab.scenario import flash_crash, from_positions
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import DAY, SID, T0, family, through_every_driver
from tests.integration.harness import START_CASH, permissive_risk_limits, registry_of

D = Decimal
CENT = DecimalRounding(2, Ties.UP)
STEP = DecimalRounding(8, Ties.UP)


class _Orders(BaseStrategy):
    """Places what it is given: at the ``n``-th complete instant, so much of an asset."""

    def __init__(self, plan: Mapping[int, Sequence[tuple[str, Decimal]]]) -> None:
        self._plan, self._seen = plan, 0

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        self._seen += 1
        return tuple(
            Intent(SID, asset, quantity, timestamp=event.timestamp)
            for asset, quantity in self._plan.get(self._seen, ())
        )

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return self._seen

    def restore_state(self, payload: Any, version: int) -> None:
        self._seen = payload


def _prices(asset_id: str, prices: Sequence[str]) -> list[Bar]:
    """A bar a day standing at each price."""

    return [
        Bar(asset_id, T0 + n * DAY, D(p), D(p), D(p), D(p), D(100_000), None, None, TimeFrame.D1)
        for n, p in enumerate(prices)
    ]


def _run(
    record: InstrumentRecord,
    prices: Sequence[str],
    plan: Mapping[int, Sequence[tuple[str, Decimal]]],
    *,
    costs: ExecutionCostModel | None = None,
    pipeline: Callable[[Any], Any] = lambda each: each,
    schedule: RunSchedule | None = None,
    every_driver: bool = True,
) -> RunState:
    def configure(config: RunConfig) -> RunConfig:
        held = config.pipeline
        if costs is not None:
            held = replace(held, simulator=ExecutionSimulator(cost_model=costs))
        return replace(config, pipeline=pipeline(held))

    inputs = family(
        [record],
        _prices(record.asset_id, prices),
        lambda: _Orders(plan),
        configure=configure,
        schedule=RunSchedule() if schedule is None else schedule,
    )
    if every_driver:
        return through_every_driver(inputs)
    result = BacktestEngine.run(
        inputs.config,
        inputs.dataset,
        inputs.strategies(),
        inputs.contexts,
        schedule=inputs.schedule,
    )
    return result.run


def _future(multiplier: str = "50", **stated: Any) -> InstrumentRecord:
    economics = InstrumentEconomics(D(multiplier), SettlementModel.FUTURES_VARIATION, **stated)
    return InstrumentRecord(
        "CONTRACT", AssetType.FUTURE, "XCME", "USD", economics=economics, last_trade_at=T0 + 1e8
    )


# --------------------------------------------------------------------------- #
# What a fill of a contract costs
# --------------------------------------------------------------------------- #

BOTH = frozenset({Side.BUY, Side.SELL})


@pytest.mark.parametrize(
    "costs",
    [
        replace(FREE, fee_model=ProportionalFee(D("0.0002"))),
        replace(FREE, tax_model=ProportionalTax(D("0.0002"), BOTH)),
        replace(FREE, commission_model=PercentageCommission(D("0.0002"))),
    ],
)
def test_a_proportional_charge_is_of_what_the_contract_is_worth(costs: ExecutionCostModel) -> None:
    """Two hundredths of a percent of one index future at 5,000, worth 250,000: 50.00."""

    record = _future()
    buy_and_sell = {1: [(record.asset_id, D(1))], 3: [(record.asset_id, D(-1))]}
    run = _run(record, ["5000"] * 5, buy_and_sell, costs=costs)
    assert [fill.commission for fill in run.pipeline.fills] == [D("50.00"), D("50.00")]
    assert run.pipeline.portfolio.cash.balance("USD") == D("999900.00")


def test_stamp_duty_on_a_share_quoted_in_pence() -> None:
    """HMRC's half of one percent on 100 shares at 250 pence, 250.00 of money: 1.25."""

    pence = InstrumentEconomics(D("0.01"), SettlementModel.CASH_EQUITY)
    record = InstrumentRecord("VOD", AssetType.EQUITY, "XLON", "USD", economics=pence)
    duty = replace(FREE, tax_model=ProportionalTax(D("0.005"), frozenset({Side.BUY})))
    plan = {1: [(record.asset_id, D(100))], 3: [(record.asset_id, D(-100))]}
    run = _run(record, ["250"] * 5, plan, costs=duty)
    assert [fill.commission for fill in run.pipeline.fills] == [D("1.25"), D("0.00")]
    assert run.pipeline.portfolio.cash.balance("USD") == D("999998.75")


def test_a_charge_at_a_negative_price_is_of_what_was_traded() -> None:
    """Crude oil at -37.63, a thousand barrels: a hundredth of a percent of 37,630 is 3.76."""

    record = _future("1000", allows_negative_prices=True)
    costs = replace(FREE, fee_model=ProportionalFee(D("0.0001")))
    run = _run(record, ["-37.63", "-37.63", "-37.63"], {1: [(record.asset_id, D(1))]}, costs=costs)
    assert [fill.commission for fill in run.pipeline.fills] == [D("3.76")]


def test_a_venues_fee_reads_the_contracts_size() -> None:
    """Five basis points of ten contracts of a hundredth of a coin at 60,000: 3.00."""

    perpetual = InstrumentRecord(
        "BTC-PERP",
        AssetType.CRYPTO,
        "XCRY",
        "USD",
        economics=InstrumentEconomics(D("0.01"), SettlementModel.PERPETUAL),
    )
    venue = crypto_venue_execution(
        VenueSpecification("XCRY", 8, FeeSchedule(D(2), D(5)), PriceSource.MARK, D(0), "USD"),
        spread=NoSpread(),
        slippage=NoSlippage(),
        latency=ConstantLatency(0.0),
    )
    run = _run(
        perpetual,
        ["60000"] * 4,
        {1: [(perpetual.asset_id, D(10))]},
        pipeline=lambda held: replace(held, simulator=venue.simulator),
    )
    assert [fill.commission for fill in run.pipeline.fills] == [D("3.00")]


def test_a_share_is_charged_as_it_always_was() -> None:
    share = InstrumentRecord("SHARE", AssetType.EQUITY, "XNAS", "USD")
    costs = replace(FREE, fee_model=ProportionalFee(D("0.0002")))
    run = _run(share, ["100"] * 4, {1: [(share.asset_id, D(50))]}, costs=costs)
    assert [fill.commission for fill in run.pipeline.fills] == [D("1.00")]


# --------------------------------------------------------------------------- #
# What execution cost, and where it was cheapest
# --------------------------------------------------------------------------- #


def test_the_router_compares_money_with_money() -> None:
    """An option of 100: 0.01 of spread and 0.10 is 1.10, and beats 0.02 and 0.05, at 2.05."""

    option = InstrumentRecord(
        "OPT",
        AssetType.OPTION,
        "XCBO",
        "USD",
        economics=InstrumentEconomics(D(100), SettlementModel.OPTION_PREMIUM),
        last_trade_at=T0 + 1e8,
    )

    def venue(half_spread: str, commission: str) -> VenueExecution:
        costs = replace(
            FREE,
            spread_model=FixedHalfSpread(D(half_spread)),
            commission_model=PerShareCommission(D(commission)),
        )
        return VenueExecution(ExecutionSimulator(cost_model=costs))

    venues = {"NARROW": venue("0.01", "0.10"), "WIDE": venue("0.02", "0.05")}
    run = _run(
        option,
        ["5"] * 4,
        {1: [(option.asset_id, D(1))]},
        pipeline=lambda held: replace(held, venues=venues, router=CheapestVenue()),
    )
    assert [report.venue for report in run.pipeline.execution.history] == ["NARROW"]


def _bought(price: str, economics: InstrumentEconomics | None) -> OrderExecution:
    order = OrderRequest("order", "S", "CONTRACT", Side.BUY, D(1), D(5000), T0)
    fill = ExecutionReport(
        "fill", "order", "CONTRACT", "S", T0, D(price), D(1), D("2.50"), D(0),
        "TAKER", "XCME", "USD", FillStatus.FULL_FILL,
    )  # fmt: skip
    marks = ExecutionBenchmarks(D(5000), D(5001), None, None, "test")
    return OrderExecution(
        order, (fill,), "USD", OrderStatus.FILLED, marks, None, None, None, None, economics
    )


def test_a_contracts_shortfall_is_money() -> None:
    """One future of 50 bought two points above its decision, for 2.50: 102.50, 4.1 points."""

    economics = InstrumentEconomics(D(50), SettlementModel.FUTURES_VARIATION)
    short = implementation_shortfall(_bought("5002", economics))
    assert (short.execution_cost, short.delay_cost, short.trading_cost) == (D(100), D(50), D(50))
    assert (short.total, short.paper_notional) == (D("102.50"), D(250_000))
    assert short.total_bps == D("4.1")
    slipped = measure_slippage(_bought("5002", economics), ReferencePrice.DECISION)
    assert (slipped.per_unit, slipped.amount, slipped.bps) == (D(2), D(100), D(4))

    of_a_share = implementation_shortfall(_bought("5002", None))
    assert (of_a_share.total, of_a_share.total_bps) == (D("4.50"), D(9))


def test_what_a_fill_cost_by_role_is_money_and_adds_up() -> None:
    costs = replace(FREE, spread_model=FixedHalfSpread(D("0.01")), fee_model=ProportionalFee(D(0)))
    record = _future("100")
    run = _run(record, ["5"] * 4, {1: [(record.asset_id, D(3))]}, costs=costs, every_driver=False)
    (report,) = run.pipeline.execution.history
    assert report.slippage == D("0.01")
    quoted = replace(costs, commission_model=PerShareCommission(D("0.65")))
    from alphalab.execution.costs import CostContext

    context = CostContext(
        "CONTRACT", Side.BUY, D(3), D(5), "USD", "XCME", T0, economics=record.economics
    )
    paid = quoted.quote(context)
    assert quoted.in_money(context, paid) == D("4.95")  # 0.01 x 3 x 100 and 0.65 x 3
    assert sum(itemized(paid, D(3), D(100)).values()) == paid.total(D(3), D(100)) == D("4.95")


def test_a_contracts_capacity_is_money() -> None:
    """A hundredth of a million index futures a day at 250,000 each: 2.5 billion."""

    model = CapacityModel(D("0.01"), D(1), NoImpact(), None, D("1e12"))
    future = InstrumentEconomics(D(50), SettlementModel.FUTURES_VARIATION)
    liquid = AssetLiquidity("ES", D(5000), D(1_000_000), D(1), "USD", "XCME", future)
    assert model.capacity([liquid], T0).capacity == D(2_500_000_000)
    assert model.participation_at(liquid, D(2_500_000_000)) == D("0.01")


def test_a_stressed_book_holds_its_contracts_at_their_size() -> None:
    book = from_positions(
        [("ES", D(-2), D(5000), "USD"), ("SHARE", D(1000), D(100), "USD")],
        "USD",
        economics={"ES": InstrumentEconomics(D(50), SettlementModel.FUTURES_VARIATION)},
    )
    assert book.value() == D(-400_000)
    assert flash_crash(D("-0.10")).apply(book).change == D(40_000)

    # A crash costs a long in an inverse contract more coins than its size: 1/0.9 - 1 of it.
    inverse = InstrumentEconomics(D(1), SettlementModel.PERPETUAL, value=InverseValue(D(100)))
    coins = from_positions([("X", D(1000), D(50_000), "BTC")], "BTC", economics={"X": inverse})
    lost = flash_crash(D("-0.10")).apply(coins).change
    assert lost == pytest.approx(D(2) - D(2) / D("0.9"))


# --------------------------------------------------------------------------- #
# Contracts worth no multiple of their price
# --------------------------------------------------------------------------- #

TEN = YieldQuotedBond(D(100_000), D(6), 20, STEP, CENT)
THREE = YieldQuotedBond(D(100_000), D(6), 6, STEP, CENT)
BILL = YieldQuotedBill(D(1_000_000), 90, 365, CENT)


@pytest.mark.parametrize(
    ("value", "quantity", "traded", "settled", "margin"),
    [
        (TEN, 10, "95.500", "95.350", "-12740.40"),
        (THREE, 10, "95.505", "94.490", "-28420.40"),
        (BILL, -10, "94.54", "94.51", "720.10"),
    ],
)
def test_variation_margin_is_what_the_clearing_house_publishes(
    value: YieldQuotedBond | YieldQuotedBill, quantity: int, traded: str, settled: str, margin: str
) -> None:
    """ASX's worked examples, pages 6, 10 and 15 of its guide, through every driver."""

    record = _future("1", value=value)
    plan = {1: [(record.asset_id, D(quantity))]}
    run = _run(record, [traded, traded, settled], plan, pipeline=_funded(20_000_000))
    book = run.pipeline.portfolio
    assert book.cash.balance("USD") - 20_000_000 == D(margin)
    position = book.positions[record.asset_id]
    assert position.market_value == quantity * value.worth(D(settled))
    assert position.average_cost == D(settled)
    assert position.unrealized_pnl == 0


def test_a_position_in_one_is_added_to_reduced_and_reversed_at_its_worth() -> None:
    """Each change of the position settles what it held at the price it changed at."""

    record = _future("1", value=TEN)
    asset = record.asset_id
    plan = {1: [(asset, D(4))], 2: [(asset, D(3))], 3: [(asset, D(-9))], 4: [(asset, D(2))]}
    prices = ["95.50", "95.40", "95.65", "95.20", "95.90", "95.10"]
    run = _run(record, prices, plan)
    held, gained, last = 0, D(0), None
    changes = {1: 4, 2: 3, 3: -9, 4: 2}  # decided at each instant, filled at the next's open
    for index, price in enumerate(prices):
        worth = TEN.worth(D(price))
        if last is not None:
            gained += held * (worth - last)
        held, last = held + changes.get(index, 0), worth
    assert held == 0
    assert run.pipeline.portfolio.cash.balance("USD") - 1_000_000 == gained
    assert asset not in run.pipeline.portfolio.positions


def _funded(amount: int) -> Callable[[Any], Any]:
    """An account of ``amount``, all of it the strategy's: what ten large contracts need."""

    cash = D(amount)
    return lambda held: replace(
        held,
        starting_cash=cash,
        budget=replace(held.budget, strategy_budgets={SID: cash}, global_capital=cash),
    )


COINS = CurrencyUnits({"BTC": 8})


def _inverse(run_in: str = "BTC") -> InstrumentRecord:
    economics = InstrumentEconomics(D(1), SettlementModel.PERPETUAL, value=InverseValue(D(100)))
    margin = MarginTerms(MarginBasis.VALUE_RATE, D("0.10"), D("0.05"))
    return InstrumentRecord(
        "BTCUSD-INVERSE", AssetType.CRYPTO, "XCRY", run_in, economics=economics, margin=margin
    )


def test_an_inverse_perpetual_gains_and_pays_in_its_coin() -> None:
    """A thousand contracts of 100 dollars from 50,000 to 40,000: half a coin lost.

    A funding rate of a hundredth of a percent at 40,000 is of the 2.5 coins it is then.
    """

    record = _inverse()
    base = 10  # coins

    def in_coins(held: Any) -> Any:
        account = replace(held.account, base_currency="BTC", currency_units=COINS)
        budget = replace(held.budget, strategy_budgets={SID: D(base)}, global_capital=D(base))
        fee = replace(FREE, fee_model=ProportionalFee(D("0.0005")))
        return replace(
            held,
            account=account,
            currency="BTC",
            starting_cash=D(base),
            budget=budget,
            simulator=ExecutionSimulator(cost_model=fee),
        )

    rate = ScheduledFundingRate(record.asset_id, D("0.0001"), T0 + 2 * DAY + 1)
    run = _run(
        record,
        ["50000", "50000", "40000", "40000"],
        {1: [(record.asset_id, D(1000))]},
        pipeline=in_coins,
        schedule=RunSchedule.of(funding_rates=[rate]),
    )
    book = run.pipeline.portfolio
    fee = D("0.001")  # five basis points of the two coins it was at 50,000
    funding = D("0.00025")
    assert book.cash.balance("BTC") == base - fee - D("0.5") - funding
    position = book.positions[record.asset_id]
    assert position.market_value == D("2.5")
    assert run.pipeline.portfolio_snapshots[-1].total_equity == book.cash.balance("BTC")
    # Its margin is of what it is now: a tenth of two and a half coins.
    standing = margin_position(run.pipeline, NO_RATES, T0 + 3 * DAY)
    assert standing is not None
    assert (standing.initial, standing.maintenance) == (D("0.25"), D("0.125"))


def test_a_book_that_holds_one_is_written_at_a_version_that_says_so() -> None:
    record = _future("1", value=TEN)
    run = _run(record, ["95.5", "95.5", "95.4"], {1: [(record.asset_id, D(2))]}, every_driver=False)
    snapshot = capture_book(run.pipeline.portfolio)
    assert snapshot.schema_version == PORTFOLIO_SNAPSHOT_SCHEMA
    payload = deserialize(serialize(snapshot))
    assert restore_book(from_primitives(payload)) == run.pipeline.portfolio
    from alphalab.persistence.exceptions import StateDecodeError

    with pytest.raises(StateDecodeError, match="is written at version 7"):
        from_primitives(payload | {"schema_version": 5})


# --------------------------------------------------------------------------- #
# The same contracts in another currency than the account's
# --------------------------------------------------------------------------- #

SPOT = D("0.6500")
RATES = FxRates.of([FxRate("AUD", "USD", SPOT, 1.0, "test")])


def _in_dollars(record: InstrumentRecord, **limits: Any) -> Callable[[Any], Any]:
    """An account in US dollars that settles Australian ones too, funded in both."""

    def configure(held: Any) -> Any:
        cash = D(20_000_000)
        return replace(
            held,
            also_settles=("AUD",),
            starting_cash=cash,
            budget=replace(
                held.budget,
                strategy_budgets={SID: cash},
                global_capital=cash,
                currency="USD",
                enforce_strategy_budgets=True,
            ),
            **limits,
        )

    return configure


def _australian(value: YieldQuotedBond | YieldQuotedBill, **stated: Any) -> InstrumentRecord:
    economics = InstrumentEconomics(D(1), SettlementModel.FUTURES_VARIATION, value=value)
    return InstrumentRecord(
        "XT", AssetType.FUTURE, "XSFE", "AUD", economics=economics, last_trade_at=T0 + 1e8, **stated
    )


def test_what_one_is_worth_is_converted_and_never_its_price() -> None:
    """Ten 10-year contracts at 95.50 in a dollar account: their size, at 0.65 to the dollar.

    Converting the price first asks what the contract is worth at 62.075, a yield of 38%.
    """

    margin = MarginTerms(MarginBasis.VALUE_RATE, D("0.02"), D("0.01"))
    record = _australian(TEN, margin=margin)
    run = _run(
        record,
        ["95.50"] * 4,
        {1: [(record.asset_id, D(10))]},
        pipeline=_in_dollars(record),
        schedule=RunSchedule.of(rates=[FxRate("AUD", "USD", SPOT, 1.0, "test")]),
    )
    size = 10 * TEN.worth(D("95.50")) * SPOT
    assert run.pipeline.risk.exposure.gross_exposure == size
    standing = margin_position(run.pipeline, RATES, T0 + 3 * DAY)
    assert standing is not None
    assert standing.initial == size * D("0.02")
    assert run.pipeline.allocation.strategy_capital[SID].committed == size


@pytest.mark.parametrize(("limit", "filled"), [("727824", True), ("727823", False)])
def test_a_limit_judges_the_order_at_its_size(limit: str, filled: bool) -> None:
    """The same ten, 727,823.07 US dollars: an order limit a dollar above it and one below."""

    record = _australian(TEN)
    assert 10 * TEN.worth(D("95.50")) * SPOT == D("727823.07")
    limits = replace(permissive_risk_limits(), order_size=OrderSizeLimit(D(100), D(limit)))
    run = _run(
        record,
        ["95.50"] * 4,
        {1: [(record.asset_id, D(10))]},
        pipeline=_in_dollars(record, risk_limits=limits),
        schedule=RunSchedule.of(rates=[FxRate("AUD", "USD", SPOT, 1.0, "test")]),
        every_driver=filled,
    )
    assert (len(run.pipeline.fills) == 1) is filled


# --------------------------------------------------------------------------- #
# What its trades made
# --------------------------------------------------------------------------- #


def test_its_report_is_of_what_it_was_worth() -> None:
    """Two won 0.10 of a point and gave 0.05 back on one: worth, never price times quantity."""

    record = _future("1", value=TEN)
    asset = record.asset_id
    plan = {1: [(asset, D(2))], 2: [(asset, D(-1))], 3: [(asset, D(-1))]}
    prices = ["95.50", "95.50", "95.60", "95.45", "95.45"]
    run = _run(record, prices, plan, every_driver=False)
    report = RunEngine.report(run)
    assert report is not None
    won = TEN.worth(D("95.60")) - TEN.worth(D("95.50"))
    lost = TEN.worth(D("95.50")) - TEN.worth(D("95.45"))
    assert report.trades.avg_win == won
    assert report.trades.avg_loss == -lost
    assert report.attribution.pnl_by_asset[asset] == won - lost
    cash = run.pipeline.portfolio.cash.balance("USD")
    assert cash - START_CASH == won - lost
    traded = 2 * TEN.worth(D("95.50")) + TEN.worth(D("95.60")) + TEN.worth(D("95.45"))
    recorded = sum(record_.notional_value for record_ in run.pipeline.trade_records)
    assert recorded == traded
    assert report.trades.turnover == pytest.approx(float(traded / cash), rel=1e-3)


# --------------------------------------------------------------------------- #
# Options on one, and what cannot be done with one
# --------------------------------------------------------------------------- #


def _option_on(deliverable: InstrumentRecord, kind: OptionType, **stated: Any) -> InstrumentRecord:
    economics = InstrumentEconomics(D(1000), SettlementModel.OPTION_PREMIUM)
    end = T0 + 2 * DAY + 60
    return InstrumentRecord(
        f"XT{kind.name}",
        AssetType.OPTION,
        "XSFE",
        "USD",
        economics=economics,
        last_trade_at=end,
        terms=OptionTerms(
            option_type=kind,
            strike=D("95.00"),
            exercise_style=ExerciseStyle.EUROPEAN,
            settlement=SettlementStyle.PHYSICAL,
            deliverable=Deliverable(deliverable.asset_id, D(1)),
            expires_at=end,
            automatic_exercise=AutomaticExercise(D(0)),
            **stated,
        ),
    )


@pytest.mark.parametrize(("kind", "sign"), [(OptionType.CALL, 1), (OptionType.PUT, -1)])
def test_an_option_on_one_is_exercised_into_it_at_its_strike(kind: OptionType, sign: int) -> None:
    """The holder has the future at 95.00, and the next mark pays what it is worth since."""

    future = _future("1", value=TEN)
    option = _option_on(future, kind)
    asset, held = future.asset_id, option.asset_id
    settled = "95.50" if kind is OptionType.CALL else "94.60"
    quoted = {
        asset: [settled, settled, settled, settled, "95.10"],
        held: ["0.50", "0.50", "0.50"],
    }
    data = [bar for name, prices in quoted.items() for bar in _prices(name, prices)]
    expiry = ScheduledExpiry(OptionExpiry(held, D(settled)), T0 + 2 * DAY + 60)
    inputs = family(
        [future, option],
        data,
        lambda: _Orders({1: [(held, D(3))]}),
        schedule=RunSchedule.of(expiries=[expiry]),
    )
    run = through_every_driver(inputs)
    book = run.pipeline.portfolio
    assert held not in book.positions
    position = book.positions[asset]
    assert position.quantity == 3 * sign
    paid = 3 * 1000 * D("0.50")
    gained = 3 * sign * (TEN.worth(D("95.10")) - TEN.worth(D("95.00")))
    assert book.cash.balance("USD") == START_CASH - paid + gained


def test_what_would_need_its_price_to_be_a_cost_is_refused() -> None:
    """A package and an exchange apportion a cost, and a split divides a price."""

    future, share = _future("1", value=TEN), InstrumentRecord("S", AssetType.EQUITY, "XNAS", "USD")
    package = _option_on(future, OptionType.CALL, basket=(Deliverable(share.asset_id, D(10)),))
    state = _run(future, ["95.50"] * 3, {1: [(future.asset_id, D(1))]}, every_driver=False).pipeline
    registry = registry_of(future, share, package)
    state = evolve(state, config=replace(state.config, instruments=registry))
    assert package.terms is not None
    assert isinstance(package.terms, OptionTerms)
    assert package.economics is not None
    with pytest.raises(RuntimeValidationError, match="no part of the consideration"):
        _package_plan(state, package, package.terms, package.economics, D(1), T0 + 3 * DAY, RATES)

    into_shares = HoldingExchange(future.asset_id, (ExchangeLeg(share.asset_id, D(1), D(1)),))
    held = state.portfolio.positions[future.asset_id]
    with pytest.raises(RuntimeValidationError, match="worth no multiple of its price"):
        _exchange_plan(state, into_shares, held, T0 + 3 * DAY, RATES)
    into_futures = HoldingExchange(share.asset_id, (ExchangeLeg(future.asset_id, D(1), D(1)),))
    shares = Position(share.asset_id, D(1), D(10), D(10), D(0), "USD", T0)
    with pytest.raises(RuntimeValidationError, match="worth no multiple of its price"):
        _exchange_plan(state, into_futures, shares, T0 + 3 * DAY, RATES)
    with pytest.raises(PortfolioError, match="a split of it has no meaning"):
        held.split(D(2), T0)


# --------------------------------------------------------------------------- #
# Sizing, equity, and a venue of the caller's own
# --------------------------------------------------------------------------- #


def test_a_books_equity_counts_a_futures_gains_and_not_its_notional() -> None:
    """One index future at 5,000, worth 250,000: a million in cash is a million (V45-F35)."""

    record = _future()
    seen: list[Decimal | None] = []

    class Reader(_Orders):
        def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
            prices = {record.asset_id: D(5000)}
            seen.append(AccountEquity("USD").amount(context, prices, {record.asset_id: D(50)}))
            return super().on_slice(context, event)

    inputs = family(
        [record],
        _prices(record.asset_id, ["5000"] * 4),
        lambda: Reader({1: [(record.asset_id, D(1))]}),
    )
    run = BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts, schedule=RunSchedule()
    ).run
    assert run.pipeline.portfolio.positions[record.asset_id].quantity == 1
    assert set(seen) == {START_CASH}


def test_the_paper_broker_holds_a_contract_at_what_it_is_worth() -> None:
    """Bought at 5,000 and sold at 5,010, one future of fifty units makes 500 (V45-F30)."""

    economics = InstrumentEconomics(D(50), SettlementModel.FUTURES_VARIATION)
    held, state = _through_a_paper_venue(economics, [(1, "5000"), (-1, "5010")])
    assert (held.quantity, held.realized_pnl) == (D(0), D(500))
    assert state.account.cash == D(100_500)
    option = InstrumentEconomics(D(100), SettlementModel.OPTION_PREMIUM)
    held, state = _through_a_paper_venue(option, [(2, "3.50")])
    assert (held.average_price, state.account.cash) == (D("3.5000"), D(99_300))


def test_the_paper_broker_settles_an_inverse_contract_at_every_fill() -> None:
    """A thousand at 50,000 and a thousand at 40,000 cost 4.5 coins, and are worth 2.5 at 80,000.

    The mean of the prices, 45,000, would have them cost 4.444.
    """

    economics = InstrumentEconomics(D(1), SettlementModel.PERPETUAL, value=InverseValue(D(100)))
    fills = [(1000, "50000"), (1000, "40000"), (-2000, "80000")]
    held, state = _through_a_paper_venue(economics, fills)
    assert (held.quantity, held.average_price) == (D(0), D(0))
    assert held.realized_pnl == D("4.5") - D("2.5")
    assert state.account.cash == D(100_002)


def _through_a_paper_venue(
    economics: InstrumentEconomics, fills: Sequence[tuple[int, str]]
) -> tuple[BrokerPosition, BrokerState]:
    broker, state = (
        PaperBroker(FREE, {"C": economics}),
        BrokerEngine.initialize("P", D(100_000), "X"),
    )
    for n, (quantity, price) in enumerate(fills):
        side = "BUY" if quantity > 0 else "SELL"
        order = _Asked(f"OMS-{n}", "C", side, str(abs(quantity)), price)
        asked = BrokerAdapter.to_broker_order(order, f"B-{n}", BrokerOrderType.MARKET, 1.0)
        state = broker.submit_order(state, asked, float(n))[0]
    return state.positions["C"], state


class _Asked(NamedTuple):
    order_id: str
    asset_id: str
    side: str
    quantity: str
    price: str
