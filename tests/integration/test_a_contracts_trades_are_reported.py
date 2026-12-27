"""What a future's trades made is in the report, though its marks paid it (V44-F72, V44-F73).

A future and a perpetual pay their gains at every mark. By the time one is sold, nearly all it
made has been paid, and the closing fill's own P&L is what is left since the last mark. The
report counted that: a trade that made 700 was closed for nothing, at a win rate of zero, and
its strategy had made nothing. An NDF's result is its fixing, which is no fill at all.

The oracle is a contract that is paid for: the same orders at the same prices in an instrument
of the same multiplier settled by premium. What each trade made is the same, so the reports are.
"""

from __future__ import annotations

import random
from collections.abc import Mapping
from dataclasses import replace
from decimal import Decimal
from fractions import Fraction
from typing import Any

import pytest

from alphalab.analytics.report import PerformanceReport
from alphalab.backtesting import BacktestEngine, MarketDataset, RunSchedule
from alphalab.backtesting.schedule import (
    Funding,
    ScheduledFixing,
    ScheduledSettlement,
    ScheduledSplit,
)
from alphalab.backtesting.state import BacktestResult
from alphalab.common.append_log import AppendOnlyLog
from alphalab.conventions.economics import SettlementModel
from alphalab.core.enums import AssetType
from alphalab.instrument.economics import InstrumentEconomics
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import FxTerms
from alphalab.lifecycle.evidence import evidence_from_backtest
from alphalab.market.quote import Quote
from alphalab.market.record import MarketRecord
from alphalab.portfolio.corporate_actions import ContractSettlement, Split
from alphalab.portfolio.fx import FxRate, FxRates
from alphalab.portfolio.ledger import TransactionLedger
from alphalab.portfolio.types import TransactionType
from alphalab.runtime.retention import RetentionPolicy
from alphalab.runtime.run import RunConfig, RunEngine, RunState
from alphalab.strategy import StrategyContext, start_strategy
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.runtime import create_runtime
from tests.integration import test_ndf_settlement as ndf
from tests.integration.harness import (
    backtest_config,
    context_factory,
    permissive_risk_limits,
    registry_of,
    running_strategy_state,
)
from tests.integration.harness import quote as price_of
from tests.regression import v4_3_0_workloads as frozen

D = Decimal
#: Keeps the time after the last contract is gone.
CLOCK = InstrumentRecord("CLOCK", AssetType.EQUITY, "X", "USD")
RATES = FxRates.of([FxRate("JPY", "USD", D("0.008"), 1.5, "desk")])
PAID_AT_MARKS = (SettlementModel.FUTURES_VARIATION, SettlementModel.PERPETUAL)

#: ``strategy: {instant: signed units}``.
Orders = Mapping[str, Mapping[float, str]]


def contract(
    settlement: SettlementModel, multiplier: str = "100", currency: str = "USD", **terms: Any
) -> InstrumentRecord:
    kind = AssetType.OPTION if settlement is SettlementModel.OPTION_PREMIUM else AssetType.FUTURE
    economics = InstrumentEconomics(D(multiplier), settlement)
    return InstrumentRecord("ONE", kind, "X", currency, economics=economics, **terms)


class Follows(BaseStrategy):
    def __init__(self, strategy_id: str, asset_id: str, orders: Mapping[float, str]) -> None:
        self._strategy_id, self._asset_id, self._orders = strategy_id, asset_id, orders

    @property
    def strategy_id(self) -> str:
        return self._strategy_id

    def on_quote(self, context: StrategyContext, event: Any) -> tuple[Intent, ...]:
        at = event.quote.timestamp
        units = self._orders.get(at) if event.quote.asset_id == self._asset_id else None
        if units is None:
            return ()
        return (Intent(self._strategy_id, self._asset_id, D(units), timestamp=at),)


def quote(record: InstrumentRecord, at: float, price: Decimal) -> Quote:
    size = D(100_000)
    return Quote(record.asset_id, at, price, price, size, size, "X", record.currency)


