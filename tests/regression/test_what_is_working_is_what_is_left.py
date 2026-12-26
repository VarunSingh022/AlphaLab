"""A strategy's working quantity is what its orders have left, not what they asked for (V44-F62).

``context.orders.net_quantity`` is documented as the number that answers "have I already
asked for this?", and :class:`~alphalab.rebalancing.RebalancingStrategy` adds it to what it
holds to have "the position allocation measures its targets against". Allocation counts
what is left of each order. This counted all of it: forty bought of a hundred, and a
strategy read forty held and a hundred to come. The oracle is allocation's own count.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.execution.policy import FillTiming, LiquidityCappedFill
from alphalab.market.quote import Quote
from alphalab.runtime._pipeline.economics import _working_shares
from alphalab.runtime.context_views import OrderShare, OrderView
from alphalab.runtime.run import RunConfig
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import book, through_every_driver
from tests.integration.harness import equity

D = Decimal
SHARE = equity("SHRE")
BID = OrderTerms.limit(D(99), TimeInForce.GTC)


def quoted(at: float, mid: str | int, size: int) -> Quote:
    half = D("0.05")
    return Quote(SHARE.asset_id, at, D(mid) - half, D(mid) + half, D(size), D(size), "X", "USD")


#: Forty are offered at 98, then thirty; between them the market is away.
DATA = [quoted(2.0, 100, 500), quoted(3.0, 98, 40), quoted(4.0, 100, 500), quoted(5.0, 98, 30),
        quoted(6.0, 100, 500), quoted(7.0, 98, 500), quoted(8.0, 100, 500)]  # fmt: skip


class Reads(BaseStrategy):
    """Bids for ``units`` at the first quote, and keeps what it reads at each."""

    def __init__(self, sid: str, units: int) -> None:
        self.sid, self.units = sid, units
        self.read: list[tuple[Decimal, Decimal]] = []

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.quote.timestamp
        left = context.orders.net_quantity(SHARE.asset_id)
        self.read.append((context.holdings.quantity(SHARE.asset_id), left))
        assert left == sum(
            (share.remaining for share in context.orders if share.remaining is not None), D(0)
        )
        if at != 2.0:
            return ()
        return (Intent(self.sid, SHARE.asset_id, D(self.units), timestamp=at, terms=BID),)


def capped(config: RunConfig) -> RunConfig:
    return replace(config, compile_analytics=False, fill_policy=LiquidityCappedFill(D(1)))


def played(**units: int) -> tuple[dict[str, Reads], Any]:
    kept: dict[str, Reads] = {}

    def make() -> dict[str, Reads]:
        kept.update({sid: Reads(sid, each) for sid, each in units.items()})
        return dict(kept)

    inputs = book(
        [SHARE], DATA, make, capital=dict.fromkeys(units, D(50_000)),
        subscriptions=("quotes",), timing=FillTiming.NEXT_EVENT, configure=capped,
    )  # fmt: skip
    through_every_driver(inputs)
    BacktestEngine.run(inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts)
    return kept, inputs


def test_a_half_filled_order_has_half_of_it_working() -> None:
    kept, _ = played(A=100)
    read = [(int(held), int(left)) for held, left in kept["A"].read]
    assert read == [(0, 0), (40, 60), (40, 60), (70, 30), (70, 30), (100, 0), (100, 0)]


def test_what_two_strategies_have_left_of_one_order_is_divided_as_its_fills_are() -> None:
    kept, _ = played(A=75, B=25)
    assert [held + left for held, left in kept["A"].read[1:]] == [75] * 6
    assert [held + left for held, left in kept["B"].read[1:]] == [25] * 6
    assert kept["A"].read[1] == (D(30), D(45)) and kept["B"].read[1] == (D(10), D(15))


@pytest.mark.parametrize("after", range(1, 7))
def test_a_strategy_reads_what_allocation_counts_toward_its_targets(after: int) -> None:
    _, inputs = played(A=60, B=-20)
    state = inputs.paused(after).run.pipeline
    for sid in ("A", "B"):
        probe = Intent(sid, SHARE.asset_id, D(0), kind=IntentKind.TARGET_QUANTITY)
        counted = _working_shares(state, (probe,)).get((sid, SHARE.asset_id), D(0))
        shares = OrderView(tuple(share for owner, share in _shares(state) if owner == sid))
        assert shares.net_quantity(SHARE.asset_id) == counted


def _shares(state: Any) -> Iterable[tuple[str, OrderShare]]:
    from alphalab.runtime.context_views import _shares_of

    return _shares_of(state.oms, state.allocation, state.oms.active_orders)


def test_a_share_built_without_what_is_left_counts_as_it_did() -> None:
    _, inputs = played(A=100)
    (order_id,) = inputs.paused(2).run.pipeline.oms.active_orders
    order = inputs.paused(2).run.pipeline.oms.orders.find(order_id)
    assert OrderView((OrderShare(order, D(100)),)).net_quantity(SHARE.asset_id) == 100
