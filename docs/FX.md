# FX Deals: an Account Holds Currencies, Not Pairs

Until v4.3 an FX trade was booked as units of a pair (GAP-23). Buying a million
EUR/USD held a million "units" valued in dollars, and moved dollars and no
euros, so the account never held the currency it bought. A record that declares
an FX deal's terms (v4.3, ADR-0067) is booked as the two currencies the deal
exchanges, each pending until a value date counted by the pair's own rule. A
record that declares none is booked as it always was.

None of this says a currency strategy works. It says what each deal moved and
when, in each currency, so a book of them can be read and reconciled.

---

## Three rules that hold everywhere

**Currencies, not pairs.** A deal leaves cash in two currencies and no
position. What it is worth later is what those balances are worth, converted on
demand at rates the run supplies, with their provenance (ADR-0020). Nothing
converts at a fill, and nothing triangulates or inverts a rate (AC-17).

**Declared, never inferred.** A pair's value-date rule is stated: its spot lag,
the calendars a counted day must be open in, and those its value date must be
open in. Nothing is read from a pair's name. Every calendar is the run's, from
a pack (ADR-0059) or the researcher, and a calendar the rule names but the run
does not declare is refused. None is assumed open.

**Funded, unless its terms say otherwise.** A deal is paid from the cash of the
currency it pays, by its value date. A deal that cash cannot cover is refused
before an order exists. Two terms change that, and both are stated: a line on
the pair (*On a line*, below), and a dealer's margin agreement on the account
(*On margin*).

---

## Start here

```python
from dataclasses import replace

from alphalab.conventions import BusinessDayConvention, Tenor, TenorUnit
from alphalab.core.enums import AssetType
from alphalab.instrument import FxKind, FxTerms, FxValueDateRule, InstrumentRecord

# EUR/USD's common rule: two days counted in TARGET, settled where TARGET and
# New York are both open. The ids name calendars the run declares.
spot_rule = FxValueDateRule(2, ("TARGET",), ("TARGET", "USNY"))
three_months = replace(
    spot_rule,
    tenor=Tenor(3, TenorUnit.MONTHS),
    convention=BusinessDayConvention.MODIFIED_FOLLOWING,
    end_of_month=True,
)
spot = InstrumentRecord(
    "EURUSD",
    AssetType.FOREX,
    "XFXV",
    "USD",
    terms=FxTerms("EUR", "USD", FxKind.SPOT, spot_rule),
)
forward = InstrumentRecord(
    "EURUSD3M",
    AssetType.FOREX,
    "XFXV",
    "USD",
    terms=FxTerms("EUR", "USD", FxKind.FORWARD, three_months),
)
```

