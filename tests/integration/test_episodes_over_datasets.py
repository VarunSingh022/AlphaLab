"""Episodes over a dataset, under the caller's run configuration (v4.3, ADR-0069, GAP-46, GAP-21).

These tests hold :class:`~alphalab.backtesting.episodes.EpisodeEnvironment` to the plan's
WS-16 items 12 and 18 and ADR-0069:

* **Undeclared limits are refused** (GAP-46): an episode runs under a
  ``RunConfig`` the caller built -- never the teaching environment's
  configuration, a bare pipeline configuration, or one without its limits.
* **An episode is reproduced by its seed**, its observations, rewards and fills
  alike, and different seeds draw different windows.
* **Rewards are the run's own accounting**: they sum to the change in the
  account's net asset value, which is the book's own valuation.
* **An episode and a backtest of its policy take the same decisions**: the same
  fills and the same net asset value, for target weights and discrete choices.
* **The declared limits bind**: an order past them is refused and counted.
"""

from __future__ import annotations

import itertools
import math
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from alphalab.backtesting import (
    EMPTY_SCHEDULE,
    BacktestEngine,
    BacktestResult,
    EpisodeError,
    ExecutionMode,
    MarketDataset,
    RunSchedule,
    ScheduledDistribution,
    ScheduledInterest,
)
from alphalab.backtesting.episodes import EpisodeEnvironment, EpisodeSpec
from alphalab.common.ids import IdStreamPosition, current_id_position, id_scope, new_id
from alphalab.conventions import DayCount
from alphalab.factor_library import FeatureDefinition, FeatureField, FeatureKind
from alphalab.lifecycle import digest_run
from alphalab.market.bar import Bar, TimeFrame
from alphalab.portfolio.financing import FinancingTier
from alphalab.portfolio.nav import NAVCalculator
from alphalab.portfolio.types import TransactionType
from alphalab.reinforcement_learning import (
    AgentAction,
    ContinuousActions,
    DiscreteActions,
    Observation,
    ObservationSpec,
    PolicyStrategy,
    RLInputError,
    Transition,
)
from alphalab.reinforcement_learning.environment import TradingEnvConfig
from alphalab.runtime.run import RunEngine
from alphalab.strategy.state import RuntimeState, StrategyState, StrategyStatus
from tests.integration.harness import (
    backtest_config,
    context_factory,
    equity,
    permissive_risk_limits,
)

ROOT = Path(__file__).resolve().parents[2]
AGENT = "agent"
AAA, BBB = equity("AAA").asset_id, equity("BBB").asset_id
DAY = 86_400.0
T0 = 1_577_836_800.0  # 2020-01-01
SESSIONS = 60
CONFIG = backtest_config(AGENT)
FEATURES = (FeatureDefinition("mom_3", FeatureKind.MOMENTUM, FeatureField.CLOSE, window=3),)
OBSERVATION = ObservationSpec(FEATURES, True, "UTC")
WEIGHTS = ContinuousActions(2, 0.0, 1.0, 1.0)
CHOICES = DiscreteActions(((0.0, 0.0), (0.6, 0.0), (0.0, 0.6), (0.3, 0.3)))
PERIOD = (T0, T0 + (SESSIONS - 1) * DAY)


def _bars(asset: str, drift: float, phase: float) -> list[Bar]:
    bars = []
    for index in range(SESSIONS):
        close = Decimal(
            str(round(100 * math.exp(drift * index + 0.03 * math.sin(index / 3 + phase)), 2))
        )
        bars.append(
            Bar(asset, T0 + index * DAY, close, close, close, close, Decimal("1000"), None, None,
                TimeFrame.D1)
        )  # fmt: skip
    return bars


DATASET = MarketDataset.of(
    "episodes",
    sorted(
        _bars(AAA, 0.002, 0.0) + _bars(BBB, -0.001, 1.0), key=lambda b: (b.timestamp, b.asset_id)
    ),
)


def _spec(**changes: Any) -> EpisodeSpec:
    fields: dict[str, Any] = {
        "dataset": DATASET,
        "config": CONFIG,
        "strategy_id": AGENT,
        "assets": (AAA, BBB),
        "observation": OBSERVATION,
        "actions": WEIGHTS,
        "period": PERIOD,
        "length": 20,
        "warm_up": 5,
    }
    fields.update(changes)
    return EpisodeSpec(**fields)


