# v4.4.0 performance backlog: twice the speed of M11's start (FUT-054)

> **Closed on 2026-12-22 by the owner's decision (D-17). Twice M11's start was
> not achieved, and the objective is permanently retired.** The closure record
> is `FUT-054-CLOSURE.md`; the bounded work that preceded it is *D-16*, below.
> Nothing here is planned work any longer. The rest of this document is kept as
> it was written, as evidence: what it calls open, planned or remaining is what
> was so on the date it gives. Any future performance work needs a new,
> separately justified proposal approved by the owner.

This backlog was planned engineering, not a commitment of scope or a release
date. It records what v4.3.0 left for WS-15's original objective, so that work
started from the evidence rather than from scratch.

## The objective, and where it came from

v4.3.0's plan set WS-15's M11 target at twice the speed on the spine set, with
identical identities (GAP-14). On 2026-12-06 the owner made a final decision
(PC-09 in `docs/work/v4.3.0/progress.json`):

- **M11 requires 1.50 times.** M11 is accepted at 1.50 times M11's start on
  each run path in every authoritative hosted Linux cell.
- **2.00 times moves to v4.4.0** as planned follow-on work.
- **AlphaLab stays pure Python.** There is no mypyc or Cython extension in
  production and no platform-specific wheel, and the core keeps zero mandatory
  runtime dependencies.

**Completion criteria (FUT-054).** The four run paths are:

- the execution pipeline;
- a backtest;
- its replay;
- marks.

Each must be at least 2.00 times as fast as M11's start (`892470b`). The
measurement is:

- in every authoritative hosted Linux cell, under CPython 3.12, 3.13 and 3.14;
- side by side on one runner with identical workloads
  (`benchmarks/benchmark_spine_set.py`, `side_by_side`);
- never averaged over paths or interpreters;
- with the digest compensating for no path;
- with every identity unchanged.

**The baseline is kept.** Every figure is a ratio against `892470b`. The
historical figures are recorded with their runs in the register: TD-109's
baseline, then each speed-up from TD-110 onwards with its delta.

The side-by-side readings on hosted Linux before M11's last optimisations, at
`c6b16a4` (benchmarks run 47675179138), under 3.12, 3.13 and 3.14:

| Path | 3.12 | 3.13 | 3.14 |
| --- | --- | --- | --- |
| pipeline | 1.50 | 1.52 | 1.47 |
| backtest | 1.47 | 1.47 | 1.46 |
| replay | 1.46 | 1.47 | 1.46 |
| marks | 1.63 | 1.59 | 1.67 |
| digest (reported separately) | 2.17 | 2.22 | 2.61 |

M11's close record states the figures M11 ends at. v4.4.0 starts from those.

**Runner variance.** Two runs whose libraries differed only by changes measured
within noise on the fill paths (`0a0906f`, `c6b16a4`) read a backtest under
3.14 at 1.34 and 1.46 times. A target is met with margin, or it is not reliably
met.

## Where v4.4.0 stands (2026-12-20)

**Not met.** The spine set side by side with M11's start (`892470b`) on hosted
Linux, benchmarks run 50582395378 at `92a1d03`:

| Path | 3.12 | 3.13 | 3.14 |
| --- | --- | --- | --- |
| pipeline | 1.699 | 1.599 | 1.557 |
| backtest | 1.667 | 1.624 | 1.554 |
| replay | 1.664 | 1.602 | 1.553 |
| marks | 1.802 | 1.772 | 1.672 |
| digest (reported separately) | 2.256 | 2.207 | 2.513 |

v4.3.0's last run (50501844139, `9bc5e55`) read 1.611 to 1.802; the difference
is the runner's. At `af234f4` (run 50641869873), whose run paths are the
candidate's, the paths read 1.565 to 1.782: 3.12's pipeline, backtest, replay
and marks 1.633, 1.587, 1.565 and 1.756; 3.13's 1.647, 1.676, 1.616 and 1.778;
3.14's 1.577, 1.570, 1.577 and 1.782. On the reference machine, paired and
alternating, v4.4's changes against v4.3.0 read within 0.3% on every path
(pipeline 173.6 microseconds a record against 173.6, backtest 181.9 against
181.9, replay 187.5 against 187.8, marks 46.4 against 46.3), and their peak
traced allocation is unchanged but for +0.6% on backtest and replay.

