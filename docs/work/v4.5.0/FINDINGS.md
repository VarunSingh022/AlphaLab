# What v4.5.0 found

Rendered by `docs/audit/scripts/programme_v45.py` from `findings.json` beside it; never
edited by hand.

What the archaeology (phase 1), the strategy experiments (phase 2) and the hardening
(phase 3) found: what was expected, what happened, how to see it, what it costs a
researcher, and what became of it.

| Status | How many |
| --- | --- |
| Fixed | 111 |

| Kind | How many |
| --- | --- |
| bug | 56 |
| missing functionality | 47 |
| architectural limitation | 4 |
| documentation issue | 4 |

| Severity | How many |
| --- | --- |
| critical | 9 |
| major | 67 |
| moderate | 22 |
| minor | 13 |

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
| V45-F48 A strategy's state loses its types when a run is saved | missing functionality | major | 2 | Fixed |
| V45-F49 A run stopped when a fill came to more than the cash | bug | critical | 2 | Fixed |
| V45-F50 An account that may not be short could buy a currency and never sell it | bug | major | 2 | Fixed |
| V45-F51 An execution algorithm whose slices are as long as its bars filled nothing | bug | major | 2 | Fixed |
| V45-F52 A merger for shares could not be traded to its end | missing functionality | major | 2 | Fixed |
| V45-F53 A strategy was told how many limits its order broke, and not which | missing functionality | moderate | 2 | Fixed |
| V45-F54 An order in an auction paid nothing for its size | missing functionality | major | 2 | Fixed |
| V45-F55 What a holder pays to use a right was booked as a loss | bug | major | 2 | Fixed |
| V45-F56 Construction charged a purchase and a sale alike | missing functionality | moderate | 2 | Fixed |
| V45-F57 One rebalance in ninety had no answer when it charged its costs | bug | major | 2 | Fixed |
| V45-F58 A run saved after a holding left by no trade could not be read back | bug | major | 2 | Fixed |
| V45-F59 A short sale was charged its whole value whatever its margin terms said | missing functionality | major | 2 | Fixed |
| V45-F60 An indexed note was asked for its final index whenever it was held | bug | major | 2 | Fixed |
| V45-F61 A contract that ends early had to say so from the start | missing functionality | major | 2 | Fixed |
| V45-F62 A published rate that no deal needed stopped the run | bug | major | 2 | Fixed |
| V45-F63 A limit on a pair did not count the pair's open deals, and a currency could not be limited | bug | critical | 2 | Fixed |
| V45-F64 A dealer's line covered only one of a pair's two currencies | missing functionality | major | 2 | Fixed |
| V45-F65 News of an order did not say which request it answered | missing functionality | major | 2 | Fixed |
| V45-F66 A book of trades abroad slowed with every trade that waited to settle | bug | major | 2 | Fixed |
| V45-F67 An execution plan worked every order of a run, and one instrument one way | architectural limitation | major | 2 | Fixed |
| V45-F68 A margin call was made on half a day's prices | missing functionality | critical | 2 | Fixed |
| V45-F69 What is no collateral could not be said to be none | missing functionality | major | 2 | Fixed |
| V45-F70 A commodity held outright had no type | missing functionality | minor | 2 | Fixed |
| V45-F71 The linear program gave up within a step of its answer | bug | major | 2 | Fixed |
| V45-F72 A run under a researcher's own margin could not be saved | architectural limitation | major | 2 | Fixed |
| V45-F73 A margin call waited for a market that was shut | bug | major | 2 | Fixed |
| V45-F74 Single-name variance and volatility swaps could not be valued | missing functionality | minor | 2 | Fixed |
| V45-F75 An order could be larger than its venue takes | missing functionality | major | 2 | Fixed |
| V45-F76 A schedule's rates did not know the account's own currencies | bug | major | 2 | Fixed |
| V45-F77 Cash in another currency counted whole as collateral | missing functionality | major | 2 | Fixed |
| V45-F78 An episode could begin in the middle of what it teaches | missing functionality | major | 2 | Fixed |
| V45-F79 What a failed strategy had stayed in the account | missing functionality | major | 2 | Fixed |
| V45-F80 What one strategy sold another, neither had | bug | critical | 2 | Fixed |
| V45-F81 A seller at a limit waited with the buyer | bug | major | 2 | Fixed |
| V45-F82 Nothing said what each strategy had made | missing functionality | major | 2 | Fixed |
| V45-F83 What strategies held against each other outlived its own end | bug | major | 2 | Fixed |
| V45-F84 What was bought at an open was worth the open at the close | bug | critical | 2 | Fixed |
| V45-F85 A strategy could ask in another's name | bug | critical | 2 | Fixed |
| V45-F86 A filter could not take a series not published yet | missing functionality | major | 2 | Fixed |
| V45-F87 Units not yet delivered were counted as saleable | bug | major | 2 | Fixed |
| V45-F88 Two strategies' schedules could not be one run's | missing functionality | minor | 2 | Fixed |
| V45-F89 A run that ended owing more than it had was lost | bug | major | 2 | Fixed |
| V45-F90 A run taken up again had another name | bug | major | 2 | Fixed |
| V45-F91 What a run says it assumed left out how its account was valued | bug | major | 3 | Fixed |
| V45-F92 A mistyped quantity became as many orders as it took | bug | major | 3 | Fixed |
| V45-F93 An object that holds itself could not be saved, and did not say so | bug | minor | 3 | Fixed |
| V45-F94 A damaged save was refused under another name than the restore's | bug | minor | 3 | Fixed |
| V45-F95 A stray quotation mark in a file swallowed every row after it | bug | major | 3 | Fixed |
| V45-F96 A stream lost prices to a pause, and waited on a silent peer without end | bug | major | 3 | Fixed |
| V45-F97 A venue down for a moment, or one malformed message, ended a live stream | bug | major | 3 | Fixed |
| V45-F98 A long session kept every refusal it ever made | bug | minor | 3 | Fixed |
| V45-F99 A run built by the lab could commit no more than its cash | missing functionality | moderate | 3 | Fixed |
| V45-F100 A strategy that trades packages stopped trading at a venue | missing functionality | major | 3 | Fixed |
| V45-F101 A package waiting for its price could not be withdrawn | missing functionality | major | 3 | Fixed |
| V45-F102 A run saved with a priced package waiting told v4.4 it could go on with it | bug | major | 3 | Fixed |
| V45-F103 What a strategy placed at the close of an instant it was not told of | bug | moderate | 3 | Fixed |
| V45-F104 A guide promised word of every order's end, and one is not given | documentation issue | minor | 3 | Fixed |
| V45-F105 A search was refused at its end for a reason that was not its own | documentation issue | minor | 3 | Fixed |
| V45-F106 A hedged pair was refused by a limit on net exposure it keeps to | bug | major | 3 | Fixed |
| V45-F107 A session exercised options its broker was never asked to | bug | critical | 3 | Fixed |
| V45-F108 An order good until an instant reached its venue without the instant | bug | major | 3 | Fixed |
| V45-F109 An amendment that moved an order's end was passed over | bug | moderate | 3 | Fixed |
| V45-F110 An order that named a venue did not say so to the one it was sent to | bug | moderate | 3 | Fixed |
| V45-F111 A strategy that names its algorithm stopped trading at a venue | missing functionality | major | 3 | Fixed |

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

## V45-F48: A strategy's state loses its types when a run is saved

*missing functionality, major; phase 2; **Fixed***

- **Where.** alphalab/strategy/protocol.py, docs/AUTHORING_STRATEGIES.md
- **What it is for.** Give a strategy back, after a restart, what it remembered.
- **Expected.** A strategy restored from a saved run goes on as the one that was never stopped.
- **Observed.** What it hands over is given back as JSON makes it: a Decimal is a string, a tuple a list, an integer key text. The guide's own check never went through the text.
- **To see it.** S45-02, iteration 5: a strategy that kept its entry price ran a whole backtest and failed on the first bar after it was restored.
- **What it costs.** A strategy that passes every test in memory fails in the middle of a live book, after the first restart.
- **Who meets it.** Every strategy that keeps an amount, a date or a tuple
- **Solution.** A base strategy that names what it keeps, each kept by the typed form a strategy's settings are.
- **What must hold.** Every kind of value goes through text and back; what cannot be kept is refused when it is saved, by its name; a state of another shape changes nothing.
- **What was done.** KeepsState keeps the attributes a strategy names, with their types, and deque joined the typed form (ADR-0117). The guide checks through the text.
- **Held by.** `tests/unit/strategy/test_kept_state.py::test_everything_named_comes_back_as_it_was`, `tests/unit/strategy/test_kept_state.py::test_it_is_the_state_protocol_and_a_plain_strategy`, `tests/unit/strategy/test_kept_state.py::test_the_text_is_the_typed_form_and_stays_so`, `tests/unit/strategy/test_kept_state.py::test_what_cannot_be_kept_is_refused_when_it_is_saved`, `tests/unit/strategy/test_kept_state.py::test_a_state_of_another_shape_changes_nothing`, `tests/unit/common/test_typed_form.py::test_everything_else_is_named_for_its_type`

## V45-F49: A run stopped when a fill came to more than the cash

*bug, critical; phase 2; **Fixed***

- **Where.** alphalab/runtime/_pipeline/working.py, alphalab/runtime/execution_pipeline.py
- **What it is for.** Fill an order at the market it meets.
- **Expected.** An order the account cannot pay for does not fill, its strategy is told, and the run goes on.
- **Observed.** InsufficientFundsError ended the run: a million placed at 100 met an open of 101.
- **To see it.** the same scenario on v4.4.0's engine and on this one: v4.4.0 raises InsufficientFundsError, Cannot withdraw 1010000.00 USD; this one ends the order and reaches the end of the data. Found by S45-03.
- **What it costs.** Ten years of backtest, or a paper session, ended by one gap with nothing bought.
- **Who meets it.** Every account that invests most of its cash
- **Solution.** The order, the whole package or the algorithm's child ends unfilled and says why; what a venue reports is booked as it was.
- **What must hold.** An order, a package and a child end and the strategy is told; what was set aside is free; every driver does the same, and a run restored after it goes on to the same result.
- **What was done.** The fill does not happen, the order ends with the reason in its strategy's on_order, and the run goes on (ADR-0118).
- **Held by.** `tests/regression/test_what_cannot_be_paid_for_is_not_bought.py::test_the_order_ends_its_strategy_is_told_and_the_run_goes_on`, `tests/regression/test_what_cannot_be_paid_for_is_not_bought.py::test_what_it_would_have_bought_is_there_for_the_order_beside_it`, `tests/regression/test_what_cannot_be_paid_for_is_not_bought.py::test_the_fee_counts`, `tests/regression/test_what_cannot_be_paid_for_is_not_bought.py::test_a_package_one_leg_of_which_cannot_be_paid_for_fills_no_leg`, `tests/regression/test_what_cannot_be_paid_for_is_not_bought.py::test_an_algorithms_child_that_cannot_be_paid_for_is_refused_and_the_rest_goes_on`

## V45-F50: An account that may not be short could buy a currency and never sell it

*bug, major; phase 2; **Fixed***

- **Where.** alphalab/allocation/engine.py, alphalab/runtime/_pipeline/routing.py
- **What it is for.** Keep a long-only account from selling what it does not hold.
- **Expected.** A sale of euros is held to the euros the account has.
- **Observed.** It was refused as a short: a deal of two currencies opens no position, and long-only looked for one.
- **To see it.** the same scenario on v4.4.0's engine and on this one: v4.4.0 buys 100,000 euros and refuses the sale of 60,000, 'Long-only: a delta of -60000'; this one sells them. Found by S45-03.
- **What it costs.** A long-only book over two currencies could change money one way.
- **Who meets it.** Every long-only account that settles more than one currency
- **Solution.** Long-only asks nothing of a sale that pays a currency for another; the rule on the currency's own cash by the value date stands.
- **What must hold.** A spot and a forward: what is held is sold, and what is not is refused for the cash, with what there is.
- **What was done.** A sale that pays a currency out of the account's cash is judged by that cash (ADR-0118).
- **Held by.** `tests/regression/test_what_cannot_be_paid_for_is_not_bought.py::test_an_account_that_may_not_be_short_sells_a_currency_it_holds`

## V45-F51: An execution algorithm whose slices are as long as its bars filled nothing

*bug, major; phase 2; **Fixed***

- **Where.** alphalab/backtesting/algorithmic.py
- **What it is for.** Work a parent order in children over the market's records.
- **Expected.** A child placed for a slice trades in the bar that is that slice.
- **Observed.** Every child expired at the bar's close, before the bar was read: none of 4,000 was filled in four daily slices over daily bars.
- **To see it.** the same scenario on v4.4.0's engine and on this one: v4.4.0 fills 0 of 4,000, and this one 4,000. Found by S45-02.
- **What it costs.** A schedule at the resolution of its own data does nothing, and says only that its children expired.
- **Who meets it.** Execution plans over bars
- **Solution.** A bar that is a child's whole slice, and opened no sooner than the child was there, is read before the child expires.
- **What must hold.** Four daily slices over daily bars fill; a longer slice, a quote, and a bar that opened before the child behave as v4.4 had them.
- **What was done.** A child whose slice is the bar that has just closed has its turn first.
- **Held by.** `tests/regression/test_a_slice_as_long_as_its_bar_trades.py::test_four_slices_over_four_bars_are_four_fills`, `tests/regression/test_a_slice_as_long_as_its_bar_trades.py::test_a_volume_profile_of_a_slice_a_bar`, `tests/regression/test_a_slice_as_long_as_its_bar_trades.py::test_a_limit_child_has_its_bar_and_goes_with_its_slice`, `tests/regression/test_a_slice_as_long_as_its_bar_trades.py::test_what_a_thin_bar_leaves_is_caught_up_with`

## V45-F52: A merger for shares could not be traded to its end

*missing functionality, major; phase 2; **Fixed***