class _Leaning:
    """Leans toward the asset whose momentum is higher: a deterministic policy."""

    policy_kind = "tests:leaning"

    def __init__(self, space: ContinuousActions | DiscreteActions) -> None:
        self._space = space

    def hyperparameters(self) -> Mapping[str, Any]:
        return {}

    def act(self, observation: Observation) -> AgentAction:
        ahead = observation.values[0] > observation.values[1]
        if isinstance(self._space, DiscreteActions):
            return 1 if ahead else 2 if observation.values[1] > 0 else 3
        return (0.6, 0.3) if ahead else (0.2, 0.7)

    def capture(self) -> bytes:
        return b"leaning"

    @classmethod
    def restore(cls, artifact: bytes) -> _Leaning:
        return cls(WEIGHTS)


def _play(environment: EpisodeEnvironment, policy: _Leaning, seed: int) -> list[Transition]:
    observation = environment.reset(seed)
    transitions = []
    while True:
        transition = environment.step(policy.act(observation))
        transitions.append(transition)
        if transition.done:
            return transitions
        observation = transition.observation


def _fills(pipeline: Any) -> list[tuple[str, Decimal, Decimal, float]]:
    return [(f.asset_id, f.quantity, f.price, f.filled_at) for f in pipeline.fills]


@pytest.mark.parametrize(
    ("config", "said"),
    [
        (TradingEnvConfig(AAA, AGENT, Decimal("10"), Decimal("1000000"), "USD"), "GAP-46"),
        (CONFIG.pipeline, "GAP-46"),
        (
            replace(CONFIG, pipeline=replace(CONFIG.pipeline, risk_limits=None)),  # type: ignore[arg-type]
            "RiskLimits",
        ),
        (replace(CONFIG, mode=ExecutionMode.PAPER), "BACKTEST"),
    ],
    ids=["teaching-config", "pipeline-config", "no-limits", "paper"],
)
def test_an_episode_refuses_a_configuration_it_was_not_given_whole(
    config: object, said: str
) -> None:
    with pytest.raises(EpisodeError, match=said):
        _spec(config=config)


def test_an_episode_is_reproduced_by_its_seed() -> None:
    policy = _Leaning(WEIGHTS)
    first, second = EpisodeEnvironment(_spec()), EpisodeEnvironment(_spec())
    played, replayed = _play(first, policy, 23), _play(second, policy, 23)
    assert played == replayed
    assert first.first_instant == second.first_instant
    assert _fills(first.state.pipeline) == _fills(second.state.pipeline)
    starts = set()
    for seed in range(12):
        first.reset(seed)
        starts.add(first.first_instant)
    assert len(starts) > 1, "seeds draw different windows"


def _record_of(environment: EpisodeEnvironment, seed: int) -> str:
    _play(environment, _Leaning(WEIGHTS), seed)
    return digest_run(BacktestResult(environment.state)).result_id


def test_an_episodes_identifiers_come_from_its_configurations_seed() -> None:
    """As the module says, and as they did not until v4.4 (V44-F51)."""

    spec = _spec(config=replace(CONFIG, seed=7))
    environment = EpisodeEnvironment(spec)
    record = _record_of(environment, 23)
    position = environment.state.pipeline.id_position
    assert position.seed == 7 and position.draws > 500 and position.branches == ()

    # Played again, after another, and by another environment, it is the same record.
    _record_of(environment, 5)
    assert _record_of(environment, 23) == record
    assert _record_of(EpisodeEnvironment(spec), 23) == record
    # Whatever stream the caller has open, which it does not move.
    with id_scope(99):
        new_id()
        assert _record_of(EpisodeEnvironment(spec), 23) == record
        assert current_id_position() == IdStreamPosition(99, 1)


def test_an_unseeded_episode_draws_from_no_stream_around_it() -> None:
    spec = _spec(config=replace(CONFIG, seed=None))
    with id_scope(99):
        environment = EpisodeEnvironment(spec)
        first, second = _record_of(environment, 23), _record_of(environment, 23)
        assert first != second
        assert environment.state.pipeline.id_position == IdStreamPosition()
        assert current_id_position() == IdStreamPosition(99, 0)


