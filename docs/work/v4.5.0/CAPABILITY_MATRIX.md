# What the engine can do for a researcher anywhere

Rendered by `docs/audit/scripts/programme_v45.py` from `capabilities.json` beside it; never
edited by hand.

What a researcher anywhere may need of the engine, how it stood when phase 1 ended, and how
it stands now. *Verified* means a test named here holds it. A capability of the engine is not
a claim about a market: the calendar, the rates, the fees and the prices are supplied, and
each region is only as supported as the rows it needs.

| Status | How many |
| --- | --- |
| Implemented and verified | 64 |
| Partially implemented | 27 |
| Missing | 23 |
| External data or configuration | 1 |
| External provider or venue | 2 |
| Intentionally excluded | 1 |
| Future architecture | 3 |

## Market structure

|  | Capability | When phase 1 ended | Now | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| C001 | Venue sessions with breaks, half days, overnight sessions and holidays, in the venue's own zone | Implemented and verified | Implemented and verified | `tests/integration/test_day_order_sessions.py`, `tests/integration/test_venues_from_packs.py` | The calendar itself is the researcher's to supply |
| C002 | A trading week or session hours that change during a run | Missing | Missing | -- | One weekly pattern a calendar; each changed date could be listed by hand (V45-F08) |
| C003 | Opening and closing auctions | Implemented and verified | Implemented and verified | `tests/integration/test_order_terms.py` | OPG and CLS orders at the session's own prices |
| C004 | Volatility and reopening auctions, computed from a published book | Implemented and verified | Implemented and verified | `tests/integration/test_computed_auctions.py`, `tests/integration/test_reopening_auctions.py` | -- |
| C005 | Trading halts, by instrument or venue, declared or announced during a run | Implemented and verified | Implemented and verified | `tests/integration/test_trading_controls.py`, `tests/integration/test_live_controls.py` | -- |
| C006 | Daily price limits and collars, as prices, percentages or amounts around a reference | Implemented and verified | Implemented and verified | `tests/integration/test_reference_bands.py`, `tests/integration/test_trading_controls.py` | Japan's yen amounts are stated band by band |
| C007 | A market locked at its limit, where one side cannot trade | Missing | Missing | -- | A buy fills at a locked upper limit (V45-F11) |
| C008 | Tick grids by price band | Implemented and verified | Implemented and verified | `tests/integration/test_tick_grid.py` | RTS 11's liquidity band is the researcher's to look up |
| C009 | Tick, lot, settlement and margin that change during a run | Missing | Missing | -- | -- (V45-F08) |
| C010 | Lots and minimum quantities | Implemented and verified | Implemented and verified | `tests/integration/test_instrument_economics.py` | -- |
| C011 | Selling an odd remainder where the venue takes it whole | Missing | Missing | -- | -- (V45-F04) |
| C012 | A ban on selling what was bought the same day | Missing | Missing | -- | -- (V45-F05) |
| C013 | A ban on short selling, from a date | Implemented and verified | Implemented and verified | `tests/integration/test_borrow_recall.py` | Borrow of nothing from the date: a short held stays, a new one is refused |
| C014 | A short sale's price test | Missing | Missing | -- | -- (V45-F26) |
| C015 | Market, limit, stop and stop-limit orders for the day, until cancelled, until a date, immediate or whole | Implemented and verified | Implemented and verified | `tests/integration/test_order_terms.py` | -- |
| C016 | Orders that are alternatives, brackets, amendments and cancels | Implemented and verified | Implemented and verified | `tests/integration/test_orders_that_are_alternatives.py`, `tests/integration/test_strategy_amends.py` | -- |
| C017 | Pegged, trailing and iceberg orders | Implemented and verified | Implemented and verified | `tests/integration/test_algorithms_on_the_historical_path.py` | Icebergs as an algorithm; pegged and trailing as strategy logic (docs/MICROSTRUCTURE.md) |
| C018 | Several venues for one run, each with its costs, and routing between them | Partially implemented | Partially implemented | `tests/integration/test_execution_research_end_to_end.py` | The router compares a unit's concession with a contract's commission (V45-F03) |
| C019 | Order books, level by level and order by order, and a place in the queue | Implemented and verified | Implemented and verified | `tests/integration/test_depth_backtest.py`, `tests/integration/test_orders_queue_among_recorded_ones.py` | -- |
| C020 | Quotation in a hundredth of the currency | Partially implemented | Partially implemented | `tests/integration/test_instrument_economics.py` | Cash and value are right with a multiplier of 0.01; proportional costs are not (V45-F01) |
| C021 | Prices at or below zero | Partially implemented | Partially implemented | `tests/integration/test_instrument_economics.py` | Booked exactly; a proportional fee stops the run (V45-F02) |

