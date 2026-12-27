# ADR-0083: An Index, a Reset, a Daily Mark, a Basket and a Watched Barrier -- What ADR-0079's Contracts Did Not Express

## Status

**Accepted** (2026-12-23), under the owner's mandate of 2026-12-23 (D-18), which
brings this work into v4.4.0 and delegates its engineering decisions. It settles
four of ADR-0079's five known limitations (ledger LIM-014, workstream W22) and
reverses nothing in it: the contracts are still declarations of terms, booked
exactly from published data and valued from stated inputs.

---

# Context

**ADR-0079 books four classes of contract and says what they leave out.** A
credit index is booked as one record per constituent; a securities loan accrues
on a value fixed at its start; a total return swap's funding notional never
resets, and only its current period has a value; a structured note is on one
underlying, seen only on its stated days.

**Each is what the market trades most.** An index swap is one position with one
quote; a loan is marked to its security every day; a swap on an equity resets
its notional or its units; most notes are on the worst of several shares, with a
barrier watched every minute they trade. A researcher could approximate each by
several records or a stated value, and the approximation's error was theirs to
find.

---

# Decision drivers

1. **A contract is its terms.** Each choice below is a field of the terms, its
   default the contract ADR-0079 had, and it is written only when it is made: a
   payload ADR-0079's terms wrote is written byte for byte as before.
2. **Cash is exact and read as published.** Every new payment reads prices,
   ranges and events known by its instant, and refuses to be built without them.
3. **A value names its model.** Nothing is defaulted, no parameter is implied,
   and an approximation is stated with what makes it vanish.
4. **What data cannot decide is refused, not guessed.**

---

# Decision

## 1. A credit index is one contract on many names

`CreditIndexTerms` states a currency, a start, a length, the index's name, its
`IndexConstituent`s -- each a reference entity and its weight -- and the premium
as a `FixedLeg` on the whole notional. The weights are shares of that notional:
they sum to one for a new series, to its factor for one a name has already left,
and never to more. It is a `CREDIT_DEFAULT_SWAP` record's terms: a swap on every
constituent, bought and sold as one.

- **Its cash** (`credit_index_payments`). The premium is paid on what survives:
  the weights of the constituents no event has been determined of by the
  period's end. Each constituent's `CreditEvent` pays, at its own auction's
  settlement, its weight of one less the recovery, less the premium accrued on
  that weight since the last coupon; the swap goes on with the rest. It settles
  at nothing when both its last coupon and its last auction are paid, so an
  event in its last days is still paid to whoever holds it. Two different events
  of one name are refused. Payment for payment it is what one swap a
  constituent, at its weight, books: that is the test it is held to.
- **Its value** (`value_credit_index`). The sum over the constituents still in
  it of a swap on each at its weight, on one curve -- the index's own -- or on
  one for each, its intrinsic value. The difference is the index's basis, which
  AlphaLab reports by reporting both and explains by neither.
- **Its risk.** A small move is read by valuing it on a shifted curve. A default
  is not a small move: `jump_to_default` gives, for each name, what its default
  today would change the value by, for an index or a single swap.

## 2. A total return swap may reset its notional or its units

`TotalReturnSwapTerms.reset` is `NONE`, as ADR-0079 had it, `FUNDING` or
`UNITS`. The first period is always on the stated units and notional. After it,
`FUNDING` sets the funding notional again to the units at the reference's price
at the period's start, so the exposure is a number of units; `UNITS` sets the
units again to the funding notional over that price, so it is an amount of
money. The units are not rounded: a swap is on the return, not on shares
delivered. The price is the period's opening one, already read as published.

`total_return_swap_present_value` values every period to the swap's end, where
`value_total_return_swap` states what has accrued. The reference grows at the
discount curve less a stated yield and pays that yield a day at a time; a later
period is on the exposure its reset gives it. A swap reset to its reference and
funded at the curve it is discounted on is worth its current period and nothing
more, by arbitrage; one that never resets is worth what its fixed notional
falls behind by. It reports the fixed funding rate that would value it at zero.

## 3. A loan may be marked again each day

`SecuritiesLoanTerms.value` is a stated amount or `None`, and `revaluation`, a
`LoanRevaluation`, is stated in its place: exactly one of the two. Each calendar
day of the loan accrues the fee on its units at the security's published price
`lag` business days before that day, times `margin`; a day the market is shut
keeps the last open day's mark. With a lag of one, a day is on the close before
it, as lending agreements mark; `loan_marks` lists every mark a bill reads. The
fee accrues under a basis that counts days (ACT/360, ACT/365F), since it is a sum
over them.

Its value reads the published price for a day already marked and the forward for
one still to come, from a stated spot and yield. The collateral stays a name:
what is posted against a loan and returned is neither side's income, and a
lender who reinvests it holds what it was put in.

## 4. A note may be on several underlyings

`StructuredNoteTerms.underlying` is one asset or a `NoteBasket`: two or more
`BasketMember`s, each with its initial level, or `None` to read its price at
issue, read as the `WORST_OF`, the `BEST_OF` or the `WEIGHTED` average of their
performances. Coupons, early redemptions and the redemption read that one
performance, as they read one underlying's.