def test_an_episodes_run_is_taken_up_where_it_stands() -> None:
    environment = EpisodeEnvironment(_spec(config=replace(CONFIG, seed=7)))
    environment.reset(3)
    environment.step((0.45, 0.45))
    state = environment.state
    with RunEngine.resume(state):
        assert current_id_position() == state.pipeline.id_position
    environment.step((0.1, 0.1))
    assert environment.state.pipeline.id_position.draws > state.pipeline.id_position.draws


def test_an_environments_name_owes_nothing_to_its_seed_or_the_stream_around_it() -> None:
    """The identifiers are not its configuration: v4.3.0 gave each of these the same name."""

    named = {
        EpisodeEnvironment(_spec(config=replace(CONFIG, seed=seed))).environment_id
        for seed in (7, 8, None)
    }
    with id_scope(99):
        named.add(EpisodeEnvironment(_spec(config=replace(CONFIG, seed=7))).environment_id)
    assert len(named) == 1


def test_rewards_are_the_change_in_the_accounts_net_asset_value() -> None:
    environment = EpisodeEnvironment(_spec())
    environment.reset(5)
    navs = [environment.state.pipeline.risk.current_nav]
    rewards = []
    policy = _Leaning(WEIGHTS)
    observation = environment.reset(5)
    while True:
        transition = environment.step(policy.act(observation))
        rewards.append(transition.reward)
        navs.append(environment.state.pipeline.risk.current_nav)
        if transition.done:
            break
        observation = transition.observation
    assert len(rewards) == 20
    assert rewards == [later - earlier for earlier, later in itertools.pairwise(navs)]
    assert sum(rewards, Decimal(0)) == navs[-1] - navs[0] != 0
    portfolio = environment.state.pipeline.portfolio
    assert navs[-1] == NAVCalculator.calculate(portfolio.cash, portfolio.positions, "USD")


#: A dividend a week on each equity, one at a decision's own instant and one between two,
#: and a week's interest on the cash: what the run is told between its records.
PAID = {TransactionType.DIVIDEND, TransactionType.INTEREST}
TOLD = RunSchedule.of(
    distributions=[
        *(
            ScheduledDistribution(AAA, Decimal("0.25"), "USD", T0 + n * DAY)
            for n in range(0, SESSIONS, 7)
        ),
        *(
            ScheduledDistribution(BBB, Decimal("0.40"), "USD", T0 + (n + 0.5) * DAY)
            for n in range(3, SESSIONS, 7)
        ),
    ],
    interest=[
        ScheduledInterest(
            "USD",
            date(2020, 1, 1),
            date(2020, 1, 8),
            T0 + (n + 0.25) * DAY,
            DayCount.ACT_360,
            (FinancingTier(None, Decimal("0.05")),),
            credit_rate=Decimal("0.03"),
            reference=str(n),
        )
        for n in range(1, SESSIONS, 7)
    ],
)


@pytest.mark.parametrize("schedule", [EMPTY_SCHEDULE, TOLD], ids=["told-nothing", "told"])
@pytest.mark.parametrize("space", [WEIGHTS, CHOICES], ids=["target-weights", "discrete"])
def test_an_episode_and_a_backtest_of_its_policy_take_the_same_decisions(
    space: ContinuousActions | DiscreteActions, schedule: RunSchedule
) -> None:
    environment = EpisodeEnvironment(_spec(actions=space, schedule=schedule))
    policy = _Leaning(space)
    _play(environment, policy, 31)
    episode = environment.state.pipeline
    first, last = environment.first_instant, episode.market.events[-1].timestamp
    window = tuple(record for record in DATASET.records if first <= record.timestamp <= last)
    instants = sorted({record.timestamp for record in window})
    strategy = PolicyStrategy(AGENT, policy, (AAA, BBB), OBSERVATION, space, instants[5])
    runtime = RuntimeState(
        strategies={
            AGENT: StrategyState(
                strategy_id=AGENT,
                status=StrategyStatus.RUNNING,
                instance=strategy,
                subscriptions=frozenset({"bars", "slices"}),
            )
        }
    )
    result = BacktestEngine.run(
        CONFIG, MarketDataset("window", window), runtime, context_factory, schedule=schedule
    )
    assert _fills(result.run.pipeline) == _fills(episode)
    assert len(_fills(episode)) > 10
    assert result.run.pipeline.risk.current_nav == episode.risk.current_nav
    paid = [entry for entry in episode.portfolio.ledger.transactions if entry.type in PAID]
    assert [(e.timestamp, e.quantity * e.price) for e in paid] == [
        (entry.timestamp, entry.quantity * entry.price)
        for entry in result.run.pipeline.portfolio.ledger.transactions
        if entry.type in PAID
    ]
    assert (len(paid) > 6) == bool(schedule)


