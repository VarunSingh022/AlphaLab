# ADR-0080: Overnight Rates Compounded in Arrears and Payment Dates -- Every Day's Published Rate, a Payment Delay, and a Coupon Paid on a Business Day

## Status

**Accepted** (2026-12-20), under the owner's delegation of the v4.4.0
programme's technical decisions (recorded in `docs/work/v4.4.0/programme.json`).
It is the record workstream W11 needs for two of ADR-0065's known limitations
-- a payment lag (limitation 4) and a bond quote's payment adjustment
(limitation 1) -- and for a gap the v4.4.0 historical audit found that no
earlier record held (ledger FEA-010): a floating leg could not compound an
overnight rate. It reverses no accepted decision; it extends ADR-0065's
declared terms.

---

# Context

**ADR-0065's floating leg reads one fixing a period.** Each period's rate is
the index's fixing `reset_lag` business days before its start: the
convention of a term rate, as IBOR was. Since the IBOR transition, the swaps
and notes the market trades on SOFR, ESTR, SONIA and TONA compound a
published overnight rate for every business day of a period, in arrears, as
the 2021 ISDA definitions state: with a lookback, an observation shift or a
lockout, and an overnight-rate swap pays each coupon a stated number of
business days after its period ends. A leg named `"USD-SOFR"` was read as a
term rate, one fixing a period, and nothing refused it.

**Every coupon paid on its period's end** (ADR-0065 limitation 4), and a bond
quote discounted each coupon at its unadjusted date (limitation 1), a day or
two early when the date is a holiday.

**A swap closed at its fixed leg's last payment.** Booking settled a swap at
`fixed[-1].end`. A swap whose legs end on different days -- a fixed leg
modified following and a floating leg following, from a month's last day to
a Saturday -- was refused for trading until its floating leg's last coupon,
and a record stopped at the fixed leg's lost that coupon (ledger ACC-019,
programme finding V44-F06).

---

# Decision drivers

1. **Booked cash is exact.** A compounded coupon is computed from each day's
   published rate in decimal arithmetic, under the accounting context, as
   every booked payment is (ADR-0058 class 1).
2. **Nothing is read early.** Each day's rate is read only as published by the
   payment that needs it; one not supplied, or published after it, is refused.
3. **Every v4.3 identity and payload is unchanged.** A leg that states neither
   convention is written, valued and booked as v4.3 did it.
4. **A reader that cannot represent a convention refuses it.** A payload
   carrying one is never misread by a release that knows neither.

---

# Decision

## 1. Compounding: `CompoundedInArrears` on a `FloatingLeg`

`FloatingLeg` gains a trailing `compounding: CompoundedInArrears | None`.
`CompoundedInArrears(lookback, observation_shift, lockout)` states the 2021
definitions' options:

- each business day `b_i` of the period `[start, end)`, in the leg's
  calendars, reads the rate published for the business day `lookback`
  business days before it, weighted by the calendar days `d_i` to the next
  business day;
- under an observation shift, the weights are the observation period's -- the
  period shifted back `lookback` business days -- and each day reads its own
  rate;
- under a lockout, the period's last `lockout` business days read the rate of
  the business day before them; it is not combined with a lookback.

The period's rate is `(prod(1 + r_i * d_i / B) - 1) * B / D`, `B` the basis's
days and `D` the days weighed, unrounded; the spread is added after
compounding. A compounded leg has no reset lag, accrues ACT/360 or ACT/365
(fixed), and runs between business days (an unadjusted schedule is
refused). `alphalab.rates.overnight` places the days (`overnight_days`) and
compounds them exactly (`compounded_rate`).

**Amended in v4.4.0 (ADR-0090).** A leg may also average its days
(`AveragedInArrears`), count them on its index's own calendars, round, and lock
out its last period differently. `compounded_rate` is `overnight_rate`. A leg that
states its index's calendars may be unadjusted.

## 2. Payment dates: `LegSchedule.payment_lag` and `CouponPeriod.payment`

`LegSchedule` gains a trailing `payment_lag`: business days, in its
calendars, from each period's end to the day it pays. `CouponPeriod` gains a
trailing `payment` (its end unless lagged; `pays` reads it as a date). Every
valuation discounts a coupon from the day it pays, and a period that has
ended but pays later is owed -- its rate known, its coupon in the value, not
in the accrued interest.

A `BondQuote` may state a `payment` convention and its `calendars`: each cash
flow is then discounted from the business day the convention moves its date
to, its amount and whether it follows settlement still read on the
unadjusted date, as a bond accrues.

**Amended in v4.4.0 (ADR-0090).** The lag may be counted in the payment's own
calendars, an end may move by the payment's own convention, and the last period
may pay by its own lag.

