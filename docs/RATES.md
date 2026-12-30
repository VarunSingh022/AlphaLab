# Rates: Curves Under a Named Interpolation, Instruments by Declared Terms

Until v4.3 AlphaLab had no curve bootstrapper and no fixed-income engine
(BDY-014). The objection was never to curves. It was to a library choosing the
interpolation, which changes every forward read off the result. `alphalab.rates`
(v4.3, ADR-0065) reopens the boundary on that objection's own terms: the
interpolation is required and named, and every other choice is the
researcher's, stated and recorded.

None of this says a rates strategy works. It says what each curve is, what each
instrument pays and when, and what each position booked, so a rates book can be
read and reconciled.

---

## Three rules that hold everywhere

**Named, never defaulted.** A curve cannot exist without an `Interpolation`. A
read beyond its last pillar is refused unless it states an `Extrapolation`. An
instrument's day counts, steps, business-day conventions, calendars, reset
lags, indices and fixing sources are each stated, and none has a default
(AC-12).

**Supplied, never shipped.** The engine ships no curve, no quote, no fixing
and no index print (AC-22). Each is the researcher's, and a fixing a payment
needs that nobody supplies, or that was published only after the payment, is
refused.

**Identified by the problem, not by its last bits.** A curve's, a bootstrap's
and a valuation's identities cover their inputs, method, interpolation and
conventions, as ADR-0058 gave estimates. A solved discount factor passes
through `exp` and `log`, so it is recorded beside the identity and never in
it.

---

## Start here

```python
from datetime import date, timedelta

from alphalab.conventions import BusinessDayConvention, Compounding, DayCount, Tenor
from alphalab.rates import DepositQuote, Interpolation, SwapQuote, bootstrap_curve


class Weekdays:
    """A calendar is the caller's; this one is open Monday to Friday."""

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5


spot = date(2025, 1, 17)
quotes = [
    DepositQuote(spot, spot + timedelta(days=91), 0.0436, DayCount.ACT_360),
    *(
        SwapQuote(
            spot,
            Tenor.parse(f"{years}Y"),
            rate,
            Tenor.parse("1Y"),  # the fixed leg's step
            DayCount.THIRTY_360_US,
            Tenor.parse("3M"),  # the floating leg's
            BusinessDayConvention.MODIFIED_FOLLOWING,
            (Weekdays(),),
            end_of_month=False,
        )
        for years, rate in ((2, 0.0405), (5, 0.0418), (10, 0.0431))
    ),
]
result = bootstrap_curve(
    "USD-SWAP",
    "USD",
    date(2025, 1, 15),
    DayCount.ACT_365_FIXED,
    Interpolation.LOG_LINEAR_DISCOUNT,
    quotes,
    tolerance=1e-14,
    max_iterations=100,
)
curve = result.curve
print(curve.zero_rate(date(2030, 1, 17), Compounding.CONTINUOUS))
print(result.largest_error)  # every quote repriced, in its own units
```

---

## Curves

A `DiscountCurve` is its `Pillar`s, dates with discount factors, in a stated
currency, read on a stated day count's time axis from its anchor, where the
discount factor is one. A basis that needs an instrument's terms (ACT/ACT ICMA,
ACT/365L, 30E/360 ISDA, BUS/252) cannot be a curve's axis.

| Interpolation | Between pillars | Before the first |
| --- | --- | --- |
| `LOG_LINEAR_DISCOUNT` | `ln P` linear in time: piecewise-flat forwards | from `P = 1` at the anchor |
| `LINEAR_ZERO` | the continuously compounded zero rate linear in time | the first pillar's zero rate, flat |

| Extrapolation | Beyond the last pillar |
| --- | --- |
| none stated | refused (`CurveRangeError`) |
| `FLAT_FORWARD` | the last segment's continuously compounded forward continues |
| `FLAT_ZERO` | the last pillar's zero rate continues |

