# Futures and Forwards: Rolls as Identified Transforms, Forwards by Their Terms

`alphalab.futures` has had contract chains, roll rules and continuous series
since v3.4, computed standalone with no identity. Two runs on "the continuous
crude series" could trade two different series, each spliced by a different
rule, and nothing they recorded would show it. v4.3 (ADR-0066 section 5) makes a
continuous series a dataset transform with an identity that a run cites. It
also adds non-FX forwards, booked and delivered by their declared terms
(section 6).

None of this says a futures strategy works. It says which series a run traded
on, when each contract was rolled and why, and what each position booked, so a
futures book can be read and reconciled.

---

## Three rules that hold everywhere

**A continuous series is a transform with an identity.** It states its chain,
its roll rule, its adjustment and, for a rule counted in trading days, the
calendar its days are counted on. Its identity covers all of that and every
roll it produced. A run that trades on it cites it.

**A calendar is stated, never assumed.** It comes from a reference pack, cited
by the pack's identity, or from the researcher under a name they state. A day
the calendar does not state, outside a pack's coverage, is refused rather than
assumed open or shut.

**A forward settles by its terms.** Its delivery price, delivery instant and
settlement style are declared. At delivery it is resolved against its
underlying's settlement value, never at a price the caller computed, and its
value before then is a valuation the researcher states.

---

## Start here

```python
from datetime import UTC, datetime
from decimal import Decimal

from alphalab.data.packs import calendar_from_pack, load_pack
from alphalab.futures import (
    AdjustmentMethod,
    ContinuousFutures,
    ContractChain,
    FutureContract,
    RollPolicy,
    RollTrigger,
    continuous_series,
    futures_symbol,
    value_forward,
)
from alphalab.instrument import ForwardContractTerms
from alphalab.market.bar import Bar, TimeFrame
from alphalab.options.expiration import SettlementStyle

pack = load_pack("examples/data/packs/synthetic_venues_2025.json")  # from the repository root
new_york = calendar_from_pack(pack, "XNYS")


def close(month: int, day: int) -> float:
    return datetime(2025, month, day, 21, tzinfo=UTC).timestamp()


june = FutureContract("ES", close(6, 1), close(6, 20), 50, Decimal("0.25"), "USD")
september = FutureContract("ES", close(9, 1), close(9, 19), 50, Decimal("0.25"), "USD")


def bars(contract: FutureContract, price: Decimal) -> list[Bar]:
    out, at = [], close(6, 2)
    while at <= min(contract.expiry, close(6, 30)):
        out.append(
            Bar(
                futures_symbol(contract),
                at,
                price,
                price,
                price,
                price,
                Decimal(100),
                price,
                1,
                TimeFrame.D1,
            )
        )
        at, price = at + 86400.0, price + Decimal("0.25")
    return out


transform = ContinuousFutures(
    ContractChain("ES", (june, september)),
    RollPolicy(RollTrigger.TRADING_DAYS_BEFORE_EXPIRY, 5),
    AdjustmentMethod.BACK_ADJUSTED,
    new_york,
    f"{pack.pack_id}|{pack.version}|{pack.digest}#XNYS",  # the calendar's stated identity
)
series = continuous_series(
    transform,
    {
        futures_symbol(june): bars(june, Decimal("6000")),
        futures_symbol(september): bars(september, Decimal("6050")),
    },
)
print(datetime.fromtimestamp(series.rolls[0].timestamp, UTC).date())  # 2025-06-12: the 19th is shut
print(series.transform_id)  # the chain, the rule, the adjustment, the calendar and every roll
print(series.citation)  # what a run cites: run_provenance(..., transforms=[series.citation])

gold = ForwardContractTerms("XAU", close(12, 19), Decimal("2000"), SettlementStyle.CASH)
valued = value_forward(
    gold,
    as_of=close(6, 30),
    forward=Decimal("2050.40"),
    forward_source="the December futures settlement",
    discount=Decimal("0.9800"),
    discount_source="a stated 4% for half a year",
)
print(valued.value)  # 0.98 x (2050.40 - 2000), exact, to the long
```

---

## Contracts, chains and roll rules

