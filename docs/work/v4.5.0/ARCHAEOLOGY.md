# What the engine is, read from its code

Phase 1 of the v4.5.0 programme (`PROGRAMME.md`). It was done at commit `df4cef1`, whose
engine is v4.4.0's: nothing in `alphalab/` differs but the version. Its findings are in
`FINDINGS.md`, the state of each capability in `CAPABILITY_MATRIX.md`, and the market
conventions it leans on in `MARKET_CONVENTIONS.md`.

The list of fifty-two strategy families that earlier releases kept was not used. The question
was what a researcher could not do, not which names had a test.

## 1. How it was read

- **Every module's surface.** The 780 modules of the 47 packages and `alphalab.api`, 227,995
  lines, were outlined from their syntax trees: each module's statement of purpose, and every
  public class, field, method and function with its signature. The outline was read, package by
  package.
- **Some modules whole.** What an instrument may state (`conventions`, `instrument.record`),
  what a fill costs (`execution.costs`, `simulator`, `commission`, `policy`), how a position is
  booked (`portfolio.position`), how allocation sizes (`allocation.engine`, in part), how a bond
  pays (`macro.bond`), how contracts are spliced (`futures.roll`), what a pack may carry
  (`data.packs`) and the paper venue (`broker.paper`, in part).
- **Operations, by running them.** A tracer recorded each function entered from another module
  while real runs executed: an order through its whole life, ingestion, a paused replay, a book
  in several currencies, a financed long-short book, a trained and traded model, and a tender.
- **Questions, by asking the engine.** Sixty-four questions, in fifteen short programs, each
  stated something a market requires and compared the answer with arithmetic done outside. A
  finding is one of those answers, or a census of the source. None rests on a document.
- **What was not read.** The rest of the 228,000 lines were not read line by line. The bodies
  of the solvers, the estimators, the snapshot decoders and the lifecycle's gates were outlined
  and exercised, and their own tests were taken as they stand.

## 2. Two paths, and what stands beside them

A **run** is one path. `RunEngine` advances a `RunState` over records; a driver -- a backtest,
a replay, a paper session, a live session -- supplies the records and the clock and holds
nothing. The **lifecycle** is the other: definitions, trials, evidence, promotion and
deployment, joined to the run by the trial runner and by `run_plan`.

Measured from the imports, 31 of the 47 packages are reached by a run, and five more by the
lifecycle alone: `cloud_research`, `deployment_manager`, `distributed`, `experiment_tracking`
and `lifecycle` itself. The other eleven stand alone, or are used from a strategy or by a
researcher: `brokers`, `cluster_scheduler`, `crypto`, `futures`, `lab`, `macro`,
`portfolio_optimizer` (through `rebalancing`), `rebalancing`, `reporting`,
`research_assistant` and `scheduler`.

That is a sound shape. It has a cost the findings show: a fact stated in one standalone package
is not seen by another. `crypto` knows a contract size, `futures` a multiplier and `rates` a
notional, and the costs of a fill knew none of them.

### An order, from the decision to the report

What ran, in the order it was first entered, for a limit order of 100 decided on a slice, rested,
filled 60 and 40 against a capped volume, and settled a day later:

1. **The record.** `backtesting.engine` -> `runtime.run.RunEngine.advance` ->
   `ExecutionPipeline.process_record` -> `market.engine.publish_bar` and its validation -> the
   book marked (`portfolio.engine.mark_changed`) -> risk refreshed from the marked book.
2. **The decision.** `strategy.engine.process_event` finds who is subscribed ->
   `strategy.dispatcher` builds the context and calls the hook -> `validate_intent`. At the end of
   the instant, `close_slice` does the same for `on_slice`.
3. **From intent to request.** Instructions first (`amendments`, `capital`, `packages`), then
   `allocation.engine.allocate`: size, each strategy's ceiling, net by equal terms, hold to the
   lot and the budget, reserve.
4. **What the venue and the account refuse,** in `runtime._pipeline.routing._route_requests`:
   initial margin, borrow, price band, tick, settlement currency, cash, undelivered units, terms.
5. **Risk.** `risk.engine.evaluate` projects the book with the order and every working order, and
   checks size, position, margin, exposure, drawdown, buying power, daily loss and leverage.
6. **The order.** `oms.engine.submit_and_accept`, then it rests.
7. **Its turns.** At each later record of its asset, `auctions._fill_working_orders` -> is the
   session open, is it early or late, is it blocked (`_venue_blocks`) -> the price it may have ->
   `FillPolicy.decide` -> `ExecutionEngine.simulate` -> `ExecutionCostModel.quote`.
8. **The fill, booked once.** The report to the OMS; canonical fill and trade; the settlement
   instant from the venue's calendar; `PortfolioEngine.apply_fill` moves cash, the position, the
   ledger and what is pending; allocation splits it between the strategies that asked and frees
   the reservation; a trade record for analytics.