def test_an_episodes_rewards_hold_what_its_book_was_paid() -> None:
    """The same actions on the same prices: the difference in reward is the payments."""

    told, bare = (EpisodeEnvironment(_spec(schedule=s)) for s in (TOLD, EMPTY_SCHEDULE))
    rewards: dict[bool, list[Decimal]] = {}
    for environment in (told, bare):
        environment.reset(31)
        steps = [environment.step((0.0, 0.0)) for _ in range(20)]
        rewards[environment is told] = [step.reward for step in steps]
    assert set(rewards[False]) == {Decimal(0)}, "nothing held, and nothing paid on it"
    decided = DAY * 5 + told.first_instant
    interest = [
        entry.quantity * entry.price
        for entry in told.state.pipeline.portfolio.ledger.transactions
        if entry.type is TransactionType.INTEREST and entry.timestamp > decided
    ]
    assert len(interest) == 3
    assert sum(rewards[True], Decimal(0)) == sum(interest, Decimal(0)) > 0


def test_what_is_dated_at_a_decision_is_in_the_account_it_is_made_on() -> None:
    """Interest posted at the instant of the third decision: its step's reward, and no other's."""

    environment = EpisodeEnvironment(_spec())
    environment.reset(31)
    third = environment.first_instant + (5 + 3) * DAY
    posted = ScheduledInterest(
        "USD",
        date(2020, 1, 1),
        date(2020, 1, 8),
        third,
        DayCount.ACT_360,
        (FinancingTier(None, Decimal("0.05")),),
        credit_rate=Decimal("0.03"),
    )
    told = EpisodeEnvironment(_spec(schedule=RunSchedule.of(interest=[posted])))
    told.reset(31)
    rewards = [told.step((0.0, 0.0)).reward for _ in range(6)]

    assert [reward > 0 for reward in rewards] == [False, False, True, False, False, False]


#: The name v4.3.0 gives ``_spec()``.
NAMED_BY_V4_3_0 = "4695ec3ae30492d3c7d573e2ce9de044c60bbb54026a1ea380159db1323e84ee"


def test_an_environment_told_something_is_another_and_one_told_nothing_is_what_it_was() -> None:
    bare = EpisodeEnvironment(_spec()).environment_id
    assert bare == NAMED_BY_V4_3_0
    assert EpisodeEnvironment(_spec(schedule=EMPTY_SCHEDULE)).environment_id == bare
    assert EpisodeEnvironment(_spec(schedule=TOLD)).environment_id != bare
    with pytest.raises(EpisodeError, match="schedule is a RunSchedule"):
        _spec(schedule=None)


def test_an_action_outside_its_space_is_refused_and_the_episode_goes_on() -> None:
    environment = EpisodeEnvironment(_spec())
    environment.reset(3)
    before = environment.state
    with pytest.raises(RLInputError, match="never clipped"):
        environment.step((1.5, 0.0))
    with pytest.raises(RLInputError, match="never scaled"):
        environment.step((0.7, 0.7))
    assert environment.state is before
    assert environment.step((0.45, 0.45)).info["fills"] == 2


def test_the_declared_limits_bind_an_agent_and_every_refusal_is_counted() -> None:
    tight = replace(
        CONFIG,
        pipeline=replace(
            CONFIG.pipeline, risk_limits=permissive_risk_limits(max_order_quantity=Decimal("10"))
        ),
    )
    environment = EpisodeEnvironment(_spec(config=tight))
    environment.reset(3)
    transition = environment.step((0.45, 0.45))
    assert (transition.info["fills"], transition.info["refused"]) == (0, 2)
    assert not environment.state.pipeline.portfolio.positions


