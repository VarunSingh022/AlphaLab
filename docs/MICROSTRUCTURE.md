# Microstructure: depth, the book and the queue

Since v4.3 (ADR-0070, WS-17) a run can be fed the book below the top: L2
snapshots and level updates, or L3 order events. They replay into the run's
book, a strategy that asks for it reads it, and passive orders queue behind
what it displays. This guide shows each part as code that runs -- every block
below runs, in order, in `tests/regression/test_microstructure_guide_runs.py` --
with the recipes for pegged and trailing orders, which AlphaLab keeps as strategy
logic (GAP-52), a bracket, whose two exits are alternatives (section 5, v4.4), an
order that takes one displayed price after another (section 6, v4.4), and a place in
the queue kept order by order (section 7, v4.4).

What is not here: native pegged orders, and any venue's matching rules -- each
named in ADR-0070's known limitations.

## 1. Depth records and the book they build

Three records carry depth: `DepthSnapshot` replaces an asset's book,
`DepthUpdate` changes levels together under one sequence number, and
`DepthOrderEvent` adds, modifies, cancels or executes one order. `replay_depth`
applies one and refuses what would leave a book the feed never showed.

```python
from decimal import Decimal as D

from alphalab.market import (
    BookSide,
    DepthAction,
    DepthOrderEvent,
    DepthSnapshot,
    DepthUpdate,
    LevelChange,
    MarketValidationError,
    OrderBookLevel,
    replay_depth,
    top_of_book,
)

snapshot = DepthSnapshot(
    "ACME",
    1.0,
    1,
    bids=(OrderBookLevel(D("99.9"), D(500), 4), OrderBookLevel(D("99.8"), D(700), 5)),
    asks=(OrderBookLevel(D("100.1"), D(400), 3),),
    venue="XSYN",
    currency="USD",
)
book, _ = replay_depth(None, None, snapshot)
update = DepthUpdate(
    "ACME",
    2.0,
    2,
    (
        LevelChange(BookSide.ASK, D("100.1"), D(0)),  # the best ask taken out
        LevelChange(BookSide.ASK, D("100.2"), D(600), 4),  # the next one shown
    ),
    venue="XSYN",
    currency="USD",
)
book, _ = replay_depth(book, None, update)
quote = top_of_book(book, "XSYN", "USD")
assert (quote.bid, quote.ask) == (D("99.9"), D("100.2"))

try:
    replay_depth(book, None, DepthUpdate("ACME", 3.0, 2, (), "XSYN", "USD"))
except MarketValidationError as refused:
    assert "sequence went from 2 to 2" in str(refused)

orders = None
l3_book = None
for sequence, (action, order_id, size) in enumerate(
    [(DepthAction.ADD, "a", 300), (DepthAction.ADD, "b", 200), (DepthAction.EXECUTE, "a", 100)],
    start=1,
):
    event = DepthOrderEvent(
        "L3CO",
        float(sequence),
        sequence,
        action,
        order_id,
        BookSide.BID,
        D("50.0"),
        D(size),
        "XSYN",
        "USD",
    )
    l3_book, orders = replay_depth(l3_book, orders, event)
assert (l3_book.bids[0].size, l3_book.bids[0].orders) == (D(400), 2)
```

In a run, `publish_record` replays each depth record through
`MarketEngine.publish_depth`. A book with both sides is published as a
`DepthReceived`: a quote -- the top of the book -- carrying the whole book, so
the mark, the price gate, the fill policies and the queue models read it as
they read any quote. A book with an empty side is published as a
`BookUpdated`, which marks and fills nothing.

## 2. Reading a depth table

A table of depth is read through the columns the caller states, as trade
prints are: nothing is detected from a header.

```python
from alphalab.data.csv_source import read_delimited
from alphalab.data.time import TimestampFormat
from alphalab.market import DepthColumns, read_depth_updates

table = read_delimited(
    "time,seq,side,price,size\n"
    "1.0,1,B,99.9,500\n1.0,1,S,100.1,400\n"  # one packet: both rows, sequence 1
    "2.0,2,S,100.1,250\n",
    None,
)
columns = DepthColumns(
    "time", "seq", "side", "price", "size", side_codes={"B": BookSide.BID, "S": BookSide.ASK}
)
updates = read_depth_updates(
    table,
    columns,
    asset_id="ACME",
    venue="XSYN",
    currency="USD",
    timestamp_format=TimestampFormat.EPOCH_SECONDS,
)
assert [(u.sequence, len(u.changes)) for u in updates] == [(1, 2), (2, 1)]
```

