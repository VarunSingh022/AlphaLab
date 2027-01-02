# What the engine can do for a researcher anywhere

Rendered by `docs/audit/scripts/programme_v45.py` from `capabilities.json` beside it; never
edited by hand.

What a researcher anywhere may need of the engine, how it stood when phase 1 ended, and how
it stands now. *Verified* means a test named here holds it. A capability of the engine is not
a claim about a market: the calendar, the rates, the fees and the prices are supplied, and
each region is only as supported as the rows it needs.

| Status | How many |
| --- | --- |
| Implemented and verified | 130 |
| External data or configuration | 13 |
| External provider or venue | 2 |
| Intentionally excluded | 1 |
| Future architecture | 3 |

## Market structure

|  | Capability | When phase 1 ended | Now | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| C001 | Venue sessions with breaks, half days, overnight sessions and holidays, in the venue's own zone | Implemented and verified | Implemented and verified | `tests/integration/test_day_order_sessions.py`, `tests/integration/test_venues_from_packs.py` | The calendar itself is the researcher's to supply |
| C002 | A trading week or session hours that change during a run | Missing | Implemented and verified | `tests/integration/test_terms_that_change_during_a_run.py`, `tests/unit/data/test_venue_packs.py` | Each week, and each session, from the day it was in force (ADR-0107) (V45-F08) |
| C003 | Opening and closing auctions | Implemented and verified | Implemented and verified | `tests/integration/test_order_terms.py` | OPG and CLS orders at the session's own prices |
| C004 | Volatility and reopening auctions, computed from a published book | Implemented and verified | Implemented and verified | `tests/integration/test_computed_auctions.py`, `tests/integration/test_reopening_auctions.py` | -- |
| C005 | Trading halts, by instrument or venue, declared or announced during a run | Implemented and verified | Implemented and verified | `tests/integration/test_trading_controls.py`, `tests/integration/test_live_controls.py` | -- |
| C006 | Daily price limits and collars, as prices, percentages or amounts around a reference | Implemented and verified | Implemented and verified | `tests/integration/test_reference_bands.py`, `tests/integration/test_trading_controls.py` | Japan's yen amounts are stated band by band |
| C007 | A market locked at its limit, where one side cannot trade | Missing | Implemented and verified | `tests/integration/test_a_locked_limit_and_a_short_sales_price.py` | `locks` on a price band or a reference band: who would trade with nobody waits (ADR-0105) (V45-F11) |
| C008 | Tick grids by price band | Implemented and verified | Implemented and verified | `tests/integration/test_tick_grid.py` | RTS 11's liquidity band is the researcher's to look up |
| C009 | Tick, lot, settlement and margin that change during a run | Missing | Implemented and verified | `tests/integration/test_terms_that_change_during_a_run.py`, `tests/unit/data/test_venue_packs.py` | `TermsRevision` and `MarketCalendar.later_weeks` (ADR-0107). An order working across a change of tick keeps its price (V45-F08) |
| C010 | Lots and minimum quantities | Implemented and verified | Implemented and verified | `tests/integration/test_instrument_economics.py` | -- |
| C011 | Selling an odd remainder where the venue takes it whole | Missing | Implemented and verified | `tests/integration/test_what_may_be_sold_and_when.py` | `LotSpecification.closes_remainder` (ADR-0105) (V45-F04) |
| C012 | A ban on selling what was bought the same day | Missing | Implemented and verified | `tests/integration/test_what_may_be_sold_and_when.py` | `InstrumentRecord.resale` (ADR-0105) (V45-F05) |
| C013 | A ban on short selling, from a date | Implemented and verified | Implemented and verified | `tests/integration/test_borrow_recall.py` | Borrow of nothing from the date: a short held stays, a new one is refused |
| C014 | A short sale's price test | Missing | Implemented and verified | `tests/integration/test_a_locked_limit_and_a_short_sales_price.py` | `ShortSaleTest`; who is exempt is not stated (ADR-0105) (V45-F26) |
| C015 | Market, limit, stop and stop-limit orders for the day, until cancelled, until a date, immediate or whole | Implemented and verified | Implemented and verified | `tests/integration/test_order_terms.py` | -- |
| C016 | Orders that are alternatives, brackets, amendments and cancels | Implemented and verified | Implemented and verified | `tests/integration/test_orders_that_are_alternatives.py`, `tests/integration/test_strategy_amends.py` | -- |
| C017 | Pegged, trailing and iceberg orders | Implemented and verified | Implemented and verified | `tests/integration/test_algorithms_on_the_historical_path.py` | Icebergs as an algorithm; pegged and trailing as strategy logic (docs/MICROSTRUCTURE.md) |
| C018 | Several venues for one run, each with its costs, and routing between them | Partially implemented | Implemented and verified | `tests/integration/test_execution_research_end_to_end.py`, `tests/integration/test_what_a_contract_is_worth.py` | A router compares whole costs in money, by each instrument's economics (ADR-0102) (V45-F03) |
| C019 | Order books, level by level and order by order, and a place in the queue | Implemented and verified | Implemented and verified | `tests/integration/test_depth_backtest.py`, `tests/integration/test_orders_queue_among_recorded_ones.py` | -- |
| C020 | Quotation in a hundredth of the currency | Partially implemented | Implemented and verified | `tests/integration/test_instrument_economics.py`, `tests/integration/test_what_a_contract_is_worth.py`, `tests/integration/test_provenance_end_to_end.py` | A multiplier of 0.01, and every charge is of what the fill is worth (ADR-0102) (V45-F01) |
| C021 | Prices at or below zero | Partially implemented | Implemented and verified | `tests/integration/test_instrument_economics.py`, `tests/integration/test_what_a_contract_is_worth.py` | Booked exactly, charged by size, rolled, and settled by an option (ADR-0102, ADR-0112) (V45-F02) |
| C122 | The largest order a venue takes, and what is beyond it divided | Missing | Implemented and verified | `tests/integration/test_a_venues_largest_order.py` | -- (V45-F75) |
| C123 | An order in an auction charged for its size | Missing | Implemented and verified | `tests/regression/test_an_auction_charges_for_size.py` | The auction's own volume is the researcher's to state (V45-F54) |