def test_a_step_before_an_episode_or_after_its_end_is_refused() -> None:
    environment = EpisodeEnvironment(_spec(length=2))
    with pytest.raises(EpisodeError, match="reset"):
        environment.step((0.45, 0.45))
    environment.reset(1)
    assert not environment.step((0.45, 0.45)).done
    assert environment.step((0.0, 0.0)).done
    with pytest.raises(EpisodeError, match="done"):
        environment.step((0.45, 0.45))
    environment.reset(1)
    assert not environment.step((0.45, 0.45)).done


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({"length": 60}, "an episode takes 66"),
        ({"config": replace(CONFIG, start_timestamp=T0)}, "must precede"),
        ({"assets": (AAA, equity("ZZZ").asset_id)}, "No record"),
        ({"actions": ContinuousActions(3, 0.0, 1.0, 1.0)}, "weighs every traded asset"),
        ({"length": 0}, "at least 1"),
        ({"period": (T0 + DAY, T0)}, "after its last"),
    ],
    ids=["too-short", "funded-late", "absent-asset", "width", "no-decision", "backwards"],
)
def test_what_cannot_hold_an_episode_is_refused(changes: dict[str, Any], said: str) -> None:
    with pytest.raises(EpisodeError, match=said):
        EpisodeEnvironment(_spec(**changes))


def test_a_warm_up_too_short_to_fill_the_features_is_refused_at_reset() -> None:
    environment = EpisodeEnvironment(_spec(warm_up=1))
    with pytest.raises(RLInputError, match="longer warm-up"):
        environment.reset(0)
    with pytest.raises(EpisodeError, match="integer"):
        environment.reset(True)


def test_an_environment_is_named_by_its_data_its_configuration_and_its_choices() -> None:
    named = EpisodeEnvironment(_spec()).environment_id
    assert named == EpisodeEnvironment(_spec()).environment_id
    others = [
        _spec(
            config=replace(
                CONFIG,
                pipeline=replace(
                    CONFIG.pipeline, risk_limits=permissive_risk_limits(Decimal("99"))
                ),
            )
        ),
        _spec(actions=ContinuousActions(2, 0.0, 1.0, 0.9)),
        _spec(actions=CHOICES),
        _spec(observation=ObservationSpec(FEATURES, False, "UTC")),
        _spec(length=19),
        _spec(warm_up=6),
        _spec(period=(T0 + DAY, PERIOD[1])),
        _spec(assets=(BBB, AAA)),
    ]
    names = {EpisodeEnvironment(spec).environment_id for spec in others}
    assert named not in names and len(names) == len(others)


def test_an_environment_is_named_by_its_datas_content_not_its_name() -> None:
    """Two datasets under one name are two environments."""

    bars = [record.payload for record in DATASET.records]
    last = bars[-1]
    assert isinstance(last, Bar)
    moved = last.close + Decimal("0.01")
    bars[-1] = replace(last, open=moved, high=moved, low=moved, close=moved)
    renamed = MarketDataset.of(DATASET.dataset_id, bars)
    assert renamed.dataset_id == DATASET.dataset_id
    assert (
        EpisodeEnvironment(_spec(dataset=renamed)).environment_id
        != EpisodeEnvironment(_spec()).environment_id
    )


def test_an_environment_draws_its_episodes_from_its_period_alone() -> None:
    """The period's instants, and never one past its end."""

    period = (T0 + 10 * DAY, T0 + 45 * DAY)
    environment = EpisodeEnvironment(_spec(period=period))
    inside = sorted({r.timestamp for r in DATASET.records if period[0] <= r.timestamp <= period[1]})
    span = 5 + 20 + 1
    assert environment.episodes == len(inside) - span + 1
    firsts = set()
    for seed in range(40):
        environment.reset(seed)
        firsts.add(environment.first_instant)
    assert firsts <= set(inside[: len(inside) - span + 1])


