"""S45-30: quote both sides of a share, and wait your turn."""

from __future__ import annotations

import functools
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from functools import partial
from typing import Any

from alphalab.common.order_terms import OrderTerms
from alphalab.core.enums import Side
from alphalab.data.feed import TradeAggressor
from alphalab.execution.charges import (
    BOTH_SIDES,
    Charge,
    ChargeBasis,
    ChargeRate,
    ChargeRole,
    ChargeSchedule,
)
from alphalab.execution.costs import FREE, NoImpact, NoSlippage, NoSpread
from alphalab.execution.latency import ConstantLatency
from alphalab.execution.policy import FillTiming
from alphalab.execution.queue import MarketByOrderQueue, PriceTimeQueue, ProRataQueue
from alphalab.market import BookSide, DepthAction, DepthOrderEvent, Tick
from alphalab.market.depth import DepthInput
from alphalab.runtime.run import RunState
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent, IntentKind
from tests.experiments.experiment import Experiment, Results
from tests.experiments.lab import (
    IDEA,
    Book,
    D,
    Draw,
    bought,
    cash,
    held,
    instance,
    play,
    play_everywhere,
    share,
)

E = Experiment(
    30,
    "Quote both sides of a share, and wait your turn",
    hypothesis="Whoever bids a cent under the middle of a quiet share, and offers a cent over it, "
    "is paid two cents by everyone who cannot wait.",
    rationale="Someone who has to sell now does not ask whether the price is a cent low. But who "
    "knows that it is about to fall sells to the same bid, and does it first.",
    markets=("United States",),
    instruments="One share of fifty dollars, whose every order is published: those that come, "
    "those that leave, and those that trade.",
    data="Simulated: a venue that matches by price and then by time, worked by a script of "
    "orders, cancellations and trades. Most trades are by somebody in a hurry. Some are by "
    "somebody who knows, and take everything at the best price before it moves.",
    conventions=(),
    construction="Two hundred shares bid and two hundred offered, at the best price of each side, "
    "and moved when those move.",
    execution="Each order behind everything that was there when it came, and filled only by what "
    "would have met it there.",
    risk_and_accounting="What it holds is whatever it was sold, until somebody buys it. A venue "
    "pays a fifth of a cent a share to whoever waited.",
    limitations="Nobody in the script changes what he does because of the quotes. In a market "
    "some would.",
)

T0 = 1_750_000_000.0
STOCK = share("QUIET", venue="XSYN")
EACH = 200


@dataclass
class Venue:
    """A matching engine, and the feed of every order it publishes. Prices are in cents."""

    levels: dict[tuple[BookSide, int], list[list[Any]]] = field(default_factory=dict)
    feed: list[DepthInput | Tick] = field(default_factory=list)
    sequence: int = 0

    def rest(self, at: float, side: BookSide, price: int, size: int) -> None:
        name = f"o{self.sequence}"
        self.levels.setdefault((side, price), []).append([name, size])
        self._tell(at, DepthAction.ADD, name, side, price, size)

    def leave(self, at: float, side: BookSide, price: int, place: int) -> None:
        name, size = self.levels[side, price].pop(place)
        self._tell(at, DepthAction.CANCEL, name, side, price, size)

    def trade(self, at: float, hit: BookSide, price: int, size: int) -> None:
        """Takes ``size`` of what rests at ``price``, the first there first."""

        queue = self.levels[hit, price]
        while queue and size > 0:
            name, resting = queue[0]
            taken = min(resting, size)
            size -= taken
            if taken == resting:
                queue.pop(0)
            else:
                queue[0][1] = resting - taken
            self._tell(at, DepthAction.EXECUTE, name, hit, price, taken)

    def size(self, side: BookSide, price: int) -> int:
        return sum(size for _, size in self.levels.get((side, price), []))

    def _tell(
        self, at: float, action: DepthAction, name: str, side: BookSide, price: int, size: int
    ) -> None:
        self.sequence += 1
        cents, shares = D(price) / 100, D(size)
        if action is DepthAction.EXECUTE:
            seller = side is BookSide.BID
            who = TradeAggressor.SELLER if seller else TradeAggressor.BUYER
            self.feed.append(Tick(STOCK.asset_id, at, cents, shares, f"T{self.sequence}", "XSYN",
                                  "USD", who))  # fmt: skip
        self.feed.append(DepthOrderEvent(
            STOCK.asset_id, at, self.sequence, action, name, side, cents, shares, "XSYN", "USD"
        ))  # fmt: skip