## Settlement and accounting

|  | Capability | When phase 1 ended | Now | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| C022 | Settlement in trading or calendar days, by the venue's calendar, unsettled proceeds kept out of buying power | Implemented and verified | Implemented and verified | `tests/integration/test_settlement_date_accounting.py` | -- |
| C023 | Several settlement currencies, each to its own minor unit, converted at supplied and dated rates | Implemented and verified | Implemented and verified | `tests/regression/test_accounting_matches_an_independent_ledger.py`, `tests/integration/test_live_currencies.py` | -- |
| C024 | Splits and stock dividends, resting orders withdrawn | Implemented and verified | Implemented and verified | `tests/integration/test_scheduled_inputs.py` | -- |
| C025 | Cash dividends to whoever holds on the ex-date | Implemented and verified | Implemented and verified | `tests/integration/test_scheduled_inputs.py` | -- |
| C026 | A dividend paid after its ex-date, and tax withheld from it | Missing | Implemented and verified | `tests/integration/test_a_dividend_is_earned_and_then_paid.py` | Earned at its ex-date, paid when it is paid, less one rate of withholding (ADR-0108) (V45-F09) |
| C027 | Rights, spin-offs, mergers, tenders and elections, with prorating, late payment and correction | Implemented and verified | Implemented and verified | `tests/integration/test_holding_exchanges.py`, `tests/integration/test_elective_exchanges.py`, `tests/integration/test_payment_amendments.py` | A rights issue composes from a spin-off of an option and its exercise |
| C028 | Contract expiry, cash and physical delivery | Implemented and verified | Implemented and verified | `tests/integration/test_contract_expiry.py`, `tests/integration/test_option_lifecycle.py` | -- |
| C029 | Exercise and assignment, early, at expiry and by a strategy | Implemented and verified | Implemented and verified | `tests/integration/test_strategy_directed_exercise.py`, `tests/integration/test_option_lifecycle.py` | -- |
| C030 | Variation margin in cash at each mark | Implemented and verified | Implemented and verified | `tests/integration/test_contracts_booking.py` | For contracts worth a multiple of their price |
| C031 | Contracts whose value is not a multiple of their price | Missing | Implemented and verified | `tests/unit/conventions/test_contract_value.py`, `tests/integration/test_what_a_contract_is_worth.py` | `ContractValue`: three ship, and a class of one's own serves (ADR-0102, ADR-0129) (V45-F12) |
| C032 | Initial and maintenance margin, scenario margin with offsets, calls and forced sales | Implemented and verified | Implemented and verified | `tests/integration/test_margin_and_liquidation.py`, `tests/integration/test_portfolio_margin.py` | -- |
| C033 | Collateral haircuts; interest on cash by tiers and day count, daily or by period | Implemented and verified | Implemented and verified | `tests/integration/test_financing_and_borrow.py`, `tests/integration/test_daily_accrual.py` | -- |
| C034 | Borrow by date, its fee, recall, buy-in and allocation between strategies | Implemented and verified | Implemented and verified | `tests/integration/test_borrow_recall.py`, `tests/integration/test_buy_in_premiums_and_located_borrow.py` | -- |
| C035 | Transaction taxes by side | Partially implemented | Implemented and verified | `tests/unit/execution/test_costs.py`, `tests/integration/test_what_a_contract_is_worth.py`, `tests/integration/test_provenance_end_to_end.py`, `tests/integration/test_what_an_order_is_charged.py`, `tests/unit/execution/test_charges.py` | By side, by date, with a minimum and a rounding of its own (ADR-0103) (V45-F01, V45-F07) |
| C036 | Commissions per share, by value and per order, with minimum and maximum | Partially implemented | Implemented and verified | `tests/unit/execution/test_costs.py`, `tests/integration/test_what_an_order_is_charged.py`, `tests/unit/execution/test_charges.py` | Each charge once on the order, with a minimum and a maximum (ADR-0103) (V45-F06) |
| C037 | Fees that change by date, round their own way, or are charged on other fees | Missing | Implemented and verified | `tests/integration/test_what_an_order_is_charged.py`, `tests/unit/execution/test_charges.py` | `ChargeSchedule` (ADR-0103). What the account does beside the order is not seen (V45-F07) |
| C038 | Lots relieved by average cost, FIFO, LIFO, highest, lowest and Section 104 | Implemented and verified | Implemented and verified | `tests/unit/portfolio/test_lot_relief.py` | -- |
| C039 | Tax due on gains | Future architecture | Future architecture | -- | FC-07 |
| C124 | An account of several instruments judged once the whole of an instant is in | Missing | Implemented and verified | `tests/integration/test_an_account_is_judged_when_its_instant_is_whole.py` | Stated by the run (`judged_at`). The default judges at every record, as released runs were, and marks a fill at its price until the next record (V45-F68, V45-F84) |
| C125 | A holding, or cash in another currency, that answers for part of its value or for none | Missing | Implemented and verified | `tests/integration/test_a_holding_that_is_no_collateral.py`, `tests/integration/test_what_other_currencies_answer_for.py` | One fraction each; a haircut that grows with the size is restated by date (V45-F69, V45-F77) |
| C126 | A short sold on its margin | Missing | Implemented and verified | `tests/integration/test_a_short_is_sold_on_margin.py` | Stated by the instrument's terms (V45-F59) |
| C127 | A margin call across markets that are open on different days | Partially implemented | Implemented and verified | `tests/integration/test_a_call_while_one_market_is_shut.py` | -- (V45-F73) |
| C128 | What a currency book owes each way, limited by currency | Missing | Implemented and verified | `tests/integration/test_what_currency_deals_leave_open.py`, `tests/integration/test_a_line_in_each_currency.py` | Margin on forwards is netted by pair; a line is a pair's own (V45-F63, V45-F64) |
| C129 | A purchase, a merger, a right or a fixing that comes to other than what was planned for, without stopping the run | Partially implemented | Implemented and verified | `tests/regression/test_what_cannot_be_paid_for_is_not_bought.py`, `tests/integration/test_holding_exchanges.py`, `tests/integration/test_a_holder_converts_what_it_holds.py`, `tests/regression/test_a_rate_nobody_needed.py`, `tests/unit/analytics/test_analytics.py` | -- (V45-F49, V45-F50, V45-F52, V45-F55, V45-F62, V45-F87, V45-F89) |

