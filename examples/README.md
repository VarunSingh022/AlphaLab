# AlphaLab Examples

One hundred and fourteen runnable scripts, each demonstrating one part of AlphaLab against
its real public API. Every one of them runs:

```bash
python examples/01_research.py
```

The automated test suite covers the same paths far more thoroughly under `tests/`,
and holds many of the later ones to their figures (`docs/EXAMPLES.md` names the
tests); all one hundred and fourteen are executed as a release gate, and a change
that breaks one is a change that breaks a documented API.

---

## The examples

| # | File | What it shows |
|---|------|---------------|
| 01 | `01_research.py` | The research engine: a payload in, an immutable `ResearchState` and a score out |
| 02 | `02_backtest.py` | **Your first backtest**: a CSV ingested into a versioned dataset and run through the canonical path, the strategy stating the position it wants (`TARGET_QUANTITY`) |
| 03 | `03_replay.py` | The replay cursor: sessions, chronological validation, replay metrics |
| 04 | `04_market_data.py` | A host provider's wire bars through a normalization policy into canonical bars and market state |
| 05 | `05_broker_connection.py` | The **two** broker boundaries — one venue (`BrokerProtocol`), or a registry of many (`BrokerConnectorProtocol`) |
| 06 | `06_portfolio_optimizer.py` | Portfolio construction, constraints, exposure and rebalancing |
| 07 | `07_universal_data.py` | The Universal Data Engine: ingestion, schema, quality, catalogue |
| 08 | `08_strategy_studio.py` | Rebalancing a three-name book to target weights; a lot size declared on the instrument, and rounding toward zero |
| 09 | `09_workbench.py` | Cross-sectional decisions on complete instants (`on_slice`), orders resting to the next bar, and a two-step rotation in a cash account |
| 10 | `10_complete_pipeline.py` | **Research to a traded book**: walk-forward optimization of a signal, Ledoit-Wolf construction with transaction costs and whole shares, out-of-sample trading, and benchmark-relative statistics |
| 11 | `11_unified_backtest.py` | **The integrated execution path**: dataset → intents → orders → fills → P&L → analytics, and replay parity against the same dataset |
| 12 | `12_model_lifecycle.py` | **The lifecycle path**: research candidate → experiment run → evidence → model version → strategy version → gated promotion → deployment → rollback, with governance |
| 13 | `13_durable_run_state.py` | Stopping a seeded run, storing it with `FileRunStateStore`, continuing it in a **separate interpreter**, and comparing byte-for-byte against a run that never stopped |
| 14 | `14_multi_currency_settlement.py` | An FX feed's three rules, a run settling **two** currencies, one reported figure with every rate that produced it, and the refusals |
| 15 | `15_data_ingestion.py` | **The v3.1 data path**: a deliberately broken CSV through schema detection, validation, an explicit cleaning policy, a quality report, and out the other side as a canonical dataset with a derived, immutable version |
| 16 | `16_research_from_dataset.py` | Research access by dataset version, point-in-time selection, and a backtest whose result names the **exact bytes** it was measured on |
| 17 | `17_feature_engineering.py` | **The v3.2 feature framework**: typed definitions that default nothing, derived identity, trailing windows and the warmup each costs, missing data skipped or refused but never filled, lineage back to the dataset version, and the Feature Store seam |
| 18 | `18_factor_research.py` | Cross-sectional ranking with a stated tie method, three neutralizations that are **not** interchangeable, the information coefficient with its sample counts, decay across horizons, turnover under a named convention, and exposure by sector |
| 19 | `19_signal_diagnostics.py` | Forward-return analysis across five horizons, the quantile profile an IC alone hides, monotonicity as distinct from spread, and diagnostics conditioned on a volatility regime the example defines itself |
| 20 | `20_walk_forward_validation.py` | Train / validate / test / roll, rolling against expanding, exact fold boundaries printed and checked, purging on **both** sides, and a configuration that genuinely cannot be validated |
| 21 | `21_time_series_cross_validation.py` | Four schemes side by side; why an embargo only bites on a blocked fold; purging read off the actual series rather than subtracted from dates; and the refusals that keep each scheme's name true |
| 22 | `22_robustness_testing.py` | Parameter, data and signal perturbation, missing data by deletion, execution delay, a cost charged against turnover rather than against every return, block bootstrap and independent Monte Carlo paths — every one seeded |
| 23 | `23_overfitting_diagnostics.py` | A nine-window sweep that counts every trial, a cliff against a plateau at the same best score, out-of-sample degradation, period and symbol stability, and the Bonferroni threshold — with no score anywhere |
| 24 | `24_strategy_research_pipeline.py` | The complete research pipeline, ending in evidence and a promotion gate |
| 25 | `25_execution_simulation.py` | The six execution cost roles, the two settlements, and the stated ordering |
| 26 | `26_capacity_modelling.py` | Capacity as a liquidity question: what binds, and what moves the answer |
| 27 | `27_portfolio_attribution.py` | Nine attribution dimensions, reconciliation, and reporting what is unavailable |
| 28 | `28_risk_decomposition.py` | Three VaR methods, the Euler decomposition, and samples that refuse |
| 29 | `29_portfolio_stress_testing.py` | Synthetic and historical scenarios — and why 2008 ships as a contract |
| 30 | `30_scenario_engine.py` | One scenario contract applied to five different books |
| 31 | `31_global_market_conventions.py` | **The v3.4 convention authority**: three markets declared side by side, a tick *size* against a tick *value*, a tiered grid, rounding as a stated direction, a partial lot refused rather than rounded, the multiplier applied once, and quote against settlement currency |
| 32 | `32_exchange_calendars_and_sessions.py` | Four venues in four timezones disagreeing about one instant; an overnight session belonging to the day it opened; a lunch break as two windows and one envelope; daylight saving moving the UTC instant while the wall clock holds; and the settlement dates each venue's own trading days produce |
| 33 | `33_futures_contracts_and_rolls.py` | A contract chain and the three ways it refuses an incoherent one; three roll rules producing three schedules from one chain; which contract was front; contango, backwardation and the humped curve the endpoints get wrong; annualized roll yield; and margin as a published figure refused when it post-dates the research instant |
| 34 | `34_continuous_futures_research.py` | The four separate things a continuous series is built from, the segments and the real prints at each roll, three adjustment methods producing three series that agree on the newest bar, reproducibility, and a missing roll print refused rather than interpolated |
| 35 | `35_options_chains_and_greeks.py` | A chain by expiry, type and strike; Greeks beside the four things the model does not do; multipliers that are not 100 and payoffs that scale with them; net premium and net Greeks across legs that keep their direction; and expiry as exercised, assigned, abandoned or worthless with cash and underlying units as two signed quantities |
| 36 | `36_implied_volatility_surface.py` | The inversion round-tripping the volatility it was priced at; the **five** ways a quoted price has no implied volatility, each refused; a surface built from a chain that reports every refusal with its reason; the smile at one expiry; and a term structure that interpolates across none |
| 37 | `37_fx_research.py` | Quotation direction carried rather than inferred; a cross derived only through a **named** currency; covered-parity forwards with both deposit rates and the day count required; carry against forward points; the look-ahead guard in both directions of time; and currency attribution as an identity with no residual |
| 38 | `38_crypto_perpetuals_and_funding.py` | Two venues that disagree about funding interval, fees, price source and minimum size; funding instants following a venue's own anchor; accrual against the venue's mark with a missing mark refused; maker rebates in the same sign convention as funding; and a 24/7 clock measured against 24/7 data |
| 39 | `39_fixed_income_foundation.py` | Cash flows generated backwards from maturity; clean, dirty and accrued as three numbers with the identity checked; the yield inversion and the prices it refuses; duration in years against convexity in years squared; discount factors under a **named** compounding; and the boundary, stated |
| 40 | `40_multi_asset_portfolio.py` | Five asset classes, four venues, four currencies and one book: sessions read locally, the multiplier applied once, notional in the quote currency, settlement converted with a recorded rate, and the return split into what the assets did and what the currencies did |
| 41 | `41_strategy_lifecycle_progression.py` | **The v3.5 progression**: the eight stages from research to live money, every refusal and the reason for it, a pause that returns to the stage it interrupted, and the progression checked against the registry's own stage rather than replacing it |
| 42 | `42_deployment_specification.py` | What a strategy version needs to run **as it was researched**: dataset assumptions by derived identity, the risk limits the pre-trade gate enforces, capital, broker capabilities with no vendor anywhere, a content digest that stops verifying when edited, and the coherence a single field cannot see |
| 43 | `43_runtime_health.py` | Seven health categories from **supplied** observations: thresholds at, past and before the budget; a reconnecting adapter that warns against a dead one that breaches; and why a clean report with something unevaluated is `UNKNOWN` rather than `HEALTHY` |
| 44 | `44_expected_paper_live_comparison.py` | A backtest, a paper run and a venue's own records compared: declared alignment, stated tolerances, money per currency, a venue's unmeasured slippage staying **missing** instead of becoming zero, and three pairs so a divergence can be located |
| 45 | `45_broker_reconciliation.py` | AlphaLab's execution state against a normalized broker state: a lost fill, an order the venue never held, one nobody routed, a resized position, venue symbols joined through a supplied mapping, and a currency the account cannot speak about — unreconciled, not agreed |
| 46 | `46_strategy_fingerprints.py` | **The v3.6 fingerprint**: five defining inputs each changing the identity on its own, mapping order and name spelling that do not, a dependency record whose completeness is declared rather than assumed, and the same identity from a second interpreter with a different hash seed |
| 47 | `47_reproducible_research_artifacts.py` | What exact inputs produced this result: a manifest whose every identity is read from its owner, a rerun that reproduces, one of other inputs (another seed, or another simulator cost, recorded since v4.0), one that diverges because the strategy traded parameters its declaration does not state, an unseeded run refused, and a research study with its absent seed stated |
| 48 | `48_strategy_certification.py` | Eight machine-verifiable properties with four statuses and no score: evidence observed rather than asserted, leverage and drawdown read as the pre-trade gate reads them, resource figures that say how and where they were measured, and what each assessment does not establish |
| 49 | `49_strategy_portability.py` | One fingerprint across research, paper and two brokers declared as capabilities: eight requirements each satisfied, blocked, unverified or not applicable, a blocker named rather than worked around, and a deployment that quietly retunes the strategy caught |
| 50 | `50_event_driven_research.py` | **The v3.7 event model**: one canonical record for any release, four instants kept apart (occurred, knowable, in effect, ingested), where a release falls in the trading day, a feed that never recorded its delivery ingested and never visible, and an event study anchored at the first session the news could be traded — excluded events named, no p-value |
| 51 | `51_alternative_data_provenance.py` | Alternative data of any category with a source identity, a version and the exact bytes: availability declared, derived by a stated rule or honestly unknown, late-arriving data on two clocks, revisions read as vintages, lineage through restrictions, and a knowledge frame joined to prices by a checked join before an IC is measured |
| 52 | `52_fundamental_research.py` | Statements as they were knowable: a date-only filing read at the next open, a restatement invisible until published with the original still readable, trailing twelve months refused for a balance, valuation and ratios with every undefined figure explained, a look-ahead price refused, and a point-in-time value factor |
| 53 | `53_regime_detection.py` | Regimes from declared rules with the caller's labels: a threshold with persistence, a trailing quantile that reads only the past, composites, a macro regime from point-in-time prints, a detector resumed from its recorded state reproducing one pass exactly, and a diagnostic conditioned on the regime |
| 54 | `54_adaptive_strategy.py` | An adaptive strategy on the execution path: a learning rule of four pure functions, the backtest ending in exactly the state a research replay reaches, cadence and freezing, the learned state in the run snapshot restored exactly and an edit refused, and a fingerprint naming the starting state |
| 55 | `55_reproducible_adaptive_replay.py` | Checkpoints restored in a second interpreter and continued to the uninterrupted state, a late observation refused and reprocessed from the last checkpoint before it, replays assessed as reproduced, of other inputs or diverged, and an adaptive backtest's manifest reproduced by a rerun |
| 56 | `56_portfolio_construction.py` | **The v3.8 construction path**: one stated risk model; minimum variance, mean-variance, maximum diversification, risk parity (equal and stated budgets) and robust mean-variance over the same constraints; a momentum-neutral, sector-capped rebalance with gross, turnover and notional limits; an infeasible set with its conflict named; Black–Litterman; identities that ignore listing order |
| 57 | `57_risk_budgeting.py` | A three-currency book's risk along asset, strategy, sector (from the instrument registry), country and currency, each adding up to the same volatility; a budget judged with a stated tolerance; a euro covariance refused for a dollar book; a shrunk risk model recorded as derived |
| 58 | `58_multi_strategy_portfolio.py` | Three strategies' own books in dollars, euros and yen as one book: every holding with its owners, crossed and opposing positions visible, valued in dollars and reconciled to the cent, every conversion recorded; euros refused until a cross is derived by name; valuations refused without rates or with a rate from the future |
| 59 | `59_cross_strategy_risk.py` | Strategies correlated by returns with the basis stated, and mixed currencies refused; overlap of holdings; factor crowding from the factor library's panels; common exposures by instrument, currency and sector; capital concentration and shared pools |
| 60 | `60_capital_allocation.py` | Capital across strategies, markets, two brokers, three accounts and three currencies: weights from a risk-parity construction, every account reconciled exactly, limits on five dimensions, refusals and stated `PRO_RATA` scaling, the allocation becoming a run's budget, and a fingerprint naming the construction and the capital |
| 61 | `61_broker_capability_model.py` | **The v3.9 execution contract**: three adapters' capabilities declared at the venue, market and account level where each is true; SUPPORTED, UNSUPPORTED and UNDECLARED kept apart; what an order needs derived from the order; a report per venue with every check's level and reason; contradictory declarations refused; identities that ignore listing order; the v3.5 deployment record projected from the same declaration, and refused where it would have to invent an answer |
| 62 | `62_normalized_execution_lifecycle.py` | One transition table read by the OMS and the venue boundary; every venue report classified once — applied, duplicate, stale, conflict, unknown order or invalid — through a fill before its acknowledgement, an amendment, a fill crossing a cancel, a refused cancel and a fill after the cancel landed; cancels and amendments with identities so a retry is never a second request; fills out of order converging; a reconnect and the snapshot reconciliation it demands |
| 63 | `63_execution_algorithms.py` | TWAP and VWAP as one construction with a stated urgency and whole increments by largest remainder; an incomplete volume profile refused or replaced by time and recorded; a schedule worked with top-up releases that catch up an expired child; participation of observed volume with minimum and maximum children and a stated end-of-window rule; slicing and an iceberg-like tranche; strategies carried by every child; identities in the research record |
| 64 | `64_smart_routing.py` | A route chosen from supplied venue evidence — quote, declared capabilities, cost model, latency — with every venue judged and explained; lowest all-in cost against best quoted price; one venue, a re-priced split and a partial route only where allowed; stale, look-ahead and foreign-currency quotes, a latency cap, a limit and an undeclared capability; INFEASIBLE kept apart from INSUFFICIENT_EVIDENCE; decision identities that ignore listing order |
| 65 | `65_execution_analytics.py` | **The whole contract end to end**: two strategies netted into one parent, worked by a VWAP, each child capability-checked and sent, every venue report normalized and settled on the parent; the mirror reconciled against the venue and the book against the mirror; implementation shortfall with its components split between the strategies, slippage against three named references, fill quality, latency across two clocks, rejection rate and venue quality; two currencies converted only at a stated rate; every identity reproduced by a rerun |
| 66 | `66_american_options.py` | **American options on a lattice**: a put converging step by step to Hull's table and its early-exercise premium; a call on which early exercise is worth nothing until a cash dividend; Greeks from the lattice and a lattice too coarse to carry the rate refused; implied volatility through the lattice an American quote was priced on; volatility between expiries linear in total variance, with a calendar arbitrage refused |
| 67 | `67_optimal_split_and_urgency.py` | The greedy sweep against the optimal split of one order across three venues — a fee paid on a remainder, a venue filled past its marginal cost — and a falling marginal cost refused; an Almgren–Chriss urgency estimated from stated inputs; iceberg tranches varied from a seed and reproduced on a rerun |
| 68 | `68_rerun_from_a_manifest.py` | A lock file read into the dependency manifest a fingerprint records; a backtest re-executed from its manifest: REPRODUCED; another cost INPUTS_DIFFER, the simulator's configuration now recorded; a strategy trading parameters its declaration does not state DIVERGED, with the first paths where the records part; another dataset or lock INPUTS_DIFFER with nothing run |
| 69 | `69_cron_timers.py` | Cron expressions on a stated zone's wall clock: the day-field rule, a spring-forward gap and a fall-back repeat with their UTC instants, refusals when written, and a cron timer fired and rescheduled on the engine |
| 70 | `70_build_a_strategy.py` | **Build your first strategy** (v4.0): labelled synthetic closes ingested under a refusing policy, a moving-average crossover written against the strategy protocol and started with `start_strategy`, every fill and the cash checked against arithmetic done by hand, a flat series that never trades, a run stopped halfway and continued to a byte-identical result, and five refusals |
| 71 | `71_pause_and_resume_a_replay.py` | **Pause a replay, keep it, resume it** (v4.1): a replay paused between two records, captured and kept in a file store, restored with freshly built objects as a new process would, and resumed to the same `result_id` as the uninterrupted replay; paused every five records through a payload each time, to the same result; another dataset, another commission and bytes altered in the store each refused |
| 72 | `72_compose_a_multi_asset_strategy.py` | **Compose a multi-asset strategy** (v4.1.1 acceptance scenario): an equity and an index future from two vendor files read as one combined dataset; social-media posts and a CPI series with a revision, each delivered when it became available -- a post collected two weeks late, a revision, a release after the data, an undated post, a repeated and an unreadable row; a researcher-written strategy combining momentum, sentiment and inflation into a position and a futures hedge, at the next open, with costs and a refusing risk gate; its manifest; the same run replayed, paused and resumed, and stored and continued; and a counterfactual showing nothing moves before the late values were knowable |
| 73 | `73_train_and_trade_a_model.py` | **Train a model on the past and trade it forward** (v4.1.1): two features defined once and computed by the study path; a linear model fitted only on samples whose label was knowable before a boundary; the same definitions evaluated inside the strategy, equal to the study's at every instant; the fitted coefficients as the strategy's declared parameters and state; trading from the boundary on; a counterfactual on every later price that changes neither the model nor an earlier decision |
| 74 | `74_evaluate_an_execution_algorithm.py` | **Evaluate an execution algorithm in a backtest** (v4.1.1): one decision executed whole and by TWAP, VWAP, participation and iceberg over the same minute bars; every child through the run's liquidity cap, spread, impact and commission, settled on one parent order; implementation shortfall for each; the replay paused with a child working and resumed from JSON |
| 75 | `75_exercise_assign_and_deliver.py` | **Exercise, assign and deliver** (v4.1.1): an option's whole life on a declared market's calendar -- an American physical call exercised early before a dividend, a European cash-settled index put settled at expiry, the shares delivered against the strike, refusals, and the run replayed and resumed |
| 76 | `76_a_financed_long_short_book.py` | **A financed long-short book** (v4.2.0): a pair margined together by declared scenarios, a margin purchase's debit charged tiered interest, a short on a lender's declared borrow and fee, a halt and a price band on the venue, the short carried through a merger, and the run replayed and resumed |
| 77 | `77_a_short_squeezed_by_its_lender.py` | **A short squeezed by its lender** (phase 3): a lender's recall bought in after its deadline, the buy-in resting through a halt and crossing at the reopening auction, a bid amended in place, a day's borrow fee accrued and posted once, and the run replayed and resumed |
| 78 | `78_a_tender_split_between_holders.py` | **A tender split between holders** (phase 4): holders of one position electing apart, a prorated cash alternative, a record instant, and the issuer's delayed then corrected payment, reconciled from the ledger |
| 79 | `79_bid_into_a_reopening_auction.py` | **Bid into a reopening auction** (phase 5): the venue's published book and indications shown to a strategy as published, a withdrawal among them, a bid above the indicated price, the uncross computed from the book, and the venue conditions the result states |
| 80 | `80_a_ledgered_sweep.py` | **A ledgered sweep** (v4.3): the research assistant's candidates run as trials in spawned workers that refuse the network, every trial counted with its failures, a resume that runs nothing, one record reproduced in a fresh interpreter, the tracker citing the experiment, and the lockbox read once |
| 81 | `81_search_train_and_trade_a_model.py` | **Search, train and trade a model by its artifact** (v4.3, S-07): triple-barrier meta-labels beside point-in-time features, successive halving over purged cross-validated backtests with every configuration a counted trial, the lockbox read once, and the chosen model filed by its bytes, traded by its artifact id and restored byte for byte -- another artifact being another run's inputs |
| 82 | `82_research_execution_across_venues.py` | **Research execution across venues** (v4.3, S-09): a TWAP of limit children, taking or waiting in a queue, at two declared venues and routed between them by each venue's own costs, commissions attributed per venue and implementation shortfall measured; latency-priced fills; a two-venue run reconciled venue by venue (GR-4) |
| 83 | `83_rebalance_a_factor_neutral_book.py` | **Rebalance a factor-neutral book for ten years** (v4.3, S-01's construction, M9's exit gate): a construction rule backtested as a strategy -- the most expected return a value-neutral, sector-capped book holds within a CVaR limit, rebalanced monthly to lot-rounded targets, run as an experiment of two limits, every rebalance certified or recorded as refused and reconciled to the book |
| 84 | `84_carry_a_book_of_fx_forwards.py` | **Carry a book of FX forwards** (v4.3, S-05): a dollar account holding Australian and New Zealand dollars a month forward, each forward rolled as a swap, every deal booked as the two currencies it exchanges and pending to a value date counted over both calendars |
| 85 | `85_trade_a_duration_neutral_curve_book.py` | **Trade a duration-neutral curve book** (v4.3, S-06): a two-year note against a ten-year payer swap on curves bootstrapped every week under a named interpolation, each marked off its own curve and its payments booked from fixings as published |
| 86 | `86_trade_a_global_futures_trend_and_carry.py` | **Trade a global futures trend and carry book** (v4.3, S-03): an index future in New York, London and Tokyo on calendars read from a venues pack, each continuous series an identified transform of its chain, roll rule, adjustment and calendar |
| 87 | `87_delta_hedge_an_options_book_on_fitted_surfaces.py` | **Delta-hedge an options book on fitted surfaces** (v4.3, S-04): straddles sold monthly and hedged daily off SVI slices, each fit an estimate recording every choice, the surface checked for butterfly and calendar arbitrage |
| 88 | `88_construct_a_currency_hedged_book_across_markets.py` | **Construct a currency-hedged book across markets** (v4.3, S-14): equities in three markets, a note and a future constructed monthly at minimum variance in dollars, each foreign price converted by a stated spot pair, the hedges held as deals |
| 89 | `89_train_select_and_evaluate_a_reinforcement_learning_agent.py` | **Train, select and evaluate a reinforcement-learning agent** (v4.3, S-08): an agent trained on 2015-2020 episodes under a declared run, every evaluated policy a counted trial, the selection reported on 2021 and the 2022-2023 lockbox read once |
| 90 | `90_stress_a_strategy_and_read_it_by_regime.py` | **Stress a strategy, and read it by regime** (v4.3, S-10's stress stage): a twelve-scenario stress family run through the ledger and reproduced byte for byte, and the book read by regimes a hidden Markov model estimates from the market |
| 91 | `91_run_trials_anywhere_one_record.py` | **Run the trials anywhere, leave one record** (v4.3): example 80's sweep run in this process, in spawned workers and on a research cluster under two scheduler policies, each leaving the same experiment record |
| 92 | `92_an_unanticipated_idea_in_a_lab_session.py` | **An unanticipated idea in a lab session** (v4.3, S-12): a signal no part of AlphaLab anticipates, composed into a strategy and run through `alphalab.lab` in a session of at most 60 lines -- a declared configuration, four counted trials, the family assessed, the lockbox read once and refused a second time, and an export |
| 93 | `93_a_live_session_told_of_a_halt_and_a_band.py` | **A live session told of a halt and a band** (v4.3, S-10's live leg, FUT-044): announcements delivered as they arrive -- a halt, its end, a new band -- each applied by the order gate and shown to the strategy from when it was heard, and what the session heard replayed to the same decisions |
| 94 | `94_a_passive_market_maker_on_replayed_depth.py` | **A passive market maker on replayed depth** (v4.3, WS-17, ADR-0070): an L2 feed read from a depth table through its declared columns and replayed into the run's book; a market maker quoting a lot at each best price from the book it reads, re-quoting only when the best prices move and holding its inventory inside a limit; the same quotes judged with no queue model, price-time, pro rata, declared hidden liquidity and a declared fill probability -- how much filled is the queue model's answer |
| 95 | `95_hold_an_index_through_a_default_and_a_note_through_its_barrier.py` | **Hold an index through a default, and a note through its barrier** (v4.4, ADR-0083): protection on five names marked weekly on each name's curve, what a default would add read the week before one and compared with what it did, its auction paid and the index going on with four names; and a worst-of note whose barrier, watched on every price traded, is touched on a day that closed above it |
| 96 | `96_value_and_margin_forwards_before_they_settle.py` | **Value and margin forwards before they settle** (v4.4, ADR-0084, ADR-0085): a euro forward and a rupee NDF to one date, marked every day at supplied forward rates and dealt under a dealer's margin agreement, each call worked out by hand; the same two deals on an account with the cash for its calls, and on one that is closed out |
| 97 | `97_buy_through_the_displayed_book.py` | **Buy through the displayed book** (v4.4, ADR-0086): 9,000 shares bought from a book that shows 500 to 2,700 at each price -- filled at one price, capped at the best size, charged by an impact model, and taken price after price; the impact coefficient the book implies for five order sizes; the same shares in six slices, each finding what the ones before it left; and a limit order that takes what is within its limit and rests, every figure worked out again from the feed |
| 98 | `98_keep_a_place_in_the_queue_order_by_order.py` | **Keep a place in the queue, order by order** (v4.4, ADR-0087): a bid for 1,000 shares joins the best price of a seeded venue at twelve moments and waits, filled with no queue model, by displayed sizes and order by order; the venue then works the same messages with the bid in its book, and the order-by-order run gives its every fill, while the strategy counts who left ahead of it (ADR-0100) |
| 99 | `99_construct_within_limits_on_size.py` | **Construct within limits on size** (v4.4, ADR-0088): the most diversified book within turnover limits of 60%, 30% and 15% and under a volatility cap; one sector held to a risk budget on its own volatility, which its contribution never passes; equal risk from eight names with three short; the dollar-neutral book nearest those budgets, with how far it is; and a book nothing bounds, refused |
| 100 | `100_read_rates_as_their_documents_write_them.py` | **Read rates as their documents write them** (v4.4, ADR-0090, ADR-0091): three sets of par swaps, an overnight index paid late, one averaged and a term index on its own dates, each solved as a plain quote and as the swap it is, and what a swap booked on its own terms is worth on either curve; a payment-delay note held to maturity, its four coupons worked out one calendar day at a time and agreed to the cent, and what each of its conventions is worth; and an inflation-linked bond's deflation floor at three stated volatilities, left out when none is |
| 101 | `101_trade_on_a_feed_stamped_in_nanoseconds.py` | **Trade on a feed stamped in nanoseconds** (v4.4, ADR-0092): two venues' files read to the nanosecond and merged into one order; a share bought each time a future rises, by an order that takes 600 to 1,200 nanoseconds, against a venue that raises its offer half a microsecond to a microsecond and a half after; every purchase worked out from the stamps, met by the run that counts them and missed by the one on decimal seconds in up to 33 of 120; a run saved and finished from its file; and an older run in decimal seconds migrated and carried on |
| 102 | `102_keep_a_strategys_settings_with_their_types.py` | **Keep a strategy's settings with their types** (v4.4, ADR-0093): a strategy whose class declares no type for its settings, given decimals, a table keyed by whole numbers, a set of dates, an enum member and a dataclass; what a saved run makes of them given plainly, down to a quiet day that no longer is one; the same given as a `TypedConfiguration`, saved part way and finished by a process that has only the file, builds the strategy from the settings in it and comes to the same `result_id`; and what is refused |
| 103 | `103_restart_a_live_session.py` | **Restart a live session** (v4.4, ADR-0094): what an order is called at its venue; a session saved between deciding and sending, whose restart sends the same order under the same handle to a venue that holds one; the same session saved before deciding, whose restart gives another share's order the lost one's handle when it is taken up as if nothing had happened, and one no order ever had when it is taken up on a branch; the venue's fill of the lost order a break each time, booked nowhere; and the same with no seed, where the question does not arise |
| 104 | `104_move_capital_by_a_regime.py` | **Move capital between strategies by a published regime** (v4.4, ADR-0096): two strategies each holding nine tenths of whatever capital they have, and a third that trades nothing and divides it by a figure a statistics office publishes; each move as the run recorded it, what the members held before and after, checked against their capital; a figure for day 20 that moves nothing until day 31, when it came out; and the same book with no allocator named, its six instructions refused on the record |
| 105 | `105_keep_a_leveraged_book_from_a_margin_call.py` | **Keep a leveraged book from a margin call** (v4.4, ADR-0097): the same 180 shares bought on half their value in four steps, each on what the last lends, by two strategies that differ only in whether they read `context.risk_view.account_margin`; one is called as the share falls by half, the order that was to take its profit withdrawn and 87 sold for it, and the other sells sooner by the same arithmetic and never is |
| 106 | `106_a_bracket_at_a_venue.py` | **A bracket at a venue** (v4.4, ADR-0098): one strategy, an entry with a target and a stop behind it, traded in a backtest and then in a live session at a stand-in venue, and told the same in both; its cancels sent there and confirmed; the session saved between a fill and its telling, and told of it once; and a stop the venue refuses, on which the strategy closes what it could not protect |
| 107 | `107_a_target_and_a_stop_that_are_one_order.py` | **A target and a stop that are one decision** (v4.4, ADR-0099): the same bracket over a day that reaches both prices, as two orders and as `one_of` the same thing; which of them trades when the day opens beyond one; the same in a long-only account; and half at a time, the stop raised once the first target has traded |
| 108 | `108_three_strategies_that_make_one_decision.py` | **Three strategies that make one decision** (v4.5, ADR-0109): one says whether the market is calm, one how many shares may be held and one buys them, each hearing the one before in the instant the price is known; and an order given ten minutes by a timer its strategy asks for, and withdraws when it is filled |
| 109 | `109_close_an_arbitrage_by_converting.py` | **Close an arbitrage by converting** (v4.5, ADR-0111): a convertible bond bought, its shares sold short, and one turned into the other for the same gain wherever the shares have gone; a fund's units made of their basket to deliver against a short of them; and a request the terms do not allow, which moves nothing |
| 110 | `110_an_option_when_oil_is_worth_less_than_nothing.py` | **An option when oil is worth less than nothing** (v4.5, ADR-0112): a lognormal model and a normal one that agree at the money and nowhere else, down to a strike of -10 only one of them can state; a put struck at 5 held through a backtest to its expiry at -37.63; and an average and a payoff written in the example, each priced by simulation |
| 111 | `111_swap_one_currency_for_another.py` | **Swap one currency for another** (v4.5, ADR-0113): five years of euros against dollars, worth nothing at the spot rate and 15 on every 100 after the euro has moved, unless the dollar side is set again each quarter; six months of one held through a backtest, its principal and its interest booked in each currency; and a right to receive a fixed rate exercised into a swap whose first period is a short one |
| 112 | `112_sell_variance_and_settle_at_what_was_realized.py` | **Sell variance and settle at what was realized** (v4.5, ADR-0114): what a whole smile implies beside its volatility at the money; a hundred thousand of it sold for a quarter as a forward on what is realized, marked each week and settled at the variance the index had; and the same quarter with one day down 12% |
| 113 | `113_pay_a_run_from_the_files_that_say_so.py` | **Pay a run from the files that say so** (v4.5, ADR-0116): a dividend file with an unknown share, an amount that is no number and a row given twice, each refused by its line; a thousand shares split and paid a dividend on the day the file says, and another thousand paid theirs in whole yen; and the version of each file, cited by the run it paid |
| 114 | `114_train_a_network_file_it_and_trade_it.py` | **Train a network, file it and trade it** (v4.5, ADR-0115): a pattern in two days' moves that a ridge calls no better than a coin and a recurrent network calls nine times in ten, on days neither saw; the network filed by its bytes, restored from its name and saying the same; and traded over those days by a strategy that keeps the same window |

## Reading order

`01`–`10` date from v1.0.0 and exercise the **standalone** engine APIs, which is
the gentler introduction. `11`–`14` drive the wired paths and are where the
architecture actually shows:

- start at **11** for the execution path,
- **12** for the lifecycle path and how it joins the first,
- **13** for durability,
- **14** for money,
- **15** for where data comes from, and **16** for how it reaches a run.

`15` and `16` are the v3.1 pair and read best together: `15` ends with a dataset
version, and `16` starts from one and carries it into a `BacktestResult`.

`17`–`24` are the v3.2 sequence and are meant to be read in order, each building
on the last:

- **17** is the feature framework, and the one to read first.
- **18** adds the cross-section: ranking, neutralization, IC, decay, turnover,
  exposure.
- **19** asks whether the signal predicts anything, and at what horizon.
- **20** and **21** are validation — walk-forward, then cross-validation. Read
  20 first: 21 assumes purging is already familiar.
- **22** perturbs, **23** looks for overfitting, and **24** runs the whole thing
  once as a single reproducible study ending in evidence.

All eight ingest the **same** committed panel, so their numbers are directly
comparable with each other.

`46`–`49` are the v3.6 sequence and read in order: **46** gives the strategy an
identity, **47** records what one of its results was made from, **48** states
what is verifiably true of it, and **49** asks where it can run unchanged. Each
uses the identities the one before it produced.

`50`–`55` are the v3.7 sequence. **50** and **51** are the foundation — what an
event and an external observation are, and when each became knowable — and are
best read first. **52** applies the same rules to financial statements, **53**
detects regimes over any of it, and **54** and **55** are a pair: **54** builds
an adaptive strategy and runs it, **55** stops, moves, corrects and reruns it.

`56`–`60` are the v3.8 sequence and read in order: **56** constructs portfolios
from one stated risk model, **57** asks where a multi-strategy book's risk comes
from, **58** is that book — three strategies' own books valued as one across
three currencies — **59** compares the strategies with each other, and **60**
divides capital between them and hands each run its budget.

`61`–`65` are the v3.9 sequence and read in order: **61** states what a venue
can do, **62** what a venue's reports mean, **63** how a parent order is worked
in children, **64** where each one should go, and **65** runs all of it end to
end — strategy, order, algorithm, capability check, normalized venue reports,
reconciliation — before measuring what the execution cost. Read **65** last: it
is the one that shows the pieces are one contract.

`66`–`69` are v3.13's and stand alone: **66** after `36`, **67** after `63` and
`64`, **68** after `47`, and **69** after `32`. Each shows a capability v3.13
implemented rather than leave for a later major version.

`70` is v4.0's and is the one to read **first** if you are here to write a
strategy: it builds one from data to a reproduced result through the public API
alone, with every number checked by hand, and `docs/GETTING_STARTED.md` walks
through it step by step.

`71` is v4.1's: read it after `70` and `13` if a long replay must survive a pause
or a restart (ledger FUT-001).

`05_broker_connection.py` was rewritten in v2.17 against the canonical broker
boundary, having used `alphalab.integrations` until that package was removed
(ADR-0034).

---

## Datasets

`01`–`10` are supported by the small synthetic CSV files in `examples/data/`;
`02`, `07`, `08` and `10` read them directly. `11`–`14` build their own in-memory
data and use none of them. `15` reads `messy_ohlcv.csv`, which is broken on
purpose, and `16` reads `sample_ohlcv.csv`.

`17`–`24` all read `research_panel.csv` — ten names over two hundred daily
sessions, with weekends absent so the series is genuinely unevenly spaced — and
ingest it through the shared helper in `examples/_research_panel.py`. That
helper exists so the eight examples are about research rather than about
repeating eight lines of ingestion configuration; it fetches nothing and names
one file with one stated cleaning policy.

`25`–`30` build their own deterministic, hand-written data in memory and read no
file at all. That is deliberate: an execution cost, a capacity ceiling, an
attribution reconciliation and a scenario are all statements about numbers the
example states outright, so the reader can check the arithmetic rather than
trust a CSV. None of them uses a random number generator, so each prints the
same figures on every machine and every run.

`31`–`40` build their own data too, and go further: each **declares its own
calendars, conventions, venue specifications and FX rates**, because AlphaLab
ships none of them. A calendar in example 32 is a calendar that example 32
wrote; the one holiday it uses to move a settlement date is declared three lines
above the line that uses it. That is not a limitation of the examples — it is
the boundary the library draws, made visible.

`41`–`45` follow the same rule for the production side. `42` ingests its own
rows so the dataset assumption it records names bytes that actually exist;
`43`'s observations are readings the file states outright, because AlphaLab
observes nothing on its own; and the broker states in `44` and `45` are
deterministic fixtures standing in for whatever an application's adapter
produces. None of the five opens a connection, holds a credential or names a
venue.

`46`–`49` evaluate one strategy, set up once in `examples/_strategy_evidence.py`
for the reason `_research_panel.py` exists: so four examples are about
fingerprints, manifests, certification and portability rather than about
repeating setup. The strategy is registered in a real `StrategyClassRegistry`
and reads its sizes from its declared parameters, so the parameters a
fingerprint hashes are the ones that drive its orders; its dataset is ingested
from rows written in the file, with those rows' bytes recorded as the source so
its derived version names them. `47` also reads the committed research panel for
its study. Example 48's CPU and memory figures are measured on the machine that
runs it and are labelled `MEASURED` with that machine's description — every
other number in the four is deterministic.

`50`–`55` share one small world, written out in `examples/_point_in_time.py`:
six names trading on New York's real sessions in spring 2024 (with the Good
Friday holiday declared by the example), bars stamped at the 16:00 close, and
the external information around them — earnings releases, a daily news score,
quarterly statements and a restatement — as the rows a vendor file would hold,
each ingested with the bytes it stands for. Nothing is fetched and no vendor is
named. `54` and `55` run one adaptive strategy, set up once in
`examples/_adaptive_evidence.py` so the rerun in `55` builds exactly the
strategy `54` built. `55` writes its checkpoints to a temporary directory it
removes, and starts one second interpreter. Every figure the six print is
deterministic.

`56`–`60` share one small world, written out in `examples/_portfolio_world.py`:
eight instruments on three markets — New York in dollars, Frankfurt in euros,
Tokyo in yen — with sectors registered in an instrument registry from a named
source and countries from a second named file; sixty daily returns per
instrument **measured in dollars**, produced by a Park–Miller integer recurrence
written out in the file so every figure is the same on every machine; FX rates
from a named desk, with inverse directions derived and marked as derived; and
three strategies whose books are kept by the canonical accounting engine.
Instruments are identified by ticker for legible tables, except in `57`, which
reads sectors from the registry by canonical `asset_id` and says where it
re-keys. `60` also fingerprints the strategy `_strategy_evidence.py` defines.
Nothing is fetched and no vendor is named.

`61`–`65` share one small world, written out in `examples/_execution_world.py`:
one instrument listed in New York in dollars; three venues reached through three
adapters labelled `adapter-north`, `adapter-south` and `adapter-east`, each with a
capability declaration, a cost model of the v3.3 kind and a latency; one morning
in eight half-hour intervals with the volume a desk's profile expects, the
volume the tape printed (one half hour's print lost, and `None` rather than
zero) and the midpoint at each interval's start; and a desk of two strategies on
the canonical execution path with routing left `EXTERNAL`. The venue itself is
`ScriptedVenue`, a deterministic stand-in at the external boundary that records
a submission and does nothing else on its own: every acknowledgement, fill,
expiry, cancel and rejection is handed to AlphaLab as a normalized event, as an
application's adapter would. `65`'s second-currency order has its fills written
out in the file. Nothing is fetched, no clock is read, no vendor is named and no
credential exists; every figure the five print is deterministic.

See `examples/data/README.md` for what each dataset contains.

---

## What the examples are not

They demonstrate recommended usage patterns rather than every available API, and
they are deliberately concise. They are not performance benchmarks — those are in
`benchmarks/` — and the datasets are not suitable for research or production
trading.
