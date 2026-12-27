# ADR-0087: A Place in the Queue Kept Order by Order -- What an L3 Feed Says of Who Was Ahead, What Would Have Met an Order There, and Where No Exact Place Is Claimed

## Status

**Accepted** (2026-12-23), under the owner's mandate of 2026-12-23 (D-18), which
brings this work into v4.4.0 and delegates its engineering decisions. It settles
ADR-0070's known limitation 2 (ledger LIM-018, workstream W26) and reverses
nothing in it: the queue models that read displayed sizes are what they were, and
a run given one of them, or none, fills as it did.

---

# Context

**A displayed size bounds a queue and does not describe it.** When a level of 50
becomes one of 30, something ahead of a resting order left, or something behind
it did. `PriceTimeQueue` keeps the lesser of its count and what is displayed,
which is right as a bound and says nothing of which it was. A print moves it only
when the feed says who the aggressor was.

**A feed of every order says it.** An order-by-order (L3) event names the order
it adds, changes, cancels or executes. The market already keeps those orders by
id (ADR-0070). No queue model read them: an L3 run built the same totals as an L2
run and was filled from the totals.

**An event may price nothing and still trade.** When the last bid is executed the
book has one side. It shows no spread, marks nothing, and gives no working order
a turn (ADR-0045, ADR-0070). To a run's own bid, resting behind that last one,
it is the event that mattered.

---

# Decision drivers

1. **Exact as far as the feed is, and no further.** Where the data does not say
   who was ahead, no exact place is claimed.
2. **The shipped models do not move**: not a fill, an identity or a payload byte.
3. **What an event offers is met once**, whichever of the run's orders it reaches.
4. **One rule for a run's orders and a plan's children** (ADR-0061).
5. **The model answers and the pipeline tells it the facts.** A queue model is a
   researcher's own code.

---

# Decision

## 1. A model may read orders (`OrderReadingQueueModel`)

A queue model whose `reads_orders` is true is given, with every event of an
instrument that has recorded orders, `QueueObservation.orders`: the book the
event found, the book it left, what it did to one order (`OrderChange`: the order
before, the order after, and how much of it traded), and whether the order asked
about could trade there. Every other model is asked exactly what it was asked.

`MarketByOrderQueue(otherwise)` is the one shipped.

## 2. Where an order stands

It joins behind every order recorded at its price when it gets there. From then
its place is two things: the size **ahead**, and the ids of the recorded orders
that came to its price **behind** it. Every other order there is ahead.

| What the feed's event does | The run's order |
| --- | --- |
| adds an order at its price, or moves one there | that one is behind it |
| cancels, executes or makes smaller an order ahead | that much less is ahead |
| makes an order ahead larger | that one goes to the back: all of it leaves from ahead |
| moves an order ahead away | all of it leaves from ahead |
| anything to an order behind | nothing is moved; one that leaves is forgotten |

So a smaller size keeps a place, and a larger one or another price gives it up.
The run's own orders obey the same rule: one made smaller where it rests keeps
its place, and one changed in any other way is a new order (FUT-031).

## 3. What fills it

It fills at its own limit, as a maker, and only when nothing is ahead of it:

- **A recorded order trades behind it, or at a worse price on its side.** Who
  traded with that one would have met this one first, for as much as traded
  (`QueueReach.TRADED`).
- **An order comes to the other side within its limit** -- added there, or moved
  there from beyond it -- for its size (`QueueReach.DISPLAYED`). It meets the
  run's order once. Made larger later, it does not meet it again.

At the limit itself a recorded order of the other side meets it only when none of
its own side is recorded there. Where both are, the book is locked: they did not
trade with each other, and nothing says they would have with this one.

An event that does both is a trade first. The event that brings the order to the
front fills it with nothing: what traded there was ahead of it.

**An execution behind an order that still has others ahead of it is not
price-time priority's.** It fills nothing. A venue that allocates another way
needs a model of its own.

## 4. Its first turn

An order has its turn at the event that places it, or at a later one: held by the
fill timing, kept by its latency, or placed between events. The first joins there
and has met what was displayed: what it takes as it arrives is the fill policy's
to say. The other joins at its first turn, behind what rested **before** that
event, which is what it found. It has met nothing yet (`QueuePosition.unmet`), so
it meets everything the other side displays within its limit, once, at its limit.

So does an order after a time when it could not trade -- its instrument halted,
the market or its limit outside a venue's band, or a reopening auction it waits
for. Its place moves meanwhile. What traded meanwhile has gone by. What came to
the other side and still stands there is met at the first event that can trade.

## 5. Every event of the feed counts

An event that leaves the book one side moves every place in it and may fill the
orders it met. It still prices nothing: it marks no position, expires no order,
moves no stop and gives no other order a turn. An execution plan does not adopt,
release or expire anything at one.

