# ADR-0098: What a Strategy Hears of Its Orders, and What It May Ask of a Venue

## Status

**Accepted** (2026-12-26), under the owner's mandate of 2026-12-23 (D-18), whose
seventh phase reviews the engine against its own strategy families and has the gaps it
finds built. This is the fourth (workstream W34). It completes the strategy feedback of
ledger EXE-005 and the live driver of ADR-0033, and gives the normalized venue events of
ADR-0044 a road into the book. It amends ADR-0024, whose terminal outcome told nobody,
ADR-0061, whose parent was announced and never spoken of again, and the refusals of
EXE-012 and FUT-029 for an order held at a venue. Since v4.5 (V45-F53, 2027-01-02) a request
risk refused names the limits it would have passed, `OrderEvent.breached`: each rule, what the
order came to and what is allowed.

---

# Context

**AlphaLab says that one strategy runs everywhere.** A backtest, a replay, a paper session
and a live one dispatch it through one engine, so what research showed is what trades.

**In a live session it was deaf.** The review ran each strategy family that lives on what it
is told: a stop behind every entry, one order withdrawing the other, a quote moved after
each trade. All of them work in a backtest through `on_fill` and `on_order`. At a venue a
strategy heard that its order had been accepted, and then nothing: not a fill, not a
rejection, not a cancel. The stop was never placed. The run's record held no trace of it,
because nothing had failed.

**The book was half deaf too.** `alphalab.broker.lifecycle` has normalized everything a venue
says since v3.9, and applied it to AlphaLab's mirror of the venue. Nothing took it further:

| What the venue did | What the book did |
| --- | --- |
| Rejected, cancelled or expired an order | kept it working, and its capital reserved, for good |
| Amended one to a larger quantity | raised at the first fill past the old one, and the session stopped |
| Refused a cancel | nothing, and nobody was told |

A host could end an order through `ExecutionPipeline.apply_terminal_outcome`, reaching into
`state.run` to do it.

**And a strategy could ask a venue for nothing.** Its cancel and its amendment of an order
held there were refused, with the advice that it was a request for the venue. The host was to
make it, and was not told that it had been wanted.

**A backtest had silences of its own**, in every release since v3.11, which gave a strategy
`on_order`:

| What became of a request | What its strategy was told |
| --- | --- |
| A parent worked by an execution plan filled, or expired unfilled | that it was accepted |
| A split, a merger or a settlement withdrew what rested in its instrument | nothing |
| Risk refused what `on_fill` or `on_order` had asked for | nothing |
| Allocation declined it: over the budget or a ceiling, off its lots, short in a long-only book | nothing |
| A cancel, an amendment or a package could not be made | nothing |

A stop behind an entry, larger than the run's largest order, left its strategy sure that it
was protected. So did the stop of a bracket in a long-only book, which takes the target and
declines the stop beside it. The reason was in the run's logs, which a strategy cannot read.

---

# Decision drivers

1. **One strategy, one contract.** What `on_fill` and `on_order` promise holds wherever the
   order is.
2. **The backtest is the oracle.** Given the fills a backtest made, a session's strategy hears
   the same things in the same order, and asks for the same.
3. **The venue is the authority** on what became of an order, and the book follows it.
4. **Nothing is said twice, or lost**, across a restart at any point.
5. **A run that none of this touches is unchanged to the byte.**

---

# Decision

## 1. What becomes of an order is told to whoever asked for it

A step tells of what it did, as it has. Now it tells of everything it refused, too:

- **a request declined** by allocation is told as one risk refused is: `on_order` says
  `"rejected"`, and why. `AllocationEngine.allocate(declined=)` says who had asked for it;
- **an amendment or a package that cannot be made** is told the same way;
- **a cancel that cannot be made** leaves an order standing, so `on_order` says where it
  stands, and why it does.

Whatever fills, ends or changes an order *outside* a step is kept as an `OrderNews`, with who
asked for the order, and is told at the **end of the next step**: a fill in `on_fill`, a
child's in `on_child_fill`, and then once, in `on_order`, where the order stands, with the
reason when one was given. That is:

- a fill, an ending or an amendment a venue reports, and a cancel it would not make;
- the end of a parent an execution plan works, told at the event that ended it, after its
  children's fills;
- what a split, an exchange or a settlement withdrew;
- a request made from `on_fill`, `on_order` or `on_child_fill` that was refused, and one
  accepted at a venue. A simulated order accepted there is told of at its instrument's next
  event, as it was.

The end of the step is where a backtest tells of its fills: the strategy has seen the record,
and a book that includes them. Timers, slices and observations are steps. For a market that is
quiet, `deliver_order_news` tells it at once (`ExecutionPipeline`, `RunEngine`,
`LiveSession`). At the end of a run there is no step to tell what is left, and it is dropped.

## 2. A session hears its venue

`LiveSession.apply_venue_events` takes what an adapter normalizes, in the order the venue said
it, and `advance(reports=)` takes it with a record. Each event moves the mirror by
`apply_venue_event`, as it has since v3.9, and then the book follows. What contradicts the
mirror is handed back as a break and changes nothing. A repeat is no break.