`OrderEventColumns` and `read_depth_order_events` read an L3 table alike.

**A feed stamped to the nanosecond** (v4.4, ADR-0092). A float of Unix seconds tells
moments apart when they are about 240 nanoseconds from each other today, so a run of
faster stamps would come out at one instant. An exact format reads each stamp as an
`Instant`: a whole count of nanoseconds, which is still a number of seconds to
everything that takes one.

```python
stamped = read_delimited(
    "time,seq,side,price,size\n"
    "1700000000000000040,1,B,99.9,500\n"
    "1700000000000000090,2,S,100.1,400\n",
    None,
)
exact = read_depth_updates(
    stamped,
    columns,
    asset_id="ACME",
    venue="XSYN",
    currency="USD",
    timestamp_format=TimestampFormat.EPOCH_NANOSECONDS,
)
first, second = (update.timestamp for update in exact)
assert (str(first), str(second)) == ("1700000000000000040ns", "1700000000000000090ns")
assert first < second and float(first) == float(second)  # two instants, one float
```

Every instant the run derives from them is counted too: an order's, a fill's, a latency's
arrival, a place in the queue. Nothing is counted that was not supplied so, and a table
read with `EPOCH_SECONDS` is the table it always was. `merge_records` puts several
feeds in one order by time, and refuses a float that was rounded beside instants that
count: which came first would be an accident. `restamp_records` restates records already
held as floats, by a rule you state.

## 3. A strategy that reads the book

A strategy subscribes to `depth` and defines `on_depth`
(`DepthStrategyProtocol`). Depth reaches that hook and no other: `on_quote`
never receives a book, and a strategy without the hook is never handed one.
`context.market.book(asset_id)` reads the book at any event.

```python
from alphalab.backtesting import BacktestEngine, MarketDataset
from alphalab.common.order_terms import OrderTerms
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lab import cash_account_limits, run_config
from alphalab.market.quote import Quote
from alphalab.strategy import BaseStrategy, Intent, IntentKind, context_factory
from alphalab.strategy.context import DiscardingLogger, FixedClock
from alphalab.strategy.runtime import create_runtime, start_strategy

ACME = InstrumentRecord("ACME", AssetType.EQUITY, "XSYN", "USD")
REGISTRY = register_instruments(InstrumentRegistry(), (ACME,))
CASH = D("100000.00")


def backtest(strategy, inputs, subscriptions, queue=None, policy=None):
    """One strategy over ``inputs``, every fill at the event that allows it."""

    config = run_config(
        account="ACC",
        currency="USD",
        cash=CASH,
        strategies={"S": CASH},
        cash_buffer=D(0),
        limits=cash_account_limits(CASH, units=D(10000), zone="UTC"),
        shorting=True,
        whole_units=True,
        commission=PerShareCommission(D(0)),
        instruments=REGISTRY,
        fill_timing=FillTiming.SAME_EVENT,
        fill_policy=ImmediateFill() if policy is None else policy,
        seed=1,
        start=0.0,
    )
    state = start_strategy(
        create_runtime(), "S", strategy, config={}, subscriptions=set(subscriptions), at=0.0
    )
    contexts = context_factory(FixedClock(0.0), DiscardingLogger())
    dataset = MarketDataset.of("guide", inputs)
    return BacktestEngine.run(config, dataset, state, contexts, queue=queue)


def depth(at, sequence, bid, bid_size, ask, ask_size):
    """A one-level-a-side book for ACME."""

    return DepthSnapshot(
        ACME.asset_id,
        at,
        sequence,
        (OrderBookLevel(D(bid), D(bid_size), 1),),
        (OrderBookLevel(D(ask), D(ask_size), 1),),
        "XSYN",
        "USD",
    )


class ReadsTheBook(BaseStrategy):
    def __init__(self):
        self.spreads = []

    def on_depth(self, context, event):
        book = context.market.book(ACME.asset_id)
        self.spreads.append(book.asks[0].price - book.bids[0].price)
        return ()


reader = ReadsTheBook()
backtest(
    reader,
    [depth(1.0, 1, "99.9", 500, "100.1", 400), depth(2.0, 2, "99.95", 300, "100.05", 200)],
    {"depth"},
)
assert reader.spreads == [D("0.2"), D("0.10")]
```

