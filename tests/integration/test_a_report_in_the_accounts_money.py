"""A report of a run in several currencies, or of contracts, adds up money once (V44-F71, ADR-0101).

A performance report's attribution, average win and loss, expectancy, profit factor and
turnover add up what the fills made and traded. Each fill's figures are in the currency its
instrument settles in, and its notional is quantity times price. Until v4.4 they were added as
they stood, so a book that made 100 dollars and 10,000 yen was reported as having made 10,100,
and one that traded contracts worth 100 a point as having turned over a hundredth of what it had.

The report in a run's record is part of what a result is named after. It is not touched:
``RunEngine.report`` and ``BacktestResult.report`` state it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from decimal import Decimal
from fractions import Fraction
from typing import Any

import pytest

from alphalab.analytics.report import PerformanceReport
from alphalab.backtesting import BacktestEngine, MarketDataset, RunSchedule
from alphalab.backtesting.schedule import Funding
from alphalab.backtesting.state import BacktestResult
from alphalab.conventions.economics import SettlementModel
from alphalab.core.enums import AssetType
from alphalab.instrument.economics import InstrumentEconomics
from alphalab.instrument.record import InstrumentRecord
from alphalab.lifecycle import digest_run
from alphalab.lifecycle.evidence import evidence_from_backtest
from alphalab.market.quote import Quote
from alphalab.market.record import MarketRecord
from alphalab.portfolio.fx import (
    FutureDatedRateError,
    FxRate,
    FxRates,
    MissingRateError,
    StaleRateError,
)
from alphalab.runtime.run import RunEngine
from alphalab.strategy import StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.harness import (
    backtest_config,
    context_factory,
    registry_of,
    running_strategy_state,
)
from tests.regression import v4_3_0_workloads as frozen

D = Decimal
DOLLARS = InstrumentRecord("USCO", AssetType.EQUITY, "X", "USD", sector="Industrials")
YEN = InstrumentRecord("JPCO", AssetType.EQUITY, "X", "JPY", sector="Industrials")
YEN_TOO = InstrumentRecord("JPTECH", AssetType.EQUITY, "X", "JPY", sector="Technology")
INDEX = InstrumentRecord(
    "PUT", AssetType.OPTION, "X", "USD",
    economics=InstrumentEconomics(D(100), SettlementModel.OPTION_PREMIUM),
)  # fmt: skip
#: What the run is stepped with, and what a reader states its report at.
STEPPED = (FxRate("JPY", "USD", D("0.01"), 1.5, "desk"), FxRate("USD", "JPY", D(100), 1.5, "desk"))
CLOSE = FxRates.of([FxRate("JPY", "USD", D("0.008"), 2.0, "close")])

#: ``instant: (instrument, units)``.
Orders = Mapping[float, tuple[InstrumentRecord, int]]


class Follows(BaseStrategy):
    def __init__(self, strategy_id: str, orders: Orders) -> None:
        self._strategy_id, self._orders = strategy_id, orders

    @property
    def strategy_id(self) -> str:
        return self._strategy_id

    def on_quote(self, context: StrategyContext, event: Any) -> tuple[Intent, ...]:
        record, units = self._orders.get(event.quote.timestamp, (None, 0))
        if record is None or record.asset_id != event.quote.asset_id:
            return ()
        at = event.quote.timestamp
        return (Intent(self._strategy_id, record.asset_id, D(units), timestamp=at),)


def quote(record: InstrumentRecord, at: float, price: str) -> Quote:
    size = D(1000)
    return Quote(record.asset_id, at, D(price), D(price), size, size, "X", record.currency)


def ran(quotes: list[Quote], orders: Orders, *instruments: InstrumentRecord) -> BacktestResult:
    """The book of ``orders``, funded with a million dollars and ten million yen."""

    config = backtest_config("S")
    pipeline = replace(
        config.pipeline,
        instruments=registry_of(*instruments),
        also_settles=frozenset({"JPY"}),
        budget=replace(config.pipeline.budget, currency="USD"),
    )
    return BacktestEngine.run(
        replace(config, pipeline=pipeline),
        MarketDataset.of("BOOK", quotes),
        running_strategy_state("S", Follows("S", orders)),
        context_factory,
        schedule=RunSchedule.of(rates=list(STEPPED), fundings=[Funding(D(10_000_000), "JPY", 1.6)]),
    )


def both(*extra: tuple[InstrumentRecord, float, str, int]) -> BacktestResult:
    """Ten shares each of a dollar and a yen stock, bought and sold: 100 dollars and 10,000 yen."""

    rows = [
        (DOLLARS, 2.0, "100", 10), (YEN, 2.5, "10000", 10),
        (DOLLARS, 3.0, "110", -10), (YEN, 3.5, "11000", -10), *extra,
    ]  # fmt: skip
    quotes = [quote(record, at, price) for record, at, price, _ in rows]
    return ran(quotes, {at: (r, units) for r, at, _, units in rows}, DOLLARS, YEN, YEN_TOO)


def recorded(result: BacktestResult) -> PerformanceReport:
    return result.state.analytics.reports[-1]


def mean_equity(result: BacktestResult) -> Fraction:
    last = {point.timestamp: point.total_equity for point in result.equity_curve}
    return sum((Fraction(equity) for equity in last.values()), Fraction(0)) / len(last)


# --------------------------------------------------------------------------- #
# Dollars and yen
# --------------------------------------------------------------------------- #


def test_what_two_currencies_made_is_added_at_the_rates_given() -> None:
    result = both()
    report = result.report_at(CLOSE)
    assert report is not None

    # 10,000 yen at 0.008 are 80 dollars.
    assert dict(report.attribution.pnl_by_strategy) == {"S": D("180.00")}
    assert dict(report.attribution.pnl_by_asset) == {
        DOLLARS.asset_id: D("100.00"),
        YEN.asset_id: D("80.00"),
    }
    assert dict(report.attribution.pnl_by_sector) == {"Industrials": D("180.00")}
    assert (report.trades.avg_win, report.trades.expectancy) == (D(90), D(90))
    assert (report.trades.win_rate, report.trades.closed_trades, report.trades.fills) == (1.0, 2, 4)
    # 1,000 + 1,100 dollars, and 100,000 + 110,000 yen, which are 1,680 dollars.
    assert report.trades.turnover == float(Fraction(3780) / mean_equity(result))
    # It is the valuation's realized P&L, at the same rates.
    assert (
        sum(report.attribution.pnl_by_asset.values())
        == result.valuation_in("USD", CLOSE).realized_pnl
    )


def test_without_rates_only_what_needs_none_is_stated() -> None:
    report = both().report
    assert report is not None

    assert dict(report.attribution.pnl_by_asset) == {DOLLARS.asset_id: D("100.00")}
    assert (report.attribution.pnl_by_strategy, report.attribution.pnl_by_sector) == ({}, {})
    trades = report.trades
    assert (trades.avg_win, trades.expectancy, trades.turnover) == (None, None, None)
    assert (trades.win_rate, trades.loss_rate, trades.closed_trades, trades.fills) == (1, 0, 2, 4)
    assert trades.avg_holding_period == 1.0


def test_the_recorded_report_and_the_results_name_are_what_they_were() -> None:
    result = both()
    before = digest_run(result).result_id

    assert dict(recorded(result).attribution.pnl_by_strategy) == {"S": D("10100.00")}
    stated, at_close = result.report, result.report_at(CLOSE)
    assert stated is not None and at_close is not None
    for report in (stated, at_close):
        # The curve is in dollars, so what is read off it is the record's.
        assert replace(
            report, trades=recorded(result).trades, attribution=recorded(result).attribution
        ) == recorded(result)
    assert digest_run(result).result_id == before


def test_losses_and_a_ratio_of_two_currencies() -> None:
    lost = both((DOLLARS, 4.0, "50", 10), (DOLLARS, 5.0, "46", -10))
    stated, report = lost.report, lost.report_at(CLOSE)
    assert stated is not None and report is not None

    # Forty dollars lost beside the 100 and the 10,000 yen won.
    assert (stated.trades.avg_loss, stated.trades.avg_win) == (D(-40), None)
    assert (stated.trades.profit_factor, stated.trades.expectancy) == (None, None)
    assert report.trades.avg_loss == D(-40)
    assert report.trades.profit_factor == 180 / 40
    assert abs(Fraction(report.trades.expectancy or 0) - Fraction(140, 3)) < Fraction(1, 10**30)


def test_a_ratio_within_one_currency_needs_no_rate() -> None:
    """A dollar account that trades only yen: what it won over what it lost is a number."""

    rows = [
        (YEN, 2.0, "10000", 10), (YEN, 3.0, "11000", -10),
        (YEN, 4.0, "11000", 10), (YEN, 5.0, "10500", -10),
    ]  # fmt: skip
    result = ran([quote(r, at, p) for r, at, p, _ in rows], {at: (r, u) for r, at, _, u in rows},
                 YEN)  # fmt: skip
    stated, report = result.report, result.report_at(CLOSE)
    assert stated is not None and report is not None

    assert stated.trades.profit_factor == report.trades.profit_factor == 2.0
    assert (stated.trades.avg_win, stated.trades.avg_loss) == (None, None)
    assert (report.trades.avg_win, report.trades.avg_loss) == (D(80), D(-40))
    assert dict(stated.attribution.pnl_by_strategy) == {}
    assert dict(report.attribution.pnl_by_strategy) == {"S": D("40.00")}


def test_each_currency_is_rounded_once_however_many_fills_it_took() -> None:
    """Three hundred gains of one yen at 0.0087 are 2.61 dollars, not 300 of a cent."""

    rows = [
        (YEN, 2.0 + n, "100" if n % 2 == 0 else "101", 1 if n % 2 == 0 else -1) for n in range(600)
    ]
    result = ran([quote(r, at, p) for r, at, p, _ in rows], {at: (r, u) for r, at, _, u in rows},
                 YEN)  # fmt: skip
    rates = FxRates.of([FxRate("JPY", "USD", D("0.0087"), 2.0, "close")])
    report = result.report_at(rates)
    assert report is not None

    assert dict(report.attribution.pnl_by_asset) == {YEN.asset_id: D("2.61")}
    assert (
        sum(report.attribution.pnl_by_asset.values())
        == result.valuation_in("USD", rates).realized_pnl
    )


def test_an_opening_trade_in_another_currency_takes_no_rate_from_what_was_made() -> None:
    """Nothing is made in yen by buying: only the turnover takes a rate."""

    rows = [(DOLLARS, 2.0, "100", 10), (YEN, 2.5, "10000", 10), (DOLLARS, 3.0, "110", -10)]
    result = ran([quote(r, at, p) for r, at, p, _ in rows], {at: (r, u) for r, at, _, u in rows},
                 DOLLARS, YEN)  # fmt: skip
    stated, report = result.report, result.report_at(CLOSE)
    assert stated is not None and report is not None

    assert stated.attribution == report.attribution
    assert dict(stated.attribution.pnl_by_asset) == {
        DOLLARS.asset_id: D("100.00"),
        YEN.asset_id: D("0.00"),
    }
    assert dict(stated.attribution.pnl_by_strategy) == {"S": D("100.00")}
    assert replace(stated.trades, turnover=report.trades.turnover) == report.trades
    assert stated.trades.turnover is None


def test_a_rate_that_is_missing_too_old_or_too_new_is_refused() -> None:
    result = both()
    with pytest.raises(MissingRateError, match="JPY"):
        result.report_at(FxRates.of([FxRate("EUR", "USD", D("1.1"), 2.0, "close")]))
    old = FxRates.of([FxRate("JPY", "USD", D("0.008"), 1.0, "close")], max_age_seconds=1.0)
    with pytest.raises(StaleRateError):
        result.report_at(old)
    # As a valuation at the same instant does: the run ended before it was true.
    later = FxRates.of([FxRate("JPY", "USD", D("0.008"), 9.0, "next day")])
    for stated in (result.report_at, lambda rates: result.valuation_in("USD", rates)):
        with pytest.raises(FutureDatedRateError):
            stated(later)


# --------------------------------------------------------------------------- #
# Contracts
# --------------------------------------------------------------------------- #


def test_a_contract_turns_the_book_over_by_what_it_is_worth() -> None:
    rows = [(INDEX, 2.0, "3", 10), (INDEX, 3.0, "4", -10)]
    result = ran([quote(r, at, p) for r, at, p, _ in rows], {at: (r, u) for r, at, _, u in rows},
                 INDEX)  # fmt: skip
    report = result.report
    assert report is not None

    # Ten contracts of 100 at 3 and at 4: 7,000 dollars. The record says 70.
    equity = mean_equity(result)
    assert report.trades.turnover == float(Fraction(7000) / equity)
    assert recorded(result).trades.turnover == float(Fraction(70) / equity)
    # What it made is money already, and is as it was: nothing else in the report moved.
    assert dict(report.attribution.pnl_by_strategy) == {"S": D("1000.00")}
    assert (
        replace(report.trades, turnover=recorded(result).trades.turnover) == recorded(result).trades
    )
    assert report.attribution == recorded(result).attribution


def test_a_price_below_zero_is_traded_all_the_same() -> None:
    """A spread bought at -2 and sold at 3: five traded a unit, where the record says one."""

    spread = InstrumentRecord(
        "SPREAD", AssetType.FUTURE, "X", "USD",
        economics=InstrumentEconomics(
            D(1), SettlementModel.FUTURES_VARIATION, allows_negative_prices=True
        ),
    )  # fmt: skip
    rows = [(spread, 2.0, "-2", 10), (spread, 3.0, "3", -10)]
    result = ran([quote(r, at, p) for r, at, p, _ in rows], {at: (r, u) for r, at, _, u in rows},
                 spread)  # fmt: skip
    report = result.report
    assert report is not None

    equity = mean_equity(result)
    assert recorded(result).trades.turnover == float(Fraction(10) / equity)
    assert report.trades.turnover == float(Fraction(50) / equity)
    assert dict(report.attribution.pnl_by_strategy) == {"S": D("50.00")}


def test_a_swap_paid_for_below_zero_is_traded_all_the_same() -> None:
    """A credit default swap's value may be less than nothing, and it is paid for in full at it."""

    swap = InstrumentRecord(
        "CDS", AssetType.CREDIT_DEFAULT_SWAP, "X", "USD",
        economics=InstrumentEconomics(
            D(1), SettlementModel.CASH_EQUITY, allows_negative_prices=True
        ),
    )  # fmt: skip
    rows = [(swap, 2.0, "-2", 10), (swap, 3.0, "3", -10)]
    result = ran([quote(r, at, p) for r, at, p, _ in rows], {at: (r, u) for r, at, _, u in rows},
                 swap)  # fmt: skip
    report = result.report
    assert report is not None

    assert report.trades.turnover == float(Fraction(50) / mean_equity(result))
    assert dict(report.attribution.pnl_by_strategy) == {"S": D("50.00")}