## Settlement and accounting

|  | Capability | When phase 1 ended | Now | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| C022 | Settlement in trading or calendar days, by the venue's calendar, unsettled proceeds kept out of buying power | Implemented and verified | Implemented and verified | `tests/integration/test_settlement_date_accounting.py` | -- |
| C023 | Several settlement currencies, each to its own minor unit, converted at supplied and dated rates | Implemented and verified | Implemented and verified | `tests/regression/test_accounting_matches_an_independent_ledger.py`, `tests/integration/test_live_currencies.py` | -- |
| C024 | Splits and stock dividends, resting orders withdrawn | Implemented and verified | Implemented and verified | `tests/integration/test_scheduled_inputs.py` | -- |
| C025 | Cash dividends to whoever holds on the ex-date | Implemented and verified | Implemented and verified | `tests/integration/test_scheduled_inputs.py` | -- |
| C026 | A dividend paid after its ex-date, and tax withheld from it | Missing | Missing | -- | -- (V45-F09) |
| C027 | Rights, spin-offs, mergers, tenders and elections, with prorating, late payment and correction | Implemented and verified | Implemented and verified | `tests/integration/test_holding_exchanges.py`, `tests/integration/test_elective_exchanges.py`, `tests/integration/test_payment_amendments.py` | A rights issue composes from a spin-off of an option and its exercise |
| C028 | Contract expiry, cash and physical delivery | Implemented and verified | Implemented and verified | `tests/integration/test_contract_expiry.py`, `tests/integration/test_option_lifecycle.py` | -- |
| C029 | Exercise and assignment, early, at expiry and by a strategy | Implemented and verified | Implemented and verified | `tests/integration/test_strategy_directed_exercise.py`, `tests/integration/test_option_lifecycle.py` | -- |
| C030 | Variation margin in cash at each mark | Implemented and verified | Implemented and verified | `tests/integration/test_contracts_booking.py` | For contracts worth a multiple of their price |
| C031 | Contracts whose value is not a multiple of their price | Missing | Missing | -- | -- (V45-F12) |
| C032 | Initial and maintenance margin, scenario margin with offsets, calls and forced sales | Implemented and verified | Implemented and verified | `tests/integration/test_margin_and_liquidation.py`, `tests/integration/test_portfolio_margin.py` | -- |
| C033 | Collateral haircuts; interest on cash by tiers and day count, daily or by period | Implemented and verified | Implemented and verified | `tests/integration/test_financing_and_borrow.py`, `tests/integration/test_daily_accrual.py` | -- |
| C034 | Borrow by date, its fee, recall, buy-in and allocation between strategies | Implemented and verified | Implemented and verified | `tests/integration/test_borrow_recall.py`, `tests/integration/test_buy_in_premiums_and_located_borrow.py` | -- |
| C035 | Transaction taxes by side | Partially implemented | Partially implemented | `tests/unit/execution/test_costs.py` | One rate for the run, on price times quantity (V45-F01, V45-F07) |
| C036 | Commissions per share, by value and per order, with minimum and maximum | Partially implemented | Partially implemented | `tests/unit/execution/test_costs.py` | By fill, never by order (V45-F06) |
| C037 | Fees that change by date, round their own way, or are charged on other fees | Missing | Missing | -- | -- (V45-F07) |
| C038 | Lots relieved by average cost, FIFO, LIFO, highest, lowest and Section 104 | Implemented and verified | Implemented and verified | `tests/unit/portfolio/test_lot_relief.py` | -- |
| C039 | Tax due on gains | Future architecture | Future architecture | -- | FC-07 |

## Instruments

