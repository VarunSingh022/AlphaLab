# ADR-0114: A Variance Swap Is a Forward on What Is Realized

## Status

**Accepted** (2026-12-31), under the owner's brief for v4.5.0. It extends ADR-0066. It settles finding
V45-F34 and, as amended on 2027-01-02, V45-F74.

---

# Context

A variance swap pays the variance its underlying turns out to have had, less a strike. It is the main
instrument of dispersion and of the volatility premium, and nothing here could say what one was
worth before it settled. A researcher could hold one in a run only at prices made somewhere else, by a
convention nobody recorded.

---

# Decision

## 1. What is counted is counted by the contract's words

`VarianceConvention` states them: how many observations make a year, how many returns were expected
when the contract was struck, and whether a mean is taken out. `realized_variance` counts them, and
before the last of them it is the part already certain.

## 2. What is implied needs no model

`fair_variance` integrates out-of-the-money options over a smile, each weighted by one over its strike
squared: a strip that pays the logarithm of the price, which hedged is the variance on the way. The
smile is anything that states a total variance at a strike, and how far out it is read is stated, as
is how finely. `strip_variance` does it with the strikes a venue lists, by the rule its volatility index
uses.

## 3. A swap is worth the two together

`variance_swap_value`: what is counted, what is implied of the rest by the same words, less the strike,
discounted.

## 4. A cap, and a square root, are worth what is uncertain

A single name's swap pays no more than a cap, and a volatility swap pays the square root of what is
realized (V45-F74). Neither is a multiple of what is expected. `capped_variance_value` and `volatility_swap_value` take
the variance still to come as lognormal about what is implied. `uncertainty`, the deviation of its logarithm, is the
researcher's to state, because no smile of the underlying says it. What has been counted already is counted, so each
becomes what is paid as the days pass.

## 5. In a run it is a forward

A forward pays what its underlying is worth less a price agreed. So a variance swap is a `FORWARD` whose
underlying is an `INDEX` record of what is realized, delivered in cash at a price that is the strike.
It is marked at its value each day and settled by a `ForwardDelivery` at what was realized. It needed no
terms, no type and no booking of its own.

---

# Alternatives considered

- **Terms and a type of its own.** They would have said what `ForwardContractTerms` says, and been
  booked by a second path to the same cash.
- **At-the-money volatility squared.** It leaves out what a skew is worth, which is most of the reason to
  trade the difference.
- **Integrate to infinity.** The far wings of a fitted smile are the fit's invention. The researcher says
  how far to go, and the answer says how far it went.

---

# Compatibility

- **Additive.** Nothing that was here is changed.

---

# Known limitations

1. **How uncertain variance is, is stated.** Options on variance would say it, and AlphaLab has no market
   of them to read.
2. **A price that jumps pays less than the strip says.** The replication is of a path without jumps, and
   the difference is of the third order in the size of one.

# Consequences

- What is implied and what is realized can be compared, traded and settled by one set of words.
