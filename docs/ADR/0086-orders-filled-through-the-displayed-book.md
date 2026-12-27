# ADR-0086: Orders Filled Through the Displayed Book -- a Fill Policy That Takes Price After Price, and What the Run Keeps of a Book It Never Met

## Status

**Accepted** (2026-12-23), under the owner's mandate of 2026-12-23 (D-18), which
brings this work into v4.4.0 and delegates its engineering decisions. It settles
ADR-0070's known limitation 1 (ledger LIM-018, workstream W25) and reverses
nothing in it: a run whose fill policy does not walk the book fills as it did.

---

# Context

**One order, one price.** A marketable order trades at the event's price, for all
of its size or for what the best price displays. A run that replays a book of
twenty prices reads one. An order for ten times the best size either pays the
best price for all of it or is left with nine tenths unfilled.

**What size costs is then a guess.** An impact model charges it by a coefficient
the researcher chooses, in the very runs whose data shows the answer: the next
price, and how much is there.

**The book never met the order.** A replayed feed goes on displaying what a
simulated order took. An engine that walks it has to remember, or sell the same
displayed shares twice.

---

# Decision drivers

1. **A run that does not ask for this is what it was**, byte for byte.
2. **Nothing displayed is taken twice, and nothing not displayed is assumed.**
3. **Each price taken is an execution**: its own price, size, commission and
   place in the order.
4. **One rule for every order**, whichever path brings it to the market.
5. **The policy answers and the pipeline checks.** A policy is a researcher's
   own code.

---

# Decision

## 1. A fill policy may walk (`BookFillPolicy`)

`walk(context, levels, *, whole_units)` is a second, optional method of a fill
policy. It is given the displayed prices an order may take, best first, each a
`DisplayedLevel` with its size and what the run took of it already. It answers
with a `FillDecision` whose `fills` name the prices the order takes and how much
at each. A run whose policy defines it *walks the book*. Every other policy is
asked `decide`, as before.

`BookWalkFill(participation_rate, otherwise)` is the one shipped. It takes each
price in turn until the order is filled. `participation_rate` is the share of a
displayed size the run may take, over all its orders.

The pipeline refuses an answer the book cannot give: a price not offered, or out
of order, more than is left there, more than was asked for, or a part of a unit
in a run of whole ones.

## 2. What is displayed, and how long it stands

An instrument displays its depth book, or its quote as a book of one price a
side. The book **stands** from the event that shows it until the instrument

- trades at its best prices or beyond them,
- closes a bar beyond them, or
- splits.

What is left of it then is not known, and it does not stand again until it is
displayed again. A trade inside the spread met neither side, and leaves it.

## 3. What the run took

The run keeps, for each instrument, what its orders took at each price
(`WalkedBook`, in `ExecutionState.walked`). It is what the next order does not
find. When the book is displayed again:

- at a price still displayed, no more is kept than is displayed there: a size
  that fell below it was taken by others too, and what comes back is new;
- a price better than the deepest displayed, and not displayed, is gone;
- a price deeper than the book reaches is kept, since nothing says it is gone.

A quote reaches its own price, and an L2 feed as many as it has: a level its
update removes may only have left the feed's depth. An order-by-order feed names
every order resting, so its book reaches every price, and one with no order left
is gone however deep (V44-F32).

## 4. Which orders take

A market order, and a stop once reached, take. A limit order takes or rests **as
it finds the market when it gets there**:

| It reaches the market | Priced by |
| --- | --- |
| at the event that placed it | that event's book |
| at a later one, held by the fill timing or placed between events | the book as it was placed |
| after a latency (`POST_LATENCY_EVENT`) | the book its instrument's last event before then left |
| within a bar, its latency ending there | that bar's close |

It takes when its limit is at or through the best price displayed against it; or,
while no book stands, at or through the mark. An `IOC` or `FOK` order always
takes. One that takes stops before the first price that, with the run's
slippage, costs more than its limit, and rests with what is left. One that rests
fills as a resting order does.

**An order that would take waits while no book stands.** A wait is not an
attempt: it spends no turn of a `RestRemainder`. An expiry still ends it. When a
book stands and displays nothing on its side, there is nothing to take: a market
order is withdrawn and a limit order rests.

**An instrument that has never displayed a book or a quote** has none to wait
for. Its orders are filled by the policy named in `otherwise`, at the event's
price, or refused with the reason.

## 5. What still trades at one price

An auction, a bar's open under `NEXT_OPEN`, a stop reached inside a bar and a
resting limit reached by a print or a bar are each one price. `decide` answers for
them and the configured costs apply.

