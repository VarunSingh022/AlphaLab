# Golden v4.3.0 snapshot payloads

Every file here is the exact text AlphaLab **4.3.0** writes, produced by
`docs/audit/scripts/generate_v4_3_0_snapshot_fixtures.py` from the release's
own source, with `tests/regression/v4_3_0_workloads.py`. 4.3.0 was developed
under its own version, so the source is the release candidate, not a tag:

```bash
OUT="$(mktemp -d)/v4.3.0"
PYTHONPATH=. python3.12 docs/audit/scripts/generate_v4_3_0_snapshot_fixtures.py "${OUT}"
```

Every identifier comes from a seeded stream -- v4.2.1's seed -- so the script
writes these bytes on every run; two runs into two empty directories were
compared file for file before this set was committed. Before writing each
paused replay and checkpoint, the script held the build to its own contract:
read back and resumed with freshly built objects, each finished as the
uninterrupted run did, and each of 4.3.0's own payloads carries what it was
chosen to freeze.

`tests/regression/test_schema_upgrades_v4_3_0.py` holds the contract for every
later build: each payload is decoded and written back byte for byte; each paused
replay, restored with its workload's freshly built objects, resumes to the
`result_id` 4.3.0 computed for the run that never paused; both checkpoints
continue to their own; each registry's digest is the one its replay recorded;
and the evidence store reads back verified. The certificate's REP-3 decodes
every top-level payload with every other release's.

**What did not move.** Every workload v4.2.1 froze is frozen again here, as
4.3.0 writes it. Forty of those forty-one files are byte for byte what v4.2.1
wrote. The forty-first, `lifecycle.json`, differs only in the tracker run's
identifier, which v4.3 derives from what the run is (DET-007), and in the
release packages' checksums taken over it. The test holds both statements.

| File | Subsystem | Schema at 4.3.0 |
| --- | --- | --- |
| `portfolio.json` | portfolio | 5 |
| `oms.json` | OMS | 2 |
| `allocation.json`, `allocation_eur.json` | allocation; the second budgeted in EUR | 3 |
| `instrument.json` | instrument registry, a dated alias included | 4 |
| `lifecycle.json` | lifecycle | 2 |
| `fx_feed.json` | FX feed | 1 |
| `run_backtest.json` | run envelope (pipeline 8) | 5 |
| `run_ticks.json` | run envelope whose market history holds trade prints | 5 |
| `live.json` | live envelope (run 5, broker 2) | 3 |
| `broker.json` | broker | 2 |
| `run_store/…/00000000000000000001.runstate` | `FileRunStateStore` envelope around `run_backtest.json` | run-state envelope 1 |
| `replay_*.json` (twenty) | paused replays, the run nested (run 5; pipeline 8, or 9 for four) | 3 |
| `instrument_*.json` (fifteen) | the instrument registry each replay held | 4 |
| `checkpoints/chain_{0,1,2}.json` | v4.2.1's chain, taken after records 6, 12 and 18 of the replay workload run as a session, given no schedule binding | checkpoint 2 (run 5) |
| `checkpoints/full_18.json` | the full capture of the state the chain's last link reaches | run 5 |
| `checkpoints/bound_3.json` | a checkpoint bound to its schedule, after record 3 of the provenance workload | checkpoint 3 (run 5) |
| `evidence_store/` | a reproducibility manifest, a strategy fingerprint and a run's provenance in a file evidence store | evidence envelope 1; run provenance 1 |
| `expected/identities.json` | what 4.3.0 computed from them: each uninterrupted run's `result_id`, each registry's digest, each piece of evidence's reference, every file's SHA-256 | — |

Each paused replay is a workload `tests/regression/v4_3_0_workloads.py` names,
paused after the record given. The first eleven are v4.2.1's (see that set's
README); 4.3.0's own:

| File | Workload | Paused after | What no earlier frozen payload held |
| --- | --- | --- | --- |
| `replay_package_next_open.json` | `tests/integration/test_package_intents.py` | 3 of 6 | a package's legs under next-open fills: pipeline 9 (ADR-0060, ADR-0062) |
| `replay_package_remainder.json` | `tests/integration/test_package_intents.py` | 2 of 6 | a resting remainder: pipeline 9 (ADR-0060) |
| `replay_latency.json` | `tests/regression/test_latency_pricing.py` | 3 of 6 | latency priced after an order's way to the market: pipeline 9 (ADR-0060) |
| `replay_venues.json` | example 82 | 12 of 60 | two declared venues and a router: pipeline 9 (ADR-0061) |
| `replay_keep_equity.json` | `tests/integration/replay_workload.py` | 11 of 24 | a retention policy keeping the whole equity curve (ADR-0055) |
| `replay_delivered_controls.json` | `tests/integration/test_live_controls.py` | 4 of 5 | a halt, its end and a band announced during the run (FUT-044) |
| `replay_fx_roll.json` | `tests/integration/test_fx_booking.py` | 1 of 3 | an FX forward booked as the two currencies it exchanges, pending to value (ADR-0067) |
| `replay_ndf.json` | `tests/integration/test_ndf_settlement.py` | 2 of 3 | a non-deliverable forward dealt and fixed, its settlement due (ADR-0067) |
| `replay_universe.json` | `tests/integration/test_survivorship_is_caught.py` | 6 of 480 | a registry carrying a historical universe (ADR-0059) |

Example 84's carry book is not among them: it keeps its open forwards in the
strategy's own memory, which no snapshot carries, so a paused run of it cannot
resume as it ran. The FX forward is frozen from a strategy that decides by the
instant alone.

`expected/` is a directory of its own because REP-3 decodes every top-level
`*.json` as a payload. The run store and the evidence store are bytes their
digests are taken over; every text file is checked out with LF on every
platform (`.gitattributes`).

A frozen payload is restored only with the workload that wrote it. A change to
one of these workloads makes the restore refuse its payload, naming the dataset,
schedule or object that differs; the answer is to keep the v4.3.0 workload, never
to regenerate a fixture.
