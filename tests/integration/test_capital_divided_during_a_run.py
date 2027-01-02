"""Capital moved between a run's strategies while it runs (v4.4, ADR-0096).

``CapitalBudget.allocator`` names one strategy of the run. It answers events with
``IntentKind.CAPITAL``: what a member has from then on. Held here:

* **What a member is sized against** is what the allocator last set, in the instant it is
  set, wherever either stands in the run's order, and a member reads the same amount it
  is sized against.
* **Every driver agrees**: the backtest, a replay stopped and finished from its file, and
  a paper session, each with the amounts in force where it was stopped.
* **Nothing a member holds moves**: over a ceiling set below what it committed it can
  only reduce.
* **Nobody else can**: an instruction by another strategy, or for one the budget states no
  amount for, is recorded as refused; a budget naming a strategy the run does not hold
  never starts.
* **A run nobody divides is written as it was**, and one somebody does is refused by a
  release that cannot read it.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any, ClassVar

import pytest

from alphalab.allocation import (
    AllocationEngine,
    AllocationRejected,
    AllocationValidationError,
    CapitalBudget,
    StrategyCapitalSet,
)
from alphalab.allocation.snapshot import ALLOCATION_SNAPSHOT_SCHEMA
from alphalab.analytics.risk_model import CovarianceMatrix
from alphalab.backtesting import BacktestEngine
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives
from alphalab.common.order_terms import MARKET, OrderTerms
from alphalab.lifecycle import digest_run
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.portfolio_optimizer import (
    ConstraintSet,
    ConstructionProblem,
    ExposureRange,
    MinimumVariance,
    SolverSettings,
    WeightBounds,
)
from alphalab.rebalancing import (
    AllocatedCapital,
    RebalanceExecution,
    RebalanceView,
    RebalancingStrategy,
    ThresholdTrigger,
)
from alphalab.runtime import RunConfig
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.run import RunState
from alphalab.runtime.snapshot import PIPELINE_SNAPSHOT_SCHEMA
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import CapitalRefused, Intent, IntentKind, SliceClosed
from alphalab.strategy.exceptions import InvalidIntentError
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.validation import validate_intent
from tests.integration.families import DAY, T0, bars, book, through_every_driver
from tests.integration.harness import context_factory, equity
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
FIRST, SECOND, DIVIDER = "FIRST", "SECOND", "DIVIDER"
ONE, TWO = equity("ONE"), equity("TWO")
ASSETS = {FIRST: ONE.asset_id, SECOND: TWO.asset_id}
START = {FIRST: D(400_000), SECOND: D(400_000)}


def capital(member: str, amount: Decimal, at: float, asker: str = DIVIDER) -> Intent:
    return Intent(asker, member, amount, timestamp=at, kind=IntentKind.CAPITAL)


class Weighs(BaseStrategy):
    """Holds half its capital in its asset, and keeps what its context said."""

    def __init__(self, sid: str) -> None:
        self._sid = sid
        self.read: list[Decimal] = []

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        self.read.append(context.capital.amount)
        assert context.capital.members == () and context.capital.of(FIRST) is None
        assert not context.capital.holdings(FIRST).available
        return (
            Intent(
                self._sid,
                ASSETS[self._sid],
                D("0.5"),
                timestamp=event.timestamp,
                kind=IntentKind.TARGET_WEIGHT,
            ),
        )

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return [str(amount) for amount in self.read]

    def restore_state(self, payload: Any, version: int) -> None:
        self.read = [D(amount) for amount in payload]


class Divides(BaseStrategy):
    """Sets each member's capital on the days ``plan`` states, and keeps what it saw of them."""

    def __init__(self, plan: Mapping[int, Mapping[str, Decimal]]) -> None:
        self._plan = plan
        self.saw: list[tuple[tuple[str, str], ...]] = []

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        held = context.capital
        self.saw.append(
            tuple(
                (str(held.of(member)), str(held.holdings(member).quantity(ASSETS[member])))
                for member in held.members
            )
        )
        day = round((event.timestamp - T0) / DAY)
        amounts = self._plan.get(day, {})
        return tuple(capital(member, amounts[member], event.timestamp) for member in amounts)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return [[list(pair) for pair in row] for row in self.saw]

    def restore_state(self, payload: Any, version: int) -> None:
        self.saw = [tuple((a, b) for a, b in row) for row in payload]


