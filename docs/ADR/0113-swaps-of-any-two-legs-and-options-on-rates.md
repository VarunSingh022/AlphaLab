# ADR-0113: Swaps of Any Two Legs, Broken Periods, and Options on Rates

## Status

**Accepted** (2026-12-31), under the owner's brief for v4.5.0. It extends ADR-0065, ADR-0080 and
ADR-0090, and lifts two of the refusals of ADR-0065. It settles findings V45-F19, V45-F20 and
V45-F33.

---

# Context

A swap was one fixed leg against one floating leg, of one notional and in one currency, for a whole
number of periods. Most of what is traded is none of that. A basis swap is two floating legs. A
cross-currency swap is two loans, and between dealers one of them is made again each quarter at
the day's exchange rate. A swap that hedges a mortgage pays on what is left of it. And a swap from
the day a loan is drawn to the day it matures has a broken period at one end: the schedule refused
it, because where that period goes is the contract's to say, and nothing let the contract say it.

A cap, a floor and a swaption were not here at all.

---

# Decision

## 1. A leg says where its broken period is

`LegSchedule` takes `stub`, a `StubPlacement`: short or long, first or last. A first one is what is
left when the regular dates are counted back from the end, and a last one what is left counting
forward. The instrument's length may then be in days, which is how one from a stated date to another
is said. A length that leaves a broken period nobody placed is refused as it was, and so is a
placement that would place nothing.

- **ACT/ACT (ICMA)** measures it by the regular periods it lies in, each part over its own, as Rule
  251 has it.
- **A leg on a term index** has no such rate for it, and says what it pays instead: `StubRate`, a
  rate the contract states, one index's fixing, or two between which it reads by the days each runs
  for. One that does not say is refused. An overnight leg reads those days as any others.

## 2. A swap's legs may each have a notional of every period's own

`FixedLeg` and `FloatingLeg` take `notionals`. A floater, a linker, a credit swap and a total return
swap are each on one notional, and refuse them.

## 3. `TwoLegSwapTerms` is a swap of any two

Two sides, each a currency and a leg, and a `PrincipalExchange`: none, at the end, or at the start
too. Principal is what is lent and returned, so where a notional falls between two periods the fall
is paid that day, and interest and principal are booked apart (`CashFlowKind.PRINCIPAL`). `FxReset`
sets one side's notional again each period from the other's, at a published exchange rate.

A run books each side in its own currency. `value_two_leg_swap` is worth what one side is less what
the other is, each off its own curves, at the spot rate supplied.

## 4. `CapFloorTerms` is a cap or a floor

It pays each period's rate past its strike, on the day its leg pays, and is an `OPTION` bought for its
premium. A cap bought spot says that it pays from its second period.

`value_cap_floor` and `value_swaption` take a `RateOptionModel`: `LognormalRate`, shifted or not,
`NormalRate`, or an object of the caller's. None is assumed. A rate set day by day over its period
has less and less left to move, and a model is told how much.

## 5. A swaption in a run is an option on the swap

Struck at a price of nothing, on the swap's own record, and exercised into it (ADR-0112). It needed no
terms of its own.

---

# Alternatives considered

- **Place a stub first and short, as most are.** It is what a system does whose users find out later.
- **A swap type for each kind.** Basis, cross-currency, amortising and their combinations are two legs
  and a rule for principal.
- **Add a second currency to `SwapTerms`.** Its `fixed` and `floating` are its contract, and one of two
  floating legs is neither.
- **A volatility on the cap's terms.** It is no term of the contract.

---

# Compatibility

- **Additive.** Terms that state none of this are what they were, are written as they were and are
  valued to the bit. Terms that do are written at the instrument snapshot's version 6.
- A schedule may pay one holding the same kind of distribution in two currencies at one instant. It was
  refused as one input given twice, so no schedule that ran has another identity.

---

# Known limitations

1. **A swaption settled in cash by its yield is not valued.** Its annuity is discounted at the swap
   rate, and one settled by the swap's value is worth the option on the swap.
2. **A bond that repays its principal as it goes is not a floater with notionals.** Its units would be
   worth less each period, and a holding's cost would have to follow.
3. **A cap's volatility is one, unless the model says otherwise.** Stripping one for each period from
   quoted caps is the caller's.

# Consequences

- What a treasury, a pension fund or an issuer has on its books can be stated, held and valued.