- **Where.** alphalab/portfolio/engine.py, alphalab/runtime/execution_pipeline.py
- **What it is for.** Exchange a holding as its issuer does.
- **Expected.** Shares delivered to an account that is short of them cover the short.
- **Observed.** InvalidTransactionError stopped the run: an exchange does not net opposite holdings.
- **To see it.** the same scenario on v4.4.0's engine and on this one: v4.4.0 stops, and this one closes both legs for the 1,000 the spread was worth. Found by S45-04.
- **What it costs.** Merger arbitrage, long the target and short the buyer, could be opened and never closed.
- **Who meets it.** Every trade between two companies one of which buys the other
- **Solution.** What is delivered closes what is owed, at the cost it carries, as a holder's own conversion does.
- **What must hold.** Both legs close at the spread; part of a short, and more than it; two strategies each by its own book; shares that come later.
- **What was done.** An issuer's exchange covers a short at the cost the shares carry, and the covering is recorded as a trade (ADR-0119).
- **Held by.** `tests/integration/test_holding_exchanges.py::test_a_stock_for_stock_merger_carries_the_basis_and_realizes_nothing`, `tests/integration/test_holding_exchanges.py::test_a_cash_and_stock_merger_realizes_the_cash_against_its_share_of_the_basis`, `tests/integration/test_holding_exchanges.py::test_a_cash_merger_closes_the_holding_for_its_cash`, `tests/integration/test_holding_exchanges.py::test_a_short_holder_owes_the_new_shares_and_pays_the_cash`, `tests/integration/test_holding_exchanges.py::test_a_leg_the_book_is_short_of_covers_the_short`, `tests/integration/test_holding_exchanges.py::test_a_short_that_becomes_a_short_of_what_is_held_reduces_it`

## V45-F53: A strategy was told how many limits its order broke, and not which

*missing functionality, moderate; phase 2; **Fixed***

- **Where.** alphalab/strategy/events.py, alphalab/runtime/_pipeline/feedback.py
- **What it is for.** Tell a strategy what became of its order.
- **Expected.** A refusal names each limit, what the order came to and what is allowed.
- **Observed.** 'Rejected due to 1 constraint violations.'
- **To see it.** the same scenario on v4.4.0's engine and on this one: v4.4.0's event has no such field. Found by S45-05.
- **What it costs.** A strategy could not ask for what would fit without rebuilding the account's limits itself.
- **Who meets it.** Every strategy that answers a refusal
- **Solution.** OrderEvent.breached, for an order, a package, and one asked for from on_fill or on_order, a saved run included.
- **What must hold.** Each of the three ways to ask is told the rule, the figure and the limit, and asks for what fits; a run saved before the telling tells it after.
- **What was done.** OrderEvent.breached names them, however the order was asked for; OrderNews carries them across a restart (ADR-0098 as amended).
- **Held by.** `tests/regression/test_a_refusal_says_which_limit.py::test_it_is_told_each_rule_what_it_came_to_and_what_is_allowed`, `tests/regression/test_a_refusal_says_which_limit.py::test_a_refusal_still_to_be_told_keeps_its_limits_when_the_run_is_saved`, `tests/regression/test_a_refusal_says_which_limit.py::test_news_that_names_no_limit_is_written_as_it_was`

## V45-F54: An order in an auction paid nothing for its size

*missing functionality, major; phase 2; **Fixed***

- **Where.** alphalab/execution/simulator.py, alphalab/execution/costs.py
- **What it is for.** Price a fill by what the run declares it costs.
- **Expected.** A run can say what an order does to the opening or the closing auction.
- **Observed.** Ninety shares and nine thousand both filled at the close, whatever impact was declared, and nothing said so.
- **To see it.** the same scenario on v4.4.0's engine and on this one: both engines fill both at 100 under a square-root impact, and v4.4.0 has nothing that changes it. Found by S45-05.
- **What it costs.** An idea that lives on what index funds do to a close was free of its own effect on it.
- **Who meets it.** Everything that trades in an auction at a size
- **Solution.** An impact model of two, one for trading and one for auctions, and the guide says what an auction order pays.
- **What must hold.** A tenth of the day's volume moves the open and the close against whoever asks; a run that says nothing of auctions is what it was; a limit is held to the price the order makes.
- **What was done.** AuctionImpact states what size costs in an auction (ADR-0120).
- **Held by.** `tests/regression/test_an_auction_charges_for_size.py::test_a_tenth_of_the_day_moves_the_auction_against_whoever_asks`, `tests/regression/test_an_auction_charges_for_size.py::test_a_run_that_says_nothing_of_auctions_charges_what_it_did`, `tests/regression/test_an_auction_charges_for_size.py::test_each_half_prices_its_own_orders_and_no_others`, `tests/regression/test_an_auction_charges_for_size.py::test_a_limit_is_held_to_the_price_the_order_itself_makes`, `tests/regression/test_an_auction_charges_for_size.py::test_what_an_auction_costs_is_not_itself_a_pair`

## V45-F55: What a holder pays to use a right was booked as a loss

*bug, major; phase 2; **Fixed***

- **Where.** alphalab/instrument/conversion.py, alphalab/runtime/_pipeline/conversions.py
- **What it is for.** Turn what is held into what it is a claim on.
- **Expected.** A right bought at 54 pence and used for 120 is a share that cost 174.
- **Observed.** The 120 could be stated only as a fee: a loss on the day, and a gain of as much when the share was sold. And a right that lapsed for nothing stopped the run, which asked what it is converted into afterwards.
- **To see it.** S45-06, iteration 3, on this release's own conversions (ADR-0111): the covering trade said it had made 126,500 where it had made 6,500. v4.4.0 has no conversions.
- **What it costs.** Each trade's result, and the basis of a share kept, were wrong by the whole of the price.
- **Who meets it.** Rights, warrants, and whatever is paid for to be used
- **Solution.** ConversionTerms states the price, and it goes into the cost of what is received; a holder without the cash is refused; what nobody holds afterwards needs no terms.
- **What must hold.** A share kept and a short covered each cost what was paid; the account that cannot pay keeps its right; a right that leaves the list for nothing ends at nothing.
- **What was done.** ConversionTerms.paid_per_unit, part of the cost of what is received (ADR-0111 as amended).
- **Held by.** `tests/integration/test_a_holder_converts_what_it_holds.py::test_what_a_right_costs_to_use_is_part_of_what_the_share_cost`, `tests/integration/test_a_holder_converts_what_it_holds.py::test_a_short_is_covered_at_what_the_right_and_its_use_cost`, `tests/integration/test_a_holder_converts_what_it_holds.py::test_a_right_the_account_cannot_pay_to_use_is_kept`, `tests/integration/test_a_holder_converts_what_it_holds.py::test_a_right_that_leaves_the_list_for_nothing_needs_no_terms_after_it`

## V45-F56: Construction charged a purchase and a sale alike

*missing functionality, moderate; phase 2; **Fixed***

- **Where.** alphalab/portfolio_optimizer/construction.py
- **What it is for.** Build the best book for what it costs to reach it.
- **Expected.** A tax on one side is charged on that side.
- **Observed.** LinearCosts had one rate an asset.
- **To see it.** the same scenario on v4.4.0's engine and on this one: v4.4.0 takes no second rate. Found by S45-09, where France taxes the buyer and Germany nobody.
- **What it costs.** A book bought too much where buying is taxed and sold too little where selling is not.
- **Who meets it.** France, the United Kingdom, mainland China, Korea, Taiwan, India, South Africa
- **Solution.** A rate for a sale, where it is another figure, in the quadratic and the linear solvers.
- **What must hold.** Forty drawn problems against the exact best of every orthant; one rate stated twice is one rate to the last bit, and keeps its identity.
- **What was done.** LinearCosts.sale_rates, in every solver that charges a cost (ADR-0121).
- **Held by.** `tests/unit/portfolio_optimizer/test_costs_and_lots.py::test_a_purchase_and_a_sale_may_cost_differently`, `tests/unit/portfolio_optimizer/test_costs_and_lots.py::test_a_sale_at_the_rate_of_a_purchase_is_what_one_rate_says`, `tests/unit/portfolio_optimizer/test_costs_and_lots.py::test_a_sale_that_is_dear_is_not_made_where_a_purchase_as_dear_to_others_is`, `tests/unit/portfolio_optimizer/test_linear_objectives.py::test_a_duty_on_one_side_is_charged_on_that_side`

## V45-F57: One rebalance in ninety had no answer when it charged its costs

*bug, major; phase 2; **Fixed***

- **Where.** alphalab/portfolio_optimizer/construction.py
- **What it is for.** Solve and certify a construction problem.
- **Expected.** A convex problem that can be met has an answer.
- **Observed.** NUMERICAL_FAILURE and no weights, where an asset was held at nothing or at its bound: every side the certificate asked for had been solved.
- **To see it.** the same scenario on v4.4.0's engine and on this one: v4.4.0 gives no answer to 17 of 1,500 drawn problems, and this one answers all. Found by S45-09, whose strategy stopped for it.
- **What it costs.** A strategy that asks for weights and has none fails, on some day nobody can foresee.
- **Who meets it.** Every rebalance that charges costs from a book most of which is at nothing or at a limit
- **Solution.** At such a corner a linear program asks whether any trade the constraints allow lowers the objective: none is the certificate, and one names a side that is lower.
- **What must hold.** The 23 problems that had no answer, each held to the objective at the answers of twenty problems near it; 150 more; and under a limit on a group's volatility.
- **What was done.** A certified linear program over the directions left settles a degenerate vertex (ADR-0121).
- **Held by.** `tests/unit/portfolio_optimizer/test_costs_at_a_corner.py::test_the_best_way_from_a_corner_is_found`, `tests/unit/portfolio_optimizer/test_costs_at_a_corner.py::test_every_book_at_a_corner_is_answered`, `tests/unit/portfolio_optimizer/test_costs_at_a_corner.py::test_an_answer_says_how_it_was_certified`, `tests/unit/portfolio_optimizer/test_costs_at_a_corner.py::test_it_holds_under_a_limit_on_a_groups_volatility`

## V45-F58: A run saved after a holding left by no trade could not be read back

*bug, major; phase 2; **Fixed***

- **Where.** alphalab/portfolio/engine.py, alphalab/portfolio/snapshot.py
- **What it is for.** Keep which positions wait for the market to price them.
- **Expected.** Every run that can be saved can be restored.
- **Observed.** The name of a holding that was exchanged, converted or delisted before the market priced it stayed in the list, and the reader refused a mark of something not held.
- **To see it.** the same scenario on v4.4.0's engine and on this one: v4.4.0 writes the save and answers StateDecodeError, pending_marks must list held positions. Found by S45-10.
- **What it costs.** A session stopped after an issuer's exchange was lost.
- **Who meets it.** Saved runs and sessions that hold anything an issuer exchanges
- **Solution.** An exchange, a conversion and a delivery that fails take the name away; a save that has one is read, and lets it go.
- **What must hold.** Saved and restored after every record, three ways of leaving; and a save v4.4.0's own code wrote and could not read goes on to its end.
- **What was done.** What leaves the book leaves the list, and a save that v4.4 could not read is read.
- **Held by.** `tests/regression/test_a_run_saved_after_a_holding_left_is_restored.py::test_wherever_it_is_saved_it_goes_on_to_the_same_end`, `tests/regression/test_a_run_saved_after_a_holding_left_is_restored.py::test_what_v4_4_saved_and_could_not_read_is_read`, `tests/regression/test_a_run_saved_after_a_holding_left_is_restored.py::test_marks_out_of_order_or_twice_are_still_refused`

## V45-F59: A short sale was charged its whole value whatever its margin terms said

*missing functionality, major; phase 2; **Fixed***

- **Where.** alphalab/runtime/_pipeline/margin.py, alphalab/instrument/margin.py
- **What it is for.** Charge an order in a margined instrument what its terms ask.
- **Expected.** A short of a note on a deposit commits the deposit, as a purchase on margin does.
- **Observed.** It committed the note's whole value, so an account long two notes on margin was refused the third, short beside them.
- **To see it.** the same scenario on v4.4.0's engine and on this one: v4.4.0 refuses the sale by BuyingPowerLimit, 5,006,104.85 against 2,000,000. Found by S45-11, whose butterfly held two legs of three.
- **What it costs.** A spread of two financed securities could not be opened, and half of one was held instead.
- **Who meets it.** Curve, basis and pairs trades in financed securities
- **Solution.** MarginTerms.sale_on_margin, stated by the instrument and false unless it is.
- **What must hold.** A short opens, grows and is called by its margin; without the statement it is charged as v4.4 charged it; saved and restored on every driver.
- **What was done.** MarginTerms.sale_on_margin commits a short's initial margin and not its value (ADR-0122).
- **Held by.** `tests/integration/test_a_short_is_sold_on_margin.py::test_a_short_worth_more_than_the_account_is_sold`, `tests/integration/test_a_short_is_sold_on_margin.py::test_one_whose_terms_do_not_say_so_is_charged_its_whole_value`, `tests/integration/test_a_short_is_sold_on_margin.py::test_both_halves_of_a_hedged_book_are_held`, `tests/integration/test_a_short_is_sold_on_margin.py::test_it_is_held_to_what_it_requires`, `tests/integration/test_a_short_is_sold_on_margin.py::test_the_terms_are_written_only_where_they_say_so`

## V45-F60: An indexed note was asked for its final index whenever it was held

*bug, major; phase 2; **Fixed***

