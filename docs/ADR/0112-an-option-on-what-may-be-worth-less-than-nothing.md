# ADR-0112: An Option on What May Be Worth Less Than Nothing, and Any Payoff of a Path

## Status

**Accepted** (2026-12-31), under the owner's brief for v4.5.0. It extends ADR-0066 and ledger
NUM-004, NUM-005 and NUM-006. It settles findings V45-F21, V45-F22, V45-F28 and V45-F46.

---

# Context

The May 2020 crude oil contract settled at -37.63 on 20 April 2020. Two days later the clearing
house valued its options by Bachelier's model, and strikes below zero were listed. AlphaLab's two
option models take the underlying to be lognormal, where neither can be. A contract with a strike
of zero or less could not be stated, and no option could expire against a price below zero whatever
its strike: a put struck at 5 that was worth 42.63 stopped the run.

An option on a spread has the same trouble every day, and so does one on a rate.

The simulation pricer took a European payoff or a barrier, and refused any other. An average, a
digital or a lookback needed a change to the engine, though everything it does before the payoff is
the same for all of them.

And a rate could be compounded five ways, none of them the way a deposit is quoted.

---

# Decision

## 1. The normal model

`normal_price`, `normal_greeks` and `implied_normal_volatility` value a European option whose
forward is normal about where it is, by a volatility in units of its price a root year. They take
what the lognormal ones take, at any spot and any strike. The value is what the option is worth in
the money and what it may yet come to, added, so a deep one keeps the digits of the second.

A normal price has no ceiling, so any price above its floor has a volatility.

## 2. A contract says that its underlying may be there

`allows_negative_prices`, on `OptionContract` and on `OptionTerms`, is the statement
`InstrumentEconomics` already makes of an instrument. With it a strike may be zero or less. Without
it one is refused, as the mistake it usually is, and the lognormal models refuse one always and name
the model that does not.

An exercise, an assignment or an expiry may state a settlement value below zero. A run takes it
where the deliverable's economics, or the option's terms, say it may be there, and refuses it for a
share.

## 3. A payoff is what a path pays

`PathPayoff` is an object with `pays(path)`, given the price at the start and at each step's end,
and `canonical()`, which names it in the price's identity. `AveragePayoff`, `DigitalPayoff` and
`LookbackPayoff` are three, and a caller's own is priced as they are, under each of the dynamics.
European and barrier payoffs are priced as they were, to the bit.

## 4. Two more ways to compound

`Compounding.SIMPLE` is interest on the principal alone, and `Compounding.DAILY` a 365th of the rate
a day. Neither is a coupon schedule. A Brazilian rate needed neither: it is annual over a year of
252 business days, and both halves of that could be stated already. Finding V45-F28 was wrong to
say otherwise.

---

# Alternatives considered

- **Shift the lognormal model.** A shift is a floor somewhere below zero that nobody has quoted, and
  the price of an option depends on where.
- **Allow any strike anywhere.** A strike of zero on a share is an error in somebody's file, and was
  caught.
- **A closed list of payoffs, longer.** It would be too short by one.

---

# Compatibility

- **Additive.** A contract that says nothing is what it was, and is written as it was. One that says its
  underlying may be negative is written at the instrument snapshot's version 6.
- An `OptionExpiry`, `Exercise` or `Assignment` with a value below zero was refused where it was made. It
  is now refused by the run that would settle by it, unless something says it may be.

---

# Known limitations

1. **An American option on a normal underlying is priced as a European one.** The lattice is lognormal.
2. **A margin model that reprices options does so by the lognormal model.** An option struck at zero or
   below is margined by a declared rate, or by a model of the caller's.

# Consequences

- An option on crude oil, a spread or a rate is priced, hedged, traded and settled like any other.
- A payoff somebody has just thought of can be priced the same afternoon.
