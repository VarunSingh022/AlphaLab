# Execution Realism: What a Simulated Fill Assumes, and How to State It

A backtest's figures are measured under an execution model: when an order
fills, how much of it, at what price, after what delay, at which venue. Every
default AlphaLab ships is the generous choice, kept so that a run means what it
meant in the release that wrote it. v4.3 (ADR-0060, ADR-0061, ADR-0062) adds the
cautious alternative to each, opt-in, and one call that states them all.

None of this says a strategy works. It says what a run assumed, so a figure can
be read with its assumptions beside it. Start from the conservative choice in
one call, below, and relax a role only where you know what your market and
your orders do.

---

## Three rules that hold everywhere

**Every assumption is stated.** `alphalab.runtime.execution_assumptions` reads
a run's configuration and reports how it modelled execution: the fill timing,
the fill policy, the costs, the latency, the queue model, the venues. Its
`optimistic` names each generous assumption in force in a sentence; its
`settings()` are what a strategy fingerprint carries, so evidence measured under
one model is never mistaken for evidence measured under another.

**Nothing declared means nothing changed.** Every option below is opt-in. A run
that declares none keeps its record, its snapshot bytes, its `result_id` and its
`configuration_id`. A run that declares one writes the pipeline snapshot's
version 9; one that declares none writes version 8, byte for byte.

**Nothing is invented.** No option fills a role with a number nobody chose. A
cost model that charges nothing is a stated choice (`FREE`), a venue is used only
when declared, and an order no declared venue can route is refused.

---

## Start here: the conservative choice in one call

```python
from alphalab.runtime import conservative_execution

pipeline, fill_policy = conservative_execution(
    pipeline,  # your configuration; everything else kept
    costs=venue_costs,  # an ExecutionCostModel that charges something
    participation_rate=Decimal("0.10"),  # no more than a tenth of what an event shows
    shared=True,  # for all your orders together, not a tenth for each (v4.5)
    latency=ConstantLatency(0.25),  # the latency you measured, not one invented
)
config = replace(config, pipeline=pipeline, fill_policy=fill_policy)
```

It states the cautious choice in each role the sections below describe:
`NEXT_OPEN` for when an order fills, a `SharedLiquidityCap` for how much (a
`StrictLiquidityCappedFill`, each order's, without `shared`), and
`POST_LATENCY_EVENT` for what latency costs, with your costs and latency as
the simulator's. The first three arguments are required, and a cost model that
charges nothing is refused: a builder that invented costs would put a number
nobody chose into a run. It changes no default, and `execution_assumptions`
names no optimism for its output. A queue model, an execution plan, packages
and venues are your strategy's own choices, each declared as its section says.

---

## The defaults, and what they assume

| Role | Default | What it assumes | `optimistic` names it |
| --- | --- | --- | --- |
| When an order fills | `FillTiming.SAME_EVENT` | at the price of the event that decided it | yes |
| What it costs | the frictionless simulator | no spread, slippage, impact, fees or tax | yes |
| How much fills | `ImmediateFill` | unlimited liquidity | yes |
| A resting limit | no queue model | first in line at its price | in `passive_fills` |
| Latency | `LatencyPricing.STAMP` | latency moves the timestamp, not the price | no |
| Where it trades | one simulator | every venue costs the same | no |

The default stays `SAME_EVENT` (D-21): moving it would move every run that relies on it.
What a run was given is in its `execution_assumptions`, and `conservative_execution` states the
cautious choice in every row.

---

## When an order fills

`ExecutionPipelineConfig.fill_timing`:

| Timing | A market order decided at a bar's close fills at | Its stamp |
| --- | --- | --- |
| `SAME_EVENT` | that close | the deciding event |
| `NEXT_EVENT` | the next bar's close | the next event |
| `NEXT_OPEN` | the next bar's **open**, a gap included | the event that delivered the bar |

Under both held timings a limit or stop order meets the next bar from its open,
as it always has; a quote, trade or tick has no open, so its turn is
`NEXT_EVENT`'s. **A limit order takes or rests as it found the market.** One the
market was already within when it was sent is no patient order: it takes at the first
price it meets, a bar's open included, and pays the spread, slippage and commission a
market order would, never past its limit. An immediate-or-cancel or fill-or-kill
order never waits, so it takes there or goes. One priced to wait fills at its limit, or at
a bar's better open, as the side that waited. (Before v4.4 an order held to a later event
was always the second: V44-F58.) With a trading calendar declared for the listing venue,
`NEXT_OPEN`'s intraday opening rule gives no order a turn at a pre- or
post-market bar -- though what is due still expires -- so an order decided after a
session's last bar fills at the next session's first open.