## Instruments

|  | Capability | When phase 1 ended | Now | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| C040 | Equities, ETFs and funds dealt at net asset value | Implemented and verified | Implemented and verified | `tests/integration/test_funds_and_etfs.py` | -- |
| C041 | Depositary receipts, exchanged for the shares they stand for | Partially implemented | Implemented and verified | `tests/integration/test_a_holder_converts_what_it_holds.py` | `ConversionTerms`, both ways, for a fee and with a delay (ADR-0111) (V45-F32) |
| C042 | ETF creation and redemption | Missing | Implemented and verified | `tests/integration/test_a_holder_converts_what_it_holds.py` | A unit made of its basket and broken into it by `CONVERT` (ADR-0111) (V45-F32) |
| C043 | Listed futures and their rolls, continuous series with an identity | Implemented and verified | Implemented and verified | `tests/integration/test_futures_trend_end_to_end.py`, `tests/integration/test_futures_trend_end_to_end.py` | -- |
| C044 | A continuous series through a negative price | Partially implemented | Implemented and verified | `tests/unit/futures/test_continuous_transform.py` | An additive or a calendar-weighted adjustment; a ratio across a price at or below zero is refused (V45-F18) |
| C045 | Options on shares, indices and futures: American, European and Bermudan, physical and cash | Implemented and verified | Implemented and verified | `tests/integration/test_options_book_end_to_end.py`, `tests/integration/test_advanced_contract_terms.py` | -- |
| C046 | Implied volatility, surfaces, SVI, SABR, local volatility and Heston | Implemented and verified | Implemented and verified | `tests/integration/test_volatility_surfaces.py` | -- |
| C047 | Options where the underlying may be negative; normal volatility | Missing | Implemented and verified | `tests/unit/options/test_normal_model.py`, `tests/integration/test_options_struck_below_nothing.py`, `tests/integration/test_margin_option_repricing.py` | Bachelier's model; an American option there is priced as a European one (ADR-0112) (V45-F21) |
| C048 | Barrier options by simulation; other path-dependent payoffs | Partially implemented | Implemented and verified | `tests/unit/options/test_payoffs_of_a_path.py` | `monte_carlo_price` of any object that says what a path pays (ADR-0112) (V45-F22) |
| C049 | Variance contracts | Missing | Implemented and verified | `tests/unit/options/test_variance.py`, `tests/integration/test_a_variance_swap_in_a_run.py` | Realized, implied, and the two together; capped, and on the square root (ADR-0114) (V45-F34) |
| C050 | Government and corporate bonds, floaters and linkers | Partially implemented | Implemented and verified | `tests/integration/test_bonds_on_the_path.py`, `tests/integration/test_rates_booking.py`, `tests/unit/macro/test_a_bonds_first_period.py` | First and last coupons of any length, month ends, and indexed notes held for a part of their life (V45-F17) |
| C051 | Bills, deposits and repos | Implemented and verified | Implemented and verified | `tests/integration/test_rates_booking.py` | -- |
| C052 | Fixed-floating swaps, FRAs and overnight swaps, with payment lags and conventions | Implemented and verified | Implemented and verified | `tests/integration/test_rates_end_to_end.py`, `tests/integration/test_overnight_booking.py` | -- |
| C053 | Basis, cross-currency and amortising swaps | Missing | Implemented and verified | `tests/unit/rates/test_two_leg_swaps.py`, `tests/integration/test_swaps_and_caps_in_a_run.py` | `TwoLegSwapTerms`: any two legs, in one currency or two, either of them amortising (ADR-0113) (V45-F19) |
| C054 | Broken first and last periods | Missing | Implemented and verified | `tests/unit/rates/test_broken_periods.py`, `tests/integration/test_swaps_and_caps_in_a_run.py` | `LegSchedule.stub`, short or long, first or last (ADR-0113) (V45-F20) |
| C055 | Caps, floors and swaptions | Missing | Implemented and verified | `tests/unit/rates/test_rate_options.py`, `tests/integration/test_swaps_and_caps_in_a_run.py` | `CapFloorTerms`, and a swaption as an option on a swap (ADR-0113). One volatility unless the model says otherwise (V45-F33) |
| C056 | Credit default swaps, single name and index, and total return swaps | Implemented and verified | Implemented and verified | `tests/integration/test_index_reset_and_barrier_booking.py` | -- |
| C057 | Convertible bonds | Partially implemented | Implemented and verified | `tests/integration/test_a_holder_converts_what_it_holds.py` | Held, paid, converted and insured; its value is the researcher's model (ADR-0111, ADR-0113) (V45-F32) |
| C058 | Structured notes on one name or a basket, with coupons, calls and barriers | Implemented and verified | Implemented and verified | `tests/integration/test_index_and_barrier_note_end_to_end.py` | -- |
| C059 | Securities loans marked daily | Implemented and verified | Implemented and verified | `tests/integration/test_index_reset_and_barrier_booking.py` | -- |
| C060 | Spot currency, forwards, swaps and non-deliverable forwards, on a line or on margin | Implemented and verified | Implemented and verified | `tests/integration/test_fx_carry_end_to_end.py`, `tests/integration/test_ndf_settlement.py`, `tests/integration/test_fx_margin_in_a_run.py` | -- |
| C061 | Commodity and other forwards by declared terms | Implemented and verified | Implemented and verified | `tests/integration/test_forward_delivery.py` | -- |
| C062 | Spreads traded as one order | Partially implemented | Implemented and verified | `tests/integration/test_a_package_has_a_price.py`, `tests/integration/test_a_package_is_approved_whole.py`, `tests/integration/test_a_package_is_withdrawn.py`, `tests/integration/test_package_intents.py` | At a net price, or better, all legs or none (ADR-0110), and withdrawn by its label (ADR-0138) (V45-F25, V45-F40, V45-F41, V45-F101, V45-F102, V45-F103, V45-F106) |
| C063 | Spot crypto and linear perpetuals with funding | Partially implemented | Implemented and verified | `tests/integration/test_strategy_families_in_markets.py`, `tests/integration/test_quantities_as_fine_as_the_lot.py` | As finely as its lot is written (V45-F23) |
| C064 | Coin-margined futures and perpetuals | Missing | Implemented and verified | `tests/unit/conventions/test_contract_value.py`, `tests/integration/test_what_a_contract_is_worth.py` | `InverseValue`, paid and margined in the coin (ADR-0102) (V45-F12) |
| C065 | Pools and automated market makers | Intentionally excluded | Intentionally excluded | -- | FC-01 |
| C130 | A commodity owned outright: delivered by a future, kept at a rent and sold | Missing | Implemented and verified | `tests/integration/test_a_commodity_is_owned.py` | -- (V45-F70) |
| C131 | A contract that ends before its day | Missing | Implemented and verified | `tests/integration/test_a_contract_ends_before_its_day.py` | -- (V45-F61) |
| C132 | Inflation-linked notes held for part of their life | Partially implemented | Implemented and verified | `tests/regression/test_an_indexed_note_is_paid_before_it_matures.py` | -- (V45-F60) |

