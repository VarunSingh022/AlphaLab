"""What a strategy held when it failed may be closed (V45-F79, ADR-0132).

A hook that raises stops its strategy and not the run. In an account several strategies share,
what it had went on without it: a stop it had placed could still trade, and its holdings stayed to
the end, with nobody to sell them. No other strategy may trade what it holds. Found by experiment
S45-32.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation.engine import AllocationEngine
from alphalab.backtesting import BacktestEngine
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as read_replay
from alphalab.common.order_terms import OrderTerms
from alphalab.core.enums import AssetType
from alphalab.instrument.controls import TradingControls, TradingHalt
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import declare_trading_controls
from alphalab.lifecycle import digest_run
from alphalab.market.quote import Quote
from alphalab.persistence import serialize
from alphalab.runtime import OnFailure
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.integration.families import book
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
ONE = InstrumentRecord("ONE", AssetType.EQUITY, "XSYN", "USD")
TWO = InstrumentRecord("TWO", AssetType.EQUITY, "XSYN", "USD")
SIZE = D(10**6)


type _Plan = Mapping[int, tuple[tuple[InstrumentRecord, int, OrderTerms], ...]]


class _Plans(KeepsState):
    """Asks for what it is told to at each of its looks, and raises at one of them."""

    KEEPS = ("seen",)

    def __init__(
        self, name: str, plan: _Plan, fails: int | None = None
    ) -> None:  # fmt: skip
        self.name, self.plan, self.fails, self.seen = name, plan, fails, 0

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != TWO.asset_id:
            return ()
        self.seen += 1
        if self.seen == self.fails:
            raise RuntimeError("it has lost its way")
        now = event.quote.timestamp
        return [
            Intent(self.name, record.asset_id, D(units), terms=terms, timestamp=now)
            for record, units, terms in self.plan.get(self.seen, ())
        ]


MARKET = OrderTerms()
#: The one that fails is long a hundred of one and short fifty of the other, with a bid resting.
LOST: _Plan = {
    1: ((ONE, 100, MARKET), (TWO, -50, MARKET)),
    2: ((ONE, 40, OrderTerms.limit(D(90))),),
}
STAYS: _Plan = {1: ((ONE, 30, MARKET), (TWO, 80, MARKET))}


def _inputs(
    policy: OnFailure = OnFailure.CLOSE, *, halted: bool = False, biggest: int | None = None,
    lost: _Plan = LOST, stays: _Plan = STAYS,
) -> Inputs:  # fmt: skip
    def configured(config: RunConfig) -> RunConfig:
        pipeline = replace(config.pipeline, on_failure=policy)
        if halted:
            assert pipeline.instruments is not None
            halt = TradingHalt(350.0, 550.0, asset_id=ONE.asset_id)
            controls = TradingControls(halts=(halt,))
            registry = declare_trading_controls(pipeline.instruments, controls)
            pipeline = replace(pipeline, instruments=registry)
        if biggest is not None:
            limits = pipeline.risk_limits
            size = replace(limits.order_size, max_quantity=D(biggest))
            pipeline = replace(pipeline, risk_limits=replace(limits, order_size=size))
        return replace(config, pipeline=pipeline)

    quotes = [
        Quote(each.asset_id, 100.0 * n + place, D(100), D(100), SIZE, SIZE, "XSYN", "USD")
        for n in range(1, 9) for place, each in enumerate((ONE, TWO))
    ]  # fmt: skip
    return book(
        (ONE, TWO), quotes,
        lambda: {"LOST": _Plans("LOST", lost, fails=3), "STAYS": _Plans("STAYS", stays)},
        capital={"LOST": D(100_000), "STAYS": D(100_000)}, configure=configured,
        subscriptions=("quotes",),
    )  # fmt: skip


def _run(inputs: Inputs) -> RunState:
    """The backtest, held to a replay that is stopped after the failure and gone on with."""

    run = BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts,
        schedule=inputs.schedule,
    )  # fmt: skip
    whole = inputs.uninterrupted()
    for records in (6, 7, 9):
        paused = json.loads(serialize(capture_replay(inputs.paused(records))))
        again = inputs.resumed(read_replay(paused))
        assert digest_run(again).result_id == digest_run(whole).result_id
    (failure,) = run.run.strategy_failures
    assert failure.strategy_id == "LOST"
    return run.run


def _has(run: RunState, name: str) -> dict[str, Decimal]:
    shares = {}
    for record in (ONE, TWO):
        held = dict(AllocationEngine.shares_of(run.pipeline.allocation, record.asset_id))
        shares[record.symbol] = held.get(name, D(0))
    return shares


def _after(run: RunState) -> list[tuple[str, str, Decimal, float]]:
    names = {ONE.asset_id: "ONE", TWO.asset_id: "TWO"}
    return [(names[f.asset_id], f.side.name, f.quantity, f.filled_at)
            for f in run.pipeline.fills if f.filled_at > 301.0]  # fmt: skip


def test_it_is_left_as_it_was_unless_the_run_says_to_close_it() -> None:
    run = _run(_inputs(OnFailure.LEAVE))
    assert _after(run) == [] and _has(run, "LOST") == {"ONE": 100, "TWO": -50}
    (order,) = run.working_orders
    assert order.limit_price == 90, "and its bid is still there"


def test_what_it_held_is_closed_and_nothing_else_is() -> None:
    """It raises at the third look. Each instrument is closed at its next price."""

    run = _run(_inputs())
    assert _after(run) == [("ONE", "SELL", D(100), 400.0), ("TWO", "BUY", D(50), 401.0)]
    assert _has(run, "LOST") == {"ONE": 0, "TWO": 0}
    assert _has(run, "STAYS") == {"ONE": 30, "TWO": 80}
    assert run.working_orders == ()


def test_what_cannot_trade_yet_is_closed_when_it_can() -> None:
    run = _run(_inputs(halted=True))
    assert _after(run) == [("TWO", "BUY", D(50), 401.0), ("ONE", "SELL", D(100), 600.0)]


def test_it_goes_in_orders_no_larger_than_one_may_be() -> None:
    bought = {1: ((ONE, 40, MARKET),), 2: ((ONE, 30, MARKET),)}
    run = _run(_inputs(biggest=40, lost=bought, stays={}))
    assert _after(run) == [("ONE", "SELL", D(40), 400.0), ("ONE", "SELL", D(30), 500.0)]


def test_what_is_no_such_choice_is_refused() -> None:
    config = _inputs().config.pipeline
    with pytest.raises(RuntimeValidationError, match="on_failure is an OnFailure"):
        replace(config, on_failure="close")  # type: ignore[arg-type]


def test_it_is_saved_only_where_it_is_stated() -> None:
    def saved(policy: OnFailure) -> Any:
        return json.loads(serialize(capture_replay(_inputs(policy).paused(4))))["run"]["pipeline"]

    assert saved(OnFailure.CLOSE)["config"]["on_failure"] == "close"
    assert saved(OnFailure.CLOSE)["schema_version"] == 11
    assert "on_failure" not in saved(OnFailure.LEAVE)["config"]
    assert saved(OnFailure.LEAVE)["schema_version"] < 11
