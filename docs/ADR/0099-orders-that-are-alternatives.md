# ADR-0099: Orders That Are Alternatives

## Status

**Accepted** (2026-12-27), under the owner's mandate of 2026-12-23 (D-18), whose
seventh phase reviews the engine against its own strategy families and has the gaps it
finds built. This is the fifth (workstream W34). It amends ADR-0070, whose section 9, and
ADR-0051, whose decision 21, kept a bracket as a strategy's own logic; ADR-0060, which works
the orders resting in an instrument as they were placed; and what ADR-0051 lets a strategy
withdraw or amend. Pegged and trailing orders stay a strategy's own, as ADR-0070 has them.

---

# Context

**A bracket is the commonest order there is after the market order**: a target above a
position, a stop below it, and one of the two trades. AlphaLab could hold both orders. It
could not hold that they were one intention.

`docs/MICROSTRUCTURE.md` gave the recipe: place both when the entry fills, and withdraw the
other when either does. The review ran it:

| Where | What happened |
| --- | --- |
| Over a bar that reached both prices | Both filled. The strategy had sold its position and was short as much again: its cancel came after the bar |
| In a long-only book | The target was taken and the stop declined, since both filling would leave a short |
| In a book at a position, exposure or cash limit | The second was refused, for the same reason |
| At a venue | Both could fill for as long as the cancel took to be asked for and made |

That is every release since v3.11, which gave orders their terms. A daily backtest of a
strategy with a stop and a target was wrong on each day that reached both, and the account
most of those strategies are for refused to protect them.

`alphalab.core.capabilities` has let an adapter say since v3.9 that its venue takes bracket
orders. No AlphaLab order could say that it was part of one.

And once a strategy has several orders in an instrument it has to be able to say which one it
means. It could not. A cancel withdrew them all, the stop under a position along with the entry
it had given up. An amendment was refused if there was more than one. A market maker with three
bids moved the nearest by withdrawing three and joining two queues again at the back.

---

# Decision drivers

1. **At most one trades.** Whatever the bar, the queue, the auction or the moment.
2. **A pair is one risk.** What it counts for is what it can do.
3. **Where the data does not say which came first, the worse is assumed.** A backtest is not to
   be flattered by what a bar leaves out.
4. **A strategy says it once**, and it holds in a backtest, a replay, a paper session and at a
   venue.
5. **Two orders that name nothing are two orders**, as they have always been, to the byte.

---

# Decision

## 1. An order names what it is one of

`OrderTerms.one_of` is a name: a target and a stop both `one_of="exit"`. The orders of **one
strategy, in one instrument**, that name the same are a **set of alternatives**. What one of
them fills, from then on, is taken from each of the others, and one left with nothing is
withdrawn. In FIX that is *one updates the other*, by the quantity.

- Only a fill is taken. One that is cancelled, expires or is refused leaves the others.
- The names are a strategy's own. Two strategies' sets of one name and one price are two
  sets, and an alternative nets with no other strategy's order.
- A position scaled out of has a set for each part: a target and a stop for the first half,
  and for the second.
- Any order may be one of a set: a sale at the close beside a target, a market order that
  leaves now beside both, a breakout's buy stop beside its sell stop.

## 2. Within a bar

A bar says that it went through both prices and not in which order. The members of a set
have their turns so:

1. what the bar opened at or beyond, and what trades at the open;
2. between two prices inside the bar, **the one that leaves the strategy worse off at the
   close**: a stop before its target;
3. what trades at the close.

Every other order keeps the turn it was placed in. At a quote, a trade or a book there is one
price, and a set's orders have their turns as they were placed.

## 3. A set counts once

Of a set at most the largest purchase and the largest sale ever trade. That is all it counts
for wherever what is working is added up: the position long-only judges, a strategy's
target and its ceiling, the risk gate's exposures, a margin model's, a borrow's, a fund's
units to redeem, what stands in the way of a forced trade, and what a strategy reads in
`context.orders`. Cash is counted at the dearest of them.

An order asked for is judged **in place of** the others of its set, and not beside them.

