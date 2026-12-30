# ADR-0104: A Liquidity Cap May Be the Run's and Not Each Order's

## Status

**Accepted** (2026-12-30), under the owner's brief for v4.5.0. It extends ADR-0060. It settles
finding V45-F10.

---

# Context

`LiquidityCappedFill` said that its rate was "the fraction of `available_quantity` this
participant may take". Each order was given it whole. Under a cap of a tenth:

- a remainder still working and the next day's order took a fifth of the bar;
- two limit orders reached by one bar took a fifth;
- an order to each of two venues took a fifth of what the feed showed once;
- ten orders took all of it.

The more a run divides its trading, the more of a market it was given. It is the opposite of
what the cap is stated for.

Changing the two released policies would put it right, and would move what is already recorded.
Of the 33 workloads frozen from v4.2.1 to v4.4.0, three have two orders meeting one event under
a cap, and each release's tests hold a saved run to the result that release computed.

---

# Decision

## 1. A policy says whether it caps the run

A fill policy whose class sets `shares_an_event = True` is told, in `LiquidityContext.taken`,
what the run's other orders have taken of what the event shows. `SharedLiquidityCap` is one:
at most a share of an event, for all the run's orders together, first come first served. It
states what an event with no size does, and has no default for either.

`LiquidityCappedFill` and `StrictLiquidityCappedFill` stay each order's, and now say so.
`conservative_execution(shared=True)` builds with the new one.
`ExecutionAssumptions.liquidity_cap` says whose the cap of a run was.

## 2. What an event shows is one

What an order meets is the last quote, print or bar its instrument showed. The run keeps what it
took of that one, and forgets it when the instrument shows the next. A quote shows each side a
size of its own. A bar's volume and a print's size are one, for purchases and sales alike. So is
the size a feed shows a run that routes to several venues.

## 3. An order that finds the share used is all remainder

It fills nothing, as at an event that shows nothing. Where the run rests remainders it works on,
as what a partial fill leaves does, and is withdrawn when that rest is over.

## 4. What was taken is worked out from the run's reports

The reports since an instrument last showed something say what the run took of it. A saved run
writes nothing more, and one read back works it out, so no payload of a capped run changes.

They say otherwise in two cases: a fill stamped later than the event it met, and two events at
one instant. A payload then states what was taken, as `execution.taken`, at the pipeline
snapshot's version 11.

---

# Alternatives considered

- **Correct the released policies.** Above. A run saved under one would go on differently from
  how it began.
- **Write what was taken in every payload.** Nearly every saved run of a capped policy would
  change version, to state what its reports already say.
- **Share by netting the orders first.** Two orders of different terms are not one: one may rest
  where the other takes.

---

# Compatibility

- **Additive.** `LiquidityContext` takes `taken`, zero unless the policy asks. A run under any
  released policy is what it was, to the byte.

---

# Known limitations

1. **What another run took is not seen.** Two backtests over one dataset each have the whole share.

# Consequences

- A participation rate means what a participant's does, however a run divides its orders.
