"""The accounting context switched once where switching again changes nothing (v4.3, WS-15, TD-137).

Every engine transition is decorated with ``in_accounting_context``: its body runs
in a fresh copy of the accounting context, the caller's restored after. A record
took the switch sixteen times, each about 0.4 microseconds. Where a transition is
called from inside another, with nothing run since the outer switch that could
change the context, the inner switch installs a copy equal to the one already
current -- so TD-137 calls the body directly there:

* the event step from ``RunEngine.advance``, ``process_record`` and ``process_quote``;
* the step's marking and its first risk resync, before any strategy runs;
* a position's fill and settlement inside the portfolio transitions;
* and ``RunEngine.close_slice`` answers "nothing to close" before switching.

What would break that is a body called without its switch *after* user code --
a strategy, a context factory, a fill policy -- has run in the same transition,
since user code may change the context and the fresh copy is what keeps the
engine's arithmetic from seeing that. A strategy here does exactly that, and a
run of it was pinned before TD-137 on the tree it started from (``2c1b618``): its
identity is today's, byte for byte -- it differs from the same run with a
well-behaved strategy, because the step's resync after a fill reads the
strategy's context for two sums, as it always has -- and every transition the
strategy precedes still computes in the accounting context.
"""

from __future__ import annotations

import dataclasses
import decimal
import hashlib
import inspect
import uuid
from collections.abc import Callable
from decimal import Decimal, localcontext
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine
from alphalab.common.arithmetic import in_accounting_context, unpinned
from alphalab.common.ids import DeterministicIdSource, use_id_source
from alphalab.lifecycle import digest_run
from alphalab.oms.ids import OrderId
from alphalab.persistence.serializer import serialize
from alphalab.portfolio.engine import PortfolioEngine
from alphalab.portfolio.nav import NAVCalculator
from alphalab.risk.engine import RiskEngine
from alphalab.runtime import run as run_module
from alphalab.runtime._pipeline.risk_sync import _sync_risk_from_portfolio
from alphalab.runtime.execution_pipeline import ExecutionPipeline
from alphalab.runtime.run import RunEngine
from tests.integration.harness import (
    ScriptedStrategy,
    context_factory,
    pipeline_config,
    quote,
    running_strategy_state,
    scripted_run,
)

STRATEGY = "00000000-0000-4000-8000-000000000137"
ASSET = "11111111-1111-4111-8111-111111111111"

#: Twenty-four quotes, each a trade: buy 7, sell 3, buy 2 in turn.
MIDS = [
    Decimal("101.37"),
    Decimal("102.11"),
    Decimal("99.93"),
    Decimal("100.57"),
    Decimal("103.29"),
    Decimal("98.71"),
    Decimal("101.03"),
    Decimal("104.47"),
] * 3
#: Buy seven, sell three, buy two, in turn: a trade at every quote.
_TURN = (Decimal("7"), Decimal("-3"), Decimal("2"))
PLAN = {2.0 + index: _TURN[index % 3] for index in range(len(MIDS))}

#: The runs' identities on 2c1b618, before TD-137 (a run's identity names its
#: strategy's type, so these are this module's ``_ContextChanging``'s).
WELL_BEHAVED_RESULT_ID = "7c1b6b1f3ce1a5d6bc5e343b892abc21151deb46851930ba5b7e3a4357a5cab0"
CONTEXT_CHANGING_RESULT_ID = "485324002d19261975a927564ec1168a560915196edff50b89a1b15318d60264"


class _ContextChanging(ScriptedStrategy):
    """Trades its plan, and leaves the decimal context at three digits, rounding down."""

    def on_quote(self, context: Any, event: Any) -> Any:
        intents = super().on_quote(context, event)
        current = decimal.getcontext()
        current.prec = 3
        current.rounding = decimal.ROUND_DOWN
        return intents


def _result_id(strategy_type: type[ScriptedStrategy]) -> str:
    config, dataset, _ = scripted_run(PLAN, MIDS, "s1", ASSET)
    state = running_strategy_state("s1", strategy_type("s1", ASSET, PLAN))
    with use_id_source(DeterministicIdSource(7)):
        result = BacktestEngine.run(config, dataset, state, context_factory)
    return digest_run(result).result_id


