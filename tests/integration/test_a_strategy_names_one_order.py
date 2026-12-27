"""A strategy withdraws or amends one of several orders it has in an instrument (V44-F63).

``IntentKind.CANCEL`` withdrew every order a strategy had working in an instrument, and
``IntentKind.AMEND`` changed the one it had. So a market maker with three bids could move
the nearest only by withdrawing all three, and each came back at the end of its queue; and
a strategy that gave up on an entry withdrew the stop under what it held. ``metadata["order"]``
names one (ADR-0099), by the id ``on_order`` and ``context.orders`` give it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from decimal import Decimal
from typing import Any

import pytest

from alphalab.broker.lifecycle import VenueEvent
from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
from alphalab.core.lifecycle import ExecutionEventKind as Kind
from alphalab.data.feed import TradeAggressor
from alphalab.execution.policy import FillTiming
from alphalab.execution.queue import PriceTimeQueue
from alphalab.market.quote import Quote
from alphalab.market.tick import Tick
from alphalab.runtime.broker_routing import broker_order_id_for
from alphalab.runtime.live import LiveSession
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import (
    AmendRefused,
    CancelRefused,
    Intent,
    IntentKind,
    OrderEvent,
)
from alphalab.strategy.exceptions import InvalidIntentError
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.validation import validate_intent
from tests.integration import test_a_session_hears_its_venue as venues
from tests.integration.families import SID, book, family, through_every_driver
from tests.integration.harness import equity
from tests.integration.test_alternatives_at_a_venue import sent

D = Decimal
GTC = TimeInForce.GTC
SHARE = equity("SHRE")
Asks = Callable[["Maker", StrategyContext, float], Iterable[Intent]]


def bid(price: int, one_of: str | None = None) -> OrderTerms:
    return OrderTerms.limit(D(price), GTC, one_of=one_of)


def shown(at: float, bid: int, size: int = 100) -> Quote:
    return Quote(SHARE.asset_id, at, D(bid), D(bid) + 3, D(size), D(size), "X", "USD")


def sold(at: float, price: int, size: int) -> Tick:
    return Tick(SHARE.asset_id, at, D(price), D(size), f"P{at}", "X", "USD", TradeAggressor.SELLER)


class Maker(BaseStrategy):
    """Places ``orders`` at the first quote and does what it is given to at a later one."""

    def __init__(
        self, orders: Iterable[tuple[int, OrderTerms]], then: dict[float, Asks], sid: str = SID
    ) -> None:
        self.orders, self.then, self.sid = tuple(orders), then, sid
        self.ids: list[str] = []
        self.heard: list[tuple[float, str, str]] = []

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.quote.timestamp
        if at in self.then:
            return tuple(self.then[at](self, context, at))
        if at != 2.0:
            return ()
        return tuple(
            Intent(self.sid, SHARE.asset_id, D(units), timestamp=at, terms=terms)
            for units, terms in self.orders
        )

    def on_order(self, context: StrategyContext, event: OrderEvent) -> Iterable[Intent]:
        if event.order_id not in self.ids:
            self.ids.append(event.order_id)
        self.heard.append((event.timestamp, event.status, event.reason))
        return ()

    def asks(self, kind: IntentKind, at: float, named: Any, units: int = 0,
             terms: OrderTerms = MARKET) -> Intent:  # fmt: skip
        return Intent(
            self.sid, SHARE.asset_id, D(units), timestamp=at, terms=terms, kind=kind,
            metadata={"order": named},
        )  # fmt: skip

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return list(self.ids)

    def restore_state(self, payload: Any, version: int) -> None:
        self.ids = list(payload)


def ran(orders: Iterable[tuple[int, OrderTerms]], then: dict[float, Asks], data: list[Any],
        **given: Any) -> tuple[Maker, Any]:  # fmt: skip
    """The strategy after its run and that run, which every driver has had to one result."""

    kept: list[Maker] = []

    def make() -> Maker:
        kept.append(Maker(orders, then))
        return kept[-1]

    settings = {"subscriptions": ("quotes", "ticks", "fills", "orders"),
                "timing": FillTiming.NEXT_EVENT, **given}  # fmt: skip
    inputs = family([SHARE], data, make, **settings)
    whole = inputs.uninterrupted()
    strategy = kept[-1]
    assert whole.run.strategy_failures == ()
    if len(whole.run.pipeline.fills):
        through_every_driver(inputs)
    return strategy, whole.run


def working(run: Any) -> list[Decimal]:
    return [order.limit_price for order in run.pipeline.oms.orders.orders() if order.is_open]


def refused(run: Any, kind: type) -> list[Any]:
    return [each for each in run.pipeline.strategy.events if isinstance(each, kind)]


LADDER = [(10, bid(99)), (10, bid(98)), (10, bid(97))]


def test_one_bid_of_a_ladder_is_withdrawn_and_the_others_keep_their_places() -> None:
    """A hundred bid 98 before it and sixty since: of a hundred and ten sold, ten are its own."""

    def drops(it: Maker, context: StrategyContext, at: float) -> Iterable[Intent]:
        nearest = next(s for s in context.orders if s.order.limit_price == 99)
        assert nearest.order_id == it.ids[0]
        return (it.asks(IntentKind.CANCEL, at, nearest.order_id),)

    def replaces(it: Maker, context: StrategyContext, at: float) -> Iterable[Intent]:
        kept = [
            Intent(SID, SHARE.asset_id, D(units), timestamp=at, terms=terms)
            for units, terms in LADDER[1:]
        ]
        return (Intent(SID, SHARE.asset_id, D(0), timestamp=at, kind=IntentKind.CANCEL), *kept)

    data = [shown(2.0, 98), shown(3.0, 98), shown(4.0, 98, 160), sold(5.0, 98, 110), shown(6.0, 97)]
    strategy, run = ran(LADDER, {4.0: drops}, data, queue=PriceTimeQueue())
    assert [(f.filled_at, f.quantity, f.price) for f in run.pipeline.fills] == [(5.0, 10, 98)]
    assert working(run) == [97] and strategy.heard.count((4.0, "cancelled", "")) == 1
    # What it had to do before: withdraw them all, and rejoin behind the hundred and sixty.
    _, run = ran(LADDER, {4.0: replaces}, data, queue=PriceTimeQueue())
    assert not run.pipeline.fills and working(run) == [98, 97]


def test_an_entry_is_given_up_and_the_stop_under_what_is_held_stays() -> None:
    """Ten held, guarded; ten more bid for beside a breakout's; and only those are withdrawn."""

    guard = OrderTerms.stop(D(90), GTC, one_of="exit")
    out = OrderTerms.limit(D(120), GTC, one_of="exit")
    more = [(10, bid(97, "more")), (10, OrderTerms.stop(D(110), GTC, one_of="more"))]

    def give_up(it: Maker, context: StrategyContext, at: float) -> Iterable[Intent]:
        return tuple(
            it.asks(IntentKind.CANCEL, at, share.order_id)
            for share in context.orders.for_asset(SHARE.asset_id)
            if share.one_of == "more"
        )

    data = [shown(2.0, 100), shown(3.0, 100), shown(4.0, 100), shown(5.0, 112), shown(6.0, 89)]
    strategy, run = ran([(10, MARKET), (-10, out), (-10, guard), *more], {4.0: give_up}, data)
    traded = [(fill.filled_at, fill.side.value) for fill in run.pipeline.fills]
    assert traded == [(3.0, "buy"), (6.0, "sell")]
    assert strategy.heard.count((4.0, "cancelled", "")) == 2


