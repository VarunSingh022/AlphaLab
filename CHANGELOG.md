# Changelog

All notable changes to AlphaLab are documented in this file.

This project follows the principles of
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and adheres to Semantic Versioning.

Each entry below is the record of the release it names, written at that release.
Statements inside an entry are scoped to it: where an entry says a capability is
absent or deferred, that is what was true *then*, and a later entry says what
changed. The current state of the project is in `README.md`, `ROADMAP.md` and
`nowandfuture.md`.

---

# [4.5.0] - Unreleased

**In development on `work/v4.5.0-development`; not released.** The v4.5.0 programme
examines the engine from its code rather than from its own inventory, asks what a
researcher anywhere in the world would need of it, runs thirty-five strategy experiments
through it over five iterations each, corrects what they find and holds every document
to what the engine does. Its record is `docs/work/v4.5.0/`. Additive on the v4.4
contract: every v4.2.1, v4.3.0 and v4.4.0 call, payload and identity stays as it was
unless an entry below says it was wrong.

## Added

- **A contract worth no multiple of its price** (ADR-0102, V45-F12). A bond future quoted
  as 100 less its yield is worth what the exchange's formula says, and an inverse perpetual a
  sum of dollars in coins. `InstrumentEconomics` takes `value`, a `ContractValue`:
  `YieldQuotedBond` and `YieldQuotedBill`, held to the tables ASX publishes, and `InverseValue`.
  Such a contract trades through every driver, to the variation margin the clearing house
  states: 12,740.40 on ten ten-year contracts from 95.500 to 95.350.
  - `InstrumentEconomics.worth(price)` is what a unit is worth and `size(price)` how large it is.
    Margin, funding, limits, budgets and costs are of the second.
  - A record or a book that states one is written at the instrument snapshot's version 6 and the
    portfolio's version 7; every other is written as v4.4 wrote it.
  - A `ContractValue` of a caller's own runs, and is refused where the run is saved.
- **An order charged as its market and its broker state it** (ADR-0103, V45-F06, V45-F07). A
  minimum of 100 on an order that filled three times was 300, since a model of a fill cannot know
  the order. A `ChargeSchedule` states each `Charge` by name: a fraction of the value, an amount a
  unit, an amount for the order, or a fraction of other charges. Its rates change on a date or with
  size, it has a least and a most, and it is rounded as its market rounds it. A fill pays what it
  adds to the order's charge, so whatever is taken once is taken once.
  - `ChargeSchedule.costs(spread=, slippage=, impact=)` is the `ExecutionCostModel` that takes
    them. One that would ask the schedule for some of its charges and not others is refused.
  - `charges_paid(run.pipeline)` itemizes every fill of a run afterwards, by commission, fees and
    tax and by each charge's name (`FillCharges`), and holds the sum to what the book was charged.
  - AlphaLab still ships no rate of any market.
- **A liquidity cap for the whole run** (ADR-0104, V45-F10). `LiquidityCappedFill` said it capped
  the participant, and gave each order the whole share: a remainder and a new order took a fifth
  of a bar under a cap of a tenth. `SharedLiquidityCap` is the participant's, however many
  orders, plans or venues it has, across a pause and a restore. `conservative_execution` takes
  `shared`, and `ExecutionAssumptions.liquidity_cap` says whose a run's cap was. The two released
  policies are each order's, as they were, so a saved run goes on as it began, and their words
  now say so. `LiquidityContext` takes `taken`, for a policy of a caller's own that says it
  shares, and `ExecutionState` keeps it.
- **What a venue lets an order do** (ADR-0105). Each is stated where the rule is, dated where the
  rule is, and an instrument that states none trades as it did.
  - **An odd remainder may be sold** (V45-F04). `LotSpecification` takes `closes_remainder`: of 130
    shares in lots of 100, the 30 that a bonus issue left could never be sold, and are now, whole
    or with the rest. `admits_sale`, `largest_sale` and `least_sale` say what a venue takes.
  - **Shares bought today are sold from the day the market says** (V45-F05). `InstrumentRecord` takes
    `resale`, a `SettlementRule`: mainland China's shares from the next trading day, holidays
    counted. What was held before stays saleable, and `context.portfolio.sellable(asset_id)`
    (`ResaleViewProtocol`) says how much that is.
  - **A price limit may lock** (V45-F11). `PriceBand` and `ReferenceBand` take `locks`: a purchase at
    the limit up, and a sale at the limit down, wait until someone trades with them, a margin
    call's own sale included.
  - **A short sale's price is tested** (V45-F26). `ShortSaleTest`, with `ShortSalePrice.ABOVE_BID` for
    Regulation SHO's Rule 201 and `AT_ASK` for Hong Kong's tick rule, is declared in
    `TradingControls` or delivered during a run. `context.universe.short_sale_price(asset_id)`
    (`ShortSaleViewProtocol`) says what is in force.
  - **An instrument has limits of its own** (V45-F27). `RiskLimits` takes `instruments`, an
    `InstrumentLimit` each: the largest order and the largest position, in units or in money. A
    forced sale is divided into orders the instrument takes.
  - A registry that states one is written at the instrument snapshot's version 6, and a run limited
    by one, or told of one, at the pipeline's version 11. A run's stated venue conditions name them.
  - `ShortSaleTest` and `ShortSalePrice` are exported from `alphalab.instrument`.
  - `DeliveredControl` carries a `ShortSaleTest` as it does a halt; `InstrumentRegistry.resold` names
    the instruments that hold back what was bought, and `InstrumentRegistryRecord` writes `resale`.
- **Terms that change on the day they changed** (ADR-0107, V45-F08). United States shares settled in
  two days until 27 May 2024 and in one from the 28th, and a record said one or the other for the
  whole of a run. `InstrumentRecord` takes `revisions`, a `TermsRevision` for each change of its
  tick, lot, least order, settlement, margin or resale. A run takes each up at its instant, on every
  driver and across a pause, and a strategy is shown the terms in effect and none to come.
  - `InstrumentRecord.as_of(at)` and `InstrumentRegistry.in_effect(at)` are either as its terms
    stood; `InstrumentRegistry.revised` names what has any, and `InstrumentRegistryRecord` writes
    them. `InstrumentEconomics.books_as` says that a lot may change under an open position.
  - `MarketCalendar` takes `later_weeks`, for a trading week that moved, and `calendar_from_pack`
    reads one. `settlement_terms_from_pack` reads a cycle that changes.
- **A dividend earned on one day and paid on another** (ADR-0108, V45-F09). `ScheduledDistribution`
  takes `paid_at`, until when it is part of what the account is worth and can buy nothing, and
  `withholding`, the tax a long is not paid and a short's lender is still owed. `apply_cash_flow`
  takes `pays_at` and `withheld`, on `RunEngine`, `ExecutionPipeline` and `PortfolioEngine`.
- **Strategies that tell each other things** (ADR-0109, V45-F13). An intent of
  `IntentKind.PUBLISH` is heard by every other strategy of the run subscribed to
  `observations:<topic>`, in the same instant, as a `Publication`. A regime, a forecast and the
  budget made of them can be three strategies, and a run saved between goes on as it would have.
  `PublishRefused` records two that would only ever answer each other.
- **A timer of a strategy's own** (ADR-0109, V45-F14). An intent of `IntentKind.WAKE` fires
  `on_timer` that many seconds later, whether or not the market shows anything then, on every
  driver and after a restore. `ExecutionState` keeps each `Wake` that waits. `RunEngine.wake_due`
  and `LiveSession.wake_due` fire what is due for a host whose market is quiet.
- **A package at a net price** (ADR-0110, V45-F25). A package intent may be a limit order: filled
  whole when it comes to its limit or better, spread, slippage and impact in the price and
  multipliers counted, and resting until then. It could only be a market order.
- **A holder converts what it holds** (ADR-0111, V45-F32). `InstrumentRecord` and `TermsRevision`
  take `conversion`, a `ConversionTerms` of `ConversionComponent`s: a convertible bond's shares, a
  receipt's share, a fund's basket and cash, with fees, a window, a least number and a day the
  proceeds arrive. An intent of `IntentKind.CONVERT` turns a strategy's own units into them at what
  they cost, covering a short of them, or makes units where the terms go both ways.
  `ConversionRefused` records one that cannot be done, and nothing moves. A split of what an
  instrument is converted into is refused until its terms say what it is converted into after.
- **An option on what may be worth less than nothing** (ADR-0112, V45-F21). `normal_price`,
  `normal_value`, `normal_greeks` and `implied_normal_volatility` are Bachelier's model, by a
  volatility in units of price (`NORMAL_BACHELIER`, `PricingModel.BACHELIER`). `OptionContract` and
  `OptionTerms` take `allows_negative_prices`, with which a strike may be zero or less; the
  lognormal models refuse one and name the model that does not.
- **Any payoff of a path** (ADR-0112, V45-F22). `monte_carlo_price` takes a `PathPayoff`: an
  `AveragePayoff` (`AverageOf`), a `DigitalPayoff`, a `LookbackPayoff`, or an object of the caller's
  own with `pays(path)` and `canonical()`. European and barrier prices are what they were, to the bit.
- **Interest that is simple, and interest compounded daily** (ADR-0112, V45-F28).
  `Compounding.SIMPLE` and `Compounding.DAILY`, for a zero rate and a discount factor.
- **A swap of any two legs** (ADR-0113, V45-F19). `TwoLegSwapTerms` is two `SwapSide`s, each a
  currency and a leg: a basis swap, or a cross-currency swap with its notionals exchanged
  (`PrincipalExchange`) and one of them set again each period at the day's exchange rate
  (`FxReset`). `value_two_leg_swap` values it and a run books each side in its own currency, its
  principal as `CashFlowKind.PRINCIPAL` and `TransactionType.PRINCIPAL`.
  - `FixedLeg` and `FloatingLeg` take `notionals`, a notional of each period's own, for a swap that
    amortises. `CouponPeriod` says what each period is on, and `period_notional` reads it.
- **A broken first or last period** (ADR-0113, V45-F20). `LegSchedule` takes `stub`, a
  `StubPlacement`, and an instrument's length may then be in days. `FloatingLeg` takes `stub_rate`, a
  `StubRate`: what a term index's leg pays for it, read between two fixings or stated. Fourteen
  months of six-month periods was refused. `regular_schedule` takes `stub`, and `placed_schedule`
  says which period is broken (`PlacedSchedule`).
- **Caps, floors and swaptions** (ADR-0113, V45-F33). `CapFloorTerms` (`RateOption`) is held and pays by
  each fixing. `value_cap_floor` and `value_swaption` take a `RateOptionModel`: `LognormalRate`,
  `NormalRate`, or one of the caller's. A swaption in a run is an option on the swap's record struck at
  nothing. `RatesTerms` and `CouponTerms` name the new terms.
- **A contract on realized variance** (ADR-0114, V45-F34). `realized_variance` counts by a stated
  `VarianceConvention`; `fair_variance` reads what a `TotalVarianceSmile` implies between stated wings,
  and `strip_variance` what a venue's listed strikes do, each a `FairVariance`; and
  `variance_swap_value` is the two together on any day. In a run a variance swap is a forward on what
  is realized, delivered at its strike.
- **Networks that are filed and traded** (ADR-0115, V45-F16). `DenseNetwork` and
  `RecurrentNetwork` are models as the ridge and the trees are, with no framework installed: they
  state every choice, are fitted on features set to one scale (`NetworkFit`) for a `NetworkTask`,
  and are their captured bytes (`DENSE_NETWORK_KIND`, `RECURRENT_NETWORK_KIND`). `windowed` and
  `window_names` make rows that are windows, and `ModelSignal` takes `steps`, for a model that
  reads one.
- **What a run is paid, from the file that says so** (ADR-0116, V45-F29).
  `alphalab.backtesting.read_dated` reads a table of dividends, splits, exchange rates, funding,
  borrow or fixings into the schedule's own records, by the columns the caller states
  (`DistributionColumns`, `SplitColumns`, `FxRateColumns`, `FundingRateColumns`, `BorrowColumns`,
  `FixingColumns`, or a `DatedColumns` of the caller's own). A row that is none is refused by its
  line. `DatedInputs` has the table's version, which a run's provenance cites
  (`DATED_TABLE_SCHEME`). Dates are read by a `DatedReading`, which `TimestampReading` is.
- **Bonds that begin or end in the middle** (V45-F17, V45-F38). `Bond` takes `first_coupon`, for
  a long first period, and `end_of_month`, for coupons on each month's last day.
- **A commission model that reads the whole fill** (ADR-0102). `ContextCommissionModel` is asked
  `commission(context, cash_base)`; one written for v4.4 is asked what it was.
  `ExecutionCostModel.in_money` is what a whole fill costs, in one currency.
- **Contracts at a paper venue** (V45-F30). `PaperBroker` takes `economics`, by symbol, and books
  an option at its multiple and a future at none of its notional. A symbol it is not told of is a
  share, as every symbol was.
- **Weekly contracts beside a month's others** (V45-F37). `FutureContract` takes `series`, which
  its symbol ends with, and `future_contract_from_spec` passes one on.
- **A strategy's state kept with its types** (ADR-0117, V45-F48). A run is saved as text, and a
  strategy that kept a price was given back a string: it ran a whole backtest and failed on the
  first bar after a restart. `KeepsState` keeps the attributes a strategy names in `KEEPS`, each as
  what it is, and refuses what cannot be kept when the run is saved. The typed form keeps a `deque`.
- **What an order does to an auction** (ADR-0120, V45-F54). `AuctionImpact` states what size costs
  in trading and what it costs in the open and the close. Without it an order in an auction pays the
  auction's price whatever its size, as it did.
- **Construction that knows a tax on one side** (ADR-0121, V45-F56). `LinearCosts` takes
  `sale_rates`, where a sale does not cost what a purchase does.
- **A right used for its price** (ADR-0111, V45-F55). `ConversionTerms` takes `paid_per_unit`, what a
  holder pays to turn a right into its share or a warrant into what it is for. It is part of what the
  share cost.
- **Which limit refused an order** (ADR-0098, V45-F53). `OrderEvent.breached` and
  `OrderNews.breached` name each limit a refused request would have passed, what it came to and what
  is allowed, for an order, a package and one asked for in answer to a fill.
- **News that says which request it answers** (ADR-0125, V45-F65). `Intent` takes a `tag`, what the
  strategy calls the request, and every piece of news of it has the tag in `tags`: `OrderEvent`,
  `FillEvent`, `ChildFillReceived`, and the order's `OrderShare` in `context.orders`. A strategy with
  two orders in an instrument could not tell which had filled. An `OrderRequest`'s
  `StrategyContribution`s and a `DeclinedIntent` carry them, and an allocation that holds one is
  written at its version 5.
- **An order that says how it is worked** (ADR-0126, V45-F67). `ExecutionPlan` takes `by_name`, and
  `OrderTerms` an `algorithm`, one of its names. A plan that only names works the orders that name
  one, and every other meets the market (`ExecutionRouting.NAMED`): under any plan, no strategy of
  the run could place a stop, an order for an auction, one good at once, or a package.
- **Limits that count currency deals** (ADR-0123, V45-F63). `RiskLimits` takes `currencies`, a
  `CurrencyLimit` each: the most an account may have of a currency or owe of it, its balance, its
  holdings and its open deals together. `check_currencies` asks it, of a `CurrencyExposure`.
  `RiskProjection` and `project` take `dealt`, a pair's open deals, which an instrument's own limit
  counts.
- **Credit in both of a pair's currencies** (ADR-0124, V45-F64). `FxTerms` takes `other_line`, and
  `line_in` says what either is. A book that trades a pair both ways could state a line for one side.
- **A short sold on margin** (ADR-0122, V45-F59). `MarginTerms` takes `sale_on_margin`. A short committed
  its whole value whatever its terms, so a spread of two notes on margin could hold its long leg
  and not its short one.
- **A contract that ends before its day** (ADR-0107, V45-F61). `TermsRevision` takes `last_trade_at`: a
  protection that ends with a default, a note redeemed early. The record had to say so from the start,
  where a strategy reads it.
- **An account judged once its instant is whole** (ADR-0127, V45-F68, V45-F84). `ExecutionPipelineConfig` takes
  `judged_at`, a `JudgedAt`. A run is handed the records of one instant one at a time, and judged the account after
  each: a spread whose short leg was read first showed a loss nobody had made, and was called for it.
  `WHOLE_INSTANT` waits for all of them, and marks at the market what the instant's orders filled. `RiskState` says
  whether an instant is still open.
- **What answers for margin** (ADR-0128, V45-F69, V45-F77). A `haircut` in `MarginTerms` may be one: gas in a cavern is no
  collateral. `Account` takes `haircuts`, the part of its cash in another currency that answers for nothing.
- **Commodities** (ADR-0128, V45-F70). `AssetType.COMMODITY` is what is owned outright by the unit it is counted in.
  `BrokerAssetClass`, another name for the same type, has it too.
- **A margin model or a contract value of your own, saved** (ADR-0129, V45-F72). A run under one could not be
  saved, so it went through no driver that saves. It is written by its type and what it says of itself, and supplied
  again: `SuppliedMarginModel`, `SuppliedContractValue`, and `supplied` on `instrument.snapshot.restore`.
- **The largest order a venue takes** (ADR-0130, V45-F75). `LotSpecification` takes `maximum_quantity`, and what is
  asked for beyond it goes in several orders, each charged as one. `AlgorithmTerms` takes `largest_child`.
- **Where an episode may begin** (ADR-0131, V45-F78). `EpisodeSpec` takes `starts`: each day's open, for an agent
  that has until the close.
- **What becomes of a failed strategy's book** (ADR-0132, V45-F79). `ExecutionPipelineConfig` takes `on_failure`, an
  `OnFailure`. `CLOSE` withdraws its orders and closes what it holds. Left alone, as before, both stay.
- **What each strategy has made** (ADR-0134, V45-F82). `CapitalBudget` takes `keep_results`. `RunEngine.strategy_results`
  gives a `StrategyResult` for each, `context.results` a strategy its own (`ResultsProtocol`, `NoResults`,
  `ResultsView`), and the one that divides the capital each member's: `StrategyContext` has the field. `AllocationState`
  holds it, as `strategy_results`, and `AllocationSnapshot` with it. The report's `pnl_by_strategy` states what the account realized and by whose orders, and says
  so now.
- **Two schedules as one run's** (ADR-0137, V45-F88). `RunSchedule.with_schedule`.
- **A package at a venue** (ADR-0138, V45-F100). A run whose orders a venue fills refused every package, so a
  strategy that trades spreads stopped trading the day it went live. `ExecutionPipelineConfig` takes
  `packages_at_venue`, a `PackagesAtVenue`. `WHOLE` sends one as one order, a `BrokerPackage`, by an adapter that
  is a `PackageBroker`: a `BrokerProtocol` with `submit_package` beside the rest. `AS_LEGS` sends each leg as an
  order of its own, if each may be sent alone. `REFUSED`, the default, is what it was. A `LiveSession` refuses an
  adapter that cannot trade one; `route_package` and its `PackageRoutingResult` are the routing by itself, and
  `RoutingRefusal.LEG_OF_A_PACKAGE` keeps a leg from going alone. `PaperPackageBroker` is the reference, a class of
  its own, so an adapter built on `PaperBroker` is not taken for one that trades packages.
- **A package withdrawn by its label** (ADR-0138, V45-F101). One waiting for its price (ADR-0110) could not be
  taken back. A `CANCEL` whose `instrument` is its label withdraws every leg of every package the strategy alone
  has under it, and `metadata["order"]` names one by its `package_id`.
- **An order worked in a session by the algorithm it names** (ADR-0140, V45-F111). A strategy that named its algorithm
  (ADR-0126) was refused by every live session. `ExecutionPipelineConfig.host_algorithms` names those its host works
  orders by: one that names it is held for the host and never sent whole, and `LiveRunState.held_orders` has it.
- **What a lab run may commit** (V45-F99). `lab.run_config` lets a run's orders commit its cash and no more.
  `lab.with_capital` says how much, for an account that trades contracts on margin.
- **A filter that reads what there is** (ADR-0136, V45-F86). `kalman_filter` takes `None` for a value not observed.
- **A swap on a function of variance** (ADR-0114, V45-F74). `capped_variance_value` and `volatility_swap_value`.
- **Strategy experiments** (`tests/experiments`, `docs/work/v4.5.0/STRATEGIES.md`). Ideas taken
  through five iterations each, whose every figure is measured by a run and held by the suite.

## Changed

- **Contracts of less than a whole unit** (V45-F31). The `multiplier` of a `FutureContract` and an
  `OptionContract` is an `int` or a `Decimal`: a micro bitcoin future is a tenth of a coin.
- **What measures execution, capacity and stress takes an instrument's economics** (ADR-0102,
  V45-F03): `OrderExecution`, `RouteRequest`, `AssetLiquidity`, `ScenarioExposure` and
  `from_positions`. `itemized` takes a multiplier. Without them each reads a share, as it did.
- `CostContext` and `OrderInstruction` say what a unit is worth, and what the order had filled
  before the fill and what that came to.
- **History before 1970** (V45-F24). Any finite instant is one a market can have shown something
  at, a strategy can trade at and a replay can start from, but for zero, which is what a stamp
  nobody set reads as. `is_valid_timestamp` says so.
- **Orders as fine as the instrument's lot** (V45-F23). A quantity is cut to a millionth or, where
  the lot is finer, as finely as the lot is written: 0.00012345 of a bitcoin is no longer
  0.000123. A sizing model of a caller's own that defines `uncut` is asked it
  (`alphalab.allocation.sizing.UncutSizingModel`).
- **Names that nothing uses say so** (V45-F15). Nine protocols nothing accepts, ten exceptions
  nothing raises, six events nothing emits and one enumeration nothing reads keep their names, which
  the 4.x contract holds, and each now names what to use instead. A test finds them in the source.
- A class that writes itself and reads itself back may be a strategy's setting whatever its
  fields hold, when it gives back what it was given (`alphalab.strategy.configuration`).

## Fixed

- **A run stopped when a fill came to more than the cash** (ADR-0118, V45-F49). A million placed at
  100 that met an open of 101 raised `InsufficientFundsError` and ended the run, a backtest or a paper
  session alike, with nothing bought. The order ends, its strategy is told why, and the run goes on;
  a package ends whole, and an algorithm's child by itself. What a venue reports is booked whatever
  the cash, as it was.
- **What a run says it assumed left out how its account was valued** (V45-F91). `ExecutionAssumptions` states that the
  account was judged once an instant was whole, and what of its currencies answered for no margin, where a run says so:
  two experiments that differed in it had one identity. `valuation` says in words which a result was measured by.
- **An order good until an instant reached its venue without the instant** (ADR-0140, V45-F108), and worked on after it.
  `BrokerOrder` has `expire_at`, which an adapter gives to its venue, and `venue`, which an order's strategy may have
  named and whoever it was sent to was not told (V45-F110). A mirror of an order with either is written at version 4 of
  the broker's format.
- **An amendment that moved an order's end was passed over** (ADR-0140, V45-F109), in a backtest as at a venue. It moves
  it; a venue is not asked for another end, and the strategy is told so.
- **A session exercised options its broker was never asked to** (ADR-0139, V45-F107). A strategy's `EXERCISE` in a live
  session turned its calls into shares in AlphaLab's book, and paid for them, while the account still held the calls. It
  is refused there, as a `CONVERT` is, with whose, of what and how many. The host instructs the broker and books what was
  done by `LiveSession.exercise` or `LiveSession.apply_exchange`. `RunEngine.exercise` and `ExecutionPipeline.exercise`
  take `part`, whose contracts they were. **A session that let its run book an exercise now books it itself.**
- **A hedged pair was refused by a limit on net exposure it keeps to** (ADR-0106, V45-F106). The first leg of a package
  was judged without the legs after it, so 10,000 bought beside 10,000 sold was refused under any net limit below
  10,000. The limit reads what the whole package comes to. `RiskEngine.evaluate` and `project` take `beside`.
- **What a strategy placed at the close of an instant it was not told of** (ADR-0138, V45-F103). A package or an
  amendment from `on_slice`, `on_timer` or `on_observation` was placed in silence unless an ordinary order was asked
  for beside it, so its strategy never learned its name. It is told of in `on_order`, as from any other hook. A
  strategy that defines `on_order` and asks for either there hears once more than it did.
- **A run saved with a priced package waiting told v4.4 it could go on with it** (ADR-0138, V45-F102), which would have
  filled it at any price. It is written at pipeline version 11.
- **A search was refused at its end for a reason that was not its own** (V45-F105). Trials that hold a perpetual on
  different days are read at different instants under `EVERY_INSTANT`. The refusal says so, and names the grids that
  are the same for every trial.
- **A guide promised word of every order's end** (V45-F104). A strategy's own cancel, in a run that fills its own
  orders, takes effect at once and is not told of; at a venue it is. The guide and `OrderEvent` say so, and to read
  `context.orders`, which answers alike in both.
- **A run under an object that holds itself could not be saved** (V45-F93). `describe` raised `RecursionError` of a
  margin model that knew the book it was of. It writes `...` where one comes round.
- **A long session kept every refusal it ever made** (V45-F98). `RetentionPolicy.refusals` bounds what the strategies'
  log keeps of the requests the run did not carry out, which no bound reached: a strategy whose cancels are refused at
  every quote grew it, and every checkpoint, without end. `RuntimeState.refusals_dropped` counts those let go. A policy
  that does not state it keeps them, as it did.
- **A venue down for a moment ended a live stream, and so did one bad message** (V45-F97). `StreamingSource` gave up at
  the first refused reconnection, whatever `max_reconnects` said; it now tries until the budget is spent or it is
  stopped. A quote with a size of `NaN`, or a message no JSON reader can hold, is counted in `stats.malformed` and the
  stream goes on, where it raised.
- **A stream lost prices to a pause, and waited on a silent peer without end** (V45-F96). `WebSocketConnection` took
  a frame's header before its payload had come, so a pause between them lost it; it waited inside a frame past every
  deadline; and it dropped what a server sent with its answer to the handshake. A frame is taken once the whole of it
  is there. A message in parts is held to sixteen megabytes, as one frame is, and the handshake to its limit as a
  whole. What the client says of an address leaves out its user and its query, where a key travels.
- **A stray quotation mark in a file swallowed every row after it** (V45-F95). The rest of the file was read as one
  cell, and where that cell was a note nothing said so. Such a file is refused by the line the cell begins on; a row
  the `csv` module cannot read is refused the same way, where its own error escaped; and a row is now reported at its
  line of the file when a cell before it ran over several.
- **A damaged save was refused under another name than the restore's** (V45-F94): an order said to be working that is
  none of them, a subscription to no topic, an algorithm of no slices, news of an order without its `refused`, which
  was a bare `KeyError`. Each is a `StateDecodeError`, or the OMS's or the broker's own decode error, as `restore`
  says. Every field of the eighteen runs v4.5 froze is damaged twenty ways and read and restored.
- **What one strategy sold another, neither had** (ADR-0133, V45-F80). Two that asked for the same amount against each
  other came to no order, and neither's own position changed: one that trades to a target asked again at every
  record. Each has what it asked for now, at the account's last price, and is told (`StrategiesCrossed`). A run in which
  it happened has another result than it had.
- **A seller at a limit waited with the buyer** (ADR-0133, V45-F81). A buyer and a seller who named one limit were one
  order for the difference. They are two.
- **A strategy could ask in another's name** (ADR-0135, V45-F85). Its orders were counted against the other's ceiling, or
  against none, and it could cancel another's orders or divide the account's capital. It is stopped now, and nothing
  it asked for with it is done.
- **What strategies held against each other outlived its expiry** (ADR-0134, V45-F83). Where the account holds none of an
  instrument and two strategies do, an option's expiry, a merger and a delivery reached neither. They reach both.
- **A linear program gave up within a step of its answer** (ADR-0063, V45-F71). 21 of 628 storage plans ended
  `NUMERICAL_FAILURE`. Each is solved, to the same certificate.
- **A margin call waited for a market that was shut** (ADR-0097, V45-F73) while another was open. An order waiting
  out a week's holiday put the call off for all of it. What can trade is sold first.
- **What an account owns in a coin was rounded to cents** (V45-F76). The rates a schedule makes rounded to the ISO units of
  a currency, whatever the account's own said, and a currency ISO does not list stopped the run.
  `RunSchedule.rates_through`, `ScheduleCursor.start`, `FxFeed.initialize` and the feed's `restore` take
  `currency_units`.
- **A target sold what had not arrived** (ADR-0105, V45-F87). `context.portfolio.sellable` counted units an exchange
  owed, and the sale was refused whole. It sells what has been delivered.
- **A run that ended owing more than it had was lost** (V45-F89). Its report raised on a total return below -1, a
  limitation stated since v4.2 (LIM-008): whoever did not turn analytics off beforehand lost the run.
- **A run taken up again could have another name** (V45-F90). Strategies were written in the order each first traded, which
  a saved run does not keep. They are written by name. A run of several strategies in which a contract they held was settled
  may have another `result_id` than v4.4 gave it, with the same figures.
- **A limit on a pair did not count the pair's open deals** (ADR-0123, V45-F63). `InstrumentLimit` read
  positions, and a deal leaves none: under a limit of four million, ten forwards of three million were
  dealt, four of them open at once.
- **A published rate that no deal needed stopped the run** (V45-F62). A schedule's fixing for a day on which
  no open forward fixed was refused, so whoever supplied a source's rates had to know which months a
  strategy would deal in. It does nothing now. `ExecutionPipeline.fix_ndf` and `RunEngine.fix_ndf` take
  `needed`, which a host's call still says it is.
- **An indexed note was asked for its final index whenever it was held** (V45-F60). `rates_payments` refused a
  window that ended years before the note did for want of the print it is redeemed by.
- **A book of trades abroad slowed with every trade that waited to settle** (V45-F66). Each was converted again at
  every record. With four hundred shares dealt in yen each day a record took 0.83 ms, and takes 0.35, as
  it does with a hundred. Thousands of currency deals waiting at once cost the square of their number.
- **A merger for shares could not be traded to its end** (ADR-0119, V45-F52). Shares an issuer's
  exchange delivered to an account short of them stopped the run. They cover the short, at the cost
  they carry. `PortfolioEngine.apply_exchange` takes `covers`.
- **An account that may not be short could buy a currency and never sell it** (ADR-0118, V45-F50).
  Such a sale is held to the cash there is of it. `AllocationEngine.allocate` takes `exchanged`.
- **An execution algorithm whose slices are as long as its bars filled nothing** (V45-F51). Its
  children expired at the bar's close before the bar was read. Four daily slices over daily bars
  fill.
- **One rebalance in ninety had no answer when it charged its costs** (ADR-0121, V45-F57). Where a
  book holds nothing of an asset, or all it may, more than one set of prices certifies an answer, and
  construction ended `NUMERICAL_FAILURE`. Such a corner is settled by a certified linear program.
  Every problem that had an answer has the same one, to the last bit.
- **A run saved after a holding left by no trade could not be read back** (V45-F58): one exchanged by
  its issuer or delisted before the market had priced it. It is saved without the mark it waited
  for, and a save that v4.4 wrote and could not read is read.
- **No option could settle against a price below zero** (ADR-0112, V45-F46). A put struck at 5 on
  crude oil that settled at -37.63 was worth 42.63, and the value it expired against was refused.
  `Exercise`, `Assignment` and `OptionExpiry` take one, and a run settles by it where the
  deliverable's economics or the option's terms say it may be there.
- **Yen counted as dollars refused a whole batch** (V45-F47). An order for an instrument in a
  currency the run does not settle was weighed against the budget at its own price before it was
  refused for its currency: a thousand shares at 2,400 yen came to 2,400,000 dollars, and every other
  order of the batch was refused with it, as over the budget. It now commits nothing.
  `AllocationEngine.allocate` takes `unplaceable`.
- **A holding exchanged for a contract lost what it had cost** (ADR-0111, V45-F45). Shares that cost
  1,000 and were exchanged for a perpetual left the account 1,000 poorer: a contract whose gains
  are paid as they are made has no cost to carry. `apply_exchange` refuses it, either way.
- **A package was not asked what its orders are** (ADR-0106, V45-F40). A leg sold short shares that
  nobody had to lend, opened a position while the account was being called for margin, or sold units
  an exchange still owed. Each was refused as an order, and filled in a package.
- **A package's legs were judged as if the others were not there** (ADR-0106, V45-F41). Two legs of
  60,000 passed on an account of 100,000, and the run stopped at the fill; a limit of 100,000 on
  gross exposure let 120,000 through. Each leg is now judged on the book the legs before it leave,
  so a book that is fully invested can also go from one holding to another in a package that names
  the sale first, which was refused. What a run records of a package still approved is what it was.
- **A deployment specification's identity left out its sector, issuer and country limits** (V45-F42).
  One capped at a quarter in a sector and one not capped had the same identity, and a certificate for
  one stood for the other. One that states such a limit has another identity than v4.4 gave it, and
  is built again; any other keeps its own.
- **A payment smaller than a cent stopped the run** (ADR-0108, V45-F44). An hour's funding at a
  hundredth of a percent on twenty dollars of a perpetual is a fifth of a cent, and any run that
  scaled out of one ended there. What a run works out for a holding is booked when it is something
  once it is rounded.
- **An order worth less than its venue takes was placed** when it was asked for as a quantity, and
  refused as a target (ADR-0107, V45-F43). It is refused, at its limit where it has one.
- **An order that must trade at once stayed working** when the price it was reached at was beyond its
  venue's band (ADR-0105). It goes.
- **A proportional commission, fee or tax on a contract was of its price and not its worth**
  (V45-F01). Two hundredths of a percent of an index future at 5,000, worth 250,000, was 1.00 and
  is 50.00. Half of one percent on 100 London shares at 250 pence was 125.00 and is 1.25. A run
  that charged one is charged differently, and only there.
- **A proportional fee at a negative price stopped the run** (V45-F02). It is of the magnitude
  traded.
- **A venue chosen by cost, a shortfall, a capacity and a stress each mixed a price with a sum of
  money for a contract** (V45-F03). One index future bought two points above its decision for 2.50
  fell short by 102.50, not 4.50. `CheapestVenue` compares money.
- **A book of futures counted their notional as its equity** (V45-F35). A strategy sized by
  `AccountEquity` rebalanced on several times what the account held.
- **A bond's first coupon was a whole one whatever its issue date** (V45-F17), and had accrued
  since before the bond existed: 2.01 on the day of issue of one that pays 0.49 a month later.
  It is interest from the issue date, by the bond's day count, to the figures the United States
  Treasury publishes. A bond issued on one of its regular dates is what it was.
- **A series adjusted by ratio through a price at or below zero was accepted** (V45-F18): crude's
  roll from -37.63 to 20.43 turned an earlier 18.27 into -9.92. It is refused. One adjusted by
  difference stopped with a division by zero at a roll price of exactly zero, for a ratio it does
  not use (V45-F39).
- **A provider's multiplier was cut to a whole number** (V45-F31): 0.1 was refused as nothing and
  1.5 was taken for 1, by `future_contract_from_spec` and `option_contract_from_spec`.
- **Two strikes half a tick apart had one symbol** (V45-F36). `occ_symbol` rounded a strike to a
  thousandth, so a spread of EUR/USD options at 1.0800 and 1.0805 read one price for both legs. A
  finer strike now keeps its digits.
- **A chain took two contracts of one month under one symbol** (V45-F37), and would have spliced
  one from the other's bars. It refuses them.

---

# [4.4.0] - 2026-12-27

**The engine completed. What every release since v2.0 had left for later is built or
decided, the engine was searched for what it lacked over fifty-two families of strategy,
and every change is held to v4.3.0's own calls, payloads, results and tests. Additive on
the v4.3 contract: new behaviour starts when a caller asks for it.**

- **Contracts and currencies.** Credit default swaps and an index of them, total return
  swaps that reset, securities loans marked daily, structured notes on one name or
  several, barriers watched at every price (FUT-055, LIM-014). FX forwards valued before
  they settle and dealt on margin (LIM-017). A run's series in another currency (LIM-012).
  The conventions of overnight and term rates, and a linker's deflation floor (LIM-015,
  LIM-016).
- **Execution.** Orders filled through the displayed book, a place kept among the orders a
  feed records (LIM-018), and orders of which one trades (ADR-0099).
- **Strategies.** Every driver tells a strategy what a backtest does; a strategy hears what
  becomes of its orders, at a venue too; an account on margin; capital moved between
  strategies during a run; each order of an order-by-order feed (ADR-0095 to ADR-0100).
- **Time, settings and names.** Instants counted in whole nanoseconds (DAT-008), settings
  kept with their types (LIM-004), and a branch for a run that cannot repeat (ADR-0094).
- **Statistics and construction.** A normal distribution alike on every host (FUT-051), a
  hidden Markov model over several series (FUT-052), Johansen's small-sample correction
  (FUT-053), and portfolios within limits on turnover and volatility (LIM-002).
- **Records.** A paused replay captured (FUT-049), a record that names its schedule
  (FUT-047), and a manifest that leaves nothing out (FUT-042).
- **Corrections.** Over fifty faults that earlier releases shipped, each listed under
  *Fixed*. The figures of a run that met one are other than they were: performance reports
  of futures, perpetuals and books in two currencies, limit orders already within the
  market, brackets, margin calls, and live sessions among them.
- **Speed.** Every run path read 1.807 to 2.114 times M11's start on hosted Linux
  (benchmarks run 52082674755). The original objective, twice (FUT-054), was not achieved
  and is retired by the owner's decision (D-17).

The record: `docs/work/v4.4.0/REPORT.md`, `docs/work/v4.4.0/PROGRAMME.md` and this section.

## Added

- **A manifest that says all a run was produced from** (FUT-042, ADR-0052, W35).
  `lifecycle.manifest_with_provenance(result, dataset, fingerprint, engine, build=, schedule=)`
  makes a run's provenance and the manifest that cites it (`ManifestedRun`), which records the
  instrument registry the run held. Two runs under different terms never share one.
  `manifest_for_run` returns what it always has, so what is on file keeps its id.
- **A report of a run in several currencies, in one** (ADR-0101, W35).
  `BacktestResult.report_at(rates)`, and `RunEngine.report(state, rates)` for a session or a run
  stepped by hand, state the performance report in the account's currency at rates the caller
  gives, as `valuation_in` states the book. `evidence_from_backtest(..., rates=)` records it.
- **Every call a release accepted, held to by the next** (V44-F65, ADR-0101, W35).
  `docs/api/history/calls/` records how each public function and method can be called, and what
  each protocol asks of an implementation, from v4.3.0 on.
- **Each order of an order-by-order feed, read by a strategy** (ADR-0100, W34). `on_depth` is
  handed the depth record with the book it left, as `event.record`: which order was added,
  changed, withdrawn or traded with, and for how much. `context.market.feed_orders(asset_id)`
  is every order the feed has resting there, by its id (`OrderFeedViewProtocol`). A strategy
  was shown the total at each price, in which a cancel and a trade look the same. The record is
  a field of `DepthReceived` and `BookUpdated`. No result, payload or digest moves: a run keeps
  the book and not the record.
- **Orders that are alternatives: a target and a stop of which one trades** (ADR-0099, W34).
  `OrderTerms.limit(target, one_of="exit")` and `OrderTerms.stop(guard, one_of="exit")`:
  what one of a strategy's orders in an instrument fills is taken from the others that name
  the same, and one left with nothing is withdrawn, with the reason told in `on_order`.
  - *Within a bar* that reaches both, the one it opened at or beyond came first, and between
    two prices inside it the worse for the strategy: the stop. In a queue, a walked book, an
    auction or filled in parts, no more trades than one of them would.
  - *They count once* wherever what is working is counted: a long-only book, a target, a
    ceiling, the risk gate, margin, borrow, cash at the dearest, and `context.orders`. So a
    long-only account takes both exits of a bracket, which it declined.
  - *At a venue* the session asks for what a fill takes from the others, and
    `BrokerOrder.one_of` names the set for an adapter whose venue links orders itself. What
    such a venue has taken is not asked for again, whichever it tells of first.
  - *A cancel or an amendment may name one order* of several, by its id:
    `metadata={"order": share.order_id}`. A maker moves one bid of a ladder and the others
    keep their places in the queue; an entry is given up and the stop under what is held
    stays. A cancel withdrew every order a strategy had in the instrument, and an amendment
    was refused if there were two. One that names none is now of the order of its type and
    time in force: a stop is raised while its target stands.
  - `OrderTerms` has the field, and so do the default terms in the signatures of `Intent` and
    `OrderRequest`; `AllocationEngine.allocate` takes `alternatives` (`Alternative`,
    `SetOfAlternatives`). An execution plan and a package refuse one. A run that names none is
    unchanged to the byte; one is written at pipeline version 10 while an alternative works.
    Example 107.
- **A live session hears its venue, and a strategy what becomes of all it asks for**
  (ADR-0098, W34). A bracket, one order cancelling another and a quote moved after each
  trade ran in a backtest and not at a venue, where a strategy heard that its order was
  accepted and nothing after. The review's strategies now hear, ask for and trade the same
  at a stand-in venue as in the backtest that made its fills, restarted at every turn.
  - `LiveSession.advance(reports=)` and `apply_venue_events` take what an adapter normalizes,
    a `VenueEvent` for each message, in the venue's order. The mirror moves, and then the
    book: an order the venue ended is over, its capital free, and one it amended is the size
    it has there. `LiveStep.heard` says what was made of each (`HeardEvent`), and which are
    breaks.
  - *The strategies are told* at the end of the next record's step: `on_fill`, then
    `on_order` with where the order stands and the venue's own reason.
    `deliver_order_news` (`LiveSession`, `RunEngine`, `ExecutionPipeline`) tells them at once,
    for a market that is quiet.
  - *What they ask of an order there is sent.* A strategy's `CANCEL` and `AMEND` of an order
    at a venue were refused. `route_working_orders` now sends them, once each, before the new
    orders. An amendment is judged by allocation and risk first, and the book changes when
    the venue says that it did it.
  - *Both survive a restart.* What is still to be told and to be sent
    (`ExecutionState.untold` and `unsent`; `OrderNews`, `VenueAsk`) is in the pipeline's
    payload at version 10 when there is any, and only then.
  - `AllocationEngine.allocate(declined=)` says who asked for each thing it declines
    (`DeclinedIntent`), and `ExecutionPipeline.apply_amendment` takes in a venue's change to an
    order. Example 106.
- **What an account on margin may borrow, and what a strategy is told of it** (ADR-0097,
  W34). A holding bought on margin lends its value, less its haircut and what it requires.
  Once the cash falls short, that is what the next order on margin may commit and what a
  fill may be paid with, so a leveraged book can be built, added to and hedged in steps.
  - `context.risk_view.account_margin` is the `MarginPosition` the run calls margin on, at the
    instant of the hook: equity, both requirements, each position's part, and the new
    `excess` and `lent`. `context.risk_view.dealer_margin` is what each FX dealer requires and
    holds. Both are worked out when read. `MarginViewProtocol`, `RiskView` and `NoRiskView` have
    them, and `MarginHolding` gains `lent`.
  - `RiskEngine.evaluate` and `project` take `lent`: what an order charged its margin may
    commit beyond the cash. An order the cash covers is judged, and recorded, as it was.
  - Example 105 keeps such a book from ever being called.
- **Capital moved between a run's strategies while it runs** (ADR-0096, W34). Each
  strategy's amount was the configuration's from the first record to the last, so a book
  whose capital follows a regime, or each member's own risk, could be researched and not
  run. `CapitalBudget` takes `allocator`, the id of the one strategy that may move the
  amounts. It answers an event with `IntentKind.CAPITAL` intents, each stating what a
  member has from then on.
  - *It is asked first*, wherever it stands in the run, so what a member reads in
    `context.capital` is what it is sized against, in the same slice.
  - *It moves amounts and not positions*: a member trades to its new one at its next
    decision, and over a lowered ceiling can only reduce. The account's own capital and
    exposure limit are not an allocator's.
  - *Every move is in the allocation's log* (`StrategyCapitalSet`), and one the budget does
    not allow in the strategies' (`CapitalRefused`). A run stopped between two goes on with
    the amounts in force.
  - `StrategyContext` gains `capital` (`CapitalProtocol`, `CapitalView`, `NoCapital`): the
    amount a strategy was given and, for the allocator, each member's amount and holdings.
    What is reserved or committed against an amount is still shown to nobody (ADR-0026).
  - `alphalab.rebalancing.AllocatedCapital` is a rebalancer's rule of capital that reads
    it, `capital_budget` takes `allocator`, `lab.with_allocator` names one for a
    configuration, and `StrategyEngine.process_event` takes `only` and `skip`.
  - **A run nobody divides is unchanged to the byte.** One somebody does is written at
    pipeline version 10 and allocation version 4. Example 104.
- **A captured return for each of a market's sessions** (ADR-0055, W34).
  `ReturnExtractor(grid=CalendarSessions(calendar), ...)` reads a run's equity at each
  close a declared calendar states. `FixedInterval` read a daily series every twenty-four
  hours, so each weekend and holiday added a return of zero to its mean and its deviation,
  and a close moved by an hour twice a year. A half day closes early, an overnight session
  on the day after it opened, and a run beyond the dates a calendar states is refused.
  ADR-0055 had left this until calendars could be had from a pack. Every other series, and
  its identity, is unchanged.
- **Every strategy family traded, and held to outside arithmetic** (W34). *(Corrected in v4.5's
  audit. Fifty-one of the fifty-two are traded: DeFi and automated market makers are not. Rows 42 to 45, deep,
  reinforcement and online learning and a researcher's own idea, are held to reruns, counted trials, the
  engine's research replay and a session's guarantees, and not to arithmetic done outside it. And twenty-seven
  families go through a backtest, a replay and a paper session, not all.)*
  `docs/audit/STRATEGY_FAMILY_COVERAGE.md` names, for each of the repository's fifty-two
  families, the tests that trade it. Twenty-one strategies were written where a family, or
  part of one, rested on parts or on an example: each runs as a backtest, a replay stopped and finished from its
  file, and a paper session, and its positions and money are worked out from the prices
  without the engine.
- **What a run is told between its records, on every driver** (ADR-0095, W34). A
  backtest and a replay took exchange rates, timers, dividends, interest, borrow fees,
  splits, releases and expiries as one `RunSchedule`. A paper session took none of them,
  and a live one had no call for a timer or a payment. Now `TradingSession.run` takes
  `schedule=`, and each of v4.3.0's eighteen frozen workloads a session can run gives its
  backtest's record; ten of them could not be run as one before.
  - *A live session*: `LiveSession.advance` takes `inputs=` and `LiveSession.deliver_due`
    applies what falls due while the market is quiet, each sending what the strategies
    asked for. `ScheduleCursor.joined` adds what arrives during the session. How far it
    was told is on `LiveRunState` and in its envelope (`LiveRunSnapshot`), as
    `inputs_reached` at live version 4, so a restart fires no timer twice; `LiveStep`
    carries the place the next step goes on from.
  - *An episode*: `EpisodeSpec` takes `schedule=`, so an agent is trained on its book's
    dividends and financing. An environment told nothing keeps its `environment_id`.
  - *By hand*: `BacktestEngine.advance`, `BacktestEngine.close_slice` and
    `TradingSession.advance` take exchange rates.
  - `alphalab.runtime` exports `TimedInputs`, `InputCursor` and `InputsReached`.
    `RunSchedule.cursor_for` and `ScheduleCursor.through` are what answer to them.
- **A branch of a run's identifiers, for a continuation that is not a repeat** (ADR-0094,
  W33; HIS-012.47, .48, .49, .51 and .53 decided). A run taken up from its saved place
  mints the identifiers it would have minted. That names two facts alike when the save
  is behind what happened, or is continued twice, two ways. `RunEngine.resume`,
  `LiveSession.resume`, `TradingSession.resume` and `BacktestEngine.resume` take
  `branch="..."`, a name for the continuation: it then mints from a stream of its own, a
  function of the seed, the place and the name, and every state after its next step
  records it. A run that takes none is unchanged to the byte; one that does is written at
  pipeline version 10. An unseeded run needs none.
  - *Decided with it*: one identifier algorithm and one stream a run. A test of v4.3.0's
    twenty frozen workloads finds nothing that a run decides to depend on its seed.
  - *The interpreter is held to the algorithm*: the first seeded source a process builds
    asks Python's generator for a known answer, and one that draws other bits is refused.
    Python documents only `random()` to be the same in every version.
  - *Taking a long run up* no longer writes out every identifier it passes over.
  - `docs/LIVE_SESSIONS.md` says what an order is called at its venue and how a session is
    saved and restarted; `examples/103_restart_a_live_session.py` does it.

- **A strategy's settings, kept with their types** (ledger LIM-004, ADR-0093, W32). What
  a strategy is configured with is recorded as JSON, so after a restore a `Decimal` was
  its text, a tuple a list and a set refused, unless the strategy's class declared the
  type (FUT-002). Settings given as `alphalab.strategy.TypedConfiguration.of(settings)`
  now read back as what they were, though the class declares nothing: decimals, tuples,
  sets, mappings keyed by anything, dates, times in their zones, enum members,
  dataclasses and named tuples, at any depth. What would not read back is refused there
  and then, by where it is. **A run given its settings plainly is unchanged to the
  byte**, its identities included; one that keeps the types is written at pipeline
  version 10, which v4.3.0 refuses, and has identities of its own.
  - *Restoring*: a payload names each class and loads none. `RuntimeObjects` gains
    `configuration_types`, the enums, dataclasses and named tuples each strategy's
    settings hold, and a missing one is refused by name. A `StrategyRecord` read from a
    payload holds the `TypedConfiguration`, so a process that builds its strategy from
    the settings reads them first: `names`, `resolved(classes)`, `value`.
  - *Asking for it*: a class that declares `configuration_type = TypedConfiguration` is
    configured with nothing else, and `alphalab.lab.experiment` gives it its candidates
    so.
  - *Declaring a type* (FUT-002): an `Instant`, a `date`, and a `time` with no zone can
    now be declared.
  - `examples/102_keep_a_strategys_settings_with_their_types.py`.

- **Time in whole nanoseconds** (ledger DAT-008, ADR-0070 limitation 3, ADR-0092,
  W31). `alphalab.common.Instant` counts nanoseconds since the Unix epoch, exactly, and
  is still a `float` of seconds to whatever takes one, so it goes wherever an instant
  does: on a quote, a bar, an order-book event, a schedule's entry. Two events a
  nanosecond apart are two, in order, and what the run makes of them -- an order, a
  latency's arrival, a fill, a payment, a captured series -- keeps the count. A run
  counts because its records do; there is no setting, and **a run given floats is
  unchanged to the byte**, its identities, payloads and speed included. A float is never
  taken for a count: `Instant.exactly`, `Instant.recorded` (at a source's own
  resolution) and `Instant.nearest` restate one, each saying what becomes of its
  fraction.
  - *Reading a source*: `TimestampFormat` gains `EPOCH_NANOSECONDS`,
    `EPOCH_MICROSECONDS`, `EPOCH_MILLISECONDS_EXACT`, `EPOCH_SECONDS_EXACT`,
    `ISO_8601_AWARE_EXACT`, `ISO_8601_NAIVE_EXACT` and `DATE_ONLY_EXACT`, which a
    caller declares in `IngestionRequest` or `declare_trade_schema`. `detect_schema`
    never chooses one. A stream's message may state its timestamp as a count's text.
    `alphalab.scheduler.NanosecondClock` reads the wall clock.
  - *Order*: `alphalab.market.merge_records` puts several feeds in one order, by time
    and then by the order they are given in, and `restamp_records` restates records held
    as floats. A float that was rounded has no place among counted instants, and a
    dataset, a merge, a schedule or a run's next record that would give it one is
    refused.
  - *Saved states*: a count is written as the text `"1700000000000000100ns"`; a number is
    always decimal seconds. A payload that states one is written at a version v4.3.0
    refuses, and any other at the version it was: `OMS_SNAPSHOT_SCHEMA` and
    `BROKER_SNAPSHOT_SCHEMA` are 3, `LIVE_SNAPSHOT_SCHEMA` and
    `ALLOCATION_SNAPSHOT_SCHEMA` 4, `LIFECYCLE_SNAPSHOT_SCHEMA` 3 and
    `RUN_PROVENANCE_SCHEMA` 2. `alphalab.persistence.to_whole_nanoseconds` migrates an
    older saved state for an owner who can say what its source stamped, and returns an
    `InstantMigration` listing every instant that was rounded. What a float lost is not
    recovered, and a paused replay, which is held to its records by their digest, is
    refused.
  - *Writing your own*: `read_instant` and `alphalab.persistence.as_instant` read either
    form back, `instant_key` names a moment in an identifier, `seconds_between` is the
    time between two, `decimal_seconds` an instant's exact decimal, `datetime_at` its
    wall clock, and `NANOSECONDS_PER_SECOND` the number.

- **The normal distribution, correctly rounded** (ledger FUT-051, W02).
  `alphalab.common.correctly_rounded_normal_cdf`,
  `correctly_rounded_normal_sf` and `correctly_rounded_normal_quantile` (also
  in `alphalab.common.distributions`) return the binary64 number nearest the
  exact value, the same bits on every host: computed in `decimal` and rounded
  once, with Ziv's check that the rounding is unambiguous. Held to an mpmath
  oracle on 5,500 inputs, from the smallest subnormal probability to one ulp
  below one, and pinned. About a tenth of a millisecond a call.
- **The deflated Sharpe ratio in promotion evidence** (FUT-051).
  `probabilistic_sharpe_ratio`, `expected_maximum_sharpe` and
  `deflated_sharpe_ratio` (`alphalab.research`), and
  `alphalab.lifecycle.assess_experiment`, take a keyword-only
  `numerical_class`. `NumericalClass.CORRECTLY_ROUNDED` computes the ratio on
  class-2 paths (ADR-0058), and `evidence_from_experiment` then records it as
  `EXPERIMENT_DEFLATED_SHARPE_METRIC` (`experiment.deflated_sharpe`), which a
  `ValidationPolicy` may threshold. `SharpeInference` gains a trailing
  `numerical_class` field, `HOST_LIBM` by default.

- **A small-sample correction for Johansen's tests** (ledger FUT-053, W03).
  `alphalab.econometrics.johansen` takes a keyword-only `correction`;
  `SmallSampleCorrection.REINSEL_AHN` scales each trace and maximum-eigenvalue
  statistic by `(T - p k) / T` (Reinsel and Ahn, 1992), still class 2. At 100
  observations the uncorrected 5 percent trace test rejects a true null up to
  10 percent of the time with four series; corrected, every case is within
  three standard deviations of 5 percent. `JohansenRank` gains trailing
  `uncorrected_trace` and `uncorrected_maximum_eigenvalue` fields and
  `JohansenTest` a trailing `correction`, each `None` without a correction.

- **A Gaussian hidden Markov model over several series** (ledger FUT-052,
  W04). `alphalab.econometrics.fit_multivariate_gaussian_hmm` and
  `MULTIVARIATE_GAUSSIAN_HMM_METHOD`: each state with a mean vector and a full
  covariance matrix, fitted by EM with standard errors from the observed
  information; a state whose covariance becomes singular is refused with
  `CollapsedStateError`, naming it. Recovered from simulated data within its
  standard errors.

- **Capturing a replay that pauses** (ledger FUT-049, W05).
  `alphalab.backtesting.capture.run_captured_replay` and
  `resume_captured_replay` capture a replay as `run_captured` captures a
  backtest, across any number of pauses, in this process or from the
  checkpoint; a finished one returns `CapturedReplay`. `PausedReplay` gains a
  trailing `capture` field, the capture's state at the pause
  (`CAPTURE_STATE_SCHEME`), and the replay checkpoint
  (`alphalab.backtesting.replay_snapshot`) gains schema 4 to carry it:
  `REPLAY_SNAPSHOT_SCHEMA` is 4 and `ReplaySnapshot` gains a trailing
  `capture`. Version 4 is written only for a captured replay; an uncaptured
  one is written at version 3, byte for byte as v4.3 wrote it, and every older
  payload reads as a replay that was not captured. The resumed replay ends
  with the series, trace and record of the replay that never paused.

- **A delisting settles what is held through it** (ledger FUT-050, W06).
  `alphalab.instrument.MembershipChange` gains trailing `cash_per_unit` and
  `cash_currency` fields, which only a `DELISTING` may state.
  `RunSchedule.with_delistings` turns each stated delisting into an exchange
  of every position held through it at its effective instant -- a cash-out at
  the stated value, or the holding extinguished for a stated zero -- and the
  backtest and the replay apply it from the run's registry. A delisting that
  states nothing ends membership only, as before.

- **Exact apportionment of an execution schedule** (ledger FUT-048, W07).
  `alphalab.execution.Apportionment`; `TWAP` and `VWAP` gain a trailing
  `apportionment` field. `Apportionment.EXACT` ranks exact shares, so equal
  shares tie and the earliest slice takes the unit -- ten units over three
  TWAP slices are 4, 3, 3 -- and is part of the configuration's identity.
  `ROUNDED`, the default, is every earlier run's 34-digit apportionment (3,
  4, 3), identity for identity.

- **A run whose own record names its schedule** (ledger FUT-047, W08).
  `alphalab.runtime.ScheduleRecording`; `RunConfig` gains a trailing
  `schedule_recording` and `RunState` a trailing `schedule_binding`.
  `ScheduleRecording.IN_RECORD` records the binding of the schedule a run was
  given in its record -- run snapshot version 6 (`RUN_SNAPSHOT_SCHEMA` is 6) --
  so its continuations (`ScheduleCursor.continuing`, a checkpoint chain, a
  paused replay) and its provenance are held to that schedule by the record
  itself. Its `result_id` and `configuration_id` are its own: the identity
  reset, taken only by a run that chooses it. Every other run is written at
  version 5, byte for byte as before. The run snapshot module's `RunSnapshot`
  gains a trailing `schedule_binding`, written only when the run records one.

- **A migration to identity version 2** (ledger FUT-042, W09).
  `alphalab.lifecycle.migrate_manifest` and `ManifestMigration`: a verified
  identity-version-1 run manifest and the run it names give that run's
  version-2 manifest -- exactly what `manifest_for_run(identity_version=2)`
  makes, nothing re-run -- and the old and new `manifest_id` to re-key a store
  by; ADR-0052 documents the procedure. `manifest_for_run`'s default stays version 1 for
  good (D-20).

- **Credit default swaps, total return swaps, securities loans and
  structured notes** (ledger FUT-055, W10; ADR-0079). `AssetType` -- and
  `alphalab.broker.BrokerAssetClass`, its name there -- gains
  `CREDIT_DEFAULT_SWAP`, `TOTAL_RETURN_SWAP`, `SECURITIES_LOAN` and
  `STRUCTURED_NOTE`; `alphalab.rates` gains their terms --
  `CreditDefaultSwapTerms`, `TotalReturnSwapTerms`, `SecuritiesLoanTerms`,
  `StructuredNoteTerms`, with a note's `NoteCoupon`, `NoteAutocall` and
  `PayoffSegment` -- and their valuations: `value_credit_default_swap` (on a
  `CreditCurve`, with accrual on default), `value_total_return_swap`,
  `value_securities_loan` (its fee leg, or with `market_fee` its mark against
  the market), `loan_periods`, and `value_structured_note` from an
  `UnderlyingModel`, in closed form where one exists and by seeded Monte Carlo
  otherwise (`NoteValuation` states which, and its standard error).
  `alphalab.backtesting` gains their
  payments: `credit_default_payments` (a `CreditEvent` settles the swap at
  one less its auction's recovery), `total_return_payments` (on the
  reference's `PublishedPrice` and `ReferenceDividend`),
  `securities_loan_payments` and `structured_note_payments`, each refusing
  a figure published after the payment that reads it. `RatesTerms` widens to
  hold the four terms classes; `CouponTerms` names the five it held.

- **A credit index, a resetting swap, a loan marked each day, a note on several
  underlyings and a barrier that is watched** (ledger LIM-014, W22; ADR-0083):
  what those four classes left out.
  - `CreditIndexTerms` is a swap on every `IndexConstituent` at its weight, one
    `CREDIT_DEFAULT_SWAP` record. `credit_index_payments` pays its premium on
    what survives and each name's event at its own auction, and
    `value_credit_index` values it on one curve or one a name.
    `jump_to_default` gives what each name's default would change a swap's or
    an index's value by.
  - `TotalReturnSwapTerms.reset` sets the funding notional or the units again
    each period (`TotalReturnReset`), and `total_return_swap_present_value`
    values every period to the swap's end.
  - `SecuritiesLoanTerms.revaluation` (`LoanRevaluation`), in place of a stated
    value, accrues the fee on the security's published price each day;
    `loan_marks` lists the marks a bill reads.
  - `StructuredNoteTerms.underlying` may be a `NoteBasket`, read as its
    `BasketMember`s' worst, best or weighted performance, and its `barrier` a
    `NoteBarrier`, watched on each day's published price or continuously, on
    the day's `PublishedRange`. `value_structured_note` simulates several
    underlyings under a stated correlation and weighs a continuous barrier's
    crossing between two steps by its Brownian bridge;
    `structured_note_sensitivities` gives deltas, vegas and rho on the same
    paths. `barrier_touched` and `barrier_days` say what a barrier's window
    has read. A barrier a day's ranges cannot decide is refused.

- **A futures roll on published open interest** (ADR-0066 known limitation
  2, W11). `RollTrigger.OPEN_INTEREST_CROSSOVER`, appended, and
  `alphalab.futures.OpenInterest`, one contract's figure for one session with
  the instant it was published: the roll is at the first publication showing
  the next contract holding more than the front one for the same session, a
  revision superseding its session from its own publication.
  `roll_schedule` and `continuous_series` take the figures as a keyword-only
  `open_interest`, required by that trigger and refused by every other.

- **Overnight rates compounded in arrears, and payment dates** (ledger
  FEA-010 and ADR-0065 known limitations 1 and 4, W11; ADR-0080). A
  `FloatingLeg` gains a trailing `compounding`, a `CompoundedInArrears` --
  lookback, observation shift, lockout -- under which each period compounds
  every business day's published rate, `(prod(1 + r_i d_i / B) - 1) B / D`,
  the spread added after: a SOFR, ESTR, SONIA or TONA swap or note, and a
  TRS's overnight funding. `alphalab.rates` gains `overnight_days`,
  `overnight_rate`, `OvernightDay` and `OVERNIGHT_BASES`. A `LegSchedule`
  gains a trailing `payment_lag` and a `CouponPeriod` a trailing `payment`
  (read as `pays`): each coupon is booked and discounted on the day it pays,
  as an overnight-rate swap's payment delay states. A `BondQuote` may state
  a `payment` convention and `calendars`, its coupons discounted from the
  business day each is paid on. Each is written only when stated: a
  compounded leg in place of a reset lag, which a release that knows one
  fixing a period refuses, and `INSTRUMENT_SNAPSHOT_SCHEMA` is 5, version 5
  written only for a registry whose terms pay late or compound, or state a
  convention below (W29), every other registry at version 4 as before.

- **A captured series in another currency** (ledger LIM-012, W21, ADR-0082).
  `ReturnExtractor` gains a trailing `conversion`, a
  `alphalab.backtesting.SeriesConversion`: the caller's own dated `FxRate`s from
  the run's base currency, and how old one may be. Each grid instant's equity is
  converted at the last quote known by then, exactly and unrounded, so a return
  is the run's own compounded with the currency's; excluded flows convert at the
  closing instant's quote; a missing or stale quote refuses the capture. The
  rates are part of the extractor's identity (`canonical_conversion_key`,
  `CAPTURE_CONVERSION_SCHEME`, `CAPTURE_CONVERTED_EXTRACTOR_SCHEME`), stay on
  the record (`CaptureRecord` gains a trailing `conversion`) and travel with a
  paused replay (`CAPTURE_CONVERTED_STATE_SCHEME`). A currency other than the
  run's base is still refused without them, and every capture that states no
  conversion keeps its identities and its checkpoint, byte for byte.

- **A forward valued before it settles** (ledger LIM-017, W24, ADR-0084). A
  non-deliverable forward was in the book at nothing until its fixing, so a
  carry strategy's equity, returns, volatility and drawdown were flat for a
  month and then moved at once. An `Account` gains a trailing `forwards`, a
  `alphalab.portfolio.ForwardValuationPolicy`: which value dates a curve may be
  interpolated between, whether a payment is discounted, whether deliverable
  forwards are valued so too, and how old a curve may be, none with a default.
  The forward rates are the caller's own `FxForwardCurve`s and the factors
  `SettlementDiscounts`, given to a run through `RunSchedule.of(forwards=,
  discounts=)`, to a live run through `FxFeed.apply_curve`, and held by `FxRates`.
  Equity, risk's net asset value, margin, the report and a captured series then
  read the marks, `PortfolioValuationSnapshot` names each input
  (`forward_marks`), an order whose deal could not be valued is refused before it
  exists, a `StrategySleeve` carries what its forwards add (`pending`), a
  `RateShock` moves the pair's curves with its spot, and the run records the
  policy. `FxRates`, `PendingSettlement`, `PortfolioValuationSnapshot`,
  `StrategySleeve`, `StrategyValuation`, `BookValuation`, `FxFeedState` and
  `FxFeedSnapshot` each gain trailing fields, empty by default;
  `apply_broker_execution`'s signature changes only in how its default, empty
  `FxRates` prints. An account that states no policy -- the default -- books,
  values and is written byte for byte as before: `PORTFOLIO_SNAPSHOT_SCHEMA` is
  6, `PIPELINE_SNAPSHOT_SCHEMA` 10 and `FX_FEED_SNAPSHOT_SCHEMA` 2, each written
  only by a state that needs it.
- **FX forwards dealt on margin** (ledger LIM-017, W23, ADR-0085). A forward was
  paid for in full, or owed on a line that asks for nothing. An `Account` gains a
  trailing `agreements`: a `FxMarginAgreement` for each dealer, stating the
  initial and maintenance rate of every pair it covers (`FxMarginRate`), what
  offsets what (`FxNetting`), the thresholds, the least it moves, its rounding,
  and what follows a call the cash cannot pay (`FxCloseOut`: nothing, the least
  that restores the requirement, or every deal). None has a default. A covered
  forward, deliverable or not, then posts its initial margin at the deal and is
  marked at the end of every step: the dealer calls below the maintenance
  requirement and returns what is beyond the initial one. Collateral moves no
  balance and no equity. It is reserved in the `CashLedger` (`posted`), so it
  cannot be spent; `CashPosition` and the `PortfolioSnapshot` state it, each
  transfer is a `TransactionType.COLLATERAL` entry and each call an
  `alphalab.risk.FxMarginCall`, and `BalanceBasis.COLLATERAL` is the balance a
  dealer pays interest on. An order the free cash could not margin is refused
  before it exists; one that reduces what is owed never is.
  `fx_margin_positions` reads what every agreement requires of a state, as
  `FxMarginPosition`s and their `FxMarginExposure`s, and
  `alphalab.portfolio.snapshot.account_from` decodes an account. An account that
  states no agreement -- the default -- books and is written byte for byte as
  before.

- **An order filled through the displayed book** (ledger LIM-018, W25,
  ADR-0086). A marketable order traded at one price, for all of its size or for
  what the best price showed; the rest of a replayed book was not read. A run may
  now state `BookWalkFill(participation_rate, otherwise)`, a fill policy that takes
  one displayed price after another, best first, with an execution at each: its
  own report, commission and place in the order. The spread and the distance
  walked are read from the book (`BookSpread`, `BookImpact`), and the configured
  spread and impact models are not charged on them. The run keeps what it took of
  each price (`WalkedBook`), so a feed that goes on displaying it does not sell it
  twice, and an order waits while no displayed book stands. A limit order takes
  what is within its limit and rests with the remainder. Plans' children,
  packages, routed orders and queued orders all meet the same book.
  - A caller's own policy walks by defining `walk` (`BookFillPolicy`), given each
    `DisplayedLevel` and answering with a `LevelFill` for each it takes; the
    pipeline refuses an answer the book cannot give.
  - Trailing defaulted fields and parameters: `FillDecision.fills`,
    `CostContext.level_price`, `ExecutionState.walked`, `AlgorithmBook.arriving`,
    `ChildTurn.waits`, `ExecutionSimulator`'s `level_price` and `book_costs`, and
    `ExecutionEngine.simulate_levels`.
  - A run that walks is written at pipeline version 10, and an execution plan's
    book at version 2 while a child has still to meet a displayed book. A run
    whose policy does not walk is what it was, byte for byte.

- **A place in the queue kept order by order** (ledger LIM-018, W26, ADR-0087).
  Every queue model read displayed sizes: when a level of 500 became one of 300,
  nothing said whether the 200 had been ahead of a resting order or behind it.
  On an order-by-order (L3) feed a run may now state `MarketByOrderQueue`, which
  keeps the place by the ids of the feed's orders: what is ahead leaves by
  cancellation, execution or reduction, and what comes later is behind. Once
  nothing is ahead an order fills at its limit, as a maker, by what met it: a
  trade with an order behind it or at a worse price, or an order coming to the
  other side within its limit. Resting orders and plans' children share what one
  event offers, best limit first, and an event that empties a side of the book
  moves and fills them too.
  - No exact place is claimed where the data gives none. An order that would rest
    in an instrument without recorded orders, or that was there before the feed
    began, is refused, or kept by the model named in `otherwise`.
  - A caller's own model reads orders by saying `reads_orders`
    (`OrderReadingQueueModel`): it is given `QueueObservation.orders`, the
    `RecordedBook` before and after the event as `RecordedOrder`s and what
    changed as an `OrderChange` (`RecordedOrders`), and may answer how an order
    was met (`QueueReach`).
  - Trailing defaulted fields and parameters: `QueueObservation.orders`,
    `QueuePosition.behind` and `.unmet`, `QueueTurn.reach`, and `before` and
    `change` on `ExecutionPipeline.process_market_event`, whose caller gives the
    two for an order-by-order feed under such a model or is refused.
    `FillProbability` may wrap a model that reads orders; `HiddenLiquidity`,
    which scales displayed sizes, refuses one.
  - A place kept so is written at queue book version 2. A run given another queue
    model, or none, is what it was, byte for byte.

- **Portfolio construction within limits that depend on a book's size** (ledger
  LIM-002, W27, ADR-0088). Construction refused four problems its methods could
  not certify. Each now has a method that can, no objective or constraint is
  bent to fit one, and what cannot hold is `INFEASIBLE` and names the conflict.
  - `MaximumDiversification` takes a turnover limit and a volatility cap: the
    most diversified book the trading allowed can reach, or that keeps to a
    volatility.
  - `GroupVolatilityLimit(classification, label, maximum)`, in the trailing
    `ConstraintSet.group_volatility`, is a risk budget for one group inside any
    objective solved by quadratic programs: a cap on what the group would have
    moved by itself, which its contribution to the portfolio's volatility never
    exceeds. `ConstructionDiagnostics.limit_values` reports each.
  - `RiskParity` takes two trailing fields: `shorts`, the assets held short, each
    contributing its share like a long, and `gross_exposure`, which sizes a book
    whose net exposure cannot.
  - `NearestRiskParity(target)`, a `ConstructionObjective`, is the portfolio
    nearest stated risk budgets that keeps every constraint. It is `RiskParity`'s
    own wherever that keeps them. How far it is comes back as
    `budget_deviation` and `objective_value`. `RiskParity` itself never relaxes a
    budget.
  - A quadratic objective of the protocol takes a volatility cap, as
    `MeanVariance` does.
  - A problem that states none of this keeps its identity and its weights, to the
    last bit.
- **What a rates document states, stated** (ledger LIM-015 and LIM-016, W29;
  ADR-0090, ADR-0091). Each is a field that is absent unless stated, and what states
  none keeps its days, its payloads and its identities.
  - An overnight leg may state how its rate is rounded, and each day's interest
    (`alphalab.conventions.DecimalRounding(places, ties)`, with
    `alphalab.conventions.Ties` for where a tie goes); its index's own calendars; and
    a last period cut off earlier than the others: `CompoundedInArrears.rounding`,
    `.daily_rounding`, `.calendars` and `.last_lockout`. `AveragedInArrears` states
    the same of a rate averaged over its days, as a federal funds swap's or a loan's
    daily simple interest is. Such a leg may be unadjusted where its index's calendars
    are stated.
  - `LegSchedule.payment_calendars`, `.payment_convention` and `.last_payment_lag`: a
    payment counted in calendars of its own, moved off a holiday with no change to the
    accrual, or paid at maturity with the principal.
  - `IndexConventions`, in `FloatingLeg.index_conventions`: a term index's own
    deposit, over which its forward is read. `CouponPeriod.deposit` is where it falls.
  - `ParSwapQuote(terms, calendars, fixings)`, a `RateQuote`: a par swap on its own
    terms. A swap booked on the terms it was quoted on is worth nothing on the curve
    solved from it.
  - `value_linker` takes a `nominal` curve and a `floor`: a floored linker's deflation
    floor by the `IndexRatioModel` stated, `LognormalIndexRatio`, `NormalIndexRatio`
    or the caller's own. No volatility is assumed: with no model the floor is left out,
    as it was.
  - `LinkerTerms.index_rounding`: a linker whose document rounds its reference index
    and its index ratio, as a US TIPS does to five places. `index_ratio` is the ratio a
    payment and a value read.
- **How large a run can grow, and how fast one process takes events in, measured**
  (ledger LIM-006, HIS-038, W28; `docs/SCALE.md`). `benchmark_scale_envelope.py`
  grows one run along twelve axes and fails when its next record costs more at the
  largest size than at the smallest; at 40,000 assets, 8,000 strategies, 800 venues,
  two million records or a million orders it does not. `benchmark_event_rates.py`
  takes quotes in on one thread for one strategy to a thousand, and reports the rate,
  the slowest events, the collector's pauses and what arriving events wait. Both are
  benchmarks of the library and say so: no feed, network, venue or deployment is in
  either.

## Changed

- A step on a stream that is behind its run is refused (ADR-0094). A scope opened again
  from a run's seed starts that seed's identifiers again, and gave the run its own first
  names a second time. `RunEngine.resume(state)` takes a run up where it stands.
- A recorded identifier position is read whole: a key this build does not know, a count
  or a seed below zero, or a place in a stream with no seed, is refused (ADR-0094). No
  release wrote one.
- `LiveSession.resume` is annotated as the context manager it returns, where it said
  `object`.
- `RunProvenance.schema_version` is what the record's own `produced_at` needs -- 2 when
  it counts nanoseconds, 1 otherwise -- whatever is passed, and is left out of equality,
  as `produced_at` is (ADR-0092). It was always 1.
- **A payload's version is what its contents need, and may be below its format's newest**
  (ADR-0053, ADR-0084, ADR-0092). `RUN_SNAPSHOT_SCHEMA` is 6 and most runs are written
  at 5, `LIVE_SNAPSHOT_SCHEMA` is 4 and most sessions are written at 3, and so on, as a
  pipeline's has been since v4.3. That is why such a payload is byte for byte v4.3.0's. An
  application that compares a payload's `schema_version` with the constant, as v4.3.0's own
  consumer contract did, should let `from_primitives` decide: it reads every version there
  has been and refuses any other.
- The default of every function that takes a normal distribution is the host's, as in
  v4.3, and evidence assessed that way carries no deflated Sharpe ratio and keeps its
  `evidence_id`.
- `ReplayBacktest.resume` refuses a `PausedReplay` that carries a capture,
  naming `resume_captured_replay`: resuming it uncaptured would end the run
  without the series and trace it began. No pause before v4.4 carries one.
- Reading a checkpoint costs about half what it did. A payload written below
  its current schema version because nothing in it needs the current one --
  an uncaptured replay at 3, a run recording no schedule binding at 5, a
  registry whose terms neither pay late nor compound at 4, and, since v4.3, a
  pipeline declaring no execution option at 8 -- is no longer deep-copied
  before the step that reads it up: those steps build new mappings and modify
  nothing they are given, and say so (`SchemaStep.in_place`, V44-F12). A
  paused replay's checkpoint decodes in 32 to 46% less time than v4.3.0's;
  a payload an older release wrote is copied first, as before.
- **A record costs less on every run path** (ledger FUT-054, the owner's D-16,
  W19). Eleven changes to how the pipeline's step builds what it builds, and
  none to what that is: values built by position, which the interpreter
  constructs without a call of its own; a state constructed, and copied, by its
  dictionary, whole; an order's next state written field by field; an identifier
  already written handed out as it is; one lookup where a persistent map made
  two; events always recorded together appended together; a batch netted in one
  pass; a fill booked with one read of the book; one zero a module, where some
  twenty literals a record were parsed; and questions the configuration answers
  no longer built into sets to ask. Every result, configuration and manifest
  identity, every digest, every event and its order, and every persisted byte is
  what it was: held by the pinned identities, by comparison with the code each
  replaced, and by thirty-four mutations (VF38-VF67, VF77-VF80). In four hosted
  Linux runs each run path read 1.783 to 2.334 times M11's start, against 1.565
  to 1.782 before, above the owner's revised minimum of 1.70 (D-16). With
  everything else this release adds, they read 1.807 to 2.114 (run 52082674755): a
  run is asked once, and not at every record, about what it does not declare
  (V44-F79). The
  original objective, twice, was not achieved and is retired by the owner's
  decision (D-17): `docs/work/v4.4.0/FUT-054-CLOSURE.md`. Against v3.11.0, whose
  one-asset paths v3.12 and v3.13 cost more than (PRF-012), they take 0.53 to
  0.62 of its time on one machine under all three interpreters. What a caller's own
  identifier source answers is still what `alphalab.common.ids.new_id` returns,
  the object itself, and its text is still what an engine records;
  `use_id_source` now says so.
- **A capture's series and trace cost 18 to 40 percent less** (ADR-0055, PC-07,
  the owner's D-16, W19). A cheaper record raised the capture's share of a run,
  and hosted Linux read 15.59 percent in one cell before this change: over
  PC-07's 15, a failed gate. A traced record is now written by one function
  built for its kind, an order's id from the text it keeps, a step's lists in
  one write, and a log's one new entry read without a slice. Every `trace_id`
  and `series_id` is what it was, the text held to `serialize` for every kind
  of entry and field and by nine mutations (VF68-VF76); PC-07's limits and what
  a trace covers are unchanged. On the reference machine series and trace went
  from 10.2 to 11.9 percent of the run to 7.2 to 9.1; hosted Linux has since read
  6.82 to 12.82.
- **A record costs the same however much of the book waits beside it** (ledger
  LIM-006, V44-F36, W28). Four things made a record cost more as a book grew,
  though the record touched none of them, and none does now. A trade still to
  settle was read again by every record, up to six times: what settles is now
  summed by currency and date as it is booked. A strategy's view of its orders
  was built from every working order whether or not it looked: it is read when
  asked, and an asset's from that asset's orders. A ledger held past its
  `results` bound, by a trade to settle or an accrual to post, was read back
  whole on every record: it is read from its oldest entry. And posting one key's
  accruals read the whole ledger: their places are now known. With 2,000 trades
  to settle, a record that trades makes 1,795 calls where it made 36,161, and one
  that does not 466 where it made 14,454. Every figure, identity, saved byte and
  trimmed entry is what it was, a sum that would drop a digit being read entry by
  entry as before.
- **An order costs the same however large the book beside it** (ledger LIM-006,
  V44-F38, W28). Judging one went through every order already working, every
  instrument on margin, every member of a limited sector in a book of two
  currencies and every price the run had seen, so a daily rebalance whose orders
  wait for the next open cost the square of the names in it: 919 microseconds an
  order at 250 names and 3,219 at 1,000, now 230 and 292. What each asset adds to
  those sums is now kept with them, and only the assets something was written for
  since are read again. Beside 2,000 waiting purchases, in a run that may settle two
  currencies, an order makes 1,431 calls where it made 65,703; in a book of 500
  names on margin, 2,091 where it made 62,896, and a record nobody trades on 532
  where it made 16,110. A lender's recall is looked for among the shorts held, not in
  every instrument that may be recalled: with 5,000 of those and ten held short, a
  record makes 321 calls where it made 40,352. Every decision, figure, identity and
  saved byte is what it was: a sum that might round is added up one by one as before,
  and a declared margin model is still given every position on margin.
- **A captured trace costs less again** (ledger LIM-013, ADR-0055, W28). What a
  capture adds to a step fell 5 to 6 percent under CPython 3.12, 3.13 and 3.14:
  whether a record's plain fields hold what they declare is asked once a record.
  Every `trace_id` and `series_id` is what it was, and PC-07's limits are unchanged.
- **A kept risk decision holds the values it was judged on, and not the book**
  (ledger LIM-006, V44-F41, W28). `RiskDecision.exposure.asset_exposure` read them
  through the book itself, so a run held every position its book had been through
  for as long as it held a decision: 36,000 replaced positions for the last 500
  decisions of a run marking fifty names, and every one of them for a run that
  bounds nothing. The longest pause of the garbage collector in a run of 200,000
  quotes is 22 milliseconds where it was 47. What a decision says is what it said.
- **A run that bounds its histories keeps its closed orders as bytes** (ledger
  PRF-011, ADR-0089, W28). A run keeps every order it placed, since a report may
  come for any of them, late or twice, and until now kept each as objects: 2,573
  bytes an order in a simulated run and 5,668 in a live session, however short its
  `RetentionPolicy`. Once enough have closed they are written into one buffer,
  430 bytes an order and about 1,050, and read back when they are asked for. No
  order is dropped, and every value, identity, snapshot, checkpoint segment and
  refusal is what it was. An order of a run of 200,000 takes as long at its end as
  at its start, and a run of 40,000 is 6 percent faster and peaks at half the
  memory; one of 6,000 is 6 percent slower. A run that keeps every history is
  left as it is. `CheckpointMark` holds the maps it compares, not a list of their
  entries, and lists `entries` when it is asked for them.

- **A live session names currencies its run settles, or does not start**
  (HIS-018.106, ADR-0028, W30). `LiveSession.initialize` refuses a
  `RoutingConfig.currency` its run does not settle, whose first fill would have been
  refused after the venue had filled the order, and a venue account held in one, in
  whose currency the run keeps no cash. `LiveSession.connect` asks the first of a
  restored session. Both raise `RuntimeValidationError` before anything is funded or
  an adapter is called. A host whose venue reports its account in a currency the run
  does not trade opens the session on its balance in one the run settles, or names the
  currency in `also_settles`.

## Fixed

- **What a future or a perpetual made was missing from its performance report** (V44-F72,
  ADR-0101; since v3.11). It is paid at every mark, and the report counted what the closing
  fill was paid: a trade that made 700 was closed for nothing, its win rate was zero, and its
  strategy had made nothing. An NDF's fixing was missing too (since v4.3.0).
  `BacktestResult.report` now takes each trade at what it was bought and sold at, as it does
  a share's, and the attribution has what an open contract has been paid. Evidence taken
  from a run reads the same.
- **A performance report added what was made in different currencies** (V44-F71, ADR-0101;
  since v2.17). A book that made 100 dollars and 10,000 yen was reported as having made
  10,100: in `attribution`, and in the average win and loss, the expectancy, the profit
  factor and the turnover. Turnover also counted a contract as its price, and left out its
  multiplier (since v3.11). `BacktestResult.report` states each in the account's currency,
  with a contract at what it is worth, or not at all where that takes a rate:
  `report_at(rates)` has every figure. The report inside a run's record, which its
  `result_id` names, is as it was, here and in the entry above.
- **A settlement's gain was divided among strategies by size and not by side** (V44-F73,
  ADR-0101; since v4.1.1). With one strategy long ten of a contract and another short four
  when it settled or expired, both were given a share of what it gained. A part of a
  settlement is now negative for a strategy on the other side, as an order's always was.
  The trade record changes, and so the `result_id`, of such a run and no other.
- **What an adaptive strategy learned could differ in a replay of the same observations**
  (V44-F70, ADR-0101; since v3.7). Inside a run a rule computes in the run's `decimal`
  context, and `replay_updates` left it in the caller's. One that divides `Decimal`s
  learned two states, and `state_divergence` reported a fault in a sound run. A rule now
  computes in the run's context wherever `apply_update` and `initial_state` apply it.
- **A continuous series and a stressed dataset followed their caller's rounding** (V44-F69,
  ADR-0101; since v4.3.0). Each has an id made from what defines it, and its prices were
  computed in whatever `decimal` context the caller had set, so one id stood for several
  series of prices. Each is computed in the context Python starts with, which is what a
  caller who had set none always got.
- **A date was read differently by different Pythons** (V44-F68, ADR-0101; since v3.1).
  A row stamped `24:00` was read on 3.14 and refused on 3.12 and 3.13; a session closing at
  `24:00` closed at `00:00` on 3.14; and `T10.5` was half a second past ten on the older
  two. The forms that are read are now stated once and are the same everywhere. A date with
  the hour 24 is the midnight that ends the day, a time of day alone has no such hour, and
  a compact time with an odd digit left over, which was dropped, is refused.
- **The run-state store wrote one state as two files, and could not read some back**
  (V44-F78, ADR-0101; since v2.13). `FileRunStateStore` read and wrote its file as a text:
  on Windows it had other bytes than elsewhere, and on every host a payload holding a
  carriage return was stored and then refused as altered. It writes and reads bytes. What
  an earlier release wrote on Windows is read.
- **A run with a time frame among its settings could be saved and not restored** (V44-F76,
  ADR-0101; since v4.2.0). A strategy that declares the type of its settings
  (`configuration_type`) reads them back as that type, and the reader looked for the
  fields of a `TimeFrame` where the run had written `"1h"`. A class that writes itself in
  a form of its own (`__serializable__`) now says how that is read, by
  `__from_serializable__`; `TimeFrame` and `CurrencyAmounts` do, and what earlier
  releases saved of them is read. An experiment's candidate may name either form.
- **A payload said to be older than it is was read with part of it gone** (V44-F75, ADR-0101;
  since v3.10). Each step up from an older version writes that an older state had nothing
  of the field the next version added, and wrote it over one that was there. A registry
  whose `schema_version` was changed to 3 lost its contracts' terms. Such a payload is now
  refused, by the field: a step names what it adds in `SchemaStep.adds`. No payload any
  release wrote is refused for it.
- **A damaged execution plan could keep a restore from ever ending** (V44-F74, ADR-0101;
  since v4.1.1). A saved plan's number of slices was planned before the plan was compared
  with its recorded name. The name is now asked first.
- **Damage to a saved run could be reported as a Python error** (V44-F67, ADR-0101; since
  v2.5). A number of five thousand digits, a list nested deeper than Python reads, and an
  amount in the ledger that is no number came out as `ValueError`, `RecursionError` or
  `decimal.InvalidOperation`. Each is now a `SerializationError` or a `StateDecodeError`,
  which says where.
- **A run that had declined a depth record could be saved and not read back** (V44-F66,
  ADR-0101; since v4.3.0). A record out of order is declined and kept, and the reader knew
  a quote, a bar and a tick. It knows the three depth records too, so such a run already on
  file is read.
- **A margin call, a buy-in or a close-out is placed, whatever its strategies' own orders
  would be refused for** (V44-F54, ADR-0097; since v4.2.0). Each was recorded with nothing
  placed, or not recorded, at every record while the account ran on to less than nothing:
  - beside a take-profit resting for the whole of a long, or a bid under a short, which the
    checks counted as filled first. What is in the way is now withdrawn, the newest first,
    and its strategy told;
  - when it was larger than the run's largest order (it is now made at the calls after, each
    as large as one may be) or smaller than the instrument's smallest;
  - when two strategies held the position in an instrument that trades in lots, each
    one's part rounding to nothing;
  - while a halt held the position that comes first, which kept every other from being
    sold; and while a package that would have closed it waited for a halted leg. What can
    trade is now sold before what cannot, and a package puts a call off for one instant.
- **A bracket over a bar that reached both its exits sold twice** (V44-F61, ADR-0099; since
  v3.11). The recipe in `docs/MICROSTRUCTURE.md` withdrew the stop when the target filled,
  from `on_fill`, which comes after the bar: a strategy that had sold its position was short
  as much again. Nothing could tell the run that the two were one decision. `one_of` does,
  and the recipe now uses it. Two orders that name nothing fill as they did.
- **A strategy read the whole of a half-filled order as still working** (V44-F62; since v2.10).
  `context.orders.net_quantity` summed what each order had asked for and not what it had
  left, so forty bought of a hundred read as forty held and a hundred to come. A strategy
  that adds the two, as `RebalancingStrategy` does, took its position for larger than
  allocation measured it. It is now what is left, divided among strategies as the order's
  fills are (`OrderShare.remaining`).
- **A strategy was not told what became of its orders** (V44-F60, ADR-0098; since v3.11).
  `on_order` told of an order a step touched, and of a request risk refused at once.
  Silent, in a backtest as anywhere:
  - an order asked for in `on_fill` or `on_order` and refused, so that a stop too large for
    the run's limits left its strategy sure that it was protected;
  - whatever allocation declined: the second exit of a bracket in a long-only book, an
    order over the budget or a ceiling, one off its lots;
  - a parent an execution plan had filled, or given up; and what a split, a merger or a
    settlement withdrew;
  - a cancel, an amendment or a package that could not be made.

  Each is now told once, with the reason. A strategy that acts on it trades differently, and
  any other as it did. **At a venue** an order rejected, cancelled or expired there kept
  working in the book with its capital reserved, unless the host reached into the run to end
  it, and one amended to more than it was sent for stopped the session at its next fill
  (since v3.9).
- **A live session could not book a trade its venue had made** (V44-F59, ADR-0033 amended;
  since v2.16). An order sent for all the cash and filled a cent higher, or charged a
  dollar of commission, raised `InsufficientFundsError` out of `LiveSession.settle` and
  `advance`, and the session went no further. A venue's fill is now booked whatever the
  cash, and what the cash does not cover is a debit. A fill of an order the run had ended
  raised too, and took every fill reported with it: it is now the `TERMINAL_ORDER` break
  the broker layer already called it. A fill a run's own model makes is paid from cash the
  account holds, as before.
- **A limit order sent through the market was filled as if it had been waiting** (V44-F58,
  ADR-0060 amended; since v3.11). Held to a later event -- by `NEXT_EVENT` or `NEXT_OPEN`,
  by a latency or a halt, or sent from a slice, a timer or a fill -- it paid its own limit at a quote
  or a print: 110 in a market offering 100. At a bar it had the open and paid neither
  spread, slippage nor a taker's commission, so generous limits in place of market orders
  traded for nothing. It now takes at the first price it meets, costs included and within
  its limit, as it always has when it trades at the event that sends it. An execution
  plan's limit children are held to the same. An immediate-or-cancel or fill-or-kill limit
  order never waits, so it takes at its first turn or goes: it was filled as one that had
  waited wherever its limit was, and by a bar that came to its price only later, and it
  rested on past a reopening auction that did not fill it. An order priced to wait is
  unchanged. `examples/82_research_execution_across_venues.py` had bid 50.10 in a market
  at 50.02 and called its order passive; its limit is now one that waits.
- **An account on margin could spend its cash and no more** (V44-F55, ADR-0045 amended,
  ADR-0097; since v4.2.0). The requirement of an order on margin was asked of the cash
  alone. 180 shares at half down could be bought with ten thousand in one order and not in
  four, what a position gained could not be borrowed on, and no short could be added once the
  longs were on. A purchase resting on cash that a margined one had spent since stopped
  the run at its fill.
- **A fee could stop a run** (V44-F56, ADR-0097; since v3.11). A commission was paid from
  cash the account held or refused, so a margin call that closed futures after the losses had
  taken the cash ended the run. The fee of a sale past what it brings, of a contract that
  moves no notional and of a non-deliverable forward is owed, as every other fee has been.
  `PortfolioEngine.apply_ndf_deal` no longer raises `InsufficientFundsError`. A purchase paid
  in cash still has to find its fee with its price.
- **A run that kept fewer market events than an instant has records traded differently**
  (V44-F57; since v3.12). `RetentionPolicy(market_history=100)` over a thousand instruments
  gave a strategy slices of the last hundred or so, and dealt no package of more. The events
  of the instant still open are now all kept, whatever the bound.
- **An election made between events was dropped** (V44-F52). A holder's `ELECT` counted
  when it was returned from a market event, a fill or an order event. Returned from
  `on_slice`, `on_timer`, `on_observation` or `on_shutdown` it left no record and the
  holder was given the action's default: stock, to one who had asked for cash. Every step
  that asks a strategy anything now carries out all it instructs.
- **A venue's fill could be booked on another order** (V44-F49, ADR-0094). A seeded live
  session restored from an envelope older than its last sent order gave its next order the
  lost one's identifier, and so its handle at the venue. The venue's fill of the lost
  order -- ten of one share at 100 -- was booked as ten of whatever the next was for. A
  fill of another AlphaLab instrument than its order's is now a break, `INVALID`, and
  booked nowhere. Two orders in one instrument cannot be told apart so: restart such a
  session on a branch, save before sending, or leave its seed unset, which is the default
  and never had the defect.
- **A saved run could use its identifiers twice** (V44-F48, ADR-0022). Four transitions
  between a run's records drew identifiers and did not record how many: a deposit
  (`fund`), a conversion of cash (`convert_cash`), a day's accrual, and the close of an
  accrual that rounds to nothing. So did every `LiveSession` call whose adapter names its
  events from the run's stream, as `PaperBroker` does. A seeded run saved right after one
  gave the same names out again when it was restored. Each now records its place, and a
  test holds every transition to it. An envelope saved short by an earlier release is
  continued as it would have been there; a `branch` repeats nothing.
- **A manifest vouched for a run its seed did not name** (V44-F50). `manifest_for_run`
  refuses an unseeded run, since no rerun reproduces its record, and asked only the
  configuration. A run that declares a seed and is stepped by hand with no
  `id_scope(seed)` open, or was funded before it was opened, was vouched for with no gap,
  and an identical rerun had another result. It is refused, as `migrate_manifest` refuses
  such a manifest: every order, fill, trade, report and transaction a run kept is held to
  what its seed's stream minted.
- **An episode's identifiers were not its configuration's** (V44-F51, ADR-0069).
  `EpisodeEnvironment` said they came from its configuration's seed. They came from
  whatever stream the caller had open, which it moved, or from none. Each episode now
  mints from the start of its configuration's seed and leaves the caller's stream alone;
  observations, rewards and `environment_id` are what they were.
- **A declared configuration could read back as another value** (V44-F47, FUT-002). A
  restore rebuilds a strategy's declared dataclass from what it held. One that changes
  what it is given, such as basis points held as a fraction, changed it a second time: a
  limit of `0.0005` came back as `0.00000005`, and the restored run's record, and so its
  identity, was of a configuration it was never given. No trade was affected: nothing on
  the execution path reads the record. A restore now compares each field with what was
  recorded and refuses one that differs, naming it; `decode_configuration` takes
  `recorded=True` for the same check. A payload so refused still reads, as JSON reads it
  and with its identity, under the class without its declaration.
- **A snapshot never written out was refused its own configuration** (V44-F46, FUT-002).
  `restore(capture(state), objects)` raised `StateDecodeError` for a declared `Decimal`,
  tuple, enum, `UUID` or dataclass, whose text it expected and whose value it was given.
  The value is held to the declared type and restored as it is.
- **A damaged instrument registry could stop with a bare Python error** (V44-F45). A
  payload whose margin scenarios, lot sizes, lags or carry yields were damaged raised
  `AttributeError`, `TypeError`, `KeyError`, `OverflowError` or `decimal.InvalidOperation`
  from inside the reader, or an error of the options package, instead of the
  `StateDecodeError` every reader promises: 254 of 16,677 single-field corruptions of the
  registries v3.9.0 to v4.3.0 wrote. Each is now refused by name, in an older version's
  upgrade as in the reader itself.
- **A live fill could be booked in another currency than its instrument's** (V44-F44,
  ADR-0028). A venue's fill does not say what it is in, and a live session put every
  one in its `RoutingConfig.currency`. In a run settling several currencies, ten shares
  bought at 100 euros in a session addressed in dollars were held, and paid for, as
  1,000 dollars. `apply_broker_execution` now denominates a fill in what the run's
  registry says its instrument trades in, as a simulated one has been since v2.17, and
  `ExecutionPipeline.apply_execution_report` refuses a report a caller builds in another
  currency the run settles. A fill of an instrument no registry describes is in
  `RoutingConfig.currency`, as before, and a run settling one currency is unchanged.
- **A linker's value depended on the caller's decimal precision** (V44-F43,
  ADR-0091). `value_linker` divided its reference index by its base in whatever
  decimal context the caller had set, so one working in fewer digits got another value
  and one trapping `Inexact` an error. It divides in the accounting context, as a
  linker's payments always did. In the default context the value is the same, to the
  last bit.
- **A budget in several currencies was held to prices rounded to cents** (V44-F39,
  ADR-0035). A target weight is sized, and every order held to the capital budget, by
  the instrument's price in the budget's currency, and a run settling several
  currencies converted that price as if it were money. At 0.0067 dollars a yen a
  target of $100,000 bought $100,500 of a share at ¥150, $134,000 at ¥2 and $67,000
  at ¥1; a share at ¥0.5 stopped the run with `decimal.DivisionByZero`; and an order
  worth $1.34 million passed a budget of $1 million. The price is now what the rate
  gives, unrounded, as the risk gate's was. A run settling one currency is unchanged.
- **An order that pays nothing held back cash** (V44-F40, ADR-0067). In a book settling
  several currencies a purchase leaves what the orders already working will pay in its
  currency, and the purchase of a future was counted at its whole value, though it pays
  none of it, as was a non-deliverable forward's: beside one contract worth €90,000
  waiting on a limit, a €1,000 purchase of shares was refused with €45,454.55 in hand.
  Each order now counts for what it pays when it fills.
- **A line's cash could be counted twice** (V44-F20, ADR-0077). A leg dealt on
  an `FxLine` is owed until its value date. The cash a payment may spend left
  it out after that date too, while counting the credit that pays it. So a
  hedge sold on a line and bought back for the same day read as cash still to
  come: a deal paying later was accepted on it and stopped the run with
  `InsufficientFundsError`, and a purchase could spend what a later funded deal
  had earmarked. Both are now refused, naming what the book can pay, and risk's
  buying power reads the same rule. A run that declares no line is unchanged.
- **A funded FX deal that spent what a line still owed stopped the run**
  (V44-F21, ADR-0077). It was accepted, as ADR-0077 allows, then booked as paid
  from cash that was not there. It is now booked as the obligation it leaves,
  as a purchase is. No run that completed changes.
- **A conversion, a delivery and a purchase read a currency's cash differently
  from every other payment** (V44-F22, ADR-0077). Cash a pair's line owes only
  later could buy shares and pay a deal, and not be converted or pay for what an
  option, a package or a forward delivers: both were refused. Both now may. A
  purchase was held back by a deal still waiting to be owed on a line, and is
  not. It did not count a sale of its own currency still waiting, so the two
  could both be accepted and the second to fill stopped the run with
  `InsufficientFundsError`; the purchase is now refused, naming what the book can
  pay. A run is changed only by one of these.
- **A purchase could be accepted on cash that would not pay for it, and stop the
  run at its fill** (V44-F23, ADR-0045). Buying power is charged for what an order
  adds to a position, so a purchase covering a short on its way to a long was
  charged for the long alone, while its fill pays for both and raised
  `InsufficientFundsError`. So could the fill of a purchase that waited beside a
  cover, or that a working short sale would have offset. A purchase that needs
  the cash to be there is now refused, as an order, unless the cash pays for all
  of it beside what the purchases already working pay, each at its limit where
  that is below the market. One that fills at once goes ahead of a working cover
  or a purchase on margin, and one within the short is not asked, as before. In a
  book of several currencies a purchase past a short is held to its own
  currency's cash. `RiskEngine.evaluate` and `project` take what an order pays and
  the cash there is for it (`payment`), and `RiskProjection` carries both; a
  caller stating neither is judged as before.
- **An order placed on another instrument's event was filled by that
  instrument's spread and size** (V44-F24, ADR-0045). Under
  `FillTiming.SAME_EVENT`, the default, a strategy trading one instrument on
  another's event -- a pair's second leg, a hedge -- had its order filled from its
  own instrument's mark, plus the *other's* quoted spread, capped by the other's
  size, with a participation of the other's volume; and the other's quote decided
  whether its stop was reached and its limit could be taken. The order now meets
  what its own instrument last showed: the quote, print or bar its mark came from,
  restated by a split since. A venue router prices it there too, where it was shown
  no quote and a venue priced by one was refused. This changes the fills of such an
  order under a cost model or fill policy that reads a quote or a size, or on stop
  or limit terms. Every other order is filled as it was, and the frictionless
  default reads neither.
- **A plan's child was allocated nothing pro rata, and every child drew one
  chance of a fill** (V44-F25, ADR-0061, ADR-0070). Under an execution plan the
  queue model was asked about a child without its key or its size, which v4.3.0's
  order-aware models read: `ProRataQueue` never gave a child its share of a print,
  so it filled only when the market traded through its limit or its level emptied,
  and `FillProbability` drew once for all the children asked at an instant. Each is
  now asked with the child's own key and what of it still works, as an order is. A
  run with an execution plan changes only under one of those two models, or a
  caller's own that reads the order.
- **An order could be filled from the part of a bar before it was placed**
  (V44-F26, V44-F27, ADR-0060, ADR-0061). A bar arrives when it closes, and
  every order working then was given its open and range. So an order decided at
  one instrument's daily close filled at another's open of that morning under
  `FillTiming.NEXT_OPEN`, and a limit, stop or auction order did under every
  timing. One placed at a quote, by a timer or at a finer bar filled from a range
  already over, and an execution plan's limit child from the very bar it was
  released at. No order could have traded at those prices. An order now meets a
  bar from its open only if it was in the market as the bar opened, and
  otherwise meets the bar's close alone. A reopening auction crosses at a bar's
  open only when the bar opened within the halt, and a fund deals at the price
  it published under `NEXT_OPEN` too, not at its bar's open. This changes the
  fills of a run that trades several instruments by bars, that mixes bar
  intervals, or that decides at quotes or timers between bars; and of a plan's
  limit children. A run of one interval of bars that decides at an instrument's
  bar and trades that instrument is unchanged. A daily bar opens with its
  session where the venue's calendar is declared; without one, an order decided
  inside a daily bar is taken to have missed its open.
  `ExecutionPipeline.process_market_event` and
  `alphalab.backtesting.algorithmic.work` take the market as it stood before the
  event (`before`), and `ExecutionPipeline.work_child` whether the bar opened
  before the child was released (`late`); each has a default.
- **A package traded at a pre- or post-market bar** (V44-F28, ADR-0062). Under
  `NEXT_OPEN` with a calendar declared, a bar outside its venue's sessions gives
  no order a turn, but it gave a package's legs one. The package now waits for an
  instant when every leg's venue is in session.
- **What a partly filled stop left could work without end** (V44-F29, ADR-0060).
  Under a `RestRemainder` a stop's remainder had a turn only at an event whose
  price reached the stop again, and no other event was counted, so it could be
  filled long after its rest or never withdrawn. A stop reached stays reached:
  what is left of it is a market order's, with a turn at each of its asset's
  events until its rest ends. This changes the fills of a stop order partly
  filled in a run that declares a resting remainder, and of nothing else.
- **An order placed as another ended was not held in its queue** (V44-F30,
  ADR-0051). Under a queue model, an order placed at an event that also cancelled
  or replaced one in the same instrument joined no queue there: it started from
  an unknown one at the next event, and filled nothing where the same order
  placed alone filled. This changes the fills of a run with a queue model whose
  strategy re-quotes: every one of its orders now joins the queue at the event it
  is placed at. Found in v4.1.1's queue models.
- **An order placed after a halt was not held in its queue at the reopening**
  (V44-F31, ADR-0051). Under a queue model, a limit order that reached the market
  between a halt's end and the event its reopening auction was held at was filled
  there at a touch of its limit, whatever was ahead of it. Its turn is now the one
  any resting order has. An order that waited for the auction is unchanged.
- **A package with a leg in another currency stopped the run** (V44-F19). Since
  packages were added in v4.3.0 their legs were sized and risk-checked with no
  exchange rates, so a leg priced in a currency other than the account's raised
  `MissingRateError` even in a run that supplied the rate. They now read the
  run's own rates, as a single order does. No run that completed changes.
- **Integer powers went through the host's `pow`** (ledger NUM-019, W02).
  CPython computes `x ** 2` with the host's `pow`, which IEEE 754 does not
  require to be correctly rounded; on macOS arm64 it is not, for about 0.13%
  of squares. `sample_variance`, `standardized_moments`,
  `pearson_correlation`, `linear_regression` and the report path's Sortino
  ratio squared their deviations so, although these figures are documented as
  the same on every host. Each now multiplies, which is the correctly rounded
  square, and the host-independence guard refuses a power of anything but an
  integer literal. No certified identity or pinned fixture moved on the
  development host; a figure moves only where the host's `pow` was not
  correctly rounded.
- The execution algorithms' module documentation said ten units over three
  TWAP slices were apportioned 4, 3, 3; the default apportionment has always
  given 3, 4, 3 (EXE-015). It now says so, and names `Apportionment.EXACT`
  for 4, 3, 3.
- **A corrupt persisted payload could escape its decoder, or load** (ledger
  PER-011, W14). Corrupting every frozen v4.2.1 and v4.3.0 payload one change
  at a time -- about 30,000 decodes -- found raw `ValueError`, `TypeError`,
  `KeyError` and `InvalidOperation` escaping the OMS and broker decoders, the
  observed surfaces' and the instrument economics' readers, and domain refusals
  (a fill's, a trade's, a rate's, a position's, a strategy definition's,
  evidence's) escaping where a decoder promised its own; and a `NaN` or an
  `Infinity` in any of hundreds of amounts, prices and quantities read without
  complaint, a quiet `NaN` then passing through additions into cash and
  equity. Every site now checks its field or turns the domain's refusal into
  the decoder's, naming the field: `StateDecodeError`, or the OMS's and the
  broker's own decode errors, which reach an enclosing decoder's caller as
  themselves, as they always have. `alphalab.persistence.as_decimal` -- and
  so `as_optional_decimal` and `as_decimal_mapping` -- refuses `NaN` and
  `Infinity`: its contract is a monetary or quantity value, which neither is,
  and no state this library persists holds either. The annotations a run
  reads back from an order's metadata as instants or counts are held to being
  them when a run's payload is read.
- **`newey_west_standard_error` raised a bare `ValueError` on finite values
  whose products overflow** (ledger NUM-020, W14). `math.fsum` met an
  overflowed product of each sign, `-inf + inf`. It now refuses with
  `AlphaLabValidationError`, "exceeds the float range", as `sample_variance`
  and `sample_covariance` always have; every finite result is unchanged.
- **A swap was closed at its fixed leg's last payment** (ledger ACC-019).
  Legs whose conventions end them on different days -- a fixed leg modified
  following, a floating leg following, to a Saturday -- made a record trading
  until the floating leg's last coupon refused, and one stopped earlier lose
  that coupon. A swap is now closed after both legs' last payments; for legs
  on one schedule that is the day it always was.
- **Six docstrings said a position carries no contract multiplier** (ledger
  ACC-005, W20). It has since v3.11: a position's `economics` states what one
  unit is worth and scales its `market_value`, and one that states none counts
  fully paid units. `portfolio.contracts`, `portfolio.multi_strategy`,
  `portfolio.fx_research`, `conventions.market`, `futures.contract` and
  `options.contract` now say so, with example 40 and invariant 30. No figure
  changes: the code was right and the sentence was not, but a caller who followed
  it and multiplied a booked position's `market_value` again would have
  overstated the exposure by the multiplier.
- **`alphalab-models` did not type-check with XGBoost 3.5.0** (V44-F14).
  XGBoost 3.5.0, released 2026-12-21, hands its scikit-learn estimators on
  only when they are first asked for, and names them in `__all__` through a
  tuple. A type checker cannot read that as an export, so strict checking
  refused every `xgboost.XGBClassifier`, `XGBRegressor` and `XGBRanker`. The
  adapter now imports them from `xgboost.sklearn`, the module that defines
  them in every supported XGBoost. They are the same classes: nothing changes
  at run time, in an artifact or in the supported range (`>=3.0,<4`).
- **A long-only portfolio could come back without its diversification ratio**
  (V44-F33, ADR-0088). The solvers leave a weight held at zero within rounding of
  it, and below it as often as above. One weight of `-3e-17` had the diagnostics
  read the portfolio as long-short, so `diversification_ratio` was `None`, as were
  a maximum-diversification answer's `objective_value` and, through it, the `gap`
  a cardinality result states. A portfolio is now long to within the tolerance
  its bounds were held to. The weights and every identity are what they were.
- **A restored run could show a strategy its orders in another order** (V44-F35,
  ADR-0026). `context.orders` followed the allocation ledger, which a saved state
  writes as a JSON object: read back, its keys are sorted. So after a restore a
  strategy saw its working orders by identifier rather than as they were placed,
  and one that cancels its oldest order, say, could cancel another and leave the
  run that was never interrupted. The view now follows the OMS's own working
  orders, which are saved in the order they were placed. An uninterrupted run's
  strategies see what they saw, but for an FX swap named far leg first, whose
  near leg is placed, and so now shown, first.
- **A run's working orders were found by walking every order it had placed**
  (V44-F34). `RunState.working_orders` filtered the whole order book, and a live
  session asks for them on every step, so each step cost more the longer the
  session had traded. They are read from the OMS's working set: the same orders,
  in the same order.
- **A live session booked no fill of an order an algorithm works in children**
  (V44-F37, ADR-0044). `LiveSession.settle` and `advance` looked a fill's order
  up among those sent whole, so a child's fill reached the venue's mirror and
  the session's log and never the parent, the positions or the cash. The parent
  went on showing its whole quantity as unfilled, so `LiveSession.route_child`
  accepted children beyond it: with four of ten done, ten more. A child's fill is
  now booked on its parent, as a directly routed one is on its order;
  `route_child` reads what the parent has left from the run's own book, whichever
  copy the caller passes; and a child of an order the run does not hold is
  refused with `RoutingRefusal.INVALID_CHILD`. A session saved with such a fill
  books it when the fill is delivered again. A session that sends its orders
  whole is unchanged, as is every backtest, whose children always settled.

---

# [4.3.0] - 2026-12-19

**The universal research engine's next stage: a researcher's search counted
trial by trial and judged by statistics that account for the selection; the
models, markets and execution a researcher declares carried through the one
canonical path; and every result reproducible from its record. Additive on the
v4.2 contract.**

- **Research validation.** Streaming capture of a run's series and trace; the
  trial ledger, which counts every trial a search runs -- completed, failed or
  refused -- and executors that run trials anywhere into one record;
  walk-forward, cross-validation and CPCV over backtests; PBO, White's Reality
  Check, Hansen's SPA and the minimum track record length, and
  selection-aware promotion evidence; historical universes as they were known.
- **Numerics, statistics and econometrics.** Distributions and special
  functions, factorizations, optimisers, a root finder and quadrature, each
  estimate carrying its identity; unit-root and cointegration tests with their
  published tables, VAR, VECM and GARCH, Fama-MacBeth and PCA, and statistical
  regime models; the world's day counts, business-day conventions and tenors.
- **Models and learning.** A trained model is its bytes under one model
  protocol; point-in-time labels and panels; searches beyond the grid with
  every configuration counted; incremental feature evaluation;
  reinforcement-learning episodes over datasets and deep learning, every
  evaluated policy a trial. The third-party code is in three optional
  distributions the core never imports: `alphalab-models` (scikit-learn,
  XGBoost, LightGBM, PyTorch), `alphalab-compute` (an array backend and
  screening) and `alphalab-columnar` (a columnar source).
- **Execution realism.** Fills at the next open; latency that can keep an order
  from the market; a remainder that keeps working; an execution plan's
  children queued in turn; packages traded all or none; an execution model per
  venue; a venue's halts, bands and references delivered during a run; and
  depth -- L2 and L3 records replayed into the run's book and read through
  `on_depth`, with price-time, pro-rata, hidden-liquidity and fill-probability
  queue models.
- **Construction.** An objective protocol, a certified linear program and
  certified scenario risk, a relaxed cardinality limit with its gap stated,
  and rebalancing: a construction rule run as a strategy, across currencies.
- **Global markets.** FX deals booked as the two currencies they exchange,
  forwards and NDFs; swaps and FRAs, floaters, inflation-linked bonds and
  repos by declared terms, and credit spread and hazard curves; non-FX
  forwards; funds and ETFs; SVI and SABR fits, static arbitrage refused, local
  volatility, Heston and a seeded Monte Carlo pricer; continuous futures as an
  identified transform; lot relief by a stated method; reference-data packs.
- **Robustness and the researcher's entry.** Stress families over backtests
  and evaluation by regime; `alphalab.lab`, the researcher's entry module, and
  strategies composed from parts; the plan's scenarios S-01 to S-14 run end to
  end.
- **Platform and release.** The core imports no third-party package; Windows
  runs every gate and is supported, a caller there installing `tzdata`; the
  pipeline, a backtest, its replay and marks each at least 1.5 times as fast as
  at M11's start on hosted Linux, every identity identical; the payloads 4.3.0
  writes frozen for every later build; the HTTP transport opens `http://` and
  `https://` only; and a release published only as a draft carrying exactly its
  verified assets.

Against v4.2.1's manifest it adds 667 public names (3,421 in all) and removes
none. Of the 43 it re-signs, 31 gain trailing parameters or fields with
defaults, nine enums gain members appended at their ends, `MarketInput` widens
to the depth records and `ConstructionProblem.objective` takes the objective
protocol; every name an earlier release wrote reads back unchanged. A class
written to `UniverseProtocol` adds `members`, as one added `halted` and
`price_band` in 4.2.0. No pinned identity moved. A result changes only where an
entry below says so: a pending credit arriving by a pending debit's date now
pays it (*Changed*); an unseeded run nested in a seeded scope, a tracker run
and a research job no longer draw the identifier stream around them (DET-007);
and corrections such as the normal CDF's lower tail (NUM-017) change values
that were wrong (*Fixed*). A persisted format moves only where a run uses what
is new -- a checkpoint chain bound to its schedule at checkpoint schema 3, a
pipeline whose run declares next-open fills, a resting remainder, latency
pricing, venues or a router at version 9, a run's provenance at its new schema
1 -- and is otherwise written as 4.2.1 wrote it, byte for byte. Every payload
v3.9.0 to v4.2.1 wrote and froze is read, and 4.3.0's own are frozen. Because
it adds public API it is a minor release under `docs/api/PUBLIC_API.md`'s
policy. ADR-0053 to ADR-0078 record the decisions,
`docs/work/v4.3.0/PROGRESS.md` every milestone's evidence, and plan and ledger
references are in brackets. Accepted for later, each on ROADMAP's *Future
work*: twice M11's starting speed (FUT-054) and credit default swaps, total
return swaps, securities lending as an instrument and structured products
(FUT-055), for v4.4.

## Added

* **The payloads v4.2.1 wrote, frozen** [plan WS-01, GAP-07]. Every durable
  kind -- portfolio, OMS, allocation, the instrument registry, lifecycle, the
  FX feed, the run, the live session and its broker, and eleven paused
  replays with the registry each held -- and the three envelopes -- the
  run-state store, a checkpoint chain and an evidence store -- are frozen in
  `tests/fixtures/snapshots/v4.2.1`, written by
  `docs/audit/scripts/generate_v4_2_1_snapshot_fixtures.py` against the
  `v4.2.1` tag. Against the `v4.2.0` tag the script writes the same bytes, so
  the set is what both releases wrote. The paused replays are examples 74 to
  79 and the workloads of the queue model, delivered surfaces, delivered
  auctions and point-in-time observations, each paused mid-run and recorded
  with the `result_id` of the run that never paused. The certificate's REP-3
  reads them with every other release's, and
  `tests/regression/test_schema_upgrades_v4_2_1.py` holds every later build
  to them: each payload read and written back byte for byte, each file the
  bytes v4.2.1 wrote, each paused replay and the checkpoint chain resumed --
  in the test's process and in a fresh one -- to the `result_id` v4.2.1
  computed, each registry's digest the one its replay recorded, and the
  stored manifest the one this build makes.
* **Scenario S-01, whole** [plan section T, M13]. Global cross-sectional equity
  factors end to end, in one flow (`tests/integration/s01_workload.py`):
  * point-in-time quarterly filings and a trailing-twelve-month earnings yield,
    ranked across the universe;
  * Fama-MacBeth's price of the rank on each fold's fit window;
  * a sector-capped rebalancer constructing from those prices;
  * two venues and a router;
  * a walk-forward experiment of three caps over seven folds;
  * PBO and the deflated Sharpe ratio from the captured returns;
  * a selection-aware promotion.

  `tests/integration/test_s01_end_to_end.py` holds S-01's acceptance:
  * an acquired constituent's terminal return is realised in research and in
    the run, where the cash merger pays every share and the book rebalances on
    without it;
  * all 28 trials are counted;
  * each matrix column is its candidate's ledger series, read back;
  * promotion passes on the experiment's evidence and refuses evidence with
    no family count;
  * each rank the model read is the one its slice could know.

  Composing it found the rebalancer's book defect fixed above.
* **Scenario S-10, whole** [plan section T, M13]. An institutional
  multi-strategy book end to end (`tests/integration/s10_workload.py`):
  example 90's rotation and a minimum-variance rebalancer share one account,
  each on a budget of its own. `tests/integration/test_s10_end_to_end.py`
  holds every stage:
  * each strategy's book is its own share, and the two are the account;
  * the strategies' returns, measured from their own books, are correlated by
    the library as by hand;
  * example 90's twelve-scenario stress family over the book is recorded and,
    on a new ledger, reproduced byte for byte;
  * the rotation is certified deterministic and within its limits from its own
    runs, and the shared book's runs are refused as its evidence;
  * live against a paper venue, a halt delivered during the run gates every
    order in the equity from the instant it was known until it ends, and the
    session's record, replayed as a schedule, shows each strategy the same
    halt over the same instants.
* **The payloads 4.3.0 writes, frozen** [plan WS-01, M13]. Every later build
  must read `tests/fixtures/snapshots/v4.3.0`, written by
  `docs/audit/scripts/generate_v4_3_0_snapshot_fixtures.py` from this source
  with the workloads of `tests/regression/v4_3_0_workloads.py`; two runs wrote
  the same bytes. It holds v4.2.1's workloads, as 4.3.0 writes them, and nine
  of 4.3.0's own:
  * the pipeline's version 9 -- a package under next-open fills, a resting
    remainder, priced latency, declared venues and a router;
  * a retention policy keeping the equity curve;
  * delivered controls;
  * an FX forward and an NDF;
  * a historical universe;
  * a checkpoint bound to its schedule (checkpoint 3);
  * a run's provenance (run provenance 1), filed as evidence.

  Forty of the forty-one files of v4.2.1's workloads are v4.2.1's bytes. The
  forty-first, the lifecycle, differs only in the tracker run's identifier,
  now derived (DET-007). `tests/regression/test_schema_upgrades_v4_3_0.py`
  holds every payload read and written back, each replay and checkpoint
  resumed to the `result_id` 4.3.0 computed, each payload carrying what it
  freezes, and the comparison with v4.2.1. The certificate's REP-3 now reads
  4.3.0's 46 payloads beside every earlier release's.
* **A schedule's digest, pinned** [plan WS-01, R53-6]. `RunSchedule.digest`
  -- what a paused replay holds its continuation to -- has a golden value for
  each of its twenty kinds of entry, every kind's persisted value is pinned,
  and the formula is held as documented: SHA-256 over the maximum rate age's
  `repr`, then `kind|instant|JSON` for each entry in order
  (`tests/regression/test_schedule_digest_pins.py`). The values are what
  v4.2.1 and v4.2.0 compute, and each frozen replay recorded its workload's.

* **The product charter, and the documents that state AlphaLab's direction
  reconciled to it** [plan WS-00, G0 item 2, D-V1; ADR-0056]. AlphaLab is a
  universal, strategy-agnostic research engine for global markets whose
  capability grows on a contract that stays stable: the public API, every
  recorded identity and every persisted format. A boundary stands until its
  own ADR reopens it under six binding principles (zero mandatory runtime
  dependencies, optional dependencies through stable interfaces, no
  process-as-sandbox, precision by error analysis, no single runtime across
  the engines, no silent identity or format change). ROADMAP no longer calls
  the engine "complete and frozen", `nowandfuture.md` no longer says nothing
  is planned or that an engine needs no consumer, SYSTEM_DESIGN states the
  bridge-or-library rule (CON-X2), and VISION and ARCHITECTURE cite the
  charter. CONTRIBUTING and ENGINEERING_GUIDELINES describe how an approved
  programme is delivered on one integration branch (G0 item 21).
  `tests/regression/test_charter_is_stated_consistently.py` holds all of it.

* **Release artifacts held to the commit they were built from** [plan WS-29,
  RQ-05]. `release_preflight.py distributions` -- run by CI, the preflight
  and release validation -- names the commit and tree in the verification
  record (`--commit`, or the checkout's `HEAD`; outside a checkout it fails
  rather than skip). Every file in the wheel's `alphalab/` must be the
  commit's, byte for byte, with none added or left out, and every file of the
  sdist but its generated `PKG-INFO` must be the commit's. Both artifacts are
  then rebuilt from `git archive` of the commit alone, in a fresh directory,
  and must be the same bytes. On a build of this branch the 627 package files
  and 1,528 source files correspond, and the rebuild is byte-identical
  (`tests/regression/test_release_correspondence.py`). `--no-source` checks
  artifacts away from their source -- downloaded assets -- and the record then
  says the source was not checked; no workflow may pass it.
* **A release published only as a draft carrying exactly its verified assets**
  [ADR-0071, plan WS-29, RQ-01 to RQ-09]. v4.2.1 was published with no assets,
  and a published release here can never take one. Now:
  * **Reproducible builds.** Every artifact CI, the preflight or release
    validation builds is built by `release_preflight.py build`:
    `SOURCE_DATE_EPOCH` at the commit's time, and the build backend
    `docs/audit/release-build-constraints.txt` pins. The rebuild that proves
    an artifact reproducible reads the commit's own pins, and `distributions`
    refuses a wheel another backend built.
  * **The record.** `VERIFICATION-<version>.txt` gains a `Record` block: the
    version, commit, tree, workflow run, platform, every tool's version, each
    artifact's size and digest, each install and smoke, the consumer contract,
    the network refused and the verdict.
  * **The guard.** `release_preflight.py draft-assets` refuses a release
    unless it is a draft carrying exactly the four assets, each the file the
    approving preflight kept, the artifacts hashing to `SHA256SUMS`, and the
    record PASSED, complete and naming the approving commit and the tag's tree.
  * **The only path to publication.** `.github/workflows/release-publish.yml`
    first checks the tag, its approval and that the `release` environment
    requires the owner's review. Then its one job that can write waits for the
    owner's approval, runs the guard, and publishes only if it passes.
  * **After publication.** `release.yml` holds a published release to the
    same assets, rebuilds them from the approved commit to the same bytes, and
    checks GitHub's attestation of the tag and of each asset.
  * **Rehearsed, never published.** `release_preflight.py rehearse` runs the
    guard on the files just verified, in every CI cell and every preflight:
    they must pass, and five wrong releases must each be refused.
  * `docs/audit/RELEASE_RUNBOOK.md` is rewritten for 4.3.0: a draft, the
    guard, the owner's approval. It never publishes from the interface, never
    creates a release that is not a draft, and never moves or deletes a tag.
* **A run held to the schedule it was given, and its provenance** [ADR-0053,
  plan WS-02, FUT-046]. A backtest's schedule is a driver input its record
  does not name, so a checkpoint chain could be continued under another
  schedule with nothing to refuse it. `RUN_SCHEDULE_DIGEST_SCHEME` names the
  existing digest formula without changing it. `ScheduleBinding` names a
  schedule by its scheme and digest (`RunSchedule.binding`,
  `ScheduleCursor.binding`), and `ScheduleVerification` says how far a check
  went -- `VERIFIED`, `DECLARED`, `UNRECORDED` or `NONE_GIVEN` -- never more.
  `ScheduleCursor.start` takes a keyword-only `expected` binding and refuses
  another schedule before applying anything. `checkpoint` takes a
  keyword-only `schedule` binding and records it in the envelope, as
  `CHECKPOINT_SCHEMA` 3; given none it writes version 2, byte for byte.
  `restore_checkpoints` takes a keyword-only `schedule_binding`, and refuses
  another schedule -- or none -- for a chain that recorded one.
  `checkpoint_schedule` and `chain_schedule_verification` read a chain's
  binding. `RunProvenance`, from `run_provenance(result, schedule=...)` or
  `payload_provenance(payload, schedule=...)`, records beside a run what its
  record does not name: its subject's digest, the effective schedule's
  binding and its registry's digest. `verify_provenance` re-derives each of
  them, and the record files in an evidence store
  (`RUN_PROVENANCE_SCHEMA` 1). No driver's signature or return type changes,
  creating provenance draws no identifier and serializes nothing twice, and
  no `result_id`, `configuration_id`, `manifest_id` or digest moves
  (`tests/integration/test_run_provenance.py`). Provenance claims no more
  than the run's record allows: a binding of no schedule for a run that
  delivered observations is refused, and `VERIFIED` is given only once the
  run's own delivery record agrees with the schedule. It is tamper-evident,
  not substitution-proof (LIM-009).
* **A manifest held to the run's provenance, and an opt-in identity version
  2** [ADR-0053 section 6, ADR-0052 option C, FUT-046, FUT-042]. Given the
  run's provenance, `manifest_for_run` refuses provenance of another run,
  another schedule, no schedule where the run was given one, one where it
  was given none, and another registry -- claims the caller's own evidence
  contradicts. Under identity version 1, the default, the manifest's
  identity is unchanged by it. `manifest_for_run(identity_version=2)` makes
  a version-2 manifest: its key renders `identity.version=2`, it records the
  registry the run held, and it cites the provenance by its id when given
  one; a version-2 manifest of a registry-holding run without the registry
  is a gap, and one made without provenance carries a finding that its
  schedule is unattested. `ReproducibilityManifest` gains `provenance_id`
  and `identity_version` (last, defaulting to `None` and `1`), which
  `canonical_manifest_key` and `derive_manifest_id` take as trailing
  parameters, rendered only when given; `MANIFEST_IDENTITY_VERSIONS` names
  the contracts this build makes. A version-2 rerun of a version-1 original
  is compared by version 1's rules and says so. Every version-1 manifest --
  each made before, and each default one made since -- keeps its id, its
  verification and its assessment, and is stored as v4.2.1 stored it, byte for
  byte: the two new fields are written only when they are not their defaults,
  since an evidence store refuses another value under an identity it holds.
  Making version 2 the default is FUT-042, for 5.0
  (`tests/integration/test_manifest_provenance.py`). `rerun_from_manifest`
  makes the rerun's manifest under the original's identity version, and an
  original citing its run's provenance is compared with a rerun citing its
  own: example 72's run, rerun in a fresh interpreter and on each host CI runs,
  reproduces its `result_id`, its provenance and its version-2 manifest
  (`tests/integration/test_provenance_end_to_end.py`, S-11).

* **Probability distributions and the special functions under them**
  [ADR-0058, plan WS-03, GAP-10]. `alphalab.common.distributions` is the one
  authority for each of these. It covers Student's t, chi-squared, F, gamma,
  beta, binomial and Poisson distributions, each with its CDF, survival
  function and quantile, beside the normal. It also covers the special
  functions under them: `log_gamma`, `log_beta`, `regularized_gamma_p`,
  `regularized_gamma_q` and `regularized_incomplete_beta`. Every function
  computes to binary64 precision by an algorithm whose criteria are stated
  constants (`RELATIVE_TOLERANCE`, `ITERATION_LIMIT`). A survival function is
  computed directly, never as one minus a CDF, so a p-value of `1e-30` keeps
  its digits. Non-convergence raises the new `ConvergenceError` and never
  returns a best effort. The names are exported from `alphalab.common`. They
  are held to exact oracles (finite closed forms in 80-digit `Decimal` and
  exact `Fraction`), within a tolerance derived from each formula's error
  bound, and to published tables at the digits the tables print
  (`tests/unit/common/test_distributions.py`).

* **Factorizations and decompositions with vectors, and one Cholesky**
  [ADR-0058, plan WS-03]. `alphalab.common.linalg` gains `cholesky`, which
  returns a `CholeskyFactor` (its `lower` factor, its `pivots`, its
  `pivot_ratio` and a `solve`) and refuses a matrix that is not positive
  definite with `NotPositiveDefiniteError`, naming the pivot and the floor.
  It also gains `symmetric_eigensystem` (Householder tridiagonalization and
  implicit QL, returning a `SymmetricEigensystem`),
  `singular_value_decomposition` (the thin decomposition by one-sided Jacobi,
  returning a `SingularValueDecomposition`) and `pseudo_inverse` (returning a
  `PseudoInverse` with the rank it kept). The iterative ones take a
  `tolerance` and an iteration limit (`max_iterations`, `max_sweeps`) as
  required keyword arguments, and `pseudo_inverse` its `relative_cutoff`: each
  decides the answer, so none has a default. Each
  result carries a `ConvergenceReport`, the new type exported from
  `alphalab.common` that says which criterion stopped the method, what it
  reached and in how many iterations; a method short of its criterion raises
  `ConvergenceError`. They compute with `+ - * /`, `sqrt` and `fsum` only,
  after an exact scaling by a power of two, so their results are the same
  bits on every host and every supported CPython. A symmetric matrix is read
  from its lower triangle. Each eigenvector and each right singular vector
  has its largest-magnitude component positive. They are held to exact
  oracles (Sturm bisection in `Decimal` for Wilkinson's `W21+`, whose two
  largest eigenvalues are 1e-13 apart; closed forms; exact `Fraction`
  inverses), to Higham's error bounds and Krylov-Weinstein's exact residual
  bound, and to pinned values, which also pin `least_squares` and
  `singular_values` (`tests/unit/common/test_linalg_factorizations.py`).
  The constrained optimizer's own factorization moved there: `quadratic` and
  Black-Litterman both call `cholesky`, and the private copy and its solve
  are gone. Every factor, pivot ratio and solve is v4.2.1's float for float
  (`tests/regression/test_cholesky_moved_unchanged.py`), so no portfolio
  moves.

* **Optimisers, a root finder and quadrature** [ADR-0058, plan WS-03].
  `alphalab.common.optimize` holds `brent_root` (Brent's `zeroin`, returning a
  `Root` and the bracket that holds it), `golden_section_minimum` (returning a
  `ScalarMinimum`), `nelder_mead`, `bfgs` (with a strong Wolfe line search)
  and `l_bfgs_b` (Byrd, Lu, Nocedal and Zhu's method for simple bounds: the
  generalized Cauchy point, the direct primal subspace step and a projected
  line search), each returning a `Minimum`, and `numerical_gradient` (central
  differences over the represented step). `alphalab.common.quadrature`
  holds `integrate`, globally adaptive Gauss-Kronrod (7, 15) quadrature as
  QUADPACK's `QAG` does it, returning an `Integral`. Every tolerance,
  iteration limit, difference step and L-BFGS-B history size is a required
  argument, and every result carries a `ConvergenceReport`. A method that
  cannot meet its criterion raises `ConvergenceError` with what it reached:
  a gradient tolerance below what the objective's rounding lets a line
  search resolve, an integrand singularity double precision cannot
  approach, an iteration limit. It never returns a best effort. The
  integrand is never evaluated at an endpoint. The tests hold Brent's
  bracket to polynomial roots found in 60-digit `Decimal`, BFGS to a
  quadratic's exact minimizer within `||A^-1|| tol`, L-BFGS-B to exact
  clamped minimizers, the bound Rosenbrock minimum `(0.5, 0.25)` and its
  authors' 25-variable `driver1` problem, and the quadrature rules to
  exactness on every polynomial up to their degrees in 60-digit `Decimal`.
  Each method's result is pinned identically under CPython 3.12, 3.13 and
  3.14 (`tests/unit/common/test_optimize.py`,
  `tests/unit/common/test_quadrature.py`). The deep-learning package's
  gradient check keeps its own central difference and its figures; it is
  recorded beside the new authority with the reason, for deprecation in 5.0
  (GAP-48).

* **The identity of an estimate** [ADR-0058 section 6, plan WS-03].
  `alphalab.common.estimate` holds `Estimate`: a fit's parameters at full
  precision, their standard errors, its method under its own scheme, the
  identity of the data it was fitted on, every setting the caller stated, its
  `ConvergenceReport` and the `NumericalClass` of its values (`EXACT`,
  `CORRECTLY_ROUNDED`, `HOST_LIBM`). `Estimate.estimate_id` is SHA-256 over
  `canonical_estimate_key` (`ESTIMATE_KEY_SCHEME` `alphalab.estimate.v1`). It
  always covers the estimation problem: the method, the data's identity, the
  settings (each tagged with its type) and an iterative method's tolerance and
  limit. It covers the fitted values, and the iterations and measure a method
  stopped at, only when they are class 1 or 2. A value computed through
  `log` or `exp` is recorded beside the identity, never in it, so two hosts
  fitting the same problem agree on the identity either way. `Estimate` and
  `NumericalClass` are exported from `alphalab.common`
  (`tests/unit/common/test_estimate.py`, two identities pinned).

* **Selection statistics: measuring a search over backtests** [ADR-0054,
  plan WS-06]. Pure functions over a matrix the caller holds, importing
  nothing but `common` and their own package, deciding nothing:
  * A `TrialMatrix` is T periods by N trials of one measure over one set of
    instants.
  * `probability_of_backtest_overfitting` is PBO by combinatorially symmetric
    cross-validation. It requires the block count S (even, at most 20 and at
    most T), a `SelectionMeasure`, and a `Trim` that declares any periods
    dropped. It returns a `PBOResult` with PBO as an exact fraction, the
    selected trial and logit of every split, and its tie convention: midranks,
    counting a logit at 0.
  * `reality_check` (White 2000) and `superior_predictive_ability` (Hansen
    2005) bootstrap the best of K models against a benchmark. SPA reports its
    lower, consistent and upper p-values, ordered by construction, and a model
    far below the benchmark leaves its consistent p-value unchanged.
  * `stationary_bootstrap_indices` (Politis and Romano) draws positions from
    a SHA-256 counter stream (`STATIONARY_BOOTSTRAP_SCHEME`): integer
    comparisons only, the same on every host.
  * `minimum_track_record_length`.
  * `autocorrelation_adjusted_probabilistic_sharpe_ratio` adds Newey-West
    Bartlett-weighted autocovariances (required `lags`) to the independent
    PSR's variance, so with no lags it is that PSR value for value.

  Every replication count, block length, seed and lag count is required.
  p-values are exact fractions. PBO's ranks are exact, and its logits and
  SPA's `sqrt(2 ln ln T / T)` come from `Decimal`'s correctly rounded
  logarithm, so RC, SPA and PBO are class 2. MinTRL and the adjusted PSR are
  class 3.

  They are held to an exact-enumeration oracle for PBO (every split recomputed
  in `Fraction`), to exact recomputations of the Reality Check on binary-exact
  data, to MinTRL's identity with the PSR, and to pinned values identical
  under CPython 3.12, 3.13 and 3.14 (`tests/unit/research/test_selection_statistics.py`,
  `tests/unit/research/test_data_snooping.py`). The existing PSR, DSR and
  multiple-testing corrections are unchanged.

* **The world's day counts** [plan WS-13, N21, GAP-36]. `DayCount` gains
  `THIRTY_E_360` (the Eurobond basis), `THIRTY_E_360_ISDA`, `ACT_ACT_ISDA`,
  `ACT_ACT_ICMA`, `ACT_365_LEAP` (ACT/365L), `NO_LEAP_365` (NL/365) and
  `BUSINESS_252` (BUS/252), beside ACT/365F, ACT/360 and 30/360, each by its
  published definition (ISDA 2006 section 4.16, ICMA Rule 251). A basis that
  needs what only the instrument knows takes it as `DayCountTerms`, a new
  keyword-only argument of `year_fraction` and `day_count_days`, and refuses
  without it:
  * ICMA and ACT/365L need the coupon period and frequency, and an accrual
    must lie within that period;
  * 30E/360 (ISDA) needs the termination date;
  * BUS/252 needs the holidays and the weekend.

  A term the basis does not use is refused, not ignored. `required_terms`
  names a basis's terms. `days_in_year` refuses the three bases whose year
  depends on the dates, and their year fractions are exact rationals rounded
  once. `require_accrual_basis` admits only the bases that can weight a day
  alone (ACT/365F, ACT/360, 30/360, 30E/360, NL/365). Financing and borrow
  terms refuse any other basis at construction, rather than part-way through
  a run. A bond accrues under ICMA and ACT/365L by its own coupon period,
  measuring a short first coupon against its notional regular period, and
  refuses BUS/252, having no calendar. An FX forward's terms refuse a basis
  that needs an instrument's terms. The three existing bases compute exactly
  what they did, so no accrual, run or `result_id` moves. Each new basis is
  held to an independent restatement of its definition in `Fraction`, on
  worked periods and on 300 random ones
  (`tests/unit/conventions/test_global_day_counts.py`).

* **Streaming research capture** [plan WS-04, K.1, ADR-0055]. `run_captured`
  in `alphalab.backtesting.capture` runs a backtest exactly as
  `BacktestEngine.run` does -- one private step loop drives both, and an
  observer reads it without changing it -- and returns `Captured`: the result
  `run` returns, field for field and with the same `result_id`, beside a
  `CaptureRecord`. The capture draws no identifier.
  * **The series.** A `ReturnExtractor` states, with no defaults, every choice
    that shapes the series:
    * the grid: `EVERY_INSTANT`, or `FixedInterval(seconds, origin)`, compared
      exactly;
    * `Costs.NET` or `Costs.GROSS`, which adds back at each point the
      commission, fees and tax its valuation reports;
    * `CashFlows.INCLUDED` or `CashFlows.EXCLUDED`, which removes booked
      dividends, interest, fees, funding, deposits and withdrawals, though not
      a conversion's two legs;
    * the run's base currency;
    * `Insolvency.REFUSE` (`InsolventCaptureError`) or `Insolvency.TRUNCATE`.

    Returns are analytics' own arithmetic at full precision, so an
    `EVERY_INSTANT`, `NET`, `INCLUDED` series is `period_returns` of the same
    run with full history, value for value, whatever the run kept. GROSS is held
    to the same run paying no commission, and EXCLUDED to the same run with no
    flows, exactly.
  * **The trace.** `trace_id` is a SHA-256 chain over what each step added to
    the fills, the ledger, the OMS's order events and the equity points, each
    entry in `serialize`'s canonical form. It starts from the configuration
    kept whole, so it is the same under every retention, and a bound smaller
    than one step's output is refused rather than traced short.
  * **The identities.** `extractor_id`, `series_id` and `trace_id` are pinned,
    computed identically under CPython 3.12, 3.13 and 3.14
    (`tests/integration/test_streaming_capture.py`,
    `tests/regression/test_capture_identities_are_pinned.py`).
  * **The cost** is measured by `benchmarks/benchmark_capture.py` at four trade
    densities. The series costs 1 to 4 percent of the run. With the trace the
    capture costs 10.9 to 12.8 percent on a strategy that does no work of its
    own (CPython 3.12, Apple arm64), against the plan's 10, where `digest_run`
    costs 76 to 105 percent.
    The owner approved plan change PC-07: the series at most 10 percent, and
    series and trace at most 15, a ceiling the benchmark enforces and not a
    target (ledger LIM-013).

  `_recorded_configuration` moved from the lifecycle into
  `alphalab.runtime.run_snapshot` unchanged, so the configuration a trace starts
  from is the one `digest_run` hashes.

* **`RetentionPolicy.keep_equity`** [ADR-0055 section 5]. A new defaulted
  field. When true, the `results` bound no longer trims the equity points, so a
  run that bounds its fills and ledger keeps its whole equity curve and
  compiles analytics equal to full history's, value for value. A snapshot
  records it only when it is true, so a policy without it is stored, and
  digested, byte for byte as v4.2.1 stored it: the eight frozen bounded
  checkpoints hold that text (`tests/regression/test_retention_keep_equity.py`).

* **Selection statistics over captured backtests** [plan K.2, WS-06, GAP-09].
  `alphalab.lifecycle.selection` holds two functions:
  * `trial_matrix_from_captures` builds ADR-0054's `TrialMatrix` from captures
    sharing one extractor and one grid, and refuses any that do not;
  * `assess_captures` runs the probability of backtest overfitting over the
    matrix, and returns `CaptureAssessment`, which names the extractor and each
    trial's `series_id` beside the result.

  M3's exit gate: PBO over sixteen captured variants, each run under a
  retention policy that keeps a few dozen entries of every log, equals PBO over
  their full histories exactly (`tests/integration/test_selection_over_captures.py`).

* **Historical universes, as they were known** [plan WS-13, N23, GAP-43,
  ADR-0059].
  * **Dated twice.** `alphalab.instrument.membership` adds `MembershipChange`
    (`ADDITION`, `REMOVAL` or `DELISTING`), dated when it takes effect and
    when it was announced, at or before. A change announced after it took
    effect is refused.
  * **A history that could have happened.** `HistoricalUniverse` refuses an
    asset added while a member, removed or delisted while not one, or changed
    twice at one instant. `members(at, as_of=...)` reads only the changes
    announced by `as_of`.
  * **In the registry.** `InstrumentRegistry.universes` carries them, declared
    with `register_universe`, which refuses a member the registry does not
    hold. `InstrumentRegistrySnapshot` gains `universes`, written only when
    one is carried, so a registry without a universe snapshots and digests byte
    for byte as v4.2.1 wrote it.
  * **What a strategy reads.** `context.universe.members(universe, at)` reads
    as known at the strategy's own instant, through `UniverseView.members` and
    `UniverseProtocol.members`, so a change is never seen before its
    announcement. A registry without the named universe refuses the question;
    `NoUniverse` answers none. A class written to `UniverseProtocol` adds
    `members`, as it added `halted` and `price_band` in 4.2.0.
  * **The survivorship review.** `research.bias.membership_review` lists each
    fill made outside membership as it was known: `BEFORE_ANNOUNCEMENT` when
    the asset's addition was announced only later, `NOT_A_MEMBER` otherwise. It
    scores nothing (RES-001).

  GR-5 holds (`tests/integration/test_survivorship_is_caught.py`). A
  point-in-time strategy's review is clean. A control holding today's survivors
  is named by its trade in the winner before its addition was announced. Its
  advantage, 92.4 on 1,000,000, is exactly the loser's fall it missed and the
  winner's rise it caught.

* **Reference-data packs** [plan G.1, N10, ADR-0059]. `alphalab.data.packs`
  holds `ReferencePack`:
  * reference data with its evidence: a `PackSource` (publisher and
    document), when it was taken, the range it covers, a licence note, typed
    entries, and a content digest under `REFERENCE_PACK_SCHEME`;
  * it refuses entries that do not match the digest, an entry of an unknown
    type or shape, an entry outside its range or announced after it was taken,
    and a universe it does not hold. A missing entry is refused, never assumed;
  * `universe_from_pack` reads a pack's membership into a `HistoricalUniverse`
    that keeps the pack's coverage and knowledge, so a question outside them is
    refused in a run as well;
  * a run cites `ReferencePack.citation` beside its record.

  AlphaLab still ships no data (BDY-013). The loader and the distributions are
  M10's.

* **The trial ledger** [plan WS-05, K.3, GAP-01, GAP-27, ADR-0072]. A search's
  whole population, recorded in `alphalab.lifecycle.experiments`.
  * **The specification.** `ExperimentSpec` states everything a trial turns on,
    with no defaults:
    * the hypothesis, whose digest enters the identity;
    * the strategy's fingerprint, and the configuration type every candidate
      is typed as;
    * the `ParameterSpace`, the dataset's identity (`dataset_identity`), the
      schedule's binding and the registry's digest;
    * the execution assumptions, the `CaptureSpec`, the `RetentionPolicy`,
      the validation design (`FullSample`, with or without a `Lockbox`), the
      seed and the limits.

    A trial's inputs that are not the experiment's are refused.
  * **The runner.** A function registered by name in a `RunnerRegistry` builds
    each `TrialSpec`'s inputs (`TrialInputs`); the name is looked up, never
    resolved to code. A trial's seed is the walk-forward search's own formula.
  * **Outcomes.** `run_experiment` runs each trial through `run_captured` and
    records its outcome: `COMPLETED`, `INSOLVENT`, `STRATEGY_FAILED`,
    `REFUSED` or `FAILED`, counted in `LedgerCount`. An interruption records
    nothing.
  * **Records.** A `TrialRecord` holds the run's `result_id`, `trace_id`,
    `provenance_id`, `extractor_id` and `series_id`, never its result. The
    series is filed beside it in a `TrialLedger` over an `EvidenceStore`. A
    resume runs only what is missing, and a trial that leaves another record
    is refused (`NondeterministicTrialError`). Diagnostics enter no identity,
    so an interpreter's own error wording moves nothing.
  * **The lockbox.** `read_lockbox` evaluates one candidate over the held-back
    data once; a second read is a child experiment's that states why.
  * **The experiment.** `ExperimentRecord` holds the records' ids in submission
    order, the counts and the completed trials' `matrix_id`.

  M4's exit gate, first part: 48 trials, with two failures in the runner, two
  in the strategy, two refused and two insolvent, all counted
  (`tests/integration/test_trial_ledger.py`). A reference experiment's
  `experiment_id` and `experiment_record_id` are pinned, computed identically
  under CPython 3.12, 3.13 and 3.14
  (`tests/regression/test_experiment_identities_are_pinned.py`).
  * **`SpawnExecutor`** runs trials in spawned interpreters: AlphaLab's own
    worker module, which refuses the network before it imports anything of the
    researcher's.
    * **The worker.** It loads the experiment once, from an
      `ExperimentDefinition` named in code as `"module:NAME"`. It then runs the
      trials it is asked for one at a time, each held to the submitted
      experiment and named by identity.
    * **Its lifetime.** `trials_per_worker` is the researcher's choice: `1` for
      a fresh interpreter per trial, the most isolated; `None` for one per
      worker, its start paid once.
    * **The cost.** On one worker the executor costs 2.1 percent of the trials'
      CPU time on deliberately short trials, inside the plan's 5 percent
      (`benchmarks/benchmark_experiments.py`). A start is about half a second:
      so a fresh interpreter per trial costs that much a trial, and each
      further worker one start.
    * **Order.** Records are kept in submission order whatever order trials
      finish in, so a spawned experiment equals the sequential one record for
      record.
    * **Interruptions.** A trial past its time limit, or a worker that dies,
      records nothing, and a resume runs it.

    A definition that reaches for the network as it is imported is refused
    before it reaches it (`tests/integration/test_spawned_trials.py`).
    SECURITY.md states the boundary: the hook is a guard, and a process is not
    a sandbox (ledger BDY-029).
  * **One registry** [plan D-54-11]. `RunnerRegistry` is `alphalab.common`'s,
    re-exported by `alphalab.lifecycle`, and the ledger's executors and a
    research cluster's cycle take the same one. It refuses with
    `AlphaLabRegistryError`.
  * **`ClusterExecutor`** [GAP-31] runs each trial as a job on a
    `cloud_research` cluster. `distributed`'s job lifecycle tracks it, an
    assignment policy places it -- the cluster's own or a `cluster_scheduler`
    policy -- and it runs in the spawned worker. The three orchestration
    layers are one executor path. An experiment on a cluster equals the
    sequential one record for record, under each policy and over as many
    cycles as its capacity needs (`tests/integration/test_cluster_executor.py`).
  * **The consumers** [ADR-0072 section 10, plan D-54-3].
    `research_assistant.candidate_space` is the space of exactly the
    candidates `generate_candidates` made, so an experiment over it runs one
    trial per candidate, in the assistant's order. `experiment_tags` and
    `tracked_runs` link a tracker run to its experiment by `experiment_id` in
    its tags, under `EXPERIMENT_TAG`, until a typed field replaces the tag at
    5.0 (`tests/integration/test_ledger_consumers.py`).
  * **A record reproduced** [GAP-01]. `rerun_trial` runs one recorded trial
    again through the executor it is given -- with a `SpawnExecutor`, in a
    fresh interpreter -- and reports, as a `TrialRerun`, whether it left the
    record the ledger holds. It files nothing.
  * **No identifier drawn** [ADR-0029 D6]. An experiment draws nothing from the
    identifier stream around it, under every executor. A runner mints from a
    stream its trial seeds, so it mints the same identifiers in any process,
    and a cluster's events are stamped from a stream of their own
    (`tests/integration/test_ledger_reproduces.py`).
  * **A time limit times the trial.** The spawned worker times its trial from
    the moment it has loaded the experiment, and stops itself at the limit. An
    interpreter's start and its imports are not counted. M4's first mutation
    run found the parent's timer counting them: on a busy host a worker's start
    alone outran a two-second limit.
  * **A ledgered sweep, end to end** [plan WS-05 item 17]. Example 80
    (`examples/80_a_ledgered_sweep.py`, run by the installed smoke test with
    the network refused) runs the research assistant's nine candidates as
    trials in spawned workers. The two that are not crossovers fail and are
    counted. A resume runs nothing, one record is reproduced in a fresh
    interpreter, a tracker run cites the experiment, and the lockbox is read
    once. `docs/EXPERIMENTS.md` is the guide.

* **Validation designs** [plan WS-24, K.4, GAP-02, ADR-0073]. An experiment
  states how its search is validated. `ExperimentSpec.validation` takes
  `FullSample` (ADR-0072's), `WalkForward`, `CrossValidated` or
  `CombinatorialPurged`, every choice stated -- sizes, the selection measure,
  the `PurgeSpec`, a declared `warm_up` and the lockbox.
  * **The folds are research's.** They come from `walk_forward_splits`,
    `cross_validation_splits` and the new `combinatorial_purged_splits` (CPCV,
    with its paths), over the dataset's instants before the lockbox.
  * **A trial's window.** A `TrialSpec` carries a `TrialWindow`: what its
    runner may fit on, what it is scored on, and where its run starts. The
    declared warm-up before a scored window is run and never scored. A CPCV
    split's test groups are trials of their own (`TEST`, the phase naming the
    group).
  * **Unchanged identities.** A full-sample experiment's identities are
    ADR-0072's: the reference experiment's pins hold.
* **Walk-forward over backtests** [plan WS-24, K.4, ADR-0073]. Each trial's run
  is restricted to its warm-up and window.
  * **The scored series.** It is the periods ending inside the window: the
    warm-up is run and never scored.
  * **Selection.** After a fold's `SELECT` trials are recorded, the ledger
    selects the best completed candidate by the design's measure, ties to the
    first, and runs the selection on the fold's test window (`report_trial`).
    `run_experiment` runs both stages, and a resume derives the second from
    the recorded first.
  * **The record.** `ExperimentRecord` gains `selections` and `out_of_sample`,
    the selections' test-window series joined, written only when present.
    A spawned walk-forward experiment equals the sequential one: a worker
    finds a test-window trial among `every_trial`
    (`tests/integration/test_walk_forward_over_backtests.py`).
* **Cross-validation and CPCV over backtests** [plan WS-24, K.4, D-54-5,
  ADR-0073]. Every candidate is backtested on every fold's validation window,
  or every test group of every CPCV split.
  * **The selection.** The candidate with the best mean score over every fold
    or path is `selected`; a candidate that did not complete everywhere is
    counted and never selected.
  * **CPCV's paths.** A CPCV record's `paths` holds each candidate's paths,
    its test groups' series joined, each a history of the whole sample. A
    spawned CPCV experiment equals the sequential one
    (`tests/integration/test_cv_and_cpcv_over_backtests.py`).
* **The statistics over a ledgered experiment** [plan WS-06, K.3, ADR-0073
  section 7]. `alphalab.lifecycle.assessment` reads ADR-0054's statistics from
  the ledger.
  * **The family.** `trial_matrix_of(spec, ledger, record, path=...)` gives one
    column per candidate that completed everywhere it was scored:
    * a full-sample experiment's completed trials, whose identity is the
      record's `matrix_id`;
    * a walk-forward or cross-validated experiment's fold series, joined when
      the windows tile the sample;
    * one CPCV path, which the caller names.
  * **The statistics.** `assess_experiment` returns an `ExperimentAssessment`
    holding PBO, the deflated Sharpe ratio of the family's best, and White's
    Reality Check and Hansen's SPA against a declared benchmark. Every choice
    each statistic takes is required. The family count, every trial recorded,
    stands beside them.
  * **A stated `N`.** `EffectiveTrials(count, reason)` gives the deflation a
    smaller effective number of trials, recorded with its reason, as ADR-0073
    section 7 allows.
  * **Members without a dispersion.** A member with no dispersion is left out
    of the deflation's trial Sharpe ratios and of `N`, and named (`flat`). A
    member whose performance relative to the benchmark is constant is left
    out of SPA, and named (`constant`). Research refuses both; nothing invents
    a value for them.
  * **The identity.** `assessment_id` digests the record, every choice, the
    exact results and the members left out, under
    `alphalab.experiment_assessment.v1`. It is pinned, and CPython 3.12, 3.13
    and 3.14 agree on it (`tests/integration/test_experiment_assessment.py`).
* **Selection-aware promotion evidence** [plan WS-24, K.4, ADR-0073 section
  8]. `ValidationMethod.EXPERIMENT` is appended: no member's name and no
  evidence identity moves, and `test_persisted_enum_names.py` pins the name.
  * **The evidence.** `evidence_from_experiment(spec, record, assessment,
    subject, produced_at)` records an assessed experiment. It always carries
    the family count, `EXPERIMENT_FAMILY_METRIC` (`"experiment.trials"`),
    beside PBO, the Reality Check, SPA, the selection's Sharpe ratio and the
    `N` of its deflation. Each metric is the same on every host. The deflated
    Sharpe ratio is host-libm arithmetic, so it is read from the assessment
    (ledger FUT-051).
  * **The refusal.** `evaluate_policy` fails `EXPERIMENT` evidence that does
    not state that count as a whole number of trials, under every policy. A
    promotion on it is refused, so nothing is promoted on a selection that
    hides the search behind it
    (`tests/integration/test_selection_aware_promotion.py`).
* **S-13: event-driven alternative data, validated over backtests** [plan
  S-13, ADR-0073 section 10]. A strategy trades surprises, observations each
  delivered when it was published. Its eight event-window variants are
  validated walk-forward in a ledger, assessed with PBO, SPA and the deflated
  Sharpe ratio, and promoted only on selection-aware evidence.
  * **Every variant counted.** The ledger counts every variant in every fold.
  * **The revision proof.** The experiment is run twice, a late vintage flipping
    or confirming a surprise. Every decision, return and selection made before
    the revision is published is the same in both
    (`tests/integration/test_event_driven_alt_data.py`).
* **M5's leak tests and mutation series** [plan WS-24, ADR-0073 section 9].
  * **The tests.** They hold:
    * a design's purge and embargo in every trial's fit window;
    * a designed experiment's lockbox kept from every trial, and read once;
    * a tie going to the first candidate, at every level;
    * a trial that failed mid-window, or a candidate incomplete on a fold,
      never selected;
    * a CPCV family read on the path named.
  * **The series.** `mutation_v4_3.py` gains the VD series, the four leaks
    among it.
* **WS-06's PBO budget** [plan WS-06 item 15].
  `benchmarks/benchmark_selection_statistics.py` judges PBO with `S = 16` over
  100 trials of 2,520 periods against 60 seconds.
* **The validation and selection-bias guides** [plan WS-24, WS-06, RK-08].
  `docs/EXPERIMENTS.md` gains sections 8 to 11: designs, windows, purge and
  embargo, selection, the assessment, the evidence and alternative data.
  `docs/SELECTION_BIAS.md` says what PBO, the deflated Sharpe ratio, the
  Reality Check, SPA and MinTRL each measure, assume and do not say. None is a
  probability of loss.
* **Econometrics: unit-root and cointegration tests and their published
  tables** [plan WS-07, N6, GAP-11, ADR-0074]. A new package,
  `alphalab.econometrics`, imports only `alphalab.common`.
  * **A series' identity.** `series_identity` and `system_identity` derive the
    data's identity from its values, never from a name.
  * **Published tables.** `critical_values` holds MacKinnon (2010)'s response
    surfaces, MacKinnon (1994)'s p-value approximations and KPSS (1992)'s table,
    each held to its published values. Beyond a table, a p-value is a bound
    (`PBound`), never extrapolated.
  * **The tests.** `augmented_dickey_fuller`, `phillips_perron` and `kpss` take
    every choice stated: the deterministic terms, the lags or the criterion
    choosing them, the bandwidth (fixed, or Schwert's exactly) and the largest
    condition number. Each returns its statistic, critical values, p-value,
    and its regression's `Estimate`.
  * **A transcription's errors, found.** The 2010 tables were generated from
    the paper itself. A widely used transcription differs from it in four
    rows, and the tests pin each to the paper.
  * **Engle and Granger's test.** `engle_granger` regresses one series on one
    to eleven others, with a constant at least, and tests the residuals for a
    unit root with no deterministic terms. Its `CointegrationTest` returns:
    * the t-statistic;
    * MacKinnon (2010)'s critical values for the number of series;
    * MacKinnon (1994)'s p-value, up to six series (beyond that, only the
      critical values are published and the p-value is `None`);
    * both regressions' `Estimate`s. The cointegrating regression's
      `beta_1` is a pair's hedge ratio, and its identity is the series' in
      order: y on x is not x on y.
  * **The same bits on every host.** The tests' statistics, hedge ratios,
    critical values and estimate identities are pinned, computed identically
    under CPython 3.12, 3.13 and 3.14
    (`tests/regression/test_econometrics_values_are_pinned.py`).
  * **Johansen's tests.** `johansen` tests a system of two to twelve series
    under each of Osterwald-Lenum's five cases (`JohansenCase`), with fixed
    lags. Each rank's `JohansenRank` has the trace and maximum-eigenvalue
    statistics with their critical values and p-values, and `JohansenTest`'s
    estimate has the eigenvalues and normalized eigenvectors with the
    eigensystem's convergence report. Every value is class 2: the logarithms
    are `Decimal`'s.
  * **The Ornstein-Uhlenbeck fit, and its half-life** [OFE-007, reopened by
    ADR-0074]. `fit_ornstein_uhlenbeck` fits `dX = θ (μ - X) dt + σ dW` by its
    exact discretisation and returns two estimates:
    * the AR(1) regression;
    * `θ`, `μ`, `σ` and the half-life `ln 2 / θ`, each with its delta-method
      standard error.

    It refuses a coefficient outside `(0, 1)`, where no mean reversion is
    measured. Every value is class 2. The decay profile in `factor_library`
    stays the measurement it was.
  * **The VECM of a stated rank.** `fit_vecm` takes the relations from
    Johansen's eigenvectors, normalized so that the first `r` series' block is
    the identity, then fits each equation's `α`, `Γ` and unrestricted terms by
    least squares, each with its standard error, and the residual covariance.
    It returns a `VecmFit`, every value class 2.
  * **ARMA models.** `fit_arma` fits an ARMA(`p`, `q`) about zero or a mean,
    by conditional least squares (class 2) or the exact Gaussian likelihood
    by the Kalman filter (class 3). BFGS moves in partial autocorrelations,
    so every estimate is stationary and invertible. `select_arma` chooses the
    order by AIC or BIC over a grid, every candidate scored on one sample.
  * **Vector autoregressions.** `fit_var` fits a VAR by least squares,
    equation by equation, each coefficient with its standard error, and the
    residual covariance over `T`. The lags are a fixed count, or AIC or BIC
    choosing among candidates fitted on one sample, through `Decimal`
    logarithms of the residual determinant. It returns a `VarFit`, every value
    class 2.
  * **GARCH, GJR-GARCH and EGARCH.** `fit_volatility` fits each (1, 1) by
    Gaussian likelihood, BFGS moving in coordinates admissible by
    construction: persistence below one, or `|β| < 1`. The start, tolerance,
    limit and step are stated, and the standard errors invert the curvature.
    It returns a `VolatilityFit` with the conditional variances and the
    persistence. The estimate is class 3, with BFGS's convergence report.
  * **The Kalman filter and the RTS smoother.** `kalman_filter` filters a
    `LinearGaussianModel` -- the transition, the covariances and the initial
    state, with the observation matrix given at every step -- in Joseph's
    form, and `rts_smoother` smooths back to the initial state. For given
    parameters every mean and covariance is class 2; the log-likelihood is
    class 3.
  * **The local level and the time-varying beta.** `fit_local_level` and
    `fit_time_varying_beta` fit their variances by likelihood from a diffuse
    start, conditioned exactly on the first observations. In the second,
    each beta is a random walk and the intercept is absent, fixed or
    drifting (`Intercept`). A `StateSpaceFit` holds the estimate, class 3
    with BFGS's report, and the filtered and smoothed states: a pair's
    hedge ratio, observation by observation. A drift the likelihood cannot
    inform is refused, to be stated fixed.
  * **Regime models: the Gaussian HMM and the Markov-switching regression**
    [OFE-010, reopened by ADR-0075]. `fit_gaussian_hmm` and
    `fit_markov_switching_regression` fit `K` states by EM, through
    Hamilton's filter and Kim's smoother, scaled. Each returns a `RegimeFit`:
    * the estimate: means or coefficients, variances, the transition matrix
      and the initial distribution, with standard errors from the observed
      information;
    * the filtered and smoothed probabilities, and the Viterbi path.

    The states are ordered by mean, the regression's by variance. The start
    is explicit or `QuantileStart`. A collapsing state is refused with
    `CollapsedStateError`, which names it. Every value is class 3.
  * **Fama-MacBeth's two passes** [WS-25]. `factor_library.fama_macbeth`
    regresses the forward returns across assets on several factor panels at
    each instant, and averages the coefficients over time. Each factor's
    premium comes with Newey and West's standard error at a stated lag and
    its t-statistic. A cross-section too small, or one whose design is
    ill-conditioned, is skipped and counted by its reason. The estimate is
    class 2, and its data identity covers every value the regressions read.
  * **Principal-component factors** [WS-25].
    `analytics.principal_component_factors` keeps a positive definite
    covariance's `k` largest principal components as a `FactorStructure`:
    eigenvector loadings, eigenvalue variances, and the left-out components'
    share of each asset's variance as its specific variance. A singular
    covariance is refused, for the caller to regularize with a recorded
    derivation. Every value is class 2.
  * **S-02's screen: candidate pairs tested, the family corrected.**
    `research.cointegration_screen` runs Engle and Granger's test on every
    candidate pair over one stated sample and corrects the whole family by a
    stated procedure at a stated level. It returns every pair's result:
    * the test, its hedge ratio, or why the test refused it;
    * the corrected family, in which a refused pair counts with a p-value of
      one and a bounded p-value enters on its conservative side.

    Its `screen_id` covers the pairs, the series' identities over the
    sample, the choices and the class-2 statistics. The same candidates run
    as a ledgered experiment's trials, each fitting its pair on its own
    window, so a selected pair's evidence carries the search behind it.
  * **The econometrics guide.** `docs/ECONOMETRICS.md` says what each
    estimator measures, which choices it requires, how to read its result
    and what it refuses.
  * **Johansen's tables, verified.** `johansen_critical_values` and
    `johansen_p_value` read MacKinnon, Haug and Michelis (1996)'s Tables 1 to
    5, decoded from the paper's own text. They are held three ways: by their
    structure; by the chi-square rows the theory gives; and by the authors'
    program's values, as independently transcribed, within 0.035 of each.

* **M6's mutation series** [plan WS-07, WS-25, ADR-0074, ADR-0075].
  `mutation_v4_3.py` gains the EC series: 40 mutations over every M6 module,
  each caught by a test that exercises what it breaks.
  * **Tests added with it.** They hold:
    * a Viterbi tie going to the lower state;
    * Fama-MacBeth's standard error as Newey and West's at the stated lag;
    * the likelihood's curvature of a quadratic as its matrix inverted;
    * each VAR criterion scored on the maximum order's sample;
    * the local level's filter at its closed-form steady state.
  * **An MA(2) recovered.** Flipping the MA polynomial's sign cannot move an
    MA(1): it only mirrors the coordinate. An MA(2) with complex roots, whose
    coefficients sum above one, is now among the recovery cases, and only the
    right sign reaches it.

* **The research model protocol: a trained model is its bytes** [plan WS-08,
  N8, GAP-12, ADR-0064].
  * **`ml.Model`.** A model states its `model_kind` and every hyperparameter
    as a parameter value, and `fit` returns a new fitted model without
    changing itself. `predict` gives one value per row, a probability for a
    classifier, and refuses rows that name other features or name them in
    another order. `capture` gives canonical bytes, and `restore` refuses
    bytes that are not the model's own capture.
  * **`ml.TrainingSet`** states its feature names, rows, labels and any
    positive weights, and its `training_id` is derived from those values.
  * **The artifact binding.** `ml.train_model` fits, files the capture in an
    `ArtifactStore` and returns a `TrainingRecord`: the artifact id
    (`alphalab-artifact:sha256:<hex>`), the kind, the hyperparameters, the seed
    and the training set's identity. `ml.restore_model` reads the bytes back
    through the store's verification. A strategy that declares the id among
    its parameters carries the model in its fingerprint.
  * **Three reference models, in pure Python, captured as canonical JSON.**
    * `RidgeRegression`, class 2: the same bytes on every host.
    * `LogisticRegression`, by Newton's method. Separated classes are refused
      without a penalty.
    * `GradientBoostedTrees`, the oracle for boosting adapters. It is class 2
      with the squared loss, and subsamples by SHA-256 of its seed.

    Their artifacts are pinned under CPython 3.12, 3.13 and 3.14
    (`tests/regression/test_model_artifacts_are_pinned.py`).

* **Point-in-time labels and panels** [plan WS-08, I.3, GAP-13, ADR-0064].
  * **Labels that know when they became known.**
    * `ml.fixed_horizon_labels`.
    * `ml.triple_barrier_labels`: declared barriers on a declared rolling
      volatility.
    * `ml.meta_labels`: the barriers oriented by a primary side.

    Each label carries its start, its end and its return. What cannot be
    labelled is counted, never invented.
  * **`ml.average_uniqueness`** weighs labels by how much of what they span
    they share with no other label, among the rows a training set holds.
  * **`ml.point_in_time_panel`** joins the factor library's feature panels to
    labels, event by event.
    * `known_by` and `at` take rows point-in-time.
    * `purge_policy` gives research's splitters the label ends.
    * Changing every price after a boundary changes nothing in the panel
      known by it (`tests/unit/ml/test_point_in_time.py`).

* **Searches beyond the grid, every configuration counted** [plan WS-08, I.4,
  N17, ADR-0064].
  * **Drawn spaces.** `research.random_space` and
    `research.latin_hypercube_space` draw a `ParameterSpace` over uniform,
    log-uniform, integer and choice axes. They draw from SHA-256 of the seed,
    so a space and every trial identity built on it are the same on every
    host. A log-uniform axis maps through `decimal`'s correctly rounded
    logarithm.
  * **Successive halving.** `lifecycle.run_successive_halving` runs
    `research.SuccessiveHalving`'s rounds. Each round is a child experiment,
    and keeps the best fraction by `lifecycle.candidate_scores`, the mean
    score that cross-validation selects by. Every configuration any round
    evaluated is a trial in the ledger, and the `HalvingRecord` counts them
    all.

* **Feature Store reads as of an instant** [plan WS-08, I.3, GAP-13,
  ADR-0064].
  * **The timeline.** `FeatureStoreState` keeps every approved write in a
    timeline, each value known from the later of when it was computed and
    when it was written.
  * **`feature_store.value_as_of`** returns what a read at an instant would
    have returned. A backfill written late never answers for an earlier
    instant.
  * **`ml.build_dataset_as_of`** builds a dataset as of an instant. Writes
    after it change nothing in it.
  * **The old builder.** `build_dataset_from_feature_store`, unchanged, reads
    the latest writes and is now documented as not point-in-time.

* **The core imports no third-party package** [plan WS-09, AC-38, ADR-0057].
  * **The sweep.** An AST sweep over every module of `alphalab` holds each
    import statement, and each import by a name written in the source, to
    the standard library or AlphaLab itself.
  * **`tzdata` read as data.** The environment's record of the `tzdata`
    package's version, the one name the core imported for itself, is now read
    from the package's source without executing it. The recorded version is
    the same.

* **The first optional distribution: `alphalab-models`, with a scikit-learn
  adapter** [plan WS-09, ADR-0057, ADR-0064].
  * **The distribution.** `distributions/alphalab-models` is a package of its
    own: version 0.1.0, depending on `alphalab >=4.3,<5`, with scikit-learn as
    an extra.
  * **The adapter.** `alphalab_models.sklearn.SklearnModel` wraps any
    estimator in the model protocol.
    * It fits a clone, giving it the seed as its `random_state`.
    * It predicts from named features: a classifier's probability of the
      label 1, or a regressor's value.
    * It captures scikit-learn's own pickle under a canonical header of
      versions and a digest, keeping the bytes it was captured as, since
      scikit-learn's pickles do not round-trip.
    * A restore under another scikit-learn version is refused. Restoring
      unpickles, and the adapter states the trust that needs.
  * **Its own CI.** It runs in its own cells,
    `.github/workflows/optional-distributions.yml`, across CPython 3.12 to
    3.14 and its scikit-learn range. The core's CI installs no optional
    distribution, and the core's mypy excludes `distributions/`. It is not
    published (owner decision D-W3).

* **XGBoost and LightGBM adapters, through their own model formats** [plan
  WS-09, I.2, ADR-0057, ADR-0064].
  * **The adapters.** `alphalab_models.xgboost.XGBoostModel` wraps
    `XGBClassifier` and `XGBRegressor`, and
    `alphalab_models.lightgbm.LightGBMModel` wraps `LGBMClassifier` and
    `LGBMRegressor`. Each is a new extra, `xgboost` and `lightgbm`.
  * **The capture.** The payload is the framework's own serialisation:
    XGBoost's JSON model, or LightGBM's model text. A restore parses it and
    unpickles nothing.
  * **The parameters.** The header states the estimator's parameters exactly,
    and a restore constructs the estimator from them. A parameter that is
    code, or a mapping, is refused when the model is made.
  * **Prediction.** A model predicts through the booster its payload loads,
    after a fit as after a restore. A classifier is binary and predicts the
    probability of the label 1.
  * **The seed.** The ledger's 64-bit seeds enter each framework's range:
    modulo 2**32 for XGBoost, 2**31 for LightGBM. LightGBM records its thread
    count in the bytes, so the README tells you to state `n_jobs`.
  * **Its CI.** The cells run the latest of scikit-learn, XGBoost and LightGBM
    on CPython 3.12 to 3.14, and the lowest declared on 3.12: scikit-learn 1.7,
    XGBoost 3.0, LightGBM 4.6. The README's compatibility matrix states the
    ranges.

* **S-07: supervised research end to end** [plan S-07, WS-08, WS-09,
  ADR-0064].
  * **`examples/81_search_train_and_trade_a_model.py`.**
    * A momentum rule's side is meta-labelled by a triple barrier and joined
      to the features known at each event.
    * The core's gradient-boosted classifier is searched by successive
      halving over purged cross-validated backtests. All 33 trials are
      counted, and the lockbox is held back from every one of them.
    * The chosen configuration is trained on every label known before the
      lockbox, filed by its bytes, traded by its artifact id and restored byte
      for byte, and the lockbox is read once.
    * Another artifact is `INPUTS_DIFFER`. A rerun with the same one is
      `REPRODUCED`.
  * **The tests.** `tests/integration/test_supervised_research_end_to_end.py`
    holds it. So does `alphalab-models`' suite, with each framework's boosting
    classifier: scikit-learn's, XGBoost's and LightGBM's. The example joins the
    installed smoke test.
  * **What it found.**
    * The example's first runner fitted labels realized inside the lockbox. A
      runner now takes only labels known before it.
    * The adapter passed the ledger's 64-bit seeds to scikit-learn unchanged.
      They now enter modulo 2**32.
    * It also read any `TypeError` as a missing `sample_weight`. It now asks
      `has_fit_parameter`.
  * **The halving record.** `lifecycle.HalvingRound` keeps the round's
    experiment, so a lockbox is read through the last round.

* **The machine-learning guide** [plan WS-20, GAP-49]. `docs/ML.md` covers:
  * the model protocol and the reference models, each with its numerical
    class;
  * filing, declaring and restoring a model by its bytes;
  * labels that carry when they became known, point-in-time panels and
    weights by uniqueness;
  * searches counted in the ledger;
  * framework adapters, and the trust a restore needs;
  * S-07 end to end.

  The deep-learning and reinforcement-learning guides are M12's.
* **WS-08's dataset budget** [plan WS-08 item 15].
  `benchmarks/benchmark_ml_datasets.py` builds a point-in-time training set
  for 500 assets over 2,520 days and judges the build against 60 seconds. The
  build covers two feature panels, triple-barrier labels, the panel, and its
  uniqueness weights.
* **M7's mutation series** [plan WS-08, WS-09, ADR-0064].
  `mutation_v4_3.py` gains the ML series: 35 mutations over every M7 module,
  each caught by a test that exercises what it breaks.
  * **Tests added with it.** They hold:
    * a logistic fit stopping at the first Newton step within its
      tolerance, never a step early;
    * a candidate that failed one fold left unscored, never given the mean of
      the folds it completed;
    * the volatility estimate unmoved by closes after its event.
  * **A false catch, restated.** One mutant called a function `labels.py`
    never imports, so every test it failed raised a `NameError`, not the
    defect. It is restated in the module's own names. A sweep of every
    mutation in the table found no other mutant calling a name its module
    lacks.

* **The capture's trace, written faster, byte for byte** [PC-07, ADR-0055].
  At M5's checkpoint, a hosted runner measured series and trace at 15.0
  percent of a run at one trade density (CPython 3.12, Ubuntu): over PC-07's
  ceiling, a failed gate taken to the owner. Every change below leaves the
  trace's text as it was, so every pinned `trace_id` holds. PC-07's limits
  are unchanged.
  * **One lookup, one template.** The trace's writer finds each value's
    writer in one lookup by its exact type, and writes each record from one
    template. On the reference machine series and trace cost 10.9 to 12.8
    percent, from 12.1 to 13.3. The owner approved this change on 2026-11-16.
    Hosted runners then read 11.9 to 16.8 percent on CPython 3.12, over the
    ceiling at a trade on every eighth record, a failed gate. They read 10.8 to
    13.1 percent on CPython 3.13 and 10.7 to 14.7 on 3.14.
  * **The chain in batches.** The trace takes each step's entries as the step
    ends and computes their links 64 steps at a time: one link per step, in
    step order, as before. A link computed between two of the run's steps ran
    on code and data the step had pushed out of the processor's caches. A step
    the trace cannot write still fails the capture before anything the run did
    after it. A log the run left as it was is no longer read, and a log the run
    grew is read in one call (`append_log._since`). On the reference machine
    series and trace cost 7.6 to 8.9 percent.
  * **Measured on hosted runners.** In benchmarks run 43794814136 on
    `61b4793`, series and trace read 7.6, 7.3, 8.0 and 7.8 percent on CPython
    3.12 (Linux), 10.5, 8.2, 8.4 and 9.2 on 3.13, and 7.0, 9.5, 9.1 and 8.5 on
    3.14, at a trade every 1, 2, 4 and 8 records. On macOS the same run read
    figures that cannot all be true. Two cells exceeded the ceiling, at 15.5,
    22.2 and 25.3 percent, beside a series alone dearer than series and trace,
    which include it, and a capture cheaper than none. Those are failed gates,
    recorded as such. The capture benchmark now keeps the fastest of nine
    samples, not three (TD-35), and hosted macOS runs only that benchmark.
  * **Judged on paired ratios.** On nine samples (benchmarks run 43818953549,
    `0095775`) macOS still read impossible figures. On 3.12 it read 16.8
    percent at one density, a failed gate, beside a series alone dearer than
    series and trace. On 3.14 it read series and trace at -6.7 percent, and on
    3.13 at -7.9, a run the old verdict passed though it proved nothing. The
    benchmark now runs the four workloads back to back in each of nine rounds
    and judges the median of each round's ratio. A figure that contradicts
    another fails as INCONSISTENT, beside any limit it is over (TD-36). On the
    reference machine series and trace read 7.5 to 8.7 percent this way, and
    the series alone 1.2 to 3.6.
  * **PC-07 passed, judged on hosted Linux** (the owner's decision,
    2026-11-16).
    * **Linux decides.** Hosted Linux x86-64 under CPython 3.12, 3.13 and 3.14
      is authoritative, judged by the paired median on unrounded figures, with
      the 10 and 15 percent limits unchanged.
    * **The reference machine monitors.** A fixed, documented machine reads the
      benchmark for regressions and comparison, never in place of a failed
      Linux gate.
    * **macOS reports only.** Its timing is diagnostic: printed, an unreliable
      figure named so, never a pass. macOS stays in the functional CI matrix.
    * **The result.** In benchmarks run 43821336553 (`3a95cef`) every Linux
      cell passed. The series alone read at most 4.55 percent and series and
      trace at most 9.92 (CPython 3.12, a trade every 2 records).

* **Fill at the next open** [plan WS-11, GAP-18, ADR-0060, D-V4].
  `FillTiming.NEXT_OPEN` holds every simulated order to its asset's next event,
  as `NEXT_EVENT` does. There, a market order's turn at a bar fills at the bar's
  **open**, where `NEXT_EVENT` fills it at the close. That is what an order sent
  after one close meets at the next open, a gap included.
  * **The fill's record.** It is stamped at the event that delivered the bar,
    as an `OPG` auction fill is. Limit and stop orders, which already meet the
    next bar from its open, are unchanged, and a quote, trade or tick has no
    open.
  * **The intraday opening rule.** With a calendar declared for the listing
    venue, a pre- or post-market bar gives no order a turn, though what is due
    still expires. So an order decided after a session's last bar fills at the
    next session's first bar's open.
  * **What does not change.** The default stays `SAME_EVENT` throughout 4.x;
    5.0 makes `fill_timing` required (D-V4).
  * **The pipeline snapshot's version 9.** It is written only when a run
    declares one of M8's execution options, so a run declaring none still
    writes version 8, byte for byte. A payload whose version is not the one its
    configuration implies is refused.
  * **The tests.** Hand-calculated fills at daily and one-minute bars across a
    session boundary are held by `tests/regression/test_next_open.py`. The
    independent accounting ledger now holds daily bars under every fill timing,
    each fill's price checked against its timing's rule.

* **A remainder can keep working, and a cap can refuse data without sizes**
  [plan WS-11, GAP-38, ADR-0060].
  * **`RestRemainder`.** It is declared on `ExecutionPipelineConfig.remainder`
    as `RestRemainder(events=n)` or `RestRemainder(seconds=s)`. What a partial
    fill leaves of a market order then keeps working, a market attempt at each
    of its asset's following events, for `n` of them or `s` seconds. A turn
    that fills nothing counts against the rest. When the rest ends, the
    remainder is cancelled and its reservation freed.
  * **What does not change.** Without the policy, a remainder is cancelled in
    the step that partially filled it, as before (ADR-0014 decision 3). An
    immediate-or-cancel or fill-or-kill order is withdrawn after its first turn
    whatever the policy.
  * **What is recorded.** Each order's allowance lives in its metadata, which
    the OMS snapshot already carries, through `OMSEngine.annotate`. That
    transition logs no event. `execution_assumptions` appends the policy to the
    fill policy's description only when declared, so every experiment identity
    holds.
  * **`StrictLiquidityCappedFill`.** `LiquidityCappedFill`'s cap, refusing an
    event that shows no size with an `ExecutionValidationError` that names the
    asset and instant, where the lenient cap fills in full. It is a new class,
    since a new field on `LiquidityCappedFill` would move every capped run's
    identity.
  * **The tests.** `tests/regression/test_remainders_and_strict_caps.py` holds
    hand-calculated fills. The independent ledger draws each remainder policy.

* **Latency can keep an order from the market** [plan WS-11, GAP-19, ADR-0060].
  `ExecutionPipelineConfig.latency_pricing` says what the simulator's latency
  model does.
  * **`LatencyPricing.STAMP`, the default.** The latency moves a fill's
    timestamp and nothing else, as before.
  * **`LatencyPricing.POST_LATENCY_EVENT`.** No order meets the market before
    its latency has passed. Its first turn is its asset's first event at or
    after the decision instant plus the latency model's draw for the order,
    and the fill is stamped at that event. Events before then pass it by, so a
    latency longer than a bar fills at a later bar's price.
  * **An order arriving within a bar.** At the intraday bar its latency ends
    within, the order meets the bar's close alone, as an order placed at that
    bar does: the bar's open and range came before it was in the market. Under
    `NEXT_OPEN` too it fills at that close, never at an open from before it
    arrived. A daily-or-longer bar is a session, met from its open.
  * **On its way.** The order has no turn and no queue place, and starts from
    an unknown queue when it reaches the market. A day order whose session
    closes meanwhile expires. One reaching the market after a halt has ended
    did not wait for the reopening auction.
  * **What does not change.** A same-event order with no latency trades at its
    event. An execution plan's children are worked at the events their
    algorithm schedules.
  * **What is recorded.** The order's ready instant and first turn live in its
    metadata. The pipeline snapshot writes the pricing only when declared, at
    version 9, and `execution_assumptions` appends it to the latency's
    description only when declared.
  * **The tests.** `tests/regression/test_latency_pricing.py` holds
    hand-calculated fills. The independent ledger draws each pricing and checks
    that no fill comes before its order's latency has passed.

* **An execution plan's children wait their turn in the queue**
  [plan WS-11, GAP-44, ADR-0061]. `BacktestEngine.run`, `ReplayBacktest.run`,
  `run_captured` and `alphalab.api.backtest` take an execution plan and a queue
  model together, where they refused the pair. The result is an
  `AlgorithmicQueuedResult`: an `AlgorithmicResult` that holds the queue book
  too, its execution assumptions naming the model.
  * **Which children.** The plan's limit children, which can rest. Each joins
    its price level's queue from the event it was released at, and fills only
    as far as the model says has reached the front, the fill policy deciding
    within that. `ExecutionPipeline.work_child` takes the model's answer as
    `queue_turn`. Market children never rest and are unchanged.
  * **What the book keeps.** A place for each limit child still working: an
    expired slice, or a filled or cancelled child, leaves it. A paused replay
    keeps both books, in the fields its payload already had, and resumes to the
    same result.
  * **What does not change.** A queue model is still refused on a run that
    routes to a venue. A run given only a plan, or only a queue model, keeps its
    result type and identities.
  * **The tests.** `tests/integration/test_plans_with_queues.py` holds
    hand-calculated fills from the queue suite's records.

* **A strategy hears its children's fills** [plan WS-10, GAP-45, ADR-0061].
  Under an execution plan a strategy's order is a parent, worked in children.
  A strategy that defines `on_child_fill` and subscribes to `child_fills` (or
  `*`) now hears each child's fill at the event it happened, where until now it
  learned of them only through its book.
  * **`ChildFillStrategyProtocol` and `ChildFillReceived`.** The event carries
    the child, the parent order, the fill, its price, the parent's side and the
    strategy's signed share, divided as a `FillEvent`'s is.
    `defines_on_child_fill` says whether a strategy has the hook, and
    `BaseStrategy`'s answers nothing. `Topic` gains `CHILD_FILLS`, appended.
  * **An answer is an intent like any other.** It rests until its asset's next
    event; under a plan a new order is a parent the plan then works.
    `ExecutionPipeline.deliver_child_fills` delivers and routes; the
    algorithmic driver's `work` takes the context factory as a keyword, and
    both historical drivers give it.
  * **The pattern, codified.** A strategy capability added after the ten hooks
    is an optional protocol with its own ADR, dispatched only to the strategies
    that define its hook, never a new method on `StrategyProtocol`. The strategy
    package's documentation and `docs/COMPOSING_STRATEGIES.md` state it.
  * **What does not change.** `StrategyProtocol`, and every run whose strategies
    do not define the hook.
  * **The tests.** `tests/integration/test_child_fill_feedback.py` holds
    hand-calculated deliveries from the queue suite's records.

* **A package trades its legs together, all or none** [plan WS-11, GAP-26,
  ADR-0062]. An intent of `IntentKind.PACKAGE` names its legs in `Intent.legs`,
  each a `Leg(instrument, ratio)`. Its `target` is the signed number of
  packages, so a leg trades `target * strength * ratio`.
  * **Netted whole, approved whole.** Packages with the same legs and terms net
    across strategies, and never with an order for one instrument. Each is
    allocated as its legs at their ratios whatever the run's sizing model, and
    risk approves or refuses it as one decision.
  * **Filled at one instant.** The legs are linked orders, worked only
    together, at the close of an instant that priced every leg, under the run's
    fill timing. Every leg fills in full or none does. Under `CANCEL` an
    unfilled package is withdrawn whole; under a resting remainder it keeps its
    turns. `RunEngine.close_slice` and `ExecutionPipeline.close_slice` do this
    work, and `close_slice` takes the run's fill policy as a keyword.
  * **Refused whole, and recorded.** A package of fewer than two legs, a leg
    twice, a zero ratio, an unpriced leg, terms other than a market order's, a
    leg off the run's whole units, or under an execution plan or a venue is
    refused and recorded as a `PackageRefused`. A cancel or amend naming one leg
    is refused.
  * **What is recorded.** Each leg's metadata holds its package, and each leg's
    `FillEvent` and `OrderEvent` carry `package_id`. No snapshot schema moves,
    and a run that places no package is unchanged.
  * **The tests.** `tests/integration/test_package_intents.py` holds
    hand-calculated fills of a pair.

* **The conservative choice in one call** [plan WS-11, GAP-53, ADR-0060].
  `alphalab.runtime.conservative_execution(pipeline, *, costs,
  participation_rate, latency)` returns a pipeline configuration and a fill
  policy that assume nothing generous. They fill at the next open
  (`NEXT_OPEN`), keep an order from the market until its latency has passed
  (`POST_LATENCY_EVENT`), and take no more than `participation_rate` of what
  an event shows (`StrictLiquidityCappedFill`).
  * **What it requires.** The costs, the participation rate and the latency
    are the researcher's to state: a cost model that charges nothing is
    refused, since a builder that invented costs would put a number nobody
    chose into a run.
  * **What does not change.** Every default. The builder states its choices,
    and `execution_assumptions` reports them, its `optimistic` empty.
  * **The tests.** `tests/regression/test_conservative_execution.py` holds a
    hand-calculated run.

* **An execution model per venue** [plan WS-26, GAP-17, FUT-045, ADR-0061].
  `ExecutionPipelineConfig.venues` maps each declared venue's code to a
  `VenueExecution`, the simulator whose costs and latency fill the orders
  routed there. Empty, the default, is one simulator for every order, as
  before.
  * **Every simulated order is routed.** It goes to the venue its new
    `OrderTerms.venue` names, else to the venue the run's `router` chooses
    (`CheapestVenue`, by each venue's own cost model at the deciding event),
    else to its instrument's listing venue when declared. One none of these
    routes is refused, never filled by a model nobody chose.
  * **The routed venue's model fills it.** Its simulator prices and stamps the
    fill, and the report carries the venue, so a run's costs reconcile per
    venue. Each order records where it went, how and when, in its metadata. A
    plan's children fill on their parent's venue, and a package's legs are
    routed each.
  * **Crypto venues.** `alphalab.crypto.crypto_venue_execution` builds a
    venue's model from its `VenueSpecification`'s fees.
  * **What is recorded.** The pipeline snapshot writes the venues and the
    router only when declared, at version 9, and `RuntimeObjects` supplies
    them back on restore, each held to its description. `execution_assumptions`
    describes them only when declared. FUT-045 is delivered.
  * **What does not change.** A run declaring no venue keeps its record,
    payloads and identities, and an order's terms naming no venue keep their
    form. The signatures that show default terms -- `Intent`'s and
    `OrderRequest`'s -- now show `venue=None` among them.
  * **The tests.** `tests/regression/test_per_venue_execution.py` holds
    hand-calculated fills at two venues.

* **`examples/82_research_execution_across_venues.py`** [plan S-09 and GR-4,
  WS-26, ADR-0060, ADR-0061]. One purchase researched across two declared
  venues with stated costs.
  * **Queued children at each venue.** A TWAP of limit children waits its turn
    in a queue model at ALPHA, at BETA, and routed between them. Each run's
    commission is attributed to its venue, and its implementation shortfall is
    measured.
  * **A router is what it prices.** `CheapestVenue` prices taking the market,
    and routes the passive order to the venue where it then pays more.
  * **Latency priced.** A market order kept from the market by its venue's
    ninety seconds fills at a later bar than a stamp would say.
  * **GR-4.** A two-venue run's commissions and spend reconcile venue by venue.
  * **The tests.** `tests/integration/test_execution_research_end_to_end.py`
    holds every figure by hand, and the example joins the installed smoke test.

* **The execution-realism guide** [plan WS-11, GAP-53]. `docs/EXECUTION_REALISM.md`
  sets out what a simulated fill assumes by default and how to state the
  cautious choice in each role, starting from `conservative_execution`. It
  covers fill timing and the next open, fill policies and resting remainders,
  latency pricing, queues, plans and their children's fills, package intents,
  and an execution model per venue with routing. It reads `execution_assumptions`
  field by field, naming what each declared option adds, and says what each
  records and what is not here.
* **The independent accounting ledger holds M8's execution** [plan WS-11,
  ADR-0061, ADR-0062]. Its seeded bar runs now draw two declared venues as well:
  each order is charged its routed venue's commission, and its routing is
  recorded. New seeded runs of packages and single orders are booked to the
  cent too. Each package fills at one instant, every leg at its ratio, or no
  leg fills; under an immediate fill, it fills at the first instant that priced
  every leg after its decision and latency.
* **M8's mutation series** [plan WS-10, WS-11, WS-26]. `mutation_v4_3.py`
  gains the XR series: 40 mutations over M8's execution rules, with v3.12's V02
  re-targeted to the held timings, each caught by a test that exercises what
  it breaks.
  * **Tests added with it.** They hold:
    * venues declared without a router, recorded at version 9 and resumed;
    * two contributors to one netted parent, each hearing its own share of
      the child's fills;
    * a child behind its queue, which the fill policy is not asked about;
    * a child cancelled by the run's end, which leaves the queue book;
    * an answer to a child's fill, which rests until its asset's next event.
  * **A mutant restated.** XR17's first form removed a filter that every
    boundary a caller sees repeats -- each pause and the end -- so no output
    could change. It is restated as the end's filter.
* **What M8's options cost a run declaring none** [plan WS-11, WS-26,
  PRF-006]. The plan's budget is one percent of the spine.
  `docs/audit/scripts/spine_overhead.py` measures it against an earlier commit:
  both trees in fresh interpreters, the median of paired ratios, the unchanged
  portfolio engine as the control. Against M7's close a backtest and a replay
  first cost +1.71%. The slice close, the package intake and four per-order
  checks now test for their option before doing its work. A backtest now
  costs +0.05%, a replay +0.67%, the pipeline +0.34%, the OMS +0.19%: within
  the budget, and no outcome changes. `docs/audit/scripts/stress_v4_3.py` gains
  M8's venues scenario: 4,000 orders routed by size between a per-share and a
  per-order venue, each priced by its own, at a cost per record flat over
  ten times the run.
* **The objective protocol** [plan WS-12, ADR-0063, GAP-37]. Construction's
  objectives are open, and every method behind `construct` stays certified.
  * **An objective states what it is.** An `Objective` declares its
    `Convexity` -- `LINEAR`, `CONVEX_QUADRATIC`, `CONVEX` or `NONCONVEX` --
    and its rendering. `construct` sends it to the method its class admits, or
    refuses it before anything is solved.
  * **The five shipped objectives declare theirs.** Minimum variance and
    mean-variance are convex quadratic; maximum diversification, risk parity
    and the robust objective are convex, with methods of their own. Each keeps
    its method and every identity.
  * **A researcher's convex quadratic objective** is a `QuadraticObjective`.
    It states a `QuadraticForm`: a positive multiple of the problem's own
    covariance as the curvature, and a linear term over exactly the universe.
    It is solved by the certified quadratic methods, the factor-structured one
    included, and is identified by its class, its kind and its rendering.
  * **What no certified method takes is refused,** naming why: a non-convex
    objective, a convex one with no method of its own, a linear or quadratic
    one without its form, and a quadratic one under a volatility cap.
  * `ConstructionProblem`'s objective is annotated `Objective`;
    `ConstructionObjective` stays the union of the package's own objectives.
* **The certified linear program** [plan WS-12, ADR-0063, GAP-37]. Construction
  gains its third certified method, and linear objectives with it.
  * **`alphalab.portfolio_optimizer.linear`.** `solve_linear_program` minimizes
    a `LinearProgram` -- costs, rows and a finite range for every variable, so
    it is never unbounded -- by Mehrotra's predictor-corrector interior point
    and an exact finish at a vertex. It returns a `LinearSolution` only with a
    `LinearCertificate` it has checked: a point within the feasibility
    tolerance whose objective is within the convergence tolerance of a proven
    bound, or for `INFEASIBLE` a Farkas certificate. Otherwise the status says
    why, with no point. It uses only IEEE-754 correctly rounded operations, so
    a program gives the same bits on every host. An infeasible program is
    proven once its residual stalls, in a few dozen iterations rather than its
    whole budget; a feasible one that stalls resumes, to the same answer. Each
    Newton system's normal matrix is scaled to a unit diagonal before it is
    regularized, so a row many orders below the largest keeps its direction
    exact near an optimum; a direction past the floating-point range hands the
    program to Phase I.
  * **A linear objective** is a `LinearObjective`. It states a `LinearForm`: a
    cost on each weight, and any `LinearVariable`s and `LinearRow`s its lifting
    adds -- CVaR's threshold and one excess per scenario, say -- each with the
    finite range it implies. `MaximumReturn` is the package's own, and takes
    `LinearCosts` as `MeanVariance` does; `ConstructionObjective` includes it.
  * **Bounded by the constraints, or refused.** Each weight needs a finite
    range the constraints imply: its bounds, a concentration or notional
    limit, or the range a gross-exposure or turnover limit implies. A weight
    left without one is refused, as is a volatility cap, which is quadratic.
    Ranges that cross are `INFEASIBLE` before anything is solved, and an
    infeasible program names the rows and ranges its certificate rests on.
  * **Identity.** A linear objective's problem names its method,
    `solver=linear`. Over a factor structure the structure is never written
    out. No existing problem's identity moves.
* **Scenario risk, certified** [plan WS-12, ADR-0063 section 4, GAP-37].
  Construction minimizes and bounds tail risk over scenarios the researcher
  supplies, through the linear program.
  * **`ScenarioSet`** holds every asset's return in each scenario, in a
    currency and period, kept in the order given and identified by its
    values. Nothing generates one. `ScenarioSet.cvar` and `ScenarioSet.cdar`
    evaluate CVaR and the conditional drawdown at any weights.
  * **`MinimumCVaR`** minimizes the CVaR of the loss at a stated level
    (Rockafellar and Uryasev, 2000). `ConstructionObjective` includes it.
  * **`CVaRLimit` and `CDaRLimit`** bound the CVaR and the conditional
    drawdown of the cumulative sum of returns (Chekhlov, Uryasev and
    Zabarankin, 2005). At level one, `CDaRLimit` bounds the maximum drawdown.
    A sum is linear in the weights and compounding is not, so a compounded
    drawdown is not offered.
  * **A limit of the protocol.** `ConstraintSet` gains `limits`. A
    `LinearLimit` -- the package's or a researcher's -- states its class,
    label, bound, identity lines, a `Lifting` for the linear program, and its
    value at any weights. Construction checks an answer against each limit's
    value as well as the lifting it solved, and reports the values in
    `ConstructionDiagnostics.limit_values`. Limits enter a problem's identity
    sorted, and only when there is one, so no existing identity moves.
  * **What stays refused.** A limit under an objective that is not linear: a
    quadratic objective under a scenario limit has no certified method
    (ADR-0063 section 4).
  * **`weight_ranges`** gives each weight's range as the constraints imply
    it, from which a lifting states its own variables' ranges.
* **A cardinality limit, relaxed, with the gap stated** [plan WS-12, ADR-0063
  section 5]. `construct_with_cardinality(problem, max_names)` holds a
  construction to at most `max_names` names in two certified steps.
  * **Relaxed, then restricted.** First the problem without the limit: its
    optimum bounds every portfolio that keeps the limit, and if it holds no
    more names it is the answer, exactly. Otherwise the same problem with
    every weight fixed at zero except the names its bounds keep away from
    zero and the relaxed optimum's largest, ties broken by asset id.
  * **A `CardinalityResult`** carries both constructions, each honest about
    its own problem, the names, and a `CardinalityOutcome`: `WITHIN`,
    `RESTRICTED` within a stated `gap` of the best, or `UNRESOLVED` when no
    certified portfolio keeps the limit. A restriction that cannot meet the
    constraints proves nothing about another choice of names, so it is never
    called infeasible. Exact cardinality is an integer program and stays a
    boundary.
  * **`ConstructionDiagnostics.objective_value`** reports each objective's
    value at its weights, in its own sense: minimized or maximized as the
    objective states. It is `None` for risk parity, which solves for its
    budgets and takes no cardinality limit.
* **Rebalancing: a construction rule run as a strategy** [plan WS-12, ADR-0063
  section 6, GAP-20, N19]. Until now construction was standalone, and a
  construction rule could not be backtested. `alphalab.rebalancing` is the
  bridge, and nothing in the library imports it.
  * **`RebalancingStrategy`** decides at a slice's close. When a trigger
    fires it asks a researcher's `ConstructionModel` for a
    `ConstructionProblem` from a `RebalanceView`: the prices, the book and its
    weights, the capital, and the slice's context, whose history is bounded at
    the instant. It constructs the problem and states a certified answer as
    lot-rounded `TARGET_QUANTITY` intents, zero for a held asset the problem
    leaves. The run turns them into orders through allocation, risk and the
    OMS; the optimizer generates none. A model that holds too little to state
    a problem returns `None`, and nothing is constructed or traded.
  * **Triggers state every parameter** (AC-12). `CalendarTrigger` fires at
    the first slice of each day, ISO week or month (`Period`). The date is
    read in a stated IANA zone, or by a calendar's sessions through the
    `SessionCalendar` protocol, which `MarketCalendar` satisfies: an overnight
    session's slice belongs to the day it opened. `ThresholdTrigger` fires on
    a weight farther than a stated distance from its last target, and
    `DriftTrigger` on the book's total distance beyond a stated amount. A
    researcher's own reads a `RebalanceMoment` and satisfies `Trigger`.
  * **Capital is stated**: `FixedCapital`, `AccountEquity` in a named
    currency, or a researcher's `CapitalRule`. Multipliers and lots are the
    run's registry's, read by `economics_for`, the rule allocation and the
    accounting read (AC-15). An instrument the registry does not hold is
    refused.
  * **Its book is its own**: its share of each fill, and of each order still
    working, which is the position allocation measures its targets against.
    A problem's costs and turnover must start from exactly that book, and a
    turnover limit must keep every held asset; otherwise the problem is
    refused.
  * **Execution is stated** (`RebalanceExecution`). `SIMULTANEOUS` sends
    every target at once. `SELLS_FIRST` holds the purchases until every sale
    has filled, so a cash account pays for them from its sales. A run's
    account refuses a fill it cannot pay for, and targets fill at prices
    later than they were sized at, so a fully invested book needs room: a net
    exposure below one.
  * **Certified answers only.** A construction that is not `OPTIMAL`, or a
    cardinality limit that no certified portfolio keeps, trades nothing. Each
    rebalance is a `RebalanceRecord`: what fired, the problem's and result's
    identities, the status and why, the targets, and the correlation id its
    intents carry. A run's rebalances reconcile to its fills.
  * **Its memory is declared state** (`REBALANCING_STATE_VERSION`). A paused
    run resumes to the same fills and records.
* **`examples/83_rebalance_a_factor_neutral_book.py`** [plan S-01's
  construction, WS-12's end to end and M9's exit gate, ADR-0063]. A
  construction rule backtested for ten years, as an experiment.
  * **The rule.** Eight equities in four sectors, quoted every weekday from 2015
    to 2024. At the first slice of each month in New York the model states the
    most expected return a book holds with no exposure to a declared value
    factor, no sector above 35% and the CVaR of its daily loss over its last
    63 returns within a limit. Costs are charged from the strategy's book.
  * **As an experiment.** Two CVaR limits, each a trial in the ledger. The
    experiment is defined in `examples/_rebalanced_book.py`, so its identity is
    the same wherever it runs.
  * **Certified answers only.** Each trial rebalances 114 times. The tight
    limit's program of 2024-05-01 cannot be met, is proven infeasible and
    trades nothing; every other rebalance is certified.
  * **The tests.** `tests/integration/test_rebalancing_end_to_end.py` checks:
    * the experiment's record against a pin;
    * the dates of the rebalances;
    * sampled answers, against every constraint without the solver;
    * that the trials part only where the tight limit binds;
    * every rebalance, reconciled to the strategy's book and the account.

    The example also joins the installed smoke test.
* **The construction-in-runs guide** [plan WS-12]. `docs/REBALANCING.md` sets
  out what a rebalancing strategy asks of a model and when it rebalances. It
  covers:
  * the capital its weights are fractions of, and why its book is its own;
  * how its targets are sent, and what rounding to lots leaves;
  * a cardinality limit;
  * what each rebalance records, and how a paused run resumes;
  * S-01's construction end to end;
  * what construction costs, measured, and what is not here.
* **Business-day conventions, tenors and FX value dates** [plan N21, WS-13,
  ADR-0067]. `alphalab.conventions` gains them, each by a declared rule, with
  calendars taken by the `TradingDayCalendar` protocol, so the package still
  imports only `common`.
  * **`BusinessDayConvention`**: `FOLLOWING`, `MODIFIED_FOLLOWING`, `PRECEDING`
    (ISDA 2006 section 4.12) and `UNADJUSTED`, a stated choice. `adjust` moves
    a date to a day every calendar named is open, and `add_business_days`
    counts such days.
  * **`Tenor`** (`3M`, `1Y`, `2W`, `10D`) and `add_tenor`. A month from the
    31st clamps to a shorter month. Under a stated end-of-month rule, a start
    on its month's last business day lands on the last business day of the
    month reached.
  * **`ValueDateRule`** states a spot lag, the calendars a counted day must be
    open in, and those the value date must be open in.
    * `spot_value_date` counts the lag and rolls forward to a day every
      settling calendar is open.
    * `forward_value_date` adds a tenor from spot.
    * A US-dollar pair commonly counts in the other currency's calendar alone,
      so a US holiday before spot does not delay it. A cross commonly settles
      on a US business day too. Each is stated by the calendars listed, never
      inferred from the pair.
* **FX deals, booked as the two currencies they exchange** [plan WS-27,
  GAP-23, ADR-0067]. Until now an FX trade was booked as units of the pair,
  and the account never held the currency it bought.
  * **Declared on the record.** `FxTerms` joins `OptionTerms` and
    `FutureTerms` on `InstrumentRecord`, outside its identity key, so
    `ContractTerms` gains a member. It is declared on a `FOREX` record priced
    in its quote currency, and states:
    * the base and quote currencies, distinct ISO 4217 codes;
    * its kind, an `FxKind`: `SPOT`, `FORWARD` or `NDF`;
    * its value dates, an `FxValueDateRule`: the spot lag; the calendars, by
      `calendar_id`, that a counted day and the value date must be open in;
      and for a forward, an outright date, or a tenor with its
      `BusinessDayConvention` and end-of-month rule;
    * for an NDF, its `NdfFixing`: a settlement currency of the pair's, the
      fixing lag, and the source's name.

    None has a default. A pair may state a lot or a minimum notional. A
    settlement rule, margin terms or borrow terms beside its FX terms are
    refused. The terms are persisted with the instrument registry, by name,
    and only when declared.
  * **Booked in two currencies.** `PortfolioEngine.apply_fx_deal` books a
    deal:
    * buying `q` at `p` credits `q` of the base and debits `q x p` of the
      quote, with the commission, and selling reverses it;
    * each amount is rounded once, half-even, to its currency's minor unit;
    * no position is opened and nothing is realized.

    Both legs move trade-date cash at the deal and are pending until the
    value date: `cash_position` reports each currency's unsettled credits and
    debits. Each leg is a ledger transaction of the new `TransactionType`
    member `FX_LEG`, naming the deal (`FX_DEAL`) and its value date
    (`VALUE_DATE`). The `FxDealBooked` event records the deal.
  * **In a run.** A fill of a declared pair is booked so.
    * Its value date is counted from the trade day in the listing venue's
      calendar, by the pair's rule. The rule's calendars are found by
      `calendar_id` among those `ExecutionPipelineConfig.calendars`
      declares.
    * The legs settle at the value date's first open in the venue's
      calendar.
    * Refused before an order exists: a pair whose base the run does not
      settle (`also_settles`), a calendar the rule names that the run does
      not declare, and an outright date before the trade or off a business
      day.
    * **Funded, not financed.** A deal is refused before an order exists when
      the currency it pays cannot cover it by its value date: the quote for a
      purchase, the base for a sale. That currency's cash counts, less what is
      reserved, less working orders that pay in it, less credits not yet
      received. A credit that arrives by the deal's value date counts, so
      euros a maturing forward delivers pay a sale valued that day, which is
      how a rollover's near leg is paid. A venue's fill its cash cannot pay
      stops the run with `InsufficientFundsError`.
    * Risk judges an FX order as any order, except that it spends no buying
      power on either side: it opens no position, and what it pays is held
      by the per-currency rule above.
  * **Rollover as a swap.** A swap is a package of two FX deals
    (`IntentKind.PACKAGE`), placed whole or refused whole.
    * Each FX leg is refused as a single FX order is. The package's other
      legs count: what they receive in a currency by the leg's value date
      pays it. So a fully invested roll's far leg is paid by its near leg's
      proceeds.
    * The legs are placed and booked in settlement order, so the near leg is
      booked first, whatever order the strategy names them in.
  * **NDFs, settled at a supplied fixing.**
    * An NDF moves no currency at its trade but its commission. It fixes a
      stated number of business days before its value date
      (`subtract_business_days`).
    * Its fixing is supplied: `ExecutionPipeline.fix_ndf` takes an
      `FxRate`, and a backtest's schedule a `ScheduledFixing`. The rate must
      be the pair's own, never inverted, from the source the deal names,
      true on its fixing date, and known by then.
    * The fixing books `notional x (fixing - rate)` in the quote, or that
      divided by the fixing in the base. The amount is rounded once and
      realized, and it is pending to the value date.
    * A deal that reaches its value date unfixed stops the run: an unfixed
      deal stays pending (`PendingSettlement` gains `fixes_on`). The
      `NdfDealt` and `NdfFixed` events record each step.
    * An NDF needs its settlement currency settled, not its base.
    * Before its fixing an NDF is in the book at nothing (ADR-0067's known
      limitation 2).
    * `InstrumentRegistry` indexes its pairs (`fx_pairs`), so a run declaring
      none pays one emptiness check for all of this.
  * **Beside corporate actions.** A split or a holding exchange checks each
    contract a book holds or works for a deliverable it changes. It passes
    over an FX pair, which delivers none.

  A record, registry or book that declares no FX terms writes what it always
  wrote.
* **FX carry, end to end, and the FX guide** [plan S-05, WS-27, ADR-0067].
  `examples/84_carry_a_book_of_fx_forwards.py` is S-05's book. A dollar
  account holds a million Australian and a million New Zealand dollars a month
  forward through 2025. It rolls each forward as a swap on the day the pair's
  spot reaches the forward's value date. Its book is `examples/_fx_carry_book.py`'s,
  which states the calendars, the pairs' rules, the synthetic prices and the
  interest rates that set the forwards. `tests/integration/test_fx_carry_end_to_end.py`
  holds:
  * that every deal is booked as two currencies, with no position: 46 deals,
    92 legs;
  * that each value date follows both calendars. For example, the New Zealand
    forward struck on 2 January is valued 7 February, because Waitangi Day
    moved it;
  * that each roll settles with the forward it closes, and the dollars it
    gains arrive that day;
  * that each currency's cash equals a tally of the fills;
  * that the forwards' discount and spot's moves add up to what the book
    gained.

  `docs/FX.md` sets out FX deals. It covers the terms and value dates, what a
  deal books, cash trade-date, settled and available, forwards valued, a
  rollover as a swap, NDFs, S-05, and what is not here. The example also joins
  the installed smoke test.
* **Lot relief, by a stated method** [plan WS-13, GAP-50]. The book relieves
  a position's basis at average cost, as it always has. `relieve_lots` reads
  one asset's gains and open lots from the book's own ledger and event log, by
  a `LotRelief` the caller states:
  * `AVERAGE_COST`: the book's own relief, replayed through `Position`, the
    same figures to the minor unit;
  * `FIFO` and `LIFO`: the earliest or the latest acquisitions first;
  * `HIGHEST_COST` and `LOWEST_COST`: specific identification by a standing
    rule, the dearest or the cheapest units first;
  * `SECTION_104`: the United Kingdom's share identification. A disposal is
    matched with the same day's acquisitions first, then with the next 30
    days', earliest first, and then with the section 104 pool at its average
    cost. A disposal within 30 days of the last day read is marked
    `provisional`, since a later acquisition could still be matched with it.

  A `LotReport` holds each `LotMatch`, with what it was matched against, its
  proceeds, cost and gain before commission, and the `Lot`s still held. It is
  refused for a trimmed record, a future, and a holding exchange of or into
  the asset. Under `SECTION_104` it is also refused for a short, a split, and a
  call that states no trade day. A wash-sale rule is out of scope (plan G).
* **A venue from a reference pack, and the loader** [plan WS-13, GR-1,
  ADR-0059]. A pack can now state a venue as well as a universe. It holds
  three more entry types, each dated as a membership change is:
  `VenueSession`, `Holiday` and `SettlementCycle`.
  * `calendar_from_pack` reads a calendar. `MarketCalendar` gains `coverage`,
    the local dates the pack's range holds whole, and refuses a day outside
    them, inside a run as well: a holiday the pack does not state would
    otherwise be an extra session.
  * `settlement_from_pack` reads a venue's `SettlementRule` for its records.
  * `load_pack`, `pack_to_primitives` and `pack_from_primitives` write and read
    a pack as JSON, its digest checked before an entry is read. Nothing in a
    pack executes.

  `examples/data/packs/synthetic_venues_2025.json` is a synthetic pack for New
  York, London and Tokyo, clearly labelled. GR-1's test runs three venues in
  three zones from it, each settling by its own cycle over its own holiday,
  and refuses a missing venue, a day outside the pack and a tampered pack. A
  calendar that states no coverage writes and answers what it always did.
* **A run cites the reference packs it read** [plan G.1.3, WS-13, ADR-0053
  section 8]. `run_provenance` and `payload_provenance` take `packs=`, each a
  pack's `citation`, and `RunProvenance` records them. Each is a
  `pack=id|version|digest` line of its canonical key, so a record citing a
  pack is another record than one citing none. A record citing none stores no
  `packs` field and hashes as before: no stored record or `provenance_id`
  moves, and `RUN_PROVENANCE_SCHEMA` stays 1.
* **Funds and ETFs as booking classes** [plan WS-13, GAP-51, ADR-0076].
  `AssetType` gains `ETF` and `FUND`, appended, and so does the broker
  package's `BrokerAssetClass`, which is the same enum. Both are fully paid
  units unless their records declare otherwise.
  * **An ETF is a share.** It trades on its listing venue at its prices, by
    every rule a share trades by, and its type classifies it.
  * **An open-ended fund deals at its NAV, by forward pricing.** An order is
    held until its dealing day's close on the fund's venue calendar: the day
    it is placed in, or the next trading day's when it is placed while the
    venue is shut. It then fills in full at the fund's first price after that
    close, its NAV.
  * A fund's order is a market order good till cancelled. A limit, a stop, an
    auction order, an execution algorithm's order and a package's leg are each
    refused, and so are a fund whose venue declares no calendar and a
    redemption of more units than are held. Its charges are its dealing
    venue's cost model, and its unit precision its record's lot.
  * `InstrumentRegistry` indexes its funds (`funds`), so a run holding none
    pays one emptiness check for every fund rule.
* **Rates: curves under a required, named interpolation, and a certified
  bootstrap** [plan WS-14, N13, GAP-24, GR-6, ADR-0065]. A new package,
  `alphalab.rates`, importing `alphalab.common` and `alphalab.conventions`
  only. It narrows BDY-014 on that boundary's own reason: no interpolation is
  chosen for the researcher.
  * `DiscountCurve` holds `Pillar`s, dates with discount factors, in a stated
    currency on a stated day count's axis from its anchor. It is read between
    pillars by a required `Interpolation`:
    * `LOG_LINEAR_DISCOUNT`: piecewise-flat forwards;
    * `LINEAR_ZERO`: zero rates linear, flat before the first pillar.

    A read beyond the last pillar is refused unless the curve states an
    `Extrapolation` (`FLAT_FORWARD` or `FLAT_ZERO`). It answers `discount`,
    `zero_rate` under a stated `Compounding`, `forward_rate` under a stated
    basis, and `shifted`, a parallel move of every zero rate.
  * `bootstrap_curve` solves each pillar in turn by Brent's method from
    `DepositQuote`, `FraQuote`, `FutureQuote` (with its convexity adjustment
    stated), `SwapQuote` and `BondQuote` values. The tolerance and iteration
    limit are required, and the search range is `FORWARD_SEARCH`. A quote no
    discount factor reprices is refused with the reason, never skipped.
  * Given a `discount=` curve, the bootstrap builds a projection curve against
    it, which is OIS discounting, stated. `RateQuote` is the quotes' union.
  * A `CurveBootstrap` returns the curve, each quote's `Repricing` and each
    pillar's convergence report. Its `bootstrap_id` is the problem's,
    `BOOTSTRAP_KEY_SCHEME`. A computed curve's `curve_id`
    (`CURVE_KEY_SCHEME`, `canonical_curve_key`, `SHIFT_KEY_SCHEME` for a shift)
    names its derivation in place of its class-3 discount factors.
  * `regular_schedule` and `tenor_months` place a leg's dates. They refuse a
    stub rather than choose where it goes.
  * Refusals are `RatesInputError`, `CurveRangeError` and `BootstrapError`,
    under `RatesError`.

  GR-6 reproduces two of Hull's published examples (*Options, Futures, and
  Other Derivatives*, 8th edition):
  * the Treasury bootstrap of Tables 4.3 and 4.4, to the three decimals
    published, under both interpolations;
  * the two-year swap zero rate of 4.953%.

  `benchmarks/benchmark_rates.py` holds the plan's one-second budget for a
  30-instrument curve, measured at 0.008 CPU seconds.
* **Swaps and FRAs by declared terms** [plan WS-14, GAP-51, ADR-0065
  section 4].
  * `AssetType` gains `SWAP` and `FRA`, appended, and so does the broker
    package's `BrokerAssetClass`, which is the same enum.
  * A record of either type must declare `SwapTerms` or `FraTerms` in
    `alphalab.rates`. Each leg is a `FixedLeg` or a `FloatingLeg`, stating its
    notional, rate or index and spread, day count, `LegSchedule` (step,
    convention, calendars by id, end-of-month rule), reset lag and fixing
    source, none defaulted. Its economics must settle as `cash_equity` or
    `futures_variation` and allow a negative price. The terms ride outside the
    identity key and persist through the registry's snapshot, as
    `ContractTerms` do. `RatesTerms` is their union, written and read by
    `rates_terms_to_primitives` and `rates_terms_from_primitives`.
  * `value_swap` and `value_fra` value one unit off a stated discount curve
    and projection curve, as of the curves' date. `leg_periods` places each
    `CouponPeriod` in the calendars supplied (`resolve_calendars`). A rate
    fixed before that date is read from the `Fixings` supplied, and refused
    when absent, never projected. A `Valuation` carries the value, each leg,
    what is accrued, the par rate, the annuity and its `valuation_id`
    (`VALUATION_KEY_SCHEME`).
  * `swap_accrued` states what a unit has accrued by each leg's convention.
    `fra_settlement` is an FRA's settlement at its fixing, in `Decimal`.
  * Swap parity at inception is held: a swap struck at a quoted par rate is
    worth nothing on the curve bootstrapped from that quote, on one curve and
    against a stated OIS curve.
  * A split or a holding exchange now passes over any terms but an option's.
    With a swap working at the venue, the check had read an option's
    adjustments from it, and the action failed.
* **Floaters, linkers, repos and credit** [plan WS-14, GAP-24, GAP-51,
  ADR-0065 sections 4 and 6].
  * `AssetType` gains `REPO`, appended, and so does `BrokerAssetClass`. A
    repo's record must declare `RepoTerms`: its collateral, rate, start, end,
    day count and haircut, settled as `cash_equity`.
  * A floater or a linker is a bond declaring its coupon terms:
    * `FloaterTerms`: a floating leg and its redemption;
    * `LinkerTerms`: a real fixed leg, the index, its lag in months, an
      `Indexation` (`MONTHLY` or `DAILY_INTERPOLATED`), the base and whether
      the principal is floored at par.

    A bond declaring neither is a fixed-rate bond, as before.
    `RATES_TERMS_KINDS` lists the kinds the codec writes.
  * `value_floater` values a floater, its fixed periods read as supplied.
    `value_repo` values a repo, and its par rate before it starts.
    `value_linker` values a linker off a real curve: today's index ratio
    times its real flows. Its floor's option value is not modelled.
  * `reference_index` reads a linker's reference index from the index's
    monthly prints (`IndexPrints`) in `Decimal`, a missing print refused.
    `linker_principal` floors the principal when the terms say so.
    `floater_maturity` and `repo_repayment` state what the terms pay.
  * Credit:
    * `spread_curve` builds a spread curve from quoted spreads, and
      `spread_value` prices flows over it;
    * `hazard_curve` builds a `CreditCurve` from quoted hazards and a stated
      recovery, and `risky_value` prices flows on a notional, with the
      recovery on the payment grid.

    Default events are not simulated.
  * `Valuation.par_rate` is `None` where an instrument has none.
  * Not booked: credit default swaps, total return swaps, securities lending
    as an instrument, and structured products -- GAP-51's remainder, which
    moves to v4.4 (FUT-055). Credit is read through the curves above, and a
    borrow is a short's financing.
* **A rates position's payments on the run's path** [plan WS-14, ADR-0065
  section 5]. `rates_payments`, in `alphalab.backtesting`, turns a swap's, an
  FRA's, a repo's, a floater's or a linker's record into the schedule's own
  entries, which a `RatesPayments` holds.
  * Each coupon is a per-unit `ScheduledDistribution` at its payment instant,
    a `PaymentTime` stated. A swap's fixed and floating coupons are netted on
    a common date.
  * The final payment is a `ScheduledSettlement`: an FRA's settlement, a
    repo's repayment, a bond's redemption or indexed principal, and a swap at
    nothing. `settle_contract` now closes a swap, an FRA and a repo at a final
    payment, as it closes a bond.
  * Fixings and index prints arrive as `PublishedFixing` and `PublishedPrint`
    observations, each with the instant it was published. A payment reads
    only what was published by then. One not supplied, or published after the
    payment, is refused when the schedule is built.
  * A record that trades past its final payment is refused. What a position
    has accrued is stated by its conventions, and its coupon's cash is booked
    at payment to its holder (ADR-0065 settled point 28).
* **S-06: a duration-neutral curve book, run as an experiment, and the rates
  guide** [plan WS-14, S-06, ADR-0065].
  `examples/85_trade_a_duration_neutral_curve_book.py` holds a two-year
  Treasury note against a ten-year payer swap through a synthetic 2025.
  * Each week a swap curve and a Treasury curve are bootstrapped under a named
    interpolation, the notes at ACT/ACT (ICMA).
  * The note is marked at its flows and the swap at its value, each off its
    own curve.
  * Every coupon is booked from fixings as they were published.

  Two trials size the swap to a zero parallel DV01 or to the note's face, and
  `tests/integration/test_rates_end_to_end.py` reconciles the duration book's
  cash to the cent. `fixed_bond_flows` states a fixed-coupon bond's flows by
  its conventions, and `value_flows` values riskless flows off a curve.
  `docs/RATES.md` is the rates guide.
* **SVI and SABR fitted as estimates** [plan WS-28, N14, GAP-25, ADR-0066
  section 1]. A new subpackage, `alphalab.options.models`, narrows BDY-015 on
  its own reason: the fit is chosen and defended in the record.
  * `fit_svi` fits raw SVI to one expiry's `Smile` of `SmileQuote`s in total
    variance by L-BFGS-B, from a stated start within stated `SviBounds`. Its
    arithmetic is class 2, so its parameters are in the estimate's identity
    and a refit is the same estimate. `SviParameters` gives `total_variance`.
  * `fit_sabr` fits SABR's `alpha`, `rho` and `nu` to a `SabrSmile` of
    `SabrQuote`s at a stated `beta`, by Hagan's expansion
    (`sabr_volatility`), a class-3 estimate. `SabrBounds` and
    `SabrParameters` state its box and values.
  * Each returns a `ModelFit`: `FitStatus.CONVERGED` with its `Estimate` and
    every quote's error, or `NOT_CONVERGED` with the reason and no
    parameters. `svi_parameters` and `sabr_parameters` read a converged fit,
    whose methods are `SVI_METHOD` and `SABR_METHOD`.
  * Calibration recovery is the test: SVI's parameters come back to 1e-8 and
    SABR's to 1e-6. `benchmarks/benchmark_volatility_models.py` holds the
    plan's one second for an SVI fit per expiry, measured at 0.065 CPU
    seconds.
* **Static arbitrage refused by name, and local volatility** [plan WS-28,
  ADR-0066 sections 2 and 3].
  * `checked_surface` takes a surface's `SviSlice`s and a stated grid of
    log-moneyness, and refuses a surface stating either arbitrage
    (`StaticArbitrageError`), naming the expiry and the region:
    * a butterfly arbitrage, Gatheral's `butterfly_density` below nothing;
    * a calendar arbitrage, total variance falling with maturity.
  * `arbitrage_diagnostic` measures the same as `ArbitrageViolation`s of an
    `ArbitrageKind`, and refuses nothing.
  * `local_volatility` reads Dupire's formula in total variance from a
    `CheckedSurface`, the only kind it reads, and refuses a maturity beyond
    the last expiry or a local variance that is not positive.

  Vogt's published SVI slice is refused for its butterfly arbitrage. On flat
  slices the local variance is the forward variance, by hand.
* **Heston, and a seeded Monte Carlo pricer whose seed gives the same bits on
  every host** [plan WS-28, ADR-0066 sections 1 and 3].
  * `heston_price` prices a European option under `HestonParameters` by
    Gil-Pelaez's integral of `heston_characteristic`, under a stated
    `KronrodPanels` rule. It reproduces the COS paper's benchmark to 5e-8.
    The rule is `common.quadrature.composite_kronrod`, new beside
    `integrate`: the 15-point Kronrod rule on stated equal panels, a fixed
    rule whose integral is smooth in its integrand's parameters, as a fit's
    gradient needs.
  * `fit_heston` fits the five parameters to `HestonQuotes` of `HestonQuote`s
    across expiries, within `HestonBounds`, under `HESTON_METHOD`. It
    recovers them from the model's own prices. `heston_parameters` reads a
    converged fit. Its gradient's step is stated so that the central
    difference's own error sits below the tolerance: at 1e-7 it did not, and
    four of six hosted cells stalled short of 1e-10 (ADR-0066 settled point
    13).
  * `monte_carlo_price` prices a `EuropeanPayoff` or a `BarrierPayoff`
    (`BarrierKind`) under one of three stated dynamics, with a standard
    error and a required seed, as a `MonteCarloPrice` (`MONTE_CARLO_METHOD`):
    * `GbmDynamics`;
    * `LocalVolDynamics` on a checked surface;
    * `HestonDynamics` with its `HestonScheme`.

    Its exponentials, logarithms and normal draws are computed in a fixed
    order of correctly rounded operations, so one seed gives the same price
    bits on every host, pinned in its test.
  * 100,000 paths take 0.10 CPU seconds for a European call and 1.04 for a
    twelve-step barrier, against the plan's thirty
    (`benchmarks/benchmark_volatility_models.py`).
* **A continuous futures series as an identified dataset transform** [plan
  WS-28, S-03, ADR-0066 section 5, ADR-0053 section 9].
  * `ContinuousFutures` states a series' chain, roll rule, adjustment and,
    for a rule counted in trading days, its calendar with the identity it is
    cited by. `continuous_series` splices it from the contracts' bars into a
    `ContinuousSeries` with its rolls and its `transform_id`
    (`CONTINUOUS_SCHEME`), a digest of all of that and of every roll. So a
    pack's holiday that moves a roll moves the identity, and a day the
    calendar does not state is refused.
  * `RunProvenance` gains `transforms`, each a `TransformCitation`, the new
    type in `alphalab.data`, given to `run_provenance` and
    `payload_provenance` as `transforms=`. Like packs, it is written and
    hashed only when cited, so no stored record or `provenance_id` moves.
* **Non-FX forwards, booked and delivered by their declared terms** [plan
  WS-28, GAP-51, ADR-0066 section 6].
  * `AssetType.FORWARD` is appended, so no written value moves. Its record
    requires `ForwardContractTerms`, new in `alphalab.instrument`: the
    underlying, the delivery instant `delivers_at`, the delivery price, and
    cash or physical settlement with, for physical, the underlying as the
    `Deliverable`. `settlement_value` is a unit's worth at delivery: the
    underlying's settlement value less the delivery price. The name stays
    apart from `alphalab.portfolio.ForwardTerms`, covered interest parity's
    inputs.
  * A forward's price is its value per unit, as a swap's is: its economics
    settle as `cash_equity` or `futures_variation` and admit a negative
    price, and it stops trading at or before its delivery.
  * `ForwardDelivery`, new in `alphalab.portfolio`, carries the underlying's
    settlement value. `ScheduledDelivery`, new in `alphalab.backtesting`,
    schedules it as a settlement entry, given to `RunSchedule.of` as
    `deliveries=`; `ScheduledSettlement` is unchanged.
    `ExecutionPipeline.settle_contract` and `RunEngine.settle_contract` take a
    `ContractSettlement` or a `ForwardDelivery`. Every position closes at the
    settlement value less the delivery
    price, and a physical forward then moves its deliverable at the
    settlement value, so the long pays the delivery price net and the short
    receives it. Whether the long can pay is judged after its forward has
    closed.
  * A `ContractSettlement` for a forward declaring its terms is refused, as
    is a delivery before its instant or of a contract declaring none. So is a
    split or exchange of what a held forward delivers, as for a future.
  * `value_forward`, in `alphalab.futures`, states a unit's value before
    delivery as a `ForwardValuation`, `DF x (F - K)`, from a forward price
    and a discount factor each stated with its source. Its identity
    (`FORWARD_VALUATION_SCHEME`) is the problem, and its arithmetic is exact
    Decimal.
* **S-03: a global futures trend and carry book** [plan WS-28, S-03,
  ADR-0066 settled point 27]. `examples/86_trade_a_global_futures_trend_and_carry.py`,
  on `examples/_futures_book.py`, trades an index future in New York, London
  and Tokyo through a synthetic 2025.
  * Each market's calendar is the synthetic venues pack's. Each market's
    continuous series is an identified transform on it, so the pack's
    holidays move the US June and the Tokyo March and September rolls, and
    the identities with them.
  * Positions are long or short by a forty-day trend's sign plus the front
    month's roll yield's, read at the previous close. The book holds only
    front contracts and moves them at the series' rolls.
  * Variation margin is booked in dollars, sterling and yen, and margin is
    converted to dollars at the run's rates. The run's provenance cites the
    pack and the three series.
  * `tests/integration/test_futures_trend_end_to_end.py` holds it: each
    currency's cash equals its variation margin by hand, to the unit.
    `tests/unit/futures/test_continuous_transform.py` now holds two calendars
    stated by one name that roll apart to two identities.
* **S-04: an options book on fitted surfaces, hedged and not** [plan WS-28,
  S-04, ADR-0066 settled point 28].
  `examples/87_delta_hedge_an_options_book_on_fitted_surfaces.py`, on
  `examples/_options_book.py`, sells at-the-money straddles on ACME each month
  through 2025's first quarter.
  * Each day an SVI slice is fitted to each held expiry's quotes, each fit an
    estimate. The surface is checked for static arbitrage and delivered to the
    run, where a scenario margin model reprices every option from it.
  * Hedged daily in shares at the fitted volatilities, the book's daily swings
    fall by about 85% and its final margin falls. At expiry the February put
    is assigned, the book taking the shares at the strike, and the March call,
    the book delivering them.
  * Its fits state a tolerance of 1e-9, measured. Quotes with noise never
    reach the 1e-12 that exact quotes do: there, 63 of 180 fits stalled.
  * `tests/integration/test_options_book_end_to_end.py` holds it: the final
    margin equals the worst scenario loss by hand, and the cash is reconciled
    to the cent.
* **A construction across currencies** [plan WS-27, S-14, ADR-0077].
  `CurrencyConversion`, new in `alphalab.rebalancing`, states a rebalancing
  strategy's currency and, for each other currency its assets are priced in,
  the spot FX record whose price converts that currency into it.
  * `RebalancingStrategy` takes it as `conversion=`. Each priced asset is then
    converted at the slice by the pair's declared quotation: as quoted when it
    is quoted in the strategy's currency, its reciprocal the other way.
  * `RebalanceView` gains `rates`, each rate used, empty by default.
  * Refused by name: an asset in an unstated currency, and a record that is
    not that currency's spot pair with the strategy's. A slice where a stated
    rate has no price does not rebalance.
  * Without a conversion a strategy is what it was, and its state version is
    unchanged. A hedge is held as FX forward deals by a strategy beside it,
    never as a weight. `docs/REBALANCING.md` shows how.
* **A pair's line: a currency hedge on securities** [plan WS-27, S-14,
  ADR-0077 settled points 5 to 7, ADR-0067 known limitation 1 narrowed].
  `FxLine`, new in `alphalab.instrument`, is the currency a pair's deals may
  owe and the most they may owe in it, outstanding. It is declared as
  `FxTerms.line`, and written only when declared.
  * A leg paid in the line's currency is owed on the line, not paid from cash.
    It is refused only if what the pair already owes, pending, and the leg
    together exceed the line, naming it.
  * Owed, not spent. A purchase's coverage, a funded deal's and the risk
    gate's buying power all count a line's pending legs back until their value
    date. A purchase that spends them is booked as the obligation it leaves,
    so a hedge can sell forward the sterling a book's shares are bought with.
    A funded deal's debit is held back, less what credits arriving by its
    date pay (*Changed*, below).
  * `PortfolioEngine.apply_fx_deal` gains `financed`: the currency whose leg it
    books as owed.
  * A line is a limit, not a margin, and is refused on an NDF.
* **S-14: a book across markets constructed in dollars, its currency hedged**
  [plan WS-27, S-14, ADR-0077 settled point 9].
  `examples/88_construct_a_currency_hedged_book_across_markets.py` constructs
  a book every month at minimum variance in dollars, certified. It holds two
  equities in each of New York, London and Tokyo on the pack's calendars, a
  two-year US Treasury note and a December index future.
  * Each foreign price is converted at the slice by a spot pair's declared
    quotation. The model reads each foreign asset's weekly return in its own
    currency.
  * A hedging rule beside it keeps each foreign currency's net holding within
    a stated tolerance of nothing. It deals forwards on each pair's line, to a
    value date after the year's last close, held as two currencies each and no
    position.
  * The same book runs unhedged beside it.
  * `tests/integration/test_hedged_book_end_to_end.py` holds it:
    * every rebalance at its month's first slice, solved again and held to
      every constraint without the solver;
    * each converted price and each foreign covariance by hand;
    * the account reconciled to the last targets at every rebalance;
    * hedged and unhedged, the construction filling alike and each currency's
      cash differing by exactly the hedge's legs;
    * each currency's net holding at the end within tolerance, by hand.
  * Its reconciliation found the defect *Changed* names first: a hedge cut
    back held back dollars its own sales pay.
* **The volatility and futures guides** [plan WS-28, ADR-0066 settled point
  29]. `docs/VOLATILITY.md` covers the fits, static arbitrage, local
  volatility, Heston and Monte Carlo, and how a tolerance and a gradient step
  are chosen from measurement. `docs/FUTURES.md` covers roll rules, the
  continuous series as an identified transform, packs and a run's citation,
  and non-FX forwards. Each opens with a block that runs as written. BDY-015's
  narrowing is completed in the ledger and the roadmap. Section 5's
  open-interest switch is unbuilt, recorded as ADR-0066 known limitation 2.
* **The global-markets guide** [plan WS-13 item 17, ADR-0059].
  `docs/GLOBAL_MARKETS.md` covers:
  * the world's day counts;
  * business-day conventions, tenors and value dates;
  * the reference-pack format specification: its fields, its entry types and
    what reads each, its digest and what it refuses;
  * venues, settlement cycles and universes read from a pack, with a day
    outside its range refused;
  * the citation a run gives for the packs it read;
  * lot relief by a stated method;
  * funds and ETFs as booking classes.

  It opens with a block that runs as written from the repository's root.
  M10's scope check found the guide unwritten: the plan's WS-13 names it among
  the workstream's documents, and WS-13 closes at M10.
* **WS-12's budget, measured** [plan WS-12, ADR-0063 section 7]. A
  construction at 1,000 assets with minimum CVaR at 0.95 over 2,520 scenarios
  took 10,265 seconds in pure Python, alone on the reference machine, over 29
  iterations, certified `OPTIMAL` at a vertex. Forming and factoring its
  2,521-row normal equations took 9,958 of those seconds. The 60-second budget
  is held for the compute backend at M11 (WS-15).
  `benchmarks/benchmark_construction_cvar.py --budget` repeats the measurement.
  Without the flag the benchmark guards the method's growth: a doubled universe
  costs 8.6 times as much, under a ceiling of 16.
* **M9's mutation series** [plan WS-12]. `mutation_v4_3.py` gains the CR series:
  57 mutations over the linear program, the objective protocol, scenario risk,
  cardinality and the rebalancing strategy. Each is caught on the final tree by
  a test that exercises what it breaks, and every catcher, replayed alone,
  fails by the defect's own effect.
  * **Tests added with it.** They hold that:
    * a budget too small to converge never certifies a vertex short of the
      optimum;
    * a program within its tolerance of feasible is never called infeasible;
    * an equality the box keeps above or below its bound is proven within a
      few dozen iterations;
    * a direction past the floating-point range ends the interior point before
      it is taken;
    * a weight within the tolerance of zero holds no name;
    * a later rebalance that needs no sale ends the first's waiting purchases;
    * account equity counts a contract's multiplier.
  * **Two cases restated.** The threshold test now moves only the asset its
    target leaves out. S-10's test now has the two strategies trade one asset
    in one step, so their order is netted and each is told its share.

* **M11's baseline, measured untraced** [plan WS-15 items 14 and 15, GAP-14].
  The plan says a 500-asset, ten-year daily backtest takes about ten minutes.
  That figure came from 465 to 505 microseconds a record, as
  `benchmark_universe_scaling`'s table reported it with `tracemalloc` on, and
  tracing slows that loop about five times.
  * `benchmarks/benchmark_spine_scale.py` runs the target's size. On the
    reference machine, 1,260,000 records take 111.2 CPU seconds, 88 a record.
    Their `result_id` takes 88.1 more, and memory peaks at 7,117 MB with the
    digest, 2,890 MB before it. CI runs a year of the same book, its identity
    pinned; `--budget` runs the ten years.
  * `benchmarks/benchmark_spine_set.py` reports the five per-record costs that
    WS-15's target is judged on, against M11's start: the pipeline, a
    backtest and its replay, marks, and a run's digest.
  * `benchmark_universe_scaling` times its table untraced now: 87 to 91
    microseconds a record.

* **M10's mutation series** [plan WS-13, WS-27, WS-14, WS-28]. `mutation_v4_3.py`
  gains the MA series: 94 mutations over M10's code.
  * They cover value dates, packs and lot relief; FX deals, lines, pending
    entries and a construction across currencies; curves, the bootstrap, swaps,
    FRAs, floaters, linkers, repos, credit and a rates position's payments; and
    fitted smiles, static arbitrage, local volatility, Heston, Monte Carlo,
    continuous futures and forwards.
  * Each is caught on the final tree by a test that exercises what it breaks.
    Every catcher, replayed alone, fails by the defect's own effect.
  * **Tests added with it.** Thirteen survived the first run, each lacking the
    case that tells it apart. The new tests hold that:
    * the 30-day rule ends on the 30th day;
    * an outright before the trade day, or on a day a settling calendar is
      closed, is refused, and so is an NDF that would fix before it is struck;
    * a floating spread costs the floating leg's own annuity;
    * an FRA fixed before its valuation reads the fixing supplied;
    * a linker's coupons and principal read the prints published by each
      payment -- the first test of a linker on the run's path;
    * a quote's weight is its share of a fit;
    * a violation reaching the grid's last point is stated;
    * local volatility before the first expiry grows from nothing;
    * a local variance that is not positive is refused.
  * **Two by hand for the pricer.** The Monte Carlo pricer's bit pin moves for
    any change of its bits. Two paths rebuilt by hand now hold its standard error
    and Heston's full truncation by their own effect.

* **An array backend, and `alphalab-compute`** [plan WS-09, WS-15, ADR-0057
  settled points 7 to 12, ADR-0063 section 7]. The core declares
  `alphalab.common.ArrayBackend`: a name and the numerical kernels its
  certified methods spend their time in, the first a linear program's optimum
  proposed as a `LinearProposal`. A researcher passes one explicitly.
  * **It proposes; the core certifies.** `solve_linear_program(..., backend=)`
    checks the proposal with the certificate its own method must pass
    (`LinearCertificate.BACKEND`). One that does not verify, or none, is
    `NUMERICAL_FAILURE`: only the core proves infeasibility.
  * **Its result mints no identity.** `construct(problem, backend=...)`, for a
    linear objective only, gives a `BackendConstructionResult`, which names the
    backend and refuses a `result_id`. `construct_cross_checked` solves both
    ways and returns the core's answer only when the backend's agrees within a
    stated tolerance, else `BackendDisagreementError`.
  * **`distributions/alphalab-compute` 0.1.0**, with NumPy and SciPy:
    `SciPyBackend` solves with HiGHS. Its suite holds its answers to the core's,
    and the core's distributions, linear algebra and unit-root, cointegration
    and VAR statistics to SciPy's, NumPy's, statsmodels' and arch's. Its CI
    cells run CPython 3.12 to 3.14, lowest and latest.
  * **WS-12's budget is met through it**: minimum CVaR over 1,000 assets and
    2,520 scenarios in 20.1 CPU seconds on the reference machine, certified,
    where the core's own linear program took 10,265.

* **Screening** [plan WS-09, WS-15, GAP-32, ADR-0057 settled points 13 and 14].
  `alphalab.research.screening` scores many candidate weightings of one panel
  of returns -- growth, mean, volatility, Sharpe ratio, drawdown, turnover and
  fees -- quickly and non-canonically: a shortlist that mints no identity and
  enters no run.
  * **Its accounting is the engine's.** A slice strategy trading to a schedule
    of weights through the canonical path, with a proportional fee, has its
    wealth reproduced at every instant to 1e-9 by the reference screening of
    the holdings it held.
  * `ScreeningEvaluator` is the protocol, `ReferenceScreening` the core's own
    and the reference, and `cross_check_screening` holds any evaluator to it
    within a stated tolerance.
  * `alphalab-compute`'s `NumPyScreening` scores the reference screening
    workload -- 100 momentum lookbacks over 50 assets and 1,260 daily periods --
    22 times as fast as the reference, cross-checked to 1e-9.

* **A columnar source, and `alphalab-columnar`** [plan WS-09, N11, ADR-0057
  settled point 15]. `alphalab.api.ingest_columns` ingests a table read column
  by column -- an `alphalab.data.ColumnarSource` -- as its rows would be
  ingested: `RawTable.from_columns` builds the very table `RawTable.from_rows`
  builds from the same values, so the dataset, its quality report and its
  version are the rows'. `distributions/alphalab-columnar` 0.1.0 reads a
  Parquet file or an Arrow table with pyarrow (`ArrowSource`); its suite holds
  each to row ingestion of the same rows.

* **Incremental feature evaluation** [plan WS-25, GAP-47]. A strategy reading
  its study's features no longer recomputes them over its whole history at
  every bar: `alphalab.factor_library.IncrementalFeature` reads one series an
  observation at a time and returns the value `compute_feature` gives at that
  instant -- the same bits, and the same exception with the same message where
  the batch raises, at every update after.
  * **Constant time an update** for the returns, momentum, the rolling sum,
    mean, ratio, minimum and maximum, the exponential mean and the calendar
    kinds. The rolling sums are kept exactly, as an integer over a power of
    two, and `sum`'s float is derived from the exact sum with a proven error
    bound, summing the window itself only within that bound of a rounding
    boundary. The dispersion kinds -- standard deviation, z-score, mean
    reversion, realized volatility, the volatility regime -- take time linear
    in their window and never in the history: their batch variance is not the
    correctly rounded variance, and no running update reproduces it bit for
    bit.
  * **It captures and restores** with a strategy's state (`capture`,
    `IncrementalFeature.restore`, `INCREMENTAL_STATE_SCHEME`): a window of
    observations, not the history, and a run continued from it is the same
    run.
  * `compute_feature` is unchanged and remains the definition.

* **Characteristic-sorted portfolios** [plan WS-25, H.4].
  `alphalab.factor_library.characteristic_portfolios` sorts the assets into
  quantile portfolios by a characteristic at each instant -- `bucket_panel`'s
  sort, over the assets holding a forward return -- and reports what each
  portfolio returned over time and the spread, top less bottom, each mean with
  Newey and West's standard error at a stated lag and its t-statistic.
  Portfolios are equally weighted, or weighted by a stated panel such as a
  market capitalisation. An instant with too few assets, or whose ties leave a
  bucket empty, is skipped and counted, as is every asset sorted out for want
  of a forward return or a weight. The estimate is class 2, and its data
  identity covers every value read. The bucket panel it returns is the one
  `weights_from_buckets` and `factor_turnover` read.

* **The factor-research guide** [plan WS-25]. `docs/FACTOR_RESEARCH.md`
  follows one study from a point-in-time panel to a traded book:
  * features computed point in time, and forward returns as the one quantity
    that looks ahead, a training window ending where its labels end;
  * the information coefficient, characteristic-sorted portfolios and
    Fama-MacBeth side by side, and what to read in each;
  * transforms and their lineage, a sort's book and its turnover;
  * loadings feeding a construction, and features evaluated incrementally in
    a strategy;
  * recipes for common factors -- momentum 12-1, short-term reversal, low
    volatility, trend, cross-sectional scores, value from point-in-time
    fundamentals -- rather than a catalogue.

  Its code blocks run in order as one script, and a test runs them.

* **`RiskEngine.refresh`** [plan WS-15, TD-112]. An exposure and a margin
  snapshot integrated and the book marked in one transition: the state
  `update_exposure`, `update_margin` and `mark` give in turn, the same two
  events minted and recorded in the same order. The pipeline refreshes its risk
  state through it on every event and every fill.

* **M11's mutation series** [plan WS-15, WS-09, WS-25, WS-21]. `mutation_v4_3.py`
  gains the SP series: 141 mutations over M11's code, run with the six earlier
  mutations whose code M11 rewrote.
  * They cover the incremental evaluator, characteristic-sorted portfolios, the
    array backend, screening, the columnar table and the identifiers the spine
    mints, and one defect for each rule a speed-up of the spine keeps (TD-126 to
    TD-145).
  * All 147 are caught on the final tree, each by a test that exercises what it
    breaks. Every catcher, replayed alone, fails by the defect's own effect.
  * **Tests added with it.** Three mutations were caught only by pinned
    identities, which move for any change of a run's bits. The new tests hold
    that:
    * a resync not told the decimal context is kept values the book in the
      accounting context, whatever its caller left;
    * a fill after a strategy changed the context is valued in the accounting
      context;
    * every order a run routes keeps its risk judgement: its decision in the
      risk history, its approval among the risk events.

* **Episodes over datasets, and every evaluated policy a trial** [plan WS-16,
  N24, GAP-21, GAP-46, ADR-0069]. `alphalab.backtesting.episodes.EpisodeEnvironment`
  trains a reinforcement-learning agent on runs the data could have been.
  * An `EpisodeSpec` declares every choice: the dataset, the caller's
    `RunConfig` (its limits, costs, simulator and fill policy), the traded
    assets, the observation, the action space, the period, the length and the
    warm-up. Anything that is not a declared `RunConfig` is refused (GAP-46).
  * The observation is each asset's declared features, evaluated
    incrementally from the records, and the account's weights when declared
    (`ObservationSpec`).
  * Actions are target weights in a declared space: `DiscreteActions`
    (choices) or `ContinuousActions` (bounded weights). An action outside its
    space is refused, never clipped.
  * `reset(seed)` draws a window by its seed. `step(action)` asks for the
    action's weights at the instant's slice and advances the next instant; the
    run's own pipeline fills and accounts. Rewards are the account's net asset
    value moving, so they sum to the run's P&L.
  * `PolicyStrategy` trades a policy restored by its artifact, with the same
    observation and action space. An episode and a backtest of its policy
    leave the same fills and net asset value, so evaluating a policy is a
    ledger trial like any other. `file_policy`, `record_policy`,
    `restore_policy` and `PolicyRecord` file a trained policy and what it was
    trained on.
  * `reinforcement_learning.protocol` states the `Environment` and `Policy`
    protocols. The old environment stays as a teaching example.
  * **S-08 end to end.** `examples/89_train_select_and_evaluate_a_reinforcement_learning_agent.py`
    trains a cross-entropy agent on 2015-2020 episodes of three equities and
    selects it on 2021 through the ledger. Every policy is a counted trial,
    filed by its artifact with its seed and environment, and the 2022-2023
    lockbox is read once. Its test holds the plan's S-08 to it.
  * An episode step costs 2.86 percent less than a plain backtest step of
    the same run, against the plan's budget of 10 percent more
    (`benchmarks/benchmark_episodes.py`).
  * **Deep learning through the model protocol.** `alphalab-models` gains
    `alphalab_models.torch.FeedForwardNetwork` and a `torch` extra
    (`>=2.9,<3`, from torch's CPU wheels). It is a network of declared layers,
    fitted deterministically on its host, its artifact every parameter's
    value as canonical JSON, and a restore that unpickles nothing. Example
    81's S-07 runs with it: 33 deep-learning trials counted in the ledger, and
    the network traded and restored by its artifact.

* **Stress families over backtests, and evaluation by regime** [plan WS-18,
  N25, S-10, ADR-0078]. A strategy is measured against paths it never saw,
  every scenario counted.
  * `alphalab.scenario` declares path stresses, every magnitude, window and
    seed the researcher's: `PriceGap`, `LiquidityDrought`, `CorrelationBreak`,
    `RateShock` and `DistributionCut`, gathered in a `StressScenario` named by
    its keys. The package still imports `alphalab.common` alone.
  * `alphalab.backtesting.stressed` applies a scenario to a backtest's
    dataset and schedule, leaving both as they were. Every price stays on its
    own decimal grid, and every draw is the seed's on every host.
  * `alphalab.lifecycle.run_stress_family` runs an experiment once per
    scenario, each an experiment of its own over its stressed data, its
    parent the base. The ledger's refusals are unchanged, and a family's
    record reproduces byte for byte.
  * `alphalab.research.regime_conditioned_evaluation` reads a return series
    regime by regime: each regime's compounded return, annualised mean,
    volatility and Sharpe ratio, drawdown and hit rate. Labels come from
    declared regimes, or from an estimated fit through `labels_from_fit`,
    filtered (point in time) or Viterbi (ex post), the decoding named.
  * `examples/90_stress_a_strategy_and_read_it_by_regime.py` runs a
    12-scenario family through the ledger, reproduces it on a new ledger and
    reads the book by regimes estimated from the market. Its test holds
    S-10's stress stage to it.

* **Guides for reinforcement and deep learning, robustness, and distributed
  research** [plan WS-20, WS-16, WS-18, GAP-49].
  * `docs/REINFORCEMENT_AND_DEEP_LEARNING.md`: episodes over declared runs,
    action spaces refused rather than clipped, observations computed point in
    time, policies traded by `PolicyStrategy` as counted trials, S-08 end to
    end, PyTorch networks through the model protocol, and what an episode step
    costs.
  * `docs/ROBUSTNESS.md`: path stresses, their application and stress families
    as experiments, and returns read by declared or estimated regimes with the
    decoding named. Its code runs as one script in
    `tests/regression/test_robustness_guide_runs.py`.
  * `docs/DISTRIBUTED.md`: where an experiment's trials run -- in this process,
    in spawned workers, or on a research cluster under a scheduler policy --
    and the one record they leave. Also covers time limits, interruptions and
    resumption, the trust boundary, the cluster's own tasks, and what an
    executor costs.
  * `examples/91_run_trials_anywhere_one_record.py` runs one sweep under six
    executors, three of them on a research cluster, and leaves one record.
  * `examples/README.md` lists every example again: it had stopped at 83. A
    new guard, `tests/regression/test_every_example_is_listed.py`, holds both
    example indexes and the stated count to the scripts.

* **`alphalab.lab`, the researcher's entry module** [plan WS-19, N20, S-12,
  GAP-28, ADR-0068]. A composition top that nothing imports: it takes an idea
  to a counted, assessed, exported experiment. Its builders require every
  choice by keyword, with no defaults, and invent nothing.
  * `lab.session` is the workspace, the hypothesis under test and a ledger
    over `lab.memory_store()` or `lab.file_store(directory)`.
  * `lab.run_config` builds a backtest's configuration from fourteen stated
    choices. `lab.cash_account_limits(capital, units=, zone=)` is a cash
    account's limits as a named policy: nothing larger than the capital,
    nothing borrowed.
  * `lab.experiment` builds the experiment of any strategy-protocol object
    over the data. Its identities are derived from what it runs, so it equals
    the `ExperimentSpec` written by hand, `experiment_id` included.
    `lab.fingerprint` names an idea by its source code.
  * `lab.run`, `lab.lockbox` and `lab.stress` run through the session's
    ledger. `lab.assess` computes the selection statistics, with a benchmark
    of one return per period or one for all; `lab.compare` ranks nothing.
  * `lab.export` writes JSON, CSV or Markdown through `reporting`, its
    identity the same in every form; `reporting.ReportType` gains
    `EXPERIMENT`.
  * `lab.capabilities()` reports the core's protocols and implementations and
    the optional distributions installed, read from metadata, never imported;
    `lab.require_distribution` refuses a missing one with what to install.
  * `examples/92_an_unanticipated_idea_in_a_lab_session.py` is S-12: an idea
    no part of AlphaLab anticipates, in a session its test holds to at most
    60 lines, with every guarantee.

* **Strategies composed from parts** [plan WS-10]. These live in
  `alphalab.strategy`, change nothing about `StrategyProtocol`, and build on
  the strategy layer alone.
  * `start_ensemble` starts several strategies under their own identities;
    the run nets them and attributes each fill by contribution.
  * `Staged` composes a `Signal`, a `Construction` and an `Expression`, with
    the reference stages `TopScores` and `TargetWeightIntents`, an execution
    preference stated as order terms.
  * `alphalab.ml.ModelSignal` scores assets by a fitted model's predictions
    on features computed point in time.
  * `factor_library.MARKET_FIELD_READERS` is the execution path's record
    readers, now shared by the episode driver's observations and the model
    signal.

* **Two guides** [plan WS-19, WS-10, WS-20].
  * `docs/RESEARCH_WITH_ALPHALAB.md`, the first document after the README,
    goes from install to an exported experiment through `lab`.
  * `docs/AUTHORING_STRATEGIES.md` goes from one hook to an institutional book.
  * Each guide's code runs as one script in its test. The README counts its
    other examples again, held by the example guard.

* **Venue controls delivered during a run** [ledger FUT-044, plan WS-22,
  S-10]. A venue's halts, price bands and band references can now be
  announced while a run is under way, as well as declared before it. Each
  `DeliveredControl` is a halt, a band or a reference with the source,
  notice and version it came under; a later version of a notice replaces it,
  which is how a halt's end arrives.
  * **From the knowledge instant.** The order gate applies each one from when
    the run knew of it, never before, however early its stated start, and
    `context.universe.halted` and `price_band` show it from then.
  * **Bands and references.** A delivered band is read before a declared one.
    A delivered reference moves a declared band rule.
  * **Three paths in.** `LiveSession.deliver_halt`, `deliver_band` and
    `deliver_reference` record a control as known when it arrived and refuse
    one claiming to be known later. `RunSchedule.of(controls=)` delivers each
    at its knowledge instant in a backtest or replay, as a new
    `ScheduleKind.CONTROL`, pinned at 4.3.0.
  * **Kept and replayed.** Deliveries are kept on the market state --
    `alphalab.market.MarketState` gains `controls`, empty unless a control is
    delivered -- and written with the pipeline's market record only when there
    are some, so a live session's record replays to the same decisions. The
    live envelope stays at schema 3.
  * **Limits.** A halt that reopens by auction is declared before the run.
  * **Unchanged.** Runs that declare their controls compute what they did.
  * `examples/93_a_live_session_told_of_a_halt_and_a_band.py` is S-10's live
    leg, and `docs/LIVE_SESSIONS.md` is the live guide.

* **Depth: the book below the top, replayed, read and queued behind** [plan
  WS-17, ADR-0070, GAP-22; reopens BDY-003, changes BDY-018 for depth, extends
  AC-31]. A run could read only the top of the book: `publish_record` refused
  any payload but a quote, a bar or a tick, no hook received a book, and no
  file of depth could be read.
  * **Depth records** (`alphalab.market.depth`): `DepthSnapshot` (an L2
    snapshot, best level first), `DepthUpdate` (level changes, each a
    `LevelChange`, applied together under one sequence number) and
    `DepthOrderEvent` (an L3 order added, modified, cancelled or executed, by
    `DepthAction`), each with its asset, instant, sequence, venue and
    currency. `MarketInput` now admits them, so a `MarketRecord` and a
    `MarketDataset` carry depth on the canonical path.
  * **The book a run keeps.** `replay_depth` and
    `MarketEngine.publish_depth` replay each record into the asset's book --
    the existing `OrderBookSnapshot` in `MarketState.latest_books`, an L3 feed's
    resting orders (`RestingOrder`) in the new `MarketState.depth_orders` --
    and refuse, with the reason, a sequence at or before the last, a price
    that is not finite, a size or count below zero, a snapshot not best first,
    the removal of a level the book does not hold, an event for an order it
    does not hold or larger than it, a book fed both L2 and L3 records, and a
    book left crossed after a whole record. A locked book is data. Sizes are
    summed in the pinned accounting context.
  * **A depth event is a quote with its book.** A book with both sides is
    published as a `DepthReceived` -- a `QuoteReceived` whose quote, by
    `top_of_book`, is the top of the book, carrying the whole book -- so the
    mark, the price gate, the fill policies, the venue gate and the queue
    models read it as any quote. A book with an empty side is published as a
    `BookUpdated` and marks nothing. A marketable order takes the best level's
    size; no book is walked. The price gate holds every price a depth record
    shows to be positive unless the instrument allows negative prices.
  * **The depth hook.** `DepthStrategyProtocol` declares an optional
    `on_depth`; `BaseStrategy` answers nothing. A `DepthReceived` or a
    `BookUpdated` reaches it, and no other hook, for a strategy subscribed to
    the new topic `depth` that defines it: `on_quote` never receives a book.
    `context.market.book(asset_id)` reads the book at any event;
    `DepthViewProtocol` names it, `NoMarket` answers `None`, and
    `MarketViewProtocol` is unchanged.
  * **Queues over depth** (`alphalab.execution.queue`). `QueueObservation`
    gains `bid_levels` and `ask_levels`, the displayed levels a depth event
    showed. `PriceTimeQueue` reads them: an order behind the best price joins
    behind what is displayed at its price, and the queue ahead is bounded by it
    at any level; its fields and description are unchanged. New models:
    `ProRataQueue` (a print at the level shared by size, rounded down to the
    order's own precision), `HiddenLiquidity` (a declared fraction of what is
    displayed assumed ahead) and `FillProbability` (a declared chance that a
    fill at the level happens, drawn by `fill_draw` from the seed, the order
    and the instant). A model may implement the optional
    `OrderAwareQueueModel` methods to read the order's key and size; the
    pipeline calls them when present.
  * **Depth from a flat file** (`alphalab.market.depth_files`):
    `DepthColumns` with `read_depth_updates`, and `OrderEventColumns` with
    `read_depth_order_events`, read a table through the columns the caller
    states, refusing an unreadable row with its line.
  * **Kept and replayed.** `DepthReceived` and an L3 feed's orders are written
    with the pipeline's market record -- the orders only when there are some --
    so a run with depth restores whole; a run without depth keeps its form.
  * **Rate.** `benchmarks/benchmark_depth.py` replays 50,000 L2 updates and
    50,000 L3 events through the depth path and requires 50,000 book events a
    second in every authoritative cell, pure Python; it reports a depth-driven
    backtest's records a second beside them.
  * **Time** stays float seconds; integer nanoseconds are 5.0's (DAT-008).
  * **Pegged, trailing and contingent orders** stay strategy logic (GAP-52,
    revisited as planned): `docs/MICROSTRUCTURE.md` gives the recipes -- a
    peg to the best bid, a peg to the mid, a trailing stop, one order
    cancelling another and a bracket -- each run by its test.
  * `examples/94_a_passive_market_maker_on_replayed_depth.py` is WS-17's study:
    a market maker on a replayed L2 feed under five fill models.

## Changed

* **The execution pipeline's module, decomposed** [plan WS-15, GAP-34].
  `alphalab/runtime/execution_pipeline.py` held the step, its public types and
  about 280 helpers in 11,231 lines. They now live in 26 internal modules under
  `alphalab.runtime._pipeline`, one concern each, each importing only from the
  modules below it, so the import graph stays acyclic. The pipeline module, now
  2,499 lines, keeps the step and is where every public name is read from: each
  public type keeps it as its module. Nothing an application imports has moved.
  The public API manifest, every identity and every persisted format are
  unchanged.

* **CI runs every gate on Windows** [plan WS-21, GAP-35, GR-8]. Windows had
  never run a gate (ledger BDY-027). CI's quality matrix gains `windows-latest`
  beside Linux and macOS, under CPython 3.12, 3.13 and 3.14, every step the
  other cells run. The cell installs `tzdata`, the time-zone database Windows
  lacks, as a caller would: the core keeps zero runtime dependencies, and
  `resolve_zone`'s refusal names the package. `.gitattributes` checks every
  text file out with LF on every platform. The benchmarks stay on Linux and
  macOS. Every Windows cell passed at M11, and Windows is supported: a caller
  there installs `tzdata` (*Fixed*, below, records what the cells found).

* **The spine, faster, its identities identical** [plan WS-15, GAP-14]. M11
  requires each of the four run paths -- the pipeline, a backtest, its replay
  and marks -- at least 1.50 times as fast as M11's start, side by side on one
  runner in every authoritative hosted Linux cell: the owner's revision of
  WS-15's original twice, which moves to v4.4 (FUT-054). `benchmark_spine_set`
  prints each path's two figures and their ratio to three places beside the
  requirement, which it reports and does not gate (TD-136). Each change keeps
  every run's bytes, and so its identity, and states its delta on
  `benchmark_spine_set`:
  * a run's digest converts each class by a plan decided once, not by five type
    tests and a field-table walk per value: 82.1 to 41.7 microseconds a record
    (TD-110);
  * a state is rebuilt from its fields read in one call, the changed ones
    overwritten, not by asking of each field whether it changed: about 3% on the
    four run paths, measured beside its predecessor -- the pipeline 304.4 to
    295.6, a backtest 293.5 to 285.5, its replay 300.8 to 293.0 and marks 84.7
    to 82.0 microseconds a record (TD-111);
  * the risk state is refreshed from a marked book in one transition,
    `RiskEngine.refresh`, where integrating its exposure and margin and marking
    it built the state three times: beside its predecessor, the pipeline 2.4%
    faster, a backtest 2.5%, its replay 1.9% and marks 4.2% (TD-112);
  * the persistent containers read and write without the frames around their
    work, and `PersistentMap`, `PositionBook` and `BookMarketValues` answer
    `get` themselves, where `Mapping.get` raised and caught a `KeyError` for
    each absent key: the pipeline 2.9% faster, a backtest and its replay 3.1%,
    marks 2.8% (TD-113);
  * an identifier minted outside a seeded source reads its sixteen bytes from
    the OS 256 identifiers at a time rather than in a system call each, still
    a version-4 UUID of the OS's bytes, a forked child discarding what it
    inherited; and the version-4 bits are set in one operation each: the
    pipeline, which mints unseeded, 5.7% faster (TD-114);
  * a run's record is converted for the encoder an item of a collection at a
    time as it is written, a `Decimal` as its text, and hashed in slices,
    rather than converted whole and then copied whole to bytes: the same text
    and digest, the digest's figure 6.5% faster, and at 500 assets the year's
    digest peaking at 624 MB rather than 986 and the ten years' at 5,083 MB
    rather than 7,117 (TD-115);
  * a UUID's canonical text is validated without parsing it, anything else
    parsed as before; a submitted order is stored and its event recorded in
    one state; a key never written is absent from a persistent map without a
    second lookup; and three hot reads no longer call `typing.cast`: the
    pipeline 2.5% faster, a backtest 2.7%, its replay 2.6%, marks 1.1%
    (TD-116);
  * the execution path's eight states -- the pipeline's, the run's, and the
    allocation, execution, market, OMS, risk and strategy-context states -- are
    copied by their instance dictionary when one changes, rather than rebuilt
    through a constructor that sets each field in turn: the pipeline's
    sixteen-field state was rebuilt fourteen times a record with a fill. Each
    is a frozen dataclass whose generated `__init__` only assigns its fields,
    so the copy is what it would build; `common.evolve.clonable` admits no other
    kind. Beside its predecessor the pipeline is 7.5% faster, a backtest 7.6%,
    its replay 7.2% and marks 11.4%, the year at 500 assets peaking at 692 MB
    as before (TD-126);
  * the risk refresh does its per-call work once where it can: in a UTC zone,
    clear of a day's boundary by a millisecond, a daily loss limit's trading
    day is arithmetic on the timestamp rather than a zone conversion -- the
    conversion still taken near a boundary, before 1970 or after 3000 (where
    Windows' conversion ends, so no platform answers otherwise than it did),
    and in every other zone; a one-currency book answers which other currencies it holds
    without sorting them (`PositionBook.holds_only`); and the zero at the cent
    is one constant rather than a literal parsed on every refresh. Beside its
    predecessor the pipeline is 3.4% faster, a backtest 3.7%, its replay 3.6%
    and marks 3.3% (TD-127);
  * identifiers are written a batch at a time: the OS's 4 KiB read becomes 256
    identifiers' text at once, and a seeded source, after its first sixteen,
    draws 256 at once by the same calls in the same order -- the same text, the
    same stream, the same position when a run is stopped and resumed. Writing
    each identifier's digits, version, variant and dashes on its own was most
    of what minting cost. Beside its predecessor the pipeline, which mints
    unseeded, is 7.0% faster, a backtest 3.5%, its replay 3.8% and marks 3.4%
    (TD-128);
  * the accounting context is entered without a context manager -- the current
    context kept, a fresh copy of the accounting context made current, the kept
    one restored however the body ends, which is what `localcontext` does -- on
    every decorated engine transition; an order's eighteen fields are rebuilt
    by `evolve` rather than by asking each whether it changed; and a fill's
    allocation is recorded and applied in one state rather than two. Beside its
    predecessor the pipeline is 1.1% faster, a backtest 1.4%, its replay 1.8%
    and marks 1.7% (TD-129);
  * an order the execution pipeline places is submitted and accepted in one
    OMS state, `OMSEngine.submit_and_accept`: the same checks in the same
    order, the same two events with their identifiers minted in the same
    order, the accepted order stored once where the two transitions added the
    submitted one and replaced it. Beside its predecessor the pipeline is 1.9%
    faster, a backtest 1.9%, its replay 2.3% and marks 0.4% (TD-130);
  * a step given no fill policy uses one frozen full fill rather than building
    one on every event; a simulator configured by its commission and slippage
    roles prices every fill by one cost model, found among the few kept by the
    very role objects it holds (compared with `is`: `id()` raises an audit event
    on every call, which a trial worker's network-refusing hook then ran on
    every fill), rather than lifting them into a new one on each read; and `record_fill` builds an empty holdings map only for a strategy
    holding nothing. Beside its predecessor the pipeline is 0.9% faster, a
    backtest 0.8% and its replay 0.6%; marks, almost none of whose records
    places an order, measured 0.7% slower, within its noise (TD-131);
  * a frozen dataclass's generated `__init__` writes each field with
    `object.__setattr__`, looking the field up on the class every time, and a
    record builds some eighty frozen slotted dataclasses. `common.evolve.slot_init`
    gives a class the same `__init__` -- the same parameters, defaults and
    annotations, so the same signature -- writing each field through its slot
    descriptor, then calling `__post_init__` as before; it refuses any class it
    cannot build identically. It marks 102 classes: every event of the
    allocation, execution, market, OMS, portfolio and risk event modules and the
    44 other classes a spine record builds. Beside its predecessor, under
    CPython 3.12 the pipeline is 7.6% faster, a backtest and its replay 7.9% and
    marks 7.6%; under 3.13 6.6 to 7.1%, under 3.14 4.9 to 5.5% (TD-132);
  * a re-mark on the same side of the book moves its totals by six exact
    operations taken inline, in the order the stepwise form takes them, which
    still refuses in the same words when one cannot be exact; the old entry is
    read once, from the book's own view, and a book without groups is not
    regrouped; and a mark with nothing pending sorts nothing. Beside its
    predecessor, under CPython 3.12 marks are 3.2% faster and the fill paths
    within their noise; under 3.14 marks 4.6% and the fill paths 1.2 to 1.3%
    (TD-133);
  * a seeded source draws a batch's bits in one call: `getrandbits` builds its
    result from 32-bit words, the first the least significant, so one draw of
    the batch's bits is its draws of 128 in turn, and written big-endian it is
    already in the order it is handed out -- the same stream and position,
    about 60 ns an identifier less, within noise on every path (TD-134);
  * a record that asks nothing skips the calls an empty batch leaves undone --
    the cancels, amends and packages, routing, exercises and elections, and
    allocation's glue -- each replaced by what it returns for one; every call
    that can act or refuse on a quiet record still runs, the budget's prices
    among them. Marks are 5.7% faster under CPython 3.12 and 3.14, the fill
    paths within their noise (TD-135).
  * the accounting context is switched once where switching again changes
    nothing. Every engine transition runs in a fresh copy of it, about 0.4
    microseconds a switch, sixteen a record with a fill. Inside another
    transition, before anything that could change the context has run in it,
    the copy already current is the one a switch would install, so the body
    is called directly there: the event step from `RunEngine.advance`,
    `process_record` and `process_quote`; the step's marking and first risk
    resync, before any strategy runs; a position's fill and settlement inside
    the portfolio's transitions; and the backtest and replay drivers ask
    whether a slice could close before calling `RunEngine.close_slice`, which
    still switches, as every run entry point does. Every transition after
    user code -- a
    strategy, a context factory, a fill policy -- still switches, so a
    strategy that changes the decimal context changes a run exactly as it did;
    a test pins such a run's identity from before. A record with a fill
    switches nine times rather than sixteen, a mark seven fewer. Beside its
    predecessor, under CPython 3.12 marks are 6.3% faster, a backtest 1.3%,
    its replay 1.6% and the pipeline 0.4%; under 3.14 marks 7.7%, a backtest
    2.2%, its replay 2.0% and the pipeline 1.3% (TD-137).
  * transitions that ran back to back share one switch of the accounting
    context: after a fill, recording it in the allocation ledger and applying
    its execution, and the risk resync's net asset value and refresh -- the
    first of each pair changes no context, so the second computes the same in
    its copy. The resync's cash and exposure are still summed in the caller's
    context, as before. A simulated full fill builds one execution state
    rather than one holding its submission alone and another on top of it;
    allocation reads its budget once, sorts a batch of one order not at all,
    and parses no literal on each call. Beside its predecessor, under CPython
    3.12 the pipeline is 2.5% faster with TD-139, a backtest 1.9% and its
    replay 1.8%; under 3.14 2.5%, 2.7% and 2.7%; marks within noise (TD-138);
  * an order id's text is written once and kept on the id, outside its
    fields -- the pipeline wrote it from the UUID three times an order, about
    0.4 microseconds each -- and the OMS starts an asset's working set, for
    each order placed where none is working, by building the one-entry store
    directly rather than through the constructor's loop (TD-139).
  * work a record did twice, or rebuilt where nothing changed, is done once:
    the risk refresh names a daily loss limit's trading day once for the same
    limit at the same instant -- the resync after a fill asked what the
    step's first asked, and every record of one instant asks alike; the price
    gate compares a record's prices without a generator, in the same order;
    a log is extended as one view, and the OMS appends a fused transition's
    two events as one extension; an order's refusal text is formatted only
    when a transition is refused; order validation, a contribution split and
    a cost's rounding read constants and a kept quantum; and a record that
    asks nothing takes the strategies and the allocation's start in one
    state. Beside its predecessor, under CPython 3.12 every path 1.9 to 2.1%
    faster; under 3.14 1.6 to 2.7% (TD-140).
  * a state copied by its dictionary (TD-126) is given the dictionary whole --
    one merge of the original's and the changes, in its fields' order -- where
    a new instance was asked for its dictionary and it was filled: on CPython
    3.13 and 3.14 that cost half again as much, and a record with a fill
    copies two dozen states. Beside its predecessor, under CPython 3.14 the
    pipeline is 2.2% faster, a backtest 2.0%, its replay 1.9% and marks 3.1%;
    under 3.12 0.8 to 1.6% (TD-141).
  * after a fill, the allocation the fill leaves and, its order terminal, the
    release of what the reservation still held and the retirement of its
    contributions are taken into one pipeline state rather than two; and a
    run that declares no instruments -- so no margin, initial margin or
    borrow to refuse an order by -- is no longer asked of each order whether
    it grows a position. Beside its predecessor, under CPython 3.14 the
    pipeline is 1.8% faster, a backtest 2.0% and its replay 1.9%; under 3.12
    0.8 to 1.3%; marks within noise (TD-142).
  * a capture's own work made cheaper, every output the same, because the
    run it captures got faster: PC-07 holds series and trace to 15 percent
    of the run, and benchmarks run 48941612641 read 15.34 and 16.23 percent
    on hosted Linux under CPython 3.12 at `0299dd9`, a failed gate. An exact
    float is checked finite by one subtraction; a record of numbers -- the
    equity point every step records -- is written by one template; a
    mapping's text key, a one-field record, a one-entry log and a step of
    equity points alone skip the generic calls; a period whose equity did
    not move returns +0.0 without the arithmetic; a series' id is written
    once, not again for the record's check; and the step loop tells the
    observer of a slice close only when one ran. Every `trace_id` and
    `series_id` is the one it was; PC-07's limits and what the trace covers
    are unchanged. On the reference machine series and trace read 11.1 to
    12.4 percent, from 12.3 to 14.6 (TD-143).
  * the questions a run asks of every record -- whether a strategy wants
    slices, fills, orders or child fills; whether an intent is unpriced, a
    cancel, an amend, an exercise or an election; which strategies a topic
    reaches; whether pending marks are in order; which limits are breached
    -- are asked by loops, lists and `map` where each built a generator: the
    same question of the same values, in the same order, stopping where it
    stopped. A backtest started 12.5 generators a record and starts none.
    Beside its predecessor, under CPython 3.14 the pipeline is 2.6% faster,
    a backtest 2.5%, its replay 2.1% and marks 1.0%; under 3.12 1.2 to 1.8%
    (TD-144).
  * three pairs of a record's pipeline states with nothing between them
    reading what the first changed are taken as one: the strategies and the
    allocation for a batch of orders, which skips the instructions step it
    has nothing for; an approved order's risk judgement and its acceptance;
    and a report's fill with the portfolio it books, the last report's
    allocation with the fills and trades. Beside its predecessor, under
    CPython 3.14 the pipeline is 1.4% faster, its replay 1.0% and a
    backtest 0.7%; under 3.12 0.8 to 0.9% (TD-145).
  * **Met on hosted Linux.** In three consecutive benchmark runs -- two on
    `339fa5f`, one on `f929cfb` -- every run path read at least 1.50 times
    M11's start in every authoritative cell, side by side on one runner: the
    least 1.563 (CPython 3.14, a backtest's replay), the most 1.966 (3.12,
    marks). Every identity is identical, and PC-07's capture limits and the
    executor's budget held in each run.

* **A spawned worker freezes what it loads** [plan WS-05 item 15, ADR-0072,
  TD-148]. M11's speed-ups made the executor benchmark's trials about 40
  percent cheaper, while a worker's start stayed the same. Benchmarks run
  49025070071 then read the executor's net cost at +6.3 percent of the
  trials' time on one hosted CPython 3.13 runner at `967e575`, against the
  plan's 5: a failed gate.
  * A worker now pauses the collector while it imports AlphaLab and the
    experiment, then freezes what the import made (`gc.freeze`). No collection
    during a trial scans those few hundred thousand objects again.
  * Its trials pay less for collection than the same trials in a process that
    never froze them, which offsets part of its start.
  * The collector runs during every trial, as
    `tests/integration/test_spawned_trials.py` holds.
  * The budget is unchanged, and every record is the one it was. Measured
    paired on the reference machine: 3.5 percent before, 1.5 to 1.9 after.

* **A capture reads its steps in batches** [ADR-0055 settled point 7, PC-07,
  TD-154]. Benchmarks run 49118699511 read series and trace at 16.33 percent
  of the run on one hosted CPython 3.13 runner at `a9ea9f0`, at a trade on
  every eighth record, against PC-07's 15: a failed gate. Paired on the
  reference machine, the same code read 12.65 to 12.96 percent there and
  `44eaada`, whose hosted runs had passed, 12.80 to 13.30: the capture had not
  grown dearer, but M11's faster run had raised its share to a thin margin.
  * The capture takes the state each operation leaves and reads them 64 steps
    at a time, where it read each between two of the run's steps, on caches
    the step had just filled with its own code and data -- as the trace's
    links already were (ADR-0055 settled point 6).
  * Every state is immutable, so a state read 64 steps later holds what it
    held: every `series_id`, `trace_id` and count is the one it was, under
    every extractor option and every retention.
  * Errors keep their order. A refusal still fails the capture after any step
    the trace cannot write before it, and before anything the run did after
    it. It surfaces at the end of its batch, so a refused capture's run takes
    up to 63 more steps before the capture refuses; a refused capture returns
    no result, and a capture the run's configuration refuses is still refused
    before any record.
  * On the reference machine (paired, on battery power) series and trace now
    read 8.73 to 10.15 percent under CPython 3.12 and 9.03 to 10.31 under
    3.13, the series alone 0.53 to 2.47 and 1.24 to 2.72. PC-07's limits and
    what the trace covers are unchanged.

* **A pending debit holds back only what credits arriving by its date leave
  unpaid** [plan WS-27, S-14, ADR-0077 settled point 8, ADR-0067 settled point
  3]. Three checks now read a currency's pending entries along their dates: a
  purchase's coverage (ACC-017), an FX deal's, and the risk gate's buying
  power. A payment may spend the cash settled now, less the most the entries
  take of it at or after the payment's instant.
  * A debit that credits arriving by its date pay holds nothing back. Until
    now a purchase's coverage and buying power held every pending debit back
    in full. A currency hedge cut back pays dollars on the day its earlier
    sales bring more, so it left the book less to buy with, and two of S-14's
    purchases were refused.
  * A debit due before the credit that would pay it still holds back what it
    pays, and a credit still pays nothing before it arrives (FUT-015).
  * It applies to every pending entry, a security's T+n settlement among them:
    a purchase pending to a date that a sale's proceeds arrive by is paid by
    them.
  * More is spendable only where a pending credit arrives by a pending debit's
    date, so a run with such a debit may now buy what it was refused, and its
    result moves. Elsewhere every figure is unchanged, buying power to the
    cent, and every identity and digest the suite pins held.

* **A release is developed under its own version** [plan WS-29]. The package
  reports 4.3.0 while 4.3.0 is developed, so the records that move with the
  code are this release's as they change: the public-API manifest and its
  history copy (`docs/api/history/4.3.0.json`), the release certificate, and
  the ledger, which takes no finding for a release beyond the package's.
  Until now the suite held every commit to the release state (ledger DOC-013,
  TST-024), so a name added during development failed it until the version was
  bumped at the end. The tree states which it is: a development tree leads its
  CHANGELOG with `# [4.3.0] - Unreleased`, and
  `release_preflight.development_problems` -- run by the suite -- holds it to
  everything a release is held to but that heading's date. The release gate,
  `release_preflight.py version`, is unchanged and refuses the tree for that
  heading, so a development tree is never tagged or published. The documents
  a reader installs from -- the README, `docs/INTEGRATION.md`, the version
  markers -- keep describing 4.2.1, the release that can be installed, until
  the release commit dates the heading and moves them; none may call 4.3.0
  unreleased or a candidate, which is what v4.2.0 was published saying.
  `.github/workflows/preflight.yml` expects 4.3.0, and its push route names
  `work/v4.3.0-release`: the development branch never triggers it (plan
  decision D-W1).

## Deprecated

* **`ml`'s duplicate helpers and splitters** [plan H.1, V.3, GAP-48,
  ADR-0058, ADR-0064 settled point 23]. They are deprecated since 4.3 and
  removed in 5.0. Each keeps its behaviour, and its docstring names its
  replacement:

  | Deprecated | Use instead |
  | --- | --- |
  | `ml.matrix_inverse` | `common.linalg.least_squares` or `cholesky` to solve; `pseudo_inverse` where the inverse is wanted |
  | `ml.transpose`, `ml.matmul`, `ml.identity` | The standard-library expressions their docstrings give, which return the same values |
  | `ml.walk_forward_split` | `research.walk_forward_splits`, or `research.cross_validation_splits` with `CVMethod.EXPANDING` or `ROLLING` |
  | `ml.k_fold_split` | `research.cross_validation_splits` with `CVMethod.PURGED` |

  The deprecation is documented, not warned: the package raises no warning, a
  rule its suite has held since v2.17. Nothing in the library calls them, as a
  regression test holds. `ml.Matrix` is not deprecated.
* **`portfolio_optimizer`'s standalone rebalance rules, superseded** [ADR-0063
  section 6]. `RebalanceTrigger` and `check_schedule_rebalance`, whose month is
  thirty days, and `check_threshold_rebalance`, whose threshold defaults to
  0.05, are superseded since 4.3, as are the `rebalance` methods of
  `PortfolioManager` and `PortfolioEngine` that read them. They are unchanged
  until 5.0. The replacements are `alphalab.rebalancing`'s triggers, which
  state every parameter, and `RebalancingStrategy`. Like `ml`'s, the change is
  documented, not warned.
* **The reinforcement-learning environment's invented limits** [plan WS-16,
  GAP-46, ADR-0069]. `reinforcement_learning`'s `_default_pipeline_config`
  builds an environment's limits itself: ten times the starting cash of
  headroom, leverage of ten, a 100 percent drawdown limit and no daily loss.
  It is deprecated since 4.3 and removed in 5.0. The replacement is
  `backtesting.episodes.EpisodeSpec` with the caller's own `RunConfig`. The teaching
  environment, `create_environment` and `step_environment`, is unchanged.
  Like the others, the deprecation is documented, not warned.

## Fixed

* **A rebalancing strategy's book through a split or an issuer's exchange**
  [found composing scenario S-01 whole, M13]. `RebalancingStrategy` kept its
  book from its fills alone. A split, a stock dividend and an issuer's
  exchange restate a held position without a fill, so its book drifted from
  the run's measure. A 2-for-1 split of a held asset left the book at half the
  shares the account held, and every later rebalance sized its orders from
  it. A cash merger closed a holding the book still counted. The strategy
  context now carries the run's measure: `alphalab.strategy.StrategyContext`
  gains `holdings`, a `HoldingsProtocol` -- the strategy's own signed
  position per asset, its share of every fill, restated with the account. The
  pipeline overlays it on every dispatch from allocation's
  `strategy_positions`, through `alphalab.runtime.context_views.HoldingsView`.
  A context built outside the pipeline defaults to `NoHoldings`, which says
  nothing was supplied. At each slice the rebalancer reconciles its book to
  the measure. A run that restates nothing decides exactly as before: example
  83's pinned record and every rebalancing test are unchanged.
  `tests/integration/test_strategy_holdings.py` holds it through a split and
  through a cash merger beside a second strategy.

* **Conditional VaR reports, never divides by an empty tail** [ANA-007]. Its tail
  is the returns at or below the interpolated historical quantile, never empty
  in exact arithmetic; with returns tied at the minimum the interpolation could
  round a unit in the last place below every return, and a backtest with
  analytics on raised `ZeroDivisionError`. An empty tail is now the lowest
  returns, which is what it holds exactly. No tail that was not empty changes,
  so no figure a run reported before moves.

* **A design with a dependent column is refused as ill-conditioned** [NUM-018].
  `common.linalg.least_squares` documents that a rank-deficient design -- a
  regressor beside a multiple of itself -- is refused with
  `IllConditionedError`. For many such designs it raised instead that the
  singular values had not converged: two exactly parallel columns leave a
  column of rounding noise, and one-sided Jacobi's relative criterion cycles
  on noise. `singular_values` failed the same way on such a matrix.
  * **No converging input changes.** Every matrix that meets the strict
    criterion gets it alone, as before, so every pinned value holds.
  * **Only after 64 sweeps.** A matrix that has not settled by then has any
    column within the sweeps' own backward-error bound of zero left out of
    further rotations, and its norm is reported.

* **Example 39 says what its output shows** [DOC-015]. It printed a bond's
  accrued interest under each day count and said "three answers", but
  ACT/365F and ACT/360 gave the same accrual: a bond accrues the fraction of
  its coupon period elapsed, so an actual-day basis's year cancels and only
  the 30/360 family differs. It now says so, prints BUS/252's refusal, and the
  false statement is pinned absent
  (`tests/regression/test_corrected_statements_stay_corrected.py`).

* **An unseeded run no longer borrows the identifier stream around it**
  [DET-007, plan WS-02]. `id_scope(None)` -- how every driver opens an
  unseeded run's scope -- did nothing, so a run declared unseeded but started
  inside another seeded scope minted from that scope's stream. Its
  identifiers looked reproducible and were not its own, and every identifier
  the outer scope minted after it moved. The scope now installs `uuid4`, as
  its docstring and ARCHITECTURE said it did, and the outer stream advances by
  exactly zero across it, for the backtest, the replay and the session
  (`tests/regression/test_unseeded_scopes_are_isolated.py`, which fails on the
  parent commit). Seeded runs are unchanged, and so is every certified
  identity: the certificate's evidence did not move, only the source digest it
  names. An unseeded run that relied on an outer scope for reproducible
  identifiers now mints from `uuid4`; give it its own seed instead.
* **A tracker run and a research job are identified by what they are**
  [DET-007, plan D-54-7]. `experiment_tracking.start_run` and
  `cloud_research.submit_research_job` drew their identifiers from the
  ambient stream: inside a seeded scope each consumed one of that scope's
  identifiers, and outside one the same record had a new identity every time
  it was made. Both now derive the identifier as an instrument's `asset_id`
  is derived (ADR-0016): `uuid5` over a canonical key holding a scheme tag
  (`alphalab.experiment_run.v1`, `alphalab.research_job.v1`), the record's
  place in its tracker or cluster, and what it declares (a job's arguments
  excepted). Starting a run draws nothing from any stream; a submission draws
  only the stamp of its queue event, as every engine's events are stamped. A
  lifecycle that tracks experiments now reproduces byte for byte without a
  seed (`tests/regression/test_registries_derive_their_ids.py`,
  `tests/unit/lifecycle/test_lifecycle_serialization.py`). Identifiers
  already recorded are read as they were; new ones are derived.
* **Documents that told strategy authors and security readers what the code
  does not do** [plan WS-20, GAP-30's High items]. COMPOSING said a refused
  amend loses the original order; the order keeps working (CON-X4,
  FUT-031). `nowandfuture.md` said three strategy hooks are never invoked;
  all ten are delivered (CON-N2, EXE-005). The capability matrix, and an
  example's comment, described the position check's v3.10-era defect as
  current (CON-X1, KD-001). VISION listed an HMAC-signed venue transport the
  library no longer ships. CONTRIBUTING invited broker and data-provider
  adapters, which belong to the host (CON-X14). ARCHITECTURE said loading
  code is the host's without naming `cloud_research.resolve_task`, the one
  exception (CON-A5, BDY-028), and its authoritative status section had no
  word on v4.2 (CON-A15). Each statement was corrected against the code, and
  `tests/regression/test_corrected_statements_stay_corrected.py` keeps the
  false ones out and requires the status section to describe the current
  minor release.
* **Every remaining documentation contradiction, closed** [plan WS-20, GAP-30's
  Medium and Low items, D-K3]. The 31 statements the v4.2.1 audit found stale
  are corrected against the code:
  * **ARCHITECTURE.** Its diagrams drew the Workbench, Strategy Studio and a
    cloud runtime as layers above the library, six releases after v3.11
    removed them; each diagram now names what exists, with presentation,
    orchestration and hosting the host's (CON-A13). Its source layout had lost
    five packages (CON-A9). Its standalone-engine list carried `options`, which
    the execution path has always read (CON-A3), and five packages v4.3's own
    edges brought onto the lifecycle path. "No migration path" contradicted its
    own section on upgrades (CON-A2). Smaller claims were corrected: a
    platform that is a library, safe concurrency that is single-threaded runs,
    traceability that was never built, a Feature Store that computes, factor
    and network examples never built, a version history that ended at v3.10
    (CON-A1, A4, A6 to A12, A14).
  * **nowandfuture.** Invariant 2 forbade the migration framework v3.10 built
    (CON-N4). Classification has had other dimensions since v3.12 (CON-N1). The
    verification block's counts went stale, and are now count-free (CON-N3).
    Section 2 pointed at a section 17 that no longer lists what may be added
    (CON-N5). The release history ended at v4.0.0, out of order, counting 49
    ADRs, and the footer said "through v4.0.0" (CON-N6).
  * **The rest.** README's public names and tested Pythons (CON-X10, X12),
    CONTRIBUTING's counts (X13), the release checklist's script names (X5),
    GETTING_STARTED's examples (X6), EXAMPLES' count (X7), the documentation
    index's audit reports (X8), ROADMAP's dimensions (X9), SYSTEM_DESIGN's
    interaction diagram (X3), and a reference configuration that suggested a
    seed, a time zone and a currency the engine refuses to assume (X15).
  * **ADR-0006 and ADR-0007** now say they were superseded by ADR-0046 (D-K3).

  CON-X2, CON-X11 and CON-V1 were already corrected, and VISION's transport
  line and the transport's docstring already true; each was checked again.
  `tests/regression/test_architecture_names_what_exists.py` and
  `test_documents_count_the_tree.py` hold every count and list read here:
  * ARCHITECTURE's diagrams name no removed package, and its layout names
    every package;
  * the standalone list in both documents is measured against the import
    graph;
  * README and CONTRIBUTING count the tree, the index names every audit
    report, and no reference configuration suggests a default.

* **The normal CDF keeps its lower tail** [NUM-017]. `common.statistics.normal_cdf`
  was the standard library's `NormalDist.cdf`, `(1 + erf(x / √2)) / 2`, whose
  relative error below 0 grew to `4e-11` at `-5` and two percent at `-8`, and
  which returned exactly 0 below about `-8.3`. Below 0 it is now
  `erfc(-x / √2) / 2`. At and above 0 it is unchanged, value for value, so a
  probabilistic or deflated Sharpe ratio above one half is unchanged too, and
  one far below its benchmark is a small probability rather than zero
  (`tests/regression/test_normal_cdf_keeps_its_lower_tail.py`).

* **A schedule allocates the same for every caller** [EXE-015].
  `execution.plan_schedule` ranked its remainders by a sort key that negated
  each `Decimal`, and a negation rounds to the caller's context. Inside a run,
  which is pinned to 34 digits, ten units over a TWAP's three slices are
  `3, 4, 3`; called directly under the default 28 digits, they were `4, 3, 3`.
  The ranking now compares the remainders exactly, so a direct call allocates
  as a run does, under any context. No run's allocation, and no `result_id`,
  moves. Equal slices tying exactly would change existing runs, and is FUT-048,
  for 5.0.

* **What the first Windows cells found** [plan WS-21, GAP-35]. CI's Windows
  cells (*Changed*, above) ran the suite on Windows for the first time.
  * **`persistence.fsync_directory` refuses on Windows what it refuses
    elsewhere.** Windows cannot open a directory to flush it, so there the
    function flushes nothing, as documented. It also checked nothing, so a
    missing path or a file passed where a directory was meant went unnoticed
    on Windows alone. It now raises `FileNotFoundError` or
    `NotADirectoryError` there, as it does on Linux and macOS.
  * **The release preflight's rebuild reads the commit's bytes, whatever the
    host's git settings.** `release_preflight.py distributions` rebuilds both
    artifacts from `git archive` of the commit they were built from.
    `git archive` converts line endings as a checkout would, and Git for
    Windows sets `core.autocrlf` by default, so on Windows every text file the
    commit's `.gitattributes` did not pin came back with CRLF, and neither
    artifact rebuilt to the same bytes. The archive is now taken with that
    conversion off; the commit's own `.gitattributes` still apply.
  * **The release preflight supplies a time-zone database where the platform
    has none.** It installs each artifact alone into a fresh environment and
    runs the installed smoke test there. On Windows, which has no IANA
    database, that environment could resolve no time zone, and example 11's
    `"UTC"` was refused -- naming `tzdata`, as `resolve_zone` does. On Windows
    the environment now gets `tzdata` first, at the version the interpreter
    making it has installed, as a caller there installs it; an interpreter
    without it is refused by name. On Linux and macOS the environment holds
    the artifact alone, as before.
  * **The suite runs on Windows.** It read files in the platform's default
    encoding, which is cp1252 on Windows; it compared paths written with the
    platform's separator against paths written with `/`; and it ran `bash`
    by bare name, which on Windows finds WSL's launcher before Git's bash.
    Every file is now read as UTF-8, every repository path compared in `/`
    form, and `bash` found on `PATH`. No engine behaviour changes.

## Security

* **The HTTP transport opens `http://` and `https://` only** [SEC-002, plan
  WS-23]. `alphalab.marketdata.HttpTransport.get` passed its URL to `urllib`,
  which also opens `file://`, `ftp://` and `data:` URLs: given
  `file:///etc/hosts` it returned the file's bytes as if a provider had sent
  them. A transport's URL is configuration, so this is a trust boundary of
  the class BDY-028 named. Every other URL, and one with no host, is now
  refused with a `MarketDataError` before anything is opened, and a redirect
  is followed only to `http://` or `https://`, checked before `urllib`'s own
  rules (which would follow `ftp://`). An `https://` request still carries
  AlphaLab's TLS policy. `SECURITY.md` says so (CON-X16), and
  `tests/unit/marketdata/test_http_transport.py` holds it against a loopback
  provider; it fails on the parent commit.

* **A research cluster runs a task by name** [SEC-001, GAP-05, plan WS-23 and
  D-54-6, ledger BDY-028]. `cloud_research.run_cluster_cycle` takes a
  `registry`, and looks each job's task up in it by name. A name it does not
  hold -- a dotted path to a real, importable function included -- fails the
  job before anything is imported or submitted, and nothing is resolved as a
  path. The cycle also takes `assign`, the `AssignmentPolicy` its workers
  follow, `cluster_scheduler`'s included. Without a registry a task is a
  dotted path, resolved as before: `resolve_task` is superseded and stays
  until 5.0 (`tests/unit/cloud_research/test_registered_tasks.py`).

---

# [4.2.1] - 2026-11-09

**A documentation and release-integrity patch: the 4.2 release's own documents
corrected where they described it as unpublished, the release checks that let
them through extended, and the trust boundary of `alphalab.cloud_research`'s task
resolution stated. The engine's behaviour, its public API, its persisted formats
and every run's `result_id` and `configuration_id` are the 4.2.0 release's.**

v4.2.0 was published on 2026-11-01 with its CHANGELOG heading, its README, its
`docs/README.md` and `docs/INTEGRATION.md`, ROADMAP and the API history's index
still describing it as unreleased, a release candidate or not yet published, and
naming v4.1.0 as the published release. The release checks read version numbers,
and every number agreed. Ledger IDs are given in brackets.

## Fixed

* **The release status in every release-facing document** [DOC-013]. The 4.2.0
  heading is dated 2026-11-01; `README.md`, `docs/README.md`,
  `docs/INTEGRATION.md`, `ROADMAP.md`, `docs/api/history/README.md`,
  `nowandfuture.md` and the ledger's status say what is true now. The `[4.2.0]`
  entry below is otherwise as it was written: its *Accepted as future work*
  section predates phases 5 and 6, and the work accepted when 4.2.0 was
  published is FUT-042, FUT-044, FUT-045 and FUT-046 (ROADMAP, *Future work*).
* **The API history's copy of 4.2.0's manifest** [TST-024].
  `docs/api/history/4.2.0.json` held the manifest as it stood at phase 3 of the
  4.2.0 program -- 2,730 exports of the 2,754 released, 23 of them since
  rebound -- so this release would have been compared with it and its CHANGELOG
  held to 23 changes it does not make. It is now the released manifest, the
  `v4.2.0` tag's `docs/api/public_api.json`.
* **`SECURITY.md`** named `alphalab.broker.transport.HttpVenueTransport`, HMAC
  request signing and `VenueCredentials` as part of the library. All three left
  it in v3.11 [BRK-007] and are the reference adapter under
  `tests/reference_adapter`. The TLS paragraph now names the two transports the
  library has, `alphalab.marketdata.transport` and `alphalab.marketdata.websocket`,
  and says that TLS covers their `https://` and `wss://` connections, not the
  `http://` and `ws://` URLs they also accept.

## Changed

* **The release checks read the release's status, not only its number**
  [TST-024]. `docs/audit/scripts/release_preflight.py version` -- which the
  release preflight and release validation run, and the suite on every push --
  now also requires the CHANGELOG heading of the release to carry its date
  (`# [X.Y.Z] - YYYY-MM-DD`), refuses a release-facing line naming the release
  that calls it unreleased, a release candidate, unpublished or not yet
  published, refuses one naming another release as the published one, and
  refuses a history copy that is not the manifest it copies.
  `tests/regression/test_release_facing_versions.py` reads every version on a
  line that calls a version current, not only the first. The wording v4.2.0 was
  published with is held as regression cases and refused.

## Security

* **The trust boundary of task resolution is stated** [BDY-028].
  `alphalab.cloud_research` runs a job by importing the module its `task_path`
  names and calling the callable it names with the job's `kwargs`, and nothing
  restricts which: `task_path` and `kwargs` must never come from untrusted
  input, because they select code to execute. `SECURITY.md` says so under
  *Trust boundaries*, and so do the docstrings of `resolve_task`, `run_task`,
  `submit_research_job` and `submit_parameter_sweep`. Their signatures and
  behaviour are unchanged.

## Public API changes

None. Against 4.2.0's manifest (`docs/api/history/4.2.0.json`) nothing is added,
removed or rebound; `docs/api/public_api.json` differs only in naming this
release.

## Migrating from 4.2.0

Nothing to migrate: no schema moved, no persisted format changed, and a run's
`result_id` and `configuration_id` are what a 4.2.0 build computes for it. A
strategy fingerprint and a reproducibility manifest name the engine they were
made by, so those made by this build name 4.2.1, as every release's do. A
manifest a 4.2.0 build made still verifies (`verify_manifest`), and
`rerun_from_manifest` checks it against the engine it names: run on this build it
reports `INPUTS_DIFFER` (engine 4.2.0 -> 4.2.1) and runs nothing, as between any
two releases. Pin `alphalab-4.2.1-py3-none-any.whl` by its hash as
`docs/INTEGRATION.md` describes.

---

# [4.2.0] - 2026-11-01

**A researcher-defined strategy over several assets, datasets, sentiment, macro
releases and fitted models -- every timed input applied at its instant on every
driver, contracts that expire, are exercised, assigned and delivered by their
declared terms in any market a calendar describes, bonds that pay coupons and
redeem, orders worked in children by execution algorithms over historical bars,
resting limit orders that fill only once a declared queue model puts them at the
front of their price level, a strategy configuration read back as its declared
type, settlement-date cash, margin calls and forced liquidation on declared
margin terms, a paused replay that keeps all of it durably -- and a
source-derived audit of what
AlphaLab supports from research to production.**

Additive on the v4.1 contract: against v4.1.0's manifest it adds names, gives
existing functions keyword-only parameters with no effect unless given, adds
`AssetType.BOND`, `AssetType.INDEX` and `ExecutionRouting.ALGORITHMIC`, and
removes or re-signs nothing incompatibly. Three schemas step,
each reading every earlier payload: instrument 3 -> 4 (a last trading instant
and contract terms), replay 1 -> 2 -> 3 (the schedule's digest, an execution
plan's book and a queue model's book; then the instrument registry's digest)
and live 2 -> 3 (the registry's digest). No run, pipeline or portfolio schema
moves, and a run of v4.1.0's inputs has the identity it had. Because it adds
public API it is a minor release under `docs/api/PUBLIC_API.md`'s policy -- see
`docs/audit/FUTURE_READINESS_V4_1_1.md`. ADR-0051 records the decisions; ledger
IDs are in brackets.

## Added

Entries marked *phase 3* were delivered on the candidate branch after its
validation at `350f3f7` (`docs/audit/V4_2_0_READINESS.md`, section 10); those
marked *phase 4* after its phase 3 checkpoint at `bbc4085` (section 11).

Entries marked *phase 5* were added on the same development branch after the
phase 4 checkpoint at `cde89f6` (section 12), and those marked *phase 6* after
the phase 5 checkpoint at `c348e69` (section 13). **The maintainer assigned
phases 3 to 6 to v4.2.0** (section 14).

* **A resumed run's registry held to its terms, not its type** [FUT-041]
  (*phase 6*). `alphalab.instrument.snapshot.registry_digest` names a
  registry's terms; a paused replay's and a live run's payload record it
  (`ReplaySnapshot.instruments_digest`, `LiveRunSnapshot.instruments_digest`;
  replay and live schemas 2 -> 3, each read through its schema history), and
  their restores refuse a registry of the right type with other borrow,
  margin, control, settlement, tick or contract terms. `run_snapshot.restore`,
  the pipeline's `restore` and `restore_checkpoints` take a keyword
  `instruments_digest` to hold a bare run to a manifest's.
  `live_snapshot.restore(registry_changed=True)` continues a live run under
  reference data the host updated. `alphalab.runtime.registry_check`
  (`RegistryVerification`, `registry_verification`, `verify_registry`) reports
  a payload written before phase 6 `UNRECORDED`: restored by type, as before,
  and not called verified. No `result_id` moves.
* **Auction books and indications delivered during a run** [FUT-043]
  (*phase 6*). `alphalab.instrument.DeliveredAuction` -- a book or an
  indication, its knowledge instant, source and version -- is delivered by
  `RunSchedule.of(auctions=)`, `ExecutionPipeline.deliver_auction`,
  `RunEngine.deliver_auction` and `LiveSession.deliver_auction`, which records
  one as known when it arrived and refuses one from the future. It is kept on
  `MarketState.auctions` (written only when delivered) and read by the uncross
  and by `context.universe.auction` beside what was declared, by
  `alphalab.instrument.controls.published`'s rule. `context.universe.reopening`
  gives the held auction's result.
* **A manifest names the schedule that delivered what the run kept** [REP-009]
  (*phase 6*). `manifest_for_run` refuses a manifest naming no schedule, or
  one without them, for a run that kept delivered surfaces or auction
  publications.
* **The phase 6 engine integration audit** (*phase 6*,
  `docs/audit/ENGINE_INTEGRATION_AUDIT_PHASE6.md`): the live boundary and an
  adapter's requirements, every economic input against what names it, the
  research engine against tests; FUT-044 to FUT-046 proposed.
* **The default manifest's registry: the options** [FUT-042] (*phase 6*).
  ADR-0052, *proposed*: keep it opt-in (A), make it mandatory (B), or version
  the manifest identity (C, recommended), with what each does to every
  manifest and certification already made and a migration plan. Nothing
  changes until the maintainer decides; `instruments=True` works as before.
* **A rerun from a manifest compared like for like** [REP-008] (*phase 6*).
  `rerun_from_manifest` recorded the rerun's manifest without the registry or
  the schedule, so a manifest naming either never reproduced; it now names the
  registry as the original does and takes keyword `schedule` and `execution`.

* **An elective action's late delivery amended by the issuer's word** [ACC-018]
  (*phase 5*). A `DeliveryAmendment` of an `ElectiveExchange`'s leg delivered
  later (FUT-038) was refused at declaration, as if undeclared; it now delays,
  corrects or fails the leg as for a `DeliveredExchange` (FUT-037).
* **A strategy's view of what a venue publishes of an auction** [FUT-040]
  (*phase 5*). `TradingControls(indications=)` declares a venue's
  `alphalab.instrument.AuctionIndication`s -- an indicative price, a matched
  quantity and a signed imbalance, each only where published, or a withdrawal
  -- at their publication instants (written only when declared).
  `context.universe.auction(asset_id)` returns a `PublishedAuction` while a
  reopening auction is pending: the book and indication last published since
  the halt began and by the strategy's instant, their ages, a withdrawal as
  one, an extension's instant; `None` otherwise. Never a later publication,
  the run's uncross or depth the venue did not publish; an indication never
  moves the uncross. `ExecutionAssumptions.venue_conditions` states declared
  indications.
* **The engine integration audit** (*phase 5*,
  `docs/audit/ENGINE_INTEGRATION_AUDIT_PHASE5.md`). `assess_reproducibility`
  reports, as a finding, a run manifest naming its instrument registry by type
  alone -- a rerun under other terms whose record agreed reproduces it -- and
  certification carries it among its limitations; no outcome and no manifest
  identity moves (REP-007). `ExecutionAssumptions.venue_conditions` states each
  venue condition a run's registry declared -- bands, halts, auctions and the
  books they uncross from, margin, borrow, tick and settlement terms -- as the
  caller's declaration, not verified against a venue; not one of `settings()`,
  so no identity moves (EXE-014). `LiveSession.deliver_surface` records a
  surface as known when the session received it (LIV-002). FUT-041 to FUT-043
  proposed.
* **Volatility surfaces arriving as data during a run** [FUT-039] (*phase 5*).
  `RunSchedule.of(surfaces=)` delivers `alphalab.risk.ObservedSurface`s --
  an options surface, its knowledge instant, source and version -- kept on
  `RiskState.surfaces` as they arrived and persisted with it (written only
  when delivered). `ScenarioMargin(surface_feed=, surface_max_age=)` reads
  them: the one known by the check and as of the latest instant, a revision
  over what it revises, never a late older arrival or a stale one, resolved
  by the execution path into `OptionRisk.volatility`; where none is given the
  option is margined by its own terms. `context.risk_view.volatility_surface`
  shows a strategy the latest known. `ExecutionPipeline.deliver_surface`,
  `RunEngine.deliver_surface`; `alphalab.instrument.margin.read_surface`.
* **An elective action's terms corrected after their announcement** [FUT-038]
  (*phase 5*). `ElectiveExchange(corrections=)` declares the issuer's
  `TermsCorrection`s, each a version of its own (`ElectiveTerms`,
  `ElectiveExchange.versions`, `terms_at`, `final`) in effect from its
  announcement and recorded then as an `alphalab.strategy.TermsAnnounced`. Each
  election is read against the version in effect when it was made, within its
  window -- a reopened deadline counts none made while closed -- and kept or
  voided as the correction declares (`EarlierElections`); the holding is
  exchanged by the version in effect at the action's instant, its payment and
  its deliveries (`ElectiveExchange.deliveries`, FUT-037) with it.
* **Legs delivered after an exchange's effective instant** [FUT-037] (*phase 5*).
  `alphalab.backtesting.DeliveredExchange` declares each leg's delivery
  instant and an `alphalab.portfolio.DeliveryConvention`: the entitlement is
  booked at the effective instant and its units owed until delivered -- an
  `EXCHANGE` ledger entry of its own, pending in the settlement index
  (`PendingSettlement.delivery`) -- by default neither sold nor counted as
  margin collateral before they arrive. `DeliveryAmendment` delays, corrects
  (a partial delivery) or fails one, a shortfall writing off its units and
  their share of the basis from each strategy by its part
  (`PortfolioEngine.amend_delivery`, `ExecutionPipeline.amend_delivery`,
  `RunEngine.amend_delivery`, the `DeliveryAmended` event).

* **Options repriced from a dated volatility surface, over a horizon** [FUT-032]
  (*phase 4*). `ScenarioMargin(surfaces=, horizon=)`: options
  `VolatilitySurface`s by underlying, dated by their as-of instant, and the
  seconds each scenario is valued after the margined instant. An
  `OptionPricing(volatility=None, ...)` reads the surface as of the margined
  instant at its strike and expiry through `implied_vol_across_expiries`;
  where it refuses -- beyond the quotes, a calendar arbitrage -- the option is
  margined by its own terms. Surfaces and the horizon are written to the
  registry snapshot only when declared; a model without them keeps its form.
* **Elections split between holders, and proration** [FUT-030] (*phase 4*).
  An `ElectiveExchange` exchanges each holder's share by its own election, a
  part election (`metadata['units']`, recorded as
  `alphalab.strategy.UnitsElected`) electing that many units; the default takes
  what is not elected, or elected beyond the holding. `proration` declares the
  issuer's factor for an oversubscribed alternative, the default taking the
  rest; `record_at` records each holder's holding then
  (`alphalab.strategy.HoldersRecorded`) and bounds its election by it. Each
  alternative is applied to its electors' part through
  `apply_exchange(part=)`, the basis apportioned by units, fractions paid in
  lieu per part. Under FUT-024 holders electing differently all took the
  default; one holder, or holders agreeing, are unchanged.
* **A buy-in's premium, and borrow located per strategy** [FUT-035] (*phase 4*).
  `BorrowAvailability(buy_in_premium=, buy_in_fee=)`: the lender's premium on
  a buy-in's value, booked as a fee with each fill of the cover, and a fixed fee
  per buy-in order with its first, attributed to the strategies bought in.
  `BorrowAvailability(allocations=)`: the units located for each strategy, out
  of what is available and never more; each strategy draws beyond its own only
  on what is shared, first come, a strategy's resting shorts counted; a recall
  buys each in for its own excess. `alphalab.runtime.borrow_claims` and
  `BorrowClaim` attribute the book's borrow, and its fee, to each strategy.
* **A corporate action's payment amended by the issuer** [FUT-034] (*phase 4*).
  `alphalab.backtesting.PaymentAmendment` and `RunSchedule.of(payments=)`: a
  `PaymentChange` -- `DELAYED`, `FAILED`, `CORRECTED`, `REVERSED`,
  `REPLACED` -- to one currency's payment of a declared exchange, booked by
  `RunEngine.amend_payment` / `ExecutionPipeline.amend_payment` /
  `PortfolioEngine.amend_payment` as a ledger entry of its own and a
  `PaymentAmended` event. A failed payment is never settled cash; a delayed
  one funds nothing until paid; a correction is per unit exchanged; a
  replacement pays in another currency. `alphalab.portfolio.settlement.entitlements`
  reconciles each payment from the ledger as of any instant. Two words on one
  payment at one instant, or one after a failure, are refused.
* **A reopening auction computed from the venue's book** [FUT-033] (*phase 4*).
  `TradingHalt(uncross=AuctionUncross(...))` prices a halt's reopening from the
  `AuctionInterest` the venue published during it and the run's orders that
  waited: the price matching the most volume, then the smallest imbalance,
  then a declared tie-break (`AuctionTieBreak`); only the run's orders fill, by
  price and then a declared priority against the published interest at the
  marginal price (`AuctionPriority`). Nothing crosses without a book, without
  a match, or outside the band, unless an extension is declared, during which
  nothing trades. Each instrument's reopening is recorded as an
  `alphalab.execution.AuctionReopening`, so a market-history bound no longer
  mistakes a later event for the first (FUT-027's caveat).
* **What an amend holds, exactly** [FUT-036] (*phase 4*). An order reduced in
  place holds, of the account's budget and of a ceilinged strategy's capital,
  the share of its reservations the smaller order still adds -- an order
  partly covering a short only its tail -- so the headroom it frees admits
  another order in the same batch. Under FUT-029 the account's share was scaled
  by quantity and the ceiling's held whole until the order ended.
* **An atomic amend** [FUT-031] (*phase 4*). An amend that replaces an order --
  more quantity, another limit or stop -- is prepared against the book without
  the order and committed only if its replacement is placed: one that
  allocation, risk or the venue's rules refuse leaves the original working, its
  reservations held, and is an `AmendRefused` naming why, the decisions that
  refused it kept on the record. The replacement is the quantity asked, never
  sized by the run's sizing model. Under FUT-029 a refused replacement left the
  original withdrawn.

* **A strategy amends its own working order** [FUT-029] (*phase 3*).
  `IntentKind.AMEND`: a reduction at the same prices is made in place and keeps
  the order's id and queue priority; any other amend withdraws the order and
  places its replacement through allocation, risk and the OMS (atomically since
  FUT-031, phase 4). What cannot be amended -- no single order of the strategy's own, a netted or venue-held
  order, other terms -- is recorded as `alphalab.strategy.AmendRefused`.
* **A halt reopening by auction** [FUT-027] (*phase 3*). `TradingHalt(auction=True)`:
  at the first event after the halt, every order that rested through it --
  market orders, and limits the price reaches -- crosses at that event's
  opening print, as a maker, by time and ahead of any queue model, within the
  band in force; a market order's remainder is withdrawn, and what the price
  does not reach trades on continuously.
* **Bands around a declared reference price** [FUT-028] (*phase 3*).
  `alphalab.instrument.BandReference` declares a venue's dated reference, and
  `ReferenceBand` a rule -- rates or absolute offsets either side, refuse or
  cap, an optional staleness bound -- in `TradingControls.references` and
  `reference_bands`. The band is the rule around the reference in effect,
  rounded inward to the tick grid, read at placement, at every order's turn and
  in a strategy's view; with no current reference every order rests.
* **Holder elections and announcement instants** [FUT-024] (*phase 3*).
  `alphalab.backtesting.ElectiveExchange` offers a holding's strategies
  alternatives -- each a `HoldingExchange` -- with a default, an announcement, a
  deadline and an effective instant; a strategy elects with
  `IntentKind.ELECT`, recorded as `alphalab.strategy.ElectionMade`, and the
  holding is exchanged by its holders' common election between announcement
  and deadline, or by the default. `TermsAdjustment.announced_at` keeps an
  adjustment out of a strategy's view of its contract until it is announced.
* **Options repriced in margin scenarios** [FUT-026] (*phase 3*).
  `ScenarioMargin.repriced` declares, per option, an
  `alphalab.instrument.OptionPricing` -- volatility, rate, carry, and an American
  contract's lattice steps -- and `MarginScenario.volatility_shifts` each
  scenario's shifts. Each repriced option is valued from its underlying's move
  and its shifted volatility (Black-Scholes, the lattice, or intrinsic value at
  expiry) from the facts the execution path supplies
  (`alphalab.instrument.OptionRisk`), and its loss is the model value's change:
  the call, a liquidation's sizing and an order's pre-trade check all read it.
  An option whose underlying is unpriced is margined by its own terms; a package,
  quanto or Bermudan contract is refused at declaration.
* **A corporate action's cash paid on its payment date** [FUT-025] (*phase 3*).
  `alphalab.backtesting.PaidExchange` declares a `HoldingExchange`'s payment
  instant beside its effective one: the cash part and any cash in lieu are
  booked as an entitlement, pending until paid -- out of buying power and
  settled cash, as a sale's proceeds are -- and a restore rebuilds it.
  `ExecutionPipeline.apply_exchange` and `RunEngine.apply_exchange` take
  `payment_at`, keyword-only and `None` by default.
* **Interest and borrow fees accrued day by day** [FUT-023] (*phase 3*).
  `alphalab.backtesting.DailyInterest` and `DailyBorrowFee` wrap a period with a
  `DailyAccrual` -- an IANA zone and a cutoff -- and optional `RateChange`s:
  each calendar day accrues at its cutoff on the balance (trade-date or
  settled) or the short (at the day's mark and fee) it leaves, recorded
  exactly as an `ACCRUAL` ledger transaction moving no cash, and the period
  posts once, rounded once. `ScheduledInterest` and `ScheduledBorrowFee` are
  unchanged, so a schedule declaring neither daily form keeps its digest.
* **A lender's recall, bought in** [FUT-022] (*phase 3*). `BorrowAvailability`
  declares a recall's `buy_in_at` deadline; after it, a short beyond what the
  entry makes available is bought in after each market step -- each short
  strategy's own cover, a delta through allocation, risk and the OMS, a market
  order resting to the asset's next event, filling as the market allows and
  placed again for what it leaves -- and recorded as `alphalab.risk.BuyIn`. A
  working market buy defers it; a resting limit does not. A run declaring no
  recall records exactly what it did.
* **Every timed input on the historical drivers** [FUT-004, OFE-027].
  `alphalab.backtesting.schedule`: a `RunSchedule` of observations, FX rates,
  fundings, cash flows, per-unit distributions (`ScheduledDistribution`),
  perpetual funding rates (`ScheduledFundingRate`), splits, timers and contract
  settlements, applied by one `ScheduleCursor` in `BacktestEngine.run(...,
  schedule=)`, `ReplayBacktest.run(..., observations=, schedule=)`,
  `alphalab.api.backtest`/`replay` and any loop written by hand -- each input
  before or after the records of its instant, the rate table converting every
  step. A book settling two currencies, an `on_timer` strategy, a dividend sized
  by the position, a perpetual's funding and a split no longer need a hand loop.
  `RunEngine.fund`.
* **A paused replay with information outstanding, kept durably** [FUT-003].
  Replay schema 2 records the schedule's digest; `replay_snapshot.restore(...,
  schedule)` takes it back and refuses another or none.
* **Contracts expire and settle** [FUT-012]. `InstrumentRecord.last_trade_at`;
  after it the instrument's records are skipped and its requests refused;
  `ContractSettlement` (`RunEngine.settle_contract`,
  `ExecutionPipeline.settle_contract`) closes every position at the final price
  -- a future's last variation, an option's intrinsic value, zero for one
  expiring worthless (`PortfolioEngine.apply_fill(..., final_settlement=True)`)
  -- cancels working orders and attributes the settlement
  (`AllocationEngine.settle_asset`); a run that ends holding an expired contract
  is refused.
* **Bonds** [FUT-010]. `AssetType.BOND`, booked by declared economics;
  `alphalab.api.bond_schedule` turns a `macro.bond.Bond` into per-unit coupons
  and a redemption settlement.
* **Several datasets in one run** [OFE-028]. `alphalab.api.CombinedDataset`,
  `CombinedProvenance`, `CombinedSourceBytes`, `combine_datasets`,
  `combined_market_dataset`.
* **The schedule in a run's manifest** [FUT-005].
  `manifest_for_run(..., schedule=)` checks it against the run's deliveries and
  records `ReproducibilityManifest.schedule_digest`, rendered into the identity
  only when given, so every earlier manifest keeps its id. A run over a combined
  dataset records `ReproducibilityManifest.dataset_parts`, checked against the
  combined identity and listed part by part by `external_requirements`.
* **Execution algorithms on the historical drivers** [FUT-009].
  `alphalab.backtesting.algorithmic`: an `ExecutionPlan` of
  `AlgorithmAssignment`s (an algorithm, a window, a quantity increment), by
  asset or for every asset, with an optional `VenueCheck`, given to
  `BacktestEngine.run(..., execution=)`, `ReplayBacktest.run(..., execution=)`
  or `alphalab.api.backtest`/`replay`. The run routes
  `ExecutionRouting.ALGORITHMIC`: each parent is accepted and held, worked in
  children at its asset's events -- TWAP, VWAP, slicing, iceberg, participation
  -- each child filled by the run's own fill policy and cost model through
  `ExecutionPipeline.work_child` and settled on the parent; terms an algorithm
  cannot work are refused before an order exists. The result is then an
  `AlgorithmicResult` -- the same projection of the run, and the
  `AlgorithmBook` beside it: every parent, child and fill (`ReplayResult.algorithms`
  for a replay). `BacktestResult` itself still stores only the run.
  A paused replay keeps it (`replay_snapshot.restore(..., execution=)`), and
  `manifest_for_run(..., execution=)` records the plan's id.
* **A derivative's lifecycle, declared and carried out** [FUT-013].
  `InstrumentRecord.terms` declares `alphalab.instrument.OptionTerms` (call or
  put, strike, `AMERICAN` or `EUROPEAN` with its window, `CASH` or `PHYSICAL`,
  a `Deliverable` in any quantity per contract, an `AutomaticExercise`
  threshold or none) or `FutureTerms` (cash, or delivery of a `Deliverable`).
  `alphalab.portfolio.Exercise`, `Assignment` and `OptionExpiry` -- on the run's
  schedule as `ScheduledExercise`, `ScheduledAssignment`, `ScheduledExpiry`, or
  through `RunEngine.exercise` / `assign` / `expire_option` -- move cash, contracts
  and the deliverable through the portfolio's fill authority and each
  strategy's share; a physical future delivers at its final price. What cannot
  be delivered or paid for is refused before anything moves. `AssetType.INDEX`,
  a reference value never traded. `alphalab.runtime.session_close` and
  `settles_at` read a lifecycle's instants from a declared market calendar and
  settlement rule.
* **A queue model for resting limit orders** [FUT-011].
  `alphalab.execution.queue`: a `QueueModel` keeps each resting limit order's
  `QueuePosition` -- the quantity ahead of it at its limit -- from what each
  event showed (`QueueObservation`: the quote, the print and its reported
  aggressor, the bar's range), and answers each turn with a `QueueTurn`: the
  new position and what of the order may fill. `PriceTimeQueue` models
  price-time priority over displayed liquidity: an order joins behind what was
  shown at its price, or at the front inside the spread; prints at the limit by
  the other side consume the queue first; a shrinking displayed level bounds
  it; the market trading through the limit clears it; a touch fills only an
  order at the front; an unsigned print counts only with
  `count_unsigned_trades`. Given to `BacktestEngine.run(..., queue=)`,
  `ReplayBacktest.run(..., queue=)` or `alphalab.api.backtest`/`replay`, it
  bounds which passive fills happen -- the fill policy, simulator, costs, OMS,
  portfolio and attribution are the run's own -- and the result is a
  `QueuedResult` whose `execution_assumptions.queue_model` names it
  (`ExecutionAssumptions.passive_fills` states how passive fills were decided,
  with or without one). The `QueueBook` is driver state threaded through
  `RunEngine.advance(..., queue=)` and `ExecutionPipeline.process_record` /
  `process_market_event(..., queue=)`, so no run's record or `result_id`
  moves; a paused replay keeps it (`alphalab.backtesting.queueing`,
  `QUEUE_BOOK_SCHEMA = 1`; `replay_snapshot.restore(..., queue=)`), and
  `manifest_for_run` records the model as `ReproducibilityManifest.queue_model`.
  Refused beside an execution plan and on a run that routes to a venue.
* **Settlement-date accounting** [FUT-015]. `InstrumentRecord.settlement` declares
  an instrument's settlement rule (a `SettlementRule`: trade date, T+n trading or
  calendar days); each of its fills -- simulated, from a venue, a lifecycle
  delivery or a final settlement -- is booked with its settlement instant by its
  venue's declared calendar, holidays and time zone included, as metadata on its
  own ledger transaction (`alphalab.portfolio.settlement`: `SETTLES_AT`,
  `SETTLEMENT_CASH`). `PortfolioState.unsettled` (a derived index of
  `PendingSettlement`s, rebuilt from the ledger on restore) and
  `PortfolioEngine.cash_position` (a `CashPosition`: trade-date, unsettled credits
  and debits, settled, available) report it; buying power excludes proceeds not
  yet received, in the base currency, so an order needing them is refused until
  they settle. An order in an instrument whose venue declares no calendar for its
  rule is refused before it is placed. An instrument declaring no rule settles at
  its trade and writes nothing new; no schema moves.
* **Margin calls and forced liquidation** [FUT-017]. `InstrumentRecord.margin`
  declares an instrument's `alphalab.instrument.MarginTerms` -- a `MarginBasis`
  (a rate of the position's value, or an amount per contract), an initial and a
  maintenance requirement, a collateral haircut on a long, fully paid holding and
  a liquidation priority -- kept by the registry snapshot, the registry indexing
  the instruments that declare one (`InstrumentRegistry.margined`).
  `alphalab.runtime.margin_position` reports the account's margin in the base
  currency (a `MarginPosition` of `MarginHolding`s). After every market step an
  account below maintenance is called -- an `alphalab.risk.MarginCall` on the risk
  log -- and liquidated: the least that restores the initial requirement, in whole
  lots or units, by priority, then the largest requirement, each holding
  strategy's own target through allocation, risk and the OMS, resting to its
  asset's next event and filling there by the run's fill policy. A step still in
  breach calls again from the book as it is; a working liquidation is never
  placed twice. While in breach only an order reducing a position trades; at any
  time an order growing a margined position is refused unless equity stays at or
  above the initial requirement, working orders counted. A margined future spends
  its initial margin of buying power, not its notional. A physical delivery the
  cash cannot pay is financed -- a debit, the consideration converted on margin in
  another currency -- only when every deliverable declares margin terms: an
  assignment, a future's delivery or an expiry's automatic exercise is booked and
  called; an instructed exercise only within the initial requirement. A run
  declaring no margin records exactly what it did; no schema moves.
* **Financing, margin purchases and short borrow** [FUT-018].
  `MarginTerms.purchase_on_margin` lets a fully paid instrument be bought on
  margin: the purchase spends its initial requirement of buying power and the
  cash it lacks is a financed debit. `alphalab.backtesting.ScheduledInterest`
  charges a period's declared debit tiers (`alphalab.portfolio.FinancingTier`)
  and optional credit rate on a currency's balance -- trade-date or settled
  (`BalanceBasis`) -- for the period's dates by a `DayCount`, as an `INTEREST`
  cash flow. `InstrumentRecord.borrow` declares
  `alphalab.instrument.BorrowTerms`, a dated series of `BorrowAvailability`
  (units available, or no stated limit, and an annual fee): a short beyond what
  is available in effect, working sales counted, is refused before it is placed,
  and `alphalab.backtesting.ScheduledBorrowFee` charges each short the fee in
  effect on its value at the last mark. A strategy reads the borrow in effect
  now through `context.universe.borrow(asset_id)` -- units available and the
  fee, `(0, 0)` before the lender's first entry -- and never a later entry:
  `context.universe.instrument` shows a record's borrow terms only as far as
  they are in effect. A run declaring none of it records exactly what it did;
  no schema moves.
* **A declared portfolio margin model** [FUT-019]. `alphalab.instrument.MarginModel`
  reads every margined position at once; `PerPositionMargin` is FUT-017's sum,
  and `ScenarioMargin` revalues the positions it covers under each declared
  `MarginScenario` and requires the worst loss, floored, a position it does not
  cover margined by its own terms. `alphalab.instrument.declare_margin_model`
  puts one on the registry (`InstrumentRegistry.margin_model`, kept by its
  snapshot), refusing one that covers what the registry does not margin. With a
  model declared, the margin check, the liquidation's sizing (a convex search
  that leaves a hedge leg alone when selling it would raise the requirement),
  the pre-trade check and the risk gate's `MarginLimit` all read its figure. A
  run declaring none is FUT-017's exactly.
* **Venue price bands and trading halts** [FUT-020]. `alphalab.instrument.TradingControls`,
  declared on the registry by `declare_trading_controls` and kept by its
  snapshot, holds dated `PriceBand`s (a limit down and up, and a `BandAction`
  for an order beyond them, `REFUSE` or `CAP`) and `TradingHalt`s of an
  instrument or a venue. At every order's turn nothing trades in a halt or at a
  price outside the band: the order rests -- a market order to its first turn
  after -- an immediate-or-cancel order is cancelled, a stop is not set off in a
  halt, and an algorithm's child is withdrawn while its schedule goes on; a limit
  beyond a band is refused or capped at placement. `context.universe.halted` and
  `price_band` tell a strategy what is in force now. A run declaring no controls
  records exactly what it did.
* **Mergers, spin-offs and rights issues** [FUT-021]. `alphalab.portfolio.HoldingExchange`
  declares a holding's transformation by its issuer's terms -- `ExchangeLeg`s
  (an instrument, units per unit held, the share of the basis it carries, an
  in-lieu price for a fraction), a cash part, a retained basis share -- the
  shares summing to one. `ExecutionPipeline.apply_exchange` and
  `RunEngine.apply_exchange` (scheduled as `alphalab.backtesting.ScheduledExchange`)
  apply it at its instant: the units the book can hold, a fraction in lieu or
  refused, the basis apportioned and converted at the rate in force, the cash
  part realizing its share -- a short receiving short legs and paying the cash --
  each strategy's share carried, working orders cancelled as at a split, and a
  contract on the instrument refused unless adjusted. `PortfolioEngine.apply_exchange`
  books it as an `EXCHANGE` ledger transaction and one `PositionExchanged` event.
* **A venue's price grid on the execution path** [EXE-013].
  `InstrumentRecord.tick` declares the instrument's `TickSchedule`, tiered or
  flat, kept by the registry snapshot (`alphalab.conventions.tick.tick_to_primitives`,
  `tick_from_primitives`). A limit or stop between two ticks of its own band is
  refused at placement, naming the step, as is a negative one; a market order is
  never refused for the grid; a band capping a limit lands it on the grid inside
  the band. A run declaring no grid accepts any price, as before.
* **A strategy withdraws its own working orders** [EXE-012].
  `IntentKind.CANCEL`: a hook returns `Intent(kind=IntentKind.CANCEL,
  instrument=<asset>, target=0)` and every order working in the asset that the
  strategy alone contributed to is withdrawn at that event, after its fills and
  before the batch's orders are placed -- a cancel and a new limit in one return
  replace a quote. Its reservation is freed, a queue model holds nothing for it,
  and the strategy hears it through `on_order`. An order netted with another
  strategy's, a parent an execution plan works, or an order at a venue is left
  working and recorded as an `alphalab.strategy.CancelRefused`. A run asking for
  no cancel records what it did.
* **Richer contract terms** [FUT-016]. `OptionTerms` declares a `basket` of
  further `Deliverable`s and a `cash_per_contract`; a `consideration_currency`,
  converted at the exercise instant by the run's rates or by a quanto contract's
  fixed `consideration_rate`; `fractions` (`alphalab.instrument.CashInLieu`) for a
  fraction of a unit the book cannot hold; `ExerciseStyle.BERMUDAN` with
  `exercise_windows`; and `adjustments` (`alphalab.instrument.TermsAdjustment`),
  each effective from its instant -- `OptionTerms.split_adjusted` writes the one a
  split implies. A physical package is planned before anything moves and booked
  through the portfolio's fill authority, its cost apportioned by the components'
  observed values; a cash-settled package, and a package's moneyness at expiry,
  are valued at observed prices (`OptionExpiry.underlying_value` is optional). A
  split of an instrument a held or working contract delivers is refused unless the
  contract declares the adjustment the split implies.
* **A strategy exercises its own options from its hooks** [FUT-014].
  `IntentKind.EXERCISE`: any hook returns `Intent(kind=IntentKind.EXERCISE,
  instrument=<option>, target=<whole contracts>)`. It is not an order --
  allocation, risk and the OMS never see it, and `AllocationEngine.allocate`
  refuses one handed to it directly -- but an instruction the execution pipeline
  carries out at the end of the step that asked, at that event's instant, through
  the checks a scheduled `Exercise` passes, against the asking strategy's own
  long contracts, attributed to it alone. A cash-settled contract settles against
  the last price the run observed for its underlying. A malformed instruction
  fails the strategy as any malformed intent does; one the run cannot carry out is
  recorded as `alphalab.strategy.ExerciseRefused` in the strategy runtime's log,
  moves nothing, and leaves the strategy running. Backtest, replay and a pause
  agree; a run that asks for no exercise records what it did.
* **A strategy configuration read back as its declared type** [FUT-002].
  `alphalab.strategy.configuration`: a strategy class that sets
  `configuration_type` -- a dataclass, say, with `Decimal`, tuple, enum, `UUID`
  and typed-mapping fields -- is configured only with a value of that type
  (`RuntimeSupervisor.configure` raises `StrategyConfigurationError`, naming the
  field), and a restore reads the recorded value back as that type, equal and of
  the same types at every depth: dataclasses through their own constructors, so
  defaults fill a field an older payload lacks and `__post_init__` constraints
  hold. A type whose values cannot be read back -- a set, a `datetime`, a union
  of two non-`None` types, a mapping keyed by `Decimal` -- is refused at
  configure; a recorded value not of the declared type is refused at restore
  (`StateDecodeError`). The payload is what the encoder always wrote, so no
  schema, `result_id`, `configuration_id` or manifest moves; a strategy that
  declares nothing reads back as JSON reads it (LIM-004), as before.
* **The macro engine's series as observations** [FUT-008].
  `alphalab.api.observations_from_indicator`.
* **`LiveSession.deliver_observation`** [OFE-027].
* **Example 78** (*phase 4*) -- a tender split between holders: two strategies
  holding one position electing apart, the cash prorated, a record instant, and
  the issuer's delayed then corrected payment reconciled from the ledger
  [FUT-030, FUT-034] -- held by `tests/integration/test_split_tender_example.py`
  and run from every built artifact. `tests/integration/test_phase4_interactions.py`
  holds phase 4's capabilities against each other, replayed from every pause.
* **Example 79** (*phase 5*) -- a bid into a reopening auction: the venue's
  published book and indications, one withdrawn, shown to a strategy as
  published by its instant, a bid above the indicated price, the uncross the
  run computes from the book rather than the indication, and the venue
  conditions the result states [FUT-040, EXE-014] -- held by
  `tests/integration/test_reopening_bid_example.py` and run from every built
  artifact. `tests/integration/test_phase5_interactions.py` holds phase 5's
  capabilities against each other, replayed from every pause.
* **Example 77** (*phase 3*) -- a short squeezed by its lender: a recall bought
  in through a halt and its reopening auction, a bid amended in place, a day's
  borrow fee [FUT-022, FUT-023, FUT-027, FUT-029] -- held by
  `tests/integration/test_squeezed_short_example.py` and run from every built
  artifact. `tests/integration/test_phase3_interactions.py` holds phase 3's
  capabilities against each other, replayed from every pause.
* **Examples 72 to 76** -- a multi-asset strategy over prices, sentiment and
  macro releases, a model fitted before a boundary and traded after it
  [FUT-006, FUT-007], one decision executed whole and by four algorithms,
  measured as implementation shortfall [FUT-009], an option's whole life on
  a declared market's calendar [FUT-013], and a financed long-short book --
  scenario-margined, bought on margin and charged its debit's interest, sold
  short on declared borrow, halted, banded and merged [FUT-018 to FUT-021,
  EXE-012] -- each held by an integration
  test and run from every built artifact by `tests/installed_smoke.py`.
  `tests/integration/test_v42_milestone_interactions.py` holds the four
  v4.2.0 milestones together: an exchange into a stricter margined instrument,
  a liquidation held by a band, a contract adjusted for a merger, and one book
  using all of them replayed from every pause.
  `benchmarks/benchmark_algorithmic_execution.py`. **`docs/COMPOSING_STRATEGIES.md`**
  and three audits: `docs/audit/STRATEGY_CAPABILITY_MATRIX.md`,
  `docs/audit/STRATEGY_RESEARCH_TO_PRODUCTION_GAPS.md`,
  `docs/audit/FUTURE_READINESS_V4_1_1.md`.

## Fixed

* **`context.market.bar(asset_id)` returned `None` for every asset** [KD-005].
  Since v2.10 `MarketView.bar` looked the bare asset id up in an index the
  market engine keys `"<asset_id>_<interval>"`. It now returns the asset's latest
  bar, the longer interval on a tie.
* **The reinforcement-learning docstrings reported a fixed defect as live**
  [DOC-012].
* **A delivery could leave a whole-units book holding a fraction of a share**
  [FUT-016]. A contract delivering, say, 33.3333 shares a contract was booked
  as delivered in a run that trades whole units; it is now refused unless the
  contract declares cash in lieu for the fraction.
* **A split of a deliverable left the contracts on it unadjusted** [FUT-016]:
  after a two-for-one split an option delivered the units of before at the strike
  of before -- half its value. The split is now refused unless the contract
  declares its adjustment.
* **A Bermudan contract cannot be priced as American or European** [FUT-016]:
  `OptionContract` refuses `ExerciseStyle.BERMUDAN`.
* **A strategy's resting order could defer a margin call indefinitely** [ACC-016]
  (*phase 3*): a call waited on any working order reducing the position, and a
  liquidation sized as a target counted a far bid as held; a buy-in sized as a
  delta was read through the sizing model. Only a working market order defers
  either now, and every forced trade is a target net of the strategy's working
  orders, trading exactly the reduction required.
* **A run's manifest did not identify the instrument registry it held** [REP-006]
  (*phase 4*). The registry -- records, venue controls, borrow, the margin
  model and its surfaces -- is a live object the record names by type only
  (ADR-0023), so runs given different terms shared a manifest wherever their
  records agreed. `manifest_for_run(instruments=True)` records the SHA-256 of
  the registry the run held, read off the run, and renders it into the
  manifest's identity; asked for nothing, a manifest keeps the identity it had.
* **A purchase its currency could not pay stopped a multi-currency run** [ACC-017]
  (*phase 3*): buying power sums every currency, so the fill raised
  `InsufficientFundsError`. The purchase is now refused when placed, naming the
  currency, and the run goes on; nothing is converted to pay it.
* **A restored run could lose fills not yet settled** [ACC-015] (*phase 3*): a
  run bounding its results trimmed the ledger regardless of settlement, and a
  restore rebuilds the unsettled fills from it. The bound now widens, while a
  fill is unsettled, to keep it; nothing else trims differently.
* **A day count's year was chosen by elimination** [NUM-016]: `year_fraction`
  and `day_fraction` divided every basis but the two 360-day ones by 365, so a
  basis added later would have been misread silently.
  `alphalab.conventions.days_in_year` states each basis's year and refuses one
  not stated; every figure for the three bases is unchanged.
* **A calendar date could not be serialized** [FUT-018]: the deterministic
  encoder refused `datetime.date`, so no payload or schedule digest could hold
  one. It is now written as ISO 8601; a `datetime`, whose clock and zone the
  text would drop, is still refused.
* **Buying back a short for more than the cash stopped the run** [FUT-017]: the
  fill raised `InsufficientFundsError`, with or without margin, even for an
  account worth more than the cost. A buy covering a short is now booked as the
  debit it is; a buy past the short still spends only cash the account holds.
* **A delivery the cash could not pay stopped the run** [FUT-017]: it still does
  for a deliverable declaring no margin terms, and is financed for one that
  declares them -- the refusal now names that remedy.
* **The persisted-enum pins missed every decoder not named `from_primitives`**
  [FUT-017, PER-004]: a module counted only when its text held `def
  from_primitives`, so the enums `terms_from_primitives`,
  `economics_from_primitives` and `book_from_primitives` read -- `ExerciseStyle`,
  `OptionType`, `SettlementStyle`, `SettlementModel`, `AlgorithmStatus`,
  `IncompletePolicy`, `MissingVolumePolicy` -- were part of the format and unpinned.
  The scanner now follows every decoder by the architecture's names, the helpers
  it reaches and the tables it reads, and pins them, with `MarginBasis`.
* **A capability invariant reached one of its statuses by the luck of its seed**
  [TST-023]. Every draw now also checks a declaration built to offer what the
  flow needs, which must be compatible.

## Public API changes

| Name | Change |
| --- | --- |
| `alphalab.api.backtest` | keyword-only `observations`, `schedule`, `execution` and `queue`, empty or `None` by default: no effect unless given |
| `alphalab.api.replay` | keyword-only `observations`, `schedule`, `execution` and `queue` |
| `alphalab.backtesting.PausedReplay` | fields `schedule`, empty by default, and `algorithms` and `queue`, `None` by default |
| `alphalab.backtesting.ReplayResult` | properties `algorithms` and `queue` |
| `alphalab.backtesting.ReplayBacktest.run` | keyword-only `observations`, `schedule`, `execution` and `queue` |
| `alphalab.backtesting.BacktestEngine.run` | keyword-only `schedule`, `execution` and `queue` |
| `alphalab.backtesting.replay_snapshot.restore` | `schedule`, empty by default, and `execution` and `queue`, `None` by default; `ReplaySnapshot.schedule_digest`, `algorithms` and `queue` |
| `alphalab.runtime.RunEngine.advance`, `ExecutionPipeline.process_record`, `process_market_event` | keyword-only `queue`, `None` by default; `ExecutionPipelineResult.queue`, appended last, `None` by default |
| `alphalab.strategy.IntentKind` | members `EXERCISE` (FUT-014) and `CANCEL` (EXE-012); `alphalab.strategy.ExerciseRefused` and `CancelRefused` added |
| `alphalab.instrument.OptionTerms` | fields `basket`, `cash_per_contract`, `consideration_currency`, `fractions`, `exercise_windows`, `adjustments` and `consideration_rate`, empty or `None` by default; `deliverables`, `is_single`, `effective`, `split_adjusted`, `may_exercise`, `package_value`, `basket_intrinsic`; `intrinsic` refuses a package (FUT-016); `alphalab.instrument.CashInLieu` and `TermsAdjustment` added |
| `alphalab.options.ExerciseStyle` | member `BERMUDAN`; `OptionContract` refuses it |
| `alphalab.instrument.InstrumentRecord`, `alphalab.instrument.snapshot.InstrumentRegistryRecord` | field `settlement`, `None` by default (FUT-015) |
| `alphalab.portfolio.PortfolioEngine.apply_fill` | keyword-only `settles_at`, `None` by default; `PortfolioEngine.cash_position` and `PortfolioState.unsettled` added; `alphalab.portfolio.settlement` (`CashPosition`, `PendingSettlement`, `SETTLES_AT`, `SETTLEMENT_CASH`, `pending_from`, `settle_pending`) added |
| `alphalab.instrument.InstrumentRecord`, `alphalab.instrument.snapshot.InstrumentRegistryRecord` | field `margin`, `None` by default (FUT-017); `alphalab.instrument.MarginBasis`, `MarginTerms` and `alphalab.instrument.margin` (`margin_from_primitives`, `margin_to_primitives`) added |
| `alphalab.instrument.InstrumentRegistry`, `alphalab.instrument.registry.InstrumentRegistry` | field `margined`, a derived index, `None` by default and built from the records (FUT-017) |
| `alphalab.risk.MarginCall`, `alphalab.risk.events.MarginCall` | added (FUT-017) |
| `alphalab.instrument.InstrumentRecord`, `alphalab.instrument.snapshot.InstrumentRegistryRecord` | field `borrow`, `None` by default (FUT-018); `alphalab.instrument.BorrowTerms`, `BorrowAvailability` and `alphalab.instrument.borrow` added |
| `alphalab.strategy.IntentKind`; `alphalab.strategy.AmendRefused` | member `AMEND`; added (FUT-029, phase 3) |
| `alphalab.instrument.TradingHalt` | field `auction`, `False` by default, written only when declared; `TradingControls.reopened_by_auction` (FUT-027, phase 3) |
| `alphalab.instrument.DeliveredAuction`; `alphalab.instrument.controls.published`, `delivered_to_primitives`, `delivered_from_primitives`; `alphalab.market.state.MarketState`; `deliver_auction` (`ExecutionPipeline`, `RunEngine`, `LiveSession`); `RunSchedule.of`; `ScheduleKind`; `alphalab.strategy.context.UniverseProtocol`, `NoUniverse`; `alphalab.runtime.context_views.UniverseView` | added; added; field `auctions`, empty by default, appended last, written only when delivered; added; keyword `auctions`; member `AUCTION`; method `reopening`; method `reopening` (FUT-043, phase 6) |
| `alphalab.instrument.snapshot.registry_digest`; `alphalab.runtime.registry_check` (`RegistryVerification`, `registry_verification`, `verify_registry`); `alphalab.backtesting.replay_snapshot.ReplaySnapshot`, `alphalab.runtime.live_snapshot.LiveRunSnapshot`; `alphalab.runtime.snapshot.restore`, `alphalab.runtime.run_snapshot.restore`, `alphalab.runtime.checkpoint.restore_checkpoints`; `alphalab.runtime.live_snapshot.restore`; `alphalab.lifecycle.rerun_from_manifest` | added; added; field `instruments_digest`, `None` by default, appended before `schema_version`, schemas 2 -> 3; keyword-only `instruments_digest`, `None` by default; keyword-only `registry_changed`, `False` by default; keyword `schedule` and `execution`, `None` by default (FUT-041, REP-008, phase 6) |
| `alphalab.instrument.TradingControls`; `alphalab.instrument.AuctionIndication`, `PublishedAuction`; `TradingControls.indication`; `alphalab.strategy.context.UniverseProtocol`, `NoUniverse`; `alphalab.runtime.context_views.UniverseView` | field `indications`, empty by default, appended last, written only when declared; added; added; method `auction`; method `auction` (FUT-040, phase 5) |
| `alphalab.runtime.ExecutionAssumptions`; `alphalab.runtime.live.LiveSession`; `alphalab.lifecycle.assess_reproducibility` | field `venue_conditions`, empty by default, appended last; method `deliver_surface`; one more finding for a run manifest naming its registry by type alone (phase 5 engine integration audit) |
| `alphalab.risk.RiskState`; `alphalab.risk.ObservedSurface`, `alphalab.risk.surfaces`; `alphalab.instrument.OptionRisk`; `ScenarioMargin`; `RunSchedule.of`; `ScheduleKind`; `alphalab.strategy.context.RiskViewProtocol`, `NoRiskView`; `alphalab.runtime.context_views.RiskView`; `deliver_surface` (`ExecutionPipeline`, `RunEngine`); `alphalab.instrument.margin.read_surface` | field `surfaces`, empty by default, appended last; added; field `volatility`, appended last, `None` by default; fields `surface_feed`, `surface_max_age`, `None` by default, written only when declared; keyword `surfaces`; member `SURFACE`; method `volatility_surface`; method `volatility_surface`; added; added (FUT-039, phase 5) |
| `alphalab.backtesting.ElectiveExchange`; `TermsCorrection`, `ElectiveTerms`, `EarlierElections`; `alphalab.strategy.TermsAnnounced`; `ExecutionPipeline.record_terms`, `RunEngine.record_terms` | fields `corrections`, `deliveries`, empty by default, and `convention`, appended last; `versions`, `terms_at`, `final`; added; added; added (FUT-038, phase 5) |
| `alphalab.backtesting.DeliveredExchange`, `DeliveryAmendment`; `alphalab.portfolio.DeliveryConvention`; `alphalab.portfolio.settlement.PendingSettlement`; `alphalab.portfolio.events.DeliveryAmended`; `apply_exchange` (`ExecutionPipeline`, `RunEngine`, `PortfolioEngine`); `amend_delivery` (each layer) | added; field `delivery`, appended last, `None` by default; added; keyword-only `delivers_at` and `delivery` (`delivers`, `convention`, `effective_at` on the portfolio), `None` by default; added (FUT-037, phase 5) |
| `alphalab.lifecycle.manifest_for_run`; `ReproducibilityManifest`; `canonical_manifest_key`, `derive_manifest_id` | keyword-only `instruments`, `False` by default; field `instruments_digest`, appended last, `None` by default; trailing `instruments_digest`, `None` by default (REP-006, phase 4) |
| `alphalab.instrument.OptionPricing`; `ScenarioMargin` | field `volatility` may be `None`, to read a surface; fields `surfaces`, empty by default, and `horizon`, `None` by default, written only when declared; `surface_volatility` (FUT-032, phase 4) |
| `alphalab.backtesting.ElectiveExchange`; `ScheduleKind`; `alphalab.strategy.UnitsElected`, `HoldersRecorded`; `ExecutionPipeline.apply_exchange`, `RunEngine.apply_exchange`; `PortfolioEngine.apply_exchange`; `ExecutionPipeline.record_holders`, `RunEngine.record_holders` | fields `proration`, empty by default, and `record_at`, `None` by default; member `RECORD`; added; keyword-only `part`, `None` by default; keyword-only `kept`, `None` by default; added (FUT-030, phase 4) |
| `alphalab.instrument.BorrowAvailability`; `BorrowTerms`; `alphalab.runtime.BorrowClaim`, `borrow_claims` | fields `buy_in_premium`, `buy_in_fee`, `None` by default, and `allocations`, empty by default, each written only when declared; `shared`, `allocated`; `per_strategy`; added (FUT-035, phase 4) |
| `alphalab.backtesting.PaymentAmendment`; `RunSchedule.of`; `ScheduleKind`; `alphalab.portfolio.PaymentChange`, `Entitlement`, `EntitlementStatus`; `alphalab.portfolio.settlement`; `alphalab.portfolio.events.PaymentAmended`; `RunEngine.amend_payment`, `ExecutionPipeline.amend_payment`, `PortfolioEngine.amend_payment` | added; keyword `payments`, empty by default; member `PAYMENT`; added; `AFFECTS`, `ENTITLEMENT`, `PAYMENT_CHANGE`, `amend_pending`, `entitlement_key`, `entitlements`, `payment_chain` added; added; added (FUT-034, phase 4) |
| `alphalab.instrument.AuctionInterest`, `AuctionPriority`, `AuctionTieBreak`, `AuctionUncross`; `TradingHalt`; `TradingControls`; `alphalab.execution.AuctionReopening`; `alphalab.execution.ExecutionState` | added; field `uncross`, `None` by default; field `auction_books`, empty by default, `auction_book`, `auctions`; added; field `reopened`, empty by default and written only when a run holds an auction (FUT-033, phase 4) |
| `alphalab.instrument.BandReference`, `ReferenceBand`; `alphalab.instrument.TradingControls` | added; fields `references` and `reference_bands`, empty by default; `band` takes a keyword `tick`, `None` by default; `unbanded`, `reference`, `current_reference` (FUT-028, phase 3) |
| `alphalab.backtesting.ElectiveExchange`; `alphalab.strategy.IntentKind`; `alphalab.strategy.ElectionMade`; `alphalab.instrument.TermsAdjustment` | added; member `ELECT`; added; field `announced_at`, `None` by default (FUT-024, phase 3) |
| `alphalab.instrument.OptionPricing`, `OptionRisk`; `ScenarioMargin`, `MarginScenario`, `MarginExposure`; `alphalab.runtime.MarginHolding` | added; fields `repriced`, `volatility_shifts`, `option` (and `MarginHolding.option`, appended last), empty or `None` by default (FUT-026, phase 3) |
| `alphalab.backtesting.PaidExchange`; `RunSchedule.of(exchanges=)`; `ExecutionPipeline.apply_exchange`, `RunEngine.apply_exchange`, `PortfolioEngine.apply_exchange` | added; accepted beside `ScheduledExchange`; keyword-only `payment_at` (`pays_at` on the portfolio), `None` by default (FUT-025, phase 3) |
| `alphalab.backtesting.DailyAccrual`, `DailyInterest`, `DailyBorrowFee`, `RateChange`; `RunSchedule.of(interest=, borrow_fees=)` | added, accepted beside the instant forms; `ScheduleKind.ACCRUAL` (FUT-023, phase 3) |
| `alphalab.portfolio.types.TransactionType`; `alphalab.portfolio.financing` | member `ACCRUAL`; `ACCRUES`, `ACCRUAL_CLOSED` added; `PortfolioEngine.record_accrual`, `accrued`, `close_accrual`; `ExecutionPipeline.record_accrual`, `post_accrual`; `RunEngine.record_accrual`, `post_accrual` (FUT-023, phase 3) |
| `alphalab.instrument.BorrowAvailability` | field `buy_in_at`, `None` by default, written only when declared; `BorrowTerms.recalls` (FUT-022, phase 3) |
| `alphalab.instrument.InstrumentRegistry`, `alphalab.instrument.registry.InstrumentRegistry` | field `recallable`, a derived index, appended last, `None` by default and built from the records (FUT-022, phase 3) |
| `alphalab.risk.BuyIn`, `alphalab.risk.events.BuyIn` | added (FUT-022, phase 3) |
| `alphalab.instrument.InstrumentRecord`, `alphalab.instrument.snapshot.InstrumentRegistryRecord` | field `tick`, `None` by default (EXE-013); `alphalab.conventions.tick.tick_to_primitives`, `tick_from_primitives` added |
| `alphalab.conventions.days_in_year`, `alphalab.conventions.daycount.days_in_year` | added (NUM-016) |
| `alphalab.instrument.MarginTerms` | field `purchase_on_margin`, `False` by default and written only when declared (FUT-018) |
| `alphalab.backtesting.ScheduledInterest`, `ScheduledBorrowFee`; `RunSchedule.of` | added; keyword-only `interest` and `borrow_fees`, empty by default; `ScheduleKind` members `INTEREST` and `BORROW_FEE` (FUT-018) |
| `alphalab.portfolio.FinancingTier`, `BalanceBasis`, `alphalab.portfolio.financing` | added (FUT-018) |
| `alphalab.instrument.MarginModel`, `MarginExposure`, `MarginRequirement`, `MarginScenario`, `PerPositionMargin`, `ScenarioMargin`, `declare_margin_model`; `alphalab.instrument.margin.margin_model_to_primitives`, `margin_model_from_primitives` | added (FUT-019) |
| `alphalab.instrument.InstrumentRegistry`, `alphalab.instrument.snapshot.InstrumentRegistrySnapshot` | field `margin_model`, `None` by default (FUT-019) |
| `alphalab.risk.RiskEngine.evaluate`, `alphalab.risk.projection.project`, `RiskProjection` | keyword-only `margin`, `None` by default; fields `margin_requirement` and `margin_equity`, `None` by default (FUT-019) |
| `alphalab.instrument.TradingControls`, `PriceBand`, `TradingHalt`, `BandAction`, `declare_trading_controls`, `alphalab.instrument.controls` | added (FUT-020) |
| `alphalab.instrument.InstrumentRegistry`, `alphalab.instrument.snapshot.InstrumentRegistrySnapshot` | field `controls`, `None` by default (FUT-020) |
| `alphalab.strategy.UniverseProtocol`, `alphalab.strategy.context.NoUniverse`, `alphalab.runtime.context_views.UniverseView` | methods `halted` and `price_band`; the view's field `_as_of`, `None` by default (FUT-020); method `borrow`, and `instrument` shows only the borrow entries in effect at the view's instant (FUT-018) |
| `alphalab.portfolio.HoldingExchange`, `ExchangeLeg`; `alphalab.portfolio.corporate_actions.ExchangedHolding`, `PortfolioEngine.apply_exchange`; `alphalab.portfolio.events.PositionExchanged`; `alphalab.portfolio.types.TransactionType` member `EXCHANGE`; `ExecutionPipeline.apply_exchange`, `RunEngine.apply_exchange`; `alphalab.backtesting.ScheduledExchange`, `RunSchedule.of(exchanges=)`, `ScheduleKind.EXCHANGE` | added (FUT-021) |
| `alphalab.runtime.MarginHolding`, `MarginPosition` | fields `unit_value`, `unit_maintenance`, `haircut_rate` and `model`, defaulted; `MarginHolding.exposure`, `haircut`, `MarginPosition.figures` (FUT-019) |
| `alphalab.runtime.margin_position`, `MarginPosition`, `MarginHolding` | added (FUT-017) |
| `alphalab.risk.RiskEngine.evaluate`, `alphalab.risk.projection.project` | keyword-only `charge`, `None` by default; `WorkingExposure.charge`, `None` by default (FUT-017) |
| `alphalab.portfolio.PortfolioEngine.apply_fill`, `convert_cash` | keyword-only `financed`, `False` by default; a buy covering a short is debited past the cash (FUT-017) |
| `alphalab.portfolio.OptionExpiry` | `underlying_value` optional (`None` by default), refused for a package and required otherwise |
| `alphalab.strategy.supervisor.RuntimeSupervisor.configure` | raises `StrategyConfigurationError` for a value not of the type its strategy's class declares as `configuration_type`; unchanged for a class that declares none |
| `alphalab.runtime.ExecutionAssumptions`, `execution_assumptions` | field `queue_model` and trailing parameter `queue_model`, `None` by default; property `passive_fills`; `settings()` adds `execution.queue_model` only when a model is declared |
| `alphalab.runtime.execution_pipeline.ExecutionRouting` | member `ALGORITHMIC`; `ExecutionMode.works_children` |
| `alphalab.core.enums.AssetType` | members `BOND` and `INDEX` |
| `alphalab.broker.BrokerAssetClass` | the same enum as `AssetType`, so members `BOND` and `INDEX` |
| `alphalab.instrument.snapshot.InstrumentRegistryRecord`, `InstrumentRegistrySnapshot` | the record's fields `last_trade_at` and `terms`, `None` by default, and the snapshot's `schema_version` default 3 -> 4 (instrument schema 4; a version-3 payload upgrades) -- a snapshot a caller obtains from `capture` or `from_primitives`, not builds |
| `alphalab.instrument.record.InstrumentRecord` | fields `last_trade_at` and `terms`, `None` by default; `InstrumentRegistry.expiring`, a derived index |
| `alphalab.lifecycle.manifest_for_run`, `canonical_manifest_key`, `derive_manifest_id` | keyword or trailing `schedule` / `schedule_digest` (`None`) and `dataset_parts` (empty) by default, `execution` / `execution_plan_id` and `queue_model` (`None`); `ReproducibilityManifest.schedule_digest`, `dataset_parts`, `execution_plan_id` and `queue_model` |
| `alphalab.portfolio.engine.PortfolioEngine.apply_fill` | keyword-only `final_settlement`, `False` by default |
| `alphalab.strategy.configuration` (`CONFIGURATION_ATTRIBUTE`, `StrategyConfigurationError`, `declared_configuration`, `decode_configuration`, `require_configuration`), also exported by `alphalab.strategy`; `alphalab.execution.queue` (`PriceTimeQueue`, `QueueBook`, `QueueModel`, `QueueObservation`, `QueuePosition`, `QueueTurn`) and `alphalab.backtesting.queueing` (`QUEUE_BOOK_SCHEMA`, `QueueModelError`, `capture_queue`, `queue_from_primitives`, `queued_result`, `queued_run`); `alphalab.backtesting.QueuedResult`; `alphalab.backtesting.schedule` (with `ScheduledExercise`, `ScheduledAssignment`, `ScheduledExpiry` and `RunSchedule.of(exercises=, assignments=, expiries=)`), `alphalab.backtesting.algorithmic` and `alphalab.instrument.terms` and their names; `alphalab.portfolio.Exercise`, `Assignment`, `OptionExpiry`; `RunEngine.exercise`, `assign`, `expire_option`; `ExecutionPipeline.exercise`, `assign`, `expire_option`; `AllocationEngine.shares_of`, `apply_lifecycle`; `alphalab.runtime.session_close`, `settles_at`; `AlgorithmicResult`, `ExecutionPipeline.work_child`, `ChildTurn`; `alphalab.portfolio.ContractSettlement`; `alphalab.api.CombinedDataset`, `CombinedProvenance`, `CombinedSourceBytes`, `combine_datasets`, `combined_market_dataset`, `observations_from_indicator`, `bond_schedule`; `RunEngine.fund`, `RunEngine.settle_contract`, `ExecutionPipeline.settle_contract`, `AllocationEngine.settle_asset`, `LiveSession.deliver_observation`, `held_past_expiry` | added |

## Accepted as future work

FUT-037 to FUT-040, proposed by the phase 4 global gap audit after phase 4's
deliveries: legs delivered after an exchange's instant, an elective action's
terms corrected after their announcement, volatility surfaces delivered as
observations, and a strategy's view of a reopening auction's book -- each on
ROADMAP's Future work with its interim behaviour and completion criteria, its
horizon a proposal for the maintainer to confirm.

FUT-030 to FUT-036, proposed by the phase 3 global gap audit after FUT-022 to
FUT-029 were delivered, and all delivered by phase 4 (*Added*, above):
elections split between holders and proration, an atomic amend, a dated
volatility surface and scenario horizons, an auction uncross and a
retention-proof first event, failed or corrected payments, a buy-in premium
and per-strategy borrow, and a capital ceiling's reservation reduced in place;
legs delivered later are FUT-037.

FUT-022 to FUT-029, proposed by the phase 2 global gap audit after FUT-018 to
FUT-021 were delivered, and all delivered by phase 3: borrow recall and buy-in, daily-balance accrual, holder
elections and announcement instants, a corporate action settling after its
instant, options repriced in margin scenarios, a halt's reopening auction, bands computed from a
reference price, and amend in place. Each is new declared capability, on
ROADMAP's Future work with its interim safe behaviour, horizon (v4.3 or v4.4),
dependencies and completion criteria; none changes what v4.2.0 does.

FUT-018 to FUT-021, raised by the FUT-017 milestone and the v4.2.0
global gap audit, were delivered in v4.2.0 with the rest. FUT-009,
FUT-011, FUT-013 to FUT-017, accepted by the audit and its milestones, and FUT-002,
accepted by v4.1, were delivered by the candidate's milestones -- FUT-002 by declaration, so an undeclared configuration
keeps the stated reading (LIM-004); FUT-011's
model is price-time priority over displayed liquidity, and what it does not
model -- pro-rata books, hidden liquidity, a fill probability -- is stated on
the ledger entry.

---

# [4.1.0] - 2026-10-11

**A replay that pauses and resumes to the identical result, CPython 3.12 to 3.14
on Linux and macOS, run identities that do not depend on the host, and the
release verification that failed after v4.0.0 was published fixed at its root --
additive on the v4.0 contract.**

v4.1 is the first minor release under `docs/api/PUBLIC_API.md`'s stability
policy: against v4.0.0's manifest it adds names, gives one function a
keyword-only parameter with no effect unless given, and removes and re-signs
nothing; no existing schema moves. `docs/audit/V4_1_RELEASE_AUDIT.md` records
what was examined, found, fixed and measured. Ledger IDs are given in brackets.

## Added

* **A replay pauses between two records and resumes** [FUT-001]. Until v4.1 a
  replay's cursor and the cursor's own identifier stream had no snapshot
  (ADR-0029, ADR-0030), so an interrupted replay restarted from its dataset.
  `ReplayBacktest.run(..., pause_when=...)` -- and `alphalab.api.replay(...,
  pause_when=...)` -- asks `pause_when(ReplayProgress)` at every boundary before
  a record is taken and, when it answers true, returns a `PausedReplay`: the run
  exactly as it stood, not finalized; the cursor, `PAUSED`; and where the
  cursor's stream had reached. `alphalab.backtesting.replay_snapshot` captures
  it in a new envelope, `REPLAY_SNAPSHOT_SCHEMA = 1`, around the run snapshot as
  `run_snapshot.capture` writes it -- so neither the run's schema (5) nor the
  pipeline's (8) moves, and an older run payload nested in it is upgraded by the
  run's own history. `replay_snapshot.restore(snapshot, objects, dataset)`
  rebuilds it against the dataset -- recorded by id, length, span, the records
  either side of the pause and a SHA-256 of every record, and refused by name
  when any differs -- and the live objects, configured as the run recorded them.
  `ReplayBacktest.resume` and `alphalab.api.resume_replay` continue it: the run's
  stream through `RunEngine.resume` and the cursor's through
  `RunEngine.id_source_at` -- still the one function that derives a source from
  a position -- so nothing is minted twice, and both loops are one function, so
  the resumed replay takes the steps the uninterrupted one takes. A resumed
  replay's result equals the uninterrupted replay's byte for byte, `result_id`
  included, at every boundary of the test workload -- inside an instant, before
  the first record, before the last -- in this process, in a fresh interpreter,
  and after a process that died mid-run is resumed from its last stored
  checkpoint (`tests/regression/test_replay_pause_and_resume.py`, 135 tests).
  `examples/71_pause_and_resume_a_replay.py`; the first payload is frozen under
  `tests/fixtures/snapshots/v4.1.0`.
* **The consumer contract, checked against every built artifact.**
  `tests/consumer_contract.py` exercises, through public names only, what
  `docs/INTEGRATION.md` says an application may rely on -- strategy lifecycle,
  backtest/replay agreement, accounting, the pre-trade risk boundary, pause and
  resume, refusals, older payloads, and a replay paused in one process and
  resumed in another. `tests/installed_smoke.py` runs it inside each installed
  wheel and sdist, and a regression test runs it against the tree.
* **CPython 3.13 and 3.14** [LIM-007]: in CI's matrix with 3.12, on Linux and
  macOS, every cell required; in the benchmark and release-validation jobs; and
  in the classifiers.
* `docs/audit/scripts/stress_v4_1.py` (a paused replay's checkpoint at scale),
  `docs/audit/scripts/generate_v4_1_0_snapshot_fixtures.py`, and an operator
  runbook for tagging and publishing, `docs/audit/RELEASE_RUNBOOK.md`.

## Fixed

* **Release validation failed after v4.0.0 was published** [PKG-002, high]:
  `release.yml` ran `release_preflight.py distributions dist`, and the script
  handed `pip` `dist/alphalab-4.0.0.tar.gz` as given, after moving into the
  isolated `outside` directory where no such file exists. Every path the
  verifier is given -- the distribution directory, the record, the interpreter
  -- is now resolved to an absolute path and checked before anything changes
  directory; an artifact is installed only if it exists and is one of the
  release's two; a missing path is refused by name. Tests install a real wheel
  and sdist through the script from relative paths with spaces, outside the
  source tree; with the fix reverted four of them fail with v4.0.0's exact
  error. Every CI run now executes the command release validation executes,
  relative `dist` included. The `v4.0.0` tag and its failed run are left as
  they are.
* **The verifier could check the wrong code** [PKG-003]: it ran each fresh
  environment's interpreter with the caller's whole environment, so a
  `PYTHONPATH` naming a checkout made the installed smoke check import the
  checkout instead of the artifact just installed -- passing, had the versions
  matched. The variables that decide where an interpreter imports from no longer
  reach it. Found by the mutation harness's own baseline, which sets
  `PYTHONPATH`; CI sets none.
* **A run's report could differ in its last bits between hosts** [REP-005,
  LIM-005]: CAGR and the geometric return used `math.pow`, which IEEE 754 does
  not require to be correctly rounded; on macOS arm64 it differed from the
  correctly rounded power for 409 of 300,000 inputs, so a run's `result_id` could
  differ between a Mac and a Linux server. The power is now computed to sixty
  digits in `decimal` -- the same software everywhere -- and rounded once. No
  certified figure moved on the development host; a test holds the report path
  free of any other host-dependent function.
* **A declared retention did not reach a replay's cursor log** [PER-010]: one
  `ReplayAdvanced` per record was kept whatever the run's `RetentionPolicy`
  said. Its `audit_events` bound now applies, and the replay envelope records
  how many events were dropped.
* **The public-API manifest read differently on CPython 3.14** [API-008]: 3.14
  prints `Optional[X]` as `X | None` and `typing.Any` as `Any`, so three
  unchanged signatures failed the manifest test, and would have failed the
  installed smoke test. Signatures are written in that canonical spelling now;
  2,628 of 2,628 names describe identically on 3.12, 3.13 and 3.14.
* **Release validation did not tie the tag to the approved commit** [TST-020]:
  it now establishes that the tag, the checkout and the event name one commit,
  and that a successful Release Preflight validated that source -- the commit,
  or one with an identical tree -- as the tag's version, read from the
  preflight's kept artifact (now kept 90 days); it then builds only that commit.
* **The benchmark job's environment was unguarded** [TST-019]: v4.0.0's first
  hosted benchmark run failed because a benchmark imported a test module (and
  so `pytest`); the dev extra was installed after it. The helpers moved to
  `tests/unit/strategy/support.py`, and a test holds every benchmark's imports
  to what `benchmarks.yml` installs.
* **Test support leaked an HTTP error body on CPython 3.14** [TST-021], and a
  test pinned the exception type CPython 3.13 changed for `dataclasses.replace`
  on an `init=False` field [TST-022]; each fixed, the guarantee unchanged.

## Changed

* **A strategy's configuration is read back by a stated contract** [LIM-004]:
  `docs/STATE_MODEL.md` now tabulates, type by type, what a `configure` value
  reads back as after a restore, and 37 tests hold every row through the real
  capture-restore path. The format is unchanged: a typed form would move every
  run's `result_id`, which a minor release may not do, so it is FUT-002, for the
  maintainer's decision.
* **The operating systems are stated** [BDY-027]: Linux and macOS, each tested;
  Windows untested and not claimed.
* **Documented commands are held to running as pasted** [DOC-011]: every shell
  block in every tracked Markdown file -- indented ones included -- is refused if
  it holds an angle-bracket placeholder or a broken continuation, or if `bash -n`
  cannot parse it.
* Release Preflight's push route names the v4.1.0 candidate branch,
  `work/v4.1.0-release-hardening`, and release `4.1.0`.

## Migrating from 4.0

| What | Before | Now | What to do |
| --- | --- | --- | --- |
| `alphalab.api.replay`, `ReplayBacktest.run` | No pause | A keyword-only `pause_when`; without it, unchanged | None |
| A replay with a `RetentionPolicy` setting `audit_events` | The cursor kept every lifecycle event | It keeps the bound | None; the cursor's log is in no result |
| CAGR and the geometric return | `math.pow`, the host's rounding | The correctly rounded power | None; where a host's `pow` was not correctly rounded the figure moves in its last bits, and so does that run's `result_id` |
| `docs/api/public_api.json` signatures | `Optional[X]`, `typing.Any` | `X \| None`, `Any` | None; the same signatures |

No public name was removed, renamed or re-signed incompatibly
(`tests/regression/test_api_changes_are_in_the_changelog.py`); `replay` in
`alphalab.api` gained the keyword-only `pause_when` above.

## Found during this release

* **The post-publication validation of v4.0.0 failed** (PKG-002), and the cause
  was a test gap as much as a defect: no test had ever installed an artifact
  through the verifier. The new tests install real ones.
* **Two of v4.0.0's release commands failed before they ran** (DOC-011): a
  placeholder written as a command, and a malformed continuation.
* **LIM-004 contradicts the state model's stated contract**,
  `restore(capture(s)) == s`, for a configuration holding a `Decimal` or a
  tuple; the decision on a typed form is the maintainer's (FUT-002).
* **The only host-dependent operation in a run's record** was found by tracing
  every float a run records (REP-005).
* **CPython 3.13 and 3.14 exposed three defects** (API-008, TST-021, TST-022);
  every example passed on all three, and the certificate's figures were
  identical.
* **The replay's cursor log escaped retention** (PER-010), found by measuring a
  paused replay's checkpoint by its parts.
* **The verifier could import a checkout in place of the artifact** (PKG-003),
  found when the mutation harness's unmutated baseline -- which sets
  `PYTHONPATH` to its copy -- failed three of the new path tests.

## Release gates

Run locally on macOS 26.6.2 arm64, in a clean mirror of the candidate, with a
fresh environment per interpreter holding the `[dev]` extras as `ci.yml`
installs them. **Hosted CI has not run on this candidate**; it runs when the
branch is pushed (`docs/audit/RELEASE_RUNBOOK.md`).

* On each of **CPython 3.12.15, 3.13.16 and 3.14.8**: `ruff check .` and
  `ruff format --check .` clean (1,283 files); `mypy .`, strict, no issues in
  1,186 files; `pytest -W error` **9,672 passed** -- 4,858 unit, 658 integration
  and 4,156 regression -- none skipped, no warnings (4.0.0: 9,325); every example
  under `-W error` with `PYTHONHASHSEED` 0 and 4242, **71 of 71** under each, 67
  byte-identical across the seeds and the interpreters and the other four
  printing a random id, a process id or CPU time, as in 4.0; `certify_release.py
  --check` 11 of 11; every benchmark under `-W error`, **53 of 53**.
* `docs/audit/scripts/stress_v4_1.py`: every scenario passed, the paused replay's
  included (`docs/audit/V4_1_RELEASE_AUDIT.md`, sections 6 and 9).
* The certificate, regenerated: DET-1, DET-2, PAR-1, PAR-2, NUM-1 to NUM-3, REP-1
  and REP-2 evidence identical to 4.0.0's; API-1 records the grown manifest and
  REP-3 reads the v4.1.0 payload.
* Against the `v4.0.0` tag's 70 examples: 61 byte-identical; `15` prints its
  tree's path, `46`, `47`, `55` and `68` record the engine's version and source
  digest, and the usual four print random ids.
* actionlint 1.7.12 with ShellCheck 0.11.0: 0 findings in five workflows.
* `docs/audit/scripts/mutation_v4_1.py`: 236 mutations, each applying exactly
  once. v4.1's 35 and the 6 inherited ones on files v4.1 changed, run one at a
  time against the whole suite: **41 of 41 caught**, each by a failing test. The
  first attempt's unmutated baseline found PKG-003 (audit, section 11).
* Built artifacts, `twine check --strict`, and each installed alone and checked
  from outside the checkout by release validation's own command under all three
  interpreters: recorded beside the artifacts, not here -- this file ships in the
  sdist whose hash they record.

## Still open

Nothing is open. What remains is stated, each with its ledger entry
(`ROADMAP.md`):

* **Future work** [FUT-002]: a strategy configuration that reads back typed,
  targeted at 5.0 pending the maintainer's decision, with its interim behaviour
  and acceptance criteria.
* **Known limitations**: per-order memory (PRF-011), the one-asset path's cost
  (PRF-012), the measured operating envelope (LIM-006), a strategy configuration
  read back as JSON reads it (LIM-004), the standalone engines' transcendental
  functions (LIM-005), time-zone database and float-second instants (DAT-007,
  DAT-008), persisted enum names (PER-004), the release ADRs' limitations
  (LIM-001 to LIM-003), and the supported operating systems (BDY-027).

---

# [4.0.0] - 2026-10-11

**The universal engine contract, frozen: the history from v2.0.0 to v3.13.0
read and classified, the canonical path re-audited by somebody who had not
written it and four defects fixed, a strategy built and reproduced end to end
through the public API, and the public API held stable from here.**

v4.0 adds no package and moves no boundary. It is a major release because it is
the point from which the public API stops changing incompatibly until 5.0
(`docs/api/PUBLIC_API.md`, "Stability from v4.0"), not because it breaks
callers: against v3.13.0's manifest it adds four names and removes or rebinds
none, and it brings `alphalab.api` and the snapshot modules -- which the
manifest had left out -- under the freeze. Where v3.13 was wrong it now refuses, and each such change is in the
migration table below. ADR-0049 records the decisions; the audit is
`docs/audit/V4_RELEASE_AUDIT.md`. Ledger IDs are given in brackets.

## Fixed

* **A restore accepted a live object configured otherwise than the captured
  run's** [PER-008, high]. A snapshot recorded the sizing model, the simulator
  and the fill policy by type name alone, and `restore` checked only the type:
  an `ExecutionSimulator` charging $5.00 a share was accepted in place of the
  one charging $0.01 the run was captured with, the continued run booked its
  remaining fills at the new rate, and the result's `execution_assumptions`
  then described the whole run by the new rate. A reproducibility manifest's
  `configuration_id` was likewise the same for two runs differing only in a cost
  parameter. Each object is now recorded with
  `alphalab.runtime.assumptions.describe` -- its parameters, no memory address
  -- and `restore` refuses one whose description differs, naming both. ADR-0029
  had listed "no live-object parameter persistence" as a non-goal in v2.13; the
  v4.0 archaeology found it.
* **Ingestion dropped rows a refusing policy should have refused** [DAT-010,
  high]. A row that could not become a record -- an empty required value, a
  `NaN`, `inf` or non-numeric price, an unreadable timestamp, a malformed row,
  an undeclared trade code -- was dropped whatever the cleaning policy said, and
  `MissingValuePolicy` was read by nothing. Under `REFUSE_EVERYTHING` a daily
  bar with an empty close disappeared, and the drop reached only the quality
  report, not the provenance. Now a missing value is governed by
  `missing_values` and anything else by `invalid_records`: `REFUSE` raises
  `DataQualityError` naming the policy, the count and the first row's line and
  reason; otherwise the row is dropped, reported as before, and recorded as a
  `TransformationRecord` (`drop_row_missing_value`, `drop_unreadable_row`) in
  the dataset's provenance and so in its version.
* **Option pricing returned `NaN` for an input that is not a number** [NUM-015,
  medium]. `black_scholes_price` and `black_scholes_greeks` compared
  `volatility <= 0` and nothing else, so a `NaN` or infinite volatility or rate
  came back as `Decimal('NaN')` and `NaN` Greeks; a `NaN` spot raised
  `decimal.InvalidOperation`. Every pricing entry point -- the closed form, the
  lattice and implied volatility -- now refuses a non-finite spot, rate,
  volatility or market price with `OptionInputError` naming it. The finite
  values were checked against Hull (S = K = 100, r = 5%, q = 2%, sigma = 20%,
  T = 1: call 9.2270, put 6.3301) and every Greek against central differences;
  none moved.
* **A whole-unit run filled in fractions** [EXE-011, medium]. With
  `enforce_integer_quantities`, `LiquidityCappedFill` still took its exact share
  of the size an event showed -- 2.5 shares of a 10-share order against 5 shown
  at 50% -- so an equity book held half a share and a target strategy could not
  reach its target in whole units. In a whole-unit run a partial fill is now
  floored to whole units and a cap below one unit is no fill; the policy is
  unchanged, and a run not in whole units still takes its fractional share.
  Found by a differential test against an independently kept ledger, which now
  runs in the suite.
* **A live object's description could not see a container** [PER-009, medium].
  `alphalab.runtime.assumptions.describe` -- what a snapshot records for each
  live object, what a restore compares and what a `configuration_id` carries --
  wrote a mapping or a set by its type name alone. `VolatilityTargetSizing` with
  other per-asset volatilities, or a `ProportionalTax` on purchases instead of
  sales, described exactly as the original, so for those objects the restore
  check above accepted the other configuration. A mapping is now written by its
  entries and a set by its members, each sorted by their own descriptions --
  alike whatever order they were built in, and alike under every hash seed.
  Found in the final certification review.
* **The sdist could not run the tests it ships** [PKG-001, low]. It carried
  `tests/` without `CHANGELOG.md`, `ROADMAP.md`, `nowandfuture.md`, the CI
  workflows, `.gitattributes` or `.pre-commit-config.yaml`, which those tests
  read: unpacked, fifteen failed and one could not be collected. The include
  list now carries them, and a test reads the suite for the top-level paths it
  uses and requires each to be included. The wheel was unaffected.

## Added

* **`alphalab.strategy.start_strategy`** [DOC-009]: register a strategy and
  take it to `RUNNING` -- `configure`, `initialize`, `subscribe`, `start`,
  through the supervisor -- keeping every other strategy, refusing an identity
  already registered, and drawing nothing from the caller's identifier stream,
  so a run set up inside its seeded scope is the same run as one set up outside
  it.
* **`alphalab.strategy.context_factory(clock, logger)`**, **`FixedClock`** and
  **`DiscardingLogger`** [DOC-009]: the context factory every example wrote by
  hand, from the two things only the caller can supply.
* **`examples/70_build_a_strategy.py`** [DOC-009]: the v4.0 acceptance exercise
  -- synthetic data ingested under `REFUSE_EVERYTHING`, a moving-average
  crossover, every fill, the cash and the realized P&L checked against
  arithmetic done by hand, a run with no signal, five refusals, a rerun with the
  same digests, and a run stopped, serialized, restored and continued to the
  same `result_id` byte for byte.
* **`docs/audit/V4_HISTORICAL_INVENTORY.md`** and
  `docs/audit/scripts/historical_inventory_v4.py` [TST-017]: every item the
  v2-era ADRs' non-goal sections, the CHANGELOG's gap, limitation, deferral and
  still-open sections and `nowandfuture.md`'s open questions state -- 257 items in
  39 sections -- classified with evidence, as `HIS-001` to `HIS-039` in the
  ledger.
* **`docs/audit/V4_RELEASE_AUDIT.md`**, **`docs/audit/scripts/mutation_v4_0.py`**
  (v3.13's 184 mutations and 17 of v4.0's; `--worktree` tests an uncommitted
  candidate) and **`docs/audit/scripts/stress_v4_0.py`** (v3.13's scenarios, and
  restore, ingestion and strategy start-up at scale).
* **ADR-0049**, the freeze.
* **`.github/workflows/preflight.yml`, Release Preflight** [TST-018]: every
  release gate against one exact candidate commit, **before** a release is
  published -- the release identity, CI's gates (`ci.yml`, now callable for a
  given commit), the benchmarks (`benchmarks.yml`, likewise), a CodeQL analysis
  gated on error-level and high-severity findings, and a fresh build checked by
  `docs/audit/scripts/release_preflight.py` (exact file names, archive contents,
  `SHA256SUMS-<version>`, each artifact installed alone and smoke-tested), whose
  artifacts it keeps; a verdict fails unless all of them passed. On demand it
  validates the ref chosen under "Use workflow from", which a typed `candidate`
  must repeat -- a run left on `main` validates nothing; on a push to the
  candidate branch (and no other) it validates the pushed commit, refusing a
  branch deletion, for which GitHub reports the default branch's commit; and on
  a pull request labelled `release-preflight` it validates the head commit, not
  the merge.
  Read-only; it tags, releases and pushes nothing. `release.yml`, which runs only
  after publication, could stop nothing. `docs/ENGINEERING_GUIDELINES.md` gives
  the procedure.

## Changed

* **Snapshot schemas** [PER-008]: pipeline 7 -> 8 (`ConfigRecord` gains
  `sizing_model_description` and `simulator_description`) and run 4 -> 5
  (`RunSnapshot.fill_policy_description`). Every payload v3.13.0 and earlier
  wrote is upgraded on read to `None` -- "not recorded" -- and its objects are
  checked by type alone, as the release that wrote it did. The checkpoint, live
  and broker envelopes did not move. The payloads v3.13.0 itself wrote -- every
  subsystem, a run store and a checkpoint chain -- are frozen in
  `tests/fixtures/snapshots/v3.13.0` (written by
  `docs/audit/scripts/generate_v3_13_0_snapshot_fixtures.py` against the
  `v3.13.0` tag) and read by `tests/regression/test_schema_upgrades_v3_13.py`;
  the certificate's REP-3 now reads every release frozen there rather than a
  list of three.
* **A reproducibility manifest's recorded configuration** includes the fill
  policy's description, and the pipeline's record includes the sizing model's
  and the simulator's, so `configuration_id` -- and every `result_id` --
  changes for every run.
* **The public API manifest records `alphalab.api` and the snapshot modules**
  [API-007]. It walked packages only, so the module a host application imports
  and the `capture` / `from_primitives` / `restore` of each durable state -- the
  surfaces the guides and examples use -- were outside the contract it froze:
  134 names a rename could have changed with every guard passing. They are now
  recorded (`generate_public_api.DOCUMENTED_MODULES`, held to
  `docs/STATE_MODEL.md`'s durability table), with the reasons for the four
  names they share with a package as different objects -- `capture`,
  `from_primitives`, `validate_dataset`, `PortfolioSnapshot`. No name changed
  for it: of the 134, 132 are as v3.13.0 defined them, and `RunSnapshot`
  (`fill_policy_description`) and `PipelineSnapshot` moved with PER-008's schema
  step. 44 packages and 11 documented modules, 2,617 exports, 35 shared names.
* **The ledger guards** [TST-017] distinguish accepted future work from open
  work: an entry may be left for later only as `accepted as future work`,
  stating its limitation, impact, reason, interim behaviour, horizon,
  dependencies and completion criteria, and listed in ROADMAP's Future work.
* **`README.md`** is rewritten as an introduction around the four major
  milestones; the per-release detail it carried is in this file.
* **`ROADMAP.md`** distinguishes delivered work, boundaries, external
  dependencies, known limitations and future work, and drops two stale claims:
  that a vendor adapter is a contribution to the library, and an "optional
  evolution" class v3.10 abolished.
* **`tests/installed_smoke.py`** runs example 70 from each clean install, beside
  example 11, loading each as a module; and checks what an application relies
  on: `pip check`, no runtime requirement, every public name with the binding
  the manifest records, and the examples with every socket operation refused.
* **`twine check --strict`** in CI and in `release.yml`, which also checks that
  the published tag is exactly `v<MAJOR>.<MINOR>.<PATCH>` naming the package's
  version (`release_preflight.py version --tag`; a tag of any other shape is
  refused, not stripped) and installs what it built [TST-018]. The preflight's
  push and labelled-pull-request runs require the release itself, 4.0.0, not
  merely references that agree with one another.
* **Release-facing versions** [DOC-010]: `SECURITY.md`'s supported-versions
  table marks 4.x, not 3.x, and no longer mentions `pip install alphalab`;
  seven benchmarks' banners say which release added them instead of printing
  "AlphaLab v3.7" on a 4.0 run.
* **`docs/INTEGRATION.md`**: how an application depends on AlphaLab 4.0 --
  the release wheel by a pinned direct reference (AlphaLab is not on PyPI, and a
  bare name against a public index could install somebody else's package), the
  tested interpreter, and what the release's tests establish an application may
  rely on.
* **`start_strategy` names a bare string of subscriptions** [DOC-009]:
  `subscriptions="bars"` is an `Iterable[str]` of four one-letter topics, and was
  refused as "Subscription 'b' names no topic"; it is refused now for what it
  is.
* **`examples/47_reproducible_research_artifacts.py`** [PER-008]: its "hidden
  change" was a simulator cost, which v4.0 records, so a rerun under it is now
  `INPUTS_DIFFER` (shown as such); the hidden change that `DIVERGED` is now a
  strategy trading parameters its declaration does not state.
* **`examples/68_rerun_from_a_manifest.py`** [PER-008]: a rerun under another
  cost is now `INPUTS_DIFFER` -- the record names the simulator's configuration
  -- where 3.13 reported it `DIVERGED` from the fills; the example's `DIVERGED`
  case is now a strategy trading parameters its declaration does not state,
  located by the first paths at which the two records part.
* **The engineering documents** state the v4.0 rules: `docs/STATE_MODEL.md`
  (live objects recorded by configuration), `docs/ENGINEERING_GUIDELINES.md`
  (the release checklist's inventory, stress, mutation and clean-install gates,
  and the API freeze), `CONTRIBUTING.md`, `docs/VISION.md`, `SECURITY.md` and
  `docs/ARCHITECTURE.md`, whose dependency table is now measured against the
  import graph by `tests/regression/test_documented_dependencies_are_measured.py`.

## Migrating from 3.13

| What | Before | Now | What to do |
| --- | --- | --- | --- |
| Restoring a run with a sizing model, simulator or fill policy configured differently | Accepted; the run continued under the new configuration | `StateDecodeError` naming both configurations | Supply the objects the run was captured with -- a fresh instance configured alike is accepted. A payload written by 3.13.0 or earlier is still checked by type alone |
| Ingesting under a `REFUSE` cleaning policy with a row that cannot be read | The row dropped, reported only in `quality_detail` | `DataQualityError` naming the policy and the row | Fix the source, or choose `MissingValuePolicy.DROP_ROW` / `InvalidRecordPolicy.DROP` to drop and record such rows |
| A dataset that had unreadable rows, under a dropping policy | Version derived without the drop | The drop is a `TransformationRecord`, so the dataset version differs | Re-derive pinned dataset versions for such datasets; a dataset with no unreadable row keeps its version |
| `black_scholes_price` / `_greeks`, `binomial_*`, `implied_volatility` with a `NaN` or infinite input | A `NaN` price or `NaN` Greeks (or `decimal.InvalidOperation` for a spot) | `OptionInputError` naming the input | Validate market inputs before pricing |
| A partial fill in a run with `enforce_integer_quantities` | Fractional (`available x participation_rate`) | Floored to whole units; below one unit, no fill | None; a run not in whole units is unchanged |
| `digest_run(...).configuration_id` and `result_id` | Live objects by type | Live objects by type and configuration | Re-record identities pinned against 3.13.0 runs |
| `describe()` of an object holding a mapping or a set, and the `execution_assumptions` that use it | The container's type name (`builtins.mappingproxy`) | Its contents, sorted | None; a result's assumptions now state, for instance, the tax's sides |
| `start_strategy(..., subscriptions="bars")` | -- (new in 4.0) | `StrategyValidationError` naming the string | Pass a collection: `{"bars"}` |

No public name was removed, renamed or re-signed
(`tests/regression/test_api_changes_are_in_the_changelog.py`). Of the names the
manifest records from v4.0 for the first time, `RunSnapshot` gained an optional
`fill_policy_description` before `schema_version`, and its and
`PipelineSnapshot`'s `schema_version` defaults moved (5, 8); both are built by
`capture` and `from_primitives`, and a caller that built one by position should
pass `schema_version` by keyword.

## Found during this release

The v4.0 QA, done as an independent audit of the v3.13.0 tree:

* **The historical inventory had a hole** [TST-017]. The pre-v4 ledger
  inventoried ROADMAP (v3.10) and three release ADRs' limitation lists (v3.13),
  and nothing read the v2-era ADRs' non-goal sections or the CHANGELOG's
  deferral sections. Of the 257 items there, two hid live gaps -- PER-008 and
  the non-resumable replay, now FUT-001 -- and one limitation, the cross-host
  `libm` caveat, was stated only in the CHANGELOG (LIM-005). A strategy's
  configuration persisted as JSON reads it was another (LIM-004); the scale
  questions in `nowandfuture.md` are LIM-006.
* **The four defects above**: PER-008 by reading ADR-0029's non-goals against
  the code and then a restore probe; DAT-010 and NUM-015 by the strategy-building
  exercise's refusal cases; EXE-011 by a 1,000-run differential test of the
  canonical path's accounting against an independent ledger, which also
  confirmed cash, positions, equity and the conservation of money exactly on
  every run.
* **No document said how to write a strategy** [DOC-009]; two examples replaced
  the runtime's whole strategy mapping with the one entry they had started.
* **The frozen API left out the surfaces the guides teach** [API-007]: found
  by checking example 70's imports against the manifest.
* **A guard that a freeze falsifies**: `test_the_comparison_finds_what_it_should`
  required the API diff against the previous release to be non-empty, which a
  release that removes and rebinds nothing cannot satisfy. It now injects a
  removal, a changed signature and an enum change into a copy of the manifest
  and requires each to be found, and a module move not to be.
* **v4.0 moved two schemas without freezing v3.13.0's payloads**, as every
  earlier schema-moving release had frozen its predecessor's; done (above).
* **The historical inventory counted 258 items where every document said 257**:
  a bullet v4.0 itself had added to `nowandfuture.md`'s open questions was read
  as one of them. It is prose beside the list now, and a test holds the
  inventory's rows, its status counts and every document's count to one number.
* **No release gate could run before publication** [TST-018]: `release.yml` ran
  on `release: published`, with a non-strict `twine check` alone, and CI ran only
  for `main` and pull requests into it; nothing checked the artifacts' names,
  hashes or version before a release existed. Release Preflight (above).
* **Stale release-facing versions** [DOC-010], found by reading every version
  string in the repository: the security policy's supported line, a `pip
  install alphalab` that would install somebody else's package, and benchmark
  banners. A test now derives the version from the package and holds release
  links, pins, artifact names, "current" claims, README headers and footers,
  the security table and printed banners to it.
* **Only CPython 3.12 is tested** [LIM-007]: `requires-python` admits 3.13 and
  later, which neither CI nor the release verification has run. Stated, with
  v4.1 as its target and the criteria in ROADMAP.
* **Stale current-state text**: the README's version badge read 3.11.0 and its
  test badge 8,215 through two releases, read by no test -- the badge is now a
  version marker; `nowandfuture.md`'s "known caveat" that rows ingested with an
  empty payload share one dataset version, fixed in v3.10 (KD-004); ROADMAP's
  invitation to contribute vendor adapters to the library;
  `docs/ARCHITECTURE.md`'s "Allowed Dependencies", which named `feed` (removed
  in v3.10) and three packages `research` never imported; and
  `docs/architecture/strategy/README.md`, which still said `on_start`,
  `on_stop`, `on_fill`, `on_order` and `on_timer` were never delivered, two
  releases after v3.11 delivered them (EXE-005). `SECURITY.md` named
  `alphalab.enterprise`, which left in v3.11.
* **A gitignored leftover can import a removed package.** In a checkout that
  ran v3.12 or earlier, `alphalab/enterprise/` (and six other removed packages)
  may survive as directories holding only `__pycache__`, and Python imports them
  as namespace packages: `test_the_engine_holds_no_identity_system` then fails.
  CI's fresh checkout cannot have them; a local tree is cleaned by removing the
  directories that hold no `.py` file.

## Release gates

Run locally on the uncommitted candidate, in a clean mirror of the working tree
and a fresh environment holding the `[dev]` extras, as `ci.yml` and
`benchmarks.yml` run them (CPython 3.12.4, macOS 26.6.2 arm64). **Hosted CI has
not run on this candidate**; it runs when the branch is pushed.

* `ruff check .` and `ruff format --check .`: clean (1,263 files).
  `mypy .`, strict, repository-wide: no issues in 1,170 source files.
* `pytest -W error`: **9,325 passed** -- 4,858 unit, 658 integration and 3,809
  regression -- none skipped, no warnings (3.13.0: 9,041).
* Every workflow linted by actionlint 1.7.12 with shellcheck 0.11.0: clean.
  Release Preflight's commit guard and verdict executed locally with the
  variables GitHub sets; it has **not yet run on GitHub**.
* Every example under `-W error`, with `PYTHONHASHSEED` 0 and 4242: **70 of 70**
  under each; 66 byte-identical across the seeds, and `12`, `13`, `45` and `48`
  printing a random run or order id, a process id or CPU time, as in 3.13.
  Against the 3.13.0 tag's output, 60 of its 69 are byte-identical; the others
  are those four, `15` (its dropped rows are now transformations, so its dataset
  version moves), `46` (the engine version), `55` (identities), and `47` and `68`,
  rewritten for PER-008.
* Every benchmark under `-W error` with a 900 s limit: **53 of 53**, 279.8 s in
  all. The one-asset paths against 3.9.0 and 3.13.0, five interleaved rounds:
  inside PRF-006's budget in every round, and every median within 0.99x-1.00x of
  3.13.0 (`V4_RELEASE_AUDIT.md`, section 10).
* `docs/audit/scripts/stress_v4_0.py`: every scenario passed (`V4_RELEASE_AUDIT.md`,
  section 10).
* `docs/audit/scripts/mutation_v4_0.py --worktree`, 199 mutations on four
  copies of the candidate (6,483 s): **197 caught** in the full run; X17, the
  equivalent mutant v3.12 recorded, survives as it must; and **Z13 survived** --
  deleting the inventory's report of an item no row (or two rows) classifies
  left every test passing, because every real item is classified once. A test
  now feeds the inventory such items (TST-017), and Z13, re-run against it, is
  caught: **198 of 199**. Three catches surfaced first as an import-time error
  in `test_ambient_decimal_context.py`; with that module set aside each fails an
  ordinary test (M02, W36, X45), so every catch is a failing test. After the
  final certification pass changed five files, the thirteen mutations on them
  -- with Z16 and Z17, new for PER-009 -- were run again against the final
  candidate: **13 of 13 caught**, so of all **201**, **200 are caught** and X17
  is the one equivalent.
* `historical_inventory_v4.py --check`: current. `mutation_v4_0.py --check`:
  201 mutations, each applying exactly once.
* `certify_release.py --check`: 11 of 11, matching the committed certificate
  (source `4cd92508fec0...479d`); it refuses a candidate with one comment added
  to engine source and a certificate with one byte of evidence altered.
* `python -m build`, `twine check --strict`, and each distribution installed
  alone into a fresh environment and checked from outside any checkout: the
  results and the SHA-256 sums are in `dist/VERIFICATION-4.0.0.txt` and
  `dist/SHA256SUMS-4.0.0` beside the artifacts, not here -- this file ships in
  the sdist whose hash they record.
* `git diff --check`: clean. The 75 existing tags are unchanged and identical to
  the remote's.

## Still open

Nothing is open. What remains is stated, each with its ledger entry
(`ROADMAP.md`):

* **Future work** [FUT-001]: a resumable replay, targeted at v4.1, with its
  interim behaviour -- a replay restarts deterministically, and a backtest of the
  same dataset produces the same fills and resumes byte for byte -- and its
  acceptance criteria.
* **Known limitations**: per-order memory (PRF-011), the one-asset path's cost
  (PRF-012), the measured operating envelope (LIM-006), a strategy configuration
  persisted as JSON (LIM-004), certified identities per host class (LIM-005),
  CPython 3.12 the only interpreter tested (LIM-007, target v4.1),
  time-zone database and float-second instants (DAT-007, DAT-008), persisted
  enum names (PER-004), and the release ADRs' limitations (LIM-001 to LIM-003).

---

# [3.13.0] - 2026-10-10

**The final pre-v4 release: American options and a volatility term structure,
the cheapest split of an order across venues, an urgency estimated rather than
assumed and icebergs that do not repeat themselves, a rerun that says whether it
reproduced and where it did not, cron timers, an exact liquidation price,
checkpoints that no longer grow with a run's orders — and the freeze: one name
for one contract across the public API, the API and every persisted name
recorded as data and held by tests, and a certificate of what the build was
checked to do.**

v3.10 made the canonical path correct, v3.11 gave it what a strategy needs and
v3.12 hardened it. v3.13 closes every item the ledger
(`docs/audit/PRE_V4_COMPLETION_LEDGER.yaml`) assigned to it, and the four it had
assigned to v4 — the shared names, the public API manifest, the persisted names
and release certification — so that nothing required is left for later. A
fresh audit of the whole tree found twenty-three more things, among them two
capabilities three ADRs had deferred and the ledger had never recorded; each is
fixed, implemented, replaced or stated here, and none is deferred. ADR-0048 records the
decisions. Ledger IDs are given in brackets.

A run configured as in 3.12 behaves as in 3.12 — every new capability is off
until it is asked for — and every payload and checkpoint chain 3.12.0 wrote is
read. What breaks is names: v3.13 renames rather than aliases, so the migration
table is long, and every row in it is checked against the public API's own diff
(`tests/regression/test_api_changes_are_in_the_changelog.py`).

## Added — options (`alphalab.options`)

* **American exercise and discrete dividends on a CRR lattice** [NUM-006,
  BDY-016]: `BinomialLattice(steps, dividends)` with `CashDividend(ex_timestamp,
  amount)`; `binomial_value`, `binomial_price` and `binomial_greeks`;
  `PricingModel.BINOMIAL_CRR`, whose `ModelAssumptions` state the step count and
  that discrete dividends are modelled (escrowed: the lattice carries the spot
  less the present value of the dividends before expiry). `MAX_STEPS` = 5,000.
  A lattice whose up-probability leaves (0, 1) is refused with how many steps
  it needs. It reproduces Hull's convergence table for an American put — 4.488,
  4.263, 4.272, 4.278, 4.283 at 5, 30, 50, 100 and 500 steps — and an American
  call on a stock paying nothing is worth exactly its European value.
* **Implied volatility through the lattice**: `implied_volatility(...,
  lattice=)` and `surface_from_chain(..., lattice=)`; the result records the
  lattice it was inverted on (`ImpliedVolatility.lattice`), and a quote below
  the lattice's zero-volatility value is refused.
* **A volatility term structure** [FEA-005, BDY-015]:
  `ExpiryInterpolation.TOTAL_VARIANCE_LINEAR` and
  `implied_vol_across_expiries(surface, strike, expiry, method=)` — at a fixed
  strike, linear in total variance; extrapolation and calendar arbitrage
  (total variance falling with expiry) are refused, not smoothed.

## Added — execution (`alphalab.execution`)

* **The optimal split** [BRK-005, OFE-024]:
  `RoutingPolicy(split_method=SplitMethod.OPTIMAL)` finds the lowest total
  all-in cost over whole increments when every venue's cost is a fixed charge
  plus a convex function of quantity — equal to brute force over every
  allocation in every randomized case the tests enumerate. A cost whose
  marginal falls is refused, and so are more than
  `MAX_SPLIT_FIXED_CHARGE_VENUES` (10) venues with a fixed charge. The greedy
  sweep stays the default, and a 3.12 policy keeps its identity.
* **An estimated urgency** [BRK-006, OFE-025]: `estimate_urgency(risk_aversion=,
  volatility=, temporary_impact=, permanent_impact=, horizon=, slices=)` returns
  an `UrgencyEstimate` — the discrete Almgren–Chriss curvature, with its inputs
  and formula recorded; a permanent impact too large for the slice length is
  refused.
* **Randomized iceberg tranches** [BRK-006, OFE-025]: `Iceberg(display_quantity,
  randomization=TrancheRandomization(spread, seed))` draws each tranche from a
  SHA-256 counter stream of the seed; the spread and seed are part of the
  configuration's identity, so a rerun shows the same tranches.
* **The shortfall a model expects** [FEA-008]: `schedule_cost(trades, *,
  volatility, temporary_impact, permanent_impact, fixed_cost, horizon)` returns a
  `ScheduleCost` — the Almgren–Chriss expectation and variance of a schedule's
  shortfall from arrival, `E = γX²/2 + εΣ|n| + (η̃/τ)Σn²` and `V = σ²τΣx²`;
  `UrgencyEstimate.cost(quantity, fixed_cost=)` costs the estimate's own
  schedule, matching the paper's closed forms; and `shortfall_against_model`
  reads a measured shortfall from arrival (trading and explicit costs) beside
  it, in standard deviations (`ShortfallAgainstModel`). ADR-0044 deferred this;
  the ledger had not recorded it.

## Added — risk (`alphalab.analytics`, `alphalab.portfolio_optimizer`)

* **Exchange-rate risk** [FEA-007]: `currency_loadings(denominations,
  reporting_currency, as_of=)` loads each asset on `FX:<code>` by its
  denomination (`EXCHANGE_RATE_FACTOR_PREFIX`), and `factor_risk(weights,
  covariance)` divides a factor-model covariance's volatility among its factors
  and each asset's specific risk (`FactorRisk`, whose `share("FX:")` is the
  exchange rates' part). The risk budget's `CURRENCY` dimension stays what it
  was — the risk of holdings denominated in a currency. ADR-0043 deferred this;
  the ledger had not recorded it.
* **A box uncertainty set on a book that may short** [FEA-009]:
  `RobustMeanVariance` with a `BoxUncertainty` was refused unless every weight
  was bounded below by zero. Its counterpart, `μ̂'w − δ'|w|`, is now solved by
  the `LinearCosts` orthant method with the held weights at zero; an asset too
  uncertain to hold either way is held at exactly zero and named among the
  binding constraints. A long-only book is solved as before.
* **A factor model is a covariance, stated by its structure** [PRF-013]:
  `FactorStructure.of(loadings, factor_covariance, specific_variances)` builds
  it in O(n k²) and holds nothing O(n²). `ConstructionProblem` takes it as its
  covariance, and `euler_decomposition` and `factor_risk` take it too,
  decomposing through its factors. The dense values are written out only for a
  method that reads them — risk parity, a universe under
  `FACTOR_STRUCTURED_MINIMUM_ASSETS`, a structure that cannot establish
  definiteness by itself, a program the structured method does not certify —
  once per construction, and the result is still the problem's as stated. A
  structure has its own identity (`FactorStructure.covariance_id`, under
  `FACTOR_STRUCTURE_SCHEME`), and `matrix()` writes it out as exactly the
  matrix `CovarianceMatrix.factor_model` builds, identity included. At 10,000
  assets it takes 0.12 s and 6 MB to state and 1.85 s to construct over
  (budget, long-only, a 5% cap); written out, 4,000 assets took 29 s and 1.3 GB
  before the first step.

## Added — reproducibility (`alphalab.lifecycle`)

* **A rerun harness** [REP-003, OFE-020]: `rerun_from_manifest(manifest, run, *,
  dataset, fingerprint, engine, build, original=)` returns a `RerunReport`. The
  inputs are checked first — another dataset, strategy, engine or build is
  `INPUTS_DIFFER`, and nothing runs — then the rerun is `REPRODUCED` or
  `DIVERGED`, and given the original result a divergence is located: the first
  `RERUN_DIFFERENCE_LIMIT` (10) paths at which the two runs' records differ.
* **A lock-file reader** [OFE-019]: `read_lock_file(text, lock_format, *,
  exclude=)` with `LockFormat.PIP_COMPILE`, `REQUIREMENTS`, `UV_LOCK` and
  `POETRY_LOCK`. A manifest says what the lock says: an exact closure only when
  the lock is one, an artifact digest only where the lock names one artifact; a
  range, a URL, a VCS or path source and one distribution at two versions are
  refused.

## Added — scheduling and crypto

* **Cron timers** [DAT-006]: `scheduler.CronSchedule(expression, zone)` —
  five fields, ranges, steps, lists and month and weekday names, read on a
  stated IANA zone's wall clock — `cron_timer` and `CRON_SEARCH_DAYS`. Two rules
  every implementation must choose are stated: Vixie cron's for combining the
  two day fields, and for daylight saving that a minute that does not exist
  does not fire and a repeated minute fires once, at its first occurrence. An
  expression that can never fire is refused, and so is a shorthand such as
  `@daily`, with the five fields it stands for.
* `crypto.MaintenanceBasis` — see the liquidation price below.

## Added — the freeze (`docs/api`, `docs/audit`)

* **The public API as data** [API-002]: `docs/api/public_api.json` records
  every exported name of 44 packages — 2,470 — with what it is bound to: its
  defining module and signature, a dataclass's fields, an enum's members.
  `docs/api/generate_public_api.py` writes it, `docs/api/PUBLIC_API.md`
  explains it, and `tests/regression/test_public_api_manifest.py` fails on any
  export added, removed or rebound, on a manifest of another release, and on a
  name two packages export as different objects without a recorded reason.
  Each release's manifest is kept in `docs/api/history/`.
* **Every API change named in the CHANGELOG** [DOC-006]: a name removed or
  changed since the previous release's manifest must appear in this file's
  section for the release.
* **Persisted names pinned** [PER-004]: a plain enum is written
  `ClassName.MEMBER`, so its class and member names are part of the format.
  `tests/regression/test_persisted_enum_names.py` pins every enum a decoder
  reads (14 by name, 9 by value) and the class names that tag every persisted
  event log (9 tables); `docs/STATE_MODEL.md` states the rule. The payloads
  3.12.0 wrote, and a checkpoint chain, are frozen in
  `tests/fixtures/snapshots/v3.12.0`.
* **Release certification** [FEA-006]: `docs/audit/scripts/certify_release.py`
  writes `docs/audit/release_certification.json` and its rendering,
  `RELEASE_CERTIFICATION.md`: eleven checks of determinism (one process, fresh
  interpreters under two hash seeds, a six-digit ambient decimal context),
  parity (backtest, replay and paper; live orders), reproducibility (a rerun
  from the manifest, a stop-and-continue, every golden payload), published
  numerical references (Hull's Black–Scholes–Merton example and American-put
  table, normal-distribution values, a NIST NumAcc-style series) and the public
  API. CI runs it with `--check`, which also fails when a check's evidence moves.

## Changed — one name, one contract [API-001]

At 3.12.0, 52 names were exported by two or more packages as different
objects. Some were deliberate pairs; others were not — the multi-broker
connector reused the broker boundary's event and error names for classes with
other fields, two packages exported `validate_intent` with different rules for
the same `Intent`, and two `calculate_volatility` functions computed one thing
with different keywords and checks. 31 remain, each a different contract the
name is right for in both places, with its reason in the manifest. The rest:

* **The connector's names say what they are**: `BrokerConnectorEvent`,
  `RegisteredBrokerConnected`, `RegisteredBrokerDisconnected`,
  `RegisteredBrokerHeartbeat`, `RoutedOrderSubmitted`, `RoutedOrderCancelled`,
  `RoutedOrderFilled`, `RoutedExecutionReceived`,
  `BrokerConnectorValidationError`, `BrokerConnectorStateError`,
  `BrokerConnectorAdapter`, `open_routed_orders`, `validate_routed_execution`,
  `validate_routed_submission`; its annotations (`BrokerConnectorState`) name
  them. The modules `brokers.account`, `.execution`, `.order` and `.position`,
  which re-exported canonical types under historical names, are removed.
* `strategy.LifecycleState` → `strategy.StrategyStatus` (the lifecycle
  registry's `LifecycleState` keeps its name); persisted, so pipeline schema
  6 → 7 rewrites it. `StrategyState.status` is annotated with it.
* `scheduler.TradingSession` → `scheduler.ScheduledSession` (`runtime`'s
  `TradingSession` is a session driver); `SchedulerState.active_sessions` and
  `scheduler.active_sessions` hold and return it.
* `ml.Split` → `ml.TrainTestSplit`; `factor_library.Delisting` →
  `factor_library.DelistingReturn`, which `forward_returns`,
  `ForwardReturnPanel`, `delisting_set_id`, `factor_decay` and
  `research.signal_horizons` now name.
* **One intent check**: `strategy.validate_intent` holds both packages' rules —
  a strategy and an instrument, an `IntentKind`, a finite `Decimal` target, a
  finite strength in [0, 1], a finite non-negative timestamp, `OrderTerms` —
  and allocation calls it; `allocation.validate_intent` is removed. A NaN
  strength is refused as `InvalidIntentError` where the strategy runtime let
  `decimal.InvalidOperation` escape, and a non-finite target is refused where
  the strategy emits it rather than only at allocation.
* **One drawdown**: `research.calculate_max_drawdown` and
  `portfolio_optimizer.calculate_max_drawdown` are both
  `common.statistics.compounded_max_drawdown`, which refuses a NaN or infinite
  return (`AlphaLabValidationError`) instead of returning whatever the loop
  made of it. `portfolio_optimizer.calculate_volatility` is removed: it was the
  research metric with another keyword, no check and another rounding order.
* **One clock protocol**: `common.time.ClockProtocol`, exported by `scheduler`
  and `strategy` (`StrategyContext.clock`).

## Changed — the liquidation price [NUM-014]

`crypto.compute_liquidation_price(entry_price, side, leverage,
maintenance_margin_rate, *, basis, quantity, fees, funding)` solves the
isolated-margin equation exactly: equity — the posted margin, the move, the
funding, less the fees — equals maintenance charged on the notional `basis`
names, `MaintenanceBasis.ENTRY_NOTIONAL` or `MARK_NOTIONAL`. Until v3.13 it
returned the entry-notional figure for every venue as "the standard simplified
formula", ignored fees and funding, and divided in the caller's decimal context.
It now runs in the accounting context, returns `None` for a long that no fall
in price can liquidate, and refuses a position already at its maintenance
margin when it opens. A venue's tiered rates, smoothed mark, insurance fund and
auto-deleveraging stay the venue's.

## Changed — persistence and scale

* **Checkpoints no longer grow with a run's orders** [PRF-011]: a segment wrote
  the order book, the completed orders and the execution reports by order
  whole — about a kilobyte per order the run had ever placed, in every
  segment. It now writes the entries added or replaced since the checkpoint
  before it, and a reader merges them by key, checking each map's size
  (`runtime.CheckpointMark.entries`; checkpoint schema 2). Two thousand
  records with an order each, checkpointed every 500: the fourth segment was
  6.39 MB and is 5.01 MB, and the segments are now flat across the run. A mark
  rebuilt from its digest and ends alone writes those maps whole, as 3.12 did;
  a 3.12 chain is read.
* **A qualified enum name is read only under its own class** [PER-007]: the
  broker codec discarded the qualifier of `"ConnectionStatus.CONNECTED"`
  unread, so `"OrderStatus.CONNECTED"` decoded as a connection status.
* The durability tables in `docs/ARCHITECTURE.md`, `docs/STATE_MODEL.md` and
  `nowandfuture.md` state the current schema versions, and a test holds them
  to the constants [DOC-005].

## Changed — the v1 portfolio optimizer [RSK-007, OPT-001]

* **`RiskConstraints` states only what is checked**: it carried six limits, each
  defaulting to `1.0`, and `validate_risk_constraints` checked three — nothing
  read `max_tracking_error`, `max_leverage` or `max_concentration`, and nothing
  wrote or read `PortfolioEngineState.risk_limits`. It is now
  `RiskConstraints(max_drawdown_limit, max_volatility_limit, max_turnover)`,
  each required and refused unless a finite number at least zero; the three
  unchecked limits and the dead state map are removed. Leverage and
  concentration are limits inside a construction
  (`ConstraintSet.max_gross_exposure`, `max_abs_weight`).
* **No constraint nobody configured**: `PortfolioEngine.optimize` clipped a
  portfolio with no configured constraints by the defaults of
  `WeightConstraints()` — long only, no weight above one — so the
  minimum-variance portfolio of two correlated assets, `(1.333, −0.333)`, was
  recorded under `MINIMUM_VARIANCE` as `(1.0, 0.0)`. It now applies the
  constraints configured for the portfolio, and only those.

## Removed

* `ScheduleType.BAR_BOUNDARY` [DAT-006]: declared and never implemented. A
  bar's arrival is the event (`on_bar`), and a timer restating where a bar's
  boundary falls could only disagree with the data. `Timer.cron_expression`,
  a string nothing parsed, is `Timer.cron`, a `CronSchedule`.
* The connector's aliases and their modules, `portfolio_optimizer.calculate_volatility`
  and `allocation.validate_intent` — above [API-001].

## Changed — performance [PRF-011, PRF-012]

Measured side by side on one machine, five interleaved rounds of 3.9.0, 3.11.0,
3.12.0 and the 3.13 tree, each benchmark's own timing (medians; each ratio
taken within a round, range in brackets). The changes made after the
measurement — construction's box path and its factor structures, the risk
model's and the execution analytics' new functions, a covariance's bulk checks,
the v1 optimizer — are on none of these four paths.

| Benchmark | 3.9.0 | 3.11.0 | 3.12.0 | 3.13.0 | 3.13 ÷ 3.9 | 3.13 ÷ 3.11 | 3.13 ÷ 3.12 |
|---|---|---|---|---|---|---|---|
| OMS, 100k order lifecycles | 13.23 s | 10.80 s | 10.37 s | 10.67 s | 0.81x (0.72–0.83) | 0.99x (0.95–1.03) | 1.03x (0.98–1.05) |
| Backtest, 4k records | 3.49 s | 3.73 s | 4.03 s | 4.05 s | 1.14x (1.12–1.24) | 1.06x (1.02–1.15) | 0.98x (0.94–1.06) |
| Replay, 4k records | 3.89 s | 3.98 s | 4.32 s | 4.42 s | 1.15x (1.05–1.19) | 1.11x (1.04–1.14) | 1.00x (0.97–1.08) |
| Execution pipeline, 4k events | 3.46 s | 3.59 s | 3.71 s | 3.72 s | 1.07x (1.04–1.17) | 1.03x (1.00–1.13) | 1.02x (0.94–1.08) |
| Portfolio engine, fills per second | 20.4k | 12.7k | 12.7k | 12.7k | 1.61x slower (1.58–1.67) | 1.01x slower (0.96–1.06) | 1.01x slower (0.98–1.03) |

v3.13 adds nothing measurable to 3.12: every median against it lies between
0.98x and 1.03x, and every range spans 1.0. The budget PRF-006 states — the OMS
within 1.1x of 3.9, the one-asset paths within 1.25x, the portfolio
micro-benchmark within 2.0x — holds in every round; the backtest's worst round,
1.24x, is the closest it comes. Checkpoint segments are flat across a run
(PRF-011, above).

Building a `CovarianceMatrix` now checks finiteness and symmetry in bulk, row by
row, and walks a matrix cell by cell only to name the first cell that is wrong.
Writing a factor model out — which computes `B F B'` once to build and once to
check, now that a `FactorStructure` no longer holds its dense rows — costs what
it did in 3.12: 1.45 s against 1.40 s at 1,000 assets and 5.96 s against 6.19 s
at 2,000 (best of two, one machine). `FactorStructure.implied` and `rows()`
write the matrix out on each read.

## Migrating from 3.12

| If you… | Now… |
|---|---|
| imported `brokers.BrokerEvent`, `BrokerConnected`, `BrokerDisconnected` or `Heartbeat` | import `BrokerConnectorEvent`, `RegisteredBrokerConnected`, `RegisteredBrokerDisconnected` or `RegisteredBrokerHeartbeat` |
| imported `brokers.OrderSubmitted`, `OrderCancelled`, `OrderFilled` or `ExecutionReceived` | import `RoutedOrderSubmitted`, `RoutedOrderCancelled`, `RoutedOrderFilled` or `RoutedExecutionReceived` |
| caught `brokers.BrokerValidationError` or `InvalidBrokerStateError` | catch `BrokerConnectorValidationError` or `BrokerConnectorStateError` |
| subclassed `brokers.BrokerAdapter` | subclass `BrokerConnectorAdapter` |
| called `brokers.open_orders`, `validate_execution` or `validate_order_submission` | call `open_routed_orders`, `validate_routed_execution` or `validate_routed_submission` |
| imported `brokers.AccountSnapshot`, `PositionSnapshot`, `ExecutionReport`, `OrderStatus` or `AssetClass`, or a `brokers.account`/`.execution`/`.order`/`.position` module | import the canonical `broker.BrokerAccount`, `BrokerPosition`, `BrokerExecution`, `BrokerOrderStatus`, or `core.enums.AssetType` |
| read `BrokerConnectorState` fields typed with the old event names | read the same fields; they hold the renamed classes |
| imported `strategy.LifecycleState` | import `strategy.StrategyStatus`; read `StrategyState.status` as one |
| matched a persisted strategy status `"LifecycleState.RUNNING"` in a payload you parse yourself | expect `"StrategyStatus.RUNNING"`; a 3.12 payload read through `from_primitives` is rewritten for you |
| imported `scheduler.TradingSession` | import `ScheduledSession`; `SchedulerState.active_sessions` and `active_sessions()` hold it |
| imported `ml.Split` | import `TrainTestSplit` |
| imported `factor_library.Delisting` | import `DelistingReturn` (`forward_returns`, `ForwardReturnPanel`, `delisting_set_id`, `factor_decay` and `research.signal_horizons` take it) |
| called `allocation.validate_intent` | call `strategy.validate_intent`, and catch `InvalidIntentError` |
| emitted an intent with a non-finite target or strength, a NaN timestamp or a kind that is not an `IntentKind` | expect the strategy runtime to refuse it and fail the strategy, where only allocation refused some of them |
| called `portfolio_optimizer.calculate_volatility(returns, periods=)` | call `research.calculate_volatility(returns, periods_per_year)` or `analytics.annualized_volatility` |
| passed NaN or infinite returns to `research.calculate_max_drawdown` or `portfolio_optimizer.calculate_max_drawdown` | clean them first: they are refused |
| implemented `strategy.ClockProtocol` or `scheduler.ClockProtocol` | nothing: both are `common.time.ClockProtocol`, with the same `now()`; `StrategyContext.clock` is typed with it |
| called `crypto.compute_liquidation_price(entry, side, leverage, rate)` | pass `basis=`, `quantity=`, `fees=` and `funding=`, and handle `None` |
| built a `Timer(..., cron_expression=)` or used `ScheduleType.BAR_BOUNDARY` | build a cron timer with `cron_timer(timer_id, CronSchedule(expression, zone), after)`; react to bars in `on_bar` |
| matched `ScheduleType` exhaustively | drop `BAR_BOUNDARY`; `CRON` timers now register |
| matched `PricingModel` exhaustively, or built `ModelAssumptions`, `ImpliedVolatility` or called `implied_volatility` / `surface_from_chain` positionally | handle `BINOMIAL_CRR`; the new fields and the `lattice` keyword default to the Black–Scholes behaviour |
| built `RoutingPolicy` or `Iceberg` positionally | nothing: `split_method` and `randomization` are new trailing fields with 3.12's behaviour as their defaults |
| built a `runtime.CheckpointMark` yourself, from a stored digest and ends | nothing: its new `entries` default to none, and the next segment writes the per-order maps whole |
| read a checkpoint chain with your own code | read `maps` before the run: a segment's `oms.orders`, `oms.completed_orders` and `execution.reports` hold changes only when its `whole` is false |
| read a 3.12 snapshot or checkpoint chain | nothing: pipeline 6 → 7 and checkpoint 1 → 2 are read |
| built `portfolio_optimizer.RiskConstraints()` from its defaults, or set `max_tracking_error`, `max_leverage` or `max_concentration` | state `max_drawdown_limit`, `max_volatility_limit` and `max_turnover`; constrain leverage and concentration inside a construction (`ConstraintSet.max_gross_exposure`, `max_abs_weight`) |
| read `PortfolioEngineState.risk_limits` | nothing: nothing ever wrote it, and it is removed |
| relied on `PortfolioEngine.optimize` clipping a portfolio with no configured constraints | configure them: `apply_constraints(state, portfolio_id, WeightConstraints(), ts)` clips as before |
| caught the refusal of a `BoxUncertainty` on a book that may short | nothing: it is solved |
| passed a `CovarianceMatrix` to `ConstructionProblem`, `euler_decomposition` or `factor_risk` | nothing: each also takes a `FactorStructure`, which a large universe should state its factor model as |
| read a matrix's own attributes (`values`, `factors`) from `ConstructionProblem.covariance` | narrow it first (`isinstance(..., CovarianceMatrix)`): it may be a `FactorStructure`, whose dense matrix `matrix()` writes out |
| read `FactorStructure.implied` or `rows()` more than once | keep what one read returns: each read writes `B F B' + D` out again |

## Found during this release

* **PER-007** (shipped since 2.16): the broker codec read any qualified enum
  name by its member alone. Fixed; pinned.
* **NUM-014** (shipped since 1.38): the liquidation price assumed entry-notional
  maintenance for every venue, ignored fees and funding, and depended on the
  caller's decimal context. Replaced.
* **PRF-011** (shipped in 3.12.0): checkpoint segments carried every order the
  run had placed. Fixed; the in-memory per-order state is stated below.
* **DOC-005** (shipped): the durability tables in three current-state documents
  gave schema versions from as long ago as 2.x — eight of ten stale in each.
  Corrected and held to the code by a test.
* **DOC-007** (stale since 2.16): `portfolio/valuation.py` said the rate source
  "has not arrived"; 2.16 delivered it. Corrected.
* **BND-005** (shipped since 2.5): importing the research path loaded the
  market-data transports — `socket`, `ssl`, `http.client` — because one module
  imported a wire record through the transports' package. Nothing connected;
  the import moved, and a fresh-interpreter test pins it.
* **TST-015** (a gap of method, since the pre-v4 audit): the audit inventoried
  ROADMAP's boundaries and optional list, not the "Known limitations" and
  "DEFERRED" lists ADR-0042, ADR-0043 and ADR-0044 carry. Of their 52 items, 23
  had no ledger entry: two deferred capabilities, now implemented (FEA-007,
  FEA-008), and 21 limitations — one now lifted (FEA-009), one hiding a defect
  (RSK-007, whose classification found OPT-001), the rest kept with their
  reasons (LIM-001, LIM-002, LIM-003). A test now holds every ADR's limitations
  and deferrals to closed ledger entries.
* **PRF-012** (shipped in 3.12.0): classified — below.
* **PRF-013** (shipped in 3.12.0): v3.12 published construction at 10,000
  assets in 1.6 s — the solver's time, measured through its internal entry
  point. Through the public API a factor model had first to be written out as
  a dense `CovarianceMatrix`, O(n²) in time and memory, and construction's
  diagnostics decomposed risk over it, O(n²) again. Replaced: the structure is
  the covariance (above).
* **DOC-008** (stale since 3.10): `nowandfuture.md`'s identity table gave the
  version as 3.9.0 at 3.12.0; its release history did not render its last two
  rows; it listed delivered items as planned. `docs/ARCHITECTURE.md`'s
  Implementation Status called three rows "deliberately deferred" that 3.11 to
  3.13 delivered, and the release checklist named 3.12's counts and none of the
  API manifest or the certificate. Five design documents still drew the Strategy
  Studio and the Workbench, gone since 3.11; three said the broker connector
  exports historical names this release removed; and a frozen invariant gave
  `portfolio_optimizer`'s import edges without the one 3.11 added. Corrected; every document that states the
  version is held to the package's, and no current-state document may call
  anything deferred while the ledger defers nothing, each by a test.
* **BND-006**: the WebSocket client's two stated omissions, `permessage-deflate`
  and the server side, are recorded as kept; a frame that sets a reserved bit is
  refused, which is what makes the first safe.
* **TST-016** (v3.13's own rules): the defect-injection harness found seven
  that no test pinned — a rerun over other bytes under the recorded version, or
  on another engine source; the rerun's limit of ten differences; fees in the
  mark-notional liquidation price; and checkpoint segments over an order entry
  replaced, lost or reordered since the last link. Each is pinned now.
* **REP-004** (the certificate's, this release; the line endings', since
  3.11): the release certificate names the engine source it certified, and
  `--check` compared what the build computes, not which build it is — at the
  release candidate the committed certificate named the source as it stood
  before two commits that changed only docstrings, and every gate passed.
  `--check` now also fails on a certificate of other engine source, naming
  both digests. And the digest is over bytes, so a checkout whose line
  endings Git rewrote (as Git for Windows does by default) was other engine
  source, to the certificate and to a rerun from a manifest:
  `.gitattributes` now checks every Python file out with LF. Both are held
  by tests; the defect-injection harness leaves out the one that compares
  digests, which every mutation of the engine changes by construction.
* **DOC-006** and **TST-014** (gaps of method): nothing checked that a release's
  migration table named every changed API, or that the tests the ledger cites
  exist — 3.12 found both by hand. Both are tests now; the second caught two
  ledger references this release's own rename had broken, the moment it ran.
* **Introduced and caught within this release**: the scheduler's session was
  first renamed `SessionWindow`, the calendar's name — a new collision, caught
  by the shared-name inventory before the manifest existed to catch it; it is
  `ScheduledSession`. The certification's first run reported a determinism
  failure that was the check's own: it built the caller's configuration under
  the hostile decimal context, so the engine was given other numbers. The check
  now holds the engine's arithmetic, not the caller's. The release gates caught
  three more: the state-scaling test still listed the `risk_limits` map RSK-007
  removed; two tests read a matrix's own attributes from a construction's
  covariance, which strict mypy refused once the field could hold a structure;
  and the committed certificate still recorded the API before the structure
  joined it, which the defect-injection harness refused to start on — an
  unmutated tree that fails means no detection does.

## Snapshot schemas

Pipeline 6 → 7 (the strategy status's class name); checkpoint 1 → 2 (per-order
state by its changes). Every older payload is read; the eleven payloads, the
run store and a checkpoint chain 3.12.0 wrote are frozen in
`tests/fixtures/snapshots/v3.12.0` and read by
`tests/regression/test_schema_upgrades_v3_12.py` and
`tests/regression/test_checkpoints.py`, the first held to upgrading exactly the
status's name and nothing else.

## Tests, CI and tooling

9,041 tests pass under `-W error` — 4,806 unit, 649 integration and 3,586
regression, none skipped (3.12.0: 8,583). The release's own tooling is
in the repository beside 3.12's: `docs/audit/scripts/stress_v3_13.py` re-runs
v3.12's 10,000-asset, 1,000-strategy and 100-venue scenarios and measures what
v3.13 added — per-order memory, checkpoint segments, the lattice at its
ceiling, the optimal split at its ceiling, a factor model written out and
stated by its structure, the long-short box set and the longest cron search;
`docs/audit/scripts/mutation_v3_13.py` runs v3.12's 126 mutations and 58 of
v3.13's own behaviour against the whole suite. Its first run, over the first
56, caught 49; the seven that survived were rules no test pinned, each pinned
now [TST-016]. On the release tree it catches 183 of the 184; X17, v3.12's
equivalent mutant, survives as it must (master audit, section W.5).
CI runs `certify_release.py --check`. New regression tests hold the API
manifest and the CHANGELOG to the API's diff, every persisted enum name, every
test the ledger cites, every ADR limitation against the ledger, the version
every current-state document states, and the claim that nothing is left for
later; `benchmarks/benchmark_construction_scaling.py` also judges construction
over a factor structure (4,000 assets over 1,000, ceiling 10x).

## Examples

All sixty-nine examples run as a release gate under `-W error`, four of them
new: `66` prices American options on the lattice against Hull's table; `67`
compares the greedy sweep with the optimal split, estimates an urgency and
draws reproducible iceberg tranches; `68` reruns a run from its manifest —
reproduced, diverged with the paths at which the records part, and refused for
other inputs; `69` schedules cron timers across daylight saving. 65 print
byte-identical output under two hash seeds; the other four (`12`, `13`, `45`,
`48`) differ only in a random run or order id, a process id or CPU time, as in
3.12.

Compared with 3.12.0's output, 56 of the 65 examples both releases have print
what they printed. Nine differ: `12`, `13`, `45` and `48` only as between any
two runs; `15` and `46` only in the engine version they print; `47` and `55`
in result and manifest identities — a pipeline snapshot names the strategy
status's class `StrategyStatus` now (pipeline schema 7), which a result's
identity renders, and a manifest records the engine's source; and `38` prints
the liquidation price for each maintenance basis, with the position's fees and
funding (48,345.00 on the entry notional and 48,286.43 on the mark for a 5x
long, where 3.12 printed 48,300.000 for every venue) [NUM-014]. With identities
masked, no other price, quantity, P&L or statistic moved.

## Still open

Nothing is assigned to a later release. What remains is stated as a limitation
or a boundary, each with its reason (ADR-0048, `ROADMAP.md`):

* **Per-order memory** [PRF-011]: the order book, execution reports by order and
  a live session's routed and settled orders hold an entry for every order a
  run placed — exactly-once handling of a venue's late or repeated report needs
  the order it names. Retention bounds the logs, not these; checkpoints no
  longer pay for them.
* **Other hosts**: certified identities are SHA-256 digests of what the engine
  writes; a host whose `libm` rounds `exp` or `log` differently in the last bit
  can produce another analytics float. `certify_release.py --check` on that host
  says which.

* **The one-asset paths against 3.11** [PRF-012, an explicit limitation]: a
  backtest 1.06x, a replay 1.11x, the pipeline 1.03x. Profiling a 2,000-record
  backtest (median of three) found 2.6% more calls and no function accounting
  for more than about 0.6% of the run: the difference is the per-record checks
  of the capabilities v3.12 put on the one canonical path — the subscription
  index, retention, the session-close, classification and strategy-ceiling
  checks — and the state that carries their fields, which a run pays whether or
  not it configures them. Removing them would take a second path per
  configuration, which the architecture refuses. (The largest single entry,
  `OrderId.__hash__`, is the garbage collector's pause charged to the next
  function entered; the same code in 3.11 charged it to
  `PortfolioEngine.__post_init__`.)
* **The limitations the release ADRs state** [LIM-001, LIM-002, LIM-003]: each
  re-read against the code and kept with its reason — among them that maximum
  diversification takes no turnover limit or volatility cap, that risk parity's
  budgets are exact and long-only, and that a VWAP assumes volume uniform within
  a profile interval it covers in part.

---


# [3.12.0] - 2026-10-04

**The third pre-v4 release: numerical methods right at the edges of their
range, durable state that is durable and restores what was captured, costs
that follow the work at 10,000 assets, 1,000 strategies and 100 venues, and
the capabilities the audit deferred here — calendars inside simulation,
strategy capital ceilings, classification limits, external information on the
execution path, an evidence store, multi-account reconciliation, declared
trade prints and trainable sequence models.**

v3.10 made the canonical path correct and v3.11 gave it what a strategy needs.
v3.12 hardens it. Every item the ledger (`docs/audit/PRE_V4_COMPLETION_LEDGER.yaml`)
assigns to v3.12 is closed here, each pinned by the tests its entry names, and
two packages leave the library: `plugins`, whose `execute()` was a
placeholder, and `optimizer`, a second parameter search beside the research
authority's — with the reporting dashboards. Building, stressing and auditing
it found five defects, all fixed here: four had shipped (PER-006, DAT-009,
ANA-006 and PRF-010) and one was introduced and caught within this release
(PRF-009); and two gaps of method, both closed — five rules no test pinned
(TST-013) and current-state documents that still described removed packages
(DOC-004). ADR-0047 records the decisions. Ledger IDs are given in brackets.

A run configured as in 3.11 behaves as in 3.11: ceilings, classification
limits, calendars and retention are all off until declared, and every payload
3.11.0 wrote is read. What breaks is listed in the migration table.

## Added — the execution path (`alphalab.runtime`, `alphalab.allocation`, `alphalab.risk`, `alphalab.instrument`)

* **Exchange calendars inside simulation** [EXE-010]:
  `ExecutionPipelineConfig.calendars` (`runtime.VenueCalendars`, keyed by the
  instrument's exchange). A simulated DAY order with no `expire_at` expires at
  its trading day's *last* close (`MarketCalendar.day_order_expiry`), not at
  `next_close` — the end of the morning window on a market with a lunch break.
  Without a calendar the 3.11 refusal stands.
* **Per-strategy capital ceilings** [OFE-003]:
  `CapitalBudget.enforce_strategy_budgets` (default off). Each strategy's
  deployed capital at cost plus what its working orders reserve
  (`allocation.ceilings.StrategyCapital`); reductions are free; a breach is
  refused on the record with plain amounts.
* **Classification along any dimension, and limits on its buckets**
  [OFE-001]: `instrument.classify_dimension` / `classify_dimensions` with the
  sector's provenance rules, `dimension_history`, `label_as_of`, and
  `InstrumentRegistry.label_of` / `bucket_members`;
  `risk.ClassificationLimit(dimension, max_gross, max_share, label,
  refuse_unclassified)` on `RiskLimits.classification` — gross or share of NAV,
  a labelled bucket overriding its dimension, working orders counted,
  reduce-only.
* **External information on the execution path** [OFE-009]: an
  `ObservationReceived` reaches strategies subscribed to `"observations"` or
  `"observations:<subject>"` that define `on_observation`, at the instant it
  became knowable — `ExecutionPipeline.process_observation`,
  `RunEngine.deliver_observation`, `BacktestEngine.run(observations=)` —
  and its orders rest to the next market event.
* **Retention and incremental checkpoints** [PRF-004]: `RetentionPolicy`
  bounds the market history, steps, audit events and results a run keeps; a
  history request beyond the window is refused (`HistoryNotRetainedError`),
  never answered short. `runtime.checkpoint`: a base capture, then segments of
  what each log appended, chained by digest; a broken chain is refused on read.

## Added — research, data and models

* **Streaming observations and adjusted fundamentals** [OFE-011]:
  `alt_data.ObservationStream`, `adjusted_for_share_changes`,
  `converted_fundamental`, `DeliverySchedule`.
* **Declared trade prints** [FEA-004, BDY-018]: `data.TradeColumns` and
  `declare_trade_schema` — a print is read only from the columns the caller
  names, deduplicated by the venue's trade identifier, with its aggressor side
  from declared codes (`TradeAggressor`). `Trade.trade_id` / `aggressor`,
  `Tick.aggressor`. Depth stays out.
* **Backpropagation through time and attention** [SCF-004]: `lstm_backward`,
  `LSTMRegressor` / `train_lstm`; `scaled_dot_product_attention_backward` and a
  trainable `SelfAttentionLayer` — every gradient checked against central
  differences.
* **A health window** [OFE-017]: `lifecycle.evaluate_health_window`.
* **A durable evidence store** [OFE-016, BDY-008]: `model_registry.EvidenceStore`
  (`file_evidence_store`, `memory_evidence_store`) files manifests,
  fingerprints and reports under their own identities on the content-addressed
  artifact store.
* **Multi-account reconciliation** [BRK-004, OFE-023]:
  `lifecycle.reconcile_accounts` — orders and fills per account, positions and
  cash in total with each account's share named; a fifteenth mismatch class,
  `ACCOUNT_ASSIGNMENT_MISMATCH`; undeclared orders listed in
  `StateReconciliation.unassigned`, never placed by inference.
* **Factor-structured construction** [PRF-005]: a covariance from
  `factor_model` carries its `FactorStructure`, and construction solves it in
  O(n k²) per step (`portfolio_optimizer.solve_factor_quadratic_program`),
  certified by the dense solver's own criteria. 800 assets: 134.6 s dense,
  0.14 s structured; 10,000 assets: 1.61 s (CPU, the solve alone).
* **Session timers** [SCF-003]: `scheduler.session_timer`,
  `next_session_boundary`, `is_session_boundary` — `SESSION_OPEN` and
  `SESSION_CLOSE` over a `MarketCalendar`.
* `BacktestResult.valuation_in(currency, rates)` [API-004];
  `common.time.instant_resolution` [DAT-008]; `persistence.fsync_directory` and
  `ensure_directory` [PER-003].

## Changed — numerics and durability

* **R² of a constant series is undefined** [NUM-003]: `LinearFit.r_squared` is
  `None`, not `0.0`.
* **The normal CDF from `erfc`** [NUM-004]: deep out-of-the-money values and
  their implied volatilities no longer underflow to zero; theta uses the
  365.25-day year the price uses, so every theta is 365/365.25 of 3.11's.
* **Least squares by Householder QR** [NUM-007]: `ml.train_linear_regression`
  refuses a design whose condition number exceeds `maximum_condition`
  (default 1e6) or whose rank is deficient, and names a zero feature.
* **Durable renames** [PER-003]: the run and artifact stores flush the
  directory after `os.replace`.
* **Duplicate intents** [ALC-004] are refused on the record, in linear time.

## Changed — the research engine is restated [RES-001]

The v1 engine annualized with 252 periods whatever the data were and scored
everything 0–100. `ResearchPayload` now states `periods_per_year` and
`risk_free_rate`; `ResearchPolicy` states every bound (no defaults);
`run_full_research(state, payload, policy, timestamp, seed)` records
`research_metrics` — measurements, with what was not measured omitted rather
than zero. Every report is restated as measurements; `ResearchScore`,
`compute_overall_score`, `overall_score` and `BiasDetected` are gone.

## Changed — one authority per capability [SCF-003]

`research.parameter_sweep(..., higher_is_better=)` is the one search count;
`research_assistant` and `cloud_research` enumerate through
`research.ParameterSpace` (`cloud_research.sweep_space` orders axes by name)
and `cloud_research.collect_sweep` reads a finished cluster sweep. A
distributed cancellation is a `JobCancelled` event in
`DistributedState.cancelled_jobs`, and an assigned job not yet running can be
cancelled. Reports write a `Decimal` as its exact text [ANA-006].

## Removed [SCF-003, OFE-013]

* `alphalab.plugins` — a plugin registry and loader whose `execute()` raised
  `NotImplementedError`: state about plugins that nothing read. Loading and
  running extensions is the host application's.
* `alphalab.optimizer` — a second parameter search, beside
  `research.parameter_sweep` and `research.walk_forward_optimize`; its
  `OptimizerState.pending_trials` grew super-linearly with the trials run
  (OFE-013), which the removal resolves rather than patches.
* The reporting package's dashboards — `Dashboard`, `DashboardCard`,
  `DashboardChart`, `DashboardSection`, `DashboardTable`, `DashboardGenerated`,
  `ReportingEngine.register_dashboard`, `dashboard_summary`,
  `validate_dashboard`, `ReportingState.dashboards` and
  `ReportingStatistics.total_dashboards_generated`: layouts for a screen, which
  is presentation. Reports and their exports stay.
* With them: `tests/unit/optimizer`, `tests/unit/plugins`,
  `tests/regression/test_optimizer_is_reproducible.py`, and the benchmarks
  `benchmark_optimizer` and `benchmark_plugins`.

## Changed — performance [PRF-009, PRF-010]

The stress program (`docs/audit/scripts/stress_v3_12.py`) found two costs that
grew faster than the work, both fixed:

* **A classification limit read its bucket's gross from the book** [PRF-009]:
  the book keeps an exact gross per limited bucket as it changes. From 400 to
  10,000 assets the cost per record grew 3.34x (366 → 1,225 µs); it now grows
  1.31x (381 → 498 µs).
* **An event reaches strategies through an index** [PRF-010]: every strategy
  cost about 0.34 µs on every record whatever it subscribed to. Ten strategies
  on one asset: 665 µs a record alone, 1,012 beside 1,000 others, 4,097 beside
  10,000 — now 667, 629 and 661.

Measured side by side on one machine, five interleaved rounds of 3.9.0, 3.11.0
and 3.12.0, each benchmark's own timing (medians; each ratio taken within a
round, range in brackets):

| Benchmark | 3.9.0 | 3.11.0 | 3.12.0 | 3.12 ÷ 3.9 | 3.12 ÷ 3.11 |
|---|---|---|---|---|---|
| OMS, 100k order lifecycles | 15.02 s | 13.25 s | 12.80 s | 0.87x (0.81–0.90) | 0.98x (0.93–1.01) |
| Backtest, 4k records | 4.30 s | 4.85 s | 4.94 s | 1.15x (1.11–1.15) | 1.03x (0.96–1.05) |
| Replay, 4k records | 4.80 s | 5.08 s | 5.39 s | 1.10x (1.05–1.16) | 1.07x (0.99–1.08) |
| Execution pipeline, 4k events | 4.45 s | 4.60 s | 4.60 s | 1.03x (1.01–1.10) | 1.00x (0.97–1.10) |
| Portfolio engine, fills per second | 16.7k | 11.3k | 11.0k | 1.51x slower (1.50–1.61) | 1.02x slower (1.00–1.06) |

The budget PRF-006 states — the OMS within 1.1x of 3.9, one-asset paths within
1.25x, the portfolio micro-benchmark within 2.0x — holds in every round.
Against 3.11 the one-asset paths cost between nothing and 7% more; profiling
found no single place the difference is spent, and the v3.13 audit classifies
it. The absolute times are not comparable with 3.11's table, which was measured
on a faster state of the machine; ratios within a round are.

## Migrating from 3.11

| If you… | Now… |
|---|---|
| called `ResearchEngine.run_full_research(state, payload, timestamp, seed)` | pass a `ResearchPolicy` (every bound stated) after the payload; read `state.metrics` instead of `state.score` |
| built a `ResearchPayload` | state `periods_per_year` and `risk_free_rate`; pass `sweep=` the search's `SweepResult` if there was one |
| called `calculate_cagr` / `calculate_volatility` / `calculate_sharpe`, `walk_forward_analysis`, `monte_carlo_simulation`, `apply_stress_tests`, `generate_diagnostics` | pass the periods, rate, windows, ruin drawdown, shocks and bounds they now require |
| read `ResearchScore`, `compute_overall_score`, `overall_score`, `BiasDetected`, or a report's scores | read `research_metrics_of(state)` and the reports' measurements |
| read `ResearchCompleted.overall_score` | read its `metric_count` and `finding_count` |
| built a `BiasReport`, `BootstrapReport`, `CapacityReport`, `MonteCarloReport`, `RegimeReport`, `RobustnessReport`, `StressReport` or `WalkForwardReport` yourself | build it from its measurement fields, or let the research functions build it |
| read `lifecycle.evidence_from_research(...)` keys | read the measurements it records (`sharpe`, `max_drawdown`, …); it needs completed research |
| read `LinearFit.r_squared` as a float | handle `None` (a constant response) |
| compared option thetas with 3.11's | expect 365/365.25 of them; deep out-of-the-money values are no longer zero |
| trained `ml.train_linear_regression` on a collinear or ill-conditioned design | remove the redundant feature, or raise `maximum_condition` knowingly |
| read cancelled jobs from `DistributedState.failed_jobs` | read `cancelled_jobs` (a `JobCancelled` event is recorded) |
| relied on `cloud_research.submit_parameter_sweep` submitting jobs in its grid's key order | expect axes sorted by name, each in its given order (`cloud_research.sweep_space` shows the space) |
| swept a value that is not a finite `bool`, `int`, `float` or `str`, or one value twice, in `cloud_research.submit_parameter_sweep` or a `research_assistant` space | pass anything else through `base_kwargs` or the evaluator; give each value once — a repeated candidate would overstate the trial count |
| treated `StrategyCandidate.parameters` values as floats | convert: they are `ParamValue` (`research.ParameterSpace` axes) |
| built `ResearchWorkflowResult` yourself | pass its `sweep` |
| parsed a report's JSON numbers as floats | read exact text for a `Decimal`; an unknown value is refused |
| matched `MismatchCategory` exhaustively | handle `ACCOUNT_ASSIGNMENT_MISMATCH` |
| relied on `CleaningPolicy`'s DROP keeping an invalid quote | it is dropped and recorded now (DAT-009) |
| imported `alphalab.optimizer` | search with `research.parameter_sweep` over a `research.ParameterSpace`, or select walk-forward with `research.walk_forward_optimize` |
| imported `alphalab.plugins` | load and run extensions in your application |
| built a `reporting.Dashboard`, called `register_dashboard` / `dashboard_summary`, or read `ReportingState.dashboards` / `ReportingStatistics.total_dashboards_generated` | build the dashboard in your application from a report's exports (`export_json`, `export_csv`, `export_markdown`); pass `ReportingStatistics` its three counts by name |
| read a 3.11 snapshot | nothing: pipeline 5→6, run 3→4, allocation 2→3 and instrument 2→3 are upgraded on read |

## Found during this release

* **PER-006** (shipped since 2.17): the allocation snapshot decoder ignored the
  budget's currency, so a restore was not what was captured. Fixed in
  allocation schema 3; checked against a payload 3.11.0 wrote.
* **DAT-009** (shipped): cleaning judged every quote consistent while
  validation refused non-positive prices, so DROP kept what REFUSE refused.
  Fixed.
* **ANA-006** (shipped): a report's JSON wrote exact money as a binary float
  and stringified unknown values. Fixed.
* **PRF-009** (introduced with OFE-001 in this release, never shipped): a
  classification limit summed its bucket for every order. Found by the stress
  run. Fixed.
* **PRF-010** (shipped since 3.11): every event asked every strategy whether it
  subscribed. Found by the stress run. Fixed.
* **DOC-004** (shipped in 3.11.0): current-state documents still described what
  3.11 had removed — `docs/EXAMPLES.md` had sections for the Strategy Studio
  and the Workbench, and `nowandfuture.md` counted 48 packages (45 at 3.11.0;
  43 now). Found by this release's documentation pass, which also caught its
  own omission: the research package's description still named the
  `ResearchScore` RES-001 removed. All corrected.
* **TST-013**: five of this release's rules had no test that pinned them —
  valuing a run in a currency other than its own, a reduction that leaves its
  bucket still over a classification limit, an evidence value refused before
  any byte is written, and the research policy's windows and ruin bound
  reaching their reports. Mutating each passed the whole suite in this
  release's defect-injection run. Each is pinned now.

## Snapshot schemas

Pipeline 5→6, run 3→4, allocation 2→3, instrument 2→3; new envelopes:
checkpoint 1, evidence 1. Every older payload is upgraded on read, and the
payloads 3.11.0 itself wrote are frozen in `tests/fixtures/snapshots/v3.11.0`
and read by `tests/regression/test_schema_upgrades_v3_11.py`.

## Tests, CI and tooling

8,583 tests pass under `-W error` — 4,578 unit, 649 integration and 3,356
regression, none skipped (3.11.0: 8,215; the removed packages took 55 with
them). The defect-injection harness is in
the repository now (`docs/audit/scripts/mutation_v3_12.py`), with the stress
program beside it (`docs/audit/scripts/stress_v3_12.py`). Its table holds 126
mutations — the 79 of 3.11 and 47 of 3.12's own behaviour — each run against
the whole suite with the clock-reading tests deselected. The first run, of
123, caught 117: five of the six that survived were rules no test pinned, now
pinned (TST-013); the sixth is equivalent (the clause it removes is implied by
the change's own validation). On the release tree all 126 ran again: 125 were
caught, and the equivalent one survives, as it must. Every benchmark
ceiling is judged by one method (`benchmarks/_stable_timing.py`) [TST-011], and
`benchmarks/benchmark_construction_scaling.py` measures structured construction
at 200, 400 and 800 assets against a growth ceiling (53 benchmarks, after the
removals took two).

## Examples

All sixty-five examples run as a release gate; 61 print byte-identical output
under two hash seeds, and the other four differ only in a random run or order
id, a process id or CPU time, as in 3.11.

Compared with 3.11.0's output, 55 print what they printed. `01_research.py` is
rewritten for the restated research engine (RES-001). Nine differ, each for a
reason above: `12`, `45` and `48` only in a random id or CPU time, as between
any two runs; `13` stores larger snapshots (the new schema fields); `15` only
in the path of the checkout it ran from and the engine version it records;
`46` only in the engine version it prints; `36` refuses its 1e-20 quote for
its vega rather than as unreachable (NUM-004); `47` and `55` have new
configuration, result and manifest identities — a run's configuration now
records its calendars, retention and classification limits, and a manifest
the engine's version. With identities masked, no price, quantity, P&L or
statistic moved; thetas print the same to four decimals. Removing `plugins`,
`optimizer` and the dashboards changed no example's output: none used them.

## Still open

v3.13.0: the final pre-v4 audit and every finding it produces. Nothing in this
release is v4 work.

---

# [3.11.0] - 2026-09-29

**The second pre-v4 release: the capabilities a strategy needs before its API is
frozen — instrument economics, corporate actions and negative prices; order
types and resting orders; target positions; complete instants; subscriptions,
lifecycle hooks and fill feedback; leak-proof research, walk-forward
optimization and multiple-testing corrections; construction that pays for
trading and answers in lots — with the application's packages moved out of the
library and the v3.10 performance cost paid back.**

v3.10 made the canonical path correct. It could still only book a fully paid
unit of one, place a market order, and hear an order delta; a multi-asset
strategy never saw a complete instant; a price had to be positive; forward
returns entered at the close the signal was computed from; and a construction
could neither pay for trading nor produce a quantity a venue accepts. Every
item the ledger (`docs/audit/PRE_V4_COMPLETION_LEDGER.yaml`) assigns to v3.11
is closed here, each pinned by the tests its entry names. Building and
auditing them found nine defects, all fixed here: seven had shipped, one was
latent and one was introduced and caught within this release. ADR-0046 records the decisions.
Ledger IDs are given in brackets.

A strategy written for 3.10 runs unchanged: a delta intent means what it
meant, a market order is still the default, an undeclared instrument is still
a fully paid unit of one, and a run whose strategies define no `on_slice` is
byte-identical. What breaks is listed in the migration table.

## Added — instruments and accounting (`alphalab.conventions`, `alphalab.portfolio`)

* **Instrument economics** [ACC-005]: `InstrumentEconomics(multiplier,
  settlement, lot, minimum_notional, allows_negative_prices)` on the
  `InstrumentRecord`, outside its identity. `SettlementModel.CASH_EQUITY` and
  `OPTION_PREMIUM` pay notional at the trade; `FUTURES_VARIATION` and
  `PERPETUAL` settle their gain or loss in cash at every mark and fill
  (`VariationSettled`, `TransactionType.VARIATION_MARGIN`). A position's market
  value is its notional exposure, its carrying value what it adds to equity.
  An undeclared future or option is refused at submission; an undeclared
  equity, crypto, FX or cash instrument is `CASH_EQUITY`. The multiplier reaches
  sizing, budgets, risk exposure and executed notional.
* **Corporate actions and cash flows** [ACC-006]: `CashFlow` (dividend,
  interest, fee, funding; signed) and `Split(ratio)`, applied through
  `apply_cash_flow` / `apply_split` on `PortfolioEngine`, `ExecutionPipeline`,
  `RunEngine` and `LiveSession`. A split keeps basis and value, scales each
  strategy's attributed position, and cancels simulated working orders in the
  asset (refused under external routing while orders work).
* **Negative prices and rebates** [ACC-007]: the market layer accepts any
  finite price as data; the price gate asks the instrument's economics
  (`allows_negative_prices`). A commission may be negative:
  `ExecutionSimulator.maker_commission_model` prices resting fills, rebates
  included, and the execution assumptions record it.

## Added — orders (`alphalab.common.order_terms`, `alphalab.oms`, `alphalab.runtime`)

* **Order terms** [EXE-003]: `OrderTerms(order_type, limit_price, stop_price,
  time_in_force, expire_at)` on `Intent.terms` (replacing
  `execution_directive`, which nothing read) through allocation, risk, the OMS
  and the venue. `TimeInForce` gains `GTD`, `OPG` and `CLS`. Allocation nets
  only equal terms. Simulation rests what cannot fill now: limits fill at the
  limit or better as makers (no spread, slippage or impact); stops trigger as
  takers; stop-limits record `triggered_at`; IOC/FOK end after one turn;
  GTD/DAY expire at `expire_at`; OPG/CLS fill at the next daily bar's open or
  close. A simulated DAY order must state `expire_at`
  (`MarketCalendar.next_close`); reading exchange calendars inside simulation
  is planned for 3.12.

## Added — targets and the allocation budget (`alphalab.allocation`, `alphalab.strategy`)

* **Target intents** [FEA-001]: `IntentKind.TARGET_QUANTITY` and
  `TARGET_WEIGHT`. A target is measured against the strategy's own position —
  its share of every fill it contributed to, kept by allocation
  (`AllocationEngine.strategy_position`) — plus its working share, and rounded
  toward zero onto whole units (when the run trades whole units) and the lot; an
  order below the minimum notional is refused. A weight is a fraction of the
  strategy's budget at the current price.
* **A sale commits no budget** [ALC-007, shipped]: an order commits only the
  exposure it adds to the account's committed position, and reductions are sent
  before additions. Until 3.11 a sale committed its whole notional: a fully
  invested book could not rotate, and the budget dropped the sale with the
  purchase. The pipeline now passes committed positions for every run (read
  through the OMS's per-asset working index), not only long-only ones.

## Added — strategy dispatch (`alphalab.strategy`, `alphalab.runtime`)

* **Subscriptions** [EXE-007]: `"*"`, a topic (`ticks`, `quotes`, `trades`,
  `bars`, `fills`, `orders`, `timers`, `slices`) or `"<topic>:<asset>"`,
  enforced: an unsubscribed event builds no context and dispatches nothing.
* **Lifecycle and feedback** [EXE-005]: `on_start` before a strategy's first
  dispatch; `on_stop` / `on_shutdown` through `RunEngine.stop`; after each step,
  `FillEvent` (the strategy's attributed quantity) and `OrderEvent` (every order
  it touched, refusals included). Feedback intents rest until the asset's next
  event. `RunEngine.fire_timer` delivers timers.
* **Slices** [EXE-004]: `SliceClosed` after the last record of an instant, to
  strategies subscribed to `slices` that define `on_slice`; the drivers close
  slices, `LiveSession.close_slice` when its caller says. Slice orders rest until
  each asset's next record. `RunState.last_slice_at` is the cursor.

## Added — live and broker (`alphalab.broker`, `alphalab.runtime.live`)

* Venue sequence numbers: stale, duplicate, conflicting and newer reports told
  apart [BRK-002]. Cancel/amend requests persisted in the live snapshot; child
  bindings rebuilt from the mirror on restore [BRK-003]. Orders an algorithm
  works can be held from direct routing (`LiveSession.hold`) [LIV-001]. Live
  settlement takes FX rates [EXE-009]. `PaperBroker(cost_model)` is required —
  `FREE` to charge nothing [BRK-008].

## Added — research and statistics (`alphalab.research`, `alphalab.factor_library`, `alphalab.analytics`, `alphalab.options`)

* **No look-ahead at entry** [DAT-003]: `forward_returns(..., lag=,
  delistings=)` — both required; a study declares `implementation_lag`, and
  `run_study` refuses one that does not. **Delistings** [DAT-002]: a delisted
  name's final return is included at its delisting value.
* **Walk-forward optimization** [FEA-003]: `walk_forward_optimize(study,
  design, objective, splits, *, produced_at)` — selection on validation, report
  on test, the objective never handed a test instant while selecting (tested by
  brute force); `ParameterSpace`, `WalkForwardDesign`, `Refit`.
* **Multiple testing** [OFE-005]: Bonferroni, Holm, Benjamini-Hochberg and
  Benjamini-Yekutieli adjustments; probabilistic and deflated Sharpe ratios.
  **IC inference** [OFE-006]: Newey-West standard error and t-statistic.
  **Neutralization** against several exposures by Householder QR, refusing an
  ill-conditioned design [OFE-004]. **Benchmark statistics** [FEA-002].
  **Carry** in Black-Scholes: Merton, Black-76 and Garman-Kohlhagen [NUM-005].

## Added — data and identity (`alphalab.market`, `alphalab.instrument`, `alphalab.lifecycle`)

* `TimeFrame` is a value — count and unit — with codes and constants; a bar's
  VWAP and trade count are optional [DAT-005]. Dated provider aliases
  [DAT-004]. Manifests may name the engine build (a source digest) and the tz
  database version [REP-002, DAT-007]. Content identities render declared
  `Decimal`s by value under v2 schemes [DET-006].

## Added — construction (`alphalab.analytics.risk_model`, `alphalab.portfolio_optimizer`)

* `CovarianceMatrix.ledoit_wolf`, `.ewma` and `.factor_model` [OFE-002], each
  recording its parent and derivation.
* `LinearCosts` on `MeanVariance`: trading away from the current book is
  charged in the objective and solved exactly — orthant by orthant, certified
  by the subgradient condition — with `ConstructionDiagnostics.transaction_cost`.
  A cost-free problem's identity is unchanged.
* `round_to_lots(weights, *, capital, prices, economics, quantum)` →
  `LotRounding`: toward zero, residuals reported, sub-lot assets named.
* Explicit boundaries: cardinality and joint lots (integer programs), CVaR and
  drawdown objectives (scenario LPs), multi-period construction.

## Changed — determinism and numerics

* **Every run entry point is pinned** [NUM-012, shipped]: every public
  staticmethod of `ExecutionPipeline`, `RunEngine` and `LiveSession` runs in
  `ACCOUNTING_CONTEXT`, strategies included. Under a caller's precision of five,
  3.10 booked a sale of 185.295944 as 185.30 and a `LiveSession` raised.
* **Lot arithmetic is exact or refused** [NUM-013, shipped since 3.4]:
  `round_down_to_lot` at precision five returned 12346 for 12345.9.

## Changed — performance [PRF-006, PRF-007, PRF-008]

One state per transition instead of a chain; `alphalab.common.evolve` (the
field walk of `dataclasses.replace` computed once per class, identical results
and errors); cached order-id hashes; identifier text minted without a `UUID`;
`PersistentMap` insertion bookkeeping, and since PRF-008 its chains, in flat
lists that leave the garbage collector less to walk; one delta per fill for the
book's exact totals; and a log slice that copies only itself, so a run's cost
is linear in its length again (PRF-007).

Measured side by side on one machine, five interleaved rounds of 3.9.0, 3.10.0
and 3.11.0, each benchmark's own timing (medians; 3.11 against 3.9 in the same
round, range in brackets):

| Benchmark | 3.9.0 | 3.10.0 | 3.11.0 | 3.11 ÷ 3.9 |
|---|---|---|---|---|
| OMS, 100k order lifecycles | 10.61 s | 24.13 s | 9.12 s | 0.83x (0.72–0.89) |
| Backtest and replay, 4k records each | 7.05 s | 9.79 s | 7.24 s | 1.05x (0.99–1.06) |
| Execution pipeline, 4k events | 3.20 s | 4.18 s | 3.06 s | 1.01x (0.92–1.07) |
| Portfolio engine, fills per second | 26.3k | 11.8k | 15.6k | 1.69x slower (1.51–1.72) |

The budget PRF-006 states — the OMS within 1.1x of 3.9, one-asset paths within
1.25x, the portfolio micro-benchmark within 2.0x (exact per-currency totals,
minor-unit money and instrument economics on every fill) — holds in every
round, and every round is faster than 3.10's.

## Removed

* `alphalab.enterprise` [BND-002] — identity, sessions, RBAC and workspaces are
  the host application's. `Governance(authority, actor_id, ...)` takes a
  `PermissionAuthority` (`StaticPermissions` for research).
* `alphalab.workbench` [BND-003] — UI state.
* `alphalab.studio` [SCF-001] — `StrategyDefinition` is
  `alphalab.strategy.StrategyDefinition`; the rest recorded results computed
  elsewhere.
* `alphalab.broker.transport` and `alphalab.broker.venue` [BRK-007] — the
  reference REST adapter and its credentials, now `tests/reference_adapter`.
* `alphalab.marketdata.Timeframe` (use `alphalab.market.bar.TimeFrame`) and
  `experiment_tracking.studio_bridge` (`record_experiment`,
  `ExperimentRecorded`), which wrote into the removed studio's state.

## Migrating from 3.10

| If you… | Now… |
|---|---|
| imported `alphalab.studio` for `StrategyDefinition` | `from alphalab.strategy import StrategyDefinition` |
| imported `alphalab.enterprise` for governance | pass `Governance(authority=<your PermissionAuthority>, actor_id=...)`; `StaticPermissions` in research |
| imported `alphalab.workbench` | keep UI state in your application |
| used `VenueCredentials` / the REST transport | write the venue adapter in your application (`tests/reference_adapter` shows one) |
| used `marketdata.Timeframe` | `market.bar.TimeFrame` (`TimeFrame.D1`, `TimeFrame.parse("30m")`, …) |
| set `Intent(execution_directive=...)` | `Intent(terms=OrderTerms(...))` |
| called `forward_returns(frame, h)`, `factor_decay`, `signal_horizons` | pass `lag=` and `delistings=` |
| called `run_study` on a study with no lag | declare `ResearchStudy(implementation_lag=...)`; pass `delistings=` |
| constructed `PaperBroker()` | `PaperBroker(FREE)` or a cost model |
| called `manifest_for_run` / `manifest_for_study` | pass `build=` (`running_build()` or `None`) |
| read `Bar.vwap` / `Bar.trade_count` | handle `None` (not reported) |
| relied on the market layer refusing a price of zero or below | declare the instrument's economics; the price gate refuses it unless they allow it |
| subscribed a strategy to some topics but relied on receiving all | subscribe to what it handles, or `"*"` |
| placed simulated DAY orders | state `expire_at` (`MarketCalendar.next_close`) |
| held a future or option in a registry without economics | declare `InstrumentEconomics` for it; otherwise its orders are refused |
| compared stored content identities across 3.10 and 3.11 | recompute: v2 schemes render declared Decimals by value |
| read `ExecutionCosts.commission` as non-negative | allow a rebate (negative) |
| priced an option (`black_scholes_price`, `black_scholes_greeks`, `black_scholes_value`, `implied_volatility`, `surface_from_chain`) | pass `carry=` from `alphalab.options`: `dividend_yield(0.0)` for an underlying that pays none, `dividend_yield(q)`, `foreign_rate(r)` for FX, `FUTURES_CARRY` for a future |
| treated `market.bar.TimeFrame` as an enum (`TimeFrame("1d")`, `TimeFrame["D1"]`, iterating it) | `TimeFrame.parse("1d")`, the constants (`TimeFrame.D1`), and `.code` for its text |
| constructed a result record yourself (`ForwardReturnPanel`, `InformationCoefficient`, `SignalDiagnostics`, `ImpliedVolatility`) | pass its new fields (`lag`, the Newey-West figures, `carry`), or take it from the function that computes it |
| called `experiment_tracking.record_experiment` | record a run with `experiment_tracking.start_run`, `log_metrics` and `complete_run` |
| read a 3.10 snapshot | nothing: it is upgraded on read (subscriptions to `"*"` with a warning) |

## Found during this release

* **NUM-012** (shipped in 3.10 and earlier): run drivers computed in the
  caller's decimal context. Fixed; structural test plus long-digit oracles.
* **NUM-013** (shipped since 3.4): lot rounding rounded up at low precision.
  Fixed; exact context.
* **ALC-007** (shipped): the budget counted sales as commitments, so a full
  book could not rotate. Found by rewriting example 09. Fixed.
* **BRK-009** (shipped): `PaperBroker` added a sale's commission to cash and
  mis-booked shorts. Fixed with BRK-008.
* **INS-001** (shipped): aliases registered after construction were lost on an
  instrument snapshot round trip. Fixed with DAT-004.
* **LIV-001** (a v3.9 composition defect): a parent order worked in children
  could also be routed whole. Fixed by holds.
* **PRF-007** (shipped since 2.1): a slice of an append-only log copied the
  whole log, and the pipeline takes two per fill, so a run was quadratic in its
  length. With the garbage collector paused, the pipeline's cost per event was
  754, 952 and 1,136 µs at 2k, 8k and 16k events; it is now 664, 678 and 651.
  Found by profiling the release benchmarks. Fixed;
  `tests/regression/test_log_slicing_complexity.py`.
* **PRF-008** (shipped in 3.10, with compaction): a persistent map's chain held
  a pair per write, and a rebase copied every live key into a list and a pair,
  all of it for the cyclic garbage collector to walk. The OMS benchmark's
  accept-and-fill stage spent 2.7 s of 5.6 s in the collector; with it paused
  the stage was within 5% of 3.9's. A chain is now one flat list; the stage
  takes 3.9 s (3.9.0: 3.4 s). `tests/regression/test_persistent_map_gc_pressure.py`.
* **ALC-006** (new in this release, never shipped): nearest-unit rounding of a
  netted order overshot a target. Found by rewriting example 08. Fixed.
* **OMS-001** (latent: no upgrade step existed until OMS schema 2):
  `OMSSnapshot` decoding discarded an upgraded payload. Fixed.
* **EXM-001**: example 10 printed check marks for steps it never ran; examples
  02, 08 and 09 imported removed packages. All four rewritten against the
  canonical path.
* **TST-009**: no test sold one holding and bought another from a full book,
  which is how ALC-007 survived. `tests/unit/allocation/test_budget_commitment.py`.
* **DOC-003**: current-state documents still described removed packages — the
  README's package tree listed `feed/` and `live/` and counted 50 packages
  (48 at 3.10.0; 45 now), and several documents presented `studio`,
  `workbench`, `enterprise` and the signed-REST adapter as present. Corrected;
  the README's 3.10.0 section, dropped while this entry was written, restored.
* **TST-010**: the institutional benchmark judged its scaling ceilings on one
  wall-clock sample with the collector running, and failed this release's
  benchmark gate at 6.05x against 6.00x on scenario code unchanged since 3.10
  (ten reruns of 3.10 and 3.11: 3.0x–5.2x). Its ceilings are now judged the way
  the suite's complexity guards are: CPU time, collector paused, sizes
  interleaved, fastest of three.
* **TST-012**: two of the resting limit order's fill rules had no test — a buy
  limit resting against a bar that opens above it fills at its limit, and a
  resting sell limit fills only once the bid reaches it. Mutating either passed
  the whole suite in this release's defect-injection run. Both are pinned now.
* **EXE-010**, scheduled for 3.12: simulation reads no exchange calendar, so a
  simulated DAY order must state when it expires.
* **TST-011**, scheduled for 3.12: five other benchmarks still judge a ceiling on
  one sample.

## Snapshot schemas

Pipeline 4→5, run 2→3, allocation 1→2, OMS 1→2, portfolio 4→5, live 1→2,
instrument 1→2, broker 1→2. Every older payload is upgraded on read.

## Tests, CI and tooling

8,215 tests pass under `-W error` — 4,415 unit, 516 integration and 3,284
regression, none skipped (3.10.0: 7,596). New in this release:
`tests/integration/test_instrument_economics.py`, `test_order_terms.py`,
`test_slices.py`, `test_strategy_feedback.py`, `test_target_intents.py` and
`test_live_requests_and_children.py`; `tests/unit/strategy/test_subscriptions_and_start.py`;
`tests/unit/allocation/test_budget_commitment.py`;
`tests/unit/broker/test_paper_costs.py` and `test_venue_sequence.py`;
`tests/unit/analytics/test_covariance_estimators.py` and
`test_benchmark_statistics.py`; `tests/unit/portfolio_optimizer/test_costs_and_lots.py`;
`tests/unit/common/test_linalg.py` and `test_statistics_v311.py`;
`tests/unit/research/test_multiple_testing.py`, `test_sharpe_inference.py` and
`test_walk_forward_optimization.py`; `tests/unit/factor_library/test_v311_research_integrity.py`;
`tests/unit/lifecycle/test_engine_build.py`; `tests/unit/options/test_carry.py`;
and in `tests/regression/`: `test_dated_aliases.py`, `test_identity_by_value.py`,
`test_interval_value_type.py`, `test_study_lag_identity.py`,
`test_prf006_fast_paths.py`, `test_log_slicing_complexity.py` and
`test_persistent_map_gc_pressure.py`. `test_ambient_decimal_context.py` (NUM-012),
`test_conventions.py` (NUM-013), `test_schema_upgrades.py` and
`test_removed_surfaces_stay_removed.py` (every package and module 3.10 and 3.11
removed) were extended.

Removed with their packages: `tests/unit/enterprise`, `tests/unit/studio`,
`tests/unit/workbench` and `tests/regression/test_workbench_delegation.py`, and
the benchmarks `benchmark_enterprise`, `benchmark_strategy_studio` and
`benchmark_workbench` (54 benchmarks remain). The signed-REST adapter is
`tests/reference_adapter`, and the tests that drive it over real sockets import
it from there.

`benchmark_institutional` judges its scaling ceilings by CPU time with the
collector paused, sizes interleaved, fastest of three (TST-010).
The defect-injection harness ran 79 mutations against the release tree — the
42 of 3.10, five re-pointed where 3.11 moved the code, and 37 of 3.11's own
behaviour — each against the whole suite with the timing guards deselected: 77
were caught. The two that survived (a buy limit filling at a bar's open above
it, a sell limit crossing on a lower bid) are pinned by two new tests (TST-012)
and fail them when re-run.

## Examples

`02_backtest.py` (a real first backtest), `08_strategy_studio.py` (target
weights and lots), `09_workbench.py` (slices and a cash-account rotation) and
`10_complete_pipeline.py` (walk-forward optimization, construction with costs
and lots, out-of-sample trading, benchmark statistics) are rewritten; the file
names are kept so links do not break. All sixty-five examples run as a release
gate.

Compared with 3.10.0's output (run-varying ids, process ids and timings
masked), 48 examples print what they printed. Besides the four rewritten, 13
differ, each for a reason above: `13` stores larger snapshots (the new schema
fields); `15` and `46` print the engine version; `19` names the lag of each
forward return (DAT-003); `24` and `47` have a new study identity and more
metrics — the lag is part of the study, and the Newey-West t-statistics are
reported (OFE-006) — and `47`'s manifest carries the engine build (REP-002);
`35` and `36` state the carry in the pricing assumptions' identity (NUM-005);
`56`, `62`, `63`, `64` and `65` print content identities under their v2 schemes
(DET-006), and `62` words a duplicate venue report as the mirror sees it and
says that sequence numbers compare only within a session (BRK-002). With
identities masked, no price, quantity, P&L or statistic any of these thirteen
printed in 3.10 has moved.

## Still open — the rest of the pre-v4 plan

v3.12.0: exchange calendars inside simulation, and the ledger's correctness,
numerics, persistence and adversarial hardening items. v3.13.0: the final
pre-v4 audit. Nothing in this release is v4 work.

## Deliberately not built

Cardinality-constrained and joint-lot construction, CVaR and drawdown
objectives and multi-period construction (ADR-0046 decision 10); spin-offs,
mergers and cash in lieu as primitives (the caller books them from cash flows
and splits); identity, sessions, credentials and UI (the application's).

---

# [3.10.0] - 2026-09-28

**The first pre-v4 release: the canonical path made correct, exact and linear
before it is frozen — risk, allocation, money, analytics, execution realism,
performance, determinism and time — with vendor code and silent defaults
removed and persisted state made upgradeable.**

v3.1 to v3.9 each added a capability on the frozen architecture. v3.10 adds
almost none. It is the first of four releases planned by the pre-v4 audit
(`docs/audit/PRE_V4_MASTER_AUDIT.md`, and the item-by-item ledger
`docs/audit/PRE_V4_COMPLETION_LEDGER.yaml`), which re-audited every subsystem
from v3.9.0 and found that the canonical path computed several of the numbers a
user reads first wrongly: an account could not sell what it held at a limit, a
yen book carried sen, prices were rounded to four decimals before money was
computed, a Sharpe ratio was annualized with 252 periods whatever the data
were, a strategy's order filled at the price it had just been shown, a bar
stamped at the start of its minute leaked its close, and a 400-asset run was
quadratic. Every item the ledger assigns to v3.10 is closed here, each pinned
by the tests its ledger entry names. Ledger IDs are given in brackets.

This release breaks things on purpose. Each break replaces a silent wrong
answer with a correct one or with a refusal that says what to supply; the
migration table below lists them all.

## What was wrong

* **Risk refused the trades that reduce risk.** Buying power was charged the
  full notional of every order, whatever its side, so a fully invested account
  could not sell [RSK-001]; exposure, leverage and margin checks added the
  order's notional to the book regardless of direction, so a trade that
  reduced exposure was refused at the limit [RSK-002]; a breached drawdown
  refused liquidation too [RSK-003]. The position limit added a notional to a
  quantity [KD-001]; the daily loss limit was never maintained, so it never
  fired [KD-002]; the net exposure limit was read by nothing [KD-003]; working
  orders were invisible to every check [RSK-004].
* **Money was rounded in the wrong places.** Every currency was rounded to
  0.01 [ACC-001]; every price to four decimals before money was computed, so
  EUR/USD 1,000,000 @ 1.08345 booked 1,083,400.00 [ACC-002]; every quantity to
  six decimals, so a venue fill of 0.0000005 BTC could not be booked [ACC-003];
  and arithmetic ran in whatever decimal context the caller's thread had
  [ACC-004].
* **The performance report was wrong for any non-daily or multi-asset run.**
  Returns were taken between consecutive snapshots — several per instant in a
  multi-asset run — and annualized with 252 periods [ANA-001]; CAGR assumed
  every run lasted a year [ANA-002]; an opening fill counted as a losing trade,
  so one winning round trip reported a 50% win rate [ANA-003]; an undefined
  statistic was reported as 0.0 and a profit factor as infinity [ANA-004].
* **A backtest was optimistic and did not say so.** An order filled at the
  event that decided it [EXE-001]; the default simulator is frictionless and
  nothing recorded that [EXE-002]; a strategy that raised was failed silently
  and the backtest reported success [EXE-006]; the risk path converted foreign
  positions with no as-of instant, bypassing the look-ahead guard [EXE-008].
* **Time.** A bar's timestamp had no defined meaning, so start-stamped vendor
  bars reported their close at their opening instant — one bar of look-ahead
  [DAT-001].
* **Scale.** Every market event re-marked and re-valued every held position
  and copied the price map: quadratic in the universe [PRF-001].

## Changed — risk (`alphalab.risk`)

* Every pre-trade check reads one **projection** of the post-trade book —
  `RiskProjection`, built by `project()` from the portfolio's signed position,
  the order, and the signed remainder of working orders (`WorkingExposure`,
  maintained from an OMS open-order index) [RSK-004]. Buying power is charged
  only for the part of an order that grows a position [RSK-001]; exposure,
  leverage and margin refuse only a trade that makes the limited measure worse
  than it is [RSK-002]; in a drawdown or daily-loss breach only orders that
  increase absolute exposure are refused, and the breach is reported on every
  decision (`drawdown_breach`, `daily_loss_breach`) [RSK-003].
* The position limit compares the projected quantity with `max_quantity` and
  its value with `max_notional` [KD-001]. `check_net_exposure` enforces
  `ExposureLimit.max_net_exposure` as |long value + short value| of the
  projected book, shorts negative [KD-003].
* **`DailyLossLimit(max_daily_loss, zone, day_start=time(0))`** names the IANA
  zone its trading day is kept in; no zone is assumed. The execution path
  maintains the loss from NAV since the day began [KD-002].
* `RiskViolation.severity` is a `RiskSeverity` (`HIGH`, `CRITICAL`); the string
  of a member is taken as that member and any other value is refused.
  Utilization with no positive NAV is undefined and refuses an order that
  grows gross exposure, instead of passing vacuously [RSK-006].

## Changed — allocation (`alphalab.allocation`, `alphalab.strategy`)

* Long-only is judged against the committed position — filled plus working —
  so a sale that closes a long passes and one that would leave a short does
  not: `allocate(..., positions=...)`, `validate_long_only` [ALC-001]. Until
  now `allow_shorting=False` refused every sale.
* `Intent.target` is documented as what it always was, a signed **delta**, and
  says so: `Intent.kind` is `IntentKind.DELTA`, the only kind in v3.10;
  position-aware target intents are v3.11 [ALC-002].
* Sizing refuses what it cannot size (`SizingRefusedError`): a missing or
  non-positive volatility (it defaulted to 1%), a non-positive price, fewer
  than one asset. A refused intent is recorded and its asset reported unpriced
  [ALC-003]. Integer quantities are rounded before the long-only check, so a
  sale of 0.4 no longer becomes a zero-quantity order [ALC-005, found here].

## Changed — money and accounting (`alphalab.portfolio`, `alphalab.common`)

* **Per-currency minor units** [ACC-001]: `alphalab.common.currency_units` holds
  the ISO 4217 minor-unit table (JPY 0, USD 2, KWD 3, CLF 4) and
  `CurrencyUnits` for what ISO 4217 does not list; `Account.currency_units`
  declares a book's own (`CurrencyUnits({"USDT": 6})`). A declaration cannot
  contradict the standard, and an amount in a currency with no known minor unit
  is refused (`UnknownCurrencyUnitsError`). `to_money(amount, currency)` and
  `notional(quantity, price, currency)` take the currency.
* **Prices and quantities are exact** [ACC-002, ACC-003]: `to_price`,
  `to_quantity`, `PRICE_QUANT`, `SHARE_QUANT` and `CURRENCY_QUANT` are gone.
  Money is rounded once, half to even, at the currency's minor unit; lot sizes
  belong to sizing, not accounting.
* **One pinned context** [ACC-004]: `ACCOUNTING_CONTEXT` (precision 34,
  half-even, traps on invalid operation, division by zero and overflow) is used
  by every accounting and execution computation; a regression sweep refuses
  ambient-context arithmetic on those paths. Exact quotients are written in
  positional notation (`plain`), never `1E+2` [NUM-010, found here].
* Valuation helpers are told their currency: the six `base_currency="USD"`
  defaults are gone, and a EUR-only book is no longer valued at 0.00 dollars
  [ACC-008].

## Changed — analytics (`alphalab.analytics`)

* One equity point per instant; returns between instants; annualization
  **declared** (`RunConfig.periods_per_year`) or **observed** from the curve,
  never assumed, and recorded (`ReturnSummary.periods_per_year`,
  `.periodicity`, `.years_elapsed`; `Periodicity`). `daily_returns` is
  `period_returns` [ANA-001]. CAGR's span is the curve's own unless
  `RunConfig.years_elapsed` overrides it [ANA-002].
* Trade statistics count fills that realized P&L, and say how many
  (`TradeMetrics.fills`, `.closed_trades`) [ANA-003]. An undefined statistic
  is `None`, never 0.0 or infinity [ANA-004]. VaR and CVaR are computed
  unrounded [ANA-005]. The risk-free rate a ratio used is recorded
  (`RiskSummary.risk_free_rate`).

## Changed — execution (`alphalab.execution`, `alphalab.runtime`)

* **`FillTiming`** [EXE-001]: `SAME_EVENT` (the default, what every run did)
  or `NEXT_EVENT`, where a simulated order works until its asset's next event
  and fills there, before the strategy is dispatched — one attempt, any
  remainder withdrawn. `ExecutionPipelineConfig.fill_timing`, recorded in the
  pipeline snapshot and the fingerprint's configuration.
* **`ExecutionAssumptions`** [EXE-002]: every `RunConfig` and `BacktestResult`
  states its routing, fill timing, fill policy, costs and latency, and lists in
  plain sentences what is optimistic about them; `ExecutionSimulator.is_frictionless`.
* **Strategy failures are reported** [EXE-006]: `RunState.strategy_failures` /
  `BacktestResult.strategy_failures` (`StrategyFailure`: strategy, instant,
  error); `RunConfig.halt_on_strategy_failure` stops the run with
  `StrategyFailedError`, which carries the run as it stood.
* The risk path converts at the event instant, so a future-dated or stale FX
  rate is refused there too [EXE-008]. Slippage and commission are exact; the
  impact model's scale is `MarketImpactSlippage(impact_factor,
  reference_quantity)`, not a hidden 1000 [NUM-008].

## Changed — performance (`alphalab.portfolio`, `alphalab.common`, `alphalab.broker`)

* **The canonical path is linear in the universe** [PRF-001]. A market event
  re-marks the asset it priced plus the positions a fill priced since their
  last mark (`PortfolioState.pending_marks`, `PortfolioEngine.mark_changed`);
  `PositionBook` keeps exact per-currency totals so valuation, NAV and risk
  read them instead of re-summing; the price map is persistent; the book is
  valued once per event. Per-record cost across an 8× universe (50 → 400
  assets, `benchmarks/benchmark_universe_scaling.py`): between 0.85× and 1.24×
  over four runs in the release gates, where the removed quadratic predicts
  8×. On a single-currency book the
  incremental path gives exactly what re-marking every position gives
  (`test_marking_one_change_equals_marking_every_price`), and no example's
  output moved because of it. **A deliberate numeric change
  for mixed-currency books**: each currency's totals are converted once — one
  rounding per figure instead of one per position.
* `PersistentMap` compacts when dead entries outnumber live ones, so iteration
  and memory follow live keys [PRF-002]; `ExternalOrderMap` and
  `ReconciliationLog` are persistent and append-only [PRF-003].
* **The cost, measured** [PRF-006]: the constant per operation rose. Run side
  by side with v3.9.0 on one machine, the OMS benchmark takes 2.2× as long
  (accept-and-fill 21.6k → 6.1k a second), the portfolio engine's 1.95×
  (28.2k → 14.2k fills a second), a one-asset backtest 1.37× and the execution
  pipeline 1.36×. The causes are the ones above: the book's exact totals kept
  on every fill, the map's compaction bookkeeping (in isolation, inserting is
  1.7×, draining 3.75× and overwriting 3.2× slower; reading is unchanged), the
  OMS's per-asset index, and the pinned context and currency units read on
  every fill. A book of 10 assets already runs faster than in v3.9 (1.85×), and
  80 about 7×. An optimization pass with a v3.9-relative budget for one-asset
  paths is planned for v3.11.

## Changed — data and time (`alphalab.data`, `alphalab.market`, `alphalab.scheduler`)

* **A bar is stamped at the end of its interval** [DAT-001]. `BarStamp`
  (`INTERVAL_START`, `INTERVAL_END`) is required to ingest timed bars
  (`IngestionRequest.bar_stamp`) and to normalize them
  (`NormalizationPolicy.bar_stamp`); start-stamped bars are moved by their
  interval and the move is recorded as a transformation; undeclared, they are
  refused. A bare-date bar takes its instant from `date_policy`, which must be
  `END_OF_DAY`.
* A dataset ingested from rows is identified by the rows' content
  (`rows_content_hash`), not only by the source it names [KD-004].
* The scheduler's own `TradingCalendar` (UTC weekends, UTC-midnight sessions)
  is removed in favour of `alphalab.data.calendar.MarketCalendar`; `CRON`,
  `SESSION_OPEN`, `SESSION_CLOSE` and `BAR_BOUNDARY` timers, which fired once
  and vanished, are refused at registration until implemented [DAT-006].

## Changed — determinism, numerics, persistence, reliability

* Cluster outcomes are applied in submission order [DET-001]; the optimizer
  takes its instant from the caller and records durations only when given a
  clock, outside result equality [DET-002]; identifier seeds are non-negative
  integers and the stream is pinned by a golden test [DET-003]; every
  stochastic initializer requires its seed [DET-004]. The version is declared
  once, in `alphalab/common/_version.py`, read by the build and the package
  [REP-001]. Reconciliation compares amounts as numbers and renders them
  canonically in identities [BRK-001]; so do the multi-strategy book and its
  valuation, through `alphalab.common.arithmetic.canonical_text`, under the
  v2 schemes `alphalab.multi_strategy_book.v2` and `alphalab.book_valuation.v2`
  [DET-005].
* Every statistics function refuses `nan` and infinity, naming the position
  [NUM-001]; correlation is defined at any representable magnitude and clamped
  to [-1, 1] [NUM-002, NUM-011].
* **Snapshots are upgradeable** [PER-001]: each subsystem declares a
  `SchemaHistory` of explicit, pure, composable `SchemaStep`s run before typed
  decoding; a step supplies only what the older payload already meant, refuses
  (`SchemaUpgradeRefused`) when no honest value exists, and warns
  (`SchemaUpgradeWarning`) when a recorded fact cannot be carried — a v3.9
  daily loss limit, which named no trading day and was never enforced, is one;
  a v3.9 book holding fractional yen is refused rather than rounded. Golden
  payloads written by v3.9.0 itself (`tests/fixtures/snapshots/v3.9.0`) hold
  every subsystem to it. `serialize` writes strict JSON and refuses `nan` and
  infinity [PER-002].
* The WebSocket client closes its socket on every failure path [REL-001].

| Schema | v3.9.0 | v3.10.0 | What the upgrade supplies |
|---|---|---|---|
| portfolio | 3 | 4 | the minor units a v3.9 book was kept at; every held position pending a mark |
| pipeline | 3 | 4 | the account's minor units; each report's analytics basis restated as `ASSUMED` at 252; `fill_timing = SAME_EVENT` |
| run | 1 | 2 | `periods_per_year = None`; `halt_on_strategy_failure = False` |
| lifecycle | 2 | 2 | unchanged |

OMS, allocation, broker, instrument registry, FX feed, live and the run-state
envelope are unchanged at version 1.

## Removed

* **Vendor and v1 market-data code** [BND-001, SCF-002]: `alphalab.feed`,
  `alphalab.live`, `alphalab.marketdata.{binance,databento,nse,polygon,yahoo}`
  — four of the five were `NotImplementedError` stubs — and the v1 provider
  engine in `alphalab.marketdata` (engine, registry, connection manager,
  API-key configs, cache, metrics nothing updated, and their events and
  views). `alphalab.marketdata` keeps what the canonical market model uses: the
  HTTP and WebSocket transports, the wire records and `Timeframe`. A provider is
  the host application's; `alphalab.market.provider.BarHistoryProvider` is the
  one method AlphaLab asks of it. The duplicate `AssetClass` enums went with
  them [OFE-012].
* **Exchange symbol spellings** [BND-004, found here]:
  `crypto.to_exchange_symbol` / `parse_exchange_symbol` knew Binance, Coinbase
  and Kraken by name — a venue's quirk, and a second answer to which
  instrument a provider symbol denotes beside the instrument registry's
  aliases. `to_canonical_symbol` stays.
* **Silent defaults** [API-003]: `RoutingConfig` names its venue and currency,
  and `route_order` / `execution_report_from_broker` / `apply_broker_execution`
  / `LiveSession.initialize` take it; `VenueConfig.currency` and
  `TradingEnvConfig.currency` are required; `StudioConfig.default_currency`,
  which nothing read, is gone; `ExecutionPipelineConfig.currency` left empty
  **is** the account's base currency. `NormalizationPolicy` has no default
  currency or timeframe — a quote or trade is refused without the first, a bar
  without the second — and `DEFAULT_POLICY` is removed: every
  `normalize_wire_*` function takes a policy. Annualization is declared where it
  was 252: `factor_library.compute_volatility(periods_per_year=...)`,
  `FeatureKind.REALIZED_VOLATILITY` (a required parameter — a definition that
  states it has a new derived version),
  `portfolio_optimizer.calculate_volatility(periods=...)`.
* `alphalab.scheduler.TradingCalendar` and `HolidayCalendarProtocol` [DAT-006];
  `marketdata.MarketDataValidationError` and `InvalidMarketStateError`, whose
  raisers were removed.

## Migrating from 3.9

| If you… | Now… |
|---|---|
| construct `DailyLossLimit(x)` | `DailyLossLimit(x, zone="America/New_York")` — the day's zone is required |
| sell under `allow_shorting=False` | nothing: a sale that closes a long passes; one that would short is refused |
| relied on `VolatilityTargetSizing` defaulting a missing vol to 1% | supply every vol; a missing one is refused |
| call `to_money(x)` / `notional(q, p)` | pass the currency; `to_price` / `to_quantity` are gone (keep venue values exact) |
| settle a currency outside ISO 4217 (USDT, …) | declare it: `Account(..., currency_units=CurrencyUnits({"USDT": 6}))` |
| read `ReturnSummary.daily_returns` | read `period_returns`; see `periodicity` and `periods_per_year` |
| compared a statistic with `0.0` | compare with `None` for undefined |
| call `sharpe_ratio`, `sortino_ratio`, `rolling_sharpe`, `annualized_volatility` or `rolling_volatility` on their defaults | pass `risk_free_rate` and `periods` (your series' periods a year); each returns `None` where undefined, as do `total_return`, `cagr`, `calmar_ratio`, the arithmetic and geometric returns, `value_at_risk` and `conditional_var` |
| call a `risk.check_*` function yourself | pass the order's `RiskProjection` (`risk.project(state, request, position=..., price=...)`); `RiskEngine` does this for you |
| call `hedge_notional(exposure, ratio)` | pass the exposure's currency: the hedge is money, rounded at its minor unit |
| construct `LiveRunState(run, broker)` | pass `routing=RoutingConfig(venue=..., currency=...)` |
| ingest or normalize timed bars | declare `bar_stamp=BarStamp.INTERVAL_START` or `INTERVAL_END` |
| build a `NormalizationPolicy()` | name `currency` for quotes and trades, `timeframe` for bars; pass the policy |
| call `route_order(...)` without a config | `route_order(..., config=RoutingConfig(venue=..., currency=...))` |
| construct `VenueConfig()` / `TradingEnvConfig(...)` | pass `currency=` |
| use `REALIZED_VOLATILITY` or `compute_volatility` | declare `periods_per_year` (252 for trading days) |
| seed `create_dense_layer`, `bootstrap_statistics`, the optimizer, … | pass `seed=` — no default |
| imported `alphalab.feed`, `alphalab.live` or a vendor client | write the provider in your application; return wire bars from `request_history` |
| used `to_exchange_symbol` | declare the venue's symbol as an instrument alias |
| scheduled a `CRON` / session / bar-boundary timer | use `INTERVAL` or `ONE_SHOT`; take session instants from `MarketCalendar` |
| read a v3.9 snapshot | nothing: it is upgraded on read (a daily loss limit is dropped with a warning; a book holding fractional yen is refused) |
| used a cost model whose sale concession can exceed the price | fit the model to the instrument: a sale at or below zero is refused, not floored at a cent |
| deposited or withdrew zero, a negative amount, or less than a minor unit | move a positive amount; the rest are refused |

## Found during this release

* **ALC-005**: integer rounding ran after the long-only check and emitted a
  zero-quantity sale. **NUM-010**: exact quotients were written with positive
  exponents (`1E+2`). **NUM-011**: correlation of series near `1e-160` was
  wrong in the fourth digit, because their squared deviations are subnormal;
  such series are now correlated at their own scale. **BND-004**: exchange
  symbol quirks in `alphalab.crypto`. Each is fixed above.
* **ACC-012**: a zero or negative deposit or withdrawal was booked — a negative
  deposit is a withdrawal recorded as a deposit — and one that rounds to nothing
  at the currency's minor unit was accepted. **ACC-013**: a fill settling in one
  currency was booked into an open position held in another, mixing two
  currencies in one cost basis. **ACC-014**: a sale's price was floored at
  `0.01`, so a sub-penny instrument was sold at a cent the market never showed,
  and a concession larger than the price became a one-cent fill. **NUM-009**:
  near the float limit, a statistic raised a bare `OverflowError` or returned
  infinity for a finite answer (the mean of `[1e308, 1e308]`). Each is refused
  or corrected now, and pinned (`test_v310_found_defects.py`); ordinary inputs
  keep their exact floats. **PER-005**: the strategy-record decoder compared a
  payload's version with the current schema rather than with the version that
  introduced strategy state — latent, and fixed with the upgrade framework.
* **RES-001**: the v1 research engine (`ResearchEngine.run_full_research`
  and its bias, capacity, regime, walk-forward and bootstrap scores) assumes a
  daily return series and scores with uncalibrated constants. Its daily
  assumption is now stated in its docstrings and exempted by name in the
  defaults sweep; it is consolidated into the one research authority in
  v3.12 (SCF-003) rather than re-shaped twice.
* **The defaults sweep had a hole**: it treated a default as "not supplied" by
  `default in (None, "", False)`, and `0.0 == False`, so every `rate=0.0`
  passed unexamined. Closed; the sweep now also reads call-site literals and
  mapping fallbacks on financial names, and `periods_per_year`.
* **Four v3.10 fixes had shipped in the working tree without tests** (NUM-001,
  NUM-002, NUM-008, PER-002) — found while assembling this release's evidence,
  item by item; pinned now, and writing them found NUM-011.
* Two examples were broken by v3.10's own refusals — `14` converted at an
  instant before its only rate, `40` settled USDT with no minor unit — found by
  comparing every example's output with v3.9's, and corrected.
* **Two regressions of this release, caught in the same comparison** and
  fixed before it: **DET-005** — once amounts stopped being rounded a second
  time, two multi-strategy books that compare equal (`250000` and `250000.00`
  of unassigned capital) had two `book_id`s, because the identity hashed each
  amount's text; v3.9's cent rounding had made the text canonical by accident.
  Both book identities render by value now (`canonical_text`; v2 schemes;
  `test_identity_is_by_value.py`). **API-006** — a health finding's
  `Mapping[str, str]` detail carried a `RiskSeverity` member rather than its
  string once severity became typed; it carries the string again.
* **PRF-006**, measured in this release's gates and not fixed here: the
  per-operation cost above. Recorded rather than tuned under a release gate.
* **DET-006**, not fixed here: most other content identities (construction,
  risk model, allocation, routing, research) render a declared `Decimal` with
  `str` or `repr`, so `0.5` and `0.50` declare two identities. Deterministic,
  unchanged since v3.9, and scheduled for v3.11 as one change with one scheme
  bump per identity.

## Tests, CI and tooling

* New regression suites for every item above (risk projection, allocation
  semantics, monetary precision, ambient context, fill timing, execution
  assumptions, strategy failures, bar stamps, universe scaling, position book,
  schema upgrades, numeric refusals, reconciliation, seeds, cluster order,
  optimizer reproducibility, one version source, release gates, mutation
  pins, identity by value); the defaults sweep extended [API-003].
* Every complexity guard uses the stabilized method (process CPU time, the
  collector off, sizes interleaved, fastest of several) and held beside four
  CPU hogs on four cores [TST-001]; universe growth is guarded over assets ×
  bars, and each of six injected regressions of the incremental path fails the
  guard [TST-006].
* **Zero skipped for every user**: the one test skipped under root drives the
  refusal through the permission answer itself, and an unlisted `skipif` fails
  the suite [TST-002].
* **CI** runs the suite with warnings as errors, runs every example, builds,
  checks, and installs the wheel and the sdist each into a fresh environment
  and exercises them from outside the checkout (`tests/installed_smoke.py`);
  every benchmark runs weekly [TST-003]. The pre-commit hooks run the ruff and
  mypy versions CI installs, over the same tree [TST-004]. Every mutation the
  audit's harness let through is pinned, and the harness was re-run against
  v3.10 with the timing guards deselected test by test rather than file by
  file, so the structural tests beside them still run [TST-005]. Three
  benchmark files renamed to one convention [TST-007].

Total: **7,387 → 7,596** passing, 0 skipped, 0 warnings.

## Examples

`04` rewritten around the canonical market model: a host provider's
start-stamped bars through a normalization policy into canonical bars and
market state. `11` prints its execution model and the basis its ratios are
annualized on, and runs long-only. `14` funds at the rate's instant; `40`
declares USDT's minor unit; the volatility features in `17`, `18`, `24` and the
portfolio world declare 252 periods a year.

All 65 run under `-W error`. Sixty print byte-identical output on two runs under
different hash seeds; the other five print a random run or order id (`02`,
`12`, `45`), a process id (`13`) or measured CPU time (`48`), as they did in
v3.9. Compared with v3.9.0's output, with those values and every digest masked,
49 print exactly what they printed then, and 16 differ, each for a reason above:

* `04` rewritten; `11` the new execution-model and annualization lines, and a
  Sharpe ratio of 2634.0174 where v3.9 printed 7.4433 — the six quotes are one
  second apart, and v3.10 annualizes by that observed spacing (31,557,600
  periods a year) instead of assuming 252 [ANA-001];
* `14`, `37`, `40`, `57`, `58`: money in each currency's own minor unit —
  whole yen, eight-place USDT, a zero written `0` rather than `0.00` — and
  prices as booked, not quantized (`100` rather than `100.0000`);
* `25`: concessions carried to 18 significant digits and cash rounded once, so
  the impact line reads 1,581.14 rather than 1,581.20 [NUM-008]; `26`: capacity
  28,636 USD rather than 28,773 — the closed-form answer to its square-root
  budget is 28,636.36, and v3.9's figure was the bisection landing on a step of
  an impact quantized to four places; `64`: routing prices as quoted
  (`100.015`, not `100.0150`);
* `13`: snapshots 367 and 384 bytes larger, carrying the new schema fields;
  `15`, `46`: the engine version; `24`, `46`, `47`: identities of inputs that
  changed (the volatility feature's declared periodicity, the edited example
  helper a fingerprint hashes, a dataset that records its bar stamp); `48`: the
  certification's not-observed notes, now that net exposure and daily loss are
  enforced at order time.

Every changed digest — in those and in `12`, `42`, `49`–`53`, `55`, `56`,
`59`, `60` — follows from a changed input: a dataset's identity (bar stamp;
row-ingested content), a feature's declared periodicity, the helper file a
fingerprint hashes, the analytics a piece of evidence carries (annualized by
observed spacing; `None` where v3.9 wrote `0.0` for an undefined ratio,
ANA-004), or the v2 book scheme [DET-005]. Each is stable from run to run.

## Still open — the rest of the pre-v4 plan

v3.11: the boundary (`enterprise`, application-shaped packages), position-aware
target intents, asset-class margin, venue sequence numbers and persisted child
bindings, pipeline-driven order and fill hooks. v3.12: one research authority
(RES-001, SCF-003), multi-broker reconciliation, an evidence store. v3.13: the
rerun harness, a lock-file reader, the remaining v3.9 deferrals. Each is a
ledger item with an ID; `docs/audit/PRE_V4_MASTER_AUDIT.md` has the plan.

## Deliberately not built

No vendor client, SDK, credential, OAuth or network requirement for research;
no LLM or AI-service dependency; no iluvtrade or RedDesk logic; no default
currency, rate, zone, annualization or seed.

---

# [3.9.0] - 2026-09-27

**The universal execution contract: what a venue can do, what its reports mean,
how an order is worked and routed, and what the execution cost — one contract,
whichever adapter an application brings.**

The ninth capability release on the frozen architecture. v3.8 decided what to
own and how much capital each strategy gets; this is the path from that
decision to a venue and back: an order checked against what the venue says it
can do, worked in children by a stated algorithm, routed by an explained
decision, every venue report given exactly one meaning, both sides reconciled,
and the result measured against references that are named.

No package and **no package edge** is added. `alphalab.core` gains the
capability model and the canonical order-transition table; `alphalab.broker`
gains normalized venue events, request identities and snapshot reconciliation;
`alphalab.execution` gains algorithms, route selection and execution quality;
`alphalab.runtime` sends algorithm children for their parent; and
`alphalab.lifecycle` gains the joins. The currency-conversion protocols move
from `allocation.capital` to `alphalab.common.currency`, re-exported unchanged.
No snapshot schema changes, no durable state is added, and every v3.1 through
v3.8 invariant holds.

The decisions are recorded in
[`ADR-0044`](docs/ADR/0044-universal-execution-contract-capabilities-lifecycle-algorithms-routing-and-execution-analytics.md).

## What was missing

v3.5's broker capabilities were one broker-wide, two-valued record with no
account, so an order could not ask whether *it* could be sent, and "the broker
says no" read the same as "nobody said". Of everything a venue reports, only a
fill had a defined meaning; an acknowledgement, a rejection, a cancel, an
expiry, an amendment, a refused cancel, a position, a balance and a disconnect
were whatever an adapter chose, and the OMS and the broker mirror held two
slightly different sets of lifecycle rules. An order went to a venue whole: no
schedule, slicing, participation or child order. Nothing compared venues or
said why one was chosen. Nothing measured what an execution achieved — v3.3's
costs are what a model *assumed*. Cancels and amendments had no identity, and
the only mirror-to-venue reconciliation compared loose records with no notion of
when the venue produced them.

## Added

### Capabilities — `alphalab.core.capabilities` (re-exported by `alphalab.broker`)

* `CapabilityDeclaration` of venue features (`STREAMING`, `CANCEL_REPLACE`),
  `MarketCapability` entries per asset class on one listing venue or
  `ANY_LISTING_VENUE` (order types, times-in-force, short sales, fractional
  quantities, extended hours, bracket orders), withdrawn asset classes and
  `AccountCapability` entries (permitted asset classes, margin, short sales).
  Every answer a `Support`: `SUPPORTED`, `UNSUPPORTED` or `UNDECLARED`.
  Contradictory declarations refused; `declaration_id` independent of listing
  order.
* `order_requirements` — what one order needs, with short selling and fractional
  quantities derived from the order — and `ExecutionRequirements`.
* `check_compatibility` → `CompatibilityReport` of `CapabilityCheck`s (dimension,
  level, answer, reason): `COMPATIBLE` only when every check is supported,
  `INCOMPATIBLE`, or `UNDETERMINED` — never compatible. `supports` answers one of
  thirteen flat capabilities for a stated scope.

### The order lifecycle — `alphalab.core.lifecycle`

* `ExecutionEventKind`: twelve normalized events — eight about an order, two
  about the account, two about the connection — and their families.
* `ORDER_TRANSITIONS`, the one table of legal moves, read by
  `oms.order.Order` and by the venue boundary; `next_order_status`,
  `reachable_statuses`, `TERMINAL_ORDER_STATUSES`, `WORKING_ORDER_STATUSES`,
  `CANCEL_REQUESTABLE_STATUSES`.
* `classify_order_event` → `TRANSITION`, `DUPLICATE`, `STALE` or `CONFLICT`.

### The venue boundary — `alphalab.broker`

* `VenueEvent` and `apply_venue_event` / `apply_venue_events` /
  `classify_venue_event`: every reported event gets one `LifecycleOutcome` —
  `APPLIED`, `DUPLICATE`, `STALE`, `CONFLICT`, `UNKNOWN_ORDER` or `INVALID` —
  with `is_break` and `resync_required`. A fill before its acknowledgement is
  applied and records the acknowledgement it implies; fills converge in any
  delivery order; nothing is appended to `BrokerState.events`.
* `CancelRequest` and `ModifyRequest` with content identities, and
  `issue_cancel` / `issue_modify` against a caller-held `RequestLedger`: `NEW`,
  `DUPLICATE` (a retry is not a second request) or `REFUSED`.
* `VenueSnapshot` and `reconcile_snapshot`: freshness judged first (`CURRENT`,
  `PREDATES_MIRROR`, `TOO_OLD`, `FROM_THE_FUTURE`), then orders, fills,
  positions, balances and account identity compared, thirteen divergence kinds,
  duplicated evidence reported, `reconciliation_id`.
* `BROKER_STATUS_EQUIVALENTS` (moved from `lifecycle.reconciliation`, the same
  object re-exported), `BROKER_LOCAL_EQUIVALENTS`, `canonical_status` and
  `validate_replace_request`.

### Execution algorithms — `alphalab.execution.algorithms`

* `TWAP`, `VWAP` (on a supplied, attributed `VolumeProfile`; an incomplete one
  refused or, chosen, planned on time and recorded), `Participation` (a share of
  observed volume, minimum and maximum children, a stated end-of-window rule),
  `Slicing` (by size or count) and `Iceberg` (one visible tranche; iceberg-like,
  no venue's reserve order emulated).
* `Urgency`: the trajectory `F(x) = 1 − sinh(κ(1 − x))/sinh(κ)`, stated not
  estimated, in 34-digit decimals; whole increments by the largest remainder
  method; `plan_schedule` → `ExecutionSchedule`.
* `start_algorithm`, `release_children` (top-up to the trajectory, one child per
  call), `record_child_execution` (idempotent), `record_child_outcome`,
  `cancel_algorithm`; `ChildOrder` carries the parent's strategies unchanged.
  Configuration, run and schedule identities.

### Route selection — `alphalab.execution.routing`

* `select_route` over supplied `VenueQuote`s and `VenueProfile`s (capability
  declaration, v3.3 cost model, latency) under a `RoutingPolicy` (lowest all-in
  cost or best quoted price, maximum quote age, optional latency cap, split,
  partial, excluded venues). Every venue a `RouteCandidate` —
  `ELIGIBLE`, `INELIGIBLE`, `INSUFFICIENT_EVIDENCE` or `EXCLUDED` — with its
  reason; decisions `ROUTED`, `PARTIAL`, `INFEASIBLE` or `INSUFFICIENT_EVIDENCE`;
  split legs re-priced at the quantity taken; `explanation()`; policy, evidence
  and decision identities independent of listing order.

### Execution quality — `alphalab.execution.quality`

* `OrderExecution` over the canonical `OrderRequest` and `ExecutionReport`s,
  with `ExecutionBenchmarks`, an `OrderTimeline` and fill midpoints.
* `implementation_shortfall` (delay, trading, explicit and opportunity
  components, basis points, and each strategy's share), `measure_slippage`
  against a named reference, `fill_quality`, `measure_latency` (clock sources
  named, mixed clocks flagged), `rejection_rate` over resolved submissions,
  `venue_quality`, and `execution_quality_report` — per-currency totals, and one
  reporting-currency total only through a supplied converter with every
  conversion recorded.

### Runtime and lifecycle joins

* `runtime.route_child_order` sends an algorithm child as a venue order for its
  parent, behind five gates (connection, parent not routed whole, the child the
  parent's and within what it has unfilled, not already bound, capability);
  `ChildOrderBindings` (with `from_mirror`) and `child_broker_order_id`.
  `route_order` gains a keyword-only `capability=` gate; `RoutingRefusal` gains
  `CAPABILITY_MISMATCH`, `INVALID_CHILD` and `PARENT_ROUTED_DIRECTLY`.
* `lifecycle.broker_capabilities_from` projects a declaration onto the v3.5
  `BrokerCapabilities` for the markets a deployment trades, refusing anything
  undeclared; `reconcile_execution_state(children=)` reconciles a parent worked
  in children; `research_configuration_with_execution` writes
  `execution.<name>.algorithm` and `routing.<name>.policy` into a fingerprint's
  research settings (the fingerprint key is unchanged).
* `core.split_by_contribution`: the v2.6 strategy split, shared by P&L
  attribution and execution-cost attribution.

## Changed

Additive, except these corrections — each a state no venue can report, or an
input the result has no way to describe, now refused:

* `oms.order.Order` asks the transition table, keeping every refusal message it
  had, and adds the arithmetic a status cannot express: `fill` must complete the
  order exactly, `partial_fill` must leave quantity working, a fill must be
  positive, and `replace` must leave something to work. Until now `fill`
  accepted a short or an excess quantity — a `FILLED` order with quantity still
  working, or a negative remainder. **A caller that passed
  `fill_status=FULL_FILL` with a `fill_quantity` short of the order, or a
  `StaticFill(FULL_FILL, quantity)` below it, now gets `InvalidTransitionError`;
  use `PARTIAL_FILL`.** A venue overfill reaching `apply_broker_execution` is
  refused the same way, as `classify_execution` has refused it at the mirror
  since v2.3.
* A fill on an order whose cancel is pending keeps it pending — in the OMS table
  and in `broker.reconciliation.apply_execution`, which had dropped the marker.
* `validate_cancel_request` refuses every terminal status, `EXPIRED` included;
  `PaperBroker.replace_order` validates an amendment as an amendment.
* `broker.reconcile` refuses two remote records for one order or symbol, and a
  remote account in another currency, instead of collapsing the first and
  subtracting the second.
* `split_realized_pnl` computes in a fixed decimal context; every figure under
  the default context is unchanged.

`broker`, `core`, `common`, `execution`, `runtime` and `lifecycle` export the
new names; `allocation` re-exports the moved protocols as the same objects. No
default moved and no schema was touched.

## Found during this release

* **The OMS and the broker mirror disagreed about a fill during a pending
  cancel.** The OMS refused it — unreachably, since nothing in the OMS entered
  `CANCEL_PENDING` — and the mirror applied a partial one by forgetting the
  cancel, which invites a second cancel for an order that has one in flight.
  One table now decides both.
* **`validate_cancel_request` left `EXPIRED` out of its list of terminal
  statuses**, so an expired order could be cancelled; **`PaperBroker.replace_order`
  reused the cancel validation**, so it accepted an amendment to a quantity at
  or below what had filled, or to a negative price.
* **`reconcile` collapsed duplicated remote records silently**, the last one
  winning, **and subtracted a venue account's cash in another currency** from
  the mirror's as though they were one unit.
* **The OMS order's fill arithmetic** accepted the four states listed under
  *Changed*; a zero fill on an unfilled order divided zero by zero.
* **The strategy split used the caller's decimal context**: a thread that had
  lowered its precision raised `InvalidOperation` or rounded shares
  differently. Found by the context-independence invariant.
* **Two quadratic paths in the v3.9 draft**, found by the complexity guards: a
  declaration's identity rendered on every compatibility check (16.0× for a 4×
  input), now computed once; and duplicate detection by `list.count`, now a
  `Counter` everywhere. Each guard was run against the defect it guards and
  failed.
* **A design decision the ordering invariant forced**: refusing an
  `ORDER_FILLED` whose quantity left the mirror's order working broke the
  additivity that makes out-of-order fills converge. The quantities decide; the
  disagreement is recorded in the decision's reason.

## Tests

`tests/regression/test_v39_invariants.py` (58) — one home per concept; no
package or package edge added; the OMS and the venue boundary reading one
table; terminal statuses absorbing; every event stream idempotent under replay
and convergent under reordering; no applied event making a transition the table
lacks; compatibility true only when every check is; schedules summing exactly
and never straying an increment from their trajectory; routes selecting only
eligible venues, independent of listing order; shortfall decomposing exactly
with shares summing to it; every injected snapshot divergence reported as what
it is; every identity reproduced across hash seeds and working directories in
fresh interpreters; no clock, entropy, environment, transcendental or ambient
decimal context; no vendor, network, secret-bearing field, snapshot owner,
schema constant or runtime dependency; every new name exported.

`tests/regression/test_v39_complexity.py` (7) — growth ratios for capability
checks, a venue event stream, a many-slice schedule, slicing by count, route
selection, snapshot reconciliation and venue quality, with the stabilized
method; each fails against the quadratic implementation it guards (10.1× to
16.0× for a 4× input, against an 8× bound).

`tests/integration/test_v39_capabilities.py` (17) — two strategies netted into
one parent under `EXTERNAL` routing; a TWAP with a capability check and a route
decision per child; normalized venue events, a redelivered fill, a partial
expiry caught up, a rejected order, a capability refusal, a disconnect and a
reconnect; an iceberg cancelled mid-way with the retried cancel recognised;
snapshot and book-to-mirror reconciliation, and planted breaks found; shortfall,
latency, rejection rate and venue quality; attribution across both strategies;
every identity rebuilt identically.

Unit suites for every new module (585 tests, among them every cell of the
transition table checked against the OMS and the classifier) and seven new
sections of `test_shared_names_stay_distinct.py` (7). Pins for `route_order`
and `reconcile_execution_state` updated to their intent.

Total: **6,713 → 7,387** passing, 0 skipped, 0 warnings.

## Benchmarks

`benchmark_execution_contract.py` — capability checks against thousands of
declared accounts; every status event classified; a venue event stream over
thousands of orders; TWAP and VWAP schedules at 100 and 400 slices, straight and
front-loaded; TWAP, VWAP, participation, slicing and iceberg runs child by
child; route selection over hundreds of venues with and without a split;
snapshot reconciliation and cancel requests over thousands of orders; shortfall
over thousands of fills, venue quality over tens of thousands of outcomes and a
two-currency quality report. Every path is linear.

## Examples

`61`–`65`: the broker capability model; the normalized execution lifecycle;
execution algorithms; smart routing from local venue evidence; and execution
analytics end to end — strategy, order, algorithm, capability check, normalized
venue reports, reconciliation and measurement in one run. They share
`examples/_execution_world.py` and a scripted stand-in venue, fetch nothing,
name no vendor and print the same figures on every machine.

## Still external

Venue connectivity and every vendor protocol; the capability declaration for a
real venue; quotes, volume profiles, printed volume and benchmark prices; FX
rates; the mapping from adapter and account labels to credentials. AlphaLab
defines the contract an adapter meets; the adapter is the application's.

## Deliberately not built

No named broker SDK, API or credential, no OAuth, API key, token or vendor
message structure; no RedDesk or iluvtrade logic, marketplace, licensing or
payment logic; no user identity; no LLM dependency; no network-dependent
routing or analytics; no default urgency, quote age or tolerance; no claim of
best-execution compliance. Deferred, each a decision of its own: a venue
sequence number on orders and ordering of amendments, positions and balances by
it; persisting child bindings and the request ledger; a book-to-mirror
reconciliation across several brokers' accounts; an optimal split under fixed
fees or non-linear impact; estimating urgency; randomized iceberg tranches.

---

# [3.8.0] - 2026-09-27

**Advanced portfolio and risk: constrained construction, risk budgets,
multi-strategy books, cross-strategy risk and capital allocation — every
answer's inputs, units and currency stated.**

The eighth capability release on the frozen architecture. v3.7 let research use
information other than prices without looking ahead; this answers what a desk
running several strategies asks next — what to own, where the risk comes from,
what the strategies have in common, and how much capital each one gets.

No package is added. The risk model becomes values with identities in
`alphalab.analytics`, which also gains risk budgets and cross-strategy risk;
`alphalab.portfolio_optimizer` gains constrained construction and Black–Litterman;
`alphalab.portfolio` gains multi-strategy books; `alphalab.allocation` gains
capital plans; and `factor_library`, `api` and `lifecycle` gain the joins. Three
package edges are added — `portfolio_optimizer → analytics`, `portfolio → core`,
`api → instrument` — none of which closes a cycle. No snapshot schema changes,
no durable state is added, and every v3.1 through v3.7 invariant holds.

The decisions are recorded in
[`ADR-0043`](docs/ADR/0043-advanced-portfolio-and-risk-construction-risk-budgets-multi-strategy-books-cross-strategy-risk-and-capital-allocation.md).

## What was missing

Construction was four closed forms and a projection applied afterwards, which
clipped and spread weights rather than optimizing over constraints and ignored a
sector cap without saying so; there was no risk parity (inverse volatility is
not it), no maximum diversification, robust or Black–Litterman construction, no
factor, group, turnover or gross constraint, and no notion of infeasibility.
Risk could be decomposed by asset and grouped no other way. A portfolio held one
book of record per run and could not keep several strategies apart inside it.
Nothing compared strategies, and nothing divided capital between runs. The
covariance every one of these would read existed only inside v3.3's functions,
as a mapping with no currency, period or identity.

## Added

### The risk model — `alphalab.analytics.risk_model`

* `CovarianceMatrix`: assets, values, the **currency** its returns were measured
  in, the **period** each spans, source, observations and derivation, all in
  `covariance_id`. `from_rows`, `of` (refuses a missing cell) and `sample`
  (pairwise, over aligned series). `definiteness()` classifies it as positive
  definite, singular or indefinite by a rank-revealing Cholesky and reports the
  rank, pivot ratio and zero-variance assets; `require_positive_definite`.
  `with_ridge` and `with_diagonal_shrinkage` derive a new matrix naming its
  parent and rule; `restricted`; `correlation()` gives a `CorrelationMatrix`
  carrying its basis.
* `FactorLoadings` (a full rectangle, a lineage per factor) and `Classification`
  (any dimension, a named source, and an unclassified asset refused rather than
  bucketed).
* `euler_decomposition` → `RiskContributions` (marginal, total and relative
  contributions, with the reconciliation residual), `portfolio_factor_exposures`
  and `herfindahl_index` — each the one implementation of its arithmetic.

### Construction — `alphalab.portfolio_optimizer`

* `construct(ConstructionProblem)` for `MinimumVariance`, `MeanVariance` (an
  optional volatility cap, met by bisection on risk aversion and reported as
  `effective_risk_aversion`), `MaximumDiversification` (long only),
  `RiskParity` (equal, or exact `Decimal` budgets summing to one) and
  `RobustMeanVariance` over an `EllipsoidalUncertainty` (with `of_sample_mean`) or
  a long-only `BoxUncertainty`.
* `ConstraintSet`: net exposure, `WeightBounds` with overrides, concentration,
  gross exposure, `GroupBound` over any classification, `FactorBound` (neutral
  or banded), `TurnoverLimit` from a stated book, `NotionalLimits` in money, and
  a volatility cap. `SolverSettings` states both tolerances and the step budget.
* One dual active-set solver (Goldfarb–Idnani) for every quadratic objective:
  turnover and gross limits as exact facets generated lazily; `OPTIMAL` only
  when the KKT certificate verifies; `INFEASIBLE` naming the conflicting
  constraints; no weights for any other status.
* `ConstructionResult` with `ConstructionDiagnostics` — binding constraints,
  conflict, largest violation, stationarity, pivot ratio, variance, volatility,
  expected and worst-case return, diversification ratio, exposures, turnover,
  Euler contributions, factor and group exposures, budget deviation — and
  `problem_id` / `result_id`, independent of the order constraints were listed
  in. `ExpectedReturns` carries its currency, period and source.
* `black_litterman(BlackLittermanModel)` from an `EquilibriumPrior` (supplied
  market values and risk aversion) or a `SuppliedPrior`, a required `τ` and
  `InvestorView`s with stated variances (`view_variance_from_prior` computes the
  common convention when called) → `BlackLittermanPosterior` with the posterior
  mean, its uncertainty, the predictive covariance and per-view diagnostics.

### Risk budgets and cross-strategy risk — `alphalab.analytics`

* `evaluate_risk_budget`: exposure lines decomposed once and grouped by `ASSET`,
  `STRATEGY`, `SECTOR`, `COUNTRY` and `CURRENCY`, every dimension summing to the
  portfolio's volatility; each bucket's net and gross exposure, capital share,
  contribution and share, and a currency bucket's native exposure. `RiskBudget`
  of `BudgetLimit`s (a maximum, minimum and/or target, `ABSOLUTE` or `RELATIVE`)
  judged `WITHIN`, `AT_LIMIT`, `BREACHED` or `BELOW_MINIMUM` under a tolerance
  with no default. Reported, never enforced.
* `strategy_return_correlation` (one currency and period, or refused),
  `strategy_overlap` (Jaccard, same-direction and opposing overlap, overlap
  shares, cosine, exposure correlation), `factor_crowding` (alignment,
  concentration and aligned strategies per factor, and pairwise factor-exposure
  cosines), `common_exposures` (by instrument, currency or classification),
  `capital_concentration` and `capital_overlap`.

### Multi-strategy books — `alphalab.portfolio.multi_strategy`

* `StrategySleeve.from_portfolio_state`, `MultiStrategyBook` with `holdings`
  that keep every strategy's `StrategyContribution`, crossed quantity and
  opposition, and `with_sleeve` / `with_updated_sleeve` / `without_strategy`.
* `value_book` into one reporting currency through `FxRates.convert`, every
  conversion kept, with `StrategyValuation`, `InstrumentValuation`, native and
  translated exposure per currency, and `valuation_id` — reconciling to the
  cent; refused without rates, with a missing pair or with a rate dated after the
  valuation.

### Capital allocation — `alphalab.allocation.capital`

* `CapitalAllocationPlan` of `CapitalAccount`s (identifier, vendor-neutral
  broker label, currency, available and reserved), `CapitalPlacement`s
  (strategy, market, account), a rule — `FixedAmounts`, `PlacementWeights` with
  a required source, or `EqualWeights` — `CapitalLimit`s on strategy, market,
  broker, account or currency, an `OversubscriptionRule` and a granularity.
* `allocate_capital`: allocated in each account's currency, plan-wide figures
  converted through a `CurrencyConverter` (which `FxRates` satisfies) with every
  conversion recorded, `available = reserved + allocated + unallocated` exactly,
  refused whole when an account is oversubscribed unless `PRO_RATA` is stated
  (and then the scale recorded), limits never met by scaling, allocations floored
  to the granularity.
* `reserved_capital` reads committed capital from the one reservation ledger;
  `capital_budget` turns one account's allocation into the `CapitalBudget` its
  run is given.

### Joins — `alphalab.factor_library`, `alphalab.api`, `alphalab.lifecycle`

* `loadings_from_panels`: a cross-section of factor-library panels as
  `FactorLoadings`, every transform in the lineage.
* `api.sector_classification` (current or historical, every source named) and
  `api.currency_classification`, read from the instrument registry.
* `research_configuration_with_portfolio`: construction and capital identities
  in a fingerprint's research settings (`portfolio.<name>.problem|result`,
  `capital.<name>.plan|allocation`); the fingerprint key is unchanged.

## Changed

Additive, except six narrow corrections to the v1 construction engine, each of
the class v3.1 and v3.4 set the precedent for — a figure produced where a
refusal or the stated figure belonged:

* `PortfolioAdapter.dict_to_covariance_matrix` and `dict_to_expected_returns`
  **refuse a missing entry** with `OptimizationError`; they read it as `0.0`.
* `apply_weight_constraints` **refuses `max_sector_exposure`**, which it cannot
  apply and had ignored, and **refuses lower bounds that force the weights above
  the target**, which it had returned as though the constraints held. A shortfall
  is still cash, as before.
* The manager's cost estimate **includes `CostModel.spread_rate`**, which nothing
  had read; `TransactionCostEstimate` gains `estimated_spread` as its last field,
  defaulting to zero. Example 06's estimated cost rises from $292.67 to $316.00.
* `ConstraintViolated` reports the weight the constraints moved,
  `sum |new − old|`, rather than the constant `1.0`.
* `validate_risk_constraints` says it checks three of `RiskConstraints`' six
  fields; its behaviour is unchanged.

v3.3's `covariance_matrix`, `correlation_matrix`, `portfolio_volatility`,
`risk_contributions`, `concentration` and `factor_exposure` now call the risk
model's arithmetic, written as the same expressions in the same order: **every
number they return is unchanged**, compared float for float by a regression
test. `analytics`, `portfolio`, `portfolio_optimizer`, `allocation`,
`factor_library`, `lifecycle` and `api` export the new names; no default moved
and no schema was touched.

## Found during this release

* **Five v1 construction-engine defects**, above — each a number produced where
  the architecture requires a refusal.
* **Three per-call rescans in the new code**, found while writing the complexity
  guards: `FactorLoadings.loading` / `row` and `Classification.label` built a set
  of every asset on each call, so a factor exposure over a whole universe cost
  the universe squared (20× for a 4× input); a risk budget scanned a dimension's
  buckets for every limit; notional limits located each asset by a linear
  search. Each is now an index, and each guard was run against the defect it
  guards and failed.
* **Two names that would have collided in the workflow v3.8 adds**: the capital
  rule ships as `PlacementWeights`, not a second `TargetWeights`, and a
  risk-budget limit as `BudgetLimit`, not `RiskLimit` beside `RiskLimits`.
* **Documentation that described what was not built**: `docs/ARCHITECTURE.md`
  and `docs/EXAMPLES.md` listed risk parity among v1's methods, and
  `ARCHITECTURE.md` named four protocols — including an optimizer protocol —
  that do not exist; `nowandfuture.md` still said a future-dated FX rate was not
  refused, two releases after it was. Each is corrected.

## Tests

`tests/regression/test_v38_invariants.py` (258) — one home per concept; the
edge sets of `portfolio_optimizer`, `analytics`, `allocation`, `portfolio`,
`lifecycle` and `common`; v3.3's decomposition recomputed with its own
expressions and compared exactly; no clock, entropy, environment or
platform-dependent transcendental on any v3.8 path; every identity reproduced in
fresh interpreters with different hash seeds and working directories;
**constructions checked against their constraints evaluated directly, and against
an exhaustive exact-rational enumeration that proves infeasibility**; risk
budgets conserving volatility along every dimension; books reconciling in every
currency; capital reconciling exactly, never negative and never quietly scaled;
deterministic JSON; no durable state, schema constant, vendor, network or
secret-bearing field.

`tests/regression/test_v38_complexity.py` (6) — growth ratios for factor
crowding, a risk budget with a limit per strategy, book valuation, capital
allocation, common exposures and overlap, timed with the stabilized method; each
fails against the defect it guards (11× to 20× for a 4× input, against an 8×
bound) and all pass with every core busy.

`tests/integration/test_v38_capabilities.py` (20) — three strategies run through
the execution path in dollars and euros; risk parity across their returns; a
capital plan funding their production runs from a reservation ledger; their
sleeves as one book valued through FX; a five-dimension risk budget with
registry sectors; overlap, crowding from real factor panels, common exposures
and capital concentration; a factor-neutral, sector-capped rebalance;
Black–Litterman; every identity rebuilt identically; and a fingerprint naming
the construction and the capital.

Unit suites for every new module (296 tests), including a solver checked against
exact rational enumeration on 320 generated programs and Black–Litterman against
the exact precision form; seven new tests in
`test_optimizer_inputs_are_refused.py`; and eight new tests in seven new sections
of `test_shared_names_stay_distinct.py`.

Total: **6,118 → 6,713** passing, 0 skipped, 0 warnings.

## Benchmarks

`benchmark_portfolio_risk.py` — construction for every objective and a
factor-neutral, capped rebalance at 25 and 50 assets; risk-budget aggregation;
multi-strategy holdings and identity; multi-currency valuation in two reporting
currencies; cross-strategy correlation; factor crowding and overlap; capital
allocation over thousands of placements. Every aggregation is linear; the solver
is cubic in the universe and takes on the order of ten milliseconds at fifty
assets.

## Examples

`56`–`60`: portfolio construction; risk budgeting; a multi-strategy,
multi-currency portfolio; cross-strategy risk; capital allocation across
strategies, markets, brokers, accounts and currencies. They share
`examples/_portfolio_world.py` — eight instruments in dollars, euros and yen,
returns from a written-out integer recurrence, rates from a named desk — fetch
nothing and print the same figures on every machine.

## Still external

Expected-return forecasts, market values for an equilibrium prior, views and
their confidence, countries, the operator's sector data, FX rates, account
balances, and the mapping from a broker or account identifier to an adapter and
its credentials. AlphaLab estimates a sample covariance and nothing else.

## Deliberately not built

No broker-specific SDK, API or credential — "broker" is an allocation dimension
and an identifier; no RedDesk logic, marketplace ranking, licensing or payment
logic; no user or application identity; no Quant-Mind or OpenBB integration; no
LLM dependency; no network-dependent calculation. No default risk aversion, `τ`,
view confidence, tolerance, shrinkage intensity or market portfolio; no silent
scaling of capital; no enforcement in a risk budget; no order generation from a
construction. Deferred, each a decision of its own: covariance estimators beyond
the sample, cardinality and lot-size constraints, transaction costs in the
objective, CVaR or drawdown objectives, multi-period construction, caps on a
bucket's risk contribution inside other objectives (not a convex constraint;
risk budgets enter construction as exact budgets or a volatility cap),
exchange-rate return factors, per-strategy sub-ledgers and per-strategy capital
ceilings on the execution path.

---

# [3.7.0] - 2026-09-26

**Advanced quant research: event-driven research, alternative data with
provenance, point-in-time fundamentals, regime detection and adaptive
strategies — all on one statement of when information became knowable.**

The seventh capability release on the frozen architecture. v3.6 made a strategy
version evaluable by somebody else; this lets research use information other
than prices without looking ahead, and lets a strategy learn without becoming
irreproducible.

No package is added. The point-in-time core in `alphalab.common` is extended,
`alphalab.alt_data` becomes the point-in-time foundation for external
information and stays a leaf over `common`, and new modules land in
`factor_library`, `research`, `strategy`, `lifecycle` and `api`. No ownership
boundary moves, no snapshot schema changes, no durable state is added, and every
v3.1 through v3.6 invariant holds.

The decisions are recorded in
[`ADR-0042`](docs/ADR/0042-point-in-time-research-events-alternative-data-fundamentals-regimes-and-adaptive-strategies.md).

## What was missing

Nothing could say **when a piece of information became knowable**. Events had
no canonical form and none of the shapes that existed recorded an availability
instant. Alternative data had quality metadata but no source identity, version
or bytes, and `known_as_of` assumed every record had a release date. Fundamentals
were a `FundamentalSnapshot` a caller assembled by hand, with nothing keeping a
fiscal period, a publication, an availability instant and a restatement apart.
Regimes were labels a caller supplied. And a strategy that learned kept its
history in a mutable attribute the run snapshot could not see.

## Added

### The point-in-time core — `alphalab.common.point_in_time`

* `PointInTimeStamp`: observed, available, effective and ingested instants, with
  an `AvailabilityBasis` — `DECLARED`, `DERIVED` by a named rule, or `UNKNOWN`,
  which is **never visible** and always counted.
* `VisibilityRule`: `PUBLICATION` (what the world could know) and `INGESTION`
  (what this system could know). Inclusive; an effective date never makes a
  fact visible before it was known.
* `PointInTimeIndex`: selections by bisection over knowledge instants.
  `known_as_of` is unchanged.

### External information — `alphalab.alt_data`

* `ExternalObservation`, `InformationEvent` and `FundamentalObservation`: one
  canonical record per kind, an open dotted vocabulary, exact `Decimal` values,
  revisions as vintages, content-addressed identities.
* `ObservationSource`: source id and version in every record's identity; the
  bytes' digest in the identity of the set read from them; retrieval instant and
  v1 `DataProvenance` recorded, never hashed. `observation_from_release` lifts
  v1's typed categories.
* `ObservationSet` with a derived version, checked vintages and lineage through
  `restrict_subjects`, `restrict_observed`, `known_by` and `originals_only`;
  `ObservationView` indexed globally, per series and per figure; `VintagePolicy`
  `AS_KNOWN` / `ORIGINAL` and no hindsight policy (`restatements` is hindsight,
  by name).
* `place_in_session` / `place_record`: where an instant falls in a venue's day
  and when it can first be traded, through a structural calendar protocol.
* Fundamentals: `FiscalPeriod`, `statement_as_of`, `trailing_twelve_months`
  (four consecutive quarters; a balance-sheet item refused), `aggregate_timeline`,
  `fundamental_inputs_as_of`, `valuation_metrics` (a supplied price observed no
  later than the research instant), `financial_ratios`, `year_over_year_growth`,
  `restatements`. Undefined figures are `None` with a reason; units are checked;
  arithmetic runs in an explicit `Decimal` context.

### Research — `alphalab.factor_library`, `alphalab.research`

* Knowledge frames: `observation_frame`, `event_frame` and `fundamental_frame`
  sample the latest knowable figure per subject on a `ResearchClock` — not a
  forward fill — with a stated staleness bound and full lineage;
  `align_prices` is the checked join to the prices a frame was sampled on;
  `divide_frames`; `fundamental_snapshot_as_of` produces the
  `FundamentalSnapshot` the v2 style factors read.
* `event_study`: events anchored at the first observation at or after the first
  tradable instant after they became knowable; corrections and events of unknown
  availability excluded by name; `RAW`, `MARKET_ADJUSTED` and `MEAN_ADJUSTED`
  models; clustering reported; no p-value.
* Regime detection: `RegimeDefinition` with persistence, `ThresholdRule`,
  `TrailingQuantileRule`, `CompositeRule`; `classify_regimes`,
  `regime_series_from_features`, a reconstructable `RegimeState`, transitions,
  `regime_profile`, and `labels_by_instant` for the v3.2 conditional
  diagnostics. Labels are the caller's.
* `ResearchStudy.inputs`: role → identity of every non-price input, rendered
  only when present, so every earlier study id is unchanged.

### Adaptive strategies — `alphalab.strategy`

* `AdaptiveConfiguration`, `AdaptiveObservation`, `AdaptiveState` (immutable,
  hash-chained lineage, derived `state_id`), `AdaptiveTransition`,
  `AdaptiveDecision`; `apply_update`, the one pure function that moves a state;
  `replay_updates` and `AdaptiveReplay` (`replay_id`, `verify`);
  `checkpoint` / `restore`, which refuses an edited checkpoint.
* Cadence (`EVERY_OBSERVATION`, `EVERY_N_OBSERVATIONS`, `MINIMUM_INTERVAL` of
  event time), strict ordering with late observations refused and reprocessed
  from a checkpoint, `DecisionTiming`, `AdaptationMode.FROZEN`, and a warmup
  that withholds rather than zeroes.
* `ExponentialMeanRule`, `TrailingZScoreRule`, `RecursiveLeastSquaresRule`.
* `AdaptiveStrategy`: the engine on the execution path. A backtest ends in the
  state a research replay over the same bars reaches, and the run snapshot —
  and so `digest_run` — commits to every update.

### Lifecycle and ingestion — `alphalab.lifecycle`, `alphalab.api`

* `research_configuration_with_adaptive`: the adaptive configuration and
  starting state in a fingerprint's research settings; the canonical key is
  unchanged. `ExternalInput.AUXILIARY_DATA` lists each study input a rerun needs.
  `assess_adaptive_replay` answers `REPRODUCED`, `INPUTS_DIFFER` or `DIVERGED`
  with the first divergent observation.
* `observation_source`, `ingest_observations`, `ingest_events`,
  `ingest_fundamentals` with an explicit availability rule
  (`AvailabilityFromColumn`, `AvailabilityAfterLag`, `AvailabilityAtNextOpen`,
  `AvailabilityNotDeclared`) and a declared `TimestampReading`;
  `lift_wire_records` with the wire timestamp's meaning declared.

## Changed

Additive only; every change to an existing surface adds to it. `ResearchStudy`
gained `inputs` (default empty, and the identity is unchanged when empty);
`data.validation.FindingKind` gained `INCONSISTENT_RECORD`;
`lifecycle.ExternalInput` gained `AUXILIARY_DATA`; `alt_data` gained
`PointInTimeError` and `strategy` `AdaptiveStateError` and
`AdaptiveOrderingError`; `common.point_in_time` gained the stamp, rule and index
beside an unchanged `known_as_of`. No default moved, no schema was touched, and
every v3.6 fingerprint and every earlier study id still verifies.

## Found during this release

* **v3.2's IC and diagnostics refuse a factor and returns from different
  datasets**, which a factor built from external information always is. The
  guard stands; `ResearchClock` records the price dataset a frame was sampled
  on and `align_prices` joins the two by a checked, jointly derived identity.
* **The first `vintage_as_of` scanned its series' visible history on every
  call** — found by this release's benchmark, fixed before release with a
  per-figure index read through the one visibility rule, and held flat by a
  regression test across sixteen times the history.
* **A timing backstop measured the test session rather than the code.**
  `test_lifecycle_registry_complexity.py` timed its small and large runs one
  after the other on the wall clock with the collector running. By the time the
  full suite reaches it the heap holds ~190,000 tracked objects, and every
  8,000-entry sample triggered a full collection over all of them while the
  2,000-entry sample mostly did not: a linear registry read 5.1x instead of
  4.0x, and with every core busy the file failed 8 of 60 comparisons at up to
  8.9x against its 8x bound — the failure a full-suite run met. The registry is
  linear: CPU time per operation is flat from 1,000 to 64,000 operations, with
  no copy-on-branch. The file now times CPU time wherever the platform keeps it
  finely, with the collector off and the two sizes interleaved; the sizes, the
  8x bound and every assertion are unchanged, it failed none of 640 comparisons
  under the same loads, and each test still fails against the defect it guards
  (11x to 16x). Seven other timing backstops share the old method; see
  `nowandfuture.md` section 20.

## Tests

`tests/regression/test_v37_invariants.py` (63) — one home per concept; the
`alt_data` leaf, `strategy` and research-layer import rules; **every selection
checked against a brute-force reading of the rule on generated histories, and no
vintage read, frame point, event anchor, trailing figure or regime label
reaching past its instant**; no
clock, entropy or environment on any v3.7 path; every identity reproduced in
fresh interpreters with different hash seeds **and working directories**;
deterministic JSON; no durable state or schema constant; pre-v3.7 study and
fingerprint identities unchanged; the prohibited-integration, network, secret
and dependency boundary.

`tests/regression/test_v37_complexity.py` (8) — growth ratios for set
construction, visibility queries, single-figure reads, knowledge and
fundamental frames, regime classification, adaptive replay and event studies.

`tests/integration/test_v37_capabilities.py` (13) — ingested events, news and
filings through event studies, knowledge frames, fundamentals, regimes and a
study manifest naming every input; an adaptive strategy through the execution
path matching its research replay, fingerprinted, manifested, reproduced by a
rerun and certified `DETERMINISTIC`, `REPRODUCIBLE` and `REQUIRED_DATA`.

Unit suites for every new module (358 tests), and seven new sections in
`test_shared_names_stay_distinct.py`.

Total: **5,669 → 6,118** passing, 0 skipped, 0 warnings.

## Benchmarks

`benchmark_point_in_time_research.py` — ingestion, set construction and
verification, visibility and vintage queries, knowledge frames and the price
join, fundamentals and fundamental frames, event studies, regime detection.
`benchmark_adaptive_research.py` — replays of all three rules at two cadences,
single steps, the replay record, checkpoint round trips and assessment. Every
path is linear; an adaptive step — checking the payload and deriving the next
state's lineage and identity — costs roughly 25–40 µs.

## Examples

`50`–`55`: event-driven research; alternative data with provenance;
fundamental research; regime detection; an adaptive strategy; reproducible
adaptive replay (checkpoints restored in a second interpreter, a late
observation reprocessed, replays assessed, an adaptive backtest's manifest
reproduced). They share `examples/_point_in_time.py` and
`examples/_adaptive_evidence.py`, fetch nothing and print the same figures on
every machine.

## Still external

The data and its bytes, vendor delivery and a vendor's line-item names, prices
for valuation, calendar holidays, and every rule a caller writes. AlphaLab
identifies, checks and computes; it fetches nothing and reads no clock.

## Deliberately not built

No vendor API or adapter, credential or network access; no LLM or AI-service
dependency; no Quant-Mind, OpenBB or RedDesk integration and no marketplace
logic; no broker SDK. No regime taxonomy, no p-value in an event study, no
forward fill of prices, and no default availability, calendar, staleness bound
or vintage policy. Deferred, each a decision of its own: statistical regime
models, execution-path delivery of external observations, and a streaming
observation set.

---

# [3.6.0] - 2026-09-26

**Strategy evaluation: fingerprints, reproducible research artifacts,
certification primitives and portability — the evidence contracts an external
research marketplace can consume.**

The sixth capability release on the frozen architecture. v3.5 carried a strategy
from research to live money; this makes a strategy version *evaluable by
somebody else*: identified immutably, its results recreatable from an explicit
manifest, its machine-verifiable properties stated with their evidence, and its
ability to move between environments checked against what each declares.

One package is deepened — `alphalab.lifecycle` — and none is added. No ownership
boundary moves, no snapshot schema changes, no durable state is added, and every
v3.1 through v3.5 invariant holds.

**AlphaLab provides the contracts; an application consumes them.** A research
marketplace such as RedDesk is the motivating consumer. Listing, publishing,
purchase, payment, subscription, ranking, search, seller and buyer accounts,
licensing and tenancy are all the application's, and none of it is here — a
regression test sweeps the new modules for it, and none of them names a
consumer.

The decisions are recorded in
[`ADR-0041`](docs/ADR/0041-strategy-evaluation-fingerprints-reproducibility-certification-and-portability.md).

## What was missing

There was **no identity for a strategy version**: `name@N` is registration
order, a specification id identifies a deployment, an evidence id a measurement,
a study id an experiment, and a class registry records a factory's *name* —
nothing said which code, with which dependencies, configured how, researched
how, on which engine. **A result could not say everything it was made from**:
a `BacktestResult` knows its data, seed and configuration and nothing about the
code or the engine, and `ValidationEvidence` cannot grow without breaking its
frozen digest. **Nothing stated a strategy's verifiable properties** with the
evidence behind each. And **nothing checked whether a strategy could move** to
an environment, although AlphaLab's four environments already share one strategy
code path.

## Added

### Strategy fingerprints — `alphalab.lifecycle.fingerprint`

* `StrategyFingerprint` and `derive_strategy_fingerprint` —
  `"<name>@<sha256>"` over `canonical_fingerprint_key`, tagged
  `alphalab.strategy_fingerprint.v1`. Five defining inputs: **code**,
  **dependencies**, **parameters**, **research configuration**, **engine**,
  plus the line name and the strategy id. The version number is not an input,
  and nothing environmental is.
* `fingerprint_for_version` — name, strategy id and parameters **derived** from
  the registered `StrategyVersion`.
* `CodeIdentity` and `code_identity_for` — package, declared version, the entry
  point **read from** `StrategyRegistration.qualified_name`, and a
  `source_digest` over relative paths. A path naming a machine is refused.
* `DependencyManifest`, `DependencyPin`, `DependencyCompleteness` —
  `EXACT_CLOSURE`, `DIRECT_ONLY`, `UNDECLARED`, declared and inside the
  identity. Exact pins only; PEP 503 name normalization; an optional artifact
  digest. AlphaLab reads no installed environment and resolves nothing.
* `EngineIdentity` and `running_engine`; `ResearchConfiguration`,
  `research_configuration`, `research_configuration_for_study`.
* `verify_fingerprint`, `fingerprint_differences` (which inputs moved) and
  `differing_parameters` — the one parameter comparison every v3.6 module uses.
* Every caller-supplied string and number is rendered with `repr`, so the
  rendering is injective; mapping order, file order and distribution-name
  spelling do not reach the identity.

### Reproducible research artifacts — `alphalab.lifecycle.reproducibility`

* `ReproducibilityManifest` — dataset version and the digest of its bytes, the
  strategy fingerprint, the recorded configuration, the seed with its
  `SeedRole`, the engine, and the result's identity — every field read from the
  authority that owns it. Tagged `alphalab.reproducibility_manifest.v1`.
* `digest_run` and `RunDigest` — a run's identity is the SHA-256 of its complete
  canonical record (`runtime.run_snapshot.capture` serialized by
  `persistence.serialize`), and its recorded configuration is the snapshot's own
  projection. Nothing re-renders a run.
* `manifest_for_run` and `manifest_for_study`. An **unseeded run is refused** —
  its identifiers came from `uuid4`, so no rerun can reproduce its record — and a
  study with no seed is recorded `ABSENT`, never given one.
* `assess_reproducibility` keeps four answers apart: identity, metadata
  completeness (`manifest_gaps`), a rerun (`RerunOutcome`: `NOT_ATTEMPTED`,
  `REPRODUCED`, `DIVERGED`, `INPUTS_DIFFER`) and external dependencies
  (`external_requirements`, never empty; a live run's venue executions are not
  recreatable). A rerun is compared only when both manifests verify — a rerun
  matching an altered record is not reproduction.

### Certification primitives — `alphalab.lifecycle.certification`

* `certify_strategy` → `CertificationReport` — eight `PropertyAssessment`s:
  `DETERMINISTIC`, `REPRODUCIBLE`, `RISK_LIMITS`, `MAX_LEVERAGE`,
  `SUPPORTED_MARKETS`, `REQUIRED_DATA`, `RESOURCE_USAGE`, `RUNTIME_BEHAVIOR`.
  Each has a status, a methodology, machine-readable evidence, findings and
  limitations. **No overall score.**
* `CertificationStatus` — `PASS`, `FAIL`, `NOT_ASSESSED`,
  `INSUFFICIENT_EVIDENCE`. Missing or inconclusive evidence is never `PASS`.
* `CertificationEvidence` carries observations — runs, repeated runs, datasets,
  manifests, runtime observations, resource measurements — and **no verdict**;
  every judgement is derived inside through `digest_run`,
  `assess_reproducibility` and `evaluate_health`.
* Leverage and drawdown are read **as the pre-trade gate reads them**
  (`RiskState.current_leverage`, `current_drawdown_pct`) at every recorded
  snapshot; an exposed book with no equity is reported unbounded, not zero.
* Runs count as evidence only when they executed this strategy alone, matched by
  the strategy id they record. Their parameters are recorded by type only
  (ADR-0023), and every run-based assessment says so in its limitations.
* `ResourceMeasurement`, `ResourceMetric`, `MeasurementBasis` (`COUNTED`,
  `MEASURED`, `ESTIMATED`), `ResourceBudget`, `resource_counts`. An estimate
  never meets a budget; there is no default budget.
* `verify_certification_report`; a deterministic `report_id`.

### Strategy portability — `alphalab.lifecycle.portability`

* `evaluate_portability` → `PortabilityReport` — one fingerprint against
  `TargetEnvironment` declarations whose capabilities are the owning types:
  `ExecutionMode`, the v3.5 `BrokerCapabilities` and `MarketAvailability`, and
  v3.4's `MarketConvention`.
* Eight `PortabilityRequirement`s — `STRATEGY_LOGIC`, `EXECUTION`, `MARKET`,
  `DATA`, `CONTRACTS`, `RUNTIME`, `RISK`, `CAPITAL` — each `SATISFIED`,
  `BLOCKED` (with the blocker named), `NOT_VERIFIED` or `NOT_APPLICABLE`.
* `PortabilityStatus` — `PORTABLE`, `NOT_PORTABLE`, `INSUFFICIENT_EVIDENCE`.
  Contract terms declared for only some traded instruments leave `CONTRACTS`
  unverified.
  Nothing is adapted: a missing capability is a blocker, never a substitution,
  and a specification that retunes the fingerprinted parameters is blocked at
  `STRATEGY_LOGIC`.
* `RuntimeProfile`; `verify_portability_report`.

## Changed

Nothing. v3.6 is additive: no public surface changed shape, no default moved, no
snapshot schema was touched, and `LIFECYCLE_SNAPSHOT_SCHEMA` is still `2`.

## Found, and deliberately not changed here

Building real evidence surfaced four properties that predate this release. Each
is stated where v3.6 meets it, and none is changed, because each fix belongs to
another authority's own decision:

* **The pre-trade position check compares units that differ.**
  `check_position_limit` adds an asset's notional exposure
  (`ExposureStatus.asset_exposure` holds market values) to an order's quantity
  before comparing with `PositionLimit.max_quantity`. A correct fix needs
  position quantities in the persisted risk state — a pipeline snapshot schema
  decision.
* **`DailyLossLimit` is never enforced**: `RiskState.daily_loss` is not
  maintained on the execution path.
* **`ExposureLimit.max_net_exposure` is read by no pre-trade check.**
* **`ingest_rows` records the source it is given.** Callers that supplied an
  empty payload — several examples and tests among them — gave different rows
  under one name *one* dataset version. A reproducibility manifest now refuses a
  dataset whose provenance records no bytes, certification's `REQUIRED_DATA`
  does not count one as verifying a declared version, and every v3.6 fixture
  records the rows' own bytes.

The three risk properties appear as explicit limitations in every `RISK_LIMITS`
assessment, so no certification claims what the gate does not check.

## Tests

`tests/regression/test_v36_invariants.py` — one home per new concept; no
redefined canonical type; evidence that carries no verdict; leverage and
drawdown through the gate's own readings; no clock, entropy or environment on
any v3.6 path (read from the syntax tree); **every v3.6 identity reproduced in
two fresh interpreters with different `PYTHONHASHSEED`s**; nothing machine-local
in an identity or an artifact; no mutation, no durable state; units named; and
the vendor, marketplace and dependency boundary.

`tests/regression/test_v36_complexity.py` — growth ratios for fingerprinting,
source digests, run digests, certification, resource usage and portability.

`tests/integration/test_v36_capabilities.py` — one ingested panel through a real
v3.2 study, a registered version promoted on real backtest evidence and
deployed, a paper run and a live run against `PaperBroker`, then manifests,
certification, portability, comparison and reconciliation, checking that
identity, lineage, parameters, seed, engine and configuration survive every hop
and that no clock or path reaches an identity.

Unit suites for each module, and four new sections in
`test_shared_names_stay_distinct.py`: five content identities, two manifests,
three ways of checking a strategy, and parity against portability.

Total: **5,399 → 5,669** passing, 0 skipped, 0 warnings.

## Benchmarks

`benchmark_strategy_certification.py` — fingerprinting (and repeated
fingerprinting), source digests, run digests and manifests, manifest
verification and assessment, full and repeated certification, and portability,
each at two sizes. Every path is linear: a run digest costs ~50 µs per record,
and certification ~5 µs per recorded snapshot, most of it building the gate's
own `RiskState` reading — kept, because `dataclasses.replace` measured no better
and the construction is what makes the reading the gate's.

## Examples

`46`–`49`: strategy fingerprints; reproducible research artifacts; strategy
certification; strategy portability. They share `examples/_strategy_evidence.py`,
which registers one parameter-driven strategy in a real `StrategyClassRegistry`
and ingests rows written in the file. None opens a connection, holds a
credential, names a venue or reads the installed environment to decide an
identity; example 48's CPU and memory figures are measured on the running
machine and labelled `MEASURED` with that environment.

## Still external

The dataset bytes, the strategy code, the dependency set and the engine a rerun
needs; the live objects a run records by type; every `TargetEnvironment`,
`RuntimeObservation` and resource measurement. AlphaLab identifies, checks and
reports — it stores no bytes, discovers no capability and measures nothing on
its own.

## Deliberately not built

No marketplace logic of any kind. No dependency resolver and no environment
snapshot. No persistence of fingerprints, manifests or reports. No re-execution
inside the library — a rerun is the caller's. No overall certification score.

---

# [3.5.0] - 2026-09-21

**Strategy execution and production intelligence: the bridge between research
and real trading.**

The fifth capability release on the frozen architecture. v3.1 gave AlphaLab a
dataset it could trust, v3.2 research methodology, v3.3 the institutional
answers and v3.4 what an instrument's numbers mean. This answers the questions
asked *after* a strategy is deployed.

One package is deepened — `alphalab.lifecycle` — and none is added. No ownership
boundary moves, no snapshot schema changes, and every v3.1 through v3.4
invariant holds.

The decisions are recorded in
[`ADR-0040`](docs/ADR/0040-strategy-execution-and-production-intelligence.md).

## What was missing

AlphaLab could research a strategy, measure it, promote it on evidence and
record that an environment should be running it. Everything after that was
outside the library.

There was no way to say **where** a strategy was: `ModelStage` calls research,
backtest and validation all `NONE`, calls paper and live both `PRODUCTION`, and
has no member for paused. A deployment recorded *that* something should run and
never **what it needs** — the data, the capital, the limits, the broker
capabilities, the budgets — which lived in somebody's head or in a release
manifest's flat mapping of strings. Health was a list of **sentences** nothing
could count by kind or compare against yesterday's. Nothing compared a
**backtest to what actually happened**. And the one reconciliation that existed
compared AlphaLab's mirror of a venue against that venue's records, never the
book against the mirror.

## Added

### The strategy progression — `alphalab.lifecycle.progression`

* `StrategyLifecycleStage` — `RESEARCH`, `BACKTEST`, `VALIDATION`, `PAPER`,
  `PRODUCTION_CANDIDATE`, `LIVE`, `PAUSED`, `ARCHIVED`. A **third axis**, not a
  replacement: `ModelStage` asks whether a registered artifact is promotable and
  `strategy.state.LifecycleState` asks whether an instance in a session is
  running.
* `LEGAL_PROGRESSION_TRANSITIONS` — every legal move stated once, read by both
  `illegal_progression_move` (a query) and `advance_progression` (the act).
  Backward moves are legal; forward skips are not; `ARCHIVED` is terminal.
* `pause_progression` / `resume_progression` / `resume_target` — only a running
  stage can be paused, and a pause returns to the stage it interrupted, derived
  from the append-only history. A paper strategy that pauses **cannot** resume
  into `LIVE`.
* `StrategyProgression` and `StageTransition` — an immutable value with a
  reason, a timestamp and an actor on every move. It names **no environment**:
  what is live *where* stays the deployment ledger's single answer.
* `PROGRESSION_MODEL_STAGES` and `progression_conflicts` — the relation to the
  registry's own stage, stated totally, **reported** when it disagrees rather
  than resolved.

### Deployment specifications — `alphalab.lifecycle.specification`

* `DeploymentSpecification` — strategy version, parameters, dataset
  assumptions, `RiskLimits`, `CapitalPolicy`, `BrokerRequirements`,
  `MarketRequirements`, `RuntimeRequirements`.
* `specification_id_for` — a SHA-256 content digest, the fourth use of the
  construction `evidence_id_for`, `compute_checksum` and
  `derive_dataset_version` share. Tagged by
  `DEPLOYMENT_SPECIFICATION_SCHEME`. An edited specification stops verifying.
* `specification_for_version` — the reference and the parameters **derived**
  from the registered `StrategyVersion`, ADR-0017's rule applied again.
* `dataset_assumption_from` — goes through `Dataset.require_provenance()`, so a
  dataset with no lineage is refused rather than given an invented identity.
* `BrokerCapabilities` / `MarketAvailability` and
  `unmet_broker_requirements` / `unmet_market_requirements` — capability
  contracts, declared by an application. No vendor is named anywhere.
* `validate_specification` — cross-field coherence a single field cannot see: an
  order cap above the position cap, an exposure cap the leverage cap can never
  fund, a quote currency the book cannot settle. It reports; it does not refuse,
  repair or default.

### Runtime health — `alphalab.lifecycle.health`

* `HealthCategory` — stale data, abnormal execution, unexpected position, risk
  breach, heartbeat loss, broker disconnect, divergence from expected state.
* `RuntimeObservation`, `ExecutionObservation`, `StateExpectation` — supplied
  readings. `None` means **not observed**, an empty tuple means observed and
  empty, and the two produce different reports. An execution's latency is
  *derived* from two supplied timestamps, so an observation cannot claim one its
  own timestamps do not support.
* `evaluate_health` — total over the seven categories: each is evaluated or
  listed in `HealthReport.unevaluated` with the reason. `observed_at` is
  supplied; nothing reads a clock.
* `HealthStatus.UNKNOWN` — a report with no findings and an unevaluated category
  is never `HEALTHY`. A regression test sweeps every subset of the seven.
* `HealthFinding` — category, severity, subject, summary and a machine-readable
  `detail` carrying `observed` and `threshold` wherever two numbers were
  compared.
* `observation_from_live_run` — the bridge from `LiveRunState`, deriving only
  what the run actually holds and leaving the rest to the caller.
  `runtime.live.live_health` is **unchanged**.

### Expected / paper / live comparison — `alphalab.lifecycle.comparison`

* `compare_runs` and `compare_expected_paper_live` over trades, fills, slippage,
  execution latency, realized P&L and exposure.
* `AlignmentKey` — `ORDER_ID` for runs sharing a seeded identifier stream
  (ADR-0022), `ASSET_AND_TIME` otherwise. Two modes, no default, and no third
  that infers one.
* `ComparisonOutcome` — `EXACT_MATCH`, `WITHIN_TOLERANCE`,
  `MATERIAL_DIFFERENCE`, `MISSING_EXPECTED`, `MISSING_OBSERVED`,
  `NOT_COMPARABLE`. A metric with no tolerance is not comparable, never
  matching.
* Money is compared **per currency** and never summed across two. A venue's
  unmeasured slippage stays `None` — "absent, not zero", which
  `execution_report_from_broker` has said since v2.3.
* `observations_from_backtest` and `observations_from_broker` — read from a
  finished run and from a normalized `BrokerState`. Exposure is **supplied**,
  because the comparison layer computes none of its own.

### Reconciliation — `alphalab.lifecycle.reconciliation`

* `reconcile_execution_state` — AlphaLab's execution state (OMS book,
  portfolio, applied fills) against a normalized `BrokerState`, joined by the
  `ExternalOrderMap` that already owns the binding.
* `MismatchCategory` — fourteen classes, each needing a different fix: missing
  and unexpected orders and fills, quantity, price and status mismatches,
  execution mismatch, position quantity, unexpected position, instrument, cash
  and lifecycle state.
* `SymbolMapping` — how a venue's symbols join AlphaLab's derived identities.
  Required, with `identity()` as a **named** choice a caller makes.
* `ReconciliationTolerances` — seven required tolerances, no default set.
* `StateReconciliation.reconciled` and `.fully_reconciled` — agreeing about what
  was compared and having compared everything are different facts. A currency
  the broker account cannot speak about is an `UnreconciledArea`, not a
  difference of zero.
* `BROKER_STATUS_EQUIVALENTS` — the relation between the OMS and broker-local
  status vocabularies, stated once.
* Neither side is authoritative and nothing is mutated.
  `broker.reconciliation.reconcile` is **unchanged** and still owns its pair.

### Tolerances — `alphalab.lifecycle.tolerance`

`Tolerance` and `ToleranceOutcome`, shared by all three comparing capabilities.
At least one bound is required — one that bounds nothing is refused at
construction — and stating both takes the more forgiving. A relative bound
permits nothing at zero, deliberately.

## Changed

Nothing. v3.5 is additive: no public surface changed shape, no default moved and
no snapshot schema was touched. `LIFECYCLE_SNAPSHOT_SCHEMA` is still `2`.

## Fixed

`resume_target` materialized the whole transition log before reversing it, so a
strategy that paused daily cost time quadratic in its own history — 50,000
pause/resume cycles took 23.2s. It walks the log backwards by index now: 0.22s,
a 104x improvement, and linear. Found by
`benchmarks/benchmark_strategy_execution.py`, held by
`tests/regression/test_v35_complexity.py`.

## Tests

`tests/regression/test_v35_invariants.py` — one authority per concept measured
from the source; cross-process determinism of a deployment identity, proven from
a fresh interpreter; the missing-data sweep over every subset of the health
categories; the no-mutation and no-durable-state sweeps; the duration-unit
sweep; and the vendor and dependency boundary.

`tests/regression/test_v35_complexity.py` — growth ratios for health evaluation,
comparison (including the disjoint worst case), reconciliation, history
construction and the resume-target read.

`tests/integration/test_v35_capabilities.py` — one ingested dataset driving a
real backtest, a real paper run and a real live run through `LiveSession`
against `PaperBroker`, then through the lifecycle, the specification, health,
the three-way comparison and reconciliation.

Three new sections in `test_shared_names_stay_distinct.py`: the three lifecycle
state machines, the two reconciliations, the two health surfaces.

Total: **5,123 → 5,399** passing, 0 skipped, 0 warnings.

## Benchmarks

`benchmark_strategy_execution.py` — lifecycle transitions, specification
identity and validation, health evaluation, the three comparison pairs and
reconciliation, each at two sizes so the scaling is visible beside the ops/sec.

## Examples

`41`–`45`: the strategy progression; deployment specifications; runtime health;
expected against paper against live; and reconciliation against a normalized
broker state.

Example 42 ingests its own rows so its dataset assumption names bytes that
exist; 44 runs a real backtest and a real paper run; 45 reconciles a real
backtest's execution state. The broker states in 44 and 45 are deterministic
fixtures in the files, and none of the five opens a connection.

## Still external

No broker connectivity, client, credential or vendor adapter; no verification
against a commercial venue; no named vendor's request shapes. A
`BrokerCapabilities`, a `MarketAvailability` and every `RuntimeObservation` are
declarations an application supplies.

## Deliberately not built

No remediation — health and reconciliation detect and report, and mutate
nothing. No supervised live *process*: restart policy, alerting and scheduling
stay an operator's concern. No per-environment promotion policy: a progression
names no environment, and the deployment ledger remains the one answer to what
is live. No durable state: a progression, a specification, a health report and a
reconciliation are values a caller holds.

---

# [3.4.0] - 2026-09-20

**Global markets and multi-asset research: conventions, contracts, and the units
that make them mean something.**

The fourth capability release on the frozen architecture. v3.1 gave AlphaLab a
dataset it could trust, v3.2 research methodology and v3.3 the institutional
answers. This gives it the ability to say what an instrument's numbers *mean*
outside the market whose conventions had been written into the defaults.

One leaf package is added, five are deepened, and six silently-defaulted market
conventions become required. No ownership boundary moves, and every v3.1, v3.2
and v3.3 invariant holds.

The decisions are recorded in
[`ADR-0039`](docs/ADR/0039-global-markets-conventions-and-the-multi-asset-boundary.md).

## What was missing

Six defaults were US or Binance conventions presented as universals — a futures
contract's currency, an option's multiplier and exercise style, a funding
interval, a crypto contract size. `test_no_silent_financial_defaults.py` has
swept for exactly this shape since v2.17 and found none of them, because it
sweeps *function parameters* and every one of these is a *dataclass field*.

Four things were absent entirely: settlement-date arithmetic, a tick or lot
grid, a roll rule, and the implied-volatility inversion. And one thing was
present and dangerous — `Position.market_value` is `quantity * market_price`,
and every contract bridge told its caller to apply the multiplier themselves,
which a caller can do twice.

## Added

### Market conventions — `alphalab.conventions` (new)

A leaf package importing `alphalab.common` and nothing else in `alphalab`. That
is what lets `options`, `futures`, `crypto`, `portfolio`, `data` and `api` all
use it: the graph already runs `data → options → portfolio`, so an edge into any
of those would close a package cycle.

* `MarketConvention` — venue, calendar id, quote currency, settlement currency,
  multiplier, tick schedule, lot specification, settlement rule. **Every field
  required.** An instrument nobody described cannot be constructed.
* `SettlementRule` and `SettlementBasis` (`TRADE_DATE`, `TRADING_DAYS`,
  `CALENDAR_DAYS`), and `settlement_date`. The basis is required: T+2 trading
  days across a long weekend is four calendar days.
* `TickSchedule`, `TickBand`, `TickValue`, `round_to_tick`, `is_on_tick`. A
  tiered grid — the normal shape outside the US — is expressible, and a tick
  *size* (a price) and a tick *value* (money) are separate types.
* `LotSpecification`, `lots_in`, `round_down_to_lot`. A partial lot is refused
  rather than rounded: an order for 150 where the lot is 100 is either 100 or
  200, and which is the caller's decision.
* `contract_notional` — the **one site in AlphaLab** that multiplies a contract
  count by a multiplier. `ContractNotional` reports money and underlying units as
  separate fields and carries its inputs so the figure can be audited.
* `DayCount` (ACT/365F, ACT/360, 30/360 US) and `year_fraction`.
* `Compounding` (annual through monthly, plus continuous), `compound_factor`,
  `discount_factor`.

Settlement counts trading days through a one-method structural protocol,
`TradingDayCalendar`, which `MarketCalendar` already satisfies. The calendar
authority does not move and is passed in.

### Calendars and sessions — `alphalab.data.calendar`

* `add_trading_days` — the venue's own trading days, forward or backward,
  bounded and refusing rather than looping.
* `next_open`, `next_close`, `session_windows_on`. A lunch break is two windows
  and one envelope, and only the windows can say the market was shut at noon.

### Futures — `alphalab.futures`

* `ContractChain` — the listed months of one root, refusing a chain that mixes
  multipliers, tick sizes or currencies, or repeats or mis-orders an expiry.
* `RollPolicy` and `RollTrigger` — `CALENDAR_DAYS_BEFORE_EXPIRY`,
  `TRADING_DAYS_BEFORE_EXPIRY`, `VOLUME_CROSSOVER`. No default anywhere.
* `roll_schedule` returning `RollEvent`s that carry the trigger and a readable
  reason; `active_contract_at`; `continuous_segments` feeding the unchanged
  `build_continuous_series`.
* A rule **refuses the input it needs and was not given** — a trading-day
  trigger without a calendar, a crossover without observations — rather than
  approximating one from the other.
* `curve_shape` and `CurveShape`, reading every adjacent pair. A humped curve is
  `MIXED`; `curve_slope` reads the endpoints and has not changed.
* `roll_yield`, annualized, with the sign convention stated.
* `ContractMarginSpec` and `position_margin` — a clearing house's published
  figures, refused when published after the research instant.
* `contract_tick_value`, through the one tick-value site.

### Options — `alphalab.options`

* `implied_volatility` and `ImpliedVolatility`, inverting the same expression
  `black_scholes_price` rounds (now public as `black_scholes_value`).
  `ImpliedVolatilityError` in **five** cases: at or below the no-arbitrage
  floor, at or above the ceiling, unreachable at `MAX_VOLATILITY`, vega below
  `MIN_IDENTIFIABLE_VEGA`, and non-convergence.
* `ModelAssumptions` and `BLACK_SCHOLES_MERTON` — the four things the model does
  not do, as a value a figure can travel with.
* `surface_from_chain`, returning the surface **and every refusal with its
  reason**; `VolSlice`, `surface_slice`, `surface_expiries`, `term_structure`.
  Interpolation runs along strikes and never across expiries.
* `resolve_expiration` and `resolve_strategy_expiration` — `Moneyness`,
  `SettlementStyle`, `ExpirationPolicy`, `ExpirationOutcome`. Cash and
  underlying units are two separate signed quantities, and at-the-money is its
  own state.
* `signed_quantity`, `net_premium`, `net_greeks`. The leg sign convention is now
  spelled once, and a regression test keeps it that way.

### FX — `alphalab.portfolio.fx`, `alphalab.portfolio.fx_research`

* `FxRates.cross_rate(base, quote, via=...)` — triangulation as a deliberate act
  with the route named, marked `derived`, taking the older leg's `as_of`.
  `convert` still triangulates nothing.
* `FutureDatedRateError` — a rate dated after the conversion instant is now
  refused. Listed under "optional future evolution" through v3.3; v3.4's
  point-in-time rule makes it required.
* `covered_forward_rate` and `ForwardTerms` — both deposit rates, the spot date,
  the value date and the day-count basis all required. `forward_points`,
  `carry_rate`.
* `currency_exposures`, `hedge_notional` (ratio required, negative refused).
* `currency_attribution` — a reporting-currency return split into what the
  assets did and what the currency did, as an identity with no residual.

### Crypto — `alphalab.crypto`

* `VenueSpecification`, `FeeSchedule`, `LiquidityRole`, `PriceSource`,
  `trading_fee`, `cross_venue_dispersion`. Nothing defaulted.
* `funding_instants` (anchor required), `accrued_funding`, `FundingAccrual`,
  `FundingSummary`. A funding instant with no mark is refused, not carried
  forward.
* `coverage`, `observation_gaps`, `CoverageReport`, `ObservationGap` — the
  difference between a 24/7 clock and 24/7 data, reported as counts of absences
  and never as rows.

### Fixed income — `alphalab.macro.bond`

A **foundation**, and the module says so. `Bond`, `CashFlow`, `cash_flows`,
`accrued_interest`, `clean_price`, `dirty_price`, `yield_from_clean_price`,
`macaulay_duration`, `modified_duration`, `convexity`. Duration is years,
convexity is years squared, and they are never added.

`YieldCurve` gains `discount_factor_at` under a **named** compounding
convention. It does not gain a bootstrapper.

### The wire/domain contract join — `alphalab.api`

`alphalab/data/assets.py` has said since v3.1 that joining a `FutureSpec` to a
`FutureContract` "is v3.4's work". It is done, and it is in `alphalab.api`
rather than in `alphalab.data`: a joining layer belongs *above* the things it
joins, and `data` importing `futures` or `portfolio` would close a package cycle
and put a standalone engine on the ingestion path.

* `future_contract_from_spec`, `option_contract_from_spec` — a wire spec lifted
  into the domain, `float` to `Decimal` through `str` so no binary artefact
  reaches a tick size. A spec with no `contract_month` is refused rather than
  having one derived from its expiry.
* `convention_from_spec` — the calendar id, tick grid and lot grid are
  **arguments**, because no price series states them.

### Multi-asset — `alphalab.portfolio.contracts`

`ContractHolding`, `contract_exposures`, `settlement_exposures`. A position
paired with the convention that says what its numbers mean, with the multiplier
applied once and the notional denominated in the quote currency.

## Changed

Six narrow, documented breaking changes to a public API where correctness
required it — the class of change v2.17.0 last made, when it "required the
margin rates and currencies that had been silently defaulted":

| Surface | Was | Now |
| --- | --- | --- |
| `FutureContract.currency` | `"USD"` | required |
| `OptionContract.multiplier` | `100` | required |
| `OptionContract.style` | `AMERICAN` | required |
| `data.assets.OptionSpec.style` | `AMERICAN` | required |
| `FundingRate.interval_hours` | `8` | required |
| `CryptoInstrument.contract_size` | `Decimal("1")` | required |
| `compute_funding_payment(contract_size=)` | `Decimal("1")` | required |

`FxRates.convert` now raises `FutureDatedRateError` when given a rate dated after
the conversion instant. `alphalab.factor_library.primitives` now resolves a
timezone through `alphalab.data.time.resolve_zone` rather than constructing
`ZoneInfo` directly — it was the only second site, and it bypassed the domain
error `resolve_zone` raises when a host has no tz database.

## Tests

`tests/regression/test_v34_invariants.py` — one authority per concept measured
from the source, the dataclass-field sweep the parameter sweep could not see,
point-in-time guards, determinism, dimensional correctness, the boundary grep,
and the assertion that v3.4 added no durable state and no mutable type.

`tests/regression/test_v34_complexity.py` — growth ratios for roll selection,
segment construction, chain inversion and contract exposure, plus constant-cost
checks for the two numerical solvers.

`tests/integration/test_v34_capabilities.py` — five asset classes in one book,
four venues, four currencies, checked at every seam.

Three new sections in `test_shared_names_stay_distinct.py` (calendar protocols,
three margins, two exposures) and one for the two currency breakdowns.

Total: **4,764 → 5,123** passing, 0 skipped, 0 warnings.

## Benchmarks

`benchmark_conventions.py` and `benchmark_multi_asset.py`. Measured scaling is
printed beside the linear prediction rather than claimed: roll selection,
surface construction, contract exposure and crypto coverage all measure linear
at 10x steps.

## Examples

`31`–`40`: global market conventions; exchange calendars and sessions; futures
contracts and rolls; continuous futures research; options chains and Greeks;
implied volatility and the surface; FX research; crypto perpetuals and funding;
the fixed-income foundation; and a five-asset multi-currency book.

Every one declares its own calendars, rates and prices. AlphaLab ships none.

## Still external

No holiday data, no tick table, no lot schedule, no venue registry, no FX rate
spot or forward, no deposit or discount curve, no margin figures, and no
exchange adapter, API client or credential.

## Deliberately not built

A curve bootstrapper, a volatility-surface fit, an American pricing model,
interpolation across expiries, credit and optionality in the bond surface, and a
second calendar. Each is recorded in `ROADMAP.md` with the reason.

---

# [3.3.0] - 2026-09-20

**Institutional backtesting: costs, capacity, attribution, risk, scenarios.**

The third capability release on the frozen architecture. v3.1 gave AlphaLab a
dataset it could trust and v3.2 gave it research methodology; this gives it the
answers an institution asks before allocating to a strategy. Two packages are
deepened, one is added, and one shared module is extended. No boundary moves, no
ownership changes, and every v3.1 and v3.2 invariant holds.

The decisions are recorded in
[`ADR-0038`](docs/ADR/0038-institutional-backtesting-costs-capacity-attribution-risk-and-scenarios.md).

## What was missing

A simulated fill carried two cost numbers — a per-unit concession and a
commission — and everything else an institution pays was folded into one of them
or absent. Nothing could say how much capital a strategy could take, because
nothing read liquidity. Attribution answered strategy, asset and sector and
stopped. `alphalab.risk` is a pre-trade gate and measures nothing about a book
already on. And stress testing perturbed a *return series*, so it could not
express "energy fell twenty percent" or "the euro fell against the dollar" at
all.

## Added

### Execution costs — `alphalab.execution.costs`

* `ExecutionCostModel` with **six named roles**: spread, slippage, impact,
  commission, fee, tax. Every role required; `FREE` is how a caller says "none
  of these", once and visibly.
* `CostSettlement` separates `PRICE_EMBEDDED` costs (spread, slippage, impact —
  they move the fill price) from `CASH_CHARGED` ones (commission, fees, tax).
  Collapsing the two would double-count.
* `SpreadModel` (`QuotedHalfSpread`, `FixedHalfSpread`, `NoSpread`),
  `ImpactModel` (`SquareRootImpact`, `LinearImpact`, `NoImpact`), `FeeModel`
  (`PerTradeFee`, `ProportionalFee`, `NoFee`) and `TaxModel` (`ProportionalTax`,
  `NoTax`). `SlippageModel` and `CommissionModel` are reused unchanged.
* The application **ordering is stated** in the module and asserted in tests:
  concessions from the reference price, cash costs on the post-concession
  consideration.
* `ExecutionSimulator.simulate_costs` recomputes any fill's itemization exactly
  from the run's own configuration, so the breakdown is derivable rather than
  stored.

### Capacity — `alphalab.execution.capacity`

* `CapacityModel` connecting capital, position size, ADV, turnover,
  participation and impact, reporting the capital at which a **named** constraint
  binds and the asset that bound it.
* `capacity_curve` for sensitivity: participation and impact at the worst name
  as capital grows.
* Reads the same `ImpactModel` a fill is priced with, so a capacity study and a
  backtest cannot disagree about impact.

### Attribution — `alphalab.analytics.attribution`

* `attribute()` extends the existing authority to **nine dimensions**: strategy,
  asset, sector, country, currency, venue, broker, factor, execution. It reuses
  `split_realized_pnl` rather than re-deriving the strategy split.
* `Availability` reports each dimension as `AVAILABLE`, `PARTIAL` or
  `NO_METADATA`. A dimension nothing was supplied for comes back **empty**.
* Factor attribution carries the unexplained `residual`, which is what makes it
  reconcile.

### Risk decomposition — `alphalab.analytics.decomposition`

* `VaRPolicy` carrying **method and confidence together**, with `HISTORICAL`,
  `GAUSSIAN` and `CORNISH_FISHER`. `HISTORICAL` calls the existing
  `value_at_risk` rather than reimplementing it.
* `risk_contributions`: the Euler decomposition, summing to portfolio volatility
  exactly.
* `concentration`, `leverage`, `portfolio_beta`, `correlation_matrix`,
  `covariance_matrix`, `factor_exposure`, `liquidity_risk`, `tail_ratio`, and
  `decompose` for all of it under one policy.

### Scenarios — `alphalab.scenario` (new package)

* One `Scenario` contract — a named, ordered list of shocks — applied to a
  `ScenarioState`, a flat projection any portfolio class can produce. The
  package imports `alphalab.common` and nothing else in AlphaLab.
* Four shock kinds (price, volatility, FX, liquidity) and four scopes (all,
  assets, sector, currency).
* Applying **returns**; it never mutates. Identity is a SHA-256 derived from
  content. Composition is ordered.
* Synthetic scenarios: `flash_crash`, `rate_shock`, `fx_shock`,
  `commodity_shock`, `sector_shock`.
* Historical scenarios ship as `ScenarioDefinition` **contracts** —
  `CRISIS_2008`, `COVID_CRASH_2020`, `RATES_REPRICING_2022`,
  `COMMODITY_SHOCK_2022` — each naming its window and the observations it needs,
  and refusing until a caller supplies them. **AlphaLab invents no historical
  move.**

### Elsewhere

* `alphalab.common.statistics.sample_covariance` — the same `n - 1` estimator as
  `sample_variance`, so `sample_covariance(x, x) == sample_variance(x)` exactly.
* `benchmarks/benchmark_institutional.py` measuring six surfaces with scaling
  ceilings.
* Examples `25`–`30`.

## Fixed

* **`DeterministicLatency` was not deterministic across processes.** It drew
  from `hash(order_id)`, which PEP 456 salts per interpreter, so the same order
  id produced a different latency on every run and fill timestamps did not
  reproduce. It now uses `hashlib.sha256`. Asserted from separate interpreters,
  because within one process a salted hash is perfectly stable and the failure is
  invisible.

## Changed

* `ExecutionEngine.simulate` and the execution pipeline now **forward the market
  event's bid, ask and shown size** to the cost model. Without this the new cost
  roles were reachable only from a library call and not from the canonical
  execution path. Each is `None` when the event showed nothing of the kind, and a
  role that needs one refuses rather than substituting a figure.
* `ExecutionSimulator` gained an optional `cost_model`. A simulator configured
  the pre-v3.3 way produces **byte-identical** reports to the ones it produced
  before; there is one costing path, not a legacy one beside a new one.

## Not changed

`ExecutionReport` keeps its shape — it is persisted under ADR-0023, and the
itemization is derivable. `PortfolioEngine.apply_fill` keeps its single cash
channel, so the accounting identity is untouched. `alphalab.risk` stays the
pre-trade gate. `research.capacity` and `research.stress` keep their names and
their jobs; the three name collisions this release creates are recorded in
`tests/regression/test_shared_names_stay_distinct.py` with the argument a merge
would have to break first.

---

# [3.2.0] - 2026-09-20

**Strategy research and validation: features, factors, signals, folds.**

The second capability release on the frozen architecture. v3.1 gave AlphaLab a
dataset it could trust; this gives it the methodology that turns one into a
research result nobody has to take on trust. Two packages are deepened and one
module is added. No boundary moves, no ownership changes, and every v3.1
invariant holds.

The decisions are recorded in
[`ADR-0037`](docs/ADR/0037-strategy-research-features-validation-and-overfitting.md).

## What was missing

`alphalab.research` scored a *completed run's* returns and trades. It could say
how consistent a Sharpe ratio had been across chunks of an existing equity
curve, and it knew nothing about a dataset, a feature or a training set. Nothing
in the repository could answer the question research actually starts from:
**does this signal predict anything, and would the answer survive contact with
data it was not fitted on?**

Concretely, before v3.2 there was:

* no computational feature definition — `FeatureMetadata` is a catalogue record
  with an owner and a description, and carries no field, window or parameters;
* no feature computation at all — Feature Store deliberately computes nothing,
  and Factor Library held six single-asset style factors and no framework;
* no forward returns, no information coefficient, no decay, no turnover, no
  exposure, no ranking, no neutralization;
* no split generation of any kind, and therefore no purging and no embargo;
* `walk_forward_analysis`, which cuts a finished return series into equal
  chunks — a useful diagnostic, and not walk-forward validation;
* `parameter_robustness`, which derives an instability index from the *number*
  of parameters and perturbs nothing;
* no correlation, rank, quantile or z-score anywhere, and five private copies of
  the unbiased sample variance.

## Added

**`alphalab.common.statistics`** — the one deterministic statistics authority.
Mean, unbiased sample variance, standard deviation, median, interpolated
percentile, ranks under four stated tie conventions, Pearson and Spearman
correlation, single-regressor OLS, standardization, winsorization and quantile
bucketing under three stated tie-break rules. Every undefined statistic raises
rather than returning a placeholder: a correlation over one observation, a
variance over one, and a z-score over a constant series are not zero.

**A typed feature framework** in `alphalab.factor_library`. `FeatureDefinition`
states the kind, the source field, the window in *periods*, the parameters and
the missing-data policy, and defaults none of them — a kind that reads a window
and was not given one raises, and a parameter the kind does not read is refused
rather than ignored, because an unread parameter would still change the derived
identity. Nineteen `FeatureKind`s share one contract.

**A derived feature version.** `derive_feature_version` hashes a canonical
rendering of the definition, following `derive_dataset_version` line for line:
a scheme tag, `label=value` lines, a fixed field order, SHA-256. Two processes
describing the same feature agree on its version with no shared state.

**Feature lineage.** An `ObservationFrame` carries the dataset version it was
read from; every `FeatureSeries` computed from it inherits that, and derives a
`lineage_id` from the dataset version, the feature version, the symbol and the
zone. `require_lineage()` refuses a series computed from a dataset with no
provenance — the rule `Dataset.require_provenance` applies one layer down.

**Factor research.** Cross-sectional ranking and percentile ranking with a
stated `RankMethod`; quantile bucketing with a stated `TieBreak`; three
neutralizations that are deliberately *not* one function — `neutralize_mean`,
`neutralize_group` (exactly the residual of a regression on group dummies) and
`neutralize_beta`; `information_coefficient` reporting Pearson, Spearman, the
per-instant series and the sample counts; `factor_decay` across horizons;
`factor_turnover` under a named convention; `factor_exposure` by asset and by
any grouping the caller supplies. Every cross-sectional step is recorded on the
panel as a `FactorTransform`, so a diagnostic can say what it measured.

**Multi-asset applicability.** `feature_applicability` answers, for every
feature and every `DataAssetClass`, whether the computation means anything —
with a reason. A volume feature on an index has no such field; a *return* on an
interest rate is arithmetic that runs and a number that means nothing, because
a rate is quoted in percent and can be zero or negative.

**Signal diagnostics.** Forward-return analysis at any horizon, quantile
profiles with per-bucket counts, monotonicity as distinct from spread, and
`conditional_diagnostics` slicing by labels the caller supplies. No blended
signal score: the weights would be a judgement, and once blended a reader
cannot tell a factor with a strong monotone profile and a weak IC from its
opposite.

**Walk-forward validation.** `walk_forward_splits` produces folds with three
parts — train, validate, test — under a rolling or expanding window. Each fold
carries the *timestamps* in each part rather than the bounds they came from, so
every fold is independently inspectable and purging can be a set operation.

**Time-series cross-validation.** `cross_validation_splits` offers rolling,
expanding, purged blocked k-fold and embargoed. Purging is defined by the label
windows, read off the actual series by `label_ends_from_horizon`: twenty
observations later means twenty observations later, whatever the calendar did.
The final observations of a series, whose labels are never realized, map to
infinity and are purged from every training set.

**Robustness testing.** Parameter shifts that always change something, data and
signal perturbation, missing data by deletion, execution delay, execution cost,
block bootstrap preserving serial dependence, and independent Monte Carlo paths.
Every stochastic function takes an explicit seed and has no default;
`Perturbation` refuses a stochastic kind with no seed *and* a deterministic kind
with one.

**Overfitting diagnostics.** `parameter_sweep` evaluates and reports every
configuration, so `trials` is a true count of the search. Sensitivity, neighbour
drop, out-of-sample degradation, period and symbol stability, and a Bonferroni
threshold whose assumption is stated. `OverfittingReport` keeps measurements,
thresholds and findings in separate fields. There is no overfit score.

**A reproducible experiment contract.** `ResearchStudy` states the dataset
version, universe, features, horizons, split methodology, parameters and seed,
and derives an identity from that description. `StudyResult` derives its
identity from the study *and* the numbers, so it is tamper-evident. `run_study`
compares the dataset it is handed against the one the study names and refuses a
mismatch.

**`ValidationMethod.STUDY`** and `evidence_from_study`, deriving the dataset
from the study rather than accepting one. `evidence_id_for` is unchanged: the
rendering hashes `method.name`, so a new member changes no existing digest and
every promotion recorded since v2.6 still verifies.

**`alphalab.api`** gains `observe`, `study_panels` and `run_study` — the
`research(dataset)` that could not be written before v3.2 supplied the missing
pieces.

## Changed

**Five private copies of the unbiased sample variance** now call
`alphalab.common.statistics.sample_variance`:
`analytics.returns.annualized_volatility`,
`analytics.rolling.rolling_volatility`, `analytics.metrics.sharpe_ratio`,
`research.metrics.calculate_volatility` and
`portfolio_optimizer.metrics.calculate_volatility`. The shared function is the
same expression in the same order, so every published number is unchanged, and
each caller keeps its own guard — the shared function raises on a sample of
fewer than two, and the callers still return `0.0`.

`analytics.metrics.sortino_ratio` deliberately does **not** delegate: downside
semideviation divides by the count of all returns rather than by `n - 1`, which
is a different estimator rather than the same one on a subset.

## Not added, on purpose

Neutralization against several continuous exposures at once; a deflated Sharpe
ratio; Šidák and false-discovery-rate corrections; a t-statistic on an
information coefficient; a half-life fitted to a decay profile; any blended
score for overfitting, signal quality or research grade. Each is recorded in
`ROADMAP.md` under deliberate boundaries with the reason it is one.

## Quality

* 4,548 tests — 2,030 unit, 263 integration, 2,255 regression
* 24 examples, all runnable and all exercising real engine functionality
* 50 benchmarks
* Ruff clean, MyPy strict clean, zero skips, zero warnings
* Package-level import cycles: **0**
* Runtime dependencies: **none**, and v3.2's statistics are pure standard
  library

---

# [3.1.0] - 2026-09-20

**Universal data ingestion, provenance, and the dataset version.**

v3.0.0 froze the architecture and added no capability. This is the first release
after that freeze, and it is a **capability** release confined to one package.
`alphalab.data` gains the ingestion, validation, cleaning, provenance and
identity machinery it was named for and did not have. No boundary moves, no
ownership changes, and nothing outside `alphalab.data` is redesigned.

The decisions are recorded in
[`ADR-0036`](docs/ADR/0036-universal-data-ingestion-provenance-and-the-dataset-version.md).

## What was wrong

`alphalab.data` was called the Universal Data Engine and was 904 lines. The
module names were right and behind each was a stub:

* `parse_raw_rows` **silently dropped** every row that failed to translate, then
  **silently sorted** the survivors, out of a parser implementation of its own;
* `DataAdapter.create_metadata` fell back to `EQUITY` and `DAILY` on any
  unrecognised input, so a file of option quotes labelled `"opt"` was catalogued
  as equities;
* `evaluate_bar_quality` reported a `missing_count` that was never incremented,
  so `completeness` was 100% for every dataset that ever existed;
* `DataManager.clean` and `convert_timeframe` **replaced** `state.datasets[id]`
  in place, so the raw data ceased to exist the moment anything was done to it;
* `remove_duplicates` keyed on timestamp alone, collapsing a three-instrument
  daily file to one instrument;
* `parse_and_load` overwrote every record's symbol with the dataset's id;
* there was no CSV reader, no schema detection, no timezone handling, no
  provenance and no dataset version.

The second and fourth are the ones that mattered. A user handed AlphaLab a file
and got back a dataset with fewer rows, in a different order, with no record of
either — and ADR-0017's guarantee that evidence could not be pointed at
different data after the fact was defeated one layer down, because cleaning
replaced the dataset behind the id while the digest still verified.

## Added

**Source provenance.** `RawSource` records what was retrieved, from where, when,
and the SHA-256 of the exact bytes. `raw_source_from_path` reads a local file and
returns both the record and the bytes, so the content hashed is the content
ingested. Every other channel — HTTP, object storage, a broker export — is
recorded through `raw_source_from_bytes` by the caller that performed the
retrieval; AlphaLab fetches nothing it cannot test.

**CSV as a first-class input.** `read_delimited` handles comma, semicolon, tab
and pipe delimiters, quoted fields, headerless files and vendor header
spellings, and **preserves every discrepancy**: a row whose field count
disagrees with the header is kept as a `MalformedRow` with the reason rather
than padded or dropped. `detect_delimiter` refuses when more than one candidate
fits, and reports the share of lines that agree so raggedness stays visible.

**Schema detection.** `SchemaDetection` carries the bindings it resolved, the
roles two columns could fill, the roles nothing filled, the columns it did not
recognise, and every assumption — each with its reason, in words. `require()`
refuses unless all of it is settled and lists every problem at once. A Yahoo
export carrying both `close` and `adj close` is reported ambiguous rather than
resolved, because choosing is the difference between a backtest on raw prices
and one on adjusted prices.

**Timestamps with explicit zones.** Offset-bearing timestamps are authoritative;
a naive one is refused without a named zone rather than assumed UTC; a bare date
needs a `DateOnlyPolicy`. A numeric column whose values all read as valid
instants in both seconds and milliseconds is refused rather than guessed.

**Structured validation.** `ValidationFinding` carries a `FindingKind`, a
severity, the source line and the column. Thirteen kinds, covering duplicates,
out-of-order records, impossible OHLC, non-positive prices, negative volumes,
crossed quotes, missing values, unparseable timestamps and inconsistent
frequencies.

**Cleaning under a policy, with every change recorded.** `CleaningPolicy` has
four required fields and no defaults — ADR-0033 decision 10's rule, that a
default either way is an invented policy presented as an architectural one.
`REFUSE_EVERYTHING` is the named starting point. Every change applied returns a
`TransformationRecord` naming the operation, the count and the reason.

**There is no way to fill a missing price.** `MissingValuePolicy` has `REFUSE`
and `DROP_ROW` and no `FILL`. Forward-fill, interpolation and last-known-value
each invent a print that never happened, invisibly. The absence is structural
rather than a member that raises, so the option is not discoverable and then
refused.

**Market calendars.** `MarketCalendar` expresses a venue's timezone, weekly
sessions, lunch break, overnight session, half days and holidays. India, the
United States, Europe, Japan, Hong Kong, Singapore, Australia and a 24/7 crypto
venue are all expressible and none is privileged. **No holiday data ships** —
the position v2.11 took on taxonomies and v2.17 on FX rates.

**Multi-asset semantics.** One spec per class — equity, index, future, option,
FX, crypto, rate, commodity — each carrying what its class needs and nothing it
does not. `FxSpec` has no single `currency` because a pair's price is a ratio
between two. `OptionType` is reused from `alphalab.options.enums` rather than
spelled a third time.

**Corporate actions.** `PriceBasis` is `RAW`, `SPLIT_ADJUSTED` or
`TOTAL_RETURN`, recorded in provenance and part of the dataset's identity.
Splits adjust prices *and* volumes. Every adjustment returns an
`AdjustmentRecord` with its factor, ex-date and affected count.

**A derived, immutable dataset version.** `derive_dataset_version` hashes the
content hash, schema, zone, calendar, frequency, basis, policy and every
transformation, following `canonical_instrument_key`'s rendering exactly.
`retrieved_at` and `alphalab.__version__` are deliberately **not** in the
digest, so re-downloading an unchanged file and shipping a patch release both
leave every identity reproducible.

**The application-facing API.** `alphalab.api` — `ingest_csv`,
`ingest_rows`, `inspect_csv`, `validate_dataset`, `clean_dataset`,
`normalize_records`, `select`, `to_market_dataset`, `backtest`, `replay`. It is
deliberately not imported by `alphalab.data.__init__`, so `import alphalab.data`
pulls in no part of the execution path.

**Exact lineage into a run.** `to_market_dataset` hands the derived version to
`MarketDataset.of`, so it flows into `RunState.source_id`, out as
`BacktestResult.dataset_id`, and is hashed into `ValidationEvidence`. **The
evidence digest did not change** — `evidence_id_for` is untouched and the golden
digests pinned since v2.7 still hold. A v2.6 promotion verifies exactly as it
did; a v3.1 one additionally names the file it was measured on.

## Changed

Two v3.0 behaviours changed, both because a v3.1 requirement contradicted them
directly:

| Surface | Was | Is |
| --- | --- | --- |
| `UniversalDataEngine.clean` | `(state, id, ts)`, applying an implicit policy | `(state, id, policy, ts)`, deriving a new version |
| `DataManager.convert_timeframe` | replaced records in place | derives a new version |
| `parse_raw_rows` | dropped untranslatable rows silently | raises, naming the rows and reasons |

The first two now leave the original version untouched, record the parent in
`UniversalDataState.lineage`, and refuse to overwrite a version already held.

**`parse_raw_rows` no longer has a parser of its own.** It had its own alias
lookup, float coercion, symbol fallback and sort, and it dropped any row it
could not translate while returning the rest with nothing to say so -- a caller
who passed ten rows and received seven bars had no way to learn about the three.
It now builds a `RawTable` through `RawTable.from_rows` and coerces through
`coerce_row`, the same detection and coercion a CSV goes through, and refuses
rather than dropping. Its signature and return type are unchanged, so
`parse_and_load`, `UniversalDataEngine.load`, the examples and the benchmarks
are untouched; exactly one test pinned the old behaviour and now pins the
refusal.

There are therefore two doors onto one parser. `parse_raw_rows` returns
`tuple[Bar, ...]`, which has nowhere to put a finding, so it raises and its
message names `alphalab.api.ingest_rows` -- the door that returns a dataset
*and* a `DataQualityReport`, and can ingest the good rows while reporting the
bad ones. `ingest_rows` builds its table the same way, so the two cannot
disagree about which rows are usable.

The legacy door costs about 2.2x what it did (100,000 rows in 0.64s rather than
0.29s) because it now runs full detection and structured coercion. It stays
**linear**, and the canonical path is unaffected.

## Fixed

* `DataAdapter.create_metadata` refuses an unrecognised asset class or frequency
  instead of substituting `EQUITY` / `DAILY`.
* `remove_duplicates` keys on instrument **and** instant. Keying on the instant
  alone silently discarded every instrument but the first in a multi-symbol
  series.
* `remove_invalid_ohlc` uses the same `is_internally_consistent` predicate the
  validator does, so a record can no longer be reported invalid by one and
  dropped as valid by the other. It now also catches an `open` or `close`
  outside the high–low range, which the previous check missed.
* `parse_and_load` no longer overwrites each record's symbol with the dataset
  id, which had collapsed a multi-instrument load into one instrument.
* `DataManager.quality` records the report without replacing the dataset object.
  Quality is a measurement *of* a version, not part of it.

## Deliberately not built

* **Trade and depth ingestion from a flat file.** A `price`/`size` pair is
  indistinguishable from a partially populated bar without a declaration, and a
  depth book is not a flat table. `RecordType` has `BAR` and `QUOTE` only.
* **A Parquet reader.** The format is expressible in provenance via
  `RawSource.media_type`; reading it needs a third-party dependency, and
  AlphaLab has none. JSON needs no reader — a caller parses it with the standard
  library and hands the rows to `ingest_rows`, which takes the same pipeline a
  file does.
* **A corporate-action or holiday feed.** The boundary and the arithmetic ship;
  the data is an application's to supply, permanently.
* **Vendor broker adapters, an AI dependency, an OpenBB dependency.** None
  added. Runtime dependencies remain **zero**.

## Quality

| Metric | v3.0.0 | v3.1.0 |
| --- | --- | --- |
| Tests | 3956 | **4144** |
| Skipped | 0 | **0** |
| Warnings | 0 | **0** |
| MyPy (strict) | 910 files | **929 files** |
| Examples | 14 | **16** |
| Benchmarks | 47 | **48** |
| Runtime dependencies | 0 | **0** |

Ingestion is linear in row count, measured at 1,000 / 10,000 / 100,000 /
1,000,000 rows (10.3x, 11.7x and 10.3x for each 10x of data against a linear
prediction of 10x), and pinned by
`tests/regression/test_data_ingestion_complexity.py`.

---

# [3.0.0] - 2026-09-14

**The stable release: architecture frozen, documentation true.**

v3.0.0 adds no capability, moves no boundary, changes no schema and removes no
public name. It is the release in which AlphaLab's architecture is declared
frozen and the repository is made to describe itself accurately.

It is deliberately **additive**. Everything that would have made a v3.0 removal
breaking was taken a release early, in v2.17: seven deprecated surfaces removed
with no compatibility aliases, all four of ADR-0032's category C items
implemented, zero skipped tests and zero warnings.

## What was established

**The architecture audit.** A whole-repository audit, not limited to the
execution path, verified against the code rather than the documentation:

* **One authoritative owner per responsibility.** `ExecutionPipelineState` owns
  the execution step and `RunState` owns the run; the four drivers
  (`TradingSession`, `BacktestEngine`, `ReplayBacktest`, `LiveSession`) hold no
  state at all — none is a dataclass and none defines `__init__`. Ten snapshot
  owners, ten `capture` / `restore` / `from_primitives` triples, ten module-local
  schema constants and no aliasing.
* **Zero package-level import cycles**, measured over all 632 modules by AST
  rather than by grep. The one module-level cycle (`oms.state` ↔ `oms.snapshot`)
  is a documented deferred import inside `__serializable__`, and both import
  orders were shown safe from a cold interpreter.
* **No silent financial default.** The existing signature sweep was extended to
  dataclass field defaults and fallback expressions. Every remaining `"USD"` is a
  settlement declaration guarded by ADR-0028's two seams, or market-data
  attribution that never reaches accounting; `CapitalBudget.currency` is `""`,
  meaning *unstated*, and is refused where it cannot be determined.
* **The canonical path is linear**, re-measured at 500 → 8,000 records
  (≈2.0× per doubling), with the accounting identity holding at every size.
* **Zero runtime dependencies**, no declared entry point, no composition root.

The conclusion the audit had to reach, and did: **there is no known internal
problem that would require AlphaLab to be refactored immediately after declaring
it stable.** Everything else is classified as deliberate design, an external
dependency, or optional evolution — and `ROADMAP.md` now carries that
classification rather than a queue.

**The documentation truth freeze.** Every current-facing document was read in
full and corrected against the code. The substantive corrections:

* **`docs/ARCHITECTURE.md`** described removed packages as current architecture
  throughout its target-architecture half — `production`, `integrations`,
  `kernel` and a top-level `events` package appeared in the layer diagrams, the
  dependency rules, the package categories, the state-ownership table and the
  event-ownership table. Its state round-trip table still marked
  `ExecutionPipelineState` and `RunState` as **not** round-tripping, which has
  been false since v2.9 and v2.14; and it twice said a strategy does not see the
  marked portfolio, which has been false since v2.10 and which the same document
  contradicted two sections earlier. Its version history stopped at v2.0.0.
* **`README.md`**'s version badge read `2.13.0` while its own status table read
  `2.17.0`; its test counts disagreed with each other (3949 in one section, 2926
  in another) and with the suite (3956); its example table listed 12 of 14; its
  repository tree listed three removed packages; and its footer read `v2.11.0`.
* **`ROADMAP.md`** carried present-tense claims from v2.3, v2.4 and v2.5 that had
  since become false — "there is no connectivity to any real venue in this
  repository", "there is no object store in this repository", "no broker adapter
  reaches any venue" — said the lifecycle path was "deliberately not joined" to
  the execution path four releases after v2.16 joined it, described `kernel` as
  warning at import after v2.17 removed it, and had no v2.12 entry at all.
* **`docs/README.md`**, **`docs/SYSTEM_DESIGN.md`**, **`docs/VISION.md`**,
  **`docs/STATE_MODEL.md`**, **`docs/EVENT_MODEL.md`**,
  **`docs/GETTING_STARTED.md`** and **`docs/ENGINEERING_GUIDELINES.md`** each
  named removed packages or removed state types as current. `docs/VISION.md`
  additionally listed three items as remaining future work — wiring `replay` into
  the execution path, mark-to-market repricing, and consolidating the data
  surfaces — that were delivered in v2.2, v2.1 and v2.3 respectively.
* **A composition claim repeated since v2.4 was imprecise.** `README.md`,
  `docs/README.md`, `docs/ARCHITECTURE.md` and ADR-0013 said
  `alphalab.lifecycle` composes `research_assistant`. It does not
  import it: it imports `research`, `studio`, `enterprise`, `experiment_tracking`,
  `model_registry`, `deployment_manager` and `backtesting`, and takes the
  `StrategyDefinition` that `research_assistant.to_strategy_definition` produces.
  The dependency runs through the definition, not the package.
* **`SECURITY.md`** said AlphaLab depends on third-party Python packages. It
  declares `dependencies = []`.
* **The six strategy-runtime design documents** under
  `docs/architecture/strategy/` were pre-implementation design briefs with no
  status marker except one. Each now carries one, recording what shipped and
  where the implementation deliberately diverged.
* **ADR-0015** was still labelled `Proposed (v2.6)` although v2.6.0 shipped it
  and four documents cite it as normative. It is the only ADR whose status was
  wrong.

### Changed

- `pyproject.toml`, `alphalab.common.version` and `tests/unit/test_package_metadata.py`
  declare **3.0.0**. The `Development Status` classifier moves from
  `4 - Beta` to `5 - Production/Stable`.
- The v2.17.0 entry below reported `3949 passed`. The tagged tree reports
  **3956**; the figure is corrected there rather than carried forward.

### Added

- **`nowandfuture.md`** — the long-form project reference: purpose, ownership
  package by package, canonical models, schemas, invariants, what must not be
  changed casually, what is deliberately not implemented, what is external, and
  what optional evolution remains.

### Not changed

No source behaviour. No public name added, removed or renamed. No schema
constant moved. No test weakened: the suite is the same 3956 tests, and the only
test edited is the metadata test that pins the declared version.

---

# [2.17.0] - 2026-09-14

**The final engineering release.**

v2.17 exists so that v3.0 has nothing left to do but freeze. It does two things:
implements everything ADR-0032 deferred, and builds the three capabilities
ADR-0033 explicitly left open — "settlement-level multi-currency trading, with
the four blockers in decision 13; a strategy-class registry for the lifecycle
join; and a rate feed."

**The property that makes the three additions and not a rewrite**, pinned by
`test_no_capability_moved_another_ones_boundary`: the registry added no field to
`RunState` (still eight) or `ExecutionPipelineState` (still sixteen); FX rates
are still not run configuration *and* still not run state; multi-currency moved
one pipeline schema and one portfolio schema and no other constant; and the feed
took no dependency on the execution path.

## 1. Settlement-level multi-currency

All four of ADR-0033 decision 13's blockers are gone.

**Settlement truth and reporting truth are different numbers and stay apart.**
`PortfolioState.realized_pnl` and `commission_paid` were single cumulative
scalars naming no currency and are now `CurrencyAmounts` — currency to exact
amount — so a EUR fill accrues EUR P&L permanently and nothing is summed across
two. A valuation names one currency and converts into it on demand, recording
every rate. Translating at fill time would have been the smaller change and is
wrong: it destroys the only record of what was actually earned and bakes one
instant's rate into a cumulative figure.

**`ExecutionPipelineConfig.also_settles`** says which currencies a pipeline may
settle, and is **empty by default** — the single-currency pipeline every run had
before v2.17, byte-identical to it. Both ADR-0028 seams change from "equals the
settlement currency" to "is one of them", an `OrderInstruction` is stamped with
the *instrument's* own currency, and the resulting book is genuinely mixed — so
every valuation of it needs a rate table and refuses without one.

**Settlement conversion is an act, never a consequence.** A run that settles a
currency it has not funded is refused by `InsufficientFundsError`, and that
refusal is the capability: no fill converts cash to cover itself.
`PortfolioEngine.convert_cash` and `ExecutionPipeline.fund` / `.convert_cash` are
how the money gets there, recording both currencies, both amounts, the rate, its
`as_of` and its source on a new `CashConverted` event.

**Blockers 3 and 4.** `CapitalBudget.currency` is `""` — *unstated*, not
`"USD"` — which a single-currency pipeline determines and a multi-currency one
refuses. `_sync_risk_from_portfolio` reads `cash_in` rather than
`cash.balance(base)`, which had silently dropped every non-base balance; a run
holding most of its capital abroad would have reported almost no buying power and
refused every order, with nothing saying why.

**`alphalab.allocation` still knows nothing about exchange rates**, and that is
measured: threading an `FxRates` into it pulled all eighteen
`alphalab.portfolio` modules into a package that previously imported none of
them. The conversion happens at the pipeline and allocation receives a second
price map.

`PORTFOLIO_SNAPSHOT_SCHEMA` moves 2 → 3 and **refuses version 2**: a v2 payload
records `realized_pnl` as a bare number in no currency, and choosing one for it
would be a guess about money. `PIPELINE_SNAPSHOT_SCHEMA` moves 2 → 3 and keeps
v1 and v2 readable, because a v2 payload's missing `also_settles` genuinely
*means* the empty set. A default is allowed only when it is what the payload
already meant.

## 2. The FX rate feed

**AlphaLab still ships no FX data.** `alphalab.portfolio.fx_feed` is the
*boundary*, and it adds a contract rather than a single rate.

Without one, every caller folded quotes into a table itself and decided, alone
and usually implicitly, what to do about three things. A later quote is
`APPLIED`; a byte-identical one is a `DUPLICATE` (a venue redelivers after a
reconnect); an **older one is `SUPERSEDED` and not applied** — accepting it would
move the book's view of the market backwards because two packets arrived out of
order. Two quotes claiming one instant that disagree are **refused**, not ranked.

`FxRateSource` takes `MarketDataSource`'s shape: identity, provenance, and
nothing about order. `SequenceFxSource` is the deterministic source.
`FxFeedState` is durable, so a replayed run values its book with the rates the
original used. Staleness stays at conversion time; `silent_for` answers the
different question of whether the connection has gone quiet.

## 3. The strategy-class registry

The join ADR-0033 left as "the caller's knowledge". It is **not** in
`alphalab.lifecycle`, which still constructs nothing and still names no runtime
type — it is in `alphalab.strategy`, beside the protocol being registered.

It is not a second `StrategyDefinition`: it stores an identity, a factory and a
qualified name for provenance. It **never resolves a name to code** — no
`importlib`, no class-name derivation, because a name is not a type. A duplicate
registration is refused naming both incumbent and challenger, an unknown identity
is refused listing what *is* registered, and a factory returning something
undispatchable is refused at construction rather than at its first market event
where `Dispatcher` would blame the *strategy*.

`RunPlan.definition` was typed `object` and is now typed as itself, so it can be
handed straight to the registry.

## 4. Every ADR-0032 category C item

**Quadratic accumulation** is gone from eight standalone packages; two more
(`integrations`, `production`) were removed instead. Measured over a
2,500 → 20,000 doubling sweep: `distributed` 38.4s → 0.18s and 4.1x → 2.1x per
doubling, `feature_store` 7.8s → 0.18s, `plugins` 12.6s → 0.26s, and every
converted package now grows at ~2.0–2.1x.

**Profiling first is what made it work.** In three of them the containers were
not the dominant term: `distributed` spent ~65% re-sorting its queue per
submission and ~26% building a union of four containers per validation; `plugins`
spent ~54% calling `metadata()` on every registered plugin; `feature_store`
scanned the whole registry per registration. Converting the containers alone
would have left ~90% of `distributed`'s cost in place and made `feature_store`
**four times slower**. Each is now a derived index carried on the state, the v2.2
OMS pattern.

One term is deliberately left super-linear. `OptimizerState.pending_trials` needs
a start offset on `AppendOnlyLog`; that was implemented and measured at **+3.9%**
on `benchmark_execution_pipeline` across four interleaved runs, and refused — the
same trade ADR-0028 decision 7 refused at +1.78%.

**`AppendOnlyLog.__iter__`** became `itertools.islice`: 0.068s → 0.008s over
10,000 elements, an 8x constant every engine was paying. Bounded by index, so an
append mid-iteration is still never yielded.

**`ResearchPayload.parameters`** is genuinely immutable — copied into a
`MappingProxyType`, closing both the write-through-the-payload route and the
write-through-your-own-dict route. The annotation alone would have closed
neither. It also found a codec defect: a `MappingProxyType` is not a `dict`, so
`dataclass_to_dict` did not recurse into it.

**`BrokerProtocol`** no longer names two contracts.
`alphalab.brokers.protocol.BrokerProtocol` is `BrokerConnectorProtocol` — the
word this package already uses for its state, engine and error. **No alias.**

**`Dispatcher.dispatch_event`** takes `StrategyInboundEvent` instead of `Any`,
narrowed by naming the supertype both event families share. That needs no market
import and moves no hook selection, so no second dispatch authority appears.

## 5. Seven deprecated surfaces removed

`kernel`, `integrations`, `production`, `core.events`, `CommonEvent`, the
nine-module `alphalab.persistence` store and the ten-module orphan
`alphalab.runtime` lifecycle. All were scheduled for v3.0; removing them there
would have made the stable release a breaking one. All had **zero production
importers**.

**No compatibility aliases.** No removed name is re-exported, redirected or
served by a `__getattr__` — and `test_removed_surfaces_stay_removed.py` also
checks that none is re-exported under a *different* spelling, which would
preserve the ambiguous architecture while passing every other assertion. The
persistence **codec spine** and `RunStateStore` are untouched; that distinction
is why the store's notice was PEP 562 in the first place.

## 6. Zero skips, zero warnings

v2.16 reported `3767 passed, 2 skipped, 94 warnings`. v2.17 reports **3956
passed, 0 skipped, 0 warnings**, and neither was achieved by configuration.
*(This paragraph read "3949 passed" until the v3.0 documentation audit measured
the tagged tree and found 3956.)*

The two skips were a **gap**, not a duplicate: `SURFACES` carried `None` for the
`history` and `universe` views, so two of the six `StrategyContext` surfaces had
no structural check at all. The 94 warnings are gone because the code that
emitted them is gone. `pytest -q -W error::DeprecationWarning` passes, and a test
imports every module in the tree in a fresh interpreter with the warning fatal.

## 7. What the audit found that nothing had recorded

- **An invented Reg-T margin rate.** `MarginEngine.initial_margin` defaulted to
  `0.50` and `maintenance_margin` to `0.25`. A convention is not a universal, and
  the default produced a requirement computed against a policy nobody chose. Both
  are now required, as are `BrokerEngine.initialize(currency)` and
  `open_option_position(currency)`.
- **`from alphalab.common import *` raised `AttributeError`**, because `__all__`
  advertised `"Registry"`, which nothing defined.
- **`PersistentMap` and `PersistentSet` were reachable from no package surface**,
  while their sibling `AppendOnlyLog` was — despite typing ~100 public dataclass
  fields. AlphaLab ships `py.typed`, so a declared type a caller cannot import is
  a contract they cannot write against.

### Added

- `alphalab.portfolio.amounts.CurrencyAmounts`, `alphalab.portfolio.fx_feed`
  (`FxFeed`, `FxQuote`, `FxRateSource`, `SequenceFxSource`, `FxFeedState`,
  `FxFeedDecision`, `FxFeedOutcome`, `ConflictingQuoteError`, capture/restore),
  `alphalab.strategy.registry` (`StrategyClassRegistry`, `StrategyDeclaration`,
  `StrategyFactory`, `StrategyRegistration`, `DuplicateStrategyError`,
  `UnknownStrategyError`, `instances_for`, `runtime_for`).
- `ExecutionPipelineConfig.also_settles`, `.settlement_currencies`,
  `.is_multi_currency`; `ExecutionPipeline.fund`, `.convert_cash`;
  `PortfolioEngine.convert_cash`; `PortfolioState.settlement_currencies`;
  `CapitalBudget.currency`, `.states_currency`, `.in_currency`;
  `portfolio.events.CashConverted`; `RunPlan.strategy_id`.
- `PortfolioSnapshotProtocol.realized_pnl_in` / `.commission_paid_in`.
- `DistributedState.queued_ids`, `FeatureStoreState.registered_feature_ids`,
  `PluginState.registered_names` — derived indexes.
- `AppendOnlyLog.rest` is **not** added; see section 4.
- `alphalab.common` now exports `PersistentMap` and `PersistentSet`;
  `alphalab.portfolio` now exports `CurrencyAmounts`.
- A `rates` parameter on `process_record`, `process_quote`,
  `process_market_event`, `apply_execution_report`, `RunEngine.advance` and
  `apply_broker_execution`, each defaulting to the empty table.
- `examples/14_multi_currency_settlement.py`.

### Changed

- `PortfolioState.realized_pnl` / `commission_paid` are `CurrencyAmounts`.
- `PortfolioEngine.apply_fill` requires `currency`.
- `PortfolioSnapshotProtocol.realized_pnl` / `.commission_paid` are mappings.
- `alphalab.brokers.BrokerProtocol` → `BrokerConnectorProtocol`.
- `ResearchPayload.parameters` is a read-only `Mapping`.
- `Dispatcher.dispatch_event` / `StrategyEngine.process_event` take `BaseEvent`.
- `StrategyProtocol` is `runtime_checkable`.
- `MarginEngine` rate parameters, `BrokerEngine.initialize(currency)` and
  `open_option_position(currency)` are required.
- Eight standalone states hold `AppendOnlyLog` / `PersistentMap` / `PersistentSet`.
- `PORTFOLIO_SNAPSHOT_SCHEMA` 2 → 3 (refuses v2); `PIPELINE_SNAPSHOT_SCHEMA`
  2 → 3 (reads v1, v2, v3).
- `examples/05_broker_connection.py` rewritten against the canonical broker
  boundary; `benchmarks/benchmark_persistence.py` rewritten against
  `RunStateStore`.

### Removed

- `alphalab.kernel`, `alphalab.integrations`, `alphalab.production`,
  `alphalab.core.events`, `alphalab.common.CommonEvent`, the nine-module
  `alphalab.persistence` store, the ten-module orphan `alphalab.runtime`
  lifecycle. No aliases.
- `alphalab.common.__all__`'s non-existent `"Registry"`.
- `benchmarks/benchmark_event_pipeline.py`, `benchmark_integrations.py`,
  `benchmark_production.py` — they benchmarked removed packages.

---

# [2.16.0] - 2026-09-14

**The integrated runtime, governance, and FX — plus the refactor audit.**

Three production capabilities, each closing a *join* rather than filling a hole,
and a deliberate audit that classified every remaining structural finding. Two of
the three were designed years before they were built: ADR-0030 listed
`LiveDriver` in its Tier-3 table as "(later)", and ADR-0018 was written in v2.7
and deferred "so that the next release starts from a decision rather than from a
rediscovery". This release implements those decisions rather than redesigning
them.

**The property that makes them additions and not a rewrite**, pinned by
`test_no_capability_moved_another_ones_boundary`: the live driver added no field
to `RunState` and moved no run schema; FX added no field to run configuration and
moved no pipeline schema; governance moved exactly one schema, and only its own.

## 1. Integrated runtime

`runtime/session.py` said it against itself: "a live session driven by this
module still produces working orders and stops". Every half of the live path
existed and was tested; what nothing owned was the **cycle**.

**`alphalab.runtime.live.LiveSession`** is that cycle — settle, advance, route —
a Tier-3 driver on ADR-0030's definition, holding no state. `LiveRunState` is an
aggregate of the `RunState`, the `BrokerState` and the `ExternalOrderMap`, each
still owned by the module that owns it: no second cursor, no second accounting,
no second order book.

The order is the contract. A fill the venue has already reported reaches the
portfolio **before** the strategy is dispatched, or the strategy reads a book
that does not know about a position it already holds.

**Two ledgers, and a `DUPLICATE` in one says nothing about the other.** This is
the subtlest thing in the release and the first implementation got it wrong.
`BrokerState.executions` answers "has the venue-side bookkeeping recorded this
fill?"; `ExecutionState.reports` answers "has the *portfolio* booked it?". Both
are keyed by `execution_id` and both refuse their own repeat — and a fill in one
and not the other is the normal case, because `poll_executions` applies every
fill it fetches before returning it. Gating the portfolio on the broker layer's
answer silently dropped every live fill. A **break** stops a fill now; a
duplicate does not.

**The venue binding is durable.** `BrokerState` and `ExternalOrderMap` had no
snapshot at all through v2.15, so a live run that stopped forgot which of its
orders the venue held — and the duplicate-submission gate was worth exactly as
much as that mapping's durability, which across a process boundary was zero.
`alphalab.broker.snapshot` and `alphalab.runtime.live_snapshot` close it in two
nested envelopes, so a backtest payload is byte-identical to one written before.

**The lifecycle join.** `alphalab.lifecycle`'s own docstring ended "and the two
are joined by the caller", which meant nothing checked that a run was serving the
version an environment actually had live. `alphalab.lifecycle.execution.run_plan`
resolves a deployment into what should run and `authorize_run` refuses a run that
would serve anything else. A query with a refusal, not a second runtime: it names
no runtime type at all.

## 2. Approval, RBAC and audit

ADR-0018, implemented as recorded. Before it, the lifecycle's audit trail
answered *what* changed and *when* and was silent on *who*, while
`alphalab.enterprise` held a complete RBAC implementation with thirty-two tests
and — by `git grep` — **zero production consumers**.

* **`Governance(enterprise, actor_id, approval_required_in)`** is the required
  second argument of `promote_strategy_version`, `deploy_strategy_version`,
  `rollback_environment`, `retire_strategy_version` and the new
  `approve_deployment`. It has no default: an optional one that skipped the check
  would be the alternative ADR-0018 rejected as "a gate anyone can bypass by
  calling the function directly".
* **The actor reaches both records** — `StrategyPromotionRecord.actor_id` and
  `DeploymentRecord.actor_id` — so the deployment ledger, which the lifecycle
  calls "the only answer to what is live", also answers who put it there.
* **Approval enforces separation of duties.** An approval names an exact
  `(name, version, environment)`, and one granted by the deployer does not count.
* **`governance_log`** reads the three append-only records the lifecycle already
  keeps, and maintains no fourth.
* **Two logs, one authority each.** Nothing writes into `enterprise.AuditEvent`
  and no governance entry point returns an `EnterpriseState`.

**An act no principal requested records no actor.** An incumbent archived because
a replacement displaced it was not archived *by* anyone; `actor_id=""` is the
honest answer. **A rollback needs no approval** — it returns an environment to a
version that already passed whatever gate was in force, and a control that stops
a firm taking a bad release down is not a control.

## 3. True FX / multi-currency

Four ADRs deferred to "the release that supplies the rate source". The shape of
what it supplies is decided by ADR-0020's rejected alternative: *"A configured
rate is an invented one, and a figure derived from it is exactly as wrong as the
figure being removed, with the added cost of looking authoritative."*

`alphalab.portfolio.fx` therefore holds **supplied** rates only. A rate requires
a source and an `as_of`; a non-positive rate, a currency against itself, and two
quotes for one pair are each refused. There is **no triangulation and no implicit
inversion** — EUR/USD at 1.10 does not make USD/EUR `1/1.10`, and
`with_inverses()` marks what it mints as `derived`. A **stale** rate is refused
rather than used.

**The rule did not fork.** `assert_single_currency_book` is still the one
implementation; a currency it can convert stopped being one it must refuse, and a
pair it was given no rate for still is — naming which pair. **The fast path is
untouched**: a homogeneous book takes the same code it always did, so the +1.78%
ADR-0028 measured for guarding the component sums is paid by nobody.

A converted valuation **records every conversion it performed**. ADR-0020 removed
a number in no currency; a number in a currency the book is not wholly in, with
no statement of how it got there, would be the same defect wearing a rate.

**The settlement boundary does not move, and the reason is now sharper.**
ADR-0028 refused a permissive mode because a mixed book would make the next
snapshot raise, or because converting "is FX, and it is deferred". FX removes the
first objection and not the second: `realized_pnl` and `commission_paid` are
single cumulative scalars naming no currency, so a run that *traded* two would
sum them across both. v2.16 closes the **valuation** gap the documentation
claimed and names the four blockers before settlement-level multi-currency.

## 4. The refactor audit

A deliberate search for the internal problems that would make AlphaLab worth
refactoring immediately after declaring v3.0 stable. Twenty-one findings, each
classified as **required before v3.0**, **valid current design**, or **optional
post-v3.0 evolution**. Nothing left as "maybe". See ADR-0032.

Six were required and are fixed. Two existed because a previous release named a
defect class correctly and fixed only some of its instances:

* **The strategy dispatcher identified market events by class *name*.**
  `alphalab.live.events.TickReceived` — a different class with a different
  payload — was routed to `on_tick`, and the resulting `AttributeError` was
  reported as a **FAILED strategy**. Routing now matches module *and* name, which
  identifies a class exactly. It is deliberately not `isinstance`: ADR-0016
  decision 3 forbids `alphalab.strategy` any dependency on `alphalab.market`, and
  importing the canonical types was tried and caught by that boundary's test.
* **Four of six `StrategyContext` protocols were still decorative.** ADR-0031
  fixed `history` and `universe` and left the four the pipeline had populated
  since v2.10 empty, with fifteen construction sites still passing `object()`.
  Under `mypy --strict` a strategy could write `context.history.bars(asset)` and
  could **not** write `context.portfolio.cash("USD")`.
* **`benchmarks/benchmark_workbench.py` had never run** — it crashed on iteration
  0 at every tag back to v2.14 — and three production defects were underneath:
  a rendered tab whose identifier no view exposed, a per-delegation scan of the
  whole Studio event log matching a class name, and pre-v2.1 quadratic
  accumulation in both packages. It now completes 100,000 cycles in ~3.1s.
* **A portfolio optimizer returned silently wrong allocations** for mismatched
  inputs, and **`ARCHITECTURE.md` listed two gaps v2.3 had closed**.

Eleven findings are recorded as **intentional**, each pinned by a regression
test; four as **future evolution**, deliberately not pulled in.

## Added

* `alphalab.runtime.live` — `LiveSession`, `LiveRunState`, `live_health`.
* `alphalab.runtime.live_snapshot`, `alphalab.broker.snapshot`.
* `alphalab.lifecycle.execution` — `run_plan`, `authorize_run`.
* `alphalab.lifecycle.governance` — `Governance`, five permissions,
  `ApprovalRecord`, `governance_log`; `approve_deployment`.
* `alphalab.portfolio.fx` — `FxRate`, `FxRates`, `FxConversion`, `NO_RATES`.
* `alphalab.workbench.views.active_tab`; the six `No*` strategy-context null
  objects; members on four `StrategyContext` protocols.
* `docs/ADR/0032-...md` and `docs/ADR/0033-...md`.

## Changed — breaking

* **`governance` is the required second argument** of the four governed lifecycle
  entry points.
* **`LIFECYCLE_SNAPSHOT_SCHEMA` 1 → 2.** A version 1 payload is refused, never
  read: ADR-0018 rejected optional decoding at schema 1 because it gives one
  version two shapes. `DEFAULT_SCHEMA_VERSION` stayed at 1.
* A class merely *named* `TickReceived` / `QuoteReceived` / `TradeReceived` no
  longer reaches a strategy hook.
* `optimize_maximum_sharpe` / `optimize_minimum_variance` /
  `optimize_inverse_volatility` raise `OptimizationError` on a shape mismatch or
  a missing volatility.
* `StrategyStudioState`, `Project` and `WorkbenchState` hold `PersistentMap` and
  `AppendOnlyLog`.

## Tests

`pytest -q` -> **3767 passed, 2 skipped** (baseline 3580). `ruff check`,
`ruff format --check` and `mypy .` (1003 files) clean. All 13 examples run and
all 50 benchmarks pass.

New suites: `test_live_session.py` (25), `test_integrated_runtime.py` (7),
`test_lifecycle_governance.py` (32), `test_fx_valuation.py` (39),
`test_v216_capabilities.py` (3), `test_strategy_event_routing.py` (13),
`test_strategy_context_contracts.py` (30), `test_workbench_delegation.py` (13),
`test_optimizer_inputs_are_refused.py` (14),
`test_shared_names_stay_distinct.py` (14).

---

## Appendix: the refactor audit in full

Section 4 above summarises it. This is the record, written when the audit
completed and kept because the reasoning is the point.

**The refactor audit: every known structural defect classified, six fixed.**

The audit is a deliberate search for the internal problems that would make AlphaLab
worth refactoring *immediately after* declaring v3.0 stable. Twenty-one findings,
each classified as exactly one of **required before v3.0**, **valid current
design**, or **optional post-v3.0 evolution**. Nothing left as "maybe". See
ADR-0032.

Two of the six required fixes existed because a previous release named a defect
class correctly and fixed only some of its instances. That is the pattern the
audit was most useful for: not an unknown problem, but a known one applied
unevenly.

## Fixed — required before v3.0

### The strategy dispatcher identified market events by class *name*

`alphalab.strategy.dispatcher` selected four of its seven hooks with
`type(event).__name__ == "TickReceived"` and three siblings, under a comment
that began "Assuming generic market events differentiate via class type or
structure". Three packages here define a class by one of those names.

`alphalab.live.events.TickReceived` carries `provider_id` / `symbol` /
`tick_type` where the canonical event carries a `tick`. It was routed to
`on_tick`, the strategy read `event.tick`, and the resulting `AttributeError`
was caught by the dispatcher and reported as a **FAILED strategy** — blamed for
a routing mistake the framework made. `alphalab.marketdata.events` collided on
two more names.

Routing now matches the module *and* the name, which identifies a class exactly.
It is not `isinstance`: ADR-0016 decision 3 forbids `alphalab.strategy` any
dependency on `alphalab.market`, an existing regression test enforces it, and
importing the canonical types was tried and caught. `test_strategy_event_routing.py`
checks the name table against the real types class by class, through the layer
that may import both, so it cannot drift.

`BookUpdated` and `SnapshotCreated` reach no hook, and that is now a stated
boundary with a reason rather than an omission. `StrategyProtocol.on_quote`'s
docstring claimed "Top-of-Book **or L2** quote update" and was corrected.

### Four of six `StrategyContext` protocols were still decorative

ADR-0031 named this defect precisely — a field whose protocol "declares no
methods, and every construction site in the repository passes `object()`" — and
fixed `history` and `universe`. `PortfolioSnapshotProtocol`,
`MarketViewProtocol`, `RiskViewProtocol` and `OrderFacadeProtocol`, the four the
pipeline has populated since v2.10, were left empty, and fifteen construction
sites still passed `object()`.

AlphaLab ships `py.typed`, so this reached every user: under `mypy --strict` a
strategy could write `context.history.bars(asset)` and could **not** write
`context.portfolio.cash("USD")` — *"PortfolioSnapshotProtocol has no attribute
cash"* — for the one surface ADR-0026 exists to supply.

The four protocols now declare what `alphalab.runtime.context_views` implements.
`NoPortfolio`, `NoMarket`, `NoRiskView` and `NoOrders` replace every `object()`,
following `NoHistory` / `NoUniverse`: they answer "nothing" and say so through
`available`, so *no portfolio was supplied* stays distinguishable from *the book
is empty*. All six null objects are exported from `alphalab.strategy`.

### `benchmarks/benchmark_workbench.py` had never run

It crashed on its first iteration with `WorkbenchValidationError: Tab 'bt-BT-0'
is not open.`, identically at every tag back to v2.14. The benchmark was wrong,
and it had no better option — three production defects were underneath it.

* **The rendered tab could not be named.** `WorkbenchEngine.run_backtest` opens
  a tab named after the `result_id` Strategy Studio *mints*, not the
  `backtest_id` the caller passed. `Tab.is_active` existed and every transition
  maintained it, but no view exposed it. **`alphalab.workbench.views.active_tab`**
  is that missing surface.
* **Finding Studio's result scanned the whole event log** and matched a class
  name — O(events) per delegation. It now reads only the events that call
  appended, by type.
* **Both packages accumulated the pre-v2.1 way.** `(*state.events, evt)`,
  `dict(state.backtest_results)` and `(*proj.backtests, config)`: three
  quadratic terms in one loop, throughput halving on every doubling.
  `StrategyStudioState`, `Project` and `WorkbenchState` now use
  `AppendOnlyLog` and `PersistentMap` — the containers v2.1 and v2.2 introduced
  for exactly this and that these packages never took. No new mechanism.

A fourth defect surfaced while fixing the first, and had been unobservable for
the same reason: `WorkbenchManager.close_project` could leave pinned tabs with
**no active tab**. Every transition now maintains the invariant.

| Workload | Before | After |
| --- | --- | --- |
| `benchmark_workbench` (100,000 UI cycles) | crashed on iteration 0 | **3.1s, 32,132 cycles/sec** |
| Workbench session scaling (2x workload) | ~3.2x | **~2.1x** |
| `benchmark_strategy_studio` (10,000 backtests) | 0.76s | **0.12s** |

All 50 benchmarks now pass; 49 did before. The benchmark measures the same thing
it always claimed to, at the workload it always declared.

### A portfolio optimizer returned silently wrong allocations

Three ways of passing inconsistent arguments to
`alphalab.portfolio_optimizer.optimizer` produced a portfolio instead of an
error:

* `optimize_maximum_sharpe(("A","B","C"), (0.1, 0.2), cov_3x3)` returned weights
  for three assets. The matrix-vector product iterates the *vector*, so the
  third expected return and the third covariance column were dropped and C came
  out at exactly zero weight — an allocation decision made by a length mismatch.
* `optimize_inverse_volatility` read `volatilities.get(symbol, 1.0)`, so an
  asset missing from the mapping was sized as though its volatility were 1.0 —
  beside 10%-vol assets, a tenth of its proper weight.
* A covariance matrix of the wrong shape raised `IndexError`, not the package's
  documented `OptimizationError`.

All three are refusals now. The inversion itself was examined and deliberately
left alone: elimination without partial pivoting is the standard backward-stable
choice for the symmetric positive-definite matrices a covariance matrix is, a
search over 20,000 near-degenerate cases found no material inaccuracy, and a
singular matrix is already refused.

### `ARCHITECTURE.md` listed gaps that v2.3 had closed

The "Known gaps" list still said market-data model convergence was "not done"
and `broker` / `brokers` overlapped, both "deferred to v2.3" — three releases
after v2.3 closed them, with regression tests asserting the identities. Corrected,
under the same release criterion that made the v2.15 docstring truth-up a
blocker.

## Documented — valid current design

Eleven findings that look like duplication or a layer violation and are not,
each pinned by `tests/regression/test_shared_names_stay_distinct.py` so a future "unification"
has to break an assertion and read a reason first: the two `OrderBook`s (my
working orders, the market's depth), the two `PortfolioEngine`s (accounting,
construction), `optimizer` vs `portfolio_optimizer`, the converged
`broker` / `brokers` boundary, the two matrix inversions, the three deprecated
zero-consumer packages, the absent CLI, the absent vectorized layer, and
`lifecycle` taking `studio`'s `StrategyDefinition` rather than defining a second
strategy declaration.

## Recorded — optional post-v3.0 evolution, not implemented here

Ten standalone packages still accumulate quadratically (measured: `scheduler`
grows at ~3.2–3.8x per doubling); `ResearchPayload.parameters` is a `dict` on a
frozen dataclass; `brokers.protocol.BrokerProtocol` shares a name with the
canonical boundary; `Dispatcher.dispatch_event` still takes `event: Any`. None
is on the execution path and no documented claim is false. See ADR-0032.

## Added

* `alphalab.workbench.views.active_tab` — the focused tab, or `None`.
* `NoPortfolio`, `NoMarket`, `NoRiskView`, `NoOrders`, and the previously
  internal `NoHistory` / `NoUniverse`, exported from `alphalab.strategy`.
* Declared members on `PortfolioSnapshotProtocol`, `MarketViewProtocol`,
  `RiskViewProtocol` and `OrderFacadeProtocol`.
* `docs/ADR/0032-the-refactor-audit-and-the-v3-condition.md`.

## Changed

* `StrategyStudioState`, `Project` and `WorkbenchState` hold `PersistentMap` and
  `AppendOnlyLog` where they held `dict` and `tuple`. Both are `Mapping` and
  `Sequence`; value semantics and full history are unchanged.

## Tests

`pytest -q` -> **3662 passed, 2 skipped** (baseline 3580). `ruff check`,
`ruff format --check` and `mypy .` (992 files) clean. All 13 examples run and
all 50 benchmarks pass.

New regression suites: `test_strategy_event_routing.py` (13),
`test_strategy_context_contracts.py` (30), `test_workbench_delegation.py` (13),
`test_optimizer_inputs_are_refused.py` (14),
`test_shared_names_stay_distinct.py` (14).

---

# [2.15.0] - 2026-09-13

**Real Execution, Streaming Market Data, Artifact Storage, and the Two
Completed Boundaries.**

Five capabilities had a contract and nothing behind it. Each of them is now
implemented, and each landed on a boundary that already existed rather than
beside one.

The repository said so itself, in five places:

* `ARCHITECTURE.md`: "**AlphaLab does not support live trading.** It supports
  the adapter contract a live venue would be reached through." Routing,
  reconciliation, pre-trade gates and idempotent submission were all real and
  tested. There was no way to reach a venue.
* `market/provider.py`: "It is a **history** source ... It does not poll,
  subscribe, reconnect or stream." `binanceClient.subscribe` was a documented
  no-op. There was no socket anywhere on the canonical path.
* `ArtifactRef`: "**AlphaLab never reads, writes or hashes those bytes**; there
  is no object store here." The `checksum` field was a place for a number nobody
  computed, on a type whose docstring promised it "lets a later reader detect
  that the file behind a version changed".
* `classify_instrument`: a reclassification happened "silently, with no refusal
  and no event", so the registry could say *what* an instrument was classified
  as and never *who said so, from what source, or as of when*.
* `HistoryAccessorProtocol` and `UniverseProtocol` declared **no methods at
  all**, and every construction site in the repository passed `object()`.

See **ADR-0031**.

## Added

- **One TLS policy, for every outbound connection.** `alphalab.common.tls` —
  `MINIMUM_TLS_VERSION` and `tls_context()`. Three call sites reach somebody
  else's server over TLS (the WebSocket feed, the venue transport, the provider
  REST client) and all three share this definition, because a security floor
  written down three times is a floor that can drift.

  It exists because `ssl.create_default_context()` **does not pin a protocol
  floor**: it sets neither `OP_NO_TLSv1` nor `OP_NO_TLSv1_1`, and
  `minimum_version` comes back as whatever the host's OpenSSL build and
  `openssl.cnf` impose. On one machine that is TLS 1.2; on a host with a
  permissive crypto policy the same code negotiates TLS 1.0, which RFC 8996
  deprecated. A guarantee that holds because of how a machine happens to be
  configured is not a guarantee the code has — the same reason
  `UnresolvedIdentity` is refused at the source boundary rather than trusted to
  be configured correctly.

  Certificate verification (`CERT_REQUIRED`) and hostname checking
  (`check_hostname=True`) are `create_default_context`'s and are preserved
  exactly. The floor is TLS 1.2 rather than 1.3 because 1.3 is not yet universal
  at trading venues, and refusing a 1.2-only venue would be a functional break
  rather than a security gain. No ceiling is set, so 1.3 is used whenever the
  peer offers it. There is deliberately **no parameter that lowers the floor**
  and no retry-on-older-protocol fallback, which is the downgrade an attacker
  would try to provoke.

  It lives in `common` because it belongs to neither `broker` nor `marketdata`,
  and importing it across would have added a `broker → marketdata` dependency
  for a security constant. The package graph is unchanged: `common → []`,
  `broker → [common, core]`, `marketdata → [common, data]`, no cycles.
- **A venue transport.** `alphalab.broker.transport` — `VenueTransport`,
  `HttpVenueTransport` (authenticated JSON-over-HTTP with HMAC-SHA256 request
  signing, standard library only), `VenueResponse` and `VenueCredentials`.
  Deliberately a *separate* seam from `marketdata.transport`, which is
  unauthenticated and GET-only: order submission needs a body, a method that is
  not GET, a signature, and the status code. **The status code is the
  load-bearing part** — a venue refusing an order (`4xx`) and a venue being
  unreachable (a socket error) are different facts, and only the absence of an
  answer raises. An `https://` venue is reached with an **explicit** TLS
  context, so an order submission never inherits its security properties from a
  machine's configuration.
- **A real broker adapter.** `alphalab.broker.venue.RestVenueBroker`, a full
  `BrokerProtocol`: submit, acknowledge, reject, cancel, replace, order status,
  fill polling, account, positions, connect/heartbeat/disconnect, and recovery
  by reading an order back after a lost response. `runtime.broker_routing`
  routes to it without knowing which adapter it has, and its fills reach the
  portfolio through `apply_execution_report` — the function a simulated fill
  takes.
- **A WebSocket client.** `alphalab.marketdata.websocket` — RFC 6455 over the
  standard library, with `wss://` connections made through the shared TLS
  policy: opening handshake with the accept token **verified** rather
  than merely required, all three payload-length forms, client-side masking,
  continuation reassembly, ping/pong, and the closing handshake.
- **A streaming market-data source.** `alphalab.market.stream.StreamingSource`,
  which **is a `MarketDataSource` and nothing more** — `records()` already
  returned an iterator, so a generator pulling a live socket satisfies it with
  no new abstraction and `TradingSession.run` needed no change. Connection,
  subscription, incremental events, per-symbol sequence deduplication, gap
  counting, malformed-message handling, staleness, heartbeat-based liveness
  detection, reconnect-and-resubscribe, bounded frame buffering and graceful
  shutdown.
- **Artifact storage.** `alphalab.model_registry.artifact_store` —
  `ArtifactStore`, `FileArtifactStore` (atomic writes, sharded, digest verified
  before anything is returned) and `MemoryArtifactStore` (the deterministic
  double, constructed **by name**). **Identity is the content**: an artifact is
  addressed by the SHA-256 of its bytes, so storing identical bytes twice is one
  artifact, two environments agree with no shared database, and a reference
  cannot name bytes that hash to something else. It produces
  `model_registry`'s own `ArtifactRef` — no second reference type.
- **Classification provenance.** `alphalab.instrument.classification` —
  `SectorClassification` (label, `source`, `as_of`) and an append-only
  `ClassificationHistory` per instrument. `classify_instrument` and
  `classify_instruments` gained optional `source` and `as_of`;
  `classification_of`, `classification_history` and `sector_as_of` read them.
  **Append-only, because overwriting is mutable historical attribution** — a
  correction is a new fact, and the entry it corrects stays readable.
- **A durable security master.** `alphalab.instrument.snapshot` —
  `capture` / `restore` / `from_primitives` for the registry. This supersedes
  ADR-0027's "persisting the `InstrumentRegistry`" non-goal, and **only** that
  entry: the premise changed, because the classification history is a record of
  a *sequence of acts* and is not re-derivable from a declaration file.
  `asset_id` is re-derived on restore, never read, so a snapshot cannot assert
  an identity.
- **`StrategyContext.history`.** `runtime.context_views.HistoryView` — a
  clock-bounded accessor over the market engine's event log, with `as_of` taken
  from the **event** and never a wall clock. Look-ahead safety rests on a
  structural fact (the log holds only already-published events) *and* an
  enforced filter. Constructing it is O(1); reading walks backwards and stops at
  `limit`.
- **`StrategyContext.universe`.** `runtime.context_views.UniverseView` —
  membership is the **instrument registry**, answering ADR-0026's deferred
  semantic question. A run without one has an empty universe and `configured`
  says why; the priced assets are a different question and keep their own name.
  `universe.sector()` is where the security master reaches the strategy.

## Changed

- `_populate_context` overlays **six** fields instead of four. Both additions
  are references to state already in scope, measured at nothing across the
  execution, backtesting and runtime benchmarks against v2.14.
- `StrategyContext.history` and `.universe` gained defaults (`NoHistory`,
  `NoUniverse`), so a caller building a context by hand omits them rather than
  fabricating a placeholder — and gets a value that **says** it supplies nothing
  instead of one that quietly looks empty. Every construction site in the
  repository was updated.
- `HistoryAccessorProtocol` and `UniverseProtocol` declare real methods.
- **`pyproject.toml`, `alphalab.common.version` and the metadata test all said
  `2.13.0`**, and are now `2.15.0`. v2.14.0 shipped without a version bump; this
  corrects it rather than carrying it forward.

## Fixed

- **`HttpTransport.get` inherited its TLS floor from the host.** The provider
  REST client behind `ProviderHistorySource` called `urllib.request.urlopen`
  without an explicit `context=`, so market-data fetches took whatever minimum
  protocol the machine's OpenSSL allowed — pre-existing since v1.39.0. It now
  uses `alphalab.common.tls`. No static analyser could have found this: urllib
  builds the context internally, so there is no `SSLContext` construction in
  AlphaLab's dataflow to flag. The repo-wide regression guard found it.
- `StreamingSource` caught `TypeError`/`ValueError` but not `KeyError`, so a
  venue message *missing* a field would propagate out of the generator and kill
  a live session holding positions. Now counted as malformed like every other
  unusable message.
- Recording provenance initially made `classify_instrument(reg, id, None)` on an
  *unclassified* instrument stop being a no-op, putting a "sector withdrawn"
  entry in the audit trail of an instrument that never had one. The v2.11 no-op
  is preserved explicitly.
- `test_lifecycle_registry_complexity.py`'s seven timing assertions took a
  single sample each, and the smallest was ~4ms — small enough for one garbage
  collection to tip its ratio past the bar. They now measure best-of-3. **No
  threshold changed**: a deliberately quadratic implementation still measures
  13.9x against the 8.0x bar. Measured directly, the path under test is flat at
  ~4µs/item from 1,000 to 32,000 names.

## Explicitly not in this release

- Verification against any commercial venue. This environment has no network
  egress and holds no vendor credentials; both transports say so in their own
  docstrings. The protocol is proven against local servers that verify
  signatures, timestamp windows, idempotency keys and WebSocket accept tokens.
  **The connectivity exists; the vendor integration does not.**
- Any named vendor's request shapes. The `alphalab.integrations` clients
  (Alpaca, IB, Zerodha) remain canned-response stubs.
- Allocation visibility in the strategy context — ADR-0026 refuses it
  permanently, and adding it to complete a checklist would duplicate
  `AllocationEngine`'s authority.
- Overlaying `StrategyContext.clock`, which ADR-0026 recorded as the caller's.
- Methods on `MarketViewProtocol`, `PortfolioSnapshotProtocol`,
  `RiskViewProtocol` or `OrderFacadeProtocol`. They remain method-less as v2.10
  left them; the two that were *blocking a capability* are the two that changed.
- Removal of the deprecated `alphalab.production` and legacy `persistence`
  modules. Those are v3.0's.
- A supervised live *process*. A live driver over `RunEngine` is what ADR-0030
  anticipates; assembling one is not this release.

## Verification

`ruff check`, `ruff format --check`, `mypy .` (987 files, strict) and
`python -m build` all clean. **3,580 tests pass** against v2.14.0's 3,335,
stable over consecutive full-suite runs. All 13 examples run. Execution,
backtesting and runtime benchmarks are within run-to-run noise of v2.14.0.

35 of those tests are TLS regression guards
(`tests/regression/test_websocket_tls_policy.py`,
`tests/regression/test_venue_transport_tls_policy.py`), including two repo-wide
AST checks — every `SSLContext` must pin a `minimum_version`, and every
`urlopen` must pass an explicit `context`. Each guard was verified to **fail
when its fix is removed**, and the load-bearing ones monkeypatch the *ambient*
default to something weak and assert the floor holds anyway, which is what
distinguishes a real fix from one that merely looks right on a well-configured
machine.

---

# [2.14.0] - 2026-09-12

**Run Runtime Unification.**

*This entry was reconstructed in v2.15 from the v2.14.0 tag, ADR-0030 and the
release diff. v2.14.0 shipped without a changelog entry and without a version
bump — both are recorded here rather than left as a gap in the history.*

The run layer was implemented twice. `TradingSession.resume` and
`BacktestEngine.resume` were character-identical, and two owners of one
determinism contract is a contract that can drift. See **ADR-0030**.

## Added

- **`alphalab.runtime.run`** — `RunEngine` over `RunState`, the canonical owner
  of a record-driven run: the cursor, what it declined to act on, what each
  record produced, and the identifier scope a stopped run continues in.
  `RunConfig`, `RunStep` and `SkippedRecord` come with it.
- **`alphalab.runtime.run_snapshot`** — `RUN_SNAPSHOT_SCHEMA = 1`, `RunSnapshot`,
  `RunObjects` and the `capture` / `restore` / `from_primitives` trio, replacing
  the two per-driver snapshot modules.

## Changed

- A **driver** is now anything that decides which record comes next and what
  clock reading judges it. `TradingSession`, `BacktestEngine` and
  `ReplayBacktest` are the three, and they hold no run state of their own.
- `RunState.source_id` gives a backtest's dataset identity a home on the
  captured state, which it previously lacked.

## Removed

- `SessionState`, `SessionConfig`, `BacktestState`, `BacktestConfig` and
  `BacktestStep`; `runtime.session_snapshot`, `backtesting.snapshot` and
  `backtesting.config`; `SESSION_SNAPSHOT_SCHEMA` and
  `BACKTEST_SNAPSHOT_SCHEMA`.

## Deprecated

- **`alphalab.production`** — removed in v3.0. It names itself after a runtime
  it does not run and records a durability it does not provide; measured at
  v2.13 it had zero production importers.

---

# [2.13.0] - 2026-09-12

**Durable Run State + the Run-State Store.**

`capture` / `restore` have covered `ExecutionPipelineState`, `SessionState` and
`BacktestState` since v2.9, and `StrategyStateProtocol` closed the last
precondition in v2.10. A run could be described completely and rebuilt exactly.
It could not be **put anywhere**.

Measured at v2.12: zero filesystem calls in `alphalab` — the one I/O call in the
package is `urllib.urlopen`, in `marketdata/transport.py`. `MemoryStorage` was
the only `PersistenceProtocol` implementation, held everything in memory, had no
run identity, no sequence, and no decoder for its own `PersistenceState`. And no
production module imported `runtime.snapshot`, `runtime.session_snapshot` or
`backtesting.snapshot` at all: their only callers were tests. The one object in
the tree that claimed to own recovery — `production.Checkpoint` with
`RecoveryEngine` — held six opaque caller-supplied strings and restored nothing.

The gap was not serialization, not schema, and not a missing restore boundary.
**Durability had no owner.**

There was also a defect underneath it. `MemoryStorage._create_id()` calls
`new_id()`, which reads the ambient identifier source, so every storage
operation drew from whatever stream was installed. Inside a run's `id_scope`
that is the *run's* stream: one `save_snapshot` plus one `append_event` advanced
`draws` **0 → 2**, and the two identifiers it took were the run's own next two —
stamped onto a `SnapshotSaved` and an `EventAppended` while the run skipped to
its fourth and fifth. `load_snapshot` drew as well, so a durable store built on
that protocol could not have *read a run back* without changing it.

The shape of the answer was already in the repository. `marketdata/transport.py`
diagnosed the same class of problem — "silently fake data with no seam to ever
make it real" — and answered it with a narrow `Transport` protocol, a real
`HttpTransport`, and a `StaticTransport` a caller constructs by name. This is
that shape, applied to persistence. See **ADR-0029**.

## Added

- **`RunStateStore`** — the one owner of durable run state, in
  `alphalab.persistence`. Four methods over `(run_id, sequence) → payload`:
  `put`, `get`, `latest`, `list_runs`. **Payload-agnostic**: it moves a `str`,
  imports no snapshot, runtime, session, backtesting, portfolio, OMS or strategy
  module, and never decodes what it holds. There is no `delete`, no `append`, no
  query language and no transaction, because nothing here needs one.
- **`FileRunStateStore`** — the real local backend. Standard library only, so
  `dependencies = []` stays true. Writes atomically (temporary file in the
  destination directory, `fsync`, then `os.replace`), records a SHA-256 digest
  and **verifies it before any decoder runs**. The root must already exist and be
  writable; a missing root, a root that is a file, and an unwritable root each
  **raise**. It never falls back to memory.
- **`MemoryRunStateStore`** — an explicitly named deterministic double, the
  `StaticTransport` of this boundary. Same contract, same refusals, same
  ordering. A caller constructs it by name; nothing selects it automatically and
  `FileRunStateStore` never degrades into it.
- **`RunStateRef(run_id, sequence)`** — an **identity, not a location**. Renders
  `run_id@sequence` on the separator `alphalab.lifecycle.identity` already uses,
  and refuses an empty `run_id`, a `run_id` containing `"@"`, a non-integer
  sequence and a negative one. It carries no URI, no path, no checksum and no
  byte size: a backend's addressing stays inside that backend, so a second
  backend would change no caller. Deliberately *not* shaped like `ArtifactRef`,
  which describes bytes AlphaLab never holds.
- **`RUN_STATE_ENVELOPE_SCHEMA = 1`** — the only new schema constant. A
  module-local literal, versioning what the store records *about* a payload and
  nothing inside it.
- **`examples/13_durable_run_state.py`** — a run stopping after five records,
  crossing to a separate interpreter, finishing six more, and comparing
  byte-identical against a run that never stopped.
- **ADR-0029**, *The Run-State Store and the Durability Boundary*.

## Changed

- **Persistence draws no identifier from the run's stream.** A complete
  `put` / `get` cycle inside `id_scope` advances `draws` by **exactly zero** —
  on both backends, on every method in isolation, and on the refusal paths where
  a stray identifier would otherwise hide. Neither store module calls `new_id`,
  and a structural test keeps it that way. This is what makes a mid-run
  checkpoint safe in a seeded run.
- **`alphalab.common.serialization` resolves `__serializable__` on the type**
  rather than through a `runtime_checkable` protocol check. Profiled on a
  1,600-event snapshot, that one `isinstance` was ~60% of `serialize`:
  1,827,034 calls into `inspect._shadowed_dict` and 557,008 protocol checks,
  against 0.19s actually spent encoding JSON. Measured against the pre-change
  implementation kept verbatim as an oracle: **698.0 ms → 188.8 ms, 3.70×, for a
  byte-identical 6,706,275-byte payload.** Every snapshot in the repository is
  faster — portfolio, OMS, allocation, lifecycle, pipeline, session, backtest.
  The one behavioural difference is recorded rather than glossed: a
  `__serializable__` set on an *instance* is no longer consulted, only one
  declared on a class. Dunder lookup conventionally goes through the type, and
  all seven declarations here are `def` at class scope.
- **`production.Checkpoint` and `RecoveryEngine` now say what they do.**
  Documentation only — no behaviour change, nothing removed, nothing aliased.
  Their state fields are opaque strings this package never decodes, `recover`
  restores nothing, and the docstrings now name `RunStateStore` as the boundary
  that does.

## Deprecated

- **The original nine-module persistence store** — `protocol`, `storage`,
  `state`, `engine`, `adapter`, `snapshot`, `views`, `validation`, `events` —
  is deprecated, and **removed in v3.0**. Measured at v2.12 it had **zero**
  production importers.
- **The codec spine remains canonical and is untouched**: `serializer`,
  `decode` and `exceptions` are imported by all seven snapshot modules and are
  not deprecated.
- The notice fires on **use of a deprecated name through the package**, not on
  importing the package, through the PEP 562 mechanism
  `alphalab.common.CommonEvent` already uses and for the same reason: an
  import-time warning here would fire on every consumer of `serialize` and
  `decode` — that is, on the whole execution path — to deprecate names that path
  never touches. `from alphalab.persistence.storage import MemoryStorage` stays
  silent.
- **Nothing is removed in v2.13.** These modules keep their behaviour, their
  signatures and their tests for the whole of v2.x. `RunStateStore` is not a
  renamed `PersistenceProtocol`: it has different addressing, a different unit
  of storage and a different identifier contract.

## Fixed

- Nothing. No defect in shipped behaviour was corrected by this release. The
  identifier consumption described above is a property of the deprecated store,
  which is characterized rather than repaired — see
  `tests/regression/test_persistence_draws_from_the_run_stream.py`.

## Compatibility

**No existing schema constant moves.** `PIPELINE_SNAPSHOT_SCHEMA` stays 2;
`SESSION_SNAPSHOT_SCHEMA`, `BACKTEST_SNAPSHOT_SCHEMA`,
`ALLOCATION_SNAPSHOT_SCHEMA`, `OMS_SNAPSHOT_SCHEMA` and
`LIFECYCLE_SNAPSHOT_SCHEMA` stay 1; `PORTFOLIO_SNAPSHOT_SCHEMA` stays 2;
`DEFAULT_SCHEMA_VERSION` stays 1. Only `RUN_STATE_ENVELOPE_SCHEMA = 1` is new,
and it is new, so it has nothing to be compatible with — no legacy shape, no
migration, no "missing means 1".

A v2.12 serialized payload is byte-for-byte what the store holds: the envelope
wraps, and never rewrites, re-encodes or reorders. **The run identity is not
persisted in any captured state** — it is supplied by the caller at `put`, which
is what keeps every snapshot schema still. `ArtifactRef` is unchanged and not
moved. `capture` / `restore` ownership is unchanged: the module that owns a state
still owns its projection, and no state class grew a method.

## Verified

- **Cross-process continuation.** A seeded run processes five of eleven records,
  captures, serializes and stores; a **separate interpreter** — a fresh
  `sys.executable`, not a fork, told everything in JSON and nothing by pickle —
  reads it back, restores against newly constructed runtime objects, resumes and
  processes the remaining six. The final serialized payload is **byte-identical**
  to an uninterrupted eleven-record run. ADR-0023's Class-1 comparison and the
  identifier list are asserted alongside it as failure localization, not as a
  replacement for the oracle.
- **The strategy's memory crosses too.** The workload's strategy trades on the
  parity of a counter it owns, so a child that restored the payload but not the
  strategy state would trade the wrong records and fail loudly rather than pass
  quietly.
- 3,190 tests, `mypy --strict` over 903 source files, `ruff` clean, wheel and
  sdist built and `twine check`ed.

## Explicitly not in this release

**No FX and no multi-currency valuation** — valuing across currencies still needs
a rate source that does not exist here, and v2.12's refusals stand.
**No `ArtifactStore` and no artifact-byte backend** — nothing in the tree
produces artifact bytes; `reporting.export_json`, `export_csv` and
`export_markdown` all return `str`. `ArtifactRef` continues to record where bytes
live without AlphaLab ever reading them.
**No cloud or vendor-specific storage.** **No streaming.** **No live venue
transport.** **No governance/RBAC implementation** — ADR-0018's actor record
stays deferred, because it moves a persisted lifecycle schema and is batched with
ADR-0017's evidence provenance. **No broad runtime rewrite** — the archaeology
established that the final persistence boundary does not require one, and
`ExecutionPipeline`, `TradingSession` and `BacktestEngine` are untouched.

Also deferred, deliberately: replay resumability (`ReplayState` has no snapshot
and the replay cursor drives a second identifier stream); recording live-object
*parameters* rather than class names, which would move the pipeline schema;
trimming the payload, of which 75.2% is engine event logs that no engine
*decision* reads but which ADR-0023's Class 1 includes; and incremental or
event-sourced checkpoints.

**Runtime unification remains the next architectural seam.** ADR-0023 decision 1
records that `SessionState` and `BacktestState` are the layer a future
integrated-runtime release is expected to reshape, and split the snapshot
envelopes so that reshape can move their two constants without versioning the
stable pipeline core. This store is built so that reshape cannot reach it: it
names neither state, holds only a `str`, and is addressed by an identity the
caller supplies.

## Performance

Persistence is an explicit caller action **between completed steps**, never
per event, and v2.13 adds no work to the execution path — no store symbol appears
anywhere in `alphalab.runtime`, `alphalab.backtesting`, `alphalab.strategy` or
`alphalab.replay`, and there is deliberately no append-per-event API. The reason
is measured: one capture plus serialize of a 1,600-event run costs 1.43s against
0.40s for the run itself and produces 13.4MB, so capturing per event would make a
run quadratic in its own length. A run that never persists is bit-for-bit the
v2.12 run.

Checkpoint cost is unchanged as a design position and is linear in state size —
2.9×–3.9× the run that produced it, across 100 to 6,400 events. v2.13 makes
persistence real without making it cheap; the `_convert` change reduces the
constant by 3.70× on every payload.

---

# [2.12.0] - 2026-09-12

**The Currency Authority.**

ADR-0016 made currency one of the four fields `asset_id` is derived from, so the
registry has held an authoritative, immutable answer for every registered
instrument since v2.7: changing a currency derives a different identifier, and
the classification write cannot reach it. The execution path never asked.
`_instruction` stamped `ExecutionPipelineConfig.currency` onto every
`OrderInstruction`, `ExecutionReport.currency` copied it, and
`_apply_report_to_portfolio` booked `Position.currency` from it. A
EUR-registered instrument traded on a USD pipeline produced:

```text
InstrumentRecord("SAP", EQUITY, "XETR", "EUR")   # the registry's answer
ExecutionReport.currency = "USD"                 # from the config
Position.currency        = "USD"                 # a position in no currency
```

No error, no warning, nothing downstream able to tell. ADR-0019 recorded that as
intended, and at the time it was — v2.7 had only just introduced the registry
and nothing on the execution path read it. v2.11 changed that: it threaded the
registry onto the pipeline and read it on the fill path for sector. The distance
between "this run does not know the instrument's currency" and "this run knows
it and ignores it" is the whole of this release.

Two further facts, each verified rather than inferred. `RoutingConfig.currency`
is a **fifth** currency site — ADR-0019 named three, `NormalizationPolicy` is a
fourth — defaulting to `"USD"` and compared to nothing, so a live sell against a
mismatched routing config booked a foreign position and foreign cash silently,
leaving a book whose next valuation raised mid-run. And a mixed book was already
fatal one event later: `_process_requests` snapshots the portfolio at the end of
every event, so funding a second currency onto a running pipeline raises
`MixedCurrencyValuationError` out of `process_quote` immediately.

## Added

- **`SettlementRefusal`**, reported on `ExecutionPipelineResult.settlement_refusals`
  — one per refused request, naming the instrument, its currency, this
  pipeline's settlement currency, and the fix. Derived and never persisted: no
  snapshot carries an `ExecutionPipelineResult`, and the field is appended after
  `valuation` so positional construction keeps working. An aggregated durable
  record in the manner of `UnpricedAsset` would move the pipeline schema, and is
  deferred to the release that moves it anyway.
- **`assert_single_currency_book(cash, positions, base_currency)`** — the one
  implementation of the mixed-book rule, written over the two components so that
  callers holding a ledger and a mapping reach the same rule and the same
  message as callers holding a `PortfolioState`. `assert_single_currency` keeps
  its signature and delegates.
- **ADR-0028**, *Currency Authority and the Settlement Boundary*.

## Changed

- **The instrument's currency decides what a run may trade.** Two seams, because
  there are two questions. **Seam 1**, in `_process_requests`, asks whether this
  run may *trade* an instrument, needs the registry to answer, and **drops** the
  request before the OMS — retiring both allocation ledgers through the existing
  `_retire_dropped_request`, so no reservation leaks and no contribution is
  orphaned. **Seam 2**, in `_apply_report_to_portfolio`, asks whether a report is
  denominated in what the pipeline *settles*, needs no registry, and **raises**
  `RuntimeValidationError`. Neither subsumes the other: with only Seam 2 a
  foreign instrument still slips through carrying the settlement currency, and
  with only Seam 1 a venue report never passes a check at all.
- **The dispositions differ because the vocabularies do.** The pipeline may
  decline to create an order; it may not decline a fill that already happened at
  a venue. This is the distinction `_close_unfilled_order` and `_terminate_order`
  already draw. Raising at Seam 1 would kill a live session over one instrument;
  dropping at Seam 2 would discard a real execution.
- **Seam 1 runs after the existing unpriced check**, so an instrument that is
  both foreign and unpriced is still reported as `REGISTERED_BUT_UNPRICED`.
- **`RoutingConfig.currency` is constrained** at Seam 2. The field and
  `execution_report_from_broker`'s signature are unchanged; the default `"USD"`
  is now a loud refusal on a non-USD pipeline rather than silent corruption.
- **`NAVCalculator.calculate`, `PortfolioValuation.portfolio_value` and
  `_risk_exposure` refuse a mixed book**, discharging ADR-0020 decision 5 —
  earlier than it expected, on measurement rather than on a rate source. That
  also closes `sector_exposure`, which v2.11 added and which bucketed signed
  market value with no regard for what each position traded in.
  `_risk_exposure`'s check folds into the pass it already makes.
- **`long_value` and `short_value` deliberately do not refuse.** They name no
  base currency, return an unlabelled sum, and cannot be told what to refuse
  against — a `Mapping[str, Position]` carries no account. They are components
  of a valuation, not valuations, and their only production caller is `snapshot`,
  which guards first and is the thing that attaches the label. The three-way rule
  — aggregates *and* names a currency, aggregates only, or looks up only — is the
  one the code already followed; v2.12 names it, documents it, and pins it
  against the signatures.
- **Corrected documentation.** "Holding and booking in a foreign currency is
  supported" described `PortfolioEngine` used standalone and was carried as
  though it described a pipeline run, which it never did. A stale ROADMAP bullet
  claiming strategies still do not see the marked portfolio — contradicted by
  v2.10 and by the entry above it — is marked done.

## Not changed

`STRICT_MATCH` is the only settlement rule and there is **no policy object**: a
permissive mode could only book honestly, making the book mixed so the next
snapshot raises, or convert, which is FX. `_instruction` still reads
`config.currency`, because under STRICT_MATCH that *is* the instrument's
currency for anything that trades — `Position.currency` follows
`InstrumentRecord.currency` by an equality the refusal enforces, not by a second
registry read. Nothing is added to `TradeRecord`, `OrderRequest` or `oms.Order`:
currency is an identity input and is already frozen by identity, unlike sector.
`PortfolioEngine` is not narrowed and still books any currency it is given.
`_currency_of` mirrors `_sector_of` exactly — one keyed `record_for`, no scan, no
identifier draw — and the authority is **opt-in**: a run with `instruments=None`
behaves exactly as v2.11.

**No FX rate source, no conversion, no triangulation, no multi-currency
aggregation.** A mixed book is still refused, not valued. `CURRENCY_QUANT` stays
`0.01`. No per-currency breakdown was added to `PortfolioValuationSnapshot`:
under STRICT_MATCH a pipeline book holds one currency and a mixed book is
refused before any figure is computed, so it could only ever restate `equity`.

## Compatibility

Two deliberate behavioural breaks, both correctness fixes: a run that silently
mis-booked a foreign instrument now drops the request, and a venue report
disagreeing with settlement is refused. Every position the first removes was
mislabelled; every book the second prevents was one whose next valuation would
have raised.

Measured against v2.11.0 in a separate checkout, with module provenance asserted
by path:

- all seven snapshot schema constants unchanged — `PIPELINE=2` `READABLE=(1,2)`,
  `SESSION=1`, `BACKTEST=1`, `PORTFOLIO=2`, `OMS=1`, `ALLOCATION=1`;
- a v2.11 payload restores and re-captures byte-identically;
- a single-currency run is byte-identical: same fills, same equity, same
  `sector_exposure`, same serialized snapshot SHA-256;
- identifier draws identical — 10,001 at 1,000 events and 40,001 at 4,000;
- `asset_id` derivation and `canonical_key` unchanged;
- no migration, and no migration framework.

Before implementation, instrumenting `_apply_report_to_portfolio` across the
whole v2.11 suite found **zero** fills where a configured registry's instrument
currency differed from the report currency: no existing test trades a foreign
instrument on a registry-configured pipeline.
`test_the_currency_blind_siblings_are_unchanged_in_this_release` is rewritten,
as its own docstring anticipated.

## Performance

Gate: ≤3% at 1,000 and 4,000 events against v2.11.0, back to back, identifier
draws identical, scaling no worse.

A first pass compared a fresh v2.12 run against a v2.11 number measured earlier
in the session and reported +0.39% at 1,000 events; repeating it minutes later
on identical code gave +3.18%. The swing is the machine, not the change — within
a single tree, run-to-run spread is 2.6% at 1,000 events and 5.1% at 4,000 —
so the figures below come from a properly interleaved A/B instead: one fresh
process per sample, trees alternating and reversing order each round, nine
rounds of five timed runs each, in a separate `v2.11.0` checkout whose module
provenance is asserted by path.

| | v2.11.0 | v2.12.0 | on medians | on minima |
| --- | --- | --- | --- | --- |
| 1,000 events | 321.8 ms | 324.1 ms | **+0.72%** | +1.01% |
| 4,000 events | 1369.3 ms | 1371.6 ms | **+0.17%** | +0.92% |

Both inside the gate, and both smaller than the noise floor of a single
measurement — which is the reason the gate says "back to back". At larger books,
where the guards are `O(positions)`: −0.24% at 200 positions and +0.46% at 1,000.

An optional single-pass `NAVCalculator` rewrite was measured and **deferred**:
the gate passes with margin, so it would be an optimisation outside the
release's theme carrying its own byte-identity risk.

An optional early settlement check inside `route_order` was also deferred, for a
reason found in the signature: it takes a `BrokerState`, a `BrokerProtocol`, an
`OMSOrder`, a timestamp, a mapping and a `RoutingConfig`, and none of them
carries the settlement currency. Giving it one means a new parameter on a public
broker-boundary function, for a check Seam 2 already makes and no caller can skip.

---

# [2.11.0] - 2026-09-07

**The Security Master.**

ADR-0016 N5 excluded `sector` from the canonical instrument key in v2.7, so that
classification could arrive later without re-identifying an instrument and
orphaning every fill recorded against it. Four releases later the field was
still populated by nothing — and, less obviously, still *writable* by nothing:
`register_instrument` refuses a record whose content differs from one it already
holds, and `InstrumentRecord.__eq__` does not ignore `sector`, so a field
documented as mutable raised on every attempt to change it.

Downstream of that, two consumers had been finished and left empty.
`AttributionMetrics.pnl_by_sector` has bucketed correctly since v2.6 — and
refused a `"UNCLASSIFIED"` placeholder — while receiving `sector_id=None` from
every pipeline fill ever produced, because `_trade_record` hardcoded it.
`ExposureStatus.sector_exposure` has been declared, typed, persisted and decoded
for longer than that and was never given a value at all. Meanwhile the registry
that could answer both was already threaded through the whole execution path on
`ExecutionPipelineConfig.instruments`, and was read from exactly one place:
`_classify_unpriced`, a route a healthy run never takes. The authority was
configured and consulted only when something had gone wrong.

## Added

- `alphalab.instrument.registry.classify_instrument(registry, asset_id, sector)`
  and `classify_instruments(registry, classifications)` — the write ADR-0016 N5
  kept the identity key clear for. Module-level functions rather than registry
  methods, because every write in that package is a function and the registry's
  own methods are pure reads. Keyed by `asset_id` rather than by an
  `InstrumentRecord`, which would admit one whose identity fields disagree with
  the registry's — a question with no good answer.
- `alphalab.instrument.record.normalize_sector_label(value, field_name="sector")`
  — strips surrounding whitespace and refuses an empty, whitespace-only,
  control-character or non-string label, while **permitting** internal
  whitespace and non-ASCII.
- **Sector reaches the run.** `ExecutionPipeline` resolves the classification
  once per fill in `_apply_report_to_portfolio` and freezes it onto that fill's
  `TradeRecord.sector_id`. `pnl_by_sector` produces a real breakdown for the
  first time.
- **Exposure by sector.** `ExposureStatus.sector_exposure` is filled from the
  same authority, on **signed** market value so the buckets sum to
  `net_exposure` over the classified positions, inside the pass that already
  walked them.

## Changed

- `_risk_exposure` is one pass rather than three. It previously built
  `asset_exposure` with a dict comprehension and then ran two `sum()` generators
  over the result; it now accumulates all four figures and the sector buckets in
  a single traversal. Every existing figure is unchanged, exactly — a
  no-registry run's serialized payload is byte-identical to v2.10.0's.
- `_sync_risk_from_portfolio` and `_risk_exposure` take the registry rather than
  defaulting it, so no call site can silently stop reporting. Both are private.
- `_trade_record` takes `sector` as an argument and stays a pure formatter with
  no access to pipeline state.
- `ExecutionPipelineConfig.instruments` is documented as read for two things
  rather than one. `record_for` remains the only method ever called on it: the
  pipeline still never resolves a provider symbol, derives an `asset_id`,
  registers anything, or classifies anything.

## Fixed

- **A field ADR-0016 called mutable could not be changed.** Reclassifying an
  instrument raised `InstrumentRegistrationError`. `classify_instrument` is a
  separate function rather than a relaxation of that refusal: relaxing it would
  make the rule depend on *which* field differs and leave accidental content
  drift indistinguishable from a deliberate reclassification. Re-registering a
  stale, unclassified record over a classified one is still refused.
- Three documentation defects found during v2.11 archaeology, all pre-existing:
  `ExecutionPipelineState.unpriced_assets` said "Not persisted; nothing captures
  this state" while `alphalab.runtime.snapshot` has captured and restored it
  since v2.9; the v2.9 changelog gave `apply_terminal_outcome` a signature it
  never had; and `test_no_session_or_run_snapshot_exists_yet` was written
  mid-v2.9 and had been vacuously true since the end of that same release. The
  test keeps its assertions, which are still worth pinning, and is renamed for
  what it actually checks.

## Unchanged, deliberately

`alphalab.analytics.attribution` — not opened. The consumer was already correct:
it buckets by `sector_id` when present, omits the trade when it is `None`, and
refuses a placeholder bucket. Touching a working consumer to make a supplier's
change look larger is the unnecessary refactor this release refuses.

Instrument identity derivation, `canonical_instrument_key`,
`ALPHALAB_INSTRUMENT_NAMESPACE`, `INSTRUMENT_KEY_SCHEME`, alias storage and
resolution, `register_instrument`'s refusal, `InstrumentRecord`'s constructor,
`RiskLimits` and every risk check — no check reads a sector, because
`sector_exposure` is visibility and not enforcement.

**No schema constant moves.** `PIPELINE_SNAPSHOT_SCHEMA` stays 2,
`SESSION_`, `BACKTEST_`, `ALLOCATION_`, `OMS_` and `LIFECYCLE_SNAPSHOT_SCHEMA`
stay 1, `PORTFOLIO_SNAPSHOT_SCHEMA` stays 2. `TradeRecord.sector_id` and
`ExposureStatus.sector_exposure` are existing persisted fields with existing
decoders; their values change and their shape does not.

**No exception class is added.** `InstrumentRegistrationError` means a
registration would replace one identity with another, and classification
provably cannot: the signature cannot express it, and `dataclasses.replace`
refuses `asset_id` outright because that field is `init=False`.

**No live trading is added.** No broker transport, no streaming source, no venue
connectivity.

## Deferred, unchanged

Any taxonomy or classification dataset — AlphaLab ships no reference data, so a
breakdown requires an operator who declares one; classification dimensions other
than sector; a canonical or case-folded sector vocabulary; distinguishing *why*
a sector is unknown, in the manner of `UnpricedReason`; sector-based risk limits;
persisting the `InstrumentRegistry`, or checking on `restore` that a supplied
registry classifies as the captured run did; `InstrumentRecord.currency` reaching
`Position.currency`, and the FX rate source and multi-currency valuation that
depend on it; `StrategyContext.history` and `.universe`; broker transport,
streaming market data and reconnect; artifact storage; the approval workflow over
`alphalab.enterprise`'s RBAC and audit log; and the removal of `integrations`,
`kernel`, `core.events` or `CommonEvent`.

## Verification

2926 tests pass, up from 2818. Strict mypy is clean over 896 source files, Ruff
lint and format are clean, and the wheel and sdist build and validate.

**Identity stability is pinned three ways**, because that is the guarantee
ADR-0016 N5 exists to protect: `sector` is outside the key, the classification
signature exposes no identity field, and `dataclasses.replace(record,
asset_id=...)` raises. ADR-0016's golden identifier
`2b670078-27a6-57c2-b359-4e64d8809ea2` is re-derived from a *classified* record.

**A run with `instruments=None` is byte-identical to v2.10.0** — measured, not
asserted. The v2.10.0 tree was extracted and run beside the candidate on one
machine over a seeded four-fill workload: the serialized pipeline payload matches
byte for byte, the identifier stream reaches the same 97 draws, and every
exposure figure is equal.

**The performance gate for `sector_exposure` passed on every measure.**
Interleaved against v2.10.0, 14 samples per cell: 1k best −0.47%, 1k median
−0.28%, 4k best −0.74%, 4k median −0.68%, scaling 4.124 → 4.113. All inside the
3% tolerance and all in the faster direction, because the single-pass rewrite
removed two traversals the old implementation made. The classified path itself
costs nothing measurable against a registry-configured-but-unclassified control:
+0.07% at 1k, −0.21% at 4k.

Simulated and venue fills agree on the sector **structurally**: both reach
`_apply_report_to_portfolio`, which is the only place the registry is read for a
fill, and a test drives `apply_execution_report` to prove it. Backtest, replay
and paper agree on every sector.

Reclassification is `O(1)` and shares structure: 200 successive classifications
of one instrument leave the `PersistentMap` store object identical and the
registry the same size.

## Architecture decisions

**ADR-0027** settles instrument classification and the sector provenance
boundary: the classification API and why it is keyed by `asset_id`, the sector
label rule and why it is not `normalize_key_field`, reclassification semantics,
the two-tenses provenance model, the single fill-path integration point, and the
compatibility position. Written before the implementation; its status line now
records what shipped. The one addition made during implementation is decision 3's
residual paragraph, which states that the label rule binds the classification
path and not `InstrumentRecord`'s constructor.

**ADR-0016** gains a status amendment naming exactly which two of its statements
this supersedes — testing invariant 9's second clause, conditionally, and the
non-goal on sector values, for the mechanism only — and which one it relies on:
N5's exclusion of `sector` from the identity key, unchanged.

---

# [2.10.0] - 2026-09-07

**The Strategy Boundary.**

v2.9 shipped a durable-continuation guarantee with four preconditions. Three
were the caller's and could be met. The fourth — "strategy-internal state
restored by the caller" — could be met by nobody, because `StrategyProtocol`
declared ten hooks and no way to express it: a strategy holding a rolling
window, a counter or a fitted model held state that was captured by nothing,
restored by nothing and, worst of all, **detected by nothing**. Restore
succeeded, every Class-1 value compared equal, and the run diverged on the next
event with nothing raising. The opposite direction was as empty:
`StrategyContext` had existed since v0.10.0 with nine fields, and every
construction site in the repository passed `object()` for six of them, so a
strategy could observe the event handed to its hook and nothing else — not its
position, not its cash, not its own orders, not the price it was about to be
marked at. This release closes both.

## Added

- `alphalab.strategy.protocol.StrategyStateProtocol` -- a **second, separate**
  protocol a strategy satisfies to declare durable internal state, with three
  members: `strategy_state_version`, `capture_state` and `restore_state`.
  Separate so that `StrategyProtocol` is unchanged and every existing strategy
  keeps compiling and keeps its current, conditional guarantee. Declaration is
  structural and opt-in; nothing introspects attributes to guess at state, and
  `BaseStrategy` deliberately provides no defaults, because inheriting a no-op
  `capture_state` would make every strategy claim state it does not have.
- **A required two-sided codec.** Both directions or neither: a strategy
  defining an encode and no decode is refused at capture rather than read as
  declaring nothing. The reason is measurable rather than stylistic -- the
  shared encoder writes `Decimal("1.25")` and `"1.25"` identically, and a
  `tuple` as a `list`, so no generic decoder can recover the type afterwards.
  "Restrict strategy state to values the encoder supports" specifies the write
  direction, which already worked, and leaves the read direction unspecified,
  which is the one that was broken.
- `StrategyStateRecord`, `NOT_ASKED` and `READABLE_PIPELINE_SCHEMAS` in
  `alphalab.runtime.snapshot`, and a **three-valued** `StrategyRecord.state`:
  the field absent means a version-1 payload whose writer never asked, `null`
  means the strategy declared none, and an object means it declared. `{}` and
  `null` never collapse.
- `alphalab.runtime.context_views` -- `PortfolioView`, `OrderView`,
  `OrderShare`, `RiskView`, `MarketView` and `order_shares_by_strategy`. Every
  view is a reference to state the pipeline already holds; nothing is copied and
  no view owns a fact.
- **A strategy sees the marked portfolio.** `ExecutionPipeline` assembles the
  context from the marked-portfolio and resynced-risk locals that already
  existed two lines above the dispatch that could not see them, never from the
  pre-mark `state.portfolio` -- reading those would show a strategy a book
  marked at the previous event's prices while risk evaluated its order against
  these. Risk headroom and a market view ship alongside, both being reference
  assembly over state already on the pipeline.
- **Strategy-scoped live order shares.** A strategy sees its *share* of an
  order, never sole ownership: two strategies whose intents net into one
  `BUY 100` see 60 and 40, and `OrderShare.is_sole_contributor` is `False` for
  both. The view covers live orders only, because ADR-0021 retires a
  contribution when its order reaches a terminal state.

## Changed

- `PIPELINE_SNAPSHOT_SCHEMA` moves **1 -> 2**, for one field per strategy
  record. `SESSION_SNAPSHOT_SCHEMA`, `BACKTEST_SNAPSHOT_SCHEMA`,
  `ALLOCATION_SNAPSHOT_SCHEMA`, `OMS_SNAPSHOT_SCHEMA`,
  `PORTFOLIO_SNAPSHOT_SCHEMA` and `LIFECYCLE_SNAPSHOT_SCHEMA` do **not** move.
  That is ADR-0023's envelope split working as designed, exercised for the first
  time: the run envelopes nest the pipeline payload and its decoder validates its
  own version.
- **Version-1 pipeline payloads stay readable**, and restore every strategy as
  "not asked". That is the OMS precedent rather than the portfolio's: a v1
  payload is missing nothing, and "no strategy state was captured" is an
  accurate reading of it rather than an invented value. One bounded exception --
  a *declaring* instance against a v1 payload is refused, because starting it
  empty would invent the one fact that decides whether the continuation is
  correct.
- **Capture validates and normalizes strategy state at capture time.** The value
  goes through the existing `DeterministicEncoder` immediately, so an
  unencodable state can never reach a `PipelineSnapshot` that looks valid in
  memory and fails at an unrelated `serialize` later. The same step leaves the
  record carrying JSON-decoded primitives, so `restore_state` receives one shape
  whether the snapshot travelled through JSON or not -- without it the in-memory
  path handed back `Decimal` and `tuple` while the JSON path handed back `str`
  and `list`, and a codec written against one would break on the other.
- `StrategyEngine.process_event` builds a context **only for a running
  strategy**. It previously built one for every registered strategy and
  `Dispatcher` discarded it a moment later, which was free while a context held
  placeholders. Dispatch semantics are unchanged and `Dispatcher` keeps its own
  guard.
- `ExecutionPipeline.process_market_event` overlays the pipeline-owned context
  fields onto the caller's factory result. `ContextFactory` keeps its signature,
  every existing construction site keeps working, and `clock`, `logger` and
  `config` pass through as the caller's own objects -- which is what keeps
  `alphalab.reinforcement_learning`'s `_PendingDecision` channel working
  untouched. A pipeline-owned field always wins, so no caller can install a
  second source of truth.

## Fixed

- Four reconciliation mismatches now refuse the **whole** restore, naming the
  strategy, with the original exception chained: a declaring instance against a
  version-1 payload, a declaring instance against a recorded `null`, a
  non-declaring instance against a payload carrying state, and a strategy's own
  decode raising. Nothing partial is returned; restoring the other strategies and
  skipping one would produce a state that is internally consistent, compares
  equal on every Class-1 value, and is wrong.

## Unchanged, deliberately

`StrategyProtocol` (ten hooks, none added, none revived), `StrategyState`,
`StrategyContext`'s field names, arity and types, `ContextFactory`'s signature,
`DeterministicEncoder` (no branch was added for strategy state; a strategy type
with no JSON form uses `__serializable__`, which already existed),
`PersistenceProtocol`, `SessionState`, `BacktestState`, `PersistentMap`, and
`alphalab.strategy` as a strict leaf importing only `alphalab.common` and
itself.

`StrategyRecord.config` keeps its v2.9 semantics exactly -- still `Any`, still
`config=require(payload, "config")`. Its JSON round-trip lossiness is
pre-existing, is a property of the shared encoder and of JSON rather than of
anything decided here, and ADR-0025 decision 4 records that a separate decision
is required before it changes.

**No live trading is added.** No broker transport, no streaming source, no venue
connectivity. Nothing in this release reaches a market.

## Deferred, unchanged

`StrategyContext.history` and `.universe`; allocation visibility through the
context; mutable runtime services in any context field; reviving `on_fill`,
`on_order` or `on_timer`, which would require a second strategy dispatch per
event and change intent ordering and every parity baseline; unifying
`SessionState` and `BacktestState`; promoting the four cross-package private
decoders; broker transport, streaming market data and reconnect; artifact
storage; a security master and sector attribution; an FX rate source and true
multi-currency valuation; the approval workflow over `alphalab.enterprise`'s
RBAC and audit log; and the removal of `integrations`, `kernel`, `core.events`
or `CommonEvent`.

## Verification

2818 tests pass. Independent certification -- probes written outside the
repository rather than reruns of the shipped suite -- exercised a
counter/deque/`Decimal`/nested-mapping/`__serializable__` strategy through
capture, JSON, restore into a **fresh** instance and continuation at every
record boundary of single- and multi-strategy datasets, and found Class-1 state,
declared strategy state, identifier sequences and behaviour identical to the
uninterrupted control in every case. Capture, restore and context assembly draw
**zero** identifiers, dispatch no strategy and mutate no state. Cross-engine
parity was measured rather than inferred: `BacktestEngine.run` and
`TradingSession(mode=BACKTEST)` agree on Class-1 state, strategy state,
processed count and identifier position, backtest equals replay equals paper,
and live differs only in routing.

The negative case is retained rather than removed: a stateful strategy that
declines to declare state **still diverges** across a fresh restore, and a test
names that expectation. That is the documented behaviour of a non-declaring
strategy, not a defect.

Attribution is `O(1)` when the contribution ledger is empty -- flat across 100,
500 and 2,000 historical orders -- and linear in live contributions at roughly
2.3 microseconds each. Context assembly is `O(1)` with respect to portfolio and
order-book size, and strategy-state capture scales with the size of the declared
state rather than with run length.

Pipeline throughput is materially equivalent to v2.9.0. Measured back to back on
one machine, v2.9.0 itself runs at roughly 3,466-3,479 events/sec with
1k -> 4k scaling of about 4.58-4.64x under current conditions, and this release
measures within run-to-run noise of that. The `<= 4.5x` scaling figure quoted
during v2.10 planning was taken when the machine was in a faster state and is
**not** met by the v2.9.0 release either; it is recorded here as a threshold that
needs recalibrating rather than as a target this release achieved.

## Architecture decisions

Two ADRs are written to disk, both drafted before their implementation and both
now recording what shipped. **ADR-0025** settles strategy-state ownership and
the capture contract -- the two-sided codec, the per-strategy version
independent of `PIPELINE_SNAPSHOT_SCHEMA`, the version-1 compatibility rule, the
failure taxonomy, and the explicit exclusion of `StrategyRecord.config`.
**ADR-0026** settles `StrategyContext` population and the visibility boundary --
what is populated and what stays empty, contribution-based order attribution,
the read-only boundary, and the factory overlay. ADR-0026's *Data model changes*
records the one place the implementation departed from its first draft: the
supporting marker protocols stay intentionally minimal rather than gaining the
views' methods, because typed members would make `alphalab.strategy` depend on
four domain packages, and the concrete views live outside that package instead.

---

# [2.9.0] - 2026-09-07

**Durable Run State.**

A run could not stop and continue. Every *quantity* already survived a round
trip -- cash, realized P&L, commission, positions, reservations, contributions,
`notional_allocated`, risk NAV, open orders -- but nothing recorded where the
identifier stream had reached, so a run that stopped and resumed re-entered
`id_scope`, built a fresh source positioned at zero, and drew identifiers it had
already used. Nothing raised at any layer. Around that defect sat four more:
nothing captured the composite state the execution path threads, the OMS payload
declared no schema version, a venue fill delivered twice was applied twice, an
externally routed order a venue had already ended could not be ended here, and
appending to `alphalab.persistence` was quadratic. This release closes all of
them.

## Added

- `alphalab.runtime.snapshot` -- `capture` / `restore` / `from_primitives` for
  `ExecutionPipelineState` under `PIPELINE_SNAPSHOT_SCHEMA = 1`. This is the
  state every environment threads: a backtest, a replay, a paper run and a live
  session all advance the same value through the same step, and until now
  nothing captured it. Eleven of its fifteen fields already serialized as they
  stood; the obstacle was never the state model but that four values are not
  data and no contract said what to do about them. The envelope nests the
  portfolio, OMS and allocation snapshots rather than decoding their contents a
  second time, and carries market, risk, execution, analytics and the strategy
  runtime inline under its own version.
- `alphalab.runtime.session_snapshot` (`SESSION_SNAPSHOT_SCHEMA = 1`) and
  `alphalab.backtesting.snapshot` (`BACKTEST_SNAPSHOT_SCHEMA = 1`) -- the run
  bookkeeping around that core, one envelope per owning package. Two rather than
  one because the dependency runs one way: `alphalab.backtesting` imports
  `alphalab.runtime` and never the reverse, so a single shared module would close
  an import cycle. Each nests the pipeline snapshot, and each carries the
  pipeline configuration exactly once, because `state.config.pipeline` and
  `state.pipeline.config` are the same object and two copies could disagree.
- `alphalab.allocation.snapshot` -- `ALLOCATION_SNAPSHOT_SCHEMA = 1` for the two
  ledgers that decide whether a restored run's committed capital and its
  attribution are correct. First-class rather than inline because ADR-0021 made
  their lifetime exact and ADR-0024 gave a restored working order a way to end,
  and neither guarantee survives a round trip the ledgers do not.
- `TradingSession.resume(state)` and `BacktestEngine.resume(state)` -- context
  managers that open the identifier scope a restored stream position implies.
  `restore` reconstructs state and does nothing else; `resume` is where
  continuation begins. The boundary is *between* `advance` calls: a run that
  processed N records resumes at record N+1 and replays nothing.
- `alphalab.common.ids.IdStreamPosition` -- `(seed, draws)`, the fact the repository
  never held. `DeterministicIdSource` counts what it mints, `current_id_position`
  reads the ambient cursor, `ExecutionPipelineState.id_position` stores it at each
  step boundary, and `id_source_for` rebuilds a source that has reached it. The
  position is two integers rather than a serialized generator state: it is
  readable, cross-checkable against the state it accompanies, and pins no
  generator implementation into the persisted format. Restore is therefore
  O(draws) -- roughly a microsecond per replayed draw, so a run that minted a
  million identifiers resumes in about a second, paid once.
- `ExecutionPipeline.apply_terminal_outcome(state, order, outcome, timestamp, reason="")`
  -- the route home for an externally routed working order the venue has ended
  as `CANCELLED`, `REJECTED` or `EXPIRED`. The caller supplies the outcome
  because the venue is the authority for what happened and the pipeline never
  infers it. `OMSEngine` moves the order and emits its event and
  `_release_if_terminal` retires both ledgers, exactly as they do for every other
  terminal transition. **No venue is contacted, no `BrokerState` is built, and
  `broker.reconciliation` is not consulted.**
- `OMS_SNAPSHOT_SCHEMA = 1` and `LEGACY_UNVERSIONED_V0_KEYS`
  (`alphalab.oms.snapshot`). `OMSSnapshot` was the last round-trip snapshot
  without a version field.
- `RuntimeObjects`, `SessionObjects` and `BacktestObjects` -- the live objects a
  snapshot records by type and requires the caller to supply back: the sizing
  model, the execution simulator, the optional instrument registry, each strategy
  instance, and the fill policy.

## Fixed

- **A continued run re-minted identifiers it had already used.** A seed says
  where a stream starts; nothing said where it had reached. Measured on v2.8.0,
  sweeping every restore point across a workload producing 41 identifiers found
  up to **4 duplicates** -- a later `fill_id` landing on a UUID an earlier
  `execution_id` already held -- against **zero** for the uninterrupted control
  over the same workload, so the restart caused them and not the workload.
  Nothing raised: two distinct facts in one run came to share an identifier and
  every layer accepted it. The same sweep on v2.9 over a 16-record seeded
  workload split at all 15 boundaries produces 257 identifiers and no duplicate,
  identical position for position to a run that never stopped.
- **A venue fill delivered twice was applied twice.**
  `ExecutionPipeline.apply_execution_report` is the seam a real venue arrives
  through, and `_apply_reports` never wrote to `ExecutionState`. The simulated
  path recorded a report because `ExecutionEngine.simulate` runs first; the venue
  path recorded nothing, so the `reports` map -- keyed by execution id, which is
  exactly the ledger a duplicate check reads -- stayed empty on the one path
  where redelivery happens. Measured on v2.8.0 for a partial fill: cash
  999,600 -> 999,200, position 4 -> 8, `filled_quantity` 4 -> 8, two pipeline
  fills for one venue execution. A *full* fill was caught only incidentally, by
  the OMS refusing to fill an order already `FILLED`. A repeated `execution_id`
  is now a no-op returning the state unchanged -- the rule
  `alphalab.broker.reconciliation` already stated for `DUPLICATE`, "a no-op
  rather than an error because a reconnect makes it routine", enforced over the
  pipeline's own ledger without importing the broker.
- **A working external order could not be ended.** Under `EXTERNAL` routing an
  accepted order is left working for a broker adapter and its reservation and
  contribution stay held, correctly. A venue fill had a route home through
  `apply_execution_report`; a rejection, cancellation or expiry had none, so the
  pipeline's whole public surface was seven methods and not one of them
  terminated an order. Measured on v2.8.0, six externally routed events left six
  open orders holding six reservations, six contributions and 3,000 of committed
  notional with no way to retire any of it. ADR-0021 recorded this as a known
  boundary; it is now closed.
- **Appending to `alphalab.persistence` was quadratic.**
  `MemoryStorage.append_event` rebuilt three containers per call -- the stored-event
  tuple, the `frozenset` of event ids and the system-event tuple -- and
  `save_snapshot` rebuilt the snapshot dict per save. Measured on v2.8.0, 32,000
  appends took **14.0 s** and each doubling cost ~4.5x the previous, so
  `benchmarks/benchmark_persistence.py`'s 100,000-event workload did not finish.
  The four fields now use `AppendOnlyLog`, `PersistentMap` and `PersistentSet` --
  the same containers v2.1 gave the engine histories and v2.2 gave the OMS order
  book, applied to the one package that missed them. The same 32,000 appends take
  **0.24 s**, the worst doubling is **2.02x**, and the 100,000-event benchmark
  completes in 1.97 s. `PersistenceProtocol` and every method signature are
  unchanged.
- **A restored state could hold a configuration `initialize` would have
  refused.** `_require_one_account_currency` -- v2.8's guarantee that
  `ExecutionPipelineConfig.currency` and `Account.base_currency` agree -- is
  called at exactly one site, inside `ExecutionPipeline.initialize`, and restore
  does not go through `initialize`. `restore` now re-runs every construction-time
  validation `initialize` enforces before returning a state, raising the same
  error with the same message. The rule is general, so a validation added to
  `initialize` later is covered.

## Changed

- **`OMSState` payloads now carry `schema_version`.** A stored payload of any
  vintage previously decoded as current, so the first schema change would have
  been a silent misread rather than a decision. `capture` never emits an
  unversioned payload. An unversioned payload is read **only** when its top-level
  key set is exactly `{orders, active_orders, completed_orders, history,
  events}`: the legacy shape with a key missing is refused, with an extra key is
  refused, any other unversioned shape is refused, and `schema_version >= 2` is
  refused. **A missing `schema_version` is never read as version 1.** It is sent
  to a total structural match a payload either passes whole or fails.
  Compatibility rather than a break because, unlike the portfolio's refused
  version 1, a pre-v2.9 OMS payload is missing no data at all -- every field the
  decoder reads is present -- and `alphalab.oms`'s module docstring teaches the
  JSON round trip as a public recipe, so those payloads exist by invitation.
- The regression guard on whole-state OMS serialization asserts a six-key
  payload where it asserted five. It is the same exact-set equality, not a
  loosened assertion.
- Execution-path throughput is unchanged within measurement noise: -0.38% at
  1,000 events and -1.15% at 4,000, against a 3% release tolerance. The OMS,
  replay and portfolio benchmarks are flat.

## Unchanged, deliberately

No breaking changes. `PersistenceProtocol`, `PORTFOLIO_SNAPSHOT_SCHEMA` (2) and
`LIFECYCLE_SNAPSHOT_SCHEMA` (1) do not move, and there is no migration
framework. `new_id`, `use_id_source`, `id_scope`, `derive_asset_id`, the frozen
instrument namespace and **every `new_id()` call site** are untouched: the
`ContextVar` was always a delivery mechanism and the defect was a missing state
field. `BrokerState` and `ExternalOrderMap` are not persisted -- a belief about a
venue is not durable state, and reconstructing one from a snapshot would assert
something AlphaLab cannot verify.

**This release does not add live trading.** No broker transport, credential or
venue call is introduced; `apply_terminal_outcome` is told what happened and
never asks.

**The equivalence contract is conditional and says so.** For a *seeded* run,
given the same records in the same order, the same supplied runtime objects, and
strategy-internal state restored by the caller, capture -> serialize ->
deserialize -> restore -> continue equals uninterrupted execution across
ADR-0023's Class-1 state and every deterministic identifier. `StrategyProtocol`
declares ten hooks and **no state-serialization hook**, so a strategy holding a
rolling window in Python attributes holds state AlphaLab cannot capture; the
fourth precondition is the caller's and a test names that expectation rather
than leaving it implicit. An **unseeded** run restores and continues with
quantities guaranteed and identifiers regenerated: `uuid4` cannot match a prior
run and cannot collide, and this carve-out is explicit rather than implied.

## Deferred, unchanged

`StrategyStateProtocol` and `StrategyContext` completion; unifying `SessionState`
and `BacktestState` or removing the parallel runtime mechanism; promoting the
four cross-package private decoders (`_order`, `_report`, `_fill`,
`_require_object`) to a public or shared surface; schema constants for market,
risk, execution, analytics or strategy state; a migration framework or
version-translation layer; broker transport, streaming market data and reconnect;
artifact storage; a security master and sector attribution; an FX rate source and
true multi-currency valuation; the approval workflow over `alphalab.enterprise`'s
RBAC and audit log; unifying `OMSState` and `BrokerState` authority; and the
removal of `integrations`, `kernel`, `core.events` or `CommonEvent`.

## Architecture decisions

Six ADRs are written to disk. **ADR-0019**, **ADR-0020** and **ADR-0021** record
decisions taken and shipped during v2.8 that were never written down; their
substance is not reopened. **ADR-0022** (deterministic identifier continuation),
**ADR-0023** (the run-state snapshot envelope) and **ADR-0024** (external order
recovery without a venue) are this release's decisions, and their status lines
now record the shipped implementation. ADR-0023's decision 1 records that the
run layer shipped as two envelopes rather than the single `RunSnapshot` it first
sketched, and why.

---

# [2.8.0] - 2026-09-06

**Currency Roles and Run Outcomes.**

Three fields stood for several things at once, and nothing noticed when they
disagreed. One configuration named two account currencies and silently switched
off two risk limits. One valuation added two currencies together and labelled
the result with one of them. One request could end without a fill and leave no
reason behind, and its allocation ledger entry behind forever.

## Added

- `ExecutionPipelineState.unpriced_assets` — the assets a run declined to trade
  for want of a price, keyed by `asset_id` so the size follows the distinct
  instruments a run's strategies named rather than the event count. Surfaced as
  read-only `unpriced_assets` properties on `BacktestResult`, `ReplayResult` and
  `SessionState`, which read through to the pipeline state so none can disagree
  with the run it describes. Not persisted.
- `UnpricedAsset` and `UnpricedReason` (`alphalab.runtime`, re-exported from
  `alphalab.backtesting`). `UnpricedAsset` keeps the reason, a sentence of
  detail, the first and last market timestamp and an occurrence count.
  `UnpricedReason` has exactly three members and no fourth for "unknown".
- `ExecutionPipelineConfig.instruments: InstrumentRegistry | None` — optional,
  read-only, and used for one thing: deciding whether a dropped request's
  `asset_id` names a registered instrument. Only `record_for` is ever called.
  The pipeline never resolves a provider symbol, never derives an `asset_id`
  and never registers anything; ADR-0016 leaves resolution at the wire boundary
  and this takes none of it back. `None` remains the default.
- `MixedCurrencyValuationError` (`alphalab.portfolio`), and
  `PortfolioValuation.assert_single_currency`.

## Fixed

- **A configuration could name two account currencies and say nothing.**
  `ExecutionPipelineConfig.currency` funds the cash ledger and denominates every
  `OrderInstruction`, `ExecutionReport` and `Position`; `Account.base_currency`
  is what the risk resync and `NAVCalculator` read. Nothing checked that they
  agreed. When they did not, cash landed under one and risk read the other, so
  `risk.cash`, `buying_power`, `current_nav` and `peak_nav` were all zero:
  `check_buying_power` refused every order, `check_leverage` returned early on a
  non-positive NAV, and `check_margin` passed vacuously. Measured with
  `currency="EUR"` against `base_currency="USD"` over six quotes — zero fills,
  six risk rejections, full starting equity reported, and two risk limits
  quietly not checking. Refused at the first statement of
  `ExecutionPipeline.initialize`, before the portfolio exists, so nothing is
  funded against a configuration that is about to be refused.
- **A valuation could span two currencies and report one number.**
  `PortfolioValuation.snapshot` read cash for the base currency alone, dropping
  every other balance, while `long_value` and `short_value` summed every
  position regardless of what it traded in. A book of 1000 USD and 500 EUR cash
  against 1100 USD and 1100 EUR of positions returned `equity=3200.00` labelled
  `"USD"` — a figure in no currency at all. Refused instead, on two conditions
  because there were two independent errors: every position must declare the
  base currency, and no other currency may hold a non-zero balance.
- **An allocation contribution could outlive its request.**
  `AllocationState.contributions` is retired by `_release_if_terminal`, which
  was reached only from inside the per-report loop — so any request or order
  ending without a report kept its entry forever. Four paths did: a request
  dropped for want of a price and one refused by risk never reach the OMS at
  all, while `NO_FILL` / `REJECTED` / `EXPIRED` and a withdrawn partial-fill
  remainder reach a terminal OMS state without producing a report. Twenty events
  on each path left twenty entries apiece, with no bound and no reader.
  Contributions are now retired wherever a request's lifecycle ends, exactly
  once, using the mechanism that already existed. Reservation release is
  unchanged on every path, and post-trade attribution still reads contributions
  at fill time.
- **A run could produce no fills and not say why.** Of the ways a request can
  end without a fill, every one but a dropped request left a reason: allocation
  and risk record their rejections, an externally routed order stays open in the
  OMS, and a non-trading execution closes its order with the status that ended
  it. A dropped request emitted only an `AllocationReservationReleased`, which
  is the identical event three other outcomes emit, and the reason lived on the
  per-event result and was gone when the run finished. This is the ADR-0016
  section 3 failure mode — a strategy naming an instrument the run never priced
  — which ADR-0016 documented and deferred.

## Changed

- `LIFECYCLE_SNAPSHOT_SCHEMA` is the literal `1` rather than an alias of
  `DEFAULT_SCHEMA_VERSION`, which is also the version of `CommonEvent` and
  `BaseEvent`. **The value does not move**, so no payload reads or writes
  differently; the lifecycle version is simply now independently settable. This
  is the trap v2.6 removed from `PortfolioSnapshot` and left standing here, and
  the prerequisite ADR-0018 names for the bump the governance release needs.

## Unchanged, deliberately

No breaking changes. No persisted type gains or loses a field, no schema version
moves, and there is no migration. `evidence_id_for` is byte-identical, so
evidence recorded under v2.6 and v2.7 still verifies and still passes its
policy. `canonical_instrument_key`, the frozen instrument namespace and
`asset_id` derivation are untouched, as are `Fill` / `Trade` validation,
`ExecutionPipelineResult.unpriced_requests`, `BacktestStep`, the OMS snapshot
format and every canonical market and execution model. No new dependency.

`PortfolioValuation.portfolio_value`, `long_value`, `short_value` and
`NAVCalculator.calculate` share the currency-blindness and are left exactly as
they were, with their present behaviour pinned by a test. `NAVCalculator` runs
on every market event through the risk resync, so guarding it is a hot-path
decision that belongs with the release supplying an FX rate source.

**This release does not add FX.** Refusing to aggregate two currencies is the
absence of a rate, not a rule that foreign-currency instruments are invalid: the
cash ledger is already keyed by currency and every position already declares its
own, so a wholly-EUR book values in EUR exactly as it did.

## Deferred, unchanged

FX and true multi-currency valuation; instrument currency reaching `Position` /
`CashLedger`; `Bar.currency`; `OMSSnapshot.schema_version` and the OMS
history/events envelope; `AllocationState` persistence and session round-trip;
governance actors and enterprise RBAC; richer persisted evidence provenance;
`ResearchState` dataset identity; `StrategyContext` population; live transport,
streaming and reconnect; sector classification; a dataset registry; an artifact
store; and the removal of `integrations`, `kernel`, `core.events` or
`CommonEvent`.

The design decisions behind this release -- that listing exchange, market-data
attribution and execution venue are three concepts and not one; that
`ExecutionPipelineConfig.currency` was standing for account, trade and
settlement currency at once; and that an unpriced request is a recorded outcome
rather than an error -- are not yet written up as ADRs.

---

# [2.7.0] - 2026-09-06

**Instrument Identity and Dataset Provenance.**

Two things that were asserted are now derived. A provider symbol becomes a
canonical instrument identity through an authority instead of being passed
through verbatim, and a run's evidence names the data the run actually consumed
instead of the data a caller claimed. Both were defects the repository
documented about itself.

## Added

- `alphalab.instrument` — the authority for what a provider symbol means.
  `InstrumentRegistry` owns `(provider, symbol) -> asset_id` and
  `asset_id -> InstrumentRecord`. A canonical `asset_id` is *derived*, not
  minted: `uuid5` over a fixed canonical key, under the frozen namespace
  `1935bdfa-e8c0-5611-ae10-607c3a67c19b`. Two independently configured
  environments therefore agree on the identity of one instrument with no shared
  database. Registration is still required — derivation alone would turn every
  typo into a new instrument. Registering the same record twice is a no-op;
  registering different content under an identifier the registry already holds,
  or pointing one provider symbol at a second instrument, is refused.
- `NormalizationPolicy.identity` — an explicit two-mode identity resolution,
  either an `InstrumentRegistry` or a named `UnresolvedIdentity`. It is never
  `None`: an absent value silently selecting the unsafe behaviour is the shape
  of the defect this release removes.
- `InstrumentResolutionError` (`alphalab.market.exceptions`) — raised at the
  wire boundary, naming the provider and the symbol.
- `BacktestResult.dataset_id` and `SessionState.source_id` — a finished run
  names the data it consumed. Both default to `None`, which is an honest
  absence rather than an invented identity.
- `ReplayResult.dataset_id` — reads through to the run it wraps, so a replay
  cannot disagree with its own backtest.

## Fixed

- **The documented provider path could not reach a fill (F-1).**
  `market.normalization` turned a provider symbol into an `asset_id` verbatim;
  every stage from `Quote` to `ExecutionReport` carried `asset_id` as an
  unconstrained `str`; and `core.Fill` refused anything that was not a UUID. The
  identity was wrong from the first record and nothing objected until the last,
  so market data, the strategy, allocation and risk all succeeded and the run
  died at the execution -> core adapter naming neither the provider nor the
  symbol. The only configuration that reached a fill was one where an operator
  hand-authored a UUID per instrument. Refusal now happens where the identity is
  created, and a registered instrument reaches a fill through the real path.
- **Evidence claimed a dataset instead of recording one.**
  `evidence_from_backtest` took a `dataset_id` argument, and `evidence_id_for`
  hashes that value — so the digest was only as trustworthy as a string somebody
  typed, and two runs over genuinely different data could be handed one identity,
  verify cleanly and pass the gate. `BACKTEST` evidence now derives the dataset
  from the run, and a run that names none is refused rather than recorded with a
  fabricated `""`.

## Changed — breaking

- **B1.** `NormalizationPolicy.symbols` is removed. A `SymbolMap` now lives on
  the identity mode: `NormalizationPolicy(symbols=SymbolMap({...}))` becomes
  `NormalizationPolicy(identity=UnresolvedIdentity(SymbolMap({...})))`. Two
  fields answering "what instrument is this symbol?" would be two sources of
  truth for one question.
- **B2.** `ProviderHistorySource.of` no longer defaults its `policy` argument.
  A defaulted parameter whose default value is always refused is a trap.
- **B3.** `evidence_from_backtest(result, subject, produced_at)` — the
  `dataset_id` parameter is removed, not accepted and ignored. An argument that
  is silently discarded leaves a caller believing they set something.
- **B4.** `DEFAULT_POLICY` is not a production execution configuration. Its
  identity mode is `UnresolvedIdentity`, which yields provider symbols, and
  `ProviderHistorySource.of` refuses it before calling the provider.

## Unchanged, deliberately

- `core.Fill` and `core.Trade` UUID validation. This release supplies a producer
  that can satisfy the existing invariant; it does not relax it.
- `evidence_id_for`, `ValidationEvidence`, `build_evidence`,
  `verify_evidence_id` and `evidence_from_research` are byte-identical to
  v2.6.0. Because the digest did not move, evidence recorded under v2.6 still
  verifies and still passes the policy it was promoted under — so this release
  needs no schema bump, no migration and no dual verification.
- `LIFECYCLE_SNAPSHOT_SCHEMA` remains 1 and `PORTFOLIO_SNAPSHOT_SCHEMA` remains
  2. No persisted type gained a field.
- `Intent` is unchanged and unvalidated, and `alphalab.strategy` acquires no
  dependency on `alphalab.instrument` or `alphalab.market`. The consistency
  guarantee is conditional on a strategy resolving through the canonical API;
  nothing intercepts an `Intent` that does not.

## Not in this release

Carried forward and explicitly **not** delivered: sector classification and a
security-master classification source (`InstrumentRecord.sector` is declared and
left `None`, and `pnl_by_sector` is still empty on the execution path);
governance actors and enterprise RBAC enforcement (ADR-0018 is written and
deferred); richer persisted provenance on evidence — source, time coverage,
normalization policy, provider identity; a dataset registry or uniqueness
guarantee; an artifact or object store; per-environment promotion policy;
code/version identity on runs; multi-currency valuation; live venue transport;
and the removal of `alphalab.integrations`, `alphalab.kernel` or
`alphalab.core.events`.

## Architecture decisions

- **ADR-0016** — Instrument Identity and Resolution Authority (Accepted).
- **ADR-0017** — Dataset Identity and Evidence Derivation (Accepted).
- **ADR-0018** — Governance Actors Across the Lifecycle / Enterprise Boundary
  (Proposed, deferred from v2.7).

---

# [2.6.0] - 2026-09-06

## Overview

AlphaLab 2.6.0 is "Allocation Authority and Attribution Truth". It is a
correctness release: no new engine packages, one new module
(`alphalab.core.contribution`), and two production-path numbers that were
plausible and wrong are now true.

Capital committed to orders that have not settled did not count against the
budget. Under `SIMULATED` routing that was invisible, because a reservation is
consumed or released inside the event that created it. Under `EXTERNAL` routing
— the routing ADR-0012 introduced for live — an accepted order stays working
and keeps its reservation by design, and six market events committed **5,400,000
against a 1,000,000 budget** with no position held and not one rejection
recorded.

Strategy identity was destroyed one statement before netting, and every emitted
order was stamped with the constant `"ALLOC-NETTED"` — including an order from a
single intent with no netting at all. Every strategy-level number the repository
could produce was a statement about a strategy that does not exist.

A third defect was found while verifying the first and is fixed with it: a
reservation is denominated at the reference price while consumption is
denominated at the execution price, so any fill priced away from the reference
stranded a residual on a terminal order, without bound.

See `docs/ADR/0015-allocation-authority-and-attribution-truth.md`.

## Added

- **`alphalab.core.contribution`** — `StrategyContribution(strategy_id,
  quantity)`, carrying a strategy's signed pre-netting share of a netted order,
  plus `contributions_from` for canonical aggregation. In `core` rather than
  `allocation` because it is a field of `OrderRequest` (ADR-0008); re-exported
  from `alphalab.allocation`.
- **`OrderRequest.contributions`** and **`TradeRecord.contributions`**, ordered
  by `strategy_id` so intent arrival order cannot change a request's value.
- **`AllocationState.contributions`** — a per-order ledger parallel to
  `reservations`, retired at the terminal OMS transition.
- **`AllocationEngine.contributions_for` / `retire_contributions`**.
- **`analytics.split_realized_pnl`** — signed weight `q_i / net_q`, with the
  last share obtained by subtraction so the parts sum exactly.
- **`Position.opened_at`** — when the current exposure began.
- Deprecation notices for `alphalab.integrations`, `alphalab.kernel` and
  `alphalab.common.CommonEvent`, all removed in v3.0.

## Fixed

- **Outstanding capital is enforced.** `AllocationEngine.allocate` compares
  `notional_allocated + total_notional` against both `available_global_capital`
  and `maximum_exposure`. Rejection stays whole-batch and atomic: `history`,
  `reservations` and `notional_allocated` are byte-identical after a refusal.
- **A terminal order releases whatever it still holds.** Released at the
  terminal OMS transition through the existing membership-guarded helper, so it
  is idempotent against every release point that already existed and covers both
  routings — including a venue fill arriving through `apply_execution_report`
  with no slippage model configured. Thirty round trips at a 1% adverse price
  previously stranded 3,000 against a 1,000,000 budget in a run ending flat.
- **`avg_holding_period` was a mean of zeros.** Holding periods are now measured
  from `Position.opened_at` for fills that reduced or closed a position.

## Changed — breaking

- **`TradeRecord` shape.** `strategy_id: str` is replaced by `contributions`;
  `sector_id` becomes `str | None`; `holding_period_seconds` becomes
  `float | None`. Positional construction breaks. No alias is provided: an alias
  would keep returning the wrong answer under a familiar name.
- **`PORTFOLIO_SNAPSHOT_SCHEMA` is 2, and version 1 payloads are refused.** No
  migration framework — a v1 payload does not record when a position opened, and
  `last_updated` would report a holding period of roughly zero for a position
  held a year. `DEFAULT_SCHEMA_VERSION`, `LIFECYCLE_SNAPSHOT_SCHEMA`,
  `CommonEvent.schema_version` and `BaseEvent.schema_version` remain **1**; the
  portfolio constant no longer aliases the shared one.
- **`OrderRequest.strategy_id` is `""` for every allocation-produced request.**
  `"ALLOC-NETTED"` is deleted. `oms.Order.strategy_id` and
  `ExecutionReport.strategy_id` carry the same empty value, and an order
  declaring no strategy is not entered in the OMS strategy index — so
  `orders_for_strategy` no longer answers for a fiction. The index stays
  single-valued and the query is neither renamed nor deprecated: it remains
  correct for callers who supply a real strategy id.
- **`pnl_by_sector` is empty for pipeline-produced reports.** There is no
  security master; a caller who has sector data still gets a breakdown.
- **`EXTERNAL` routing can now refuse an allocation** that would over-commit.
  Backtest, replay and paper are behaviourally unchanged.
- `IntentAllocator.size_intents` returns `(strategy_id, instrument, quantity)`
  triples; `NettingEngine.net_quantities` takes them.

## Deprecated

| Surface | Mechanism | Removed |
| --- | --- | --- |
| `alphalab.integrations` | `DeprecationWarning` at import | v3.0 |
| `alphalab.kernel` | `DeprecationWarning` at import | v3.0 |
| `alphalab.common.CommonEvent` | `DeprecationWarning` on use (PEP 562) | v3.0 |
| `alphalab.core.events` | documentation and ADR only — see below | v3.0 |
| `alphalab.allocation.BudgetExceededError` | documented as never raised | v3.0 |

`alphalab.core.events` deliberately emits **no** runtime warning.
`alphalab.core` re-exports thirteen of its symbols eagerly, so an import-time
warning there would fire on the canonical core package — which the whole
execution path depends on — for every consumer on every run.

## Documentation

Seven verified contradictions corrected (D-1…D-7): ADR-0014's claim that every
snapshot envelope carries `schema_version` (`OMSSnapshot` does not);
`ARCHITECTURE.md`'s stale partial-fill limitation, which the same document
contradicted; the allocation ledger table; `total_notional_allocated`'s
"historically" (it is outstanding, and falls); `OrderRequest.strategy_id`'s
claim that the sentinel applied only to cross-strategy netting; `TradeRecord`'s
"round-trip trade" (one record is produced per fill); and `BudgetExceededError`,
exported and raised nowhere.

## Not in scope

Unchanged and explicitly excluded: real broker transport, streaming market data,
an async live runtime, reconnect scheduling, order-state polling, multi-currency
valuation, artifact storage, Enterprise RBAC enforcement, dataset provenance, a
security master, a universal runtime, lifecycle → execution integration, and the
removal of `integrations`, `kernel`, `core.events` or `CommonEvent`. The
duplicate `ExecutionReceived` in `alphalab.broker` and `alphalab.brokers` is
**not** collapsed: they declare the same four fields in opposite order and are
both constructed positionally, so collapsing them would silently swap price and
quantity at one call site. Recorded in ADR-0015 for v3.0.

## Quality

| Gate | Result |
| --- | --- |
| `pytest -q` | **2122 passed** (2008 at v2.5.0) — 1698 unit, 109 integration, 315 regression |
| `mypy .` (strict) | clean, 924 source files |
| `ruff check .` / `ruff format --check .` | clean |

---

# [2.5.0] - 2026-09-05

## Overview

AlphaLab 2.5.0 is "State Round-Trip and the Live Data Path". It takes three
capabilities that already existed, were already tested, and were unreachable,
and makes them reachable — plus it decides two behaviours that had never been
decided.

Every AlphaLab state has serialized deterministically since v2.1. Exactly one
could be read back. v2.3 built a market-data normalization boundary and an
adapter protocol, and nothing in the repository joined them. The replay cursor
carried an O(N²) on a path v2.2 had wired into execution, and the benchmark
that nominally covered replay was written to avoid measuring it.

No new engine packages. Two new modules (`alphalab.market.provider`,
`alphalab.persistence.decode`), two new snapshot modules
(`alphalab.portfolio.snapshot`, `alphalab.lifecycle.snapshot`).

See `docs/ADR/0014-state-round-trip-and-the-live-data-path.md`.

---

## Added

### Typed state round-trip — `capture` / `restore`

- `alphalab.portfolio.snapshot` and `alphalab.lifecycle.snapshot` join
  `alphalab.oms.snapshot`: `capture(state)` → serializable projection,
  `from_primitives(payload)` → typed snapshot, `restore(snapshot)` → typed state.
- The contract, applied identically to every state: `restore(capture(s)) == s`.
  The restored value **compares equal**; it does not reproduce internal container
  lineage, and nothing can observe the difference. That is the position the
  repository already held — `oms.snapshot.restore` rebuilds the order book's
  indices by replaying `add`, and its test asserts equality against a state whose
  lineage is entirely different.
- Every snapshot carries `schema_version` and refuses one it does not read.
  There is no migration path in v2.5 because there is nothing to migrate from;
  the field exists so the first schema change is a decision rather than a silent
  misread.

### Typed decoding — `alphalab.persistence.decode`

- `require`, `as_decimal`, `as_optional_decimal`, `as_float`, `as_int`,
  `as_bool`, `as_str`, `as_optional_str`, `as_mapping`, `as_sequence`,
  `as_str_mapping`, `as_decimal_mapping`, `as_named_enum`, `as_value_enum`,
  `require_schema_version`. Each raises the new `StateDecodeError` **naming the
  field**.
- Deliberately *not* a reflective object mapper. A domain package states field by
  field what it expects, because that is where a wrong type or a missing key is
  caught. The failure this repository already had once — v2.1's append-only logs
  persisted as `"AppendOnlyLog([...])"` — came from a layer that accepted
  anything.
- Two enum encodings, two decoders, no guessing: a `StrEnum` is written as its
  value, a plain `Enum` through `str()` as `"Cls.NAME"`. A bare `"STAGING"` is
  refused, because accepting a form the encoder never writes is how a format
  acquires two dialects.
- `Decimal(str(value))`, the same conversion `market.normalization` uses, so a
  price between cents comes back as the number that was written.

### `PersistenceAdapter.snapshot_payload`

- The read direction, so a stored `Snapshot` can reach a domain decoder. It stops
  at primitives: the dependency runs domain → persistence and not back, or the
  package would have to import half of AlphaLab to read anything.
- `alphalab.persistence` now has production consumers for the first time. At
  v2.4 nothing in `alphalab/` imported it.

### The live data path — `alphalab.market.provider`

- `ProviderHistorySource` turns a provider adapter's historical bars into
  canonical `MarketRecord`s through `market.normalization`, and satisfies
  `MarketDataSource`. This is the link v2.3 was missing: before it,
  `normalize_wire_*` had no production caller and `SequenceSource` was the only
  source in the repository.
- `BarHistoryProvider` is deliberately narrower than any provider adapter's
  surface — `request_history` is the whole contract — so a test double can be a
  source without implementing connect, subscribe, quotes and books too.
- `normalize_wire_bars` maps a sequence; every normalization rule stays where
  v2.3 put it.
- A **history** source: finite, closed range, re-iterable, deterministic record
  ids on the `"<source_id>-<index>"` scheme `SequenceSource` and `MarketDataset`
  already use. No polling, no subscription, no reconnect, no streaming.
- Several symbols are interleaved by timestamp with an `asset_id` tie-break — a
  merge of already-sorted inputs, not a reordering. `validate_ordering` runs over
  the result either way.

### Ordering semantics — `SessionConfig.ordering`

- `CHRONOLOGICAL` (default): a record whose timestamp regresses **raises**. The
  source broke the guarantee it declared.
- `UNORDERED`: such a record is **skipped and recorded** on
  `SessionState.skipped`, the machinery the staleness gate already established,
  so an `UNORDERED` source cannot silently produce a run that merely looks
  chronological.
- A source declaring `UNORDERED` handed to a `CHRONOLOGICAL` session is refused
  by `TradingSession.run` before any record is processed — a session that would
  abort partway should not start.
- Nothing is buffered, reordered or held back. `MarketEngine.publish_quote`
  writes `latest_quotes` unconditionally and the pipeline marks the portfolio to
  whatever it finds, so a late record rewrites valuation backwards; AlphaLab says
  so rather than guessing.

### Benchmarks

- `benchmarks/benchmark_replay_engine.py` now measures `step_one_event` — the API
  the integrated replay path uses — across three sizes, and keeps the batch drain
  as a second figure rather than the only one.

---

## Changed

### A partially filled simulated order withdraws its remainder

The pipeline has always stated its rule in `_close_unfilled_order`: it mints a
fresh order per market event and never re-works an existing one, so an unfilled
order is withdrawn rather than left open. Every non-trading outcome was withdrawn
under that rule. A partial fill was the one branch that skipped it, so the order
stayed `PARTIALLY_FILLED` forever, holding the reservation for a quantity nothing
would execute. `LiquidityCappedFill` (v2.2) makes partial fills routine.

The remainder is now cancelled and its residual reservation released.
`Order.cancel` is legal from `PARTIALLY_FILLED` and preserves `filled_quantity`
and `average_fill_price`.

**This changes bookkeeping, not economics.** No fill is created or destroyed, so
cash, positions, realized and unrealized P&L, the equity curve, the accounting
identity and every analytics figure are exactly what they were. See
**Breaking changes**.

---

## Fixed

### The replay cursor was the last quadratic on a wired path

`ReplayState.system_events` was a tuple, and `step_one_event` appended one
`ReplayAdvanced` per record by rebuilding it. `ReplayBacktest` drives that method
once per record, so a replay of N records copied O(N²) elements — the same defect
v2.1 removed from the risk engine, v2.2 from the OMS and v2.3 from the market and
broker layers, left behind on the one path v2.2 had just wired into execution.

It survived three releases because the benchmark measured the *other* API. Its
own comment said it used the batch drain "to avoid astronomical tuple copying on
O(1M) elements" — steering around the defect rather than measuring it.

Measured, at N=2000/4000/8000 (linear is ~×2.00 per doubling):

| | N=2,000 | N=4,000 | N=8,000 | Growth |
| --- | --- | --- | --- | --- |
| v2.4.0 | 0.0165s | 0.0513s | 0.1740s | **×3.11, ×3.39** |
| v2.5.0 | 0.0089s | 0.0178s | 0.0355s | ×2.01, ×2.00 |

4.9× faster at N=8,000 and no longer growing; throughput flat at ~225,000
events/sec across all three sizes. Replay semantics are untouched: ordering,
contents, cursor behaviour and backtest/replay parity are unchanged.

### ADR-0012 said every vendor client was a stub

It was wrong about Binance, from v2.3 until now. A real HTTP transport
(`marketdata.transport.HttpTransport`, a genuine `urlopen`) and a real Binance
market-data client parsing `/api/v3/klines`, `/bookTicker`, `/trades` and
`/depth` have existed since **v1.39.0** (`5bfb6fa`), with twelve tests over
realistic payloads. It has never been run against a live endpoint from this
environment, so it is unverified — but it is not a stub.

It remains true that **no broker adapter reaches any venue**. The `integrations`
clients (Alpaca, IB, Zerodha) are canned-response stubs, and that is what
"AlphaLab does not support live trading" means.

### Documentation that disagreed with the code

- `docs/README.md` declared "Version v2.1.0" and "`ExecutionPipeline` is the only
  wired-together path" — three releases stale, and it did not mention
  `alphalab.lifecycle` at all.
- `docs/SYSTEM_DESIGN.md` listed `replay` as standalone and not invoked by
  `ExecutionPipeline`, which has been false since v2.2 (ADR-0010).

---

## Breaking changes

Confined to the simulated execution path's *bookkeeping*. No public name was
removed and no module disappeared.

### A partially filled order ends `CANCELLED`, not `PARTIALLY_FILLED`

| | v2.4.0 | v2.5.0 |
| --- | --- | --- |
| Final order status | `PARTIALLY_FILLED` | `CANCELLED` |
| `filled_quantity` / `average_fill_price` | preserved | preserved |
| `remaining_quantity` | positive, never worked | positive, recorded on a closed order |
| Membership | `active_orders` | `completed_orders` |
| Residual reservation | held indefinitely | released |
| Cash, positions, P&L, equity curve | — | **unchanged** |

Code asserting that such an order stays `PARTIALLY_FILLED` after the event that
filled it needs updating; five tests in this repository did.

A seeded run now mints one more identifier than before, because withdrawing
appends an `OrderCancelled` event. Quantities and money are unchanged, and
comparisons *between* two runs — backtest/replay parity, the deterministic
backtest regression — are unaffected.

### `SessionConfig` and `SessionState` gained fields

`SessionConfig.ordering` (defaults to `CHRONOLOGICAL`) and
`SessionState.last_record_timestamp` (defaults to `None`). Both are appended with
defaults, so positional construction is unaffected. A session fed records whose
timestamps go backwards now raises where it previously processed them and marked
the portfolio at a stale price.

### `ReplayState.system_events` is an `AppendOnlyLog`

It compares equal to the tuple it replaced, so `state.system_events == ()` still
holds and iteration is unchanged. A caller annotating the field type sees a
different one.

---

## Documentation

- `docs/ADR/0014-state-round-trip-and-the-live-data-path.md` — new; records the
  three design decisions and what was rejected.
- `docs/ADR/0012` — vendor-adapter table corrected, with the correction marked as
  such rather than quietly rewritten.
- `docs/ARCHITECTURE.md` — Implementation Status to v2.5; new sections on state
  round-trip, the live data path and partial-fill termination.
- `docs/README.md`, `docs/SYSTEM_DESIGN.md` — stale claims corrected.
- `README.md`, `ROADMAP.md` — v2.5 status and the remaining gaps.

---

## Quality gates

Measured on the release commit, not carried over:

| Gate | Result |
| --- | --- |
| `pytest -q` | **2008 passed** (1897 at v2.4.0) — 1698 unit, 109 integration, 201 regression |
| `mypy .` (strict) | clean, 915 source files |
| `ruff check .` | clean |
| `ruff format --check .` | clean, 959 files |
| `python -m build` + `twine check` | passing |

---

# [2.4.0] - 2026-09-05

## Overview

AlphaLab 2.4.0 is "Model + Strategy Lifecycle". Four packages each implemented
one stage of a lifecycle — `experiment_tracking` (v1.46.0), `model_registry`,
`research_assistant` and `deployment_manager` (all v2.0.0) — and none of them
met. Between them there was one link, `ModelVersion.run_id`, an unvalidated
string, and one convention: that a release component *might* say `"momentum@3"`,
which nothing produced and nothing parsed.

This release connects them, adds the three things that were missing at the
seams, and removes the quadratic behaviour all three stateful packages carried.

One new package, `alphalab.lifecycle`. It is an integration package, not a
fifth engine — the `alphalab.backtesting` pattern from v2.2. Each of the four
packages still works on its own and none of them changed shape to be composed.

**A deployment here is a lifecycle fact, not an operation on a machine.** It
records that an environment should be running a strategy version. It starts no
process, opens no connection and reaches no venue; AlphaLab still has no
transport to any real venue (ADR-0012 is unchanged). The registry references
artifacts and stores no bytes.

See `docs/ADR/0013-model-and-strategy-lifecycle.md`.

---

## Added

### The lifecycle package — `alphalab.lifecycle`

```text
research candidate → experiment run → validation evidence → model version
    → strategy version → promotion → deployment → rollback
```

- `LifecycleState` holds the four registries plus the evidence store, as one
  immutable, serializable value — the role `ExecutionPipelineState` plays for
  the execution path. Nothing is copied into it.
- Not to be confused with `alphalab.strategy.LifecycleState`, an enum naming
  the stages of a strategy *instance running inside a session*. A deployed
  strategy version is started and stopped many times without its stage
  changing.

### Strategy versions — `alphalab.lifecycle.strategy_version`

- `StrategyVersion` is the immutable, numbered record that did not exist.
  `studio.StrategyDefinition.version` was a free-form string, so nothing could
  be pointed at by a deployment or compared with the one before it.
- It carries the canonical `StrategyDefinition` rather than a second parameter
  format, so a candidate from `research_assistant.to_strategy_definition`
  reaches a strategy version with no shape in between.
- Four identities stay apart: the strategy line (`name`), the version, the
  `ModelRef` it runs, and the deployments it appears in. One version deployed
  to two environments is two deployments, which no field on the version could
  have said.
- `StrategyVersionRegistry` deliberately has **no** production index — see
  "one source of truth" below.

### Typed references — `alphalab.lifecycle.identity`

- `ModelRef`, `StrategyVersionRef`, `DeploymentRef`. A model version and a
  strategy version are both a name and a number, which is why they were passed
  as indistinguishable strings before; they are now different types that render
  the same way and do not compare equal.
- Rendering is `"name@version"` — the form `deployment_manager` already
  documented for release components. `parse_ref` reads it back, and a name
  containing `"@"` is refused at construction rather than producing a reference
  that parses to something else.

### Validation evidence — `alphalab.lifecycle.evidence`

- `ValidationEvidence` records what was measured, over what data, with what
  seed, and where the full report is. It computes nothing:
  `evidence_from_backtest` reads a run's `PerformanceReport` and
  `evidence_from_research` reads a `ResearchScore`. Both already existed and
  are referenced, not reimplemented.
- `evidence_id` is a SHA-256 digest of the evidence's own content — the
  construction `compute_checksum` already used for a release manifest. The same
  measurement identifies itself the same way without coordination, and
  `verify_evidence_id` detects numbers edited after the fact.
- `ValidationPolicy` states thresholds in advance. `evaluate_policy` names
  **every** failed check, not the first; a metric the policy asks for that the
  evidence does not carry is a failure, because an absent number is not a
  passing one; and evidence that no longer matches its own id fails before a
  single threshold is read.
- `required_method` lets a policy insist on `BACKTEST` evidence rather than
  numbers typed in by hand.
- **What a pass claims** is that the stated thresholds were met by the recorded
  numbers. Not statistical significance, not out-of-sample validity, and not a
  correction for how many candidates were searched first.

### The promotion gate — `alphalab.lifecycle.promotion`

- `promote_strategy_version` requires passing evidence, and requires the model
  version the strategy runs to be staged itself: a strategy cannot be more
  validated than the model inside it.
- It refuses to reach `PRODUCTION` at all. A strategy version goes live by
  being deployed, so the ledger is the only thing that ever puts one there.
- `retire_strategy_version` refuses to archive a version that is still active
  somewhere — taking down what is live is a rollback or a replacement, not a
  stage edit.
- Every accepted move appends a `StrategyPromotionRecord` carrying *why*, so a
  promoted version records what it passed rather than only that it passed.

### Checked references — `alphalab.lifecycle.registration`

- `register_model_version` and `register_strategy` verify that a cited
  experiment run exists and has **completed**, and that a cited model version is
  real. `ModelVersion.run_id` was an unvalidated `str | None`; neither package
  could check it alone without depending on the other.

### Deployment and rollback — `alphalab.lifecycle.deployment`

- `deploy_strategy_version` builds the release manifest from the version's typed
  references, makes it active in an environment, moves the version to
  `PRODUCTION`, and archives whichever version it displaced — unless that
  version is still active in another environment.
- One release package stands for one strategy version however many environments
  it reaches. A strategy version is immutable, so its manifest is fixed.
- `rollback_environment` restores the version the append-only ledger names as
  previously active, archives the one being taken down, and re-derives the
  model's deployment note. Deterministic: the same state and environment always
  roll back to the same place.
- Redeploying the version already running in an environment is refused, and
  nothing is registered before the refusal.

### Artifact references — `alphalab.model_registry.ArtifactRef`

- Where a version's trained bytes live, what they should hash to, and how big
  they are. AlphaLab never reads, writes or hashes those bytes: there is no
  object store here and this release does not pretend there is.
- `ModelVersion.__serializable__` projects a version to its metadata plus that
  reference, dropping the in-memory `model` object. An arbitrary object has no
  deterministic JSON form, and stringifying it would produce a payload that
  reads back as prose — the failure v2.1 removed from the append-only logs.

### Single-pass mapping views — `PersistentMap.items()` / `.values()`

`Mapping`'s default views iterate the keys and then index the map, resolving
every key twice. On a persistent map a resolution is a chain probe, not a hash
lookup, so the second one is real work. Iterating a 500-entry map's values is
1.7× faster, for every `PersistentMap` in the repository.

### The declared stage transitions — `alphalab.model_registry.stages`

- `LEGAL_TRANSITIONS` states every legal move once. `illegal_stage_move` is the
  pure table check, shared with `alphalab.lifecycle` so the table is not written
  twice.

### Benchmarks

- `benchmarks/benchmark_lifecycle.py` — three growth shapes (many versions of
  one line, many lines, a deep environment ledger) plus a full
  promote → deploy → rollback sweep.

---

## Changed

### One source of truth for what is live

`model_registry.DeploymentMetadata` was a hand-set blob claiming a version was
deployed somewhere; `deployment_manager`'s ledger recorded what actually was.
Both remain, but the integrated path now **derives** the note from the
deployment that happened rather than letting a caller assert one, and updates it
on rollback. `alphalab.lifecycle.views` answers "what is running here?" by
reading the ledger.

### `ParamValue` has one definition

`experiment_tracking.tracker.ParamValue` and `model_registry.registry.ParamValue`
were identical, and the registry's own docstring said consolidating them was
owed. Both now re-export `alphalab.common.types.ParamValue`. `MetadataValue` is
deliberately *not* the same alias: metadata admits `None`, a parameter does not.

---

## Fixed

### The lifecycle registries were quadratic

Every write copied the whole mapping or rebuilt the whole tuple, and three write
paths scanned the data they were writing to. Measured on one machine, per
doubling of the workload — linear is ~2x:

| Operation | v2.3.0 | v2.4.0 |
| --- | --- | --- |
| `log_metric` (2k → 4k → 8k) | 0.0091 → 0.0313 → 0.1226s (**3.4x, 3.9x**) | 0.0094 → 0.0179 → 0.0357s (1.9x, 2.0x) |
| `start_run` (2k → 4k → 8k) | 0.0165 → 0.0508 → 0.1738s (**3.1x, 3.4x**) | 0.0114 → 0.0196 → 0.0428s (1.7x, 2.2x) |
| `register_model`, one name (2k → 4k → 8k) | 0.0120 → 0.0442 → 0.1592s (**3.7x, 3.6x**) | 0.0073 → 0.0145 → 0.0310s (2.0x, 2.2x) |
| `register_model`, many names (2k → 4k → 8k) | 0.0113 → 0.0371 → 0.1341s (**3.3x, 3.6x**) | 0.0079 → 0.0190 → 0.0374s (2.4x, 2.0x) |
| `promote` (1k → 2k → 4k) | 0.0525 → 0.2000 → 0.7769s (**3.8x, 3.9x**) | 0.0126 → 0.0251 → 0.0543s (2.0x, 2.2x) |
| `register_release` (1k → 2k → 4k) | 0.0041 → 0.0124 → 0.0423s (**3.0x, 3.4x**) | 0.0044 → 0.0089 → 0.0181s (2.0x, 2.0x) |
| `deploy` (0.5k → 1k → 2k) | 0.0077 → 0.0261 → 0.0975s (**3.4x, 3.7x**) | 0.0056 → 0.0109 → 0.0222s (2.0x, 2.0x) |

The containers are the ones v2.2 introduced: `PersistentMap` where a key is
rewritten, `AppendOnlyLog` where a history only grows.

End to end on the benchmark suites, v2.3.0 → this release:

| Benchmark | v2.3.0 | v2.4.0 | Change |
| --- | --- | --- | --- |
| `benchmark_model_registry` rollback + re-promote (1k) | 3.45s / 290 per sec | 0.03s / 30,301 per sec | **104×** |
| `benchmark_deployment_manager` `active_release` (50k) | 2.99s / 16,727 per sec | 0.03s / 1,523,693 per sec | **91×** |
| `benchmark_model_registry` `production_version` (50k) | 1.78s / 28,038 per sec | 0.03s / 1,923,545 per sec | **69×** |
| `benchmark_model_registry` promote (2k over 20k versions) | 2.68s / 746 per sec | 0.04s / 50,456 per sec | **66×** |
| `benchmark_deployment_manager` rollback + re-deploy (1k) | 1.24s / 1,618 per sec | 0.03s / 73,482 per sec | **45×** |
| `benchmark_deployment_manager` deploy (5k) | 0.52s / 9,549 per sec | 0.03s / 154,437 per sec | **16×** |
| `benchmark_model_registry` `register_model` (20k) | 0.97s / 20,673 per sec | 0.08s / 248,404 per sec | **12×** |
| `benchmark_deployment_manager` `register_release` (10k) | 0.25s / 39,871 per sec | 0.04s / 226,184 per sec | **5.6×** |
| `benchmark_experiment_tracking` `log_metric` (10k) | 0.19s / 52,802 per sec | 0.04s / 262,332 per sec | **5.0×** |
| `benchmark_experiment_tracking` `best_run` (10k × 501 runs) | 0.56s / 17,736 per sec | 2.48s / 4,030 per sec | **0.23× — slower** |

### The one regression: readers that scan a whole map

`best_run` compares every run in a tracker on every call, and resolving a key in
a `PersistentMap` is a chain probe rather than a hash lookup. Scanning 501 runs
ten thousand times therefore costs about 4× what it did against plain dicts.
Both are O(runs) per call; only the constant changed.

That is the trade, and it is the right way round: the writers stopped being
quadratic and the readers stayed linear. It is the same trade v2.3 documented
for market-data ingestion at universe 1, one order of magnitude further along.

`ExperimentRun.metrics` in particular is a persistent map and not a plain dict
because a run has **two** growth axes: the values logged to a metric, and the
number of distinct metric names. A run logging a value per feature, per asset
or per layer has thousands of the latter. A draft of this release made `metrics`
a dict to buy back 25% of the `best_run` constant, and made logging distinct
metric names quadratic (3.8× per doubling) to do it. The regression test now
holds both axes.

`PersistentMap.items()` and `.values()` are new, and recover part of it.
`Mapping`'s default views resolve every key twice — once to decide it is present
and once to read it — which on a persistent map means two chain probes.
Iterating a 500-entry map's values is 1.7× faster as a result, for every reader
in the repository, not only these.

Three scans needed indexes, which no container change would have fixed:

- `promote()` called `production_version()`, which scanned every version of the
  model. `ModelRegistry` now carries `production` (name → current production
  version) and `production_line` (name → the versions that have held it, in
  order). Both are O(1).
- `rollback()` rebuilt the filtered promotion history to find the version to
  return to. It is now `production_line[-2]`.
- `deploy()` called `active_release()`, which scanned the whole ledger
  backwards. `DeploymentManager` now indexes the same records by environment.

`tests/regression/test_lifecycle_registry_complexity.py` guards both growth axes
— versions per name *and* number of names. An early draft of this release fixed
the first and made the second 50× slower and still quadratic, by inspecting
every entry of the container inside `__post_init__`, which runs on every write.

### A promotion could move a version anywhere

`promote()` refused only a move to `NONE` and a move to the stage the version
was already in. See **Breaking changes**.

---

## Breaking changes

Confined to `alphalab.model_registry` and `alphalab.experiment_tracking`. No
public name was removed, no module disappeared, and no enum member was removed.

### Two stage transitions are now refused

| Move | v2.3.0 | v2.4.0 |
| --- | --- | --- |
| `PRODUCTION → STAGING` | allowed | **refused** |
| `ARCHIVED → PRODUCTION`, version never in production | allowed | **refused** |
| `ARCHIVED → PRODUCTION`, version is the rollback target | allowed | allowed |
| `NONE → PRODUCTION` | allowed | allowed |
| `ARCHIVED → STAGING` | allowed | allowed |

A live version leaves production by being archived or replaced; a quiet
demotion leaves the model with nothing live and no record that anything was
taken down. An archived version that was never live returning to production is a
resurrection, not a restore — and if it were allowed, "roll back" would stop
being a distinguishable operation.

`NONE → PRODUCTION` stays legal at the registry level deliberately: the registry
is mechanism, and requiring evidence is policy, which lives in
`alphalab.lifecycle`.

### Container types on three state classes

Fields that were `dict` / `tuple` are now persistent containers. Both compare
equal to what they replaced — `run.metrics["loss"] == (0.5, 0.3)` and
`registry.promotions == ()` still hold — and `__post_init__` converts a
hand-built plain mapping, so runtime construction keeps working. A caller that
*annotates* one of these field types sees a different one.

| Field | v2.3.0 | v2.4.0 |
| --- | --- | --- |
| `ExperimentTracker.runs` | `Mapping[str, ExperimentRun]` | `PersistentMap[str, ExperimentRun]` |
| `ExperimentRun.metrics` | `Mapping[str, tuple[float, ...]]` | `PersistentMap[str, AppendOnlyLog[float]]` |
| `ModelRegistry.versions` | `Mapping[str, tuple[ModelVersion, ...]]` | `PersistentMap[str, PersistentMap[int, ModelVersion]]` |
| `ModelRegistry.promotions` | `tuple[PromotionRecord, ...]` | `AppendOnlyLog[PromotionRecord]` |
| `DeploymentManager.releases` | `Mapping[str, tuple[ReleasePackage, ...]]` | `PersistentMap[str, AppendOnlyLog[ReleasePackage]]` |
| `DeploymentManager.deployments` | `tuple[DeploymentRecord, ...]` | `AppendOnlyLog[DeploymentRecord]` |

**`ModelRegistry.versions[name]` changed indexing.** It was a positional tuple,
so `registry.versions["alpha"][0]` was version 1; it is now keyed by version
number, so that expression raises `KeyError` and `registry.versions["alpha"][1]`
is version 1. Use `list_versions(registry, name)` — the documented accessor,
whose return type is unchanged — or `get_version(registry, name, version)`,
which is now O(1).

### New fields on two state classes

`ModelRegistry` gained `production` and `production_line`; `DeploymentManager`
gained `environments`. They are indexes, maintained by their packages' own
functions the way `oms.book.OrderBook` maintains its own. Positional
construction of either class is unaffected (the new fields are appended and
default to empty), but a registry built by hand from `versions` alone will
report no production version until one is promoted — build through
`register_model` and `promote`.

---

## Documentation

- `docs/ADR/0013-model-and-strategy-lifecycle.md` — new.
- `docs/ARCHITECTURE.md` — Implementation Status updated to v2.4; the four
  lifecycle packages move out of the standalone list.
- `README.md`, `ROADMAP.md` — v2.4 status, capabilities and remaining gaps.
- `examples/12_model_lifecycle.py` — new: a research candidate through a real
  backtest to a deployment and back, including the refusal of a promotion that
  no evidence supports.

---

## Quality gates

Measured on the release commit, not carried over:

| Gate | Result |
| --- | --- |
| `pytest -q` | **1897 passed** (1756 at v2.3.0) |
| `mypy .` (strict) | clean, 905 source files |
| `ruff check .` | clean |
| `ruff format --check .` | clean, 948 files |

---

# [2.3.0] - 2026-09-05

## Overview

AlphaLab 2.3.0 is "Market Data + Broker/Live Execution". It is a connectivity
and convergence release: it establishes one canonical market-data model with an
explicit normalization boundary, one canonical broker adapter boundary, and
makes historical, replay, paper and live execution take the same canonical step
through the same engines.

It closes both items v2.2 deferred: market-data model convergence
(`data` / `market` / `marketdata` / `feed` / `live`, and the multiple `Bar`
types) and `broker` / `brokers` consolidation.

No new engine packages. Two new modules on the integrated path
(`alphalab.runtime.session`, `alphalab.runtime.broker_routing`) and three in the
market layer (`alphalab.market.record`, `.source`, `.normalization`).

**AlphaLab does not support live trading.** It supports the adapter contract a
live venue would be reached through; there is no connectivity to any real venue
in this repository. See `docs/ADR/0012` for the precise implemented /
adapter-only / absent breakdown.

See `docs/ADR/0011-canonical-market-data-model.md` and
`docs/ADR/0012-broker-boundary-and-environment-parity.md`.

---

## Added

### The market-data normalization boundary — `alphalab.market.normalization`

- `normalize_wire_quote` / `normalize_wire_trade` / `normalize_wire_bar` /
  `normalize_wire_book` lift `alphalab.data.feed` wire records into the
  canonical `alphalab.market` domain records the execution path consumes.
- Every number converts through `Decimal(str(value))`. `Decimal(0.1)` keeps the
  float's binary expansion; going through `str` keeps the number the provider
  wrote. That is what makes normalization deterministic.
- `NormalizationPolicy` supplies what the wire cannot carry (venue, currency,
  timeframe) and names an unattributed venue `"UNKNOWN"` rather than guessing.
  `SymbolMap` rewrites a provider symbol to an `asset_id`.
- Fields a wire record does not report — vwap, trade count, book order counts,
  trade direction — are documented as unreported, not invented.
- `is_stale` / `reject_stale` treat staleness as a caller decision, separate
  from validation: a stale record is well-formed, and how old is too old is a
  property of the strategy.

### The market-data adapter boundary — `alphalab.market.source`

- `MarketDataSource` yields canonical `MarketRecord`s and nothing else, so the
  execution path cannot tell a stored file from a socket.
- `SequenceSource` (finite, re-iterable, deterministic record ids),
  `OrderingGuarantee` (a source declares whether it can promise chronological
  order), `validate_ordering`.
- No provider API is modelled: no HTTP, no websockets, no vendor
  authentication, no reconnect loop.

### The canonical market record — `alphalab.market.record`

- `MarketInput` and `MarketRecord` moved here from
  `alphalab.backtesting.dataset` (re-exported unchanged), so a live feed
  adapter can produce a record without importing the backtesting package.
- `records_from_inputs` assigns deterministic, fixed-width record ids.

### Broker reconciliation — `alphalab.broker.reconciliation`

- `ExternalOrderMap` holds `oms_order_id ↔ broker_order_id` and refuses to
  rebind either direction.
- `classify_execution` is total: `APPLIED`, `DUPLICATE`, `UNKNOWN_ORDER`,
  `TERMINAL_ORDER`, `OVERFILL`, `INVALID`. Nothing is silently dropped.
- `apply_execution` is idempotent in `execution_id`; a refused fill leaves the
  state untouched.
- `ReconciliationLog` keeps every refusal, separating expected redelivery from
  a genuine break.
- `reconcile()` compares local state against a venue snapshot and produces
  `ReconciliationReport` — missing, unknown, divergent orders, divergent
  positions, cash difference. It states differences and does not resolve them.

### Trading sessions — `alphalab.runtime.session`

- `TradingSession` drives any `MarketDataSource` through
  `ExecutionPipeline.process_record`.
- `ExecutionMode` (`BACKTEST` / `REPLAY` / `PAPER` / `LIVE`) declares its own
  routing and whether its clock is moving.
- `max_market_data_age_seconds` gates stale records in a real-time session;
  skipped records are recorded with a reason rather than silently dropped.

### The venue boundary — `alphalab.runtime.broker_routing`

- `route_order` sends an accepted OMS order to a venue, with two pre-trade
  gates: never on a connection that is not `CONNECTED`, and never twice for one
  OMS order. The client order id is derived from the OMS order id, so a retry
  after a lost response addresses the same order.
- `apply_broker_execution` brings a venue fill back through
  `ExecutionPipeline.apply_execution_report` — the same function a simulated
  fill uses, so OMS, portfolio, allocation and analytics are identical either
  way.
- `routable()` projects an OMS order onto `broker.adapter.OMSOrderProtocol`,
  which the real `oms.order.Order` did not actually satisfy.

### The canonical step — `alphalab.runtime.execution_pipeline`

- `ExecutionPipeline.publish_record` and `process_record`. Every environment
  takes this step; `backtesting.engine.advance` delegates to it.
- `ExecutionPipeline.apply_execution_report` applies a report that did not come
  from the simulator.
- `ExecutionRouting` (`SIMULATED` / `EXTERNAL`) on `ExecutionPipelineConfig`.
  `EXTERNAL` leaves an accepted order working, invents no fill, and keeps its
  allocation reservation held.

### Benchmarks

- `benchmarks/benchmark_market_data.py` — normalization cost per record type
  and an ingestion sweep across universe size.

---

## Changed

### Market-data models converged

- `alphalab.marketdata.feed` re-exports `alphalab.data.feed`'s `Quote`, `Trade`,
  `Bar`, `OrderBookLevel` and `OrderBook`. They were field-for-field identical
  copies; they are now the same class objects.
- `alphalab.live.message.OrderBookLevel` is `alphalab.data.feed.OrderBookLevel`.
- `data.Bar` and `market.Bar` both remain, deliberately — different layers, not
  a duplicate. `tests/regression/test_market_model_convergence.py` asserts the
  distinction.

### Broker models converged

- `alphalab.brokers` routes the canonical types from `alphalab.broker`:
  `BrokerOrder`, `BrokerExecution` (`ExecutionReport`), `BrokerAccount`
  (`AccountSnapshot`), `BrokerPosition` (`PositionSnapshot`),
  `BrokerOrderStatus` (`OrderStatus`), and `AssetClass`, which was a fifth copy
  of `core.enums.AssetType`.
- `BrokerProtocol` covers order status, execution reception, account and
  positions. `PaperBroker` implements all of it.
- `ConnectionStatus` gains `RECONNECTING` and `FAILED`, which call for
  different behaviour: hold orders versus refuse them.
- `BrokerOrderStatus` gains `SUBMITTED` from the connector package, so
  broker-local operational states are one shared set.
- The routing events in `alphalab.brokers.events` name their identifier
  `broker_order_id` rather than `order_id`. `OrderManager` always passed the
  venue handle into that field, so only the name changes — but leaving it
  called `order_id` would have preserved, inside the converged package, exactly
  the ambiguity that decided which broker order model was canonical.

### Moved (all re-exported, no import breaks)

- `id_scope` / `id_source` → `alphalab.common.ids`, so a session can mint
  reproducible identifiers without importing the backtesting engine.
- `UnsupportedRecordError` → `alphalab.market.exceptions`. It is no longer a
  subclass of `BacktestError`; four environments publish records now.

---

## Fixed

### The broker layer was quadratic

`BrokerState` and `BrokerConnectorState` rebuilt their order, execution,
position and account indexes with `dict(old)` and grew `events` with
`(*events, e)` on every transition, so a session copied O(N²). v2.3 routes
paper and live execution through those states, which would have made this the
slowest part of a long session.

Measured, v2.2.0 → this release:

| Benchmark | v2.2.0 | v2.3.0 | Change |
| --- | --- | --- | --- |
| `benchmark_broker` (100k orders) | 676.70s / 148 per sec | 4.65s / 21,485 per sec | **145×** |
| `benchmark_live` (100k ticks) | 219.02s / 457 per sec | 1.28s / 78,338 per sec | **172×** |
| `benchmark_feed` (100k events) | 42.95s / 2,328 per sec | 0.69s / 144,489 per sec | **62×** |
| `benchmark_brokers` (10k cycles) | 2.44s / 4,106 per sec | 0.34s / 29,465 per sec | **7.2×** |
| `benchmark_marketdata` (100k trades) | did not run | 0.57s / 174,454 per sec | — |
| `benchmarks_market_engine` (quotes) | 105,670 per sec | 147,727 per sec | 1.4× |

`MarketState`, `MarketDataState`, `LiveState`, `FeedState` and
`MarketDataCache` moved to the same persistent containers.

### Market-data ingestion cost scaled with the universe

`MarketEngine.publish_*` rebuilt the whole `latest_*` index on every publish,
so a publish cost O(universe): 20k quotes into a 20,000-instrument universe ran
at 22,688 per sec against 215,808 per sec into a one-instrument universe, a
9.5× penalty that grew with the universe. Ingestion is now flat — ~195,000 per
sec at every universe size measured, 1 through 20,000.

The one regression is ~8% at universe 1, where a persistent map costs more than
copying a one-key dict. That is the trade, and it is the right way round.

### `benchmark_marketdata.py` could not run

It connected through `YahooAdapter`, whose client raises `NotImplementedError`
because it used to return hardcoded fake data. It fails identically on v2.2.0.
It now uses an explicit in-benchmark test double, which is what a benchmark of
the *engine* should have depended on. No vendor connectivity is faked.

### `oms.order.Order` did not satisfy `broker.adapter.OMSOrderProtocol`

Its `order_id` is an `OrderId`, not a string, and it has no single `price`. The
protocol claimed to decouple the broker layer from the OMS while not actually
matching it. `broker_routing.routable()` does the translation explicitly, at
the adapter boundary where it belongs.

---

## Breaking changes

Confined to `alphalab.brokers`, whose types are now the canonical ones. No
public name was removed from any package, no module disappeared, and no enum
member was removed — the breaks below are all changes of *shape*, not of
availability.

### Dataclass shapes

- `AccountSnapshot` takes `cash` / `equity` / `available_funds` instead of
  `cash_balance`, and requires the fields a venue account actually reports.
  `broker_id` and `metadata` are optional.
- `ExecutionReport` and `BrokerOrder` name their order field
  `broker_order_id`; `ExecutionReport.account_id` moved after `timestamp` and
  now defaults. `BrokerOrder` additionally requires `oms_order_id`, because a
  single `order_id` could not say whether it held AlphaLab's identifier or the
  venue's.
- **`PositionSnapshot` changed shape, not just field membership.** It was nine
  required fields (`position_id`, `account_id`, `symbol`, `asset_class`,
  `quantity`, `average_price`, `market_price`, `unrealized_pnl`,
  `realized_pnl`); it is now six required plus three defaulted:

  | | v2.2.0 | v2.3.0 |
  | --- | --- | --- |
  | `position_id` | required | **removed** — it restated the `"<account_id>:<symbol>"` key the state already stores the position under |
  | `market_value` | absent | **required (new)** |
  | `symbol`, `quantity`, `average_price`, `unrealized_pnl`, `realized_pnl` | required | required |
  | `account_id` | required | optional, defaults to `""` |
  | `asset_class` | required | optional, defaults to `AssetType.EQUITY` |
  | `market_price` | required | optional, defaults to `Decimal("0")` |

  Because the arity and the order both changed, **positional construction
  breaks**: a v2.2 call passing nine positional arguments will raise, and a
  call passing six will silently bind them to different fields. Construct with
  keywords. `market_price` and `market_value` are both kept because a venue
  reports both and they are different numbers — the mark for one unit, and the
  mark for the whole holding.

### Keyword-parameter renames — `order_id` → `broker_order_id`

Positional callers are unaffected; keyword callers break. Every affected public
entry point:

| Callable | v2.2.0 | v2.3.0 |
| --- | --- | --- |
| `BrokerConnectorEngine.cancel_order` | `(state, order_id, timestamp)` | `(state, broker_order_id, timestamp)` |
| `OrderManager.cancel_order` | `(state, order_id, timestamp)` | `(state, broker_order_id, timestamp)` |
| `brokers.list_executions` | `(state, order_id)` | `(state, broker_order_id)` |
| `brokers.validate_execution` | `(state, execution_id, order_id)` | `(state, execution_id, broker_order_id)` |
| `brokers.validate_order_cancellation` | `(state, order_id)` | `(state, broker_order_id)` |

The routing events in `alphalab.brokers.events` are renamed for the same
reason: `OrderSubmitted`, `OrderCancelled`, `OrderFilled` and
`ExecutionReceived` name their identifier `broker_order_id` instead of
`order_id`. The *value* was always the venue handle — `OrderManager` has always
passed `order.broker_order_id` — so only the name changes, and field order is
unchanged, leaving positional construction working. Nothing in the codebase
read the field by name.

### Enum values

Both enums are now aliases of canonical types, so their `.value` changed.
**`.name` is unchanged in every case**, and nothing in AlphaLab reads `.value`
on either — but external code that persisted or transmitted a `.value` will
read it back differently.

| Member | v2.2.0 `.value` | v2.3.0 `.value` | `.name` |
| --- | --- | --- | --- |
| `AssetClass.EQUITY` | `1` (`Enum`, `auto()`) | `"equity"` (`StrEnum`) | unchanged |
| `AssetClass.FUTURE` / `OPTION` / `FOREX` / `CRYPTO` | `2`–`5` | `"future"` / `"option"` / `"forex"` / `"crypto"` | unchanged |
| `OrderStatus.SUBMITTED` | `1` | `2` | unchanged |

`AssetClass` is now `alphalab.core.enums.AssetType` and therefore also gains a
`CASH` member; `OrderStatus` is now `alphalab.broker.order.BrokerOrderStatus`
and gains `PENDING_SUBMIT` (which takes value `1`, shifting `SUBMITTED` to `2`)
and `PENDING_CANCEL`. Both are widenings: no member was removed.

### Protocols and state containers

- `BrokerProtocol` (both packages) gained methods; a v2.2 adapter will not
  satisfy the v2.3 protocol.
- `MarketState`, `BrokerState`, `BrokerConnectorState`, `MarketDataState`,
  `LiveState` and `FeedState` fields are `PersistentMap` / `AppendOnlyLog`, not
  `dict` / `tuple`. Reads are unchanged (both are `Mapping` / `Sequence`);
  constructing one with a plain `dict` is a type error.

Every assertion in the existing tests is preserved. Only construction sites
moved.

---

## Quality

- 1737 tests pass (1599 at v2.2.0).
- `ruff check`, `ruff format --check`, `mypy --strict` clean.
- `python -m build` and `twine check dist/*` clean.
- All 11 examples run.
- 47 of 48 benchmarks run. `benchmark_workbench.py` fails on an unrelated
  workbench tab-lifecycle assertion and fails identically on v2.2.0; it is not
  in v2.3's scope.

---

# [2.2.0] - 2026-09-05

## Overview

AlphaLab 2.2.0 is "Unified Backtesting + Replay". It turns the existing research,
market-data, execution, portfolio and analytics components into one deterministic
dataset → analytics workflow, and closes the four v2.1 limitations that stood in
its way: the super-linear OMS order book, the leaked allocation reservation on a
risk rejection, the unserializable `OMSState`, and a replay engine that never
reached the execution path.

One new package, `alphalab.backtesting`. It is an *integration* package: it adds
no engine and no domain model, and composes `ExecutionPipeline` instead. There is
no backtest-only order model, no backtest-only fill model and — the point of the
release — no second set of portfolio books.

See `docs/ADR/0010-unified-backtesting-and-replay.md`.

---

## Added

### Unified backtesting — `alphalab.backtesting`

- `MarketDataset` / `MarketRecord` — an ordered, validated sequence of canonical
  market inputs (`Quote` / `Bar` / `Tick`), each carrying the `event_id` and
  `timestamp` `replay.HistoricalEventProtocol` requires. One dataset type feeds
  both drivers.
- `backtesting.engine.advance` — the canonical step: publish one record to the
  market engine, hand the resulting event to
  `ExecutionPipeline.process_market_event`.
- `BacktestEngine.run(config, dataset, strategy_state, context_factory)` — walks
  a dataset through that step and returns a `BacktestResult` with the final
  pipeline state, per-record `BacktestStep`s, the equity curve, the valuation and
  the compiled performance report.
- `BacktestConfig` — the execution-path config, the fill policy, the seed, and
  the analytics parameters, as one value.
- Read-only views: `final_equity`, `final_cash`, `realized_pnl`,
  `unrealized_pnl`, `commission_paid`, `equity_values`, `submitted_orders`,
  `executed_fills`, `steps_with_fills`, `performance_report`.

### Replay on the execution path — `alphalab.backtesting.replay`

- `ReplayBacktest.run(...)` drives `ReplayEngine`'s cursor and calls the *same*
  `advance` for every event it yields, so backtest/replay parity is structural
  rather than a coincidence the tests happen to observe.
- `alphalab.replay` itself is unchanged in responsibility: it still owns the
  cursor, the replay clock, the session lifecycle and chronological validation.
- The replay clock is the record index, not wall time, so a replay's own state is
  a pure function of its dataset.

### Execution semantics — `alphalab.execution.policy`

- `FillPolicy` decides one order's outcome at one market event from a
  `LiquidityContext` (asset, side, requested quantity, event price, size shown)
  and returns a `FillDecision`.
- `ImmediateFill` (default, fills in full), `StaticFill` (the pre-v2.2 fixed
  `fill_status` argument, as a policy) and `LiquidityCappedFill` (fills up to a
  share of the size the event showed; partial when capped, no fill when it showed
  none).
- `ExecutionPipeline.process_market_event` / `process_quote` gained an optional
  `fill_policy` parameter, which takes precedence over `fill_status` /
  `fill_quantity`. Both previous arguments still work unchanged.

### Persistent containers — `alphalab.common.persistent_map`

- `PersistentMap` and `PersistentSet`: immutable `Mapping` / `Set` with O(1)
  amortized update and structural sharing, using the same "shared append-only
  storage plus copy on branch" idiom `AppendOnlyLog` established in v2.1. Older
  versions keep observing exactly what they observed before; iteration is in
  first-insertion order.

### Deterministic identifiers — `alphalab.common.ids`

- `DeterministicIdSource(seed)` and `use_id_source(source)` scope where
  identifiers come from. `BacktestConfig.seed` installs one for a run and records
  it on the result.
- All identifier factories on the execution path now route through `new_id()`,
  `alphalab.core.ids.new_uuid` included.

### OMS snapshots — `alphalab.oms.snapshot`

- `capture` / `restore` / `from_primitives`, plus `OMSSnapshot` and
  `OMSEventRecord`.
- `alphalab.common.serialization` recognises a `__serializable__()` projection,
  which is how a type whose in-memory shape has no JSON form declares one.

### Benchmarks

- `benchmarks/benchmark_backtesting.py` — backtest and replay throughput, the
  scaling factor across a 4x workload, the replay cursor's overhead, and a parity
  assertion at both sizes.

---

## Fixed

### The OMS order book was quadratic

`OrderBook.add` rebuilt the whole order `dict` and both index `frozenset`s,
`OrderBook.replace` rebuilt the order `dict`, and `OMSEngine._update_sets`
rebuilt both order-id `frozenset`s — once per stored order, and the OMS stores an
order on submit and again on every lifecycle transition. Submitting N orders
copied O(N²) entries. All five containers are now persistent.

### The execution report index was quadratic too

Found by running the whole benchmark suite after the order-book fix, which is
the only reason it was found at all: `benchmarks_execution.py` took 85s for
100k fills. `ExecutionEngine.execute` and `partial_fill` stored a report by
rebuilding the whole `ExecutionState.reports` dict -- the same defect as the
order book, on the same execution path, paid by every fill a backtest produces.
`ExecutionState.reports` is now a `PersistentMap`; it is still an immutable
`Mapping` keyed by execution id and still serializes as the JSON object it
always did.

### Measured

On the development machine, full history retained:

| Benchmark | v2.1 | v2.2 |
| --- | --- | --- |
| `benchmark_oms` (100k order lifecycles) | 26.3 min | 6.7s |
| `benchmark_oms` scaling (10k → 20k) | 4.70x | 2.06x |
| `benchmarks_execution` (100k fills) | 85.3s | 1.55s |
| `benchmark_execution_pipeline` (4000 events) | 1.79s | 1.03s |
| `benchmark_execution_pipeline` scaling (4x workload) | ~7.4x | ~4.4x |

The residual above 4.00x in the pipeline benchmark is the cyclic garbage
collector walking a growing live heap, not an algorithmic term: with the
collector paused the same path scales 2.06x and 2.08x per doubling.

### A risk-rejected request leaked its allocation reservation

`AllocationEngine.allocate` commits capital against every request it emits.
A request that risk refused was skipped with a bare `continue`, and a request
with no market price was skipped earlier still; neither released anything, so
`notional_allocated` over-reported for the rest of the run.

`AllocationState.reservations` is now a per-order ledger. The allocation engine
owns the amount, the pipeline owns the moment, and releasing an order that holds
no live reservation raises `UnknownReservationError` instead of silently
subtracting — which is what makes "released exactly once" checkable.

### `OMSState` could not be serialized as a whole state

`OrderBook` keys orders by `OrderId`, a dataclass, which JSON cannot use as an
object key. Rather than weakening the identifier, the state now declares an
explicit projection: orders serialize as an array in submission order, the
derived indices are omitted and rebuilt on restore, and every event carries an
`event_type` tag so the log reads back as typed events.
`restore(from_primitives(deserialize(serialize(state)))) == state`, and the
restored state is a working state the engine carries on from. Values without such
a projection are still rejected by the encoder rather than stringified.

### Replay produced nothing

`alphalab.replay` sequenced events and never reached a strategy, an order or a
portfolio. It now drives the real path through `alphalab.backtesting.replay`.

---

## Changed

- **Breaking:** `AllocationEngine.release_reservation(state, order_id, timestamp)`
  no longer takes the amount to release — the ledger owns it.
- `OMSState.active_orders` / `completed_orders` are `PersistentSet[OrderId]`
  rather than `frozenset[OrderId]`. They compare equal to a `frozenset` in both
  directions and support `in`, `len` and iteration as before; iteration is now in
  insertion order rather than hash order.
- `OrderBook.orders()` and `orders_for_asset` / `orders_for_strategy` return
  orders in submission order.
- `AllocationState` gained `reservations`; `AllocationEngine` gained
  `reserved_notional`, and `alphalab.allocation` gained the `reserved_for_order`
  and `open_reservations` views.
- `benchmarks/benchmark_oms.py` reports a scaling factor and fails if it exceeds
  3.00x. It and `tests/regression/test_oms_book_complexity.py` pause the cyclic
  collector around their timed sections, because otherwise the growth ratio
  measures the collector rather than the data structure.
- `benchmark_execution_pipeline`'s scaling ceiling tightened from 12.0x to 6.0x.

---

## Tests

1599 tests pass (1429 on v2.1.0). New:

| Area | File |
| --- | --- |
| Persistent containers | `tests/unit/common/test_persistent_map.py` |
| Reservation ledger | `tests/unit/allocation/test_reservations.py` |
| Fill policies | `tests/unit/execution/test_fill_policy.py` |
| OMS snapshots | `tests/unit/oms/test_oms_snapshot.py` |
| Dataset validation | `tests/unit/backtesting/test_dataset.py` |
| Backtest loop | `tests/unit/backtesting/test_engine.py` |
| OMS complexity | `tests/regression/test_oms_book_complexity.py` |
| Execution report index complexity | `tests/regression/test_execution_reports_complexity.py` |
| Reservation leak | `tests/regression/test_risk_reservation_leak.py` |
| Whole-state OMS serialization | `tests/regression/test_oms_state_snapshot.py` |
| Run-to-run determinism | `tests/regression/test_deterministic_backtest.py` |
| Full backtest path | `tests/integration/test_backtest_pipeline.py` |
| Backtest/replay parity | `tests/integration/test_backtest_replay_parity.py` |

`tests/regression/test_state_serialization.py` no longer pins `OMSState` as
unserializable; it pins the fix, and that a raw dataclass-keyed mapping is still
rejected.

---

## Not in this release

Deferred to v2.3: market-data model convergence (`data` / `marketdata` / `feed`,
and the three separate `Bar` types), `broker` / `brokers` consolidation, and live
broker connectivity into the execution path. See `docs/ARCHITECTURE.md`,
"Known gaps and deferred areas".

---

# [2.1.0] - 2026-09-04

## Overview

AlphaLab 2.1.0 is "Execution + Portfolio Correctness". It makes the existing
execution spine correct and fast rather than adding new packages: mark-to-market,
a single monetary precision policy with an exact accounting identity, explicit
execution invariants, correct persistence of engine histories, and the fix for
the O(N^2) event accumulation that stopped the risk benchmark from completing.

No new packages. No new domain models. `PortfolioState` remains the single
canonical portfolio state and `oms.order.Order` the single lifecycle order.

---

## Breaking Changes

Public symbols or behaviour changed. Import sites and callers may need updating.

- **Engine histories are `AppendOnlyLog`, not `tuple`.** `RiskState`,
  `MarketState`, `ExecutionState`, `OMSState`, `AllocationState`,
  `PortfolioState`, `TransactionLedger` and the `ExecutionPipelineState`
  accumulators now hold `alphalab.common.AppendOnlyLog`. It is an immutable
  `Sequence` and compares equal to tuples and lists, so `len()`, indexing,
  slicing, iteration, `in`, `reversed()` and `== (...)` are unchanged. Code that
  required a literal `tuple` (`isinstance(..., tuple)`, concatenation with `+`)
  must call `.to_tuple()`.
- **`PortfolioEngine.apply_fill` rejects malformed fills** with
  `InvalidTransactionError`: non-positive price, negative commission, and a
  quantity that is zero or rounds to zero at `SHARE_QUANT`. These previously
  produced an incoherent position, a fabricated `PositionClosed` event, or a
  ledger entry for a trade that did not happen.
- **Every non-trading execution outcome is terminal for the order.** A
  rejected, expired or unfilled execution moves the OMS order to `REJECTED` /
  `EXPIRED` / `CANCELLED` and out of `active_orders`; previously it stayed
  `ACCEPTED` and open forever. `Order.reject` accordingly accepts `ACCEPTED` in
  addition to `NEW` / `PENDING`; an order that has already traded still cannot
  be rejected.
- **One portfolio snapshot per market event**, not one per fill.
  `ExecutionPipelineState.portfolio_snapshots` now also has a point for events
  that only marked the book and did not trade.
- **`DeterministicEncoder` no longer stringifies unknown objects.** `Decimal`,
  dataclasses, `AppendOnlyLog`, `Enum` and `UUID` are handled by explicit
  branch; anything else raises `SerializationError` naming the type. Callers
  that relied on the previous silent `str()` fallback were receiving payloads
  that could not be read back.
- **`AnalyticsEngine.compile_report`, `AllocationEngine.allocate` and
  `calculate_attribution`** accept `Sequence` where they previously required
  `tuple`. Existing tuple callers are unaffected.

---

## Added

- **Mark-to-market.** `PortfolioEngine.update_market_prices` is wired into
  `ExecutionPipeline.process_market_event` and runs *before* any decision is
  taken on the event, so unrealized P&L and NAV reflect the current market and
  the risk state is resynced from the marked book. It moves unrealized P&L only
  -- cash, realized P&L, commissions and the ledger are untouched. Non-positive
  prices are rejected as invalid market data and unheld assets ignored; a
  position with no price keeps its previous mark. Emits `MarketValueUpdated`
  when something was actually re-marked.

  The marked portfolio reaches **risk** only. The strategy's `StrategyContext`
  comes from the caller's `context_factory`, which the pipeline does not
  populate, and allocation sizes from market prices and its capital budget.
- **`PortfolioValuation.snapshot` / `PortfolioValuationSnapshot`** -- the
  deterministic read model over `PortfolioState`: cash, long/short/positions
  value, unrealized and realized P&L, commissions, and equity. Carried on
  `ExecutionPipelineResult.valuation` and projected into the analytics
  `PortfolioSnapshot`. Not a second portfolio state.
- **`PortfolioState.realized_pnl` and `PortfolioState.commission_paid`** --
  cumulative account totals that survive a position being closed and dropped
  from `positions`.
- **`alphalab.portfolio.money`** -- the portfolio's single monetary precision
  policy (see *Monetary precision* below), and **`Position.cost_basis`**, the
  authoritative money figure it rests on.
- **`ExecutionPipelineResult.unpriced_requests`** -- order requests dropped
  because the pipeline had no market price for the asset.
- **`alphalab.common.AppendOnlyLog`** -- immutable append-only sequence with
  O(1) amortized append and copy-on-branch structural sharing.
- **`benchmarks/benchmark_execution_pipeline.py`** -- end-to-end pipeline
  throughput and scaling benchmark.
- Tests: `tests/unit/common/test_append_log.py`,
  `tests/unit/portfolio/test_portfolio_invariants.py`,
  `tests/unit/portfolio/test_monetary_precision.py`,
  `tests/integration/test_mark_to_market_pipeline.py`,
  `tests/regression/test_event_accumulation_complexity.py`,
  `tests/regression/test_state_serialization.py`.

---

## Monetary precision

`alphalab.portfolio.money` holds one rounding policy for the whole portfolio:

1. **Money is exact at the currency minor unit.** Every monetary amount stored
   in `PortfolioState` -- cash, cost basis, realized P&L, commissions, market
   value -- is an exact multiple of `0.01`. `to_money` is the only place
   rounding happens.
2. **Rounding happens once, at entry.** `PortfolioEngine.apply_fill` rounds the
   fill's notional and commission as they enter, and both the cash movement and
   the position's cost basis are derived from those same rounded values.
3. **Prices and quantities are inputs, not money.** They keep their own finer
   precision (`PRICE_QUANT` 1e-4, `SHARE_QUANT` 1e-6).

`Position.cost_basis` is the authoritative money figure -- the exact cash paid
(long) or received (short) for the open quantity. Realized P&L is the difference
between money in and money out; unrealized P&L is `market_value - basis`.
Splits (partial close, reversal) round one part and derive the other by
subtraction, so the parts always sum to the exact whole. `average_cost` is
derived from the basis and keeps its meaning; a `Position` constructed without a
`cost_basis` derives one from `average_cost * |quantity|`.

The accounting identity is therefore **exact** -- an identity over exact Decimal
values for any price and quantity the engine accepts, not an approximation that
happens to hold for round numbers:

```
equity == deposits - withdrawals + realized_pnl + unrealized_pnl - commission_paid
```

---

## Fixed

- **O(N^2) event/history accumulation.** Every engine grew its append-only
  history with `(*state.events, event)`, rebuilding the whole tuple on each
  transition; N transitions copied O(N^2) elements. Measured on the development
  machine, with full history retained in every case:

  | Benchmark | v2.0.0 | v2.1.0 |
  | --- | --- | --- |
  | `benchmark_risk_engine` (100k evaluations) | 285.7s | **1.4s** |
  | `benchmarks_market_engine` (100k quotes) | 2,060 ops/sec | **~167,000 ops/sec** |
  | `benchmarks_market_engine` (100k books) | 640 ops/sec | **~165,000 ops/sec** |
  | `benchmark_portfolio_engine` (20k fills) | 1.90s | **0.22s** |
  | `benchmark_execution_pipeline` (4000 events) | 6.76s | **~1.8s** |

  `benchmark_risk_engine` was 9.5x outside its own 30s budget on v2.0.0.
  `benchmark_portfolio_engine`'s full 100k-fill workload could not complete on
  v2.0.0 at all; it now runs in ~1.9s. End-to-end, the pipeline benchmark's
  scaling across a 4x workload dropped from ~17x to ~7.5x.
- **The accounting identity was not exact.** The cash ledger rounded
  `quantity * price + commission` while the position independently rounded
  `(exit_price - average_cost) * quantity`. Two roundings of one economic event
  disagreed by up to half a cent each and the error accumulated: an ordinary
  penny-spread quote (bid 100.00 / ask 100.01, mid 100.005) put the identity out
  by $0.01, and randomized multi-asset portfolios drifted by up to $0.05. See
  *Monetary precision* above.
- **Append-only histories serialized as a repr string.** `dataclasses.asdict`
  recurses into tuples but deep-copies anything else, so an `AppendOnlyLog`
  reached `DeterministicEncoder`, whose `str()` fallback wrote
  `"events": "AppendOnlyLog([...])"` instead of a JSON array. It raised nothing
  and passed snapshot validation, so `PersistenceAdapter.to_snapshot` of a
  migrated state silently persisted unreadable history.
  `alphalab.common.dataclass_to_dict` now does its own recursion -- `asdict`'s
  behaviour plus one rule: an `AppendOnlyLog` converts like the tuple it
  replaced.
- **Realized P&L was discarded when a position closed.** Closing removes the
  position from `positions`, taking its `realized_pnl` with it, so account-level
  realized P&L was unrecoverable after a round trip. It now accumulates on
  `PortfolioState`.
- **Analytics trade records could be credited with another fill's P&L.**
  `ExecutionPipeline._trade_record` scanned the whole portfolio history in
  reverse for the asset's last realized-P&L event, so an opening fill inherited
  an earlier close's P&L and the performance report overstated realized P&L on
  every re-entry. It now reads only the events the current fill produced.
- **An order for an asset with no market price raised `KeyError`.** Allocation
  prices unknown assets at `0.00`; the pipeline now drops such requests before
  the OMS and reports them on `unpriced_requests`. The condition is per-event --
  a later quote makes the asset tradeable.
- **`FillStatus.NO_FILL` left the order open.** It now moves the order to
  `CANCELLED`, removes it from `active_orders`, and releases the allocation
  reservation exactly once -- fabricating no fill, trade or position.
- **Venue-rejected orders stayed open forever** in `oms.active_orders`, so open
  orders never reconciled with fills.
- **Positions were never repriced between fills**, so unrealized P&L, NAV, risk
  NAV and the equity curve were stale until the next trade.
- **`benchmarks/benchmarks_market_engine.py` could never run.** Its first quote
  carried timestamp `0.0`, which `market.timestamp.is_valid_timestamp` rejects
  as not strictly positive, so the benchmark raised `MarketValidationError`
  immediately. The sequence now starts at `1.0`. (Pre-existing on v2.0.0.)

---

## Not Changed

- The D1 close-fill cash accounting fix from 2.0.0 stands: realized P&L is still
  never added to cash on top of the trade proceeds.
- Commissions still stay out of a position's cost basis; `average_cost` remains
  a clean per-unit price.
- No package was added, removed, or merged. The standalone-engine /
  integrated-path split from ADR-0009 is unchanged.

---

## Known Limitations

- **The OMS order book is the execution path's remaining super-linear term.**
  `OrderBook.add` / `.replace` copy the whole order dict and
  `OMSEngine._update_sets` copies both order-id frozensets, once per stored
  order. This is a persistent-map problem, not event accumulation, and was
  deliberately left out of scope. `benchmarks/benchmark_execution_pipeline.py`
  measures it.
- **`OMSState` cannot be JSON-serialized as a whole state**, on 2.1.0 exactly as
  on 2.0.0: `OrderBook` keys orders by the `OrderId` dataclass, which neither
  `asdict` nor `json.dumps` accepts as a mapping key. Its history logs serialize
  correctly; the limitation is the typed identifier, not the log.
- **A risk-rejected request does not release its allocation reservation**, so
  `notional_allocated` over-reports after a risk rejection. Pre-existing; it
  does not gate trading, because the budget check reads
  `available_global_capital`.
- `dataclasses.asdict` cannot be extended, so it still returns an
  `AppendOnlyLog` for a history field. `alphalab.common.dataclass_to_dict` and
  `alphalab.persistence.serialize` are the supported serialization boundary.
- **Valuation is single-currency.** `PortfolioValuation` and `NAVCalculator`
  value the base currency only.
- **`_trade_record` still hard-codes** `sector_id="UNCLASSIFIED"` and
  `holding_period_seconds=0.0` ("D3", deferred).

---

## Quality Gates

`ruff check`, `ruff format --check`, `mypy` (strict, 843 source files), `pytest`
(1429 tests), `git diff --check`, `python -m build`, and `twine check dist/*`
all pass.

---

# [2.0.0] - 2026-09-04

## Overview

AlphaLab 2.0.0 is the v2 release line. It consolidates the v1.34.0–v1.46.0 engine
series, adds four new standalone packages, unifies the canonical execution-path
domain models, and fixes two portfolio/analytics defects found by an end-to-end
trading-research validation.

AlphaLab remains a library: there is no server, daemon, scheduler process, or CLI.
`alphalab.runtime.ExecutionPipeline` is the only spine that wires domain engines
together (market → strategy → allocation → risk → OMS → execution simulator →
portfolio → analytics); every other package is an independent, individually tested
engine that is not fused into a single runtime.

---

## Breaking Changes

Public symbols removed or changed. Import sites must be updated.

- **`alphalab.core.OrderRequest` is now the single proposed-order DTO.** The
  independent `alphalab.allocation.request.OrderRequest` /
  `alphalab.allocation.request.OrderSide` and the independent
  `alphalab.risk.models.OrderRequest` / `alphalab.risk.models.OrderSide` are
  removed. `alphalab.allocation.request` no longer exists. `alphalab.risk.models`
  now contains only `RiskViolation`. `OrderSide` is no longer part of the
  `alphalab.allocation` or `alphalab.risk` public API — use
  `alphalab.core.enums.Side`.
- **`alphalab.core.enums.Side` is the canonical order direction** everywhere on
  the execution path (`OrderRequest`, `oms.order.Order`, `Fill`, `Trade`, risk
  and allocation checks). `BUY`/positive and `SELL`/negative semantics are
  unchanged.
- **`alphalab.oms.order.Order` is the canonical lifecycle order.** The
  `alphalab.core.order` module and the `alphalab.core.Order` re-export are
  removed, along with `oms.order.Order`'s unused adapter surface
  (`to_core_order`, `from_core_order`, `canonical_order`). Every
  `oms.order.Order` field, property, and lifecycle transition is unchanged.
- **`Fill.filled_at` and `Trade.executed_at` are now `float`** (Unix seconds),
  matching every other timestamp on the execution path. They were previously
  timezone-aware `datetime`; the tz-aware `__post_init__` guard is removed. In
  `dataclasses.asdict` output these fields are now numbers, not `datetime`
  objects.
- **Removed proven-dead `alphalab.core` symbols:** `OrderCompat`, `Event`
  (`core/event.py`), `Signal` (`core/signal.py`), and the
  `alphalab.core.portfolio` / `alphalab.core.position` re-export shims. Use
  `alphalab.portfolio.engine.PortfolioState` and
  `alphalab.portfolio.position.Position` directly. `core.ids`
  (`PortfolioId` / `PositionId` / `SignalId` / `new_*`) is unaffected.
- **Package version** is `2.0.0`; the `alphalab.common.version` fallback and the
  `Development Status` classifier (`4 - Beta`) are updated to match.

---

## Added

### New packages (PR047–PR050)

- **Model Registry** (`alphalab.model_registry`) — versioned registration of
  trained model artifacts, `NONE → STAGING/PRODUCTION/ARCHIVED` promotion with an
  immutable promotions log, production rollback, and deployment metadata. Links
  to `alphalab.experiment_tracking` runs by id. State threaded functionally
  through immutable `ModelRegistry` values; no on-disk serialization.
- **AI Research Assistant** (`alphalab.research_assistant`) — deterministic,
  offline (no LLM, no network) grid-search research driver: candidate generation
  over a parameter grid, evaluation via a caller-supplied evaluator, best-first
  ranking, Markdown reporting, a one-call `run_research_workflow`, and a bridge
  that lifts a chosen candidate into an `alphalab.studio` `StrategyDefinition`.
- **Deployment Manager** (`alphalab.deployment_manager`) — packaging of
  strategy/model stacks into versioned, SHA-256-checksummed `ReleasePackage`s
  (manifest only, no artifact bytes), an append-only ledger of which release is
  active per environment, and previous-release rollback.
- **AlphaLab Enterprise** (`alphalab.enterprise`) — deterministic in-memory
  governance layer over one immutable `EnterpriseState`: session-lifecycle
  identity (no credentials accepted or stored), RBAC, append-only audit log,
  multi-user workspaces, secret *references* + rotation metadata (no secret
  values), and a compliance snapshot.

### Engine series (v1.34.0 – v1.46.0, PR034–PR046)

Delivered on `main` before the v2 line and included in 2.0.0: feature store,
factor library, options engine, futures engine, crypto engine, macro engine,
alternative data engine, machine learning engine, deep learning engine,
reinforcement learning engine, cloud research engine, cluster scheduler, and
experiment tracking. Each is a standalone deterministic package with its own
tests and benchmark.

---

## Changed — canonical execution domain models (R1–R4)

- **R1** — unified allocation/risk `Side` and `OrderRequest` into
  `alphalab.core` (see Breaking Changes). `alphalab.runtime.execution_pipeline`
  no longer converts requests field-by-field across the allocation → risk → OMS
  boundary; the `_risk_request` / `_core_side` bridges and
  `execution_adapters.core_side_from_oms` are deleted.
- **R2** — removed the five proven-dead `alphalab.core` symbols (see Breaking
  Changes). Implementations deleted outright; no aliases left behind.
- **R3** — retitled `alphalab.oms.order` as the canonical lifecycle order and
  removed its dormant adapter hooks; deleted `alphalab.core.order`. The order the
  execution pipeline produces is byte-for-byte identical.
- **R4** — `Fill.filled_at` / `Trade.executed_at` changed from `datetime` to
  `float`. `execution_adapters.canonical_execution_from_report` now passes
  `report.timestamp` straight through instead of
  `datetime.fromtimestamp(..., tz=UTC)`.

---

## Fixed

- **D1 (critical) — portfolio close/reduce cash accounting.**
  `alphalab.portfolio.engine.PortfolioEngine.apply_fill` computed
  `cash_impact = -(quantity * price) - commission + pnl`. On a closing or
  reducing fill the `+ pnl` term double-counted realized P&L into cash —
  overstating cash / NAV / `PerformanceReport.ending_capital` /
  `RiskState.current_nav` on wins and understating them on losses. The `+ pnl`
  term is removed; position cost-basis math and the
  `PositionReduced` / `PositionClosed` event payloads are unchanged. Guarded by
  new unit tests (winning, losing, and partial-reduction round-trips) and
  `tests/regression/test_close_fill_cash_accounting.py`, which drives the real
  `ExecutionPipeline` open → hold → close and asserts
  `NAV == ending_capital == risk.current_nav == starting_cash + realized_pnl - commissions`.
- **D2 (medium) — `PerformanceReport` serialization.**
  `alphalab.analytics.attribution.calculate_attribution` wrapped
  `AttributionMetrics` fields in `types.MappingProxyType`, which
  `alphalab.persistence` (via `dataclasses.asdict`) cannot copy
  (`cannot pickle 'mappingproxy' object`). It now returns ordinary `dict`s, like
  every other frozen dataclass in AlphaLab. Field names and the
  `Mapping[str, Decimal]` annotations are unchanged.

---

## Build / Packaging

- The release build and distribution validation were aligned with **Core
  Metadata 2.5 / Twine 7**. Hatchling 1.30 emits `Metadata-Version: 2.5`
  (PEP 639), which Twine 6 rejects; the dev toolchain pin is now
  `twine>=7.0,<8`, and the redundant unpinned `pip install build twine` step
  was dropped from the CI and release workflows so they use the pinned
  toolchain. `python -m build` and `twine check dist/*` pass for the 2.0.0
  wheel and sdist. Hatchling is unchanged; no application dependency changed
  (`dependencies = []`).

---

## Known gaps (unchanged in 2.0.0)

- `alphalab.runtime.execution_pipeline._trade_record` still attributes realized
  P&L by scanning portfolio events in reverse and hard-codes
  `sector_id="UNCLASSIFIED"` and `holding_period_seconds=0.0` (deferred — "D3").
- Mark-to-market position repricing is not implemented.
- `alphalab.replay` is a standalone engine; it does not drive `ExecutionPipeline`.
- `alphalab.data.feed.Bar` and `alphalab.market.bar.Bar` are separate,
  incompatible models (a third `Bar` lives in `alphalab.marketdata.feed`).
- The `broker` / `brokers`, `marketdata` / `data` / `feed`, `kernel`, and
  `core/events` areas remain intentionally unresolved / product-surface
  decisions.

---

## Quality gates

- ruff check, ruff format --check, mypy --strict (833 source files) — clean
- pytest — 1221 passed (1207 unit, 4 integration, 10 regression)
- `git diff --check` — clean

---

# [1.0.0] - 2026-07-05

## First Stable Release

AlphaLab 1.0.0 is the first stable public release of the framework.

This release establishes the core architecture for deterministic quantitative research, systematic strategy development, portfolio optimization, historical replay, production runtime management, and institutional research workflows.

---

## Added

### Core Framework

- Immutable domain models
- Deterministic engine APIs
- Event-driven architecture
- Shared validation utilities
- Shared registry utilities
- Common infrastructure package
- Python 3.12 support
- Strict static typing throughout the framework

### Research

- Research Engine
- Statistical research workflows
- Strategy evaluation
- Research payload validation

### Strategy Runtime

- Strategy lifecycle management
- Event dispatch
- Runtime supervision
- Context abstraction
- Intent validation

### Universal Data Engine

- Canonical datasets
- Dataset metadata
- Schema validation
- Data quality reporting
- Timeframe conversion
- Dataset cataloguing

### Replay Engine

- Historical event replay
- Deterministic market simulation
- Timeline reconstruction

### Portfolio Optimizer

- Capital allocation
- Equal Weight optimization
- Minimum Variance optimization
- Maximum Sharpe optimization
- Inverse Volatility optimization
- Portfolio constraints
- Exposure analysis
- Transaction cost estimation
- Portfolio rebalancing

### Broker Integrations

- Provider abstraction
- Paper Trading
- Alpaca integration architecture
- Interactive Brokers integration architecture
- Zerodha integration architecture
- Authentication workflows
- Connection management

### Production Runtime

- Runtime supervision
- Health monitoring
- Checkpointing
- Recovery workflows
- Runtime metrics

### Strategy Studio

- Project management
- Strategy registration
- Research sessions
- Pipelines
- Reports
- Workspace management
- Backtest orchestration

### AlphaLab Workbench

- Unified workspace
- Project management
- Research orchestration
- Dataset management
- Dashboard infrastructure

---

## Documentation

Added comprehensive documentation including:

- README
- Getting Started Guide
- Architecture Guide
- System Design
- Engineering Guidelines
- Architectural Decision Records (ADRs)
- Examples documentation
- Contributing Guide

---

## Examples

Added ten fully synchronized runnable examples covering:

1. Research Engine
2. Strategy Runtime
3. Replay Engine
4. Market Data
5. Broker Integrations
6. Portfolio Optimizer
7. Universal Data Engine
8. Strategy Studio
9. Workbench
10. Complete end-to-end workflow

---

## Engineering

Improved overall project quality through:

- Shared validation infrastructure
- Shared registry utilities
- Common package refactoring
- Consistent immutable APIs
- Packaging improvements
- Version alignment
- Example synchronization
- Release engineering

---

## Quality Assurance

Validated with:

- ✅ 583 passing unit tests
- ✅ Strict MyPy (631 source files)
- ✅ Ruff clean
- ✅ Python package build
- ✅ Wheel validation
- ✅ Source distribution validation
- ✅ Twine package verification

---

## Packaging

AlphaLab 1.0.0 is distributed as:

- Source Distribution (`sdist`)
- Universal Python Wheel (`py3-none-any`)

---

## Notes

This release establishes the stable architectural foundation of AlphaLab.

Future releases will expand the framework with additional quantitative research capabilities while maintaining backward compatibility wherever practical.