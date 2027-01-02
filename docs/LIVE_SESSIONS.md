# Live Sessions: A Strategy at a Venue, and What the Host Delivers

`alphalab.runtime.live.LiveSession` runs the same strategy code and the same
execution pipeline as a backtest. The difference is that orders go to a venue
through a broker adapter, and the world arrives as the host hears it. This
guide covers how a session is driven, what a host delivers to it as data, how
it restarts, and how what it heard is replayed. Example 93 is a session told of
a halt and a band, replayed to the same decisions; example 103 restarts one.

A live session is AlphaLab's half of live trading. The venue adapter, the
credentials and the supervision are the host's (`docs/INTEGRATION.md`,
`SECURITY.md`).

---

## Driving a session

- **`LiveSession.initialize(config, strategies, broker, routing)`** starts a
  session. `config` is a `RunConfig` in `ExecutionMode.LIVE` whose pipeline
  routes externally; a paper run in any other mode is a `TradingSession`'s, so
  an order is never both simulated and sent. `broker` is the venue's mirror,
  and `routing` names the venue and currency. A currency the run does not settle
  is refused here, `routing`'s or the venue account's, before anything is sent:
  the first fill could not be booked (v4.4).
- **`connect(state, adapter, now)`** connects the adapter. The adapter is passed
  to each call and never held in state, so a restarted process supplies
  whichever adapter it constructs.
- **`advance(state, record, contexts, adapter)`** delivers one market record.
  The strategies decide, the pipeline accepts or refuses, and what is accepted
  is routed to the venue. `close_slice` and `deliver_observation` do the same
  for a completed instant and an arriving record of external data.
- **What the venue says** comes back through the adapter, as fills
  (`advance(executions=)`, `settle`) or as everything it reports, in order
  (`advance(reports=)`, `apply_venue_events`): see the next section. A cancel or an
  amendment asked twice is sent once, before and after a restart, by the session's
  request ledger. A venue's fill does not say what currency it
  is in. It is booked in the one the run's instrument registry says its
  instrument trades in, and in `routing`'s where no registry describes the
  instrument. A fill that names another of AlphaLab's instruments than its order
  is for is a break, and is not booked (v4.4).
- **A fill is booked whatever the cash** (v4.4). It happened. What the cash does not
  cover, a cent of slippage or a commission on an order sent for all of it, is a debit
  in the book, and leaves nothing to buy with until a sale or a deposit makes it good.
- **A fill of an order the session had ended is a break** (v4.4): a cancel and a fill
  that crossed. It is in `state.open_breaks`, nothing is booked, and the fills reported
  with it are. Reconcile with the venue to settle it.

## What the venue says, and who hears it

An adapter translates each message its venue sends into a
`alphalab.broker.lifecycle.VenueEvent`: an acknowledgement, a fill, a rejection, a cancel
or an expiry, an amendment, a cancel refused, a position, a balance. Give them to the
session in the order they came:

```text
state, step = LiveSession.advance(state, record, contexts, adapter, reports=events)
for heard in step.heard:            # the event, what the mirror made of it, and its fill
    if heard.is_break: ...          # the two disagree: reconcile
```

`apply_venue_events(state, events)` takes them without a record. Either way (v4.4,
ADR-0098):

- **The mirror moves, and then the book.** An order the venue ended is over in the book too,
  and the capital it held is free; one it amended is the size the venue has it. A fill is
  booked as above. An ending that overtook a fill waits for the fill.
- **The strategies that asked for the order are told**, as in a backtest: `on_fill`, then
  `on_order` with where the order stands and the venue's own reason, at the end of the
  record's step. A stop behind each entry, an order that withdraws another and a quote moved
  after each trade run here as they ran in research. Until v4.4 a strategy at a venue heard
  that its order was accepted, and nothing after.
- **What they ask of an order at the venue is sent.** A strategy's `CANCEL` goes out as a
  `CancelRequest` and its `AMEND` as a `ModifyRequest`, with the next step's orders and before
  them. The order stands until the venue says otherwise, and may fill meanwhile. While the
  connection is down they wait.

**When the market is quiet**, a fill need not wait for a price to be acted on:

```text
state, heard = LiveSession.apply_venue_events(state, events)
state, routed, sent = LiveSession.deliver_order_news(state, adapter, contexts, now)
```

What was settled and not yet told, and what was asked and not yet sent, is in the envelope,
and is told and sent once after a restart. Example 106 runs one strategy in a backtest and at
a stand-in venue, and restarts it between a fill and its telling.

**Orders that are alternatives** (`OrderTerms.one_of`, ADR-0099) are two orders to a venue
that is told nothing more. When one fills, the session asks for that much less of the
others, with the next orders it sends. Either may fill before then, and both fills are
booked. `BrokerOrder.one_of` names the set, for an adapter whose venue links orders itself:
it withdraws the other sooner than anybody can ask, and says so as it says anything else. It
may say so before it tells of the fill: what it has taken is not asked for a second time.

