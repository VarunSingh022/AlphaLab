# Strategy Families: What Trades Each One (v4.4)

The repository names fifty-two families of quantitative strategy
([`STRATEGY_RESEARCH_TO_PRODUCTION_GAPS.md`](STRATEGY_RESEARCH_TO_PRODUCTION_GAPS.md),
which said at v4.2 what stood between each and a run). This is what holds each of them.
Fifty-one are here because a test **trades** a strategy of them, and not because a part, a
protocol or an example exists. The fifty-second, DeFi and automated market makers, is not traded
and is not in scope.

It is a record of v4.4's review, and no list of what the engine is for: v4.5 examined the engine
without it (`docs/work/v4.5.0/ARCHAEOLOGY.md`).

What a row's tests show between them:

- a strategy of the family trades through the engine's own path, from market records to
  booked cash;
- what it did is held to something outside that path, and the *Held to* column says to what.
  For most it is the money and the positions, worked out from the prices and the terms. For some it
  is each decision, against what could be known when it was made. Rows 42 to 45 are held to something
  else: a rerun that gives the same, a count of every trial and a year nobody trained on, the
  engine's own research replay, and the guarantees of a session.

**Which drivers each goes through is measured**, in the section below. Until v4.5 this page said that
every row's tests go through a backtest, a replay and a paper session. That was so of twenty-seven.

The prices are synthetic. That a family can be traded and accounted for says nothing of
whether it would earn anything.

*Not the engine's* is what a strategy of the family needs from somebody else: data and its
licence, a model's judgement, a venue. A live venue is on every row and is not repeated:
the contract is tested against a paper broker and a reference adapter over HTTP, and no
vendor's adapter is shipped.

`tests/regression/test_every_strategy_family_is_traded.py` holds this page to the list of
families, to tests that exist and to what was measured of them.

---

## 1. Price and systematic signals

| # | Family | Traded by | Held to | Not the engine's |
| --- | --- | --- | --- | --- |
| 1 | Trend following, breakout | `tests/integration/test_strategy_building_end_to_end.py::test_the_crossover_trades_what_the_hand_computation_says`<br>`tests/integration/test_futures_trend_end_to_end.py::test_the_book_holds_only_front_contracts_and_moves_them_at_the_rolls` | every trade of a moving-average crossover computed by hand; a futures trend book's contracts, rolls and margin |  |
| 2 | Time-series and cross-sectional momentum | `tests/integration/test_strategy_families.py::test_momentum_is_ranked_across_names_and_held_to_each_ones_own_past` | each holding from the raw closes: the ranking, the name's own past and the days it is left alone |  |
| 3 | Mean reversion, statistical reversal | `tests/integration/test_strategy_families.py::test_a_book_trades_what_the_first_principal_component_leaves`<br>`tests/integration/test_v37_capabilities.py::test_backtest_and_replay_agree_for_an_adaptive_strategy` | the residual that is faded, by an eigenvector found by repeated multiplication |  |
| 4 | Calendar and seasonal effects | `tests/integration/test_strategy_families.py::test_a_seasonal_rule_trades_the_calendar_its_market_declares` | the days held, counted on the civil calendar less the market's holidays |  |
| 5 | Technical indicators, custom transformations | `tests/integration/test_incremental_features_on_the_execution_path.py::test_the_run_trades_as_the_recomputing_one_does`<br>`tests/integration/test_strategy_families.py::test_a_position_is_scaled_to_the_volatility_its_prices_have_had` | each feature recomputed from the whole history at every instant | an indicator the library does not ship is researcher code over bars |
| 6 | Volatility-scaled, regime-conditioned | `tests/integration/test_strategy_families.py::test_a_position_is_scaled_to_the_volatility_its_prices_have_had`<br>`tests/integration/test_strategy_families_in_books.py::test_capital_follows_a_published_regime_and_never_the_day_it_is_for` | each day's size from the standard deviation of the twenty returns before it |  |

## 2. Quantitative and relative value