## 3. Booking

`backtesting.rates_payments` books each coupon on the day it pays. A
compounded coupon reads every day's rate as published by the payment's
instant, the latest where republished. A swap is closed after both legs'
last payments.

## 4. Valuation

A day whose rate is published before the valuation date reads it; a later
day is projected as the curve's forward to the next business day. With no
lookback the projected days telescope exactly to `P(start) / P(end)`, the
forward a quoted swap's floating leg is built on (ADR-0065 settled point 7),
so a compounded leg and a term leg value alike where no rate is yet
published. A running period's accrued interest compounds the rates published
before the day.

## 5. Persistence

Each new field is written only when stated. A compounded leg is written
with its compounding in place of the reset lag it cannot have, so a reader
that knows one fixing a period refuses it (v4.3 reads a missing key as
"not rates terms"). The instrument registry snapshot is written at version 5
when, and only when, a record's terms pay late or compound, or state another
convention v4.4 added (ADR-0090, ADR-0091); every other registry is written at
version 4, byte for byte as v4.3 wrote it, and a payload whose version contradicts
its terms is refused, as D-01 holds every v4.4 payload.

## 6. The contracts of ADR-0079

A CDS's premium, a TRS's funding and a securities loan's billing pay on each
period's end, as ADR-0079 books them: a payment lag is refused. A TRS's
funding leg may compound an overnight rate, read as a swap's is.

---

# Settled at implementation (2026-12-20)

- **The weights are calendar days to the next business day**, the last to
  the period's end: a Friday before a Monday holiday weighs four days.
- **Under an observation shift, each accrual day maps to the observation
  day `lookback` business days before it**, so both periods have the same
  number of business days and the weights are the observation period's.
- **A swap's final payment is the later of its legs' last payments**
  (V44-F06): `max(fixed[-1].pays, floating[-1].pays)`. For legs on one
  schedule it is the day v4.3 settled on.

---

# Alternatives considered

- **A separate overnight leg class.** Rejected: its schedule, valuation and
  booking would duplicate the floating leg's, and every instrument that takes
  a floating leg -- a swap, a floater, a TRS's funding -- would need a second
  path. A field with a default keeps every existing leg as it was.
- **Project the compounded rate, and book a projection.** Rejected: booked
  cash reads published rates, never a curve.
- **Round the compounded rate.** Not stated by the definitions uniformly
  across indices and documents; the rate is unrounded, and a known
  limitation. (Since ADR-0090 a leg states its rounding, or has none.)
- **Leave the instrument registry at version 4.** Rejected: a v4.3 reader
  would read a lagged leg as paying on its period's end.

---

# Compatibility

- **Additive:** trailing fields with defaults (`LegSchedule.payment_lag`,
  `FloatingLeg.compounding`, `CouponPeriod.payment`, `BondQuote.payment` and
  `calendars`), new names, recorded in the API manifest.
- **Nothing moves for terms that state neither convention:** their payloads,
  valuation keys, quotes' canonical forms, instrument registry digests and
  every identity are v4.3's.
- **One behaviour change, a fix:** a swap whose legs end on different days is
  closed after both legs' last payments (ACC-019).
- `INSTRUMENT_SNAPSHOT_SCHEMA` is 5; version 4 is still written for every
  registry without the new conventions.

**Known limitations**

- **A compounded rate is unrounded.** (Settled in v4.4, ADR-0090 section 1:
  `DecimalRounding`.) A document that rounds the compounded
  rate, or the daily interest, to stated decimal places is not followed: the
  rate is the exact compounded figure.
- **The days compounded are the leg's business days.** (Settled in v4.4, ADR-0090
  section 2: `calendars`.) An index published on
  a calendar other than the leg's -- SOFR on the US government securities
  calendar under a swap paid on New York and London days -- is compounded on
  the leg's calendars; the researcher states the index's calendar as the
  leg's to compound on its days.
- **A quoted swap's floating leg compounds over its own accrual period.** (Settled
  in v4.4, ADR-0090 section 7: `ParSwapQuote`.) A
  quote's floating leg on one curve is `P(start) - P(end)`, exact for
  compounding without a lookback; a lookback, a shift or a payment delay in a
  quote is not modelled (ADR-0065 limitation 2 stays).

---

# Consequences

- An overnight-rate swap, an FRN and a TRS's overnight funding book their
  coupons from the rates as they were published, reconciled to the cent, and
  are valued off a curve with what has been published already read.
- A coupon paid late is booked and discounted on the day it pays, and a bond
  quote's coupon on a holiday is discounted from the day after it.
- A swap whose legs end on different days pays both legs' last coupons.
