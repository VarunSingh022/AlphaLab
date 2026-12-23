"""A package's legs are sized and judged at the run's own exchange rates (V44-F19).

Until v4.4 a package was allocated and risk-checked with an empty table of rates,
so a package holding a leg priced in another currency than the account's stopped
the run with ``MissingRateError`` whatever rates the run was given. The same legs
asked for as two orders traded. Same-currency packages needed no rate and were
not affected; nothing a run that finished computed is changed.

By hand: a dollar account holding 50,000 euros buys ten of each of two shares
quoted at 101.00 euros, for 2,020 euros, at 1.10 dollars a euro.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine, BacktestResult, MarketDataset, RunSchedule
from alphalab.backtesting.schedule import Funding
from alphalab.common.order_terms import MARKET
from alphalab.core.enums import AssetType
from alphalab.instrument.record import InstrumentRecord
from alphalab.portfolio.fx import FxRate, MissingRateError
from alphalab.risk.limits import OrderSizeLimit, RiskLimits
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind, Leg, PackageRefused
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.harness import (
    backtest_config,
    context_factory,
    permissive_risk_limits,
    quote,
    registry_of,
    running_strategy_state,
)

D = Decimal
ONE = InstrumentRecord("AAA", AssetType.EQUITY, "XETR", "EUR")
TWO = InstrumentRecord("BBB", AssetType.EQUITY, "XETR", "EUR")
LAST = max(ONE.asset_id, TWO.asset_id)
EURO = FxRate("EUR", "USD", D("1.10"), 5.0, "test")
WIDE = permissive_risk_limits(D("10000000"))


class Buys(BaseStrategy):
    """Ten of each share at the second instant, once both are priced: one package, or two orders."""

    def __init__(self, *, packaged: bool = True) -> None:
        self._packaged = packaged

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if (event.quote.timestamp, event.quote.asset_id) != (20.0, LAST):
            return ()
        if self._packaged:
            legs = (Leg(ONE.asset_id, D("1")), Leg(TWO.asset_id, D("1")))
            return (
                Intent(
                    "S",
                    "PAIR",
                    D("10"),
                    terms=MARKET,
                    timestamp=20.0,
                    kind=IntentKind.PACKAGE,
                    legs=legs,
                ),
            )
        return tuple(Intent("S", record.asset_id, D("10"), timestamp=20.0) for record in (ONE, TWO))


def run(strategy: Buys, *rates: FxRate, limits: RiskLimits = WIDE) -> BacktestResult:
    base = backtest_config("S", starting_cash=D("100000"), risk_limits=limits)
    pipeline = replace(
        base.pipeline,
        budget=base.pipeline.budget.in_currency("USD"),
        instruments=registry_of(ONE, TWO),
        also_settles=frozenset({"EUR"}),
    )
    quotes = [
        replace(quote(asset_id, at, D(mid)), currency="EUR")
        for at, mid in ((10.0, "100"), (20.0, "101"), (30.0, "102"))
        for asset_id in sorted((ONE.asset_id, TWO.asset_id))
    ]
    return BacktestEngine.run(
        replace(base, pipeline=pipeline),
        MarketDataset.of("PAIR", quotes),
        running_strategy_state("S", strategy),
        context_factory,
        schedule=RunSchedule.of(rates=rates, fundings=[Funding(D("50000"), "EUR", 6.0)]),
    )


def refusals(result: BacktestResult) -> list[str]:
    return [e.reason for e in result.state.strategy.events if isinstance(e, PackageRefused)]


def test_a_package_priced_in_a_second_currency_trades_as_its_legs_would() -> None:
    packaged, singly = run(Buys(), EURO), run(Buys(packaged=False), EURO)
    for result in (packaged, singly):
        assert sorted(fill.asset_id for fill in result.fills) == sorted(
            (ONE.asset_id, TWO.asset_id)
        )
        assert [(fill.quantity, fill.price) for fill in result.fills] == [(D("10"), D("101"))] * 2
        cash = result.state.portfolio.cash
        assert cash.balance("USD") == D("100000.00")
        assert cash.balance("EUR") == D("50000") - 2 * 10 * D("101")
    assert refusals(packaged) == []
    # Equity at the run's rate: 100,000 dollars, 47,980 euros of cash and 2,040 of shares.
    last = packaged.state.portfolio_snapshots[-1]
    assert last.total_equity == D("100000") + (D("47980") + D("2040")) * D("1.10")


def test_the_legs_are_judged_in_the_accounts_currency_at_that_rate() -> None:
    """Ten at 101.00 euros is 1,111.00 dollars: a limit a cent below refuses, one at it does not."""

    def limited(notional: str) -> RiskLimits:
        return replace(WIDE, order_size=OrderSizeLimit(D("100000"), D(notional)))

    assert len(run(Buys(), EURO, limits=limited("1111.00")).fills) == 2
    refused = run(Buys(), EURO, limits=limited("1110.99"))
    assert refused.fills == ()
    (reason,) = refusals(refused)
    assert "Risk refused leg" in reason
    # At another rate the same legs are worth another amount, and the same limit lets them by.
    cheaper = replace(EURO, rate=D("1.05"))
    assert len(run(Buys(), cheaper, limits=limited("1110.99")).fills) == 2


def test_with_no_rate_given_the_run_still_stops_naming_the_pair() -> None:
    with pytest.raises(MissingRateError, match="EUR/USD"):
        run(Buys())