Each keeps its own capital reserved. A target and a stop that only reduce a position hold
none. Two ways *into* one hold what each would take. One made smaller by a fill goes on
holding what it would still add, from where that fill has left the position.

## 4. Withdrawn, amended, and refused

- **A cancel or an amendment may name one order**, by its id, in `metadata["order"]`, as an
  election names its action. `on_order` tells a strategy the id, and `context.orders` has it
  (`OrderShare.order_id`). The rest work on, in their places. A name that is not working, or
  is another strategy's, is refused, and told.
- A cancel that names none withdraws all the strategy has in the instrument, as before, a whole
  set with it.
- An amendment that names none is of the only one there is or, of several, the one of its type
  and time in force, and of its set where it says one. So a stop is raised while its target
  stands. What it becomes is of the set still.
- An execution plan refuses an alternative: it works each order in children of its own. A
  package refuses to be one.

## 5. At a venue

The session keeps the set. When it hears of a fill it asks for that much less of each of the
others, by the road of ADR-0098: a cancel, or an amendment, of what it last asked the venue
for. The book moves when the venue says that it did it.

`BrokerOrder.one_of` carries a name no other set of the run's has. An adapter whose venue
links orders reads it, and what the venue then withdraws of itself is what the session would
have asked for. Such a venue may tell of the smaller stop before it tells of the fill. What it
has taken already is not asked for again, or a position would be left with half its stop.

## 6. Saved

The set is in the order's metadata, which every payload carries. A run is written at pipeline
version 10 for as long as an alternative works, because an earlier release would leave the
stop working beside the target that filled. A broker mirror that holds one is written at
version 3.

---

# Alternatives considered

- **Leave it to the strategy**, as ADR-0070 did. It is told of a fill after the bar.
- **Refuse a second order that would oversell.** The strategy has to choose between a target
  and a stop, and most need both.
- **One order with two prices.** It would be neither a limit nor a stop to a queue, a book or a
  venue, and could not hold three ways out, or a way in on either side.
- **Take the target first**, as a strategy would like. Its results would be better than it is.
- **Refuse a bar that reaches both.** A year of daily bars has some, and the run would stop at
  the first.
- **Withdraw the others at any fill**, *one cancels the other*. A target that sells a third of a
  position would leave the rest without a stop.
- **Pass one order's reserved capital to the next.** Two ways in would then hold what one
  does. What each would hold is priced at a different level, and an order that ends would have
  to value its neighbour. The ledger holds more than the one that trades will need.

---

# Compatibility

- **Additive.** `OrderTerms` and its constructors take `one_of`; `AllocationEngine.allocate`
  takes `alternatives`, a mapping of `SetOfAlternatives` to `Alternative`s; `OrderShare` gains
  `one_of`; `BrokerOrder` and `BrokerAdapter.to_broker_order` gain `one_of`.
- **A run no order of which names a set is the run it was**, to the byte. `one_of` is written
  only when it is stated. v4.2.1's and v4.3.0's frozen runs reproduce.
- **An amendment refused since v4.2 because the strategy had several orders** is made when one of
  them is of its type and time in force.
- `metadata["order"]` on a cancel or an amendment meant nothing before, and now names an order.

---

# Known limitations

1. **A venue that is not told of a set may fill two of it.** Between a fill and the venue's answer
   to what the session asks, the others work. Both fills are booked, and told.
2. **Each way into a position holds its own capital.** An account whose budget one of them would
   use whole is refused the second, and told.
3. **A bracket's exits work from the event after its entry fills.** They are placed when the
   strategy hears of the fill, so the bar the entry filled in is not one they can trade in.
4. **An execution plan and a package keep no sets.** A run that works its orders by a plan has
   its brackets refused, and told.

# Consequences

- A strategy with a stop and a target can be backtested on bars and believed, in the account it
  is for.
- The recipe for a bracket is two orders with one name, and no code to withdraw either.
- A strategy that manages its exits itself, order by order, is unchanged, and so is what it does
  at a bar that reaches both.
- A ladder of quotes is moved a rung at a time.