| # | Family | Traded by | Held to | Not the engine's |
| --- | --- | --- | --- | --- |
| 7 | Equity factor models; value, quality, growth, profitability, low volatility | `tests/integration/test_s01_end_to_end.py::test_each_rank_the_model_read_is_the_one_its_slice_could_know`<br>`tests/integration/test_s01_end_to_end.py::test_a_book_holding_the_acquired_name_is_paid_for_it_and_rebalances_without_it` | each rank from the statements public by its slice; a delisted name paid for | the statements themselves |
| 8 | Statistical arbitrage, pairs, cointegration | `tests/integration/test_strategy_families.py::test_a_pair_is_hedged_at_the_ratio_a_kalman_filter_holds`<br>`tests/integration/test_pairs_screen_through_the_ledger.py::test_each_trial_fits_its_pair_on_its_own_window_as_the_screen_does` | both legs and the money, by a textbook's scalar filter; two hundred pairs, each a counted trial |  |
| 9 | Residual, basket, cross-asset relative value | `tests/integration/test_strategy_families.py::test_a_fund_is_traded_against_the_basket_its_residual_is_measured_from` | each side from least squares by its normal equations, on the raw prices |  |
| 10 | Lead-lag, spread signals | `tests/integration/test_strategy_families.py::test_a_leaders_session_is_traded_in_the_followers_next_one` | each position and the money, from the two sessions' prices |  |
| 11 | Market-neutral, factor-neutral construction | `tests/integration/test_rebalancing_end_to_end.py::test_what_was_certified_holds_every_constraint_evaluated_directly`<br>`tests/integration/test_rebalancing_end_to_end.py::test_at_every_rebalance_the_book_is_the_last_certified_targets_and_the_accounts` | every neutrality and limit evaluated on the weights it traded |  |

## 3. Macro, fundamental and event-driven

| # | Family | Traded by | Held to | Not the engine's |
| --- | --- | --- | --- | --- |
| 12 | Global macro, systematic asset allocation | `tests/integration/test_scheduled_inputs.py::test_the_driver_equals_a_loop_that_states_every_rate_by_hand`<br>`tests/integration/test_hedged_book_end_to_end.py::test_what_was_certified_holds_every_constraint_evaluated_directly` | a two-currency book against a loop that states each rate |  |
| 13 | Economic releases, surprises, revisions, vintages | `tests/integration/test_multi_asset_composition.py::test_every_decision_used_the_cpi_vintage_published_by_then`<br>`tests/integration/test_event_driven_alt_data.py::test_a_late_revision_changes_no_earlier_decision` | each decision's vintage from the release calendar | the figures themselves |
| 14 | Inflation, growth, policy, yield-curve signals | `tests/integration/test_multi_asset_composition.py::test_every_decision_used_the_cpi_vintage_published_by_then`<br>`tests/integration/test_rates_end_to_end.py::test_the_duration_book_is_unmoved_by_a_parallel_basis_point_and_the_notional_book_is_not` | a curve book's value under a move of the curve, by repricing |  |
| 15 | FX, futures, commodity and rates carry | `tests/integration/test_fx_carry_end_to_end.py::test_what_the_book_earned_adds_up`<br>`tests/integration/test_futures_trend_end_to_end.py::test_each_currencys_cash_is_its_variation_margin_by_hand` | the forwards' discount and spot's moves, less commission, to the unit |  |
| 16 | Financial statements, valuation | `tests/integration/test_s01_end_to_end.py::test_each_rank_the_model_read_is_the_one_its_slice_could_know`<br>`tests/integration/test_v37_capabilities.py::test_fundamentals_are_read_as_knowable_and_restated_only_once_published` | each valuation from what had been filed | the statements themselves |
| 17 | Earnings drift, analyst revisions, corporate actions | `tests/integration/test_strategy_families_on_events.py::test_a_surprise_is_held_for_its_drift_from_the_first_open_after_it` | each name's units on each day, and the money, from the reports |  |
| 18 | News, event studies, event-driven | `tests/integration/test_event_driven_alt_data.py::test_each_vintage_reaches_the_strategy_when_it_was_published_and_never_before`<br>`tests/integration/test_strategy_families_on_events.py::test_a_surprise_is_held_for_its_drift_from_the_first_open_after_it` | each decision against what had been published |  |
| 19 | Regime identification, changing regimes | `tests/integration/test_strategy_families_in_books.py::test_capital_follows_a_published_regime_and_never_the_day_it_is_for`<br>`tests/integration/test_stress_families_end_to_end.py::test_the_book_is_read_regime_by_regime_under_estimated_regimes` | each member's units from the regime in force |  |