|  | Capability | When phase 1 ended | Now | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| C040 | Equities, ETFs and funds dealt at net asset value | Implemented and verified | Implemented and verified | `tests/integration/test_funds_and_etfs.py` | -- |
| C041 | Depositary receipts, exchanged for the shares they stand for | Partially implemented | Partially implemented | -- | Held and traded as shares; the exchange can be scheduled and not chosen (V45-F32) |
| C042 | ETF creation and redemption | Missing | Missing | -- | The basket exists as an exchange; the right to make it does not (V45-F32) |
| C043 | Listed futures and their rolls, continuous series with an identity | Implemented and verified | Implemented and verified | `tests/integration/test_futures_trend_end_to_end.py`, `tests/integration/test_futures_trend_end_to_end.py` | -- |
| C044 | A continuous series through a negative price | Partially implemented | Partially implemented | -- | Additive adjustment is right; ratio adjustment returns nonsense (V45-F18) |
| C045 | Options on shares, indices and futures: American, European and Bermudan, physical and cash | Implemented and verified | Implemented and verified | `tests/integration/test_options_book_end_to_end.py`, `tests/integration/test_advanced_contract_terms.py` | -- |
| C046 | Implied volatility, surfaces, SVI, SABR, local volatility and Heston | Implemented and verified | Implemented and verified | `tests/integration/test_volatility_surfaces.py` | -- |
| C047 | Options where the underlying may be negative; normal volatility | Missing | Missing | -- | -- (V45-F21) |
| C048 | Barrier options by simulation; other path-dependent payoffs | Partially implemented | Partially implemented | -- | Barriers only; a payoff of the researcher's is refused (V45-F22) |
| C049 | Variance contracts | Missing | Missing | -- | Held at a supplied price (V45-F34) |
| C050 | Government and corporate bonds, floaters and linkers | Partially implemented | Partially implemented | `tests/integration/test_bonds_on_the_path.py`, `tests/integration/test_rates_booking.py` | A short first coupon is wrong (V45-F17) |
| C051 | Bills, deposits and repos | Implemented and verified | Implemented and verified | `tests/integration/test_rates_booking.py` | -- |
| C052 | Fixed-floating swaps, FRAs and overnight swaps, with payment lags and conventions | Implemented and verified | Implemented and verified | `tests/integration/test_rates_end_to_end.py`, `tests/integration/test_overnight_booking.py` | -- |
| C053 | Basis, cross-currency and amortising swaps | Missing | Missing | -- | -- (V45-F19) |
| C054 | Broken first and last periods | Missing | Missing | -- | -- (V45-F20) |
| C055 | Caps, floors and swaptions | Missing | Missing | -- | -- (V45-F33) |
| C056 | Credit default swaps, single name and index, and total return swaps | Implemented and verified | Implemented and verified | `tests/integration/test_index_reset_and_barrier_booking.py` | -- |
| C057 | Convertible bonds | Partially implemented | Partially implemented | -- | Bond and exchange exist; the holder's choice does not (V45-F32) |
| C058 | Structured notes on one name or a basket, with coupons, calls and barriers | Implemented and verified | Implemented and verified | `tests/integration/test_index_and_barrier_note_end_to_end.py` | -- |
| C059 | Securities loans marked daily | Implemented and verified | Implemented and verified | `tests/integration/test_index_reset_and_barrier_booking.py` | -- |
| C060 | Spot currency, forwards, swaps and non-deliverable forwards, on a line or on margin | Implemented and verified | Implemented and verified | `tests/integration/test_fx_carry_end_to_end.py`, `tests/integration/test_ndf_settlement.py`, `tests/integration/test_fx_margin_in_a_run.py` | -- |
| C061 | Commodity and other forwards by declared terms | Implemented and verified | Implemented and verified | `tests/integration/test_forward_delivery.py` | -- |
| C062 | Spreads traded as one order | Partially implemented | Partially implemented | `tests/integration/test_package_intents.py` | At the market only (V45-F25) |
| C063 | Spot crypto and linear perpetuals with funding | Partially implemented | Partially implemented | `tests/integration/test_strategy_families_in_markets.py` | Eight-decimal quantities are cut at six (V45-F23) |
| C064 | Coin-margined futures and perpetuals | Missing | Missing | -- | -- (V45-F12) |
| C065 | Pools and automated market makers | Intentionally excluded | Intentionally excluded | -- | FC-01 |

## Research and reference data

|  | Capability | When phase 1 ended | Now | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| C066 | Bars, quotes and trades from files, with an identity, quality and lineage | Implemented and verified | Implemented and verified | `tests/regression/test_dataset_provenance_and_immutability.py` | -- |
| C067 | Dividends, splits, borrow, rates and other dated events from files, with the same evidence | Missing | Missing | -- | -- (V45-F29) |
| C068 | Fundamentals, filings and alternative data as known at each instant, with restatements | Implemented and verified | Implemented and verified | `tests/integration/test_event_driven_alt_data.py`, `tests/integration/test_external_information.py` | -- |
| C069 | Macroeconomic releases with revisions and surprises | Implemented and verified | Implemented and verified | `tests/unit/test_api_macro_lift.py` | -- |
| C070 | Index and universe membership as it was known, and a review of a run for survivorship | Implemented and verified | Implemented and verified | `tests/integration/test_survivorship_is_caught.py` | -- |
| C071 | Delistings, with what the holder received | Implemented and verified | Implemented and verified | `tests/integration/test_delisting_settles_held_positions.py` | -- |
| C072 | Renamed and reused symbols | Implemented and verified | Implemented and verified | `tests/regression/test_dated_aliases.py` | -- |
| C073 | Curves bootstrapped from quotes; discount and projection curves | Implemented and verified | Implemented and verified | `tests/unit/rates/test_bootstrap.py` | -- |
| C074 | History before 1970 | Missing | Missing | -- | -- (V45-F24) |
| C075 | Prices, holidays, rates, taxes and fees themselves | External data or configuration | External data or configuration | -- | None is shipped (BDY-013); each is supplied with its source |
| C076 | A vendor's or an exchange's feed | External provider or venue | External provider or venue | -- | A host implements MarketDataProvider or StreamingSource's connection (ADR-0046) |

