# FUT-054: closed by the owner's decision, not achieved

FUT-054 asked for twice the speed of M11's start on every run path. **That was
not achieved.** The owner withdrew the requirement on 2026-12-22 (D-16) and,
the bounded work below done, retired it permanently (D-17). This is its closure
record.

Closed by the owner's decision is not the same as achieved. No record may count
FUT-054 as completed, and none may leave it open.

## The requirement, and why it is retired

**What it asked.** The pipeline, a backtest, its replay and marks, each at least
2.00 times as fast as at M11's start (`892470b`):

- in every authoritative hosted Linux cell, under CPython 3.12, 3.13 and 3.14;
- side by side on one runner with identical workloads, never averaged;
- with every identity unchanged, in pure Python.

It was v4.3.0's original WS-15 objective (GAP-14). The owner moved it to v4.4.0
on 2026-12-06 (PC-09) and kept it open under D-14 and D-15.

**Why it is retired.** Past a dozen small costs, what still stands between the
run paths and 2.00 is no longer local (*What limits a record now*, below). It is
the step's intermediate states, and the identifiers and events every run
records. Removing the first means restructuring the step ADR-0030 froze: the
prototype that tried broke rollback, raised an audit event every record and
gained nothing (ADR-0081, D-15). Changing the second changes what an identity
is, which only a major version may do. The owner does not want major
restructuring, or an open-ended optimization programme, for this objective.

**What was known when it was withdrawn.** The opportunities then on record were
estimated at 10 to 11 percent of a record, against 22 to 25 needed. The bounded
work took off about 14 percent, by changes those estimates had not located, so
the gap left is smaller than the owner was told: it is stated under *What limits
a record now*. The decision to retire the objective was not conditional on the
result.

## The revised target (D-16)

At least **1.70 times** M11's start on each of the four paths in every
authoritative hosted Linux cell; **1.75** as the stretch. The benchmark
(`benchmarks/benchmark_spine_set.py`), its workloads, its baseline and its
side-by-side method are those of the original requirement.

## The result

**The revised minimum is met: every path reads at least 1.70 in every
authoritative cell, in all four hosted runs and in the corrected library's two,
below.** The lowest of the four runs' 48 readings is 1.783 (3.14's backtest) and
the highest 2.334. The 1.75 stretch is met as well, by every reading.

**It is met with the rest of v4.4.0 in the library too.** W20 to W36 were built on
this work, and `31a03b6` reads 1.807 to 2.114 on the same benchmark (run 52082674755,
2026-12-27; `PERFORMANCE_BACKLOG.md`, *After D-16*).

**The original 2.00 is not met.** It asked for every path in every cell. 28 of
the 48 readings reach it: 13 of 16 under 3.12 (1.964 to 2.334), 12 of 16 under
3.13 (1.942 to 2.331) and 3 of 16 under 3.14 (1.783 to 2.172).

| Path | Python | Before | 51075512082 | 51075535671 | 51086587884 | 51086617254 | Lowest |
| --- | --- | --- | --- | --- | --- | --- | --- |
| pipeline | 3.12 | 1.633 | 2.072 | 2.088 | 2.075 | 2.041 | **2.041** |
| pipeline | 3.13 | 1.647 | 1.993 | 2.075 | 2.023 | 2.024 | **1.993** |
| pipeline | 3.14 | 1.577 | 1.963 | 1.864 | 1.963 | 1.817 | **1.817** |
| backtest | 3.12 | 1.587 | 2.055 | 2.061 | 1.994 | 2.006 | **1.994** |
| backtest | 3.13 | 1.676 | 1.967 | 2.030 | 2.017 | 2.004 | **1.967** |
| backtest | 3.14 | 1.570 | 1.954 | 1.855 | 1.959 | 1.783 | **1.783** |
| replay | 3.12 | 1.565 | 2.028 | 2.036 | 1.964 | 1.984 | **1.964** |
| replay | 3.13 | 1.616 | 1.942 | 2.036 | 2.000 | 1.983 | **1.942** |
| replay | 3.14 | 1.577 | 1.915 | 1.833 | 1.934 | 1.793 | **1.793** |
| marks | 3.12 | 1.756 | 2.299 | 2.334 | 2.128 | 2.122 | **2.122** |
| marks | 3.13 | 1.778 | 2.077 | 2.331 | 2.223 | 2.132 | **2.077** |
| marks | 3.14 | 1.782 | 2.035 | 1.931 | 2.172 | 2.002 | **1.931** |

