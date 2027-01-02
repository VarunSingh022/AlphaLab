"""Episodes over a dataset: an agent trained on runs the data could have been (v4.3, ADR-0069).

:class:`EpisodeEnvironment` is a Tier-3 driver (ADR-0030): it decides which
record comes next -- a window of the dataset's own records, in order -- and
threads a :class:`~alphalab.runtime.run.RunState` through
:meth:`~alphalab.runtime.run.RunEngine.advance`, the canonical step every driver
takes. Nothing about the run is the environment's: the caller's
:class:`~alphalab.runtime.run.RunConfig` states the limits, the costs, the
simulator and the fill policy, and the run's own pipeline fills and accounts.

::

    spec = EpisodeSpec(
        dataset,
        config,
        "agent",
        ("AAA", "BBB"),
        observation,
        ContinuousActions(2, 0.0, 1.0, 1.0),
        period,
        length=60,
        warm_up=20,
    )
    environment = EpisodeEnvironment(spec)
    observation = environment.reset(seed=7)
    while True:
        transition = environment.step(policy.act(observation))
        if transition.done:
            break
        observation = transition.observation

An episode
----------
``reset(seed)`` draws the episode's first instant among the period's instants
that leave room for it, with ``random.Random(seed)``; runs ``warm_up`` instants
and the first decision instant, the agent asking for nothing; and returns the
observation at that instant's slice (EXE-004) -- the instant complete, every
price of it read.

``step(action)`` closes that slice with the action: the agent's strategy asks
for the action's target weights, which rest until each asset's next record.
It then advances the next instant's records, where the run's own fill policy
fills them, and returns the reward and the observation at the next slice. The
slice is closed with the next record's timestamp, as a backtest closes it, so
nothing is read ahead. An episode makes ``length`` decisions.

The reward is the account's net asset value now, less at the last decision, in
its base currency: an episode's rewards sum to the run's P&L over it, costs
included. A step that leaves the net asset value not positive ends the episode,
its observation the last the account could be observed at.

What a run is told between its records -- dividends, financing, fees, rates, a
split -- the episode is told too, when ``schedule`` states it (v4.4, ADR-0095), each
in the place a backtest gives it: what is dated at a decision's instant is in the
account the agent observes, and what falls due before the next is in its reward. An
agent trained without a book's dividends and borrow fees has learnt another book's
rewards.

What it is not
--------------
The environment draws no identifiers of its own (AC-05): the run's come from its
configuration's seed, each episode's from the start of that seed's stream, so an
episode begun again is the same record and one configured without a seed draws
from no stream around it -- as every driver's run does (ADR-0094). Until v4.4 they
came from whatever stream the caller had open, or from none (V44-F51). It never
adjusts the caller's configuration: its
``start_timestamp`` must precede the period, since every episode is funded there.
It refuses anything that is not a declared ``RunConfig`` (GAP-46): no limit is
invented here, as ``reinforcement_learning``'s teaching environment invents them.
"""

from __future__ import annotations

import hashlib
import math
import random
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final

from alphalab.backtesting.dataset import MarketDataset, MarketRecord
from alphalab.backtesting.exceptions import EpisodeError
from alphalab.backtesting.replay_snapshot import dataset_digest
from alphalab.backtesting.schedule import (
    EMPTY_SCHEDULE,
    RunSchedule,
    ScheduleCursor,
    require_one_clock,
)
from alphalab.common.append_log import _since
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.ids import id_scope, id_source, use_id_source
from alphalab.common.instant import kept_instant
from alphalab.persistence.serializer import serialize
from alphalab.reinforcement_learning.observing import ObservationBuilder, ObservationSpec
from alphalab.reinforcement_learning.protocol import (
    AgentAction,
    ContinuousActions,
    DiscreteActions,
    Observation,
    Transition,
    weight_intents,
)
from alphalab.risk.limits import RiskLimits
from alphalab.runtime.execution_pipeline import ContextFactory
from alphalab.runtime.run import ExecutionMode, RunConfig, RunEngine, RunState, _nothing_to_close
from alphalab.runtime.run_snapshot import _recorded_configuration
from alphalab.runtime.run_snapshot import capture as capture_run
from alphalab.strategy.context import (
    DiscardingLogger,
    FixedClock,
    NoMarket,
    NoOrders,
    NoPortfolio,
    NoRiskView,
    StrategyContext,
)
from alphalab.strategy.events import Intent, SliceClosed
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.state import RuntimeState, StrategyState, StrategyStatus