**Of two alternatives a bar reaches, the worse is taken to have come first** (v4.4,
ADR-0099). A bar that went through a target and a stop does not say in which order. Orders
that are `one_of` the same thing have their turns so: one the bar opened at or beyond, then
the one that leaves the strategy worse off at the close, the stop, and one for the closing
auction last. Two orders that name nothing are two orders, and both fill.

**No order is filled from the part of a bar before it was placed**, under any
timing. A bar arrives when it closes, and shows its open, high and low only to
an order that was in the market as it opened. One placed later -- at a quote, by a
timer, at a finer bar, at another instrument's event -- meets that bar's close
alone: a market order fills there, a limit order when the close is at or through
its limit, a stop when the close has reached it. Three things follow.

- **Several instruments, one close.** A strategy that decides at one share's
  close and trades another is given the other's *next* open under `NEXT_OPEN`,
  though its bar of the same close arrives afterwards. Under `NEXT_EVENT` that
  bar is the next event, so the order fills at a close of the very instant it was
  decided at. Where that is too generous, choose `NEXT_OPEN`.
- **A daily bar opens with its session.** Declare the venue's calendar
  (`ExecutionPipelineConfig.calendars`) and an order decided before the bell -- by
  a timer at 8:00, or in London for New York -- meets the day from its open.
  Without one nothing says when the day opened, and an order decided inside a
  daily bar's twenty-four hours meets its close.
- **A halt inside a bar.** An auction reopening is read from the open of the
  first bar after the halt. When that bar opened before the halt did, its open is
  no reopening print, and its orders trade there as at any other bar.

(Before v4.4 an order working when a bar arrived was given all of it: V44-F27. A
run of one interval of bars that decides at an instrument's bar and trades that
instrument is unchanged.)

**What a fill is worth that evening** is for the run to state (v4.5,
[ADR-0127](ADR/0127-an-account-is-judged-when-its-instant-is-whole.md)). By default a position is marked at what its
last fill paid until the run's next record. A share bought at a day's open and held over its close is
still worth the open in that day's `portfolio_snapshots`, and the day's move is in the next one's. What the run
made in all is the same. What a day made, and a drawdown, are not. State
`ExecutionPipelineConfig(judged_at=JudgedAt.WHOLE_INSTANT)` and the account is marked at the market once
each instant is whole. It is not the default because the record of every released run on bars would
change. `result.execution_assumptions.valuation` says which a result was measured by.

An order placed on another instrument's event -- a pair's second leg, a hedge --
meets its own instrument's market whatever the timing. Under `SAME_EVENT` that is
what the instrument last showed: the quote, print or bar its mark came from, with
the spread, the size and the price a stop is reached by all read there. (Before
v4.4 those three were read from the deciding event, the other instrument's:
V44-F24.)

## How much fills, and what is left

`RunConfig.fill_policy` decides each fill from what the event showed:

- `ImmediateFill` -- everything asked for;
- `LiquidityCappedFill(participation_rate)` -- at most that share of the size
  the event showed for each order, the whole order when the event shows no size;
- `StrictLiquidityCappedFill(participation_rate)` -- the same cap, refusing an
  event that shows no size rather than filling in full;
- `SharedLiquidityCap(participation_rate, sizes_required=True)` -- at most that
  share for *all the run's orders together* (v4.5, V45-F10). Under a cap of a
  tenth, a remainder still working and a new order that meet one bar take a fifth
  of it by either policy above, and a tenth by this one. Use it whenever a run can
  have two orders in an instrument at once: a resting remainder, a ladder of
  limits, orders to two venues, two plans;
- `BookWalkFill(participation_rate, otherwise=None)` -- what the book displays,
  one price after another, an execution at each (v4.4, ADR-0086). The section
  below says what it does.