def ran(
    record: InstrumentRecord,
    prices: Mapping[float, str],
    orders: Orders,
    *,
    retention: RetentionPolicy | None = None,
    **schedule: Any,
) -> BacktestResult:
    # Enough that a contract paid for is never too dear, so both books place the same orders.
    base = backtest_config("A", starting_cash=D(10**10))
    pipeline = replace(
        base.pipeline,
        instruments=registry_of(record, CLOCK),
        also_settles=frozenset({"JPY"}),
        budget=replace(base.pipeline.budget, currency="USD"),
        retention=retention or RetentionPolicy(),
    )
    config: RunConfig = replace(base, pipeline=pipeline)
    strategies = create_runtime()
    for strategy_id, wanted in orders.items():
        strategies = start_strategy(
            strategies, strategy_id, Follows(strategy_id, record.asset_id, wanted),
            config={}, subscriptions=frozenset({"*"}), at=1.0,
        )  # fmt: skip
    quotes = [quote(record, at, D(price)) for at, price in prices.items()]
    return BacktestEngine.run(
        config,
        MarketDataset.of("CONTRACT", [*quotes, quote(CLOCK, max(prices) + 100, D(50))]),
        strategies,
        context_factory,
        schedule=RunSchedule.of(
            rates=list(RATES.rates.values()),
            fundings=[Funding(D(10**12), "JPY", 1.6)],
            **schedule,
        ),
    )


def reported(result: BacktestResult) -> PerformanceReport:
    report = result.report_at(RATES)
    assert report is not None
    return report


# --------------------------------------------------------------------------- #
# As a contract that is paid for reports them
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("settlement", PAID_AT_MARKS)
def test_a_trade_is_what_it_was_bought_and_sold_at(settlement: SettlementModel) -> None:
    prices = {2.0: "100", 3.0: "104", 4.0: "103", 5.0: "107", 6.0: "101"}
    result = ran(contract(settlement), prices, {"A": {2.0: "1", 5.0: "-1"}})
    report = reported(result)

    assert dict(report.attribution.pnl_by_strategy) == {"A": D("700.00")}
    assert (report.trades.win_rate, report.trades.avg_win) == (1.0, D(700))
    assert (report.trades.expectancy, report.trades.closed_trades) == (D(700), 1)
    assert result.valuation_in("USD", RATES).realized_pnl == D("700.00")
    # What the record has is what the last fill was paid: four of the seven came at marks.
    assert result.state.trade_records[-1].realized_pnl == D(0)


def a_book(rng: random.Random, tick: Decimal) -> tuple[dict[float, str], Orders]:
    """Sixty quotes of one contract, and what three strategies ask for at some of them."""

    instants = [2.0 + n for n in range(60)]
    price, prices = D(1000), {}
    for at in instants:
        price = max(price + rng.randint(-30, 30) * tick, 100 * tick)
        prices[at] = str(price)
    orders: dict[str, dict[float, str]] = {"A": {}, "B": {}, "C": {}}
    held: dict[str, int] = dict.fromkeys(orders, 0)
    for at in instants[:-1]:
        for strategy_id, wanted in orders.items():
            if rng.random() < 0.3:
                units = rng.randint(-6, 6)
                held[strategy_id] += units
                if units:
                    wanted[at] = str(units)
    last = instants[-1]
    for strategy_id, units in held.items():
        if units:
            orders[strategy_id][last] = str(-units)
    return prices, orders


@pytest.mark.parametrize("settlement", PAID_AT_MARKS)
@pytest.mark.parametrize("currency", ["USD", "JPY"])
def test_random_books_are_reported_as_the_same_book_of_a_contract_paid_for(
    settlement: SettlementModel, currency: str
) -> None:
    """Three strategies that add to, cut, reverse and close out, netted against each other."""

    closed = won = 0
    unit = D(1) if currency == "JPY" else D("0.01")
    for seed in range(12):
        rng = random.Random(f"{settlement}-{currency}-{seed}")
        prices, orders = a_book(rng, D(5))
        multiplier = rng.choice(["1", "50", "2.5"])
        paid = ran(contract(settlement, multiplier, currency), prices, orders)
        whole = ran(contract(SettlementModel.OPTION_PREMIUM, multiplier, currency), prices, orders)
        left, right = reported(paid), reported(whole)

        assert left.attribution.pnl_by_strategy == right.attribution.pnl_by_strategy, seed
        assert list(left.attribution.pnl_by_asset.values()) == list(
            right.attribution.pnl_by_asset.values()
        )
        # Every figure but one is of the trades alone. Turnover is over the book's equity,
        # which is converted from what the book holds, to the cent.
        assert left.trades.turnover == pytest.approx(right.trades.turnover, rel=1e-9)
        assert replace(left.trades, turnover=None) == replace(right.trades, turnover=None), seed

        # And it is what the account was paid. A mark's payment is rounded where a trade's is
        # not, so yen of a contract worth two and a half may differ by one at each.
        native = replace(RATES, rates={("JPY", "USD"): FxRate("JPY", "USD", D(1), 1.5, "par")})
        at_par = paid.report_at(native)
        assert at_par is not None
        difference = paid.state.portfolio.realized_pnl.of(currency) - sum(
            at_par.attribution.pnl_by_asset.values()
        )
        rounded = currency == "JPY" and multiplier == "2.5"
        assert abs(difference) <= (len(paid.state.portfolio.ledger.transactions) * unit) * rounded
        closed += left.trades.closed_trades or 0
        won += round((left.trades.win_rate or 0) * (left.trades.closed_trades or 0))
    assert closed > 150 and closed / 4 < won < closed * 3 / 4