- **Where.** alphalab/backtesting/rates_payments.py
- **What it is for.** Work out what a rates instrument pays over a window.
- **Expected.** A window that ends before the note does needs the index of each payment in it.
- **Observed.** The print the principal is redeemed by was asked for whatever the window, and the run refused.
- **To see it.** the same scenario on v4.4.0's engine and on this one: v4.4.0 raises "CPI's print for October 2028 is not supplied" for a note held in 2024. Found by S45-14.
- **What it costs.** An inflation-linked note could be backtested only over its whole life.
- **Who meets it.** Inflation-linked securities
- **Solution.** The final index is read where the window reaches the final payment.
- **What must hold.** A window before the end pays its coupons by their own index; one that reaches it asks for the last print, and is refused without it.
- **What was done.** rates_payments reads the final index only where it is paid by.
- **Held by.** `tests/regression/test_an_indexed_note_is_paid_before_it_matures.py::test_two_years_of_a_five_year_note_need_two_years_of_prices`, `tests/regression/test_an_indexed_note_is_paid_before_it_matures.py::test_the_parts_of_its_life_are_the_whole_of_it`, `tests/regression/test_an_indexed_note_is_paid_before_it_matures.py::test_a_price_the_window_needs_is_still_asked_for`, `tests/regression/test_an_indexed_note_is_paid_before_it_matures.py::test_a_run_that_holds_one_for_a_year_is_paid_its_coupons`

## V45-F61: A contract that ends early had to say so from the start

*missing functionality, major; phase 2; **Fixed***

- **Where.** alphalab/instrument/revision.py, alphalab/backtesting/contract_payments.py
- **What it is for.** Change an instrument's terms on the day they changed.
- **Expected.** Protection ends in the week of a default, and no strategy knows it before.
- **Observed.** When a contract ends was no part of a revision: its record had to hold the early end from the first day, where a strategy reads it.
- **To see it.** S45-16: a default swap closed by a credit event had last_trade_at of that week in context.universe from the year before.
- **What it costs.** A backtest of anything that may end early tells its strategy the future, or cannot be run.
- **Who meets it.** Credit, callable and redeemable instruments
- **Solution.** TermsRevision.last_trade_at, which brings an end forward and is taken up at its instant.
- **What must hold.** A strategy is shown the old end until the day; the contract trades and pays until the new one; an end put off is refused; every driver and a restore agree.
- **What was done.** A revision states a contract's earlier end, and a run and its payments take it up on the day (ADR-0107 as amended).
- **Held by.** `tests/integration/test_a_contract_ends_before_its_day.py::test_a_strategy_learns_that_it_ends_when_everyone_does`, `tests/integration/test_a_contract_ends_before_its_day.py::test_an_end_in_the_record_itself_is_read_from_the_first_day`, `tests/integration/test_a_contract_ends_before_its_day.py::test_an_end_nobody_states_is_asked_for`, `tests/integration/test_a_contract_ends_before_its_day.py::test_what_cannot_be_an_end_is_refused`, `tests/integration/test_a_contract_ends_before_its_day.py::test_it_is_written_and_read_back`, `tests/integration/test_a_contract_ends_before_its_day.py::test_another_term_leaves_its_end_as_it_was`

## V45-F62: A published rate that no deal needed stopped the run

*bug, major; phase 2; **Fixed***

- **Where.** alphalab/backtesting/schedule.py, alphalab/runtime/execution_pipeline.py
- **What it is for.** Fix a non-deliverable forward by the rate of its day.
- **Expected.** A schedule may hold every rate a source publishes.
- **Observed.** RuntimeValidationError for the first day on which no open deal fixed.
- **To see it.** the same scenario on v4.4.0's engine and on this one: v4.4.0 stops at the first week's rate, "No open NDF fixes on 2026-01-05"; this one deals once and reaches the end. Found by S45-18.
- **What it costs.** Whoever supplied the rates had to know beforehand which deals the strategy would make.
- **Who meets it.** Every strategy in non-deliverable forwards that may stay out
- **Solution.** A scheduled rate nobody needed does nothing; one a host books by name is still held to a deal.
- **What must hold.** A strategy deals in some weeks and not others, and in none; a rate of the wrong day leaves the deal unfixed and the run says so at its value date.
- **What was done.** fix_ndf takes needed, which a schedule does not ask for.
- **Held by.** `tests/regression/test_a_rate_nobody_needed.py::test_a_strategy_may_deal_in_some_weeks_and_not_in_others`, `tests/regression/test_a_rate_nobody_needed.py::test_one_that_deals_nothing_reaches_the_end`, `tests/regression/test_a_rate_nobody_needed.py::test_a_rate_of_the_wrong_day_fixes_nothing_and_the_deal_says_so`, `tests/regression/test_a_rate_nobody_needed.py::test_a_rate_booked_by_name_is_still_held_to_a_deal`

## V45-F63: A limit on a pair did not count the pair's open deals, and a currency could not be limited

*bug, critical; phase 2; **Fixed***

- **Where.** alphalab/risk/limits.py, alphalab/runtime/_pipeline/risk_checks.py
- **What it is for.** Hold what an account has to its limits.
- **Expected.** Forwards dealt and not settled count towards what may be held of the pair, and of each currency.
- **Observed.** A deal leaves no position, and limits read positions: under a limit of four million, ten forwards of three million were dealt, four open at once.
- **To see it.** S45-18, its deals repeated each week with InstrumentLimit(max_quantity=4,000,000): ten dealt before, two after, one at a time.
- **What it costs.** The one control on a book of forwards let it grow without end.
- **Who meets it.** Every book of spot deals, forwards and non-deliverable forwards
- **Solution.** An instrument's own limit counts its open deals; CurrencyLimit bounds what the account has net of a currency, however it came by it. The account's own limits judge a deal by its size, as released runs were judged.
- **What must hold.** Deals count until fixed or settled, working orders with them; a deal the other way passes; a swap is judged whole; a cross by both currencies; shares and their hedge together; written only where stated.
- **What was done.** InstrumentLimit counts a pair's open deals, and RiskLimits.currencies holds a CurrencyLimit for each currency (ADR-0123).
- **Held by.** `tests/integration/test_what_currency_deals_leave_open.py::test_deals_not_yet_fixed_are_held`, `tests/integration/test_what_currency_deals_leave_open.py::test_a_deliverable_deal_is_held_until_its_value_date`, `tests/integration/test_what_currency_deals_leave_open.py::test_a_deal_the_other_way_is_never_refused_until_it_opens_more`, `tests/integration/test_what_currency_deals_leave_open.py::test_an_order_at_work_counts_with_the_deals_that_are_open`, `tests/integration/test_what_currency_deals_leave_open.py::test_the_accounts_own_position_limit_judges_a_deal_by_its_size_as_it_did`, `tests/integration/test_what_currency_deals_leave_open.py::test_what_an_account_has_of_a_currency_is_everything_in_it`, `tests/integration/test_what_currency_deals_leave_open.py::test_a_swap_leaves_as_much_of_a_currency_and_is_judged_whole`, `tests/integration/test_what_currency_deals_leave_open.py::test_a_cross_is_held_to_both_its_currencies`, `tests/integration/test_what_currency_deals_leave_open.py::test_a_deal_that_delivers_nothing_counts_until_it_is_fixed`, `tests/integration/test_what_currency_deals_leave_open.py::test_one_order_may_be_beyond_an_amount_and_a_share`, `tests/integration/test_what_currency_deals_leave_open.py::test_what_is_no_limit_on_a_currency_is_refused`, `tests/integration/test_what_currency_deals_leave_open.py::test_limits_on_currencies_are_written_only_where_there_are_any`

## V45-F64: A dealer's line covered only one of a pair's two currencies

*missing functionality, major; phase 2; **Fixed***

- **Where.** alphalab/instrument/terms.py, alphalab/runtime/_pipeline/cash.py
- **What it is for.** Let a currency deal be owed until its value date.
- **Expected.** A book that trades a pair both ways on credit owes euros when short and dollars when long.
- **Observed.** A line names one currency: the other side was paid from cash, or refused.
- **To see it.** S45-19: three pairs dealt round on 300 ms of latency. The leg that sells euros was refused until the leg that bought them had filled.
- **What it costs.** A spot book that is long one day and short the next could not be stated.
- **Who meets it.** Spot currency strategies, market making and arbitrage between pairs
- **Solution.** FxTerms.other_line, a second line in the other currency.
- **What must hold.** A book is either way round; each line bounds its own currency and frees as it settles; what is owed is not spent; a long-only account sells a currency it holds where the line is in the other.
- **What was done.** FxTerms takes other_line, and line_in says what either is (ADR-0124).
- **Held by.** `tests/integration/test_a_line_in_each_currency.py::test_a_book_is_either_way_round_in_a_pair`, `tests/integration/test_a_line_in_each_currency.py::test_each_line_bounds_its_own_currency`, `tests/integration/test_a_line_in_each_currency.py::test_what_is_owed_in_either_is_not_yet_spent`, `tests/integration/test_a_line_in_each_currency.py::test_a_long_only_account_sells_a_currency_it_holds_and_no_other`, `tests/integration/test_a_line_in_each_currency.py::test_it_is_written_only_where_it_is_stated`, `tests/integration/test_a_line_in_each_currency.py::test_a_second_line_is_in_the_other_currency`

## V45-F65: News of an order did not say which request it answered

*missing functionality, major; phase 2; **Fixed***

- **Where.** alphalab/strategy/events.py, alphalab/allocation/engine.py, alphalab/runtime/_pipeline/feedback.py
- **What it is for.** Tell a strategy what became of what it asked for.
- **Expected.** A strategy with two orders in an instrument knows which has filled.
- **Observed.** The news has the run's identifier, the instrument and the state. Intent.correlation_id was read by nothing and given back by nothing.
- **To see it.** S45-19, iteration 4: the undoing of one round was taken for the answer to the next. A round was left with a million euros owed, 76,950 dollars of loss in one cell of the sweep and 781 of gain once rounds had names.
- **What it costs.** A ladder of limits, or an entry beside the exit before it, could not be told apart.
- **Who meets it.** Every strategy with more than one order in an instrument
- **Solution.** A tag on the intent, said back by every piece of news and by context.orders.
- **What must hold.** A ladder, two strategies in one order, two requests in one order, and a refusal by risk, allocation, a ceiling, a package, a cancel and an amendment each say the name; a child's fill does; a run that names nothing is written as it was.
- **What was done.** Intent.tag comes back in tags, on every event and on the order's share (ADR-0125).
- **Held by.** `tests/integration/test_a_request_is_known_by_its_name.py::test_each_of_a_ladder_is_told_of_by_its_name`, `tests/integration/test_a_request_is_known_by_its_name.py::test_one_order_for_two_strategies_gives_each_its_own_name`, `tests/integration/test_a_request_is_known_by_its_name.py::test_the_same_request_twice_is_one_unless_each_has_a_name`, `tests/integration/test_a_request_is_known_by_its_name.py::test_what_is_refused_is_refused_by_its_name`, `tests/integration/test_a_request_is_known_by_its_name.py::test_what_a_ceiling_refuses_is_not_what_it_admits`, `tests/integration/test_a_request_is_known_by_its_name.py::test_a_childs_fill_names_what_its_parent_is_for`, `tests/integration/test_a_request_is_known_by_its_name.py::test_a_name_is_kept_while_its_order_works_and_written_only_then`, `tests/integration/test_a_request_is_known_by_its_name.py::test_names_that_say_nothing_are_not_read`

## V45-F66: A book of trades abroad slowed with every trade that waited to settle

*bug, major; phase 2; **Fixed***

- **Where.** alphalab/runtime/_pipeline/risk_sync.py, alphalab/runtime/_pipeline/cash.py, alphalab/portfolio/settlement.py
- **What it is for.** Know at each record what cash there is to spend.
- **Expected.** The cost of a record does not grow with what awaits settlement.
- **Observed.** Each pending trade in another currency was converted again at every record, and a currency deal, which adds two entries, made every reader begin again.
- **To see it.** 400 shares in yen dealt daily and settled in two days: the same scenario on v4.4.0's engine and on this one: 0.83 ms a record against 0.36, which is what 100 shares take. Found by S45-19, whose first iteration went from 4.2 seconds to 1.3.
- **What it costs.** A run over a thousand foreign names, or a day of thousands of currency deals, costs the square of them.
- **Who meets it.** Multi-currency books and currency trading at any size
- **Solution.** What is worked out from the pending entries is kept with them, carried past every entry since, and converted again only when its rate moves.
- **What must hold.** Buying power is what reading each entry makes it, digit for digit, over random books in three currencies; an answer is carried past two entries and not into another branch; each trade is converted once a rate.
- **What was done.** The sums are kept by _Unsettled.read, for the balances, what each line owes and what each currency is worth.
- **Held by.** `tests/regression/test_pending_entries_are_read_by_date.py::test_the_index_is_the_walk_entry_for_entry_and_digit_for_digit`, `tests/regression/test_pending_entries_are_read_by_date.py::test_buying_power_is_what_reading_each_entry_makes_it`, `tests/regression/test_pending_entries_are_read_by_date.py::test_an_answer_is_carried_past_every_entry_since_it_was_given`, `tests/regression/test_pending_entries_are_read_by_date.py::test_what_awaits_settlement_abroad_is_converted_once`

## V45-F67: An execution plan worked every order of a run, and one instrument one way

*architectural limitation, major; phase 2; **Fixed***