What a partial fill leaves is cancelled in the step, as before, unless
`ExecutionPipelineConfig.remainder` is a `RestRemainder`: `RestRemainder(events=2)`
keeps a market remainder trying at its asset's next two events,
`RestRemainder(seconds=300.0)` for five minutes. A turn that fills nothing counts
against the rest, and an immediate-or-cancel or fill-or-kill order is withdrawn
after its first turn whatever the policy. An order that finds a shared cap already
used is all remainder, and rests too. What a partly filled stop leaves is
worked wherever the price goes. (Before v4.4 it waited for the stop price to be
reached again: V44-F29.)

## An order larger than the best price shows

The other policies trade an order at one price. `BookWalkFill` has it take what
the book displays, price after price, so what its size costs is read from the
data instead of a model:

- **Where the prices come from.** The instrument's depth, or its quote as a book
  of one price a side. Each price taken is an execution of its own. The spread
  and the distance walked are the book's, so the configured spread and impact
  models are not charged on them; slippage, commission, fees and tax are.
- **A displayed share is sold once.** The replayed book never met the order and
  goes on displaying what it took. The run remembers, and the next order finds
  only what is left or was added.
- **A book stands until something says it changed**: a trade at its best prices
  or beyond, a bar closed beyond them, a split. An order that would take then
  waits for the next book or quote. An instrument that never shows one is
  refused, or filled by the policy named in `otherwise`.
- **A limit order takes what is within its limit** and rests with the rest. What
  trades at one price -- an auction, a bar's open, a stop reached inside a bar -- is
  capped as `StrictLiquidityCappedFill` caps it.

It cannot say how the market would have answered a large order, and hidden size is
not in it. `examples/97_buy_through_the_displayed_book.py` fills one order four
ways and works out the impact coefficient the book implies for five sizes.

## What latency costs

The simulator's `latency_model` draws each order's latency.
`ExecutionPipelineConfig.latency_pricing` says what it does:

- `STAMP`, the default -- the fill is stamped that long after its event, at the
  event's price;
- `POST_LATENCY_EVENT` -- no order meets the market before its latency has
  passed. Its first turn is its asset's first event at or after the decision
  instant plus its draw, stamped there; events before then pass it by.

At the intraday bar a latency ends within, the order was not in the market at
the bar's open or through its range, so it meets the bar's close alone, under
`NEXT_OPEN` too. A daily-or-longer bar is a session, met from its open: a
latency is taken to be shorter than the break between sessions. On its way an
order has no queue place and takes no part in a reopening auction, though an
expiry it reaches still expires it.

---

## What an order is charged

An `ExecutionCostModel` has six roles. Three move the fill's price, and three are cash:
commission, fees and tax. The simple models charge a fraction, an amount a share or an amount a
fill. Markets and brokers mostly charge the *order*, and a `ChargeSchedule` states that (v4.5,
ADR-0103):

```python
from decimal import Decimal

from alphalab.conventions import RoundingDirection, Ties
from alphalab.core.enums import Side
from alphalab.execution import (
    BOTH_SIDES,
    Charge,
    ChargeBasis,
    ChargeRate,
    ChargeRole,
    ChargeRounding,
    ChargeSchedule,
    NoImpact,
    NoSlippage,
    NoSpread,
)

schedule = ChargeSchedule(
    (
        Charge(
            "brokerage",
            ChargeBasis.VALUE,
            (ChargeRate(Decimal("0.0008")),),
            BOTH_SIDES,
            role=ChargeRole.COMMISSION,
            minimum=Decimal(100),  # an order's, and not a fill's
        ),
        Charge(
            "stamp duty",
            ChargeBasis.VALUE,
            (ChargeRate(Decimal("0.001")),),
            frozenset({Side.BUY}),
            role=ChargeRole.TAX,
            rounding=ChargeRounding(Decimal(1), RoundingDirection.UP),
        ),
        Charge(
            "tax on brokerage",
            ChargeBasis.CHARGES,
            (ChargeRate(Decimal("0.10")),),
            BOTH_SIDES,
            role=ChargeRole.TAX,
            of=("brokerage",),
            rounding=ChargeRounding(Decimal("0.01"), RoundingDirection.NEAREST, Ties.UP),
        ),
    )
)
costs = schedule.costs(spread=NoSpread(), slippage=NoSlippage(), impact=NoImpact())
```

- **A fill pays what it adds to the order's charge.** So a minimum, a cap, a flat charge and a
  rounding are each taken once, however many fills there are.
- **A rate may change on a date.** Give a `ChargeRate` for each, with its `effective_at`. An
  order still working then pays the new rate on what it fills from there.
