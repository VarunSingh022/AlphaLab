# Composing a Strategy from Heterogeneous Inputs

This guide is for a researcher with an idea AlphaLab's authors did not
anticipate. It says which contracts a strategy is written against, how prices
from several sources, external information and models reach it, what the engine
guarantees about time, and where the boundaries are. Everything below is current
behaviour, checked by tests; the worked example is
[`examples/72_compose_a_multi_asset_strategy.py`](../examples/72_compose_a_multi_asset_strategy.py),
held to its properties by `tests/integration/test_multi_asset_composition.py`.
Start with [`GETTING_STARTED.md`](GETTING_STARTED.md) (example 70) if you have
never written one.

## 1. There is no list of strategy types

A strategy is any object satisfying `alphalab.strategy.StrategyProtocol` --
usually a subclass of `BaseStrategy` overriding the hooks it needs. A
`StrategyClassRegistry` maps a strategy's *identity* to a factory that builds it
from its declared parameters; it versions and discovers your code, and it
places no limit on what that code does. Nothing in AlphaLab enumerates strategy
families, and a new idea needs no change to the engine.

| Hook | Called with | When |
| --- | --- | --- |
| `on_bar`, `on_quote`, `on_trade`, `on_tick` | one market record | each subscribed record, as it is published |
| `on_slice` | `SliceClosed(timestamp, assets)` | once every record of an instant is in -- the one moment a cross-sectional decision sees every price of that instant |
| `on_observation` | `ObservationReceived(record, delivery_id, subject)` | when a point-in-time record becomes knowable |
| `on_timer` | `TimerEvent` | when the driver fires a timer of the schedule's, or one the strategy asked for (`WAKE`, below) |
| `on_fill`, `on_order` | the strategy's own fills and order changes, wherever they came about: a model's fill, a venue's, a plan's end, a split | at the end of the step that produced them, or of the next one for what came between two (ADR-0098) |
| `on_child_fill` | `ChildFillReceived(child_id, parent_order_id, attributed_quantity, ...)` | each fill of a child an execution plan works the strategy's order in, at the event it filled (v4.3) |
| `on_start`, `on_shutdown`, `on_stop` | -- | lifecycle |

The hooks added after the first ten -- `on_slice`, `on_observation`,
`on_child_fill` -- are optional protocols (`SliceStrategyProtocol`,
`ObservationStrategyProtocol`, `ChildFillStrategyProtocol`), each with its own
ADR and dispatched only to the strategies that define the hook. A strategy
without one is unchanged. A new strategy capability is added the same way, never
as a new method on `StrategyProtocol` (ADR-0061).

Subscriptions decide what is delivered: `bars`, `quotes`, `slices`,
`observations` (or `observations:<subject>`), `timers`, `child_fills`, `*`. A hook returns
`Intent`s -- `DELTA`, `TARGET_QUANTITY` or `TARGET_WEIGHT`, with `OrderTerms`
(market, limit, stop, opening or closing auction). That is the only way a
strategy affects anything: allocation nets intents, risk gates the requests,
the OMS works them and the portfolio books the fills, exactly as for every
other strategy.

**A target is reached with money the account has.** A sale's proceeds are not cash
until the sale fills, so a cash account that moves whole from one asset to another
sells at one decision and buys at the next (ADR-0046): the first purchase is refused
for buying power, and the target, asked for again, is met. A strategy that states its
targets at every slice does this by itself; `RebalancingStrategy` holds its purchases
until its sales fill (`RebalanceExecution.SELLS_FIRST`); a book that leaves a turn's
worth in cash never meets it.

Nine kinds are instructions, not orders. Each is carried out whichever hook returns it,
and one the run cannot carry out is recorded in its strategies' events with the reason. A
cancel, an amendment or a package so refused is told to its strategy too, in `on_order`:

| Kind | Asks for | Refused as |
| --- | --- | --- |
| `EXERCISE` | an exercise of the strategy's own option contracts (FUT-014); in a session, asked of whoever holds the account (ADR-0139) | `ExerciseRefused` |
| `CANCEL` | what the strategy alone has working in an instrument, or under a package's label, or one order it names, withdrawn | `CancelRefused` |
| `AMEND` | one order the strategy alone has working in an instrument, changed | `AmendRefused` |
| `PACKAGE` | several instruments traded together, all or none (ADR-0062) | `PackageRefused` |
| `ELECT` | an alternative a corporate action offers (FUT-024) | the action counts it or does not |
| `CAPITAL` | what one strategy of the run has as its capital, below | `CapitalRefused` |
| `CONVERT` | a holding turned into what it stands for, or made of it (ADR-0111); in a session, as an exercise | `ConversionRefused` |
| `PUBLISH` | the other strategies told something (ADR-0109) | `PublishRefused` |
| `WAKE` | a timer of the strategy's own (ADR-0109) | never: one it cannot mean is a malformed intent |