A pillar reads back its own discount factor, bit for bit. A curve answers
`discount`, `zero_rate` under a stated `Compounding`, `forward_rate` under a
stated basis, and `shifted`, which moves every zero rate by exactly its amount
under both interpolations: the bump a DV01 is measured by.

A projection curve for an index is a curve too: its pseudo-discount factors
are read only for forwards. Discounting at one curve and projecting from
another is a choice you state by passing both.

---

## Bootstrapping

`bootstrap_curve` solves each pillar in turn, in order of the last date each
quote reads, by Brent's method on `ln P`, to the tolerance you state, within
the iterations you state. Between the previous pillar and the new one, the
curve is read by its own interpolation while it is solved.

| Quote | States |
| --- | --- |
| `DepositQuote` | a simple rate from its start to its end, under its basis |
| `FraQuote` | an FRA's simple rate over its period |
| `FutureQuote` | a price, and its convexity adjustment: zero states none |
| `SwapQuote` | a par rate, each leg's schedule, the fixed leg's basis |
| `ParSwapQuote` | a swap's own terms, its fixed rate the par rate quoted (v4.4) |
| `BondQuote` | a fixed-coupon bond's full price at its settlement |

- A quote no discount factor reprices, with the segment's forward anywhere from
  -100% to +1,000% a year, is refused with its residuals (`BootstrapError`).
- A pillar not solved within its iterations is refused too.
- A `ParSwapQuote` is repriced by the rules that value the swap: its payment
  delay, its index's own dates, its look-back, and the rates already published,
  which you supply. A `SwapQuote` reads its forwards over its own periods. At rates
  near 4% the two curves price a swap within a few hundredths of a basis point of
  each other for a two-day payment delay, and about two basis points apart for a
  rate averaged and not compounded
  (`examples/100_read_rates_as_their_documents_write_them.py`).
- Each quote's `Repricing` is read off the curve returned, and each pillar's
  convergence report is kept.

Given `discount=`, the bootstrap builds a projection curve against it: a
swap's cash flows are discounted at the given curve, and its forwards read off
the one being built. That is OIS discounting, stated.

**GR-6.** The bootstrap reproduces Hull's Treasury bootstrap (*Options,
Futures, and Other Derivatives*, 8th edition, Tables 4.3 and 4.4) to the three
decimals published, under both interpolations. It also reproduces his two-year
swap zero rate of 4.953% (`tests/unit/rates/test_bootstrap.py`).

---

## Instruments by declared terms

| Record type | Terms | One unit held |
| --- | --- | --- |
| `SWAP` | `SwapTerms` | receives the fixed leg, pays the floating; a negative quantity pays fixed |
| `SWAP` | `TwoLegSwapTerms` | receives one leg and pays another, in one currency or two, principal exchanged or not (v4.5) |
| `OPTION` | `CapFloorTerms` | each period's rate above a strike, or below it (v4.5) |
| `FRA` | `FraTerms` | receives the fixing, pays the contract rate, settled at the start |
| `BOND` | `FloaterTerms` | a floating leg's coupons and a redemption |
| `BOND` | `LinkerTerms` | real coupons and principal scaled by an index ratio |
| `REPO` | `RepoTerms` | one unit of cash lent at a rate against collateral less a haircut |
| `CREDIT_DEFAULT_SWAP` | `CreditDefaultSwapTerms` | buys protection on a reference entity, paying a fixed premium (v4.4) |
| `TOTAL_RETURN_SWAP` | `TotalReturnSwapTerms` | receives a reference asset's total return on stated units, pays the funding (v4.4) |
| `SECURITIES_LOAN` | `SecuritiesLoanTerms` | lends units of a security for a fee on a stated value; a negative quantity borrows (v4.4) |
| `STRUCTURED_NOTE` | `StructuredNoteTerms` | a note's conditional coupons, early redemptions and redemption at maturity (v4.4) |

