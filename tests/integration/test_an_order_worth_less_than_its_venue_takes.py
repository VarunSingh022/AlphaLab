"""No order is placed that its venue would not take for its value (V45-F43).

``InstrumentEconomics.minimum_notional`` is the smallest order value a venue accepts. Until v4.5
it was asked of a target and not of a stated quantity, so the same order was refused or placed by
the way a strategy put it. Crypto venues state one for every pair.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine
from alphalab.common.order_terms import OrderTerms
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.bar import Bar, TimeFrame
from alphalab.runtime.run import RunState
from alphalab.strategy.events import Intent, IntentKind, Leg
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import book, through_every_driver

D = Decimal
LEAST = InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY, minimum_notional=D(1000))
SHARE = InstrumentRecord("SYN", AssetType.EQUITY, "XSYN", "USD", economics=LEAST)
OTHER = InstrumentRecord("OTH", AssetType.EQUITY, "XSYN", "USD")
ASSET = SHARE.asset_id
type Asked = Sequence[tuple[IntentKind, str, OrderTerms]]
DELTA, TARGET = IntentKind.DELTA, IntentKind.TARGET_QUANTITY
MARKET = OrderTerms()


class _Asks(BaseStrategy):
    def __init__(self, name: str, plan: Mapping[int, Asked]) -> None:
        self._name, self._plan, self._seen = name, plan, 0

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.bar.asset_id != ASSET:
            return ()
        self._seen += 1
        return tuple(self._asked(event.timestamp, *each) for each in self._plan.get(self._seen, ()))

    def _asked(self, at: float, kind: IntentKind, size: str, terms: OrderTerms) -> Intent:
        if kind is not IntentKind.PACKAGE:
            return Intent(self._name, ASSET, D(size), timestamp=at, kind=kind, terms=terms)
        legs = (Leg(OTHER.asset_id, D(1)), Leg(ASSET, D(1)))
        return Intent(self._name, "PAIR", D(size), timestamp=at, kind=kind, legs=legs)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return self._seen

    def restore_state(self, payload: Any, version: int) -> None:
        self._seen = payload


def _run(
    plans: Mapping[str, Mapping[int, Asked]], record: InstrumentRecord = SHARE, price: str = "10"
) -> list[int]:
    data = [
        Bar(r.asset_id, 60.0 * n, *(D(price),) * 4, D(10**7), None, None, TimeFrame.parse("1m"))
        for n in range(1, 6)
        for r in (OTHER, record)
    ]
    inputs = book(
        [record, OTHER], data, lambda: {name: _Asks(name, plan) for name, plan in plans.items()},
        capital=dict.fromkeys(plans, D(10**6)), subscriptions=("bars",),
        timing=FillTiming.NEXT_EVENT,
    )  # fmt: skip
    asked = BacktestEngine.run(inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts)
    run: RunState = asked.run
    if run.pipeline.fills:
        run = through_every_driver(inputs)
    return [
        int(f.quantity if f.side.name == "BUY" else -f.quantity)
        for f in run.pipeline.fills
        if f.asset_id == ASSET
    ]


@pytest.mark.parametrize("kind", [DELTA, TARGET])
def test_a_quantity_and_a_target_are_held_to_the_same_least_value(kind: IntentKind) -> None:
    """At 10: 99 shares are worth 990 and are refused, and 100 are worth 1,000 and are not."""

    assert _run({"A": {1: [(kind, "99", MARKET)]}}) == []
    assert _run({"A": {1: [(kind, "100", MARKET)]}}) == [100]


def test_a_sale_is_held_to_it_too() -> None:
    bought: Asked = [(DELTA, "150", MARKET)]
    assert _run({"A": {1: bought, 3: [(DELTA, "-99", MARKET)]}}) == [150]
    assert _run({"A": {1: bought, 3: [(DELTA, "-100", MARKET)]}}) == [150, -100]


def test_an_order_with_a_limit_is_worth_its_limit() -> None:
    """A hundred at 9.99 is worth 999 whatever the market is, and at 10.01 it is worth 1,001."""

    assert _run({"A": {1: [(DELTA, "100", OrderTerms.limit(D("9.99")))]}}) == []
    assert _run({"A": {1: [(DELTA, "100", OrderTerms.limit(D("10.01")))]}}) == [100]


def test_what_two_strategies_ask_for_together_is_one_order() -> None:
    """Sixty and forty of 1,000's worth: neither is an order alone, and together they are."""

    assert _run({"A": {1: [(DELTA, "60", MARKET)]}, "B": {1: [(DELTA, "40", MARKET)]}}) == [100]
    assert _run({"A": {1: [(DELTA, "60", MARKET)]}, "B": {1: [(DELTA, "39", MARKET)]}}) == []


def test_a_contract_is_worth_its_multiple() -> None:
    future = InstrumentRecord(
        "SYN", AssetType.EQUITY, "XSYN", "USD",
        economics=replace(LEAST, multiplier=D(50), settlement=SettlementModel.FUTURES_VARIATION),
    )  # fmt: skip
    assert future.asset_id == ASSET
    assert _run({"A": {1: [(DELTA, "1", MARKET)]}}, future) == []
    assert _run({"A": {1: [(DELTA, "2", MARKET)]}}, future) == [2]


def test_a_package_with_a_leg_below_it_is_not_placed() -> None:
    assert _run({"A": {1: [(IntentKind.PACKAGE, "99", MARKET)]}}) == []
    assert _run({"A": {1: [(IntentKind.PACKAGE, "100", MARKET)]}}) == [100]
