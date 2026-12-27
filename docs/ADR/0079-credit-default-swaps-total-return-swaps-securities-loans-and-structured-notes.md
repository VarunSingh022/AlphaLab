# ADR-0079: Credit Default Swaps, Total Return Swaps, Securities Loans and Structured Notes -- Four Classes Booked by Declared Terms

## Status

**Accepted** (2026-12-20), under the owner's delegation of the v4.4.0
programme's technical decisions (the v4.4.0 execution instruction, recorded in
`docs/work/v4.4.0/programme.json`). It is the record workstream W10 needs for
ledger FUT-055, GAP-51's remainder: FUT-055's completion criterion asks for an
`AssetType` added by ADR for each class it builds. It reverses no accepted
decision; it extends ADR-0065's declared-terms booking to four more classes.

---

# Context

**v4.3.0 books rates instruments by their declared terms** (ADR-0065
sections 4 and 5): a swap, an FRA, a floater, a linker and a repo each carry
terms in `alphalab.rates.terms`, are valued in `alphalab.rates.pricing`, and
are booked on a run by `backtesting.rates_payments`, whose payments are run
schedule entries: a `ScheduledDistribution` per unit held for each coupon and
a `ScheduledSettlement` that closes every position at the contract's end.
Every fixing they read is read only as published by the payment that needs it.

