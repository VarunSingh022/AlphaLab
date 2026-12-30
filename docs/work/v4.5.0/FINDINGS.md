# What v4.5.0 found

Rendered by `docs/audit/scripts/programme_v45.py` from `findings.json` beside it; never
edited by hand.

What the archaeology (phase 1), the strategy experiments (phase 2) and the hardening
(phase 3) found: what was expected, what happened, how to see it, what it costs a
researcher, and what became of it.

| Status | How many |
| --- | --- |
| Fixed | 47 |

| Kind | How many |
| --- | --- |
| bug | 20 |
| missing functionality | 23 |
| architectural limitation | 2 |
| documentation issue | 2 |

| Severity | How many |
| --- | --- |
| critical | 2 |
| major | 24 |
| moderate | 16 |
| minor | 5 |

## All of them

| Finding | Kind | Severity | Phase | Status |
| --- | --- | --- | --- | --- |
| V45-F01 Proportional commissions, fees and taxes ignore the contract multiplier | bug | critical | 1 | Fixed |
| V45-F02 A proportional fee stops the run when the price is negative | bug | major | 1 | Fixed |
| V45-F03 What execution cost, measured without the multiplier | bug | major | 1 | Fixed |
| V45-F04 An odd remainder of a holding can never be sold | missing functionality | major | 1 | Fixed |
| V45-F05 Shares bought today can be sold today where the market forbids it | missing functionality | major | 1 | Fixed |
| V45-F06 A commission per order, or its minimum, cannot be stated | missing functionality | major | 1 | Fixed |
| V45-F07 A charge whose rate changed, or that is rounded its own way, cannot be stated | missing functionality | major | 1 | Fixed |
| V45-F08 Reference terms that change cannot be stated within a run | architectural limitation | major | 1 | Fixed |
| V45-F09 A dividend is paid on the day it is earned, and never taxed | missing functionality | major | 1 | Fixed |
| V45-F10 A liquidity cap is taken once by every order | bug | major | 1 | Fixed |
| V45-F11 A buyer is filled at a locked limit-up price | missing functionality | major | 1 | Fixed |
| V45-F12 A contract worth more than a multiple of its price cannot be stated | missing functionality | major | 1 | Fixed |
| V45-F13 One strategy cannot tell another anything | missing functionality | major | 1 | Fixed |
| V45-F14 A strategy cannot ask to be woken | missing functionality | moderate | 1 | Fixed |
| V45-F15 Extension points and exceptions that nothing uses | documentation issue | minor | 1 | Fixed |
| V45-F16 The engine's own networks cannot be filed or traded | missing functionality | moderate | 1 | Fixed |
| V45-F17 A short first coupon is paid in full and accrues from before the issue | bug | major | 1 | Fixed |
| V45-F18 Ratio adjustment across a price at or below zero | bug | moderate | 1 | Fixed |
| V45-F19 Swaps beyond fixed against floating in one currency | missing functionality | major | 1 | Fixed |
| V45-F20 A schedule with an irregular first or last period is refused | missing functionality | moderate | 1 | Fixed |
| V45-F21 No option model for an underlying that may be negative, or quoted in normal volatility | missing functionality | major | 1 | Fixed |
| V45-F22 Monte Carlo prices two payoffs and no other | architectural limitation | moderate | 1 | Fixed |
| V45-F23 Quantities are cut at six decimals, and smaller orders vanish | bug | major | 1 | Fixed |
| V45-F24 History before 1970 is refused | bug | moderate | 1 | Fixed |
| V45-F25 A package cannot state the price it will pay | missing functionality | moderate | 1 | Fixed |
| V45-F26 A short sale's price test cannot be stated | missing functionality | moderate | 1 | Fixed |
| V45-F27 One limit on position and order size for every instrument | missing functionality | moderate | 1 | Fixed |
| V45-F28 Rates compounded simply or by the business day cannot be stated | missing functionality | minor | 1 | Fixed |
| V45-F29 Only prices are ingested from a table | missing functionality | moderate | 1 | Fixed |
| V45-F30 The paper venue books a contract as a share | missing functionality | moderate | 1 | Fixed |
| V45-F31 A contract's multiplier is annotated as a whole number | documentation issue | minor | 1 | Fixed |
| V45-F32 A holder's right to convert a holding cannot be stated | missing functionality | major | 1 | Fixed |
| V45-F33 Vanilla rate options have no terms and no value | missing functionality | moderate | 1 | Fixed |
| V45-F34 A contract on realized variance has no value before it settles | missing functionality | minor | 1 | Fixed |
| V45-F35 A book of futures reads their notional as its equity | bug | major | 1 | Fixed |
| V45-F36 Two option strikes half a tick apart share one identifier | bug | major | 1 | Fixed |
| V45-F37 A chain takes two contracts of one month under one symbol | bug | major | 1 | Fixed |
| V45-F38 A bond that matures on a month's last day pays its other coupons early | missing functionality | moderate | 1 | Fixed |
| V45-F39 A roll at a price of zero stops an additive adjustment | bug | minor | 1 | Fixed |
| V45-F40 A package is not asked what its orders are | bug | major | 1 | Fixed |
| V45-F41 A package's legs are judged as if the others were not there | bug | critical | 1 | Fixed |
| V45-F42 A deployment specification's identity leaves out its sector, issuer and country limits | bug | major | 1 | Fixed |
| V45-F43 An order below its venue's least value is placed when it is asked for as a quantity | bug | moderate | 1 | Fixed |
| V45-F44 A payment smaller than a cent stops the run | bug | major | 1 | Fixed |
| V45-F45 A holding exchanged for a contract that pays its gains as they are made loses its cost | bug | moderate | 1 | Fixed |
| V45-F46 No option can settle against a price below zero | bug | major | 1 | Fixed |
| V45-F47 An order in a currency the run does not settle refused the whole batch | bug | moderate | 1 | Fixed |

## V45-F01: Proportional commissions, fees and taxes ignore the contract multiplier

*bug, critical; phase 1; **Fixed***

- **Where.** alphalab/execution/costs.py ExecutionCostModel.quote; alphalab/execution/commission.py PercentageCommission
- **What it is for.** Itemise what a fill costs; a proportional charge is documented as a fraction of consideration.
- **Expected.** 0.02% of one ES-sized future at 5,000 with a multiplier of 50 is 50.00; 0.5% stamp duty on 100 shares quoted at 250 pence is 1.25.
- **Observed.** 1.00 and 125.00. The consideration is computed as price x quantity, and no module of alphalab/execution names a multiplier.
- **To see it.** A futures record with InstrumentEconomics(50, FUTURES_VARIATION) and ProportionalFee(0.0002); a cash record with a multiplier of 0.01 and ProportionalTax(0.005).
- **What it costs.** Costs of every future, option, perpetual and minor-unit quotation are wrong by the multiplier: 50 times too small for an index future, 100 times too large for a London share.
- **Who meets it.** Futures and options everywhere; shares quoted in pence, cents or agorot (London, Johannesburg, Tel Aviv)
- **Solution.** Give the cost context what one unit is worth, from the instrument's economics, and take every proportional charge on that.
- **What must hold.** The two cases above, both signs of side, through every driver; a multiplier of one unchanged to the byte.
- **What was done.** ADR-0102. A fill's costs are given the instrument's economics, and every proportional charge is a fraction of the fill's size. Example 72, which charges an index future a percentage, has a new pinned result; its fills moved in nothing but that contract's commission.
- **Held by.** `tests/integration/test_what_a_contract_is_worth.py::test_a_proportional_charge_is_of_what_the_contract_is_worth`, `tests/integration/test_what_a_contract_is_worth.py::test_stamp_duty_on_a_share_quoted_in_pence`, `tests/integration/test_what_a_contract_is_worth.py::test_a_venues_fee_reads_the_contracts_size`, `tests/integration/test_what_a_contract_is_worth.py::test_a_share_is_charged_as_it_always_was`, `tests/integration/test_provenance_end_to_end.py::test_the_run_and_its_provenance_are_the_pinned_ones_on_this_host`

## V45-F02: A proportional fee stops the run when the price is negative

*bug, major; phase 1; **Fixed***

- **Where.** alphalab/execution/costs.py ExecutionCosts
- **What it is for.** Refuse a cost that is negative.
- **Expected.** A fee on a contract traded at -37.63 is a fraction of the magnitude traded.
- **Observed.** The fee is computed negative and ExecutionValidationError ends the whole run.
- **To see it.** A future whose economics allow negative prices, a ProportionalFee, a fill at -30.
- **What it costs.** Any study through 20 April 2020 in crude oil, or of power and gas, that charges a proportional cost cannot run.
- **Who meets it.** Energy and power futures, calendar spreads
- **Solution.** Take proportional charges on the magnitude of the consideration.
- **What must hold.** A fill at a negative price pays the same fee as one at the same distance above zero.
- **What was done.** ADR-0102. The size a charge is a fraction of is a magnitude.
- **Held by.** `tests/integration/test_what_a_contract_is_worth.py::test_a_charge_at_a_negative_price_is_of_what_was_traded`

## V45-F03: What execution cost, measured without the multiplier

*bug, major; phase 1; **Fixed***

- **Where.** alphalab/runtime/_pipeline/reports.py _venue_for; alphalab/execution/{costs,routing,quality,capacity}.py; alphalab/scenario/exposure.py
- **What it is for.** Choose the cheapest venue; measure shortfall, capacity and stress in money.
- **Expected.** An option of 100 with a 0.01 spread and 0.10 commission costs 1.10 and beats 0.02 and 0.05, which cost 2.05. One ES bought two points above its decision with a 2.50 fee fell short by 102.50. 1% of a million ES contracts at 5,000 is 2.5 billion of capacity.
- **Observed.** The router chose the venue that costs 2.05; the shortfall reads 4.50; the capacity 50 million; a stress has no field for a multiplier.
- **To see it.** CheapestVenue over two VenueExecutions on an option record; implementation_shortfall; CapacityModel.capacity.
- **What it costs.** A per-unit concession is added to a whole contract's commission, so every comparison of the two is of different things.
- **Who meets it.** Futures and options research: routing, transaction-cost analysis, capacity, stress
- **Solution.** One statement of what a unit is worth, read by each of them, one where none is given.
- **What must hold.** The three figures above; a multiplier of one unchanged.
- **What was done.** ADR-0102. Routing compares whole costs in money; a shortfall, a slippage, a capacity and a stress each take the instrument's economics.
- **Held by.** `tests/integration/test_what_a_contract_is_worth.py::test_the_router_compares_money_with_money`, `tests/integration/test_what_a_contract_is_worth.py::test_a_contracts_shortfall_is_money`, `tests/integration/test_what_a_contract_is_worth.py::test_what_a_fill_cost_by_role_is_money_and_adds_up`, `tests/integration/test_what_a_contract_is_worth.py::test_a_contracts_capacity_is_money`, `tests/integration/test_what_a_contract_is_worth.py::test_a_stressed_book_holds_its_contracts_at_their_size`

## V45-F04: An odd remainder of a holding can never be sold

*missing functionality, major; phase 1; **Fixed***

