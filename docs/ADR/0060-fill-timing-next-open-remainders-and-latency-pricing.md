# ADR-0060: Fill Timing at the Next Open, Resting Remainders, Strict Caps and Latency Pricing

## Status

**Accepted** (2026-11-17). It is the record the v4.3.0 plan needs before M8
(plan section J, gaps GAP-18, GAP-19, GAP-38 and GAP-53, workstream WS-11, and
the delegated decision D-V4). The owner delegated the programme's decisions
within the charter's principles on 2026-11-10 (ADR-0056), and this record is
that decision for fill timing, remainders, caps and latency.

It amends AC-29 (ADR-0014 decision 3, ADR-0021) for runs that declare a resting
remainder, and changes nothing for runs that do not. It reverses no accepted
ADR.

---

# Context

**How a simulated order fills today.** `ExecutionPipelineConfig.fill_timing`
has two members:
- `SAME_EVENT`, the default, fills at the price of the event that decided the
  order. No real order trades at the price that triggered it, and the run's
  `execution_assumptions` names this as optimistic.
- `NEXT_EVENT` leaves the order working until its asset's next event and fills
  it there, before the strategy is dispatched. For bars that is the next bar's
  **close**: one bar of delay, and the price at the end of it.

A daily strategy that decides at today's close and trades at tomorrow's open
cannot say so. It can declare an `OPG` order, which fills at the next daily
bar's open, but only on daily bars, and only order by order (GAP-18).

**A partial fill's remainder is cancelled in the same step** (ADR-0014
decision 3, AC-29). Under `LiquidityCappedFill` partial fills are routine, so a
large order trades one slice and the rest disappears. A capped policy given an
event with no size fills in full, the most optimistic outcome there is
(GAP-38).

**Latency moves only a timestamp.** A latency model stamps the fill later; the
price is still the deciding event's. A strategy whose orders take ninety
seconds to arrive is measured as if they arrived at once (GAP-19).

**The defaults are optimistic, and every one is stated** (GAP-53): same-event
timing, a frictionless cost model, fills on touch, and unlimited liquidity.
`execution_assumptions` names each, but nothing helps a researcher state the
conservative alternative in one place.

# Decision

Every change below is **opt-in**. A run that declares none of them keeps its
`result_id` and `configuration_id`, its snapshot bytes and its certificate
(AC-06). The default fill timing stays `SAME_EVENT` throughout 4.x (D-V4); 5.0
makes `fill_timing` required. (Settled in v4.4, D-21 and ADR-0101: the default stays, and
no version is named for another.)

## 1. `FillTiming.NEXT_OPEN`

A third member, `NEXT_OPEN = "next_open"`, appended to `FillTiming`.

- **It works the order as `NEXT_EVENT` does.** An accepted simulated order works
  until its asset's next market event, and has its first turn there, before the
  strategy is dispatched.
- **At a bar, a market order fills at the bar's open,** where `NEXT_EVENT`
  fills it at the close. That is the one thing `NEXT_OPEN` changes. Every other
  kind already meets the next bar from its open under `NEXT_EVENT`. A held
  limit order's first turn is a resting turn over the whole bar: it fills at
  the bar's better open, or at its limit when the bar trades through it. A stop
  is triggered by the bar's range, and fills at the price that reached it. An
  order sent after the close arrives at the open, and rests through the bar
  that follows.
- **A gap is a gap.** A bar that opens away from the previous close fills a
  market order at its gapped open, which is what an order sent overnight meets.
- **At a quote, trade or tick, the turn is `NEXT_EVENT`'s.** Those events have
  no open.
- **The fill is recorded at the instant of the event that delivered the bar,**
  as an `OPG` auction fill already is. The run keeps one clock: a fill is never
  stamped before an event the run has already processed for another asset.
  The price is the open, which was knowable when the bar opened, after the
  order was decided.
- **Auction orders are unchanged.** An `OPG` or `CLS` order keeps its own path.

**Amended in v4.4.0 (V44-F58).** "A held limit order's first turn is a resting turn"
is so of one priced to rest. A limit order takes or rests **as it finds the market when
it gets there**, which is what an order that trades at the event placing it always did,
and what ADR-0086 states of a displayed book. Held to a later event by the fill timing,
by its latency, or because a slice, a timer or a fill placed it, one whose limit the market
was already within was filled as if it had waited: at its own limit from a quote or a
print, however much better the market was, and at a bar's open with no spread, slippage or
taker's commission. A backtest that sent generous limits in place of market orders paid
nothing to trade. The rule now, under every timing:

- **It is to take when what its instrument last showed was within its limit**: the other
  side of a quote, at the limit or better; a print or a bar's close that is better than it.
  At the very price printed it joins those already there.
- **It takes at the first price it meets**, as a market order held to the same turn does:
  a quote's, a print's, or the open of a bar it is there for -- the close of one it is
  not -- and pays what taking costs, when that is within its limit.
- **Otherwise, and with what it leaves, it rests**, and fills as a resting order does.
- **An immediate-or-cancel or fill-or-kill order never waits**, so it takes wherever its
  limit was, or goes: at a bar's open, and not at a price the bar came to later. That is
  what ADR-0086 says of one in a walked book.

An order after a latency is priced by its instrument's last event before it arrived; one
sent into a halt, or outside its venue's band, by the last before trading resumed. A
reopening auction is in itself a first turn: a limit order that waited for it rests with
what it leaves, and an immediate one is withdrawn. An execution plan's limit child is held
to the same. Under a queue model one that takes waits in no queue; a model that reads the
recorded orders says itself what an order meets at its first turn (ADR-0087). An order
that is to take says so in its metadata, as `to_take`, until it has, and nothing of it
after, so a run whose orders fill as they did keeps its identity; where its instrument
displays a book the run walks, ADR-0086 governs.

**Amended in v4.4.0 (V44-F27).** "After the order was decided" was stated and not
held to. A bar arrives when it closes, and any order working then was given all
of it, the part before the order was placed included. An order decided at another
instrument's close filled at an open from that morning. One decided at a quote, by
a timer or at a finer bar filled from a range already over. The rule, for every
working order under every timing:

- **An order has a bar's open and range only when it was in the market as the bar
  opened.** One that got there later meets the bar's close alone, as a resting
  order: a market order fills at the close, a limit order at its limit if the
  close is at or through it, and a stop is judged at the close. An `OPG` order
  waits for the next opening it is there for; a `CLS` one takes part in the close
  it was there before.
- **Under `NEXT_OPEN`, a bar that closed as the order was decided is not the next
  bar.** It gives the order no turn, whichever of the instant's records came
  first. Under `NEXT_EVENT` the next event is the next event, and may be another
  instrument's bar of the same close.
- **When a bar opened.** At the start of its interval, or at its asset's previous
  bar of the same interval when that closed later. A daily-or-longer bar opens
  with its session, by the calendar declared for the listing venue. Without a
  calendar, or on a day it does not state, an order decided inside the bar's
  interval is taken to have missed the open, since nothing says it had not
  passed.
- **A latency is still taken to be shorter than the break between sessions**
  (section 5): a daily-or-longer bar is judged by the decision, but for an order
  that reached the market only as it closed, which was there for none of it.
- **A halt inside a bar.** A bar that opened before a halt began shows no
  reopening print, so its orders have continuous trading's turn there, under
  this rule. One that opened within the halt opens at the reopening
  (ADR-0051, decision 33).

A quote, a print and a tick are of one instant, and are unchanged.

## 2. The intraday opening rule

With a calendar declared for an order's listing venue
(`ExecutionPipelineConfig.calendars`), a bar whose interval does not lie within
one of that venue's sessions does not give a `NEXT_OPEN` order its turn: a
pre-market or post-market bar passes it by, and the first bar within a session
fills it. So an order decided after a session's last bar fills at the next
session's first bar's open. A daily, weekly or monthly bar is a session bar and
is always in session. Without a calendar, every bar is in session, as every
run assumes today. An order that declares `OPG` goes to the opening auction by
its own path.

## 3. `RemainderPolicy`

A run-level policy for what a partial fill leaves, on
`ExecutionPipelineConfig.remainder`:
- **`CANCEL`, the default:** today's rule. The remainder is cancelled in the
  step that partially filled it, and its reservation is freed (ADR-0014
  decision 3).
- **`RestRemainder(events=n)` or `RestRemainder(seconds=s)`:** exactly one is
  stated. The remainder keeps working, with a turn at each of its asset's
  following events, for `n` of them or until `s` seconds after the partial
  fill. It is then cancelled, and what it holds is freed. Its turns are the
  order's own kind: a market remainder makes a market attempt at each event.