## Strategies

|  | Capability | When phase 1 ended | Now | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| C077 | A strategy of any kind, with no list of kinds | Implemented and verified | Implemented and verified | `tests/integration/test_multi_asset_composition.py`, `tests/integration/test_strategy_building_end_to_end.py` | -- |
| C078 | Decisions on each record, each complete instant, each observation and each timer | Implemented and verified | Implemented and verified | `tests/integration/test_slices.py`, `tests/integration/test_scheduled_inputs.py`, `tests/integration/test_external_information.py` | -- |
| C079 | Typed settings that survive a restart | Implemented and verified | Implemented and verified | `tests/regression/test_durable_run_continuation.py` | -- |
| C080 | State that survives a checkpoint, declared by the strategy | Implemented and verified | Implemented and verified | `tests/regression/test_durable_run_state_cross_process.py` | -- |
| C081 | Several strategies in one account, netted and attributed | Implemented and verified | Implemented and verified | `tests/integration/test_strategy_ensembles.py` | -- |
| C082 | Capital divided between strategies during a run | Implemented and verified | Implemented and verified | `tests/integration/test_capital_divided_during_a_run.py` | -- |
| C083 | One strategy's output read by another | Missing | Missing | -- | -- (V45-F13) |
| C084 | A timer a strategy asks for during the run | Missing | Missing | -- | -- (V45-F14) |
| C085 | Learning during a run, replayed exactly | Implemented and verified | Implemented and verified | `tests/unit/strategy/test_adaptive.py` | -- |
| C086 | Strategy-directed exercise, election, amendment and cancel | Implemented and verified | Implemented and verified | `tests/integration/test_strategy_directed_exercise.py`, `tests/integration/test_strategy_amends.py` | -- |
| C087 | Limits stated for one instrument | Missing | Missing | -- | A classification limit can hold one label's gross (V45-F27) |

## Models, search and evidence

|  | Capability | When phase 1 ended | Now | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| C088 | Factors, panels, neutralisation, information coefficients, Fama-MacBeth | Implemented and verified | Implemented and verified | `tests/integration/test_factor_research_feeds_the_rebalancer.py` | -- |
| C089 | Unit roots, cointegration, ARMA, GARCH, state space, regimes | Implemented and verified | Implemented and verified | `tests/regression/test_econometrics_values_are_pinned.py` | -- |
| C090 | Machine learning from point-in-time panels to a traded model | Implemented and verified | Implemented and verified | `tests/integration/test_supervised_research_end_to_end.py` | -- |
| C091 | The core's networks, trained, filed and traded | Missing | Missing | -- | PyTorch through an optional distribution does all three (V45-F16) |
| C092 | Reinforcement learning over episodes of a dataset | Implemented and verified | Implemented and verified | `tests/integration/test_reinforcement_research_end_to_end.py` | -- |
| C093 | Construction with risk, factor, turnover, group and scenario limits, certified | Implemented and verified | Implemented and verified | `tests/integration/test_rebalancing_end_to_end.py` | Exact cardinality: FC-03 |
| C094 | Every trial counted; selection judged against the whole search; a lockbox read once | Implemented and verified | Implemented and verified | `tests/integration/test_trial_ledger.py`, `tests/integration/test_selection_aware_promotion.py` | -- |
| C095 | Walk-forward, purged and combinatorial validation over backtests | Implemented and verified | Implemented and verified | `tests/integration/test_cv_and_cpcv_over_backtests.py`, `tests/integration/test_walk_forward_over_backtests.py` | -- |
| C096 | Stress of a backtest's inputs, and its returns read by regime | Implemented and verified | Implemented and verified | `tests/integration/test_stress_families_end_to_end.py` | -- |
| C097 | Simulation of a payoff of the researcher's own | Missing | Missing | -- | -- (V45-F22) |

## Execution research

