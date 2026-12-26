# ADR-0055: Streaming Research Capture -- the Series a Search Needs, and an Identity Retention Cannot Move

## Status

**Accepted** (2026-11-14). It is the capture record the v4.3.0 plan needs before
M3 (plan section K.1, workstream WS-04), the first of the three coordinated
records the plan's experiment architecture rests on: this one captures, ADR-0054
measures, and ADR-0072 (the plan's 0054B) will count. ADR-0053 supplies the
provenance a capture sits beside.

The owner delegated the decision to its milestone on 2026-11-10, and this record
is that decision (`docs/work/v4.3.0`, TD-15). It applies the plan's design with
one departure, recorded below: the captured series is kept at full precision,
as ADR-0058 requires, not rounded as section K.1's text, written before
ADR-0058, proposed. It reverses no accepted ADR. `BacktestEngine.run` keeps its
four overloads, its signature and its return types.

---

# Context

A search over backtests needs, from every trial, one thing: the trial's returns
over a grid of instants the other trials share. ADR-0054's statistics take
exactly that, a `TrialMatrix`. Today the only way to get it is to finish each run
with full history, compile its analytics and read `period_returns` back, and four
facts make that the wrong way for a search of thousands of trials:

- **Retention trims the equity curve.** `RetentionPolicy.results` bounds fills,
  trades, trade records, equity points and ledger transactions together
  (`runtime/retention.py`). A run that keeps memory bounded cannot produce its
  own return series.
- **Identity costs most of a full-history run.** `digest_run` captures and
  serializes the whole record. Measured at the plan's scale probe, that is 62 to
  69 percent of the run's own time.
- **Retention changes `result_id`.** `result_id` is the digest of the record
  kept, so the same economic history under two retentions has two identities
  (`19193c...` against `c0e69b...` at 2,000 records). Nothing identifies the
  history itself.
- **Nothing observes a run.** `runtime/run.py` and `backtesting/engine.py` drive
  a run to its end and hand back the result. There is no point at which a
  caller sees each step.

# Decision

## 1. A captured run is a separate function, beside `run`

`alphalab.backtesting.capture.run_captured(config, dataset, strategy_state,
context_factory, observations=(), *, capture, schedule=..., execution=...,
queue=...)` drives a run exactly as `BacktestEngine.run` does and returns
`Captured[R]`: the result `run` would have returned, and a `CaptureRecord`.

It is a function of its own, not a flag on `run` and not a change to `run`'s
return type -- ADR-0053's principle (R53-3) for anything a run may produce
beside its record. Both drive one private step loop, so a captured run and an
uncaptured one take every step identically. The certificate's DET and REP
evidence, the frozen v4.2.1 replays and the pinned identities hold `run` to what
it did. A captured run's result is the result an uncaptured run of the same
inputs returns, equal field for field, with the same `result_id`. Capture draws
no identifier (AC-05).

A paused replay is not captured in v4.3: a capture's state would have to travel
in the replay's snapshot, and a capture is wanted of the end-to-end runs a
search makes. **Settled in v4.4 (FUT-049):** `run_captured_replay` and
`resume_captured_replay` capture a replay that pauses; the replay checkpoint's
schema 4 carries the capture's state, and the resumed replay ends with the
record of the replay that never paused.

## 2. Every choice an extractor makes is stated (AC-12)

`CaptureSpec(extractor, trace)` has no defaults. The **extractor** turns a run's
equity into the series a statistic reads, and each of its choices changes the
series:

| Choice | Members | What it decides |
| --- | --- | --- |
| `grid` | `EVERY_INSTANT`; `FixedInterval(seconds, origin)` | Which instants the series is read at: each instant's last equity point, as analytics reads them, or the last point at or before each grid instant |
| `costs` | `NET`; `GROSS` | Whether commissions and fees stay in the equity, or are added back, converted at the step's rates |
| `cash_flows` | `INCLUDED`; `EXCLUDED` | Whether dividends, interest, fees, funding and other booked flows are part of a period's return (total return), or are removed from it (price return) |
| `currency` | a currency code | The currency the series is in: the run's base currency, or, since v4.4, one whose rates the extractor states (ADR-0082) |
| `insolvency` | `REFUSE`; `TRUNCATE` | Whether equity at or below zero refuses the capture, or ends the series at the last solvent instant, the record saying so |

A return between two grid instants is `(E_t - E_s) / E_s` in `Decimal` under
`ACCOUNTING_CONTEXT`, converted to `float` once: analytics' own arithmetic. An
`EVERY_INSTANT`, `NET`, `INCLUDED` series is therefore `period_returns` of the
same run with full history, value for value. M3's exit gate holds exactly that.

The **trace** is on or off, as the caller says.

## 3. What a capture records

`CaptureRecord` holds:

- `extractor_id`: SHA-256 of the extractor's canonical key, under the scheme
  `alphalab.capture.extractor.v1`. Two captures are comparable only under the
  same extractor;
- the series: its instants, and its returns at full precision;
- `series_id`: SHA-256 of the series' canonical text;
- `trace_id`, when the trace is on (section 4);
- counts: steps taken, and the entries the trace covered;
- whether the series was truncated at insolvency, and where.

The returns are class 2 under ADR-0058: exact `Decimal` arithmetic, converted
once by a correctly rounded operation. So `series_id` may enter an identity, and
ADR-0072's trial records will cite it.

## 4. A trace that identifies the economic history, whatever was retained

`trace_id` is an incremental SHA-256 chain. It starts from the scheme
`alphalab.capture.trace.v1` and the run's `configuration_id`. After each step it
absorbs the canonical serialization of what that step added to the run's
economic logs, in a fixed order:

1. the fills;
2. the ledger's transactions;
3. the OMS's order events;
4. the equity points.

What a step added is read as the difference between each log's total ever
appended -- its length plus what retention dropped
(`AppendOnlyLog.dropped`) -- before and after the step. Retention trims between
records and drops the oldest entries, so a step's own entries are still there
when it returns. The trace is therefore the same under every retention.

If one step adds more entries than a log's bound keeps, the oldest of them are
gone, and the capture refuses rather than chain a partial step: the bound is
then smaller than one step's output, and the caller raises it.

The trace hashes per-step deltas, never the whole record, so its cost grows with
what the run did, not with what it kept. Its budget is 10 percent of the run's
time, measured at M3's acceptance by `benchmarks/benchmark_capture.py` against
`digest_run`'s 62 to 69 percent.

## 5. Retention and identity, each with one meaning

- `result_id` keeps its meaning: the digest of the record kept (AC-06). It
  still differs across retentions, because the records do.
- `trace_id` identifies the economic history, and is equal across retentions.
- `series_id` identifies what a statistic reads.
- `RetentionPolicy` gains `keep_equity: bool = False`. When true, the `results`
  bound no longer trims the equity points, so a bounded run keeps its whole
  equity curve and compiles full analytics. It is written into a snapshot only
  when true, so every snapshot and identity made before stays byte for byte as
  it was.

## 6. Captures meet the statistics before any ledger exists

`alphalab.lifecycle.selection` (M3, plan section K.2) holds the bridge.
`trial_matrix_from_captures(captures, *, labels)` builds ADR-0054's
`TrialMatrix` from captures that share one extractor and one grid, and refuses
any that do not. `assess_captures` runs the selection statistics over it. The
statistics are never disconnected from AlphaLab's own backtests, and never wait
for ADR-0072's ledger.

# Settled at implementation (2026-11-15)

Implementing this record settled five points it left open or stated wrongly.
None moves an identity made before; each is held by a test
(`tests/integration/test_streaming_capture.py`).

1. **The trace starts from the configuration kept whole.** Section 4 started the
   chain from the run's `configuration_id`. That identity covers the retention
   policy, which is part of the pipeline's configuration, so a chain started
   from it could not be the same under two retentions, as section 5 requires.
   The chain starts instead from the `configuration_id` of the same
   configuration with its retention policy set aside: the identity the run has
   when it keeps everything, which every retention of it shares. The record's
   `configuration_id` is the run's own, as `digest_run` derives it. The run's
   seed is not configuration, but the identifiers it draws name the fills and
   orders, so a reseeded run has another trace.
2. **A booking meets its point by operation.** The step loop tells the capture
   the state after every operation it performs: each schedule entry and each
   slice the cursor closes, the record's slice close, the record, and the
   algorithms' work. Every operation books what it books before the equity
   point it records. So what an operation booked shows in its own last point,
   or, when it recorded none (an algorithm's child fills, a funding), in the
   next point the run records. A run in which one operation recorded equity at
   two instants would refuse a GROSS or EXCLUDED capture rather than place a
   booking wrongly.
3. **GROSS and EXCLUDED, exactly.**
   * GROSS adds back, at each point, the commission paid that the point's own
     valuation reports: `commission_paid` converted at the rates the point was
     valued at. A fill's commission is its commission, fees and tax, which
     reach the portfolio as one debit. The spread, slippage and impact in the
     fill price stay.
   * EXCLUDED removes the cash flows the portfolio booked (`CashFlowBooked`:
     dividends, interest, fees, funding) and the cash deposited or withdrawn
     (`CashDeposited`, `CashWithdrawn`), converted at the rates of the period's
     closing point. A conversion's two legs move no value in or out, and are
     not removed.

   Each is held to a counterfactual run, exactly: GROSS to the same run paying
   no commission, EXCLUDED to the same run with no flows.
4. **TRUNCATE keeps the wipe-out.** The series ends at the first grid instant
   whose equity is at or below zero, and its last return is the one into that
   instant, whose base was solvent: a series truncated before its loss would
   hide it.
5. **The trace reads each step once**, from the state the step ended in, so a
   bound smaller than one step's output is what is refused (section 4). The
   series reads after every operation.
6. **The links are computed in batches** (2026-11-16, PC-07). The trace takes
   each step's entries when the step ends, and computes their links 64 steps at
   a time: one link per step, in step order, the same bytes as before.
   * **Why batches.** A link computed between two of the run's steps ran on
     code and data the step had just pushed out of the processor's caches.
     Batched, the trace costs about a third less, and more than 64 steps gain
     nothing measurable.
   * **Bounded memory.** A batch holds references to entries its steps already
     read, so retention bounds a run as before.
   * **Errors keep their order.** A step the trace cannot write still fails the
     capture before anything the run did after it: when the run fails,
     `run_captured` chains what the trace took before re-raising.
   * **Held by tests.** `tests/unit/backtesting/test_capture_writer.py` holds a
     batched chain to the chain computed step by step, across batch boundaries,
     and the writer to `serialize` for every kind of value.
7. **The steps are read in batches** (2026-12-14, TD-154). The capture takes
   the state each operation leaves, and the end of each step, and reads them 64
   steps at a time, in the order the loop handed them over; the run's
   initialization is read at once.
   * **Why it is exact.** Every state the loop hands over is immutable: frozen
     records over persistent maps and append-only logs, whose older views never
     change because their buffers are only ever appended to, and retention
     copies rather than truncates. A state read 64 steps later holds what it
     held when it was handed over, so the batch decides when the reading is
     done, never what is read: every series, trace and count is the one a
     step-by-step reading gives.
   * **Why batches.** Read between two of the run's steps, the series and the
     trace's reading ran on caches the step had filled with its own code and
     data, as the links did (point 6). At a trade on every eighth record a
     hosted runner read series and trace at 16.33 percent against PC-07's 15
     (benchmarks run 49118699511, CPython 3.13), where the reference machine
     read 12.65 to 13.30 on the same code. Read in batches, the reference
     machine reads 9.1 to 9.5 percent there under CPython 3.13, where it read
     13.0 to 13.1 paired with them, and the series alone 2.6 to 2.7 where it
     read 5.5 to 5.6.
   * **Errors keep their order.** A read that fails chains what the trace took
     before it first, and a batch is taken out before it is read, so a refusal
     fails the capture once, after any step the trace cannot write before it,
     and before anything the run did after it. What changes is when a refusal
     surfaces: at the end of the batch it falls in, so a refused capture's run
     takes up to 63 more steps -- and calls its strategies' hooks for them --
     before the capture refuses. A refused capture returns no result, so
     nothing a caller receives differs; a capture the run's configuration
     refuses (its currency, a configuration with no deterministic form) is
     still refused before any record.
   * **Bounded memory.** A batch holds the states of at most 64 steps, so
     retention bounds a run as before, 64 steps later.
   * **Held by tests.** `tests/regression/test_capture_reads_in_batches_td154.py`
     holds every record to a step-by-step reading across batch boundaries under
     every extractor option, a refusal to the one read step by step, the
     errors' order, the initialization read at once and the batch's bound.

# Departures from the plan's text, and why

- **The series is kept at full precision** (plan K.1, item 4, proposed a series
  "rounded per H.1 for identity"). ADR-0058 (plan change PC-02) replaced H.1's
  rounding: a value enters an identity at full precision when it is class 1 or
  2, and the returns are class 2.
- **The trace costs more than the plan's 10 percent** (plan change PC-07,
  approved by the owner on 2026-11-15).
  `benchmarks/benchmark_capture.py` measures the capture at four trade
  densities on a strategy that does no work of its own, the case where every
  ratio is largest. The series costs 1 to 4 percent of the run, inside the
  plan's budget. The trace adds a fixed cost per step: the canonical
  serialization of what the step added, an equity point at the least, and one
  link. Together they cost 12.6 to 14.4 percent, where `digest_run` costs 76 to
  105 percent. Narrowing what the trace covers would not reach 10 percent
  either. With a trade on every eighth record it costs 12.2 percent without the
  order events, and 11.4 percent without the equity points: most of its cost is
  the work it does every step, whatever the step added. Unlike PC-06, no design
  meets the budget, so the trace keeps what this record covers. The owner
  approved the limits: the series at most 10 percent, and series and trace
  together at most 15, a ceiling and not a target. A combined result above 15
  percent is a failed performance gate, taken to the owner for a new decision.
  The trace's coverage is never narrowed to meet a budget, and optimisation
  continues wherever it costs nothing in correctness. The plan's 10 percent
  stays the record of what was targeted, and the benchmark enforces both limits.
  After the approval, two output-identical changes to the trace's writer
  brought series and trace to 12.1 to 13.3 percent, the series to 1.3 to 3.5.
  At M5's checkpoint a hosted runner read 15.0 percent at one density (CPython
  3.12, Ubuntu), a failed gate taken to the owner. A third output-identical
  change at M6 -- one lookup by a value's exact type, one template per record --
  brought series and trace to 10.9 to 12.8 percent on the reference machine,
  the pinned identities unchanged.
  * **The owner approved that third change** on 2026-11-16 (`466d350`, amended
    as `ce20731` with its certificate corrected). The approval left both limits
    unchanged. It approved the change, not the gate: only a hosted measurement
    within the limits passes the gate.
  * **Hosted runners failed it.** In benchmarks run 43788977726 (Ubuntu,
    `ce20731`), series and trace read 11.9 to 16.8 percent on CPython 3.12.
    That is 16.8 at a trade on every eighth record: over the ceiling, a failed
    gate. They read 10.8 to 13.1 percent on 3.13 and 10.7 to 14.7 on 3.14.
  * **A fourth change followed.** Under the approval's instruction to optimise
    further without changing a byte, the chain is now computed in batches
    (settled point 6). On the reference machine series and trace cost 7.6 to
    8.9 percent.
  * **Hosted Linux passed it.** In benchmarks run 43794814136 (`61b4793`)
    series and trace read 7.0 to 10.5 percent on Linux under CPython 3.12, 3.13
    and 3.14.
  * **Hosted macOS failed it, on figures that cannot all be true.** That
    workflow then ran on macOS for the first time (TD-33). Two macOS cells read
    over the ceiling, at 15.5, 22.2 and 25.3 percent, beside a series alone
    dearer than series and trace and a capture cheaper than none. These are
    recorded as failed gates.
  * **The measurement changed, not the limits.** The capture benchmark now keeps
    the fastest of nine interleaved samples, not three (TD-35). The limits, the
    workload and what the trace covers are unchanged.
  * **Paired ratios, and a measurement that proves nothing fails.** Nine
    samples did not settle hosted macOS (benchmarks run 43818953549):
    * 3.12 read 16.8 percent at one density, a failed gate;
    * 3.14 read series and trace at -6.7 percent;
    * 3.13 read -7.9, and the verdict then passed it.

    The benchmark now judges the median of each round's paired ratios. A figure
    that contradicts another fails as inconsistent (TD-36).
  * **Where PC-07 is judged** (the owner's decision, 2026-11-16, TD-39).
    * **Hosted Linux is authoritative.** Linux x86-64 under CPython 3.12, 3.13
      and 3.14, by the paired median, on unrounded figures. A figure over 10
      percent for the series, or over 15 for series and trace, fails.
    * **The reference machine monitors.** A fixed, documented machine, an
      Apple M2 under CPython 3.12.4, watches for regressions. It never stands
      in for a failed Linux gate.
    * **Hosted macOS is diagnostic.** It stays in the functional CI matrix. Its
      timing is diagnostic: printed, with an unreliable figure named so and
      never counted a pass.
    * **Why Linux.** Hosted Linux has read consistently on every run, each
      round within about two points. Hosted macOS read figures that cannot all
      be true under every estimator, with rounds varying by 30 to 90 percent.
  * **PC-07 passed.** In benchmarks run 43821336553 (`3a95cef`) every Linux
    cell passed. Series and trace read 7.41 to 9.92 percent, and the series
    alone 1.29 to 4.55.
  * **M11's speed-ups narrowed the margin.** The capture's cost is a fixed
    amount of work per step, so a faster run raises its share. Hosted Linux
    failed PC-07 at `0299dd9` (3.12, 16.23 percent) and at `a9ea9f0` (3.13,
    16.33 percent, benchmarks run 49118699511), each time at a trade on every
    eighth record. TD-143 made the writing cheaper after the first. After the
    second, a paired comparison on the reference machine read `a9ea9f0` at
    12.65 to 12.96 percent there against 12.80 to 13.30 for `44eaada`, whose
    hosted runs had passed: the code had not grown dearer, the runner read high
    on a thin margin. Reading the steps in batches (settled point 7, TD-154)
    brought it to 9.1 to 9.5 percent, and every density to 8.73 to 10.15
    percent under CPython 3.12 and 9.03 to 10.31 under 3.13. The limits are
    unchanged.
  * **v4.4's faster step narrowed it again** (FUT-054, the owner's D-16). The
    bounded work made a record about 14 percent cheaper and left the capture's
    cost where it was. Hosted Linux failed PC-07 at `edfdc0e`: 15.59 percent
    under CPython 3.14, at a trade on every record (benchmarks run
    51061017774). The other 23 readings of two runs were 9.39 to 14.81. The
    capture was made cheaper again, every byte the same: each kind of record is
    written by one function built from its field names, an order's id from the
    text it already keeps, a step's four lists in one write, and a log's one
    new entry is read without a slice. On the reference machine series and
    trace went from 10.19 to 11.88 percent of the run to 7.18 to 9.11, under
    CPython 3.12, 3.13 and 3.14; building the functions adds about a
    millisecond, once, to a process's first capture. Hosted Linux then read
    6.82 to 11.90 percent over the 48 readings of four runs, and the series
    alone 0.34 to 5.34 (51075512082, 51075535671, 51086587884 and 51086617254,
    at `0f60186` and `98a962f`). The limits, and what the trace covers, are
    unchanged. `tests/regression/test_capture_text_fut054.py` holds the text to
    `serialize` for every kind of entry, whatever a field declares and whatever
    it holds.
  * **Profiled again in v4.4 (LIM-013, W28).** Writing each step's entries is
    most of what a capture adds: 8.0 of 11.7 microseconds at a trade on every
    record, 1.6 of 3.7 at one on every eighth; the links are 1.1 and 0.5, and
    the series 1.2. Whether a record's plain fields hold what they declare is now
    asked once a record, not once a field, and the capture adds 5 to 6 percent
    less, every byte the same, under each interpreter. On the reference machine
    series and trace read 6.81 to 7.29 percent under CPython 3.12. Nothing else
    the profile showed was worth its code: the next largest would have saved less
    than a thousandth of a run. The limits, and what the trace covers, are
    unchanged.