def workload(
    plan: Mapping[int, Mapping[str, Decimal]],
    *,
    order: Sequence[str] = (FIRST, SECOND, DIVIDER),
    days: int = 10,
    first: Callable[[], BaseStrategy] | None = None,
    divider: Callable[[Mapping[int, Mapping[str, Decimal]]], BaseStrategy] = Divides,
    subscriptions: Iterable[str] = ("bars", "slices"),
    **budget: Any,
) -> Inputs:
    """Two members, each half in an asset whose price stands still, and what divides them."""

    data = [*bars(ONE.asset_id, [100.0] * days), *bars(TWO.asset_id, [50.0] * days)]

    def make() -> dict[str, BaseStrategy]:
        made: dict[str, BaseStrategy] = {
            FIRST: Weighs(FIRST) if first is None else first(),
            SECOND: Weighs(SECOND),
            DIVIDER: divider(plan),
        }
        return {sid: made[sid] for sid in order}

    def stated(config: RunConfig) -> RunConfig:
        changed = replace(config.pipeline.budget, **budget)
        return replace(config, pipeline=replace(config.pipeline, budget=changed))

    return book(
        [ONE, TWO],
        data,
        make,
        capital={sid: amount for sid, amount in START.items() if sid in order},
        allocator=DIVIDER,
        subscriptions=subscriptions,
        configure=stated,
    )


def held(run: RunState, sid: str, asset: str, day: int) -> Decimal:
    """What the strategy held of ``asset`` once day ``day``'s bars were in, from its fills."""

    signed = D(0)
    for fill in run.pipeline.fills:
        if fill.asset_id == asset and fill.filled_at <= T0 + day * DAY:
            signed += fill.quantity if fill.side.name == "BUY" else -fill.quantity
    return signed


MOVES = {3: {FIRST: D(600_000), SECOND: D(200_000)}, 6: {FIRST: D(0), SECOND: D(800_000)}}


# --------------------------------------------------------------------------- #
# What a member is sized against
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("order", [(FIRST, SECOND, DIVIDER), (DIVIDER, SECOND, FIRST)])
def test_a_member_is_sized_against_what_the_allocator_last_set(order: Sequence[str]) -> None:
    run = through_every_driver(workload(MOVES, order=order))
    # Half its capital, decided at a day's close and filled at the next one's open: 2,000
    # of one and 4,000 of the other, then 3,000 and 2,000, then nothing and 8,000.
    for sid, asset, amounts in (
        (FIRST, ONE.asset_id, (2_000, 3_000, 0)),
        (SECOND, TWO.asset_id, (4_000, 2_000, 8_000)),
    ):
        found = [held(run, sid, asset, day) for day in range(1, 10)]
        assert found == [amounts[0]] * 3 + [amounts[1]] * 3 + [amounts[2]] * 3
    moved = [e for e in run.pipeline.allocation.events if isinstance(e, StrategyCapitalSet)]
    assert [(e.strategy_id, e.previous, e.capital, e.allocator) for e in moved] == [
        (FIRST, D(400_000), D(600_000), DIVIDER),
        (SECOND, D(400_000), D(200_000), DIVIDER),
        (FIRST, D(600_000), D(0), DIVIDER),
        (SECOND, D(200_000), D(800_000), DIVIDER),
    ]
    assert [round((e.timestamp - T0) / DAY) for e in moved] == [3, 3, 6, 6]
    assert run.pipeline.allocation.budget.strategy_budgets == {FIRST: D(0), SECOND: D(800_000)}
    assert run.pipeline.config.budget.strategy_budgets == START, "the configuration's stand"


@pytest.mark.parametrize("order", [(FIRST, SECOND, DIVIDER), (DIVIDER, FIRST, SECOND)])
def test_a_member_reads_the_amount_it_is_sized_against(order: Sequence[str]) -> None:
    run = BacktestEngine.run(*_started(workload(MOVES, order=order))).run
    strategies = run.pipeline.strategy.strategies
    first, divider = strategies[FIRST].instance, strategies[DIVIDER].instance
    assert isinstance(first, Weighs) and isinstance(divider, Divides)
    assert first.read == [D(400_000)] * 3 + [D(600_000)] * 3 + [D(0)] * 4
    # Before it sets day 3's amounts the allocator is told what stands, and who holds what.
    assert divider.saw[3] == (("400000", "2000.000000"), ("400000", "4000.000000"))
    assert divider.saw[4] == (("600000", "3000.000000"), ("200000", "2000.000000"))
    assert divider.saw[9] == (("0", "0.000000"), ("800000", "8000.000000"))