def test_one_bid_of_a_ladder_is_moved_and_one_made_smaller_in_its_place() -> None:
    def moves(it: Maker, context: StrategyContext, at: float) -> Iterable[Intent]:
        return (
            it.asks(IntentKind.AMEND, at, it.ids[1], 10, bid(96)),
            it.asks(IntentKind.AMEND, at, it.ids[2], 4, bid(97)),
        )

    data = [shown(at, 100) for at in (2.0, 3.0, 4.0, 5.0)]
    _, run = ran(LADDER, {4.0: moves}, data)
    orders = [(o.limit_price, o.quantity) for o in run.pipeline.oms.orders.orders() if o.is_open]
    assert orders == [(99, 10), (97, 4), (96, 10)]
    assert not refused(run, AmendRefused)


def test_without_a_name_a_cancel_withdraws_them_all_and_an_amend_is_refused() -> None:
    def all_of_them(it: Maker, context: StrategyContext, at: float) -> Iterable[Intent]:
        return (Intent(SID, SHARE.asset_id, D(0), timestamp=at, kind=IntentKind.CANCEL),)

    def one_of_them(it: Maker, context: StrategyContext, at: float) -> Iterable[Intent]:
        moved = Intent(
            SID, SHARE.asset_id, D(10), timestamp=at, kind=IntentKind.AMEND, terms=bid(96)
        )
        return (moved,)

    data = [shown(at, 100) for at in (2.0, 3.0, 4.0, 5.0)]
    assert working(ran(LADDER, {4.0: all_of_them}, data)[1]) == []
    _, run = ran(LADDER, {4.0: one_of_them}, data)
    assert working(run) == [99, 98, 97]
    assert "it has 3: 3 of them LIMIT, GTC" in refused(run, AmendRefused)[0].reason


