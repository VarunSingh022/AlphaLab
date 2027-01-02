"""An order may name the algorithm that works it, and the rest meet the market (V45-F67, ADR-0126).

An execution plan worked every order of a run, and every order in an instrument the same way. A
strategy could not enter at once and leave over an hour, two could not differ in one instrument,
and while one strategy's orders were sliced no other could place a stop, an order for an auction,
one good at once or not at all, or a package. Found by experiment S45-20.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import (
    AlgorithmAssignment,
    BacktestEngine,
    ExecutionPlan,
    ExecutionPlanError,
)
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.core.enums import OrderType
from alphalab.execution.algorithms import TWAP, Urgency
from alphalab.execution.policy import FillTiming
from alphalab.instrument.margin import MarginBasis, MarginTerms
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.quote import Quote
from alphalab.persistence import serialize
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.execution_pipeline import ExecutionRouting
from alphalab.runtime.run import ExecutionMode, RunConfig, RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg
from tests.integration.families import SID, book, through_every_driver
from tests.integration.harness import equity
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
SHARE, OTHER = equity("SHRE"), equity("OTHR")
NEUTRAL = Urgency.neutral()


def sliced(slices: int, seconds: float) -> AlgorithmAssignment:
    return AlgorithmAssignment(TWAP(slices, NEUTRAL), seconds, D(1))


#: Worked in four over eight seconds, or in two over four.
PATIENT, BRISK = sliced(4, 8.0), sliced(2, 4.0)
NAMED = ExecutionPlan(by_name=(("patient", PATIENT), ("brisk", BRISK)))

type Plan = Mapping[float, tuple[Intent, ...]]


def worked(name: str | None, terms: OrderTerms | None = None) -> OrderTerms:
    return replace(terms or OrderTerms.market(), algorithm=name)


def asks(units: int, terms: OrderTerms | None = None, sid: str = SID, **more: Any) -> Intent:
    return Intent(sid, SHARE.asset_id, D(units), terms=terms or OrderTerms.market(), **more)


class Asks(KeepsState):
    """Asks for what its plan says at each quote of the share, and keeps what it is denied."""

    KEEPS = ("refused",)

    def __init__(self, plan: Plan) -> None:
        self.plan = plan
        self.refused: list[tuple[str, str]] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != SHARE.asset_id:
            return ()
        at = event.quote.timestamp
        return [replace(intent, timestamp=at) for intent in self.plan.get(at, ())]

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.reason or event.status == "cancelled":
            self.refused.append((event.status, event.reason))
        return ()


def quotes(prices: Mapping[int, str] | None = None) -> list[Quote]:
    """A quote of each share every second from the second, at a hundred unless stated."""

    half, found = D("0.05"), []
    for n in range(2, 16):
        for each in (OTHER, SHARE):
            mid = D((prices or {}).get(n, "100") if each is SHARE else "50")
            found.append(Quote(each.asset_id, float(n), mid - half, mid + half, D(10**4), D(10**4),
                               "X", "USD"))  # fmt: skip
    return found


def inputs(plans: Mapping[str, Plan], plan: ExecutionPlan | None = NAMED, *,
           prices: Mapping[int, str] | None = None, extra: Iterable[Any] = (),
           records: Iterable[Any] = (SHARE, OTHER), **more: Any) -> Inputs:  # fmt: skip
    return book(
        records, [*quotes(prices), *extra],
        lambda: {sid: Asks(each) for sid, each in plans.items()},
        capital=dict.fromkeys(plans, D(1_000_000)), timing=FillTiming.NEXT_EVENT,
        subscriptions=("quotes", "orders"), execution=plan, **more,
    )  # fmt: skip


def traded(run: RunState, sid: str = SID) -> list[tuple[float, int]]:
    """When and how much was traded for a strategy, signed."""

    # A record of each fill, in order, says whose it was.
    return [
        (f.filled_at, int(f.quantity if f.side.name == "BUY" else -f.quantity))
        for f, record in zip(run.pipeline.fills, run.pipeline.trade_records, strict=True)
        if any(c.strategy_id == sid for c in record.contributions)
    ]


def refused(run: RunState, sid: str = SID) -> list[tuple[str, str]]:
    found: Asks = run.pipeline.strategy.strategies[sid].instance  # type: ignore[assignment]
    return found.refused


def test_one_strategy_enters_at_once_and_leaves_over_eight_seconds() -> None:
    plan = {2.0: (asks(100),), 4.0: (asks(-100, worked("patient")),)}
    run = through_every_driver(inputs({SID: plan}))
    assert run.config.pipeline.routing is ExecutionRouting.NAMED
    enters, *leaves = traded(run)
    assert enters == (3.0, 100)
    assert [quantity for _, quantity in leaves] == [-25] * 4
    assert leaves[-1][0] - leaves[0][0] == 6.0


def test_two_ways_of_working_one_instrument_are_two_orders() -> None:
    """What one strategy asks for twice, and two ask for together, is one order only if it is
    worked one way."""

    plan = {2.0: (asks(40, worked("patient")), asks(40, worked("brisk")), asks(40))}
    run = through_every_driver(inputs({SID: plan}))
    sizes = sorted(quantity for _, quantity in traded(run))
    assert sizes == [10] * 4 + [20] * 2 + [40]


def test_what_one_strategy_has_worked_takes_nothing_from_another() -> None:
    """A stop, an order good at once, a package and a cancel, beside one worked in slices: each
    does as it does alone."""

    other = {
        2.0: (asks(10, sid="B"),),
        4.0: (
            asks(-10, OrderTerms.stop(D(98)), sid="B"),
            Intent("B", "PAIR", D(1), kind=IntentKind.PACKAGE,
                   legs=(Leg(SHARE.asset_id, D(3)), Leg(OTHER.asset_id, D(-6)))),
            asks(7, OrderTerms.limit(D(90), TimeInForce.IOC), sid="B"),
            asks(7, OrderTerms.limit(D(90)), sid="B"),
        ),
        6.0: (Intent("B", SHARE.asset_id, D(0), kind=IntentKind.CANCEL),),
        7.0: (asks(-5, OrderTerms.stop(D(98)), sid="B"),),
    }  # fmt: skip
    falls = dict.fromkeys(range(9, 16), "97")
    together = through_every_driver(
        inputs({"A": {2.0: (asks(100, worked("patient"), sid="A"),)}, "B": other}, prices=falls)
    )
    alone = through_every_driver(inputs({"B": other}, None, prices=falls))
    assert traded(together, "B") == traded(alone, "B") != []
    assert refused(together, "B") == refused(alone, "B")
    assert [quantity for _, quantity in traded(together, "A")] == [25] * 4


def test_a_plan_for_every_order_still_works_every_order() -> None:
    """One that says how an instrument is worked works all of it, and a name chooses otherwise."""

    plan = ExecutionPlan(BRISK, by_name=(("patient", PATIENT),))
    asked = {2.0: (asks(40), asks(-5, OrderTerms.stop(D(90))), asks(40, worked("patient")))}
    run = through_every_driver(inputs({SID: asked}, plan))
    assert run.config.pipeline.routing is ExecutionRouting.ALGORITHMIC
    assert sorted(quantity for _, quantity in traded(run)) == [10] * 4 + [20] * 2
    ((status, why),) = refused(run)
    assert status == "rejected" and "MARKET or LIMIT parents" in why


@pytest.mark.parametrize(
    ("plan", "asked", "why"),
    [
        pytest.param(NAMED, asks(5, worked("slowly")), "names no such assignment", id="no such"),
        pytest.param(None, asks(5, worked("patient")), "no execution plan", id="no plan"),
        pytest.param(
            NAMED, asks(5, worked("patient", OrderTerms.stop(D(90)))), "MARKET or LIMIT", id="stop"
        ),
        pytest.param(
            NAMED, asks(5, worked("patient", OrderTerms.market(TimeInForce.IOC))), "one attempt",
            id="immediate",
        ),
        pytest.param(
            NAMED,
            Intent(SID, "PAIR", D(1), kind=IntentKind.PACKAGE, terms=worked("patient"),
                   legs=(Leg(SHARE.asset_id, D(3)), Leg(OTHER.asset_id, D(-6)))),
            "together at one instant", id="package",
        ),
    ],
)  # fmt: skip
def test_what_cannot_be_worked_as_it_asks_is_refused(
    plan: ExecutionPlan | None, asked: Intent, why: str
) -> None:
    run = through_every_driver(inputs({SID: {2.0: (asks(1),), 4.0: (asked,)}}, plan))
    assert traded(run) == [(3.0, 1)]
    ((status, reason),) = refused(run)
    assert status == "rejected" and why in reason


def test_an_order_worked_in_slices_is_its_plans_to_give_up() -> None:
    """A cancel withdraws the strategy's own limit beside it, and is refused of the parent."""

    plan = {
        2.0: (asks(40, worked("patient")), asks(7, OrderTerms.limit(D(90)))),
        4.0: (Intent(SID, SHARE.asset_id, D(0), kind=IntentKind.CANCEL),),
        5.0: (Intent(SID, SHARE.asset_id, D(5), kind=IntentKind.AMEND),),
    }
    run = through_every_driver(inputs({SID: plan}))
    assert [quantity for _, quantity in traded(run)] == [10] * 4
    said = dict(refused(run))
    assert set(said) == {"partially_filled", "cancelled", "rejected"}
    assert said["cancelled"] == ""  # its own limit, withdrawn as it asked
    assert "withdrawing it is not modelled" in said["partially_filled"]
    assert "amending it is not modelled" in said["rejected"]