def test_a_steps_fills_are_its_own_and_sum_to_the_episodes() -> None:
    """Each step counts the fills it made, not the run's since it began."""

    environment = EpisodeEnvironment(_spec())
    transitions = _play(environment, _Leaning(WEIGHTS), 9)
    counts = [transition.info["fills"] for transition in transitions]
    fills = environment.state.pipeline.fills
    assert sum(counts) == len(fills) + fills.dropped
    assert sum(1 for count in counts if count) >= 2, "fills on more than one step"


def test_a_step_that_leaves_the_account_insolvent_ends_the_episode() -> None:
    prices = [Decimal(p) for p in ("100",) * 9 + ("150", "250", "400", "400")]
    bars = [
        Bar(AAA, T0 + i * DAY, p, p, p, p, Decimal("1000"), None, None, TimeFrame.D1)
        for i, p in enumerate(prices)
    ]
    spec = _spec(
        dataset=MarketDataset.of("crash", bars),
        assets=(AAA,),
        observation=ObservationSpec(
            (FeatureDefinition("mom_2", FeatureKind.MOMENTUM, FeatureField.CLOSE, window=2),),
            False,
            "UTC",
        ),
        actions=ContinuousActions(1, -1.0, 1.0, 1.0),
        period=(T0, T0 + 12 * DAY),
        length=9,
        warm_up=3,
    )
    environment = EpisodeEnvironment(spec)
    environment.reset(0)
    transitions: list[Transition] = []
    while not transitions or not transitions[-1].done:
        transitions.append(environment.step((-1.0,)))
    last = transitions[-1]
    assert last.info["insolvent"] is True and len(transitions) < 9
    assert environment.state.pipeline.risk.current_nav <= 0
    assert last.observation == transitions[-2].observation


def test_an_episode_starts_where_it_is_said_to() -> None:
    """An order that has until the close is learned from each day's open, and from nowhere else
    (V45-F78). Until v4.5 an episode began at any instant there was room for."""

    starts = (T0 + 5 * DAY, T0 + 20 * DAY, T0 + 39 * DAY)
    environment = EpisodeEnvironment(_spec(starts=starts))
    assert environment.episodes == 3
    first = {environment.reset(seed).timestamp for seed in range(40)}
    assert first == set(starts)
    assert environment.first_instant + 5 * DAY in starts
    anywhere = EpisodeEnvironment(_spec())
    assert anywhere.episodes == SESSIONS - 25 and "starts" not in anywhere.spec.key("")
    assert environment.environment_id != anywhere.environment_id
    # One that could begin anywhere else is the same episode where it begins at the same place.
    seed = next(n for n in range(200) if anywhere.reset(n).timestamp == starts[1])
    same = next(n for n in range(40) if environment.reset(n).timestamp == starts[1])
    policy = _Leaning(WEIGHTS)
    assert _play(environment, policy, same) == _play(anywhere, policy, seed)


@pytest.mark.parametrize(
    ("starts", "said"),
    [
        ((), "are instants"),
        ((T0 + 20 * DAY, T0 + 5 * DAY), "in order"),
        ((T0 + 20 * DAY, T0 + 20 * DAY), "in order"),
        ((T0 + 20 * DAY + 1.0,), "no record"),
        ((T0 + 4 * DAY,), "takes 5 instants before it"),
        ((T0 + 40 * DAY,), "takes 5 instants before it"),
    ],
)
def test_a_start_with_no_episode_after_it_is_refused(starts: tuple[float, ...], said: str) -> None:
    with pytest.raises(EpisodeError, match=said):
        EpisodeEnvironment(_spec(starts=starts))


def test_a_backtest_does_not_import_the_episode_driver_until_it_is_used() -> None:
    """Every trial worker imports ``alphalab.backtesting`` at its start (ADR-0069).

    The driver reads the reinforcement-learning package, which pulls in deep
    learning and the model registry; a backtest needs none of it, and a worker's
    start is the executor's overhead.
    """

    probe = (
        "import sys, alphalab.backtesting as b, alphalab.lifecycle.experiments\n"
        "rl = 'alphalab.reinforcement_learning'\n"
        "before = sorted(m for m in sys.modules if m.startswith(rl))\n"
        "b.EpisodeEnvironment\n"
        "print(before, 'alphalab.backtesting.episodes' in sys.modules)\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, text=True, check=True, cwd=ROOT
    )
    assert done.stdout.strip() == "[] True"