The run declares the calendars by id in `ExecutionPipelineConfig.calendars`,
beside the listing venue's own: `VenueCalendars({"XFXV": venue, "TARGET":
target, "USNY": new_york})`. It settles both currencies, the base in
`also_settles`, and supplies the rates its book is valued at.

---

## The terms

A pair's record is a `FOREX` record priced in its quote currency. Its
`FxTerms` are outside its identity key, and state:

* `base` and `quote`: distinct ISO 4217 codes;
* `kind`: `SPOT`, `FORWARD` or `NDF`;
* `value_dates`, an `FxValueDateRule`:
  * `spot_lag`: business days from the trade to spot;
  * `counted`: the calendars a counted day must be open in;
  * `settles`: the calendars the value date must be open in;
  * for a forward, either an `outright` date, or a `tenor` with its
    `convention` and `end_of_month` rule;
* `fixing`: for an NDF, its `NdfFixing`.

None has a default, and a malformed deal is refused where it is declared. A
pair may state a lot or a minimum notional in its economics. A settlement rule,
margin terms or borrow terms beside its FX terms are refused: what a dealer asks
for against a forward is the account's agreement, not the pair's.

## Value dates

`alphalab.conventions` counts them, by the `TradingDayCalendar` protocol, so a
`MarketCalendar` is a calendar here:

* **Spot** counts the lag in the `counted` calendars, then rolls forward to the
  first day every `settles` calendar is open.
* **A forward** adds its tenor to spot under its convention (ISDA 2006 section
  4.12's following, modified following or preceding, or `UNADJUSTED`). Under
  the end-of-month rule, a spot on its month's last business day lands on the
  last business day of the month reached.

The common conventions are two choices of lists. A US-dollar pair counts in the
other currency's calendar alone, so a US holiday the day after the trade does
not delay spot. Its value date must be open in both, so the Fourth of July moves
it. A cross counts in both its currencies and settles on a US business day too.
A market whose convention differs states its own lists.

In a run, the trade day is the session of the listing venue's calendar the fill
belongs to, and the legs settle at the value date's first open there.

## What a deal books

`PortfolioEngine.apply_fx_deal` books buying `q` at `p` as `q` of the base
credited and `q x p` of the quote debited, with the commission. Selling
reverses it. Each amount is rounded once, half-even, to its currency's minor
unit.

* Two ledger transactions of type `FX_LEG`, one per currency, each naming the
  deal (`FX_DEAL`) and its value date (`VALUE_DATE`);
* one `FxDealBooked` event;
* no position, and nothing realized.

## Cash: trade-date, settled, available

Both legs move trade-date cash at the deal, as every fill does (FUT-015), and
each is pending until the value date. `PortfolioEngine.cash_position(state,
currency, at)` reports each currency's cash:

* **trade-date**: the cash ledger's balance;
* **unsettled credits**: the currency a deal will receive, not yet arrived;
* **unsettled debits**: what a deal will pay, already out of trade-date cash;
* **posted**: what the account's FX dealers hold as margin (v4.4);
* **settled**: what the bank holds, less what is posted;
* **available**: trade-date less what has not arrived and what is posted.

A deal is paid from available cash, less working orders that pay in the
currency. The one exception: a credit that arrives by the deal's own value date
counts, because a forward maturing that day delivers what the deal pays.

## What a run in several currencies made

What a fill made is in the currency its instrument settles in, and `result.report` never adds
two of them. `result.report_at(rates)` states the attribution, the average win and loss, the
expectancy, the profit factor and the turnover in the account's currency, each currency's sum
converted once at your rates, as `valuation_in` states the book's realized P&L (v4.4). A deal
of a million euros at 1.10 has turned over 1,100,000 dollars. A deliverable deal makes nothing
there, since what it leaves is two balances; an NDF's trade is closed by its fixing and made
what that pays. `RunEngine.report(session.run, rates)` reads a session the same way.

## On a line

A pair declaring an `FxLine` (v4.3, ADR-0077) may leave one of its currencies
owing beyond its cash, by at most the line: the deficit a currency hedge
carries, selling forward what a book holds in securities rather than cash.

```python
from datetime import date
from decimal import Decimal

from alphalab.instrument import FxKind, FxLine, FxTerms, FxValueDateRule

