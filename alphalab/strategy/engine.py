"""Runtime Engine orchestrating dispatch and state mutations."""

from collections.abc import Callable, Iterable

from alphalab.strategy.context import StrategyContext
from alphalab.strategy.dispatcher import Dispatcher
from alphalab.strategy.events import Intent, StrategyInboundEvent, StrategyRuntimeEvent
from alphalab.strategy.state import RuntimeState, StrategyState, StrategyStatus
from alphalab.strategy.subscription import topic_of


class StrategyEngine:
    """Pure functional aggregate root for the Strategy Runtime."""

    @staticmethod
    def process_event(
        state: RuntimeState,
        event: StrategyInboundEvent,
        context_factory: Callable[[str], StrategyContext],
        timestamp: float,
        *,
        only: str | None = None,
        skip: str | None = None,
    ) -> tuple[RuntimeState, tuple[Intent, ...]]:
        """
        Dispatches a market or system event to all applicable running strategies.
        Returns the updated RuntimeState and aggregated Intents.

        **A strategy receives the event only when it subscribed to it** (ledger
        EXE-007): its declared subscriptions -- see
        :mod:`alphalab.strategy.subscription` -- must accept the event's topic,
        and its asset when the subscription names one. Until v3.11 the
        declaration was recorded and every running strategy received every
        event. An event with no topic reaches nobody, as before.

        ``context_factory`` is called once per *running, subscribed* strategy and
        not at all for the others. Until v2.10 it was called for every
        registered strategy and :class:`~alphalab.strategy.dispatcher.Dispatcher`
        discarded the result a moment later, which was free while a context held
        ``object()`` placeholders and becomes O(strategies x events) once one
        holds the marked portfolio; see ADR-0026 decision 7. Since v3.12 a
        strategy that did not subscribe to the event costs nothing at all: the
        runtime's routing index (:attr:`RuntimeState.reach`) names the strategies
        an event reaches, in registration order, where every strategy used to be
        asked (ledger PRF-010).

        A strategy's first dispatch after it starts running is preceded by its
        ``on_start``, with the same context (ledger EXE-005).

        ``only`` asks one strategy, and ``skip`` every other: a run whose budget
        names an allocator asks it first, and then the rest (v4.4, ADR-0096).
        """
        topic = topic_of(event)
        if topic is None:
            return state, ()
        kind, asset_id = topic

        new_strategies: dict[str, StrategyState] | None = None
        changed: list[str] = []
        aggregated_intents: list[Intent] = []
        new_events: list[StrategyRuntimeEvent] = []
        held = state.strategies
        reached = state.reach.reaching(kind, asset_id)
        if only is not None or skip is not None:
            reached = tuple(sid for sid in reached if sid != skip and only in (None, sid))

        for strategy_id in reached:
            strategy_state = held[strategy_id]
            if strategy_state.status is not StrategyStatus.RUNNING:
                continue

            context = context_factory(strategy_id)
            current, started_events = Dispatcher.start(strategy_state, context, timestamp)
            new_events.extend(started_events)
            intents: tuple[Intent, ...] = ()
            if current.status is StrategyStatus.RUNNING:
                current, intents, trans_evts = Dispatcher.dispatch_event(
                    current, event, context, timestamp
                )
                new_events.extend(trans_evts)

            if current is not strategy_state:
                if new_strategies is None:
                    new_strategies = dict(state.strategies)
                new_strategies[strategy_id] = current
                changed.append(strategy_id)
            aggregated_intents.extend(intents)

        if new_strategies is None and not new_events:
            return state, tuple(aggregated_intents)
        return (
            state.evolved(
                new_strategies if new_strategies is not None else state.strategies,
                (*state.events, *new_events),
                changed,
            ),
            tuple(aggregated_intents),
        )

    @staticmethod
    def deliver(
        state: RuntimeState,
        deliveries: Iterable[tuple[str, StrategyInboundEvent]],
        context_factory: Callable[[str], StrategyContext],
        timestamp: float,
        *,
        asked: bool = False,
    ) -> tuple[RuntimeState, tuple[Intent, ...]]:
        """Dispatch events addressed to one strategy each, in the order given.

        The execution pipeline's feedback path: a fill or an order event
        concerns the strategies that asked for the order, not every strategy
        running. Each ``(strategy_id, event)`` reaches that strategy when it is
        running and subscribed to the event's topic; one it did not subscribe to,
        or a strategy the runtime does not hold, is skipped. Returns the updated
        state and every intent the hooks returned, in delivery order.

        ``asked`` says the strategy asked for the event itself, and receives it whatever it
        subscribed to: a timer of its own (v4.5, ADR-0109).
        """

        strategies: dict[str, StrategyState] | None = None
        changed: list[str] = []
        aggregated_intents: list[Intent] = []
        new_events: list[StrategyRuntimeEvent] = []

        for strategy_id, event in deliveries:
            held = strategies if strategies is not None else state.strategies
            strategy_state = held.get(strategy_id)
            if strategy_state is None or strategy_state.status is not StrategyStatus.RUNNING:
                continue
            topic = topic_of(event)
            if topic is None or not (asked or strategy_state.routing.accepts(*topic)):
                continue
            context = context_factory(strategy_id)
            current, started_events = Dispatcher.start(strategy_state, context, timestamp)
            new_events.extend(started_events)
            intents: tuple[Intent, ...] = ()
            if current.status is StrategyStatus.RUNNING:
                current, intents, trans_evts = Dispatcher.dispatch_event(
                    current, event, context, timestamp
                )
                new_events.extend(trans_evts)
            if current is not strategy_state:
                if strategies is None:
                    strategies = dict(state.strategies)
                strategies[strategy_id] = current
                changed.append(strategy_id)
            aggregated_intents.extend(intents)

        if strategies is None and not new_events:
            return state, tuple(aggregated_intents)
        return (
            state.evolved(
                strategies if strategies is not None else state.strategies,
                (*state.events, *new_events),
                changed,
            ),
            tuple(aggregated_intents),
        )

    @staticmethod
    def stop(
        state: RuntimeState,
        context_factory: Callable[[str], StrategyContext],
        timestamp: float,
        strategy_ids: Iterable[str] | None = None,
    ) -> tuple[RuntimeState, tuple[Intent, ...]]:
        """Stop running or paused strategies: ``on_shutdown``, then ``on_stop``, then ``STOPPED``.

        ``strategy_ids`` names which; ``None`` stops every one that is running
        or paused, in the runtime's order. Returns the updated state and the
        shutdown intents, which the caller routes -- see
        :meth:`~alphalab.runtime.execution_pipeline.ExecutionPipeline.stop_strategies`.
        """

        chosen = tuple(state.strategies) if strategy_ids is None else tuple(strategy_ids)
        strategies = dict(state.strategies)
        changed: list[str] = []
        aggregated_intents: list[Intent] = []
        new_events: list[StrategyRuntimeEvent] = []
        for strategy_id in chosen:
            strategy_state = strategies.get(strategy_id)
            if strategy_state is None or strategy_state.status not in {
                StrategyStatus.RUNNING,
                StrategyStatus.PAUSED,
            }:
                continue
            context = context_factory(strategy_id)
            stopped, intents, events = Dispatcher.stop(strategy_state, context, timestamp)
            strategies[strategy_id] = stopped
            changed.append(strategy_id)
            aggregated_intents.extend(intents)
            new_events.extend(events)
        if not new_events:
            return state, ()
        return (
            state.evolved(strategies, (*state.events, *new_events), changed),
            tuple(aggregated_intents),
        )
