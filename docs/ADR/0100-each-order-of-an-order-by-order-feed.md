# ADR-0100: Each Order of an Order-by-Order Feed, Read by a Strategy

## Status

**Accepted** (2026-12-27), under the owner's mandate of 2026-12-23 (D-18), whose
seventh phase reviews the engine against its own strategy families and has the gaps it
finds built. This is the sixth (workstream W34). It extends ADR-0070, which gave a strategy the
book, and follows ADR-0087, which gave a queue model the orders in it.

---

# Context

An order-by-order (L3) feed names every order. It says that an order was added, changed,
cancelled or traded with, which one, and for how much. AlphaLab has replayed such feeds since
v4.3 and, since ADR-0087, keeps a resting order's place in the queue by them.

The strategy beside that order saw none of it. `on_depth` handed it the book: a total and a
count at each price. A bid that shrank by a hundred might have been sold to or withdrawn, and
those are opposite news. The run knew which. The strategy could not ask.

| What a strategy of the microstructure families reads | From the feed | From the book it was given |
| --- | --- | --- |
| Whether a level shrank by trading or by cancelling | says | does not say |
| How large the orders at a price are | says | their mean |
| Whether an order seen earlier is still there | says | does not say |
| How long orders live, and how often they are changed | says | does not say |

Nothing decided this. ADR-0070 lists what it leaves out, and this is not in it.

---

# Decision

## 1. The record comes with the book it left

`DepthReceived` and `BookUpdated` carry `record`, the depth record that made them: a
`DepthOrderEvent` for an order-by-order feed, a `DepthUpdate` or a `DepthSnapshot` for one of
levels. `on_depth` reads both the book and what changed it.

It is the feed's, and is there when the strategy is handed it. **It is not kept**: an event is
written without it, two events that differ only in it are equal, and one read back from a saved
run has `None`. The dataset has every record, and a run's own history stays what it was.

## 2. The orders resting, by their ids

`context.market.feed_orders(asset_id)` is every order the feed has resting in the asset, by the
feed's id: its side, its price and what is left of it. `None` for an asset no such feed has
built a book of. `OrderFeedViewProtocol` names it, a protocol of its own, as `DepthViewProtocol`
is: an implementation of `MarketViewProtocol` outside AlphaLab goes on satisfying that.

- An order is looked up at a cost that does not grow with the book. The market state holds the
  orders already, so a context costs nothing more.
- **Gone through, they are in the order of their ids.** A saved run gives them back in that
  order, so a strategy is shown it before one is saved too. The order in which orders came to a
  price is not the ids'. It is what the records say, one after another.
- The run's own orders are not among them. They are in `context.orders`.

---

# Alternatives considered

- **Keep the record in the event a run saves.** Every payload of a run fed depth would grow by
  the size of its feed, and v4.3.0's would no longer be written as they were.
- **A hook of its own for each order event.** A strategy would hear of one change twice, and a
  strategy written for `on_depth` would hear of it once.
- **Show the orders in their queues, first to last.** The state keeps no arrival order for the
  feed's orders, since nothing but a queue model asks for one and it keeps its own. Kept, it
  would be a field in every saved order-by-order run.
- **Say where the run's own order stands among them.** A strategy at a venue is not told that
  either. Whoever wants an estimate has the records to make one from.

---

# Compatibility

- **Additive.** Two fields with defaults, one method on the market view, one protocol. No result,
  payload or digest moves: what was added is written nowhere.
- A class that implements `MarketViewProtocol` or `DepthViewProtocol` is unaffected.

---

# Known limitations

1. **An event read back from a saved run has no record.** A strategy that wants what an earlier
   record said keeps it in its own state.

# Consequences

- Order-flow signals that turn on who withdrew and who traded, order sizes, order lifetimes and
  the return of an order can be researched in the run that trades them.