@functools.cache
def tape(
    seed: int = 30, *, steps: int = 1500, knows: float = 0.02
) -> tuple[DepthInput | Tick, ...]:
    """Five messages a second. ``knows`` is how often one is from somebody who knows: everything
    at the best price goes, and the price with it."""

    draw, venue, middle = Draw(seed), Venue(), 5000
    sides = (BookSide.BID, BookSide.ASK)

    def at_level(side: BookSide, away: int) -> int:
        return middle - away if side is BookSide.BID else middle + away

    def order(at: float, side: BookSide, away: int) -> None:
        venue.rest(at, side, at_level(side, away), 100 * (1 + int(6 * draw.unit())))

    for away in (3, 2, 1):
        for side in sides:
            for _ in range(5):
                order(T0, side, away)
    for step in range(1, steps):
        at, chance = T0 + step / 5, draw.unit()
        side = draw.pick(sides)
        best = at_level(side, 1)
        if chance < knows:
            venue.trade(at, side, best, venue.size(side, best))
            middle += -1 if side is BookSide.BID else 1
            # The book closes up behind the price: what was a level deep is now the best.
            other = BookSide.ASK if side is BookSide.BID else BookSide.BID
            for _ in range(4):
                order(at + 0.05, other, 1)
            for _ in range(4):
                order(at + 0.05, side, 3)
        elif chance < knows + 0.10 and venue.size(side, best) > 800:
            venue.trade(at, side, best, 100 * (1 + int(4 * draw.unit())))
        elif chance < 0.45:
            away = draw.pick((1, 1, 1, 2, 2, 3))
            queue = venue.levels.get((side, at_level(side, away)), [])
            if len(queue) > 3:
                venue.leave(at, side, at_level(side, away), int(draw.unit() * len(queue)))
        elif venue.size(side, best) < 3000:
            order(at, side, draw.pick((1, 1, 1, 2, 2, 3)))
    return tuple(venue.feed)


class Quotes(KeepsState):
    """Bids for two hundred at the best bid and offers two hundred at the best offer.

    It moves a quote only when the best price does, so that it keeps its place.

    Args:
        most: How many shares it will be long or short of before it stops adding to them.
        leans: Whether it quotes a cent further away on the side that would add to what it holds.
    """

    KEEPS = ("middles",)

    def __init__(self, *, most: int = 100_000, leans: bool = False) -> None:
        self.most, self.leans = most, leans
        #: The middle whenever it moved, to say after what a trade was worth.
        self.middles: list[tuple[float, Decimal]] = []

    def on_depth(self, context: Any, event: Any) -> Iterable[Intent]:
        book = getattr(event, "book", None)
        if book is None or not book.bids or not book.asks:
            return ()
        now = event.timestamp
        best = {Side.BUY: book.bids[0].price, Side.SELL: book.asks[0].price}
        middle = (best[Side.BUY] + best[Side.SELL]) / 2
        if not self.middles or self.middles[-1][1] != middle:
            self.middles.append((now, middle))
        owned = context.holdings.quantity(STOCK.asset_id)
        working = {own.quantity > 0: own for own in context.orders.for_asset(STOCK.asset_id)}
        asked: list[Intent] = []
        for side, sign in ((Side.BUY, 1), (Side.SELL, -1)):
            price: Decimal | None = best[side]
            if sign * owned >= self.most:
                price = None
            elif self.leans and sign * owned >= 2 * EACH:
                price = best[side] - sign * D("0.01")
            own = working.get(side is Side.BUY)
            if own is not None and own.order.limit_price != price:
                asked.append(Intent(
                    IDEA, STOCK.asset_id, D(0), timestamp=now, kind=IntentKind.CANCEL,
                    metadata={"order": own.order_id},
                ))  # fmt: skip
                own = None
            if own is None and price is not None:
                asked.append(Intent(IDEA, STOCK.asset_id, D(sign * EACH), timestamp=now,
                                    terms=OrderTerms.limit(price)))  # fmt: skip
        return asked