- **Where.** alphalab/allocation/engine.py; alphalab/conventions/lot.py
- **What it is for.** Hold orders to a venue's lots.
- **Expected.** Shanghai sells a remainder under a lot in one order (Trading Rules, 3.3.8): 130 shares left by a 10-for-3 bonus can be sold as 130, or as 100 and 30.
- **Observed.** An order for 130 is refused, and a target of zero sells 100 and leaves 30 for ever.
- **To see it.** A lot of 100, a split of 1.3 on 100 shares, then a sale.
- **What it costs.** Every bonus issue or split on a lot-traded market leaves a residue that no strategy can close.
- **Who meets it.** Mainland China, and any lot-traded market that takes a remainder whole
- **Solution.** Let a lot state that a closing remainder is sold whole, in one order.
- **What must hold.** The case above by order and by target; a lot that does not say so refuses as before.
- **What was done.** LotSpecification says when its venue takes the odd part of a holding; orders, targets, netted orders and forced sales follow it (ADR-0105).
- **Held by.** `tests/integration/test_what_may_be_sold_and_when.py::test_the_odd_part_of_a_holding_is_sold_whole_or_not_at_all`, `tests/integration/test_what_may_be_sold_and_when.py::test_a_lot_that_does_not_say_so_leaves_the_odd_part_where_it_is`, `tests/integration/test_what_may_be_sold_and_when.py::test_two_strategies_whose_parts_are_no_lots_leave_together`, `tests/integration/test_what_may_be_sold_and_when.py::test_a_forced_sale_takes_the_odd_part_where_it_must`

## V45-F05: Shares bought today can be sold today where the market forbids it

*missing functionality, major; phase 1; **Fixed***

- **Where.** alphalab/runtime/_pipeline (order gate); alphalab/instrument/record.py
- **What it is for.** Hold an order to its venue's rules before it is placed.
- **Expected.** Securities bought may not be sold before settlement unless turn-around trading is implemented (Shanghai Trading Rules, 3.1.4 and 3.1.5).
- **Observed.** A purchase and its sale fill an hour apart, whatever settlement the record states.
- **To see it.** An intraday run buying at one bar and selling two bars later, the record declaring T+1.
- **What it costs.** Every intraday strategy on A-shares trades round trips that cannot be made; the bias is always in its favour.
- **Who meets it.** Mainland China A-shares; any market without day trading
- **Solution.** A record states when what it bought may be sold, by its trading days, and an order for more than may be sold is refused.
- **What must hold.** Refused the same day, admitted the next trading day, holidays counted; what was held before stays saleable.
- **What was done.** InstrumentRecord.resale says when what was bought may be sold; the order gate, allocation, forced sales and the strategy's own view read it (ADR-0105).
- **Held by.** `tests/integration/test_what_may_be_sold_and_when.py::test_shares_bought_today_are_sold_from_the_next_trading_day`, `tests/integration/test_what_may_be_sold_and_when.py::test_what_was_held_before_stays_saleable`, `tests/integration/test_what_may_be_sold_and_when.py::test_a_target_goes_as_far_as_the_venue_lets_it`, `tests/integration/test_what_may_be_sold_and_when.py::test_a_strategy_reads_what_it_may_sell`, `tests/integration/test_what_may_be_sold_and_when.py::test_a_day_of_a_split_restates_what_is_held_back`, `tests/integration/test_what_may_be_sold_and_when.py::test_a_bounded_ledger_keeps_what_may_not_be_sold_yet`, `tests/integration/test_what_may_be_sold_and_when.py::test_a_venue_with_no_calendar_is_asked_for_one`, `tests/integration/test_what_may_be_sold_and_when.py::test_a_run_saved_before_the_shares_may_be_sold_goes_on_holding_them`

## V45-F06: A commission per order, or its minimum, cannot be stated

*missing functionality, major; phase 1; **Fixed***

- **Where.** alphalab/execution/commission.py; alphalab/execution/costs.py CostContext
- **What it is for.** Say what a fill costs.
- **Expected.** An order with a minimum commission of 100 pays 100 whether it fills once or three times.
- **Observed.** 300: the charge is made on each fill, and neither protocol is told which order the fill is of or what it has paid.
- **To see it.** FixedCommission(100), a 3,000-share order filled 1,000 at a time.
- **What it costs.** Costs in every market with a minimum ticket are overstated by partial fills, or left out.
- **Who meets it.** Any agreement with a minimum ticket or a charge per order
- **Solution.** Tell the cost model what the order has filled already, and offer charges stated per order with a minimum and a maximum.
- **What must hold.** One, two and three fills of one order pay the same; a second order pays again.
- **What was done.** ADR-0103. A Charge is worked out on what the order has come to and a fill pays what it adds, so a minimum, a cap and a flat charge are each taken once.
- **Held by.** `tests/integration/test_what_an_order_is_charged.py::test_an_order_that_fills_in_parts_pays_its_minimum_once`, `tests/integration/test_what_an_order_is_charged.py::test_two_orders_in_one_asset_each_pay_their_own`, `tests/integration/test_what_an_order_is_charged.py::test_a_plans_children_are_one_order_to_the_broker`, `tests/unit/execution/test_charges.py::test_a_minimum_is_an_orders_and_not_a_fills`, `tests/unit/execution/test_charges.py::test_an_order_past_its_minimum_pays_what_is_beyond_it`, `tests/unit/execution/test_charges.py::test_an_order_in_any_parts_is_charged_what_it_is_whole`

## V45-F07: A charge whose rate changed, or that is rounded its own way, cannot be stated

*missing functionality, major; phase 1; **Fixed***

- **Where.** alphalab/execution/costs.py
- **What it is for.** State fees and taxes.
- **Expected.** India's tax on futures sales was 0.0125% to 30 September 2024, 0.02% to 31 March 2026 and 0.05% after, to the nearest rupee; Hong Kong's stamp duty is rounded up to the dollar.
- **Observed.** One fraction for the whole run, rounded half to even to the currency's minor unit.
- **To see it.** ProportionalTax takes a fraction and its sides, and nothing else.
- **What it costs.** A backtest over a rate change charges one side of it wrongly; amounts differ from a contract note's.
- **Who meets it.** India, Hong Kong, Korea, the United Kingdom; any market over a rate change
- **Solution.** Charges that state their dates, sides, rounding and scope, itemised by name.
- **What must hold.** Each published example to the cent, on both sides of its date.
- **What was done.** ADR-0103. A charge's rates take effect at instants, and each charge states its rounding, taken once on the order. charges_paid itemizes a run's charges by name.
- **Held by.** `tests/integration/test_what_an_order_is_charged.py::test_a_tax_that_changes_during_the_run_has_the_rate_of_each_day`, `tests/integration/test_what_an_order_is_charged.py::test_a_hong_kong_trade_pays_each_of_its_charges_as_each_is_rounded`, `tests/integration/test_what_an_order_is_charged.py::test_an_order_in_parts_is_rounded_once`, `tests/integration/test_what_an_order_is_charged.py::test_every_released_workloads_charges_are_what_its_book_was_charged`, `tests/unit/execution/test_charges.py::test_a_tax_has_the_rate_of_its_day`, `tests/unit/execution/test_charges.py::test_stamp_duty_reserve_tax_to_the_nearest_penny_half_up`

## V45-F08: Reference terms that change cannot be stated within a run

*architectural limitation, major; phase 1; **Fixed***

- **Where.** alphalab/instrument/record.py; alphalab/data/calendar.py; alphalab/data/packs.py; alphalab/instrument/reference.py
- **What it is for.** Declare an instrument's tick, lot, settlement and margin, and a venue's sessions.
- **Expected.** United States trades settled two days after the trade to 27 May 2024 and one day after from the 28th; Tel Aviv traded Sunday to Thursday until 4 January 2026 and Monday to Friday after.
- **Observed.** One value for the run: the trade of 29 May settles a day late, Friday 9 January is no session and Sunday the 11th is one. A pack that states the change is refused: 'a record declares one rule'.
- **To see it.** Two fills either side of 28 May 2024 under a two-day rule; a calendar asked about the two days.
- **What it costs.** Any history long enough to matter crosses one of these: a tick reform, a lot change, a settlement change, an exchange raising margin.
- **Who meets it.** Every market, over years
- **Solution.** Dated revisions of a record's terms, and dated weekly sessions on a calendar, both readable from a pack.
- **What must hold.** Each side of each date; a record that states no change is read as it was.
- **What was done.** InstrumentRecord.revisions and MarketCalendar.later_weeks state what changed and when; a run holds its registry as the terms stand (ADR-0107).
- **Held by.** `tests/integration/test_terms_that_change_during_a_run.py::test_a_trade_keeps_the_cycle_of_the_day_it_was_made`, `tests/integration/test_terms_that_change_during_a_run.py::test_a_run_saved_before_the_change_takes_it_up_after`, `tests/integration/test_terms_that_change_during_a_run.py::test_a_lot_cut_while_a_position_is_open_is_the_lot_from_then_on`, `tests/integration/test_terms_that_change_during_a_run.py::test_a_tick_narrowed_admits_a_price_it_refused`, `tests/integration/test_terms_that_change_during_a_run.py::test_a_margin_raised_overnight_is_called_for_at_the_next_price`, `tests/integration/test_terms_that_change_during_a_run.py::test_a_strategy_is_shown_the_terms_in_effect_and_none_to_come`, `tests/integration/test_terms_that_change_during_a_run.py::test_a_change_between_two_prices_is_in_effect_at_a_timer_after_it`, `tests/integration/test_terms_that_change_during_a_run.py::test_a_market_whose_week_moved_trades_the_week_it_had`, `tests/integration/test_terms_that_change_during_a_run.py::test_a_registry_is_written_as_it_was_declared_whatever_the_day`, `tests/unit/data/test_venue_packs.py::test_a_week_that_changes_is_the_week_from_that_day`, `tests/unit/data/test_venue_packs.py::test_a_cycle_that_changes_is_a_rule_and_its_revisions`

## V45-F09: A dividend is paid on the day it is earned, and never taxed

*missing functionality, major; phase 1; **Fixed***

- **Where.** alphalab/backtesting/schedule.py ScheduledDistribution
- **What it is for.** Pay a declared distribution to whoever holds.
- **Expected.** The holder on the ex-date is paid weeks later; a foreign holder receives it less tax withheld, and a borrower owes it whole.
- **Observed.** The cash arrives at the ex-date's open, which the module's own header contradicts ('booked when it is paid'); nothing states a withholding, and one figure serves long and short.
- **To see it.** A ScheduledDistribution, and the date of its ledger entry.
- **What it costs.** Cash is spent before it exists and earns interest it did not; total return is overstated for anyone who pays tax at source.
- **Who meets it.** Every dividend-paying market; in Japan a year-end dividend recorded on 31 March is paid in late June
- **Solution.** A payment instant after the entitlement, the cash pending until it, and a withholding a long bears and a short does not.
- **What must hold.** Entitlement before a sale, cash after; long net, short gross; neither stated, unchanged.
- **What was done.** A distribution is earned at its instant and pending until paid_at, less the tax withheld from a long (ADR-0108).
- **Held by.** `tests/integration/test_a_dividend_is_earned_and_then_paid.py::test_whoever_holds_at_the_ex_date_is_paid_though_the_share_is_sold`, `tests/integration/test_a_dividend_is_earned_and_then_paid.py::test_a_share_bought_on_the_ex_date_earns_nothing`, `tests/integration/test_a_dividend_is_earned_and_then_paid.py::test_what_is_owed_buys_nothing_before_it_is_paid`, `tests/integration/test_a_dividend_is_earned_and_then_paid.py::test_a_long_is_paid_less_tax_and_a_short_owes_the_whole`, `tests/integration/test_a_dividend_is_earned_and_then_paid.py::test_the_tax_is_kept_from_the_payment_and_never_drawn_from_the_account`, `tests/integration/test_a_dividend_is_earned_and_then_paid.py::test_a_run_saved_while_it_is_owed_goes_on_to_be_paid_it`, `tests/integration/test_a_dividend_is_earned_and_then_paid.py::test_a_bounded_ledger_keeps_what_is_still_owed`, `tests/integration/test_a_dividend_is_earned_and_then_paid.py::test_it_is_written_only_where_it_is_stated`

