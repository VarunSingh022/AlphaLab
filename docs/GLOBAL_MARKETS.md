# Global Markets: Conventions, Reference Packs and the Book's Lots

A strategy that trades more than one market needs the conventions each market
keeps. It needs to know how a year is counted, which days are business days,
when a deal settles, which venues open when, and who was in a universe on a
date. It also needs to know which acquisitions a sale relieves. Until v4.3
AlphaLab knew three day counts and no venue it was not told about, shipped no
reference data, and relieved a sale only at its average cost. This guide covers
what v4.3 adds for each (workstream WS-13, ADR-0059):

- the world's day counts;
- business-day conventions and value dates;
- the reference-pack format, and venues and universes read from it;
- the citation a run gives for the packs it read;
- lot relief by a stated method;
- funds and ETFs as booking classes.

None of this says a strategy works. It says which day is which and what each
sale relieved, so a book across markets can be read and reconciled.

---

## Three rules that hold everywhere

**Stated, never defaulted.** A day count, a business-day convention, a
calendar, a value-date rule and a lot-relief method are each the
researcher's. None has a default (AC-12).

**Data with its evidence, never shipped.** The engine ships no market or
reference data (BDY-013). A pack is a body of reference data together with its
evidence: its source and licence, the range it covers, and when it was taken.
Its entries are held to the digest it states.

**Missing is refused, never assumed.** A missing holiday would be an extra
session, and a missing constituent a survivor. So a calendar, a universe or a
settlement cycle a pack does not state is refused, and so is a question about
a day outside its range, inside a run as well as outside one.

---

## Start here

Run from the repository's root, this reads the synthetic pack the examples
use. It builds two venues from it, then values a sterling deal on them.

```python
from datetime import date
from pathlib import Path

from alphalab.conventions import (
    BusinessDayConvention,
    DayCount,
    Tenor,
    ValueDateRule,
    forward_value_date,
    spot_value_date,
    year_fraction,
)
from alphalab.data import DataValidationError
from alphalab.data.packs import calendar_from_pack, load_pack
from alphalab.instrument.reference import settlement_from_pack

pack = load_pack(Path("examples/data/packs/synthetic_venues_2025.json"))
print(pack.citation)  # its id, version and digest: what a run that read it cites

london = calendar_from_pack(pack, "XLON")
new_york = calendar_from_pack(pack, "XNYS")
assert not london.is_trading_day(date(2025, 12, 25))  # the pack closes it
print(settlement_from_pack(pack, "XLON"))  # two trading days, as the pack states

# Sterling against the dollar: two days counted in London, valued where both open.
rule = ValueDateRule(2, (london,), (london, new_york))
print(spot_value_date(date(2025, 12, 23), rule))  # 2025-12-29: past the Christmas closures
month, following = Tenor.parse("1M"), BusinessDayConvention.MODIFIED_FOLLOWING
# Struck 21 November: spot is the 25th, a month on is Christmas Day, so the 29th.
print(forward_value_date(date(2025, 11, 21), rule, month, following, end_of_month=True))
try:  # a month from the 29 December spot is past the pack's range: refused
    forward_value_date(date(2025, 12, 23), rule, month, following, end_of_month=True)
except DataValidationError as refused:
    print(refused)
print(year_fraction(date(2025, 1, 15), date(2025, 7, 15), DayCount.ACT_360))
```

---

## Day counts

`DayCount` names each basis by its published definition (N21). Its members
are:

- `ACT_365_FIXED` and `ACT_360`;
- `THIRTY_360_US`, `THIRTY_E_360` and `THIRTY_E_360_ISDA`;
- `ACT_ACT_ISDA` and `ACT_ACT_ICMA`;
- `ACT_365_LEAP` and `NO_LEAP_365`;
- `BUSINESS_252`.

A basis that needs more than two dates states it in `DayCountTerms`. That is
the termination date for 30E/360 (ISDA), the coupon period and frequency for
ACT/ACT (ICMA) and ACT/365L, and the calendar for BUS/252.
`required_terms(basis)` names the fields a basis needs, and the only ones it
takes. A missing term is refused, never guessed. `year_fraction(start, end,
basis, terms=...)` is a basis's fraction of a year: ACT/ACT and ACT/365L are
computed as exact rationals and rounded once. GR-2's published worked examples
are reproduced in `tests/unit/conventions/test_global_day_counts.py`.

---

## Business days, tenors and value dates

A business day is a day every stated calendar is open. Each rule below is
stated, never assumed:

- `adjust(day, convention, calendars)` moves a day to a business day by
  `BusinessDayConvention`: `FOLLOWING`, `MODIFIED_FOLLOWING`, `PRECEDING` or
  `UNADJUSTED`.
- `add_business_days` and `subtract_business_days` count business days.
- `add_tenor(start, tenor, convention, calendars, end_of_month=...)` adds days,
  weeks, months or years. Under the end-of-month rule, a start on its month's
  last business day lands on the last business day of the month the tenor
  reaches.