A `FutureContract` is one listed month: its root, its contract month, its expiry
instant, its multiplier, its tick and its currency, which is named, never
assumed. The multiplier need not be whole: a micro bitcoin future is
`Decimal("0.1")` of a coin. A `ContractChain` is the listed months in order, and
refuses two contracts under one symbol: a weekly that shares its month with
another contract says which it is, as `series` (v4.5). A `RollPolicy` says
when the front contract changes, by a `RollTrigger`:

- a stated number of calendar days before expiry, which reads no calendar;
- a stated number of trading days before expiry, counted on the calendar given;
- the first day the next contract trades more volume than the front one,
  which reads the contracts' bars and requires them;
- the first publication of open interest showing the next contract holding
  more than the front one for the same session (v4.4), which reads each
  contract's `OpenInterest` figures and requires them. An exchange publishes a
  session's open interest the next morning, so each figure carries the instant
  it was published; the roll is at that instant, never at the session it
  describes, and a revised figure supersedes its session from its own
  publication. `roll_schedule` and `continuous_series` take them as
  `open_interest=`.

`roll_schedule` is when each handover happened and why, as `RollEvent`s.
`active_contract_at` is which contract was front at an instant. A trading-day
count reads the expiry's date in UTC, which is each market's own date for every
venue the pack states. A roll that must be timed in a venue's local day resolves
the date itself.

## The continuous series as a transform

`ContinuousFutures` states a series: the chain, the policy, an
`AdjustmentMethod` (none, difference or ratio), and the calendar with its stated
identity, given exactly when the rule counts trading days. `continuous_series`
splices it from each contract's bars, keyed by `futures_symbol`, into a
`ContinuousSeries`:

- `bars`: the spliced series, oldest first;
- `rolls`: every roll, in order;
- `transform_id`: SHA-256 over its canonical key (`CONTINUOUS_SCHEME`), which
  covers the chain's contracts, the rule, the adjustment, the calendar's
  identity and every roll at its instant.

The rolls are what the calendar decided. So a holiday that moves a roll moves the
identity, even for two calendars stated by one name: their identities differ by
their roll lines alone. A rule counting back past a pack's coverage reads a day
the pack never stated, and is refused, naming the calendar.

A back-adjusted series' level at a day depends on later rolls, since each roll
shifts every earlier bar. Its moves between two days do not: a later roll
shifts both ends by one gap. A signal read from moves reads nothing after its
day.

## Calendars from packs, and a run's citation

`calendar_from_pack` reads a calendar's sessions, holidays and coverage from a
reference pack (ADR-0059), and `pack.citation` is what a run cites beside its
record. A run that trades on a series cites it by `series.citation`, a
`TransformCitation`. `run_provenance` takes both, as `packs=` and
`transforms=`, and its key records each. A record citing none is the record it
always was, so no stored record or provenance identity moves.

## Futures on the run's path

A future's record declares its economics, `futures_variation` with its
multiplier, its last trading instant, and its `FutureTerms`. Its gains and
losses settle in cash at every mark, in its own currency, and a margin
requirement per contract is declared with `MarginTerms`. At expiry a
`ContractSettlement` closes every position at the published final price. A
physically settled future then moves its deliverable against that price.

## What a contract is worth

`InstrumentEconomics` states what one unit is worth: `price x multiplier`, for
most. What a fill costs, what a position gains, its margin, its funding, its
exposure and what it takes of a budget are all read from it, and until v4.5 the
costs were not (ADR-0102).

Some listed contracts are worth no multiple of their price. Their economics
state a `ContractValue` as `value`:

| `ContractValue` | Is | For example |
| --- | --- | --- |
| `YieldQuotedBond` | A bond of a stated face, coupon and term, quoted as 100 less its yield | ASX's 3, 5, 10 and 20-year Treasury bond futures |
| `YieldQuotedBill` | A bill of a stated face and term, quoted the same way | ASX's 90-day bank bill futures |
| `InverseValue` | A sum of money settled in the coin it prices | An inverse perpetual or future on bitcoin |

```python
from decimal import Decimal

from alphalab.conventions import DecimalRounding, Ties, YieldQuotedBond
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel

ten_year = YieldQuotedBond(
    face=Decimal(100_000),
    coupon=Decimal(6),
    half_years=20,
    step=DecimalRounding(8, Ties.UP),
    result=DecimalRounding(2, Ties.UP),
)
economics = InstrumentEconomics(Decimal(1), SettlementModel.FUTURES_VARIATION, value=ten_year)
print(economics.worth(Decimal("95.500")))  # 111972.78
print(economics.worth(Decimal("95.350")))  # 110698.74
```