## V45-F10: A liquidity cap is taken once by every order

*bug, major; phase 1; **Fixed***

- **Where.** alphalab/execution/policy.py LiquidityCappedFill, StrictLiquidityCappedFill
- **What it is for.** Fill no more than a share of what an event showed.
- **Expected.** The documented share is what 'this participant' may take.
- **Observed.** Two orders under a 10% cap take 20% of a bar, and at a cap of one two orders take twice what traded.
- **To see it.** A market and a limit order in one asset over a bar of 1,000 at 10%.
- **What it costs.** Splitting an order defeats the cap, so capacity is overstated by exactly the strategies the cap exists for.
- **Who meets it.** Every capped backtest with more than one order in an asset
- **Solution.** Tell the policy what the run has already taken of the event.
- **What must hold.** The sum of an event's fills on a side never passes the cap, whatever the number of orders.
- **What was done.** ADR-0104. SharedLiquidityCap is the run's. The two released policies are each order's, as three frozen workloads and every run saved under them rest on, and their documentation says so.
- **Held by.** `tests/integration/test_a_liquidity_cap_is_the_runs.py::test_a_remainder_and_a_new_order_share_a_bars_tenth`, `tests/integration/test_a_liquidity_cap_is_the_runs.py::test_resting_orders_reached_by_one_bar_share_it`, `tests/integration/test_a_liquidity_cap_is_the_runs.py::test_purchases_and_sales_share_a_bars_volume_and_have_a_quotes_two_sides`, `tests/integration/test_a_liquidity_cap_is_the_runs.py::test_two_venues_are_shown_one_size`, `tests/integration/test_a_liquidity_cap_is_the_runs.py::test_two_plans_children_share_a_bar`, `tests/integration/test_a_liquidity_cap_is_the_runs.py::test_a_run_saved_between_the_two_takes_what_was_left`, `tests/integration/test_a_liquidity_cap_is_the_runs.py::test_what_reports_would_misstate_is_stated_at_a_version_of_its_own`, `tests/integration/test_a_liquidity_cap_is_the_runs.py::test_the_released_caps_are_each_orders_as_they_were`

## V45-F11: A buyer is filled at a locked limit-up price

*missing functionality, major; phase 1; **Fixed***

- **Where.** alphalab/instrument/controls.py; alphalab/runtime/_pipeline
- **What it is for.** Hold fills to a venue's price bands.
- **Expected.** At a locked limit only the other side trades: with no sellers below it, a buy waits.
- **Observed.** A bar whose open, high, low and close are all the upper limit fills a market buy in full.
- **To see it.** A PriceBand of 9 to 11 and a bar at 11 throughout.
- **What it costs.** Momentum on limit-bound markets buys what nobody could buy, on exactly its best days.
- **Who meets it.** Markets with daily limits: mainland China, Taiwan, Japan, Saudi Arabia and others
- **Solution.** A band states that at its limit the crowded side does not trade.
- **What must hold.** A buy at a locked upper limit and a sale at a locked lower one do not fill; the other side does; a day that traded through fills.
- **What was done.** PriceBand and ReferenceBand say that they lock; orders of every kind, plans, packages and margin calls wait there (ADR-0105).
- **Held by.** `tests/integration/test_a_locked_limit_and_a_short_sales_price.py::test_a_purchase_waits_at_a_locked_limit_up_until_someone_sells`, `tests/integration/test_a_locked_limit_and_a_short_sales_price.py::test_a_sale_is_made_at_the_limit_up_and_a_purchase_at_the_limit_down`, `tests/integration/test_a_locked_limit_and_a_short_sales_price.py::test_what_each_order_gets_of_one_bar`, `tests/integration/test_a_locked_limit_and_a_short_sales_price.py::test_an_order_placed_as_the_bar_closes_meets_its_close_alone`, `tests/integration/test_a_locked_limit_and_a_short_sales_price.py::test_a_quote_showing_someone_at_the_limit_is_no_lock`, `tests/integration/test_a_locked_limit_and_a_short_sales_price.py::test_a_plans_children_find_nobody_at_a_locked_limit`, `tests/integration/test_a_locked_limit_and_a_short_sales_price.py::test_a_margin_call_cannot_sell_at_a_locked_limit_down`, `tests/integration/test_a_locked_limit_and_a_short_sales_price.py::test_a_package_waits_for_the_leg_that_is_locked`

## V45-F12: A contract worth more than a multiple of its price cannot be stated

*missing functionality, major; phase 1; **Fixed***

