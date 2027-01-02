# ADR-0126: An Order May Say How It Is Worked

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends ADR-0061 and the execution plan of v4.1.1
(ledger FUT-009). It settles finding V45-F67.

---

# Context

An `ExecutionPlan` works a run's orders in children. It worked every order of the run, and every order in an instrument
one way. So:

- a strategy could not enter at once and leave over an hour in the same instrument;
- two strategies could not differ in how they trade one;
- while one strategy's orders were sliced, no strategy of the run could place a stop, an order for an auction, an order
  good at once or not at all, or a package. The plan can work none of them, so each was refused.

The last made a book of several strategies choose between execution algorithms and every other kind of order.

---

# Decision

## 1. A plan may name its assignments, and an order one of them

`ExecutionPlan.by_name` gives assignments names. `OrderTerms.algorithm` names one. The order is worked by it, whatever
its instrument. It is part of the terms, so requests worked differently do not net into one order.

## 2. A plan that only names works only what names it

A plan with a `default`, or assignments `by_asset`, works every order of the run, as it always did, and a name chooses
among its assignments. One with names alone works the orders that name one. Every other meets the market itself, as in a
run with no plan. Such a run routes `ExecutionRouting.NAMED`.

## 3. What an order asks for and cannot have is refused

A name the plan does not have, an algorithm in a run with no plan, a stop or a package that names one: each is refused
with the reason, and never filled some other way.

## 4. A sale the run is forced to make waits for no slice

Under `NAMED` the run makes its own forced sales at once. An order being worked over a window is no reason to wait.
Where the two would together sell more than is held, the worked order is withdrawn and its algorithm ends.

---

# Alternatives considered

- **Choose by the strategy.** One strategy often wants both. The order is what is worked.
- **Work every order through the plan, a stop among them.** A stop, an auction and a package are not slices of anything.

---

# Compatibility

- **Additive.** A plan that names nothing has the identity it had and does what it did. A run routed `NAMED`, or with an
  order working that names an algorithm, is written at the pipeline's version 11.

---

# Known limitations

1. **A queue model is refused under `NAMED`.** It keeps places either for the run's own resting orders or for a plan's
   children, and here there are both.
2. **A parent is not withdrawn or amended by its strategy**, as under `ALGORITHMIC`.

# Consequences

- A plan's algorithms and every other order type may be used in one run, by one strategy or by several.