The exchange publishes the formula, the rounding of each step and tables to check
them against; `tests/unit/conventions/test_contract_value.py` does. Nothing here has
a default, since a term left out would be a market's convention nobody stated.

- **`worth(price)`** is what one unit is worth, and a holder gains its change.
  **`size(price)`** is how large it is, and margin, costs and limits are fractions
  of that. For an inverse contract they differ: it is worth `-sum / price` coins,
  which rises with the price, and its size is `sum / price`.
- **Only a contract whose gains settle as cash** states one: a future or a
  perpetual. What is paid for at the trade is worth what was paid.
- **Its position has no average price.** It is settled at every mark and every
  fill, and `average_cost` is the price it was last settled at.
- **An option on one** is struck and exercised in its price.
- **A class of your own** with `worth` and `size` trades through every driver. A run that
  holds it is saved by its type and what it says of itself. Whoever restores the run supplies the
  object again, and is held to both (v4.5, ADR-0129). A margin model of your own is saved in the same way.

`tests/integration/test_what_a_contract_is_worth.py` holds ten ten-year contracts from
95.500 to 95.350 to the variation margin ASX publishes, 12,740.40, through every
driver, and an inverse perpetual to arithmetic in its coin.

## Non-FX forwards

`ForwardContractTerms`, on an `AssetType.FORWARD` record, state:

- the underlying;
- the delivery instant, `delivers_at`;
- the delivery price;
- cash or physical settlement, and for physical, the underlying as the
  `Deliverable` in stated units per contract.

The name stays apart from `alphalab.portfolio.ForwardTerms`, covered interest
parity's inputs.

A forward's price is its value per unit, as a swap's is. Struck at the market it
trades at nothing, and its value falls below zero whenever the underlying is
below the delivery price. Its economics settle as `cash_equity` or, when
collateralized, `futures_variation`, and must admit a negative price.

**Delivery.** A `ForwardDelivery` carries the underlying's settlement value S,
scheduled by `ScheduledDelivery` (`RunSchedule.of(deliveries=...)`) as a
settlement entry. Every position closes at `S - K`. A physical forward then
moves its deliverable at S, so the long pays K net and the short receives it.
The forward's gain is its own, and the deliverable enters at its market value,
as a physically settled future's does. Whether the long can pay is judged after
its forward has closed, its proceeds counted.

Refused: a `ContractSettlement` for a forward declaring its terms; a delivery
before its instant, or of a contract declaring none; a held forward left
undelivered at the run's end; a split or exchange of what a held forward
delivers.

**Before delivery.** `value_forward` states one unit's value to the long,
`DF x (F - K)`, from a forward price and a discount factor each stated with its
source, as a `ForwardValuation`. It is exact Decimal, and its identity is the
problem (`FORWARD_VALUATION_SCHEME`). A run marks a forward at the prices it is
given, as it marks anything.

## S-03, end to end

`examples/86_trade_a_global_futures_trend_and_carry.py` trades an index future
in New York, London and Tokyo through a synthetic 2025:

- each market's calendar is the synthetic venues pack's;
- each market's continuous series is a transform on that calendar, and the
  pack's holidays move the US June and the Tokyo March and September rolls;
- positions are long or short by a forty-day trend's sign plus the front
  month's roll yield's, read at the previous close;
- the book holds only front contracts, moving them at the series' rolls.

Variation margin is booked in dollars, sterling and yen, and the run's
provenance cites the pack and the three series.
`tests/integration/test_futures_trend_end_to_end.py` reconciles each
currency's cash to its variation margin by hand, to the unit.

---

## Not here

- A spread or a strip listed as an instrument of its own. Its months are traded together as a package,
  all or none, and since v4.5 at a net price (ADR-0062, ADR-0110); `CalendarSpread` is its analytics.
- A roll rule beyond the four triggers.
- A forward's netting, novation or collateral agreement, beyond the
  `futures_variation` settlement a collateralized forward declares.
- FX forwards: those are `FxTerms` deals (ADR-0067, `docs/FX.md`).