## Research and reference data

|  | Capability | When phase 1 ended | Now | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| C066 | Bars, quotes and trades from files, with an identity, quality and lineage | Implemented and verified | Implemented and verified | `tests/regression/test_dataset_provenance_and_immutability.py` | -- |
| C067 | Dividends, splits, borrow, rates and other dated events from files, with the same evidence | Missing | Implemented and verified | `tests/integration/test_what_a_run_is_paid_comes_from_a_file.py` | `read_dated`, each refused row by its line (ADR-0116) (V45-F29) |
| C068 | Fundamentals, filings and alternative data as known at each instant, with restatements | Implemented and verified | Implemented and verified | `tests/integration/test_event_driven_alt_data.py`, `tests/integration/test_external_information.py` | -- |
| C069 | Macroeconomic releases with revisions and surprises | Implemented and verified | Implemented and verified | `tests/unit/test_api_macro_lift.py` | -- |
| C070 | Index and universe membership as it was known, and a review of a run for survivorship | Implemented and verified | Implemented and verified | `tests/integration/test_survivorship_is_caught.py` | -- |
| C071 | Delistings, with what the holder received | Implemented and verified | Implemented and verified | `tests/integration/test_delisting_settles_held_positions.py` | -- |
| C072 | Renamed and reused symbols | Implemented and verified | Implemented and verified | `tests/regression/test_dated_aliases.py` | -- |
| C073 | Curves bootstrapped from quotes; discount and projection curves | Implemented and verified | Implemented and verified | `tests/unit/rates/test_bootstrap.py` | -- |
| C074 | History before 1970 | Missing | Implemented and verified | `tests/integration/test_history_before_1970.py` | Any finite instant but zero (V45-F24) |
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
| C083 | One strategy's output read by another | Missing | Implemented and verified | `tests/integration/test_what_strategies_tell_each_other.py` | `IntentKind.PUBLISH` (ADR-0109) (V45-F13) |
| C084 | A timer a strategy asks for during the run | Missing | Implemented and verified | `tests/integration/test_a_strategy_asks_to_be_woken.py` | `IntentKind.WAKE` (ADR-0109) (V45-F14) |
| C085 | Learning during a run, replayed exactly | Implemented and verified | Implemented and verified | `tests/unit/strategy/test_adaptive.py` | -- |
| C086 | Strategy-directed exercise, election, amendment and cancel | Implemented and verified | Implemented and verified | `tests/integration/test_strategy_directed_exercise.py`, `tests/integration/test_strategy_amends.py` | -- |
| C087 | Limits stated for one instrument | Missing | Implemented and verified | `tests/integration/test_an_instruments_own_limits.py` | `RiskLimits.instruments` (ADR-0105) (V45-F27) |
| C133 | What each strategy of an account has made | Missing | Implemented and verified | `tests/integration/test_what_each_strategy_has_made.py` | Interest on the account's cash is nobody's (V45-F82) |
| C134 | Strategies that trade one instrument against each other | Partially implemented | Implemented and verified | `tests/integration/test_what_strategies_sell_each_other.py`, `tests/integration/test_what_each_strategy_has_made.py` | What changes hands does so at the account's last price (V45-F80, V45-F81, V45-F83) |
| C135 | A strategy kept to its own name, and closed out when it fails | Missing | Implemented and verified | `tests/integration/test_a_failed_strategy_is_closed_out.py`, `tests/integration/test_an_intent_is_its_own_strategys.py` | Closing out is stated by the run (V45-F79, V45-F85) |
| C136 | News of an order that says which request it answers and what it broke | Missing | Implemented and verified | `tests/regression/test_a_refusal_says_which_limit.py`, `tests/integration/test_a_request_is_known_by_its_name.py` | -- (V45-F53, V45-F65) |
| C137 | Strategies written apart, run under one schedule | Missing | Implemented and verified | `tests/unit/backtesting/test_two_schedules_are_one_runs.py` | -- (V45-F88) |