- **Where.** alphalab/conventions/economics.py InstrumentEconomics
- **What it is for.** Say what one unit is worth.
- **Expected.** Ten Australian ten-year bond futures bought at 95.500 and settled at 95.350 lose 12,740.40 (ASX's worked example); a coin-margined contract gains the difference of two reciprocals.
- **Observed.** Only value = price x multiplier. One multiplier is right at one yield: a tick is worth 98.49 at 97.00 and 61.91 at 92.00.
- **To see it.** InstrumentEconomics has a multiplier and no other statement of value.
- **What it costs.** Rate futures of Australia and New Zealand, and inverse futures and perpetuals, are booked at the wrong profit.
- **Who meets it.** Australia, New Zealand, coin-margined crypto venues
- **Solution.** Economics may state how a price becomes a value; variation, exposure and costs read it.
- **What must hold.** ASX Clear's published values, margins and rounding for bills and 3, 5, 10 and 20-year bonds; the reciprocal contract by hand.
- **What was done.** ADR-0102. Economics may state a ContractValue. The formulas are held to the figures ASX publishes, and its three variation-margin examples to every driver. What the unit is worth is converted to the account's currency, never its price.
- **Held by.** `tests/unit/conventions/test_contract_value.py::test_a_contract_is_worth_what_its_exchange_publishes`, `tests/integration/test_what_a_contract_is_worth.py::test_variation_margin_is_what_the_clearing_house_publishes`, `tests/integration/test_what_a_contract_is_worth.py::test_a_position_in_one_is_added_to_reduced_and_reversed_at_its_worth`, `tests/integration/test_what_a_contract_is_worth.py::test_an_inverse_perpetual_gains_and_pays_in_its_coin`, `tests/integration/test_what_a_contract_is_worth.py::test_what_one_is_worth_is_converted_and_never_its_price`, `tests/integration/test_what_a_contract_is_worth.py::test_an_option_on_one_is_exercised_into_it_at_its_strike`, `tests/integration/test_what_a_contract_is_worth.py::test_its_report_is_of_what_it_was_worth`, `tests/integration/test_what_a_contract_is_worth.py::test_a_book_that_holds_one_is_written_at_a_version_that_says_so`, `tests/integration/test_what_a_contract_is_worth.py::test_what_would_need_its_price_to_be_a_cost_is_refused`

## V45-F13: One strategy cannot tell another anything

*missing functionality, major; phase 1; **Fixed***

- **Where.** alphalab/strategy/events.py IntentKind; alphalab/strategy/context.py
- **What it is for.** Carry what strategies ask for.
- **Expected.** A regime, a forecast or a risk budget one strategy computes can be read by the others, in order, and survives a checkpoint.
- **Observed.** The nine intent kinds are orders and instructions; only capital passes between strategies. A shared Python object works until the run is saved.
- **To see it.** The list of IntentKind, and the fields of StrategyContext.
- **What it costs.** Strategies combining research, allocation and risk are written as one object or lose replay and restart.
- **Who meets it.** Multi-strategy and staged decision systems
- **Solution.** An instruction that publishes a value, delivered to subscribers as an observation, on every driver.
- **What must hold.** Received in the same slice in a stated order; the same after a pause; never by a strategy that did not subscribe.
- **What was done.** IntentKind.PUBLISH is heard by the run's other strategies in on_observation, in order and at the same instant (ADR-0109).
- **Held by.** `tests/integration/test_what_strategies_tell_each_other.py::test_a_regime_one_works_out_is_what_another_trades_by`, `tests/integration/test_what_strategies_tell_each_other.py::test_a_forecast_becomes_a_budget_and_the_budget_an_order_in_one_instant`, `tests/integration/test_what_strategies_tell_each_other.py::test_what_is_said_is_heard_in_the_order_it_was_said_and_answers_after_it`, `tests/integration/test_what_strategies_tell_each_other.py::test_nobody_hears_itself_or_what_it_did_not_ask_for`, `tests/integration/test_what_strategies_tell_each_other.py::test_two_that_answer_each_other_come_to_an_end_and_the_run_goes_on`, `tests/integration/test_what_strategies_tell_each_other.py::test_it_is_told_from_whatever_hook_said_it`, `tests/integration/test_what_strategies_tell_each_other.py::test_a_strategy_says_its_last_word_as_it_stops`, `tests/integration/test_what_strategies_tell_each_other.py::test_a_run_saved_between_goes_on_as_it_would_have`, `tests/integration/test_what_strategies_tell_each_other.py::test_what_is_no_publication_fails_the_strategy_that_said_it`

## V45-F14: A strategy cannot ask to be woken

*missing functionality, moderate; phase 1; **Fixed***

- **Where.** alphalab/strategy/events.py; alphalab/backtesting/schedule.py
- **What it is for.** Fire timers.
- **Expected.** A strategy that acts five minutes after an event asks for it when the event happens.
- **Observed.** Every timer is stated before the run; a strategy reacts only when a record it subscribes to arrives.
- **To see it.** RunSchedule.of(timers=...), and no intent for one.
- **What it costs.** Decisions timed by what happened in the run are made late or not at all in quiet instruments.
- **Who meets it.** Event-driven and intraday strategies
- **Solution.** An instruction for a timer, kept in the run's state and fired by every driver.
- **What must hold.** Fires at its instant with no record of the asset; once; after a restart; never in the past.
- **What was done.** IntentKind.WAKE keeps a timer of the strategy's own in the run's state, fired by every driver and by a live session's host (ADR-0109).
- **Held by.** `tests/integration/test_a_strategy_asks_to_be_woken.py::test_it_wakes_at_its_instant_with_no_record_there_and_trades_at_the_next_price`, `tests/integration/test_a_strategy_asks_to_be_woken.py::test_it_need_not_subscribe_to_timers_and_hears_no_other_strategys`, `tests/integration/test_a_strategy_asks_to_be_woken.py::test_one_of_a_name_replaces_another_and_none_withdraws_it`, `tests/integration/test_a_strategy_asks_to_be_woken.py::test_it_may_ask_again_as_it_wakes`, `tests/integration/test_a_strategy_asks_to_be_woken.py::test_what_is_due_with_a_record_comes_after_it_and_after_a_timer_of_the_schedule`, `tests/integration/test_a_strategy_asks_to_be_woken.py::test_it_sees_what_the_schedule_did_before_it_and_not_after`, `tests/integration/test_a_strategy_asks_to_be_woken.py::test_what_is_due_after_the_data_is_never_given`, `tests/integration/test_a_strategy_asks_to_be_woken.py::test_a_run_saved_while_one_waits_gives_it_after_it_is_restored`, `tests/integration/test_a_strategy_asks_to_be_woken.py::test_one_waiting_is_written_and_what_no_run_could_hold_is_refused`, `tests/integration/test_a_strategy_asks_to_be_woken.py::test_a_run_that_counts_nanoseconds_is_woken_to_one`, `tests/integration/test_a_strategy_asks_to_be_woken.py::test_a_quiet_market_is_woken_by_its_host`, `tests/integration/test_a_strategy_asks_to_be_woken.py::test_what_is_no_wake_fails_the_strategy_that_asked`

## V45-F15: Extension points and exceptions that nothing uses

*documentation issue, minor; phase 1; **Fixed***

- **Where.** allocation.AllocationOptimizer, data.DataExtractorProtocol, distributed.JobRunnerProtocol, portfolio_optimizer.AlphaSignalProtocol, replay.DataLoaderProtocol, reporting.ExportProtocol, research.ResearchProtocol; ten exceptions documented 'Raised when'; feature_store's cache events
- **What it is for.** Say where a researcher's own code goes.
- **Expected.** A protocol the package exports is called by something; an exception documented as raised is raised.
- **Observed.** Seven protocols are named by no code but their own definition, nine exceptions are never raised and do not say so, and three cache events are never emitted.
- **To see it.** A census of every public name against the engine, its tests and its examples.
- **What it costs.** Work spent implementing an interface nothing calls; an except clause that never runs.
- **Who meets it.** Anyone extending the engine
- **Solution.** The 4.x contract keeps the names: each says that nothing uses it and names what to use instead, and a test holds the list.
- **What must hold.** Every exported protocol is consumed or says it is not; every exception is raised or says it is not.
- **What was done.** Each name says that nothing uses it and what to use instead, and a test that follows every import holds both halves. The census found more than the finding had: nine protocols, ten exceptions, six events and one enumeration.
- **Held by.** `tests/regression/test_names_nothing_uses_say_so.py::test_a_name_with_no_use_says_it_has_none`, `tests/regression/test_names_nothing_uses_say_so.py::test_a_name_that_says_it_has_no_use_has_none`, `tests/regression/test_names_nothing_uses_say_so.py::test_what_is_told_by_its_shape_is_read_where_this_says`, `tests/regression/test_names_nothing_uses_say_so.py::test_the_reader_finds_what_it_looks_for`

## V45-F16: The engine's own networks cannot be filed or traded

*missing functionality, moderate; phase 1; **Fixed***

- **Where.** alphalab/deep_learning
- **What it is for.** Train networks in pure Python.
- **Expected.** What the core trains can be captured as bytes, filed, and traded through ModelSignal, as the ridge, the logistic and the trees can.
- **Observed.** No class of deep_learning satisfies ml.Model; the dense, recurrent and attention networks are functions a researcher must wrap.
- **To see it.** The classes of deep_learning against the six members of ml.Model.
- **What it costs.** Without a framework installed, training ends where trading would begin.
- **Who meets it.** Machine-learning research on a bare install
- **Solution.** A dense and a recurrent model that satisfy the protocol, their captures canonical.
- **What must hold.** Fitted, filed, restored to the same bytes and traded through a run; the same predictions after.
- **What was done.** DenseNetwork and RecurrentNetwork are models of the protocol, windowed makes their rows and ModelSignal keeps the same window (ADR-0115).
- **Held by.** `tests/unit/deep_learning/test_network_models.py::test_a_step_is_down_the_slope_of_the_loss_it_says`, `tests/unit/deep_learning/test_network_models.py::test_without_a_hidden_layer_it_comes_to_what_least_squares_does`, `tests/unit/deep_learning/test_network_models.py::test_a_hidden_layer_learns_what_no_line_can`, `tests/unit/deep_learning/test_network_models.py::test_a_recurrent_network_remembers_how_a_window_began`, `tests/unit/deep_learning/test_network_models.py::test_what_was_learned_is_its_bytes_and_comes_back_from_them`, `tests/unit/deep_learning/test_network_models.py::test_an_artifact_that_is_not_what_it_says_is_refused`, `tests/unit/deep_learning/test_network_models.py::test_a_weight_counts_a_row_and_a_penalty_holds_the_weights_down`, `tests/unit/deep_learning/test_network_models.py::test_a_feature_that_never_moves_and_a_label_that_does_not_are_no_trouble`, `tests/unit/deep_learning/test_network_models.py::test_every_choice_is_checked`, `tests/unit/deep_learning/test_network_models.py::test_what_a_network_cannot_be_fitted_on_is_refused`, `tests/unit/deep_learning/test_network_models.py::test_a_window_is_every_measure_at_every_step_oldest_first`, `tests/integration/test_a_network_is_filed_and_traded.py::test_it_trades_as_the_bytes_it_was_filed_by_say`

## V45-F17: A short first coupon is paid in full and accrues from before the issue

*bug, major; phase 1; **Fixed***

- **Where.** alphalab/macro/bond.py cash_flows, accrued_interest
- **What it is for.** Price a fixed-rate bond.
- **Expected.** A 5% semi-annual bond issued 10 February with a coupon on 15 March pays 35/180 of 2.50, 0.4861, and has accrued nothing on its issue date.
- **Observed.** It pays 2.50 and has accrued 2.0139 on the day it is issued, though the class says it handles 'a short or long first coupon period'; a long one cannot be stated.
- **To see it.** cash_flows and accrued_interest of that bond.
- **What it costs.** New issues are priced, and their accrued interest charged, from interest nobody earned.
- **Who meets it.** Corporate and government bonds in their first period
- **Solution.** Pay and accrue the first period from the issue date, and let a bond state its first coupon date.
- **What must hold.** Short and long first periods against hand arithmetic; a regular bond to the byte.
- **What was done.** The first coupon is a coupon times the regular periods from issue to it, and accrues from issue; a bond may state a later first coupon.
- **Held by.** `tests/unit/macro/test_a_bonds_first_period.py::test_a_short_first_payment_is_the_treasurys`, `tests/unit/macro/test_a_bonds_first_period.py::test_a_long_first_payment_is_the_treasurys`, `tests/unit/macro/test_a_bonds_first_period.py::test_a_price_at_issue_is_the_treasurys`, `tests/unit/macro/test_a_bonds_first_period.py::test_interest_accrues_from_nothing_at_issue_to_the_first_coupon`, `tests/unit/macro/test_a_bonds_first_period.py::test_a_short_first_period_under_30_360_by_hand`

## V45-F18: Ratio adjustment across a price at or below zero

*bug, moderate; phase 1; **Fixed***

- **Where.** alphalab/futures/roll.py
- **What it is for.** Splice contracts into one series.
- **Expected.** Refused: a ratio through zero has no meaning.
- **Observed.** A roll from -37.63 to 20.43 turns the earlier 18.27 into -9.92 and says nothing.
- **To see it.** RATIO_ADJUSTED over two segments with those roll prices.
- **What it costs.** A history with its sign reversed enters research looking like data.
- **Who meets it.** Energy and spread futures
- **Solution.** Refuse, naming the roll and the methods that can.
- **What must hold.** Refused at a non-positive roll price; the additive method unchanged.
- **What was done.** Refused, naming the roll and the methods that can.
- **Held by.** `tests/unit/futures/test_continuous_transform.py::test_a_ratio_through_zero_is_refused_and_a_difference_is_not`

## V45-F19: Swaps beyond fixed against floating in one currency

*missing functionality, major; phase 1; **Fixed***

- **Where.** alphalab/rates/terms.py SwapTerms
- **What it is for.** Book and value swaps by declared terms.
- **Expected.** A basis swap, a cross-currency swap with its notionals exchanged, and a swap whose notional amortises are each a declaration.
- **Observed.** A swap is one fixed and one floating leg of constant notional in one currency.
- **To see it.** The fields of SwapTerms.
- **What it costs.** Basis, cross-currency and amortising positions cannot be held.
- **Who meets it.** Rates and cross-currency books everywhere
- **Solution.** Terms of two legs, each with its currency, notionals and exchanges, booked and valued as the others are.
- **What must hold.** Par by construction at the par spread, the exchanges by hand, and booked cash equal to the terms'.
- **What was done.** TwoLegSwapTerms is a swap of any two legs, in one currency or two, with its principal exchanged and one notional set again; either leg may amortise (ADR-0113).
- **Held by.** `tests/unit/rates/test_two_leg_swaps.py::test_three_months_against_six_is_worth_its_spread_and_nothing_else`, `tests/unit/rates/test_two_leg_swaps.py::test_a_fixed_leg_against_a_floating_one_is_the_swap_it_always_was`, `tests/unit/rates/test_two_leg_swaps.py::test_a_notional_that_falls_is_paid_on_as_it_falls_and_returned_where_it_is_lent`, `tests/unit/rates/test_two_leg_swaps.py::test_two_floating_loans_at_the_spot_rate_are_worth_nothing`, `tests/unit/rates/test_two_leg_swaps.py::test_each_side_is_discounted_in_its_own_currency_and_brought_across_at_spot`, `tests/unit/rates/test_two_leg_swaps.py::test_a_notional_set_again_each_period_is_what_the_other_side_is_worth_then`, `tests/unit/rates/test_two_leg_swaps.py::test_what_a_notional_will_be_set_to_is_the_forward_rate`, `tests/unit/rates/test_two_leg_swaps.py::test_what_is_no_swap_of_two_legs_is_refused`, `tests/unit/rates/test_two_leg_swaps.py::test_terms_are_written_whole_and_read_back`, `tests/integration/test_swaps_and_caps_in_a_run.py::test_a_cross_currency_swap_lends_each_currency_and_has_it_back`, `tests/integration/test_swaps_and_caps_in_a_run.py::test_what_the_other_side_of_it_holds_is_the_mirror`

## V45-F20: A schedule with an irregular first or last period is refused

*missing functionality, moderate; phase 1; **Fixed***

- **Where.** alphalab/rates/schedule.py regular_schedule
- **What it is for.** Place a leg's dates.
- **Expected.** The terms say where the stub goes and the schedule places it.
- **Observed.** RatesInputError: 'a stub would have to be placed, and where is the instrument's choice, so it is refused' -- and the instrument has no field to say it in.
- **To see it.** Fourteen months of six-month periods.
- **What it costs.** Most traded swaps and new bonds have a broken period.
- **Who meets it.** Rates everywhere
- **Solution.** A leg states a short or long, first or last stub.
- **What must hold.** Each of the four placements by hand; a schedule without one unchanged.
- **What was done.** LegSchedule.stub places a broken period short or long, first or last, and a term leg says what it pays for it (ADR-0113).
- **Held by.** `tests/unit/rates/test_broken_periods.py::test_two_months_too_many_go_where_the_leg_says`, `tests/unit/rates/test_broken_periods.py::test_a_swap_between_two_stated_dates_is_so_many_days_long`, `tests/unit/rates/test_broken_periods.py::test_dates_counted_back_from_a_months_end_stay_on_them`, `tests/unit/rates/test_broken_periods.py::test_a_leg_shorter_than_its_step_is_one_broken_period`, `tests/unit/rates/test_broken_periods.py::test_a_government_bond_basis_measures_it_by_the_regular_periods_it_lies_in`, `tests/unit/rates/test_broken_periods.py::test_what_a_broken_period_has_accrued_is_measured_the_same_way`, `tests/unit/rates/test_broken_periods.py::test_a_term_leg_reads_a_broken_period_between_two_indices`, `tests/unit/rates/test_broken_periods.py::test_a_swap_with_a_broken_period_is_worth_nothing_at_its_par_rate`, `tests/unit/rates/test_broken_periods.py::test_what_leaves_a_broken_period_unsaid_or_places_none_is_refused`, `tests/unit/rates/test_broken_periods.py::test_an_overnight_leg_reads_the_days_of_a_broken_period_as_any_others`, `tests/unit/rates/test_broken_periods.py::test_a_broken_period_is_written_where_it_is_stated`, `tests/integration/test_swaps_and_caps_in_a_run.py::test_a_broken_period_is_paid_at_what_it_reads`

## V45-F21: No option model for an underlying that may be negative, or quoted in normal volatility

*missing functionality, major; phase 1; **Fixed***

- **Where.** alphalab/options/pricing.py, model.py
- **What it is for.** Price options.
- **Expected.** CME Clearing moved crude oil options to Bachelier's normal model from the margin cycle of 22 April 2020 (advisory 20-171), so that prices and strikes could be negative.
- **Observed.** Black-Scholes and the lattice only, and a contract must have a positive strike.
- **To see it.** The two members of PricingModel.
- **What it costs.** Options on spreads, energy and rates cannot be priced, implied or hedged.
- **Who meets it.** Energy, spread and interest-rate options
- **Solution.** The normal model: price, greeks and implied volatility, at any strike.
- **What must hold.** Its closed form, parity, finite differences, and an inversion round trip through zero.
- **What was done.** Bachelier's normal model prices, hedges and implies at any strike, and a contract may say its underlying can be below zero (ADR-0112).
- **Held by.** `tests/unit/options/test_normal_model.py::test_it_is_worth_the_expectation_of_what_it_pays`, `tests/unit/options/test_normal_model.py::test_one_at_the_money_is_two_fifths_of_a_deviation`, `tests/unit/options/test_normal_model.py::test_a_call_less_a_put_is_the_forward_less_the_strike`, `tests/unit/options/test_normal_model.py::test_each_sensitivity_is_the_change_it_says`, `tests/unit/options/test_normal_model.py::test_a_volatility_is_found_again_from_its_price_on_either_side_of_nothing`, `tests/unit/options/test_normal_model.py::test_a_price_no_volatility_reaches_is_refused`, `tests/unit/options/test_normal_model.py::test_a_lognormal_model_refuses_a_strike_no_lognormal_price_reaches`, `tests/unit/options/test_normal_model.py::test_a_contract_says_that_its_strike_may_be_below_nothing`, `tests/integration/test_options_struck_below_nothing.py::test_one_settled_in_cash_pays_how_far_it_went`, `tests/integration/test_options_struck_below_nothing.py::test_one_that_delivers_gives_the_future_at_its_strike`, `tests/integration/test_options_struck_below_nothing.py::test_what_is_struck_there_says_so_and_is_written_where_it_does`, `tests/integration/test_margin_option_repricing.py::test_an_option_struck_below_nothing_is_not_repriced_by_a_lognormal_model`

## V45-F22: Monte Carlo prices two payoffs and no other

*architectural limitation, moderate; phase 1; **Fixed***

- **Where.** alphalab/options/models/monte_carlo.py
- **What it is for.** Price by simulation.
- **Expected.** A payoff is a function of a path; an average, a digital or a lookback is a researcher's to write.
- **Observed.** 'payoff is a EuropeanPayoff or a BarrierPayoff': the set is closed.
- **To see it.** Any other class passed as the payoff.
- **What it costs.** Path-dependent ideas need a change to the engine.
- **Who meets it.** Derivatives research
- **Solution.** A payoff protocol over the path, with the shipped two as they are and an average, a digital and a lookback beside them.
- **What must hold.** The arithmetic average against its control, a digital against its closed form, the shipped two to the byte, and a payoff of the caller's own.
- **What was done.** monte_carlo_price takes any object that says what a path pays; an average, a digital and a lookback are three (ADR-0112).
- **Held by.** `tests/unit/options/test_payoffs_of_a_path.py::test_a_digital_is_worth_the_chance_of_its_amount`, `tests/unit/options/test_payoffs_of_a_path.py::test_a_geometric_average_is_lognormal_and_has_its_formula`, `tests/unit/options/test_payoffs_of_a_path.py::test_an_arithmetic_average_is_the_higher_of_the_two_and_its_forward_is_the_mean_forward`, `tests/unit/options/test_payoffs_of_a_path.py::test_an_average_begins_at_the_step_it_says_and_may_be_the_strike`, `tests/unit/options/test_payoffs_of_a_path.py::test_a_lookback_struck_at_the_start_is_one_that_floats_and_the_distance_between`, `tests/unit/options/test_payoffs_of_a_path.py::test_a_payoff_of_the_callers_own_is_priced_as_any_other_is`, `tests/unit/options/test_payoffs_of_a_path.py::test_each_payoff_names_every_term_it_is_worth_something_by`, `tests/unit/options/test_payoffs_of_a_path.py::test_what_is_no_payoff_is_refused`

## V45-F23: Quantities are cut at six decimals, and smaller orders vanish

*bug, major; phase 1; **Fixed***

- **Where.** alphalab/allocation/sizing.py QUANTITY_QUANTUM
- **What it is for.** Size orders.
- **Expected.** An order for 0.00012345 bitcoin on a venue whose lot is 0.00000001 is for that.
- **Observed.** 0.000123 is bought; 0.0000005 buys nothing and nobody is told.
- **To see it.** A LotSpecification of 0.00000001 and either order.
- **What it costs.** Positions differ from what was decided, and the smallest are never made, silently.
- **Who meets it.** Crypto venues that trade to eight decimals
- **Solution.** Size to the finer of a millionth and the declared lot.
- **What must hold.** Both orders whole; an instrument with no finer lot unchanged.
- **What was done.** A quantity is cut as finely as the lot is written where that is finer than a millionth, whatever sizes it.
- **Held by.** `tests/integration/test_quantities_as_fine_as_the_lot.py::test_an_order_for_so_much_of_a_coin_is_for_that`, `tests/integration/test_quantities_as_fine_as_the_lot.py::test_a_weight_is_reached_as_finely_as_the_lot_allows`, `tests/integration/test_quantities_as_fine_as_the_lot.py::test_an_instrument_with_no_finer_lot_is_sized_as_it_was`, `tests/integration/test_quantities_as_fine_as_the_lot.py::test_every_model_says_what_it_sizes_before_it_is_cut`

## V45-F24: History before 1970 is refused

*bug, moderate; phase 1; **Fixed***

- **Where.** alphalab/market/validation.py
- **What it is for.** Refuse malformed records.
- **Expected.** A daily bar of 1929 is a bar.
- **Observed.** MarketValidationError: 'Invalid timestamp for bar' for any instant at or before the epoch.
- **To see it.** Four daily bars from October 1929.
- **What it costs.** No study can include the interwar years, Bretton Woods or the 1960s.
- **Who meets it.** Long-horizon and macroeconomic research
- **Solution.** Accept any finite instant.
- **What must hold.** A run across the epoch, on every driver, with its calendar.
- **What was done.** Any finite instant but zero, on data, intents, executions, timers and replays.
- **Held by.** `tests/integration/test_history_before_1970.py::test_october_1929_trades_as_any_month_does`, `tests/integration/test_history_before_1970.py::test_a_run_across_the_epoch_settles_by_its_venues_calendar`, `tests/integration/test_history_before_1970.py::test_an_instant_is_any_finite_one_but_the_one_nobody_set`

## V45-F25: A package cannot state the price it will pay

*missing functionality, moderate; phase 1; **Fixed***

- **Where.** alphalab/runtime/_pipeline/packages.py
- **What it is for.** Trade legs together or not at all.
- **Expected.** A spread is bought at 2.00 or better.
- **Observed.** 'A package is a market order': a limit is refused.
- **To see it.** A PACKAGE intent with OrderTerms.limit.
- **What it costs.** Spreads and combinations fill at whatever the next instant shows.
- **Who meets it.** Futures spreads, option combinations, pairs
- **Solution.** A limit on the package's net price, tested with every leg at its turn.
- **What must hold.** Fills at or better than the limit and not above it, long and short, and rests under a declared remainder.
- **What was done.** A package may be a limit order at a net price, filled whole at it or better and resting until then (ADR-0110).
- **Held by.** `tests/integration/test_a_package_has_a_price.py::test_it_is_bought_at_its_limit_or_better_and_rests_until_then`, `tests/integration/test_a_package_has_a_price.py::test_it_is_sold_for_its_limit_or_more`, `tests/integration/test_a_package_has_a_price.py::test_one_that_is_paid_to_take_has_a_price_below_nothing`, `tests/integration/test_a_package_has_a_price.py::test_what_a_unit_is_worth_is_in_the_price`, `tests/integration/test_a_package_has_a_price.py::test_what_trading_costs_is_held_to_the_limit_as_any_orders_is`, `tests/integration/test_a_package_has_a_price.py::test_one_good_for_the_day_ends_with_it`, `tests/integration/test_a_package_has_a_price.py::test_one_the_market_shows_too_little_for_rests_and_is_not_withdrawn`, `tests/integration/test_a_package_has_a_price.py::test_only_packages_at_one_price_net`, `tests/integration/test_a_package_has_a_price.py::test_a_run_saved_while_one_rests_fills_it_as_it_would_have`, `tests/integration/test_a_package_has_a_price.py::test_what_cannot_be_held_to_one_price_is_refused`

## V45-F26: A short sale's price test cannot be stated

*missing functionality, moderate; phase 1; **Fixed***

- **Where.** alphalab/instrument/controls.py; alphalab/runtime/_pipeline
- **What it is for.** Hold orders to a venue's rules.
- **Expected.** After a fall of 10% a short sale in the United States must be priced above the national best bid that day and the next (Regulation SHO, rule 201).
- **Observed.** A ban can be stated, by borrow of nothing from a date; a price test cannot.
- **To see it.** BorrowTerms, and TradingControls' fields.
- **What it costs.** Shorts into a falling market fill where the rule would have held them back.
- **Who meets it.** United States; markets with a tick rule
- **Solution.** A dated control: short sales only above the best bid.
- **What must hold.** At and above the bid, during and after its interval; a sale of what is held is not a short sale.
- **What was done.** ShortSaleTest states the rule, declared or delivered: refused at the bid when placed, and waiting when already working (ADR-0105).
- **Held by.** `tests/integration/test_a_locked_limit_and_a_short_sales_price.py::test_a_short_is_offered_where_the_rule_lets_it_be`, `tests/integration/test_a_locked_limit_and_a_short_sales_price.py::test_a_market_order_that_would_be_short_is_refused_and_a_sale_of_what_is_held_is_not`, `tests/integration/test_a_locked_limit_and_a_short_sales_price.py::test_a_short_already_working_waits_while_the_rule_is_in_force`, `tests/integration/test_a_locked_limit_and_a_short_sales_price.py::test_a_limit_the_market_rose_past_takes_nothing_until_it_is_the_better_offer`, `tests/integration/test_a_locked_limit_and_a_short_sales_price.py::test_a_package_with_a_short_leg_is_refused_under_the_rule`, `tests/integration/test_a_locked_limit_and_a_short_sales_price.py::test_a_strategy_reads_the_rule_in_force`

## V45-F27: One limit on position and order size for every instrument

*missing functionality, moderate; phase 1; **Fixed***

- **Where.** alphalab/risk/limits.py
- **What it is for.** Limit orders and positions.
- **Expected.** An exchange's position limit is per contract.
- **Observed.** PositionLimit and OrderSizeLimit are one pair of figures for the whole account.
- **To see it.** The fields of RiskLimits.
- **What it costs.** A book of bitcoin and shares needs one figure loose enough for both, which limits neither.
- **Who meets it.** Multi-asset accounts; futures under exchange limits
- **Solution.** Limits by instrument beside the account's.
- **What must hold.** The tighter of the two binds, by instrument; none stated, unchanged.
- **What was done.** RiskLimits.instruments holds an InstrumentLimit each, beside the account's (ADR-0105).
- **Held by.** `tests/integration/test_an_instruments_own_limits.py::test_each_limit_refuses_what_is_beyond_it_and_binds_its_instrument_alone`, `tests/integration/test_an_instruments_own_limits.py::test_a_position_counts_what_is_working_and_a_reduction_is_never_refused`, `tests/integration/test_an_instruments_own_limits.py::test_the_accounts_limit_still_binds_where_it_is_the_tighter`, `tests/integration/test_an_instruments_own_limits.py::test_a_forced_sale_goes_in_orders_as_large_as_the_instrument_takes`, `tests/integration/test_an_instruments_own_limits.py::test_a_limit_on_what_the_registry_does_not_hold_is_refused`, `tests/integration/test_an_instruments_own_limits.py::test_they_are_written_only_where_there_are_any`

## V45-F28: Rates compounded simply or by the business day cannot be stated

*missing functionality, minor; phase 1; **Fixed***

- **Where.** alphalab/conventions/rates.py Compounding
- **What it is for.** Say how a rate compounds.
- **Expected.** Deposits and bills accrue simply; Brazil's rates compound daily over 252 business days.
- **Observed.** Annual, semi-annual, quarterly, monthly and continuous.
- **To see it.** The members of Compounding.
- **What it costs.** A zero rate read off a curve cannot be stated as its market quotes it.
- **Who meets it.** Money markets; Brazil
- **Solution.** Two members, appended.
- **What must hold.** Growth and discount against hand arithmetic, each inverse of the other.
- **What was done.** Compounding.SIMPLE and Compounding.DAILY. The finding was wrong of Brazil, whose rate is annual over a BUSINESS_252 year and could be stated already (ADR-0112).
- **Held by.** `tests/unit/conventions/test_conventions.py::test_simple_interest_is_on_the_principal_alone`, `tests/unit/conventions/test_conventions.py::test_a_daily_rate_adds_a_365th_of_itself_each_day`, `tests/unit/conventions/test_conventions.py::test_a_brazilian_rate_is_annual_over_a_year_of_252_business_days`, `tests/unit/conventions/test_conventions.py::test_compounding_and_discounting_are_reciprocal`, `tests/unit/rates/test_curve.py::test_a_zero_rate_under_any_compounding_is_the_discount_factor_it_was_read_from`, `tests/unit/macro/test_bond.py::test_a_rate_that_is_no_coupon_schedule_is_refused`

## V45-F29: Only prices are ingested from a table

*missing functionality, moderate; phase 1; **Fixed***

- **Where.** alphalab/data/ingestion.py
- **What it is for.** Turn a file into a dataset with provenance.
- **Expected.** Dividends, splits, borrow, rates and fundamentals arrive in files too, and need the same evidence.
- **Observed.** Bars, quotes and trades. The rest is built by hand, and its source is recorded nowhere.
- **To see it.** The members of RecordType.
- **What it costs.** The inputs that decide a backtest's cash are the ones without provenance.
- **Who meets it.** Everyone
- **Solution.** Declared columns for a table of dated events, read into the schedule's own types with the digest of the file.
- **What must hold.** A table read twice is one identity; a malformed row is refused by line; a run built from it cites it.
- **What was done.** read_dated reads a table of dividends, splits, exchange rates, funding, borrow or fixings into the schedule's own records, each refused row by its line, with a version a run's provenance cites (ADR-0116). The finding was partly wrong: observations, events and fundamentals already had readers of their own (alphalab.api.ingest_observations, ingest_events, ingest_fundamentals), which the archaeology did not count.
- **Held by.** `tests/integration/test_what_a_run_is_paid_comes_from_a_file.py::test_each_row_is_a_dividend_or_is_refused_by_its_line`, `tests/integration/test_what_a_run_is_paid_comes_from_a_file.py::test_a_table_read_twice_is_one_version_and_read_otherwise_another`, `tests/integration/test_what_a_run_is_paid_comes_from_a_file.py::test_a_run_is_paid_what_the_files_say_and_cites_them`, `tests/integration/test_what_a_run_is_paid_comes_from_a_file.py::test_rates_funding_borrow_and_fixings_arrive_in_files_too`, `tests/integration/test_what_a_run_is_paid_comes_from_a_file.py::test_a_source_that_contradicts_itself_or_says_nothing_is_refused`

## V45-F30: The paper venue books a contract as a share

*missing functionality, moderate; phase 1; **Fixed***

- **Where.** alphalab/broker/paper.py
- **What it is for.** Stand in for a venue.
- **Expected.** A future moves no notional and a unit is worth its multiple.
- **Observed.** The mirror pays price x quantity in cash for every instrument.
- **To see it.** A paper fill of a future, and the mirror's cash.
- **What it costs.** The mirror's cash cannot be compared with the book's for anything but shares.
- **Who meets it.** Paper and live rehearsal of futures and options
- **Solution.** The venue reads the instrument's economics when it is given a registry.
- **What must hold.** A future, an option and a share at the venue, cash and position equal to the portfolio's.
- **What was done.** The venue is told each symbol's economics. A contract worth no multiple of its price is settled at every fill, since no mean of its prices is worth what was paid.
- **Held by.** `tests/integration/test_what_a_contract_is_worth.py::test_the_paper_broker_holds_a_contract_at_what_it_is_worth`, `tests/integration/test_what_a_contract_is_worth.py::test_the_paper_broker_settles_an_inverse_contract_at_every_fill`

## V45-F31: A contract's multiplier is annotated as a whole number

*documentation issue, minor; phase 1; **Fixed***

- **Where.** alphalab/futures/contract.py; alphalab/options/contract.py
- **What it is for.** Describe a contract.
- **Expected.** CME's micro bitcoin future is a tenth of a bitcoin.
- **Observed.** multiplier: int. A Decimal works, and a type checker refuses it.
- **To see it.** FutureContract(..., multiplier=Decimal('0.1')) under mypy.
- **What it costs.** Small contracts are written against the types.
- **Who meets it.** Micro contracts
- **Solution.** int \| Decimal.
- **What must hold.** A tenth through a chain, a roll and a price.
- **What was done.** A multiplier is an int or a Decimal, and a provider's is carried exactly.
- **Held by.** `tests/unit/test_a_contracts_own_terms.py::test_a_multiplier_is_carried_exactly`, `tests/unit/test_a_contracts_own_terms.py::test_a_tenth_of_a_coin_ticks_and_pays_a_tenth`, `tests/unit/test_a_contracts_own_terms.py::test_a_chain_is_identified_by_a_whole_multiplier_as_it_always_was`

## V45-F32: A holder's right to convert a holding cannot be stated

*missing functionality, major; phase 1; **Fixed***

- **Where.** alphalab/instrument/terms.py; alphalab/strategy/events.py IntentKind.EXERCISE
- **What it is for.** Carry out what a holder may do.
- **Expected.** A convertible bond is exchanged for its shares, a depositary receipt for the share it stands for, and an ETF's unit for its basket, when the holder says so.
- **Observed.** An issuer's exchange can be scheduled before the run; the holder's own, at an instant it chooses, exists only for an option.
- **To see it.** EXERCISE on a bond: 'declares no OptionTerms'.
- **What it costs.** Convertible arbitrage, receipt arbitrage and creation-redemption arbitrage cannot close the way they are meant to.
- **Who meets it.** Convertible bonds; ADRs and GDRs; ETFs
- **Solution.** Conversion terms on any record: what a unit becomes, the cash with it, and when.
- **What must hold.** Each of the three, long only, inside and outside its window, basis carried and cash by hand.
- **What was done.** InstrumentRecord.conversion states what a unit becomes, and IntentKind.CONVERT does it at the holder's instant, both ways, covering a short (ADR-0111).
- **Held by.** `tests/integration/test_a_holder_converts_what_it_holds.py::test_a_convertible_bond_becomes_its_shares_at_what_it_cost`, `tests/integration/test_a_holder_converts_what_it_holds.py::test_shares_sold_short_against_a_bond_are_covered_by_converting_it`, `tests/integration/test_a_holder_converts_what_it_holds.py::test_the_short_is_covered_as_far_as_the_shares_go`, `tests/integration/test_a_holder_converts_what_it_holds.py::test_one_strategys_shares_meet_anothers_short_in_the_account_and_not_in_their_own`, `tests/integration/test_a_holder_converts_what_it_holds.py::test_part_of_a_share_is_paid_for_and_the_window_is_kept`, `tests/integration/test_a_holder_converts_what_it_holds.py::test_a_receipt_is_cancelled_for_its_shares_in_their_own_currency`, `tests/integration/test_a_holder_converts_what_it_holds.py::test_shares_are_deposited_for_receipts_that_are_dearer`, `tests/integration/test_a_holder_converts_what_it_holds.py::test_units_are_redeemed_for_their_basket_and_its_cash`, `tests/integration/test_a_holder_converts_what_it_holds.py::test_units_are_made_of_the_basket_and_sold_where_they_are_dearer`, `tests/integration/test_a_holder_converts_what_it_holds.py::test_units_are_made_to_deliver_against_a_short_of_them`, `tests/integration/test_a_holder_converts_what_it_holds.py::test_a_run_saved_between_goes_on_to_the_same_result`, `tests/integration/test_a_holder_converts_what_it_holds.py::test_what_is_received_later_is_not_sold_before_it_arrives`, `tests/integration/test_a_holder_converts_what_it_holds.py::test_a_split_restates_the_terms_or_stops_the_run`, `tests/integration/test_a_holder_converts_what_it_holds.py::test_what_the_terms_or_the_holding_do_not_allow_moves_nothing`, `tests/integration/test_a_holder_converts_what_it_holds.py::test_a_strategy_converts_its_own_and_not_anothers`, `tests/integration/test_a_holder_converts_what_it_holds.py::test_the_terms_are_written_only_where_they_are_stated`

## V45-F33: Vanilla rate options have no terms and no value

*missing functionality, moderate; phase 1; **Fixed***

- **Where.** alphalab/rates
- **What it is for.** Book and value rates instruments.
- **Expected.** A cap pays each fixing's excess over its strike; a swaption is worth its annuity times an option on the forward swap rate.
- **Observed.** 'A cap or a floor on a floating rate' is listed as not here, and nothing names a swaption.
- **To see it.** docs/RATES.md, Not here.
- **What it costs.** Hedges of floating debt and rate-volatility views cannot be held.
- **Who meets it.** Rates everywhere
- **Solution.** Caps and floors by declared terms, booked from fixings; caps, floors and swaptions valued by Black's and the normal model off stated curves.
- **What must hold.** Cap less floor is the swap; the published closed forms; booked payments by hand.
- **What was done.** CapFloorTerms are held and pay by their fixings; caps, floors and swaptions are valued by a model the caller states; a swaption in a run is an option on the swap (ADR-0113).
- **Held by.** `tests/unit/rates/test_rate_options.py::test_hulls_caplet`, `tests/unit/rates/test_rate_options.py::test_hulls_swaption`, `tests/unit/rates/test_rate_options.py::test_a_cap_less_a_floor_is_the_swap_that_pays_the_strike`, `tests/unit/rates/test_rate_options.py::test_a_payers_right_less_a_receivers_is_the_swap`, `tests/unit/rates/test_rate_options.py::test_a_rate_that_is_known_is_worth_what_it_pays`, `tests/unit/rates/test_rate_options.py::test_a_rate_learned_day_by_day_has_less_and_less_left_to_move`, `tests/unit/rates/test_rate_options.py::test_a_rate_below_nothing_takes_a_model_that_goes_there`, `tests/unit/rates/test_rate_options.py::test_a_model_of_the_callers_own_is_read_as_any_other`, `tests/unit/rates/test_rate_options.py::test_what_is_no_cap_or_swaption_is_refused`, `tests/integration/test_swaps_and_caps_in_a_run.py::test_a_cap_pays_what_each_fixing_is_above_it`, `tests/integration/test_swaps_and_caps_in_a_run.py::test_a_right_to_a_swap_is_an_option_struck_at_nothing`

## V45-F34: A contract on realized variance has no value before it settles

*missing functionality, minor; phase 1; **Fixed***

- **Where.** alphalab/options
- **What it is for.** Value volatility products.
- **Expected.** A variance swap is worth what has been realized and what the smile implies of the rest.
- **Observed.** Nothing computes either; the contract can be held only at a price supplied from outside.
- **To see it.** A search of the package for 'variance swap'.
- **What it costs.** Dispersion and volatility-premium research prices its main instrument elsewhere.
- **Who meets it.** Equity and index volatility
- **Solution.** Realized variance under a stated convention, the fair strike replicated from a smile, and the value between.
- **What must hold.** A flat smile's fair strike is its variance; accrual by hand.
- **What was done.** Realized variance under a stated convention, what a smile or a strip implies of the rest, and the value of both together; a variance swap in a run is a forward on what is realized (ADR-0114).
- **Held by.** `tests/unit/options/test_variance.py::test_what_is_realized_is_counted_as_the_contract_says`, `tests/unit/options/test_variance.py::test_a_flat_smiles_fair_variance_is_its_own`, `tests/unit/options/test_variance.py::test_a_skewed_smiles_is_gatherals_integral_over_d2`, `tests/unit/options/test_variance.py::test_hestons_expected_variance_is_read_back_from_its_own_options`, `tests/unit/options/test_variance.py::test_a_venues_strikes_say_the_same_the_closer_they_are`, `tests/unit/options/test_variance.py::test_a_swap_goes_from_what_is_implied_to_what_was_realized`, `tests/unit/options/test_variance.py::test_what_is_no_variance_is_refused`, `tests/integration/test_a_variance_swap_in_a_run.py::test_it_is_worth_its_two_parts_each_day_and_what_was_realized_at_the_end`

## V45-F35: A book of futures reads their notional as its equity

*bug, major; phase 1; **Fixed***

- **Where.** alphalab/rebalancing/capital.py AccountEquity
- **What it is for.** Say what the account is worth, for a strategy that sizes itself by it.
- **Expected.** A million in cash and one index future worth 250,000 is a million: every mark has paid the future's gain in cash.
- **Observed.** 1,250,000: the position's quantity x price x multiplier is added to the cash.
- **To see it.** AccountEquity('USD').amount on a context holding one future of fifty at 5,000.
- **What it costs.** A rebalanced futures book sizes itself on several times its capital, and more so the more it holds: each rebalance raises the next.
- **Who meets it.** Rebalanced portfolios holding futures or perpetuals
- **Solution.** Leave out what settles its gains as cash; the cash has them.
- **What must hold.** The equity of a book holding a future is its cash, at every slice.
- **What was done.** What settles its gains as cash adds nothing beyond them.
- **Held by.** `tests/integration/test_what_a_contract_is_worth.py::test_a_books_equity_counts_a_futures_gains_and_not_its_notional`

## V45-F36: Two option strikes half a tick apart share one identifier

*bug, major; phase 1; **Fixed***

- **Where.** alphalab/options/contract.py occ_symbol
- **What it is for.** A symbol unique per underlying, expiry, type and strike, used as the position's asset id.
- **Expected.** EUR/USD calls struck at 1.0800 and 1.0805 are two contracts.
- **Observed.** Both are 6E_20261218_C_00001080: the strike is rounded to a thousandth.
- **To see it.** occ_symbol of the two contracts.
- **What it costs.** A spread between them reads one premium for both legs, and a book holds the two as one position.
- **Who meets it.** Options on currency futures, on yen futures, and on anything quoted below a few units
- **Solution.** Write the rest of a finer strike's digits after a point; leave every other symbol as it is.
- **What must hold.** Strikes at and between thousandths; a spread's profit from its two premiums.
- **What was done.** A strike finer than a thousandth keeps its digits; every other symbol is what it was.
- **Held by.** `tests/unit/test_a_contracts_own_terms.py::test_a_strikes_code_is_its_own`, `tests/unit/test_a_contracts_own_terms.py::test_a_spread_of_neighbouring_strikes_reads_two_prices`

## V45-F37: A chain takes two contracts of one month under one symbol

*bug, major; phase 1; **Fixed***

- **Where.** alphalab/futures/chain.py ContractChain; alphalab/futures/contract.py futures_symbol
- **What it is for.** The listed contracts of one root, whose bars are read by their symbols.
- **Expected.** Two VIX futures expiring in one December are told apart, or refused.
- **Observed.** Accepted, both as VX_202612: each reads the other's bars, open interest and margin.
- **To see it.** ContractChain('VX', (expiring 9 December, expiring 16 December)).
- **What it costs.** A continuous series over weekly or daily contracts is spliced from the wrong prices without a word.
- **Who meets it.** Weekly and daily futures: volatility, power, gas
- **Solution.** A contract that shares its month says which it is, and a chain refuses two of one symbol.
- **What must hold.** Refused unnamed, accepted named, a month's only contract named as before.
- **What was done.** FutureContract.series tells them apart, and a chain refuses two of one symbol.
- **Held by.** `tests/unit/test_a_contracts_own_terms.py::test_two_contracts_of_one_month_are_named_apart_or_refused`, `tests/unit/test_a_contracts_own_terms.py::test_a_months_only_contract_is_named_as_it_was`

## V45-F38: A bond that matures on a month's last day pays its other coupons early

*missing functionality, moderate; phase 1; **Fixed***

- **Where.** alphalab/macro/bond.py _schedule
- **What it is for.** A bond's coupon dates, counted back from its maturity.
- **Expected.** A Treasury note of 30 June pays on 31 December (31 CFR 356, Appendix B, I.A.3).
- **Observed.** On 30 December: the day of the month is kept, and a longer month's end cannot be stated.
- **To see it.** cash_flows of a semi-annual bond maturing on 30 June 1992.
- **What it costs.** A payment, its accrual and every price between are a day out, half the year, for each bond that ends a 30-day month.
- **Who meets it.** United States Treasuries, and any bond with month-end coupons
- **Solution.** Let a bond that matures on a month's end state that its coupons do too.
- **What must hold.** The Treasury's dates and amounts; a February maturity; a bond that does not state it unchanged.
- **What was done.** Bond.end_of_month.
- **Held by.** `tests/unit/macro/test_a_bonds_first_period.py::test_a_month_end_bond_pays_on_month_ends`, `tests/unit/macro/test_a_bonds_first_period.py::test_a_short_first_payment_is_the_treasurys`, `tests/unit/macro/test_a_bonds_first_period.py::test_what_does_not_fit_the_bond_is_refused`

## V45-F39: A roll at a price of zero stops an additive adjustment

*bug, minor; phase 1; **Fixed***

- **Where.** alphalab/futures/roll.py _spliced
- **What it is for.** Shift each earlier segment by the difference of its roll prices.
- **Expected.** A roll from 0 to 20.43 shifts the earlier bars by 20.43.
- **Observed.** DivisionByZero: the ratio, which this method does not use, is worked out as well.
- **To see it.** BACK_ADJUSTED over two segments whose outgoing roll price is 0.
- **What it costs.** A continuous series through a zero price cannot be built by the one method that has a meaning there.
- **Who meets it.** Energy and spread futures
- **Solution.** Work out only the adjustment the method uses.
- **What must hold.** The additive series at a roll price of zero.
- **What was done.** Each method works out its own.
- **Held by.** `tests/unit/futures/test_continuous_transform.py::test_a_ratio_through_zero_is_refused_and_a_difference_is_not`

## V45-F40: A package is not asked what its orders are

*bug, major; phase 1; **Fixed***

- **Where.** alphalab/runtime/_pipeline/packages.py _place_package
- **What it is for.** Approve several legs as one trade, or refuse them whole.
- **Expected.** A leg is refused for what a single order is: nothing to borrow for a short, an open margin call, units still owed.
- **Observed.** Only allocation, an FX leg's booking and the risk limits are asked. A short of 100 shares with none to borrow is refused as an order and filled in a package.
- **To see it.** An instrument whose borrow terms offer 0; sell 100 of it alone, and in a package beside a purchase.
- **What it costs.** Pairs, spreads and hedges are backtested with borrow, margin and deliveries that the same trades would not have as orders.
- **Who meets it.** Every strategy that trades packages
- **Solution.** Ask of each leg what is asked of an order, before the package is approved.
- **What must hold.** Each refusal, by an order and by a leg.
- **What was done.** Each leg is asked what an order is, before the package is approved (ADR-0106).
- **Held by.** `tests/integration/test_a_package_is_approved_whole.py::test_a_short_leg_needs_shares_to_borrow`, `tests/integration/test_a_package_is_approved_whole.py::test_a_leg_does_not_sell_what_was_bought_too_recently`, `tests/integration/test_a_package_is_approved_whole.py::test_a_package_grows_nothing_while_a_margin_call_is_open`, `tests/integration/test_a_locked_limit_and_a_short_sales_price.py::test_a_package_with_a_short_leg_is_refused_under_the_rule`

## V45-F41: A package's legs are judged as if the others were not there

*bug, critical; phase 1; **Fixed***

- **Where.** alphalab/runtime/_pipeline/packages.py _place_package
- **What it is for.** Evaluate each leg against the book with the legs before it (ADR-0062).
- **Expected.** Two legs of 60,000 on 100,000 of cash are refused, as the second of two orders is.
- **Observed.** Both are approved, and the run stops at the fill with InsufficientFundsError. A gross exposure limit of 100,000 lets a package of 120,000 through.
- **To see it.** A package of two purchases of 6,000 at 10 on an account of 100,000, with a budget that allows it.
- **What it costs.** Any limit on the book can be passed by asking for two legs as one, and a backtest can stop at a fill its own gate approved.
- **Who meets it.** Every strategy that trades packages
- **Solution.** Judge each leg on the book the legs before it leave, by the portfolio's own booking.
- **What must hold.** The cash, the gross limit and the margin of a package at their edges; a fully invested switch; a roll.
- **What was done.** Each leg is judged on the book the legs before it leave (ADR-0106).
- **Held by.** `tests/integration/test_a_package_is_approved_whole.py::test_two_legs_the_cash_cannot_pay_for_together_are_refused_and_the_run_goes_on`, `tests/integration/test_a_package_is_approved_whole.py::test_a_limit_on_the_book_reads_every_leg`, `tests/integration/test_a_package_is_approved_whole.py::test_a_fully_invested_book_goes_from_one_holding_to_another`, `tests/integration/test_a_package_is_approved_whole.py::test_a_roll_needs_no_more_margin_than_it_frees`, `tests/integration/test_a_package_is_approved_whole.py::test_a_package_the_margin_cannot_carry_is_refused_whole`, `tests/integration/test_a_package_is_approved_whole.py::test_the_run_records_each_leg_as_it_always_did_and_nothing_of_the_book_it_imagined`, `tests/integration/test_a_package_is_approved_whole.py::test_a_leg_that_stands_only_beside_the_others_is_recorded_as_it_stands_there`

## V45-F42: A deployment specification's identity leaves out its sector, issuer and country limits

*bug, major; phase 1; **Fixed***

- **Where.** alphalab/lifecycle/specification.py _rendered_risk
- **What it is for.** Identify a specification by its own content.
- **Expected.** Two specifications that differ in a limit have two identities.
- **Observed.** ClassificationLimit is not rendered: one capped at a quarter in a sector and one not capped are the same.
- **To see it.** specification_id_for with and without RiskLimits.classification.
- **What it costs.** A certificate given to one stands for the other, and a limit taken away after approval is not seen.
- **Who meets it.** Certification and portability
- **Solution.** Render each bucket's limits, and each instrument's own, where there are any.
- **What must hold.** Eight specifications that differ in one limit each; one that states none keeps the identity v4.4 gave it.
- **What was done.** Every bucket's limits and every instrument's own are part of a specification's identity.
- **Held by.** `tests/integration/test_an_instruments_own_limits.py::test_a_specification_is_identified_by_every_limit_it_carries`

## V45-F43: An order below its venue's least value is placed when it is asked for as a quantity

*bug, moderate; phase 1; **Fixed***

- **Where.** alphalab/allocation/engine.py IntentAllocator
- **What it is for.** Hold every order to its instrument's declared economics (ACC-005).
- **Expected.** minimum_notional is the smallest order value a venue accepts: 990 is refused where the least is 1,000.
- **Observed.** It is refused as a target and placed as a stated delta. Only a target reads the minimum.
- **To see it.** An instrument with minimum_notional 1,000 at a price of 10; ask for a delta of 99, and for a target of 99.
- **What it costs.** A backtest trades in sizes the venue refuses, and the way a strategy puts an order decides it.
- **Who meets it.** Every venue with a least order value: crypto pairs, odd-lot rules
- **Solution.** Ask it of the netted order, at its limit where it has one, as the lot is.
- **What must hold.** Both kinds of intent either side of the least, a sale, a limit, a contract, two strategies' netted order, a package.
- **What was done.** The netted order is held to the least value, at its limit where it has one (ADR-0107).
- **Held by.** `tests/integration/test_an_order_worth_less_than_its_venue_takes.py::test_a_quantity_and_a_target_are_held_to_the_same_least_value`, `tests/integration/test_an_order_worth_less_than_its_venue_takes.py::test_a_sale_is_held_to_it_too`, `tests/integration/test_an_order_worth_less_than_its_venue_takes.py::test_an_order_with_a_limit_is_worth_its_limit`, `tests/integration/test_an_order_worth_less_than_its_venue_takes.py::test_what_two_strategies_ask_for_together_is_one_order`, `tests/integration/test_an_order_worth_less_than_its_venue_takes.py::test_a_contract_is_worth_its_multiple`, `tests/integration/test_an_order_worth_less_than_its_venue_takes.py::test_a_package_with_a_leg_below_it_is_not_placed`

## V45-F44: A payment smaller than a cent stops the run

*bug, major; phase 1; **Fixed***

- **Where.** alphalab/backtesting/schedule.py _distribution, _funding, _interest, _borrow_fees; alphalab/runtime/_pipeline/margin.py _buy_in_charges
- **What it is for.** Book what a holding earns or costs.
- **Expected.** What rounds to nothing in its currency is not paid, and the run goes on.
- **Observed.** InvalidTransactionError: 'rounds to nothing', which ends the run.
- **To see it.** A perpetual position worth 20 dollars under a funding rate of 0.0001: a fifth of a cent.
- **What it costs.** Any run that holds a small position when a payment falls due ends there: one that scales out of a perpetual, or holds a fraction of a share.
- **Who meets it.** Perpetuals, fractional shares, small accounts
- **Solution.** Work out whether a payment is anything once rounded before it is booked.
- **What must hold.** Funding, a dividend, interest, a borrow fee and a withholding of less than a cent; a cent of funding is still booked.
- **What was done.** What a run works out for a holding is booked when it is something once rounded (ADR-0108).
- **Held by.** `tests/integration/test_a_dividend_is_earned_and_then_paid.py::test_an_hours_funding_on_twenty_dollars_does_not_stop_the_run`, `tests/integration/test_a_dividend_is_earned_and_then_paid.py::test_a_dividend_an_interest_or_a_fee_of_less_than_a_cent_is_none`, `tests/integration/test_a_dividend_is_earned_and_then_paid.py::test_tax_of_less_than_a_cent_is_not_kept`

## V45-F45: A holding exchanged for a contract that pays its gains as they are made loses its cost

*bug, moderate; phase 1; **Fixed***

- **Where.** alphalab/runtime/_pipeline/exchange.py _exchange_plan
- **What it is for.** Carry a holding's cost to what it is exchanged for (FUT-021).
- **Expected.** The account is worth the same the moment after an exchange as the moment before.
- **Observed.** Ten shares that cost 1,000 become ten of a perpetual, which is held at no cost: the account is 1,000 poorer, and reports a gain of 200 from the next price.
- **To see it.** ScheduledExchange of a share for an instrument whose settlement is PERPETUAL or FUTURES_VARIATION.
- **What it costs.** A wrong balance and a wrong gain, with nothing said.
- **Who meets it.** Corporate actions and conversions into listed derivatives
- **Solution.** Refuse it, and say to settle one at its last price and trade the other.
- **What must hold.** An exchange for a perpetual and for a future, each refused with nothing moved.
- **What was done.** An exchange that would carry a cost into, or out of, a contract that has none is refused (ADR-0111).
- **Held by.** `tests/integration/test_a_holder_converts_what_it_holds.py::test_no_cost_is_carried_into_a_contract_that_has_none`

## V45-F46: No option can settle against a price below zero

*bug, major; phase 1; **Fixed***

- **Where.** alphalab/portfolio/corporate_actions.py _settlement_value; alphalab/options/expiration.py resolve_expiration
- **What it is for.** State the value an exercise, an assignment or an expiry settles against (FUT-013).
- **Expected.** A put struck at 5 on crude oil pays 42.63 a barrel when the future settles at -37.63.
- **Observed.** InvalidTransactionError: 'a non-negative finite Decimal'. The run cannot be told what the exchange published.
- **To see it.** OptionExpiry(asset, Decimal('-37.63')).
- **What it costs.** A backtest of crude oil options through 20 April 2020 cannot be run, whatever their strikes.
- **Who meets it.** Options on energy, power and spreads
- **Solution.** Take any finite value, and let the run refuse one below zero where nothing says the underlying may be there.
- **What must hold.** A put and a call settled in cash either side of zero, one that delivers, a share refused, and the resolver outside a run.
- **What was done.** Any finite value is taken, and a run settles by one below zero where the deliverable's economics or the option's terms say it may be there (ADR-0112).
- **Held by.** `tests/integration/test_options_struck_below_nothing.py::test_a_put_struck_at_five_pays_out_when_the_price_is_below_nothing`, `tests/integration/test_options_struck_below_nothing.py::test_what_is_never_worth_less_than_nothing_is_not_settled_there`, `tests/integration/test_options_struck_below_nothing.py::test_one_settled_in_cash_pays_how_far_it_went`, `tests/unit/options/test_normal_model.py::test_an_expiry_below_nothing_is_resolved_where_the_contract_says_it_may_be`, `tests/integration/test_margin_option_repricing.py::test_while_the_underlying_is_below_nothing_an_option_is_margined_by_its_own_terms`

## V45-F47: An order in a currency the run does not settle refused the whole batch

*bug, moderate; phase 1; **Fixed***

- **Where.** alphalab/allocation/engine.py, alphalab/runtime/_pipeline/routing.py
- **What it is for.** Judge a batch of orders against the capital the budget allows.
- **Expected.** A request for an instrument in a currency the run does not settle is refused for that, and the others are judged without it.
- **Observed.** It was weighed against the budget at its own price first: a thousand shares at 2,400 yen came to 2,400,000 dollars, and every order of the batch was refused as over the budget.
- **To see it.** Two shares bought in one instant, one of them in yen, in a run that settles dollars alone. Found writing example 113.
- **What it costs.** A strategy with one instrument the run was not configured for traded nothing, and was told the wrong reason.
- **Who meets it.** Every book over more than one market
- **Solution.** Such an order commits nothing when a batch comes to more than the budget; it is then refused for its currency, as it was.
- **What must hold.** The dollar share is bought and the yen one refused by name; a batch that passed in v4.4 is recorded as v4.4 recorded it; an order too large by itself is still refused.
- **What was done.** AllocationEngine.allocate takes unplaceable, asked only of a batch over the budget.
- **Held by.** `tests/regression/test_an_order_in_another_currency_costs_the_others_nothing.py::test_the_rest_of_the_batch_is_placed_and_the_currency_is_named`, `tests/regression/test_an_order_in_another_currency_costs_the_others_nothing.py::test_one_that_passed_is_recorded_as_it_was`, `tests/regression/test_an_order_in_another_currency_costs_the_others_nothing.py::test_an_order_that_is_too_much_by_itself_is_still_refused`