**The gap.** The weakest cell, 3.14's replay at 1.553, needs about 22% of a
record removed to reach 2.00, more for the margin a runner's variance asks
(up to 8% between runs). With the collector paused as the benchmark pauses it,
a backtest's profile is flat: builtins 18.7% and the persistent map 8.6%, then
no module above 4.2%.

**The options, for the owner's decision** (programme decision D-13):

1. The local rewrites below, each identity-preserving: priced at about 5 to
   10% together. Not enough alone.
2. The transient step (structural item 1 with items 2 and 3): what remains
   that is large enough. It rewrites the step every path runs through and the
   engines' transition contracts, reopens ADR-0030's frozen step and AC-07's
   state budget, and must prove every identity unchanged: a programme of its
   own, not a release's last stage.
3. Compiled extensions stay excluded (PC-09; measured at M11 below).

**The owner's decision (D-14, 2026-12-20).** FUT-054 stays open, unchanged,
until all four paths reach 2.00 times in every required hosted cell. A focused
pure-Python structural programme pursues it, in priority order:

1. transient per-record working state, published immutable at the record
   boundary;
2. single-pass report processing across OMS, portfolio, allocation and risk;
3. incremental risk exposure and margin, reconciled against full
   recomputation;
4. cheaper derived valuation and snapshots, with identical observable
   semantics;
5. per-run precomputed dispatch plans;
6. allocation, OMS and persistent-container work that measurements support.

Columnar books, batched events and wider engines each need their own ADR and
evidence before adoption. The programme works on its own branch and leaves the
v4.4.0 candidate as it is; a separate owner-review point precedes any change
that affects a frozen architecture or a persistence contract.

## D-14: the structural programme

The owner's D-14 (2026-12-20) keeps FUT-054 open, unchanged, and authorizes a
focused pure-Python structural programme to pursue it. It works on its own
branch, `work/fut-054-structural`, cut from the v4.4.0 candidate's final head
(`76c1392`), which it does not modify.

**Stages.**