@pytest.mark.parametrize(("falls_to", "slices_left"), [("50", 4), ("31.50", 1)])
def test_a_call_for_margin_waits_for_no_slice(falls_to: str, slices_left: int) -> None:
    """The run sells at once what is called for, and an order sliced over minutes is no reason not
    to. Where there is room for both the slices go on, and where there is not they end."""

    terms = MarginTerms(MarginBasis.VALUE_RATE, D("0.5"), D("0.4"), purchase_on_margin=True)
    record = replace(SHARE, margin=terms)
    plan = {2.0: (asks(150),), 4.0: (asks(-20, worked("patient")),)}

    def small(config: RunConfig) -> RunConfig:
        limits = config.pipeline.risk_limits
        wide = replace(limits, margin=replace(limits.margin, max_margin_utilization=D(10)))
        return replace(config, pipeline=replace(
            config.pipeline, starting_cash=D(10_000), risk_limits=wide
        ))  # fmt: skip

    given = inputs({SID: plan}, prices=dict.fromkeys(range(7, 16), falls_to),
                   records=(record, OTHER), configure=small)  # fmt: skip
    run = through_every_driver(given)
    sizes = [quantity for _, quantity in traded(run)]
    assert sizes[0] == 150 and sizes.count(-5) == slices_left
    (called,) = [quantity for quantity in sizes[1:] if quantity != -5]
    assert called < -5 and sum(sizes) >= 0