hedge = FxTerms(
    "GBP",
    "USD",
    FxKind.FORWARD,
    FxValueDateRule(2, ("XLON",), ("XLON", "XNYS"), outright=date(2025, 12, 31)),
    line=FxLine("GBP", Decimal("5000000")),  # the most sterling the deals may owe
)
```

A sale paying sterling is owed on the line, not paid from cash: it is refused
only if what the pair's deals already owe in sterling, still pending, and the
sale together exceed the line, naming it. The sterling it owes leaves
trade-date cash at the deal, pending to the value date, but every other payment
in sterling counts it back until then: a purchase, a funded deal, a conversion
and a delivery (the last two since v4.4). So the sterling a book holds still
buys its shares while the forward sells it for later, and a payment that spends
it is booked as the obligation it leaves. At the value date the leg settles from
the cash then, a shortfall owed. A deal paying the pair's other currency is
funded as before: its debit is held back from the cash it is paid with, less
what credits arriving by its date pay. A line is a limit, not a margin: nothing
is required against it, and no interest is charged unless the run declares it.

**Credit both ways** (v4.5, [ADR-0124](ADR/0124-a-dealer-may-give-credit-in-both-currencies.md)).
Who trades a pair both ways owes the base when short and the quote when long.
`other_line` is a second line, in the currency `line` is not in, and each bounds its own:

```python
spot = FxTerms(
    "EUR",
    "USD",
    FxKind.SPOT,
    FxValueDateRule(2, ("TARGET",), ("TARGET", "USNY")),
    line=FxLine("EUR", Decimal("5000000")),
    other_line=FxLine("USD", Decimal("5500000")),
)
```

## Limits

A deal leaves no position, so the account's own position and exposure limits judge it by its
size and see nothing of the deals already open. Two limits do (v4.5,
[ADR-0123](ADR/0123-limits-count-currency-deals.md)):

| To bound | State |
| --- | --- |
| What is open in one pair | `InstrumentLimit(pair, max_quantity=...)`: its open deals, netted, in its base |
| What the account has of a currency, or owes | `CurrencyLimit("EUR", max_net=..., max_share=...)` in `RiskLimits.currencies` |

A currency's net is the account's balance in it, what its holdings in it are worth, and both legs
of every open deal, a non-deliverable one's until it is fixed. `CurrencyLimit(None, ...)` binds each
currency that has no limit of its own. Both are asked of an order in a pair, judge a swap whole, and
never refuse a deal that brings the net nearer nothing. A strategy refused by one reads in
`OrderEvent.breached` what its deal came to and what is allowed, and can ask again for that much.

## On margin

Most forwards are neither paid for at their deal nor owed on a line. The dealer
asks for collateral, asks for more as the deal loses, and closes the book out
when it is not posted. An account may state those terms (v4.4, ADR-0085), one
`FxMarginAgreement` a dealer:

```python
from decimal import Decimal

from alphalab.portfolio import (
    Account,
    FxCloseOut,
    FxMarginAgreement,
    FxMarginRate,
    FxNetting,
)

