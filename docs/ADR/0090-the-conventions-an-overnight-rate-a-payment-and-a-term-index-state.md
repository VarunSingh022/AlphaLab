# ADR-0090: The Conventions an Overnight Rate, a Payment and a Term Index State -- Rounding, the Index's Own Calendar, and a Par Swap Quoted on Its Own Terms

## Status

**Accepted** (2026-12-24), under the owner's mandate of 2026-12-23 (D-18), which
brings this work into v4.4.0 and delegates its engineering decisions. It settles
ADR-0080's three known limitations (ledger LIM-015), ADR-0065's limitation 2 and
what remained of its limitation 4 (ledger LIM-016 and FEA-010, workstream W29),
and reverses nothing in either: a leg that states none of what follows is the leg
it was.

---

# Context

**A leg could say how an overnight rate compounds and not how its document
rounds it.** ADR-0080 gave a floating leg a look-back, an observation shift and a
lockout, and left three things out. Its rate was the exact one, where a note's
terms round it to the nearest hundred-thousandth of a percentage point before
the spread is added. Its days were the leg's business days, where SOFR is
published on the US government securities market's days whoever pays it. And its
coupon paid on the leg's own calendars, where a swap accruing on one market's
days may pay on two.

**A quote could not say any of it.** `SwapQuote` holds a par rate and two regular
schedules. Its floating leg is worth `P(start) - P(end)`, which is exact for a
forward read over its own period and for nothing else: not for a two-day payment
delay, a five-day look-back, a spread, or a term index whose three months are not
the period's. So a curve was solved from an instrument nobody quoted, and a swap
booked on its real terms was worth something at inception.

**What each is worth.** On one synthetic path of overnight rates falling from
4.30% through 2026, a quarter's coupon on 1,000,000 is about 10,000, and moves by:

| Convention stated | Change in the coupon |
| --- | --- |
| averaged instead of compounded | -42 to -55 |
| a five-day look-back | +47 to +63 |
| the same, under an observation shift | +54 to +76 |
| a two-day lockout | +0.9 to +6.4 |
| compounded on New York and London days instead of the index's own | -2.3 to +1.6 |
| rounded to five places | -0.9 to +0.9 |
| rounded to seven places | under 0.01 |

And a five-year curve solved from plain quotes, when the index's deposits start
or end a day or two off the leg's periods, misvalues the quoted swaps by 0.6 to
11 per million of notional.

---

# Decision drivers

1. **Nothing is chosen for the researcher.** Each convention is a field that is
   stated or absent. No index name implies one, and no default is a market's.
2. **A valuation, an accrual, a booking and a quote read one rule.** The days are
   placed once (`leg_periods`) and every reader takes them from there.
3. **What has been published is exact.** A period whose every rate is known is
   worth what it will be booked at, rounding included.
4. **A term that would move nothing is refused.** Two spellings of one contract
   would be two identities.
5. **Nothing released moves.** Every v4.3 payload, valuation identity and quote is
   byte for byte what it was.

---

# Decision

## 1. `DecimalRounding`: the places, and where a tie goes

`alphalab.conventions.DecimalRounding(places, ties)` rounds a `Decimal` to `places`
decimal places, from 0 to 20, with no default for either. `Ties` is `UP` (towards
positive infinity), `AWAY_FROM_ZERO` or `EVEN`. A document's "0.000005 being
rounded upwards" is `UP`. The three differ only for a tie, and `UP` differs from
`AWAY_FROM_ZERO` only below zero, where the words "rounded upwards" and "rounded
half up" are read both ways.

An overnight leg states up to two:

- `rounding`: the period's rate, once, after every day is in it and before its
  spread is added;
- `daily_rounding`: each day's interest on one unit of principal as it is added,
  so the compounded factor is kept to that many places, as a published compounded
  index is.

A period still projecting any day is **not** rounded: a forward is an expectation
and not a figure a document rounds.

## 2. The index's own calendars

`calendars` on the overnight terms are the index's. Every count of days is then
made in them: the look-back, the shift, the lockout and the days weighed. The
leg's own calendars place its periods and nothing else.

A period may then start or end on a day the index does not publish. The rule is
one sentence: **each calendar day of the period is weighed once, by the last rate
published at or before it.** So a period from a Saturday reads Friday's rate for
the Saturday and the Sunday, and one ending on a Saturday weighs Friday's for one
day. That is also what makes an `UNADJUSTED` schedule possible, as a loan's
interest periods are: it needs the index's calendars stated, and is refused
without them, as before.

## 3. `AveragedInArrears`

The same fields and the same days, averaged: `sum(r_i * d_i) / D`. A federal
funds swap's rate, and the loan market's daily simple interest. It is a class of
its own beside `CompoundedInArrears`, not a flag on it, because the two are
different rates of one index and a reader asks which.

## 4. The last period may differ

- `last_lockout` on the overnight terms: the last period's own lockout.
- `last_payment_lag` on the schedule: the last period's own payment lag.

Together they are a payment-delay note: each coupon paid two business days late,
and the last paid with the principal at maturity from a rate cut off the day
before. `overnight_days` refuses to place a period of such a leg unless it is told
whether it is the last.

## 5. The day a period pays

`LegSchedule` gains `payment_calendars` and `payment_convention` beside
ADR-0080's `payment_lag`:

- with a lag, the lag is counted in the payment's calendars;
- with none, the period pays on its end, moved by `payment_convention` where that
  is no business day of them. An unadjusted bond coupon paid "on the next business
  day" is `UNADJUSTED` with `payment_convention=FOLLOWING`.