## 4. Alternative data

| # | Family | Traded by | Held to | Not the engine's |
| --- | --- | --- | --- | --- |
| 20 | Social-media sentiment | `tests/integration/test_multi_asset_composition.py::test_the_late_post_reaches_the_strategy_when_it_was_collected_not_when_written`<br>`tests/integration/test_multi_asset_composition.py::test_both_instruments_are_traded_on_the_combined_signal` | each decision against the posts collected by then | scoring text: no language model or network is in the engine |
| 21 | News and textual sentiment | `tests/integration/test_multi_asset_composition.py::test_every_observation_knowable_inside_the_data_is_delivered_and_seen`<br>`tests/integration/test_event_driven_alt_data.py::test_each_vintage_reaches_the_strategy_when_it_was_published_and_never_before` | each score at the instant it could be known | turning text into a score |
| 22 | Entity-level sentiment and attention | `tests/integration/test_external_information.py::test_a_subscription_can_name_one_subject`<br>`tests/integration/test_strategy_families_on_events.py::test_a_surprise_is_held_for_its_drift_from_the_first_open_after_it` | what each subject's reader was told, and what was held on it | which entity an instrument is |
| 23 | Fundamentals, web activity, alternative datasets | `tests/integration/test_external_information.py::test_an_order_decided_on_an_observation_fills_at_a_later_price`<br>`tests/integration/test_s01_end_to_end.py::test_each_rank_the_model_read_is_the_one_its_slice_could_know` | the price a decision is filled at, never one from before it was known | the data and its licence |
| 24 | Satellite, weather, shipping, supply chain | `tests/integration/test_strategy_families_on_events.py::test_a_reading_from_orbit_is_traded_when_it_is_released_and_never_when_it_was_taken` | contracts and variation margin from the readings out each evening, a late reprocessing among them | the data and its licence |
| 25 | Several external modalities combined | `tests/integration/test_multi_asset_composition.py::test_both_instruments_are_traded_on_the_combined_signal`<br>`tests/integration/test_multi_asset_composition.py::test_changing_late_values_changes_nothing_before_they_were_known` | each decision recomputed from sentiment, a release and two prices |  |

## 5. Derivatives and specialised markets

| # | Family | Traded by | Held to | Not the engine's |
| --- | --- | --- | --- | --- |
| 26 | Options volatility, skew, dispersion, Greeks | `tests/integration/test_strategy_families_in_markets.py::test_index_volatility_is_sold_against_its_members_when_correlation_is_dear`<br>`tests/integration/test_options_book_end_to_end.py::test_the_cash_is_the_premiums_the_hedge_and_the_deliveries_by_hand` | the correlation implied by volatilities the test chose; the money at expiry from premiums and payoffs |  |
| 27 | Futures spreads, curve models, rolls, transitions | `tests/integration/test_strategy_families_in_markets.py::test_a_calendar_spread_is_traded_whole_and_rolled_before_its_near_month_ends`<br>`tests/integration/test_futures_trend_end_to_end.py::test_the_book_holds_only_front_contracts_and_moves_them_at_the_rolls` | each month's contracts, both legs at one instant, and the margin |  |
| 28 | Fixed income, rates, credit, duration | `tests/integration/test_rates_end_to_end.py::test_every_payment_is_booked_and_the_duration_books_cash_reconciles`<br>`tests/integration/test_bonds_on_the_path.py::test_coupons_and_redemption_reach_the_holder_and_the_books_balance` | each coupon, redemption and payment from the terms | a model of default: a swap is valued by the curve it is given |
| 29 | Cross-currency strategies | `tests/integration/test_hedged_book_end_to_end.py::test_each_foreign_price_is_converted_at_the_slices_spot_by_the_pairs_quotation`<br>`tests/integration/test_scheduled_inputs.py::test_a_two_currency_book_is_funded_and_traded_through_the_driver` | each conversion from the rate quoted at its slice |  |
| 30 | Crypto spot, perpetual funding, basis, cross-venue relative value | `tests/integration/test_strategy_families_in_markets.py::test_a_perpetual_is_carried_against_its_coin_and_paid_its_funding`<br>`tests/integration/test_strategy_families_in_markets.py::test_one_coin_on_two_venues_is_traded_past_what_each_venue_takes` | each payment of funding at the last mark; each venue's own fee on its own fills | a venue's connection and its rules |
| 31 | DeFi / AMM | *nothing* | | a protocol's pools, gas and finality: none is modelled, and none is in scope |

