"""A run saved anywhere goes on as it would have, whatever order its parts were named in.

A mapping is written as a JSON object, and a payload's keys are written sorted. So everything
a run keeps by name comes back in the order of the names. Nothing a run does may turn on the
order it had them in: which strategy is asked first, which order of an instrument has its turn
first, whose share of a fill is rounded, which currency is converted, which limit speaks.

Every other test names its strategies A and B and its assets as they come. This one names
nothing in order. Four strategies trade seven instruments in three currencies, net against
each other, wait at limits, are refused and are called for margin, and the run is stopped,
written, read and finished from several places.
"""

from __future__ import annotations

import random
from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.replay_snapshot import capture, from_primitives
from alphalab.backtesting.schedule import Funding
from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming, LiquidityCappedFill, RestRemainder
from alphalab.instrument.margin import MarginBasis, MarginTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.lifecycle import digest_run
from alphalab.market.quote import Quote
from alphalab.persistence import deserialize, serialize
from alphalab.portfolio.fx import FxRate
from alphalab.runtime.run import RunConfig
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import FillEvent, Intent, IntentKind, OrderEvent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import book
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
GTC = TimeInForce.GTC
#: As a researcher might name them, and in no order.
NAMES = ("ZEBRA", "alpha", "MIDDLE-9", "MIDDLE-10")
LEVERED = MarginTerms(MarginBasis.VALUE_RATE, D("0.5"), D("0.3"), purchase_on_margin=True)
RECORDS = tuple(
    InstrumentRecord(symbol, AssetType.EQUITY, "XNAS", currency, margin=terms)
    for symbol, currency, terms in (
        ("ZED", "USD", None), ("ABLE", "EUR", None), ("MIKE", "USD", LEVERED),
        ("JAPAN", "JPY", None), ("BRAVO", "USD", None), ("YANKEE", "EUR", None),
        ("CHARLIE", "USD", LEVERED),
    )
)  # fmt: skip


class Restless(BaseStrategy):
    """Asks for something new at most quotes, and answers its fills and refusals."""

    def __init__(self, sid: str) -> None:
        self.sid = sid
        self.heard = 0

    def _draw(self, at: float, asset_id: str) -> random.Random:
        return random.Random(f"{self.sid}:{at}:{asset_id}:{self.heard}")

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        quote, draw = event.quote, self._draw(event.quote.timestamp, event.quote.asset_id)
        at, asset_id = quote.timestamp, quote.asset_id
        # What it reads goes into what it asks for, so a view that differs shows.
        held = context.holdings.quantity(asset_id)
        working = context.orders.net_quantity(asset_id)
        names = "".join(sorted(context.portfolio.positions)) + str(len(context.orders))
        chance = random.Random(f"{names}{held}{working}{draw.random()}")
        if chance.random() < 0.3:
            return ()
        if chance.random() < 0.08:
            return (Intent(self.sid, asset_id, D(0), timestamp=at, kind=IntentKind.CANCEL),)
        away = 1 + D(chance.choice([-2, -1, 0, 1, 2])) / 100
        price = (quote.bid * away).quantize(D("0.01"))
        terms = chance.choice(
            [
                MARKET,
                OrderTerms.limit(price, GTC),
                OrderTerms.limit(price, GTC, one_of="way"),
                OrderTerms.stop((quote.ask * (2 - away)).quantize(D("0.01")), GTC, one_of="way"),
            ]
        )
        if chance.random() < 0.3:
            kind, units = IntentKind.TARGET_QUANTITY, D(chance.randrange(-30, 31))
        else:
            kind, units = IntentKind.DELTA, D(chance.choice([-17, -5, 3, 7, 11, 23]))
        if not units and kind is IntentKind.DELTA:
            return ()
        return (Intent(self.sid, asset_id, units, timestamp=at, terms=terms, kind=kind),)

    def on_fill(self, context: StrategyContext, event: FillEvent) -> Iterable[Intent]:
        self.heard += 1
        if self.heard % 5:
            return ()
        units = D(1 if event.side == "sell" else -1)
        return (Intent(self.sid, event.instrument, units, timestamp=event.timestamp),)

    def on_order(self, context: StrategyContext, event: OrderEvent) -> Iterable[Intent]:
        self.heard += 1
        return ()

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return self.heard

    def restore_state(self, payload: Any, version: int) -> None:
        self.heard = payload