**What an order says, its venue is told** (v4.5,
[ADR-0140](ADR/0140-a-venue-is-told-what-an-order-says.md)). `BrokerOrder` carries its kind, its prices,
how long it lasts (`tif`) and until when (`expire_at`), the venue its strategy named (`venue`), and the
set it is one of (`one_of`). An adapter whose venue takes no order with an end withdraws it by then.

**An order that names its algorithm is yours to work.** Say by which you do, in the configuration:

```text
config = replace(config, pipeline=replace(
    config.pipeline, host_algorithms=frozenset({"patient"})
))
...
for parent in state.held_orders:                       # never sent whole
    by = parent.metadata["algorithm"]                  # "patient"
    state, sent = LiveSession.route_child(state, adapter, parent, child, now, capability=None)
```

`release_children` says what is due, as it does in a backtest, and the strategy hears of each child's
fill. One that names an algorithm you do not work is refused, and its strategy told.

**A package at a venue** (v4.5, [ADR-0138](ADR/0138-a-package-goes-to-its-venue.md)). A
strategy that trades spreads asks for a `PACKAGE`, its legs together or not at all. What a venue
does with one is the venue's, so the configuration says: `packages_at_venue`.

- `PackagesAtVenue.WHOLE` sends it as one order, through an adapter that is a `PackageBroker`: a
  `BrokerProtocol` with `submit_package(state, package, timestamp)` beside the rest. `package` says
  how many, at what price for one if it has a price, and holds each leg as an order under a handle
  of its own. The adapter puts every leg in the state it returns; the venue's fills and endings are
  reported by leg, as any order's are. `connect` refuses an adapter that has no such method.
- `PackagesAtVenue.AS_LEGS` sends each leg as an order of its own, all at once, if each may be sent
  alone. One may then fill without the other. The strategy is told and deals with it.
- `PackagesAtVenue.REFUSED`, the default, refuses it and tells the strategy.

A cancel naming the package's label asks for each leg to be withdrawn: an adapter that holds them
as one order withdraws it at the first and answers the rest as done.

**What only the holder of the account can do** (v4.5,
[ADR-0139](ADR/0139-a-session-exercises-nothing-itself.md)) is not an order, and a session does not
do it. A strategy's `EXERCISE` or `CONVERT` moves nothing. It is recorded as an `ExerciseRefused` or a
`ConversionRefused` that says whose, of what and how many: instruct the broker, and book it when it is
done, for the strategy that asked:

```text
for asked in state.run.pipeline.strategy.events:          # the ones since the last step
    if isinstance(asked, ExerciseRefused): ...            # tell the broker
state = LiveSession.exercise(
    state, Exercise(asked.asset_id, asked.contracts), now, part={asked.strategy_id: asked.contracts}
)
```

`LiveSession.apply_exchange` books a conversion. Until v4.5 a session booked an exercise itself, and
nobody had asked the broker for it. An `ELECT` has never moved a book: pass it to the custodian, by the
date the action's notice gives.

An order worked in children is told of by `on_child_fill`. When its algorithm is done with
less than all of it, end the parent with `ExecutionPipeline.apply_terminal_outcome`: its
strategy is told at the next step.

## What an order is called

An order goes to its venue under a handle derived from its identifier:
`ALB-<order id>`. Sending it again therefore addresses the same order, which is
what makes a retry after a lost answer safe. It is safe only while no other order
is ever called that, so where identifiers come from matters here as it does not in
a backtest.

- **Leave `RunConfig.seed` unset**, its default, unless a session's identifiers
  have to repeat. They are then random, and no two sessions, days or restarts
  share one. A configuration built for a backtest usually has one: pass
  `replace(config, seed=None)`, as example 93 does.
- **A seed names the orders of every session started from it alike.** Two running at
  once, or the same one started again tomorrow, send different orders under one
  handle. Start each on a branch of its own:

```text
state = LiveSession.initialize(config, strategies, broker, routing)   # in id_scope(seed)
with LiveSession.resume(state, branch="2026-12-26 session 1"):
    ...
```

- **Run the whole session inside its scope.** A seeded session called with no scope
  open is named at random, which is safe and is not what its seed says; a
  reproducibility manifest refuses it.

## What the host delivers, and the rule they share

The host hears things from venues and vendors during the session, and hands
each to the session as data:

| Call | What arrives | Ledger |
| --- | --- | --- |
| `deliver_observation` | A record of external data: a fundamental, an event, an alternative-data point | OFE-009 |
| `deliver_surface` | A volatility surface | FUT-039 |
| `deliver_auction` | A venue's auction book or indication | FUT-043 |
| `deliver_halt` | A halt, or its end as a later version of its notice | FUT-044 |
| `deliver_band` | A price band | FUT-044 |
| `deliver_reference` | A reference price a declared band rule is computed around | FUT-044 |

They share one rule. **A delivery is known when it arrives.**
- One stamped as known earlier is recorded as known at the session's clock.
- One claiming to be known later than the clock is refused.
- From the recorded instant on, and never before, the order gate applies it
  and the strategies are shown it.

