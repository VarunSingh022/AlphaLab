"""Pure event routing and hook execution.

Market events are routed on their **fully qualified** type name --
``alphalab.market.events.TickReceived`` -- not on the bare class name.

Until v2.16 the four market branches read ``type(event).__name__ ==
"TickReceived"`` and three siblings, under a comment that began "Assuming
generic market events differentiate via class type or structure". A bare class
name is not a type: three packages in this repository then defined a class
called ``TickReceived``, ``QuoteReceived`` or ``TradeReceived``, and the
comparison matched all of them.

``alphalab.live.events.TickReceived`` carried ``provider_id`` / ``symbol`` /
``tick_type`` where the canonical event carries a ``tick``. It was routed to
``on_tick``, the strategy read ``event.tick``, the ``AttributeError`` landed in
the handler below, and the strategy was transitioned to ``FAILED`` -- blamed for
a routing mistake it did not make. ``alphalab.marketdata.events`` collided the
same way on two more names. Both packages were removed in v3.10 (ledger
SCF-002); the hazard was not, because a host application's own event vocabulary
will reuse these names.

**Why this is not ``isinstance``.** ADR-0016 decision 3 is normative:
"``alphalab.strategy`` acquires no dependency on ``alphalab.instrument`` or
``alphalab.market``". That layering is load-bearing -- it is what keeps
``Intent.instrument`` a bare, unvalidated ``str`` and keeps the strategy runtime
importable without the identity authority -- and
``tests/regression/test_instrument_identity_reaches_a_fill.py`` enforces it. The
canonical types are therefore not importable here. What *was* wrong was not the
absence of ``isinstance`` but the imprecision of the comparison: a module and a
name together identify a class exactly, and a bare name does not.
:mod:`alphalab.runtime.execution_pipeline`, which is above both layers and may
import both, uses ``isinstance`` on these same types; the two agree on every
canonical event, which ``tests/regression/test_strategy_event_routing.py``
asserts class by class rather than by assumption.

**What routes, and what deliberately does not.** ``TickReceived`` reaches
``on_tick``, ``QuoteReceived`` reaches ``on_quote``, ``TradeReceived`` reaches
``on_trade`` and ``BarClosed`` reaches ``on_bar``. Since v4.3 (ADR-0070, AC-31
extended) a depth record's publication -- ``DepthReceived``, the quote at the top
of its book carrying the book, and ``BookUpdated``, a book with an empty side --
reaches the optional ``on_depth`` and no other hook, and only a strategy that
defines it (:class:`~alphalab.strategy.protocol.DepthStrategyProtocol`):
delivering a book to ``on_quote`` -- whose every caller supplies a quote and no
book -- would hand existing strategies a payload they were never written for.
``DepthReceived`` is a ``QuoteReceived`` to everything that reads a quote, and
routes by its own name, so the exact match here keeps it from ``on_quote``.
``SnapshotCreated`` reaches no hook. Both are pinned by the routing test.

**What ``event`` is typed as.** ``Any`` until v2.17, which ADR-0032 recorded as
category C finding 4: "narrowing it to the union it routes would let a caller's
mistake be a static error". ADR-0034 narrows it to
:data:`~alphalab.strategy.events.StrategyInboundEvent`, and does so *without*
moving hook selection into ``alphalab.runtime``, which ADR-0032 named as the
alternative. Moving it would have created a second dispatch authority beside
:data:`MARKET_EVENT_HOOKS`, which ADR-0032's ownership table assigns here; the
narrowing instead names the supertype both event families already share, which
is reachable from this package because ``alphalab.common`` is below it. See the
alias for why nothing narrower is honest.
"""

from collections.abc import Iterable
from typing import Final

from alphalab.common.evolve import evolve
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import (
    ChildFillReceived,
    FillEvent,
    Intent,
    LifecycleTransitioned,
    ObservationReceived,
    OrderEvent,
    SliceClosed,
    StrategyInboundEvent,
    TimerEvent,
)
from alphalab.strategy.exceptions import InvalidIntentError
from alphalab.strategy.state import StrategyState, StrategyStatus
from alphalab.strategy.supervisor import RuntimeSupervisor
from alphalab.strategy.validation import validate_intent

