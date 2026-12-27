# ADR-0070: Depth Protocol and Microstructure -- Depth Records Replayed Into the Run's Book, a Depth Event That Is a Quote With Its Book, an Optional Depth Hook, and Queue Models Over Depth

## Status

**Accepted** (2026-12-14), under the owner's authorization of 2026-12-13 to
develop the milestone *After M13* autonomously, and the delegation of the
programme's decisions within the charter's principles (ADR-0056, 2026-11-10).
It is the record the plan names for workstream WS-17 (plan section E.9, row
0070: "Depth protocol and microstructure (reopens BDY-003; ns time stays
5.0)").

* It **reopens BDY-003** ("no depth hook on `StrategyProtocol`"): depth reaches
  a strategy that declares the optional depth protocol and subscribes to it.
* It **changes BDY-018** for depth ("no trade or depth ingestion from a flat
  file"; trade prints were declared at v3.12): declared depth is ingested.
* It **extends AC-31** ("depth routes to no hook", ADR-0032): depth routes to
  one optional hook and to no other, so `on_quote` never receives a book.
* It **keeps DAT-008**: instants stay float seconds. Integer nanoseconds move
  every identity and stay 5.0's, as the plan and decision D-V3 record.

**WS-17's timing.** The plan scheduled WS-17 after M13, with the timing an open
decision (plan section S, row 19; the register's decision 19, decided under
delegation on 2026-12-06: WS-17 stays after M13). The owner's authorization of
2026-12-13 made *After M13* a milestone of this branch, to be completed before
the consolidated report. It is implemented here, after M13, as scheduled, and
inside v4.3.0's development: what v4.3.0 records is the plan's X.3 item 1,
"WS-17 is outside unless the owner decides otherwise" -- the owner decided
otherwise, so v4.3.0 carries it, and ADR-0070 joins the ADRs v4.3.0 accepts.

---

# Context

**AlphaLab models the top of the book.** A run reads quotes, bars, ticks and
trade prints. `PriceTimeQueue` (FUT-011) keeps a resting limit order's place
in its price level from what the top of the book and the prints showed. The
market engine has a depth model -- `OrderBookSnapshot`, its levels, `publish_book`
and `publish_snapshot` refusing a crossed book or a sequence that goes back,
and `BookUpdated` -- but nothing on the run's path produces one:
`publish_record` refuses any payload but a quote, a bar or a tick
(`UnsupportedRecordError`), no strategy hook receives a book (BDY-003, AC-31),
and no file of depth can be read (BDY-018).

**So market-making and high-frequency research cannot be done.** A passive
order's queue behind the best price is unknown, so it is treated as long; a
strategy cannot read the book it would quote against; a replay of L2 or L3
data has nowhere to go (GAP-22).

**Time is float seconds** (DAT-008). A float second resolves about 0.4
microseconds at today's epoch, which orders a feed's events only together with
their sequence numbers.

---

# Decision drivers

1. **Existing runs are untouched.** No record, event, strategy, queue model,
   identity or persisted form of a run without depth changes.
2. **One book, replayed and validated.** The book a strategy reads, the one the
   order gate and the queue models read, and the one a snapshot keeps are one
   value, rebuilt from the records by rules that refuse an inconsistent feed.
3. **No second execution path.** A depth event fills, marks and gates orders
   through the path a quote takes.
4. **Declared, never inferred.** What the feed did not show -- hidden
   liquidity, a fill's chance -- enters only as a declared model with its
   parameters in the run's identity.
5. **Pure Python, at the plan's rate.** At least 50,000 book events a second
   (plan WS-17 item 15) without compiled code (the owner's decision).

---

# Decision

## 1. Depth records (`alphalab.market.depth`)

Three payloads a `MarketRecord` may carry, beside a quote, a bar and a tick,
each with the asset, the instant, the feed's **sequence** for the asset and
the venue and currency its prices are in:

* **`DepthSnapshot`** -- an L2 snapshot: every displayed level of each side,
  best first. It replaces the asset's book.
* **`DepthUpdate`** -- an L2 update: a batch of `LevelChange`s (a side, a price,
  the size now displayed there -- zero removes the level -- and optionally the
  number of orders), applied together under one sequence number, as a feed
  sends a packet. A book may be crossed between two changes of one packet and
  never after it.
* **`DepthOrderEvent`** -- an L3 (market-by-order) event: `ADD`, `MODIFY`,
  `CANCEL` or `EXECUTE` of one order by its id, at its side and price, with its
  size. A modification that changes an order's price is a cancellation and an
  addition. The book's levels are the orders' sizes summed, and each level's
  order count the number of orders resting there.

## 2. The book a run keeps

`MarketEngine.publish_depth` applies a depth payload to the asset's book and
keeps the result in `MarketState.latest_books`, the market state's existing
map. An L3 feed's resting orders are kept beside it
(`MarketState.depth_orders`), so a paused and resumed replay continues the
same book. Every payload is validated, and refused with its reason:

* a sequence at or before the asset's last (a duplicate or a feed gone back);
* a price that is not finite, a size below zero, an order count below zero;
* an update that removes or changes a level the book does not hold;
* an L3 event for an order the book does not hold, an addition of an order it
  holds, an execution or a reduction larger than the order;
* a book left crossed -- its best ask below its best bid -- after a snapshot, a
  whole update or an order event. A locked book (best ask equal to best bid)
  is data and is kept.

A book starts empty: an update or an order event before any snapshot builds
it from nothing. Without a contiguous sequence a gap cannot be detected; a
snapshot resynchronizes the book.

## 3. A depth event is a quote with its book (`DepthReceived`)

When the book has both sides, its publication is a **`DepthReceived`**: a
`QuoteReceived` whose quote is the top of the book -- best bid and ask, their
displayed sizes, the venue and currency -- and which carries the whole book.
Every part of the run that reads a quote reads it: the mark (the mid), the
price gate, the fill policies and slippage models, the venue gate, the queue
models, `context.market.quote` and the quotes `context.history` lists. A one-sided book has no quote; its
publication is the existing `BookUpdated`, which marks nothing and fills
nothing. No second execution path exists, and nothing reading a quote needs to
know that a book stood behind it.

A marketable order still takes the size displayed at the best price of the
event it executes at -- no book is walked -- and the remainder follows the
run's remainder policy (ADR-0060). Walking the book is beyond this record.
(ADR-0086, v4.4: a run whose fill policy walks takes one displayed price after
another. Every other run fills as this section says.)

## 4. The depth hook and topic (AC-31 extended)

`alphalab.strategy.protocol.DepthStrategyProtocol` declares one optional hook,
`on_depth(context, event)`, returning intents like every market hook. A
`DepthReceived` and a `BookUpdated` route to `on_depth` and to no other hook,
and only for a strategy subscribed to the new topic **`depth`** (scoped to an
asset like the other market topics) that has the hook -- dispatched by
`getattr`, as the optional hooks of AC-35 are. `on_quote` never receives a book,
and a strategy that declares no depth hook is never handed one.

## 5. Reading depth (`context.market.book`)

The market view a strategy is handed gains `book(asset_id)`: the asset's book
as of the event, or `None`. It reads the market state the view already holds,
so a context costs nothing more. `DepthViewProtocol` names it for a strategy
that needs it; `MarketViewProtocol` is unchanged, so no implementation of it
outside AlphaLab stops satisfying it.

*Extended in v4.4.0 (ADR-0100).* The event carries the depth record that left the book so,
and the view reads an order-by-order feed's resting orders by their ids
(`feed_orders`, `OrderFeedViewProtocol`).

## 6. Queue models over depth (`alphalab.execution.queue`)

* **`PriceTimeQueue` reads displayed depth when an event carries it.** The
  bound it applies at the best price -- the queue ahead is at most what is
  displayed at the order's level -- applies at any level the book displays,
  and an order joining behind the best price joins behind what is displayed at
  its price, where it used to join an unknown queue. A level within the
  displayed depth that is absent has nothing ahead. Its fields, its
  description and every run without depth are unchanged.
* **`ProRataQueue`** -- a print at the order's level, against its side, is
  allocated pro rata to the displayed size there and the order's own remaining
  size; a trade through the level fills the order. It needs the order's size,
  so it implements the optional extension below.
* **`HiddenLiquidity(inner, ratio)`** -- the declared hidden liquidity at a
  level, as a fraction of what is displayed there, assumed ahead of the order:
  every displayed size the inner model reads on the order's side is scaled by
  `1 + ratio`. Zero is the inner model.
* **`FillProbability(inner, probability, seed)`** -- an order the inner model
  lets fill at a touch or a print at its level fills with the declared
  probability, decided by a draw keyed by the seed, the order and the event;
  one the market traded through fills as the inner model says. The draw is a
  function of its key, so a paused and resumed run draws alike.
* **The optional extension.** A model may implement `join_order` and
  `advance_order`, which receive the order's key and remaining quantity beside
  what `join` and `advance` receive; the pipeline calls them by `getattr` when
  present. `QueueModel` is unchanged.

Each new model is a declared configuration, written whole into the run's
execution assumptions as every queue model is.

## 7. Depth ingestion (BDY-018)

Declared L2 and L3 depth is read from flat files -- columns named by the
caller, as trade prints are (FEA-004) -- into depth records, refusing a row it
cannot read with its line: `alphalab.market.depth_files`, through
`alphalab.data`'s table and timestamp readers (settled point 1).

## 8. Time

Instants stay float seconds (DAT-008, 5.0). A feed's events at one instant are
ordered by their sequence numbers and by the order of the records; nothing
reorders them.

**Amended in v4.4.0 (ADR-0092).** A feed stamped to the nanosecond states each
instant as an `Instant`, a whole count of nanoseconds, read by an exact
`TimestampFormat`. One stated as a float stays one. Events at one instant are
ordered as above, whichever they are.

## 9. Pegged and trailing orders (GAP-52)

Revisited here, as the plan required after M13. A peg follows a price the
venue holds -- the best bid, the mid, the opposite side -- and a native peg is
the venue's model of re-pricing, which per-venue models (WS-26) would hold.
This record keeps both as strategy logic: a strategy re-prices its own order at
each event from the book it reads (section 5) and the order amendments the OMS
already has. `docs/MICROSTRUCTURE.md` gives the recipes -- a trailing stop, a
peg to the best price, a peg to the mid, one order cancelling another (OCO) and
a bracket -- each held by a test. Native pegged orders remain the per-venue
models' (WS-26).

**Amended in v4.4.0 (ADR-0099).** One order cancelling another, and so a bracket, is
the run's to keep: a strategy is told of a fill after the bar, and a bar that reached
both filled both. A peg and a trailing stop are still a strategy's own.

## 10. Performance

`benchmarks/benchmark_depth.py` replays L2 updates and L3 events through the
market engine's depth path -- validated, applied to the persistent book, the
event built, the state advanced -- and requires at least 50,000 book events a
second in every authoritative hosted Linux cell, pure Python. It reports a
depth-driven backtest's events a second beside it, ungated: that is the whole
pipeline per event, whose cost is the run's.

---

# Settled at implementation (2026-12-19)

1. **The reader lives in the market package.** `alphalab.market` imports
   `alphalab.data`, so a reader in `data` producing market records would make a
   cycle. `alphalab.market.depth_files` holds `DepthColumns`,
   `OrderEventColumns`, `read_depth_updates` and `read_depth_order_events`, and
   reads through `data`'s own table and timestamp readers (`RawTable`,
   `parse_timestamp`). Consecutive L2 rows sharing a sequence are one packet;
   a packet's rows share one instant, or the row is refused with its line.
2. **The queue module stays below the market.** `QueueObservation`'s
   `bid_levels` and `ask_levels` are `(price, size)` pairs, best first, so
   `alphalab.execution.queue` depends on nothing new. The pipeline builds them
   from a `DepthReceived` only when an order is queued in its asset.
3. **The replay's cost.** A level is found by one bisection (bids by their
   negated prices, `copy_negate`, exact in every context); an L3 event copies
   only the side it changes; sizes are summed and differenced in the pinned
   accounting context, so a caller's decimal precision never rounds a replayed
   size. `OrderBookLevel` and `OrderBookSnapshot` gained `slot_init`, every
   value the same. On the reference machine, under a mutation series' load,
   50,000 L2 updates replayed at about 162,000 a second and 50,000 L3 events
   at about 107,000 (CPython 3.12.4); the whole pipeline ran a depth-driven
   backtest at about 18,600 records a second.