def test_a_run_is_the_run_it_was() -> None:
    assert _result_id(ScriptedStrategy) == WELL_BEHAVED_RESULT_ID


def test_a_strategy_that_changes_the_context_changes_the_run_as_it_always_did() -> None:
    # Not equal to the well-behaved run's: the resync after a fill sums cash and
    # exposure in the step's context, which the strategy changed -- as before.
    # Equal to its own identity before TD-137: no transition the strategy
    # precedes computes in its context.
    assert _result_id(_ContextChanging) == CONTEXT_CHANGING_RESULT_ID


def _stepped(strategy: ScriptedStrategy) -> str:
    """A digest of every event and book six quotes stepped through ``process_quote`` leave."""

    with use_id_source(DeterministicIdSource(137)):
        state = ExecutionPipeline.initialize(
            pipeline_config(STRATEGY), running_strategy_state(STRATEGY, strategy), 1.0
        )
        for index, mid in enumerate(MIDS[:6]):
            state = ExecutionPipeline.process_quote(
                state, quote(ASSET, 2.0 + index, mid), context_factory
            ).state
    record = (
        tuple(state.risk.events),
        tuple(state.portfolio.events),
        tuple(state.oms.events),
        tuple(state.fills),
        tuple(state.portfolio_snapshots),
    )
    return hashlib.sha256(serialize(record).encode("utf-8")).hexdigest()


#: Six quotes through ``process_quote``, digested, on 2c1b618 before TD-137.
WELL_BEHAVED_STEPS = "8ed61a79fa2c63843332761b413b53c105fee7abb4ed688bf14f3d3180216563"
CONTEXT_CHANGING_STEPS = "0039446a51da95a1b6e682c362ecdb010c22ad970220675eae9da928d7a223df"


def test_the_quote_step_is_the_step_it_was() -> None:
    assert _stepped(ScriptedStrategy(STRATEGY, ASSET, PLAN)) == WELL_BEHAVED_STEPS
    assert _stepped(_ContextChanging(STRATEGY, ASSET, PLAN)) == CONTEXT_CHANGING_STEPS


def test_a_transition_called_from_outside_still_switches() -> None:
    """Each decorated entry point computes in the accounting context whatever its caller's."""

    portfolio = ExecutionPipeline.initialize(
        pipeline_config(STRATEGY),
        running_strategy_state(STRATEGY, ScriptedStrategy(STRATEGY, ASSET, PLAN)),
        1.0,
    ).portfolio
    filled = PortfolioEngine.apply_fill(
        portfolio, ASSET, Decimal("7.123"), Decimal("101.37"), Decimal("1.11"), 2.0, "USD"
    )
    expected = NAVCalculator.calculate(filled.cash, filled.positions, "USD")
    with localcontext() as hostile:
        hostile.prec = 3
        hostile.rounding = decimal.ROUND_DOWN
        refilled = PortfolioEngine.apply_fill(
            portfolio, ASSET, Decimal("7.123"), Decimal("101.37"), Decimal("1.11"), 2.0, "USD"
        )
        assert refilled.cash == filled.cash and refilled.positions == filled.positions
        assert NAVCalculator.calculate(filled.cash, filled.positions, "USD") == expected
        assert hostile.prec == 3, "the caller's context is its own again"
    assert len(str(expected).replace(".", "").lstrip("0")) > 3, "a figure three digits cannot hold"


def test_a_resync_not_told_the_context_is_kept_values_the_book_in_the_accounting_one() -> None:
    """Net asset value, its margin and the refresh switch, whatever the caller's context."""

    state = ExecutionPipeline.initialize(
        pipeline_config(STRATEGY),
        running_strategy_state(STRATEGY, ScriptedStrategy(STRATEGY, ASSET, PLAN)),
        1.0,
    )
    filled = PortfolioEngine.apply_fill(
        state.portfolio, ASSET, Decimal("7.123"), Decimal("101.37"), Decimal("1.11"), 2.0, "USD"
    )
    expected = NAVCalculator.calculate(filled.cash, filled.positions, "USD")
    with localcontext() as hostile:
        hostile.prec = 3
        hostile.rounding = decimal.ROUND_DOWN
        synced = _sync_risk_from_portfolio(state.risk, filled, None, as_of=2.0)
    assert synced.current_nav == expected and synced.margin.available_margin == expected
    assert len(str(expected).replace(".", "").lstrip("0")) > 3, "a figure three digits cannot hold"