Only an order that would otherwise be cancelled for its remainder rests. A
limit order's remainder already rests at its limit. An immediate-or-cancel or
fill-or-kill order is withdrawn after its first turn, whatever the policy.
Under a resting remainder, AC-29 reads: a fresh order per event, and a partial
remainder cancelled when its declared rest ends.

**Amended in v4.4.0 (V44-F29).** What a partly filled stop leaves is a market
order's remainder: the stop was reached, and is not asked for again. It had been.
A remainder of a stop had a turn only at an event whose price reached the stop
once more, and no other event was counted, so it could wait past its rest and
never be withdrawn. It has its turn at every event of its asset now, and its
rest ends when it was stated to. The order records when it was reached
(`Order.triggered_at`), as a stop-limit's does.

## 4. Strict caps

A new policy, `StrictLiquidityCappedFill(participation_rate)`. Given an event
with no size it **refuses**, raising `ExecutionValidationError` that names the
asset and instant: a run that declared a cap cannot apply it to data without
sizes, and is told so instead of filling in full. Otherwise it decides as
`LiquidityCappedFill` does. It is a new class rather than a field on
`LiquidityCappedFill`, because a run's description writes every field of its
fill policy, and a new field would move every existing capped run's identity.

## 5. `LatencyPricing`

A run-level choice on `ExecutionPipelineConfig.latency_pricing`:
- **`STAMP`, the default:** today's rule. The latency model moves the fill's
  timestamp and nothing else.
- **`POST_LATENCY_EVENT`:** an order cannot meet the market before its latency
  has passed. Its first turn is its asset's first event at or after the
  decision instant plus the latency model's draw for the order. That event
  prices the turn as the run's fill timing prices it: at the open of a bar
  under `NEXT_OPEN`, at the event's price otherwise. Events before then pass
  the order by. The fill is stamped at the event, since the latency was spent
  waiting for it. A latency longer than the bar interval therefore fills at a
  later bar's price, which is the plan's acceptance.

## 6. Conservative choices, stated by builders

`alphalab.runtime.assumptions.conservative_execution` returns a pipeline
configuration and a fill policy that state the conservative choice in every
role the researcher has not:
- `NEXT_OPEN` fill timing;
- `POST_LATENCY_EVENT` latency pricing;
- a `StrictLiquidityCappedFill` at the stated participation rate.

It takes the cost model, the participation rate and the latency model as
required arguments, and refuses a frictionless cost model. A builder that
invented costs would put a number nobody chose into a run. It changes no
default. Its choices appear in `execution_assumptions`, whose `optimistic` is
empty for its output.

## 7. What is recorded

- `execution_assumptions` gains `remainder` and `latency_pricing`. Each appears
  in `settings()` only when declared, as `queue_model` does, so an undeclared
  run is identified as before. `fill_timing` and the fill policy's description
  carry `NEXT_OPEN` and the strict cap.
- The pipeline snapshot writes `remainder` and `latency_pricing` only when they
  are not the defaults. M8's persisted additions share one schema step, 8 to 9,
  written only when a run declares one of them; ADR-0061 adds the venues to
  it. A run declaring none writes version 8, byte for byte.
- `FillTiming.NEXT_OPEN`, `LatencyPricing`'s members and `RestRemainder` are
  persisted names, held by the persisted-name test.

# Settled at implementation (2026-11-17)

