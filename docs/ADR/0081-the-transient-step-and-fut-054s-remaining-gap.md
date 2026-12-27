# ADR-0081: The Transient Step and FUT-054's Remaining Gap -- What a Record Costs, What Structural Work Can Remove, and What It Cannot

## Status

**Rejected for adoption -- the owner's decision D-15** (2026-12-21; proposed
2026-12-20 under D-14, recorded in `docs/work/v4.4.0/programme.json`). The
transient step was prototyped at the owner's request, in isolation, and
rejected: as built it broke the existing step's semantics -- an audit event
every record, and refusal paths that roll back finding the state already
changed -- a correct version would need the copies it exists to avoid, and it
gained nothing measurable. Its commit and revert stay in the history as
evidence. The OMS fusion it measured is not authorized, under D-14, v4.4 or
v4.5. Redesigning identity-bearing identifiers and events is authorized as
research only; any implementation needs a separate major-version proposal and
the owner's explicit approval. Nothing this record proposed is in the library;
the immutable-state and rollback guarantees remain mandatory. Kept for its
measurements, its prototype and its decisions.

FUT-054, which this record calls open as it was then, was closed by the owner
on 2026-12-22 (D-17), its objective not achieved:
`docs/work/v4.4.0/FUT-054-CLOSURE.md`.

---

# Context

**FUT-054 asks each run path at twice M11's start** (`892470b`) in every
authoritative hosted Linux cell under CPython 3.12, 3.13 and 3.14, side by side
on one runner, never averaged, with every identity unchanged. D-14 keeps the
requirement as it is and authorizes a focused pure-Python structural programme
to pursue it, in priority order: transient per-record working state published
immutable at the record boundary; single-pass report processing across OMS,
portfolio, allocation and risk; incremental risk exposure and margin,
reconciled against full recomputation; cheaper derived valuation and
snapshots; per-run precomputed dispatch plans; and allocation, OMS and
persistent-container work that measurements support.

**Where the paths stand.** At the v4.4.0 candidate's run paths (`af234f4`,
benchmarks run 50641869873) the weakest hosted cells read 1.565 (3.12's
replay), 1.570 (3.14's backtest) and 1.577 (3.14's pipeline and replay); marks
read 1.756 to 1.782. On the reference machine (an Apple M2, CPython 3.12.4, on
mains power), side by side at the candidate's head (`76c1392`):

| Path | M11's start (us a record) | Now | Speed-up | Cut to reach 2.00 here |
| --- | ---: | ---: | ---: | ---: |
| pipeline | 301.6 | 171.7 | 1.756 | 12.2% |
| backtest | 291.6 | 179.5 | 1.624 | 18.8% |
| replay | 299.1 | 185.3 | 1.614 | 19.3% |
| marks | 84.0 | 45.8 | 1.835 | 8.3% |

A hosted cell reads below the reference machine on the fill paths, and two
runs of one library have differed by up to 8%: the weakest hosted cell needs
about 22% of a record removed to reach 2.00, and about 25% to reach it with the
margin runner variance asks.

**What M11 already took.** TD-109 to TD-145 removed the measurable local costs:
the persistent containers' writes are amortized appends to a shared versioned
store (TD-113); identifiers are drawn in batches and written as text without a
`UUID` (WS-15); order identifiers cache their hash (PRF-006); every
accounting-context switch that isolation does not need is gone (TD-137,
TD-138); the step's transitions were merged where no reader sees the state
between them (TD-140, TD-145). The profile with the collector paused is flat.

---

# What a record costs

The backtest path with a fill on every record, at `76c1392`, measured three
ways on the reference machine.

**Calls.** Under `cProfile` with the collector paused, a record makes **1,440
calls: 668 to Python functions and 772 to builtins**. The persistent map takes
99 of the Python calls (16.2 writes, 6 deletions, 27 reads, 14 membership
tests and their helpers); `evolve` 21.5; the logs 37.5 (23.5 appends, 5
extensions); identifier minting 46; the accounting context's switch 7.

**Operations, uninstrumented.** Each operation timed alone, the fastest of
seven repeats with the collector paused:

| Operation | Cost | A record | us a record |
| --- | ---: | ---: | ---: |
| `evolve` of the pipeline state | 376 to 440 ns | 21.5 | ~8.6 |
| persistent map write or deletion, on the live view | 259 to 329 ns | 22 | ~6.7 |
| persistent map read or membership test | 89 to 98 ns | 45 | ~4.3 |
| a log's append (5 extensions besides) | 245 ns | 23.5 | ~7.3 |
| the accounting context's switch | 335 ns (a plain call: 19 ns) | 7 | ~2.3 |
| an identifier from a seeded source | 229 ns | 22 | ~5.0 |
| an identified event's construction | 167 to 235 ns | ~22 | ~4.4 |