def test_a_close_is_dealt_in_beside_a_plan() -> None:
    """Daily bars, whose close an auction order meets, while another order is sliced over quotes."""

    day = TimeFrame.parse("1d")
    bars = [Bar(SHARE.asset_id, n * 86_400.0, *(D(100),) * 4, D(10**6), None, None, day)
            for n in (1, 2, 3)]  # fmt: skip

    class AtClose(KeepsState):
        KEEPS = ("seen",)

        def __init__(self) -> None:
            self.seen = 0

        def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
            self.seen += 1
            if self.seen != 1:
                return ()
            close = Intent(SID, SHARE.asset_id, D(9), terms=OrderTerms.at_close(),
                           timestamp=event.timestamp)  # fmt: skip
            return (close, replace(close, target=D(4), terms=worked("daily")))

    plan = ExecutionPlan(by_name=(("daily", sliced(2, 2 * 86_400.0)),))
    given = book([SHARE], bars, lambda: {SID: AtClose()}, capital={SID: D(10**6)},
                 timing=FillTiming.NEXT_EVENT, subscriptions=("bars",), execution=plan)  # fmt: skip
    run = through_every_driver(given)
    assert sorted(quantity for _, quantity in traded(run)) == [2, 2, 9]


def test_a_run_says_how_it_routes_and_is_saved_as_one_that_may_be_read() -> None:
    plans = {SID: {2.0: (asks(40, worked("patient")),)}}
    for plan, version, routes in ((NAMED, 11, "NAMED"), (ExecutionPlan(BRISK), 11, "ALGORITHMIC"),
                                  (None, 8, "SIMULATED")):  # fmt: skip
        asked = plans if plan else {SID: {2.0: (asks(40),)}}
        if plan is not None and routes == "ALGORITHMIC":
            plan = ExecutionPlan(BRISK, by_name=NAMED.by_name)
        paused = inputs(asked, plan).paused(6)
        payload = json.loads(serialize(capture_replay(paused)))["run"]["pipeline"]
        assert payload["config"]["routing"] == f"ExecutionRouting.{routes}"
        assert payload["schema_version"] == version
    assert NAMED.plan_id != ExecutionPlan(by_name=(("patient", PATIENT),)).plan_id


def test_a_plan_names_each_assignment_once() -> None:
    with pytest.raises(ExecutionPlanError, match="each assignment once"):
        ExecutionPlan(by_name=(("a", PATIENT), ("a", BRISK)))
    with pytest.raises(ExecutionPlanError, match="by something"):
        ExecutionPlan(by_name=((" ", PATIENT),))
    with pytest.raises(ExecutionPlanError, match="assigns no algorithm"):
        ExecutionPlan()
    with pytest.raises(AlphaLabValidationError, match="named as the run's plan names it"):
        OrderTerms(OrderType.MARKET, algorithm=" ")
    assert NAMED.assignment_for("ANY", "brisk") == BRISK
    assert NAMED.assignment_for("ANY") is None and NAMED.assignment_for("ANY", "none") is None


def _routed(config: RunConfig, mode: ExecutionMode) -> RunConfig:
    pipeline = replace(config.pipeline, routing=ExecutionRouting.NAMED)
    return replace(config, mode=mode, pipeline=pipeline)


def test_a_run_that_waits_for_a_plan_has_one() -> None:
    given = inputs({SID: {}}, None)
    with pytest.raises(RuntimeValidationError, match="cannot route NAMED"):
        _routed(given.config, ExecutionMode.PAPER)
    with pytest.raises(ExecutionPlanError, match="routes NAMED and no execution plan"):
        BacktestEngine.run(
            _routed(given.config, ExecutionMode.BACKTEST), given.dataset, given.strategies(),
            given.contexts,
        )  # fmt: skip