`value_structured_note` takes an `UnderlyingModel` for each -- its spot,
volatility, yield and past fixings -- and, for several, their correlation
matrix, which must be a joint model's: symmetric, with ones on its diagonal and
positive definite, refused otherwise and never repaired. Several underlyings are
simulated jointly from a stated seed, exactly to each day observed.

## 5. A barrier is watched, and what it watches is stated

`StructuredNoteTerms.barrier` is a `NoteBarrier`: a level, a direction (at or
below it, or at or above), a window of days, the calendars that say which are
business days, how it is observed, and the `payoff` the note redeems if it was
touched, in place of its own. A knock-in names the payoff it brings in, a
knock-out the one it leaves.

- **`DAILY_CLOSE`** reads the day's published price and nothing between two.
- **`CONTINUOUS`** reads a new published figure, `PublishedRange`: the lowest and
  highest price an underlying traded at on the day, by the terms' own source. A
  day whose range reached the level touched it, whatever its close.

Every business day of the window is read in order, to the first that touches the
barrier; a day before it with no figure published by the payment is refused. No
day is assumed quiet. `barrier_touched` answers the same question from the same
figures for a valuation, which must be told whether a barrier whose window has
begun was touched.

**A day's ranges cannot decide every basket's barrier, and those are refused.**
The worst member touches a level from above when any one member does, and the
best from below likewise: a range each says so. Whether the best stood *below* a
level means all of them did at one instant, and what an average reached needs
them all at one instant too; daily ranges do not say. Such a barrier is watched
on closes, where they are known together.

**Valuing one.** On closes, a path is stepped to every business day of the
window. Continuously, it is stepped no more than a stated `step_days` apart, and
between two steps a crossing is weighed, not drawn: a Brownian bridge crosses a
level with a known probability, so a path redeems the touched payoff with the
probability it touched and the ordinary one with the rest. For one underlying
that is exact at any step where the forward rate is constant over it, and is
held to the reflection principle at two steps. For a basket the members' chances
of crossing within one step are taken as independent given its ends, an
approximation that vanishes with `step_days` and is exact for members that are.

**One volatility an underlying.** A note's value under a smile is an exotic's
price, which BDY-015 leaves to the researcher's own model; the volatility is
stated, and the one at the barrier is a choice they can make. The cash booked
reads published prices and depends on no model.

## 6. How a contract's risk is read

By valuing it again. A shift of the discount curve is a rate's
(`DiscountCurve.shifted`), of a survival curve a hazard's, a moved spot the
reference's; `structured_note_sensitivities` does so for a note's every
underlying and the curve, by stated moves, on one set of paths, so that what
differs is the move. A default is `jump_to_default`'s. In a run each contract is
a position at its quoted value, as every value-priced contract is.

---

# Settled at implementation (2026-12-23)

- **What falls due at one instant is one payment.** A run applies one
  distribution of a kind to an asset at an instant and refuses a second. A
  constituent's loss and the premium accrued on it are due together, and are
  booked as their net. So are two coupons with one payment day, which ADR-0079's
  booking gave a run as two and the run refused: a note that saves its coupons
  for maturity could not be run.
- **A valuation's identity covers its terms.** ADR-0079's valuations named their
  curves, prices and periods and not the terms, so two notes that differed only
  in their payoff had one `valuation_id`. Every valuation of these contracts now
  names its terms whole. No release has these identities, so none moves.
- **A note's booking takes the calendars its barrier names**, second, where every
  other contract's takes them.
- **A note's valuation takes one model an underlying**, where it took one spot,
  volatility and yield: one interface for one underlying or several.

---

# Alternatives considered

- **Watching a barrier on the run's own trades.** The engine sees the prices its
  dataset holds, which need not be every trade the terms count. The terms name a
  source; its published range is what the parties settle on.
- **Taking a missing range as untouched.** It would redeem par on a day nobody
  looked at. Refused, as a missing price is.
- **Correcting the correlation matrix** to the nearest positive definite one.
  Refused: the matrix valued would not be the one stated.
- **A closed form for a basket of two.** Margrabe's and Stulz's formulas cover the
  best and worst of two without a barrier or a call. They are the tests' oracle,
  and one method for every basket is simpler to state than two.
- **Rounding a reset swap's units to whole ones.** A choice of the confirmation's,
  not of the contract: declare `NONE` and one record a period to have it.

---

# Compatibility

- **Additive.** New terms classes and enums, trailing fields at the values that
  reproduce ADR-0079's contracts, and new functions, recorded in the API
  manifest. `RATES_TERMS_KINDS` gains `credit_index_swap`.
- **No schema moves.** The terms persist by kind in the registry's payload, which
  v4.3 reads and refuses by an unknown kind, as it refuses ADR-0079's four.
- **Nothing v4.3.0 published changes.** Its rates terms, valuations and booking
  are untouched.

---

# Consequences

- An index, a marked loan, a resetting swap and a barrier note on the worst of
  several are each one record, one position and one line of a run.
- A continuous barrier needs a range for every day of its window. That is what
  watching one is, and a dataset without them says so when the schedule is built.
- LIM-014 closes. ADR-0079's remaining limitation, one volatility, is BDY-015's.