`CANCEL` (target 0) takes effect at once,
after the event's fills and before the batch's orders are placed -- so a cancel
and a new limit in one return replace a quote, and a trailing stop is the strategy's
own logic over `on_quote`. An order netted with another strategy's, or worked by an
execution plan, is left working and recorded as a `CancelRefused`. At a venue the session
sends the cancel, and the order works, and may fill, until the venue has confirmed it:
`on_order` says `"cancelled"` then (v4.4, ADR-0098). Without a
cancel, a new target counts a resting order as held: a target of zero beside a
resting buy sells against it. `AMEND` (phase 3) changes the one order the strategy alone has
working in an instrument: its target the quantity to leave working, its terms
the order's own type and time in force. Its prices may change, and when it ends (v4.5, ADR-0140; not at
a venue, which is asked for a quantity and a limit). A reduction at the same price keeps
the order's queue priority; any other amend prepares a replacement, judged by
allocation, risk and routing as a new order is, and commits it only if it is
placed. If any of them refuses it, the original keeps working with its
reservations held, and an `AmendRefused` records why (FUT-031). At a venue what they
accept is asked for, and the order is as it was until the venue has changed it.

**One of several orders is named by its id** (v4.4, ADR-0099): `metadata={"order": order_id}`
on a cancel or an amendment, with the id `on_order` gave or `share.order_id` for a share in
`context.orders.for_asset(asset_id)`. The others work on, in their places in the queue. So a
maker moves one rung of a ladder, and an entry is given up without the stop under what is held:

- `for share in context.orders.for_asset(asset_id) if share.one_of == "entry"` is each order of
  one set;
- a name that is not working, or is another strategy's, is refused and told, and nothing else is
  withdrawn in its place.

**A package is withdrawn by its label** (v4.5,
[ADR-0138](ADR/0138-a-package-goes-to-its-venue.md)): `Intent("S", "PAIR", Decimal(0),
kind=IntentKind.CANCEL)` takes back every leg of every package the strategy alone has working
under it, and `metadata={"order": event.package_id}` one of several. Give a package a label that is
no instrument's name: one that is means the strategy's orders in the instrument.

**What became of a request is said** (v4.4, ADR-0098). An order's end reaches
`on_order`: `"filled"`, `"cancelled"`, `"expired"`, or `"rejected"` with the
reason, which may be the venue's own words. One end is not said: of an order the strategy itself
withdrew, in a run that fills its own orders. That takes effect at once, and a venue takes its time
and says `"cancelled"` when it has. So do not wait for the word before asking again, which a
backtest never gives: ask `context.orders` whether anything is still working. It answers alike in
both. A request refused before it was an order is
`"rejected"` too, whether risk refused it or allocation did, for want of budget, off its
lots, or short in a long-only book. One asked for from `on_fill` or `on_order` is told of at
the end of the next step. Only what comes to nothing goes unsaid: a target held already, or
a size less than a unit.

**News says which request it answers** (v4.5,
[ADR-0125](ADR/0125-news-says-which-request-it-answers.md)). Give an intent a `tag`, and every
piece of news of it has the tag in `event.tags`, as does the order in `context.orders`:

```python
def on_order(self, context, event):
    if "round 7" in event.tags and event.status == "filled":
        ...
```

A strategy with two orders in one instrument has no other way to tell them apart. Requests on the
same terms are one order, and its news has the tags of each.

**A bracket's two exits are one decision** (v4.4, ADR-0099). Give both one name,
`OrderTerms.limit(target, one_of="exit")` and `OrderTerms.stop(guard, one_of="exit")`, and
what either fills is taken from the other, in a backtest and at a venue. They count once
wherever what is working is counted. Two orders that name nothing are two orders: over a bar
that reaches both prices both fill, and a long-only book takes the first and declines the
second, and says so. An `AMEND` that names no order is of the only one a strategy has working
in an instrument or, of several, of the one of its type and time in force, so a stop is raised
while its target stands. Example 107.