**Nothing else moves a place.** A print, a bar or a quote in an instrument with
recorded orders fills and moves nothing, even through the limit: a feed of every
order reports its trades as executions of them.

## 6. What an event offers is shared

Each resting order's turn is decided before any of them trades. What the event
offers a side goes to the best limit first, and at one limit to the order that
arrived first. What an order may take is not offered to the next. The two sides
do not share: they are offered different things.

The fill policy then decides each fill, given that quantity as the liquidity
available: a policy that takes a tenth of the liquidity takes a tenth of what met
the order. In a run that walks the book (ADR-0086) a displayed order is taken off
it, and an execution is not: what traded was never displayed to the run.

## 7. Where no exact place is claimed

`otherwise` names the queue model for what the feed does not cover, and by
default there is none:

- **an instrument with no recorded orders** -- quotes, bars, or a depth feed of
  sizes alone. An order that would rest there is refused, and the message says
  what to give it;
- **an order that was there before the instrument's feed began.** Which of the
  feed's first orders were resting before it is not in the data. It is refused,
  or stays with the model named for as long as it rests.

`HiddenLiquidity` scales displayed sizes, so it refuses to wrap a model that
reads orders. `FillProbability` may wrap one: it draws when the order is met.

## 8. The market's change is given, not inferred

The model needs what the event did to one order, and a published event holds the
book alone. `ExecutionPipeline.process_record` has the record, and passes it with
the market before it. A caller of `process_market_event` passes the two as
`change` and `before`. Under a model that reads orders an event of such a feed
without them is **refused**: every place would silently stay where it was.

## 9. What is recorded

- `execution_assumptions` names the model and its `otherwise`, as it does any.
- `capture_queue` writes a place kept so with the ids behind it, sorted, and
  whether the order has still to meet what is displayed: `QUEUE_BOOK_SCHEMA` 2.
  Every other book is written at version 1, byte for byte. A payload whose
  version is not the one its places call for is refused.

---

# Alternatives considered

- **Make the shipped models read the orders when there are some.** Rejected
  (driver 2): every run on an L3 feed under `PriceTimeQueue` would move.
- **Keep the ids ahead, and sum their sizes at each event.** Rejected: summing a
  book's orders cost 2 ms an event at 10,000 of them. The size ahead is kept
  instead, and what leaves is subtracted. The ids behind are what say on which
  side of the order a change is.
- **Publish the change in the market's event.** Rejected: `DepthReceived` is what
  a strategy reads and a snapshot writes. Every L3 payload would grow by a field
  no other reader needs.
- **Keep an arrival number on every recorded order.** Rejected: it would enter
  the market's persisted form to say what the ids behind already say.
- **Take the run's fills out of the recorded book.** Rejected: a recorded order
  did what it did. Removing one that later trades would leave an event of the
  feed naming an order that is not there.
- **Treat a feed's first orders at one instant as resting before it began.**
  Rejected: no field says a feed opens with what was resting, and a burst at one
  instant looks the same.
- **Fill an order at the traded price when it is better than its limit.**
  Rejected: a resting order trades at its own price.

---

# Compatibility

- **Additive:** new names, and trailing defaulted fields and parameters.
- **A run given another queue model, or none, is unchanged**: every figure,
  identity and payload byte.
- **An older release refuses** a payload with a place kept order by order, by the
  queue book's version.

---

# Known limitations

1. **Recorded orders do what they did.** The run's fills take nothing from them,
   and what others would have done after them is not known.
2. **Orders the feed does not show are not counted.** A hidden or iceberg order
   is ahead of the run's at a venue that ranks it so, and is not here.
3. **One book an instrument.** A router's choice of venue does not choose a queue.
4. **A feed that opens with the orders already resting gives them as additions.**
   An order placed before they are all in stands ahead of those that follow. Let
   the book fill before the first order.
5. **Price-time priority is assumed.** A venue that allocates pro rata, or gives
   some orders priority, needs a model of its own.
6. **Sharing is conservative.** What an order before another *may* take is not
   offered to the next, even where the fill policy then takes less.

# Consequences

- A market maker's or a passive execution's fills on an L3 feed are decided by
  who was in front of it, not by an assumption about who left a level.
- Results under this model and under one that reads sizes are not comparable, and
  a run says which it used.
- `tests/unit/execution/test_recorded_order_queue.py` holds the model rule by
  rule, and `tests/integration/test_orders_queue_among_recorded_ones.py` whole
  runs by hand. `tests/regression/test_every_place_in_a_recorded_queue_is_exact.py`
  matches random feeds against a book of its own, which keeps every order in a
  list and no count, and asks for the same fills and the same places.