4. **The engine's publication.** A book left one-sided is a `BookUpdated` and
   leaves the asset's latest quote the last two-sided one. An asset whose book
   was built from L2 records may begin an L3 feed only once that book is empty.
5. **The hook.** `DEPTH_HOOK` is compared by identity in the dispatcher, so the
   four required market hooks keep their path and their failure on a missing
   hook; `BaseStrategy.on_depth` answers nothing. `NoMarket` answers `book`
   with `None`, and the context contract counts an optional protocol a view
   implements (`DepthViewProtocol`) as declared.
6. **The models' arithmetic.** `ProRataQueue`'s share is
   `printed * size / (displayed + size)` in the accounting context, rounded
   down to the order's own quantity precision and never more than the order;
   its `QueuePosition.ahead` holds the size displayed at the level, the
   competition. `FillProbability`'s draw is `fill_draw`: SHA-256 of the seed,
   the order's key and the instant's `repr`, its first eight bytes over
   `2**64`. `join_order` and `advance_order` dispatch the optional
   `OrderAwareQueueModel` methods.

---

# Alternatives considered

* **A separate depth event with its own execution path.** Every fill policy,
  slippage model, the price gate, the venue gate and the queue models would
  have needed a second branch for the top of the book a quote already
  describes. Rejected for driver 3.