GONE = "The strategy has no order of that name working in the instrument."


@pytest.mark.parametrize("name", ["another", "ended", "elsewhere"])
def test_a_name_that_is_not_working_is_refused_and_told_once(name: str) -> None:
    """Never another order in its place: an id unknown, one ended, or one of another share."""

    other = equity("OTHR")

    def tries(it: Maker, context: StrategyContext, at: float) -> Iterable[Intent]:
        named = {"another": "7f6d", "ended": it.ids[0], "elsewhere": it.ids[1]}[name]
        asset = other.asset_id if name == "elsewhere" else SHARE.asset_id
        return tuple(
            Intent(SID, asset, D(units), timestamp=at, kind=kind, terms=terms,
                   metadata={"order": named})
            for kind, units, terms in (
                (IntentKind.CANCEL, 0, MARKET), (IntentKind.AMEND, 5, bid(96)),
            )
        )  # fmt: skip

    data = [shown(at, 100) for at in (2.0, 3.0, 4.0, 5.0)]
    kept: list[Maker] = []

    def make() -> Maker:
        kept.append(Maker([(5, MARKET), *LADDER], {4.0: tries}))
        return kept[-1]

    inputs = family([SHARE, other], data, make, subscriptions=("quotes", "fills", "orders"),
                    timing=FillTiming.NEXT_EVENT)  # fmt: skip
    run = inputs.uninterrupted().run
    assert working(run) == [99, 98, 97]
    (cancel,), (amend,) = refused(run, CancelRefused), refused(run, AmendRefused)
    assert cancel.reason == amend.reason == GONE
    assert cancel.order_id == ("7f6d" if name == "another" else kept[-1].ids[name != "ended"])
    assert kept[-1].heard.count((4.0, "rejected", GONE)) == 2
    through_every_driver(inputs)


def test_another_strategys_order_is_not_its_to_name() -> None:
    kept: dict[str, Maker] = {}

    def takes(it: Maker, context: StrategyContext, at: float) -> Iterable[Intent]:
        return (it.asks(IntentKind.CANCEL, at, kept["B"].ids[0]),)

    def make() -> dict[str, Maker]:
        kept.update({"A": Maker([(10, bid(99))], {4.0: takes}, "A"),
                     "B": Maker([(10, bid(98))], {}, "B")})  # fmt: skip
        return dict(kept)

    inputs = book([SHARE], [shown(at, 100) for at in (2.0, 3.0, 4.0, 5.0)], make,
                  capital={"A": D(50_000), "B": D(50_000)}, timing=FillTiming.NEXT_EVENT,
                  subscriptions=("quotes", "orders"))  # fmt: skip
    run = inputs.uninterrupted().run
    assert working(run) == [99, 98] and refused(run, CancelRefused)[0].reason == GONE