"Before" is the candidate's run paths (`af234f4`, run 50641869873). The four
runs are of one library, byte for byte, at `0f60186` and `98a962f`. One
correction came after them (`489eced`, *Compatibility* below), which costs a
record nothing measurable: its instructions are within 0.2%. Each run times its
tree and M11's start in turn on its own runner. One cell's reading has differed
by up to 18% between runs of the same run paths, so every run is given whole and
none is averaged. At the checkpoint `edfdc0e`, before the capture's change below
and with the same run paths, two runs read 1.810 to 2.246 (51061017774 and
51061045275). The benchmark has not changed either, but for the sentence of its
description that states the objective.

The corrected library has two runs of its own, at `768bc65` (51120534480 and
51120556645):

| Path | 3.12 | 3.13 | 3.14 |
| --- | --- | --- | --- |
| pipeline | 2.060, 1.982 | 2.125, 1.897 | 1.968, 1.981 |
| backtest | 2.030, 1.917 | 2.055, 1.865 | 1.930, 1.949 |
| replay | 2.010, 1.891 | 2.034, 1.855 | 1.927, 1.951 |
| marks | 2.120, 2.085 | 2.253, 1.979 | 2.207, 2.260 |

All 24 of these readings are above 1.75, from 1.855 to 2.260, and 11 reach 2.00.
A fifth run of the library before the correction, at `a0ae962`, read 1.881 to
2.083 (51098494994).

## What was implemented, and what each part measured

### The step

Eleven changes to how the step builds what it builds. Each is its own commit,
and each was measured alone against the one before it, in instructions a record
(pipeline / backtest / replay / marks, percent):

| # | Commit | Change | 3.12 | 3.13 | 3.14 |
| --- | --- | --- | --- | --- | --- |
| 1 | `641ff2d` | A copied state takes its dictionary through the class's own `__dict__` descriptor | -1.4 / -1.0 / -1.2 / -1.9 | -1.3 / -1.5 / -1.2 / -2.1 | -1.6 / -1.6 / -1.5 / -2.3 |
| 2 | `4a0ca59` | An identifier already written is handed out without a call of its own | -0.2 / -0.4 / -0.5 / -0.2 | -0.6 / -0.7 / -0.3 / -0.7 | -0.4 / -0.8 / -0.5 / -0.7 |
| 3 | `bd1ed99` | A persistent map tells its tombstone by identity and looks a key up once | -1.7 / -1.6 / -1.4 / -1.5 | -2.0 / -1.9 / -1.2 / -1.3 | -1.8 / -1.6 / -1.6 / -1.4 |
| 4 | `93814aa` | Events always recorded together are appended together | -0.7 / -0.6 / -0.8 / -0.3 | -0.5 / -0.6 / -1.2 / -0.6 | -0.5 / -0.3 / -0.6 / -0.4 |
| 5 | `dd8f413` | A batch of intents is netted in one pass | -1.0 / -0.8 / -0.6 / -1.1 | -1.4 / -1.2 / -1.3 / -1.4 | -0.9 / -1.0 / -0.9 / -1.3 |
| 6 | `ed3f568` | A value the step builds is built by position, not by keyword | -3.2 / -2.9 / -2.8 / -2.3 | -3.5 / -3.7 / -3.5 / -2.1 | -5.1 / -5.3 / -4.9 / -3.9 |
| 7 | `fa4592d` | A zero is one constant a module, not a literal parsed again (22 a record) | -1.4 / -1.4 / -1.2 / -0.3 | -1.8 / -2.0 / -2.1 / -1.0 | -1.8 / -2.1 / -1.8 / -0.9 |
| 8 | `85e599e` | A one-currency run answers its currency questions without building sets | -0.6 / -0.3 / -0.2 / -0.9 | -0.9 / -0.7 / -0.7 / -1.2 | -1.2 / -1.2 / -1.1 / -1.5 |
| 9 | `591bfb6` | Booking a fill reads the book once | -0.6 / -0.6 / -0.3 / 0.0 | -0.8 / -0.5 / -0.9 / 0.0 | -0.9 / -0.8 / -0.8 / -0.3 |
| 10 | `204223d` | An order's next state is written field by field | -1.2 / -0.9 / -1.0 / 0.0 | -1.3 / -1.1 / -1.1 / -0.6 | -1.5 / -1.6 / -1.4 / -0.5 |
| 11 | `1238db0` | A state is constructed by its dictionary, whole | -3.1 / -2.7 / -2.6 / -3.8 | -2.7 / -2.0 / -2.5 / -3.6 | -1.0 / -0.9 / -0.8 / -1.6 |

