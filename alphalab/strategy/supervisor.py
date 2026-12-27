"""Pure state machine evaluating lifecycle transitions."""

from dataclasses import replace
from typing import Any

from alphalab.common.ids import new_id
from alphalab.strategy.configuration import declared_configuration, require_configuration
from alphalab.strategy.events import LifecycleTransitioned
from alphalab.strategy.exceptions import InvalidTransitionError
from alphalab.strategy.state import StrategyState, StrategyStatus


class RuntimeSupervisor:
    """Explicit, pure state machine functions for lifecycle transitions."""

    @staticmethod
    def _create_event_id() -> str:
        return str(new_id())

    @staticmethod
    def _create_transition_event(
        strategy_id: str,
        old: StrategyStatus,
        new: StrategyStatus,
        timestamp: float,
        reason: str = "",
    ) -> LifecycleTransitioned:
        return LifecycleTransitioned(
            event_id=RuntimeSupervisor._create_event_id(),
            timestamp=timestamp,
            strategy_id=strategy_id,
            old_state=old.name,
            new_state=new.name,
            reason=reason,
        )

    @staticmethod
    def configure(
        state: StrategyState, config: Any, timestamp: float
    ) -> tuple[StrategyState, LifecycleTransitioned]:
        """Record what the strategy is configured with.

        A strategy whose class declares ``configuration_type`` (v4.1.1, ledger
        FUT-002) is configured only with a value of that type, so that a
        restore reads it back exactly -- see
        :mod:`alphalab.strategy.configuration`. Refused before anything moves.
        One whose class declares none is read back as JSON reads it, unless
        ``config`` is a :class:`~alphalab.strategy.configuration.TypedConfiguration`,
        which keeps the type of every setting (v4.4, ADR-0093).

        Raises:
            InvalidTransitionError: If the strategy cannot be configured from
                its status.
            StrategyConfigurationError: If ``config`` is not of the declared
                type, or the type cannot be declared.
        """

        if state.status not in {StrategyStatus.CREATED, StrategyStatus.FAILED}:
            raise InvalidTransitionError(f"Cannot configure from {state.status.name}")
        declared = declared_configuration(state.instance)
        if declared is not None:
            require_configuration(config, declared, f"{state.strategy_id} config")

        new_state = replace(state, status=StrategyStatus.CONFIGURED, config=config, last_error=None)
        event = RuntimeSupervisor._create_transition_event(
            state.strategy_id, state.status, StrategyStatus.CONFIGURED, timestamp
        )
        return new_state, event

    @staticmethod
    def initialize(
        state: StrategyState, timestamp: float
    ) -> tuple[StrategyState, LifecycleTransitioned]:
        if state.status != StrategyStatus.CONFIGURED:
            raise InvalidTransitionError(f"Cannot initialize from {state.status.name}")

        new_state = replace(state, status=StrategyStatus.INITIALIZED)
        event = RuntimeSupervisor._create_transition_event(
            state.strategy_id, state.status, StrategyStatus.INITIALIZED, timestamp
        )
        return new_state, event

    @staticmethod
    def subscribe(
        state: StrategyState, subscriptions: frozenset[str], timestamp: float
    ) -> tuple[StrategyState, LifecycleTransitioned]:
        if state.status != StrategyStatus.INITIALIZED:
            raise InvalidTransitionError(f"Cannot subscribe from {state.status.name}")

        new_state = replace(state, status=StrategyStatus.SUBSCRIBED, subscriptions=subscriptions)
        event = RuntimeSupervisor._create_transition_event(
            state.strategy_id, state.status, StrategyStatus.SUBSCRIBED, timestamp
        )
        return new_state, event

    @staticmethod
    def start(
        state: StrategyState, timestamp: float
    ) -> tuple[StrategyState, LifecycleTransitioned]:
        if state.status not in {StrategyStatus.SUBSCRIBED, StrategyStatus.PAUSED}:
            raise InvalidTransitionError(f"Cannot start/resume from {state.status.name}")

        new_state = replace(state, status=StrategyStatus.RUNNING)
        event = RuntimeSupervisor._create_transition_event(
            state.strategy_id, state.status, StrategyStatus.RUNNING, timestamp
        )
        return new_state, event

    @staticmethod
    def pause(
        state: StrategyState, timestamp: float
    ) -> tuple[StrategyState, LifecycleTransitioned]:
        if state.status != StrategyStatus.RUNNING:
            raise InvalidTransitionError(f"Cannot pause from {state.status.name}")

        new_state = replace(state, status=StrategyStatus.PAUSED)
        event = RuntimeSupervisor._create_transition_event(
            state.strategy_id, state.status, StrategyStatus.PAUSED, timestamp
        )
        return new_state, event

    @staticmethod
    def stop(state: StrategyState, timestamp: float) -> tuple[StrategyState, LifecycleTransitioned]:
        if state.status not in {StrategyStatus.RUNNING, StrategyStatus.PAUSED}:
            raise InvalidTransitionError(f"Cannot stop from {state.status.name}")

        new_state = replace(state, status=StrategyStatus.STOPPING)
        event = RuntimeSupervisor._create_transition_event(
            state.strategy_id, state.status, StrategyStatus.STOPPING, timestamp
        )
        return new_state, event

    @staticmethod
    def fail(
        state: StrategyState, error: str, timestamp: float
    ) -> tuple[StrategyState, LifecycleTransitioned]:
        new_state = replace(state, status=StrategyStatus.FAILED, last_error=error)
        event = RuntimeSupervisor._create_transition_event(
            state.strategy_id, state.status, StrategyStatus.FAILED, timestamp, reason=error
        )
        return new_state, event

    @staticmethod
    def complete_drain(
        state: StrategyState, timestamp: float
    ) -> tuple[StrategyState, LifecycleTransitioned]:
        if state.status != StrategyStatus.STOPPING:
            raise InvalidTransitionError(f"Cannot complete drain from {state.status.name}")

        new_state = replace(state, status=StrategyStatus.STOPPED)
        event = RuntimeSupervisor._create_transition_event(
            state.strategy_id, state.status, StrategyStatus.STOPPED, timestamp
        )
        return new_state, event

    @staticmethod
    def dispose(
        state: StrategyState, timestamp: float
    ) -> tuple[StrategyState, LifecycleTransitioned]:
        if state.status not in {StrategyStatus.STOPPED, StrategyStatus.FAILED}:
            raise InvalidTransitionError(f"Cannot dispose from {state.status.name}")

        new_state = replace(state, status=StrategyStatus.DISPOSED)
        event = RuntimeSupervisor._create_transition_event(
            state.strategy_id, state.status, StrategyStatus.DISPOSED, timestamp
        )
        return new_state, event