- **Where.** alphalab/backtesting/algorithmic.py, alphalab/runtime/_pipeline/routing.py
- **What it is for.** Work orders in children over a historical market.
- **Expected.** One strategy's orders are sliced while another's stop, auction order or package does what it does alone.
- **Observed.** Under any plan each of those was refused, whoever's it was, and a strategy could not enter at once and leave over an hour.
- **To see it.** the same scenario on v4.4.0's engine and on this one: both answer a stop under a plan for every order with "An execution algorithm works MARKET or LIMIT parents"; only this one can name the orders a plan works and fill the rest. Found by S45-20.
- **What it costs.** A book of several strategies had to choose between execution algorithms and every other kind of order.
- **Who meets it.** Multi-strategy books and any strategy that chooses how to trade
- **Solution.** A plan names assignments and an order names one; a plan that only names leaves every other order to the market.
- **What must hold.** A strategy enters at once and leaves in slices; another's orders beside it do exactly what they do alone; a margin call waits for no slice and ends one in its way; what cannot be worked as it asks is refused with the reason.
- **What was done.** ExecutionPlan.by_name, OrderTerms.algorithm and ExecutionRouting.NAMED (ADR-0126).
- **Held by.** `tests/integration/test_an_order_says_how_it_is_worked.py::test_one_strategy_enters_at_once_and_leaves_over_eight_seconds`, `tests/integration/test_an_order_says_how_it_is_worked.py::test_two_ways_of_working_one_instrument_are_two_orders`, `tests/integration/test_an_order_says_how_it_is_worked.py::test_what_one_strategy_has_worked_takes_nothing_from_another`, `tests/integration/test_an_order_says_how_it_is_worked.py::test_a_plan_for_every_order_still_works_every_order`, `tests/integration/test_an_order_says_how_it_is_worked.py::test_what_cannot_be_worked_as_it_asks_is_refused`, `tests/integration/test_an_order_says_how_it_is_worked.py::test_an_order_worked_in_slices_is_its_plans_to_give_up`, `tests/integration/test_an_order_says_how_it_is_worked.py::test_a_call_for_margin_waits_for_no_slice`, `tests/integration/test_an_order_says_how_it_is_worked.py::test_a_close_is_dealt_in_beside_a_plan`, `tests/integration/test_an_order_says_how_it_is_worked.py::test_a_run_says_how_it_routes_and_is_saved_as_one_that_may_be_read`, `tests/integration/test_an_order_says_how_it_is_worked.py::test_a_plan_names_each_assignment_once`, `tests/integration/test_an_order_says_how_it_is_worked.py::test_a_run_that_waits_for_a_plan_has_one`

## V45-F68: A margin call was made on half a day's prices

*missing functionality, critical; phase 2; **Fixed***

- **Where.** alphalab/runtime/execution_pipeline.py
- **What it is for.** Hold an account to its margin.
- **Expected.** An account is called for what it has lost.
- **Observed.** It was judged after each record. Between the first and the last record of one instant some of a spread is marked at this instant and some at the one before.
- **To see it.** the same scenario on v4.4.0's engine and on this one: 400 long against 400 short, both legs falling from 50 to 20 on one day. v4.4.0 calls the account at -200,000 and closes the spread, which has lost nothing. Found by S45-21 on the crude oil settlements of April 2020. S45-17 had met it before and reported the call as a true one; its fifth iteration now shows both readings.
- **What it costs.** A hedged book is sold out at its worst prices on a day it lost nothing.
- **Who meets it.** Every margined book of several instruments on bars or settlements
- **Solution.** ExecutionPipelineConfig.judged_at: after each record, as released runs were, or once the whole instant is in.
- **What must hold.** A spread that lost nothing is not called, one that did is; the drawdown and the day's loss are of whole instants; a run is saved part way through one; every driver.
- **What was done.** JudgedAt.WHOLE_INSTANT (ADR-0127). The default is as it was, since every released run's record would move.
- **Held by.** `tests/integration/test_an_account_is_judged_when_its_instant_is_whole.py::test_a_spread_that_lost_nothing_is_not_called`, `tests/integration/test_an_account_is_judged_when_its_instant_is_whole.py::test_a_loss_that_is_one_is_called_once_it_is_whole`, `tests/integration/test_an_account_is_judged_when_its_instant_is_whole.py::test_where_each_record_has_its_instant_it_is_all_one`, `tests/integration/test_an_account_is_judged_when_its_instant_is_whole.py::test_a_drawdown_is_measured_from_what_the_account_was_worth`, `tests/integration/test_an_account_is_judged_when_its_instant_is_whole.py::test_a_days_loss_is_taken_from_whole_instants`, `tests/integration/test_an_account_is_judged_when_its_instant_is_whole.py::test_a_resting_order_that_makes_way_is_told_of`, `tests/integration/test_an_account_is_judged_when_its_instant_is_whole.py::test_a_run_says_when_it_judges_and_is_saved_part_way_through`, `tests/integration/test_an_account_is_judged_when_its_instant_is_whole.py::test_what_is_no_way_to_judge_is_refused`, `tests/integration/test_an_account_is_judged_when_its_instant_is_whole.py::test_a_run_of_one_instrument_is_what_it_was`, `tests/integration/test_an_account_is_judged_when_its_instant_is_whole.py::test_what_is_bought_at_the_open_is_worth_the_close_that_evening`, `tests/integration/test_an_account_is_judged_when_its_instant_is_whole.py::test_what_is_bought_at_the_close_is_worth_it`

## V45-F69: What is no collateral could not be said to be none

*missing functionality, major; phase 2; **Fixed***

- **Where.** alphalab/instrument/margin.py
- **What it is for.** State what a holding lends.
- **Expected.** Gas in a cavern lends nothing to the futures sold against it.
- **Observed.** A haircut was refused at one, and a holding had to require something.
- **To see it.** S45-22, iteration 4: the same store with its gas as collateral and without. MarginTerms(haircut=1) raised InstrumentInputError on v4.4.0.
- **What it costs.** An account was lent against what no lender takes, and was not called when it would have been.
- **Who meets it.** Physical commodities, pledged and segregated holdings
- **Solution.** A haircut of one, with a requirement of nothing where it is a rate.
- **What must hold.** A holding counts unless it is said not to; the hedge beside it is called; it is sold for what it brings, and not sold short.
- **What was done.** MarginTerms takes a haircut of one (ADR-0128).
- **Held by.** `tests/integration/test_a_holding_that_is_no_collateral.py::test_what_is_held_is_collateral_unless_it_is_said_not_to_be`, `tests/integration/test_a_holding_that_is_no_collateral.py::test_gas_that_answers_for_nothing_leaves_its_hedge_to_be_closed`, `tests/integration/test_a_holding_that_is_no_collateral.py::test_it_is_sold_where_it_can_be_for_what_it_brings`, `tests/integration/test_a_holding_that_is_no_collateral.py::test_it_is_not_sold_short`, `tests/integration/test_a_holding_that_is_no_collateral.py::test_it_is_written_as_it_is_declared`, `tests/integration/test_a_holding_that_is_no_collateral.py::test_what_says_neither_is_refused`

## V45-F70: A commodity held outright had no type

*missing functionality, minor; phase 2; **Fixed***

- **Where.** alphalab/core/enums.py
- **What it is for.** Say what an instrument is.
- **Expected.** Gas that a future delivered is a commodity.
- **Observed.** AssetType had futures on commodities and nothing for one: a record of it was a share or OTHER.
- **To see it.** S45-22, iteration 3: the gas a TTF future delivers into the store.
- **What it costs.** Reports, limits and attribution by class counted stored gas as equity.
- **Who meets it.** Storage, cash and carry, physical metals and grain
- **Solution.** AssetType.COMMODITY, paid for in full.
- **What must hold.** It is delivered, kept at a rent and sold; it is written as what it is, at the registry's version 6.
- **What was done.** AssetType.COMMODITY (ADR-0128).
- **Held by.** `tests/integration/test_a_commodity_is_owned.py::test_gas_is_delivered_kept_at_a_rent_and_sold`, `tests/integration/test_a_commodity_is_owned.py::test_it_is_paid_in_full_and_written_as_what_it_is`

## V45-F71: The linear program gave up within a step of its answer

*bug, major; phase 2; **Fixed***

- **Where.** alphalab/portfolio_optimizer/linear.py
- **What it is for.** Solve a linear program to a certificate.
- **Expected.** A program with a solution is solved.
- **Observed.** 21 of 628 storage plans ended NUMERICAL_FAILURE. The interior point stops when its complementarity is small beside its own objective, and the certificate measures the program's, which is many times smaller where variables reach far below zero.
- **To see it.** The 21 programs S45-22 saved, on both releases: v4.4.0 fails on each after 18 to 21 iterations; this release solves each.
- **What it costs.** A plan, a rebalance or a minimum-CVaR book is refused on some days and not others.
- **Who meets it.** Everything built by a linear objective
- **Solution.** Go on from where it stopped, to a tenth of the tolerance at a time, until the certificate verifies.
- **What must hold.** Programs of the same kind, built by rule, each solved to its exact least cost; the iterations given are not exceeded.
- **What was done.** solve_linear_program goes on until its certificate verifies (ADR-0063 as amended).
- **Held by.** `tests/regression/test_near_enough_is_the_certificates_to_say.py::test_each_is_solved_to_its_exact_least_cost`, `tests/regression/test_near_enough_is_the_certificates_to_say.py::test_it_goes_on_within_the_iterations_it_is_given`

## V45-F72: A run under a researcher's own margin could not be saved

*architectural limitation, major; phase 2; **Fixed***

- **Where.** alphalab/instrument/snapshot.py, alphalab/conventions/contract_value.py
- **What it is for.** Write a run so that it can be taken up again.
- **Expected.** MarginModel and ContractValue are protocols, and a run under an object of the researcher's own goes through every driver.
- **Observed.** Its registry could not be written, so the run had no digest, no pause and no restore.
- **To see it.** S45-23, iteration 3: a crush spread margined as one. On v4.4.0 writing the registry raises for any model but the two it ships.
- **What it costs.** Who states a margin of their own gives up replay, checkpoints and paper sessions.
- **Who meets it.** Any strategy margined by more than AlphaLab's own two models
- **Solution.** Write the object's type and what it says of itself, and hold whoever restores to both.
- **What must hold.** Every driver; a restore under another model is refused; what stands for one requires nothing of a book.
- **What was done.** SuppliedMarginModel and SuppliedContractValue (ADR-0129).
- **Held by.** `tests/integration/test_a_researchers_own_terms_are_saved.py::test_a_run_under_a_researchers_own_margin_goes_through_every_driver`, `tests/integration/test_a_researchers_own_terms_are_saved.py::test_a_saved_run_is_held_to_what_it_was_margined_by`, `tests/integration/test_a_researchers_own_terms_are_saved.py::test_a_registry_is_restored_with_the_objects_it_was_written_with`, `tests/integration/test_a_researchers_own_terms_are_saved.py::test_what_stands_for_a_model_requires_nothing_of_a_book`, `tests/integration/test_a_researchers_own_terms_are_saved.py::test_a_registry_with_neither_is_written_as_it_was`

## V45-F73: A margin call waited for a market that was shut

*bug, major; phase 2; **Fixed***

- **Where.** alphalab/runtime/_pipeline/margin_calls.py
- **What it is for.** Choose what a call sells.
- **Expected.** What can be sold today is sold today.
- **Observed.** A call placed an order in the instrument its priority named, though its market was on holiday for a week, and no other call was made while that order waited.
- **To see it.** S45-24, iteration 4: gold in Shanghai and in New York over the National Day holiday. Two of the four regression tests fail on v4.4.0's margin_calls.
- **What it costs.** An account under its maintenance is left there while markets that are open fall.
- **Who meets it.** Books margined across regions
- **Solution.** What is listed where a calendar says the market is shut comes after what is listed where one is open, and an order waiting there puts no call off.
- **What must hold.** Sold where it can be; called for again as it loses more; no calendar, no change; where none is open each has its turn.
- **What was done.** A call turns first to what can trade (ADR-0097 as amended).
- **Held by.** `tests/integration/test_a_call_while_one_market_is_shut.py::test_what_can_trade_today_is_sold_today`, `tests/integration/test_a_call_while_one_market_is_shut.py::test_what_is_lost_while_it_waits_is_called_for_as_it_goes`, `tests/integration/test_a_call_while_one_market_is_shut.py::test_with_no_calendar_nothing_says_a_market_is_shut`, `tests/integration/test_a_call_while_one_market_is_shut.py::test_where_neither_is_open_each_has_its_turn_as_ever`

## V45-F74: Single-name variance and volatility swaps could not be valued

*missing functionality, minor; phase 2; **Fixed***

- **Where.** alphalab/options/variance.py
- **What it is for.** Value a swap on what is realized.
- **Expected.** The capped variance swap is what trades on a single name, and has a value before it ends.
- **Observed.** Only the uncapped one had. ADR-0114 said the other two were options on variance, and left them.
- **To see it.** S45-25, iteration 4: index variance against its members'. The members' swaps are capped.
- **What it costs.** The two legs of a dispersion trade were marked by different contracts.
- **Who meets it.** Dispersion and volatility arbitrage
- **Solution.** Value both with the variance still to come lognormal, by an uncertainty the researcher states.
- **What must hold.** Each against a simulation of what it pays, the closed form of each at its limits, and what is counted already.
- **What was done.** capped_variance_value and volatility_swap_value (ADR-0114 as amended).
- **Held by.** `tests/unit/options/test_what_a_function_of_variance_is_worth.py::test_each_is_the_average_of_what_it_pays`, `tests/unit/options/test_what_a_function_of_variance_is_worth.py::test_a_volatility_swap_is_worth_less_than_the_root_by_what_is_uncertain`, `tests/unit/options/test_what_a_function_of_variance_is_worth.py::test_a_cap_nothing_reaches_takes_nothing`, `tests/unit/options/test_what_a_function_of_variance_is_worth.py::test_what_is_counted_can_be_past_the_cap_already`, `tests/unit/options/test_what_a_function_of_variance_is_worth.py::test_at_the_end_each_pays_what_was_realized`, `tests/unit/options/test_what_a_function_of_variance_is_worth.py::test_what_says_nothing_is_refused`

## V45-F75: An order could be larger than its venue takes

*missing functionality, major; phase 2; **Fixed***