## Models, search and evidence

|  | Capability | When phase 1 ended | Now | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| C088 | Factors, panels, neutralisation, information coefficients, Fama-MacBeth | Implemented and verified | Implemented and verified | `tests/integration/test_factor_research_feeds_the_rebalancer.py` | -- |
| C089 | Unit roots, cointegration, ARMA, GARCH, state space, regimes | Implemented and verified | Implemented and verified | `tests/regression/test_econometrics_values_are_pinned.py` | -- |
| C090 | Machine learning from point-in-time panels to a traded model | Implemented and verified | Implemented and verified | `tests/integration/test_supervised_research_end_to_end.py` | -- |
| C091 | The core's networks, trained, filed and traded | Missing | Implemented and verified | `tests/unit/deep_learning/test_network_models.py`, `tests/integration/test_a_network_is_filed_and_traded.py` | `DenseNetwork` and `RecurrentNetwork` are models of the protocol (ADR-0115). Pure Python, one row at a time (V45-F16) |
| C092 | Reinforcement learning over episodes of a dataset | Implemented and verified | Implemented and verified | `tests/integration/test_reinforcement_research_end_to_end.py` | -- |
| C093 | Construction with risk, factor, turnover, group and scenario limits, certified | Implemented and verified | Implemented and verified | `tests/integration/test_rebalancing_end_to_end.py` | Exact cardinality: FC-03 |
| C094 | Every trial counted; selection judged against the whole search; a lockbox read once | Implemented and verified | Implemented and verified | `tests/integration/test_trial_ledger.py`, `tests/integration/test_selection_aware_promotion.py` | -- |
| C095 | Walk-forward, purged and combinatorial validation over backtests | Implemented and verified | Implemented and verified | `tests/integration/test_cv_and_cpcv_over_backtests.py`, `tests/integration/test_walk_forward_over_backtests.py` | -- |
| C096 | Stress of a backtest's inputs, and its returns read by regime | Implemented and verified | Implemented and verified | `tests/integration/test_stress_families_end_to_end.py` | -- |
| C097 | Simulation of a payoff of the researcher's own | Missing | Implemented and verified | `tests/unit/options/test_payoffs_of_a_path.py` | Any object that says what a path pays (ADR-0112) (V45-F22) |
| C138 | Estimates from series of different frequencies, as each is published | Missing | Implemented and verified | `tests/unit/econometrics/test_state_space.py` | A linear Gaussian model; anything else is the researcher's own (V45-F86) |
| C139 | Episodes that begin where the decision they teach does | Missing | Implemented and verified | `tests/integration/test_episodes_over_datasets.py` | -- (V45-F78) |
| C140 | Construction that charges what a sale and a purchase each cost, and always answers | Partially implemented | Implemented and verified | `tests/unit/portfolio_optimizer/test_costs_and_lots.py`, `tests/unit/portfolio_optimizer/test_linear_objectives.py`, `tests/unit/portfolio_optimizer/test_costs_at_a_corner.py`, `tests/regression/test_near_enough_is_the_certificates_to_say.py` | -- (V45-F56, V45-F57, V45-F71) |