def test_the_equity_it_is_taken_over_is_one_point_an_instant() -> None:
    """Two records at one instant leave two points of the curve, and the second is the book."""

    rows = [(DOLLARS, 2.0, "100", 1000), (YEN, 2.0, "10000", 0), (DOLLARS, 3.0, "150", 0),
            (YEN, 3.0, "10000", 10), (DOLLARS, 4.0, "150", 0)]  # fmt: skip
    result = ran([quote(r, at, p) for r, at, p, _ in rows],
                 {2.0: (DOLLARS, 1000), 3.0: (YEN, 10)}, DOLLARS, YEN)  # fmt: skip
    report = result.report_at(CLOSE)
    assert report is not None

    points = result.equity_curve
    every = sum((Fraction(point.total_equity) for point in points), Fraction(0)) / len(points)
    traded = Fraction(100_000) + Fraction(100_000) * Fraction(8, 1000)
    assert len({point.timestamp for point in points}) < len(points)
    assert every != mean_equity(result)
    assert report.trades.turnover == float(traded / mean_equity(result))


# --------------------------------------------------------------------------- #
# What does not move
# --------------------------------------------------------------------------- #


def test_a_run_in_one_currency_of_plain_units_reads_the_report_it_recorded() -> None:
    result = frozen.BY_FIXTURE["replay_paused.json"].inputs().uninterrupted()

    assert result.report is recorded(result)
    assert result.report_at(CLOSE) is recorded(result)