A schedule that leaves a day unsaid is refused, and so is one that says something
that could move nothing: a convention where every period already ends on a
payment day, a convention beside a lag on every period, calendars that no lag or
convention reads, a last lag equal to the others'. Stating the leg's own calendars
again is the same schedule, and is kept as such.

A payment may fall before its period ends, under `PRECEDING`. From the day it
pays, the period has accrued nothing.

The contracts of ADR-0079 and ADR-0083 pay on their periods' ends, as those
records book them, and refuse any of this.

## 6. `IndexConventions`: a term index's own deposit

A term rate is the simple rate of a deposit that starts `spot_lag` business days
after its fixing, runs `tenor`, and accrues under a basis of its own, on its own
calendars. A `FloatingLeg` may state them. Its reset lag is then counted in the
index's calendars, and a rate not yet fixed is the curve's forward over the
index's dates, paid over the period's. A leg that states none reads its forward
over its period, as before.

A period that would reset on a day the index is not published is refused: it can
happen only with a lag of zero.

## 7. `ParSwapQuote`: a quote that is the instrument

`ParSwapQuote(terms, calendars, fixings)` holds the `SwapTerms` themselves, whose
fixed rate is the quoted par rate. The bootstrap reprices the swap by the rules
that value it: each payment on the day it is made, each forward over the dates it
is read on, each published rate as published. A swap within a look-back of the
anchor reads rates from before it, so `fixings` is required, and an empty mapping
says there is none.

Its pillar is the last date it reads, which is a payment's or the end of the last
rate projected. `SwapQuote` stays as it is, for the par rate and schedules a
textbook gives.

A coupon averaged over its days is worth nothing at a forward rate of zero, and
nothing again at a very high one, where it is discounted faster than it grows. So
two forward rates may reprice one such swap, a few per cent and several hundred, and
over the bootstrap's range of -100% to +1,000% its residual may have one sign at both
ends. The bootstrap then looks between them for the turn and solves at the lower
rate. A swap that no rate in the range reprices is refused, as before.

## 8. Accrual

What a leg has accrued to a business day is what a period ending on that day
would pay, whatever the convention. Under an observation shift this was not so in
v4.4.0's own earlier work: a shifted day's weight was cut by the accrual period's
days, and the accrued interest was wrong by up to 3.2 per million of notional
(finding V44-F42, never released).

## 9. Identity and persistence

- Each field is written only when stated. The instrument registry is written at
  version 5 when a record's terms state any of them, as for a payment lag or
  compounding, and at version 4 otherwise, byte for byte as v4.3 wrote it.
  Version 5 is v4.4.0's own, so no released reader meets it.
- A valuation's key says which days an overnight period reads and which dates an
  index's deposit runs between. Two calendars that place the same periods and
  differ on a day inside one give two values, and now two identities.
- A bootstrap's key holds a par swap's terms, a digest of its dates, and each
  published rate it read.

---

# Alternatives considered

- **Round every compounded rate as the ARRC's note terms do.** Rejected: loans,
  swaps and notes differ, and so do markets. ADR-0080 refused to choose for the
  same reason; the answer is a field.
- **A registry of indices with their conventions.** Rejected: SOFR's calendar and
  EURIBOR's tenor are reference data, which AlphaLab ships none of (BDY-013). A
  caller keeps such a table and builds terms from it.
- **Give `SwapQuote` the missing fields.** Rejected: it would restate `SwapTerms`
  field by field, and the two would drift. A quote that holds the terms cannot.
- **A flag for averaging.** Rejected (section 3).
- **Let an off-calendar day read the next rate published.** Rejected: that rate is
  not known on the day, and no convention reads it.
- **Compound the spread with the rate.** Not offered. The ARRC's loan conventions
  advise against it, since a spread adjustment already reflects compounding, and
  a leg's spread here is always added after (see Known limitations).

---

# Compatibility

- **Additive:** new names in `alphalab.conventions` and `alphalab.rates`, and
  trailing fields with defaults on `LegSchedule`, `FloatingLeg` and
  `CouponPeriod`.
- **Unreleased names changed.** v4.4.0's own `compounded_rate` is
  `overnight_rate`, since it averages too, and `pays_late_or_compounds` is no
  longer exported. Neither was in v4.3.
- **Nothing moves for terms that state none of it:** v4.3's payloads, valuation
  keys, quotes' canonical forms, registry digests and identities are unchanged.
  An overnight leg's valuation identity is not what earlier v4.4.0 work gave it.

---

# Known limitations

- **A spread is added after compounding and never compounded with the rate.** A
  document that compounds a margin or a spread adjustment day by day is not
  followed.
- **A look-back and a lockout are stated one at a time.** The 2021 definitions
  state each as its own option.
- **An index has one set of calendars.** The days its rate is fixed on and the days
  its deposit runs between are counted in the same ones. Where a market keeps two,
  the caller states the set the deposit runs on.
- **A cap or a floor on a floating rate is not a leg's term.** It is an option, and
  what it is worth needs a model of the rate.

---

# Consequences

- A note, a loan, a federal funds swap and an overnight swap that pays on two
  markets' days are each booked by their own document, reconciled to the cent
  against a loop written apart from the library.
- A curve solved from par swaps on their own terms values each of them at nothing,
  to about 1e-15 of notional, under every convention here.
- The published look-back example over Independence Day 2019 reads the days it
  says, with and without a shift.