- **Where.** alphalab/conventions/lot.py, alphalab/allocation/engine.py
- **What it is for.** Place orders a venue accepts.
- **Expected.** An exchange's quantity freeze divides a large order into several, each charged.
- **Observed.** A lot stated its smallest order and not its largest: a thousand lots went as one order, for one fee.
- **To see it.** S45-28, iteration 4: Nifty options, whose largest order is stated by NSE.
- **What it costs.** A backtest pays one charge where a desk pays dozens, and fills an order the exchange refuses.
- **Who meets it.** Index options in India, shares in China, and every venue that states one
- **Solution.** LotSpecification.maximum_quantity, and orders divided by it wherever the engine makes one.
- **What must hold.** Orders, strategies' shares, targets, withdrawals, forced sales, algorithms' children, packages and amendments.
- **What was done.** LotSpecification.maximum_quantity (ADR-0130).
- **Held by.** `tests/integration/test_a_venues_largest_order.py::test_what_is_over_it_goes_in_several_orders_each_with_its_own_charge`, `tests/integration/test_a_venues_largest_order.py::test_each_strategys_share_of_the_parts_is_its_share_of_the_whole`, `tests/integration/test_a_venues_largest_order.py::test_a_target_is_reached_in_parts_and_not_asked_for_again`, `tests/integration/test_a_venues_largest_order.py::test_its_parts_are_withdrawn_together`, `tests/integration/test_a_venues_largest_order.py::test_one_that_is_whole_or_nothing_is_not_divided`, `tests/integration/test_a_venues_largest_order.py::test_what_is_no_whole_number_of_lots_is_refused_whole`, `tests/integration/test_a_venues_largest_order.py::test_a_forced_sale_is_no_larger_either`, `tests/integration/test_a_venues_largest_order.py::test_an_algorithms_children_are_cut_to_it`, `tests/integration/test_a_venues_largest_order.py::test_a_packages_leg_is_held_to_its_lots`, `tests/integration/test_a_venues_largest_order.py::test_a_working_order_is_not_amended_past_it`, `tests/integration/test_a_venues_largest_order.py::test_it_is_written_only_where_it_is_stated`, `tests/integration/test_a_venues_largest_order.py::test_a_trade_is_divided_into_what_can_be_ordered`

## V45-F76: A schedule's rates did not know the account's own currencies

*bug, major; phase 2; **Fixed***

- **Where.** alphalab/backtesting/schedule.py, alphalab/portfolio/fx_feed.py
- **What it is for.** Convert at the run's rates.
- **Expected.** An account that declares a bitcoin's units is converted in them.
- **Observed.** The table a schedule makes rounds by ISO 4217 whatever the account declares: a currency ISO does not list stopped the run.
- **To see it.** S45-29, iteration 1: collateral in BTC and USDT. Both regression tests fail on v4.4.0.
- **What it costs.** A book margined in coins could not take its rates from a schedule.
- **Who meets it.** Crypto derivatives, and any currency an account declares for itself
- **Solution.** Every table a run makes takes the account's units.
- **What must hold.** An account in dollar coins that also has bitcoin; the cursor and the feed are told them.
- **What was done.** RunSchedule.rates_through, ScheduleCursor.start and FxFeed take currency_units.
- **Held by.** `tests/regression/test_a_run_converts_in_its_accounts_units.py::test_an_account_in_dollar_coins_that_also_has_bitcoin`, `tests/regression/test_a_run_converts_in_its_accounts_units.py::test_a_cursor_and_a_feed_are_told_them`

## V45-F77: Cash in another currency counted whole as collateral

*missing functionality, major; phase 2; **Fixed***

- **Where.** alphalab/portfolio/account.py, alphalab/runtime/_pipeline/margin.py
- **What it is for.** Say what an account has to post.
- **Expected.** A venue counts a bitcoin at nine tenths, or whatever its rule says.
- **Observed.** Every balance counted at its rate. Nothing could be stated of cash.
- **To see it.** S45-29, iteration 4: coin and dollar margin through the same fall.
- **What it costs.** An account posted more than its venue would have counted, and was called later than it would have been.
- **Who meets it.** Multi-currency and multi-coin margin
- **Solution.** Account.haircuts, by currency.
- **What must hold.** What it opens, when it is called, what is owed counts whole; saved with the account and only where stated.
- **What was done.** Account.haircuts (ADR-0128).
- **Held by.** `tests/integration/test_what_other_currencies_answer_for.py::test_euros_open_what_they_answer_for`, `tests/integration/test_what_other_currencies_answer_for.py::test_a_call_is_made_on_what_is_left_of_them`, `tests/integration/test_what_other_currencies_answer_for.py::test_what_is_owed_in_one_counts_whole`, `tests/integration/test_what_other_currencies_answer_for.py::test_it_is_saved_with_the_account_and_only_where_it_is_stated`, `tests/integration/test_what_other_currencies_answer_for.py::test_what_is_no_haircut_is_refused`

## V45-F78: An episode could begin in the middle of what it teaches

*missing functionality, major; phase 2; **Fixed***

- **Where.** alphalab/backtesting/episodes.py
- **What it is for.** Cut a dataset into episodes.
- **Expected.** An agent that has until the close begins at an open.
- **Observed.** Any instant that left room was a start: most episodes ran from one afternoon into the next morning.
- **To see it.** S45-31, iteration 2: 390 minutes a day, one of them an open.
- **What it costs.** The agent learns a night that no order of its kind has.
- **Who meets it.** Reinforcement learning of execution and of anything by the day
- **Solution.** EpisodeSpec.starts, the instants a first decision may be made at.
- **What must hold.** A seed draws among them; one with no record, or no room, is refused; an environment that states none keeps its identity.
- **What was done.** EpisodeSpec.starts (ADR-0131).
- **Held by.** `tests/integration/test_episodes_over_datasets.py::test_an_episode_starts_where_it_is_said_to`, `tests/integration/test_episodes_over_datasets.py::test_a_start_with_no_episode_after_it_is_refused`

## V45-F79: What a failed strategy had stayed in the account

*missing functionality, major; phase 2; **Fixed***

- **Where.** alphalab/runtime/execution_pipeline.py
- **What it is for.** Go on when one strategy of several fails.
- **Expected.** A host can say that what it had is closed.
- **Observed.** Its orders worked on and filled, and its holdings stayed to the end of the run, with nobody to manage either.
- **To see it.** the same scenario on v4.4.0's engine and on this one: a strategy long a hundred with a limit for fifty raises on the fourth day; the limit fills on the fifth and a hundred and fifty are held at the end. Found by S45-32.
- **What it costs.** One strategy's fault is an unmanaged position in everyone's account.
- **Who meets it.** Every book of several strategies
- **Solution.** ExecutionPipelineConfig.on_failure.
- **What must hold.** Left unless stated; closed and nothing else is; what cannot trade yet is closed when it can; in orders no larger than one may be.
- **What was done.** OnFailure.CLOSE (ADR-0132).
- **Held by.** `tests/integration/test_a_failed_strategy_is_closed_out.py::test_it_is_left_as_it_was_unless_the_run_says_to_close_it`, `tests/integration/test_a_failed_strategy_is_closed_out.py::test_what_it_held_is_closed_and_nothing_else_is`, `tests/integration/test_a_failed_strategy_is_closed_out.py::test_what_cannot_trade_yet_is_closed_when_it_can`, `tests/integration/test_a_failed_strategy_is_closed_out.py::test_it_goes_in_orders_no_larger_than_one_may_be`, `tests/integration/test_a_failed_strategy_is_closed_out.py::test_what_is_no_such_choice_is_refused`, `tests/integration/test_a_failed_strategy_is_closed_out.py::test_it_is_saved_only_where_it_is_stated`

## V45-F80: What one strategy sold another, neither had

*bug, critical; phase 2; **Fixed***

- **Where.** alphalab/allocation/engine.py, alphalab/allocation/netting.py
- **What it is for.** Net what strategies ask for.
- **Expected.** One buys ten and another sells ten: one is long and the other short.
- **Observed.** No order was made and nothing else was done. Neither position changed, neither was told, and one that trades to a target asked again for ever.
- **To see it.** the same scenario on v4.4.0's engine and on this one: v4.4.0 leaves both with nothing; here each has its ten. Found by S45-32.
- **What it costs.** Strategies lose their positions, silently, whenever they disagree by the same amount.
- **Who meets it.** Every book of several strategies in one instrument
- **Solution.** What comes to nothing changes hands at the account's mark, and each is told.
- **What must hold.** Positions, news, ceilings, fractions, auctions, packages, and one whose other side is refused.
- **What was done.** StrategiesCrossed (ADR-0133).
- **Held by.** `tests/integration/test_what_strategies_sell_each_other.py::test_each_has_what_it_asked_for_and_the_account_trades_nothing`, `tests/integration/test_what_strategies_sell_each_other.py::test_a_target_is_met_once_and_not_asked_for_again`, `tests/integration/test_what_strategies_sell_each_other.py::test_what_is_over_of_a_fraction_is_shared_as_it_was_asked`, `tests/integration/test_what_strategies_sell_each_other.py::test_a_ceiling_counts_what_was_taken_from_another`, `tests/integration/test_what_strategies_sell_each_other.py::test_for_an_auction_each_is_placed_as_it_was_asked`, `tests/integration/test_what_strategies_sell_each_other.py::test_a_seller_at_a_limit_does_not_wait_for_the_buyer`, `tests/integration/test_what_strategies_sell_each_other.py::test_opposite_packages_change_hands_leg_by_leg`, `tests/integration/test_what_strategies_sell_each_other.py::test_it_is_written_only_where_it_happened`, `tests/integration/test_what_strategies_sell_each_other.py::test_a_package_whose_other_side_is_refused_is_placed_alone`

## V45-F81: A seller at a limit waited with the buyer

*bug, major; phase 2; **Fixed***

- **Where.** alphalab/allocation/netting.py
- **What it is for.** Net what strategies ask for.
- **Expected.** In a market of 100, who sells at 90 or better sells now, and who buys at 90 or better waits.
- **Observed.** Both were one order for the difference, which waited.
- **To see it.** the same scenario on v4.4.0's engine and on this one: one buys a hundred and another sells sixty, both at a limit of 90. v4.4.0 fills nothing; here the sixty are sold at 100. Found by S45-32.
- **What it costs.** A strategy's order is held up by another's.
- **Who meets it.** Limits and stops of several strategies in one instrument
- **Solution.** A buyer and a seller at one price are two orders.
- **What must hold.** At a limit, at a stop, in an auction and by an algorithm.
- **What was done.** Orders are netted by side where one price is met for one side first (ADR-0133).
- **Held by.** `tests/integration/test_what_strategies_sell_each_other.py::test_for_an_auction_each_is_placed_as_it_was_asked`, `tests/integration/test_what_strategies_sell_each_other.py::test_a_seller_at_a_limit_does_not_wait_for_the_buyer`

## V45-F82: Nothing said what each strategy had made

*missing functionality, major; phase 2; **Fixed***

- **Where.** alphalab/runtime/run.py, alphalab/allocation/state.py
- **What it is for.** Attribute results to strategies.
- **Expected.** Strategies' results add up to the account's, and each is what it would have been alone.
- **Observed.** The report divides what the account realized among those whose orders realized it: a strategy that lost was credited with the gain of the one it bought from.
- **To see it.** S45-32, iteration 3: the report's figures beside a run of each strategy alone.
- **What it costs.** Capital is divided, and researchers paid, by a figure that is not what each made.
- **Who meets it.** Every book of several strategies in one instrument
- **Solution.** A budget that keeps results, by strategy, instrument and currency.
- **What must hold.** 66 cases, each held to the strategy's run alone and to the account: costs, crossings, lifecycles, currencies, restarts, who may read them.
- **What was done.** CapitalBudget.keep_results, context.results and RunEngine.strategy_results (ADR-0134).
- **Held by.** `tests/integration/test_what_each_strategy_has_made.py::test_each_has_made_what_it_would_have_alone`, `tests/integration/test_what_each_strategy_has_made.py::test_the_reports_figure_is_what_their_orders_realized`, `tests/integration/test_what_each_strategy_has_made.py::test_each_pays_for_what_it_asked_for`, `tests/integration/test_what_each_strategy_has_made.py::test_what_changed_hands_is_bought_by_one_and_sold_by_the_other`, `tests/integration/test_what_each_strategy_has_made.py::test_a_strategy_reads_what_it_has_made_and_no_others`, `tests/integration/test_what_each_strategy_has_made.py::test_a_contract_held_between_them_is_restated_as_any_is`, `tests/integration/test_what_each_strategy_has_made.py::test_who_divides_the_capital_reads_what_each_member_has_made`, `tests/integration/test_what_each_strategy_has_made.py::test_it_goes_on_after_a_stop_and_is_written_only_where_it_is_kept`, `tests/integration/test_what_each_strategy_has_made.py::test_money_in_another_currency_is_stated_at_the_rate_it_is_given`, `tests/integration/test_what_each_strategy_has_made.py::test_what_they_have_made_is_what_the_account_has`

## V45-F83: What strategies held against each other outlived its own end

*bug, major; phase 2; **Fixed***

- **Where.** alphalab/runtime/execution_pipeline.py
- **What it is for.** Carry an instrument through its expiry, delivery or merger.
- **Expected.** An option expires for whoever holds it.
- **Observed.** Each event reads the account's position. Where one strategy was long and another short the account had none, and both went on holding it.
- **To see it.** the same scenario on v4.4.0's engine and on this one: one long ten calls and another short ten. v4.4.0 has both holding them two days after the expiry; here neither does. Found by S45-32.
- **What it costs.** A target is measured against an option that no longer exists, and nobody has the shares a merger gave.
- **Who meets it.** Every book of several strategies in contracts or through corporate actions
- **Solution.** Give each side what an account on that side would be given.
- **What must hold.** Exercise in cash and by delivery, mergers, splits and physical futures held between strategies.
- **What was done.** Events reach what strategies hold between them (ADR-0134).
- **Held by.** `tests/integration/test_what_each_strategy_has_made.py::test_each_has_made_what_it_would_have_alone`, `tests/integration/test_what_each_strategy_has_made.py::test_a_contract_held_between_them_is_restated_as_any_is`, `tests/integration/test_what_each_strategy_has_made.py::test_what_they_have_made_is_what_the_account_has`

## V45-F84: What was bought at an open was worth the open at the close

*bug, critical; phase 2; **Fixed***