class ReadsBars(Weighs):
    """Keeps what its context said at each bar, and trades nothing."""

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self.read.append(context.capital.amount)
        return ()

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        return ()


class DividesAtBars(Divides):
    """Sets the plan's amounts at the first bar of each of its days."""

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if event.bar.asset_id != min(ASSETS.values()):
            return ()
        at = event.bar.timestamp
        amounts = self._plan.get(round((at - T0) / DAY), {})
        return tuple(capital(member, amounts[member], at) for member in amounts)

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        return ()


@pytest.mark.parametrize("order", [(FIRST, SECOND, DIVIDER), (DIVIDER, FIRST, SECOND)])
def test_the_allocator_is_asked_first_at_a_market_event_too(order: Sequence[str]) -> None:
    inputs = workload(MOVES, order=order, first=lambda: ReadsBars(FIRST), divider=DividesAtBars)
    run = BacktestEngine.run(*_started(inputs)).run
    first = run.pipeline.strategy.strategies[FIRST].instance
    assert isinstance(first, ReadsBars)
    # Two bars a day, the first of them the one the allocator answers.
    assert first.read == [D(400_000)] * 6 + [D(600_000)] * 6 + [D(0)] * 8
    moved = [e for e in run.pipeline.allocation.events if isinstance(e, StrategyCapitalSet)]
    assert len(moved) == 4, "each amount is set once"


def _started(inputs: Inputs) -> tuple[Any, ...]:
    return inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts


def test_a_run_stopped_between_two_moves_goes_on_with_the_amounts_in_force() -> None:
    inputs = workload(MOVES)
    whole = digest_run(inputs.uninterrupted()).result_id
    for after in range(2, len(inputs.dataset.records), 3):
        payload = deserialize(serialize(capture_replay(inputs.paused(after))))
        allocation = payload["run"]["pipeline"]["allocation"]
        # The day's slice closes when the next day's first bar arrives.
        day = (after - 1) // 2 - 1
        stand = {**START, **(MOVES[3] if day >= 3 else {}), **(MOVES[6] if day >= 6 else {})}
        assert allocation["budget"]["strategy_budgets"] == {
            sid: str(amount) for sid, amount in stand.items()
        }
        resumed = inputs.resumed(from_primitives(payload))
        assert digest_run(resumed).result_id == whole


# --------------------------------------------------------------------------- #
# A ceiling, lowered
# --------------------------------------------------------------------------- #


def test_a_member_over_a_lowered_ceiling_can_only_reduce() -> None:
    """Cut from 400,000 to 100,000 while it holds 200,000, and never made to sell."""

    class Holds(Weighs):
        """Buys once, asks for more after the cut, and then for less."""

        asks: ClassVar = {0: D("0.5"), 5: D(2_500), 7: D(1_500)}

        def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
            asked = self.asks.get(round((event.timestamp - T0) / DAY))
            if asked is None:
                return ()
            kind = IntentKind.TARGET_WEIGHT if asked < 1 else IntentKind.TARGET_QUANTITY
            return (Intent(FIRST, ONE.asset_id, asked, timestamp=event.timestamp, kind=kind),)

    run = through_every_driver(
        workload(
            {3: {FIRST: D(100_000)}},
            first=lambda: Holds(FIRST),
            enforce_strategy_budgets=True,
        )
    )
    assert [held(run, FIRST, ONE.asset_id, day) for day in range(1, 10)] == [2_000] * 7 + [
        1_500
    ] * 2
    (refused,) = [e for e in run.pipeline.allocation.events if isinstance(e, AllocationRejected)]
    assert "has committed 200000 of its 100000 ceiling" in refused.reason


# --------------------------------------------------------------------------- #
# Who may, and for whom
# --------------------------------------------------------------------------- #


class Takes(Weighs):
    """A member that asks for capital of its own."""

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> Iterable[Intent]:
        mine = capital(FIRST, D(900_000), event.timestamp, asker=FIRST)
        return (*super().on_slice(context, event), mine)