def test_a_fill_after_a_strategy_changed_the_context_is_valued_in_the_accounting_one() -> None:
    """The step's resync after a fill switches: the strategy before it changed the context."""

    filled = 0
    with use_id_source(DeterministicIdSource(137)):
        state = ExecutionPipeline.initialize(
            pipeline_config(STRATEGY),
            running_strategy_state(STRATEGY, _ContextChanging(STRATEGY, ASSET, PLAN)),
            1.0,
        )
        for index, mid in enumerate(MIDS[:6]):
            fills = len(state.fills)
            state = ExecutionPipeline.process_quote(
                state, quote(ASSET, 2.0 + index, mid), context_factory
            ).state
            if len(state.fills) == fills:
                continue
            filled += 1
            nav = NAVCalculator.calculate(state.portfolio.cash, state.portfolio.positions, "USD")
            assert state.risk.current_nav == nav
            assert len(str(nav).replace(".", "").lstrip("0")) > 3, "three digits cannot hold it"
    assert filled == 6, "every quote is a trade"


def test_unpinned_is_the_body_its_decorator_wrapped() -> None:
    decorated: tuple[Callable[..., object], ...] = (
        NAVCalculator.calculate,
        RiskEngine.refresh,
        PortfolioEngine.mark_changed,
        ExecutionPipeline.process_market_event,
        ExecutionPipeline.process_record,
    )
    for pinned in decorated:
        body = unpinned(pinned)
        assert body is not pinned
        assert body is inspect.unwrap(pinned)


def test_unpinned_refuses_a_function_the_decorator_did_not_wrap() -> None:
    def plain(value: int) -> int:
        return value

    with pytest.raises(TypeError, match="in_accounting_context"):
        unpinned(plain)
    with pytest.raises(TypeError, match="in_accounting_context"):
        unpinned(in_accounting_context(plain).__wrapped__)  # type: ignore[attr-defined]


def test_a_body_called_without_its_switch_computes_in_the_callers_context() -> None:
    """Why the call sites matter: without its switch a body reads whatever is current."""

    @in_accounting_context
    def third(value: Decimal) -> Decimal:
        return value / 3

    with localcontext() as narrow:
        narrow.prec = 3
        assert len(str(third(Decimal(1)))) > 10, "the decorated form: the accounting context"
        assert unpinned(third)(Decimal(1)) == Decimal("0.333"), "the body alone in the caller's"


def test_nothing_to_close_is_said_only_where_close_slice_changes_nothing() -> None:
    """The drivers' pre-check: ``True`` only where ``close_slice`` returns the state as it is."""

    config, dataset, state = scripted_run(PLAN, MIDS, "s1", ASSET)
    with use_id_source(DeterministicIdSource(7)):
        started = RunEngine.initialize(config, state)
        advanced, _ = RunEngine.advance(started, dataset.records[0], context_factory)
    # Nothing published yet; the instant not yet complete; nothing wanting a slice
    # and no order working.
    for state_now, before in ((started, None), (advanced, 2.0), (advanced, 3.0), (advanced, None)):
        assert run_module._nothing_to_close(state_now, before)
        assert RunEngine.close_slice(state_now, context_factory, before=before) is state_now
    # An order working is a package that may work at the close: asked, not answered.
    working = dataclasses.replace(
        advanced,
        pipeline=dataclasses.replace(
            advanced.pipeline,
            oms=dataclasses.replace(
                advanced.pipeline.oms,
                active_orders=advanced.pipeline.oms.active_orders.add(_AN_ORDER),
            ),
        ),
    )
    assert not run_module._nothing_to_close(working, 3.0)


#: An order id the book does not hold: enough to make an order look working.
_AN_ORDER = OrderId(uuid.UUID("00000000-0000-4000-8000-0000000001a7"))
