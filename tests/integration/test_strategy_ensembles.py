"""Three strategies in one run, netted into one order and attributed by share (v4.3, WS-10 item 13).

``strategy.compose.start_ensemble`` starts several strategies under their own
identities. These tests hold what the run then does with them:

* **One order, three contributors.** Three members asking for 60, 40 and 20 of
  one asset at one bar net into one order of 120. Its trade keeps each
  member's signed contribution, and each member's position is its own share.
* **An ensemble is its members started one by one**: the same run, digest for
  digest.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

from alphalab.backtesting import BacktestEngine, BacktestResult, MarketDataset
from alphalab.lifecycle import digest_run
from alphalab.market.bar import Bar, TimeFrame
from alphalab.strategy.compose import Member, start_ensemble
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.runtime import create_runtime, start_strategy
from alphalab.strategy.state import RuntimeState
from tests.integration.harness import backtest_config, context_factory, equity, registry_of

D = Decimal
WIDGET = equity("WIDGET")


def _bar(at: float, close: str) -> Bar:
    price = D(close)
    return Bar(WIDGET.asset_id, at, price, price, price, price, D("1000"), None, None, TimeFrame.D1)


DATASET = MarketDataset.of(
    "ensemble", [_bar(t, p) for t, p in ((2.0, "50"), (3.0, "51"), (4.0, "49"), (5.0, "52"))]
)
ASKS = {"A": D("60"), "B": D("40"), "C": D("20")}


class _Wants(BaseStrategy):
    """Asks once, at its first bar, for a delta of its declared quantity."""

    def __init__(self, strategy_id: str, quantity: Decimal) -> None:
        self._strategy_id = strategy_id
        self._quantity = quantity
        self._asked = False

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        if self._asked:
            return ()
        self._asked = True
        return (
            Intent(
                strategy_id=self._strategy_id,
                instrument=WIDGET.asset_id,
                target=self._quantity,
                timestamp=event.bar.timestamp,
            ),
        )


def _members() -> list[Member]:
    return [Member(s, _Wants(s, q), {}, frozenset({"bars"})) for s, q in ASKS.items()]


def _run(state: RuntimeState) -> BacktestResult:
    config = backtest_config("A")
    budget = config.pipeline.budget
    third = budget.global_capital / 3
    pipeline = replace(
        config.pipeline,
        budget=replace(budget, strategy_budgets=dict.fromkeys(ASKS, third)),
        instruments=registry_of(WIDGET),
    )
    return BacktestEngine.run(replace(config, pipeline=pipeline), DATASET, state, context_factory)


def test_an_ensembles_netted_order_is_attributed_to_each_member_by_its_share() -> None:
    result = _run(start_ensemble(create_runtime(), _members(), at=1.0))
    trades = [r for r in result.state.trade_records if r.asset_id == WIDGET.asset_id]
    assert len(trades) == 1, "three asks netted into one order"
    (trade,) = trades
    assert sorted((c.strategy_id, c.quantity) for c in trade.contributions) == sorted(ASKS.items())
    positions = result.state.allocation.strategy_positions
    assert positions is not None
    assert {s: positions[s][WIDGET.asset_id] for s in ASKS} == ASKS
    assert result.state.portfolio.positions[WIDGET.asset_id].quantity == sum(ASKS.values())


def test_an_ensemble_runs_as_its_members_started_one_by_one() -> None:
    by_hand = create_runtime()
    for member in _members():
        by_hand = start_strategy(
            by_hand, member.strategy_id, member.instance, config={}, subscriptions={"bars"}, at=1.0
        )
    ensemble = _run(start_ensemble(create_runtime(), _members(), at=1.0))
    assert digest_run(ensemble) == digest_run(_run(by_hand))