def test_what_an_open_contract_was_paid_is_divided_among_those_holding_it() -> None:
    """A long ten and B short four of it: each made what its own side did."""

    prices = {2.0: "100", 3.0: "110", 4.0: "120", 5.0: "125"}
    result = ran(
        contract(SettlementModel.FUTURES_VARIATION, "10"), prices,
        {"A": {2.0: "10"}, "B": {3.0: "-4"}},
    )  # fmt: skip
    report = reported(result)

    assert dict(report.attribution.pnl_by_strategy) == {"A": D("2500.00"), "B": D("-600.00")}
    assert sum(report.attribution.pnl_by_asset.values()) == D("1900.00")
    assert result.valuation_in("USD", RATES).realized_pnl == D("1900.00")
    # One trade closed, for what the four sold had made. The rest is open.
    assert (report.trades.closed_trades, report.trades.avg_win) == (1, D(400))


# --------------------------------------------------------------------------- #
# A settlement, and who held which side
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "settlement", [SettlementModel.FUTURES_VARIATION, SettlementModel.OPTION_PREMIUM]
)
@pytest.mark.parametrize("sides", [("10", "-4"), ("-10", "4"), ("10", "4"), ("-10", "-4")])
def test_a_settlement_pays_each_strategy_for_the_side_it_held(
    settlement: SettlementModel, sides: tuple[str, str]
) -> None:
    record = contract(settlement, "1", last_trade_at=6.0)
    result = ran(
        record, {2.0: "100", 3.0: "110", 4.0: "115"},
        {"A": {2.0: sides[0]}, "B": {3.0: sides[1]}},
        settlements=[ScheduledSettlement(ContractSettlement(record.asset_id, D(120)), 6.0)],
    )  # fmt: skip

    first, second = D(sides[0]), D(sides[1])
    made = {"A": first * 20, "B": second * 10}
    report = reported(result)
    if first * second < 0:
        assert dict(report.attribution.pnl_by_strategy) == made
    # Together they made what the account did, whichever way round they were.
    assert sum(report.attribution.pnl_by_strategy.values()) == sum(made.values())
    side = 1 if first + second > 0 else -1
    assert {
        each.strategy_id: each.quantity for each in result.state.trade_records[-1].contributions
    } == {"A": first * side, "B": second * side}


# --------------------------------------------------------------------------- #
# What cannot be told is not
# --------------------------------------------------------------------------- #


def test_a_run_that_let_go_of_a_contracts_fills_says_nothing_of_its_trades() -> None:
    prices = {2.0 + n: str(1000 + 5 * (n % 7)) for n in range(400)}
    orders = {"A": {2.0 + n: "3" if n % 2 == 0 else "-2" for n in range(0, 300)}}
    record = contract(SettlementModel.FUTURES_VARIATION, "1")
    result = ran(record, prices, orders, retention=RetentionPolicy(results=40))
    report = reported(result)

    assert result.state.portfolio.ledger.transactions.dropped > 0
    assert (report.attribution.pnl_by_strategy, report.attribution.pnl_by_asset) == ({}, {})
    trades = report.trades
    assert (trades.win_rate, trades.loss_rate, trades.avg_win, trades.avg_loss) == (None,) * 4
    assert (trades.profit_factor, trades.expectancy) == (None, None)
    assert trades.closed_trades and trades.avg_holding_period and trades.turnover


