"""A strategy's own position, as allocation measures it, through splits and exchanges (v4.3).

Composing scenario S-01 whole (M13) found that ``RebalancingStrategy`` kept its
book from its fills alone. A split, a stock dividend and an issuer's exchange
restate a held position without a fill: the run's measure -- allocation's
``strategy_positions`` -- moves with the account's position, and a book kept
from fills does not. Until v4.3 a 2-for-1 split of an asset the rebalancer held
left its book at half the shares the account held, and every later rebalance
sized its orders from it.

``context.holdings`` now carries the run's measure on every dispatch, and the
rebalancer reconciles its book to it at each slice. Held here:

* the view answers the run's measure, and says when there is none;
* the pipeline overlays it on every dispatch, whatever a factory supplies;
* through a split, the rebalancer's book is the account's, to the share;
* through a cash merger, each of two strategies holding the asset is told its
  own share closed, and the account is paid for every share;
* a run that restates nothing decides as it did: example 83's pinned record is
  held by ``test_rebalancing_end_to_end.py``.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from typing import Any

from alphalab.allocation.budget import CapitalBudget
from alphalab.backtesting import BacktestEngine, BacktestResult, RunSchedule
from alphalab.backtesting.schedule import ScheduledExchange, ScheduledSplit
from alphalab.portfolio.corporate_actions import HoldingExchange, Split
from alphalab.rebalancing import FixedCapital, RebalanceExecution, RebalancingStrategy
from alphalab.runtime.context_views import HoldingsView
from alphalab.strategy import BaseStrategy, NoHoldings, StrategyContext
from alphalab.strategy.runtime import create_runtime, register_strategy
from alphalab.strategy.supervisor import RuntimeSupervisor
from tests.integration import test_rebalancing_backtest as rebalancing
from tests.integration.harness import context_factory

D = Decimal
SPLIT_ASSET = rebalancing.ASSETS[0]
#: Day 200 of the run, an hour after the day's quote.
ACTION_AT = rebalancing.START + 200 * rebalancing.DAY + 3600.0


def test_the_view_answers_the_run_s_measure_and_says_when_there_is_none() -> None:
    view = HoldingsView({"B": D("-2"), "A": D("5"), "C": D("0")})
    assert view.available and view
    assert (view.quantity("A"), view.quantity("B"), view.quantity("Z")) == (D("5"), D("-2"), D(0))
    assert view.items() == (("A", D("5")), ("B", D("-2")))

    flat = HoldingsView({"A": D("0"), "B": D("0.00")})
    assert flat.available and not flat, "held at zero is a flat book, not an unknown one"
    assert bool(HoldingsView({"A": D("0"), "B": D("-1")})), "a short is held"

    for unknown in (HoldingsView(None), NoHoldings()):
        assert not unknown.available and not unknown
        assert unknown.quantity("A") == 0
        assert unknown.items() == ()
    assert StrategyContext.__dataclass_fields__["holdings"].default_factory is NoHoldings


class _Watching(RebalancingStrategy):
    """A rebalancer that keeps what each slice's context and its own book said."""

    seen: list[tuple[float, tuple[tuple[str, Decimal], ...], dict[str, Decimal]]]

    def on_slice(self, context: StrategyContext, event: Any) -> Any:
        if not hasattr(self, "seen"):
            self.seen = []
        intents = super().on_slice(context, event)
        self.seen.append((float(event.timestamp), context.holdings.items(), dict(self.holdings)))
        return intents


def _run(schedule: RunSchedule) -> tuple[BacktestResult, _Watching]:
    model = rebalancing.SampleMinimumVariance(lookback=40, cap=0.6)
    strategy = rebalancing._strategy(model, kind=_Watching)
    assert isinstance(strategy, _Watching)

    def fabricating(strategy_id: str) -> StrategyContext:
        # A factory that supplies holdings of its own: the pipeline's win.
        return replace(context_factory(strategy_id), holdings=HoldingsView({"FAKE": D("9")}))

    result = BacktestEngine.run(
        rebalancing._config(),
        rebalancing.DATASET,
        rebalancing._runtime(strategy),
        fabricating,
        schedule=schedule,
    )
    return result, strategy


def _account(result: BacktestResult) -> dict[str, Decimal]:
    positions = result.state.portfolio.positions
    return {asset: position.quantity for asset, position in positions.items() if position.quantity}


def test_the_pipeline_overlays_the_run_s_measure_on_every_dispatch() -> None:
    result, strategy = _run(RunSchedule.of())

    assert strategy.seen
    for _, measured, book in strategy.seen:
        assert dict(measured) == book, "the book is the measure it was reconciled to"
        assert "FAKE" not in dict(measured)
    assert dict(strategy.holdings) == _account(result)