- `ValueDateRule(spot_lag, counted, settles)` is when a deal settles:
  - its spot lag;
  - the calendars a counted day must be open in;
  - those the value date must be open in.

  `spot_value_date` counts the lag and rolls forward to a day every settling
  calendar is open. `forward_value_date` adds a tenor from spot.

An FX pair declares its rule by calendar id on its record (`FxValueDateRule`),
and the run finds each calendar among those it declares. `docs/FX.md` covers
the deals that settle by it.

---

## Reference packs: the format

A `ReferencePack` is JSON, written and read by `pack_to_primitives`,
`pack_from_primitives` and `load_pack`. Nothing in it executes: its entries
are records, and its digest is checked before any of them is read.

| Field | What it states |
| --- | --- |
| `pack_id`, `version` | Which pack, and which edition of it |
| `source` | `publisher` and `document`: who published the data, and where it was taken from |
| `licence` | The terms it may be used on |
| `as_of` | When it was taken: as far as its knowledge reaches |
| `valid_from`, `valid_to` | The range `[valid_from, valid_to)` it claims to cover, as instants |
| `digest` | SHA-256 of its entries' canonical text under `alphalab.reference_pack.v1` |
| `entries` | Its records, each tagged with its `type` |

Each entry carries `effective_at`, when it takes effect, and `announced_at`,
when it was known. Each is an instant.

| `type` | Its other fields | Read by |
| --- | --- | --- |
| `MembershipChange` | `universe`, `asset_id`, `kind` (`ADDITION`, `REMOVAL` or `DELISTING`) | `instrument.membership.universe_from_pack` |
| `VenueSession` | `calendar_id`, `timezone`, `weekday` (`"0"` Monday to `"6"` Sunday), `opens`, `closes` (ISO times) | `data.packs.calendar_from_pack` |
| `Holiday` | `calendar_id`, `date` (an ISO date), `name` | `data.packs.calendar_from_pack` |
| `SettlementCycle` | `venue`, `basis` (a `SettlementBasis`), `days` | `instrument.reference.settlement_from_pack` |

**The digest.** The entries are sorted by type, then by each type's own key
fields, so two packs holding the same entries state one digest whatever order
they list them in. They are written as canonical JSON: sorted keys, no
whitespace, and no non-finite numbers. `reference_pack_digest(entries)`
computes it.

**What a pack refuses**, before anything reads it:

- entries that do not match the digest it states;
- an entry of a type it does not know, or of the wrong shape;
- an entry that takes effect outside the range it claims;
- one announced after the pack was taken.

**What it is.** A pack is evidence, not truth. A digest that matches says the
entries are the ones stated, never that they are right.
`examples/data/packs/synthetic_venues_2025.json` is synthetic, and says so in
its publisher, document and licence. Check every date against the venue's own
publication before relying on it.

---

## Venues from a pack

`calendar_from_pack(pack, calendar_id)` is a `MarketCalendar`. It holds the
venue's weekly sessions in one zone, with a lunch break as two windows, and
its holidays. Its coverage is the pack's range, and a day outside it is
refused. It refuses:

- a venue the pack does not state;
- sessions stated in two zones;
- a weekly schedule that is not stated from the start of the range, or changes
  inside a local day;
- a holiday outside the range.

A schedule that takes effect within the range is the week from that date (v4.5).

`settlement_from_pack(pack, venue)` is the `SettlementRule` a record declares:
the one cycle the pack states for the venue, in force across its whole range.
One that changes is read by `settlement_terms_from_pack(pack, venue)`, as the
first rule and a revision for each change.

GR-1, `tests/integration/test_venues_from_packs.py`:

- New York, London and Tokyo from one pack, in three zones, Tokyo with its
  lunch break;
- purchases settling T+1 over Labor Day, and T+2 over London's summer bank
  holiday and Tokyo's Respect for the Aged Day, each at its venue's next open;
- a closure announced the day before the pack was taken held by it;
- a venue, a day and a run outside the pack, and a tampered pack, refused.

---

## Terms that change

A market changes its rules, and a backtest of any length crosses a change. A
record states what its terms became and when
([ADR-0107](ADR/0107-an-instruments-terms-change-on-the-day-they-changed.md)):

```python
def business_days(n):
    return SettlementRule(SettlementBasis.TRADING_DAYS, n)


spy = InstrumentRecord(
    "SPY",
    AssetType.ETF,
    "ARCX",
    "USD",
    settlement=business_days(2),
    revisions=(TermsRevision(may_28_2024, settlement=business_days(1)),),
)
```

A `TermsRevision` may state the tick, the lot, the least order, the settlement,
the margin, the resale and an earlier end, as a protection has in the week of a default; what it
does not name is as it was. A run takes each
up at the first thing it does at or after its instant. A trade keeps the cycle
of the day it was made, a margin raised overnight is called for at the next
price, and `context.universe.instrument(asset_id)` shows a strategy the terms in
effect and none still to come. `record.as_of(instant)` answers outside a run.