def test_no_other_strategy_divides_the_capital() -> None:
    taking = workload({}, first=lambda: Takes(FIRST))
    run = BacktestEngine.run(*_started(taking)).run
    refused = [e for e in run.pipeline.strategy.events if isinstance(e, CapitalRefused)]
    assert len(refused) == 10
    assert (refused[0].strategy_id, refused[0].member, refused[0].capital) == (
        FIRST,
        FIRST,
        D(900_000),
    )
    assert "FIRST may not divide this budget's capital: it is DIVIDER's" in refused[0].reason
    assert run.pipeline.allocation.budget.strategy_budgets == START
    # The refusal is recorded, and read back.
    text = serialize(capture_replay(taking.paused(8)))
    resumed = taking.resumed(from_primitives(deserialize(text)))
    assert digest_run(resumed).result_id == digest_run(taking.uninterrupted()).result_id


def test_an_allocator_is_refused_a_strategy_the_budget_states_no_amount_for() -> None:
    inputs = workload({2: {DIVIDER: D(1), FIRST: D(500_000)}})
    run = BacktestEngine.run(*_started(inputs)).run
    (refused,) = [e for e in run.pipeline.strategy.events if isinstance(e, CapitalRefused)]
    assert refused.member == DIVIDER
    assert "states no amount for 'DIVIDER'" in refused.reason
    # What stood beside it in the same answer was set.
    assert run.pipeline.allocation.budget.strategy_budgets[FIRST] == D(500_000)


@pytest.mark.parametrize(
    ("budget", "said"),
    [
        ({"allocator": "DIVIDR"}, r"no strategy named \['DIVIDR'\]"),
        ({"strategy_budgets": {FIRST: D(1), "SECND": D(1)}}, r"no strategy named \['SECND'\]"),
    ],
)
def test_a_budget_naming_a_strategy_the_run_does_not_hold_never_starts(
    budget: dict[str, Any], said: str
) -> None:
    with pytest.raises(RuntimeValidationError, match=said):
        BacktestEngine.run(*_started(workload({}, **budget)))


@pytest.mark.parametrize(
    ("budget", "said"),
    [
        ({"strategy_budgets": {}}, "states an amount for none"),
        ({"strategy_budgets": {FIRST: D(-1)}}, "finite, non-negative amount, got -1"),
        ({"strategy_budgets": {FIRST: D("NaN")}}, "finite, non-negative amount, got NaN"),
        ({"allocator": 7}, "names its allocator by strategy id, got 7"),
    ],
)
def test_a_budget_an_allocator_could_not_divide_is_refused(
    budget: dict[str, Any], said: str
) -> None:
    with pytest.raises(AllocationValidationError, match=said):
        workload({}, **budget)


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({"target": D(-1)}, "zero at least, got -1"),
        ({"strength": D("0.5")}, "strength must be 1"),
        ({"terms": OrderTerms.limit(D(1))}, "states no order terms"),
    ],
)
def test_an_instruction_that_is_not_an_amount_is_no_intent(
    changes: dict[str, Any], said: str
) -> None:
    validate_intent(capital(FIRST, D(0), 1.0))
    with pytest.raises(InvalidIntentError, match=said):
        validate_intent(replace(capital(FIRST, D(1), 1.0), **changes))


def test_the_engine_sets_an_amount_once_and_records_no_change_as_none() -> None:
    pipeline = workload({}).config.pipeline
    state = AllocationEngine.initialize(pipeline.budget)
    same = AllocationEngine.set_strategy_capital(state, FIRST, START[FIRST], 1.0, allocator=DIVIDER)
    assert same is state
    for amount in (D(-1), D("Infinity"), 5):
        with pytest.raises(AllocationValidationError, match="finite, non-negative Decimal"):
            AllocationEngine.set_strategy_capital(
                state,
                FIRST,
                amount,  # type: ignore[arg-type]
                1.0,
                allocator=DIVIDER,
            )
    undivided = AllocationEngine.initialize(replace(state.budget, allocator=""))
    with pytest.raises(AllocationValidationError, match="it names no allocator"):
        AllocationEngine.set_strategy_capital(undivided, FIRST, D(1), 1.0, allocator=DIVIDER)
    # Handed to allocation, which sizes orders, it is refused and nothing is ordered.
    after, orders = AllocationEngine.allocate(
        state,
        [capital(FIRST, D(1), 1.0)],
        {},
        pipeline.sizing_model,
        pipeline.allocation_constraints,
        1.0,
    )
    assert orders == () and after.budget is state.budget
    assert "is not an order" in str(after.events[-1])


# --------------------------------------------------------------------------- #
# How it is written
# --------------------------------------------------------------------------- #