def test_a_run_that_let_go_of_trades_already_closed_reports_the_rest() -> None:
    """At a price that never moves no mark pays, so its ledger holds the fills its records do."""

    prices = {2.0 + n: "1000" for n in range(400)}
    orders = {"A": {2.0 + n: "1" if n % 2 == 0 else "-1" for n in range(400)}}
    record = contract(SettlementModel.FUTURES_VARIATION, "1")
    result = ran(record, prices, orders, retention=RetentionPolicy(results=40))
    report = reported(result)

    assert result.state.trade_records.dropped > 0
    assert dict(report.attribution.pnl_by_strategy) == {"A": D(0)}
    assert (report.trades.win_rate, report.trades.expectancy) == (0.0, D(0))


def test_a_trade_the_ledger_has_let_go_of_is_not_another_fills() -> None:
    """The marks that paid early on filled the ledger, which kept fewer fills than there are
    records of. The position was flat where it begins, so what it has is known; the rest is not."""

    prices = {2.0 + n: str(1000 + 5 * (n % 7)) if n < 61 else "1000" for n in range(200)}
    orders = {"A": {2.0 + n: "1" if n % 2 == 0 else "-1" for n in range(200)}}
    record = contract(SettlementModel.FUTURES_VARIATION, "1")
    result = ran(record, prices, orders, retention=RetentionPolicy(results=40))
    kept = [each.quantity for each in result.state.portfolio.ledger.transactions
            if each.type in (TransactionType.BUY, TransactionType.SELL)]  # fmt: skip

    assert sum(kept) == 0 < len(kept) < len(result.state.trade_records)
    report = reported(result)
    assert (dict(report.attribution.pnl_by_strategy), report.trades.win_rate) == ({}, None)
    assert report.trades.closed_trades == len(result.state.trade_records) // 2


def test_a_contract_that_was_split_is_not_guessed_at() -> None:
    record = contract(SettlementModel.PERPETUAL, "1")
    result = ran(
        record, {2.0: "100", 3.0: "104", 5.0: "53", 6.0: "54"}, {"A": {2.0: "10", 6.0: "-20"}},
        splits=[ScheduledSplit(Split(record.asset_id, D(2)), 4.0)],
    )  # fmt: skip
    report = reported(result)

    # The book is flat, and two of its fills say it is not.
    assert not result.state.portfolio.positions
    assert (dict(report.attribution.pnl_by_strategy), report.trades.win_rate) == ({}, None)
    assert report.trades.closed_trades == 1


def test_a_run_that_goes_on_is_not_reported_past_its_report() -> None:
    record = contract(SettlementModel.FUTURES_VARIATION, "1")
    result = ran(record, {2.0: "100", 3.0: "104"}, {"A": {2.0: "10"}})
    assert dict(reported(result).attribution.pnl_by_strategy) == {"A": D("40.00")}

    later = RunEngine.advance(
        result.run, MarketRecord("LATER", 200.0, quote(record, 200.0, D(130))), context_factory,
        rates=RATES,
    )[0]  # fmt: skip
    after = RunEngine.report(later, RATES)
    assert after is not None and dict(after.attribution.pnl_by_strategy) == {}


def test_a_venues_later_stamp_does_not_make_a_finished_run_one_that_went_on() -> None:
    """A venue's fill may be stamped after the last quote the session saw."""

    record = contract(SettlementModel.FUTURES_VARIATION, "1")
    result = ran(record, {2.0: "100", 3.0: "104"}, {"A": {2.0: "10", 3.0: "-10"}})
    ledger = result.state.portfolio.ledger
    *entries, last = ledger.transactions
    stamped = replace(
        ledger, transactions=AppendOnlyLog([*entries, replace(last, timestamp=10_000.0)])
    )

    report = RunEngine.report(with_ledger(result, stamped), RATES)
    assert last.type is TransactionType.SELL
    assert report == reported(result)
    assert report is not None and report.trades.avg_win == D(40)


def with_ledger(result: BacktestResult, ledger: TransactionLedger) -> RunState:
    pipeline = result.state
    portfolio = replace(pipeline.portfolio, ledger=ledger)
    return replace(result.run, pipeline=replace(pipeline, portfolio=portfolio))


# --------------------------------------------------------------------------- #
# An NDF, and evidence
# --------------------------------------------------------------------------- #