## Execution research

|  | Capability | When phase 1 ended | Now | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| C098 | Fills capped by what an event showed | Partially implemented | Implemented and verified | `tests/unit/execution/test_fill_policy.py`, `tests/integration/test_a_liquidity_cap_is_the_runs.py` | `SharedLiquidityCap` (ADR-0104). What another run took is not seen (V45-F10) |
| C099 | Spread, slippage, linear and square-root impact | Implemented and verified | Implemented and verified | `tests/unit/execution/test_costs.py` | -- |
| C100 | TWAP, VWAP, participation, slices and icebergs, on history | Implemented and verified | Implemented and verified | `tests/integration/test_algorithms_on_the_historical_path.py` | -- |
| C101 | Shortfall, slippage, venue quality and capacity | Partially implemented | Implemented and verified | `tests/unit/execution/test_execution_quality.py`, `tests/unit/execution/test_capacity.py`, `tests/integration/test_what_a_contract_is_worth.py` | Each by the instrument's economics (ADR-0102) (V45-F03) |
| C102 | A market that reacts to the run | Future architecture | Future architecture | -- | FC-04 |
| C141 | Some orders of a run worked by algorithms, and others not | Missing | Implemented and verified | `tests/integration/test_an_order_says_how_it_is_worked.py` | -- (V45-F67) |
| C142 | An algorithm whose slices are as long as its bars | Partially implemented | Implemented and verified | `tests/regression/test_a_slice_as_long_as_its_bar_trades.py` | -- (V45-F51) |

