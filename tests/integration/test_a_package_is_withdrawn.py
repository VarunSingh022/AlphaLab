"""A package waiting for its price is withdrawn by its label, and told of when placed (ADR-0138).

v4.5 gave a package a price to wait for (ADR-0110), and nothing to take it back with: a cancel
naming a leg is refused, since the legs go together, and no cancel named the package
(V45-F101). A strategy was not told either that one placed at the close of an instant was
waiting, nor of its name (V45-F103). And a run saved with one waiting said that v4.4 could go on
with it, which would have filled it at any price (V45-F102).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

from alphalab.backtesting import BacktestEngine
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.common.order_terms import OrderTerms, TimeInForce
from alphalab.execution.policy import FillTiming
from alphalab.market.bar import Bar, TimeFrame
from alphalab.persistence import deserialize, serialize
from alphalab.runtime.run import RunState
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import CancelRefused, Intent, IntentKind, OrderEvent
from alphalab.strategy.protocol import BaseStrategy, StrategyProtocol
from tests.integration.families import SID, book, through_every_driver
from tests.integration.test_a_package_has_a_price import FALLING, A, B, _fills, _inputs, _spread
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
GTC = TimeInForce.GTC
type Asks = Intent | tuple[str, int | None]


class Quotes(BaseStrategy):
    """Asks as its plan says: for a package, or ``(label, n)``, the n-th it heard of, withdrawn."""

    KEEPS = ("seen", "told", "packages")

    def __init__(self, plan: Mapping[int, Sequence[Asks]], sid: str = SID) -> None:
        self.plan, self.sid, self.seen = plan, sid, 0
        self.told: list[list[str]] = []
        self.packages: list[str] = []

    def on_slice(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self.seen += 1
        for asked in self.plan.get(self.seen, ()):
            if isinstance(asked, Intent):
                yield replace(asked, timestamp=event.timestamp, strategy_id=self.sid)
                continue
            label, which = asked
            named = {} if which is None else {"order": self.packages[which]}
            yield Intent(
                self.sid, label, D(0), timestamp=event.timestamp, kind=IntentKind.CANCEL,
                metadata=named,
            )  # fmt: skip

    def on_order(self, context: StrategyContext, event: OrderEvent) -> Iterable[Intent]:
        self.told.append([f"{event.timestamp:g}", event.instrument, event.status, event.reason])
        if event.package_id and event.package_id not in self.packages:
            self.packages.append(event.package_id)
        return ()

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return {name: getattr(self, name) for name in self.KEEPS}

    def restore_state(self, payload: Any, version: int) -> None:
        for name in self.KEEPS:
            setattr(self, name, payload[name])


#: A minute apart, as ``FALLING`` has them: A less B is 2.00, 2.00, 1.75, 1.50, 1.25.
DATA = [
    Bar(each.asset_id, 60.0 * n, *(D(price),) * 4, D(10**6), None, None, TimeFrame.parse("1m"))
    for n, row in enumerate(FALLING, 1)
    for each, price in zip((A, B), row, strict=True)
]


def _given(
    plan: Mapping[int, Sequence[Asks]],
    second: Mapping[int, Sequence[Asks]] | None = None,
    kind: type[Quotes] = Quotes,
) -> tuple[Inputs, dict[str, Quotes]]:
    """The inputs, and the strategies of whichever run was last made of them."""

    plans = {SID: plan} if second is None else {SID: plan, "TWO": second}
    made: dict[str, Quotes] = {}

    def strategies() -> Mapping[str, StrategyProtocol]:
        made.update({sid: kind(held, sid) for sid, held in plans.items()})
        return dict(made)

    return (
        book(
            (A, B), DATA, strategies, capital=dict.fromkeys(plans, D(10**6)),
            subscriptions=("slices", "orders", "fills"), timing=FillTiming.NEXT_EVENT,
        ),
        made,
    )  # fmt: skip


def _once(inputs: Inputs) -> RunState:
    return BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts
    ).run


def test_it_is_withdrawn_whole_by_its_label_and_what_it_held_is_free() -> None:
    inputs, _ = _given({1: [_spread("1.50")], 3: [("A-B", None)], 4: [_spread("1.50", 7)]})
    run = through_every_driver(inputs)
    # It would have traded at the fourth. Only the seven asked for there do, at the fifth.
    assert _fills(run) == [(5, 7, "9.5"), (5, -7, "8.25")]
    ended = [(int(o.quantity), o.status.name) for o in run.pipeline.oms.orders.orders()]
    assert ended == [(100, "CANCELLED")] * 2 + [(7, "FILLED")] * 2
    assert not run.working_orders and not run.pipeline.allocation.contributions


def test_one_at_another_price_takes_its_place_in_the_same_return() -> None:
    inputs, _ = _given({1: [_spread("1.25")], 2: [("A-B", None), _spread("1.50", 40)]})
    assert _fills(through_every_driver(inputs)) == [(4, 40, "9.5"), (4, -40, "8")]


def test_of_two_under_one_label_the_one_it_names_goes() -> None:
    ladder: list[Asks] = [_spread("1.50"), _spread("1.25", 40)]
    for which, left in ((0, (5, 40, "9.5")), (1, (4, 100, "9.5"))):
        inputs, _ = _given({1: ladder, 2: [("A-B", which)]})
        fills = _fills(through_every_driver(inputs))
        assert fills[0] == left and len(fills) == 2


def test_it_is_told_of_as_it_is_placed_with_the_name_to_withdraw_it_by() -> None:
    inputs, made = _given({1: [_spread("1.50")]})
    _once(inputs)
    strategy = made[SID]
    assert strategy.told[:2] == [
        ["60", A.asset_id, "accepted", ""], ["60", B.asset_id, "accepted", ""],
    ]  # fmt: skip
    assert len(strategy.packages) == 1


def test_an_amendment_asked_for_at_an_instant_is_told_of_with_nothing_beside_it() -> None:
    bid = Intent(SID, A.asset_id, D(5), terms=OrderTerms.limit(D(5), GTC))
    better = replace(bid, kind=IntentKind.AMEND, terms=OrderTerms.limit(D(6), GTC))
    for beside in ((), (_spread("0.10"),)):
        inputs, made = _given({1: [bid], 2: [better, *beside]})
        run = _once(inputs)
        first, second = run.pipeline.oms.orders.orders()[:2]
        assert (first.status.name, second.limit_price) == ("CANCELLED", D(6))
        at = [told for told in made[SID].told if told[:3] == ["120", A.asset_id, "accepted"]]
        assert len(at) == 2 + len(beside), "the one that rested, and the one in its place"


class Sees(Quotes):
    """Keeps, at the close of each instant, whether anything it asked for is still working."""

    def on_slice(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        yield from super().on_slice(context, event)
        self.told.append([f"{event.timestamp:g}", "", "working" if context.orders else "none", ""])


def test_ones_own_withdrawal_is_seen_in_ones_orders_and_not_said() -> None:
    """At a venue it is said as well, when the venue has done it (V45-F104)."""

    bid = Intent(SID, A.asset_id, D(5), terms=OrderTerms.limit(D(5), GTC))
    for asked, name in ((bid, A.asset_id), (_spread("1.50"), "A-B")):
        inputs, made = _given({1: [asked], 3: [(name, None)]}, kind=Sees)
        run = _once(inputs)
        assert {o.status.name for o in run.pipeline.oms.orders.orders()} == {"CANCELLED"}
        told = made[SID].told
        assert "cancelled" not in {status for _, _, status, _ in told}
        seen = [status for _, instrument, status, _ in told if not instrument]
        assert seen == ["none", "working", "working", "none", "none"]


def test_what_another_strategy_is_in_as_well_is_not_withdrawn() -> None:
    inputs, made = _given(
        {1: [_spread("1.50", 60)], 2: [("A-B", None)]}, {1: [_spread("1.50", 40)]}
    )
    run = through_every_driver(inputs)
    assert _fills(run) == [(4, 100, "9.5"), (4, -100, "8")]
    (refused,) = [e for e in run.pipeline.strategy.events if isinstance(e, CancelRefused)]
    assert refused.strategy_id == SID and "netted with another strategy's" in refused.reason
    assert any("netted" in reason for _, _, _, reason in made[SID].told)
    assert not any(reason for _, _, _, reason in made["TWO"].told)


class Names(Quotes):
    """Withdraws one by a name no package of its own has."""

    def on_slice(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        yield from super().on_slice(context, event)
        if self.seen == 2 and self.sid == SID:
            yield Intent(
                self.sid, "A-B", D(0), timestamp=event.timestamp, kind=IntentKind.CANCEL,
                metadata={"order": "no such package"},
            )  # fmt: skip


def test_a_name_that_is_none_of_its_packages_is_refused() -> None:
    inputs, made = _given({1: [_spread("1.50")]}, {1: [_spread("1.25", by="TWO")]}, Names)
    run = through_every_driver(inputs)
    (refused,) = [e for e in run.pipeline.strategy.events if isinstance(e, CancelRefused)]
    assert refused.order_id == "no such package"
    assert "no order of that name" in refused.reason
    assert ["120", "A-B", "rejected", refused.reason] in made[SID].told
    assert len(run.pipeline.fills) == 4


def test_a_label_nothing_works_under_asks_for_nothing_and_an_instrument_is_what_it_was() -> None:
    bid = Intent(SID, A.asset_id, D(5), terms=OrderTerms.limit(D(5), GTC))
    inputs, _ = _given(
        {1: [_spread("1.50"), bid], 2: [("ANOTHER", None), (A.asset_id, None)]},
    )
    run = through_every_driver(inputs)
    # The leg in A is refused as it always was, the bid in it is withdrawn, the package trades.
    (refused,) = [e for e in run.pipeline.strategy.events if isinstance(e, CancelRefused)]
    assert "legs are worked and withdrawn only together" in refused.reason
    assert [o.status.name for o in run.pipeline.oms.orders.orders()].count("CANCELLED") == 1
    assert _fills(run) == [(4, 100, "9.5"), (4, -100, "8")]


def test_a_run_saved_while_one_waits_says_that_only_v45_can_go_on_with_it() -> None:
    """v4.4 read the order and not its price, and would have filled the package at any."""

    inputs = _inputs({1: [_spread("1.50")]}, FALLING)

    def version(after: int) -> int:
        payload = deserialize(serialize(capture_replay(inputs.paused(after))))
        return int(payload["run"]["pipeline"]["schema_version"])

    assert [version(after) for after in (1, 3, 5, 7, 9)] == [8, 11, 11, 11, 8]
    market = replace(_spread("1.50"), terms=OrderTerms())
    at_market = _inputs({1: [market]}, FALLING)
    payload = deserialize(serialize(capture_replay(at_market.paused(3))))
    assert payload["run"]["pipeline"]["schema_version"] == 8
