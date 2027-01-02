"""A run rounds what it converts to the decimals its account declares (V45-F76).

An account that keeps dollar coins, or bitcoin, states how many decimals each has. The rates a run
is given on its schedule were put in a table that knew ISO 4217 alone, so the first value the run
had to express in the account's own currency stopped it, naming the units the account had stated.
Found by experiment S45-29.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.schedule import Funding, ScheduleCursor
from alphalab.common.currency_units import CurrencyUnits, UnknownCurrencyUnitsError
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.quote import Quote
from alphalab.portfolio.fx import FxRate
from alphalab.portfolio.fx_feed import FxFeed, FxQuote, capture, restore
from alphalab.runtime.run import RunConfig
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.integration.families import SID, family, through_every_driver

D = Decimal
COIN = InstrumentRecord("BTC", AssetType.CRYPTO, "XCEX", "USDT")
PLACES = CurrencyUnits({"USDT": 4, "BTC": 8})
RATE = FxRate("BTC", "USDT", D("100000.123456"), 50.0, "the exchange")


class _BuysOne(KeepsState):
    KEEPS = ("done",)

    def __init__(self) -> None:
        self.done = False

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if self.done:
            return ()
        self.done = True
        return (Intent(SID, COIN.asset_id, D(1), timestamp=event.quote.timestamp),)


def test_an_account_in_dollar_coins_that_also_has_bitcoin() -> None:
    def configured(config: RunConfig) -> RunConfig:
        pipeline = config.pipeline
        return replace(config, pipeline=replace(
            pipeline, currency="USDT", also_settles=frozenset({"BTC"}), starting_cash=D(200_000),
            account=replace(pipeline.account, base_currency="USDT", currency_units=PLACES),
            budget=replace(pipeline.budget, currency="USDT"),
        ))  # fmt: skip

    size = D(10**6)
    run = through_every_driver(family(
        [COIN],
        [Quote(COIN.asset_id, 100.0 * n, D(100_000), D(100_000), size, size, "XCEX", "USDT")
         for n in range(1, 5)],
        _BuysOne, configure=configured, subscriptions=("quotes",), timing=FillTiming.SAME_EVENT,
        schedule=RunSchedule.of(rates=[RATE], fundings=[Funding(D("0.12345678"), "BTC", 60.0)]),
    ))  # fmt: skip
    # An eighth of a bitcoin, to the eighth place, in dollar coins to the fourth.
    worth = run.pipeline.portfolio_snapshots[-1].total_equity
    assert worth == 200_000 + D("12345.6932")


def test_a_cursor_and_a_feed_are_told_them() -> None:
    schedule = RunSchedule.of(rates=[RATE])
    told = ScheduleCursor.start(schedule, 60.0, currency_units=PLACES).rates
    assert told.convert(D("0.5"), "BTC", "USDT", 60.0).converted == D("50000.0617")
    untold = ScheduleCursor.start(schedule, 60.0).rates
    with pytest.raises(UnknownCurrencyUnitsError):
        untold.convert(D("0.5"), "BTC", "USDT", 60.0)

    feed, _ = FxFeed.apply(FxFeed.initialize("X", currency_units=PLACES), FxQuote(RATE, 1))
    assert feed.rates.convert(D("0.5"), "BTC", "USDT", 60.0).converted == D("50000.0617")
    assert restore(capture(feed), currency_units=PLACES) == feed