def test_a_budget_nobody_divides_is_written_as_it_was() -> None:
    plain = CapitalBudget(D(1), D(2), strategy_budgets={FIRST: D(1)})
    assert "allocator" not in json.loads(serialize(plain))
    named = replace(plain, allocator=DIVIDER)
    assert json.loads(serialize(named)) == {
        **json.loads(serialize(plain)),
        "allocator": DIVIDER,
    }


def test_a_divided_run_is_written_at_the_versions_that_say_so() -> None:
    divided = workload(MOVES)
    payload = json.loads(serialize(capture_replay(divided.paused(10))))
    pipeline = payload["run"]["pipeline"]
    assert pipeline["schema_version"] == PIPELINE_SNAPSHOT_SCHEMA - 1
    assert pipeline["allocation"]["schema_version"] == ALLOCATION_SNAPSHOT_SCHEMA - 1
    for part, older in ((pipeline, 9), (pipeline["allocation"], 3)):
        was, part["schema_version"] = part["schema_version"], older
        with pytest.raises(StateDecodeError, match="declares schema version"):
            divided.restore(from_primitives(payload))
        part["schema_version"] = was
    divided.restore(from_primitives(payload))
    del pipeline["config"]["budget"]["allocator"]
    with pytest.raises(StateDecodeError, match="declares schema version 10"):
        divided.restore(from_primitives(payload))


def test_a_restored_run_is_held_to_its_members_too() -> None:
    inputs = workload(MOVES)
    payload = json.loads(serialize(capture_replay(inputs.paused(10))))
    payload["run"]["pipeline"]["config"]["budget"]["allocator"] = "SOMEBODY"
    with pytest.raises(RuntimeValidationError, match=r"no strategy named \['SOMEBODY'\]"):
        inputs.restore(from_primitives(payload))


# --------------------------------------------------------------------------- #
# A rebalancer whose capital the allocator sets
# --------------------------------------------------------------------------- #


class HalfInEach:
    """A certified problem whose answer is half in each of two assets: the least variance."""

    def problem(self, view: RebalanceView) -> ConstructionProblem:
        covariance = CovarianceMatrix.from_rows(
            view.assets,
            [[0.04, 0.0], [0.0, 0.04]],
            currency="USD",
            period="1Y",
            source="stated",
            observations=None,
        )
        constraints = ConstraintSet(ExposureRange.exactly(1.0), WeightBounds(0.0, 1.0))
        return ConstructionProblem(
            covariance, MinimumVariance(), constraints, SolverSettings(1e-9, 1e-9, 500)
        )


def rebalancer() -> RebalancingStrategy:
    return RebalancingStrategy(
        FIRST,
        assets=tuple(sorted(ASSETS.values())),
        model=HalfInEach(),
        triggers=(ThresholdTrigger(0.01),),
        capital=AllocatedCapital(),
        quantum=D(1),
        terms=MARKET,
        execution=RebalanceExecution.SIMULTANEOUS,
    )


def test_a_rebalancer_builds_its_book_on_what_it_is_given_and_closes_it_on_nothing() -> None:
    moves = {3: {FIRST: D(200_000)}, 6: {FIRST: D(0)}, 8: {FIRST: D(300_000)}}
    run = through_every_driver(
        workload(
            moves,
            order=(FIRST, DIVIDER),
            days=12,
            first=rebalancer,
            subscriptions=("bars", "slices", "fills"),
        )
    )
    # Half its capital in each, at 100 and at 50: bought at the open after each move.
    first = [held(run, FIRST, ONE.asset_id, day) for day in range(1, 12)]
    second = [held(run, FIRST, TWO.asset_id, day) for day in range(1, 12)]
    assert first == [2_000] * 3 + [1_000] * 3 + [0] * 2 + [1_500] * 3
    assert second == [2 * quantity for quantity in first]
    strategy = run.pipeline.strategy.strategies[FIRST].instance
    assert isinstance(strategy, RebalancingStrategy)
    # Closing constructs nothing, so it is no rebalance; being given capital again is one.
    assert [record.sequence for record in strategy.records] == [1, 2, 3]


def test_a_rebalancer_told_no_capital_does_not_trade() -> None:
    """Outside the pipeline a context states none, and none is not nothing."""

    rule = AllocatedCapital()
    supplied = context_factory(FIRST)
    assert not supplied.capital.available and supplied.capital.amount == 0
    assert supplied.capital.members == () and supplied.capital.of(FIRST) is None
    assert not supplied.capital.holdings(FIRST).available
    assert rule.amount(supplied, {}, {}) is None
    assert rule.rendering() == ["capital=allocated"]
