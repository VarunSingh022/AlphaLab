"""News of an order says which request it answers (V45-F65, ADR-0125).

A strategy's ``Intent.correlation_id`` went nowhere: news of an order carried the run's own
identifier for it, its instrument and what became of it. One with two orders in an instrument, a
ladder of limits, an entry and the exit of the round before, was told that one of them had filled
and not which. Found by experiment S45-19, whose undoing of one round was taken for the next
round's answer. A request may have a name now, and every piece of news of it says the name back.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.allocation.snapshot import from_primitives as allocation_from
from alphalab.backtesting import AlgorithmAssignment, ExecutionPlan
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from
from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
from alphalab.core import StrategyContribution
from alphalab.execution.algorithms import TWAP, Urgency
from alphalab.execution.policy import FillTiming
from alphalab.market.quote import Quote
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.runtime.run import RunConfig, RunState
from alphalab.runtime.run_snapshot import capture
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind, Leg, OrderEvent
from tests.integration.families import SID, book, family, through_every_driver
from tests.integration.harness import equity
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
GTC = TimeInForce.GTC
SHARE, OTHER = equity("SHRE"), equity("OTHR")

#: What a strategy asks for, by the instant of the quote it asks at.
type Plan = Mapping[float, tuple[Intent, ...]]


def asks(tag: str, units: int, terms: OrderTerms = MARKET, sid: str = SID, **more: Any) -> Intent:
    return Intent(sid, SHARE.asset_id, D(units), terms=terms, tag=tag, **more)


def at(limit: str) -> OrderTerms:
    return OrderTerms.limit(D(limit), GTC)


class Hears(KeepsState):
    """Asks for what its plan says, and keeps each piece of news by the names it gave back."""

    KEEPS = ("heard", "working")

    def __init__(self, plan: Plan) -> None:
        self.plan = plan
        self.heard: list[tuple[str, tuple[str, ...]]] = []
        self.working: list[tuple[tuple[str, ...], Decimal | None]] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        quote = event.quote
        if quote.asset_id != SHARE.asset_id:
            return ()
        self.working += [(each.tags, each.order.limit_price) for each in context.orders]
        found = []
        for intent in self.plan.get(quote.timestamp, ()):
            if intent.kind is IntentKind.CANCEL and intent.metadata:
                (named,) = [o.order_id for o in context.orders if intent.metadata["of"] in o.tags]
                intent = replace(intent, metadata={"order": named})
            found.append(replace(intent, timestamp=quote.timestamp))
        return found

    def on_fill(self, context: Any, event: Any) -> Iterable[Intent]:
        self.heard.append(("fill", event.tags))
        return ()

    def on_child_fill(self, context: Any, event: Any) -> Iterable[Intent]:
        self.heard.append(("child fill", event.tags))
        return ()

    def on_order(self, context: Any, event: OrderEvent) -> Iterable[Intent]:
        if event.status != "accepted":
            self.heard.append((event.status, event.tags))
        return ()


PRICES = ("100", "100", "99", "100", "101", "100", "100")


def _quotes() -> list[Quote]:
    half = D("0.05")
    return [
        Quote(each.asset_id, float(n), D(mid) - half, D(mid) + half, D(1000), D(1000), "X", "USD")
        for n, mid in enumerate(PRICES, 2)
        for each in (SHARE, OTHER)
    ]


def _inputs(plans: Mapping[str, Plan], **more: Any) -> Inputs:
    return book(
        [SHARE, OTHER], _quotes(), lambda: {sid: Hears(plan) for sid, plan in plans.items()},
        capital=dict.fromkeys(plans, D(1_000_000)), timing=FillTiming.SAME_EVENT,
        subscriptions=("quotes", "fills", "orders", "child_fills"), **more,
    )  # fmt: skip


def told(run: RunState, sid: str = SID) -> Hears:
    found: Hears = run.pipeline.strategy.strategies[sid].instance  # type: ignore[assignment]
    return found


def test_each_of_a_ladder_is_told_of_by_its_name() -> None:
    """Three limits below the market: the first is reached, the second withdrawn, one stands.

    The second is withdrawn by its identifier, which ``context.orders`` gives beside its name.
    """

    withdraws = Intent(SID, SHARE.asset_id, D(0), kind=IntentKind.CANCEL, metadata={"of": "second"})
    ladder = {"first": "99.50", "second": "98", "third": "97"}
    plan = {
        2.0: tuple(asks(tag, 10, at(price)) for tag, price in ladder.items()),
        5.0: (withdraws,),
    }
    hears = told(through_every_driver(_inputs({SID: plan})))
    assert hears.heard == [
        ("fill", ("first",)), ("filled", ("first",)), ("cancelled", ("second",)),
    ]  # fmt: skip
    # What works says its name too, at each quote until it does not.
    at_three, at_six = hears.working[:3], hears.working[-1]
    assert at_three == [(("first",), D("99.50")), (("second",), D(98)), (("third",), D(97))]
    assert at_six == (("third",), D(97))


def test_one_order_for_two_strategies_gives_each_its_own_name() -> None:
    plans: dict[str, Plan] = {
        "A": {2.0: (asks("a's", 10, sid="A"),)},
        "B": {2.0: (asks("b's", 5, sid="B"), asks("b's other", 7, sid="B"))},
        "C": {2.0: (asks("", 3, sid="C"),)},
    }
    run = through_every_driver(_inputs(plans))
    (fill,) = run.pipeline.fills
    assert fill.quantity == 25
    assert told(run, "A").heard == [("fill", ("a's",)), ("filled", ("a's",))]
    # Two requests on the same terms are one order, which is for both of them.
    both = ("b's", "b's other")
    assert told(run, "B").heard == [("fill", both), ("filled", both)]
    assert told(run, "C").heard == [("fill", ()), ("filled", ())]


def test_the_same_request_twice_is_one_unless_each_has_a_name() -> None:
    twice = through_every_driver(_inputs({SID: {2.0: (asks("", 10), asks("", 10))}}))
    assert [f.quantity for f in twice.pipeline.fills] == [10]
    named = through_every_driver(_inputs({SID: {2.0: (asks("x", 10), asks("y", 10))}}))
    assert [f.quantity for f in named.pipeline.fills] == [20]


def _tight(config: RunConfig) -> RunConfig:
    limits = config.pipeline.risk_limits
    small = replace(limits.order_size, max_quantity=D(50))
    constraints = replace(config.pipeline.allocation_constraints, allow_shorting=False)
    return replace(config, pipeline=replace(
        config.pipeline, risk_limits=replace(limits, order_size=small),
        allocation_constraints=constraints,
    ))  # fmt: skip


@pytest.mark.parametrize(
    "asked",
    [
        pytest.param(asks("too many", 51), id="by risk"),
        pytest.param(asks("a short", -11), id="by allocation"),
        pytest.param(
            Intent(SID, "PAIR", D(1), kind=IntentKind.PACKAGE, tag="a pair",
                   legs=(Leg(SHARE.asset_id, D(60)), Leg(OTHER.asset_id, D(-60)))),
            id="a package",
        ),
        pytest.param(
            Intent(SID, SHARE.asset_id, D(0), kind=IntentKind.CANCEL, tag="a cancel",
                   metadata={"order": "3f1c8a52-5a9f-4a27-9c44-0b7f6c1e2d33"}),
            id="a cancel",
        ),
        pytest.param(
            Intent(SID, SHARE.asset_id, D(5), kind=IntentKind.AMEND, tag="an amendment"),
            id="an amendment",
        ),
    ],
)  # fmt: skip
def test_what_is_refused_is_refused_by_its_name(asked: Intent) -> None:
    class Plain(Hears):
        def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
            quote = event.quote
            if quote.asset_id != SHARE.asset_id:
                return ()
            return [
                replace(i, timestamp=quote.timestamp) for i in self.plan.get(quote.timestamp, ())
            ]

    # Something it may do, so that the run trades: and that is no answer to the other.
    plan = {2.0: (asks("one it may", 10),), 3.0: (asked,)}
    inputs = family(
        [SHARE, OTHER], _quotes(), lambda: Plain(plan), timing=FillTiming.SAME_EVENT,
        subscriptions=("quotes", "fills", "orders"), configure=_tight,
    )  # fmt: skip
    hears = told(through_every_driver(inputs))
    assert hears.heard[2:] == [("rejected", (asked.tag,))]


def test_what_a_ceiling_refuses_is_not_what_it_admits() -> None:
    """Six thousand of ten, and then six more: the first is admitted, and news of it names it."""

    def capped(config: RunConfig) -> RunConfig:
        budget = replace(
            config.pipeline.budget, strategy_budgets={SID: D(10_000)}, enforce_strategy_budgets=True
        )
        return replace(config, pipeline=replace(config.pipeline, budget=budget))

    plan = {2.0: (asks("within", 60), asks("beyond", 61))}
    hears = told(through_every_driver(_inputs({SID: plan}, configure=capped)))
    assert sorted(hears.heard) == [
        ("fill", ("within",)), ("filled", ("within",)), ("rejected", ("beyond",)),
    ]  # fmt: skip


def test_a_childs_fill_names_what_its_parent_is_for() -> None:
    plan = ExecutionPlan(AlgorithmAssignment(TWAP(2, Urgency.neutral()), 4.0, D(1)))
    inputs = _inputs({SID: {2.0: (asks("worked", 10),)}}, execution=plan)
    hears = told(through_every_driver(inputs))
    assert [each for each in hears.heard if each[0] == "child fill"] == [
        ("child fill", ("worked",))
    ] * 2
    assert hears.heard[-1] == ("filled", ("worked",))


def test_a_name_is_kept_while_its_order_works_and_written_only_then() -> None:
    plans = {name: {2.0: (asks(name, 10, at("98")),)} for name in ("", "resting")}
    for name, plan in plans.items():
        paused = _inputs({SID: plan}).paused(6)
        payload = json.loads(serialize(capture(paused.run)))
        pipeline = payload["pipeline"]
        (asked,) = pipeline["allocation"]["contributions"].values()
        assert (pipeline["schema_version"], pipeline["allocation"]["schema_version"]) == (
            (11, 5) if name else (8, 3)
        )
        assert [each.get("tags") for each in asked] == [[name] if name else None]
        again = replay_from(deserialize(serialize(capture_replay(paused))))
        (held,) = again.run.pipeline.allocation.contributions.values()
        assert held == (StrategyContribution(SID, D(10), (name,) if name else ()),)


def test_names_that_say_nothing_are_not_read() -> None:
    paused = _inputs({SID: {2.0: (asks("resting", 10, at("98")),)}}).paused(6)
    allocation = json.loads(serialize(capture(paused.run)))["pipeline"]["allocation"]
    assert allocation_from(allocation).schema_version == 5
    (asked,) = allocation["contributions"].values()
    for wrong in ([], [""]):
        asked[0]["tags"] = wrong
        with pytest.raises(StateDecodeError, match="names requests"):
            allocation_from(allocation)
    del asked[0]["tags"]
    for request in allocation["history"]:
        del request["contributions"][0]["tags"]
    with pytest.raises(StateDecodeError, match="version 5"):
        allocation_from(allocation)