- **Where.** alphalab/runtime/execution_pipeline.py
- **What it is for.** Mark what an account holds.
- **Expected.** A share bought at an open of 100 and closing at 107 is worth 107 that evening.
- **Observed.** A fill prices its position, and the run's next record marks it. For the last order of an instant that is the next instant.
- **To see it.** the same scenario on v4.4.0's engine and on this one: a hundred bought at 100, closing at 107. Both releases show 1,000,000 that evening and 1,000,700 the next by default. Found by S45-32, whose hand figures differed from the run's.
- **What it costs.** Daily returns, drawdowns and volatility of a run on bars are a day late wherever it traded.
- **Who meets it.** Every run that fills at the open of a bar
- **Solution.** Mark at the market once the instant is whole, in a run that says it is judged then. The default keeps what released runs recorded.
- **What must hold.** Bought at the open and at the close, in one instrument and in several, with the margin and the limits read from it.
- **What was done.** JudgedAt.WHOLE_INSTANT marks at the market (ADR-0127). The default still does not, and its documents say so: making it the default is for the owner and a major version.
- **Held by.** `tests/integration/test_an_account_is_judged_when_its_instant_is_whole.py::test_a_run_of_one_instrument_is_what_it_was`, `tests/integration/test_an_account_is_judged_when_its_instant_is_whole.py::test_what_is_bought_at_the_open_is_worth_the_close_that_evening`, `tests/integration/test_an_account_is_judged_when_its_instant_is_whole.py::test_what_is_bought_at_the_close_is_worth_it`

## V45-F85: A strategy could ask in another's name

*bug, critical; phase 2; **Fixed***

- **Where.** alphalab/strategy/dispatcher.py
- **What it is for.** Take what a strategy asks for.
- **Expected.** An intent is its own strategy's.
- **Observed.** Intent.strategy_id was believed. Under another's name a strategy spent the other's capital, cancelled its orders and divided the account; under nobody's it was held to no ceiling.
- **To see it.** the same scenario on v4.4.0's engine and on this one: v4.4.0 fills a hundred thousand dollars for NOBODY; here the strategy is stopped. Found by S45-33, by a spelling mistake.
- **What it costs.** A ceiling, an order and the division of capital are only as safe as every strategy in the run.
- **Who meets it.** Every book of several strategies, and accounts shared by several researchers
- **Solution.** Hold what a hook returns to the name of the strategy whose hook it was.
- **What must hold.** Orders, capital, cancels, publications and shutdown, each in another's name and in nobody's; a ceiling holds.
- **What was done.** The dispatcher stops a strategy that names another (ADR-0135).
- **Held by.** `tests/integration/test_an_intent_is_its_own_strategys.py::test_one_that_asks_in_anothers_name_is_stopped`, `tests/integration/test_an_intent_is_its_own_strategys.py::test_what_it_asks_as_it_stops_is_its_own_too`, `tests/integration/test_an_intent_is_its_own_strategys.py::test_one_that_asks_in_its_own_is_held_to_its_ceiling`

## V45-F86: A filter could not take a series not published yet

*missing functionality, major; phase 2; **Fixed***

- **Where.** alphalab/econometrics/state_space.py
- **What it is for.** Estimate a state from what is observed.
- **Expected.** Series of different frequencies and delays go into one filter.
- **Observed.** An observation was whole or refused.
- **To see it.** the same scenario on v4.4.0's engine and on this one: v4.4.0 raises "Observation 1 holds None"; here the state is estimated from the value there is. Found by S45-34, iteration 2.
- **What it costs.** Nowcasting, and any estimate over a ragged edge, could not be written.
- **Who meets it.** Macroeconomic research
- **Solution.** None for a value not observed, and the filter over the rest.
- **What must hold.** Against a filter of the values there are, by hand and by conditioning the joint normal; nothing observed; whole observations unchanged.
- **What was done.** kalman_filter takes None (ADR-0136).
- **Held by.** `tests/unit/econometrics/test_state_space.py::test_values_not_observed_leave_the_density_of_those_that_were`, `tests/unit/econometrics/test_state_space.py::test_a_step_with_nothing_observed_is_the_prediction`, `tests/unit/econometrics/test_state_space.py::test_a_level_is_smoothed_through_what_was_not_observed`

## V45-F87: Units not yet delivered were counted as saleable

*bug, major; phase 2; **Fixed***

- **Where.** alphalab/runtime/_pipeline/resale.py
- **What it is for.** Say what may be sold.
- **Expected.** What an exchange owes is sold once it has come.
- **Observed.** context.portfolio.sellable counted it, and a target that sold the holding was refused whole.
- **To see it.** S45-35, iteration 4: shares converted between London and Lagos. A target of zero on the day after sold nothing.
- **What it costs.** A strategy is told it may sell what it may not, and sells none of what it may.
- **Who meets it.** Conversions, mergers and every exchange with a delivery lag
- **Solution.** Leave out what is owed, wherever what may be sold is asked.
- **What must hold.** What may be sold, by a target, by a forced sale and as a strategy reads it.
- **What was done.** What an exchange owes is held back from sale (ADR-0105 as amended).
- **Held by.** `tests/integration/test_a_holder_converts_what_it_holds.py::test_what_may_be_sold_leaves_out_what_has_not_arrived`

## V45-F88: Two strategies' schedules could not be one run's

*missing functionality, minor; phase 2; **Fixed***

- **Where.** alphalab/backtesting/schedule.py
- **What it is for.** Tell a run what happens between its records.
- **Expected.** Strategies that each come with their dividends and rates run together.
- **Observed.** A run takes one schedule and nothing joined two. Joined by hand, a dividend both stated was paid twice.
- **To see it.** tests/integration/test_strategies_together_at_random.py, whose strategies each bring a schedule.
- **What it costs.** Strategies written apart had to be rewritten to run together.
- **Who meets it.** Every book of several strategies
- **Solution.** RunSchedule.with_schedule.
- **What must hold.** What two state alike happens once; what they state otherwise is refused; one tolerance for a rate's age.
- **What was done.** RunSchedule.with_schedule (ADR-0137).
- **Held by.** `tests/unit/backtesting/test_two_schedules_are_one_runs.py::test_what_two_state_alike_happens_once`, `tests/unit/backtesting/test_two_schedules_are_one_runs.py::test_what_two_state_otherwise_is_refused`, `tests/unit/backtesting/test_two_schedules_are_one_runs.py::test_one_run_holds_its_rates_to_one_age`, `tests/unit/backtesting/test_two_schedules_are_one_runs.py::test_fundings_of_one_size_are_two_strategies_or_one`

## V45-F89: A run that ended owing more than it had was lost

*bug, major; phase 2; **Fixed***

- **Where.** alphalab/analytics/engine.py
- **What it is for.** Report a finished run.
- **Expected.** A total return below -1.
- **Observed.** AnalyticsValidationError at the end of the run, and no result at all. It was a stated limitation (LIM-008): a caller had to know beforehand and turn analytics off.
- **To see it.** the same scenario on v4.4.0's engine and on this one: nine hundred shares short at 100 and bought back at 100,000. v4.4.0 raises "Negative capital detected"; here the run ends at -88,910,000. Found by the random accounts of several strategies.
- **What it costs.** The runs a risk manager most needs to see are the ones that cannot be seen.
- **Who meets it.** Every leveraged or short book
- **Solution.** The report takes what the account ended with, whichever side of nothing.
- **What must hold.** A report of an account that ended below zero, with the return it implies.
- **What was done.** The report states an ending below zero.
- **Held by.** `tests/unit/analytics/test_analytics.py::test_an_account_that_ends_owing_money_is_reported_on`

## V45-F90: A run taken up again had another name

*bug, major; phase 2; **Fixed***

- **Where.** alphalab/allocation/engine.py
- **What it is for.** Give the same run the same result.
- **Expected.** A run stopped at any record and taken up again has the result_id of one that was not.
- **Observed.** A settlement's strategies were written in the order each first traded. A saved run keeps them by name.
- **To see it.** the same scenario on v4.4.0's engine and on this one: Z trades a future before A and it settles. v4.4.0 writes Z, A, and a run restored from text writes A, Z. Found by the random accounts, resumed at every record.
- **What it costs.** Two runs that are the same are taken for two.
- **Who meets it.** Every book of several strategies in a contract that settles
- **Solution.** Strategies are written by name, as contributions are.
- **What must hold.** Random accounts stopped at their records and taken up again, each to the same result.
- **What was done.** Strategies are written in the order of their names.
- **Held by.** `tests/integration/test_strategies_together_at_random.py::test_whatever_they_do_it_adds_up`, `tests/integration/test_strategies_together_at_random.py::test_every_driver_does_the_same`, `tests/integration/test_strategies_together_at_random.py::test_a_replay_stopped_anywhere_ends_the_same`

## V45-F91: What a run says it assumed left out how its account was valued

*bug, major; phase 3; **Fixed***

- **Where.** alphalab/runtime/assumptions.py
- **What it is for.** State what a result rests on, and tell two experiments apart by it.
- **Expected.** Two experiments that judge their accounts at different times have different identities.
- **Observed.** ExecutionAssumptions, which an experiment's identity holds whole, said nothing of JudgedAt or of an account's haircuts, which decide the returns a trial captures.
- **To see it.** Two RunConfigs that differ only in judged_at gave equal execution_assumptions. Found in phase 3, reading what each document says a run states. Of v4.5's own making: no earlier release had either setting.
- **What it costs.** A ledger would take a trial of one experiment for a trial of the other, and refuse it as not repeating itself.
- **Who meets it.** Every experiment that states either
- **Solution.** A sentence among the conditions where it is stated, as forwards and agreements have, and a property that says in words which a result was measured by.
- **What must hold.** The two are told apart; what states neither is equal to what v4.4 wrote.
- **What was done.** ExecutionAssumptions states both where a run does, and valuation says which was used.
- **Held by.** `tests/regression/test_execution_assumptions.py::test_when_the_account_was_judged_is_stated_and_told_apart`, `tests/regression/test_execution_assumptions.py::test_what_answers_for_no_margin_is_stated`

## V45-F92: A mistyped quantity became as many orders as it took

*bug, major; phase 3; **Fixed***

- **Where.** alphalab/allocation/engine.py
- **What it is for.** Divide a request by the largest order its venue takes.
- **Expected.** A quantity nobody could mean is refused.
- **Observed.** It was divided into however many orders it came to, each kept by the run: a billion units at 1,755 an order is 570,000 orders.
- **To see it.** LotSpecification.in_orders of ten million units whose largest order is one made ten million. Of v4.5's own making (V45-F75). Found by asking what a wrong number costs a run.
- **What it costs.** One strategy's slip takes a shared run's memory and time.
- **Who meets it.** Every instrument that states a largest order
- **Solution.** A thousand orders at most; what is beyond is refused and its strategy told.
- **What must hold.** A thousand and one are refused with nothing placed.
- **What was done.** One request is a thousand orders at most (ADR-0130).
- **Held by.** `tests/integration/test_a_venues_largest_order.py::test_a_quantity_mistyped_is_refused_and_not_a_million_orders`

## V45-F93: An object that holds itself could not be saved, and did not say so

*bug, minor; phase 3; **Fixed***

- **Where.** alphalab/common/description.py
- **What it is for.** Say what an object a run is configured with is.
- **Expected.** A margin model that knows its book, which knows its model, is described.
- **Observed.** RecursionError from inside the save, naming neither.
- **To see it.** describe() of an object with an attribute that is itself, on v4.4.0 and here. Found by the same question.
- **What it costs.** A run under such an object ran to its end and was lost when it was saved or given an identity.
- **Who meets it.** A researcher's own models, costs and policies
- **Solution.** Write ... where an object comes round to itself, as Python does.
- **What must hold.** By one step and by two; what is held twice and not within itself is written twice, as it was.
- **What was done.** describe writes what comes round as an ellipsis; what holds no such thing is written as it was.
- **Held by.** `tests/unit/common/test_description.py::test_an_object_that_holds_itself_is_written_where_it_comes_round`, `tests/unit/common/test_description.py::test_what_is_held_twice_and_not_within_itself_is_written_twice`

## V45-F94: A damaged save was refused under another name than the restore's

*bug, minor; phase 3; **Fixed***

- **Where.** alphalab/runtime/snapshot.py, run_snapshot.py; oms/snapshot.py; broker/snapshot.py; portfolio/snapshot.py; instrument/revision.py, conversion.py; backtesting/replay_snapshot.py
- **What it is for.** Refuse a payload no state could have written, by the decoder's own error.
- **Expected.** StateDecodeError, or the OMS's or the broker's own decode error, whatever field is damaged, as each restore says.
- **Observed.** UnknownOrderError, StrategyValidationError, ExecutionValidationError, RiskValidationError, ConventionInputError and a bare KeyError.
- **To see it.** Each field of the first seventeen runs and eighteen registries v4.5 froze, damaged twenty ways, then read and restored: 360 of 324,620 got an error the restore does not name, in 58 ways. v4.4's sweep read its replays and did not restore them; a seventh of their fields found the same kinds.
- **What it costs.** A host that handles the error a restore promises did not handle these, and one of them named no field.
- **Who meets it.** Every host that restores a run from a file
- **Solution.** Each place turns the domain's refusal into the decoder's, with the field. A configuration at odds with itself stays the RuntimeValidationError the restore says it is.
- **What must hold.** One case of each, and a seeded sample of every frozen replay through its restore.
- **What was done.** Nothing escapes in the whole sweep of v4.5's payloads, nor in a seventh of v4.4's.
- **Held by.** `tests/regression/test_corrupt_payloads_are_refused.py::test_a_damaged_run_is_refused_by_its_restore`, `tests/regression/test_corrupt_payloads_are_refused.py::test_a_seeded_sample_of_damaged_runs_is_refused_or_restored`, `tests/regression/test_corrupt_payloads_are_refused.py::test_a_broker_and_a_run_are_refused_by_their_restores`