**Four classes were not built** (ledger FUT-055, GAP-51 as narrowed at
v4.3.0's M10): a credit default swap, a total return swap, a securities loan as
an instrument, and a structured product. Credit was read through ADR-0065
section 6's spread and hazard curves; a borrow was a short's financing
(FUT-018), not a position; research on protection, synthetic exposure, a
lending book or a structured note had to be represented through a bond, a
curve or financing, or outside AlphaLab.

---

# Decision drivers

1. **The booking stays the one ADR-0065 built.** Each class books as schedule
   entries a run already applies, so a run, its checkpoints, its capture and
   its identity need nothing new.
2. **Cash is exact; values are estimates.** What a run books is computed from
   the terms in decimal arithmetic (class 1, ADR-0058); a valuation that reads
   `exp`, `log` or the normal distribution is class 3, recorded beside an
   identity and never in one.
3. **Nothing is read early.** A credit event, a reference price, a dividend
   and a fixing are read only as published by the payment that needs them, as
   v4.3's fixings are; a payment that needs one not supplied is refused when
   the schedule is built.
4. **Nothing is defaulted.** A recovery, a volatility, a curve and a price are
   the researcher's, stated; none is assumed.
5. **Strategy-agnostic and global.** No class names a market, a dealer's
   conventions or a strategy; calendars, currencies and day counts are
   declared, as ADR-0065's are.

---

# Decision

## 1. Four `AssetType` members and their terms

`AssetType` gains `CREDIT_DEFAULT_SWAP`, `TOTAL_RETURN_SWAP`,
`SECURITIES_LOAN` and `STRUCTURED_NOTE`, appended, so no existing value moves.
Each is declared with its terms, in `alphalab.rates.terms`:

- **`CreditDefaultSwapTerms`**: a currency, a start, a length, the reference
  entity, and the premium as a `FixedLeg` -- its notional, coupon, basis and
  schedule. One unit held buys protection.
- **`TotalReturnSwapTerms`**: a currency, a start, a length, the reference
  asset, the units of it whose return one unit receives, and the funding as a
  `FixedLeg` or a `FloatingLeg`. One unit held receives the total return and
  pays the funding.
- **`SecuritiesLoanTerms`**: a currency, the security, the units lent, the
  value the fee is charged on, the fee, its basis, the loan's start and end,
  the billing as a `LegSchedule` or none, and the collateral, named. One unit
  held lends; a negative quantity borrows.
- **`StructuredNoteTerms`**: a currency, issue and maturity, the notional, the
  underlying and its initial level (or `None`, read from the issue day's
  published price), the conditional coupons (`NoteCoupon`: observed, paid,
  rate, barrier), the early redemptions (`NoteAutocall`: observed, paid,
  level, redemption), the final observation, and the redemption at maturity
  as `PayoffSegment`s -- a piecewise-linear function of final performance,
  `intercept + slope * performance` on each segment. A reverse convertible, a
  capital-protected participation note, a barrier note and an autocallable
  are each a declaration of these.

The terms persist by kind (`credit_default_swap`, `total_return_swap`,
`securities_loan`, `structured_note`) beside v4.3's five; `RatesTerms` widens
to hold the four, and `CouponTerms` names the five it held. An instrument
record declaring one is checked as v4.3's rates records are: its type is its
terms', its currency theirs, and its economics one of the settlements its
class allows. A CDS's, a TRS's and a securities loan's price is its value per
unit and may be negative -- protection bought below the market, a reference
that fell, a loan whose fee is now below the market's -- so their economics
must allow negative prices, as a swap's must. A note is paid in full and its
price is never negative.

## 2. Valuation: `alphalab.rates.contracts`

- **`value_credit_default_swap`** values protection on a `CreditCurve` and a
  `DiscountCurve`: the protection leg as a default placed on the day it
  happens, `(1 - R) N sum_d D(d) (Q(d-1) - Q(d))`, and the premium leg with
  the premium accrued to a default day paid at it. It reports the par spread
  (the protection over the risky annuity), the annuity and the accrued
  premium. The daily discretisation is within a few parts in a million of the
  exact integral for piecewise-flat hazards, tested against the closed form,
  and the par spread against the credit triangle (spread = hazard times one
  less recovery) at three hazards.
- **`value_total_return_swap`** values the current period: units times the
  reference's change and dividends, less the funding accrued.
- **`value_securities_loan`** values the fee leg; with `market_fee`, the
  loan's mark against the market, the fee leg less the same leg at the
  market's fee.
- **`value_structured_note`** values a note under a lognormal underlying with
  a stated volatility and dividend yield, forwards from the discount curve: in
  closed form without early redemption (each conditional coupon a digital, the
  redemption a sum over its segments), by seeded Monte Carlo over the
  observation days with one, its standard error reported (`NoteValuation`
  states the method, paths and seed). A capital-protected note is tested
  against its bond plus call, a reverse convertible against its bond less
  put, and the Monte Carlo against the closed form within three standard
  errors where both apply.

## 3. Booking: `backtesting.contract_payments`

As `rates_payments` books v4.3's instruments, `credit_default_payments`,
`total_return_payments`, `securities_loan_payments` and
`structured_note_payments` return a `RatesPayments` of schedule entries:

- **A CDS** pays its premium coupons. A `CreditEvent` of its reference -- the
  determination day, the auction's recovery, its settlement day and the
  instant the result was published -- stops the premium: the buyer pays the
  premium accrued to the determination day and the swap settles at one less
  the recovery. Without one it settles at nothing after its last coupon. Two
  different events of one reference are refused: protection is triggered
  once.
- **A TRS** pays, at each period's end, units times the reference's change in
  `PublishedPrice` and every `ReferenceDividend` it went ex in the period,
  less the funding coupon (fixed, or on a floating index's published fixing).
- **A securities loan** bills its fee at each billing date, booked as a
  `FEE`, and settles at nothing at its end.
- **A note** pays each coupon whose barrier holds on its observation day, the
  first early redemption reached and nothing after it, or else the redemption
  of its final performance at maturity.

A contract that ends early settles then, so its record must stop trading by
then: building the schedule refuses one still trading after.

## 4. How a market's standard contract is declared

The terms are general; a convention is a declaration of them, not a code path.
A standard CDS that accrues from the previous roll date is declared from that
date, its first full coupon paid by the buyer and the accrued rebate part of
its traded price. A TRS whose dividends are paid net of a withholding is given
the net amounts. A note on an issuer's credit is valued on that issuer's
discount curve.

---

# Settled at implementation (2026-12-20)

- **A loan bills on business days.** Billing dates step from the start by the
  `LegSchedule`, moved to a business day by its convention and calendars, as a
  leg's dates are; the last bill is the loan's end, short if the term is not a
  whole number of steps, as a lending agreement's last bill is. A first draft
  stepped unadjusted calendar months and could bill on a Saturday.
- **A loan's price may be negative.** A first draft refused it, which would
  have refused the loan's own entry price of nothing (ACC-007's price gate
  refuses a price at or below zero unless the economics allow negative
  prices) and a mark below zero.
- **A lending fee is a `FEE`.** Every other payment is `INTEREST`, as a swap's
  coupons are.

---

# Alternatives considered

- **Model defaults in the run.** A run would draw defaults from the hazard
  curve. Rejected: a backtest replays history, and a default is history, read
  as a fixing is; simulating defaults is a stress (ADR-0078), not a booking.
- **One generic payoff language for every structured product.** Rejected for
  now: its semantics, its valuation and its tests would be a programme of
  their own. The piecewise-linear payoff with discrete barriers and
  redemptions covers the notes most traded and states exactly what it
  computes.
- **A securities loan as a short's financing only** (FUT-018). Rejected as the
  only form: a lending book is a position with its own fee income, which the
  financing of a short cannot hold.

---

# Compatibility

- **Additive:** four `AssetType` members appended, new terms, functions and
  modules, recorded in the API manifest; `RatesTerms` widens, which changes no
  existing value of it.
- **Nothing moves:** no schema version, identity or digest. v4.3's rates
  booking and its refusals are unchanged; a terms payload of v4.3's kinds is
  written byte for byte as before.

**Known limitations**

- **An index CDS is booked as its constituents.** (Settled in v4.4, ADR-0083
  section 1: `CreditIndexTerms`.) A CDS has one reference entity. An index swap
  is booked as one record per constituent at its weight: a standard index pays
  one coupon on its surviving notional and a constituent's event settles its
  weight, so the booked cash is the index's.
- **A securities loan's fee accrues on its stated value.** (Settled in v4.4,
  ADR-0083 section 3: `LoanRevaluation`.) The value is fixed by the terms; a
  loan re-marked daily to its security's price is not expressed, and is declared
  as one loan per period at that period's value.
- **A total return swap's funding notional is fixed, and only its current period
  is valued.** (Settled in v4.4, ADR-0083 section 2: `TotalReturnReset`,
  `total_return_swap_present_value`.) A swap whose notional resets to the
  reference at each period is not expressed; a later period under fixed funding
  has a value the valuation does not state.
- **A structured note has one underlying, observed on stated days.** (Settled in
  v4.4, ADR-0083 sections 4 and 5: `NoteBasket`, `NoteBarrier`.) A worst-of or
  basket note needs a joint model of its underlyings, and a barrier monitored
  continuously a path between observations; neither is expressed.
- **A note is valued under one volatility.** The lognormal model takes a flat
  volatility and dividend yield: no smile, no term structure. The booked cash
  reads published prices and is unaffected.

---

# Consequences

- Research on credit protection, synthetic exposure, a lending book and a
  structured note runs on the engine's own booking, its cash reconciled to
  the minor unit and every input read as published.
- A credit event, a reference's price and a note's observation enter a run
  as published data, exactly as a v4.3 fixing does, so a run's record and
  identity cover them.
- The four classes are valued from stated inputs; their values are
  estimates, never part of an identity.