1. **`NEXT_OPEN` and the opening rule.**
   - **Held as `NEXT_EVENT` holds.** Both timings hold every simulated order to
     its asset's next event (`_HELD_TIMINGS`). A market order's turn at a bar of
     its asset takes the bar's open as its price (`_opening`). Every other turn,
     and every other order kind, is `NEXT_EVENT`'s.
   - **Out of session.** With a calendar declared for the asset's listing
     venue, or a default one, an intraday bar is in session when one window of
     the trading day its interval starts in holds the whole interval, from its
     start to its stamp. A bar out of session gives no order a turn and moves
     no queue, but an order whose expiry it reaches still expires. A day limit
     order decided in session therefore expires at the close, as it does today.
   - **Plan children are not governed by it.** Under `ALGORITHMIC` routing the
     parents go to the plan and the children are worked at the events their
     algorithm schedules, as under `NEXT_EVENT`.
   - **How the book values the fill.** A fill at the open values its position
     at the open until the next event, of any asset, re-marks it at the market
     price, as every fill priced away from its event's mark already is: a
     resting limit's, an `OPG` auction's. The book re-marks lazily (PRF-001),
     and changing that would move existing runs' identities. (A run that takes
     the displayed book, v4.4's ADR-0086 section 6, re-marks at once: it is a
     run no earlier release has recorded.)
   - **Schema 9.** The pipeline snapshot writes version 9 exactly when a run
     declares an M8 option, today a `NEXT_OPEN` fill timing, and version 8
     otherwise. It reads version 8 through an identity step. A payload whose
     declared version is not the one its own configuration implies is refused,
     so one state has one payload.
   - **Tests.** `tests/regression/test_next_open.py` holds hand-calculated fills:
     - at daily bars: 103 at the open, where `NEXT_EVENT` fills at 105 and
       `SAME_EVENT` at 100;
     - at one-minute bars across a session boundary: 101 at the next
       session's first open with the calendar, and 99 at the post-market bar
       without it;
     - limit and quote turns identical to `NEXT_EVENT`'s;
     - expiry on an out-of-session bar;
     - the assumptions;
     - a resume at version 9.

     The independent ledger now holds daily bars under all three timings, each
     fill's price held to its timing's rule
     (`tests/regression/test_accounting_matches_an_independent_ledger.py`).
2. **Resting remainders and strict caps.**
   - **The configuration.** `ExecutionPipelineConfig.remainder` is a
     `RestRemainder` or `None`. `None` is section 3's `CANCEL`, today's rule,
     taken by the same code path as before.
   - **The allowance lives on the order.** At the first partial fill it is
     recorded in the order's metadata: the turns left, or the instant the rest
     ends. It is written through `OMSEngine.annotate`, which logs no event, as
     `trigger` logs none: it is not a lifecycle transition. The OMS snapshot
     already carries an order's metadata, and the keys appear only in a run
     that declares the policy, so no OMS schema moves.
   - **Spending it.** Every later turn spends one turn of an events-bounded
     rest, whether it fills partly or not at all. A turn that fills nothing
     keeps the remainder working instead of closing it, until the rest is
     spent. A seconds-bounded rest is checked before the turn. An event at or
     after its end withdraws the remainder without a turn. Either way the
     remainder is then cancelled, as section 3 says, and its reservation is
     freed.
   - **Who rests.** Only a market turn's remainder rests. An
     immediate-or-cancel or fill-or-kill order is withdrawn after its first
     turn, and a limit order's remainder rests at its limit, as before.
   - **Strict caps.** `StrictLiquidityCappedFill` is its own class, validating
     its rate as a `Decimal` in (0, 1]. A quote, bar, trade or tick always
     shows a size, so the refusal meets the events that show none, such as
     book updates. It is held at the policy itself.
   - **What is recorded.** The configuration record writes `remainder` only
     when declared, so a run declaring none keeps its payload. A declared one
     makes the payload version 9.
   - **Section 7's "gains `remainder`" is settled differently.**
     `ExecutionAssumptions` gains no field. The remainder is appended to the
     fill policy's description only when declared, as a maker commission is
     appended to the costs'. An experiment's identity holds its
     `ExecutionAssumptions` whole (`canonical_experiment_key`). A new field,
     even one defaulting to `None`, moved the pinned reference experiment's
     identity and an assessment's in the commit's first gate. The same holds
     for every execution option this ADR and ADR-0061 add.
   - **Tests.** `tests/regression/test_remainders_and_strict_caps.py` holds
     hand-calculated fills: 30 under `CANCEL`, 90 resting two events, and 60
     resting 1.5 seconds. They also cover:
     - a turn that fills nothing;
     - an immediate order;
     - the strict refusal;
     - the descriptions;
     - a resume at version 9.

     The bar ledger draws each remainder policy too.