**What changed the book** comes with it (v4.4, ADR-0100). `event.record` is the depth record
the feed sent, and an order-by-order feed names the order. A bid that shrinks by a hundred was
sold to or was withdrawn, and the book shows the same either way:
`context.market.feed_orders(asset_id)` is every order the feed has resting there, by its id.

```python
class ReadsTheOrders(BaseStrategy):
    def __init__(self):
        self.gone = []

    def on_depth(self, context, event):
        change = event.record
        if change.action in (DepthAction.CANCEL, DepthAction.EXECUTE):
            left = context.market.feed_orders(ACME.asset_id).get(change.order_id)
            self.gone.append(
                (change.order_id, change.action.value, change.size, left and left.size)
            )
        return ()


def order(at, action, name, side, price, size):
    side = BookSide.BID if side == "bid" else BookSide.ASK
    change = (DepthAction(action), name, side, D(price), D(size), "XSYN", "USD")
    return DepthOrderEvent(ACME.asset_id, float(at), at, *change)


orders = ReadsTheOrders()
backtest(
    orders,
    [
        order(1, "add", "s1", "ask", "100.1", 400),
        order(2, "add", "b1", "bid", "99.9", 300),
        order(3, "add", "b2", "bid", "99.9", 200),
        order(4, "execute", "b1", "bid", "99.9", 100),
        order(5, "cancel", "b2", "bid", "99.9", 200),
    ],
    {"depth"},
)
assert orders.gone == [("b1", "execute", 100, 200), ("b2", "cancel", 200, None)]
```

A run keeps the book and not the record: an event read back from a saved run has none. The run's
own orders are in `context.orders`, and not among the feed's.

## 4. The queue a passive order joins

A queue model decides when a resting limit order has reached the front of its
level. Declared on the run (`queue=`), it is written whole into the run's
execution assumptions, so it is part of the run's identity.

* `PriceTimeQueue` -- price-time priority over displayed liquidity. With depth
  it joins behind what the book displays at its price, at any level, and the
  queue ahead is bounded by what is displayed there.
* `ProRataQueue` -- a print at the order's level is shared with what is
  displayed there, in proportion to size.
* `HiddenLiquidity(inner, ratio)` -- a declared fraction of what is displayed
  assumed hidden ahead of the order.
* `FillProbability(inner, probability, seed)` -- a fill the inner model allows
  at the level happens with a declared probability, drawn by the order and the
  instant from the seed.
* `MarketByOrderQueue(otherwise)` -- the orders of an L3 feed, by id: who was
  ahead, who left and who came after (section 7).

```python
from alphalab.core.enums import Side
from alphalab.execution.queue import (
    FillProbability,
    HiddenLiquidity,
    PriceTimeQueue,
    ProRataQueue,
    QueueObservation,
    QueuePosition,
    advance_order,
)

shown = QueueObservation(
    1.0,
    bid=D("99.9"),
    bid_size=D(500),
    ask=D("100.1"),
    ask_size=D(400),
    bid_levels=((D("99.9"), D(500)), (D("99.8"), D(700))),
    ask_levels=((D("100.1"), D(400)),),
)
assert PriceTimeQueue().join(Side.BUY, D("99.8"), shown).ahead == D(700)
assert HiddenLiquidity(PriceTimeQueue(), D("0.2")).join(Side.BUY, D("99.8"), shown).ahead == D(840)

printed = QueueObservation(2.0, trade_price=D("99.8"), trade_quantity=D(400), aggressor=Side.SELL)
share = advance_order(
    ProRataQueue(), "order-1", QueuePosition(D("99.8"), D(700)), Side.BUY, D(100), printed
)
assert share.eligible == D(50)  # 400 * 100 / (700 + 100)

never = FillProbability(PriceTimeQueue(), D(0), seed=1)
front = QueuePosition(D("99.9"), D(0))
touched = QueueObservation(3.0, bid=D("99.5"), bid_size=D(1), ask=D("99.9"), ask_size=D(1))
assert advance_order(never, "order-1", front, Side.BUY, D(100), touched).eligible == D(0)
```

