# Golden v4.4.0 snapshot payloads

Every file here is the exact text AlphaLab **4.4.0** writes, produced by
`docs/audit/scripts/generate_v4_4_0_snapshot_fixtures.py` from the release's own source, with
`tests/regression/v4_4_0_workloads.py`. 4.4.0 was developed under its own version, so the source
is the release candidate and not a tag:

```bash
OUT="$(mktemp -d)/v4.4.0"
PYTHONPATH=. python3.12 docs/audit/scripts/generate_v4_4_0_snapshot_fixtures.py "${OUT}"
```

Every identifier comes from a seeded stream, so the script writes these bytes on every run. The
suite runs it again and compares every file, and once more as on a host whose maths library
differs in the last digit. Before writing a payload the script holds the build
to its own contract: read back and taken on with freshly built objects, it finishes as the run
nothing stopped does, and it carries what it was chosen to freeze.

`tests/regression/test_schema_upgrades_v4_4_0.py` holds the contract for every later build: each
payload is decoded and written back byte for byte; each paused replay, the live session, the
branched run and both checkpoints go on to the results recorded here; the captured replay ends
with the series and the trace of the whole; the evidence store reads back verified; and a payload
that says it is of an older version than it is, or of one nobody has written, is refused.

**What moved since v4.3.0.** Every workload v4.3.0 froze is frozen again here, as 4.4.0 writes it,
and all but two of those 59 files are byte for byte what v4.3.0 wrote:

* `replay_latency.json`: an order held to a later event now says that it is to take the market
  there (`to_take`, V44-F58);
* `replay_ndf.json`: the notional a forward reserves is its price converted, 1,002,000 dollars,
  where v4.3.0 rounded the price to cents first and reserved 1,000,000 (V44-F39). Run from its
  start it ends with another `result_id`, since its events hold that notional. The payload
  v4.3.0 froze goes on to the result v4.3.0 computed.

The test names both, field by field.

| File | Subsystem | Schema at 4.4.0 |
| --- | --- | --- |
| everything v4.3.0's set holds | see that set's README | as it was: 4.4.0 writes a payload at the lowest version that can say what it says |
| `replay_*.json` (thirty-three) | paused replays: v4.3.0's twenty, and the thirteen below | 3, or 4 for a captured or counted one |
| `instrument_*.json` | the instrument registry each replay held | 4, or 5 for terms of this release's conventions |
| `live_bracket.json` | a live session, its line down: a fill its strategy has not been told of, a change its venue has not been asked for, and how far its inputs have been told | 4 (run 5, pipeline 10, broker 3) |
| `run_branch.json` | a run taken up on a branch of its identifier stream | 5 (pipeline 10) |
| `fx_feed_curves.json` | a rate feed holding forward curves and discount factors | 2 |
| `lifecycle_counted.json` | registries approved at an instant counted in nanoseconds | 3 |
| `evidence_store/` | v4.3.0's three, and a run's manifest and provenance made together, at a counted instant | evidence envelope 1; run provenance 1 and 2 |
| `expected/identities.json` | what 4.4.0 computed from them: each uninterrupted run's `result_id`, the captured series and trace, each registry's digest, each piece of evidence's reference, every file's SHA-256 | — |

4.4.0's own paused replays, each a workload `tests/regression/v4_4_0_workloads.py` names, paused
after the record given:

| File | Workload | Paused after | What no earlier frozen payload held |
| --- | --- | --- | --- |
| `replay_valued_forward.json` | `tests/integration/test_forward_valuation_in_a_run.py` | 2 of 5 | a policy valuing forwards, the curve and the factors held: portfolio version 6 (ADR-0084) |
| `replay_margined_forward.json` | `tests/integration/test_fx_margin_in_a_run.py` | 5 of 7 | a dealer's agreement, what is posted with it and an offset working (ADR-0085) |
| `replay_walked_book.json` | `tests/integration/test_orders_walk_the_displayed_book.py` | 2 of 6 | a book this run has taken from, and an order still to meet it (ADR-0086) |
| `replay_walked_plan.json` | `tests/integration/test_orders_walk_the_displayed_book.py` | 2 of 6 | a plan's child still to meet the displayed book: algorithm book version 2 (ADR-0086) |
| `replay_recorded_queue.json` | `tests/integration/test_orders_queue_among_recorded_ones.py` | 6 of 15 | a place kept among the orders a feed recorded: queue book version 2 (ADR-0087) |
| `replay_typed_settings.json` | `tests/regression/test_settings_keep_their_types.py` | 3 of 6 | a strategy's settings, each with its type (ADR-0093) |
| `replay_divided_capital.json` | `tests/integration/test_capital_divided_during_a_run.py` | 10 of 20 | capital moved between strategies: allocation version 4 (ADR-0096) |
| `replay_bracket.json` | `tests/integration/test_orders_that_are_alternatives.py` | 3 of 5 | a target half filled and the stop it is an alternative to (ADR-0099) |
| `replay_call_put_off.json` | `tests/integration/test_a_forced_trade_is_placed.py` | 13 of 14 | a margin call that a package has put off for one instant (ADR-0097) |
| `replay_contracts.json` | example 95 | 9 of 58 | a credit index and a note on two shares held, and a resetting swap and a marked loan declared: registry version 5 (ADR-0083, ADR-0090) |
| `replay_nanoseconds.json` | `tests/integration/nanosecond_workload.py` | 90 of 590 | every instant a count of nanoseconds that no float holds (ADR-0092) |
| `replay_recorded_schedule.json` | `tests/integration/test_schedule_in_the_record.py` | 3 of 5 | a run whose record names its schedule: run version 6 (FUT-047) |
| `replay_captured.json` | `tests/integration/test_capturing_a_paused_replay.py` | 11 of 24 | a capture's series and trace so far: replay version 4 (FUT-049) |