__all__ = ["ENVIRONMENT_SCHEME", "EpisodeEnvironment", "EpisodeSpec"]

#: The scheme an environment's identity is a digest under.
ENVIRONMENT_SCHEME: Final = "alphalab-environment-v1"


def _instant(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise EpisodeError(f"{where} is an instant, got {value!r}.")
    number = kept_instant(value)
    if not math.isfinite(number):
        raise EpisodeError(f"{where} is finite, got {number!r}.")
    return number


def _count(value: object, where: str, least: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < least:
        raise EpisodeError(f"{where} is an integer of at least {least}, got {value!r}.")
    return value


@dataclass(frozen=True, slots=True)
class EpisodeSpec:
    """Every choice an episode turns on, each declared.

    Attributes:
        dataset: The records episodes are drawn from.
        config: The run's configuration: its pipeline's limits, costs and
            simulator, its fill policy, its seed. The caller's, used as given.
        strategy_id: The agent's strategy in the run.
        assets: The assets the agent trades, in the order its actions and
            observations name them.
        observation: The features of each asset the agent observes, and
            whether its weights follow.
        actions: The space the agent's actions are declared in, one weight per
            asset.
        period: The first and last instant an episode may run in.
        length: Decisions an episode makes.
        warm_up: Instants run before the first decision, the agent asking for
            nothing: what fills the observed features' windows.
        schedule: What the run is told between its records (v4.4, ADR-0095), as
            :meth:`BacktestEngine.run
            <alphalab.backtesting.engine.BacktestEngine.run>` takes it; empty by
            default, as every environment's was.
        starts: The instants a first decision may be made at, in order (v4.5, V45-F78): each
            day's open, for an order that has until the close. Each is an instant of the
            dataset with the warm-up before it and the episode after it within the period.
            ``None``, the default, is any instant that is.
    """

    dataset: MarketDataset
    config: RunConfig
    strategy_id: str
    assets: tuple[str, ...]
    observation: ObservationSpec
    actions: DiscreteActions | ContinuousActions
    period: tuple[float, float]
    length: int
    warm_up: int
    schedule: RunSchedule = EMPTY_SCHEDULE
    starts: tuple[float, ...] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.dataset, MarketDataset):
            raise EpisodeError(f"An episode is drawn from a MarketDataset, got {self.dataset!r}.")
        if not isinstance(self.config, RunConfig):
            raise EpisodeError(
                "An episode runs under a declared RunConfig -- its pipeline's limits, costs "
                "and simulator, and its fill policy -- never one built for it (GAP-46); got "
                f"{type(self.config).__name__}."
            )
        if not isinstance(self.config.pipeline.risk_limits, RiskLimits):
            raise EpisodeError(
                "An episode's configuration declares its RiskLimits; none is invented for it "
                f"(GAP-46). Got {self.config.pipeline.risk_limits!r}."
            )
        if self.config.mode is not ExecutionMode.BACKTEST:
            raise EpisodeError(
                f"An episode is a backtest: its configuration's mode is BACKTEST, got "
                f"{self.config.mode!r}."
            )
        if not isinstance(self.strategy_id, str) or not self.strategy_id:
            raise EpisodeError(f"EpisodeSpec.strategy_id is text, got {self.strategy_id!r}.")
        assets = self.assets
        if (
            not isinstance(assets, tuple)
            or not assets
            or not all(isinstance(asset, str) and asset for asset in assets)
            or len(set(assets)) != len(assets)
        ):
            raise EpisodeError(
                f"EpisodeSpec.assets is a tuple of unique asset ids, got {assets!r}."
            )
        traded = {record.asset_id for record in self.dataset.records}
        absent = [asset for asset in assets if asset not in traded]
        if absent:
            raise EpisodeError(f"No record of the dataset is about {absent!r}.")
        if not isinstance(self.observation, ObservationSpec):
            raise EpisodeError(
                f"EpisodeSpec.observation is an ObservationSpec, got {self.observation!r}."
            )
        if not isinstance(self.actions, DiscreteActions | ContinuousActions):
            raise EpisodeError(f"EpisodeSpec.actions is an action space, got {self.actions!r}.")
        if self.actions.width != len(assets):
            raise EpisodeError(
                f"An action weighs every traded asset: {len(assets)} assets, actions weighing "
                f"{self.actions.width}."
            )
        period = self.period
        if not isinstance(period, tuple) or len(period) != 2:
            raise EpisodeError(f"EpisodeSpec.period is (first, last), got {period!r}.")
        first = _instant(period[0], "The period's first instant")
        last = _instant(period[1], "The period's last instant")
        if first > last:
            raise EpisodeError(f"The period's first instant {first!r} is after its last {last!r}.")
        _count(self.length, "EpisodeSpec.length", 1)
        _count(self.warm_up, "EpisodeSpec.warm_up", 0)
        if not isinstance(self.schedule, RunSchedule):
            raise EpisodeError(f"EpisodeSpec.schedule is a RunSchedule, got {self.schedule!r}.")
        require_one_clock(self.schedule, (record.timestamp for record in self.dataset.records))
        if self.starts is None:
            return
        if not isinstance(self.starts, tuple) or not self.starts:
            raise EpisodeError(f"EpisodeSpec.starts are instants, or None, got {self.starts!r}.")
        begun = [_instant(each, "An episode's first decision") for each in self.starts]
        if begun != sorted(set(begun)):
            raise EpisodeError("EpisodeSpec.starts are in order, each once.")

    def key(self, configuration_id: str) -> dict[str, Any]:
        """The canonical description an environment's identity covers."""

        actions: dict[str, Any]
        if isinstance(self.actions, DiscreteActions):
            actions = {"discrete": [list(choice) for choice in self.actions.choices]}
        else:
            actions = {
                "target_weights": {
                    "lower": self.actions.lower,
                    "upper": self.actions.upper,
                    "gross": self.actions.gross,
                }
            }
        return {
            "actions": actions,
            "assets": list(self.assets),
            "configuration_id": configuration_id,
            "dataset": {
                "dataset_id": self.dataset.dataset_id,
                "digest": dataset_digest(self.dataset),
            },
            "length": self.length,
            "observation": self.observation.key(),
            "period": [kept_instant(self.period[0]), kept_instant(self.period[1])],
            # Named only when there is one, so every other environment keeps its name.
            **({"schedule": self.schedule.digest} if self.schedule else {}),
            **({} if self.starts is None else {"starts": list(map(kept_instant, self.starts))}),
            "scheme": ENVIRONMENT_SCHEME,
            "strategy_id": self.strategy_id,
            "warm_up": self.warm_up,
        }


@dataclass(frozen=True, slots=True)
class _Decision:
    """The weights a step asks the agent's strategy for, carried by its context."""

    weights: tuple[float, ...]


class _EpisodeAgent(BaseStrategy):
    """The agent's seat in the run: at a slice, it asks for the weights its step was given."""

    def __init__(self, strategy_id: str, assets: tuple[str, ...]) -> None:
        self._strategy_id = strategy_id
        self._assets = assets

    def on_slice(self, context: StrategyContext, event: SliceClosed) -> tuple[Intent, ...]:
        decision = context.config
        if not isinstance(decision, _Decision):
            return ()
        return weight_intents(self._strategy_id, self._assets, decision.weights, event.timestamp)


def _contexts(decision: _Decision | None, instant: float) -> ContextFactory:
    """The contexts the agent's strategy reads: the decision, and nothing of the market.

    The agent observes through the environment, not through its context: the
    strategy only carries its step's decision into the run.
    """

    clock = FixedClock(instant)
    logger = DiscardingLogger()

    def factory(strategy_id: str) -> StrategyContext:
        return StrategyContext(
            portfolio=NoPortfolio(),
            market=NoMarket(),
            clock=clock,
            logger=logger,
            risk_view=NoRiskView(),
            config=decision,
            orders=NoOrders(),
        )

    return factory


def _slices(
    dataset: MarketDataset, first: float, last: float
) -> tuple[tuple[float, tuple[MarketRecord, ...]], ...]:
    """The dataset's instants within ``[first, last]``, each with its records in order."""

    grouped: list[tuple[float, list[MarketRecord]]] = []
    for record in dataset.records:
        instant = kept_instant(record.timestamp)
        if instant < first or instant > last:
            continue
        if grouped and grouped[-1][0] == instant:
            grouped[-1][1].append(record)
        else:
            grouped.append((instant, [record]))
    return tuple((instant, tuple(records)) for instant, records in grouped)


def _begins(
    spec: EpisodeSpec, slices: tuple[tuple[float, tuple[MarketRecord, ...]], ...], span: int
) -> tuple[int, ...]:
    """The place of each stated episode's first instant: its warm-up's, before its decision.

    Raises:
        EpisodeError: If one is no instant of the period, or the period has not the instants
            before it or after it that an episode takes.
    """

    assert spec.starts is not None  # its caller asked
    places = {instant: place for place, (instant, _) in enumerate(slices)}
    begins = []
    for start in map(kept_instant, spec.starts):
        place = places.get(start)
        if place is None:
            raise EpisodeError(f"An episode starts at {start!r}, when the period has no record.")
        first = place - spec.warm_up
        if first < 0 or first + span > len(slices):
            raise EpisodeError(
                f"An episode that starts at {start!r} takes {spec.warm_up} instants before it and "
                f"{spec.length} after, and the period has {place} and {len(slices) - place - 1}."
            )
        begins.append(first)
    return tuple(begins)


class _Episode:
    """The episode under way: its window, the run and its identifiers, the builder, its place."""

    __slots__ = (
        "builder",
        "done",
        "identifiers",
        "index",
        "inputs",
        "nav",
        "observation",
        "seed",
        "state",
        "window",
    )

    def __init__(
        self,
        seed: int,
        window: tuple[tuple[float, tuple[MarketRecord, ...]], ...],
        index: int,
        state: RunState,
        builder: ObservationBuilder,
        nav: Decimal,
        observation: Observation,
        identifiers: Callable[[], str] | None,
        inputs: ScheduleCursor,
    ) -> None:
        self.identifiers = identifiers
        self.inputs = inputs
        self.seed = seed
        self.window = window
        self.index = index
        self.state = state
        self.builder = builder
        self.nav = nav
        self.observation = observation
        self.done = False


class EpisodeEnvironment:
    """Episodes over a dataset under the caller's run configuration (see the module docstring).

    Raises:
        EpisodeError: If ``spec`` is not an :class:`EpisodeSpec`, its period
            holds too few instants for one episode, or the configuration is
            funded at or after the period's first instant.
    """

    __slots__ = ("_begins", "_environment_id", "_episode", "_slices", "_spec")

    def __init__(self, spec: EpisodeSpec) -> None:
        if not isinstance(spec, EpisodeSpec):
            raise EpisodeError(f"An EpisodeEnvironment is built from an EpisodeSpec, got {spec!r}.")
        slices = _slices(spec.dataset, *map(kept_instant, spec.period))
        span = spec.warm_up + spec.length + 1
        if len(slices) < span:
            raise EpisodeError(
                f"The period holds {len(slices)} instants; an episode takes {span}: "
                f"{spec.warm_up} of warm-up, {spec.length} decisions and the instant after "
                "the last."
            )
        if spec.config.start_timestamp >= slices[0][0]:
            raise EpisodeError(
                f"Every episode is funded at the configuration's start, "
                f"{spec.config.start_timestamp!r}, which must precede the period's first "
                f"instant {slices[0][0]!r}; the configuration is used as given."
            )
        self._spec = spec
        self._slices = slices
        #: The first instant of each episode, by its place among the period's.
        self._begins = (
            range(len(slices) - span + 1) if spec.starts is None else _begins(spec, slices, span)
        )
        with id_scope(spec.config.seed):
            recorded = _recorded_configuration(capture_run(self._initialized()))
        configuration_id = hashlib.sha256(serialize(recorded).encode("utf-8")).hexdigest()
        text = serialize(spec.key(configuration_id))
        self._environment_id = hashlib.sha256(text.encode("utf-8")).hexdigest()
        self._episode: _Episode | None = None

    @property
    def spec(self) -> EpisodeSpec:
        """What every episode of this environment declares."""
        return self._spec

    @property
    def environment_id(self) -> str:
        """The digest naming this environment: its data, its run's configuration, its choices."""
        return self._environment_id

    @property
    def episodes(self) -> int:
        """How many distinct episodes the period holds: the first instants a seed can draw."""
        return len(self._begins)

    @property
    def state(self) -> RunState:
        """The episode's run as it stands.

        Raises:
            EpisodeError: If no episode has begun.
        """
        return self._current().state

    @property
    def first_instant(self) -> float:
        """The instant the episode under way begins at.

        Raises:
            EpisodeError: If no episode has begun.
        """
        return self._current().window[0][0]

    def _current(self) -> _Episode:
        episode = self._episode
        if episode is None:
            raise EpisodeError("No episode has begun: reset(seed) begins one.")
        return episode

    def _initialized(self) -> RunState:
        spec = self._spec
        agent = _EpisodeAgent(spec.strategy_id, spec.assets)
        strategies = RuntimeState(
            strategies={
                spec.strategy_id: StrategyState(
                    strategy_id=spec.strategy_id,
                    status=StrategyStatus.RUNNING,
                    instance=agent,
                    subscriptions=frozenset({"slices"}),
                )
            }
        )
        return RunEngine.initialize(spec.config, strategies)

    def _advance(
        self,
        state: RunState,
        records: tuple[MarketRecord, ...],
        builder: ObservationBuilder,
        instant: float,
        inputs: ScheduleCursor,
    ) -> tuple[ScheduleCursor, RunState]:
        """Advance ``records``, closing each completed slice as a backtest does, reading each.

        What the schedule places before each is applied first, and what it places after
        the instant's own records last: the instant is then whole, its slice open.
        """

        idle = _contexts(None, instant)
        for record in records:
            inputs, state = inputs.before(state, record.timestamp, idle)
            if not _nothing_to_close(state, record.timestamp):
                state = RunEngine.close_slice(state, idle, inputs.rates, before=record.timestamp)
            state, _ = RunEngine.advance(state, record, idle, rates=inputs.rates)
            builder.read(record.payload)
        return inputs.through(state, instant, idle)

    def _observe(self, state: RunState, builder: ObservationBuilder, instant: float) -> Observation:
        portfolio = state.pipeline.portfolio
        currency = portfolio.account.base_currency
        return builder.observe(
            instant, portfolio.positions, portfolio.cash.balance(currency), currency
        )

    def reset(self, seed: int) -> Observation:
        """Begin the episode ``seed`` draws, and return the observation at its first decision.

        Raises:
            EpisodeError: If ``seed`` is not an integer.
            RLInputError: If an observed feature has no value at the first
                decision: the warm-up is too short to fill its window.
        """

        if isinstance(seed, bool) or not isinstance(seed, int):
            raise EpisodeError(f"An episode's seed is an integer, got {seed!r}.")
        spec = self._spec
        span = spec.warm_up + spec.length + 1
        start = self._begins[random.Random(seed).randrange(self.episodes)]
        window = self._slices[start : start + span]
        builder = ObservationBuilder(spec.observation, spec.assets)
        identifiers = id_source(spec.config.seed)
        inputs = spec.schedule.cursor_for(spec.config)
        with use_id_source(identifiers):
            state = self._initialized()
            for instant, records in window[: spec.warm_up + 1]:
                inputs, state = self._advance(state, records, builder, instant, inputs)
        decision = window[spec.warm_up][0]
        observation = self._observe(state, builder, decision)
        nav = state.pipeline.risk.current_nav
        self._episode = _Episode(
            seed, window, spec.warm_up, state, builder, nav, observation, identifiers, inputs
        )
        return observation

    def step(self, action: AgentAction) -> Transition:
        """Take ``action`` at the current decision, and return what followed.

        Raises:
            EpisodeError: If no episode has begun, or it is done.
            RLInputError: If ``action`` is outside the declared space, or an
                observed feature has no value.
        """

        episode = self._current()
        if episode.done:
            raise EpisodeError("The episode is done: reset(seed) begins another.")
        weights = self._spec.actions.weights(action)
        instant, records = episode.window[episode.index + 1]
        decided = episode.state.pipeline
        decisions = len(decided.risk.history) + decided.risk.history.dropped
        filled = len(decided.fills) + decided.fills.dropped
        with use_id_source(episode.identifiers):
            state = RunEngine.close_slice(
                episode.state,
                _contexts(_Decision(weights), episode.window[episode.index][0]),
                episode.inputs.rates,
                before=records[0].timestamp,
            )
            episode.inputs, state = self._advance(
                state, records, episode.builder, instant, episode.inputs
            )
        judged, _, _ = _since(state.pipeline.risk.history, decisions)
        fills = len(state.pipeline.fills) + state.pipeline.fills.dropped - filled
        refused = sum(1 for decision in judged if not decision.approved)
        nav = state.pipeline.risk.current_nav
        reward = ACCOUNTING_CONTEXT.subtract(nav, episode.nav)
        insolvent = nav <= 0
        if insolvent:
            observation = episode.observation
        else:
            observation = self._observe(state, episode.builder, instant)
        episode.index += 1
        episode.state = state
        episode.nav = nav
        episode.observation = observation
        episode.done = insolvent or episode.index == len(episode.window) - 1
        return Transition(
            observation,
            reward,
            episode.done,
            {"fills": fills, "refused": refused, "insolvent": insolvent},
        )