- **A rate may change with size**: `above` says from where, and `whole` whether the whole order
  is then at that rate or only what lies beyond.
- **The rates are yours.** AlphaLab ships none. `docs/work/v4.5.0/MARKET_CONVENTIONS.md` lists
  the ones its own tests use, each with its publisher and the day it was read.
- **A proportional charge is of what the fill is worth**, a contract's multiplier in it.

`charges_paid(result.run.pipeline)` says afterwards what every fill paid, by role and by the
name of each charge, worked out from the run's own record and held to what the book was charged.
`tests/integration/test_what_an_order_is_charged.py` holds all of this through every driver.

A rate that depends on the month's volume, or on what else an account traded that day, is not
seen from one order. State the rate that applied.

**An order in an auction pays the auction's price**, and no spread. It pays nothing for its size
either, unless the run says what size costs there (v4.5, ADR-0120):

```python
from alphalab.execution import AuctionImpact, SquareRootImpact

impact = AuctionImpact(
    trading=SquareRootImpact(Decimal("0.01")),  # an order that takes the market
    auction=SquareRootImpact(Decimal("0.004")),  # one in the open or the close
)
costs = schedule.costs(spread=NoSpread(), slippage=NoSlippage(), impact=impact)
```

The second is by the order's part of the bar's volume, which for a daily bar is the day's.
State its coefficient for that. An order that would move the auction past its own limit does
not trade.

**An order the account cannot pay for does not fill.** It was judged at the price there was when it
was placed. Where its fill comes to more than the cash, it ends, and its strategy is told why in
`on_order` (v4.5, ADR-0118). A package ends whole. What a venue reports is booked whatever the cash.

---

## Resting orders wait their turn

Give `BacktestEngine.run` or `ReplayBacktest.run` a queue model --
`queue=PriceTimeQueue()` -- and each resting limit order keeps its place at its
price level, from the quote, the signed prints and the bar's range, and fills
only as far as the model says has reached the front; the result is a
`QueuedResult`. An order placed where no queue is shown starts from an unknown
one.

On an order-by-order (L3) feed `queue=MarketByOrderQueue()` keeps the place
exactly: the feed names who left and who came after (ADR-0087;
`MICROSTRUCTURE.md`, section 7). It refuses an order that would rest where no
orders are recorded, unless `otherwise=` names the model for those.

Beside an execution plan the queue governs the plan's limit children instead:
each joins its level from the event it was released at, and the result is an
`AlgorithmicQueuedResult` holding both books. A paused replay keeps both and
resumes to the same result.

## Orders worked in children

An `ExecutionPlan` works each order in children -- TWAP, VWAP, participation,
slicing, iceberg -- each child filled by the run's own fill policy and cost
model and settled on its parent. The fill timings and latency pricing govern
the run's own simulated orders; a plan's children are worked at the events
their algorithm schedules, and stamped by their venue's latency.

**An order may say how it is worked** (v4.5,
[ADR-0126](ADR/0126-an-order-may-say-how-it-is-worked.md)). A plan gives assignments names, and
`OrderTerms(algorithm="patient")` names one:

```python
plan = ExecutionPlan(by_name=(("patient", AlgorithmAssignment(TWAP(12, neutral), 3600.0, lot)),))
```

A plan that only names works the orders that name one. Every other meets the market itself, so the
same run may hold stops, auction orders and packages. One with a `default`, or assignments
`by_asset`, works every order, and a name chooses among its algorithms.

A strategy learns of its children's fills through its book, and -- defining
`on_child_fill` and subscribing to `child_fills` -- at the event each happened,
its share signed (`ChildFillReceived`). What it answers is an intent like any
other, resting until its asset's next event.

## Several legs as one

A `PACKAGE` intent trades its legs together, all or none, at one instant:

```python
Intent(
    strategy_id,
    "PAIR",
    Decimal("10"),
    kind=IntentKind.PACKAGE,
    legs=(Leg(a, Decimal("1")), Leg(b, Decimal("-1"))),
)
```