agreement = FxMarginAgreement(
    dealer="Example Dealer",
    currency="USD",  # collateral is dollars, in cash
    rates=(FxMarginRate("EUR", "USD", initial=Decimal("0.05"), maintenance=Decimal("0.03")),),
    netting=FxNetting.PAIR,  # or VALUE_DATE: each date's deals apart
    threshold=Decimal("10000"),  # what the dealer leaves uncollateralized
    dealer_threshold=None,  # the dealer posts nothing when the deals have gained
    minimum_transfer=Decimal("5000"),
    rounding=Decimal("1000"),  # up when the account posts, down when it is returned
    close_out=FxCloseOut.REDUCE,  # what follows a call the cash cannot pay
)
account = Account("acct", "USD", "a margined book", created_at, agreements=(agreement,))
```

No term has a default. It covers the account's **forwards** in the pairs it
rates, deliverable or not; a spot deal stays funded.

* **What is required** is the initial rate of what the pair's deals net to, plus
  what they have lost, less the threshold, in the collateral currency at the
  rates supplied. The loss is what the account's equity already holds, so an
  account that values its forwards at forward rates (*Forwards, valued*) is
  called at them. An NDF is covered only on such an account.
* **At a deal** the initial requirement is posted. **At the end of every step**
  the dealer calls when what it holds is below the maintenance requirement, for
  enough to restore the initial one, and returns what is beyond the initial one.
  Returns are made first, so what one dealer returns may pay another. A call may
  also take the cash a working order was to pay with. The order is then withdrawn
  and its strategy told (v4.5, ADR-0118).
* **Posting is not spending.** Collateral leaves no balance and no equity. It is
  reserved: it cannot be spent, and buying power is less by it.
* **A covered deal is owed, not paid for.** Its currencies move at its value
  date, and what holds it until then is its margin. An order that would raise
  the requirement beyond the free cash is refused before it exists. One that
  brings the pair's net nearer nothing never is.
* **A call the cash cannot pay** is answered by `close_out`: `NONE` lets it
  stand and calls again; `REDUCE` offsets the least that restores the
  requirement; `ALL` offsets every covered pair. Each offset is an ordinary
  order of the strategies whose deals it reduces, filled at its instrument's
  next event. It is of a size the instrument trades in, and what is over the
  run's largest order goes with the next call.
* **On the record.** Each transfer is a `COLLATERAL` ledger entry and a
  `CollateralMoved` event. Each call is an `FxMarginCall` on the risk log: what
  was required, posted, called and paid, and the orders placed.
  `fx_margin_positions` reads what every agreement requires of a state, and a
  strategy reads the same in `context.risk_view.dealer_margin`.

**Interest.** A dealer pays interest on what it holds, and a bank on what the
account kept. `BalanceBasis.COLLATERAL` is the first and `BalanceBasis.SETTLED`
the second. `TRADE_DATE` counts a covered deal's payment as a debit from the day
it is dealt, so it charges interest on dollars not owed for three months.

`examples/96_value_and_margin_forwards_before_they_settle.py` deals the same two
forwards on two accounts, one with the cash for its calls and one without, and
works each call out by hand.

## Pending cash, along its dates

Every payment in a currency reads the currency's pending legs along their
dates (ADR-0077's settled point 8). A debit is paid at its value date by the
cash settled then, and every credit that has arrived by then is part of that
cash. So the dollars a hedge pays on the day its earlier sales bring more hold
nothing back: a hedge cut back leaves the book what it had to buy with. A
debit due before the credit that would pay it holds back the whole of what it
pays. A credit pays nothing before it arrives. A leg a line owes takes its
date's cash too: what has arrived by then pays it before any later debit, and a
deal paying on or after that date is paid from what it leaves (v4.4). A deal
reads the path from its own value date, a purchase from its own instant, and
buying power reads it in the base currency.

## Forwards, valued

Before it settles, a forward is valued as its two pending amounts converted at
the supplied spot rates, undiscounted: euros at the euro's rate, less the
dollars owed. An NDF, which has no pending amounts, is in the book at nothing
until its fixing.

An account may state instead that its forwards are valued at **forward rates**
(v4.4, ADR-0084). Then a loss an NDF carries is in the equity curve, the
returns, the drawdown and the margin equity on the day it is a loss, not a month
later at the fixing.

```python
from dataclasses import replace
from datetime import date
from decimal import Decimal

from alphalab.backtesting import RunSchedule
from alphalab.portfolio import (
    Account,
    ForwardInterpolation,
    ForwardValuationPolicy,
    FxForwardCurve,
    SettlementDiscounts,
)

account = Account(
    "acct",
    "USD",
    "an NDF book",
    created_at,
    forwards=ForwardValuationPolicy(
        interpolation=ForwardInterpolation.LINEAR,  # between quoted value dates, by days
        discounted=True,  # a value paid later is multiplied by its currency's factor
        deliverable=True,  # deliverable forwards too, not NDFs alone
        max_age_seconds=86_400.0,  # refuse a curve more than a day old
    ),
)
schedule = RunSchedule.of(
    rates=spot_rates,
    forwards=[
        FxForwardCurve.of(
            "USD",
            "INR",
            {date(2025, 8, 7): Decimal("83.81"), date(2025, 9, 8): Decimal("84.02")},
            as_of,
            "a dealer's outrights",
        )
    ],
    discounts=[
        SettlementDiscounts.of("USD", {date(2025, 9, 8): Decimal("0.9923")}, as_of, "a desk")
    ],
)
```

* **Every rate is supplied.** Nothing is read inverted, crossed, extrapolated or
  derived from interest rates. A curve computed from interest rates
  (`covered_forward_rate`) is the researcher's, stated as `derived=True`.
* **An NDF** dealt at `K` is worth what its fixing at the forward `F` would pay,
  computed by the function the fixing uses. So the last mark before a fixing at
  the same rate is exactly what the fixing books. It is unrealized P&L until
  then.
* **A deliverable forward** is worth `notional x F` less the quote it pays, in
  place of its two amounts at spot.
* **Each mark is on the valuation**: `PortfolioValuationSnapshot.forward_marks`
  names the rate, the factor, the instant and the source, and `pending_value` is
  what the marks add to equity.
* **An order whose deal could not be valued is refused** before it exists. A
  curve that goes missing or stale while a deal is held stops the run, as a
  missing spot rate does.

An account that states nothing is valued as it always was, and its results,
identities and stored payloads are unchanged.

## A rollover, as a swap

A swap is a package of two deals, placed whole or refused whole (ADR-0062): the
near leg sells the currency at spot for the maturing forward's value date, and
the far leg buys it at the new one.

```python
from alphalab.common.order_terms import MARKET
from alphalab.strategy.events import Intent, IntentKind, Leg