**What identity fixes, and what it does not.** The identifiers, the events
they name and the order both are minted in are recorded state: every risk
refresh mints an `ExposureUpdated` and a `MarginUpdated`, allocation mints its
start, nettings and requests, and each is persisted and read back byte for
byte (ADR-0030, testing invariant 9). Those -- about 12 to 15 microseconds a
record -- stay whatever the step's structure. The intermediate states between
them do not: about 25 microseconds of `evolve`, map writes and reads, log
objects and context switches build states that nothing but the next
transition reads. The rest of a record, well over half of it, is the work
itself -- exact `Decimal` accounting, validation, the domain objects a fill
produces -- spread over some six hundred Python calls, each of which costs a
frame.

---

# The proposal (rejected for adoption)

## 1. The transient step

`ExecutionPipeline.process_market_event` keeps, for the duration of one
record, a working copy of each engine's state that is private to the step,
and publishes each engine's immutable state once, at the record's end. A
transition inside the step reads and writes the working copy; nothing outside
the step can hold one.

- `ExecutionPipelineState` keeps its sixteen fields (AC-07) and every state a
  caller can observe -- the one a step returns, the one a pause captures, the
  one a strategy's context reads -- is an immutable value, as now.
- Every engine's public transition (`OMSEngine.submit`, `fill`,
  `RiskEngine.refresh`, ...) keeps its signature and its result; the step uses
  private working-copy forms of them.
- Every event is minted as now: the same identifiers, drawn in the same order,
  carrying the same values, appended to the same logs in the same order.
- The stage order ADR-0030 froze -- market, strategy, allocation, risk, OMS,
  execution, portfolio, analytics -- is the order the working copies are
  written in.

**The read rule.** A read inside the step of a state the step has written sees
the working copy, which holds what the immutable state built at that point
would hold; a read of the context a strategy is given, or of anything user
code receives, sees an immutable state published for it. Where user code runs
-- a strategy, a context factory, a sizing model, a fill policy, a cost role
-- the working copies it can reach are published first, so it can observe
nothing an immutable step would not show it.

## 2. With it, D-14's other items

- **Single-pass report processing:** one dispatch per execution report
  applies it to the OMS, the portfolio, allocation and risk, in that order,
  against the working copies.
- **Incremental risk:** the refresh after a fill moves exposure and net asset
  value by the fill's change, minting the same two events; a full
  recomputation remains the reference, run beside the incremental one by the
  tests on every fixture and on randomized books.
- **Cheaper valuation:** the step result's valuation read from the totals the
  position book maintains (TD-133), the same figures.
- **Per-run dispatch plans:** what a run's configuration decides once --
  whether it declares instruments, auctions, venues, settlement, queues --
  compiled at the run's start, as TD-110 did for the digest.
- **Batched events:** each engine's events of a record appended as one
  extension rather than one by one; the log's contents and order unchanged.

## 3. Invariants

1. Every `result_id`, `configuration_id`, `manifest_id` and digest is
   unchanged: the certificate's pins, the frozen v4.2.1 and v4.3.0 payloads
   read and written back byte for byte, and `benchmark_spine_scale`'s
   identities.
2. A seeded run captured, serialized, read back in a separate interpreter,
   restored and resumed produces the payload an uninterrupted run produces,
   byte for byte (ADR-0030, invariant 9).
3. Every state a caller can observe is immutable and equal to the state the
   current step would have produced.
4. Exact accounting is unchanged: every amount is the same `Decimal`, computed
   in the accounting context.
5. No working copy outlives its step or is reachable from a published state.

## 4. How it would be proved

The whole suite and its identity pins unchanged; the mutation catalogue and a
series over the new code; the stress programme and its recovery scenarios; and
an equivalence harness that runs every benchmark workload and the stress
programme's runs through the current step and the transient one, comparing
every published state, event and identity record by record.

The prototype went no further than the whole suite, which it failed (*The
prototype* below): no mutation series or stress run was made over it.

---

# What it can buy -- the projection (before the prototype)

The projection made before the prototype, from the measured costs above, for the
backtest path; *The prototype* above measured it high:

| Item | What it removes | Projected, us a record |
| --- | --- | ---: |
| The transient step | most intermediate `evolve`s (about 17 of 21.5), the map writes and reads of states opened and closed within a record (an order's active entry and working index, a reservation), intermediate engine states, the glue frames between transitions | 12 to 18 |
| Batched events | about fifteen log objects a record | 2 to 3 |
| Single-pass reports | the frames and re-reads between the four report applications (overlapping the above) | 1 to 3 |
| Incremental risk | the post-fill recomputation; its two events stay | 1 to 2 |
| Cheaper valuation | the step result's valuation from the book's totals | 1 to 2 |
| Per-run dispatch plans | per-record checks of what the configuration fixes | 2 to 5 |
| Local work (the price gate once, allocation for one intent, validation) | | 2 to 4 |
| **All of it** | | **21 to 37 (12 to 20%)** |

**The projection is short of the requirement.** 12 to 20% of a record takes
the weakest hosted cell from about 1.57 to about 1.78 to 1.96; 2.00 needs
about 22%, and about 25% with margin. The range is wide because the transient
step's saving depends on how many of the step's six hundred Python calls it
removes, which only a prototype measures. What lies beyond it is the work a
record does and the bookkeeping identity fixes.

---

# The prototype (2026-12-21)

Built on its own branch (`spike/transient-step`, from `1b718e6`), at the
owner's request, under the owner's four requirements: the existing step's
observable semantics unchanged; the caller's immutable state unchanged; the
private working representation never escaping; every published
record-boundary state, and every identity-bearing output, the base's.

**Increment 1 -- the pipeline-level working copy** (`d657925`). The step
makes one private copy of the pipeline state from the published one it is
given; `evolve` changes that copy in place (a transient class: a subclass
adding nothing, registered beside `clonable`); the step publishes it -- an
`ExecutionPipelineState` again, never changed after -- before its result
leaves. Each requirement is a test
(`tests/regression/test_transient_step_is_unobservable.py`, in that commit):
sixty records with liquidity-capped fills leaving remainders working, each
record's published state serialized and compared with the same code's with
the in-place changes turned off, every record shown to have gone through a
working copy; a backtest's `result_id` and final state; a paused replay's
checkpoint, fresh restore and resume; the caller's state unchanged, field by
field and as serialized; no working copy alive after a run, or after a step
that raised. The equivalence harness's four workloads read as the base's, and
the eight tests pass.

**The whole suite does not** (17,069 passed, 11 failed), and its failures are
the prototype's findings:

- the publication's class assignment raises an `object.__setattr__` audit
  event every record -- observable to any audit hook
  (`test_spine_fill_defaults_td131.py`);
- eight refusal paths -- a refused amendment (five tests), a refused package
  leg, a refused financed exercise, an amend resting in a queue -- attempt a
  change and, refused, return the state they started from, which the in-place
  copy has already changed: an order a refused amendment cancelled stays
  cancelled;
- a test reapplying reports to a state captured mid-step (TD-145) sees the
  first application; and the pin of the clonable classes counts the new one.

The eleven, as the gate at `d657925` reported them:

- `tests/integration/test_financed_delivery.py::test_a_strategys_exercise_beyond_its_initial_margin_is_refused_and_moves_nothing`
- `tests/integration/test_package_intents.py::test_risk_refusing_one_leg_refuses_the_package`
- `tests/integration/test_phase4_interactions.py::test_an_amend_resting_in_a_queue_frees_its_ceiling_and_keeps_its_place`
- `tests/integration/test_strategy_amends.py::test_an_increase_risk_refuses_leaves_the_order_working_as_it_was`
- `tests/integration/test_strategy_amends.py::test_an_increase_the_cash_cannot_pay_keeps_the_order_and_its_reservation`
- `tests/integration/test_strategy_amends.py::test_a_new_price_the_venue_refuses_leaves_the_order_working` (both of its cases, a price grid and a band)
- `tests/integration/test_strategy_amends.py::test_an_increase_beyond_the_ceiling_is_refused_and_the_original_keeps_its_share`
- `tests/regression/test_spine_fill_defaults_td131.py::test_a_run_with_fills_raises_no_audit_event`
- `tests/regression/test_spine_fused_states_td145.py::test_an_order_filled_by_several_reports_takes_the_states_it_took`
- `tests/regression/test_spine_states_cloned_td126.py::test_the_clonable_classes_are_the_execution_path_states`

The revert, `6dd1550`, passed the whole gate: 17,072 tests under `-W error`,
ruff, `mypy .`, the certificate, both registers, the reconciliation and the
mutation catalogue. Its code, tests and certificate are the base's, byte for
byte.

A correct transient step would publish by copying rather than by assigning the
class, and give every speculative path a copy of its own to attempt on: clones
the working copy exists to avoid. The plain fill paths the eight tests and the
harness exercise were not enough; the whole suite was.

*Measured:* nothing. Side by side with the base on the reference machine,
alternating, the fastest of four: every path 0.7 to 1.3% slower, with the
digest -- which no step runs -- 1.1% slower too, so the difference is the
noise of a machine on battery power. After the copy is made a record's step
rebuilds the pipeline state about six times; an in-place change saves about
250 ns of each, and the type check every `evolve` now makes, with attribute
sites seeing two types, takes most of that back. **Reverted** and rejected,
on both counts: it gains nothing, and as built it breaks the existing step's
semantics.

**The engines' bookkeeping -- a speed-of-light bound.** A record's two OMS
transitions spend most of their time in `_store`, which keeps the book and its
indexes; an order filled in the step that placed it is added to the active set
and the working index and removed again. With those writes skipped -- an
experiment, never committed, which leaves these workloads' final states and
identities exactly as they were, the harness checking it -- the paths read:
pipeline 2.1%, backtest 2.8%, replay 2.9% and marks 1.4% faster, the digest
0.1% (the control). A correct fusion -- deferring the accepted order's store to
its fill through every branch between them, the venue's, the kill's, the
rest's, the withdrawal's -- would add the book's replace and one state, for a
ceiling of about 3.5 to 4.5%. Allocation's reservation and contributions,
risk's second refresh, the portfolio's second write and batched events are
read between their writes or mint their events: from their measured costs,
about 1% each.

The equivalence harness (the spine set's four workloads, deterministic, each
reduced to its `result_id` and a digest of its serialized final state) and
this experiment ran from the programme's tooling outside the repository; what
they read is recorded here and in the performance backlog.

**What it measures the programme at -- an estimate, not a benchmark.** The
transient step, pipeline and engines together, at most about 7 to 8% of a
record; with D-14's other items --
the per-record hooks a dispatch plan would skip cost under a microsecond --
about 10 to 11%: the weakest hosted cell from 1.565 to about 1.75. The
projection above (12 to 20%) was high; 2.00 needs about 22%, and 25% with
margin. **FUT-054 is out of the authorized programme's reach.** What it would
take is the identity-bearing bookkeeping itself, and the work a record does.

---

# Alternatives considered

- **Local rewrites alone** (D-13's option a): 5 to 10%. Not enough.
- **Compiled extensions**: measured at M11 at 2 to 9% under 3.12 and nothing
  under 3.13, and excluded by PC-09 and D-14.
- **A C-level hash for `OrderId`**: about 1%, and only by changing a public
  class's base. Rejected.
- **Changing workloads, limits or measurement**: forbidden.
- **The identity-bearing bookkeeping itself** -- an event per transition with
  its own identifier, the per-record snapshot persisted eagerly, per-record
  identifiers drawn from the stream -- is where the remainder lies beyond the
  structural items. Changing it moves identities and persisted formats: a
  decision outside D-14's constraints and the owner's alone, at a major
  version.

---

# The owner's decision (D-15, 2026-12-21)

| Item | Disposition |
| --- | --- |
| The transient-step prototype | Rejected for adoption; its commit (`d657925`) and revert (`6dd1550`) kept as evidence |
| The pipeline-level working copy | Reverted; not to be reimplemented in this design |
| The OMS fusion | Not authorized under D-14, v4.4 or v4.5; its measured potential kept in the performance backlog as a rejected option |
| D-14's other local optimizations | Not implemented merely to accumulate marginal gains |
| The identifier and event bookkeeping | Research and architecture proposals only; any implementation a separate major-version proposal, on the owner's explicit approval |
| FUT-054 | Not met; open |

The owner's reasons: the experiment answered the architectural question it was
built for; the measured ceilings do not justify the execution path's
complexity and risk -- around venue blocks, fill-or-kill orders, partially
filled and resting orders, cancellations and withdrawals, acceptance, fill and
rollback, the order book's visibility and the identity-bearing events; and the
in-place design cannot keep the immutable-state and rollback guarantees, which
remain mandatory. No frozen-state protection is to be bypassed, no rollback
semantics weakened, and no test weakened to make such a design pass.

---

# Consequences

Nothing is adopted: no performance optimization from the transient-step
experiment is in the library, and the step ADR-0030 froze is as it was. FUT-054
is not met and stays open; the latest estimate of every opportunity D-14
authorized -- about 10 to 11% of a record, against about 22 to 25% needed -- is
an estimate, not a benchmark result. The evidence stays: the prototype's commit
and revert, its eleven failures, the revert's passing gate, and the
measurements above. What would close the gap -- the identity-bearing
identifiers and events -- is research for a future major version.

*Since then:* the owner withdrew the 2.00 objective (D-16) and retired it (D-17,
2026-12-22), so FUT-054 is closed by that decision, not achieved
(`docs/work/v4.4.0/FUT-054-CLOSURE.md`). The research was done in v4.4.0 under the
mandate of 2026-12-23, and keeps the identifiers as they are (ADR-0094). The rejection
of the transient step stands.
