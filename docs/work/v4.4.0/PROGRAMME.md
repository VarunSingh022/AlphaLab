# AlphaLab v4.4.0 -- engine completion, historical roadmap reconciliation and hardening

Rendered by `docs/audit/scripts/programme_register_v44.py` from `programme.json` beside
it; never edited by hand.

Take AlphaLab from the published v4.3.0 baseline to a fully implemented, tested, documented, committed and pushed v4.4.0 release candidate: reconcile every historical obligation from v2.0 to v4.3, deliver the inherited future work (FUT-042, FUT-047 to FUT-055) and, since 2026-12-23 (D-18), every item once placed in v4.5, v5.0, later or research, each inside the 4.x compatibility boundary, harden the engine, and stop at the release-candidate boundary. The tag, the GitHub Release and any package publication are the owner's.

## Baseline

| What | Value |
| --- | --- |
| release | 4.3.0, published 2026-12-19 18:47:52 UTC (Release Publish run 50525149306, immutable, four assets) |
| tag | v4.3.0 (annotated, object fc6c40228a2230fb2c84205a8f37b685cdf88426) |
| commit | e9f2916a43cf46cd1bf295036c134ecf66738804 (PR #22's merge commit, main) |
| tree | dfefc0db2d308fbe840ec26989882a5d231b174c (the release candidate a010e64's tree) |
| hosted ci | main at e9f2916: Continuous Integration 50521014947, CodeQL 50521014862 and Optional Distributions 50521014859 all passed; Release Preflight 50515147942 passed on a010e64 |
| working tree | clean on 2026-12-20; no uncommitted or unrelated work; the worktrees spike/native-compilation (d5163c7) and two detached M11/M12 measurement trees are kept untouched |
| interpreters | local: CPython 3.12.4 (reference machine, Apple arm64), 3.13.18 and 3.14.10; hosted: Linux, macOS and Windows under 3.12, 3.13 and 3.14 (nine required cells) |
| local gate | bash ~/Library/Caches/alphalab-m11/gate.sh a010e64 full: ruff, format, mypy (1,652 files), the whole suite under -W error, the certificate, the v4.3 register, the mutation catalogue, every example, the release build, twine, the distributions check and the rehearsal |

**Branch:** work/v4.4.0-development, from main at e9f2916; pushed to origin. **Pull request:** #23, a draft against main, opened 2026-12-20; never merged by Claude.

## Authority

Granted 2026-12-20, the owner's v4.4.0 execution brief; extended 2026-12-23 by the owner's v4.4.0 execution mandate (D-18). Delegated technical and implementation authority for v4.4.0 only: inspect everything; create and manage v4.4 branches and pull requests; refactor where justified; implement, test and document every approved capability and inherited obligation; commit and push v4.4 work; monitor CI and fix causes; run benchmarks, mutation, stress and security validation; keep the registers, ADRs and evidence. Since 2026-12-23 (D-18): build in v4.4.0 every item the 2026-12-23 decision package had placed in v4.5, v5.0, later or research, and merge v4.4 work into work/v4.4.0-development when its dependencies and required checks pass.

**Binding:**

- The core stays strategy-agnostic: no individual strategy is hard-coded into the engine.
- Global markets, never US-only assumptions.
- Zero mandatory runtime dependencies; optional numerical, ML and DL dependencies behind stable interfaces.
- Production stays pure Python: no mypyc, Cython or platform-specific extension.
- No silent break of a public API, an identity, a persisted format or a deterministic output (docs/api/PUBLIC_API.md: a 4.x release adds and corrects, never breaks).
- Historical releases and tags are preserved; published history is never rewritten.
- No test is weakened, no security relaxed, no failure excluded to reach green.
- No arbitrary untrusted user Python execution without a reviewed isolation boundary.
- No synthetic result presented as real-market evidence; no profitability claim from backtests.
- Important decisions are recorded with rationale, trade-offs and compatibility.

**Reserved to the owner, and forbidden here:**

- Creating or pushing the v4.4.0 tag.
- Publishing a GitHub Release.
- Publishing to PyPI or any package registry.
- Triggering or performing final release publication.
- Representing v4.4.0 as released.
- Force-pushing, rewriting published history, or moving or deleting any existing tag or release.
- Creating v4.5.0 or v5.0 as a destination for v4.4.0's work, or beginning the v4.5.0 strategy research programme.
- Merging into main: the pull request against main is the owner's.

## Current state

Updated 2026-12-23. Remote head: work/v4.4.0-development at 42470e3 (PR #23), the candidate 76c1392 with XGBoost 3.5.0's typing fixed; work/fut-054-structural at bd50baa (PR #24); work/fut-054-bounded at 9cdfd4a (PR #25), which carries both. All three are merged locally into the v4.4.0 line (5430b19), pushed once PR #25's checks pass. Next: D-18's workstreams, W21 to W35 in the order of their dependencies, each merged into the v4.4.0 line when its checks pass; then the extended candidate's gates (W36) and the owner's review of PR #23. The release commit (docs/work/v4.4.0/RELEASE_COMMIT.md), the tag and the publication are the owner's. FUT-054 is closed by the owner's decision, not achieved (D-17).

| Commit | Workflow | Run | Result |
| --- | --- | --- | --- |
| 9cdfd4a | Optional Distributions | 51169149869 | success: every cell, XGBoost 3.5.0 included |
| 9cdfd4a | CodeQL | 51169149596 | success |
| 42470e3 | Optional Distributions | 51169088492 | success: every cell, XGBoost 3.5.0 included |
| 42470e3 | CodeQL | 51169088224 | success |
| 03fd72b | Continuous Integration | 51130733026 | success: all nine Quality Gates cells (D-16's work before the merge) |
| 768bc65 | Benchmarks | 51120534480 | the three authoritative Linux cells passed; the run ends failure because no runner took any of its three macOS diagnostic cells |
| 768bc65 | Benchmarks | 51120556645 | the three authoritative Linux cells passed; the run ends failure because no runner took two macOS diagnostic cells |
| 768bc65 | Continuous Integration | 51120496590 | six of the nine Quality Gates cells passed, every Linux and Windows one; at its first attempt no runner took the three macOS cells, which were cancelled unrun |
| 768bc65 | CodeQL | 51120496704 | success |
| 768bc65 | Optional Distributions | 51120496596 | failure, not this branch's: in the three cells on the newest frameworks, MyPy refuses names XGBoost 3.5.0 (released 2026-12-21) no longer exports explicitly; every other cell passed |
| a0ae962 | Benchmarks | 51098494994 | the three authoritative Linux cells passed; the run ends failure because no runner took a macOS diagnostic cell |
| a0ae962 | Continuous Integration | 51098499683 | eight of the nine Quality Gates cells passed; the run ends failure because no runner took the macOS CPython 3.14 cell in three attempts, so it was cancelled unrun |
| a0ae962 | CodeQL | 51098499564 | success |
| a0ae962 | Optional Distributions | 51098499485 | failure, not this branch's: in the three cells on the newest frameworks, MyPy refuses names XGBoost 3.5.0 (released 2026-12-21) no longer exports explicitly; every other cell passed |
| 98a962f | Benchmarks | 51086587884 | the three authoritative Linux cells passed; the run ends failure because no runner took two macOS diagnostic cells |
| 98a962f | Benchmarks | 51086617254 | the three authoritative Linux cells passed; the run ends failure because no runner took a macOS diagnostic cell |
| 98a962f | Continuous Integration | 51086596809 | seven of the nine Quality Gates cells passed; the run ends failure because no runner took the macOS CPython 3.12 and 3.13 cells, which were cancelled unrun |
| 98a962f | CodeQL | 51086596653 | success |
| 98a962f | Optional Distributions | 51086596815 | failure, not this branch's: in the three cells on the newest frameworks, MyPy refuses names XGBoost 3.5.0 (released 2026-12-21) no longer exports explicitly; every other cell passed |
| 0f60186 | Benchmarks | 51075512082 | the three authoritative Linux cells passed; the run ends failure because no runner took two macOS diagnostic cells |
| 0f60186 | Benchmarks | 51075535671 | the three authoritative Linux cells passed; the run ends failure because no runner took two macOS diagnostic cells |
| 0f60186 | Continuous Integration | 51075527004 | eight of the nine Quality Gates cells passed; the run ends failure because no runner took the macOS CPython 3.12 cell, which was cancelled unrun |
| 0f60186 | CodeQL | 51075526993 | success |
| 0f60186 | Optional Distributions | 51075527008 | failure, not this branch's: in the three cells on the newest frameworks, MyPy refuses names XGBoost 3.5.0 (released 2026-12-21) no longer exports explicitly; every other cell passed |
| edfdc0e | Benchmarks | 51061017774 | failure: PC-07 at 15.59 percent under CPython 3.14, against 15; answered at dbb8459 |
| edfdc0e | Benchmarks | 51061045275 | the three authoritative Linux cells passed; the run ends failure because no runner took a macOS diagnostic cell |
| edfdc0e | Continuous Integration | 51061129903 | success: all nine Quality Gates cells |
| edfdc0e | CodeQL | 51061129917 | success |
| edfdc0e | Optional Distributions | 51061129905 | failure, not this branch's: in the three cells on the newest frameworks, MyPy refuses names XGBoost 3.5.0 (released 2026-12-21) no longer exports explicitly; every other cell passed |
| bd50baa | Continuous Integration | 50681148834 | success: all nine Quality Gates cells (D-14's records' head) |
| bd50baa | CodeQL | 50681148763 | success |
| bd50baa | Optional Distributions | 50681148774 | success |
| 76c1392 | Continuous Integration | 50660120922 | success: all nine Quality Gates cells (the candidate's head) |
| 76c1392 | CodeQL | 50660120926 | success |
| 76c1392 | Optional Distributions | 50660120973 | success |
| adcb314 | Continuous Integration | 50646891559 | success: all nine Quality Gates cells |
| adcb314 | CodeQL | 50646891600 | success |
| adcb314 | Optional Distributions | 50646891519 | success |
| af234f4 | Continuous Integration | 50641070618 | success: all nine Quality Gates cells |
| af234f4 | CodeQL | 50641070347 | success |
| af234f4 | Optional Distributions | 50641070346 | success |
| af234f4 | Benchmarks | 50641869873 | success; FUT-054 not met (1.565 to 1.782) |
| df1dcec | Continuous Integration | 50537369226 | failure: one guard in every cell (V44-F05), fixed at 92a1d03 |

## Workstreams

| ID | Workstream | Obligations | Status | Evidence |
| --- | --- | --- | --- | --- |
| W01 | Baseline verification, historical audit and the programme's registers |  | Complete | docs/work/v4.4.0/HISTORICAL_RECONCILIATION.md (784 items); docs/audit/scripts/historical_reconciliation_v44.py; tests/regression/test_historical_reconciliation_v44.py; tests/regression/test_programme_register_v44.py |
| W02 | A host-independent normal CDF and quantile; the deflated Sharpe ratio in EXPERIMENT evidence | FUT-051; NUM-019 | Hosted CI passed | alphalab/common/_exact_normal.py; tests/unit/test_correctly_rounded_normal.py (pinned to an mpmath oracle); tests/integration/test_deflated_sharpe_in_evidence.py (the class-2 DSR and its evidence_id pinned); tests/regression/test_run_record_is_host_independent.py (NUM-019) |
| W03 | A small-sample correction for Johansen's tests | FUT-053 | Hosted CI passed | alphalab/econometrics/cointegration.py (SmallSampleCorrection, johansen's correction); tests/unit/econometrics/test_johansen_small_sample.py (each case's null rate at T = 100 within three deviations, 2,000 replications a case) |
| W04 | A Gaussian hidden Markov model over several series | FUT-052 | Hosted CI passed | alphalab/econometrics/regimes.py (fit_multivariate_gaussian_hmm); tests/unit/econometrics/test_multivariate_hmm.py (recovery within standard errors; singular covariance refused); standard errors 0.84 to 1.09 times the estimates' spread over 40 simulated samples (recorded in the ledger) |
| W05 | Capturing a paused replay | FUT-049 | Hosted CI passed | alphalab/backtesting/capture.py (run_captured_replay, resume_captured_replay, the capture state); alphalab/backtesting/replay.py (the observed loop); alphalab/backtesting/replay_snapshot.py (schema 4); tests/integration/test_capturing_a_paused_replay.py (every boundary x three extractors; multi-pause) |
| W06 | A delisting settling the positions held through it | FUT-050 | Hosted CI passed | alphalab/instrument/membership.py (stated settlement); alphalab/backtesting/schedule.py (RunSchedule.with_delistings); alphalab/portfolio/corporate_actions.py (_ExtinguishedHolding); alphalab/runtime/_pipeline/exchange.py; tests/integration/test_delisting_settles_held_positions.py (hand-computed long, short, worthless and unstated delistings; replay and paused replay) |
| W07 | Exact apportionment of an execution schedule | FUT-048 | Hosted CI passed | alphalab/execution/algorithms.py (Apportionment, _apportion_exactly); alphalab/backtesting/algorithmic.py (the book writes the choice only when made); tests/unit/execution/test_exact_apportionment.py |
| W08 | A run's record naming its schedule's binding | FUT-047 | Hosted CI passed | alphalab/runtime/schedule_check.py (ScheduleRecording); alphalab/runtime/run.py (RunConfig.schedule_recording, RunState.schedule_binding); alphalab/runtime/run_snapshot.py (version 6, written only for a recording run); tests/integration/test_schedule_in_the_record.py |
| W09 | A manifest that names the registry by its stated version | FUT-042 | Hosted CI passed | alphalab/lifecycle/reproducibility.py (migrate_manifest, ManifestMigration); docs/ADR/0052-registry-identity-in-reproducibility-manifests.md (the migration procedure); tests/integration/test_manifest_migration.py; FUT-042 stays accepted future work for 5.0: the obstacle and alternatives in its v440_outcome |
| W10 | Credit default swaps, total return swaps, securities lending and structured products | FUT-055 | Hosted CI passed | docs/ADR/0079-credit-default-swaps-total-return-swaps-securities-loans-and-structured-notes.md; alphalab/rates/terms.py (CreditDefaultSwapTerms, TotalReturnSwapTerms, SecuritiesLoanTerms, StructuredNoteTerms, NoteCoupon, NoteAutocall, PayoffSegment); alphalab/rates/contracts.py (value_credit_default_swap, value_total_return_swap, value_securities_loan, loan_periods, value_structured_note); alphalab/backtesting/contract_payments.py (credit_default_payments, total_return_payments, securities_loan_payments, structured_note_payments); tests/integration/test_contracts_booking.py (each class on a run, cash by hand); tests/unit/rates/test_contract_valuations.py (valuations against closed forms and hand calculations); Ledger FUT-055 implemented; LIM-014 states what the classes do not express |
| W11 | The v4.3 ADRs' settled limitations: each classified, and the deliverable ones built | ADR-0063 L1; ADR-0065 L1; ADR-0065 L2; ADR-0065 L3; ADR-0065 L4; ADR-0066 L1; ADR-0066 L2; ADR-0067 L1; ADR-0067 L2; ADR-0070 L1; ADR-0070 L2; ADR-0070 L3; ADR-0070 L4; ADR-0070 L5; ADR-0071 L1; ADR-0071 L2; ADR-0071 L3; ADR-0077 L1 | Hosted CI passed | alphalab/futures/chain.py (RollTrigger.OPEN_INTEREST_CROSSOVER, OpenInterest): ADR-0066 limitation 2; tests/unit/futures/test_open_interest_roll.py; docs/ADR/0080-overnight-rates-compounded-in-arrears-and-payment-dates.md: ADR-0065 limitations 1 and 4 and FEA-010; alphalab/rates/overnight.py; alphalab/rates/terms.py (CompoundedInArrears, LegSchedule.payment_lag); alphalab/rates/pricing.py; alphalab/rates/quotes.py (BondQuote payment); alphalab/backtesting/rates_payments.py; tests/unit/rates/test_overnight_compounding.py; tests/integration/test_overnight_booking.py; TST-027: tests/regression/test_every_adr_deferral_is_classified.py reads the heading form; ledger FEA-011 and LIM-016 to LIM-019 |
| W12 | Twice the speed of M11's start on every run path | FUT-054 | Closed by the owner's decision (D-17) | docs/work/v4.4.0/PERFORMANCE_BACKLOG.md (v4.4.0's measurements, the gap per cell, and the options); Benchmark history in this register: hosted runs 50501844139 and 50582395378; the paired A/B and the allocation peaks; D-13: FUT-054 not met; presented for the owner's decision with the structural option and its cost; Closed by the owner's D-17 (2026-12-22): the 2.00 objective permanently retired, not achieved (docs/work/v4.4.0/FUT-054-CLOSURE.md). |
| W13 | Release engineering: release validation that runs, and the preflight reviewed | REL-V43-1 | Hosted CI passed | .github/workflows/release.yml (workflow_call and workflow_dispatch with a tag; the tag read one way; the event's commit held only for a release event); .github/workflows/release-publish.yml (validate: Release Validation called on the published tag, read-only); tests/regression/test_release_gates_are_wired.py::test_publication_calls_release_validation_on_the_tag_it_published; tests/regression/test_release_preflight.py (the commit step run for each event); actionlint 1.7.12 with shellcheck: both workflows clean |
| W14 | Hardening and defect discovery across the engine |  | Hosted CI passed | V44-F09 and ledger PER-011: corrupt persisted payloads, about 30,000 decodes; tests/regression/test_corrupt_payloads_are_refused.py; V44-F10 and ledger NUM-020: a probe of every public numerical function with degenerate series; the run probed with empty, single, duplicate-time, out-of-order and extreme-price datasets (each handled) |
| W15 | Mutation, stress, benchmarks and cross-platform evidence |  | Complete | v4.4's mutation series VF01-VF34 (docs/audit/scripts/mutation_v4_4.py): before the run each mutant was read against the suite's data and its survivors predicted (VF01, VF13, VF16, VF20); each got a test that passes and fails under its mutant. Every mutant compiles and binds no new name (ruff F821-F823).; Focused replays at af234f4, each mutant against the tests written for its rule in a scratch copy of the whole tree: 34 of 34 caught, every first failure a behavioural test of the mutated rule, none an identity pin. VF33's catch then made deterministic by an explicit case (a fill of negative quantity).; The full-suite harness (mutation_v4_4.py --workers 3, the whole suite with -x per mutant): its baseline passed (16,950 passed, 116 clock-reading tests deselected); VF01, VF02, VF03, VF04, VF06 and VF07 were caught under the whole suite before the run was stopped, on battery power, to keep the candidate's gate and push within what the machine had left. The other 28 were caught by their focused tests only.; The retargeted v4.3 mutations (M09, EC07, EC24, EC25, MA59, MA75, MA76, C04): each checked caught by its focused test when retargeted.; docs/audit/scripts/stress_v4_4.py, its four scenarios on battery power (2026-12-20): a ten-year OIS booked at 0.96x the two-year's cost a year, a thirty-year compounded swap within 4.4e-14 of its term read; a captured replay paused 19 times resuming to the uninterrupted record (a pause's cost grows with the checkpoint's state: 0.09 s early, 0.61 s late); 1,000 notes at 0.96x 200's cost a note, each settled once; 30,945 corrupted payloads decoded, none escaping. The earlier programmes' scenarios, run in their releases, were not re-run on battery.; The whole suite catches all 37 of v4.4's mutants (mutation_v4_4.py --workers 3, every test with -x per mutant, the clock-reading tests deselected, an unmutated baseline first): VF01-VF04, VF06 and VF07 at 5bb4dfa (baseline 16,950 passed), VF05 and VF08-VF34 at adcb314 on mains power (16,952), VF35-VF37 at 9c65927 (16,956). Every first failure is a test of the mutated rule but VF11's, which the public API manifest reaches first (the mutant moves a public default). Replayed at 9c65927 against the tests written for each rule, all 37 are caught, VF11 by test_snapshot_defaults_are_v43s.py.; docs/audit/scripts/stress_v4_4.py, every scenario (v4.3's nineteen and v4.4's four) on mains power at 9c65927, PYTHONHASHSEED=0: all 23 pass, each asserting its outcome, and against v4.3.0's release run every scenario is within 4% of its wall time or faster. Run first at adcb314, the replay scenario's restore read twice v4.3.0's, which is how V44-F12 was found; at its fix the restore reads 70, 119 and 123 microseconds a record with every history kept (v4.3.0: 129, 170, 185) and 30, 14 and 12 bounded (46, 20, 15); the restore scenario reads 32.0, 13.0 and 5.7 (44.0, 17.9, 9.1); corrupt_payloads decodes its 30,945 payloads in 23 s, none escaping (60 s before the fix). |
| W16 | Documentation, public API, version 4.4.0 and release readiness |  | Complete |  |
| W17 | D-14 (FUT-054): the structural programme's baseline, profile and cost model | FUT-054 | Complete | On its own branch, work/fut-054-structural, from the candidate's head (76c1392), which it does not modify.; The reference machine side by side with M11's start (CPython 3.12.4, mains power): pipeline 1.756, backtest 1.624, replay 1.614, marks 1.835.; The backtest's record profiled with the collector paused: 1,440 calls (668 Python, 772 builtin); each container and glue operation timed alone, and the identity-bearing bookkeeping (identifiers, events) measured apart from the intermediate states (PERFORMANCE_BACKLOG.md, D-14). |
| W18 | D-14 (FUT-054): the transient step and the structural items -- ADR-0081, its prototype, rejected for adoption | FUT-054; ADR-0081 | Closed by the owner's decision (D-15) | docs/ADR/0081-the-transient-step-and-fut-054s-remaining-gap.md, proposed: the transient step's design, read rule, invariants and proof; the measured cost model; D-14's items projected at 12 to 20% of a backtest's record, the weakest hosted cell to about 1.78 to 1.96 -- short of 2.00. Nothing implemented: the transient step rewrites the step ADR-0030 froze, and D-14 puts the owner's review before it.; The prototype (2026-12-21, at the owner's request, spike/transient-step): increment 1, the pipeline-level working copy (d657925), its eight tests of the owner's requirements pass (each published record-boundary state, the backtest's result_id, a paused replay's checkpoint, restore and resume, the caller's state unchanged, no working copy escaping), but the whole suite does not (17,069 passed, 11 failed): the publication's class assignment raises an object.__setattr__ audit event every record, and eight refusal paths (amendments, a package leg, a financed exercise, a queued amend) roll back to a state the in-place copy had already changed. Measured at nothing (every path within the noise, the untouched digest moving as much); reverted, rejected on both counts. The OMS's bookkeeping for an order opened and closed in one step, bounded by an experiment that leaves these workloads' states and identities unchanged: pipeline 2.1%, backtest 2.8%, replay 2.9%, marks 1.4%, digest 0.1%. The transient step in full at most about 7 to 8%, D-14's items together about 10 to 11%: the weakest hosted cell to about 1.75 -- FUT-054 out of the authorized programme's reach.; Closed by the owner's D-15 (2026-12-21): the transient step rejected for adoption, its commit (d657925) and revert (6dd1550) kept as evidence; the revert passed the whole gate (17,072 tests); the OMS fusion not authorized; D-14's other local optimizations not implemented; identifier and event bookkeeping research only, for a future major version. Nothing from D-14 is adopted. FUT-054 not met, open. |
| W19 | D-16 (FUT-054): bounded local performance work to at least 1.70 times M11's start, and FUT-054's closure | FUT-054 | Complete | On its own branch, work/fut-054-bounded, from D-14's record (bd50baa): the v4.4.0 candidate (76c1392) and the existing pull requests are untouched.; Eleven changes, 641ff2d to 1238db0, each its own commit, measured alone on every path under CPython 3.12, 3.13 and 3.14 and compared with bd50baa's results, states and identities: identical (FUT-054-CLOSURE.md).; Hosted Linux side by side with M11's start (benchmarks runs 51075512082, 51075535671, 51086587884 and 51086617254, at 0f60186 and 98a962f, one library byte for byte): 1.783 to 2.334 over 48 readings. The minimum of 1.70 is met by every one; the stretch of 1.75 by 48 of 48. 2.00 is not achieved: 28 of the 48 readings reach 2.00, not every path in every cell as it required. The corrected library's own two runs (51120534480 and 51120556645, at 768bc65) read 1.855 to 2.260 over 24 readings, every one above 1.75.; The faster step pushed a capture's share of the run over PC-07's 15 percent in one hosted cell of the checkpoint edfdc0e (15.59, CPython 3.14, run 51061017774): a failed gate. dbb8459 makes the capture cheaper, every trace and series the same; hosted Linux then reads 6.82 to 11.90 percent, and 6.82 to 12.82 over every run since. The limit and what a trace covers are unchanged.; tests/regression/test_capture_text_fut054.py; tests/regression/test_spine_positional_values.py; tests/regression/test_spine_containers_fut054.py; tests/regression/test_spine_states_constructed_fut054.py; tests/regression/test_spine_batch_and_fill_fut054.py; tests/regression/test_spine_questions_fut054.py; tests/regression/test_a_callers_own_identifier_source.py. tests/regression/test_capture_costs_td143.py names the capture's new writer where it named the helper it replaced, its cases kept.; All 198 mutations of the files this work changed are caught at `768bc65`: its own 43 (VF38 to VF80) and 155 earlier ones, the patterns it moved re-targeted. Those a pinned digest caught first were replayed without the pins, and a test of behaviour catches each.; V44-F13, found in the owner's final verification: new_id had been made to convert the answer of a caller's own identifier source. Since 489eced it returns the object itself again, as every release did; the engines' recorded text and every measured gain are kept (tests/regression/test_a_callers_own_identifier_source.py).; FUT-054 closed by the owner's D-17, not achieved: docs/work/v4.4.0/FUT-054-CLOSURE.md. |
| W20 | D-18: the 162-item package's record corrections, the v3.11.0 comparison and the release-validation check | PRF-012; LIM-002 | Hosted CI passed | The package's corrections made where they belong: nine records of delivered or finished work closed on the evidence they cite (BDY-003, BDY-014, BDY-015, BDY-018, BDY-027, HIS-022.149, HIS-037.244, ADR-0071 L2, and PRF-012 with HIS-037.245 on the reading below), three citations or reasons corrected, 21 boundaries given their own reasons in the ledger, fourteen notes clarified without moving a boundary, and five outdated passages in ROADMAP, docs/VOLATILITY.md and nowandfuture.md.; A position's multiplier, said as it has been since v3.11 (ACC-005), in the six library docstrings that denied it, example 40, invariant 30 and a test's docstring.; docs/audit/scripts/one_asset_against_v3_11.py: v4.4.0 at 5430b19 runs the one-asset paths in 0.52 to 0.61 of v3.11.0's time under CPython 3.12, 3.13 and 3.14.; Release Validation rehearsed without publishing (run 51172885128, 2026-12-22, on a temporary branch at b7a3dc4, since deleted): a stand-in job, then the call release-publish.yml's validate job makes, to the same workflow with the same permissions, on the published v4.3.0. All five jobs passed: the tag, its commit and its approval; the release as exactly its four verified assets; the release installed and checked under CPython 3.12, 3.13 and 3.14.; What that cannot show: release-publish.yml's own publish job, which creates and publishes the release and so cannot run without publishing one. The safe alternative is the runbook's: if the call fails after a publication, the release stands and Release Validation is dispatched by hand for the tag, which reads and changes nothing. |
| W21 | A run's series captured in a currency the caller asks for, at rates the caller supplies | LIM-012 | Implemented locally | docs/ADR/0082-a-captured-series-in-another-currency.md; alphalab/backtesting/capture.py (SeriesConversion, ReturnExtractor.conversion, CaptureRecord.conversion); tests/integration/test_a_series_in_another_currency.py: 51 tests, every return held to exact rational arithmetic, every replay boundary; tests/regression/test_capture_identities_are_pinned.py: the converted identities, equal under CPython 3.12, 3.13 and 3.14 |
| W22 | Contracts: a credit index, a loan re-valued daily, a resetting total return swap, a note on several underlyings, a barrier watched continuously | LIM-014 | Implemented locally | docs/ADR/0083-an-index-a-reset-a-daily-mark-a-basket-and-a-watched-barrier.md; alphalab/rates/terms.py, contracts.py and notes.py; alphalab/backtesting/contract_payments.py; tests/integration/test_index_reset_and_barrier_booking.py, test_contracts_booking.py and test_index_and_barrier_note_end_to_end.py; tests/unit/rates/test_index_swaps_resets_and_marked_loans.py and test_note_baskets_and_barriers.py: booked against independent counts, valued against the reflection principle, Margrabe, Broadie-Glasserman-Kou and arbitrage; docs/audit/scripts/stress_v4_4.py's watched_book: a note, a loan and an index read from a figure for every business day, a year's cost flat from two years to ten; Mutations VF14-VF19 and VF86-VF109, each caught; examples/95_hold_an_index_through_a_default_and_a_note_through_its_barrier.py |
| W23 | Margin on an FX forward before it settles | ADR-0067 L1; LIM-017 | Not started |  |
| W24 | A non-deliverable forward valued before its fixing | ADR-0067 L2; LIM-017 | Implemented locally | docs/ADR/0084-a-forward-valued-before-it-settles.md; alphalab/portfolio/forwards.py (ForwardValuationPolicy, FxForwardCurve, SettlementDiscounts), fx.py, valuation.py, nav.py, multi_strategy.py and fx_feed.py; alphalab/backtesting/schedule.py; alphalab/runtime/_pipeline/settlement.py (_forward_refusal); tests/integration/test_forward_valuation_in_a_run.py: a month's NDF against hand-worked marks, and what the report, risk's drawdown limit, margin, a captured series, a paused run and a rate shock read of them; tests/unit/portfolio/test_forward_valuation.py; tests/regression/test_a_state_is_valued_whole.py: nothing in alphalab values a state's cash and positions alone; Mutations VF110-VF159, each caught |
| W25 | A fill model that takes several price levels | ADR-0070 L1; LIM-018 | Not started |  |
| W26 | An order's exact queue position, from order-by-order data | ADR-0070 L2; LIM-018 | Not started |  |
| W27 | Portfolio construction: limits maximum diversification and risk parity refused | LIM-002 | Not started |  |
| W28 | Scale, event rates, per-order memory and the captured trace, measured and improved within D-16's bounds | LIM-006; LIM-013; PRF-011 | Not started |  |
| W29 | Rates: overnight conventions, a quote's reset dates and a linker's deflation floor | LIM-015; LIM-016; ADR-0065 L2; ADR-0065 L3 | Not started |  |
| W30 | A live session's settlement currency checked before the venue is reached |  | Not started |  |
| W31 | Whole-nanosecond timestamps, beside decimal seconds and never in place of them | DAT-008; ADR-0070 L3 | Not started |  |
| W32 | A typed round trip for a strategy's undeclared settings | LIM-004 | Not started |  |
| W33 | Identifiers and events: the five research records evaluated together, and what is safe built |  | Not started |  |
| W34 | The universal-engine review, over the repository's 52 strategy families |  | Not started |  |
| W35 | The compatibility review: interfaces, identities, saved state, precision, replay and ordering | FUT-042 | Not started |  |
| W36 | The extended candidate: mutation, stress, benchmarks, documents, every local and hosted gate, and the report |  | Not started |  |

## Technical decisions

### D-01: How v4.4 brings forward work that would move an identity: opt-in by a keyword-only choice, the default unchanged until 5.0

*2026-12-20, W01.*

**Problem.** FUT-042, FUT-047, FUT-048 and FUT-051 each change what an existing call computes -- a manifest_id, a result_id, a TWAP's allocation, an evidence_id -- and docs/api/PUBLIC_API.md lets a 4.x release add a keyword-only parameter with no effect unless given, but never change what a valid input computes.

**Alternatives.** (a) Change the defaults in 4.4: every stored manifest, result and evidence id made by 4.3 would stop reproducing -- a silent identity break the charter forbids. (b) Defer all four to 5.0 again: the brief asks for them wherever they can be safely delivered. (c) Deliver each capability whole behind an explicit keyword-only choice or a stated version, the 4.3 identity reproduced byte for byte without it, and record the default flip as 5.0's with its migration.

**Decision.** (c). Each capability is complete and tested when chosen; the default flip is a 5.0 migration row. Where a persisted format must carry something new, the payload is written at the lowest schema that can represent it, so a 4.3 payload and a 4.4 payload without the new content are byte-identical, and every older schema still reads. Amended then corrected on 2026-12-20 (W05): an always-written schema step was tried and refused by the frozen v4.2.1 and v4.3.0 fixtures, which hold every payload to reading and writing back byte for byte; the rule stands as first written -- a payload is written at the lowest version that represents it, as the pipeline snapshot writes version 8 or 9.

**Rationale.** The stability policy, and the frozen v4.3 fixtures, hold every 4.3 identity; the capability is what a researcher needs, and choosing it is one argument.

**Compatibility.** No identity, schema or default moves for a caller who does not choose the new behaviour; a caller who does gets a new identity, stated in the CHANGELOG.

**Record.** This register; each item's ADR amendment and CHANGELOG entry.

### D-02: FUT-051: the normal distribution correctly rounded in decimal, chosen by a numerical_class keyword, recorded in evidence only when class 2

*2026-12-20, W02.*

**Problem.** A promotion policy cannot threshold the deflated Sharpe ratio: it runs through the host's erfc and NormalDist (class 3), and an evidence identity covers its metrics. Measured on the reference experiment, the host's DSR (0.006503924922499502) is not the correctly rounded one (...498).

**Alternatives.** (a) A high-order rational approximation in binary64 (Cody, AS241): deterministic only if every operation is, and never correctly rounded, so two implementations could disagree; its error analysis would be the pin. (b) Fixed-point integer arithmetic: exact but a second arithmetic to maintain. (c) decimal, which is the same software on every host, with correct rounding proved per value by Ziv's interval check. For the API: (i) make the correctly rounded form the default, moving every v4.3 DSR in its last bits and every EXPERIMENT evidence's identity; (ii) a keyword-only numerical_class, default HOST_LIBM.

**Decision.** (c) and (ii). Φ by A&S 26.2.11's positive series below 4 and Laplace's continued fraction for Mills' ratio above, the quantile by Newton on the same function, all in decimal at 40 digits doubling to 640, rounded once. EXPERIMENT evidence records experiment.deflated_sharpe exactly when the assessment's deflation is CORRECTLY_ROUNDED, so the metric's presence states its class.

**Rationale.** Correct rounding is the only definition two implementations agree on by construction; decimal's exp and arithmetic are specified to the digit. A tenth of a millisecond a call is immaterial beside an assessment. Keeping the default preserves every v4.3 evidence identity (D-01).

**Compatibility.** Additive: three functions, one constant, a keyword-only parameter on four functions, a trailing defaulted field on SharpeInference. Nothing moves unless CORRECTLY_ROUNDED is chosen; the assessment_id is the same either way (it covers no deflation).

**Record.** Ledger FUT-051 (implemented); ADR-0073's known limitation settled; CHANGELOG [4.4.0].

### D-03: FUT-053: Reinsel and Ahn's degrees-of-freedom correction, stated by the researcher, the tables kept asymptotic

*2026-12-20, W03.*

**Problem.** Johansen's critical values are MacKinnon, Haug and Michelis's asymptotic ones, and the tests over-reject a true null in small samples: measured at T = 100 under each case's null, the 5 percent trace test rejected up to 6.7 percent with two series, 7.9 with three and 10.0 with four.

**Alternatives.** (a) MacKinnon, Haug and Michelis's finite-sample response surfaces: their program and quantile tables refuse automated readers, so they cannot be held to their source here. (b) Johansen's (2002) Bartlett correction: a long expression in the VECM's parameters, itself estimated, with its own failure modes. (c) Simulated critical values at the sample's T: a Monte Carlo the researcher would have to seed and size, slow at twelve series. (d) Reinsel and Ahn's (T - p k) / T scaling of the statistic, published and recommended for exactly this by Cheung and Lai (1993).

**Decision.** (d), offered as SmallSampleCorrection.REINSEL_AHN on a keyword-only correction argument; the uncorrected statistics recorded beside the corrected ones; the estimate's settings name the correction only when stated.

**Rationale.** It meets FUT-053's criterion -- each case within three standard deviations of 5 percent at T = 100 -- for two to four series and up to three lags, is class 2 (computed as -(T - p k) sum ln(1 - lambda) in Decimal), and is a stated choice, never a silent adjustment (AC-12).

**Compatibility.** Additive: a keyword-only argument, a new enum, trailing defaulted fields on JohansenRank and JohansenTest. An uncorrected test's statistics, settings and estimate_id are unchanged.

**Record.** Ledger FUT-053 (implemented); ADR-0074's known limitation settled; CHANGELOG [4.4.0].

### D-04: FUT-052: the multivariate HMM as a new function sharing the univariate recursions, its standard errors in Cholesky coordinates

*2026-12-20, W04.*

**Problem.** Statistical regime models switched a single series; a regime read jointly from several series had no model.

**Alternatives.** (a) Generalise fit_gaussian_hmm to accept several series: its parameter names, labelling and estimate shape are pinned, so it would need a second signature anyway. (b) A new function beside it, reusing the forward-backward recursions and the curvature standard errors. For the standard errors: covariance entries directly (a step can leave the positive definite cone and the likelihood undefined), or the Cholesky factor with a log-diagonal, where every point is a valid covariance.

**Decision.** (b), with standard errors in the Cholesky coordinates mapped back by the delta method; the recursions are refactored into one shared function without changing the univariate model's arithmetic; the first instant's posterior is renormalised so the initial distribution sums to one.

**Rationale.** The univariate model's results and identities are untouched; the multivariate model's refusals mirror ADR-0075 section 3; the coordinates keep central differences inside the model.

**Compatibility.** Additive: one function and one method-scheme constant. The univariate model's values are unchanged (its pinned values pass).

**Record.** Ledger FUT-052 (implemented); ADR-0075's known limitation settled; docs/ECONOMETRICS.md; CHANGELOG [4.4.0].

### D-05: FUT-049: the replay loop observed as the backtest's is, and the capture's state carried in the replay checkpoint as opaque, immutable primitives

*2026-12-20, W05.*

**Problem.** A capture drove a run end to end; a replay that paused had no capture record, because the capture's running series and trace lived only in the observer.

**Alternatives.** (a) A second capture implementation for the replay: two copies of the series and trace arithmetic. (b) Re-run the replay from the start at resume to rebuild the capture: defeats pausing. (c) Observe the replay's loop with the same observer, and persist the observer's state at a pause. For the format: (i) typed dataclasses decoded by replay_snapshot -- the replay layer would have to import the capture's types, a cycle; (ii) the capture's own primitives under its own scheme, which the checkpoint nests and only the capture reads.

**Decision.** (c) with (ii). The replay loop gains the observer hooks the backtest loop has; the observer settles every pending read and chain link at a pause; PausedReplay.capture holds the state frozen (read-only mappings, tuples); the checkpoint stores it as JSON primitives under schema 4, written only for a captured replay (an uncaptured one stays schema 3, byte for byte); ReplayBacktest.resume refuses a captured pause.

**Rationale.** One loop and one observer, so a captured replay takes exactly the steps an uncaptured one does and a resumed capture continues exactly where it stopped; the capture owns its format and validation; the checkpoint stays ignorant of it.

**Compatibility.** Additive: three names and a constant in alphalab.backtesting.capture; trailing defaulted fields on PausedReplay and ReplaySnapshot. REPLAY_SNAPSHOT_SCHEMA is 4, written only for a captured replay; an uncaptured replay's checkpoint is v4.3's byte for byte, and every older payload reads as uncaptured. Uncaptured replays, their results and identities are unchanged.

**Record.** Ledger FUT-049 (implemented); ADR-0055 settled; docs/STATE_MODEL.md; CHANGELOG [4.4.0].

### D-06: FUT-050: a delisting's stated cash-out, booked as the engine's cash merger from the run's registry; a stated zero extinguishes

*2026-12-20, W06.*

**Problem.** A delisting ended membership but left the position at its last mark until the caller scheduled a settlement.

**Alternatives.** (a) A helper the caller merges into the schedule: a forgotten step silently carries the position on. (b) A field on HoldingExchange for a zero-value exchange: it would add a key to every exchange's serialized form and move every schedule digest a run's provenance binds. (c) ContractSettlement at the value: refused for equities by design (it is a contract's final settlement). (d) The registry's delistings merged by the drivers into the cursor's schedule as exchanges -- the cash merger for a value, a private extinguished holding for zero -- never into the schedule the caller gave.

**Decision.** (d). MembershipChange states cash_per_unit and cash_currency (only for DELISTING); RunSchedule.with_delistings is public for hand-written loops; the backtest and replay apply it; a paused replay keeps its given schedule and the resume re-derives the settlements from the registry.

**Rationale.** The settlement follows from data the run already holds and its provenance already names, so it is reproducible and never forgotten; the exchange machinery already handles shorts, strategy shares, working orders and basis; no existing serialized form moves.

**Compatibility.** Additive: trailing defaulted fields on MembershipChange (written only when stated), one method on RunSchedule. A registry stating no settlement runs, digests and snapshots as in v4.3.

**Record.** Ledger FUT-050 (implemented); ADR-0059 settled; CHANGELOG [4.4.0].

### D-07: FUT-048: exact apportionment as an Apportionment field on TWAP and VWAP, rendered into identities only when chosen

*2026-12-20, W07.*

**Problem.** A schedule's shares are computed to 34 digits, so equal shares can differ in their last digit and the remainder's unit follows a rounding artefact (3, 4, 3 for ten over three).

**Alternatives.** (a) Change _apportion to exact: moves what every existing run allocates and its result_id. (b) A module-level switch: global state, invisible in identities. (c) A field on the algorithm configuration, default ROUNDED, rendered into configuration_id and the algorithm book only when EXACT.

**Decision.** (c), with exact shares computed in Fraction from the exact clock; a curved urgency's transcendental trajectory is computed to 34 digits and its increments apportioned exactly.

**Rationale.** The choice is part of how a parent is worked, so it belongs in the configuration and its identity; the default keeps every pin.

**Compatibility.** Additive: a new enum, trailing defaulted fields; ROUNDED configurations render, persist and identify as before.

**Record.** Ledger FUT-048 (implemented); CHANGELOG [4.4.0].

### D-08: FUT-047: option B of ADR-0053 as a RunConfig choice, the binding on RunState and run snapshot version 6 written only for it

*2026-12-20, W08.*

**Problem.** A run was held to its schedule only by what travelled beside its record (provenance, a chain's envelope, a paused replay's payload); a continuation or manifest made without them was not refused for another schedule.

**Alternatives.** (a) Option B for every run: every scheduled run's result_id moves, which 4.x may not do. (b) A driver flag on BacktestEngine.run: ADR-0053 refused new driver flags beside its overloads. (c) The binding on RunConfig: a config field the driver would fill, and the binding is an input's identity like source_id, which lives on RunState. (d) A RunConfig choice, ScheduleRecording, with the binding on RunState beside source_id, recorded in run snapshot version 6 only for a recording run.

**Decision.** (d); ADR-0053 section 10. The guards that pin RunState's fields (ADR-0030's budget) name the new field and its reason.

**Rationale.** The binding is what the run was given, as the dataset's id is; a record that names it holds every continuation without a second channel. Writing version 6 only when present keeps every existing payload, fixture and identity.

**Compatibility.** Additive: an enum, trailing defaulted fields on RunConfig and RunState, a classmethod on ScheduleCursor; RUN_SNAPSHOT_SCHEMA is 6, written only for a recording run; run_provenance refuses a schedule a recording run's record refutes. v4.3 cannot read a version-6 run payload.

**Record.** Ledger FUT-047 (implemented); ADR-0053 section 10; CHANGELOG [4.4.0].

### D-09: FUT-042: deliver the migration, keep the default flip for 5.0

*2026-12-20, W09.*

**Problem.** FUT-042's remaining criterion is that the default manifest records the registry. Every registry-holding run's default manifest would get a new manifest_id, so every store keyed by one would stop finding it.

**Alternatives.** (a) Flip the default in 4.4: changes what an existing call returns (PUBLIC_API.md forbids it in 4.x). (b) Report the registry's absence as a gap by default: certifications that passed would fail, the same break. (c) Leave it all to 5.0: the store migration would then have to be written under the break. (d) Ship the migration now -- a function that derives the version-2 manifest of the run a version-1 manifest names, and the old and new ids -- and the procedure, so 5.0's flip is a one-line default change with its migration already proven.

**Decision.** (d). migrate_manifest and ManifestMigration in alphalab.lifecycle; ADR-0052's migration section; FUT-042 stays accepted future work with horizon 5.0, its v440_outcome naming the obstacle.

**Rationale.** It meets every part of FUT-042 the compatibility boundary allows, and makes the part it forbids safe to do.

**Compatibility.** Additive: one function and one value type; no default moves.

**Record.** Ledger FUT-042 (accepted future work, v5.0, updated); ADR-0052; CHANGELOG [4.4.0].

### D-10: FUT-055: four classes on ADR-0065's declared-terms booking

*2026-12-20, W10.*

**Problem.** A CDS, a TRS, a securities loan and a structured product could not be booked: research on protection, synthetic exposure, a lending book or a note had to go through a bond, a curve or financing, or outside AlphaLab. FUT-055's criterion asks each to book by declared terms with an AssetType by ADR, its cash and valuation tested, every identity unchanged.

**Alternatives.** (a) A new booking path per class: a second way for cash to enter a run, with its own checkpoints and identity. (b) Simulate defaults and note observations in the run: a backtest replays history, and these are history. (c) One payoff language for every structured product: a programme of its own. (d) Each class as terms booked by schedule entries a run already applies -- distributions and a settlement -- every input read as published, values in a separate module from stated inputs.

**Decision.** (d), recorded as ADR-0079: AssetType gains four members, appended; the terms persist by kind beside v4.3's five; contract_payments books them, contracts values them; what they do not express is LIM-014.

**Rationale.** A run, its checkpoints, its capture and its identity need nothing new, and the booked cash is exact while every valuation stays an estimate beside an identity, as ADR-0058 requires.

**Compatibility.** Additive: enum members appended, RatesTerms widened (CouponTerms names the five it held); no schema version, identity or digest moves.

**Record.** ADR-0079; ledger FUT-055 (implemented) and LIM-014; CHANGELOG [4.4.0]; docs/RATES.md.

### D-11: Overnight compounding and payment dates on ADR-0065's legs

*2026-12-20, W11.*

**Problem.** A floating leg read one fixing a period, so every post-transition swap and note on SOFR, ESTR, SONIA or TONA was read as a term rate; every coupon paid on its period's end (ADR-0065 limitation 4); a bond quote discounted at unadjusted dates (limitation 1).

**Alternatives.** (a) A separate overnight leg class: every instrument taking a floating leg would need a second path. (b) Book a projected compounded rate: booked cash must read published rates. (c) Trailing fields with defaults on FloatingLeg, LegSchedule, CouponPeriod and BondQuote, written only when stated; a compounded leg written so that v4.3 refuses it; the instrument registry at version 5 only when a record needs it (D-01).

**Decision.** (c), recorded as ADR-0080; ledger FEA-010 (implemented), ACC-019 (the swap's final payment, fixed), LIM-015 (kept).

**Rationale.** It expresses the market's conventions exactly while every v4.3 payload, key and identity stays as it was, and a release that cannot represent a convention refuses it rather than misreading it.

**Compatibility.** Additive, plus one fix: a swap whose legs end on different days closes after both legs' last payments. INSTRUMENT_SNAPSHOT_SCHEMA is 5, version 4 still written for every registry without the new conventions.

**Record.** ADR-0080; ledger FEA-010, ACC-019, LIM-015; CHANGELOG [4.4.0]; docs/RATES.md; docs/STATE_MODEL.md.

### D-12: REL-V43-1: publication calls Release Validation

*2026-12-20, W13.*

**Problem.** Release Publish publishes with GITHUB_TOKEN, and an event a workflow's token causes starts no workflow, so Release Validation's release trigger never fired for v4.3.0.

**Alternatives.** (a) Publish with a personal access token: a long-lived write credential in the repository, which ADR-0071 avoids. (b) A workflow_run trigger on Release Publish: it runs on the default branch's workflow and cannot be bound to the tag that run published. (c) workflow_call from Release Publish after its publish job, with workflow_dispatch for a tag published before.

**Decision.** (c): release.yml takes a tag by call or dispatch and keeps its release trigger; Release Publish's validate job calls it read-only.

**Rationale.** The validation runs every time the documented path publishes, bound to the tag it published, with no new credential and nothing able to write.

**Compatibility.** Workflow configuration only; no package content moves.

**Record.** REL-V43-1 (Fixed); the workflows' comments; tests/regression/test_release_gates_are_wired.py.

### D-13: FUT-054: not met within the constraints; presented for the owner's decision

*2026-12-20, W12.*

**Problem.** FUT-054 asks each run path at twice M11's start in every authoritative hosted Linux cell. The paths read 1.55 to 1.80 (benchmarks run 50582395378); the weakest cell, 3.14's replay at 1.553, needs about 22% of a record removed, more with the margin runner variance (up to 8% between runs) demands. v4.4's own changes cost nothing measurable (paired A/B within 0.3%).

**Alternatives.** (a) Local, identity-preserving rewrites -- the risk resync's second pass, allocation's batch machinery for one intent, price_refusal's second call, the containers' membership checks: located by M11 and priced here at about 5 to 10% together, since the profile with the collector paused is flat (no module above 4.2% but the persistent map and builtins). Not enough alone. (b) The transient step of M11's backlog: each engine's state accumulated in a working copy private to the step and published once, with one pass over a record's reports and incremental risk -- the orchestration share (about 38% of a record) is what it targets. It rewrites the step every path runs through and the engines' transition contracts, reopens ADR-0030's frozen step and AC-07's state budget, and needs every identity proven unchanged across the suite, the frozen fixtures and the certificate: a programme of its own. (c) Compiled extensions: evaluated at M11 (mypyc 2 to 9% under 3.12, nothing under 3.13) and excluded by PC-09 and by this programme's constraints. (d) Changing the workloads, limits or measurement: forbidden.

**Decision.** Report FUT-054 as not met, with the evidence, and present (a) and (b) for the owner's decision; spend this programme's effort on the obligations it can complete. FUT-054 stays open in the ledger, its outcome stating the measurements and the options.

**Rationale.** The instruction forbids manufacturing the improvement or averaging away a failing cell, and asks for evidence and options where the objective cannot be met within correctness and the architecture's constraints. A partial rewrite of the step to gain 5 to 10% would leave the objective unmet while putting every identity at risk in the release's last stage.

**Compatibility.** None: nothing was changed.

**Record.** PERFORMANCE_BACKLOG.md (v4.4.0's section); ledger FUT-054 (v440_outcome); this register's benchmark history.

### D-14: FUT-054: the owner keeps it open and authorizes a structural pure-Python programme outside this candidate

*2026-12-20, W12.*

**Problem.** D-13 presented FUT-054 as not met -- 1.565 to 1.782 of M11's start at af234f4 (benchmarks run 50641869873), whose run paths are the candidate's -- with the options within the constraints: local rewrites priced at 5 to 10%, and the transient step, which reopens ADR-0030's frozen step and AC-07's state budget.

**Alternatives.** Those D-13 set out: (a) local rewrites alone, not enough; (b) the transient step with single-pass reports and incremental risk; (c) compiled extensions, excluded by PC-09; (d) waiving, reducing or redefining the requirement, which the owner declined.

**Decision.** The owner's, 2026-12-20: FUT-054's requirement stands unchanged -- each of the pipeline, backtest, replay and marks paths at least 2.00 times M11's start in every authoritative hosted Linux cell under CPython 3.12, 3.13 and 3.14 -- and FUT-054 stays open until it is met. A focused, evidence-driven pure-Python structural programme pursues it, prioritizing transient per-record working state with immutable publication at the record boundary; single-pass report processing across OMS, portfolio, allocation and risk; incremental risk exposure and margin, reconciled against full recomputation; cheaper derived valuation and snapshots with identical observable semantics; per-run precomputed dispatch plans; and allocation, OMS and persistent-container optimizations that measurements support. Columnar books, batched events and wider engine boundaries need their own ADRs and evidence before adoption. Each structural change: its unchanged baseline and predecessor benchmark; an ADR before a frozen architectural boundary changes; its invariants and observable behaviour; a prototype in an isolated workstream; proof of identity, deterministic output and accounting equivalence; focused and full regression, mutation, stress and recovery tests; the reference machine and the authoritative hosted cells; per-path, per-interpreter results with memory; and rejection when it shows no meaningful, repeatable improvement. A separate owner-review point precedes any change that affects a frozen architecture or a persistence contract. No release, tag change, history rewrite or change to iluvtrade/RedDesk under it.

**Rationale.** The owner's: the requirement is pursued, not waived, by structural pure-Python work that keeps every identity, deterministic replay, exact accounting and the public API, with the governance a frozen boundary needs; the v4.4.0 candidate is not modified or destabilized to pursue it.

**Compatibility.** None for this candidate, which the programme does not modify. The programme itself preserves every result_id, configuration_id, manifest_id and digest, deterministic replay, exact accounting and the public API.

**Record.** PERFORMANCE_BACKLOG.md (the owner's decision); ledger FUT-054 (v440_outcome); the programme's own branch and its records.

### D-15: D-14 closed: the transient step rejected for adoption, the OMS fusion not authorized, identifier and event bookkeeping research only

*2026-12-21, W18.*

**Problem.** The transient-step prototype (d657925) passed its eight tests of the owner's requirements and the equivalence harness but failed eleven tests of the whole suite -- an object.__setattr__ audit event every record, and eight refusal paths rolling back to a state the in-place copy had already changed -- and measured no gain; it was reverted (6dd1550), whose gate passed. The OMS fusion's measured ceiling is about 3.5 to 4.5%. D-14's opportunities together are estimated at about 10 to 11% of a record, against about 22 to 25% needed for 2.00 with margin.

**Alternatives.** (a) Make the transient step pass: copy-on-publish and a copy for every speculative path, the clones it exists to avoid. (b) Build the OMS fusion. (c) Accumulate D-14's other local optimizations. (d) Redesign the identity-bearing identifiers and events. (e) Weaken FUT-054, redefine its workloads or average away its cells: forbidden.

**Decision.** The owner's, 2026-12-21. The transient step is rejected for adoption; its prototype commit and revert stay in the history as evidence; the in-place working-copy design is not to be reimplemented, frozen-state protections not bypassed, rollback semantics not weakened, and no test weakened to make it pass; the immutable-state and rollback guarantees remain mandatory. The OMS fusion is not authorized under D-14, v4.4 or v4.5; its measured potential and rationale stay in the performance backlog as a rejected option. D-14's other local optimizations are not implemented merely to accumulate marginal gains. Identifier and event bookkeeping: research and architecture proposals only -- no redesign, no change to identity semantics, persisted formats or public contracts under v4.4 or v4.5; any implementation needs a separate major-version proposal and the owner's explicit approval. D-14's implementation workstream is closed. FUT-054 is not met and remains open; the 10 to 11% is an estimate, not a benchmark result. No release, tag, publication or merge under this decision; the v4.4.0 candidate (PR #23) is untouched by D-14.

**Rationale.** The owner's: the experiment answered the architectural question it was built for; the measured ceilings do not justify the execution path's complexity and risk; correctness, deterministic identities, immutable state and compatibility come first, and the 2.00 target is not to be chased through unsafe changes.

**Compatibility.** None: nothing is adopted. The D-14 branch's code, tests and certificate are the v4.4.0 candidate's, byte for byte.

**Record.** ADR-0081 (rejected for adoption); PERFORMANCE_BACKLOG.md (D-14, the owner's decision closing it); ledger FUT-054 (v440_outcome); W18 (closed by D-15).

### D-16: FUT-054's 2.00 withdrawn by the owner; a bounded target in its place: 1.70 times M11's start, 1.75 as the stretch

*2026-12-22, W19.*

**Problem.** FUT-054 asked for each run path at 2.00 times M11's start in every authoritative hosted Linux cell. The candidate's run paths read 1.565 to 1.782 (benchmarks run 50641869873), D-14's structural programme closed with nothing adopted (D-15), and its opportunities together were estimated at about 10 to 11% of a record against about 22 to 25% needed.

**Alternatives.** The options that stood: (a) keep 2.00 open and pursue it by restructuring the frozen step or redesigning identity-bearing identifiers and events; (b) retire it with no further work; (c) a bounded target within reach of small local changes, then retire 2.00.

**Decision.** The owner's, 2026-12-22: the 2.00 requirement is withdrawn. In its place a minimum of 1.70 times and a stretch of 1.75, applied to the pipeline, a backtest, its replay and marks independently, in every authoritative hosted Linux cell under CPython 3.12, 3.13 and 3.14, with the workloads, the baseline (892470b), the side-by-side method and the measurement rules unchanged. Only small, necessary, low-risk pure-Python improvements, supported by profiling and repeatable measurement, each measured alone and kept only for a measurable, repeatable benefit without regression, on a separate branch, the v4.4.0 candidate and the existing pull requests untouched. Every identity, digest, exact accounting, immutable state, rollback and persisted format preserved; no runtime dependency. Prohibited: the rejected transient step, the OMS fusion, any identifier or event redesign under v4.x, major restructuring, breaking a public API or a persisted format, and weakening a test, the mutation coverage, a stress check or a benchmark's criteria. The work is bounded: where more would need restructuring, an identity change or an unacceptable risk, it stops. No release, publication or merge under it.

**Rationale.** The owner's: a practical level of performance by sensible improvements that keep the engine's integrity, not an open-ended pursuit of a target only disproportionate architectural change could reach.

**Compatibility.** None. Every identity, event, digest and persisted byte is what it was. So is what alphalab.common.ids.new_id returns for a caller's own identifier source, since V44-F13's correction.

**Record.** PERFORMANCE_BACKLOG.md (D-16); FUT-054-CLOSURE.md; W19; CHANGELOG [4.4.0]; for the capture, ADR-0055 (PC-07) and ledger LIM-013.

### D-17: FUT-054 closed: twice M11's start permanently retired, not achieved

*2026-12-22, W19.*

**Problem.** D-16 asks that the original objective be retired permanently once the bounded work is done, on the record and not left open. The work is done: every run path reads 1.783 to 2.334 times M11's start on hosted Linux (benchmarks runs 51075512082, 51075535671, 51086587884 and 51086617254). 2.00 is not achieved: 28 of the 48 readings reach 2.00, not every path in every cell as it required. From 1.783, the lowest reading of all six runs of these run paths, 2.00 would take another 11% of a record, and more for a margin: one cell's readings have differed by up to 14%.

**Alternatives.** (a) Leave FUT-054 open against 2.00: an obligation nobody intends to meet, standing indefinitely, which the owner rules out. (b) Restate it at 1.70 and call it completed: that would record 2.00 as achieved, which it was not. (c) Close it by decision, its requirement and its result both on the record.

**Decision.** The owner's, given 2026-12-22 with D-16 and recorded here when the bounded work was done. The original 2.00 objective is permanently retired. FUT-054 is closed by the owner's decision, not achieved: it is not completed work and no record may count it so, and it is not open work and no record may plan it. The revised target it was measured against at the end, and the result, are stated in its closure record. Any future performance initiative needs a new, separately justified proposal approved by the owner, under an identifier of its own; FUT-054 is not revived by one.

**Rationale.** The owner's: past a dozen small costs, what remains is not local. The step's intermediate states go only by restructuring the step ADR-0030 froze, whose prototype broke rollback and audit semantics and gained nothing (ADR-0081, D-15); the identifiers and events every run records are what its identities are, and change only at a major version. That is architectural change out of proportion to this objective, and an obligation nobody intends to meet must not stand open.

**Compatibility.** None: a record of a decision. It adds a status to the ledger and a disposition to the historical reconciliation -- closed by the owner's decision, not achieved -- each held by guards, so that what was retired is never read as delivered. No other item's classification changes but GAP-14's, whose remainder FUT-054 was and which follows it.

**Record.** docs/work/v4.4.0/FUT-054-CLOSURE.md; ledger FUT-054 and LIM-006; HISTORICAL_RECONCILIATION.md (disposition 7); PERFORMANCE_BACKLOG.md; ROADMAP.md (Known limitations); W12 and W19.

### D-18: The owner's mandate: what the decision package placed in v4.5, v5.0, later or research is v4.4.0's

*2026-12-23, W20.*

**Problem.** The 162 records AlphaLab deliberately excludes were audited, and a decision package of 2026-12-23 sorted them: 109 permanent boundaries, 15 responsibilities outside the library, 9 records overtaken by delivered work, and 29 records of work, which it had proposed for v4.5, v5.0, a later release or research only.

**Alternatives.** (a) Release the candidate as it stood at 76c1392 and plan the rest by version, as the package proposed. (b) Take up only the items a listed strategy needs, once a list exists. (c) Build all of it in v4.4.0.

**Decision.** The owner's, given 2026-12-23: (c). All 29 records of work, the review of the engine against its own strategy families and the compatibility review belong in v4.4.0; no v4.5 or v5.0 is created to hold any of them. The permanent boundaries and outside responsibilities stay, unless a capability that is genuinely needed requires a reasoned change. The package's corrections are accepted. D-14's branch and D-16's are merged into the v4.4.0 line. The research-only limit D-15 put on identifiers is widened to what is safe and compatible; its rejection of ADR-0081's transient step and of the OMS fusion stands, as does D-17's retirement of FUT-054.

**Rationale.** The owner's: one completed, tested and releasable v4.4.0, not a plan for another release.

**Compatibility.** The stability policy is unchanged (docs/api/PUBLIC_API.md): every v4.2.1 and v4.3.0 identity, digest and payload is reproduced, and what would move one is a choice a caller states, with a versioned form of its own (D-01).

**Record.** docs/work/v4.4.0/programme.json (authority, W20 to W36); the merge commits 9cdfd4a and 5430b19.

### D-19: PRF-012 closed: the one-asset paths cost less than v3.11.0's

*2026-12-23, W20.*

**Problem.** PRF-012 and HIS-037.245 record that a one-asset backtest, its replay and the pipeline cost more than v3.11's. Faster readings since compare with M11's start (892470b), another commit, and cannot close them.

**Alternatives.** (a) Close them on FUT-054's readings: another baseline, so no evidence. (b) Measure on hosted Linux too: PRF-012's own figures are one machine's, and the benchmark workflow accepts no other baseline. (c) Measure against the v3.11.0 tag on the reference machine under every supported Python, and close only if every path's median is at or below v3.11.0's.

**Decision.** (c), by a script anyone can re-run: docs/audit/scripts/one_asset_against_v3_11.py. Both libraries run one workload under one timer, each in a fresh process, the order alternating, with identical totals required. Every median is between 0.519 and 0.609, so both records close. It is read again on the final candidate.

**Rationale.** The claim is about v3.11.0, so it is tested against v3.11.0. The rule was fixed before the reading was taken.

**Compatibility.** None: a measurement.

**Record.** Ledger PRF-012; HISTORICAL_RECONCILIATION.md (HIS-037.245); ROADMAP.md (Known limitations); this register's benchmark history.

## Findings: defects and gaps found by v4.4

| ID | Date | Workstream | Kind | What | Cause | Fix | Tests | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| REL-V43-1 | 2026-12-20 | W13 | defect (release engineering) | Release Validation (release.yml, on: release published) never ran for v4.3.0. | Release Publish publishes with GITHUB_TOKEN, and GitHub starts no workflow from that token's events. | Release Validation gains workflow_call and workflow_dispatch, each taking the tag; Release Publish's third job calls it on the tag it published, read-only, in the publication's own run; the release trigger stays for a release published another way. The runbook's post-publication step is rewritten with the 4.4.0 runbook (W16). | tests/regression/test_release_gates_are_wired.py::test_publication_calls_release_validation_on_the_tag_it_published; tests/regression/test_release_preflight.py::test_the_tag_the_checkout_and_the_event_are_one_commit | Fixed |
| TST-027 | 2026-12-20 | W01 | gap (classification guard) | Eighteen limitations the v4.3 ADRs record as settled at implementation (ADR-0063, 0065, 0066, 0067, 0070, 0071, 0077) were classified by no ledger entry. | tests/regression/test_every_adr_deferral_is_classified.py reads only '**Known limitations**' bullets; the settled lists are numbered, or bulleted under a '# Known limitations' heading. | The ADR reader also reads '# Known limitations' heading sections, numbered or bulleted at the margin; the eighteen v4.3 limitations are each classified by a closed ledger entry: FEA-010 and FEA-011 (built), LIM-010 and DAT-008 (kept since v4.3 or before), LIM-016 to LIM-019 (kept, with their reasons). | tests/regression/test_every_adr_deferral_is_classified.py | Fixed |
| NUM-019 | 2026-12-20 | W02 | defect (cross-host determinism) | Figures documented as class 2 -- the sample variance (a run report's volatility and Sharpe ratio, EXPERIMENT evidence's experiment.sharpe), the standardized moments, the correlations, the Sortino ratio -- raised floats to integer powers, which CPython computes with the host's pow; the report path's guard accepted any integer exponent as exact. | IEEE 754 does not require pow to be correctly rounded; macOS arm64's pow(x, 2) differs from x * x for 0.13% of inputs, pow being the less accurate. | Multiplication on every class-2 path; the guard refuses ** on anything but integer literals and holds the whole statistics module. | tests/regression/test_run_record_is_host_independent.py (the variance pin 40.08309160485131, the guard, its guard) | Fixed |
| V44-F01 | 2026-12-20 | W04 | nit (pre-existing, kept) | The univariate regime models' initial distribution is the first instant's smoothed probabilities, products the backward recursion rounds: it can sum to one plus a few ulps (1.0000000000000036 seen). | Rabiner's scaled recursion does not renormalise the smoothed probabilities. | The multivariate model renormalises. The univariate models are left as they are: their fitted values are pinned, class 3, and the excess is below 1e-14. | tests/unit/econometrics/test_multivariate_hmm.py::test_the_model_is_recovered_within_its_standard_errors (the renormalised sum) | Kept with its reason |
| V44-F02 | 2026-12-20 | W05 | defect (own, caught by the gate) | W05's first form wrote every replay checkpoint at schema 4 with "capture": null, so the frozen v4.2.1 and v4.3.0 replay payloads no longer wrote back byte for byte (31 fixture tests), and ReplayBacktest.resume no longer named RunEngine.resume (the driver boundary test). | A schema step applied to every payload, against D-01's lowest-version rule; resume's body moved into a helper. | ReplaySnapshot writes version 3 without the key for an uncaptured replay (its __serializable__), version 4 only with a capture, and the reader refuses a version that does not match; resume delegates to RunEngine.resume itself again. | tests/regression/test_schema_upgrades_v4_2_1.py; tests/regression/test_schema_upgrades_v4_3_0.py; tests/regression/test_run_runtime_boundary.py; tests/integration/test_capturing_a_paused_replay.py::test_the_checkpoint_carries_the_capture_under_schema_4 | Fixed |
| V44-F03 | 2026-12-20 | W07 | defect (documentation) | alphalab.execution.algorithms' module docstring said ten units over three TWAP slices were apportioned 4, 3, 3; the default has always given 3, 4, 3 (EXE-015 pinned it). | The paragraph described exact apportionment, which did not exist. | The paragraph names both apportionments and what each gives. | tests/unit/execution/test_exact_apportionment.py::test_equal_shares_tie_to_the_earliest_slice_only_when_exact | Fixed |
| V44-F04 | 2026-12-20 | W08 | defect (own, caught by its test) | The first form of the run snapshot's version-5-to-6 upgrade added schedule_binding: null over whatever the payload held, so a version-5 payload carrying a binding was read with the binding silently dropped. | An upgrade step written as an unconditional merge. | The step refuses a version-5 payload that carries a binding. | tests/integration/test_schedule_in_the_record.py::test_a_payload_whose_version_contradicts_its_content_is_refused | Fixed |
| V44-F05 | 2026-12-20 | W07 | process (own, caught by hosted CI) | Hosted CI on df1dcec failed all nine Quality Gates cells on one test, test_persisted_enum_names.py::test_every_enum_a_decoder_reads_is_pinned: W07's Apportionment, a decoded enum, had no pin. 16,939 or 16,940 other tests passed in each cell. | df1dcec was pushed after W06's gated head without a gate of its own: W07's guards were run, not the full suite that holds every decoded enum pinned. | 92a1d03 pins Apportionment and ScheduleRecording and the two guards W08 moved; it passed the full local gate (16,956 tests) before it was pushed. Every pushed head is gated first. | tests/regression/test_persisted_enum_names.py | Fixed |
| V44-F06 | 2026-12-20 | W11 | defect (released in v4.3.0, found by this programme) | A swap was settled at its fixed leg's last payment: legs whose conventions end them on different days made a record trading until the floating leg's last coupon refused, and one stopped earlier lose that coupon. | rates_payments took final = fixed[-1].end, assuming both legs end together. | The swap closes after both legs' last payments (ledger ACC-019). | tests/integration/test_overnight_booking.py::test_a_swap_is_closed_after_both_legs_last_coupons | Fixed |
| V44-F07 | 2026-12-20 | W05 | defect (own, unreleased, found in review) | ReplaySnapshot's and RunSnapshot's schema_version defaulted to their new versions (4 and 6) once W05 and W08 raised the constants, so a snapshot built directly without a capture or a binding claimed the new version and was refused when read back; the instrument registry snapshot would have done the same at version 5. | The dataclass default was the newest-version constant, which D-01's lowest-version rule moved away from the version such a snapshot is written at. | Each defaults to the version written without the new content -- 3, 5 and 4, v4.3's -- so the recorded signatures are v4.3's again. | tests/regression/test_snapshot_defaults_are_v43s.py | Fixed |
| V44-F08 | 2026-12-20 | W11 | gap (found by the historical audit) | A floating leg could not compound an overnight rate in arrears, the convention of every SOFR, ESTR, SONIA and TONA swap and note since the IBOR transition; a leg naming such an index was read as a term rate. | ADR-0065 modelled a floating leg as one fixing a period, as IBOR was; no record held the overnight convention. | ADR-0080: FloatingLeg.compounding, payment delays and a bond quote's payment dates (ledger FEA-010). | tests/unit/rates/test_overnight_compounding.py; tests/integration/test_overnight_booking.py | Fixed |
| V44-F09 | 2026-12-20 | W14 | defect (released, found by this programme's hardening) | Corrupt persisted payloads escaped their decoders as undeclared exceptions, or loaded: raw ValueError/TypeError/KeyError/InvalidOperation from the OMS, broker, surfaces and economics readers; domain refusals where a decoder promised its own; NaN and Infinity read without complaint into hundreds of amounts, prices and quantities. | Decoders checked types field by field but read enums, instants and records unguarded in places, trusted domain constructors' validation to be their own, and parsed decimals that may be non-finite. | Each site checks its field or converts the domain's declared refusal, naming the field; a persisted decimal is finite at every reader; the run's decoder holds the order annotations it reads back as numbers. The OMS's and broker's own errors still reach an enclosing caller as themselves (v2.9's decision). | tests/regression/test_corrupt_payloads_are_refused.py (26 tests; all 26 fail on the code before the fix) | Fixed |
| V44-F10 | 2026-12-20 | W14 | defect (released, found by this programme's hardening) | newey_west_standard_error raised a bare ValueError ('-inf + inf in fsum') on finite values whose products overflow, where its sibling statistics refuse with AlphaLabValidationError. | Its autocovariance sums were not checked for leaving the float range. | An overflowing long-run variance is refused as the sample variance's is (ledger NUM-020); finite results are unchanged. | tests/unit/common/test_statistics_v311.py::test_newey_west_refusals | Fixed |
| V44-F11 | 2026-12-20 | W11 | defect (own, unreleased, found in review) | value_floater's accrued interest for a compounded leg multiplied the period's projected whole-period rate by the elapsed fraction, where a compounded period has accrued what it compounded to the day from the rates published before it. | The term floater's accrual -- its fixed rate times the fraction -- was reused for the compounded leg; swap_accrued already compounded to date. | value_floater accrues a compounded leg by _compounded_to, as swap_accrued does. | tests/unit/rates/test_overnight_compounding.py::test_a_compounded_floater_accrues_what_it_has_compounded_to_the_day | Fixed |
| V44-F12 | 2026-12-20 | W15 | defect (own, unreleased, found by the stress programme) | Restoring a paused replay cost about twice what it did in v4.3.0: the stress programme's replay scenario read 255 against 129 microseconds a record at 2,000 records, every history kept, and 105 against 46 with every history bounded. Decoding (from_primitives) accounted for all of it, 2.2 times v4.3.0's; parsing and restoring were unchanged. | D-01 writes a payload at the lowest version that represents it, so an uncaptured replay (3), a run recording no schedule binding (5) and a plain registry (4) reach the reader below the current version -- as a pipeline declaring no execution option (8) has since v4.3's M8. SchemaHistory.upgrade deep-copies any payload below the current version before its steps run, so a paused replay was copied whole three times over -- replay, run, pipeline -- before decoding, where v4.3.0 copied its pipeline once. | A step declares that it builds a new mapping and modifies nothing it is given (SchemaStep.in_place=False), and a chain of such steps copies only the payload's top level, where the versions are stamped; a chain with any step that may edit in place is still given a deep copy. The four steps what this build writes passes through declare it: replay 3 to 4, run 5 to 6, registry 4 to 5 and pipeline 8 to 9. A paused replay's checkpoint now decodes in 32 to 46% less time than v4.3.0's; a payload an older release wrote is copied first, as before. Mutations VF35 to VF37 are caught by tests of the rule. | tests/regression/test_lower_versions_are_read_uncopied.py; tests/regression/test_schema_upgrades.py::test_a_chain_of_steps_that_modify_nothing_copies_only_its_top_level; tests/regression/test_schema_upgrades.py::test_a_chain_with_a_step_that_edits_in_place_is_given_a_deep_copy | Fixed |
| V44-F13 | 2026-12-22 | W19 | defect (own, unreleased, found in the owner's final verification) | new_id returned the str() of what a caller's own identifier source answered, where every release from v2.2.0 to v4.3.0 returned the object itself. use_id_source takes a Callable[[], str], and a subclass of str is within that contract: a caller whose source answers one got another object back, and from one whose str() is not its value, as a (str, Enum) member's is not, another value. That is what a valid input computes, which a 4.x release does not change (docs/api/PUBLIC_API.md). An answer that is not a str, which the contract has never included and no caller, test, example or document ever used, was converted too. What an engine records never differed. | D-16's 4a0ca59 and ed3f568 took str(new_id()) down to new_id() at the eight sites a record passes, and had new_id convert a caller's answer so that those sites still recorded text. The change was stated in the CHANGELOG as following what the engines did, and not compared with what new_id itself had returned. | new_id returns the object the source answered, neither converted nor checked. The eight sites mint through _new_id_text, str(new_id()) in one call: the bytecode they were measured with, so no gain is given up (instructions a record within 0.2% on every path under CPython 3.12, 3.13 and 3.14). use_id_source's docstring and ARCHITECTURE.md state the contract. Every return type tried answers as in v4.3.0 under all three interpreters. Mutation VF45 is turned round, and VF77 to VF80 hold the engines' mint. | tests/regression/test_a_callers_own_identifier_source.py; tests/regression/test_spine_containers_fut054.py | Fixed |
| V44-F14 | 2026-12-23 | W20 | defect (an optional distribution, met with a dependency's new release) | alphalab-models did not type-check with XGBoost 3.5.0, released 2026-12-21: strict MyPy refused every xgboost.XGBClassifier, XGBRegressor and XGBRanker, in the three hosted cells on the newest frameworks and on every branch, main included. Nothing failed at run time. | XGBoost 3.5.0 hands its scikit-learn estimators on through a module __getattr__, imports them under TYPE_CHECKING only, and names them in __all__ by unpacking a tuple. MyPy cannot read that as an explicit export. | 42470e3: the adapter and its tests import the estimators from xgboost.sklearn, the module that defines them in 3.0.5, 3.4.1 and 3.5.0 alike. They are the same classes, so no artifact and no behaviour changes; nothing is ignored, relaxed or excluded, and the supported range is what it was. | distributions/alphalab-models/tests/test_xgboost_and_lightgbm.py::test_xgboosts_own_name_and_its_defining_module_give_one_class; Optional Distributions runs 51169088492 (42470e3) and 51169149869 (9cdfd4a), every cell | Fixed |
| V44-F15 | 2026-12-23 | W22 | defect (own, unreleased, found while building W22) | The valuations W10 added for a CDS, a total return swap, a securities loan and a structured note named their curves, prices and periods in canonical_key and not the terms they valued. Two notes alike in every input and different in their payoff, worth 913.86 and 1,827.71, had one valuation_id; so did two swaps on different notionals. | Each key was written by hand from the inputs its valuation reads. v4.3.0's value_swap, which these were modelled on, writes its terms too; the four did not. | One helper writes every key of these contracts and takes the terms whole, as the registry persists them. No release has these identities, so none moves. Mutation VF104. | tests/unit/rates/test_note_baskets_and_barriers.py::test_two_notes_are_two_problems_however_alike_their_inputs | Fixed |
| V44-F16 | 2026-12-23 | W22 | defect (own, unreleased, found while building W22) | A structured note with two coupons paid on one day could not be run: its booking gave the run two interest payments of one asset at one instant, and a run's schedule refuses a second. A note that saves its coupons for maturity is one. | The booking placed one distribution a coupon. A run applies one distribution of a kind to an asset at an instant, which no test of a note had met. | What a contract pays at one instant is booked as one payment, its net: a note's coupons, and an index event's protection with the premium accrued on it. Mutation VF89. | tests/integration/test_contracts_booking.py::test_two_coupons_paid_on_one_day_are_booked_as_one_payment; tests/integration/test_index_reset_and_barrier_booking.py::test_an_index_pays_each_event_and_goes_on_with_the_rest | Fixed |
| V44-F17 | 2026-12-23 | W22 | defect (own, unreleased, found by example 95) | A structured note that leaves its initial level to its issue day needed that day's price published by the hour the day's payments would be made, though a note pays nothing then. One struck at the close, or with payments booked at noon, was refused; a level corrected the next morning was read as it was first published. | The level was read as published by the issue day's own payment instant, and not, as every other figure is, by the payment that needs it. | Each observation reads the initial level with its own prices, as published by the first payment it decides. Mutation VF101. | tests/integration/test_contracts_booking.py::test_an_initial_level_is_read_as_published_by_the_payment_that_needs_it | Fixed |
| V44-F18 | 2026-12-23 | W22 | defect (own, unreleased, found while building W22) | A payoff segment computed its redemption in whatever decimal context its caller had set: under a precision of four, a performance of 1.23456789 redeemed 1.235. | PayoffSegment.redemption is public arithmetic on Decimals and did not enter the accounting context, as every figure a run books does. The booking multiplied exactly around it. | The terms' own arithmetic -- a redemption, a basket's performance, a swap's exposure -- runs in the accounting context whoever calls it. Mutation VF103. | tests/unit/rates/test_note_baskets_and_barriers.py::test_a_performance_and_a_redemption_are_exact_whatever_context_the_caller_is_in | Fixed |
| V44-F19 | 2026-12-23 | W24 | defect (shipped in v4.3.0, found while building W24) | A package with a leg priced in a currency other than the account's stopped the run with MissingRateError, although the run supplied the rate. | Packages, added in v4.3.0, allocated and risk-checked their legs with NO_RATES: _place_package took no rates from the step that called it. | The step's rates reach the package's allocation, its risk check and its legs' FX checks, as they reach a single order's. No run that completed is changed: one that met this never did. | tests/regression/test_a_package_is_judged_at_the_runs_rates.py; mutations VF131 and VF132 | Fixed |
| V44-F20 | 2026-12-23 | W23 | defect (shipped in v4.3.0, found while designing W23) | A hedge sold on an FX line and bought back for the same value date read as cash still to come: the credit was counted and the line's leg it pays was not. A deal paying after that date was accepted on it and stopped the run with InsufficientFundsError; a purchase could spend cash a later funded deal had earmarked. | ADR-0077's settled point 8 left a line's leg out of the path of a currency's pending cash at every date, where its point 6 counts the leg back only until its value date. | The path carries the leg to its date: a payment made at or after it is made from what the leg left, and what has arrived since a payment pays the leg before any later debit. ADR-0077 settled point 10; buying power reads the same path. Mutations MA34, MA37, MA38 (re-targeted), VF160 to VF162. | tests/integration/test_pending_cash_by_date.py::test_a_deal_paying_after_a_lines_leg_settles_is_not_paid_with_that_legs_cash, ::test_a_credit_a_lines_leg_takes_pays_no_later_debit and ::test_buying_power_does_not_count_a_credit_a_lines_leg_takes | Fixed |
| V44-F21 | 2026-12-23 | W23 | defect (shipped in v4.3.0, found while designing W23) | A funded FX deal spending cash that a line owes only later was accepted, as ADR-0077 point 6 allows, and then stopped the run with InsufficientFundsError. | Only a purchase that spends a line's owed cash was booked as the obligation it leaves; a funded deal's paid leg was withdrawn from cash that was not there. | One test decides both bookings: the cash alone falls short and what lines still owe after the payment's own date makes it up. ADR-0077 settled point 11. No run that completed is changed. Mutations VF163 to VF165. | tests/integration/test_pending_cash_by_date.py::test_a_funded_deal_spends_what_a_line_has_not_yet_taken_and_is_booked and ::test_a_deal_buying_euros_may_spend_dollars_another_pairs_line_owes_later | Fixed |

## Compatibility and migration

| Change | Kind | What it moves | Migration |
| --- | --- | --- | --- |
| NUM-019: integer powers by multiplication in alphalab.common.statistics and the Sortino ratio | correction | A figure computed through a square, cube or fourth power, only on a host whose pow was not correctly rounded for that input (on macOS arm64, about 0.13% of squares). No certified identity or pinned fixture moved on the development host. | None: the values become the correctly rounded ones every host computes. |
| FUT-051: numerical_class on the Sharpe inference functions and assess_experiment; experiment.deflated_sharpe in evidence | additive | Nothing unless NumericalClass.CORRECTLY_ROUNDED is chosen; then the DSR is class 2 and EXPERIMENT evidence gains a metric (a new evidence_id for that evidence). | 5.0 may make CORRECTLY_ROUNDED the default; that is a migration row for 5.0. |
| FUT-053: johansen(correction=...) | additive | Nothing unless a correction is stated; then the statistics, p-values and the estimate's identity are the corrected test's. | None. |
| FUT-052: fit_multivariate_gaussian_hmm | additive | Nothing. | None. |
| FUT-049: replay checkpoint schema 4 (capture state) | persisted format, additive step | Only a captured replay's checkpoint is written at schema 4 (with its capture state); every uncaptured checkpoint is written at schema 3, byte for byte as v4.3 wrote it. v4.4 reads schemas 1 to 4; v4.3 cannot read a captured (schema-4) checkpoint. | None for reading older payloads; a v4.4 checkpoint resumes on v4.4 or later. |
| FUT-050: MembershipChange.cash_per_unit and cash_currency; RunSchedule.with_delistings | additive | Nothing unless a delisting states a settlement; then the run books the cash-out (a new result_id for that run). | None. |
| FUT-048: Apportionment on TWAP and VWAP | additive | Nothing unless EXACT is chosen; then the configuration_id and, where the shares tie, the allocation. | 5.0 may make EXACT the default. |
| FUT-047: ScheduleRecording.IN_RECORD; run snapshot version 6 | additive (a stated identity reset for runs choosing it) | Nothing unless IN_RECORD is chosen; then the run's result_id and configuration_id, and its snapshot is version 6. Every other run snapshot is written at version 5, byte for byte. | 5.0 may make IN_RECORD the default. |
| FUT-042: migrate_manifest and ManifestMigration | additive | Nothing. | The procedure for 5.0's default identity version 2 (ADR-0052). |
| FUT-055: CDS, TRS, securities loans and structured notes | additive | Nothing. Four AssetType members appended; RatesTerms widens to hold four terms classes, CouponTerms naming the five it held; a terms payload of v4.3's kinds is written as before. | None. |
| ADR-0080: overnight compounding, payment lags, a bond quote's payment dates | additive, one fix | Nothing for terms that state neither convention. A registry whose terms pay late or compound is written at instrument snapshot version 5; a swap whose legs end on different days closes after both legs' last payments (ACC-019). | None: every v4.3 payload reads as it did. |
| PER-011 and NUM-020: decoders refuse corrupt payloads; as_decimal refuses NaN and Infinity; an overflowing Newey-West variance is refused | correction | Nothing a valid payload or a finite series computes: every frozen v4.2.1 and v4.3.0 payload reads and writes back byte for byte. A corrupt payload is refused by its decoder's declared error, naming the field, where a raw exception escaped or the payload loaded; alphalab.persistence.as_decimal refuses NaN and Infinity, which no persisted state holds; newey_west_standard_error refuses where a bare ValueError escaped. | None. |
| D-16 (FUT-054): eleven changes to how the step builds what it builds, and one to how a capture writes its trace | internal | Nothing: every result, configuration and manifest identity, every trace_id and series_id, every digest, event, event order and persisted byte is what it was. So is what new_id returns for a caller's own identifier source, since V44-F13's correction. | None. |
| LIM-012 (ADR-0082): a capture may state the rates its series is converted at | additive | Nothing without a conversion: every extractor_id, series_id, trace_id, experiment identity and checkpoint byte is v4.3's. A converting extractor's key is alphalab.capture.extractor.v2 and its paused state alphalab.capture.state.v2, which v4.3 refuses rather than misreads. | None. |
| LIM-014 (ADR-0083): credit index terms, and trailing fields on the total return swap, securities loan and structured note terms v4.4.0 adds | additive | Nothing v4.3 wrote or published. The fields are written only when stated, so ADR-0079's payloads are what they were, and a registry holding none of these records is written at the version it was. | None. |
| ADR-0067 L2 (ADR-0084): Account.forwards, FxRates.forwards and .discounts, PortfolioValuationSnapshot.pending_value and .forward_marks, StrategySleeve.pending and the two valuations' pending, PendingSettlement.forward, two ScheduleKind members (FORWARDS, DISCOUNTS) and FxFeed.apply_curve | additive | Nothing for an account that states no ForwardValuationPolicy: every payload is written at the version it was (portfolio 5, pipeline 8 or 9, FX feed 1), every identity is what it was, and the book_id of a sleeve with nothing pending too. One that states a policy is written at portfolio 6 and pipeline 10, a feed offered a curve at 2; an older release refuses each by its version. | None. The three schema steps modify nothing they are given. |
| V44-F20 and V44-F21 (ADR-0077 settled points 10 and 11): what a payment may spend once a line's leg has settled, and how a funded deal spending a line's owed cash is booked | correction | Only runs that declare an FxLine. An order v4.3.0 accepted can be refused where a credit arriving by a line's leg's date was counted for a payment after it, or for a purchase that left a later funded deal short. Every other figure, identity and payload is what it was. | None. |

## Benchmark history

| Date | Commit | Where | What | Result |
| --- | --- | --- | --- | --- |
| 2026-12-19 | 9bc5e55 | hosted Linux, benchmarks run 50501844139 (v4.3.0's last benchmark run) | spine set side by side with M11's start (892470b): pipeline, backtest, replay, marks | 3.12: 1.701, 1.673, 1.670, 1.796. 3.13: 1.640, 1.628, 1.614, 1.792. 3.14: 1.646, 1.626, 1.611, 1.761. Every path met 1.50 (PC-09); none 2.00. |
| 2026-12-20 | 92a1d03 | hosted Linux, benchmarks run 50582395378 | the same, after W02-W09 | 3.12: 1.699, 1.667, 1.664, 1.802. 3.13: 1.599, 1.624, 1.602, 1.772. 3.14: 1.557, 1.554, 1.553, 1.672. None 2.00; the weakest cell is 3.14's replay. |
| 2026-12-20 | 67c6d78 vs e9f2916 | reference machine (arm64, CPython 3.12, on battery), paired A/B, fastest of 4 alternating runs | v4.4's changes against v4.3.0, microseconds a record | pipeline 173.6 vs 173.6, backtest 181.9 vs 181.9, replay 187.5 vs 187.8, marks 46.4 vs 46.3, digest 38.3 vs 38.4: within 0.3% on every path. The hosted 3.14 readings' fall is the runner's, not the code's. |
| 2026-12-20 | 67c6d78 vs e9f2916 | reference machine, tracemalloc | peak traced allocation of each path, MiB | pipeline 41.10 vs 41.10, backtest 41.28 vs 41.03, replay 41.96 vs 41.71, marks 16.88 vs 16.88: +0.6% on backtest and replay (W05's and W08's state), none elsewhere. |
| 2026-12-20 | 67c6d78 | reference machine, cProfile with the collector paused as the benchmark runs it | where a backtest's record goes | Flat: builtins 18.7%, the persistent map 8.6%, then no module above 4.2% (allocation 4.2, evolve 4.0, the append log 3.8, reports 3.6, risk 3.1, ids 3.1). No hotspot remains, as M11's close found. |
| 2026-12-20 | af234f4 | hosted Linux, benchmarks run 50641869873 (the candidate's run paths) | spine set side by side with M11's start (892470b) | 3.12: 1.633, 1.587, 1.565, 1.756. 3.13: 1.647, 1.676, 1.616, 1.778. 3.14: 1.577, 1.570, 1.577, 1.782. Every path above 1.50; none at 2.00 (FUT-054 not met, D-13). |
| 2026-12-22 | edfdc0e | reference machine, mains power, CPython 3.12, 3.13 and 3.14, against bd50baa | D-16's eleven changes together, microseconds a record (pipeline, backtest, replay, marks) | 3.12: 173.9 to 150.0, 182.0 to 156.8, 188.3 to 162.1, 53.9 to 45.9; 3.13: 172.6 to 149.6, 180.4 to 155.6, 186.8 to 160.7, 52.8 to 45.8; 3.14: 179.5 to 155.6, 187.4 to 162.2, 193.1 to 167.9, 54.4 to 47.4. 12.9 to 14.8% less on every path. |
| 2026-12-22 | edfdc0e | reference machine, tracemalloc, CPython 3.12, 3.13 and 3.14, against bd50baa | peak traced allocation of each run path | 1.2 to 2.2% lower on every path under every interpreter. |
| 2026-12-22 | dbb8459 | reference machine, instructions retired, CPython 3.12, 3.13 and 3.14, against edfdc0e | what a capture's series and trace add a step (a trade on every record; on every eighth; on none) | 3.12: 300,004 to 189,248, 84,653 to 66,652, 46,298 to 41,562; 3.13: 273,257 to 173,724, 78,112 to 62,763, 43,149 to 39,900; 3.14: 265,789 to 170,644, 77,624 to 62,964, 43,868 to 40,414. |
| 2026-12-22 | edfdc0e | hosted Linux, benchmarks run 51061017774 (the checkpoint, before the capture's change) | spine set side by side with M11's start (892470b), and PC-07 | 3.12: 2.099, 2.046, 2.015, 2.151. 3.13: 1.976, 2.007, 1.979, 2.246. 3.14: 1.873, 1.837, 1.810, 1.958. Series and trace 9.39 to 15.59 percent: over PC-07's 15, a failed gate. |
| 2026-12-22 | edfdc0e | hosted Linux, benchmarks run 51061045275 (the checkpoint, before the capture's change) | spine set side by side with M11's start (892470b), and PC-07 | 3.12: 1.892, 1.906, 1.863, 2.044. 3.13: 1.970, 1.977, 1.958, 2.080. 3.14: 1.981, 1.949, 1.926, 2.078. Series and trace 9.71 to 14.78 percent. |
| 2026-12-22 | 0f60186 | hosted Linux, benchmarks run 51075512082 | spine set side by side with M11's start (892470b), after D-16 | 3.12: 2.072, 2.055, 2.028, 2.299. 3.13: 1.993, 1.967, 1.942, 2.077. 3.14: 1.963, 1.954, 1.915, 2.035. Every path above 1.75 (D-16's stretch); the original 2.00, every path in every cell, not achieved (FUT-054, D-17). Series and trace 7.04 to 11.30 percent (PC-07: 15). |
| 2026-12-22 | 0f60186 | hosted Linux, benchmarks run 51075535671 | spine set side by side with M11's start (892470b), after D-16 | 3.12: 2.088, 2.061, 2.036, 2.334. 3.13: 2.075, 2.030, 2.036, 2.331. 3.14: 1.864, 1.855, 1.833, 1.931. Every path above 1.75 (D-16's stretch); the original 2.00, every path in every cell, not achieved (FUT-054, D-17). Series and trace 8.80 to 11.70 percent (PC-07: 15). |
| 2026-12-22 | 98a962f | hosted Linux, benchmarks run 51086587884 | spine set side by side with M11's start (892470b), after D-16 | 3.12: 2.075, 1.994, 1.964, 2.128. 3.13: 2.023, 2.017, 2.000, 2.223. 3.14: 1.963, 1.959, 1.934, 2.172. Every path above 1.75 (D-16's stretch); the original 2.00, every path in every cell, not achieved (FUT-054, D-17). Series and trace 7.09 to 11.90 percent (PC-07: 15). |
| 2026-12-22 | 98a962f | hosted Linux, benchmarks run 51086617254 | spine set side by side with M11's start (892470b), after D-16 | 3.12: 2.041, 2.006, 1.984, 2.122. 3.13: 2.024, 2.004, 1.983, 2.132. 3.14: 1.817, 1.783, 1.793, 2.002. Every path above 1.75 (D-16's stretch); the original 2.00, every path in every cell, not achieved (FUT-054, D-17). Series and trace 6.82 to 9.21 percent (PC-07: 15). |
| 2026-12-22 | a0ae962 | hosted Linux, benchmarks run 51098494994 | spine set side by side with M11's start (892470b), after D-16 | 3.12: 1.951, 1.928, 1.881, 2.083. 3.13: 1.947, 1.975, 1.952, 2.069. 3.14: 1.949, 1.955, 1.930, 2.060. Every path above 1.75 (D-16's stretch); the original 2.00, every path in every cell, not achieved (FUT-054, D-17). Series and trace 7.09 to 10.99 percent (PC-07: 15). |
| 2026-12-22 | 768bc65 | hosted Linux, benchmarks run 51120534480 | spine set side by side with M11's start (892470b), after V44-F13's correction | 3.12: 2.060, 2.030, 2.010, 2.120. 3.13: 2.125, 2.055, 2.034, 2.253. 3.14: 1.968, 1.930, 1.927, 2.207. Every path above 1.75 (D-16's stretch); the original 2.00, every path in every cell, not achieved (FUT-054, D-17). Series and trace 7.54 to 12.74 percent (PC-07: 15). |
| 2026-12-22 | 768bc65 | hosted Linux, benchmarks run 51120556645 | spine set side by side with M11's start (892470b), after V44-F13's correction | 3.12: 1.982, 1.917, 1.891, 2.085. 3.13: 1.897, 1.865, 1.855, 1.979. 3.14: 1.981, 1.949, 1.951, 2.260. Every path above 1.75 (D-16's stretch); the original 2.00, every path in every cell, not achieved (FUT-054, D-17). Series and trace 7.28 to 12.82 percent (PC-07: 15). |
| 2026-12-23 | 5430b19 | the reference machine, mains power | the one-asset paths against v3.11.0, five alternating rounds of 4,000 records, medians of paired ratios (below 1.00 is faster) | Backtest, replay, pipeline: 3.12.4: 0.565, 0.573, 0.519. 3.13.18: 0.590, 0.596, 0.541. 3.14.10: 0.600, 0.609, 0.552. The highest single round is 0.610. Identical totals in every process. |

## Release-readiness checklist

| Item | Status |
| --- | --- |
| The whole suite passes under -W error on the release tree, with no skip and no deprecation warning | Hosted CI passed |
| ruff, ruff format and mypy . pass under the newest tools CI installs | Hosted CI passed |
| Every example runs | Hosted CI passed |
| The release certificate (certify_release.py --check) is current | Local validation passed |
| The public API manifest records 4.4.0, and every change is in the CHANGELOG | Hosted CI passed |
| The mutation series over v4.4's code has every survivor killed or justified | Complete |
| The stress programme passes | Complete |
| FUT-054's spine set read side by side with M11's start in every authoritative hosted Linux cell (the reading; FUT-054 itself is closed by the owner's decision, not achieved: D-17) | Complete |
| Hosted CI passes in all nine cells, CodeQL and the optional distributions | Hosted CI passed |
| Release Preflight passes on the candidate (by label or dispatch, never by publication) | Local validation passed |
| Built artifacts are reproducible and pass twine, the distributions check and the installed-artifact smoke test | Local validation passed |
| The CHANGELOG, README, ROADMAP and the release-facing documents describe 4.4.0 as a candidate, never as released | Complete |
| The release runbook is the 4.4.0 runbook, its post-publication step reading Release Publish's validate job (REL-V43-1) | Complete |
| No v4.4.0 tag, GitHub Release or package publication exists | Complete |

## Continuation log

- **2026-12-20.** The owner's v4.4.0 brief received. Baseline verified: main = e9f2916 = PR #22's merge, tagged v4.3.0 (annotated fc6c402), tree dfefc0db, published; the working tree clean. Branch work/v4.4.0-development created from main. The protect ruleset reads disabled. The local gate started on a010e64 (the tree v4.3.0 tags).
- **2026-12-20.** Baseline gate on a010e64 passed in full (16,695 tests). 2fd7c6b moves the package to 4.4.0 in the development state (no certified identity moved). W02 implemented locally: FUT-051 delivered; NUM-019 found while checking FUT-051's class-2 claims, and fixed.
- **2026-12-20.** W02 committed locally (693349e). W03 implemented locally: FUT-053 delivered by Reinsel and Ahn's correction after measuring each case's null rate at T = 100 (two to four series, one to three lags).
- **2026-12-20.** W03 committed locally (9070b94). W04 implemented locally: FUT-052 delivered.
- **2026-12-20.** W04 committed locally (ed21024). W05 implemented locally: FUT-049 delivered; D-01 amended to the established schema-step practice.
- **2026-12-20.** W05 committed locally (a8e53d7). W06 implemented locally: FUT-050 delivered.
- **2026-12-20.** W06 committed locally (8fe27d4). The W05 gate (a8e53d7) failed 33 tests: the always-written schema 4 broke the frozen payloads' byte-for-byte round trip, and resume's delegation moved; fixed (V44-F02), D-01 restored to its lowest-version rule.
- **2026-12-20.** W05 fix committed (50bf6a2). W07 implemented locally: FUT-048 delivered as a stated choice; the module docstring's wrong 4, 3, 3 corrected (V44-F03).
- **2026-12-20.** The fix head 50bf6a2 passed the full local gate (16,931 tests); pushed with W07 (df1dcec) to origin/work/v4.4.0-development; draft PR #23 opened. W08 implemented locally: FUT-047 delivered as a stated choice.
- **2026-12-20.** W08 committed (572c857). W09 implemented locally: the manifest migration delivered; FUT-042's default flip kept for 5.0 with its obstacle stated (D-09).
- **2026-12-20.** Hosted CI on df1dcec failed every Quality Gates cell on one guard (V44-F05); 92a1d03 fixes it, passed the full local gate (16,956 tests), and is pushed. W10 implemented locally: the four classes of FUT-055 by ADR-0079, LIM-014 stating what they do not express.
- **2026-12-20.** W10 and the open-interest trigger (e8906bc) each passed the full local gate (16,988 and 17,001 tests) and are pushed. W11: overnight compounding and payment dates (ADR-0080) implemented locally, with V44-F06 (a released defect), V44-F07 (an unreleased one) and V44-F08 (the gap) recorded.
- **2026-12-20.** W13 implemented locally: Release Validation is called by Release Publish on the tag it published, and can be dispatched for a tag (REL-V43-1). The NDF mark and the book walk (W11) are held until after W12, which rewrites the paths they touch.
- **2026-12-20.** W12: the spine read 1.55 to 1.80 of M11's start on hosted Linux; v4.4 costs nothing measurable (A/B within 0.3%, allocation +0.6% on two paths); the profile is flat. FUT-054 is not met and is presented to the owner with the structural option and its cost (D-13).
- **2026-12-20.** W11 closed locally: the v4.3 ADRs' eighteen settled limitations are each classified -- the open-interest trigger, overnight compounding and payment dates built; the NDF mark, the book walk, an L3 queue position, native pegs and the rest kept with their reasons (LIM-016 to LIM-019); the ADR reader reads the heading form (TST-027).
- **2026-12-20.** W14: corrupting every frozen payload one change at a time found undeclared exceptions escaping the decoders and non-finite decimals loading silently (V44-F09); fixed at each site and pinned by 26 tests, every one failing on the code before.
- **2026-12-20.** W15: v4.4's 34 mutations all caught by their rules' tests in focused replays; the full-suite harness confirmed 6 before it was stopped to keep power for the gate. af234f4 passed the full gate (17,067 tests) and is pushed.
- **2026-12-20.** The release commit RELEASE_COMMIT.md drafts was made in a scratch clone of bf18432 (never pushed) and passed the release gate, the release-facing guards, the build, twine, the distributions check and the rehearsal (docs/work/v4.4.0/RELEASE_COMMIT.md, section 4).
- **2026-12-20.** Hosted CI passed at af234f4 in all nine cells, with CodeQL and the optional distributions; the benchmarks read 1.565 to 1.782 of M11's start (FUT-054 not met, presented). No v4.4.0 tag, release or publication exists. The programme stops at the release-candidate handoff; the consolidated report is docs/work/v4.4.0/REPORT.md.
- **2026-12-20.** V44-F12: the full stress programme found a paused replay's restore at twice v4.3.0's cost -- three whole-payload deep copies before decoding what D-01 writes below the current version. Steps that modify nothing now say so and are read uncopied; the decode costs 32 to 46% less than v4.3.0's.
- **2026-12-20.** On mains power: the whole suite catches all 37 of v4.4's mutants; the full stress programme passes at V44-F12's fix; hosted CI passed at adcb314 in all nine cells. The owner's D-14 is recorded: FUT-054 stays open and a structural pure-Python programme pursues it on its own branch, outside this candidate.
- **2026-12-20.** D-14: the structural programme measured from the candidate's head on work/fut-054-structural; ADR-0081 proposed and presented for the owner's review before the transient step reopens ADR-0030's frozen step.
- **2026-12-21.** D-14: the transient-step prototype built at the owner's request (increment 1, d657925): its own tests pass, the whole suite does not (an audit event a record; refusal paths rolling back to a state the in-place copy changed), and it measures at nothing -- reverted and rejected. The OMS's bookkeeping bounded at 2.1 to 2.9% of a record. ADR-0081 records the results and the owner's remaining questions.
- **2026-12-21.** The owner's D-15 closes D-14: the transient step rejected for adoption (its prototype and revert kept as evidence), the OMS fusion not authorized, D-14's other local optimizations not pursued, identifier and event bookkeeping research only for a future major version. FUT-054 not met and open; nothing from D-14 adopted. W18 closed by D-15; ADR-0081 rejected for adoption.
- **2026-12-21.** Hosted CI passed at the v4.4.0 candidate's head, 76c1392 (PR #23): Continuous Integration 50660120922 in all nine cells, CodeQL and Optional Distributions; Release Preflight skipped on the branch by design.
- **2026-12-22.** The owner's D-16 withdraws FUT-054's 2.00 and sets a bounded target: at least 1.70 times M11's start on every path in every authoritative cell, 1.75 as the stretch, by small local pure-Python changes on a separate branch (work/fut-054-bounded, W19).
- **2026-12-22.** Hosted Linux fails PC-07 at the checkpoint edfdc0e: a capture's series and trace read 15.59 percent of the run under CPython 3.14 at a trade on every record (run 51061017774), against 15. The step had become cheaper and the capture had not. The capture is made cheaper (dbb8459), byte for byte the same; the limit is unchanged. Hosted Linux then reads 6.82 to 11.90 percent.
- **2026-12-22.** Eleven changes to the step and one to the capture adopted, every identity unchanged. Hosted Linux reads 1.783 to 2.334 times M11's start (benchmarks runs 51075512082, 51075535671, 51086587884 and 51086617254): the revised minimum is met, and the stretch.
- **2026-12-22.** FUT-054 closed by the owner's D-17, not achieved: twice M11's start is permanently retired (FUT-054-CLOSURE.md). W12 is closed by the same decision; any future performance work needs a new proposal the owner approves.
- **2026-12-22.** The owner's final verification of D-16's work asks whether new_id's contract for a caller's own identifier source had changed. It had: V44-F13, corrected at 489eced, on this branch alone and in no release.
- **2026-12-22.** The corrected library measured on hosted Linux (benchmarks runs 51120534480 and 51120556645, at 768bc65): 1.855 to 2.260 times M11's start, every reading above 1.75, so D-16's minimum and stretch hold for the library this branch ends with. Its full gate, stress programme and 198 mutations pass. FUT-054 and GAP-14 stay closed by D-17, not achieved.
- **2026-12-23.** The owner's mandate (D-18): the work the 2026-12-23 decision package had placed in v4.5, v5.0, later or research is v4.4.0's. W20 to W36 opened.
- **2026-12-23.** XGBoost 3.5.0's typing failure fixed at 42470e3 (V44-F14) and verified in every hosted optional-distribution cell; the fix merged into D-16's branch (9cdfd4a), and both performance branches merged into the v4.4.0 line (5430b19).
- **2026-12-23.** The package's record corrections made (W20), and PRF-012 closed by a reading against the v3.11.0 tag: 0.52 to 0.61 of its time on every one-asset path under all three interpreters (D-19).
- **2026-12-23.** W21 built (LIM-012, ADR-0082): a capture's extractor may state its own dated quotes, from the run's base currency, and the series is read at them: the last quote known at each instant, exactly, with the rates in the extractor's identity, on the record and in a paused replay.
- **2026-12-23.** W20 closed. The publish-to-validation transition was rehearsed without publishing: Release Validation, called as release-publish.yml calls it and with its permissions, passed on v4.3.0 in all five jobs (run 51172885128). The publication step itself is the one part no rehearsal can run.
- **2026-12-23.** W22 built (LIM-014, ADR-0083): a credit index as one record, a total return swap that resets, a loan marked each day, a note on several underlyings and a barrier watched on closes or continuously, each with its terms, booking, valuation, persistence and risk measures. Four defects of W10's found on the way and fixed (V44-F15 to V44-F18).
- **2026-12-23.** W24 built (ADR-0067 L2, ADR-0084): an account may value its forwards before they settle, at forward curves and discount factors the caller supplies, and every figure read from equity follows. One defect shipped in v4.3.0 found and fixed (V44-F19): a package with a leg in another currency was sized and judged with no rates.
- **2026-12-23.** Two v4.3.0 cash defects around FX lines found while designing W23 and fixed (V44-F20, V44-F21, ADR-0077 points 10 and 11). The full gate on 970b928 failed on one test of 17,719, test_spine_positional_values: W24's valuation snapshot passed two fields by position without naming them. Named; every source-scanning guard is now run before a commit.
