# ADR-0121: A Purchase and a Sale Cost What Each Does

## Status

**Accepted** (2027-01-02), under the owner's brief for v4.5.0. It extends ADR-0063. It settles
findings V45-F56 and V45-F57.

---

# Context

The construction objective charges what trading costs, at one rate an asset, whichever way it trades. Most
of the world's markets tax one side. The buyer pays the duty in London and in Paris, and the seller in
Shanghai, Seoul and Taipei. A book built with one rate buys too much where buying is taxed, and sells
too little where selling is not.

And about one rebalance in ninety had no answer. The costed problem is solved side by side of the book
that is held. Where an asset is held at nothing or at its bound, more than one set of prices certifies the
same answer, and the method could ask for a side it had already tried. It said so, and returned no weights.
Most of a real book is at nothing or at a bound. A strategy that asks for weights and has none stops.

---

# Decision

## 1. `LinearCosts` takes a rate for a sale

`sale_rates`, an asset at a time, where a sale does not cost what a purchase does. Every solver that
charges a cost charges each side its own, and the cost reported is what the answer pays.

## 2. At a corner the question is put whole

When every side asked for has been tried, a linear program asks whether there is any way to trade from the
answer that the constraints allow and that lowers the objective. If there is none the answer is optimal:
that is what the word means for a convex problem. If there is one, it names a side whose best is lower, and
the method goes on from there. It never returns to one.

---

# Alternatives considered

- **Move the book by a hair, so that it is at no corner.** The answer is then to another question, and by
  how much is unknown.
- **Add the half of the difference to what is expected.** It is the same arithmetic, left to whoever
  builds the book to know.

---

# Compatibility

- **Additive.** A problem that states one rate has the identity and the answer it had, to the last bit.
  One that had no answer has one.

---

# Known limitations

1. **A cost is a rate.** What grows with size is the run's impact model's, or an estimate of it in the
   rate.

# Consequences

- A book is built for the market it is traded in.