A halt stated as starting before it was heard stops trading from when it was
heard, since what traded before it was announced has traded.

**What is known ahead goes on a schedule** (v4.4, ADR-0095): exchange rates, timers,
dividends, interest, borrow fees, splits, expiries, everything a backtest takes as
one. The session takes the same `RunSchedule`:

```text
inputs = LiveSession.inputs_for(state, schedule)
state, step = LiveSession.advance(state, record, contexts, adapter, inputs=inputs)
inputs = step.inputs
```

- **With each record**, what comes before its instant is applied first, and the step
  converts at those rates.
- **While the market is quiet**, `deliver_due(state, inputs, adapter, contexts, now)`
  applies what is dated at or before `now` and sends what the strategies asked for. A
  timer fires when the session's clock says so, record or none.
- **What arrives during the session** joins it: `inputs.joined(RunSchedule.of(...))`.
  An entry that belongs before one already applied is refused; date it when it came.
- **After a restart**, `inputs_for` with the same schedule goes on from where the
  envelope says the session had got to. Nothing is applied twice.

**Venue controls in particular** (FUT-044):
- **Provenance.** Each delivery carries its source, its notice and its version.
  A later version of the same notice replaces it: a halt's end, or a band
  corrected.
- **Bands.** A delivered band is the venue's latest word and is read before a
  declared one. A delivered reference joins the declared references, and a
  declared band rule is computed around whichever took effect last.
- **What strategies see.** `context.universe.halted` and
  `context.universe.price_band` show what is in force and known now.
- **Nothing is routed by a delivery.** What a venue does with orders already
  working there is the venue's, and its reports say.
- **Auction reopenings are declared.** A halt that reopens by auction is
  declared before the run, with its books; a delivered halt reopens by
  continuous trading.

## Restarting

`alphalab.runtime.live_snapshot.capture` writes the session as one envelope:
- the run, its market state holding everything delivered;
- the venue's mirror;
- the request ledger;
- the held orders.

`restore` rebuilds it from the envelope and the live objects no payload can
hold: the strategy instances, the sizing model, the simulator, the instrument
registry and the fill policy. A registry whose terms changed between sessions
is refused, unless `registry_changed=True` states that the host updated its
reference data (FUT-041). A run delivered no controls writes the same payload
it always has.

**Save before you send.** An order sent after the last save is one the venue holds
and the envelope does not. `advance` with `route=False` stops before the venue:

```text
state, step = LiveSession.advance(state, record, contexts, adapter, route=False)
store(capture(state))                                     # it holds every order decided
state, routed, events = LiveSession.route_working_orders(state, adapter, now)
```

Restored from that, a session sends the order again under the same handle, and the
venue recognises it. A venue that does not refuse a repeated client order
identifier has to be asked what it holds first.

**Then take the session up**, in the scope `LiveSession.resume(state)` opens. How
depends on what may have happened since the save:

| The envelope was saved | Take it up with | The next order is called |
| --- | --- | --- |
| before each sending, or after the last order was sent | `resume(state)` | what it would have been |
| and an order may have been sent since | `resume(state, branch=name)` | something no order was ever called |
| by a session with no seed | either | something random |

`name` is one no other restart has: the instant it is made, or a count kept outside
the envelope. It is recorded in every envelope saved after the next step, and a
session restored from one of those continues on it. Taken up without a branch from
an envelope that is behind, a seeded session calls its next order what it called the
lost one. A fill of the lost one is then a break when it is in another instrument,
and cannot be told apart when it is in the same (V44-F49, ADR-0094).

**Ask the venue what it holds** either way
(`alphalab.broker.reconciliation.reconcile_snapshot`). An order it has and the
session does not is reported as unknown here: decide whether to cancel it before the
session goes on.

What an adapter names from the run's own stream is in the envelope too, since v4.4: a
seeded paper session saved anywhere continues as the uninterrupted one. An adapter
the host writes names its events itself, or with `new_id` inside the session's scope.

## Replaying what was heard

Everything a session heard is in its run's market state, each item with the
instant it was recorded at: `state.run.pipeline.market.controls` and
`state.run.pipeline.market.auctions`. A backtest over the same records, with
those deliveries as a schedule, decides as the session did:

```text
heard = state.run.pipeline.market.controls
BacktestEngine.run(config, records, strategies, contexts,
                   schedule=RunSchedule.of(controls=heard))
```

`examples/93_a_live_session_told_of_a_halt_and_a_band.py` does exactly this
and checks that every decision is the same.
`tests/integration/test_live_controls.py` holds each criterion of FUT-044:
- gating and display from the knowledge instant;
- a halt's end as a later version;
- bands and references;
- provenance written only when delivered, and a replay paused anywhere
  resuming to one result;
- a live session's record replayed to the same decisions.

## What is the host's

- **The venue adapter and its credentials.** A `BrokerProtocol` the host
  writes, and a `PackageBroker` where its venue trades several orders as one; AlphaLab names no
  vendor.
- **Supervision.** When to stop, and who is told.
- **Isolating untrusted strategy code.** A separate process is not a sandbox.