def test_through_a_split_the_rebalancer_s_book_is_the_account_s() -> None:
    split = ScheduledSplit(Split(SPLIT_ASSET, D("2")), ACTION_AT)
    result, strategy = _run(RunSchedule.of(splits=[split]))

    before = [book for at, _, book in strategy.seen if at < ACTION_AT][-1]
    after = next(book for at, _, book in strategy.seen if at > ACTION_AT)
    assert after[SPLIT_ASSET] == 2 * before[SPLIT_ASSET], "restated at the first slice after"
    assert dict(strategy.holdings) == _account(result)
    rebalanced_after = [record for record in strategy.records if record.instant > ACTION_AT]
    assert len(rebalanced_after) >= 5, "it keeps rebalancing, from the restated book"


HOLDER = "HOLDER"


class _Holding(BaseStrategy):
    """Buys 1,500 of the asset at the run's first slice and keeps what each slice says it holds."""

    def __init__(self) -> None:
        self.seen: list[tuple[float, Decimal]] = []

    def on_slice(self, context: StrategyContext, event: Any) -> Any:
        from alphalab.common.order_terms import MARKET
        from alphalab.strategy.events import Intent, IntentKind

        at = float(event.timestamp)
        self.seen.append((at, context.holdings.quantity(SPLIT_ASSET)))
        if at != rebalancing.START:
            return []
        return [
            Intent(
                HOLDER,
                SPLIT_ASSET,
                D("1500"),
                timestamp=at,
                kind=IntentKind.TARGET_QUANTITY,
                terms=MARKET,
            )
        ]


def test_through_a_cash_merger_each_strategy_is_told_its_own_share_closed() -> None:
    model = rebalancing.SampleMinimumVariance(lookback=40, cap=0.6)
    rebalancer = rebalancing._strategy(
        model, FixedCapital(D("600000")), RebalanceExecution.SIMULTANEOUS, _Watching
    )
    assert isinstance(rebalancer, _Watching)
    holder = _Holding()
    config = rebalancing._config()
    config = replace(
        config,
        pipeline=replace(
            config.pipeline,
            budget=CapitalBudget(
                global_capital=config.pipeline.starting_cash,
                maximum_exposure=config.pipeline.starting_cash * D("10"),
                cash_buffer=D("0"),
                strategy_budgets={rebalancing.STRATEGY: D("600000"), HOLDER: D("400000")},
            ),
        ),
    )
    runtime = create_runtime()
    subscriptions = {
        rebalancing.STRATEGY: frozenset({"slices", "fills"}),
        HOLDER: frozenset({"slices"}),
    }
    instances: dict[str, BaseStrategy] = {rebalancing.STRATEGY: rebalancer, HOLDER: holder}
    for strategy_id, instance in instances.items():
        runtime = register_strategy(runtime, strategy_id, instance)
    running = {}
    for strategy_id in instances:
        entry, _ = RuntimeSupervisor.configure(runtime.strategies[strategy_id], {}, 1.0)
        entry, _ = RuntimeSupervisor.initialize(entry, 1.1)
        entry, _ = RuntimeSupervisor.subscribe(entry, subscriptions[strategy_id], 1.2)
        entry, _ = RuntimeSupervisor.start(entry, 1.3)
        running[strategy_id] = entry
    runtime = replace(runtime, strategies=running)
    merger = HoldingExchange(
        SPLIT_ASSET, cash_per_unit=D("40"), cash_currency="USD", reference="a cash merger"
    )

    result = BacktestEngine.run(
        config,
        rebalancing.DATASET,
        runtime,
        context_factory,
        schedule=RunSchedule.of(exchanges=[ScheduledExchange(merger, ACTION_AT)]),
    )

    held_before = [held for at, held in holder.seen if at < ACTION_AT][-1]
    rebalancer_before = [dict(m) for at, m, _ in rebalancer.seen if at < ACTION_AT][-1]
    assert held_before == D("1500")
    assert rebalancer_before.get(SPLIT_ASSET, D("0")) > 0, "both hold it at the merger"
    first_after = min(at for at, _ in holder.seen if at > ACTION_AT)
    assert dict(holder.seen)[first_after] == 0
    told = next(dict(m) for at, m, _ in rebalancer.seen if at == first_after)
    assert SPLIT_ASSET not in told, "the rebalancer's share closed with the holding"
    assert result.state.portfolio.ledger.transactions, "the merger was booked"


def test_the_rebalancers_book_holds_only_the_assets_it_trades() -> None:
    """The run's measure may hold an asset it does not trade -- shares an exchange delivered (HL05).

    Its book is of its own assets: what it values, sizes from and captures.
    """

    strategy = rebalancing._strategy(rebalancing.SampleMinimumVariance(lookback=40, cap=0.6))
    traded = rebalancing.ASSETS[0]
    measured = HoldingsView({traded: D("5"), "DELIVERED": D("7")})
    strategy._reconcile(replace(context_factory("S"), holdings=measured))

    assert dict(strategy.holdings) == {traded: D("5")}
    assert strategy.capture_state()["holdings"] == {traded: "5"}