def test_the_frozen_forward_keeps_its_record_and_is_read_in_dollars() -> None:
    """Its deal is in rupees over a dollar book: recorded as turning it over 41 times."""

    result = frozen.BY_FIXTURE["replay_ndf.json"].inputs().uninterrupted()
    rates = FxRates.of([FxRate("INR", "USD", D("0.012"), 1.0, "desk")])
    report = result.report_at(rates)
    assert result.report is not None and report is not None

    turnover = recorded(result).trades.turnover
    assert turnover is not None and turnover > 41
    assert result.report.trades.turnover is None
    assert report.trades.turnover == pytest.approx(turnover * 0.012)


def test_a_session_run_by_hand_is_read_the_same_way() -> None:
    result = both()
    assert RunEngine.report(result.run) == result.report
    assert RunEngine.report(result.run, CLOSE) == result.report_at(CLOSE)


def test_a_run_that_goes_on_after_its_report_is_reported_as_far_as_that() -> None:
    result = both()
    later = RunEngine.advance(
        result.run,
        MarketRecord("LATER", 9.0, quote(DOLLARS, 9.0, "120")),
        context_factory,
        rates=FxRates.of(STEPPED),
    )[0]
    more = later.pipeline.trade_records.extend(later.pipeline.trade_records[2:3])
    later = replace(later, pipeline=replace(later.pipeline, trade_records=more))

    report, stated = RunEngine.report(later, CLOSE), result.report_at(CLOSE)
    assert report is not None and stated is not None
    assert (report.attribution, report.trades.fills) == (stated.attribution, 4)


def test_a_run_that_compiled_no_report_has_none() -> None:
    frozen_run = frozen.BY_FIXTURE["replay_paused.json"].inputs()
    config = replace(frozen_run.config, compile_analytics=False)
    result = replace(frozen_run, config=config).uninterrupted()

    assert (result.report, result.report_at(CLOSE)) == (None, None)


def test_what_is_recorded_as_evidence_is_the_stated_figure() -> None:
    result = both((DOLLARS, 4.0, "50", 10), (DOLLARS, 5.0, "46", -10))
    plain: Any = evidence_from_backtest(result, "S", 10.0)
    at_close: Any = evidence_from_backtest(result, "S", 10.0, rates=CLOSE)

    assert {"turnover", "profit_factor"}.isdisjoint(plain.metrics)
    assert at_close.metrics["profit_factor"] == 4.5
    assert set(at_close.metrics) - set(plain.metrics) == {"turnover", "profit_factor"}
    assert {name: at_close.metrics[name] for name in plain.metrics} == plain.metrics