|  | Capability | When phase 1 ended | Now | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| C098 | Fills capped by what an event showed | Partially implemented | Partially implemented | `tests/unit/execution/test_fill_policy.py` | Each order takes the cap again (V45-F10) |
| C099 | Spread, slippage, linear and square-root impact | Implemented and verified | Implemented and verified | `tests/unit/execution/test_costs.py` | -- |
| C100 | TWAP, VWAP, participation, slices and icebergs, on history | Implemented and verified | Implemented and verified | `tests/integration/test_algorithms_on_the_historical_path.py` | -- |
| C101 | Shortfall, slippage, venue quality and capacity | Partially implemented | Partially implemented | `tests/unit/execution/test_execution_quality.py`, `tests/unit/execution/test_capacity.py` | Right for shares; wrong by the multiplier for contracts (V45-F03) |
| C102 | A market that reacts to the run | Future architecture | Future architecture | -- | FC-04 |

## Running, saving and going live

|  | Capability | When phase 1 ended | Now | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| C103 | One strategy through backtest, replay, paper and live, deciding alike | Implemented and verified | Implemented and verified | `tests/regression/test_environment_parity.py`, `tests/integration/test_timed_inputs_on_every_driver.py` | -- |
| C104 | A run stopped, saved, restored and finished to the same bytes | Implemented and verified | Implemented and verified | `tests/regression/test_durable_run_continuation.py`, `tests/regression/test_checkpoints.py` | -- |
| C105 | Payloads of earlier releases read, or refused with the reason | Implemented and verified | Implemented and verified | `tests/regression/test_checkpoints.py` | The release certificate's REP-3 |
| C106 | Reconciliation of orders, fills and positions with a venue | Implemented and verified | Implemented and verified | `tests/regression/test_broker_reconciliation.py` | -- |
| C107 | A paper venue whose own books agree with the portfolio's | Partially implemented | Partially implemented | `tests/integration/test_paper_and_live_sessions.py` | For shares (V45-F30) |
| C108 | A broker's connection and credentials | External provider or venue | External provider or venue | -- | The host's adapter implements BrokerProtocol (ADR-0046) |
| C109 | Several accounts in one run | Future architecture | Future architecture | -- | FC-02 |

## Regions

|  | Capability | When phase 1 ended | Now | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| C110 | United States and Canada | Partially implemented | Partially implemented | -- | Equities, options, futures, bonds and swaps are expressible with their conventions supplied. The move to one-day settlement, rule 201 and negative oil are not (V45-F02, V45-F08, V45-F21, V45-F26) |
| C111 | United Kingdom and continental Europe | Partially implemented | Partially implemented | -- | Tick tables, auctions, stamp duty by side and Section 104 are. Stamp duty on a pence quotation and a yearly tick table are not (V45-F01, V45-F07, V45-F08) |
| C112 | Mainland China | Partially implemented | Partially implemented | -- | Sessions, limits, lots and auctions are. The ban on same-day sales, odd remainders and locked limits are not (V45-F04, V45-F05, V45-F11) |
| C113 | Hong Kong | Partially implemented | Partially implemented | -- | Lots, breaks and currencies are. Stamp duty rounded up to the dollar and a minimum charge are not (V45-F06, V45-F07) |
| C114 | Japan | Partially implemented | Partially implemented | -- | Units, breaks, yen bands and T+2 are. Payment months after the ex-date is not (V45-F09) |
| C115 | Korea | Partially implemented | Partially implemented | -- | Bands and taxes by side are. A tax rate that changed on 1 January 2026 is not (V45-F07) |
| C116 | India | Partially implemented | Partially implemented | -- | Lots, bands and T+1 are. Taxes that changed twice, on contract value and to the rupee, are not (V45-F01, V45-F07) |
| C117 | Israel, Saudi Arabia and the Gulf | Partially implemented | Partially implemented | -- | Sunday sessions and limits are. A week that moved, and agorot with proportional costs, are not (V45-F01, V45-F08) |
| C118 | Australia and New Zealand | Partially implemented | Partially implemented | -- | Shares are. Bond and bill futures, whose value is not a multiple of their price, are not (V45-F12) |
| C119 | South Africa and Nigeria | Partially implemented | Partially implemented | -- | Settlement and transfer tax by side are. Cents with a proportional tax, and Nigeria's two settlement changes, are not (V45-F01, V45-F08) |
| C120 | Brazil and Latin America | Partially implemented | Partially implemented | -- | Shares, currencies and 252-day counting are. The interbank deposit future needs its daily correction booked by hand (V45-F28) |
| C121 | Centralised crypto venues | Partially implemented | Partially implemented | -- | Spot and linear perpetuals are. Coin-margined contracts and eight-decimal sizes are not (V45-F12, V45-F23) |