**A holding becomes what it is a claim on** (v4.5, ADR-0111). A record that states
`conversion=ConversionTerms(...)` may be converted by whoever holds it:
`Intent(me, bond, Decimal(10), kind=IntentKind.CONVERT)` turns ten of the strategy's own
bonds into their shares, and a target below zero makes units of their basket, where the terms go
both ways. What is received carries the cost of what was given up, and covers a short of it. A
convertible, a depositary receipt and a fund's units are the three this is most often for. A right
or a warrant is turned for a price, `paid_per_unit`, which is part of what the share cost. An
issuer's own exchange, which the schedule states, covers a short in the same way (ADR-0119).

**One strategy tells the others** (v4.5, ADR-0109). `Intent(me, "regime", Decimal(1),
kind=IntentKind.PUBLISH)` reaches every other strategy subscribed to `observations:regime`, in
`on_observation`, as soon as the step that said it is done and at the same instant.
`event.record` is a `Publication`: `strategy_id`, `topic`, `value`, `details` (the intent's
metadata) and `published_at`. So a regime, a forecast and a budget can be three strategies in one
run, and a paused one goes on as it would have. What is answered rests until each asset's next
event. Two that only ever answer each other are stopped, and it is recorded.

**What strategies sell each other changes hands** (v4.5,
[ADR-0133](ADR/0133-what-strategies-sell-each-other-changes-hands.md)). Orders of several strategies
in one instrument are one order for the sum. Where they come to nothing, one asking to buy what
another asks to sell, no order is made, and each has what it asked for at the account's last price.
Each hears of it in `on_fill`, and `state.allocation.events` records a `StrategiesCrossed`. Until v4.5
neither had it. A buyer and a seller at one limit are two orders.

**An intent is its own strategy's** (v4.5,
[ADR-0135](ADR/0135-an-intent-is-its-own-strategys.md)). A strategy that returns an intent in another's
name is stopped, and nothing it asked for with it is done.

**A strategy that fails** is stopped, and the run goes on without it. What it had stays, unless the run
says `ExecutionPipelineConfig(on_failure=OnFailure.CLOSE)`: then its own orders are withdrawn and what it
holds is closed, each instrument at its next event (v4.5,
[ADR-0132](ADR/0132-a-failed-strategy-may-be-closed-out.md)).

**A strategy asks to be woken** (v4.5, ADR-0109). `Intent(me, "give up", Decimal("600"),
kind=IntentKind.WAKE)` is a timer ten minutes from now: `on_timer` receives it whether or not a
record comes, and nobody else does. The same name again moves it, and zero seconds withdraws it. A
live session's host fires what is due in a quiet market (`LiveSession.wake_due`). Example 108 waits
on its own order by one.

**Capital that moves during a run** (v4.4, ADR-0096). A run's budget states each
strategy's amount, which its target weights are fractions of and, where the budget
enforces ceilings, the most it may commit. `CapitalBudget(allocator="META")`, or
`lab.with_allocator(config, "META")`, lets the strategy of that id change them: it returns `Intent("META", member, amount,
kind=IntentKind.CAPITAL)` from any hook. It is asked before the others at every event, so
what it sets is what they read in `context.capital.amount` and are sized against, in the
same slice. `context.capital` also tells it who its members are, what each has and what
each holds; no other strategy is told. An amount moves nothing a member holds: its next
decision does. The account's own capital and exposure limit are not an allocator's to
change. Example 104 moves capital by a published regime.

**What each strategy has made** (v4.5, [ADR-0134](ADR/0134-what-each-strategy-has-made.md)).
`CapitalBudget(keep_results=True)` keeps it: what a strategy was paid less what it paid, its part of what
its trades cost among it, with what it still holds at the market's last price. `context.results.made` is a
strategy's own, and `context.results.of(member)` is there for the one that divides the capital.
`RunEngine.strategy_results(result.run)` gives every one's, in all and by instrument. They add up to what the
account made of what it traded. The report's `pnl_by_strategy` is another figure: what the account
realized, by whose orders. Where two strategies trade one instrument, that is not what each has made.

## 2. Several assets, several datasets