- **The grid's third member, a declared calendar's sessions, waited for the
  calendars**, and v4.4 has it (W34): `CalendarSessions(calendar)`. Sessions come
  from ADR-0059's reference packs, which M3 began. A series is read at each session's
  close, at the last point by then, so a day the market is shut is no period where a
  fixed interval reads a zero, a half day closes when it closes, and a change of the
  clocks moves the instant and not the period. The extractor's identity covers the
  sessions themselves. A pack states the dates it holds, and a run beyond them is refused:
  a series that left those sessions out would read as one that had none. The other two
  grids, and every identity made with them, are what they were.

# Compatibility

- `BacktestEngine.run`, its four overloads and every result type are unchanged.
- No `result_id`, `configuration_id`, `manifest_id`, digest or persisted format
  moves. `keep_equity` is written only when it is true.
- New public names only: `run_captured`, `Captured`, `CaptureSpec`, the
  extractor's choices, `CaptureRecord`, `RetentionPolicy.keep_equity` (a
  defaulted field), and the bridge in `lifecycle.selection`.

# Known limitations

**Known limitations**

- **A paused replay is not captured.** (Settled in v4.4, FUT-049: see section 1.)
  Capture covers runs driven end to end,
  which is what a search makes. Capturing a replay that pauses and resumes needs
  the capture's state in the replay's snapshot.
- **A series is in the run's base currency.** (Settled in v4.4, LIM-012: the
  extractor may state the rates a series in another currency is converted at,
  ADR-0082.) Converting a captured series to another currency needs a rate
  source, and the capture chooses none.
- **A trace costs more than the plan's budget.** Since v4.4 series and trace
  together cost 6.8 to 8.2 percent of a run whose strategy does no work of
  its own on the reference machine, and 6.82 to 12.82 on hosted Linux, under
  CPython 3.12, 3.13 and 3.14. The plan budgeted 10 percent, and the owner
  approved 15 (PC-07). The cost is a fixed amount of Python work per step, so
  it is a smaller share of a run whose strategy computes anything, and a larger
  one of a faster run. Hosted runners have read over the ceiling, and each time
  the capture was made cheaper and the limit left alone: up to 16.8 percent
  before the chain was batched, 16.33 before the steps were, and 15.59 before
  v4.4's.

# Consequences

- A new module, `backtesting.capture`, and a bridge in `lifecycle.selection`.
- `RetentionPolicy` gains one defaulted field.
- A search can run every trial with bounded memory, and still be measured over
  returns equal to full history's, with an identity of each trial's economic
  history that retention cannot move.