roll = Intent(
    strategy_id,
    "ROLL",
    Decimal("1000000"),
    terms=MARKET,
    timestamp=at,
    kind=IntentKind.PACKAGE,
    legs=(Leg(spot.asset_id, Decimal("-1")), Leg(forward.asset_id, Decimal("1"))),
)
```

* Each leg is refused as a single FX order would be, with the other legs
  counted, so a fully invested roll's far leg is paid by its near leg's
  proceeds.
* The legs are booked in settlement order, near first, whatever order the
  strategy names them in.
* An FX deal spends no buying power on either side. Its funding is held by the
  per-currency rule above.

The near leg settles on the day the maturing forward does. The currency arrives
and leaves that day, and the dollars the roll gained arrive with it.

## NDFs

A non-deliverable forward moves no currency at its trade but its commission,
which is owed whether or not the account holds any of that currency.
Its `NdfFixing` states the currency its difference is paid in, a fixing lag in
business days before the value date, and the name of its fixing source.

* **The fixing is supplied**, never read from a table that could hold another
  source's rate. `ExecutionPipeline.fix_ndf` takes an `FxRate`, and a
  backtest's schedule takes a `ScheduledFixing`. The rate must be:
  * the pair's own, never inverted;
  * from the source the deal names;
  * true on its fixing date;
  * known by the instant it is booked.

  A schedule may hold every rate a source publishes. One that no open deal fixes on does
  nothing (v4.5), so a strategy may stay out of a month.
* **The amount** is `notional x (fixing - rate)` in the quote. Paid in the
  base, it is that divided by the fixing. It is rounded once, realized, and
  pending to the value date.
* **A deal that reaches its value date unfixed stops the run**, with the
  reason. Nothing settles at an invented rate.

Before its fixing an NDF is in the book at nothing, its gain or loss entering at
the fixing, unless the account values its forwards at supplied forward rates
(*Forwards, valued*, above).

## S-05, end to end

`examples/84_carry_a_book_of_fx_forwards.py` holds a million Australian and a
million New Zealand dollars a month forward through 2025. It rolls each forward
as a swap on the day the pair's spot reaches its value date. Its book is
`examples/_fx_carry_book.py`'s, which states the calendars, the pairs and their
rules, the synthetic prices and the interest rates that set the forwards.

* 46 deals, 92 currency legs, and no position.
* Each value date follows both calendars. For example, the New Zealand
  forward struck on 2 January is valued 7 February, because Waitangi Day moved
  it from the 6th.
* Each currency's cash equals a tally of the fills, commission included.
* What the book earned is the forwards' discount and spot's moves, and the two
  add up to the dollars it gained.

`tests/integration/test_fx_carry_end_to_end.py` holds every one of these.

## Not here

* **Collateral other than cash in one currency**, and a margin rate that rises
  with a forward's tenor (ADR-0085's known limitations).
* **FX options** beyond the `options` engine, and vendor rate feeds.
* **A strategy book in currencies.** The allocation records what each strategy
  dealt in each pair, so a sale in a pair a strategy has not bought is a short of the pair. In an
  account that may not be short it is held to the cash there is of what it sells (v4.5, ADR-0118).
