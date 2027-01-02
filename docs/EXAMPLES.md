# AlphaLab Examples

## Overview

The examples directory contains complete, executable demonstrations of AlphaLab functionality.

Each example focuses on a single subsystem while following the same engineering principles used throughout the framework.

Examples are intended to be read sequentially by new users and used as reference implementations by contributors.

> Examples `01`–`10` were written for v1.0.0 and exercise the **standalone**
> engine APIs -- except `02` and `08`–`10`, rewritten in v3.11 against the
> canonical path after the packages they demonstrated (`alphalab.studio`,
> `alphalab.workbench`) left the library, and `10`, which until then printed
> check marks for steps it never ran. `11_unified_backtest.py` (v2.2) drives the integrated execution
> path end to end, `12_model_lifecycle.py` (v2.4) drives the model and strategy
> lifecycle, `13_durable_run_state.py` (v2.13) stops a run, stores it, and
> finishes it in a different process, and `14_multi_currency_settlement.py`
> (v2.17) drives an FX feed into a run that settles two currencies and reports
> in one. `05_broker_connection.py` was rewritten in v2.17 against the canonical
> broker boundary, having used `alphalab.integrations` until that package was
> removed. `70_build_a_strategy.py` (v4.0) builds a strategy from data to a
> reproduced result and is checked line by line by an end-to-end test. Many of
> those since v4.1 are held to their figures by a test, named beside each below;
> every one of them runs as a release gate.
> For the integrated market-to-analytics path see
> `alphalab.backtesting`, `alphalab.runtime.ExecutionPipeline`, and their tests
> under `tests/integration/` and `tests/regression/`.

---

# Learning Path

The `examples/` directory contains:

| File | Description |
|------|-------------|
| `01_research.py` | Research engine |
| `02_backtest.py` | Your first backtest, through the canonical path with target quantities |
| `03_replay.py` | Historical replay cursor |
| `04_market_data.py` | Provider wire bars → normalization → canonical market state |
| `05_broker_connection.py` | The two broker boundaries: one venue, or a registry of many |
| `06_portfolio_optimizer.py` | Portfolio construction |
| `07_universal_data.py` | Universal Data Engine: state, versions and the catalogue |
| `08_strategy_studio.py` | Rebalancing to target weights, with a declared lot size |
| `09_workbench.py` | Cross-sectional decisions on complete instants (slices) |
| `10_complete_pipeline.py` | Research to a traded book, end to end |
| `11_unified_backtest.py` | Dataset → orders → fills → P&L → analytics, plus replay parity |
| `12_model_lifecycle.py` | Research candidate → deployment → rollback |
| `13_durable_run_state.py` | Stop a run, store it, continue it in another process |
| `14_multi_currency_settlement.py` | FX feed → two settlement currencies → one reported figure |
| `15_data_ingestion.py` | A **deliberately broken CSV** through detection, validation, an explicit cleaning policy and a quality report, out as a versioned canonical dataset |
| `16_research_from_dataset.py` | Research access by dataset version, point-in-time selection, and a backtest that names the exact bytes it read |
| `70_build_a_strategy.py` | **Build your first strategy**: data → strategy → run → fills checked by hand → a stopped run continued to the same result → refusals |
| `71_pause_and_resume_a_replay.py` | **Pause a replay, keep it, resume it** (v4.1): a replay paused between records, kept in a file store, restored with fresh objects and resumed to the uninterrupted `result_id` |
| `72_compose_a_multi_asset_strategy.py` | **Compose a multi-asset strategy** (v4.1.1): two price datasets, sentiment and macro releases at their availability, a researcher's strategy with a futures hedge, costs, risk refusals, lineage, replay and continuation |
| `73_train_and_trade_a_model.py` | **Train a model on the past and trade it forward** (v4.1.1): features defined once, a model fitted before a boundary, the same features and model on the execution path |
| `74_evaluate_an_execution_algorithm.py` | **Evaluate an execution algorithm in a backtest** (v4.1.1): one decision executed whole and by TWAP, VWAP, participation and iceberg over the same bars, each child through the run's liquidity cap and cost model, measured as implementation shortfall; replayed and resumed |
| `75_exercise_assign_and_deliver.py` | **Exercise, assign and deliver** (v4.1.1): an American physically settled call exercised early before a dividend by a stated policy, a European cash-settled put on an index settled at expiry, every instant from a declared market's calendar; refusals; replayed and resumed |
| `76_a_financed_long_short_book.py` | **A financed long-short book** (v4.2.0): a pair margined by declared scenarios, the long bought on margin and its debit charged tiered interest, the short sold against a lender's declared borrow and its fee, a bid placed in a halt and re-quoted inside a price band, the short carried through a merger; replayed and resumed |
| `77_a_short_squeezed_by_its_lender.py` | **A short squeezed by its lender** (phase 3): a recall from its notice, the buy-in after its deadline resting through a halt and crossing at the venue's reopening auction, a resting bid amended in place keeping its priority, the day's borrow fee accrued at a declared cutoff; replayed and resumed |
| `78_a_tender_split_between_holders.py` | **A tender split between holders** (phase 4): two strategies holding one position, each electing on its own, the oversubscribed cash prorated and the default taking the rest, the record instant bounding each election, and the cash delayed then corrected by the issuer -- each word a ledger entry, reconciled from the ledger (FUT-030, FUT-034) |
| `79_bid_into_a_reopening_auction.py` | **Bid into a reopening auction** (phase 5): a halted equity's published book and the venue's indications -- one withdrawn -- shown to a strategy as published by its instant, a bid a tick above the indicated price, the uncross the run computes from the book rather than the indication, and the venue conditions the result states it rested on (FUT-040, EXE-014) |
| `80_a_ledgered_sweep.py` | **A ledgered sweep** (v4.3, ADR-0072): nine candidates from the research assistant run as trials in two spawned workers that refuse the network; the two that are not crossovers fail and are counted; a resume runs nothing and the sequential executor leaves the same records; one record reproduced in a fresh interpreter; a tracker run citing the experiment; and the held-back lockbox read once, a second read refused |
| `81_search_train_and_trade_a_model.py` | **Search, train and trade a model by its artifact** (v4.3, S-07, ADR-0064): a momentum rule's side meta-labelled by a triple barrier on a declared volatility, joined to the features known at each event; the core's gradient-boosted classifier searched by successive halving over purged cross-validated backtests, every configuration a counted trial and the lockbox held back from all of them; the chosen configuration trained on every label known before the lockbox, filed by its bytes and traded by its artifact id, restored byte for byte, the lockbox read once; another artifact reported `INPUTS_DIFFER` |
| `82_research_execution_across_venues.py` | **Research execution across venues** (v4.3, S-09 and GR-4, ADR-0060, ADR-0061): one purchase worked by a TWAP of limit children, one taking the market and the rest waiting their turn in a queue model, at venue ALPHA, at venue BETA, and routed by each venue's own costs, each run's commission attributed to its venue and its implementation shortfall measured; a market order kept from the market by its venue's latency, filling at a later bar than a stamp would say; and a two-venue run whose costs reconcile venue by venue |
| `83_rebalance_a_factor_neutral_book.py` | **Rebalance a factor-neutral book for ten years** (v4.3, S-01's construction and M9's exit gate, ADR-0063): eight equities in four sectors rebalanced at the first slice of each month in New York to the most expected return a book holds with no value exposure, no sector above 35% and the CVaR of its daily loss within a limit, costs charged from its book, through the certified linear program; run as an experiment of two CVaR limits, each rebalance certified -- or proven infeasible and traded nothing -- recorded with its identities, and reconciled to the strategy's book and the account |
| `84_carry_a_book_of_fx_forwards.py` | **Carry a book of FX forwards** (v4.3, S-05, ADR-0067): a dollar account holds a million Australian and a million New Zealand dollars a month forward through 2025 and rolls each forward as a swap on the day the pair's spot reaches its value date; every deal booked as the two currencies it exchanges, pending to a value date counted by the pair's rule over both calendars, a holiday in either moving it; each roll settling with the forward it closes; cash in each currency equal to the tally of the fills, and what the book earned split into the forwards' discount and spot's moves |
| `85_trade_a_duration_neutral_curve_book.py` | **Trade a duration-neutral curve book** (v4.3, S-06, ADR-0065): a two-year Treasury note held against a ten-year payer swap through 2025, on a swap curve and a Treasury curve bootstrapped every week under a named interpolation, the note at ACT/ACT (ICMA); each marked off its own curve, the note's coupon and the swap's netted coupons booked by the run from fixings as they were published; run as an experiment of two trials, the swap sized to a zero parallel DV01 at inception or to the note's face, the first trading the curve's shape and spread and the second short the level |
| `86_trade_a_global_futures_trend_and_carry.py` | **Trade a global futures trend and carry book** (v4.3, S-03, ADR-0066): an index future in New York, London and Tokyo through 2025, each market's calendar read from the synthetic venues pack and cited by its identity; each market's continuous series an identified transform of its chain, five-trading-day roll, back-adjustment and calendar, the pack's holidays moving the US June and the Tokyo March and September rolls and the identities with them; long or short by the sum of a forty-day trend's sign and the front month's roll yield's, read at the previous close, the book holding only front contracts and moving them at the series' rolls; variation margin in dollars, sterling and yen, each currency's cash reconciled by hand, the margin converted to dollars at the run's rates; the run's provenance citing the pack and the three series |
| `87_delta_hedge_an_options_book_on_fitted_surfaces.py` | **Delta-hedge an options book on fitted surfaces** (v4.3, S-04, ADR-0066): twenty at-the-money straddles on ACME sold at each month's start through 2025's first quarter, European and physically settled; each day an SVI slice fitted to each held expiry's implied volatilities, every fit an estimate recording its quotes, start, bounds, tolerance and method, the surface checked for butterfly and calendar arbitrage on a stated grid and delivered to the run, where a scenario margin model reprices every option from it; the book run hedged every day in shares at the fitted volatilities, cutting its daily swings by about 85% and its final margin, and naked; at expiry the February put assigned, the book taking the shares at the strike, and the March call, the book delivering them |
| `88_construct_a_currency_hedged_book_across_markets.py` | **Construct a currency-hedged book across markets** (v4.3, S-14, ADR-0077): two equities in each of New York, London and Tokyo on the pack's calendars, a two-year US Treasury note and a December index future, constructed every month at minimum variance in dollars and certified, each foreign price converted at the slice by a stated spot pair's declared quotation; the model reading each foreign asset's return in its own currency, and a hedging rule beside it keeping each foreign currency's net holding within a stated tolerance of nothing with forwards on each pair's line, to a value date after the year's last close; the forwards held as two currencies each, pending, and no position; the same book unhedged, filling its construction alike, the currencies held differing by exactly the hedge's legs |
| `89_train_select_and_evaluate_a_reinforcement_learning_agent.py` | **Train, select and evaluate a reinforcement-learning agent** (v4.3, S-08, ADR-0069): three synthetic equities' daily bars, 2015 to 2023, from integer basis-point returns; an episode environment over the training window under a run the researcher declared -- limits, costs, fill timing -- observing each equity's 20-day momentum and the agent's weights, and choosing among five target-weight vectors; a cross-entropy learner over a linear policy, the researcher's own, deterministic by its seed on every host; a walk-forward experiment in which every configuration is a counted trial, trained on 2015-2020 episodes by its trial seed and traded by `PolicyStrategy` on 2021 to November, the selection reported on December 2021 and the 2022-2023 lockbox read once; every policy filed by its artifact with its seed and the environment it was trained on, restored byte for byte, the same seed retraining the same artifact |
| `90_stress_a_strategy_and_read_it_by_regime.py` | **Stress a strategy, and read it by regime** (v4.3, S-10's stress stage, ADR-0078): a momentum rotation over three synthetic equities' daily bars, 2019 to 2023, each quarter calm or turbulent, one equity paying a declared quarterly dividend, its fills capped at a tenth of each bar's volume; a family of twelve declared scenarios -- the base path, three price gaps, two liquidity droughts, three correlation breaks each from its own seed, the dividend cut to nothing, and two combinations -- each run through the ledger as an experiment of its own over its stressed data, and the family run again on a new ledger reproducing its record byte for byte; a two-state hidden Markov model of the equal-weighted index's daily return labelling each day by its filtered state, recovering the market's calm and turbulent quarters, and the base book and a stressed one read regime by regime |
| `91_run_trials_anywhere_one_record.py` | **Run the trials anywhere, leave one record** (v4.3, ADR-0072, GAP-31): example 80's nine-trial sweep run six ways -- in this process, in two reused spawned workers, in a fresh interpreter per trial, on a `cloud_research` cluster under its own scheduler, and on one worker placed by `cluster_scheduler`'s aging and affinity policies -- each leaving the same experiment record, its identity and its two failed trials included; the example exits with an error if any executor leaves another |
| `92_an_unanticipated_idea_in_a_lab_session.py` | **An unanticipated idea in a lab session** (v4.3, S-12, ADR-0068, WS-10): how often an asset beat the median asset over a look-back, a signal of the researcher's own, composed with `strategy.compose` into a strategy that holds the best-scoring assets with immediate-or-cancel orders; run through `alphalab.lab` -- a session, a run configuration with a cash account's limits, an experiment of four settings fingerprinted by its code, every trial counted, PBO and the Reality Check over the family, the 2023 lockbox read once and a second read refused, and a Markdown export -- in a session its test holds to at most 60 lines |
| `93_a_live_session_told_of_a_halt_and_a_band.py` | **A live session told of a halt and a band** (v4.3, S-10's live leg, ledger FUT-044, plan WS-22): a live session against a paper venue on one equity's quotes hears, between quotes, a halt stated as starting before it was heard, the halt's end as a later version of its notice, and a new price band; each is recorded as known when it arrived, the order gate applies it from then and the strategy is shown it from then -- standing aside while halted, bidding at the limit up once the band is out -- and a backtest replaying what the session heard as a schedule takes the same decisions |
| `94_a_passive_market_maker_on_replayed_depth.py` | **A passive market maker on replayed depth** (v4.3, WS-17, ADR-0070): a seeded L2 feed written as a depth table and read through its declared columns, replayed into the run's book; a market maker quoting a lot at each best price from the book it reads, re-quoting only when the best prices move, inside an inventory limit; the same quotes judged with no queue model, price-time, pro rata, declared hidden liquidity and a declared fill probability |
| `95_hold_an_index_through_a_default_and_a_note_through_its_barrier.py` | **Hold an index through a default, and a note through its barrier** (v4.4, ADR-0083, LIM-014): protection on an index of five names, one record, marked weekly at its intrinsic value on each name's hazard curve; what each name's default would add (`jump_to_default`), read the week before one and compared with what it did to the mark; the auction's payment less the premium owed, and the next coupon a fifth smaller; a six-month note on the worse of two shares valued by seeded Monte Carlo under a stated correlation, its barrier read from each day's lowest price and touched on a day that closed above it, beside what the same note watched on closes would redeem; and the run's cash equal to the cent to the purchases and the payments |
| `96_value_and_margin_forwards_before_they_settle.py` | **Value and margin forwards before they settle** (v4.4, ADR-0084, ADR-0085, LIM-017): a million euros bought forward and a million dollars sold against the rupee, both to 30 September, each marked every day at the forward rate supplied; the first refused on an account that would have to pay for it; both dealt under a stated agreement, its initial and maintenance requirements, threshold, minimum transfer and rounding, every call equal to the one worked out from the prices alone, and the dealer's interest on what it holds; and the same two deals on an account short of cash, whose unpaid call offsets the least that restores the requirement, at a loss the other account recovers |
| `97_buy_through_the_displayed_book.py` | **Buy through the displayed book** (v4.4, ADR-0086, LIM-018): one order for 9,000 shares met by a seeded book of ten prices a side, under a fill at one price, a cap at the best size, an impact model and `BookWalkFill`, with each price the walk takes beside what was displayed there; the square-root impact coefficient the same book implies for orders of five sizes, no two alike; the order worked in six slices over thirty seconds, each held to what the ones before it left and the later books replaced; and a limit two cents above the best price, which takes 2,400 at once and rests with the remainder as a maker |
| `98_keep_a_place_in_the_queue_order_by_order.py` | **Keep a place in the queue, order by order** (v4.4, ADR-0087, LIM-018): a small price-time matching engine works a seeded script of 2,400 orders, cancels and sales, and publishes its order-by-order feed; a backtest on that feed bids for 1,000 at the best price from each of twelve moments, with no queue model, under `PriceTimeQueue` and under `MarketByOrderQueue`; and the engine works the script again with the bid in its book, which is the answer. The order-by-order run gives the engine's every fill, instant and size; the others are 16.4 and 2.0 seconds away on average, one always early and the other either way. The strategy reads each order that leaves ahead of it, and whether it was withdrawn or traded with (`event.record`, `context.market.feed_orders`, ADR-0100) |
| `99_construct_within_limits_on_size.py` | **Construct within limits on size** (v4.4, ADR-0088, LIM-002): from a held book toward the most diversified one, within three turnover limits and under a volatility cap, each less diversified than the last; a risk budget for one sector inside the same objective, checked against what the sector contributes; risk parity with three names short, sized by its gross exposure; the same budgets under a dollar-neutral mandate, `INFEASIBLE` as risk parity and answered by `NearestRiskParity` with its distance; and a long-short book nothing bounds, refused |
| `100_read_rates_as_their_documents_write_them.py` | **Read rates as their documents write them** (v4.4, ADR-0090, ADR-0091, LIM-015, LIM-016): par swaps on an overnight index paid two days late, on one averaged as federal funds are, and on a term index with its own deposit dates, each set solved into a curve as plain quotes and on its own terms, where the swaps are worth nothing; a payment-delay note compounded on the bond market's days, rounded to the hundred-thousandth of a point, cut off and paid at maturity, booked from rates as they were published and reconciled to the cent; the same note with one convention left out at a time, or refused without it; and a linker's deflation floor, new and seasoned, at three stated volatilities and with no model |
| `101_trade_on_a_feed_stamped_in_nanoseconds.py` | **Trade on a feed stamped in nanoseconds** (v4.4, ADR-0092, DAT-008): a future's and a share's books read from files stamped in nanoseconds, each stamp an `Instant`, and merged by time; the share bought at each of 120 rises of the future by an order that takes 600, 800, 1,000 or 1,200 ns under `LatencyPricing.POST_LATENCY_EVENT`, while the venue raises its offer 500 to 1,500 ns after the rise; the run on counts pays what the stamps say every time, and the same records as floats another price on 8 to 33 of the 120; a run saved at a counted instant and finished from the file with the identity of one that never stopped; and a run recorded in decimal seconds on a microsecond feed, migrated by `to_whole_nanoseconds` and carried on to the fills and book of one that counted from the start |
| `102_keep_a_strategys_settings_with_their_types.py` | **Keep a strategy's settings with their types** (v4.4, ADR-0093, LIM-004): one strategy given the same settings two ways; as JSON reads them back, each value another type and a set refused at capture; as a `TypedConfiguration`, saved after 14 of 30 records and finished by a process that reads the settings from the file, supplies the two classes they name and builds the strategy from them, to the `result_id` of the run that never stopped; a class not supplied, an edited file and a setting that is a function, each refused by name |
| `103_restart_a_live_session.py` | **Restart a live session** (v4.4, ADR-0094): a stand-in venue that outlives the session's process and keeps one order a handle; `advance(route=False)`, a save and `route_working_orders`, and a restart that sends the order again and finds the venue has it; a restart from a save made before the order was decided, `reconcile_snapshot` naming the order the venue holds and the session does not, taken up as it stands (two orders under one handle), on `LiveSession.resume(state, branch=...)`, and with no seed; the lost order's fill classified `INVALID` or `UNKNOWN_ORDER` and never booked, `live_health` saying so, and the position each session then records |
| `104_move_capital_by_a_regime.py` | **Move capital between strategies by a published regime** (v4.4, ADR-0096): a book of two members, `lab.with_allocator` naming a third that answers `on_observation` with `IntentKind.CAPITAL`; `StrategyCapitalSet` read from the allocation's log, each member's units checked to be nine tenths of the amount in force at the close before; nothing moved by the day a figure is for, only by the evening it was published; and the same run with no allocator, each instruction a `CapitalRefused` that says why |
| `105_keep_a_leveraged_book_from_a_margin_call.py` | **Keep a leveraged book from a margin call** (v4.4, ADR-0097): `MarginTerms(purchase_on_margin=True)` bought in four steps; `MarginCall` read from the risk log beside the fills it made and the resting order it withdrew, heard in `on_order`; and a strategy that reads `context.risk_view.account_margin` -- its equity, what it must keep, `deficit` and each holding's `unit_initial` -- and sells what a call would have, before one |
| `106_a_bracket_at_a_venue.py` | **A bracket at a venue** (v4.4, ADR-0098): `LiveSession.advance(reports=)` given a venue's `VenueEvent`s; `on_fill` and `on_order` hearing in the session what they heard in the backtest; a strategy's `IntentKind.CANCEL` sent by `route_working_orders`; a restart with a fill booked and not yet told; and a venue's refusal, with its words, acted on. |
| `107_a_target_and_a_stop_that_are_one_order.py` | **A target and a stop that are one decision** (v4.4, ADR-0099): `OrderTerms.limit(..., one_of="exit")` and `OrderTerms.stop(..., one_of="exit")` over daily bars; the reason `on_order` gives the one withdrawn; a long-only book that takes both; a set for each half of a position; and `IntentKind.AMEND` raising the stop of one set. |
| `108_three_strategies_that_make_one_decision.py` | **Three strategies that make one decision** (v4.5, ADR-0109): `IntentKind.PUBLISH` from `on_slice`, heard as a `Publication` in another's `on_observation` and answered with one of its own, so that a reading, a budget and an order are one instant; `IntentKind.WAKE` for ten minutes, firing between two records, and withdrawn by one of zero seconds from `on_fill`. |
| `109_close_an_arbitrage_by_converting.py` | **Close an arbitrage by converting** (v4.5, ADR-0111): `ConversionTerms` on a convertible bond and on a fund's units; `IntentKind.CONVERT` with a target of units held, and below zero of units to be made; a short covered by what is delivered; and a `ConversionRefused` read from the strategy runtime's events. |
| `110_an_option_when_oil_is_worth_less_than_nothing.py` | **An option when oil is worth less than nothing** (v4.5, ADR-0112): `implied_normal_volatility` from a lognormal price, and `normal_price` at strikes above and below zero; `OptionContract.allows_negative_prices`; an `OptionExpiry` at -37.63 on a deliverable whose economics allow it; `AveragePayoff` and a `PathPayoff` of the example's own under `monte_carlo_price`. |
| `111_swap_one_currency_for_another.py` | **Swap one currency for another** (v4.5, ADR-0113): `TwoLegSwapTerms` with `PrincipalExchange.INITIAL_AND_FINAL`, with and without an `FxReset`, under `value_two_leg_swap`; `rates_payments` placing interest and principal in two currencies; a `SwapTerms` with `StubPlacement.SHORT_FIRST` and a `StubRate` between two indices; and a swaption as `OptionTerms` on the swap's record struck at nothing. |
| `112_sell_variance_and_settle_at_what_was_realized.py` | **Sell variance and settle at what was realized** (v4.5, ADR-0114): `fair_variance` over an `SviParameters` smile; a `FORWARD` record on an `INDEX` of what is realized, its delivery price the strike; marks by `variance_swap_value` under a `VarianceConvention`; and a `ForwardDelivery` at `realized_variance`. |
| `113_pay_a_run_from_the_files_that_say_so.py` | **Pay a run from the files that say so** (v4.5, ADR-0116): `read_dated` with `DistributionColumns`, `SplitColumns` and `FxRateColumns`; `DatedInputs.rejected` by line; a `TimestampReading` of dates in New York and one in Tokyo; the records in a `RunSchedule` beside a `Funding` in yen; and each table's `citation` in `run_provenance(..., transforms=)`. |
| `114_train_a_network_file_it_and_trade_it.py` | **Train a network, file it and trade it** (v4.5, ADR-0115): `windowed` rows, `RecurrentNetwork` beside a `RidgeRegression`, `train_model` into a `MemoryArtifactStore`, `restore_model` from the `artifact_id`, and `ModelSignal(steps=2)` in a `Staged` strategy whose configuration declares the artifact. |

---

# Universal Data

Learn how AlphaLab transforms heterogeneous market data into canonical datasets.

Topics include

- CSV ingestion (`15_data_ingestion.py`)
- JSON ingestion, via `alphalab.api.ingest_rows` — a caller parses JSON with the
  standard library and hands the rows to the same pipeline a file takes
- Schema detection, and the ambiguities it refuses to resolve
- Column mapping through the one alias table
- Symbol normalization
- Timestamp normalization, with explicit timezones

---

# Research

Examples demonstrate

- Performance metrics
- Walk-forward analysis
- Bootstrap statistics
- Monte Carlo simulation
- Regime analysis, and regime detection from declared rules (`53_regime_detection.py`)
- Event studies anchored where news could first be traded (`50_event_driven_research.py`)
- Capacity estimation

---

# Portfolio Optimization

`06_portfolio_optimizer.py` (v1) shows the closed forms — equal weight, inverse
volatility, minimum variance and maximum Sharpe — with the post-hoc weight
constraints, exposure, rebalancing and the cost estimate (which includes the
spread since v3.8). Earlier versions of this page listed risk parity here; the
v1 surface never had it.

`56_portfolio_construction.py` (v3.8) shows constrained construction: minimum
variance, mean-variance, maximum diversification, risk parity with equal and
stated budgets, robust mean-variance, a factor-neutral and sector-capped
rebalance with gross, turnover and notional limits, an infeasible constraint set
named, and Black–Litterman. See *Advanced portfolio and risk (v3.8)* below.

`99_construct_within_limits_on_size.py` (v4.4) shows what depends on a book's
size: the most diversified book within a turnover limit and under a volatility
cap, a sector held to a risk budget, risk parity with shorts, and the dollar-neutral
book nearest budgets it cannot keep.

---

# Replay

Replay examples demonstrate deterministic historical simulation.

Topics include

- Event replay
- Historical execution
- Performance validation

---

# Market Data

No example calls a vendor, and AlphaLab ships no vendor client (ADR-0045).
`04_market_data.py` plays the part of a host application's provider: it
returns start-stamped one-minute bars from `request_history`, and AlphaLab
takes it from there.

Provider output arrives as a **wire record** (`alphalab.data.feed` — `float`
prices keyed by a provider symbol) and is lifted into the canonical domain model
by `alphalab.market.normalization` (`Decimal` prices keyed by a derived
`asset_id`). Those are two layers on opposite sides of one explicit conversion,
not two copies of one thing — see ADR-0011.

---

# The broker boundaries

`05_broker_connection.py` shows the two boundaries and which is which:

- `alphalab.broker` — **one** venue. `BrokerProtocol` is the canonical adapter
  contract; `PaperBroker` implements it (an adapter that reaches a real venue
  is the host application's — `tests/reference_adapter` shows one), and
  `runtime.broker_routing` and `LiveSession` speak it.
- `alphalab.brokers` — **many** venues and many accounts.
  `BrokerConnectorProtocol` routes over a `BrokerConnectorState`, which is why
  its queries take an `account_id` the single-venue boundary has no need of. Its
  domain values *are* the `alphalab.broker` types.

The named vendor adapters (Alpaca, Interactive Brokers, Zerodha) lived in
`alphalab.integrations` as canned-response stubs and were removed in v2.17; see
ADR-0034.

---

# Targets, lots and complete instants (`08`, `09`)

Two examples kept the names of packages that left the library in v3.11 —
`alphalab.studio` and `alphalab.workbench`, which held project management and
UI state (ADR-0046) — so that links to them still resolve. Both were rewritten
against the canonical path:

- `08_strategy_studio.py` — a rebalancer that states target **weights**
  (ledger FEA-001): each strategy's own position kept by allocation, lot sizes
  declared on the instrument, and rounding toward zero so a target is
  approached and never overshot.
- `09_workbench.py` — cross-sectional decisions on **complete instants**:
  slices deliver every record of an instant once (EXE-004), subscriptions decide
  what a strategy is dispatched (EXE-007), and a ranking never mixes two
  instants.

Projects, sessions, pipelines and dashboards are the host application's; the
reporting package's dashboard layouts went the same way in v3.12 (ADR-0047).

---

# Research and validation (v3.2)

Examples `17`–`24` cover the strategy research path added in v3.2. All eight
read the same committed panel, `examples/data/research_panel.csv`, so their
numbers are comparable with each other.

| # | Shows |
|---|---|
| 17 | Typed feature definitions, derived identity, warmup, missing-data policy, lineage, and the Feature Store seam |
| 18 | Ranking, three neutralizations, the information coefficient, decay, turnover, exposure |
| 19 | Forward returns across horizons, quantile profiles, monotonicity, regime conditioning |
| 20 | Walk-forward: train / validate / test / roll, and purging on both sides |
| 21 | Rolling, expanding, purged and embargoed cross-validation |
| 22 | Seeded robustness perturbations |
| 23 | Parameter sweeps, sensitivity, degradation, stability, multiple testing |
| 24 | The complete pipeline, ending in evidence and a promotion gate |
| 25 | Execution simulation: six cost roles, two settlements, a stated ordering |
| 26 | Capacity modelling: the binding constraint, and the sensitivities |
| 27 | Portfolio attribution: nine dimensions, reconciled, with availability reported |
| 28 | Risk decomposition: named VaR methods and contributions that sum |
| 29 | Portfolio stress testing: synthetic shocks, and historical scenarios as contracts |
| 30 | The scenario engine: one contract, many portfolio shapes |

Read them in order: each assumes the one before it.

---

# Global markets and multi-asset research (v3.4)

Examples `31`–`40` cover the market-convention and multi-asset surfaces added in
v3.4. Each declares its own calendars, conventions, prices and rates — AlphaLab
ships none of them — and none uses a random number generator, so each prints the
same figures on every machine and every run.

| # | Shows |
|---|---|
| 31 | Market conventions: tick size against tick value, lot grids, the multiplier applied once, quote against settlement currency |
| 32 | Four venues in four timezones: local days, overnight sessions, lunch breaks, daylight saving, and the settlement dates they produce |
| 33 | Contract chains, three roll rules producing three schedules, curve shape, and margin as a published figure |
| 34 | The four things a continuous series is built from, three adjustment methods, and a missing roll print refused |
| 35 | Chains, Greeks and the four things the model does not do; multipliers that are not 100; expiry as exercised, assigned, abandoned or worthless |
| 36 | The implied-volatility round trip, the five ways a quote has no answer, and a surface that reports every refusal |
| 37 | Quotation direction, cross rates through a named currency, covered-parity forwards, the look-ahead guard, and currency attribution |
| 38 | Two crypto venues that disagree about everything; funding accrual against the venue's mark; a 24/7 clock against 24/7 data |
| 39 | Bond cash flows, clean against dirty, the yield inversion, duration in years and convexity in years squared — and the boundary |
| 40 | Five asset classes, four venues, four currencies, one book: every seam checked |

`31`, `32` and `37` stand alone. `33`–`34` and `35`–`36` are pairs, and `40`
assumes `31`, `33` and `37`.

---

# Strategy execution and production intelligence (v3.5)

Examples `41`–`45` cover what happens after a strategy is deployed. `42`
ingests its own rows so the dataset assumption it records names bytes that
actually exist; `44` runs a real backtest and a real paper run through the same
canonical step; `45` reconciles a real backtest's execution state. The broker
states in `44` and `45` are deterministic fixtures in the files — none of the
five opens a connection, holds a credential or names a venue.

| # | Shows |
|---|---|
| 41 | The eight stages from research to archived, every refusal and its reason, a pause that returns to the stage it interrupted, and the progression checked against the registry's own stage rather than replacing it |
| 42 | What a strategy version needs to run **as it was researched**: dataset assumptions by derived identity, the risk limits the pre-trade gate enforces, broker capabilities with no vendor anywhere, a content digest that stops verifying when edited, and the coherence a single field cannot see |
| 43 | Seven health categories from **supplied** observations: at, past and before the threshold; a reconnecting adapter warning where a dead one breaches; and why a clean report with something unevaluated is `UNKNOWN` |
| 44 | A backtest, a paper run and a venue's records compared: declared alignment, stated tolerances, money per currency, a venue's unmeasured slippage staying missing, and three pairs so a divergence can be located |
| 45 | Fourteen mismatch classes between the book and the mirror: a lost fill, an order the venue never held, one nobody routed, a resized position, venue symbols joined through a supplied mapping, and a currency the account cannot speak about |

`41` assumes `12`. `42` assumes `15` and `41`. `43` assumes `42`. `44` assumes
`11`, `25` and `43`, and `45` assumes `05`, `11` and `44`.

---

# Strategy evaluation (v3.6)

Examples `46`–`49` make one strategy version evaluable by somebody who did not
write it — the evidence contracts an external research marketplace consumes,
with none of its logic in AlphaLab. All four evaluate the **same** strategy,
set up once in `examples/_strategy_evidence.py`: a parameter-driven strategy
registered in a real `StrategyClassRegistry`, and a dataset ingested from rows
written in the file with their own bytes recorded as its source. None opens a
connection, holds a credential, names a venue or reads the installed
environment to decide an identity.

| # | Shows |
|---|---|
| 46 | A strategy fingerprint over five defining inputs — code, dependencies (with a declared completeness), parameters, research configuration, engine — each changing the identity on its own; presentation that does not; a path naming a machine refused; and the same fingerprint from a second interpreter with another hash seed |
| 47 | A reproducibility manifest naming everything a result was made from; a rerun that reproduces it, one of other inputs -- another seed, or since v4.0 another simulator cost, which the record now names -- and one whose strategy traded parameters its declaration does not state, which diverges; an unseeded run refused; and a study with its absent seed stated |
| 48 | Eight certification properties from no evidence (all `NOT_ASSESSED`) to complete evidence (all earned), then `FAIL` and `INSUFFICIENT_EVIDENCE` each for a reason — with CPU and memory measured on the running machine and labelled so |
| 49 | One fingerprint across research, paper and two brokers declared as capabilities: every requirement satisfied, blocked, unverified or not applicable; a retuned deployment caught; and the same code filling the same way in two environments |

`46` assumes `12` and `42`. `47` assumes `16`, `24` and `46`. `48` assumes
`42`, `43`, `46` and `47`, and `49` assumes `11`, `42` and `46`.

---

# Point-in-time research and adaptive strategies (v3.7)

Examples `50`–`55` are about **when information became knowable** and what a
strategy that learns from it did with it. All six read one small world written
out in `examples/_point_in_time.py` — six names on New York's real sessions,
earnings releases, a daily news score and quarterly statements with a
restatement, each ingested with the bytes it stands for — and `54` and `55`
run one adaptive strategy set up once in `examples/_adaptive_evidence.py`.
None fetches anything, names a vendor, reads a clock or draws a random number;
every figure they print is the same on every machine.

| # | Shows |
|---|---|
| 50 | One canonical event record; occurred, knowable, in-effect and ingested instants kept apart; after-close and pre-market releases placed in the session they can first be traded; a delivery the feed never recorded ingested and never visible; an event study anchored at the first tradable session, excluded events named, and no p-value |
| 51 | Alternative data of any category with source identity, version and content digest; availability declared, derived by a stated rule, or unknown and never read; late-arriving data on the publication and ingestion clocks; revisions as vintages; lineage through restrictions; a wire record lifted only with its timestamp's meaning declared; and a knowledge frame joined to prices by a checked join |
| 52 | Statements by fiscal period, filing and availability; a date-only filing read at the next open; a restatement invisible until published with the original still readable; trailing twelve months, and its refusal for a balance; valuation and ratios with undefined figures explained; a look-ahead price refused; restatement bias by name; a point-in-time value factor |
| 53 | Regime rules as declared data with the caller's labels: threshold with persistence, trailing quantile, composite, a macro regime from point-in-time prints; transitions and durations; a detector resumed from its recorded state reproducing one pass; and a signal diagnostic conditioned on the regime |
| 54 | An adaptive strategy through the execution path, ending in exactly the state a research replay reaches; cadence that observes every bar and adapts every fifth; train-then-freeze; the learned state in the run snapshot, restored exactly, an edited checkpoint refused; and a fingerprint that names the starting state |
| 55 | Checkpoints every ten observations restored in a second interpreter with another hash seed and working directory, continued to the uninterrupted state; a late observation refused and reprocessed from the last checkpoint before it; replays assessed `REPRODUCED`, `INPUTS_DIFFER` and `DIVERGED`; and an adaptive backtest's manifest reproduced by a rerun |

`50` assumes `16` and `32`. `51` assumes `15` and `17`. `52` assumes `18` and
`51`. `53` assumes `17` and `19`. `54` assumes `11` and `46`, and `55` assumes
`13`, `47` and `54`.

---

# Advanced portfolio and risk (v3.8)

Examples `56`–`60` are about **several strategies in one portfolio**: what to
own, where the risk comes from, what the strategies share and how much capital
each gets. All five read one small world written out in
`examples/_portfolio_world.py` — eight instruments on three markets in dollars,
euros and yen, sixty daily returns measured in dollars from a written-out
integer recurrence, FX rates from a named desk, and three strategies whose books
are kept by the canonical accounting engine. `60` also fingerprints the strategy
`examples/_strategy_evidence.py` defines. None fetches anything, names a vendor
or reads a clock; every figure they print is the same on every machine.

| # | Shows |
|---|---|
| 56 | One risk model with its currency, period, source and definiteness; minimum variance, mean-variance, maximum diversification and risk parity over one constraint set, with binding constraints and risk shares; risk parity with stated budgets and a budget that does not add up refused; robust mean-variance over an ellipsoid and a box; a momentum-neutral, sector-capped rebalance with gross, turnover and notional limits; an infeasible set with its conflict named and no weights; Black–Litterman from an equilibrium prior and one view; and identities that ignore listing order |
| 57 | A three-currency book valued in dollars; a euro covariance refused for a dollar book; sectors from the instrument registry and countries from a file; risk along asset, strategy, sector, country and currency, each summing to the same volatility; exposure, capital and risk side by side; a budget of maxima, minima and targets judged with a stated tolerance; each currency's exposure in that currency; and a shrunk risk model recorded as derived |
| 58 | Three strategies' own accounting states in dollars, euros and yen; one book with an identity; every instrument aggregated with its owners, crossed and opposing positions visible; the book valued in dollars and reconciled to the cent; every conversion recorded; reporting in euros refused until a yen/euro cross is derived by name; valuations refused without rates or with a rate from after the valuation; and a strategy removed or replaced as a new book |
| 59 | Strategies correlated by returns with the basis stated, and returns in two currencies refused; overlap of holdings in the same and opposite directions; factor crowding from the factor library's panels; common exposures by instrument, currency and sector; capital concentration and shared pools |
| 60 | Accounts at two brokers in three currencies with reservations read from the ledger; weights from a risk-parity construction carried into a plan with its identity; every placement allocated in its account's currency and every account reconciled exactly; capital along five dimensions and limits on each; refusals, and `PRO_RATA` scaling that is stated; an account's allocation as its run's budget, admitting exactly the allocation; and a fingerprint naming the construction and the capital |

`56` assumes `06` and `28`. `57` assumes `28` and `56`. `58` assumes `14` and
`40`. `59` assumes `18` and `58`, and `60` assumes `11`, `46` and `56`.

---

# The execution contract (v3.9)

Examples `61`–`65` are about **how an order reaches a venue and what it cost**:
what a venue can do, what a venue's reports mean, how a parent order is worked
in children, where each child should go, and what the execution achieved. All
five read one small world written out in `examples/_execution_world.py` — one
instrument, three venues behind three adapters that are labels, a morning in
eight half-hour intervals with expected and printed volume, and a desk of two
strategies on the canonical execution path with routing left `EXTERNAL`. The
venue is `ScriptedVenue`, a deterministic stand-in at the external boundary:
every acknowledgement, fill, expiry, cancel and rejection reaches AlphaLab as a
normalized `VenueEvent`, the way an application's adapter would hand it over.
None fetches anything, names a vendor, holds a credential or reads a clock;
every figure they print is the same on every machine.

| # | Shows |
|---|---|
| 61 | Capabilities declared at the venue, market and account levels; SUPPORTED, UNSUPPORTED and UNDECLARED kept apart, and UNDECLARED never read as yes; short selling and fractional quantities derived from the order; a compatibility report per venue with every check's dimension, level and reason; one flat capability answered for a stated scope; contradictory declarations refused; identities that ignore listing order; and the v3.5 deployment record projected from the same declaration — refused where it would have to invent an answer |
| 62 | The canonical transition table and how a reported status is judged against a held one; one order's reports classified — a fill before its acknowledgement, the late acknowledgement, a redelivered fill, an amendment and its retry, a fill crossing a cancel, a refused cancel, a second cancel, a fill after the cancel landed and an event for an unknown order; positions, balances, a disconnect and a reconnect requiring a resync; fills out of order converging; a snapshot reconciliation that agrees, one that finds the contested fill, and one taken too early to compare; and the OMS refusing by the same table |
| 63 | TWAP straight and front-loaded and VWAP on a stated profile, apportioned by largest remainder; an incomplete profile refused, or planned on time and recorded as such; a VWAP worked with top-up releases that catch up an expired child; participation of observed volume with a withheld child, an unobserved interval and both end-of-window policies; slicing by size and by count; an iceberg-like tranche with its hidden remainder, cancelled with a crossing fill still counted; and identities in the research record |
| 64 | Each venue's quote, declaration, cost model and latency; a limit buy routed whole or split and re-priced; best quoted price with a tie broken by latency; a stale quote, an unprofiled venue quoting in euros, a look-ahead quote, a latency cap, a limit outside the touch and an undeclared short-sale capability, each explained; INFEASIBLE, PARTIAL and INSUFFICIENT_EVIDENCE told apart; decision identities that ignore listing order; and the policy in the research record |
| 65 | Two strategies netted into one parent under `EXTERNAL` routing; a VWAP working it; a capability refusal before anything is sent; each child routed and its venue reports applied to the mirror and settled on the parent, a partial expiry caught up and a redelivered fill booking nothing; a second order rejected by the venue and its reservation freed; the mirror reconciled against the venue's snapshot and the book against the mirror, children included, and a planted break found; implementation shortfall with delay, trading, explicit and opportunity components split between the strategies; slippage against three named references; fill quality; latency across two clocks; rejection rate and venue quality; a euro order's shortfall kept apart and converted only at a stated rate, sterling refused; and every identity reproduced by a rerun |

`61` assumes `05` and `42`. `62` assumes `05`, `45` and `61`. `63` assumes `25`,
`26` and `62`. `64` assumes `25` and `61`, and `65` assumes `45` and `61`–`64`.

---

# The capabilities finished before v4 (v3.13)

Examples `66`–`69` show what v3.13 implemented rather than leave for a later
major version: American options and a volatility term structure, the cheapest
split of an order with an urgency estimated from stated inputs, a run
re-executed from its manifest, and cron timers. Each builds its inputs in memory
— `68` reuses the strategy of `46`–`49` from `examples/_strategy_evidence.py` —
and none fetches anything or reads a clock.

| # | Shows |
|---|---|
| 66 | An American put on a Cox-Ross-Rubinstein lattice converging step by step to Hull's table, with its early-exercise premium over the European value; a call on which early exercise is worth nothing until a cash dividend falls just before expiry; Greeks from the lattice, and a lattice refused as too coarse to carry the rate; implied volatility inverted through the lattice an American quote was priced on, against the European formula that misreads the premium as volatility; volatility between two quoted expiries, linear in total variance, with an extrapolation and a calendar arbitrage refused |
| 67 | One order split across three venues by the greedy sweep and by the optimal split — a per-trade fee paid on a remainder, a venue filled past its marginal cost — and a cost whose marginal falls refused as one no split can be called optimal for; an Almgren–Chriss urgency estimated from risk aversion, volatility and impact; iceberg tranches drawn around the displayed size from a seed, varied, bounded and the same again on a rerun |
| 68 | A pip-compile lock read into the dependency manifest a fingerprint records, a hand-written file read as direct pins only, and a range refused; a backtest re-executed from its manifest and REPRODUCED; another cost INPUTS_DIFFER, since v4.0 records how the simulator was configured and not only its type; a strategy trading parameters its declaration does not state DIVERGED, located by the first paths at which the two records part; another dataset and another lock reported as INPUTS_DIFFER with nothing run; an altered manifest refused |
| 69 | A cron expression read on a stated zone's wall clock, and the same expression in another zone; the two day fields combined by Vixie cron's rule; a spring-forward gap skipped and a fall-back repeat fired once, the UTC instants beside them; expressions that never fire, step from a single value, use a shorthand or name an unknown zone, refused when written; a cron timer fired and rescheduled on the engine, fired once when the clock jumps past four of its instants, and timers that do not follow their schedule refused |

`66` assumes `36`. `67` assumes `63` and `64`. `68` assumes `47`, and `69`
assumes `32`.

---

# Building a strategy (v4.0)

`70_build_a_strategy.py` is the acceptance exercise of v4.0, kept as an example:
an outside developer's path through the public API from data to a reproduced
result. It assumes nothing; read it first if you are here to write a strategy.

| # | Shows |
|---|---|
| 70 | Two labelled synthetic series — a trend and a flat line — ingested under `REFUSE_EVERYTHING`; a moving-average crossover written against `StrategyProtocol` with its durable state declared through `StrategyStateProtocol`; the strategy started with `start_strategy` and given its context by `context_factory`; a backtest whose every fill, commission, cash balance and realized P&L is compared with arithmetic done by hand; the flat series producing no trade; the run stopped halfway, captured, restored and finished to the same `result_id` as a run never stopped; and five refusals — a fast window not shorter than the slow, a close that is not a number, a missing close, a negative close, and a continuation under another commission |

`docs/GETTING_STARTED.md` walks through it in five steps;
`tests/integration/test_strategy_building_end_to_end.py` holds it to its output.

# Pausing and resuming a replay (v4.1)

| # | Shows |
|---|---|
| 71 | Thirty labelled synthetic closes replayed through a crossover whose memory is its declared state; the replay paused after thirteen records, captured by `alphalab.backtesting.replay_snapshot` and kept in a `FileRunStateStore`; restored with the dataset and freshly built objects -- what a new process holds -- and resumed by `alphalab.api.resume_replay` to the uninterrupted replay's `result_id`; the same replay paused every five records, each time through a payload, to the same result; and three refusals -- another dataset, another commission, bytes altered in the store |

`docs/INTEGRATION.md` states the contract it exercises; the installed smoke test
runs it from every built wheel and sdist.

# Composing a strategy from heterogeneous inputs (v4.1.1)

| # | Shows |
|---|---|
| 72 | An equity on New York's sessions and an index future settled an hour later, ingested as two datasets and read as one (`combine_datasets`); posts scored for sentiment and a US CPI series, ingested with the column that says when each row became available and delivered to the strategy at that instant -- one post written on 8 April and collected on 22 April, March's figure revised on 24 April, May's published after the data ends, a post with no stated availability counted and never delivered, a repeated and an unreadable row rejected by line; `CompositeSignal`, written against the protocol, combining five-session momentum, decayed sentiment and the latest-known inflation vintage into an equity position and a futures hedge sized with the contract's declared multiplier, leaving the future alone the day its bar is missing; orders at the next open with a stated cost model and a 10% participation cap; twelve orders refused by the risk gate and reported; the result's manifest over the combined dataset and a fingerprint naming the information sets; the run reproduced, replayed, paused and resumed, and stored and continued to the same `result_id`; and the late values rewritten, with the first changed decision after they became knowable |

`docs/COMPOSING_STRATEGIES.md` explains the contracts it
uses; `tests/integration/test_multi_asset_composition.py` holds it to eleven
properties, including a leaking control that the same check catches. Nothing in
it says sentiment or inflation predicts returns: the prices are synthetic.

| # | Shows |
|---|---|
| 73 | A synthetic close series; `mom_5` and `z_10` defined once as `FeatureDefinition`s and computed by the study path; a ridge-regularized linear regression fitted on every sample whose next-session label was knowable before session 80, the sample whose label reaches across it purged; the same definitions evaluated by the strategy on the closes it has been shown, equal to the study's at all 111 instants; the coefficients as the strategy's declared parameters (so its fingerprint hashes them) and its state (restored exactly, refused if another model is built); orders from session 80 on; prices from the boundary on rewritten, changing neither the model nor any earlier decision; the run reproduced |

`tests/integration/test_model_on_the_execution_path.py` holds it.

# Evaluating an execution algorithm in a backtest (v4.1.1)

| # | Shows |
|---|---|
| 74 | One hour of synthetic minute bars with a U-shaped volume; one decision to buy 3,000 shares executed whole -- cut to a quarter of the next bar by the liquidity cap, the rest withdrawn -- and by TWAP, VWAP over a stated profile, participation at a tenth of printed volume, and an iceberg of 400, each child released at the bars, filled under the same cap and costed by spread, square-root impact and a commission per fill, and settled on one parent order; each run's implementation shortfall against the open; the TWAP replayed, paused with a child working, written to JSON and resumed to the same replay |

`tests/integration/test_execution_algorithm_example.py` holds it to its figures,
and `tests/integration/test_algorithms_on_the_historical_path.py` holds the
mechanism. The bars are synthetic and the profile a stated shape: nothing in it
says one algorithm is better than another in a real market.

# An option's whole life in a backtest (v4.1.1)

| # | Shows |
|---|---|
| 75 | A market declared by its calendar -- Europe/London's zone, weekday sessions, a holiday -- and every instant read from it: expiry at its close, a dividend at an ex-date's open. A researcher's strategy buys two American, physically settled calls when momentum first turns up, and a European, cash-settled put on an index; a stated policy exercises one call at the close before the ex-dividend date, so 100 shares are delivered against the strike and receive the dividend; at expiry the other call is exercised automatically and the put settles in cash against the index's value. A Bermudan style, exercise ending before trading, and a European put exercised early are refused. The run replayed, paused before the exercise, written to JSON and resumed |

`tests/integration/test_lifecycle_example.py` holds it figure for figure;
`tests/integration/test_option_lifecycle.py` and
`test_lifecycle_conventions.py` hold the mechanism and the conventions. The
prices are synthetic and the market is a stated one.

# A financed long-short book (v4.2.0)

| # | Shows |
|---|---|
| 76 | A pair -- 1,000 SHORTCO sold short, then 1,500 LONGCO bought on margin -- margined together by a declared scenario model: both 15% up or down, or apart by 5%, the worst loss floored at 4% of the gross, so the hedge needs 17,685.00 where the two legs alone need 107,450.00. The margin purchase spends its initial requirement and leaves a debit of 11,800.00, charged a day's interest by declared tiers on ACT/360; the short is sold only against borrow a lender declares and pays the lender's rate in force. LONGCO is halted for an hour: a bid placed in the halt rests, is withdrawn after it with `IntentKind.CANCEL` and re-quoted, and fills inside its price band. SHORTCO is merged into SHORTNEW one for two by its issuer, the short and its basis carried, one event saying why. The run replayed, paused after the sixth record, written to JSON and resumed |

`tests/integration/test_financed_book_example.py` holds it figure for figure;
`tests/integration/test_financing_and_borrow.py`, `test_portfolio_margin.py`,
`test_trading_controls.py`, `test_holding_exchanges.py` and
`test_v42_milestone_interactions.py` hold the mechanism. Every price, rate and
term is synthetic -- no broker's, lender's, venue's or issuer's.

# A short squeezed by its lender (phase 3)

| # | Shows |
|---|---|
| 77 | 1,000 LENDCO sold short against 1,000 a lender declares. At hour 2 the lender recalls all but 400, with a deadline of hour 3; at hour 3 the 600 beyond what is still lent is bought in -- each short strategy's own cover through allocation, risk and the OMS. The venue halts LENDCO from hour 3.5 to 5.5 and reopens it by auction, so the buy-in rests through the halt and crosses at hour 6's print of 104. A bid of 600 at 90, resting since hour 1, is trimmed to 300 with `IntentKind.AMEND`: reduced in place, its id and queue priority kept, and it takes no part in the auction its price does not reach. The day's borrow fee accrues at 20:30 UTC on the 400 still short at that hour's mark, and posts once. The run replayed, paused after the fifth record, written to JSON and resumed |

`tests/integration/test_squeezed_short_example.py` holds it figure for figure;
`test_borrow_recall.py`, `test_reopening_auctions.py`, `test_strategy_amends.py`,
`test_daily_accrual.py` and `test_phase3_interactions.py` hold the mechanism.
Every price, rate and term is synthetic.

---

# Additional engines

The engines added in v1.34.0–v2.0.0 had no example script of their own until
v4.3, which gave each one: machine learning `81` (S-07), reinforcement learning
`89` (S-08), deep learning `81`'s S-07 run with a PyTorch network in
`alphalab-models`' suite, and cloud research with cluster scheduling `91`. Each
has a guide: `docs/ML.md`, `docs/REINFORCEMENT_AND_DEEP_LEARNING.md` and
`docs/DISTRIBUTED.md`. The feature store, the experiment tracker and the model
registry appear where the lifecycle and research paths use them (`12`, `17`,
`41`, `42`).

The **factor library** did not have one either until v3.2, which gave it
examples `17` and `18`.

v3.3 added examples `25`–`30` for the institutional surfaces: the execution cost
contract, capacity, attribution, risk decomposition, stress testing and the
scenario engine. They build their data in memory and use no RNG, so each prints
the same figures on every machine.

v3.4 added `31`–`40` for the global-market surfaces, on the same terms. The
**conventions** package, added in that release, has examples `31` and `40`; the
**futures**, **options**, **crypto** and **macro** engines gained their first
dedicated examples there too, having been covered only by tests and benchmarks
since the v1 engine series.

v3.5 added `41`–`45` for the production surfaces, all inside
`alphalab.lifecycle`, which had one example (`12`) and now has six.

v3.6 added `46`–`49` for strategy evaluation, again all inside
`alphalab.lifecycle`, which now has ten.

v3.7 added `50`–`55` for point-in-time research and adaptive strategies. The
**alternative data** package, which had none, has four (`50`–`53`); the
**strategy** package's adaptive engine has two (`54`, `55`).

v3.8 added `56`–`60` for portfolio construction and risk. The
**portfolio optimizer**, which had one example (`06`), has two; `analytics`,
`portfolio` and `allocation` each gained examples for their v3.8 surfaces.

v3.9 added `61`–`65` for the universal execution contract. The **execution**
package's algorithms, routing and quality measurements have their first
examples (`63`–`65`), and the **broker** boundary, which had `05` and `45`, gains
two (`61`, `62`) for its capability model, normalized lifecycle, request
identities and snapshot reconciliation.

v3.13 added `66`–`69`. The **options** package, which had `36`, has two; the
**execution** package gains one for the optimal split, urgency estimation and
randomized tranches; **lifecycle** gains one for the rerun harness and the
lock-file reader; and the **scheduler**, which had none, has its first.

v4.0 added `70`, the first example written as a walk-through rather than a
demonstration of one capability; `README.md` and `docs/GETTING_STARTED.md` show
excerpts of it, and a test holds every excerpt to the file.

---

# Philosophy

Examples are intentionally concise.

They demonstrate recommended usage patterns rather than every available API.

They should remain synchronized with the public interfaces of AlphaLab.