## Running, saving and going live

|  | Capability | When phase 1 ended | Now | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| C103 | One strategy through backtest, replay, paper and live, deciding alike | Implemented and verified | Implemented and verified | `tests/regression/test_environment_parity.py`, `tests/integration/test_timed_inputs_on_every_driver.py` | -- |
| C104 | A run stopped, saved, restored and finished to the same bytes | Implemented and verified | Implemented and verified | `tests/regression/test_durable_run_continuation.py`, `tests/regression/test_checkpoints.py` | -- |
| C105 | Payloads of earlier releases read, or refused with the reason | Implemented and verified | Implemented and verified | `tests/regression/test_checkpoints.py` | The release certificate's REP-3 |
| C106 | Reconciliation of orders, fills and positions with a venue | Implemented and verified | Implemented and verified | `tests/regression/test_broker_reconciliation.py` | -- |
| C107 | A paper venue whose own books agree with the portfolio's | Partially implemented | Implemented and verified | `tests/integration/test_paper_and_live_sessions.py`, `tests/integration/test_what_a_contract_is_worth.py` | The venue is told each symbol's economics (V45-F30) (V45-F30) |
| C108 | A broker's connection and credentials | External provider or venue | External provider or venue | -- | The host's adapter implements BrokerProtocol (ADR-0046) |
| C109 | Several accounts in one run | Future architecture | Future architecture | -- | FC-02 |
| C146 | A spread traded at a venue, as one order or as its legs | Missing | Implemented and verified | `tests/integration/test_a_package_goes_to_its_venue.py`, `tests/experiments/test_one_idea_all_the_way.py` | By an adapter that is a `PackageBroker`; what a commercial venue does with one is its adapter's to say (ADR-0138) (V45-F100) |
| C147 | One strategy and one configuration, from a search to a session at a venue, through approval and deployment | Implemented, insufficiently tested | Implemented and verified | `tests/experiments/test_one_idea_all_the_way.py` | At a stand-in venue on this machine, over a socket, with the line dropped and the process restarted (V45-F99, V45-F104, V45-F105) |
| C148 | Every term of an order acted on at a venue as in a backtest, or refused aloud | Partially implemented | Implemented and verified | `tests/integration/test_a_venue_is_told_what_an_order_says.py` | When it ends, where it goes, what it is an alternative to, and the algorithm it is worked by (ADR-0140) (V45-F108, V45-F109, V45-F110, V45-F111) |
| C149 | A session's book holds what its account holds, whatever its strategies instruct | Partially implemented | Implemented and verified | `tests/integration/test_what_only_the_accounts_holder_can_do.py` | An exercise and a conversion are asked of whoever holds the account, and booked when done (ADR-0139) (V45-F107) |

## Regions