* **Deliver the book to `on_quote`.** Every existing `on_quote` would receive a
  payload it was never written for (ADR-0032's reason). Rejected.
* **Add `book` to `MarketViewProtocol`.** Every implementation of the protocol
  outside AlphaLab would stop satisfying it. Rejected for a separate protocol.
* **Add options to `PriceTimeQueue`.** Its description is written whole into
  every run's identity that declares it, so a new field moves them. Rejected
  for new models and wrappers.
* **A queue position exact by order id from L3.** It needs the order ids ahead
  of a simulated order kept with its position, which changes the queue book's
  persisted form. The models here read the L2 aggregate an L3 feed builds.
  Recorded as a known limitation.
* **Integer-nanosecond time.** Moves every identity; 5.0's (DAT-008). (Built in
  v4.4, ADR-0092, as an instant a caller supplies, which moves none.)

---

# Compatibility

* No record, event, hook, queue model, identity or persisted form of a run
  without depth changes. `MarketState.depth_orders` is written only when it
  holds an order.
* New public names only, in `alphalab.market`, `alphalab.strategy` and
  `alphalab.execution`; `MarketInput` and `QueueObservation` widened.
* `BookUpdated` now routes to `on_depth` for a strategy subscribed to `depth`
  that declares it; it routed to no hook before, and no topic named depth
  existed for a subscription to name.