#: The module the canonical market vocabulary lives in (ADR-0011). Named as a
#: string because ADR-0016 decision 3 forbids importing it from this package.
MARKET_EVENTS_MODULE = "alphalab.market.events"

#: The optional hook a depth record's publication reaches (ADR-0070); compared by
#: identity, so the four required market hooks keep their path.
DEPTH_HOOK: Final = "on_depth"

#: Canonical market event -> the :class:`~alphalab.strategy.protocol.StrategyProtocol`
#: hook it reaches. An event of that name from any *other* module is not a
#: canonical market event and is not routed. Events absent from this table --
#: ``BookUpdated`` and ``SnapshotCreated`` -- reach no hook by decision; see the
#: module docstring.
MARKET_EVENT_HOOKS: dict[str, str] = {
    "TickReceived": "on_tick",
    "QuoteReceived": "on_quote",
    "TradeReceived": "on_trade",
    "BarClosed": "on_bar",
    # v4.3 (ADR-0070): a depth record's publication reaches the optional depth
    # hook and no other -- a DepthReceived by its own name, never on_quote.
    "DepthReceived": DEPTH_HOOK,
    "BookUpdated": DEPTH_HOOK,
}


def market_hook_for(event: object) -> str | None:
    """The hook ``event`` routes to, or ``None`` when it is not routed here.

    Exact in both directions: a canonical market event resolves to its hook, and
    a class that merely shares its name -- a host application's own
    ``TickReceived``, as ``alphalab.live.events`` defined until v3.10 --
    resolves to ``None``.
    """

    event_type = type(event)
    if event_type.__module__ != MARKET_EVENTS_MODULE:
        return None
    return MARKET_EVENT_HOOKS.get(event_type.__name__)


def _require_its_own(intent: Intent, strategy_id: str) -> None:
    """Refuse an intent that is not one, or that names another strategy than the one that made it.

    Whose intent it is decides whose capital it is sized by, whose ceiling holds it, whose orders
    it may cancel and who may divide the account's capital. Until v4.5 a strategy could say it
    was another, or one that did not exist, and be held to nothing (V45-F85).

    Raises:
        InvalidIntentError: If it is either.
    """

    validate_intent(intent)
    if intent.strategy_id != strategy_id:
        raise InvalidIntentError(
            f"{strategy_id} asked for something as {intent.strategy_id!r}: an intent names the "
            "strategy that makes it."
        )