Example 94 runs a passive market maker on a replayed L2 feed under all five
answers -- none, price-time, pro rata, hidden liquidity and a fill
probability -- and shows how much each says filled.

## 5. Recipes: pegged and trailing orders, and a bracket (GAP-52)

AlphaLab has no native pegged or trailing order: a peg follows a price the
venue holds, and re-pricing it is the venue's model, which per-venue models
(WS-26) would hold. Each is a few lines of strategy logic over the book a
strategy reads and the orders the OMS already has: `IntentKind.AMEND`, which
re-prices an order a strategy has working in an instrument -- in place
for a smaller size at the same prices, at the back of the queue otherwise --
and `IntentKind.CANCEL`, which withdraws what it has working there. With several
working, `metadata={"order": order_id}` says which (v4.4, ADR-0099): a maker with
three bids moves one, and the other two keep their places.

**A peg to the best bid.** Re-price a resting bid whenever the best bid moves.

```python
class PegToBestBid(BaseStrategy):
    def __init__(self):
        self.pegged_at = []

    def on_depth(self, context, event):
        best = event.book.bids[0].price
        if self.pegged_at and self.pegged_at[-1] == best:
            return ()
        kind = IntentKind.AMEND if self.pegged_at else IntentKind.DELTA
        self.pegged_at.append(best)
        return (
            Intent(
                "S",
                ACME.asset_id,
                D(100),
                timestamp=event.timestamp,
                kind=kind,
                terms=OrderTerms.limit(best),
            ),
        )


peg = PegToBestBid()
pegged = backtest(
    peg,
    [
        depth(1.0, 1, "99.9", 500, "100.1", 400),
        depth(2.0, 2, "99.9", 450, "100.1", 400),
        depth(3.0, 3, "100.0", 200, "100.1", 400),
    ],
    {"depth"},
)
assert peg.pegged_at == [D("99.9"), D("100.0")]
working = pegged.run.pipeline.oms.working_orders_for(ACME.asset_id)
assert [pegged.run.pipeline.oms.orders.find(i).limit_price for i in working] == [D("100.0")]
```

**A peg to the mid** is the same with the price the book's mid, rounded to the
instrument's tick: `(book.bids[0].price + book.asks[0].price) / 2`.

**A trailing stop.** Hold a stop a fixed distance below the highest bid since
entry, raising it as the bid rises; the stop sells when the market falls to it.

```python
class TrailingStop(BaseStrategy):
    TRAIL = D("0.50")

    def __init__(self):
        self.high = None
        self.stops = []

    def on_quote(self, context, event):
        bid, now = event.quote.bid, event.quote.timestamp
        if self.high is None:
            self.high = bid
            return (Intent("S", ACME.asset_id, D(100), timestamp=now),)  # the entry
        if bid <= self.high and self.stops:
            return ()
        self.high = max(self.high, bid)
        stop = self.high - self.TRAIL
        self.stops.append(stop)
        if len(self.stops) == 1:  # the stop placed: a sell of the 100 held
            return (
                Intent("S", ACME.asset_id, D(-100), timestamp=now, terms=OrderTerms.stop(stop)),
            )
        # Raised: an amend's target is what is left working, 100, at the new stop.
        return (
            Intent(
                "S",
                ACME.asset_id,
                D(100),
                timestamp=now,
                kind=IntentKind.AMEND,
                terms=OrderTerms.stop(stop),
            ),
        )


def quote(at, bid):
    return Quote(ACME.asset_id, at, D(bid), D(bid) + D("0.1"), D(500), D(500), "XSYN", "USD")


trail = TrailingStop()
trailed = backtest(
    trail,
    [
        quote(1.0, "100.0"),
        quote(2.0, "100.4"),
        quote(3.0, "101.0"),
        quote(4.0, "100.8"),
        quote(5.0, "100.4"),
    ],
    {"quotes"},
)
assert trail.stops == [D("99.90"), D("100.50")]
sells = [f for f in trailed.run.pipeline.fills if f.side.value == "sell"]
assert len(sells) == 1 and sells[0].filled_at == 5.0, "the stop sold when the bid fell to it"
```