def book_of(
    seen: tuple[DepthInput | Tick, ...], *, queue: Any = None, rebate: bool = False,
    late: float = 0.0,
) -> Book:  # fmt: skip
    """``rebate`` is what the venue pays a share to whoever waited. ``late`` is how many seconds
    an order is on its way."""

    charges = ChargeSchedule((
        Charge("rebate", ChargeBasis.UNIT, (ChargeRate(D("-0.002")),), BOTH_SIDES,
               role=ChargeRole.COMMISSION, passive=True),
    )).costs(spread=NoSpread(), slippage=NoSlippage(), impact=NoImpact())  # fmt: skip
    return Book(
        [STOCK], seen, cash=D(5_000_000), timing=FillTiming.NEXT_EVENT, queue=queue,
        costs=charges if rebate else FREE,
        latency=ConstantLatency(late) if late else None,
    )  # fmt: skip


def quoted(
    seen: tuple[DepthInput | Tick, ...], *, everywhere: bool = False, most: int = 100_000,
    leans: bool = False, **book: Any,
) -> RunState:  # fmt: skip
    go = play_everywhere if everywhere else play
    return go(book_of(seen, **book), partial(Quotes, most=most, leans=leans), "depth")


def _told(run: RunState) -> dict[str, object]:
    """What it earned at the last middle; and a second, and ten, after each trade, how far the
    middle had gone for it, in cents a share."""

    middles: list[tuple[float, Decimal]] = instance(run, IDEA).middles
    last = middles[-1][1]
    fills = bought(run, STOCK)
    earned = cash(run) - 5_000_000 + held(run, STOCK) * last

    def middle_at(when: float) -> Decimal:
        return [middle for stamp, middle in middles if stamp <= when][-1]

    after = {}
    shares = sum((abs(units) for _, units, _, _ in fills), D(0))
    for seconds in (1, 10):
        gone = sum(
            (units * (middle_at(stamp + seconds) - price) for stamp, units, price, _ in fills), D(0)
        )
        after[f"{seconds} s"] = round(float(100 * gone / shares), 2) if shares else 0.0
    return {"earned, dollars": earned, "shares traded": shares,
            "a share was worth this much more than it paid, in cents, after": after}  # fmt: skip


TAPES = (30, 31, 32)


def _together(runs: list[RunState]) -> dict[str, object]:
    """:func:`_told` of each tape, added up; and how many shares it was ever long or short of."""

    told = [_told(run) for run in runs]
    after: dict[str, float] = {}
    shares = [float(str(each["shares traded"])) for each in told]
    for seconds in ("1 s", "10 s"):
        gone = [each["a share was worth this much more than it paid, in cents, after"][seconds]  # type: ignore[index]
                for each in told]  # fmt: skip
        whole = sum(shares) or 1.0
        after[seconds] = round(sum(a * b for a, b in zip(gone, shares, strict=True)) / whole, 2)
    most = D(0)
    for run in runs:
        owned = D(0)
        for _, units, _, _ in bought(run, STOCK):
            owned += units
            most = max(most, abs(owned))
    return {
        "earned, dollars": round(float(sum(D(str(each["earned, dollars"])) for each in told)), 2),
        "shares traded": round(sum(shares)),
        "a share was worth this much more than it paid, in cents, after": after,
        "the most it held, shares": round(most),
    }