9. **The strategy is told.** `on_fill` and `on_order` at the end of the step.
10. **The report.** `finalize` -> what is held past its expiry -> `analytics.engine.compile_report`.

Three things in that list decide most of what follows. Step 3 is where a quantity is rounded
(V45-F04, F23). Step 4 is the one place a venue's rule can stop an order, and it has no rule for
units bought today (F05) or for a short sale's price (F26). Step 7 asks each order alone how much
of an event it may take (F10), and prices it without being told what a unit is worth (F01) or what
the order has already paid (F06).

### The other operations

| Operation | What runs | What was found |
| --- | --- | --- |
| Data ingestion | `api.ingest_csv` -> `data.ingestion.ingest_table`: detect, coerce by row, validate the series, clean by policy, adjust, identify | Prices only: dated events have no such path (F29) |
| Features and signals | `factor_library` computes from a point-in-time frame with lineage; `Staged` or `ModelSignal` scores inside a run | Holds |
| Portfolio construction | `rebalancing.RebalancingStrategy` -> a model's `ConstructionProblem` -> `portfolio_optimizer.construct`, certified -> lots -> targets | Holds; sizes contracts by their multiplier |
| Replay and persistence | `replay` keeps a cursor; `runtime.snapshot`, `run_snapshot`, `checkpoint` and `live_snapshot` project and rebuild; schema histories read every version since 3.9 | Holds |
| Several currencies | Cash by currency, positions in their own, valued at dated and supplied rates; a missing or stale rate refused | Holds |
| Corporate actions | `RunSchedule` entries -> `apply_split`, `apply_exchange`, `apply_cash_flow` | A dividend's payment date and its withholding (F09); a holder's own conversion (F32) |
| Financing, margin, borrow | `margin`, `margin_calls`, `forced`, `payments`; interest and borrow fees by schedule | Terms of one date (F08) |
| Risk | Limits on orders, positions, exposure, leverage, margin, loss, drawdown and classes, on a projection that counts working orders | One pair of limits for every instrument (F27) |
| Reports and provenance | `analytics`, `lifecycle` manifests and digests, `backtesting.provenance` | Shortfall and capacity ignore the multiplier (F03) |
| Models | `ml.Model` -> bytes in `model_registry` -> `ModelSignal` or `PolicyStrategy` in a run | The core's own networks cannot take that road (F16) |

## 3. Package by package

*Reached* is by a run (R), by the lifecycle (L), or by neither (--).

| Package | Reached | What it is responsible for | What was found |
| --- | --- | --- | --- |
| `allocation` | R L | Sizing, netting, ceilings and reservations | F04, F23. `AllocationOptimizer` has no caller (F15) |
| `alt_data` | R L | Point-in-time observations, events and fundamentals | Holds |
| `analytics` | R L | Performance, attribution, the risk model | Holds; its attribution is given the multiplier since v4.4 |
| `backtesting` | R L | The historical drivers, the schedule, captures, provenance | F09, F14 |
| `broker` | R L | The venue boundary: state, reconciliation, requests | F30, in its paper venue only |
| `brokers` | -- | An older vendor-shaped connector over `broker` | Used by examples and tests |
| `cloud_research` | L | Research tasks sent to a cluster | A thin layer over `distributed` |
| `cluster_scheduler` | -- | Priorities and quotas over a cluster | Used where a researcher asks for it |
| `common` | R L | Arithmetic, identifiers, instants, containers, statistics | Holds |
| `conventions` | R L | Day counts, calendars' arithmetic, ticks, lots, economics | F12, F28 |
| `core` | R L | The canonical order, fill, trade and capability types | Holds |
| `crypto` | -- | Funding, liquidation, venue fee schedules | Right for linear contracts; F12 |
| `data` | R L | Datasets, calendars, reference packs | F08, F29. `DataExtractorProtocol` has no caller (F15) |
| `deep_learning` | R L | Networks in pure Python | F16 |
| `deployment_manager` | L | Releases and environments | Holds |
| `distributed` | L | A cluster's state | `JobRunnerProtocol` has no caller (F15) |
| `econometrics` | R L | Time-series estimation with an identity | Holds |
| `execution` | R L | Costs, fills, algorithms, queues, routing, quality | F01, F02, F03, F06, F07, F10 |
| `experiment_tracking` | L | A tracker of runs, one of the lifecycle's registries | Holds |
| `factor_library` | R L | Features and factors with lineage | Holds |
| `feature_store` | R L | Versioned feature values | Its cache events are never emitted (F15) |
| `futures` | -- | Chains, rolls, continuous series, forwards' value | F18, F31 |
| `instrument` | R L | What an instrument is and declares | F08, F11, F26, F32 |
| `lab` | -- | The researcher's entry: idea to exported experiment | Holds |
| `lifecycle` | L | Definitions, the trial ledger, evidence, promotion | Holds |
| `macro` | -- | Bonds, indicators, policy events | F17 |
| `market` | R L | Records, the market state, streams | F24 |
| `marketdata` | R L | Transports and wire records | Holds |
| `ml` | R L | The model protocol, labels, panels | Holds |
| `model_registry` | R L | Artifacts, versions, evidence stores | Holds |
| `oms` | R L | The order book of the run | Holds |
| `options` | R L | Contracts, models, surfaces | F21, F22, F31, F34 |
| `persistence` | R L | Serialization, schema histories, run stores | Holds |
| `portfolio` | R L | Cash, positions, the ledger, currency, forwards | F12, where a contract is not a multiple of its price |
| `portfolio_optimizer` | -- | Certified construction, and an older analytical optimizer | `AlphaSignalProtocol` has no caller (F15) |
| `rates` | R L | Curves, swaps, credit, notes, by declared terms | F19, F20, F33 |
| `rebalancing` | -- | A construction rule run as a strategy | Holds |
| `reinforcement_learning` | R L | Policies and a teaching environment | Holds; episodes are `backtesting`'s |
| `replay` | R L | The replay cursor | `DataLoaderProtocol` has no caller (F15) |
| `reporting` | -- | Documents and their export | `ExportProtocol` has no caller (F15) |
| `research` | R L | Studies, splits, selection, event studies, regimes | `ResearchProtocol` has no caller (F15) |
| `research_assistant` | -- | Text around research results | Used by its tests |
| `risk` | R L | The gate before an order | F27 |
| `runtime` | R L | The run | F05, F11, F13, F14, F25 |
| `scenario` | R L | Shocks to a book, and stresses of a run's inputs | F03 |
| `scheduler` | -- | Timers from cron and sessions, supplied to a schedule | Holds |
| `strategy` | R L | The hooks, intents, context, composition | F13, F14 |