**One order cancels the other (OCO)** and **a bracket.** A bracket is an
entry, then a take-profit and a stop placed when the entry fills. The two are
`one_of` the same thing, so what either fills is taken from the other, and one
left with nothing is withdrawn (v4.4, ADR-0099). There is nothing for the
strategy to cancel.

```python
class Bracket(BaseStrategy):
    def __init__(self):
        self.entered = False
        self.exits = []

    def on_quote(self, context, event):
        if not self.entered:
            self.entered = True
            return (Intent("S", ACME.asset_id, D(100), timestamp=event.quote.timestamp),)
        return ()

    def on_fill(self, context, event):
        if event.side == "sell":
            self.exits.append(event.fill_price)
            return ()
        price = event.fill_price  # the entry filled: place the pair
        return tuple(
            Intent("S", ACME.asset_id, D(-100), timestamp=event.timestamp, terms=terms)
            for terms in (
                OrderTerms.limit(price + D("1.00"), one_of="exit"),
                OrderTerms.stop(price - D("1.00"), one_of="exit"),
            )
        )


bracket = Bracket()
bracketed = backtest(
    bracket,
    [quote(1.0, "100.0"), quote(2.0, "100.5"), quote(3.0, "101.2"), quote(4.0, "98.0")],
    {"quotes", "fills"},
)
assert len(bracket.exits) == 1, "the take-profit filled and the stop never did"
assert bracketed.run.pipeline.oms.working_orders_for(ACME.asset_id) == ()
```

Two orders that name nothing are two orders. Over a bar that reaches both prices each
fills, and the cancel a strategy sends from `on_fill` comes after the bar. Of a set, the
stop is taken to have come first, since a bar does not say, unless the bar opened beyond
one of them. A long-only book takes both exits of a set and one of two orders. For a
position scaled out of, give each part a name, a target and a stop of its own. Example 107
runs each.

## 6. An order larger than the best price shows

A fill policy sizes an order's fill at one price. `BookWalkFill` (v4.4, ADR-0086)
has an order that takes liquidity take what the book displays instead: the best
price, then the next, an execution at each. A quote is a book of one price a
side.

```python
from alphalab.execution.policy import BookWalkFill


class Buys(BaseStrategy):
    """Buys the next of ``sizes`` at each book."""

    def __init__(self, *sizes):
        self.sizes = list(sizes)

    def on_depth(self, context, event):
        size = D(self.sizes.pop(0)) if self.sizes else D(0)
        return (Intent("S", ACME.asset_id, size, timestamp=event.timestamp),) if size else ()


def offered(at, sequence):
    """ACME bid at 99.9, and offered at 100.1 x 40, 100.2 x 60 and 100.4 x 90."""

    asks = (("100.1", 40), ("100.2", 60), ("100.4", 90))
    return DepthSnapshot(
        ACME.asset_id,
        at,
        sequence,
        (OrderBookLevel(D("99.9"), D(500), 1),),
        tuple(OrderBookLevel(D(price), D(size), 1) for price, size in asks),
        "XSYN",
        "USD",
    )


def fills(run):
    return [(f.price, f.quantity) for f in run.run.pipeline.fills]


walked = backtest(Buys(120), [offered(1.0, 1)], {"depth"}, policy=BookWalkFill())
assert fills(walked) == [(D("100.1"), D(40)), (D("100.2"), D(60)), (D("100.4"), D(20))]

# The feed displays the same book again. What the first order took is not there.
twice = backtest(
    Buys(100, 10), [offered(1.0, 1), offered(2.0, 2)], {"depth"}, policy=BookWalkFill()
)
assert fills(twice)[-1] == (D("100.4"), D(10))
```