|  | Capability | When phase 1 ended | Now | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| C110 | United States and Canada | Partially implemented | External data or configuration | `tests/experiments/test_s04_contested_merger.py`, `tests/experiments/test_s07_what_is_dear_to_borrow.py`, `tests/experiments/test_s08_accounts_corrected_later.py`, `tests/experiments/test_s11_the_middle_of_the_curve.py`, `tests/experiments/test_s13_sydney_quotes_a_yield.py`, `tests/experiments/test_s14_a_month_without_an_index.py`, `tests/experiments/test_s15_a_cap_less_a_floor.py`, `tests/experiments/test_s16_a_convertible_insured.py`, `tests/experiments/test_s17_lent_at_eight.py`, `tests/experiments/test_s21_a_barrel_nobody_can_store.py`, `tests/experiments/test_s23_a_crush_on_limit_days.py`, `tests/experiments/test_s25_apart_and_together.py`, `tests/experiments/test_s26_what_others_forget.py`, `tests/experiments/test_s30_the_back_of_the_queue.py`, `tests/experiments/test_s31_learn_how_fast.py` | One-day settlement from its date, rule 201, negative oil, notes, linkers, caps, convertibles and insured credit are each stated in an experiment or a test. Who is exempt from rule 201 is not modelled (V45-F02, V45-F08, V45-F21, V45-F26) |
| C111 | United Kingdom and continental Europe | Partially implemented | External data or configuration | `tests/experiments/test_s04_contested_merger.py`, `tests/experiments/test_s06_rights_issue.py`, `tests/experiments/test_s09_what_reverts_after_tax.py`, `tests/experiments/test_s12_dollars_at_the_years_end.py`, `tests/experiments/test_s20_an_hour_before_the_fix.py`, `tests/experiments/test_s22_a_cavern_by_the_month.py` | Pence, stamp duty, French transaction tax by purchase, yearly tick tables, the fix at four, and gas by the month. The tax on a day's net purchases is charged on each purchase (V45-F01, V45-F07, V45-F08) |
| C112 | Mainland China | Partially implemented | External data or configuration | `tests/experiments/test_s02_shanghai_limit.py`, `tests/experiments/test_s03_one_company_two_prices.py`, `tests/experiments/test_s24_gold_in_three_cities.py` | Same-day sales, odd remainders, locked limits, stamp duty on sales and Shanghai's deferred gold. Who a market closes to is not modelled (V45-F04, V45-F05, V45-F11) |
| C113 | Hong Kong | Partially implemented | External data or configuration | `tests/experiments/test_s03_one_company_two_prices.py` | Stamp duty rounded up, minimum charges, lots and its own price test. One experiment deals there (V45-F06, V45-F07) |
| C114 | Japan | Partially implemented | External data or configuration | `tests/experiments/test_s01_tokyo_dividend.py`, `tests/experiments/test_s10_a_fund_while_its_market_sleeps.py`, `tests/experiments/test_s19_three_prices_for_two.py`, `tests/experiments/test_s20_an_hour_before_the_fix.py`, `tests/experiments/test_s33_the_day_goes_round_the_world.py` | Lots, yen bands, the later close from November 2024, dividends paid months after, and the tax withheld from them. No treaty is applied (V45-F09) |
| C115 | Korea | Partially implemented | External data or configuration | `tests/experiments/test_s05_index_change.py`, `tests/experiments/test_s18_interest_without_the_currency.py`, `tests/experiments/test_s27_whoever_sold_the_note.py`, `tests/experiments/test_s34_before_the_growth_is_said.py` | Taxes that changed on a date, won without a smaller unit, non-deliverable won, notes on an index and the ten-year bond future (V45-F07) |
| C116 | India | Partially implemented | External data or configuration | `tests/experiments/test_s18_interest_without_the_currency.py`, `tests/experiments/test_s28_the_last_half_hour.py` | Taxes that changed, lots that changed, the largest order, margin on the last day, options settled by an average, and the rupee abroad. The averaging is from a secondary source (V45-F01, V45-F07) |
| C117 | Israel, Saudi Arabia and the Gulf | Partially implemented | External data or configuration | `tests/experiments/test_s35_two_prices_of_one_company.py` | Weeks that begin on Sunday and weeks that moved. Riyadh is in one experiment; Tel Aviv in the tests of changed weeks and of agorot (V45-F01, V45-F08) |
| C118 | Australia and New Zealand | Partially implemented | External data or configuration | `tests/experiments/test_s13_sydney_quotes_a_yield.py`, `tests/experiments/test_s20_an_hour_before_the_fix.py`, `tests/experiments/test_s32_one_says_one_divides.py` | Bond and bill futures by the exchange's own formula and its own figures (V45-F12) |
| C119 | South Africa and Nigeria | Partially implemented | External data or configuration | `tests/experiments/test_s32_one_says_one_divides.py`, `tests/experiments/test_s35_two_prices_of_one_company.py` | Cents, transfer tax, two changes of settlement, several rates for a currency, and receipts turned into shares. The unification of 2023 is from secondary sources (V45-F01, V45-F08) |
| C120 | Brazil and Latin America | Partially implemented | External data or configuration | `tests/experiments/test_s18_interest_without_the_currency.py`, `tests/experiments/test_s32_one_says_one_divides.py` | The real abroad and a fund of shares. The interbank deposit future is stated by its own contract value, and no experiment trades it (V45-F28) |
| C121 | Centralised crypto venues | Partially implemented | External data or configuration | `tests/experiments/test_s29_paid_in_the_coin.py` | Coin-margined and linear perpetuals, collateral in coins at a haircut, and eight decimals. A venue that closes out winners to pay for losers is not modelled (V45-F12, V45-F23) |

## Running, saving and going on

|  | Capability | When phase 1 ended | Now | Evidence | Notes |
| --- | --- | --- | --- | --- | --- |
| C143 | A run under a researcher's own margin model or contract value, saved and taken up again | Missing | Implemented and verified | `tests/integration/test_a_researchers_own_terms_are_saved.py` | Supplied again at the restore, and held to its type and its own description (V45-F72) |
| C144 | A run of several strategies taken up again to the same identity | Partially implemented | Implemented and verified | `tests/unit/strategy/test_kept_state.py`, `tests/unit/common/test_typed_form.py`, `tests/regression/test_a_run_saved_after_a_holding_left_is_restored.py`, `tests/integration/test_strategies_together_at_random.py` | -- (V45-F48, V45-F58, V45-F90) |
| C145 | Many trades abroad waiting to settle | Partially implemented | Implemented and verified | `tests/regression/test_pending_entries_are_read_by_date.py` | -- (V45-F66) |