* **Declare every instrument.** `InstrumentRecord` gives it a derived `asset_id`;
  a future or option must declare `InstrumentEconomics` (multiplier, settlement
  model, lot), or it cannot be booked. A strategy reads the declaration from
  `context.universe.instrument(asset_id)` instead of assuming one, and what a
  venue and a lender state now from `context.universe.halted`, `price_band` and
  `borrow` -- never an entry that takes effect later. An instrument declaring a
  price grid (`InstrumentRecord.tick`) refuses a limit or stop between its ticks:
  round a computed price onto it, in the direction the strategy means.
* **One dataset per source and series kind.** Ingest each file with
  `alphalab.api.ingest_csv` or `ingest_rows`; it gets a version derived from its
  bytes. Read several in one run with `alphalab.api.combine_datasets` and
  `combined_market_dataset`: the run's dataset identity is derived from the
  parts, in order, and `lifecycle.manifest_for_run` checks it. Nothing is
  aligned to a common clock or forward-filled; each series keeps its own
  instants, and one instrument's price from two parts at one instant is refused.
* **Read prices from the context.** `context.market.price(asset_id)` is the
  marking price, `context.market.bar(asset_id)` the latest bar (corrected in
  v4.1.1: until then it returned `None`), and `context.history.bars(asset_id,
  limit)` the bars up to the event, never after.
* **Read your own position from the context.** `context.portfolio` is the
  account's book; `context.holdings` (v4.3) is the strategy's own signed
  position per asset -- its share of every fill, as allocation measures its
  targets -- restated by a split, a stock dividend or an issuer's exchange as
  the account's is. A strategy that keeps its own book from its fills misses
  those restatements, which no fill reports: reconcile it to
  `context.holdings` at each decision, as `RebalancingStrategy` does. Outside
  the pipeline the context carries `NoHoldings`, whose `available` is `False`.
* **Missing data is yours to treat.** A missing bar is a missing record; compare
  a bar's timestamp with the decision instant and decide, as example 72's hedge
  does, rather than trading on a stale price.

## 3. External information, at the instant it was knowable

Sentiment scores, news events, statement figures, macro releases, satellite or
web readings: each is an `ExternalObservation`, `InformationEvent` or
`FundamentalObservation` with a `PointInTimeStamp` that keeps four instants
apart -- observed (what the figure is about), effective, **available** (when
anyone could have known it) and ingested. Ingest rows with
`alphalab.api.ingest_observations` / `ingest_events` / `ingest_fundamentals`,
stating how availability is known:

| Rule | Meaning |
| --- | --- |
| `AvailabilityFromColumn("collected_at")` | each row states it |
| `AvailabilityAfterLag(seconds)` | a documented processing delay |
| `AvailabilityAtNextOpen(column, calendar)` | a date-only publication, placed at the next session open |
| `AvailabilityNotDeclared()` | the source does not say: every row is `UNKNOWN` and never delivered |

For a macro series the **period measured** (`ReferencePeriod`), the **release
instant** (availability) and the **vintage** (`revision`) are three columns and
stay three fields. A repeated row and an unreadable row are rejected with their
line numbers; a revision published ahead of the figure it revises is refused.

`alphalab.alt_data.delivery_schedule(set, VisibilityRule.PUBLICATION)` orders a
set's records by when each became knowable. A macro series kept in
`alphalab.macro` is lifted with `alphalab.api.observations_from_indicator`
(observed at its reference period, known at its release, the vintage numbered by
release order). Put the deliveries -- and every other timed input, section 4 --
in one `RunSchedule` and give it to the run:

```python
schedule = RunSchedule.of(observations=deliveries)
result = BacktestEngine.run(config, market, strategies, contexts, schedule=schedule)
replay = ReplayBacktest.run(config, market, strategies, contexts, schedule=schedule)
```

or through the facade, `alphalab.api.backtest(..., schedule=...)` and `replay`.
Every driver applies one rule: a record is delivered at its knowledge instant, after
every market record of that instant and before its slice closes; what a
strategy asks for in response rests until each asset's next event, so it never
fills at a price printed before the information existed; a record knowable after
the data ends is not delivered. A live session delivers with
`LiveSession.deliver_observation(..., now=...)`, never before the record could
have been known, and routes what it produced.