The replayed book never met the run's orders, so the run keeps what it took of
each price and gives the next order what is left. A price displayed with less
than was taken there has been taken by others too, and what comes back is new.

A book stands until the instrument trades at its best prices or beyond them, a
bar closes beyond them, or it splits. An order that would take then waits for the
next book or quote. A limit order takes the prices within its limit and rests
with what is left, joining its level's queue there when the run has a queue model.
An instrument that never displays a book or a quote is refused, unless
`BookWalkFill(otherwise=...)` names what fills it.

Example 97 buys through a book, whole and in slices, and works out the impact
coefficient that book implies for orders of five sizes.

## 7. A place in the queue, order by order

Displayed sizes bound a queue: when 500 becomes 300, they do not say whether the
200 that left were ahead of a resting order or behind it. An L3 feed names the
order. `MarketByOrderQueue` (v4.4, ADR-0087) reads it.

```python
from alphalab.execution.queue import MarketByOrderQueue


class BidsOnce(BaseStrategy):
    """Bids 100 at 99.9 at second 3."""

    def on_depth(self, context, event):
        if event.timestamp != 3.0:
            return ()
        terms = OrderTerms.limit(D("99.9"))
        return (Intent("S", ACME.asset_id, D(100), timestamp=3.0, terms=terms),)


def orders(*lines):
    """An L3 feed, a second apart: ``"add b1 bid 99.9 300"``."""

    feed = []
    for sequence, line in enumerate(lines, start=1):
        action, order_id, side, price, size = line.split()
        feed.append(
            DepthOrderEvent(
                ACME.asset_id,
                float(sequence),
                sequence,
                DepthAction(action),
                order_id,
                BookSide(side),
                D(price),
                D(size),
                "XSYN",
                "USD",
            )
        )
    return feed


day = orders(
    "add b1 bid 99.9 300",
    "add b2 bid 99.9 200",
    "add s1 ask 100.1 400",  # the run's bid joins here, behind b1 and b2
    "add b3 bid 99.9 200",  # behind it
    "cancel b2 bid 99.9 200",  # b2 was ahead: 300 are left
    "cancel b3 bid 99.9 50",  # b3 is behind: nothing moves
    "execute b1 bid 99.9 300",  # what traded was ahead of the bid
    "execute b3 bid 99.9 60",  # behind it: that seller would have met the bid first
    "cancel b3 bid 99.9 90",  # no recorded bid is left
    "add s2 ask 99.9 25",  # and an offer comes to the bid's price
)
queued = backtest(BidsOnce(), day, {"depth"}, queue=MarketByOrderQueue())
assert fills(queued) == [(D("99.9"), D(60)), (D("99.9"), D(25))]
assert [f.filled_at for f in queued.run.pipeline.fills] == [8.0, 10.0]
```

**Its place.** An order joins behind what rests at its price. From then every
cancellation, execution or reduction of an order ahead brings it forward, and
what comes to its price later is behind it. A recorded order made larger, or
moved, goes to the back, as the run's own does when it is changed in any way but
made smaller.

**Its fills.** Nothing fills it while anything is ahead. Then it fills at its own
limit, as a maker, by what met it: a trade with an order behind it or at a worse
price, or an order coming to the other side within its limit. The fill policy
still sizes each fill, and two of the run's orders share what an event offers,
best limit first and then the first to arrive.

**What it does not say.** The recorded orders do what they did, whatever the run
bought. An order the feed does not show is not counted. An instrument without
recorded orders has no exact place to give, so an order resting there is refused
unless `MarketByOrderQueue(otherwise=PriceTimeQueue())` names the model for it;
so is one that was resting before its feed began. A feed that opens by adding
everything already in the book needs that done before the first order is placed.

`BookWalkFill` beside it keeps what an order takes as it arrives off the same
book. A caller of `ExecutionPipeline.process_market_event` passes the feed's event
as `change` and the market before it as `before`: a published book does not say
which order changed.

Example 98 has a small matching engine work one script of messages with a buyer
in it and without. The backtest on the feed without the buyer gives every fill the
engine gave.