A calendar's week changes by `MarketCalendar(..., later_weeks={date: week})`:
Tel Aviv's moved from Sunday to Thursday to Monday to Friday on 5 January 2026.

What a unit is worth does not change: a contract with another multiplier is
another contract.

---

## Dividends, earned and then paid

```python
ScheduledDistribution(
    asset_id,
    Decimal("0.80"),
    "USD",
    at=ex_date_open,
    paid_at=payment_date,
    withholding=Decimal("0.15"),
)
```

Whoever holds at `at` has earned it, and may sell the share. From then it is
part of what the account is worth, and it can be spent once `paid_at` comes. Tax
is kept from what a long is paid; a short owes its lender the whole
([ADR-0108](ADR/0108-a-distribution-is-earned-and-then-paid.md)). Without
`paid_at` it is paid at once. AlphaLab ships no rate of any treaty.

---

## Universes as of a date

`universe_from_pack(pack, name)` is a `HistoricalUniverse` from the pack's
membership changes. It covers the pack's range and knows what was announced by
its `as_of`. `members(at, as_of=...)` answers who was in it at an instant, as
known at another, so a run reads only what it could have known. A strategy
reads it through its context, `context.universe.members(universe, at)`.

`research.bias.membership_review(fills, universe)` reviews a run's fills
against the membership as it was known when each filled. A fill in an asset
that was not a member is reported. If that asset's next addition was announced
only after the fill, the review names it: the mark of a survivorship-biased
list, which knew the asset would join. GR-5,
`tests/integration/test_survivorship_is_caught.py`, holds that exactly.

---

## A run cites what it read

A run's provenance names the packs its inputs were read from, each by
`pack.citation`: its id, version and digest. It is written and hashed only when
the run cites any (`run_provenance(..., packs=[...])`, ADR-0053 section 8).
S-03's futures book cites the venues pack, and the three continuous series
derived on its calendars (`docs/FUTURES.md`).

---

## Lot relief

The book relieves a sale at the proportional slice of its basis: average
cost, as it always has. `relieve_lots(state, asset_id, method)` reads the
book's own record and matches every disposal by a stated `LotRelief`:

| Method | A disposal relieves |
| --- | --- |
| `AVERAGE_COST` | The proportional slice of the basis: what the book relieves |
| `FIFO` | The earliest acquisitions first |
| `LIFO` | The latest acquisitions first |
| `HIGHEST_COST` | The dearest units first, by a standing rule |
| `LOWEST_COST` | The cheapest units first, by a standing rule |
| `SECTION_104` | The United Kingdom's: the same day, then the next 30 days, then the pool |

Its `LotReport` states each match: its acquisitions, its proceeds and its
cost. It states the gains realized and the lots still open. Realized less
open cost is the same under every method.

- `SECTION_104` reads its rules by day, so `day_of` states the trade day an
  instant falls on.
- `economics` states a unit's multiplier.
- A short, a holding exchange or a split is refused where the method cannot
  identify it, never approximated.

`tests/unit/portfolio/test_lot_relief.py` relieves one record of six fills by
every method, by hand. The method is a report: the book of record, and every
run's identity, are what they were.

---

## Funds and ETFs

`AssetType.ETF` and `AssetType.FUND` are booking classes (ADR-0076):

- **An ETF is a share.** It trades on its listing venue at its prices,
  intraday, by every rule a share trades by.
- **A fund deals at its NAV, by forward pricing.**
  - Its listing venue's calendar states its dealing day, and the day's last
    close is the cutoff.
  - An order placed before the cutoff deals at that evening's NAV, in full.
    One placed after it deals at the next day's.
  - A fund takes only a market order, good till cancelled.
  - It is never sold short.

`tests/integration/test_funds_and_etfs.py` holds both by hand.

---

## Commodities held outright

`AssetType.COMMODITY` is gas in a cavern, metal in a vault or grain in a silo (v4.5,
[ADR-0128](ADR/0128-what-answers-for-margin-is-stated.md)). It is paid for in full and trades as a share does. A future
delivers it, by its `FutureTerms`. What it costs to keep is a `ScheduledCashFlow` or a rate per unit on the
schedule. A lender that has no claim on it is stated by `MarginTerms` with a haircut of one: it then lends nothing,
and may ask nothing.

---

## Not here

- **Real reference data.** Packs are distributed apart from the engine, and
  the example pack is synthetic.
- **Tax beyond lot relief.** Lot relief states which acquisitions a sale
  relieves. It computes no tax.
- **Who may create or redeem an ETF.** A record that states `ConversionTerms` both ways makes units of
  their basket and breaks them into it, for a fee and with a delay (v4.5, ADR-0111). That a strategy is an
  authorized participant is for you to know.