1. *Measure.* The predecessor (the candidate's head) and M11's start, on the
   reference machine and in the authoritative hosted cells; each path profiled
   with the collector paused, as the benchmark pauses it.
2. *Local, identity-preserving rewrites* -- nothing a frozen boundary or a
   persisted contract states. Each is measured against its predecessor and kept
   only for a meaningful, repeatable improvement on the paths it targets.
3. *Structural changes* -- the transient step (per-record working state
   published immutable at the record boundary), single-pass report processing
   and incremental risk. Each has its ADR, its invariants and an isolated
   prototype with its equivalence and benchmark evidence, and comes to the
   owner for review before it is adopted: the transient step rewrites the step
   ADR-0030 froze.

**Method, for every change.** Its predecessor and M11's start side by side;
its invariants and observable behaviour stated; every `result_id`,
`configuration_id`, `manifest_id` and digest unchanged, deterministic replay
and exact accounting kept, the public API unchanged; the focused tests, the
whole suite, the mutation catalogue, the stress programme and the recovery
tests; the reference machine and then the authoritative hosted cells, per path
and per interpreter, with peak traced memory; and a record of the result,
including what was rejected and why. No workload, limit or measurement is
changed, and no figure is averaged over paths or interpreters.

**Where it starts** (2026-12-20, the reference machine, CPython 3.12.4, on
mains power, side by side with M11's start at `76c1392`): pipeline 301.6 against
171.7 microseconds a record (1.756), backtest 291.6 against 179.5 (1.624),
replay 299.1 against 185.3 (1.614), marks 84.0 against 45.8 (1.835). Reaching
2.00 here takes 12.2, 18.8, 19.3 and 8.3% of a record; the weakest hosted cell,
3.12's replay at 1.565, takes about 22%, and about 25% with margin.

**What a record costs** (the backtest, a fill on every record). 1,440 calls a
record, 668 to Python functions and 772 to builtins. Timed alone, uninstrumented:
`evolve` of the pipeline state 376 to 440 ns, 21.5 a record; a persistent map
write 259 to 329 ns, 22 a record; a read 89 to 98 ns, 45 a record; a log's
append 245 ns, 23.5 a record; the accounting context's switch 335 ns, 7 a
record; an identifier 229 ns, 22 a record; an identified event's construction
167 to 235 ns, about 22 a record. The identifiers and events identity fixes
cost about 12 to 15 microseconds a record; the intermediate states nothing but
the next transition reads, about 25; the rest is the work itself.

**The projection, and the owner-review point.** ADR-0081 (proposed) sets out
the transient step -- its read rule, its invariants and how it would be proved
-- and projects D-14's items together at 12 to 20% of a backtest's record: the
weakest hosted cell from about 1.57 to about 1.78 to 1.96, short of 2.00. The
transient step rewrites the step ADR-0030 froze, so the programme stops there
for the owner's decision, before any prototype is adopted.

**The prototype** (2026-12-21, at the owner's request; ADR-0081, *The
prototype*). The pipeline-level working copy (`d657925`): its eight tests
of the owner's four requirements pass, but the whole suite does not (17,069
passed, 11 failed) -- the publication's class assignment raises an audit event
every record, and refusal paths that roll back to the state they started from
find the in-place copy already changed. Measured at nothing -- every path within
the noise of a machine on battery, the untouched digest moving as much -- and
reverted, rejected on both counts. The OMS's
bookkeeping for an order filled in the step that placed it, bounded by an
experiment that leaves these workloads' states and identities unchanged:
pipeline 2.1%, backtest 2.8%, replay 2.9%, marks 1.4% (digest 0.1%), a correct
fusion's ceiling about 3.5 to 4.5%. The transient step in full at most about 7
to 8%; with D-14's other items about 10 to 11%, the weakest hosted cell to
about 1.75. FUT-054 stays open, out of this programme's reach.

**The owner's decision closing D-14 (D-15, 2026-12-21).**

| Item | Disposition |
| --- | --- |
| The transient-step prototype | Rejected for adoption; its commit (`d657925`) and revert (`6dd1550`) kept as evidence |
| The pipeline-level working copy | Reverted; the in-place working-copy design is not to be reimplemented |
| The OMS fusion | Not authorized under D-14, v4.4 or v4.5 (below) |
| D-14's other local optimizations | Not implemented merely to accumulate marginal gains |
| The identifier and event bookkeeping | Research and architecture proposals only; any implementation a separate major-version proposal, on the owner's explicit approval |
| FUT-054 | Not met; open |

What is implemented, validated and adopted from D-14: nothing in the library.
What was built and rejected: the transient step's pipeline-level working copy
(prototyped, eleven failures in the whole suite, no measurable gain,
reverted). What was measured and not implemented: the OMS fusion, and the
other items above, from their measured costs. The 10 to 11% across every
opportunity D-14 authorized is an **estimate, not a benchmark result**, against
about 22 to 25% needed for 2.00 with margin.

**A rejected implementation option: the OMS fusion.** *Measured potential:* an
order filled in the step that placed it is written to the OMS's active set and
working index and removed again within the step; an experiment that skipped
those writes, leaving these workloads' final states and identities unchanged,
read pipeline 2.1%, backtest 2.8%, replay 2.9% and marks 1.4% faster (the
digest, which runs no step, 0.1%). A correct fusion -- the accepted order's
store deferred to its fill, the book's replace and one OMS state saved -- would
reach at most about 3.5 to 4.5%. *Why it is not built:* the deferred store
must be correct through every branch between acceptance and fill -- venue
blocks, fill-or-kill orders, partially filled and resting orders,
cancellations and withdrawals, acceptance, fill and rollback -- while keeping
the order book's visibility to every reader and the identity-bearing events
and their order; the owner judged that complexity and risk unjustified by the
ceiling. Not to be implemented under D-14, v4.4 or v4.5.

**Research only, for a future major version.** The remainder lies in the
identity-bearing bookkeeping -- the 22 identifiers and about 22 events a record
mints and persists -- and in the work a record does. Alternative
representations and generation mechanisms, the allocations and repeated work
in them, the deterministic identity and event-ordering requirements, and their
persistence, replay, migration and reproducibility implications may be
researched and proposed. None may be implemented, and no identity semantics,
persisted format or public contract changed, under v4.4 or v4.5.

*Since then (2026-12-26, D-18, W33, ADR-0094):* the owner's mandate brought the
research into v4.4.0, and its five questions were decided together. One
algorithm and one stream a run stay, and no redesign is proposed: what a record
mints is what names its orders, fills and events, and every saved run and filed
result holds those names. Nothing here waits for a later version, and FUT-054 is
retired, not achieved (D-17).

## D-16: the bounded work

The owner's D-16 (2026-12-22) withdrew 2.00 and set a bounded target on the same
paths, cells, workloads, baseline and method: at least 1.70 times M11's start,
1.75 as the stretch, by small local pure-Python changes only. The transient
step, the OMS fusion and any identifier or event redesign stayed prohibited. The
work has its own branch, `work/fut-054-bounded`, cut from D-14's record
(`bd50baa`); the v4.4.0 candidate is untouched.

**What was done.** Eleven changes to the step (`641ff2d` to `1238db0`). None
changes what a record builds; each changes how: a value built by position rather
than by name, a constant named once rather than parsed every record, a question
answered without building a set, a batch read in one pass, a state given its
whole dictionary. A twelfth (`dbb8459`) makes a capture cheaper: a faster step had
pushed its share of the run over PC-07's 15 percent in one hosted cell
(15.59, a failed gate at `edfdc0e`), and the limit was not touched.
`FUT-054-CLOSURE.md` lists each with what it measured alone.

**How each was judged.** By the instructions a record retires on the reference
machine (`proc_pid_rusage`), which repeat within about 0.1%, so a change of half
a percent can be told from noise where the clock cannot; every path, under all
three interpreters. A change was kept only for a repeatable gain with every
identity unchanged. The clock then read all eleven together against `bd50baa`:
13 to 15% less a record on every path under every interpreter. That is more
than the estimates above, which priced the opportunities then located: counting
instructions found others.

**The result.** Side by side with M11's start on hosted Linux:

| Run | Python | pipeline | backtest | replay | marks |
| --- | --- | --- | --- | --- | --- |
| 51075512082 | 3.12 | 2.072 | 2.055 | 2.028 | 2.299 |
| 51075512082 | 3.13 | 1.993 | 1.967 | 1.942 | 2.077 |
| 51075512082 | 3.14 | 1.963 | 1.954 | 1.915 | 2.035 |
| 51075535671 | 3.12 | 2.088 | 2.061 | 2.036 | 2.334 |
| 51075535671 | 3.13 | 2.075 | 2.030 | 2.036 | 2.331 |
| 51075535671 | 3.14 | 1.864 | 1.855 | 1.833 | 1.931 |
| 51086587884 | 3.12 | 2.075 | 1.994 | 1.964 | 2.128 |
| 51086587884 | 3.13 | 2.023 | 2.017 | 2.000 | 2.223 |
| 51086587884 | 3.14 | 1.963 | 1.959 | 1.934 | 2.172 |
| 51086617254 | 3.12 | 2.041 | 2.006 | 1.984 | 2.122 |
| 51086617254 | 3.13 | 2.024 | 2.004 | 1.983 | 2.132 |
| 51086617254 | 3.14 | 1.817 | 1.783 | 1.793 | 2.002 |

The checkpoint `edfdc0e`, with the same run paths, read 1.810 to 2.246 (runs
51061017774 and 51061045275). A capture's series and trace read 6.82 to 11.90
percent of the run after its change, 9.39 to 15.59 at the checkpoint. A
correction came after these runs (V44-F13); the corrected library's own are in
`FUT-054-CLOSURE.md`.

Every reading is above 1.70; every one is above 1.75. **2.00 is not achieved:**
28 of the 48 readings reach 2.00, not every path in every cell as it required.
From 1.783, the lowest reading of all six runs of these run paths, 2.00 would
take another 11% of a record, and more for a margin: one cell's readings have
differed by up to 14%. The small costs found and left are some 5 to 13% by the
profile if every one could be made free, which none can. Past them are the
step's intermediate states and the identifiers and events a run records, and
changing either is the architectural change this objective does not justify.

**The owner's decision closing FUT-054 (D-17, 2026-12-22).** The 2.00 objective
is permanently retired, not achieved, and FUT-054 is closed by that decision.

## After D-16: what the mandate's work cost a record, and what of it was taken back

Not a new objective, and no part of FUT-054, which stays retired (D-17). The mandate of
23 December (D-18) built W20 to W35 on the library D-16 had measured, and each thing a
run may now declare brought a question asked at every record. The final measurements at
`278424e` found a step that cost 3.4 to 4.9% more than at `5430b19`, where D-16's work was
merged into this line, and no single change to blame: about thirty calls a record, one or
two with each feature (V44-F79).

A run that declares none of it is now asked once, before anything is called. Two reads of
an attribute nothing had set went with them: finding one missing raises an error inside the
interpreter, 0.3 to 0.4 microseconds each, once a ledger entry and once an order. No
identity moved. Paired on the reference machine, in rotating order and fresh processes, as
a share of `5430b19`'s time:

| | Python | pipeline | backtest | replay | marks |
| --- | --- | --- | --- | --- | --- |
| At `278424e` | 3.12.4 | 1.044 | 1.046 | 1.045 | 1.034 |
| At `278424e` | 3.14.10 | 1.045 | 1.049 | 1.040 | 1.047 |
| Now | 3.12.4 | 1.009 | 1.011 | 1.011 | 0.999 |
| Now | 3.14.10 | 1.009 | 1.010 | 1.011 | 1.018 |

By the instructions a record retires, the measure D-16's changes were judged by, the four
are within 0.6%. What is left is fields the features declare, written on every record that
carries them.

Side by side with M11's start on hosted Linux, `31a03b6` reads (benchmarks run 52082674755):

| Python | pipeline | backtest | replay | marks | series and trace, at most |
| --- | --- | --- | --- | --- | --- |
| 3.12 | 2.057 | 2.037 | 2.005 | 2.114 | 7.25% |
| 3.13 | 1.841 | 1.807 | 1.815 | 1.929 | 9.64% |
| 3.14 | 1.868 | 1.851 | 1.820 | 1.909 | 10.20% |

Every reading is above D-16's minimum of 1.70 and its stretch of 1.75, and a capture is within
PC-07's 15 percent. 2.00 is not reached: 4 of the 12 readings are above it.

`tests/regression/test_a_run_is_asked_only_about_what_it_declares.py` holds a
plain run to entering none of the twelve functions that answer these questions, so the next
feature's question is seen when it comes.

## Where a record's time goes

The backtest path, with a fill on every record, at `f660d07`. Conditions:

- the reference machine (an Apple M2), CPython 3.12.4, on battery power;
- each stage timed by an instrumenting profiler, with the wrapper's own cost
  taken off each call;
- the instrumented record cost 273 microseconds, against about 200
  uninstrumented (`benchmark_spine_set.measure()` read 199.8 at the same
  commit), so shares matter more than the absolute figures.

| Layer | Own µs a record | What it is |
| --- | ---: | --- |
| Orchestration (the step's glue) | ~83 | `process_market_event` 16.7; `_apply_reports` 10.5; `_route_requests` 8.3; `evolve` 8.4 over 27.5 calls; `RunEngine.advance` 6.7; `_step_result` 5.6; `_apply_report_to_portfolio` 5.3; `_execute_order` 4.3; `_simulate_fill` 3.3; the rest 1 to 3 each |
| Risk | ~32 | `RiskEngine.evaluate` 13.4; `RiskEngine.refresh` 10.7 over 2 calls; `_sync_risk_from_portfolio` 7.8 over 2 calls |
| OMS | ~27 | `_submit_and_accept_order` 16.4; `OMSEngine.fill` 10.6 |
| Allocation | ~24 | `AllocationEngine.allocate` 17.6 for one intent; `record_fill` 3.5; `apply_execution` 2.9 |
| Portfolio | ~24 | `PortfolioEngine.apply_fill` 18.4; `mark_changed` 5.5 |
| Execution | ~19 | `ExecutionEngine.simulate` 11.5; `_canonical_execution` 5.2; `execute` 2.5 |
| Strategy | ~8 | `StrategyEngine.process_event` 7.7 |
| Market | ~3 | `MarketEngine.publish_quote` 2.7 |

**Marks** (a 400-asset book held; most records place no order) cost 79
microseconds a record instrumented:

- `process_market_event`'s own glue: 12.4;
- `PortfolioEngine.mark_changed`: 7.6;
- `RunEngine.advance`: 5.7;
- the strategy: 4.6;
- `_step_result`: 4.6;
- the risk refresh and its sync: 7.0;
- `evolve`: 2.9 over 11.9 calls.

**No single hotspot remains.** Twice needs a quarter of a record's time
removed again, after M11's. That is about 50 microseconds of a backtest's
record on the reference machine. It will not come from local rewrites alone.

## Native compilation, already evaluated (not adopted)

The spike ran on branch `spike/native-compilation`. It was never merged, and
its evaluation is `spike/EVALUATION.md` at `d5163c7`, kept as evidence.

**Cython 3.3.2, compiling the code as written.** It cannot parse PEP 695
generics. Once those were downgraded, the untyped compiled containers were no
faster than CPython 3.12's specialising interpreter: `map.set` went from 336 to
377 ns, and `log.append` from 198 to 183.

**mypyc, with the persistent containers and the OMS ported to native
classes.** Every identity was identical under 3.12, 3.13 and 3.14, and 15,965
tests passed. The 14 failures were structural: introspected signatures, the
certificate, and TD-126/TD-132 on native classes.

Side by side on hosted Linux (run 47677375883), the native build gained over
the pure tree it branched from:

- 4.8 to 9.0% a path under 3.12;
- nothing under 3.13;
- 1.9 to 4.5% under 3.14.

No cell came near twice M11's start.

**Its costs.** Native compilation would bring:

- about 15 platform wheels in place of one;
- a pinned compiler toolchain at build time;
- mutation testing that edits `.py` sources (763 mutants);
- native classes without `__dict__` or a replaceable `__init__`, so TD-126 and
  TD-132 would each need a second implementation;
- harder byte-for-byte reproducible artifacts;
- binary artifacts that are harder to audit.

PC-09 keeps the engine pure Python. Revisiting this is the owner's decision
alone.

## Remaining pure-Python opportunities

These were measured or located during M11 and not yet taken. M11's close
removes those it took.

- **The step's intermediate states.** A record with a fill clones the
  pipeline's sixteen-field state about 13 times, and `evolve` runs 27.5 times
  a record in all. Many of the intermediate states are read by nothing but the
  next transition.
- **Risk twice a record.** `_sync_risk_from_portfolio` and `RiskEngine.refresh`
  run before routing and again after the fill, each re-deriving exposure and
  margin from the marked book.
- **Allocation for one intent.** It costs 17.6 µs:
  - netting, hashing and the budget's prices for a batch of one;
  - `available_global_capital` read twice.
- **`price_refusal`** runs twice a record, once in `RunEngine.advance` and once
  in `process_market_event`.
- **The OMS's submit-and-accept and fill.** `_store`, which keeps the order
  book and its indexes, measured about 15 µs a record instrumented.
- **The portfolio's `apply_fill`.** Its 18.4 µs is exact `Decimal`
  accounting, which stays. How much of it a book without lot relief, margin or
  a second currency needs has not been measured.
- **The step result** (`_step_result`, 5.6 µs) values the book and appends
  the analytics snapshot on every record. The equity curve needs the
  snapshot, so the candidate is a cheaper valuation -- from the totals the
  book already maintains -- not skipping it.
- **The persistent containers** still check membership twice in `add` and
  `discard`, and build single-member sets through the general path.

## Structural execution-engine improvements

Each item below keeps every identity and is measured side by side.

1. **One state per engine per record.** Accumulate a record's changes to each
   engine's state in a working copy that is private to the step. Publish each
   state once at the record's end.
   - States stay immutable values to every reader.
   - Intermediate states are never observed, so none needs building.
   - This needs a rule, written in an ADR, for which reads inside a step see
     the working copy.
2. **One pass over a record's reports.** A fill is applied to the OMS, the
   portfolio, allocation and risk in turn, each walking the report. A single
   dispatch per report would apply all four.
3. **Incremental risk.** Move exposure and margin by the fill's delta, the way
   the position book's totals already move (TD-133), instead of refreshing
   them from the book twice.
4. **Derived views on read.** Snapshots, valuations and trade records could be
   computed when a caller asks, not on every record, where the run's identity
   does not hash them.
5. **Per-run plans.** Compile, once per run, the dispatch that validation,
   accounting and risk decide per call, as TD-110 did for the digest.

## OMS, portfolio, state-transition and orchestration costs

From the breakdown above, for a backtest with a fill on every record:

- **Orchestration (~38%).** The step's glue and its transitions, about 83 of
  ~220 µs of own time. It is the largest single share, and items 1 and 2 above
  target it.
- **OMS (~12%).** `submit_and_accept` and `fill` hold the order's lifecycle
  and its events. Their identity-bearing events must be kept, but their
  construction and indexing are candidates.
- **Portfolio (~11%).** Exact accounting stays. The per-fill context and
  re-valuation can shrink.
- **State transitions.** `evolve` costs 8.4 µs over 27.5 calls. On top of that,
  each engine transition enters the accounting context and builds its event.
  This is the cost item 1 removes.
- **Risk (~14%) and allocation (~11%).** Items 3 and 5 above, and the
  allocation for one intent.

## Possible architectural changes

Each would need its own ADR, and the owner's decision where it reopens:

- the step ADR-0030 froze;
- the execution path's state budget (AC-07: `ExecutionPipelineState` 16
  fields, `RunState` 11);
- a persisted format.

The changes:

- **A transient step.** Mutable working copies inside `process_market_event`,
  with immutable states at its boundary. This is item 1 above made structural.
- **Columnar books.** Many-asset portfolios and marks held as parallel arrays
  of exact values. Marks would then cost per changed asset, not per position
  object.
- **Batched events.** A record's events kept per engine as one tuple rather
  than appended one by one.
- **Fewer, wider engines.** Merge the risk refresh into the portfolio's mark,
  and allocation's glue into routing, where the split is historical rather than
  a boundary.

Compiled extensions stay out unless the owner decides otherwise (PC-09).

## Method

Every change in this backlog is held to the following:

- It is measured side by side with M11's start and with its predecessor
  (`benchmark_spine_set`), on the reference machine and then on hosted Linux.
- It keeps every `result_id`, `configuration_id`, `manifest_id` and digest.
- It keeps the certificate's evidence, the mutation coverage and the
  regression tests, which are never weakened to pass.
- Its delta is recorded with its run.

Local figures never stand in for the authoritative cells.