## 6. Market microstructure and execution

| # | Family | Traded by | Held to | Not the engine's |
| --- | --- | --- | --- | --- |
| 32 | Market making, inventory control | `tests/integration/test_market_making_end_to_end.py::test_every_fill_is_passive_at_a_best_price_the_book_showed`<br>`tests/integration/test_market_making_end_to_end.py::test_the_inventory_stays_inside_its_limit` | every fill against the book as recorded, and the inventory after each |  |
| 33 | Order-flow imbalance, liquidity, spread signals | `tests/integration/test_strategy_families_in_markets.py::test_order_flow_is_read_from_the_book_and_pays_the_side_it_takes`<br>`tests/integration/test_an_order_feed_is_read_by_a_strategy.py::test_order_flow_is_told_apart_order_by_order` | the imbalance from the raw updates, and each fill at the touch it took; what was withdrawn and what traded, from the feed's own orders |  |
| 34 | Queue-aware execution, fill probability | `tests/integration/test_queue_model.py::test_a_resting_buy_fills_only_what_trades_beyond_the_queue_ahead_of_it`<br>`tests/integration/test_orders_queue_among_recorded_ones.py::test_a_chance_of_a_fill_goes_with_the_exact_place` | each fill from the size ahead of the order and what traded | a probability of a fill is a model the researcher states |
| 35 | Slicing: TWAP, VWAP, participation, slicing, iceberg | `tests/integration/test_algorithms_on_the_historical_path.py::test_a_twap_parent_trades_as_four_children_that_reconcile_to_it`<br>`tests/integration/test_algorithms_on_the_historical_path.py::test_each_schedule_and_slicing_algorithm_works_its_parent_through_the_backtest` | each child's size, instant and price, summed to its parent |  |
| 36 | Smart order routing across venues | `tests/integration/test_execution_research_end_to_end.py::test_the_router_prices_taking_the_market_and_routes_a_passive_order_to_beta`<br>`tests/integration/test_execution_research_end_to_end.py::test_gr4_a_two_venue_run_reconciles_venue_by_venue` | each venue's cost by hand, and the run's commission their sum |  |
| 37 | Latency-sensitive strategies | `tests/integration/test_strategy_families_in_markets.py::test_a_race_is_won_or_lost_by_the_nanosecond_the_order_arrives_in`<br>`tests/regression/test_latency_pricing.py::test_at_quotes_the_first_quote_after_the_latency_trades` | the price each order meets once a stated latency has passed, from the stamps in nanoseconds | being fast: a venue's distance and a host's network |
| 38 | Arbitrage constrained by fees, borrow, settlement, capital, liquidity | `tests/integration/test_strategy_families_in_markets.py::test_share_classes_are_arbitraged_within_what_is_lent_and_what_it_costs` | the size within what is lent, each day's borrow and every fee, to the cent |  |

## 7. Statistical learning and adaptation