**What the engine guarantees, and how it is tested.** Example 72's fixture holds
a post written on 8 April and only collected on 22 April, and a CPI revision
published two weeks after the first release. The test proves from the
strategy's own log that no decision saw either early; that changing both values
changes nothing before their availability; and that a schedule built on the
*observation* instant -- the naive join -- moves decisions two weeks early and is
caught by the same check.

## 4. Money, time and contracts: the run's schedule

`alphalab.backtesting.schedule.RunSchedule.of` takes every input that happens at
an instant rather than arriving as a market record, and every historical driver
applies it through one `ScheduleCursor`:

| Input | Type | Applied |
| --- | --- | --- |
| FX rates | `FxRate` | before the records of their instant; every later step converts at the rate in force, and a mixed-currency book without one is refused (`MissingRateError`) |
| Deposits and withdrawals | `Funding` | before the records of their instant |
| Stated cash flows | `ScheduledCashFlow` | before; the amount is the total |
| Dividends, coupons, distributions | `ScheduledDistribution` | before; per unit, times whatever is held then -- a short pays; paid later, and less tax, where it says so |
| Perpetual funding | `ScheduledFundingRate` | before; `-(quantity x multiplier x mark x rate)`, refused without a mark |
| Splits | `ScheduledSplit` | before; working orders are cancelled, as for any split |
| Timers | `TimerEvent` | after the records of their instant, to `on_timer` |
| Contract settlement | `ScheduledSettlement` | after; see below |

**Strategies that each come with a schedule** are run under one, `mine.with_schedule(yours)` (v4.5,
[ADR-0137](ADR/0137-two-schedules-are-one-runs.md)). What two state alike, a dividend on what both hold, happens
once. What they state otherwise is refused.

**Read them from the files they arrive in** (v4.5, ADR-0116). `alphalab.backtesting.read_dated`
makes a table of dividends, splits, exchange rates, funding, borrow or fixings into these records,
by the columns you state:

```python
table = read_delimited(decode_text(payload, "utf-8"), CsvDialect(","))
dividends = read_dated(
    table,
    "2025 dividends",
    source,  # source, payload = raw_source_from_path(...)
    DistributionColumns(
        asset="isin",
        per_unit="gross",
        at="ex_date",
        currency="ccy",
        paid_at="pay_date",
        withholding="tax",
    ),
    TimestampReading(TimestampFormat.DATE_ONLY, "America/New_York", DateOnlyPolicy.START_OF_DAY),
    assets={"US0000000001": acme.asset_id},  # what the vendor calls each instrument
)
schedule = RunSchedule.of(distributions=dividends.records)
```

`dividends.rejected` is every row that is none, by its line, with the reason: a name nobody mapped, a
number that is none, a payment before its ex-date, a row given twice. Two rows that contradict each
other stop the table. `dividends.citation` goes in the run's provenance
(`run_provenance(..., transforms=[dividends.citation])`), so what the run was paid is traced to the
file. `examples/113_pay_a_run_from_the_files_that_say_so.py` runs it.

Two entries naming one thing at one instant are refused. A future or option
declares `last_trade_at` on its `InstrumentRecord`: records after it are
skipped, requests after it are refused before an order exists, and a
`ContractSettlement(asset_id, price)` closes every position at the final price
(a future's last variation, an option's intrinsic value, zero for one expiring
worthless), cancelling working orders and attributing the result to the
strategies that held it. A run that ends holding an expired contract is refused.
A fixed-rate bond (`AssetType.BOND`) trades at full prices with its maturity as
`last_trade_at`; `alphalab.api.bond_schedule` turns a `macro.Bond`'s terms into
its coupons and redemption.

A contract can also declare what it **does** -- `InstrumentRecord.terms`:

```python
call = InstrumentRecord(
    "WIDGETC100",
    AssetType.OPTION,
    "XEXM",
    "GBP",
    economics=InstrumentEconomics(Decimal("100"), SettlementModel.OPTION_PREMIUM),
    last_trade_at=session_close(market, expiry_day),
    terms=OptionTerms(
        OptionType.CALL,
        Decimal("100"),
        ExerciseStyle.AMERICAN,
        SettlementStyle.PHYSICAL,
        Deliverable(widget.asset_id, Decimal("100")),
        expires_at=session_close(market, expiry_day),
        automatic_exercise=AutomaticExercise(Decimal("0.01")),
    ),
)
```