A resting limit that a displayed book crosses fills once, at its own limit and as
a maker, for what the crossing prices display and the run has not taken. A
one-sided book prices nothing, and gives a working order no turn, as before.

## 6. What an execution is

An order submits once and reports once for each price it takes, at one instant,
best first. Each report is partial but the one that fills the order. The order's
average price is what its size cost.

- **The spread and the impact are read, not modelled** (`BookSpread`,
  `BookImpact`): from the book's middle to its best price, and from there to the
  price taken. The configured models of the two are not charged; the slippage,
  commission, fees and tax are, on each execution.
- **A position is valued at its mark as soon as a fill is booked.** Elsewhere a
  fill's price values its position until the next event (ADR-0060). An order
  that walks a book pays its worst price last, so that would show what the walk
  cost as a profit, and raise the peak a drawdown is measured from.
- A sale to a displayed bid at or below zero is allowed where the instrument
  allows such prices.

## 7. Every path

- **An execution plan's children** take and wait as orders do.
  `AlgorithmBook.arriving` holds the limit children still to meet a book.
- **A package** is decided over each leg's book. It waits until every leg's
  stands, trades when every leg can be filled whole, and otherwise ends as it
  did.
- **A router** compares venues by what each charges on the best price displayed:
  the book is the same at all of them. While no book stands it asks that of the
  mark. A configured spread or impact, which the order will not pay, never decides.
- **A queue model** gives an order a place once it rests: at the event that left
  it resting, not while it waits.
- **External and event-only routing** ask no fill policy, and keep no book.

## 8. What is recorded

- `execution_assumptions` describes the policy, and says in `venue_conditions`
  where the prices came from. `frictionless` is false, whatever the configured
  costs: these orders cross a spread.
- The pipeline snapshot writes `execution.walked`, at version 10, only in a run
  that walks. An order still to meet a book says so in its metadata
  (`book_arrival`). An algorithm book is written at version 2 only while a child
  is still to meet one.

# Alternatives considered

- **Make it the default, or a field on `LiquidityCappedFill`.** Rejected: a run's
  description holds its fill policy whole, so every existing run would move.
- **One execution at the average price.** Rejected (driver 3): a commission is
  charged on each execution, and a researcher reads the prices.
- **An impact model fitted to the book.** Rejected: it is an estimate of what is
  displayed.
- **Go on taking from a book after a trade at its best prices**, less what
  traded. Rejected (driver 2): nothing says what was replaced, or what the trade
  took beyond the best price.
- **Refuse an order while no book stands.** Rejected: a feed of quotes and trades
  sends one after the other, and a moment later the book is displayed.
- **Forget what was taken at each new event.** Rejected (driver 2): the next
  packet would offer the same shares again. **Remember it for good** was rejected
  too: a level traded through and rebuilt is a new one.
- **Add `walk` to `FillPolicy`.** Rejected: no policy written outside AlphaLab
  would satisfy it.
- **Refuse the configured spread and impact models in a run that walks.**
  Rejected: they still price what trades at one price (section 5).

---

# Compatibility

- **Additive:** new names, and trailing defaulted fields and parameters.
- **A run whose policy does not walk is unchanged**: every figure, identity and
  payload byte.
- **An older release refuses** a payload of a run that walks, by its version.

---

# Known limitations

1. **The book is what the feed displayed.** Hidden size, a venue's own matching
   and what other traders would have done after a large order are not in it. A
   sampled feed displays each sample until the next.
2. **One book an instrument.** Two venues' feeds for one instrument are one book,
   as they are to the rest of the run.
3. **A commission with a minimum is charged on each execution.** A broker that
   charges it once an order is not stated.
4. **An order may wait long.** An instrument that quotes once and then shows only
   bars beyond that quote leaves an order that takes waiting. Give it quotes, or a
   policy that does not walk.
5. **The order gate reads the mark**, not what an order would pay: buying power is
   checked at the middle, as for any order. A walk the cash cannot pay stops the
   run at the execution it cannot pay.

# Consequences

- What a size costs is measured from the data where the data shows it. An impact
  model remains for a run without depth.
- Results from the two are not comparable, and a run says which it used.
- `tests/integration/test_orders_walk_the_displayed_book.py` and
  `test_walked_books_on_every_path.py` hold the figures by hand.
  `tests/regression/test_every_walked_execution_was_displayed.py` runs random
  feeds past an account of its own and asks that every execution was at a price
  displayed and not taken.
- Building it found a stop whose remainder waited for its stop price again
  (V44-F29, ADR-0060).