## V45-F95: A stray quotation mark in a file swallowed every row after it

*bug, major; phase 3; **Fixed***

- **Where.** alphalab/data/csv_source.py, read_delimited
- **What it is for.** Read a delimited file's rows, and say which did not fit.
- **Expected.** A file with a cell that never closes is refused, by its line.
- **Observed.** The rest of the file was read as that one cell. In a price's column one row was reported unreadable and 23 days were not mentioned; in a note's, the last, nothing was. A bare carriage return, or a cell of more than 131,072 characters, raised the csv module's own error. And a row after a cell of several lines was reported at the wrong line.
- **To see it.** 28 days with one mark before the fifth day's close, on v4.4.0 and here: 5 rows. Found by damaging tables at random.
- **What it costs.** Prices, dividends or rates lost in silence, from one mistyped character.
- **Who meets it.** Every file of prices, depth, observations and dated inputs
- **Solution.** A line is read after the file's last: unless it is a row of its own, a cell is still open, and the file is refused. The module's error becomes a DataValidationError with the line, and each row is at the line it begins on. A dated table refuses a cell of several lines.
- **What must hold.** In each column, with and without an end of line; a mark that is text under another quote character; the line numbers.
- **What was done.** The file is refused by the line its open cell begins on.
- **Held by.** `tests/unit/data/test_csv_and_schema.py::test_a_quotation_mark_that_never_closes_is_refused_by_its_line`, `tests/unit/data/test_csv_and_schema.py::test_what_cannot_be_read_as_rows_is_refused_as_data`, `tests/unit/data/test_csv_and_schema.py::test_a_row_is_at_its_line_of_the_file_whatever_a_cell_before_it_runs_over`, `tests/integration/test_what_a_run_is_paid_comes_from_a_file.py::test_rows_between_two_stray_quotation_marks_are_not_a_note`

## V45-F96: A stream lost prices to a pause, and waited on a silent peer without end

*bug, major; phase 3; **Fixed***

- **Where.** alphalab/marketdata/websocket.py
- **What it is for.** Read what a venue streams, whole and in order, and stay within reach of its caller.
- **Expected.** A frame is a frame however its bytes arrive; poll returns within its interval; nothing a peer sends is kept without limit.
- **Observed.** A pause between a frame's header and its payload lost the header, and the payload was read as another's. A peer that stopped inside a frame was waited for without end, past the liveness deadline and past close. What came in one piece with the answer to the handshake was dropped. A message in parts grew without limit. And each error said the whole address, with the key a venue's query carries.
- **To see it.** A local server that greets with its handshake, pauses, stops, or never finishes a message: each on v4.4.0 and here.
- **What it costs.** The first prices of a session were lost in silence, a slow network broke the stream, and a stalled one hung the process that should have reconnected.
- **Who meets it.** Every live or recorded stream over a WebSocket
- **Solution.** A frame is taken once the whole of it has arrived, and what has not stays for the next call. What follows the handshake is the connection's. A message in parts is held to what one frame may be, a control frame to RFC 6455's 125 bytes, the handshake to its limit as a whole, and a header to one line. Messages name an address without its user or its query.
- **What must hold.** A frame of each size cut after every byte of its header, plain and masked; a peer that stops; a message in parts; a greeting with the handshake; an answer that trickles; a key that is said nowhere.
- **What was done.** Each is read, or refused, as it should be.
- **Held by.** `tests/regression/test_a_peer_that_is_slow_or_endless.py::test_a_frame_that_arrives_in_any_two_pieces_is_one_frame`, `tests/regression/test_a_peer_that_is_slow_or_endless.py::test_a_peer_that_stops_inside_a_frame_leaves_the_caller_its_turn`, `tests/regression/test_a_peer_that_is_slow_or_endless.py::test_a_message_in_parts_is_held_to_what_one_frame_may_be`, `tests/regression/test_a_peer_that_is_slow_or_endless.py::test_what_comes_with_the_answer_to_the_handshake_is_read`, `tests/regression/test_a_peer_that_is_slow_or_endless.py::test_an_address_is_named_without_what_may_be_a_key`

## V45-F97: A venue down for a moment, or one malformed message, ended a live stream

*bug, major; phase 3; **Fixed***

- **Where.** alphalab/market/stream.py, StreamingSource
- **What it is for.** Keep a session fed through drops and bad messages, as its configuration says.
- **Expected.** max_reconnects attempts to reopen, or attempts until it is stopped; and a message that is none counted and passed over.
- **Observed.** The first refused attempt ended the stream, whatever the budget, as if the venue had closed for good. And seven kinds of message raised out of the iteration: a size of NaN, a price past any float, a number of five thousand digits, lists within lists, a type that is a list or an object.
- **To see it.** A server that drops after one quote and refuses the next two connections, with no limit on attempts: one record of three. And a fuzz of 675,000 messages. Each on v4.4.0 and here.
- **What it costs.** A long-running session stopped being fed, positions and all, by half a second of a venue's restart or by one NaN.
- **Who meets it.** Every live session fed by a StreamingSource
- **Solution.** Attempts go on until one is answered, the budget is spent or the stream is stopped. What JSON cannot hold, and a figure no record is made of, are counted as malformed.
- **What must hold.** Refused three times within and beyond the budget; stopped while it tries; each kind of message, and the stream going on after it.
- **What was done.** The stream goes on through both.
- **Held by.** `tests/integration/test_streaming_market_data.py::test_a_venue_that_is_down_for_a_while_is_tried_again`, `tests/integration/test_streaming_market_data.py::test_stopping_ends_the_attempts`, `tests/integration/test_streaming_market_data.py::test_a_message_that_cannot_be_read_is_counted_and_the_stream_goes_on`

## V45-F98: A long session kept every refusal it ever made

*bug, minor; phase 3; **Fixed***

- **Where.** alphalab/runtime/retention.py, _pipeline/retention.py; strategy/state.py
- **What it is for.** Hold what a months-long session keeps to what its policy says.
- **Expected.** Under a policy that bounds its histories a session grows with its orders and nothing else.
- **Observed.** The strategies' log of refused cancels, amends and the rest grew by one each, and every checkpoint by 294 bytes for each; the documentation said a policy bounds each history.
- **To see it.** Two strategies that ask at each of 8,000 quotes for an order nobody placed to be withdrawn, under a policy that bounds everything there was to bound: 4.7 MB of 4.8 saved were refusals. On v4.4.0 and here. Found by a soak of three lengths.
- **What it costs.** A quoting strategy's session slowed and its checkpoints grew for as long as it ran.
- **Who meets it.** Long live and paper sessions
- **Solution.** RetentionPolicy.refusals, a bound of its own, lets the oldest refusals go and counts them. Elections and failures in the same log are read again, and stay.
- **What must hold.** The newest kept and the rest counted, the failure before them kept, everything traded the same; resumed from five places; a policy without it as it was.
- **What was done.** A session of 16,000 refusals under a bound of fifty saves 0.09 MB, and is the same run otherwise (ADR-0089, amended).
- **Held by.** `tests/regression/test_refusals_are_let_go_of.py::test_the_newest_are_kept_and_the_rest_counted`, `tests/regression/test_refusals_are_let_go_of.py::test_it_is_the_same_wherever_the_run_was_stopped`, `tests/regression/test_refusals_are_let_go_of.py::test_no_other_policy_reaches_them_and_none_is_written_otherwise_than_it_was`

## V45-F99: A run built by the lab could commit no more than its cash

*missing functionality, moderate; phase 3; **Fixed***

- **Where.** alphalab/lab/_configure.py
- **What it is for.** Build a run with every choice stated by its author.
- **Expected.** An account that trades contracts on margin says how much its orders may commit.
- **Observed.** run_config gives allocation the cash as its whole capital, with nothing to say otherwise: 40 perpetuals and 40 futures worth 200,000 each way were refused whole on an account of 200,000.
- **To see it.** A spread of two futures, each leg worth the account, through lab.run_config: 'Requested notional plus outstanding commitment exceeds global capital'. Found by taking one idea from a hypothesis to a live session (T45-05).
- **What it costs.** Research on futures, perpetuals or spreads had to leave the lab, or reach into what it had built.
- **Who meets it.** Futures, options sold, perpetuals, forwards and spreads, everywhere
- **Solution.** with_capital(config, amount), beside with_allocator. A default argument would break the lab's rule that it defaults nothing, and a required one every released call.
- **What must hold.** Everything else of the configuration is as it was; nothing, less than nothing and no number are refused.
- **What was done.** lab.with_capital says what a run's orders may commit in all; its limits and margins hold it as before.
- **Held by.** `tests/unit/lab/test_lab.py::test_a_configuration_says_how_much_its_orders_may_commit`, `tests/experiments/test_one_idea_all_the_way.py::test_5_one_idea_all_the_way`

## V45-F100: A strategy that trades packages stopped trading at a venue

*missing functionality, major; phase 3; **Fixed***

- **Where.** alphalab/runtime/_pipeline/packages.py, runtime/live.py, runtime/broker_routing.py, broker/protocol.py
- **What it is for.** Carry what a strategy asks for to wherever its orders execute.
- **Expected.** A spread backtested as one order goes to a venue that trades it as one, or as its legs where its author accepts that.
- **Observed.** Every package was refused under EXTERNAL routing, whatever its venue can do: 'A package's legs are worked together by the simulator'. No adapter could be given one.
- **To see it.** Any strategy that returns an IntentKind.PACKAGE, in a LiveSession. Found by taking one idea from a hypothesis to a live session (T45-05).
- **What it costs.** A strategy validated in a backtest, a replay and a paper session did nothing on its first day live, and its author had to write another that trades the legs apart.
- **Who meets it.** Spreads, rolls, hedged pairs, butterflies and carry trades at every venue
- **Solution.** The configuration says what the venue does with a package (PackagesAtVenue). WHOLE sends it by an adapter that is a PackageBroker; AS_LEGS sends each leg as an order of its own, if each may be sent alone.
- **What must hold.** Twelve random sessions end with their backtest's book. Partial fills, a limit, a dropped line, a restart before and after it is sent, a leg lost before it, an adapter that cannot, a leg sent alone, and the margin of a leg by itself.
- **What was done.** A package goes to its venue as the run says; what states nothing is refused as before (ADR-0138).
- **Held by.** `tests/integration/test_a_package_goes_to_its_venue.py::test_a_session_ends_with_the_book_its_backtest_made`, `tests/integration/test_a_package_goes_to_its_venue.py::test_a_venue_is_sent_one_order_for_all_its_legs_and_each_fills_on_its_own`, `tests/integration/test_a_package_goes_to_its_venue.py::test_its_legs_go_as_orders_of_their_own_which_nothing_holds_together`, `tests/integration/test_a_package_goes_to_its_venue.py::test_an_account_has_to_carry_each_leg_alone_where_it_may_be_all_there_is`, `tests/integration/test_a_package_goes_to_its_venue.py::test_an_adapter_that_takes_one_order_at_a_time_is_refused_before_anything_is_sent`, `tests/experiments/test_one_idea_all_the_way.py::test_5_one_idea_all_the_way`

## V45-F101: A package waiting for its price could not be withdrawn

*missing functionality, major; phase 3; **Fixed***

- **Where.** alphalab/runtime/_pipeline/amendments.py
- **What it is for.** Let a strategy take back what it asked for.
- **Expected.** A package good until cancelled can be cancelled.
- **Observed.** A cancel naming a leg is refused, since the legs go together, and a cancel naming the package's label was ignored without a word.
- **To see it.** A spread with a limit, then a CANCEL of its label: it rests, and fills when the market comes to it. Of v4.5's own making (V45-F25), which gave a package a price to wait for. Found by taking one idea from a hypothesis to a live session (T45-05).
- **What it costs.** A strategy that changed its mind was filled on the old one, at any later time.
- **Who meets it.** Every package with a limit, and one resting after a turn at which it did not fill
- **Solution.** A cancel whose instrument is a package's label withdraws every package the strategy alone has under it, and metadata['order'] names one by its package_id.
- **What must hold.** What was held is free; one at another price takes its place in the same return; of two the one named goes; one netted with another strategy's stays and its strategy is told; a label that is an instrument means the instrument, as it did; at a venue it works on until the venue says otherwise.
- **What was done.** A cancel names a package by its label (ADR-0138).
- **Held by.** `tests/integration/test_a_package_is_withdrawn.py::test_it_is_withdrawn_whole_by_its_label_and_what_it_held_is_free`, `tests/integration/test_a_package_is_withdrawn.py::test_of_two_under_one_label_the_one_it_names_goes`, `tests/integration/test_a_package_is_withdrawn.py::test_what_another_strategy_is_in_as_well_is_not_withdrawn`, `tests/integration/test_a_package_goes_to_its_venue.py::test_it_is_withdrawn_by_its_label_and_works_until_its_venue_says_so`

## V45-F102: A run saved with a priced package waiting told v4.4 it could go on with it

*bug, major; phase 3; **Fixed***

- **Where.** alphalab/runtime/snapshot.py _written_version
- **What it is for.** Write a run at the earliest version that can say what it says.
- **Expected.** A release that knows nothing of a package's price refuses the save.
- **Observed.** It was written at pipeline version 8. v4.4.0's engine read it without complaint, and holds the package as one at the market.
- **To see it.** A replay paused with a spread waiting at 1.50, saved here and decoded by v4.4.0's source. Of v4.5's own making (V45-F25). Found by taking one idea from a hypothesis to a live session (T45-05).
- **What it costs.** Going back a release, or a fleet half way through an upgrade, would fill the package at any price.
- **Who meets it.** Saved runs with a package waiting for its price
- **Solution.** A package held to a price is a reason to write version 11, beside an order worked by an algorithm it names.
- **What must hold.** Version 11 exactly while one waits and 8 before and after; one at the market is written as it was; a frozen payload of one.
- **What was done.** Written at version 11 while one waits, which v4.4 refuses.
- **Held by.** `tests/integration/test_a_package_is_withdrawn.py::test_a_run_saved_while_one_waits_says_that_only_v45_can_go_on_with_it`, `tests/regression/test_schema_upgrades_v4_5_0.py::test_each_reason_to_write_the_newest_pipeline_has_a_payload`