Then `Exercise`, `Assignment` and `OptionExpiry` on the schedule
(`ScheduledExercise`, `ScheduledAssignment`, `ScheduledExpiry`) carry out its
life: inside its window -- any instant for an American contract, from the last
trade to expiry for a European one -- a cash-settled contract pays its intrinsic
value against the settlement value you supply, a physical one delivers its
deliverable against the strike and the shares are marked at the market's price,
and at expiry the declared automatic-exercise rule exercises longs and assigns
shorts. Assignment before expiry is an input you state, never drawn. A future's
`FutureTerms` may deliver too. Nothing is inferred from a market's name: its
calendar (`MarketCalendar`) and `SettlementRule` give every instant through
`alphalab.runtime.session_close` and `settles_at`, so another market is another
declaration (example 75). A delivery the book cannot pay for or would go short
on without permission is refused. Baskets, cash in lieu, a consideration in
another currency, Bermudan windows and adjusted terms are declared terms
(FUT-016); an instrument's settlement rule books each fill's settlement instant,
and its sale proceeds are spendable once they settle (FUT-015).

## 5. How the orders are executed

A strategy decides what to own; how its orders trade is a separate choice, and a
backtest can measure it. Give `BacktestEngine.run`, `ReplayBacktest.run` or
`alphalab.api.backtest` an `ExecutionPlan`:

```python
plan = ExecutionPlan(AlgorithmAssignment(TWAP(6, Urgency.neutral()), 1800.0, Decimal("1")))
result = BacktestEngine.run(config, market, strategies, contexts, execution=plan)
```

Every order is then a **parent**, accepted and held by the OMS -- risk judges it
whole and allocation reserves it -- and worked in **children** at its asset's
events by the assigned algorithm (TWAP, VWAP, participation, slicing, iceberg;
`by_asset` assigns per instrument). Each child is filled by the run's own fill
policy and cost model, so a liquidity cap applies to each child and every fill
pays the spread, impact and commission the run states; the fill settles on the
parent, so attribution, the reservation and the books see one order. Under
`FillTiming.NEXT_EVENT` a child trades only at a later instant than it was
released, and never after its slice or window; a parent no algorithm can work --
a stop, an auction, a quantity off the increment, an asset with no assignment --
is refused or rejected, never filled whole. **To work some orders and not others**, name the
assignments (`ExecutionPlan(by_name=...)`) and have an order name one
(`OrderTerms(algorithm=...)`): every other is filled as in a run with no plan (v4.5, ADR-0126). The
result is an
`AlgorithmicResult`, whose `algorithms` holds every
parent, child and fill; `alphalab.execution.quality.implementation_shortfall`
measures them (example 74). A `VenueCheck` on the plan checks every child against
a venue's declared capabilities. A child's fill reaches its strategy through the
portfolio its next context shows, not `on_fill`; a strategy that defines
`on_child_fill` and subscribes to `child_fills` also hears each one at the event
it happened, its share signed, and what it answers is an intent like any other,
resting until the asset's next event (v4.3, ADR-0061). Give the run a queue model
beside the plan and its limit children wait their turn at their price level,
filling only as far as the model says has reached the front; the result is then
an `AlgorithmicQueuedResult`, holding both books (v4.3, ADR-0061).

**An account on margin.** An instrument that declares `MarginTerms` ties up its initial
requirement, and one whose terms say `purchase_on_margin` is bought on it, the rest being
borrowed. One whose terms say `sale_on_margin` is sold short on it too: without that a short
commits its whole value, as in a cash account (v4.5, ADR-0122). What the holdings lend is there for the next such order, so a leveraged book
can be built in steps, and for a fill whose cash a purchase on margin has spent (v4.4,
ADR-0097). `context.risk_view.account_margin` is what the run calls margin on, read at the
hook:

```python
margin = context.risk_view.account_margin
if margin is not None and margin.equity < margin.maintenance * Decimal("1.5"):
    (held, *_) = margin.holdings  # in the order a call would sell them
    fewer = margin.deficit / held.unit_initial
```

Below the maintenance requirement the run sells for the account: the least that restores
the initial one, at each instrument's next event, in the order the terms' `priority` gives
and whatever can trade before what is halted. What a strategy has resting in the way is
withdrawn, and it hears of it in `on_order`. A lender's buy-in is made the same way.
Example 105 builds such a book, and keeps it from ever being called.