A bond declaring no terms is a fixed-rate bond, as it always was. Each leg is
a `FixedLeg` or a `FloatingLeg` on a `LegSchedule`: a step, a convention,
calendars by id, an end-of-month rule, and the day each period pays when that is
not its end ([below](#the-day-a-coupon-pays-v44)). A length that is not a whole
number of steps leaves a broken period, and where it goes is the instrument's
choice: `LegSchedule.stub` states it, and one nobody placed is refused
([below](#a-broken-period-v45)).

A swap's and an FRA's economics settle as `cash_equity` or
`futures_variation`, and allow a negative price: a unit is worth its value per
unit of notional. A bond's and a repo's settle as `cash_equity`.

A linker reads its reference index from the index's monthly prints, by its
lag in months and its `Indexation`:

- `MONTHLY`: the print of the month `lag` months before;
- `DAILY_INTERPOLATED`: towards the next month's print by the day of the
  month, as US TIPS and post-2005 index-linked gilts do.

Its ratio is that reference index over its base (`index_ratio`). Where the bond's
document rounds the index and the ratio, state `index_rounding`: a US TIPS rounds
both to five places, `DecimalRounding(5, Ties.UP)` (v4.4, ADR-0091). Unstated,
neither is rounded.

---

## Valuing

`value_swap`, `value_fra`, `value_floater`, `value_linker`, `value_repo` and
`value_flows` each value one unit as of the curves' date and return a
`Valuation`: the value, each leg, what is accrued, a par rate where there is
one, and its `valuation_id`.

- A period paid on or before the date is not valued.
- A rate fixed before it is read from the fixings you supply, and refused when
  absent.
- A rate fixing on or after it is projected over the period itself, or over its
  index's own deposit where the leg states one (`IndexConventions`, v4.4).

A swap struck at a quoted par rate is worth nothing on the curve bootstrapped
from that quote: parity at inception, on one curve and against a stated OIS
curve. A linker is valued off a real curve, at today's index ratio times its
real flows.

A linker's deflation floor pays what its index ratio falls short of one at
maturity. It is worth what a model says, and `value_linker` takes the one you
state (v4.4, ADR-0091): `floor=LognormalIndexRatio(volatility, expiry, day_count)`,
`NormalIndexRatio`, or your own `IndexRatioModel`, with the `nominal` curve that
gives the ratio's forward and discounts what the floor pays. The volatility, and
the date after which nothing more can move the ratio, are yours. With no model the
floor is left out of the value, and `Valuation.legs` has no `floor`.

Credit:

- `spread_curve` builds a curve of spread factors, and `spread_value` prices
  flows over it.
- `hazard_curve` builds a `CreditCurve` of survival probabilities with a
  stated recovery, and `risky_value` prices flows on a notional. A default's
  recovery is paid on the payment grid.

Default events are not simulated.

---

## On the run's path

`backtesting.rates_payments` turns a rates record's terms into the schedule's
own entries:

- each coupon is a per-unit `ScheduledDistribution` at its payment instant,
  your `PaymentTime`. A swap's legs are netted on a common date.
- the final payment is a `ScheduledSettlement` closing every position at the
  price its terms state: an FRA's settlement, a repo's repayment, a floater's
  redemption, a linker's indexed principal, a swap, a cap or a floor at nothing.

Fixings and prints arrive as `PublishedFixing` and `PublishedPrint`, each with
the instant it was published. A payment reads only what was published by its
own instant.

```python
from datetime import time

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.rates_payments import PaymentTime, rates_payments

payments = rates_payments(
    swap_record,  # a SWAP record declaring SwapTerms and its last trading instant
    {"USNY": Weekdays()},
    PaymentTime("America/New_York", time(17)),
    start=first_instant,
    end=last_instant,
    fixings=published,  # each fixing with the instant it was published
)
schedule = RunSchedule.of(distributions=payments.distributions, settlements=payments.settlements)
```

A coupon's cash is booked at its payment date to whoever holds the instrument
then, as a bond's coupon is. What a position has accrued is stated by its
conventions (`Valuation.accrued`, `swap_accrued`) rather than posted day by day
(ADR-0065 settled point 28). A position is marked by the prices the run is
given, which you may compute off curves. The cash ledger stays the book of
record.

---

## Overnight rates (v4.4)

A swap or note on SOFR, ESTR, SONIA or TONA compounds a published rate for
every business day of each period (ADR-0080, ADR-0090). Declare the floating leg
with a `CompoundedInArrears` -- a lookback in business days, an observation shift,
or a lockout, as the 2021 ISDA definitions state them -- and a reset lag of zero:

```python
from alphalab.rates import CompoundedInArrears, FloatingLeg, LegSchedule

sofr = FloatingLeg(
    Decimal("1"),
    "USD-SOFR",
    Decimal("0"),
    DayCount.ACT_360,
    LegSchedule(Tenor.parse("3M"), BusinessDayConvention.MODIFIED_FOLLOWING, ("USGS",), False, 2),
    0,
    "FRBNY",
    CompoundedInArrears(lookback=0),
)
```

- Each business day reads its rate, weighted by its calendar days to the next
  business day; the period's rate is `(prod(1 + r_i d_i / B) - 1) B / D`, the
  spread added after (`overnight_days`, `overnight_rate`).
- `AveragedInArrears` has the same fields and averages instead, as a federal funds
  swap and a loan's daily simple interest do: `sum(r_i * d_i) / D`.
- `calendars` states the index's own business days, where they are not the leg's: a
  swap whose periods end on the days two cities are open compounds a rate one of
  them publishes. Every look-back, lockout and weight is then counted in them, and
  the leg may be `UNADJUSTED`.
- `rounding` rounds the period's rate, and `daily_rounding` each day's interest as
  it is added, each a `DecimalRounding(places, ties)`. Neither is assumed, and a
  rate still being projected is not rounded.
- `last_lockout` cuts the last period's rate off earlier than the others', as a
  note that pays its last coupon with its principal does.
- On a run, `rates_payments` reads every day's rate as published by the
  payment that needs it -- give `PublishedFixing`s with each day's publication
  instant -- and refuses one missing or published late.
- A valuation reads what has been published before its date and projects the
  rest off the curve; with no lookback the projection is `P(start) / P(end)`.
- A `BondQuote` may state a `payment` convention and its calendars, so a
  coupon falling on a holiday is discounted from the day it is paid.

---

### A document's words, and the field each is

| The document says | The leg states |
| --- | --- |
| "a five business day look-back" | `CompoundedInArrears(5)` |
| "with an observation shift" | `observation_shift=True` |
| "to the nearest one hundred-thousandth of a percentage point, 0.000005 being rounded upwards" | `rounding=DecimalRounding(7, Ties.UP)` |
| "each U.S. Government Securities Business Day" | `calendars=("USGS",)`, beside the leg's own |
| "interest is payable two business days after each period ends" | `payment_lag=2` |
| "the final interest is payable at maturity" | `last_payment_lag=0`, with the `last_lockout` it needs |
| "if a payment date is not a business day, on the next, with no change in interest" | an `UNADJUSTED` schedule, `payment_convention=FOLLOWING` |

### The day a coupon pays (v4.4)

A period pays on its end unless its `LegSchedule` says otherwise:

- `payment_lag` business days later, counted in `payment_calendars`, or in the leg's
  own calendars if none are stated;
- or on its end moved by `payment_convention`, in those same calendars;
- and by `last_payment_lag` for the last period, where it differs.

A schedule that states something that could move no payment is refused, so one
instrument has one description. A payment before its period's end is allowed, and
the period has nothing accrued from the day it pays.

### A term index's own dates (v4.4)

A term rate is a deposit's: it starts some days after it is fixed and runs its own
tenor. `FloatingLeg(..., index_conventions=IndexConventions(tenor, spot_lag,
day_count, convention, calendars, end_of_month))` states it. The leg's reset lag is
then counted in the index's calendars, and a rate not yet fixed is the curve's
forward over the deposit's dates, paid over the period's.

---

### A broken period (v4.5)

A swap from the day a loan is drawn to the day it matures seldom runs a whole number of its
periods. `LegSchedule(..., stub=StubPlacement.SHORT_FIRST)` says where what is left goes
([ADR-0113](ADR/0113-swaps-of-any-two-legs-and-options-on-rates.md)):

| `StubPlacement` | Regular dates counted | The broken period is |
| --- | --- | --- |
| `SHORT_FIRST` | back from the end | what is left at the start |
| `LONG_FIRST` | back from the end | that, and the regular period after it |
| `SHORT_LAST` | forward from the start | what is left at the end |
| `LONG_LAST` | forward from the start | that, and the regular period before it |

- The length may then be in days: `Tenor((end - start).days, TenorUnit.DAYS)` runs from one date
  to another.
- ACT/ACT (ICMA) measures it by the regular periods it lies in, each part over its own.
- A leg on a term index says what it pays then, by `stub_rate`: `StubRate(rate=...)` is a rate the
  contract states, and `StubRate(between=(("EUR-1M", one), ("EUR-3M", three)))` reads between two
  fixings by the days each index runs for. An overnight leg reads those days as any others.

---

## Swaps of any two legs, caps and swaptions (v4.5)

`TwoLegSwapTerms` is what `SwapTerms` is not: two floating legs, two currencies, or both. Each side is
a `SwapSide`, a currency and a leg, and either leg may have a notional of each period's own
(`notionals`), as `SwapTerms`' may.

- **`PrincipalExchange`** says what of the notionals changes hands: nothing, all of it at the end, or
  at the start too. What a notional falls by between two periods is then paid the day they meet, and
  booked as principal, apart from interest (`CashFlowKind.PRINCIPAL`).
- **`FxReset`** sets one side's notional again at the start of each period, at a published exchange
  rate, as dealers do with each other.
- **`value_two_leg_swap`** takes a discount curve for each currency, a projection curve for each
  index, and the spot rate where there are two currencies. The two discount curves state the forward
  exchange rate between them, and so the market's basis is in one of them. `par_rate` is the rate or
  spread the side received would need for the swap to be worth nothing.

A run books each side in its own currency, which it must settle
(`ExecutionPipelineConfig.also_settles`).

**A cap or a floor** (`CapFloorTerms`) is bought for its premium and pays each period's rate past its
strike. `value_cap_floor` and `value_swaption` take the model you state: `NormalRate(volatility)`, whose
volatility is in points of rate, `LognormalRate(volatility, shift)`, or an object of your own with
`option` and `canonical` (`RateOptionModel`):

```python
from datetime import date
from decimal import Decimal

from alphalab.conventions import BusinessDayConvention, DayCount, Tenor
from alphalab.rates import (
    CapFloorTerms,
    DiscountCurve,
    FloatingLeg,
    Interpolation,
    LegSchedule,
    NormalRate,
    Pillar,
    RateOption,
    value_cap_floor,
)


class EveryDay:
    def is_trading_day(self, day: date) -> bool:
        return True


curve = DiscountCurve(
    "USD", "USD", date(2026, 1, 15), DayCount.ACT_365_FIXED,
    (Pillar(date(2028, 1, 15), 0.92),), Interpolation.LOG_LINEAR_DISCOUNT,
)  # fmt: skip
quarterly = LegSchedule(Tenor.parse("3M"), BusinessDayConvention.UNADJUSTED, ("ALL",), False)
leg = FloatingLeg(Decimal(100), "USD-3M", Decimal(0), DayCount.ACT_360, quarterly, 0, "Doc")
year = Tenor.parse("1Y")
cap, floor = (
    CapFloorTerms("USD", date(2026, 1, 15), year, leg, Decimal("0.0415"), kind)
    for kind in RateOption
)
worth = [
    value_cap_floor(
        terms, discount=curve, projection=curve, model=NormalRate(0.0095),
        calendars={"ALL": EveryDay()}, fixings={},
    )
    for terms in (cap, floor)
]  # fmt: skip
# A cap less a floor is a swap: what the leg is worth above its strike.
swap = worth[0].annuity * (worth[0].par_rate - 0.0415)
assert abs((worth[0].value - worth[1].value) - swap) < 1e-12
```

**A swaption** is the right to one unit of a `SwapTerms`: `value_swaption(terms, expiry=...,
receives_fixed=...)`. In a run it is an option on the swap's own record, struck at a price of nothing
(`OptionTerms(strike=Decimal(0), allows_negative_prices=True, ...)`): a call is exercised into the
swap, and a put into its other side. Example 111 holds one.

---

## Credit, total return, lending and notes (v4.4)

ADR-0079 adds four classes on the same footing, and ADR-0083 what they left
out. Each is declared with its terms, valued in `alphalab.rates` from inputs you
state, and booked on a run by `backtesting.contract_payments` as schedule
entries, every figure read only as published by the payment that needs it.

- **A credit default swap** is valued on a `CreditCurve` and a discount curve
  (`value_credit_default_swap`: its protection and premium legs, the premium
  accrued to a default paid at it, its par spread and risky annuity). On a
  run, `credit_default_payments` books its premium; a `CreditEvent` of its
  reference -- determined on a day, its auction's recovery, settled on a day,
  published at an instant -- stops the premium, books the accrued premium to
  the determination day, and settles the swap at one less the recovery.
- **A credit index** is one record on many names (`CreditIndexTerms`, each
  `IndexConstituent` at its weight). `credit_index_payments` pays the premium
  on the weights still in it, and each name's event at its own auction, and
  stands until the last of them. `value_credit_index` reads one curve for the
  index, or one a name for its intrinsic value; `jump_to_default` says what
  each name's default today would cost.
- **A total return swap** pays at each period's end its units times the
  reference's change in `PublishedPrice` and the `ReferenceDividend`s it went
  ex in the period, less the funding coupon, fixed or floating
  (`total_return_payments`). Its `reset` sets the funding notional or the units
  again at each period's start, or neither. `value_total_return_swap` is what
  has accrued; `total_return_swap_present_value` is every period to its end,
  from a stated yield and curves.
- **A securities loan** bills its fee on its billing schedule, each date a
  business day, as a `FEE` (`securities_loan_payments`): on a stated value, or
  on the security's published price each day (`LoanRevaluation`: the margin it
  is valued at, and how many business days before each day its mark is).
  `value_securities_loan` gives the fee leg; with `market_fee`, its mark against
  the market. A loan is entered at nothing, so its economics allow a negative
  price, as a swap's do.
- **A structured note** pays each coupon whose barrier holds on its
  observation day, the first early redemption reached, or the piecewise-linear
  redemption of its final performance (`structured_note_payments`). It is on
  one underlying, or on a `NoteBasket` read as its members' worst, best or
  weighted performance.
- **A note's barrier** (`NoteBarrier`) changes what it redeems if it is touched
  on a business day of its window: watched on each day's published price
  (`DAILY_CLOSE`), or continuously, on the day's `PublishedRange` -- the lowest
  and highest price it traded at. Every day of the window needs its figure up
  to the first that touches it. A barrier that daily ranges cannot decide, such
  as an average's, is refused `CONTINUOUS`.

`value_structured_note` values a note from an `UnderlyingModel` for each
underlying -- spot, volatility, yield, past fixings -- and their correlation: in
closed form for one underlying without an early redemption or a barrier, by
seeded Monte Carlo otherwise, its standard error reported. This is a worst-of
note that redeems the worse share's performance if either trades 30% down:

```python
import math
from datetime import date
from decimal import Decimal

from alphalab.conventions import DayCount
from alphalab.rates import (
    BarrierDirection,
    BarrierObservation,
    BasketMember,
    BasketPerformance,
    DiscountCurve,
    Interpolation,
    NoteBarrier,
    NoteBasket,
    PayoffSegment,
    Pillar,
    StructuredNoteTerms,
    UnderlyingModel,
    structured_note_sensitivities,
    value_structured_note,
)

issue, final, maturity = date(2026, 1, 2), date(2027, 1, 4), date(2027, 1, 6)
par = (PayoffSegment(Decimal(0), None, Decimal(1), Decimal(0)),)
the_worse_below_par = (
    PayoffSegment(Decimal(0), Decimal(1), Decimal(0), Decimal(1)),
    PayoffSegment(Decimal(1), None, Decimal(1), Decimal(0)),
)
note = StructuredNoteTerms(
    currency="USD",
    issue=issue,
    maturity=maturity,
    notional=Decimal(1000),
    underlying=NoteBasket(
        (BasketMember("AAA", Decimal(100)), BasketMember("BBB", Decimal(50))),
        BasketPerformance.WORST_OF,
    ),
    initial=None,
    coupons=(),
    autocalls=(),
    final_observed=final,
    payoff=par,
    barrier=NoteBarrier(
        level=Decimal("0.7"),
        direction=BarrierDirection.DOWN,
        observation=BarrierObservation.CONTINUOUS,
        first=date(2026, 1, 5),
        last=final,
        calendars=("XNYS",),
        payoff=the_worse_below_par,
    ),
)
curve = DiscountCurve(
    "USD-FLAT",
    "USD",
    issue,
    DayCount.ACT_365_FIXED,
    (Pillar(maturity, math.exp(-0.04 * (maturity - issue).days / 365)),),
    Interpolation.LOG_LINEAR_DISCOUNT,
    None,
)
inputs = {
    "underlyings": (
        UnderlyingModel("AAA", Decimal(100), 0.25, 0.01, {}),
        UnderlyingModel("BBB", Decimal(50), 0.35, 0.0, {}),
    ),
    "correlation": ((1.0, 0.5), (0.5, 1.0)),
    "discount": curve,
    "touched": False,  # nothing of its window had traded by the curve's date
    "step_days": 14,
    "paths": 4000,
    "seed": 7,
}
valued = value_structured_note(note, **inputs)
risk = structured_note_sensitivities(
    note, spot_move=0.01, volatility_move=0.01, rate_move=0.0001, **inputs
)
# About 848, two or three either way: a bond worth 960 less what the barrier may cost.
print(valued.valuation.value, valued.standard_error)
print(dict(risk.deltas))  # the shares of each that hedge one note
```

A contract that ends early settles then, so its record stops trading by then.
A market's standard contract is a declaration of these terms: a standard CDS
accrues from its previous roll date, declared as its start, and a dividend
paid net of withholding is given net. A note's value is under one stated
volatility an underlying: a smile is an exotic's model, and yours (BDY-015); its
cash depends on none.

---

## S-06, end to end

`examples/85_trade_a_duration_neutral_curve_book.py` holds a two-year Treasury
note against a ten-year payer swap through a synthetic 2025.

- Each week a swap curve and a Treasury curve are bootstrapped under a named
  interpolation, the notes at ACT/ACT (ICMA).
- Each instrument is marked off its own curve.
- Every coupon is booked by the run from fixings as they were published.

It runs as an experiment of two trials. One sizes the swap to a zero parallel
DV01 at inception. The other sizes it to the note's face, which leaves the
book short the level. `tests/integration/test_rates_end_to_end.py` reconciles
the duration book's cash to the cent.

---

## Not here

- Rate options beyond caps, floors and European swaptions, CVA and XVA, and default
  simulation (BDY-014, narrowed): a credit event enters a run as published, never drawn.
- A structured note valued under a volatility smile (BDY-015): its cash reads
  published prices, and its value one stated volatility an underlying.
- A spread compounded with its rate (ADR-0090).
- A bond that repays its principal as it goes, and a swaption settled in cash by its yield
  (ADR-0113).
- An inflation projection curve: a linker's forward index ratio is what the real
  and nominal curves you state imply (ADR-0091).
- Non-local interpolations, such as splines, whose pillars would be solved
  together rather than in turn.
