"""An intent names the strategy that makes it, or its strategy is stopped (V45-F85, ADR-0135).

Whose an intent is decides whose capital it is sized by, which ceiling holds it, whose orders it may
cancel and who may divide the account's capital. Nothing compared it with who made it. A strategy
held to a thousand traded fifty thousand by naming one that did not exist, gave itself capital by
naming the one that divides it, and cancelled another's order by naming the other. Found by
experiment S45-33, whose strategy had misspelt its own name and was told of none of its fills.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation.engine import AllocationEngine
from alphalab.backtesting import BacktestEngine
from alphalab.common.order_terms import OrderTerms
from alphalab.core.enums import AssetType
from alphalab.instrument.record import InstrumentRecord
from alphalab.market.quote import Quote
from alphalab.runtime.run import RunConfig, RunEngine, RunState
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import book
from tests.integration.harness import context_factory

D = Decimal
ONE = InstrumentRecord("ONE", AssetType.EQUITY, "XSYN", "USD")
BID = Intent("OTHER", ONE.asset_id, D(5), terms=OrderTerms.limit(D(90)))


class _Asks(BaseStrategy):
    def __init__(self, asks: Mapping[int, Intent], last: tuple[Intent, ...] = ()) -> None:
        self.asks, self.last, self.seen = asks, last, 0

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        self.seen += 1
        asked = self.asks.get(self.seen)
        return () if asked is None else (replace(asked, timestamp=event.quote.timestamp),)

    def on_shutdown(self, context: Any) -> Iterable[Intent]:
        return self.last


def _run(mine: _Asks, other: _Asks | None = None) -> RunState:
    def configured(config: RunConfig) -> RunConfig:
        budget = replace(config.pipeline.budget, enforce_strategy_budgets=True)
        return replace(config, pipeline=replace(config.pipeline, budget=budget))

    quotes = [
        Quote(ONE.asset_id, 100.0 * n, D(100), D(100), D(10**6), D(10**6), "XSYN", "USD")
        for n in range(1, 6)
    ]
    inputs = book(
        [ONE], quotes, lambda: {"OTHER": other or _Asks({}), "ME": mine},
        capital={"ME": D(1000), "OTHER": D(1000)}, allocator="OTHER",
        subscriptions=("quotes",), configure=configured,
    )  # fmt: skip
    return BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts,
        schedule=inputs.schedule,
    ).run  # fmt: skip


@pytest.mark.parametrize(
    "asked",
    [
        Intent("NOBODY", ONE.asset_id, D(500)),
        Intent("OTHER", ONE.asset_id, D(5)),
        Intent("OTHER", "ME", D(900_000), kind=IntentKind.CAPITAL),
        Intent("OTHER", ONE.asset_id, D(0), kind=IntentKind.CANCEL),
        Intent("OTHER", "loud", D(1), kind=IntentKind.PUBLISH),
    ],
    ids=["nobody", "anothers trade", "anothers capital", "anothers order", "anothers word"],
)
def test_one_that_asks_in_anothers_name_is_stopped(asked: Intent) -> None:
    run = _run(_Asks({2: asked}), _Asks({1: BID}))
    (failure,) = run.strategy_failures
    assert failure.strategy_id == "ME"
    assert f"ME asked for something as {asked.strategy_id!r}" in failure.error
    assert run.pipeline.allocation.budget.strategy_budgets == {"ME": 1000, "OTHER": 1000}
    assert AllocationEngine.shares_of(run.pipeline.allocation, ONE.asset_id) == ()
    assert len(run.working_orders) == 1, "the other's bid is where it was"


def test_what_it_asks_as_it_stops_is_its_own_too() -> None:
    run = _run(_Asks({}, last=(Intent("OTHER", ONE.asset_id, D(1)),)))
    stopped = RunEngine.stop(run, context_factory, 600.0)
    assert [each.strategy_id for each in stopped.strategy_failures] == ["ME"]


def test_one_that_asks_in_its_own_is_held_to_its_ceiling() -> None:
    run = _run(_Asks({2: Intent("ME", ONE.asset_id, D(5)), 3: Intent("ME", ONE.asset_id, D(500))}))
    assert run.strategy_failures == ()
    assert dict(AllocationEngine.shares_of(run.pipeline.allocation, ONE.asset_id)) == {"ME": 5}