**State when such an account is judged** (v4.5,
[ADR-0127](ADR/0127-an-account-is-judged-when-its-instant-is-whole.md)). A run is handed the bars of one close one
at a time, and by default judges the account after each. Between the first and the last, a spread whose short
leg has been read and whose long leg has not shows a loss nobody has made, and is called for it.
`ExecutionPipelineConfig(judged_at=JudgedAt.WHOLE_INSTANT)` waits for the whole of the instant. State it for a
book of several instruments on bars or settlements. It is not the default, because what a released run recorded
would change.

**State what answers for margin** (v4.5,
[ADR-0128](ADR/0128-what-answers-for-margin-is-stated.md)). `MarginTerms(haircut=Decimal(1), ...)` is a holding that is
no collateral, such as gas in a cavern. `Account(haircuts=(("BTC", Decimal("0.1")),), ...)` counts nine tenths of the
account's bitcoin.

## 6. Features, factors and models

A strategy computes its features in its hooks, from what it has been shown. Keep
the inputs a feature needs in the strategy's memory and declare that memory
(section 7). Research-side features (`alphalab.factor_library`,
`alphalab.api.run_study`) and validation (`alphalab.research`: walk-forward,
purged and embargoed time-series cross-validation, deflated Sharpe, multiple
testing, regimes, event studies) measure a signal before it trades. Evaluate the
study's own `FeatureDefinition`s in the strategy: hold one
`alphalab.factor_library.IncrementalFeature` per definition and update it with
each observation. Its value at every instant is `compute_feature`'s over the
history the strategy has been shown -- the same bits -- in constant time an
update for most kinds and in time linear in the window for the dispersion kinds,
never in the history; capture it with the strategy's state (`capture`, and
`IncrementalFeature.restore` in `restore_state`), which then holds a window of
each feature rather than the history.
[`examples/73_train_and_trade_a_model.py`](../examples/73_train_and_trade_a_model.py)
evaluates its features with `compute_feature` over everything it has been shown,
and its test holds the traded values equal to the study's at every instant;
`tests/integration/test_incremental_features_on_the_execution_path.py` trades the
same model with incremental features and holds every value, order and fill
equal to that run. A
model is any object the strategy holds: fit it only on samples whose label was
known before the decision boundary (example 73 purges the rest), declare its
fitted parameters as the strategy's parameters so the fingerprint hashes them,
capture them as state, and seed anything stochastic. An adaptive
strategy (`alphalab.strategy.AdaptiveStrategy`) learns with a hash-chained,
replayable state. Portfolio construction (`alphalab.portfolio_optimizer.construct`,
Black-Litterman, risk parity) is a library a strategy calls and turns into
`TARGET_WEIGHT` or `TARGET_QUANTITY` intents (example 10).

## 7. State, reruns, replay and continuation

Implement `StrategyStateProtocol` (`strategy_state_version`, `capture_state`,
`restore_state`) for every piece of memory a decision reads. Then:

* a seeded run is reproduced exactly -- `lifecycle.digest_run(result).result_id`
  is the same in this process and in a fresh interpreter;
* a replay equals the backtest, and a replay paused at any boundary -- with
  information, rates or settlements still to come -- written to JSON and
  restored with fresh objects resumes into the same result; the payload records
  the schedule's digest, and restoring it with another schedule, or none, is
  refused;
* a backtest stopped at any record, written to JSON, restored with freshly built
  objects and continued with `ScheduleCursor.start(schedule, <timestamp of the
  last record taken>)` finishes byte-identical: what remains is derived from
  that record, so nothing is applied twice or lost;
* since v4.3 (ADR-0053) the continuation is held to the schedule the run was
  given, which its record does not name. Checkpoint the chain with
  `checkpoint(state, previous, schedule=cursor.binding)`, and
  `restore_checkpoints(chain, objects, schedule_binding=schedule.binding)`
  refuses another schedule, or none, before anything is restored. For a bare
  snapshot, keep `backtesting.payload_provenance(payload, schedule=schedule)`
  beside it and continue with
  `ScheduleCursor.start(schedule, after, expected=provenance.schedule)`, which
  refuses another schedule before applying anything.