| # | Family | Traded by | Held to | Not the engine's |
| --- | --- | --- | --- | --- |
| 39 | Classical statistical models | `tests/integration/test_strategy_families.py::test_a_pair_is_hedged_at_the_ratio_a_kalman_filter_holds` | the filter's ratio and variance, by the scalar recursion of any textbook |  |
| 40 | Supervised and unsupervised learning | `tests/integration/test_supervised_research_end_to_end.py::test_the_model_trades_by_its_artifact_and_a_rerun_reproduces_it`<br>`tests/integration/test_strategy_families.py::test_a_book_trades_what_the_first_principal_component_leaves` | a model's side by its artifact; a component by repeated multiplication |  |
| 41 | Feature selection, ensembles | `tests/integration/test_strategy_families.py::test_an_ensemble_of_models_trades_the_features_a_corrected_test_kept` | each prediction by a dot product and a walk down every tree |  |
| 42 | Deep learning, sequence models | `distributions/alphalab-models/tests/test_s07.py::test_the_adapters_model_trades_by_its_artifact_and_restores_identically` | a network trained through the PyTorch adapter, filed, traded and rerun | training at size: the core is pure Python and its networks are references (ADR-0069) |
| 43 | Reinforcement learning | `tests/integration/test_reinforcement_research_end_to_end.py::test_candidates_are_scored_on_2021_and_the_selection_reported_on_december` | every policy a counted trial, scored on a year it was not trained on |  |
| 44 | Online learning, adaptive strategies | `tests/integration/test_v37_capabilities.py::test_the_run_and_the_research_replay_learn_the_same_thing`<br>`tests/integration/test_v37_capabilities.py::test_backtest_and_replay_agree_for_an_adaptive_strategy` | what was learned on the path against the research replay's |  |
| 45 | Researcher-defined algorithms and combinations | `tests/integration/test_lab_session_end_to_end.py::test_every_guarantee_holds_when_the_session_runs`<br>`tests/integration/test_multi_asset_composition.py::test_both_instruments_are_traded_on_the_combined_signal` | an idea no template held, from a hypothesis to a promoted record |  |

## 8. Portfolio and meta-strategy design

| # | Family | Traded by | Held to | Not the engine's |
| --- | --- | --- | --- | --- |
| 46 | Risk parity, robust optimisation | `tests/integration/test_strategy_families_in_books.py::test_a_constructed_book_holds_the_condition_that_makes_it_the_best_one` | the same risk in every name held, by the covariance of the closes |  |
| 47 | Minimum variance, maximum diversification | `tests/integration/test_strategy_families_in_books.py::test_a_constructed_book_holds_the_condition_that_makes_it_the_best_one`<br>`tests/integration/test_rebalancing_backtest.py::test_each_rebalance_is_the_book_by_the_next_and_the_account_holds_it_at_the_end` | the condition of the minimum, or of the maximum, on the units held |  |
| 48 | Black-Litterman, constrained optimisation | `tests/integration/test_strategy_families_in_books.py::test_a_view_tilts_the_markets_book_along_the_view_and_nowhere_else` | the tilt in closed form, along the view and nowhere else | the view |
| 49 | Dynamic risk and capital allocation | `tests/integration/test_strategy_families_in_books.py::test_capital_is_divided_by_the_risk_each_member_has_been_running`<br>`tests/integration/test_capital_divided_during_a_run.py::test_a_member_is_sized_against_what_the_allocator_last_set` | each amount, position and the money, from each member's own returns |  |
| 50 | Strategy ensembles, regime-conditioned allocation | `tests/integration/test_strategy_families_in_books.py::test_capital_follows_a_published_regime_and_never_the_day_it_is_for`<br>`tests/integration/test_strategy_ensembles.py::test_an_ensembles_netted_order_is_attributed_to_each_member_by_its_share` | each member's units from the regime in force; one order divided by who asked |  |
| 51 | Cross-strategy exposure, concentration, attribution | `tests/integration/test_s10_end_to_end.py::test_each_strategy_s_book_is_its_own_and_the_two_are_the_account`<br>`tests/integration/test_s10_end_to_end.py::test_the_strategies_risk_is_measured_across_them` | each strategy's book summed to the account's, and their correlation by hand |  |
| 52 | Tail-risk protection, hedging | `tests/integration/test_option_lifecycle.py::test_an_exercised_put_delivers_shares_held_and_receives_the_strike`<br>`tests/integration/test_multi_asset_composition.py::test_the_future_is_held_in_whole_contracts_and_its_notional_is_never_paid` | what a put paid and delivered at its strike; a hedge in whole contracts |  |

---

## What each family's tests go through, as measured

`docs/audit/scripts/family_runs.py` runs each cited test in a process of its own, and counts the
drivers it calls and the fills and currency deals booked while it runs.