@E.iteration(
    why="The bid is at 49.99 and the offer at 50.01, and every sale at the bid could have been to "
    "us. Two cents a share, all day.",
    changed="Two hundred bid and two hundred offered at the best prices, each filled by the first "
    "trade at its price, over three tapes of five minutes.",
    remains="There were two thousand shares at the bid before it came.",
)
def test_1_every_sale_could_have_been_to_us() -> Results:
    return _together([quoted(tape(seed)) for seed in TAPES])


@E.iteration(
    why="A venue fills who came first. What fills an order at the back is what takes everything "
    "in front of it, and that is a trade by somebody who knows.",
    changed="Each order behind every one that was at its price when it came, which the tape "
    "names; brought forward by each that leaves, and by none that leaves behind it.",
    remains="It holds whatever it is sold, and nobody has been paid for waiting.",
)
def test_2_the_back_of_the_queue() -> Results:
    told = _together([quoted(tape(seed), queue=MarketByOrderQueue()) for seed in TAPES])
    # And what would have been said of it by how much was shown at the price, and not by whom.
    shown = _together([quoted(tape(seed), queue=PriceTimeQueue()) for seed in TAPES])
    return {"by every order": told, "by what was shown": shown}


@E.iteration(
    why="Whoever is long a thousand shares wants to sell the next one more than to buy it. And "
    "the venue pays a fifth of a cent to whoever waited, a tenth of what is earned here.",
    changed="No more than six hundred either way; or a cent further off on the side that would "
    "add to four hundred; each with the venue's payment, and the cash held to every trade by hand.",
    remains="Its orders are at the venue the moment it thinks of them.",
)
def test_3_what_it_was_left_with() -> Results:
    table = {}
    for name, more in (("as it comes", {}), ("no more than six hundred", {"most": 600}),
                       ("leaning", {"leans": True})):  # fmt: skip
        runs = []
        for seed in TAPES:
            run = quoted(tape(seed), queue=MarketByOrderQueue(), rebate=True, **more)
            runs.append(run)
            by_hand = sum((-units * price + D("0.002") * abs(units)
                           for _, units, price, _ in bought(run, STOCK)), D(0))  # fmt: skip
            assert abs(cash(run) - 5_000_000 - by_hand) <= D("0.005") * len(run.pipeline.fills)
        table[name] = _together(runs)
    return table


@E.iteration(
    why="The price moves, and the quote that was right is there until the message that takes it "
    "away arrives. Somebody is always nearer.",
    changed="Every order a quarter of a second on its way, and a second; on tapes where one "
    "message in fifty is from somebody who knows, and where three are.",
    remains="One size, one rule for when to move, and one venue.",
)
def test_4_a_quarter_of_a_second() -> Results:
    table = {}
    for knows in (0.02, 0.06):
        for late in (0.0, 0.25, 1.0):
            runs = [
                quoted(tape(seed, knows=knows), queue=MarketByOrderQueue(), rebate=True,
                       leans=True, late=late)
                for seed in TAPES[:2]
            ]  # fmt: skip
            table[f"{knows:.0%} know, orders {late} s on their way"] = _together(runs)
    return table


@E.iteration(
    why="A venue that divides each trade among everyone at the price is another game with the "
    "same book. And five minutes of it are not a day.",
    changed="The same quotes on a venue that fills by size and not by time, and where nothing is "
    "ahead; four more tapes of each; and one through every driver, stopped with its orders in the "
    "queue and gone on with from the same places.",
    remains="What this earns in a market is decided by who else is quoting, and none of them is "
    "here.",
)
def test_5_other_venues_and_other_days() -> Results:
    table = {}
    for name, queue in (("by time", MarketByOrderQueue()), ("by size", ProRataQueue()),
                        ("first in line", None)):  # fmt: skip
        runs = [quoted(tape(seed), queue=queue, rebate=True, leans=True) for seed in (33, 34, 35)]
        table[name] = _together(runs)
    short = tape(36, steps=500)
    run = quoted(short, queue=MarketByOrderQueue(), rebate=True, leans=True, everywhere=True)
    return {**table, "through every driver, a hundred seconds": _told(run)}