`target` is the signed number of packages, so a leg trades
`target * strength * ratio`. Packages with the same legs and terms net across
strategies, never with an order for one leg; risk approves the package whole;
its legs are linked orders, worked only together, at the close of an instant
that priced every leg, every leg filled in full or none. A package that cannot
be traded -- one leg, a leg twice, a zero ratio, an unpriced leg, a stop -- is
refused whole and recorded as a `PackageRefused`. So is one with a leg that would be refused as
an order of its own: a short with nothing to borrow for it, or units bought too recently to be
sold. Each leg is judged on the book the legs before it would leave, so the cash of a sale pays
for the purchase named after it, and a limit on the book is a limit on the whole
package (v4.5, [ADR-0106](ADR/0106-a-package-is-approved-whole.md)).

**It may have a price** (v4.5, [ADR-0110](ADR/0110-a-package-may-have-a-price.md)). With
`terms=OrderTerms.limit(price)` it is filled when one package, what is paid less what is
received, comes to the limit or better, and rests until then: 0.03 for a butterfly, or -0.40
for one that is paid to be taken. What it comes to is what its legs would really fill at, spread,
slippage and impact included, and its commission not. Its legs are priced in one currency.

**It is withdrawn by its label** (v4.5, [ADR-0138](ADR/0138-a-package-goes-to-its-venue.md)):
`Intent(strategy_id, "PAIR", Decimal("0"), kind=IntentKind.CANCEL)` takes back every package of
the strategy's own working under it, every leg, and `metadata={"order": package_id}` one of them.
A new one beside it in the same return takes its place.

**At a venue it is what the run says it is.** Under `ExecutionRouting.EXTERNAL` a package is
refused, as it always was, unless the configuration states `packages_at_venue`:

| `PackagesAtVenue` | What reaches the venue | What holds the legs together |
| --- | --- | --- |
| `REFUSED` | nothing; the strategy is told | |
| `WHOLE` | one order, through an adapter that is a `PackageBroker` | the venue |
| `AS_LEGS` | each leg as an order of its own, if every one may be sent alone | nothing |

The setting is read nowhere else, so one configuration serves the backtest and the session. See
[LIVE_SESSIONS.md](LIVE_SESSIONS.md).

---

## What its venue lets an order do

An instrument's venue has rules a fill model does not know. Each is stated on
the instrument's record, or in the run's `TradingControls`, and is dated where
the rule is ([ADR-0105](ADR/0105-what-a-venue-lets-an-order-do-is-stated.md)):

| Rule | Stated as | What a run then does |
| --- | --- | --- |
| Whole lots, and an odd remainder sold | `LotSpecification(lot, minimum, closes_remainder=True)` | Sells 130 of a lot of 100 whole, by the 100 or by the 30 |
| What was bought today is not sold today | `InstrumentRecord.resale` | Holds it back from every sale until the day the rule gives |
| A daily price limit | `PriceBand`, or `ReferenceBand` around a published reference | Trades nothing beyond it, and refuses or caps an order priced there |
| Nobody sells at the limit up | `locks=True` on either | Leaves a purchase waiting until the market trades below it |
| Where a short sale may be offered | `ShortSaleTest` | Refuses one at the bid, and leaves one resting until it is reached |
| The largest order it takes | `LotSpecification(lot, minimum, maximum_quantity=...)` | Places what is beyond it as several orders, a thousand at most, each charged as one (v4.5, [ADR-0130](ADR/0130-a-venue-takes-no-order-over-its-largest.md)) |
| A halt, and how it ends | `TradingHalt` | Trades nothing until it ends, by the auction it states |
| The largest order and position you allow | `RiskLimits.instruments` | Refuses what is beyond either, beside the account's own limits |

```python
share = InstrumentRecord(
    "600000",
    AssetType.EQUITY,
    "XSHG",
    "CNY",
    economics=InstrumentEconomics(
        Decimal(1),
        SettlementModel.CASH_EQUITY,
        lot=LotSpecification(Decimal(100), Decimal(100), closes_remainder=True),
    ),
    resale=SettlementRule(SettlementBasis.TRADING_DAYS, 1),
)
limit = ReferenceBand(
    share.asset_id,
    start,
    None,
    BandAction.REFUSE,
    lower_rate=Decimal("0.1"),
    upper_rate=Decimal("0.1"),
    locks=True,
)
```

A strategy can ask before it trades: `context.portfolio.sellable(asset_id)`,
`context.universe.price_band(asset_id)`, `halted(asset_id)` and
`short_sale_price(asset_id)`. AlphaLab states no market's rules. What the
Shanghai, Hong Kong, Tokyo, Taiwan and Riyadh exchanges and American law were
found to say, and where, is in `docs/work/v4.5.0/MARKET_CONVENTIONS.md`.

