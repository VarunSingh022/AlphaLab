# ADR-0109: Strategies Tell Each Other Things and Ask to Be Woken

## Status

**Accepted** (2026-12-30), under the owner's brief for v4.5.0. It extends ADR-0096 and ADR-0098.
It settles findings V45-F13 and V45-F14.

---

# Context

A run held several strategies that could share an account and say nothing to each other. A regime
one of them worked out, a forecast another would size by, a budget a third would divide: each had
to be computed again wherever it was read, or passed through a Python object the strategies held in
common. Such an object is not part of a run. A run saved and restored has two of them, or none.

And a strategy acted when the market or the schedule did. "Ten minutes after my fill", "at 14:32
if nothing has traded" or "again in a second" could be asked only of whoever built the schedule,
before the run began. A strategy that polled at each record acted when the next record came, which
in a quiet market is never.

---

# Decision

## 1. `PUBLISH` tells the others

An intent of `IntentKind.PUBLISH` names a topic, a number and whatever else as text. When the step
that made it is done, each other running strategy subscribed to observations of the topic receives
it in `on_observation`, as an `ObservationReceived` whose record is a `Publication`: who said it,
what, and that it was known from that instant. Nothing new is needed to listen: a run already
tells strategies of what becomes known, and what one of them works out is that.

They are told in the order things were said, and at the same instant. What they answer rests until
each asset's next event, as the answer to any observation does. So a forecast, a budget made of it
and the order that spends it can be one instant and three strategies.

**An answer can be published in turn.** Two strategies that always answer each other would never let
the step end. A chain of answers may be as long as the run has strategies, which is as far as a
thing can be passed on without coming round to someone twice. What would make it longer is told to
nobody, and recorded as a `PublishRefused`.

## 2. `WAKE` asks for a timer

An intent of `IntentKind.WAKE` names a timer and says how many seconds from now, which may be a
fraction. At that instant `on_timer` receives a `TimerEvent` of the name, whatever the strategy is
subscribed to, once, and nobody else does. Another of the same name replaces it, and one of zero
seconds withdraws it.

It is fired by whichever driver runs the run, before the first record after it, and after everything
else of its own instant: the record, the slice and the schedule's timers. One due after the data
ends is never given, as the backtest does not know that time passed. A session in a quiet market
has a clock and no record, so its host asks: `LiveSession.wake_due`.

Timers waiting are part of the run's state and are written with it.

---

# Alternatives considered

- **A blackboard in the context.** A strategy would read what another wrote whenever it was itself
  called, which is before or after by the order they run in. Being told says when.
- **A hook of its own for each.** `on_observation` and `on_timer` exist and mean this.
- **Refuse any answer to an answer.** A chain of three stages is the case this is for.
- **Wake by the schedule.** It is stated before the run, by someone who does not know when an order
  will fill.

---

# Compatibility

- **Additive.** A run whose strategies use neither is what it was, and writes what it wrote. One with
  a timer waiting, or a `PublishRefused` in its events, is written at the pipeline's version 11.

---

# Known limitations

1. **What was published is not in the record.** The orders it led to are, and a strategy's own state.
   A log of every message made a long run's history a second copy of its strategies'.
2. **A publication is a number and text.** Whatever else two strategies share is theirs to encode.

# Consequences

- A decision with several stages is several strategies, each tested by itself, and one run.