---

# Known limitations

* **No book is walked.** A marketable order takes the best level's displayed
  size per event (section 3). (Settled in v4.4, ADR-0086: `BookWalkFill` takes
  each displayed price in turn. It is a fill policy a run states.)
* **Queue models read the L2 aggregate.** An L3 feed's per-order priority is not
  used for a simulated order's position. (Settled in v4.4, ADR-0087:
  `MarketByOrderQueue` keeps an order's place by the ids of the feed's orders. It
  is a queue model a run states.)
* **Float-second time** (DAT-008, 5.0). (Settled in v4.4, ADR-0092: a record may
  state its instant as an `Instant`, a whole count of nanoseconds.)
* **No native pegged orders** (section 9).
* **No venue's matching rules.** Each venue's matching engine is the host's or a
  pack's (plan WS-17 item 6).

---

# Consequences

* A new module, `alphalab.market.depth`; the depth path in the market engine
  and `publish_record`; `DepthReceived`; the depth topic and hook; the market
  view's `book`; three queue models and the optional extension; depth
  ingestion in `alphalab.market.depth_files`.
* `docs/MICROSTRUCTURE.md`, a market-making example on replayed L2 data with
  queue-aware fills, and the depth benchmark.
* GAP-22 closes but for integer-nanosecond time (built in v4.4, ADR-0092); BDY-003
  is reopened, BDY-018 changed for depth, AC-31 extended; GAP-52's recipes are held by tests.
