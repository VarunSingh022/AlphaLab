# ADR-0105: What a Venue Lets an Order Do Is Stated

## Status

**Accepted** (2026-12-30), under the owner's brief for v4.5.0. It extends
what v4.2.0 let an instrument's venue state (ledger ACC-005, FUT-015, FUT-020). It settles findings V45-F04, V45-F05, V45-F11, V45-F26 and V45-F27.

It is extended by ADR-0130, by which a venue states the largest order it takes. As amended on 2027-01-02, it settles V45-F87.

---

# Context

An instrument stated its price grid, its lots, its settlement, its bands and its halts, and the
order gate held a run to them. Five rules that decide what can be traded, on markets a researcher
backtests every day, could not be stated at all. The run then did what the market forbids:

- **An odd remainder.** A bonus issue of three for ten leaves 130 shares of a lot of 100. The
  Shanghai exchange has a balance of less than a lot sold in one order (Trading Rules, 2026
  revision, 3.3.8). The engine refused any size that was no multiple of the lot, so the 30 were
  held for ever.
- **Shares bought today.** On the same exchange they are not sold before the next trading day
  (3.1.4, 3.1.5). A strategy that bought in the morning and sold in the afternoon was filled.
- **A locked limit.** At a limit up there are buyers and no sellers. A purchase was filled there:
  every backtest of a momentum strategy bought what nobody could buy.
- **A short sale's price.** Under Regulation SHO's Rule 201 (17 CFR 242.201), from a 10% fall
  until the end of the next day, a short sale is not executed at or below the national best bid.
  In Hong Kong one is never made below the best current ask. A market order to short was filled.
- **One instrument's own limits.** An exchange states a largest order and a position limit by the
  contract. `RiskLimits` had one of each for everything an account trades.

---

# Decision

Each is stated by whoever states the rule, dated where the rule is, and written only where it is
stated. An instrument that states none trades as it did.

## 1. A lot may close its remainder

`LotSpecification(lot_size, minimum_quantity, closes_remainder=True)` is a venue that takes the
odd part of a holding. A sale of `q` out of a holding of `h` is admitted when what it leaves is a
whole number of lots, or when it is one itself: 130 may be sold whole, by the 100, or by the 30,
and not by the 20. A purchase is in lots as before. A target sells the most the venue takes
toward it, and never past it. A forced sale sells the least the venue takes that is enough.

## 2. What was bought may be sold from a day the instrument names

`InstrumentRecord.resale` is a `SettlementRule`: a count of trading or calendar days, read from
the calendar declared for the instrument's venue, which a run that states the rule must declare.
What was bought too recently is held back from every sale, whichever strategy bought it, and
what was held before stays saleable. A target sells what it may; an order for more is refused,
saying when the first of it may be sold. `context.portfolio.sellable(asset_id)`
answers a strategy that asks first. The run's ledger says when each unit was bought, so nothing
new is saved, and a bounded ledger keeps what is still held back.

What an exchange owes and has not delivered is held back in the same way (V45-F87). It was counted as
saleable: a target that sold the holding asked for all of it, and the order was refused whole. It sells what
has been delivered.

## 3. A band may lock

`PriceBand.locks` and `ReferenceBand.locks` say that a side finds nobody at its limit. A purchase
at the limit up, and a sale at the limit down, wait while the market shows no better price. A bar
the order was in the market for, and which traded inside the limit, had someone there: it fills,
at the limit at worst. An order placed as a bar closed meets its close alone. A displayed price
has someone at it. A queue model answers for the orders in its queue. A market order waits as it
does through a halt, a stop that was reached waits as the market order it became, and one that
must trade at once goes. A forced sale waits too, and a margin call reduces what can trade first.

## 4. A short sale's price is tested

`ShortSaleTest(asset_id, start, end, price)` is a control, declared before the run or delivered
during it, as the listing market announces one. `ShortSalePrice.ABOVE_BID` is the American rule
and `AT_ASK` the one in Hong Kong. While it is in force an order that would leave the account
short, or shorter, is refused unless it is a limit the rule admits against what the instrument
last displayed. One already working takes nothing: it waits to be reached, or for the rule to
lapse. An order placed as the rule asks rests, and may be reached after the market has moved, as
an order displayed at a permitted price may be. A sale of what the account holds is no short sale.
Where an instrument displays neither a quote nor a book, its last price stands for both sides.

`context.universe.short_sale_price(asset_id)` says what is in force now.

## 5. An instrument has limits of its own

`RiskLimits.instruments` holds an `InstrumentLimit` for each: its largest order and its largest
position, each in units, in the base currency, or both. They are asked beside the account's, so
the tighter refuses. The position's are reduce-only, as the account's are, so a limit of zero is
a name that may only be sold down. A run whose registry holds no such instrument is refused: a
limit on a mistyped name would bind nothing. A forced sale is divided into orders of the size the
instrument takes.

---

# Alternatives considered

- **Infer a lock from a bar whose four prices are equal.** A quiet minute has them too. The band
  says where the limit is, and only its venue says that it locks.
- **Work out the American trigger from the price.** The listing market determines it, from its own
  closing price, and publishes it. A run that computed it would disagree with the tape. It is a
  dated fact, like a halt.
- **A lot of one for an instrument with odd remainders.** It would let a purchase be odd too.

---

# Compatibility

- **Additive.** Every new field is last, and off. An instrument registry that states one of them is
  written at version 6, and a run told of one, or limited by the instrument, at the pipeline's
  version 11. Anything else is written as it was, to the byte.
- **Corrected beside it.** An order that must trade at once, reached at a price beyond its band,
  was left working. It goes.

---

# Known limitations

1. **What holds a unit back is when it was bought, first in first out.** A venue that lets a holder
   choose which units it sells is not one of these.
2. **A lock is the whole of a side.** What little trades at a locked limit is a queue model's to
   give.
3. **Who is exempt from a short-sale test is not stated.** A market maker's own sales are not told
   from another's.
4. **An instrument's limit is on one account.** Contracts an exchange counts together are a
   classification limit's to state, by value and not by number. Accounts it counts together are
   not seen.

# Consequences

- A strategy for a market with limits, turnaround rules or a short-sale test is backtested under
  them.