3. **Latency pricing.**
   - **The configuration.** `ExecutionPipelineConfig.latency_pricing` is a
     `LatencyPricing`, `STAMP` by default: today's rule, by the same code path.
   - **The ready instant lives on the order.** Under `POST_LATENCY_EVENT` a
     simulated order's ready instant is its decision instant plus the latency
     model's draw for it, the `calculate(order_id, instant)` the simulator
     stamps with. When that is after the event, the order is held and the
     instant is written to its metadata through `OMSEngine.annotate`. A
     same-event order with no latency trades at its event, as before.
   - **On its way.** At each event of its asset before then, the order has no
     turn and moves no queue. It does not join a queue at the event it was
     placed on, and starts its first turn from an unknown queue, as an order
     placed at another asset's event does. An order whose expiry an event
     reaches still expires. In a reopening auction an order counts as having
     waited when its ready instant, not its placement, came before the halt
     ended; one still on its way takes no part.
   - **Section 5's price at a bar's open is settled for the bar the latency
     ends within.** An order that reached the market inside an intraday bar
     was not there at its open or through its range. Its first turn there is
     an arriving one: it meets the bar's close alone, as an order placed at
     that bar does. A market order fills at the close, under `NEXT_OPEN` too;
     a limit order takes it when marketable and rests otherwise; a stop is
     judged at it. Section 5 as written filled the order at an open from
     before it was in the market, and section 6's `conservative_execution`
     states `NEXT_OPEN` with `POST_LATENCY_EVENT`. A daily-or-longer bar is a
     session, met from its open: its interval holds the break between
     sessions, when nothing trades, and a latency is taken to be shorter than
     that break.
   - **Only the first turn arrives.** The order's first turn after its latency
     is recorded in its metadata too. A later bar whose interval also holds
     the ready instant gives the order a resting turn, not another arriving one.
     (Amended in v4.4, V44-F27: that resting turn is at the close alone when the
     bar, a coarser one, opened before the order was there. Bars stamped closer
     together than their interval each open at the one before, as they did.)
   - **The stamp.** The fill is simulated with no latency, so it is stamped at
     the event, the latency having been spent waiting for it. An execution
     plan's children are not governed by it, as with the fill timings.
   - **What is recorded.** The configuration record writes `latency_pricing`
     only when it is not `STAMP`, and the payload is then version 9.
     `execution_assumptions` appends `; pricing=post_latency_event` to the
     latency's description only when declared: section 7's "gains
     `latency_pricing`" is settled as the remainder's was.
   - **Tests.** `tests/regression/test_latency_pricing.py` holds
     hand-calculated fills:
     - at one-minute bars with 90 seconds of latency, 102 at the close of the
       bar the latency ends within, under every timing, where `STAMP` fills at
       100, 101 or 99;
     - with 30 seconds, 101 at the next bar's close, never its open of 99;
     - with none, every timing as under `STAMP`;
     - at daily bars, 103 at the next session's open.

     They also cover a drawn latency, a limit arriving within a bar, expiry on
     the way, quotes, queues, both kinds of reopening auction, the description
     and a resume at version 9. The bar ledger draws each pricing, and checks
     that no fill comes before its order's latency has passed.
4. **The conservative builder.**
   - **Its signature.** `conservative_execution(pipeline, *, costs,
     participation_rate, latency)` lives in `alphalab.runtime.assumptions`
     and is exported from `alphalab.runtime`. It returns the configuration and
     the fill policy to run it with: section 6's three choices, `costs` and
     `latency` as the simulator's cost and latency models, everything else
     `pipeline` states kept.
   - **Refusals.** A cost model whose every role charges nothing by
     construction is refused with a `RuntimeValidationError`, read through the
     simulator's own `is_frictionless`, so a maker commission set on the
     simulator counts. A rate outside `(0, 1]` is refused by
     `StrictLiquidityCappedFill` itself.
   - **No default moves.** The builder replaces fields of the configuration
     it is given. `ExecutionPipelineConfig`'s defaults stay `SAME_EVENT` and
     `STAMP` (D-V4).
   - **Tests.** `tests/regression/test_conservative_execution.py`: the three
     choices and nothing else changed; `execution_assumptions` naming no
     optimism; both refusals; and a run filling ten shares at the next open of
     103 with a cent a share in commission, 1,030.10 in all.

# Compatibility

- Additive: a new `FillTiming` member, two new configuration fields with
  defaults that are today's behaviour, two new types and a builder.
- No identity, digest or persisted byte moves for a run that declares none of
  them.
- A payload written with any of them is version 9, which v4.2.1 refuses, as it
  refuses any payload newer than itself.

# Known limitations

None is accepted at drafting. What implementation settles, or defers, is
recorded below.

# Consequences

- A daily strategy can be measured at the next open in one declaration, and an
  intraday one across a session boundary.
- A capped run can keep working its order instead of discarding what one event
  could not fill, and cannot silently fill in full on data without sizes.
- Latency can cost what it costs.
- The conservative run is one call, and the optimistic default stays stated
  until 5.0 removes it.