For lineage, `lifecycle.manifest_for_run(..., schedule=schedule)` checks the
schedule holds the run's deliveries and records its digest in the manifest's
identity. `backtesting.run_provenance(result, schedule=schedule)` records, beside
the run, the effective schedule's binding and the registry it held;
`verify_provenance` says how far a check went -- `VERIFIED`, `DECLARED`,
`UNRECORDED` or `NONE_GIVEN`, never more -- and
`manifest_for_run(..., provenance=provenance)` refuses a manifest the
provenance contradicts. Provenance is tamper-evident, not substitution-proof:
only a rerun detects a consistent forgery.

### Searching over candidates: the trial ledger (v4.3)

`docs/EXPERIMENTS.md` is the guide; this is its summary.

A search over configurations measures the search as much as the strategy, so
v4.3 records the population a statistic is given (ADR-0072).
`alphalab.lifecycle.experiments` is that record.

* **The specification.** An `ExperimentSpec` states everything a trial turns
  on, with no defaults: the hypothesis, the strategy's fingerprint, the
  configuration type every candidate is typed as, the `ParameterSpace`, the
  dataset's identity, the schedule's binding, the registry's digest, the
  execution assumptions, the capture, the retention, the validation design and
  the seed.
* **The runner.** A runner builds one trial's inputs from its typed
  configuration. It is registered by name in a `RunnerRegistry`, and a name is
  looked up, never resolved to code.
* **The run.** `run_experiment(spec, registry, name, TrialLedger(store),
  SequentialExecutor())` runs every trial the ledger has no record of. It holds
  each trial's inputs to the specification, and captures each run
  (`backtesting.run_captured`, ADR-0055).
* **Where trials run.** The executor decides, and the record is the same under
  each:
  * `SequentialExecutor`, in this process;
  * `SpawnExecutor`, trials in spawned interpreters that refuse the network
    before they import the researcher's code: a fresh one per trial, or one per
    worker for many trials, as `trials_per_worker` says;
  * `ClusterExecutor`, each trial as a job on a `cloud_research` cluster,
    placed by the cluster's scheduler or a `cluster_scheduler` policy, in the
    same worker.

  Neither spawned executor is a sandbox: isolating untrusted code is the
  host's (`SECURITY.md`).
* **Candidates from the research assistant.**
  `research_assistant.candidate_space(generate_candidates(...))` is the space
  of exactly the candidates generated, so the experiment runs one trial per
  candidate, in the assistant's order.
* **The tracker.** A tracker run cites its experiment by tag:
  `start_run(..., tags=experiment_tags(spec))`, read back by `tracked_runs`.
* **Outcomes.** Every trial ends `COMPLETED`, `INSOLVENT`, `STRATEGY_FAILED`,
  `REFUSED` or `FAILED`, and is counted (`LedgerCount`); an interruption leaves
  nothing, and a resume runs it again. A record holds digests and the series'
  identity, never the run's result. A trial that runs again and leaves another
  record is refused as nondeterminism.
* **The lockbox.** A `Lockbox` holds the end of the data back from every trial.
  `read_lockbox` evaluates one candidate over it once; a second read is a child
  experiment's that states why.
* **Statistics.** `lifecycle.selection.assess_captures` measures captured trials
  directly (ADR-0054). The experiment's completed trials form the matrix its
  `matrix_id` names.

## 8. Boundaries

* AlphaLab ships no data, no vendor client, no broker adapter, no holiday
  calendar and no FX rates; each is the host's (`docs/INTEGRATION.md`).
* Strategy code runs in the caller's process with the caller's privileges. A
  hosted application running other people's strategies isolates them itself.
* No text-to-sentiment model, no LLM and no network access are in the engine.
* FX rates are inputs the host supplies; the engine converts with them and
  never invents one.
* A backtest routes among the venues it declares, each with its own costs, fills, book and
  outages, and by the router it is given (ADR-0061; `docs/EXECUTION_REALISM.md`). What venues a market has, and
  what each charges, is yours to state.
* Depth reaches only a strategy subscribed to `depth` that defines `on_depth`
  (ADR-0070). Passive fills are decided by a queue model only when one is given
  (`queue=PriceTimeQueue()`, FUT-011): it reads the top of the book, the depth a
  book displays and signed prints. Pro-rata allocation, declared hidden
  liquidity and a declared fill probability are models of their own
  (`docs/MICROSTRUCTURE.md`).

See [`docs/audit/STRATEGY_RESEARCH_TO_PRODUCTION_GAPS.md`](audit/STRATEGY_RESEARCH_TO_PRODUCTION_GAPS.md)
for what each strategy family needs and where it stands.