## V45-F103: What a strategy placed at the close of an instant it was not told of

*bug, moderate; phase 3; **Fixed***

- **Where.** alphalab/runtime/_pipeline/feedback.py _dispatch_instant
- **What it is for.** Tell a strategy what became of what it asked for.
- **Expected.** An amendment or a package placed from on_slice, on_timer or on_observation is told of as one placed from on_bar is.
- **Observed.** Nothing was said unless an ordinary order was asked for beside it. The amended order had a new name its strategy never learned.
- **To see it.** A bid amended at a slice, alone and beside another order: told of in the second and not in the first, on v4.4.0 and here. Found by taking one idea from a hypothesis to a live session (T45-05).
- **What it costs.** A strategy that decides at slices could not name its own package or amended order, to withdraw or to follow it. At a venue, where nothing is said again, it never would.
- **Who meets it.** Every strategy that amends or trades packages from a slice, a timer or an observation
- **Solution.** The step that places them says so, whatever else was asked for.
- **What must hold.** With and without an order beside it. Every recorded result in the repository is what it was.
- **What was done.** An instant tells of everything it placed.
- **Held by.** `tests/integration/test_a_package_is_withdrawn.py::test_an_amendment_asked_for_at_an_instant_is_told_of_with_nothing_beside_it`, `tests/integration/test_a_package_is_withdrawn.py::test_it_is_told_of_as_it_is_placed_with_the_name_to_withdraw_it_by`

## V45-F104: A guide promised word of every order's end, and one is not given

*documentation issue, minor; phase 3; **Fixed***

- **Where.** docs/COMPOSING_STRATEGIES.md; alphalab/strategy/events.py OrderEvent
- **What it is for.** Say what a strategy hears, and what it does not.
- **Expected.** A strategy written from the guide runs the same in a backtest and at a venue.
- **Observed.** 'An order's end reaches on_order whoever ended it.' In a run that fills its own orders, a strategy's own cancel takes effect at once and nothing is said; a venue says 'cancelled'.
- **To see it.** A bid withdrawn by its strategy in a backtest, with on_order kept: no word. The test that holds the two alike set it aside since v4.4. Found by taking one idea from a hypothesis to a live session (T45-05).
- **What it costs.** A strategy that waits for 'cancelled' before it asks again trades at a venue and stops for ever in its backtest.
- **Who meets it.** Strategies that replace their own orders
- **Solution.** The guide and the event say so, and what to ask instead: context.orders, which answers alike in both. Saying it in a backtest would change what every released strategy hears, and some would trade on it.
- **What must hold.** The order is gone from context.orders at the next event, for an order and for a package, and nothing is said.
- **What was done.** The guide says what is not told and how to know; the engine is as it was.
- **Held by.** `tests/integration/test_a_package_is_withdrawn.py::test_ones_own_withdrawal_is_seen_in_ones_orders_and_not_said`

## V45-F105: A search was refused at its end for a reason that was not its own

*documentation issue, minor; phase 3; **Fixed***

- **Where.** alphalab/lifecycle/selection.py trial_matrix_from_captures
- **What it is for.** Say why trials cannot be compared.
- **Expected.** The reason, and what to state instead.
- **Observed.** Trials that hold a perpetual on different days are paid its funding at different instants, and EVERY_INSTANT reads each run at its own. The refusal spoke of insolvency alone.
- **To see it.** Six answers to when to hold a perpetual, read at EVERY_INSTANT: 342 instants and 355. Found by taking one idea from a hypothesis to a live session (T45-05).
- **What it costs.** A researcher looked for an insolvency there was none of, after every trial had been run.
- **Who meets it.** Searches over anything paid between records: funding, dividends, coupons, interest
- **Solution.** The refusal names the cause and the two grids that are the same for every trial, and the guide says it where the grid is chosen.
- **What must hold.** Refused by that message at EVERY_INSTANT, and compared at FixedInterval.
- **What was done.** The refusal and the guide say to read a search on a grid of its own.
- **Held by.** `tests/integration/test_selection_over_captures.py::test_two_that_are_paid_at_different_times_are_compared_on_a_grid_of_their_own`

## V45-F106: A hedged pair was refused by a limit on net exposure it keeps to

*bug, major; phase 3; **Fixed***

- **Where.** alphalab/runtime/_pipeline/risk_checks.py, risk/projection.py
- **What it is for.** Judge a package as it will fill: every leg or none.
- **Expected.** A purchase and a sale of as much are nothing net, and a limit on net exposure passes them.
- **Observed.** Each leg was judged on the book the legs before it leave, so the first stood for the whole: 10,000 bought beside 10,000 sold was refused under any limit below 10,000, whichever was named first.
- **To see it.** A pair of 1,000 and 500 under a net limit of 900, on v4.4.0 and here. V45-F41 had corrected what the legs cost and left this. Found by testing what a session may send leg by leg.
- **What it costs.** A book that has to be neutral, which is who sets a net limit, could trade no pair larger than it.
- **Who meets it.** Market-neutral books, pairs, spreads, rolls and hedges
- **Solution.** The net exposure a leg is judged at counts what the legs still to come are worth, signed and in the base currency, as the margin and the limits on currencies already did.
- **What must hold.** Each way round, two for one, three legs, a leg in another currency, each at its edge, and a book already past its limit.
- **What was done.** A limit on net exposure reads what the package comes to; one on gross reads each leg, as it did (ADR-0106, amended).
- **Held by.** `tests/integration/test_a_package_is_approved_whole.py::test_a_limit_on_net_exposure_reads_what_the_legs_come_to`, `tests/integration/test_a_package_is_approved_whole.py::test_a_leg_abroad_counts_at_what_it_is_worth_here`, `tests/integration/test_a_package_is_approved_whole.py::test_a_pair_is_no_way_round_a_limit_the_book_is_past`

## V45-F107: A session exercised options its broker was never asked to

*bug, critical; phase 3; **Fixed***

- **Where.** alphalab/runtime/_pipeline/exercises.py
- **What it is for.** Keep a session's book what its account holds.
- **Expected.** What only the account's holder can do is asked of them, and booked when it is done.
- **Observed.** A strategy's EXERCISE was carried out in the book of a live session as it is in a backtest: two calls gone, two hundred shares come, twenty thousand paid. Nothing was sent to anybody, and nothing said so.
- **To see it.** An American call held in a LiveSession whose strategy exercises it, on v4.4.0 and here. Found by asking of every instruction what it does where a venue holds the account, after V45-F100.
- **What it costs.** The book was wrong from then on. The strategy traded shares the account did not have, and a sale of them was a short nobody meant.
- **Who meets it.** Every live session that holds options
- **Solution.** Refused under external routing, with whose, of what and how many, as a conversion already was. LiveSession.exercise and apply_exchange book what the holder did, and part says for whom.
- **What must hold.** Nothing moves; once booked, the book is the backtest's; of two strategies that hold the same, the one that asked; a part that is not of its holding; what no holder could make is refused for that; a conversion too.
- **What was done.** A session moves nothing and says who is to be asked; the host books it (ADR-0139).
- **Held by.** `tests/integration/test_what_only_the_accounts_holder_can_do.py::test_a_session_moves_nothing_and_says_who_is_to_be_asked_for_what`, `tests/integration/test_what_only_the_accounts_holder_can_do.py::test_once_its_holder_has_made_it_the_book_is_the_backtests`, `tests/integration/test_what_only_the_accounts_holder_can_do.py::test_of_two_that_hold_the_same_it_is_booked_to_the_one_that_asked`, `tests/integration/test_what_only_the_accounts_holder_can_do.py::test_a_conversion_is_its_holders_too`

## V45-F108: An order good until an instant reached its venue without the instant

*bug, major; phase 3; **Fixed***

- **Where.** alphalab/broker/order.py, broker/adapter.py, runtime/broker_routing.py
- **What it is for.** Send a venue the order its strategy asked for.
- **Expected.** A bid good until three o'clock is over at three o'clock.
- **Observed.** The venue was sent a lifetime of 'good till a date' and no date, and a day whose close its strategy had stated as an ordinary day. The order worked on.
- **To see it.** A bid with expire_at of 5.0 in a LiveSession, still working at 7.0; in the backtest it ended at 5.0. On v4.4.0 and here. Found by sending each thing an order's terms may say to a stand-in venue, after V45-F100 and V45-F107.
- **What it costs.** An order filled at a price its strategy had stopped wanting, hours after it was to be gone.
- **Who meets it.** Every live strategy that says when an order ends
- **Solution.** BrokerOrder.expire_at, given to the adapter and kept in the mirror, whose format says so at version 4.
- **What must hold.** Each lifetime and end; the order ends at its venue when its backtest ended it; saved, restored, refused under every older version; one that says neither is written as it was.
- **What was done.** The venue is told when an order ends (ADR-0140).
- **Held by.** `tests/integration/test_a_venue_is_told_what_an_order_says.py::test_it_is_told_when_an_order_ends_and_where_it_goes`, `tests/integration/test_a_venue_is_told_what_an_order_says.py::test_an_order_ends_at_its_venue_when_its_backtest_ended_it`, `tests/integration/test_a_venue_is_told_what_an_order_says.py::test_a_session_saved_with_one_keeps_what_its_venue_was_told`

## V45-F109: An amendment that moved an order's end was passed over

*bug, moderate; phase 3; **Fixed***

- **Where.** alphalab/runtime/_pipeline/amendments.py _amends_requested
- **What it is for.** Change what an amendment changes.
- **Expected.** An order amended to end later ends later.
- **Observed.** Only the prices and the quantity were compared, so one that changed the end alone asked for nothing and nothing was said. Beside a smaller quantity, the quantity moved and the end did not.
- **To see it.** A bid good until 5.0, amended at 3.0 to 9.0: it expired at 5.0, with no refusal, on v4.4.0 and here. Found by sending each thing an order's terms may say to a stand-in venue, after V45-F100 and V45-F107.
- **What it costs.** A strategy believed an order was still working, or gone, when it was not.
- **Who meets it.** Strategies that amend orders with an end
- **Solution.** The end is read as the prices are. Another end is another order, at the back of its queue; a venue is not asked for one, and the strategy is told.
- **What must hold.** Later, earlier, with a smaller quantity, and the same; a day's order amended without a word of its end; at a venue, refused and told.
- **What was done.** An amendment reads every term an order may change (ADR-0140).
- **Held by.** `tests/integration/test_a_venue_is_told_what_an_order_says.py::test_an_amendment_moves_an_orders_end`, `tests/integration/test_a_venue_is_told_what_an_order_says.py::test_a_day_order_amended_without_a_word_of_its_end_keeps_it`, `tests/integration/test_a_venue_is_told_what_an_order_says.py::test_a_venue_is_not_asked_for_another_end_and_the_strategy_is_told`

## V45-F110: An order that named a venue did not say so to the one it was sent to

*bug, moderate; phase 3; **Fixed***

- **Where.** alphalab/runtime/_pipeline/reports.py, broker/order.py
- **What it is for.** Send a venue the order its strategy asked for.
- **Expected.** A broker that routes to several venues is told which was asked for.
- **Observed.** The name was dropped without a word.
- **To see it.** A bid naming XNYS in a LiveSession: nothing in the order its adapter is given says so. On v4.4.0 and here. Found by sending each thing an order's terms may say to a stand-in venue, after V45-F100 and V45-F107.
- **What it costs.** A strategy backtested on one venue's costs was routed wherever its broker chose.
- **Who meets it.** Strategies that choose their venue, through a broker that routes
- **Solution.** BrokerOrder.venue, from the order's terms, across a restart too.
- **What must hold.** Told by name, and after a restart with the order not yet sent.
- **What was done.** The adapter is told which venue was named (ADR-0140).
- **Held by.** `tests/integration/test_a_venue_is_told_what_an_order_says.py::test_it_is_told_when_an_order_ends_and_where_it_goes`, `tests/integration/test_a_venue_is_told_what_an_order_says.py::test_an_order_named_for_a_venue_is_sent_by_name_after_a_restart`

## V45-F111: A strategy that names its algorithm stopped trading at a venue

*missing functionality, major; phase 3; **Fixed***

- **Where.** alphalab/runtime/_pipeline/settlement.py, runtime/live.py
- **What it is for.** Carry what a strategy asks for to wherever its orders execute.
- **Expected.** A session whose host runs the algorithm works the order by it.
- **Observed.** Every order that named one was refused under external routing, and nothing could be said to have it accepted.
- **To see it.** An order naming TWAP in a LiveSession: 'the run has no execution plan to say how', and a session takes none. Of v4.5's own making (V45-F67), as far as naming goes. Found by sending each thing an order's terms may say to a stand-in venue, after V45-F100 and V45-F107.
- **What it costs.** A strategy whose orders were worked by name in its backtest placed none of them live.
- **Who meets it.** Every strategy that says how its orders are worked
- **Solution.** ExecutionPipelineConfig.host_algorithms says which the host works. Such an order is held for it, never sent whole, and goes as the children it routes.
- **What must hold.** A session whose host uses AlphaLab's own algorithms ends with its backtest's book, in one go and restarted at every quote; never sent whole; one the host does not work, a stop and an immediate order are refused and told.
- **What was done.** A session's host works an order by the algorithm it names (ADR-0140).
- **Held by.** `tests/integration/test_a_venue_is_told_what_an_order_says.py::test_a_session_works_an_order_by_the_algorithm_it_names_as_its_backtest_did`, `tests/integration/test_a_venue_is_told_what_an_order_says.py::test_one_that_names_an_algorithm_is_never_sent_whole`, `tests/integration/test_a_venue_is_told_what_an_order_says.py::test_one_its_host_does_not_work_is_refused_and_told`