**What looks duplicated and is not.** `broker` and `brokers`, `market`, `marketdata` and `data`,
the two `PortfolioEngine`s and the three calendars-by-protocol were each compared and are what
`tests/regression/test_shared_names_stay_distinct.py` and `test_venue_concepts_stay_distinct.py`
say of them.

**What exists in name only.** Seven protocols that nothing calls, nine exceptions never raised
that say they are, and three events never emitted (F15). They are part of the frozen 4.x surface,
so they stay and say what they are.

## 4. Is it strategy-agnostic?

**Where it is.** A strategy is any object with the hooks it wants. Nothing lists kinds of
strategy, no module of the engine names one, and a new hook arrives as an optional protocol. The
same object is driven by history, a replay, a paper session and a venue, and its decisions are the
same. Its settings and state are saved with their types. What it is told is what was known at the
instant, and what it asks for is judged as anyone else's request is. Models, construction rules,
signals, expressions, triggers, capital rules, cost roles, fill policies, latency, queues, margin
models and estimates are protocols a researcher may implement.

**Where it was not.** An idea stopped at the engine's edge in four ways:

1. **The world it assumed.** A unit is worth a multiple of its price (F12). Rules do not change
   while a run lasts (F08). What is bought may be sold (F05). A price at its limit is a price one
   can trade at (F11). Time begins in 1970 (F24).
2. **Closed sets where an idea needs an opening.** Two simulated payoffs (F22), one shape of swap
   (F19), a payoff in lognormal terms only (F21), an exchange only an issuer may start (F32).
3. **Strategies that cannot speak.** To each other (F13), or to their own future (F14).
4. **Facts that did not travel.** The multiplier (F01, F03), what an order had paid (F06), and what
   an event had already given (F10).

Only the first of these is about markets. The other three would have met any researcher.

## 5. What was suspected and is not so

Each was a plausible gap in the outline and disappeared when the engine was asked:

- **A ban on short selling** can be stated: borrow of nothing from a date. A short already held
  stays, and a new one is refused.
- **A split over resting orders** is handled: they are withdrawn and their strategy is told, rather
  than left at prices that no longer mean the same.
- **A rights issue** needs nothing new: a spin-off of an option on the share, and its exercise.
  A hundred shares, their rights and the new shares came out to the cent.
- **A dividend paid later** could be approximated by an exchange that keeps the holding. It is
  recorded as an exchange and not a dividend, so F09 stands, with that as its workaround.
- **Quotation in pence** is booked rightly by a multiplier of 0.01. Only its costs were wrong.
- **Crude oil below zero** is booked exactly, to 994,000 in the case tried, unless a cost is
  proportional.
- **Fractional multipliers** work in chains, rolls and prices. Only the annotation refuses them.

## 6. What this phase does not show

- That the engine is right in what it was not asked. The experiments of phase 2 ask more, and
  phase 3 asks about damage, compatibility and speed.
- That any market is fully supported. The matrix says which of a region's conventions can be
  stated; the data behind each is the researcher's.