---

## Where an order trades

`ExecutionPipelineConfig.venues` declares each venue's model:

```python
pipeline = replace(
    pipeline,
    venues={"ALPHA": VenueExecution(alpha_simulator), "BETA": VenueExecution(beta_simulator)},
    router=CheapestVenue(),
)
```

Every simulated order is then routed, before risk, to the first of: the venue
its `OrderTerms.venue` names; the venue the router chooses; its instrument's
listing venue, when declared. One none of these routes is refused, never filled
by a model nobody chose. The routed venue's simulator prices and stamps its
fills, the execution report names the venue, and the order records where it
went, how and when. A plan's children fill on their parent's venue, and a
package's legs are routed each. `alphalab.crypto.crypto_venue_execution` builds
a crypto venue's model from its specification's maker and taker fees.

**A router is only what it prices.** `CheapestVenue` prices each order as
taking the market at each venue -- spread, slippage, impact, commission, fees
and tax at the deciding event -- and picks the cheapest. A passive order pays no
spread when it rests, so a venue cheap to take at can be the dearer venue for a
resting order: S-09 (example 82) shows a limit TWAP routed to the venue where it
then pays more. Live best execution is out of scope (BDY-026).

`examples/82_research_execution_across_venues.py` runs it end to end: one
purchase at each venue and routed between them, its commission attributed per
venue and its implementation shortfall measured; a market order priced by its
venue's latency; and a two-venue run whose costs reconcile venue by venue
(GR-4).

---

## Reading `execution_assumptions`

`execution_assumptions(pipeline, fill_policy, queue_model=None)` -- or a
result's own `execution_assumptions` -- reports the model a run's figures were
measured under. Each declared option extends the field it belongs to, so a run
declaring none reads as it always did:

| Field | What it holds | What a declared option adds |
| --- | --- | --- |
| `routing` | `SIMULATED`; `ALGORITHMIC`, each order simulated in children; or `EXTERNAL`, nothing simulated | -- |
| `fill_timing` | `SAME_EVENT`, `NEXT_EVENT` or `NEXT_OPEN` | -- |
| `fill_policy` | the fill policy, described | `; remainder=...`, a resting remainder |
| `costs` | the run's simulator's cost model, described | `; maker_commission=...`; `; venues=...` and `; router=...`, each venue's model and the router |
| `latency` | the latency model, described | `; pricing=post_latency_event` |
| `frictionless` | whether every cost role charges nothing -- every venue's, when venues are declared; never in a run that walks the book, whose orders cross its spread | -- |
| `unlimited_liquidity` | whether the policy is `ImmediateFill` | -- |
| `queue_model` | the queue model, described, or `None` | -- |
| `venue_conditions` | what the instrument registry declared -- bands, halts, auctions, margin, borrow, tick and settlement terms -- a sentence each | how forwards are valued and margined; that a fill policy walked the book |

`optimistic` names each generous assumption in force: `SAME_EVENT`, a
frictionless model, unlimited liquidity. `passive_fills` says how a resting
limit order's fills were decided: at its limit with no queue ahead, or by the
queue model. `settings()` is what a strategy fingerprint carries: `routing`,
`fill_timing`, `fill_policy`, `costs` and `latency` always, and `queue_model`
only when declared. A declared remainder, latency pricing, venue or router
reaches a fingerprint through the description it extends.

## What else is recorded

- **The snapshot.** The pipeline snapshot writes `NEXT_OPEN`, a remainder,
  latency pricing, venues and a router only when declared, at version 9; a
  restored run is given its venues' models and its router back and is held to
  what was recorded of each. A run that walks the book also writes what it took
  of each displayed price and whether that book stands, at version 10.
- **The orders.** A remainder's allowance, a latency's ready instant, a
  package's links and a venue's routing record live in each order's metadata,
  which every snapshot already carries.

## Not here

- **A conservative default.** The defaults stay what they are, and generous (D-21). State the
  cautious ones with `conservative_execution`.
- **Live best execution.** A router chooses among declared models (BDY-026).
- **A plan's children under fill timing or latency pricing.** They trade at the
  events their algorithm schedules.
- **A queue model beside a plan that only names.** It keeps places for a run's own resting
  orders or for a plan's children, and there both rest.
- **Latency longer than the break between sessions.** A daily bar is met from
  its open.