<!-- measured: begin -->

**27 of the 51 families that trade** have a test that goes through a backtest, a replay stopped and resumed, and a paper session. The others go through what is marked.

| # | Family | Backtest | Replay | Resumed | Paper | Episodes | Fills and deals booked |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Trend following, breakout | yes |  |  |  |  | 34 |
| 2 | Time-series and cross-sectional momentum | yes | yes | yes | yes |  | 228 |
| 3 | Mean reversion, statistical reversal | yes | yes | yes | yes |  | 1,542 |
| 4 | Calendar and seasonal effects | yes | yes | yes | yes |  | 48 |
| 5 | Technical indicators, custom transformations | yes | yes | yes | yes |  | 608 |
| 6 | Volatility-scaled, regime-conditioned | yes | yes | yes | yes |  | 1,116 |
| 7 | Equity factor models; value, quality, growth, profitability, low volatility | yes |  |  |  |  | 800 |
| 8 | Statistical arbitrage, pairs, cointegration | yes | yes | yes | yes |  | 420 |
| 9 | Residual, basket, cross-asset relative value | yes | yes | yes | yes |  | 618 |
| 10 | Lead-lag, spread signals | yes | yes | yes | yes |  | 354 |
| 11 | Market-neutral, factor-neutral construction | yes |  |  |  |  | 2,446 |
| 12 | Global macro, systematic asset allocation | yes |  |  |  |  | 159 |
| 13 | Economic releases, surprises, revisions, vintages | yes |  |  |  |  | 295 |
| 14 | Inflation, growth, policy, yield-curve signals | yes |  |  |  |  | 50 |
| 15 | FX, futures, commodity and rates carry | yes |  |  |  |  | 122 |
| 16 | Financial statements, valuation | yes |  |  |  |  | 400 |
| 17 | Earnings drift, analyst revisions, corporate actions | yes | yes | yes | yes |  | 60 |
| 18 | News, event studies, event-driven | yes | yes | yes | yes |  | 189 |
| 19 | Regime identification, changing regimes | yes | yes | yes | yes |  | 31,165 |
| 20 | Social-media sentiment | yes |  |  |  |  | 100 |
| 21 | News and textual sentiment | yes |  |  |  |  | 179 |
| 22 | Entity-level sentiment and attention | yes | yes | yes | yes |  | 60 |
| 23 | Fundamentals, web activity, alternative datasets | yes |  |  |  |  | 401 |
| 24 | Satellite, weather, shipping, supply chain | yes | yes | yes | yes |  | 12 |
| 25 | Several external modalities combined | yes |  |  |  |  | 157 |
| 26 | Options volatility, skew, dispersion, Greeks | yes | yes | yes | yes |  | 168 |
| 27 | Futures spreads, curve models, rolls, transitions | yes | yes | yes | yes |  | 452 |
| 28 | Fixed income, rates, credit, duration | yes |  |  |  |  | 4 |
| 29 | Cross-currency strategies | yes |  |  |  |  | 158 |
| 30 | Crypto spot, perpetual funding, basis, cross-venue relative value | yes | yes | yes | yes |  | 372 |
| 32 | Market making, inventory control | yes |  |  |  |  | 3,388 |
| 33 | Order-flow imbalance, liquidity, spread signals | yes | yes | yes | yes |  | 1,060 |
| 34 | Queue-aware execution, fill probability | yes |  |  |  |  | 8 |
| 35 | Slicing: TWAP, VWAP, participation, slicing, iceberg | yes |  |  |  |  | 21 |
| 36 | Smart order routing across venues | yes |  |  |  |  | 14 |
| 37 | Latency-sensitive strategies | yes | yes | yes | yes |  | 362 |
| 38 | Arbitrage constrained by fees, borrow, settlement, capital, liquidity | yes | yes | yes | yes |  | 72 |
| 39 | Classical statistical models | yes | yes | yes | yes |  | 420 |
| 40 | Supervised and unsupervised learning | yes | yes | yes | yes |  | 1,839 |
| 41 | Feature selection, ensembles | yes | yes | yes | yes |  | 1,170 |
| 42 | Deep learning, sequence models | yes |  |  |  |  | 1,578 |
| 43 | Reinforcement learning | yes |  |  |  | yes | 9,413 |
| 44 | Online learning, adaptive strategies | yes | yes |  |  |  | 160 |
| 45 | Researcher-defined algorithms and combinations | yes |  |  |  |  | 4,169 |
| 46 | Risk parity, robust optimisation | yes | yes | yes | yes |  | 180 |
| 47 | Minimum variance, maximum diversification | yes | yes | yes | yes |  | 216 |
| 48 | Black-Litterman, constrained optimisation | yes | yes | yes | yes |  | 30 |
| 49 | Dynamic risk and capital allocation | yes | yes | yes | yes |  | 1,080 |
| 50 | Strategy ensembles, regime-conditioned allocation | yes | yes | yes | yes |  | 523 |
| 51 | Cross-strategy exposure, concentration, attribution | yes |  |  |  |  | 5,080 |
| 52 | Tail-risk protection, hedging | yes |  |  |  |  | 54 |