def _data(seed: int, records: int) -> list[Quote]:
    draw = random.Random(seed)
    mids = {record.symbol: 100.0 for record in RECORDS}
    quotes = []
    for n in range(records):
        record = draw.choice(RECORDS)
        mids[record.symbol] *= 1 + draw.randrange(-40, 41) / 1000
        mid = D(f"{mids[record.symbol]:.2f}")
        size = D(draw.choice([4, 9, 40]))
        quotes.append(
            Quote(record.asset_id, 2.0 + n, mid - D("0.05"), mid + D("0.05"), size, size,
                  "XNAS", record.currency)
        )  # fmt: skip
    return quotes


def _rates(at: float) -> tuple[FxRate, ...]:
    pairs = (("JPY", "USD", "0.0067"), ("EUR", "USD", "1.10"), ("USD", "JPY", "149"),
             ("USD", "EUR", "0.91"))  # fmt: skip
    return tuple(FxRate(base, quote, D(rate), at, "desk") for base, quote, rate in pairs)


def _configured(config: RunConfig) -> RunConfig:
    pipeline = replace(
        config.pipeline,
        also_settles=frozenset({"JPY", "EUR"}),
        remainder=RestRemainder(events=3),
        budget=replace(config.pipeline.budget, currency="USD", enforce_strategy_budgets=True),
    )
    return replace(
        config, compile_analytics=False, pipeline=pipeline, fill_policy=LiquidityCappedFill(D(1))
    )


RECORDS_IN_ALL = 120


def _inputs(seed: int, timing: FillTiming) -> Inputs:
    return book(
        RECORDS, _data(seed, RECORDS_IN_ALL), lambda: {sid: Restless(sid) for sid in NAMES},
        capital=dict.fromkeys(NAMES, D(25_000)), subscriptions=("quotes", "fills", "orders"),
        timing=timing, configure=_configured,
        schedule=RunSchedule.of(
            rates=[*_rates(1.5), *_rates(70.0)],
            fundings=[Funding(D(1_000_000), "EUR", 1.6), Funding(D(100_000_000), "JPY", 1.6)],
        ),
    )  # fmt: skip


@pytest.mark.parametrize(
    ("seed", "timing"), [(0, FillTiming.SAME_EVENT), (1, FillTiming.NEXT_EVENT)]
)
def test_stopped_anywhere_it_ends_as_it_would_have(seed: int, timing: FillTiming) -> None:
    """At every twenty-fourth record; while it was written, at every twelfth of 180, twice."""

    inputs = _inputs(seed, timing)
    whole = inputs.uninterrupted()
    run = whole.run.pipeline
    assert whole.run.strategy_failures == ()
    # It is a run in which the order could have mattered.
    assert len(run.fills) > 40 and len(run.portfolio.positions) >= 6
    shares = run.allocation.strategy_positions
    assert shares is not None
    shared = [each for each in shares.values() if len(each) > 3]
    assert len(shared) == 4 and len(run.portfolio.cash.balances) == 3
    expected = digest_run(whole).result_id
    for after in range(24, RECORDS_IN_ALL, 24):
        text = serialize(capture(inputs.paused(after)))
        assert digest_run(inputs.resumed(from_primitives(deserialize(text)))).result_id == expected


def test_a_wrong_order_would_show() -> None:
    """A guard on the guard: the same run with the orders working at a stop turned about."""

    inputs = _inputs(1, FillTiming.NEXT_EVENT)
    payload = deserialize(serialize(capture(inputs.paused(48))))
    working = payload["run"]["pipeline"]["oms"]["active_orders"]
    assert len(working) > 5
    working.reverse()
    turned = digest_run(inputs.resumed(from_primitives(payload))).result_id
    assert turned != digest_run(inputs.uninterrupted()).result_id
