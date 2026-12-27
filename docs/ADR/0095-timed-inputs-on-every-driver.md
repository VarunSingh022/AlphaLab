# ADR-0095: What a Run Is Told Between Its Records, Told by Every Driver

## Status

**Accepted** (2026-12-26), under the owner's mandate of 2026-12-23 (D-18), whose
seventh phase reviews the engine against its own strategy families and has the gaps it
finds built. This is the first (workstream W34). It amends ADR-0030, whose table of
drivers it leaves as it is, and ADR-0069, whose environment takes one more declared
choice.

---

# Context

**A run hears more than its market records.** An exchange rate, a timer, a dividend, a
period's interest, a borrow fee, a split, a release, a contract's expiry: each has its
instant, and the accounting needs it there. A backtest and a replay take them as one
`RunSchedule`, applied by one cursor (ledger FUT-004).

**The other drivers did not.**

| Driver | Until v4.4 |
| --- | --- |
| `TradingSession.run`, a paper session over a source | took none: no rates, no timers, no payments |
| `LiveSession` | rates a step; calls for a release, a surface, an auction and a venue's controls; nothing for a timer, a payment, a split, a fee or an expiry |
| `EpisodeEnvironment` | took none |
| `BacktestEngine.advance`, a backtest stepped by hand | took no rates |

So a strategy with an `on_timer`, a book in two currencies, or a short that pays for
its borrow ran in a backtest and could not be taken to a session. A host could reach
into `state.run`, apply the operation there and put the run back. Nothing then
remembered across a restart that a timer had fired, since no record says that its
instant has passed.

**An agent was trained on another book's rewards.** An episode of an equity that pays a
dividend paid none, and its short was free.

Of the twenty workloads the releases froze, eighteen can run as a paper session. Ten of
those hold a schedule, and none of the ten could be run as one.

---

# Decision drivers

1. **One schedule, one cursor.** No second list of what a run can be told.
2. **The same place on every driver.** What a backtest applies before a record, a session
   applies before it.
3. **Nothing twice across a restart.**
4. **The runtime does not import the backtest.** The drivers live below the schedule.
5. **A run told nothing is unchanged to the byte.**

---

# Decision

## 1. Two protocols in the runtime

`alphalab.runtime.inputs` states what a driver asks: `TimedInputs`, which binds a run and
gives a cursor for its configuration, and `InputCursor`, which has the rates so far and
applies what comes `before` a record or `through` an instant. `RunSchedule` and
`ScheduleCursor` are these already, but for two methods they gain. A host with a source
of its own can answer to them too.

`RunSchedule.cursor_for(config, reached=...)` is now where every driver starts, the
backtest and the replay included. It adds what the run's registry states of its
delistings, so all of them settle through one alike.

## 2. A paper session

`TradingSession.run(..., schedule=)`. Each input is applied before the record it precedes,
its rates convert every step, and one after the source's last record is not applied: the
backtest's rules. All eighteen workloads give, as a paper session, the record their
backtest gives, but for the environment it names. A record the session skips is time
passing, so what was due before it is applied.

`TradingSession.advance` and the backtest's hand-stepped calls take the rates, and the
queue book, that `RunEngine.advance` takes.

## 3. A live session

```text
inputs = LiveSession.inputs_for(state, schedule)
state, step = LiveSession.advance(state, record, contexts, adapter, inputs=inputs)
inputs = step.inputs
state, inputs, routed, events = LiveSession.deliver_due(state, inputs, adapter, contexts, now)
```

* **With each record**, `advance` applies what comes before the record's instant, then
  takes its step at those rates. Giving it rates as well is refused: they would be two
  answers.
* **While the market is quiet**, `deliver_due` applies what is dated at or before `now`
  and sends what the strategies asked for.
* **What arrives during the session** joins the cursor: `ScheduleCursor.joined`. An entry
  that belongs before one already applied is refused, since the run has gone on without
  it. What arrives late is dated when it arrives, as every delivery to a session is.

## 4. How far it was told is saved

`LiveRunState.inputs_reached` is an instant, and whether what comes after its records was
applied too. It is in the live envelope at version 4, which v4.4.0 introduces, and only
when a session takes inputs; every other envelope has the bytes it had. A restarted
session asks `inputs_for` with the same schedule and is told nothing twice.

A paper session needs none: what it has applied follows from its last record.

## 5. An episode

`EpisodeSpec.schedule`, empty by default. The episode is the backtest of its policy over
its window under the same schedule: the same fills, the same payments, the same net asset
value. What is dated at a decision's instant is in the account the agent observes; what
falls due before the next is in its reward. A schedule is part of what names the
environment, and an environment told nothing keeps its name.

---

# Alternatives considered

* **Move the schedule into the runtime.** It is two thousand lines that know corporate
  actions, elections and accruals, and only its two seams are the drivers' business.
* **A call on `LiveSession` for each kind.** Seventeen more, each to be routed, saved and
  tested, and the next kind would be missing again.
* **Save the cursor's position.** A count means nothing once the host's schedule has
  grown. An instant does.
* **Let `deliver_due` decide what a record is dated against.** A record stamped before a
  rate already applied is refused that rate, as any look-ahead is. The host knows how far
  its feeds have got; the session cannot.
* **A driver protocol** over all of them. ADR-0030 rejected one, and still would: what
  they share is this, not a signature.

---

# Compatibility

Additive. No argument given, every driver does what it did, and the frozen workloads
reproduce byte for byte. `BacktestEngine.close_slice` and `BacktestEngine.advance` take
`rates` after their context factory. `RUN_SCHEDULE_DIGEST_SCHEME` is defined in
`alphalab.runtime.schedule_check` and exported from where it was. A live envelope that says
how far its session was told its inputs is version 4, which v4.3.0 refuses.

---

# Known limitations

- **A live session's schedule is not in its record.** `ScheduleRecording.IN_RECORD` binds a
  run to the schedule it was given, and a live one's grows as it goes. What a session was
  delivered as data is in its run's market state, as before.
- **A plan's children and a queue's book are still the historical drivers' and the host's.**
  A paper session worked in children is a live one at a paper venue
  (`LiveSession.route_child`), and a session under a queue model is stepped with its book:
  `TradingSession.advance(queue=...)`.

---

# Consequences

* A strategy that runs in a backtest runs in a paper session with the same two arguments,
  and in a live one with the same schedule.
* A new kind of timed input reaches every driver when the schedule learns it.
* A new driver starts at `cursor_for` and applies `before` and `through`.