4 of the 73 tests cited trade nothing themselves. Each stands beside one that does, and shows something else of its family:

- `tests/integration/test_external_information.py::test_a_subscription_can_name_one_subject`: runs a strategy
- `tests/integration/test_pairs_screen_through_the_ledger.py::test_each_trial_fits_its_pair_on_its_own_window_as_the_screen_does`: runs no strategy
- `tests/integration/test_rates_end_to_end.py::test_the_duration_book_is_unmoved_by_a_parallel_basis_point_and_the_notional_book_is_not`: runs no strategy
- `tests/integration/test_v37_capabilities.py::test_fundamentals_are_read_as_knowable_and_restated_only_once_published`: runs no strategy

<!-- measured: end -->

---

## What the review found

Written for v4.4 (workstream W34), family by family, against the list as it stood at v4.2.

| Found | What was done |
| --- | --- |
| A paper session, a live one, an episode and a hand-stepped backtest were told nothing between their records: no rate, timer, dividend, fee or expiry | Built: one schedule on every driver (ADR-0095) |
| A run's capital could not move between its strategies, so two families could be researched and not run | Built: `CapitalBudget.allocator` (ADR-0096) |
| A holder's election returned from a slice, a timer, an observation or a shutdown was dropped without a record | Fixed (V44-F52) |
| Twenty-two families, or a named part of one, rested on parts or on an example: 2, 4, 6, 8, 9, 10, 17, 24, 26, 27, 30, 33, 37 to 41, and 46 to 50 | Twenty-one strategies written, each held to outside arithmetic in every environment |
| A cash account that rotates whole sells at one decision and buys at the next | As ADR-0046 decided; now said in the strategy guide |
| A leveraged book could be built in one order and not in four, and a margin call was recorded with nothing placed wherever its strategies' own orders would be refused | Built and fixed (ADR-0097, V44-F54 to V44-F57) |
| A limit order sent through the market was filled as if it had been waiting, at its own limit or at the open and free of costs | Fixed (V44-F58) |
| A live session stopped at a trade its cash did not cover, or that came after an order's end | Fixed (V44-F59) |
| A strategy at a venue heard that its order was accepted and nothing after, and could withdraw nothing there. In a backtest it was not told of a plan's end, of what a split withdrew, or of what allocation declined | Built (ADR-0098, V44-F60) |
| A target and a stop on one position both filled over a bar that reached both, and a long-only book declined the second: every family that protects its positions by both | Built: `OrderTerms.one_of` (ADR-0099, V44-F61) |
| After a partial fill a strategy read the whole of its order as still working, and a rebalancer counted what had filled twice | Fixed (V44-F62) |
| A strategy with several orders in one instrument could withdraw only all of them, and amend none: a maker with a ladder of quotes, or an entry beside the exits of what is held | Built: a cancel or an amendment names one (ADR-0099, V44-F63) |
| A strategy on an order-by-order feed was shown the total at each price: not which order changed, nor whether it was withdrawn or traded with | Built: the record comes with the book, and the feed's orders are read by id (ADR-0100, V44-F64) |
