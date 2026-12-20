# ADR-0081: The Transient Step and FUT-054's Remaining Gap -- What a Record Costs, What Structural Work Can Remove, and What It Cannot

## Status

**Proposed -- awaiting the owner's review** (2026-12-20), under the owner's
decision D-14 (recorded in `docs/work/v4.4.0/programme.json`). Nothing it
proposes is implemented. D-14 requires an ADR before a frozen architectural
boundary changes and an owner-review point before any change that affects a
frozen architecture or a persistence contract; the transient step rewrites
the step ADR-0030 froze, so this record stops at that point. It changes no
accepted decision until the owner accepts it.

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

# Decision (proposed)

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

---

# What it can buy -- the projection

From the measured costs above, for the backtest path:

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

# Open questions for the owner

1. Whether to proceed with the transient step -- a prototype in an isolated
   workstream, with the equivalence harness and the measurements above, then
   adoption only on proven equivalence and a meaningful, repeatable gain --
   knowing that the projection, with every other item, falls short of 2.00 in
   the weakest cells.
2. Whether the identity-bearing bookkeeping should be reopened, at a major
   version, for the remainder.

---

# Consequences

None until the owner decides: nothing is implemented. If the transient step is
adopted, every path's record cost falls by what the prototype measures, the
step gains a private working-copy form of each engine's transitions beside
their public ones, and ADR-0030's frozen step is amended to name the read rule
above.