class Dispatcher:
    """Stateless router mapping events to strategy hooks."""

    @staticmethod
    def start(
        strategy_state: StrategyState, context: StrategyContext, timestamp: float
    ) -> tuple[StrategyState, tuple[LifecycleTransitioned, ...]]:
        """Deliver ``on_start``, once, and record that it was delivered.

        Returns the strategy marked ``started`` -- or, when the hook raised,
        ``FAILED`` with the reason, exactly as a hook raising on an event fails
        it. A strategy that is not running, or has already started, is returned
        unchanged.
        """

        if strategy_state.status is not StrategyStatus.RUNNING or strategy_state.started:
            return strategy_state, ()
        try:
            strategy_state.instance.on_start(context)
        except Exception as e:
            failed_state, trans_evt = RuntimeSupervisor.fail(
                strategy_state, f"HookExecutionError: on_start: {e!s}", timestamp
            )
            return evolve(failed_state, started=True), (trans_evt,)
        return evolve(strategy_state, started=True), ()

    @staticmethod
    def stop(
        strategy_state: StrategyState, context: StrategyContext, timestamp: float
    ) -> tuple[StrategyState, tuple[Intent, ...], tuple[LifecycleTransitioned, ...]]:
        """Deliver ``on_shutdown`` then ``on_stop``, and move the strategy to ``STOPPED``.

        The intents ``on_shutdown`` returns are validated as any hook's are. A
        hook that raises, or an invalid intent, fails the strategy instead: its
        shutdown intents are dropped, as a failing event hook's are. A strategy
        that is not running or paused is returned unchanged.
        """

        if strategy_state.status not in {StrategyStatus.RUNNING, StrategyStatus.PAUSED}:
            return strategy_state, (), ()
        instance = strategy_state.instance
        try:
            intents = tuple(instance.on_shutdown(context) or ())
            for intent in intents:
                _require_its_own(intent, strategy_state.strategy_id)
            instance.on_stop(context)
        except Exception as e:
            failed_state, trans_evt = RuntimeSupervisor.fail(
                strategy_state, f"HookExecutionError: on_shutdown/on_stop: {e!s}", timestamp
            )
            return failed_state, (), (trans_evt,)
        stopping, first = RuntimeSupervisor.stop(strategy_state, timestamp)
        stopped, second = RuntimeSupervisor.complete_drain(stopping, timestamp)
        return stopped, intents, (first, second)

    @staticmethod
    def dispatch_event(
        strategy_state: StrategyState,
        event: StrategyInboundEvent,
        context: StrategyContext,
        timestamp: float,
    ) -> tuple[StrategyState, tuple[Intent, ...], tuple[LifecycleTransitioned, ...]]:
        """Invoke the hook ``event`` routes to, and return what it produced.

        Returns ``(new_strategy_state, emitted_intents, lifecycle_events)``.
        Exceptions transition the strategy to ``FAILED``.

        An event this dispatcher does not route leaves the strategy untouched
        and emits nothing, which is also what a non-running strategy does. See
        the module docstring for the routing table and what is outside it.

        ``event`` was ``Any`` until v2.17 (ADR-0032 category C finding 4). It is
        now :data:`~alphalab.strategy.events.StrategyInboundEvent`, which is the
        narrowest type this package can write without importing the canonical
        market vocabulary that ADR-0016 decision 3 forbids it -- see that alias
        for the whole reasoning. The runtime guard below is kept regardless: a
        value that is not an event reaches no hook and fails nothing, because a
        static type is a claim about callers that type-check and this is the one
        place a wrong claim would be charged to the *strategy*.
        """
        if strategy_state.status != StrategyStatus.RUNNING:
            return strategy_state, (), ()

        instance = strategy_state.instance
        intents_iter: Iterable[Intent] = ()

        try:
            if isinstance(event, FillEvent):
                intents_iter = instance.on_fill(context, event)
            elif isinstance(event, OrderEvent):
                intents_iter = instance.on_order(context, event)
            elif isinstance(event, TimerEvent):
                intents_iter = instance.on_timer(context, event)
            elif isinstance(event, SliceClosed):
                # Optional: SliceStrategyProtocol is separate so every strategy
                # written against the ten hooks still satisfies StrategyProtocol.
                on_slice = getattr(instance, "on_slice", None)
                if on_slice is not None:
                    intents_iter = on_slice(context, event)
            elif isinstance(event, ObservationReceived):
                # Optional for the same reason (ObservationStrategyProtocol).
                on_observation = getattr(instance, "on_observation", None)
                if on_observation is not None:
                    intents_iter = on_observation(context, event)
            elif isinstance(event, ChildFillReceived):
                # Optional for the same reason (ChildFillStrategyProtocol, ADR-0061).
                on_child_fill = getattr(instance, "on_child_fill", None)
                if on_child_fill is not None:
                    intents_iter = on_child_fill(context, event)
            else:
                hook = market_hook_for(event)
                if hook is DEPTH_HOOK:
                    # Optional (DepthStrategyProtocol, ADR-0070): a strategy that
                    # defines no depth hook is never handed a book.
                    on_depth = getattr(instance, DEPTH_HOOK, None)
                    if on_depth is not None:
                        intents_iter = on_depth(context, event)
                elif hook is not None:
                    intents_iter = getattr(instance, hook)(context, event)

            valid_intents = []
            if intents_iter:
                for intent in intents_iter:
                    _require_its_own(intent, strategy_state.strategy_id)
                    valid_intents.append(intent)

            return strategy_state, tuple(valid_intents), ()

        except InvalidIntentError as e:
            # A malformed intent drops the batch and fails the strategy
            # (Configurable thresholds can be added later; strict by default)
            failed_state, trans_evt = RuntimeSupervisor.fail(strategy_state, str(e), timestamp)
            return failed_state, (), (trans_evt,)

        except Exception as e:
            # Unhandled exceptions isolate and fail the strategy (G2)
            error_msg = f"HookExecutionError: {e!s}"
            failed_state, trans_evt = RuntimeSupervisor.fail(strategy_state, error_msg, timestamp)
            return failed_state, (), (trans_evt,)