A count of instructions barely varies between runs, so it can tell a change of
half a percent from noise where a clock cannot. The clock was read on all eleven
together, against the tree they started from (`bd50baa`), on the reference
machine on mains power, in microseconds a record:

| Python | pipeline | backtest | replay | marks |
| --- | --- | --- | --- | --- |
| 3.12 | 173.9 to 150.0 (-13.7%) | 182.0 to 156.8 (-13.8%) | 188.3 to 162.1 (-13.9%) | 53.9 to 45.9 (-14.8%) |
| 3.13 | 172.6 to 149.6 (-13.3%) | 180.4 to 155.6 (-13.7%) | 186.8 to 160.7 (-14.0%) | 52.8 to 45.8 (-13.3%) |
| 3.14 | 179.5 to 155.6 (-13.3%) | 187.4 to 162.2 (-13.4%) | 193.1 to 167.9 (-13.1%) | 54.4 to 47.4 (-12.9%) |

### The capture, which a faster step made dearer

A capture's series and trace may cost at most 15 percent of the run they
capture (PC-07, judged on hosted Linux). Their cost is a fixed amount of work a
step, so a cheaper step raises its share. With the eleven changes in, at
`edfdc0e`, one of 24 hosted readings was over the limit: 15.59 percent, under
3.14 at a trade on every record (run 51061017774). That is a failed gate. The
limit and what a trace covers were left as they are, and the capture itself was
made cheaper (`dbb8459`), every byte of every trace the same:

- a traced record is written by one function built for its kind from its field
  names, as `evolve` builds a constructor, not by a loop over its fields;
- an order's id is written from the text it already keeps, not from its UUID
  four times a trade;
- a step's four lists are joined in one write;
- a reader that follows a log takes its one new entry without a slice.

Taken back alone, each would have a capture at a trade on every record retire
36, 17, 3 and 3 percent more instructions (3.12). Together, in instructions a
step that series and trace add:

| Python | a trade on every record | on every eighth | on none |
| --- | --- | --- | --- |
| 3.12 | 300 to 189 thousand (-37%) | 85 to 67 thousand (-21%) | 46 to 42 thousand (-10%) |
| 3.13 | 273 to 174 thousand (-36%) | 78 to 63 thousand (-20%) | 43 to 40 thousand (-8%) |
| 3.14 | 266 to 171 thousand (-36%) | 78 to 63 thousand (-19%) | 44 to 40 thousand (-8%) |

On hosted Linux series and trace then read 6.82 to 11.90 percent of the run over
48 readings, where the checkpoint's read 9.39 to 15.59. The corrected library's
two runs read 7.28 to 12.82: higher at the top than those four, and within the
limit.

## What was tried or considered, and not adopted