def test_one_netted_with_anothers_is_left_and_the_strategys_own_is_withdrawn() -> None:
    """Refused for the one it names, and not for another it might have named."""

    kept: dict[str, Maker] = {}

    def both(it: Maker, context: StrategyContext, at: float) -> Iterable[Intent]:
        shared, own = it.ids
        return (it.asks(IntentKind.CANCEL, at, shared), it.asks(IntentKind.CANCEL, at, own),
                it.asks(IntentKind.AMEND, at, shared, 5, bid(99)))  # fmt: skip

    def make() -> dict[str, Maker]:
        kept.update({"A": Maker(LADDER[:2], {4.0: both}, "A"),
                     "B": Maker(LADDER[:1], {}, "B")})  # fmt: skip
        return dict(kept)

    inputs = book([SHARE], [shown(at, 100) for at in (2.0, 3.0, 4.0, 5.0)], make,
                  capital={"A": D(50_000), "B": D(50_000)}, timing=FillTiming.NEXT_EVENT,
                  subscriptions=("quotes", "orders"))  # fmt: skip
    run = inputs.uninterrupted().run
    assert working(run) == [99]
    assert [each.order_id for each in refused(run, CancelRefused)] == [kept["A"].ids[0]]
    assert "netted" in refused(run, AmendRefused)[0].reason


@pytest.mark.parametrize("named", ["", None, 5])
@pytest.mark.parametrize("kind", [IntentKind.CANCEL, IntentKind.AMEND])
def test_an_order_is_named_by_its_id(kind: IntentKind, named: Any) -> None:
    units = D(0) if kind is IntentKind.CANCEL else D(1)
    intent = Intent("S", "X", units, kind=kind, metadata={"order": named})
    with pytest.raises(InvalidIntentError, match="named by its id"):
        validate_intent(intent)


# --------------------------------------------------------------------------- #
# At a venue
# --------------------------------------------------------------------------- #


class Quoter(venues.Tells):
    """Three bids; the middle one withdrawn and the last moved."""

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.quote.timestamp
        if at == 2.0:
            return tuple(self.asks(units, at, terms) for units, terms in LADDER)
        if at != 4.0:
            return ()
        middle, last = (s.order_id for s in context.orders if s.order.limit_price in (98, 97))
        share = venues.SHARE.asset_id
        return (
            Intent("S", share, D(0), timestamp=at, kind=IntentKind.CANCEL,
                   metadata={"order": middle}),
            Intent("S", share, D(10), timestamp=at, kind=IntentKind.AMEND, terms=bid(96),
                   metadata={"order": last}),
        )  # fmt: skip


def test_a_venue_is_asked_for_the_order_that_was_named() -> None:
    strategy, venue = Quoter("S"), venues.Street()
    state = venues.opened((strategy,), venue)
    for at in (2.0, 3.0, 4.0):
        state, _ = venues.seen(state, venue, at, "100")
    first, middle, last = state.run.working_orders
    assert [sent(venue, each) for each in (first, middle, last)] == [
        ["submit"], ["submit", "cancel"], ["submit", "replace"]
    ]  # fmt: skip
    # What a venue was last asked for is a note for an order that is one of several.
    assert "asked_quantity" not in state.run.pipeline.oms.orders.find(last.order_id).metadata
    done = VenueEvent(Kind.ORDER_CANCELLED, 4.4, broker_order_id_for(middle))
    state, _ = venues.seen(state, venue, 5.0, "100", [done])
    assert [order.limit_price for order in state.run.working_orders] == [99, 97]
    assert LiveSession.route_working_orders(state, venue, 5.5)[2] == ()
