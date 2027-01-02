# Golden v4.5.0 snapshot payloads

Every file here is the exact text AlphaLab **4.5.0** writes, produced by
`docs/audit/scripts/generate_v4_5_0_snapshot_fixtures.py` from the release's own source, with
`tests/regression/v4_5_0_workloads.py`. 4.5.0 was developed under its own version, so the source
is the release candidate and not a tag:

```bash
OUT="$(mktemp -d)/v4.5.0"
PYTHONPATH=. python3.12 docs/audit/scripts/generate_v4_5_0_snapshot_fixtures.py "${OUT}"
```

Every identifier comes from a seeded stream, so the script writes these bytes on every run. The
suite runs it again and compares every file, and once more as on a host whose maths library
differs in the last digit. Before writing a payload the script holds the build to its own
contract: read back and taken on with freshly built objects, it finishes as the run nothing
stopped does, and it carries what it was chosen to freeze.

**What is not here.** 4.5.0 writes everything 4.4.0 froze byte for byte as 4.4.0 wrote it, which
`tests/regression/test_schema_upgrades_v4_4_0.py` checks by running that set's own generator on
this build. So this set holds only what no earlier release could write, and the set beside it
stands for the rest.

`tests/regression/test_schema_upgrades_v4_5_0.py` holds the contract for every later build: each
payload is decoded and written back byte for byte; each paused replay goes on to the result
recorded here; and a payload that says it is of an older version than it is, or of one nobody has
written, is refused. `tests/regression/test_corrupt_payloads_are_refused.py` damages them, field
by field, and holds the decoder and the restore to refusing each by their own errors.

| File | Subsystem | Schema at 4.5.0 |
| --- | --- | --- |
| `replay_*.json` (nineteen) | paused replays, below | 3 |
| `instrument_*.json` beside them | the instrument registry each replay held | 4, or 6 for terms of this release's conventions |
| `instrument_every_contract.json` | one instrument of each kind of contract, and of each convention an instrument may state only since v4.5 | 6 |
| `live_told.json` | a live session stopped with its line down, whose venue was told when an order ends and where it goes, and whose host has an order to work (ADR-0140) | 3, and its venue's mirror 4 |
| `expected/identities.json` | what 4.5.0 computed from them: each uninterrupted run's `result_id`, each registry's digest, every file's SHA-256 | — |

Each replay is a workload `tests/regression/v4_5_0_workloads.py` names, paused after the record
given. The pipeline in it is at version 11 where that column says so, and the books in it at the
version named:

| File | Workload | Paused after | What no earlier release could write |
| --- | --- | --- | --- |
| `replay_whole_instant.json` | `tests/integration/test_an_account_is_judged_when_its_instant_is_whole.py` | 3 of 14 | an instant read in part, in a run judged once it is whole: pipeline 11 (ADR-0127) |
| `replay_haircut.json` | `tests/integration/test_what_other_currencies_answer_for.py` | 3 of 5 | part of a currency that answers for no margin: pipeline 11, portfolio 7 (ADR-0128) |
| `replay_own_terms.json` | `tests/integration/test_a_researchers_own_terms_are_saved.py` | 5 of 10 | a margin model and a contract's value of the researcher's own, named and not carried: portfolio 7, registry 6 (ADR-0129) |
| `replay_crossed.json` | `tests/integration/test_what_strategies_sell_each_other.py` | 6 of 8 | what one strategy sold another, and what each has made: pipeline 11, allocation 5 (ADR-0133, ADR-0134) |
| `replay_failed_strategy.json` | `tests/integration/test_a_failed_strategy_is_closed_out.py` | 7 of 16 | a failed strategy's holding still to be closed: pipeline 11 (ADR-0132) |
| `replay_answers.json` | `tests/integration/test_what_strategies_tell_each_other.py` | 2 of 4 | what strategies told each other, and where that was ended (ADR-0109) |
| `replay_timers.json` | `tests/integration/test_a_strategy_asks_to_be_woken.py` | 2 of 4 | a timer asked for and still to come: pipeline 11 (ADR-0109) |
| `replay_named_requests.json` | `tests/integration/test_a_request_is_known_by_its_name.py` | 6 of 14 | what a strategy called each of its requests: pipeline 11, allocation 5 (ADR-0125) |
| `replay_named_plan.json` | `tests/integration/test_a_venues_largest_order.py` | 3 of 12 | an order worked by the algorithm it names, in children no larger than its venue takes: pipeline 11, portfolio 7, registry 6 (ADR-0126, ADR-0130) |
| `replay_named_limit.json` | `tests/regression/test_a_refusal_says_which_limit.py` | 3 of 16 | a refusal still to be told, with the limit it passed, and an instrument's own limits: pipeline 11 (V45-F53, ADR-0105) |
| `replay_refusals.json` | `tests/regression/test_refusals_are_let_go_of.py` | 40 of 60 | the newest of what strategies were refused, and how many went before: pipeline 11 (V45-F98) |
| `replay_priced_package.json` | `tests/integration/test_a_package_has_a_price.py` | 5 of 10 | a package waiting for its price, what its venue does with one, and the algorithms its host works orders by: pipeline 11 (ADR-0110, ADR-0138, ADR-0140) |
| `replay_conversion.json` | `tests/integration/test_a_holder_converts_what_it_holds.py` | 7 of 10 | a bond converted, its shares on their way, and a conversion refused: registry 6 (ADR-0111) |
| `replay_share_taken.json` | `tests/integration/test_a_liquidity_cap_is_the_runs.py` | 4 of 10 | what the run took of a bar, where its fills would say otherwise: pipeline 11 (ADR-0104) |
| `replay_currency_limits.json` | `tests/integration/test_what_currency_deals_leave_open.py` | 6 of 40 | what an account may have of each currency: pipeline 11 (ADR-0123) |
| `replay_delivered_rules.json` | `tests/integration/test_a_locked_limit_and_a_short_sales_price.py` | 4 of 6 | a limit that locks and a short sale's price test, told of during the run: pipeline 11 (ADR-0105) |
| `replay_changing_terms.json` | `tests/integration/test_terms_that_change_during_a_run.py` | 3 of 7 | a settlement cycle and a trading week that change: pipeline 11, registry 6 (ADR-0107) |
| `replay_payable_dividend.json` | `tests/integration/test_a_dividend_is_earned_and_then_paid.py` | 4 of 7 | a dividend earned and not yet paid: portfolio 7 (ADR-0108) |
| `replay_quoted_in_yield.json` | `tests/integration/test_what_a_contract_is_worth.py` | 3 of 5 | a position in a contract worth no multiple of its price: portfolio 7, registry 6 (ADR-0102) |