## 3. The book follows the mirror

- **An order the mirror holds ended is ended**, and its capital free, once the book has every
  fill the mirror counts. A cancel whose message overtook a fill's waits for it.
- **One whose quantity or limit the venue changed is changed**, before a fill that needs it.
  It keeps its identifier. What each strategy asked of it, and what it holds, move with it,
  judged by nothing: the venue has done it.
- **Whoever told the mirror.** An adapter may answer a cancel in the state it returns, with no
  event of it. `advance` brings the book up to the mirror for every order sent whole. The
  calls that ask do not, since a host may end the order there itself, as it had to.
- **A child of an execution algorithm moves the mirror alone.** What its end means for its
  parent is the algorithm's to say, and the caller runs it.

## 4. What a strategy asks of an order there is sent

A cancel or an amendment of an order held at a venue is kept as a `VenueAsk`, and
`route_working_orders` sends it, before the new orders, under the order's next attempt or
revision. The book does not move until the venue says that it did it.

- **An amendment is judged before it is asked**, by allocation and risk, as the replacement a
  simulated run would place; what they would refuse is refused, and recorded, and not sent.
  One that only takes from an order at its own prices is not judged.
- **What was never sent is carried out here**, and nothing is sent.
- **While the connection is down it waits**, as an order does.
- **A cancel stands** whatever is asked after it, and the latest of two amendments does.
- **An order held for an execution algorithm** is the algorithm's to withdraw. That is
  refused, as a plan's parent is in a backtest.

## 5. It survives a restart

What is still to be told and still to be sent is on the execution state (`untold`,
`unsent`), beside what a run knows of the books it walks, and in the pipeline's payload at
version 10 when there is any. A session saved with a fill still to tell tells it once after
it is restored, and one saved with a cancel still to send sends it.

---

# Alternatives considered

- **Tell the strategy as the fill is settled.** `settle` is given no context to call it with,
  and a strategy would hear of a fill before the record it came with, which it never does in a
  backtest.
- **Keep what is untold in the session's envelope.** A host that ends an order through the
  pipeline would be missed, and so would a backtest's own silences.
- **Keep it on the pipeline's state.** Every trading record rebuilds that state several times,
  and ADR-0030 holds it to sixteen fields for it.
- **Leave what allocation declines to its log**, as v4.3 decided for an amendment: "an order
  never placed is not one rejected". What risk refuses is never placed either, and has been
  told since v3.11. A strategy asks one question, and cannot see which of the two answered.
- **Tell of an intent that comes to nothing**, its target held already or its size less than a
  unit. Nothing was refused, and a strategy that restates its targets would be told so at
  every slice.
- **Tell a refused request at once.** What the strategy answers may be refused too, and the step
  would not end. A record later is soon enough, and it is bounded.
- **Move the book when a cancel is asked.** The venue may fill the order first.
- **Have the host carry a strategy's cancels.** It was not told of them, and each host would
  number, repeat and lose them in its own way.
- **End an order in the book inside `LiveSession.cancel`** when the adapter answers at once. A
  host that does it by hand, as v4.3 required, would find it already done, and be refused.

---

# Compatibility

- **Additive.** `ExecutionState` gains `untold` and `unsent`, with `OrderNews` and `VenueAsk` in
  `alphalab.execution`; `AllocationEngine.allocate` takes `declined`, a list of
  `DeclinedIntent`; `ExecutionPipeline` gains `deliver_order_news`, `apply_amendment`,
  `note_order` and `refuse_ask`, and `apply_execution_report` takes `child_id`; `RunEngine`
  gains `deliver_order_news`; `LiveSession` gains `apply_venue_events` and
  `deliver_order_news`, `advance` takes `reports`, and `route_working_orders` takes `rates`;
  `LiveStep` gains `heard`, a `HeardEvent` for each report.
- **A strategy hears what it did not**, and one that acts on it trades what it did not. No
  payload says that something was told: a run whose strategies answer nothing to it is the run
  it was. v4.2.1's and v4.3.0's frozen runs reproduce. What v4.3 did say, it says in the
  same words: a replacement risk refuses is told of under its own identifier, with risk's
  reason.
- **A cancel or an amendment of an order at a venue is no longer recorded as refused.** It is
  sent.
- **`apply_terminal_outcome`, called by a host for an order the session has since ended, raises**
  as it always did for a finished order.

---

# Known limitations

1. **A cancel at a venue takes time.** Until the venue confirms it the order works, holds its
   capital and may fill. An order sent with the cancel, to replace it, is judged with both
   standing. A simulated run withdraws at once.
2. **A venue is asked for a quantity and a limit.** `BrokerProtocol.replace_order` takes those,
   so another stop is refused: cancel the order and place one.
3. **An exercise, an election or a member's capital the run cannot carry out is recorded and
   not told.** It is no order. The strategy reads what it holds, and what it has, at its next
   event.

# Consequences

- A bracket, one order cancelling another, and a quote moved after each trade run at a venue as
  they ran in research, with no code of the host's between.
- A session's book holds the orders its venue holds, at the size the venue has them.
- A strategy that hears nothing more of an order can take it that the order still stands.