def test_an_ndf_makes_what_its_fixing_pays() -> None:
    result = frozen.BY_FIXTURE["replay_ndf.json"].inputs().uninterrupted()
    rates = FxRates.of([FxRate("INR", "USD", D("0.012"), 1.0, "desk")])
    report = result.report_at(rates)
    assert report is not None

    (deal,) = result.state.trade_records
    paid = result.state.portfolio.realized_pnl.of("USD")
    assert paid > 0 and dict(report.attribution.pnl_by_strategy) == {"S": paid}
    assert (report.trades.closed_trades, report.trades.win_rate) == (1, 1.0)
    assert report.trades.avg_win == paid
    fixing = next(
        each for each in result.state.portfolio.ledger.transactions if "ndf_fixing" in each.metadata
    )
    dealt = next(
        each
        for each in result.state.portfolio.ledger.transactions
        if "ndf_notional" in each.metadata
    )
    assert report.trades.avg_holding_period == fixing.timestamp - dealt.timestamp
    assert deal.realized_pnl == 0

    # Gone from the ledger, it was fixed, and nothing left says at what.
    forgotten = RunEngine.report(with_ledger(result, TransactionLedger()), rates)
    assert forgotten is not None
    assert (dict(forgotten.attribution.pnl_by_strategy), forgotten.trades.win_rate) == ({}, None)


def test_an_ndf_quoted_in_the_accounts_own_currency_is_closed_by_its_fixing_too() -> None:
    """Nothing in it takes a rate, and still no fill says what it made."""

    terms = ndf.NDF.terms
    assert isinstance(terms, FxTerms)
    rupees = InstrumentRecord(
        "INRUSD1M", AssetType.FOREX, "XFXV", "USD",
        terms=replace(terms, base="INR", quote="USD"),
    )  # fmt: skip

    class Buys(BaseStrategy):
        def on_quote(self, context: StrategyContext, event: Any) -> tuple[Intent, ...]:
            if event.quote.timestamp != ndf.WED:
                return ()
            return (Intent("S", rupees.asset_id, D(8_000_000), timestamp=ndf.WED),)

    config = backtest_config("S", starting_cash=ndf.CASH)
    pipeline = replace(
        config.pipeline, instruments=registry_of(rupees), calendars=ndf.CALENDARS,
        also_settles=frozenset({"INR"}), budget=config.pipeline.budget.in_currency("USD"),
        risk_limits=permissive_risk_limits(D("10000000")),
    )  # fmt: skip
    marks = [(ndf.WED, "0.0120"), (ndf.utc(5, 8, 13), "0.0125"), (ndf.AFTER, "0.0125")]
    fixing = FxRate("INR", "USD", D("0.0125"), ndf.FIXING_AT, ndf.SOURCE)
    result = BacktestEngine.run(
        replace(config, pipeline=pipeline),
        MarketDataset.of("NDF", [price_of(rupees.asset_id, at, D(mid)) for at, mid in marks]),
        running_strategy_state("S", Buys()),
        context_factory,
        schedule=RunSchedule.of(
            rates=[FxRate("INR", "USD", D("0.012"), 1.0, "test")],
            fixings=[ScheduledFixing(rupees.asset_id, fixing, ndf.FIXING_AT)],
        ),
    )
    report = result.report
    assert report is not None

    # Eight million rupees bought at 0.0120 and fixed at 0.0125.
    assert dict(report.attribution.pnl_by_strategy) == {"S": D("4000.00")}
    assert (report.trades.closed_trades, report.trades.avg_win) == (1, D(4000))
    assert result.state.trade_records[0].realized_pnl == 0


def test_evidence_of_a_futures_run_is_of_its_trades() -> None:
    prices = {2.0: "100", 3.0: "104", 4.0: "103", 5.0: "107", 6.0: "101", 7.0: "99"}
    result = ran(
        contract(SettlementModel.FUTURES_VARIATION), prices,
        {"A": {2.0: "1", 5.0: "-1", 6.0: "1", 7.0: "-1"}},
    )  # fmt: skip
    metrics = evidence_from_backtest(result, "A", 10.0).metrics

    assert (metrics["win_rate"], metrics["profit_factor"]) == (0.5, 3.5)
    equity = [Fraction(point.total_equity) for point in result.equity_curve]
    assert metrics["turnover"] == float(
        Fraction(100 * (100 + 107 + 101 + 99)) * len(equity) / sum(equity)
    )