| Option | Why not |
| --- | --- |
| Identifier text built four digits at a time | Slower |
| Builder functions in place of class calls | Faster under 3.13, slower under 3.14 |
| An `evolve` that tests membership before merging | Slower |
| Constructing a state by assigning its class | Raises an audit event, as the rejected prototype did |
| Merging or removing the accounting context's switches | Could move a figure for a strategy that changes the decimal context |
| Passing over `process_record` to skip a second price check | Breaks a pinned guarantee of the run loop |
| Recording an order identifier's text; keyword calls of functions made positional | About 0.1% each: not worth the code |
| In the capture: a template for each shape of record seen; a lone point framed in its own text | 3% at most, and only on some steps: not worth the code |

The transient step, the OMS fusion and any change to identifiers or events were
outside this work by the owner's decisions (D-15, D-16), and none was attempted.

## What limits a record now

- **Identifiers and events.** About 22 of each a record, persisted and
  hashed into its identities: about 12 to 15 microseconds of a backtest's
  record. Changing them changes identities.
- **Intermediate states.** Each engine's transition builds an immutable state
  that only the next transition reads. Not building them is the transient step.
- **Exact accounting.** `Decimal` arithmetic in a context a strategy cannot
  alter is what makes the accounting exact and a run deterministic.
- **Small local costs.** About a dozen were found and left, each 0.2 to 1.5
  percent of a record by the profile, some 5 to 13 percent in all if every one
  could be made free, which none can: repeated order lookups, a second price
  check, an allocation's two states for one fill. The target was met without
  them, and each is another change to prove for little.

From 1.783, the lowest reading of all nine runs of these run paths, 2.00 would
take another 11% of a record, and more for a margin: one cell's readings have
differed by up to 18%. The small costs left could take the weakest cells closer,
but cannot be counted on to hold every cell there. Past them are only the first
three items, and changing any of those is the architectural change this
objective does not justify.

## What was preserved

- **Identities and results.** The four benchmark workloads' results, states and
  identities were compared with `bd50baa`'s after every change: identical.
  Every pinned identity and digest in the suite holds, a captured run's
  `trace_id` and `series_id` among them, and the payloads v4.2.1 and v4.3.0
  froze read and write back byte for byte.
- **Tests.** All 17,451 tests pass at `768bc65` under `-W error`. Seven files
  were added, which hold each new form to the one it replaced. One existing test
  names a helper the capture's change removed; it now names what replaced it,
  its cases kept. Another gained cases. The records' guards gained this
  closure's status.
- **The certificate.** Every canonical identity and reference value it
  certifies is unchanged; only the digest of the source differs.
- **Immutable state and rollback.** No state is modified after it is built: a
  copy is built whole and then given to its instance. The refusal and rollback
  tests the rejected prototype failed all pass.
- **Mutation.** All 198 mutations of the files this work changed are caught at
  `768bc65`: its own 43 (VF38 to VF80) and 155 earlier ones, the patterns it
  moved re-targeted. Those a pinned digest caught first were replayed without
  the pins, and a test of behaviour catches each.
- **Stress.** All 23 scenarios of the v4.4 stress programme pass at `768bc65`;
  of 30,945 corrupted payloads, none escapes a refusal.
- **Memory.** Peak traced allocation is 1.2 to 2.2% lower on every path under
  every interpreter.
- **Compatibility.** The public API manifest, the package's metadata, the
  examples and the persisted formats are unchanged, and there is still no
  runtime dependency. One change to a public function was found after the runs
  above and taken back (V44-F13). `4a0ca59` and `ed3f568` had `new_id` convert
  the answer of a caller's own identifier source to text; every release since
  v2.2.0 returned the object itself, and a subclass of `str` is within the
  contract. Since `489eced` it does again. The engines, which have always
  recorded that answer's text, mint it in one call of their own, with the code
  measured above. It was in no release and in no other pull request.

## If performance is taken up again

FUT-054 is not reopened. Any future performance work needs a new, separately
justified proposal approved by the owner, with its own identifier, target and
evidence. This record, ADR-0081 and `PERFORMANCE_BACKLOG.md` are what such a
proposal can start from; none of them is a plan.
