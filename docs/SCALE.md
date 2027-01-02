# Scale: what a run costs as it grows

How large one run can grow before its next record costs more, and how fast one
process takes events in: measured, with the commands that measure it again (v4.4,
ledger LIM-006).

Two benchmarks say it:

| Benchmark | What it answers |
|---|---|
| `benchmarks/benchmark_scale_envelope.py` | One run grown along twelve axes: what its next record costs at each size, and the most memory it holds |
| `benchmarks/benchmark_event_rates.py` | One process taking quotes in for up to a thousand strategies: how many a second, how long the slowest takes, and what arriving events wait |

Both are benchmarks **of the library**. Each record is made by the benchmark and handed
to the engine by a call. Nothing here is a feed, a network, a venue, a broker or a
deployment, and none of these figures says what one of those would do. The records are
synthetic and the workloads are the same on every host: a pinned digest holds the quotes
of the second one.

```bash
python benchmarks/benchmark_scale_envelope.py              # about a minute; what CI runs
python benchmarks/benchmark_scale_envelope.py --envelope   # the sizes below; about 20 minutes and 2 GB
python benchmarks/benchmark_scale_envelope.py --axis daily --envelope
python benchmarks/benchmark_event_rates.py                 # seconds; what CI runs
python benchmarks/benchmark_event_rates.py --full          # the figures below; about a minute
```

---

## A run grown along twelve axes

The next record costs what it did at the smallest size, along every axis: at most 3
percent more Python calls, and at most 13 percent more time except in the row marked. The
benchmark fails when either grows past its bound (2.0 times the time, 1.25 times the
calls), at the sizes below and at the smaller ones CI runs.

| Grown in | From | To | Next record, µs | With an order, µs | Bytes for each one more |
|---|---:|---:|---:|---:|---:|
| Assets held, under a limit on each sector | 10,000 | 40,000 | 45 → 46 | 229 → 222 | 6,200 |
| Strategies, each with a budget of its own | 1,000 | 8,000 | 40 → 43 | 191 → 199 | 11,000 |
| Venues, each with its own trading days | 100 | 800 | 44 → 47 | 226 → 233 | 13,000 |
| Records read, histories bounded | 500,000 | 2,000,000 | 30 → 30 | 184 → 183 | 0 |
| Records read, every one and every step kept | 250,000 | 1,000,000 | 24 → 24 | 174 → 173 | 1,700 |
| Orders placed and filled, histories bounded | 100,000 | 1,000,000 | 40 → 41 | 193 → 196 | 230 |
| Orders resting, each in an asset of its own | 1,000 | 8,000 | 33 → 34 | 211 → 210 | 6,500 |
| Names rebalanced daily, filled at the next open | 500 | 4,000 | 41 → 42 | 313 → 340 | 9,800 |
| Trades to settle, in one asset | 4,000 | 16,000 | 47 → 48 | **252 → 314** | 1,500 |
| Names held in two currencies, the rate moving | 1,000 | 8,000 | 72 → 73 | 269 → 273 | 6,200 |
| Names short on margin, on recallable borrow | 1,000 | 8,000 | 72 → 81 | 298 → 312 | 8,400 |
| Orders sent to a venue by a live session | 25,000 | 100,000 | 65 → 61 | 275 → 281 | 840 |

One Apple M2, macOS, CPython 3.12.4, 27 December 2026, at `31a03b6`; CPU time with the
garbage collector paused, the fastest of three stretches. The bytes are what the most memory
held grew by between the two largest sizes. That repeats to within a few megabytes, which is
some 150 bytes an order either way in the last row and less in the rows above it. The largest
run held 1.8 GB: a million records, every one of them and every step kept. A run that bounds
its histories (`RetentionPolicy`) held 65 MB after two million.

**The row marked.** `PortfolioState.unsettled` is a tuple, so a fill copies it: about 5
nanoseconds for each trade already waiting to settle. Its calls do not grow.

**On the way there** a record cost up to half as much again at the largest size as at the
smallest. That figure has in it what a run does once in a while and the table leaves out
-- closed orders written into bytes, a map compacted, the collector's passes -- and the
first time each name or strategy is met. The benchmark prints it beside each reading.

---

## What still grows, and why

Three things cost what they look at, by what they are:

- **Orders resting in the asset a record is for.** Each is given its turn at the market,
  so a record of an asset with 200 of a run's own resting orders makes 3.7 times the
  calls of one with 50. Orders resting in *other* assets cost it nothing.
- **A declared margin model** (`ScenarioMargin`, `PerPositionMargin`, or a caller's) is
  given every position on margin, for each order it judges and each record: offsets
  between them are what it is for. Plain `MarginTerms` are kept as sums, as the table
  shows.
- **Deals under an FX margin agreement** are each marked at each record.

And three grow with what a run keeps:

- **Every order it placed**, since a venue may report on any of them late or twice: a
  few hundred bytes each, once closed, in a run that bounds its histories (ADR-0089).
- **Every history it does not bound**: 1,700 bytes a record above. A `RetentionPolicy`
  bounds each, what its strategies were refused among them (`refusals`, v4.5).
- **A checkpoint** is the size of the state it captures.

Construction is its own question, measured beside its solvers
(`benchmarks/benchmark_portfolio_risk.py`, `benchmarks/benchmark_construction_scaling.py`):
a factor model solves 10,000 assets, and a dense covariance costs the cube of its assets.

---

## Events a second, in one process

One process and one thread take quotes in 50 assets. Each strategy only decides: it buys
one share when its turn comes, on one quote in 50, and does nothing else, so what is
measured is the engine and not a strategy's own work. Histories are bounded.

| Strategies | Each hears | Events a second | Half take | 99% within | 99.9% within |
|---:|---|---:|---:|---:|---:|
| 1 | every quote | 20,367 | 41 µs | 176 µs | 0.5 ms |
| 10 | every quote | 13,506 | 66 µs | 205 µs | 0.5 ms |
| 100 | every quote | 3,326 | 294 µs | 433 µs | 0.6 ms |
| 1,000 | every quote | 386 | 2.6 ms | 2.8 ms | 3.1 ms |
| 1,000 | one asset's | 10,189 | 91 µs | 224 µs | 0.5 ms |

What decides the rate is how many strategies *hear* an event, not how many there are: a
strategy more costs an event 2.9 microseconds when a hundred hear it and 2.6 when a
thousand do. Subscribing each to its own assets (`quotes:<asset>`) is worth a factor of 26
in the last two rows.

**The slowest events are the collector's.** A full pass of CPython's garbage collector
stopped this process for up to 23 milliseconds, about once in ten thousand events. More
than half of that went on what was loaded before the run began: with `gc.freeze()` called
once the run is initialized, the longest was 9 milliseconds.

### What an arriving event waits

A rate is how fast events can be dealt with one after another. Arriving events also wait
for those before them. From the measured times, for events arriving at random at a share
of the rate above, and dealt with in turn:

| Strategies | Each hears | At 25% of it | At 50% | At 75% | At 90% | 1,000 at once |
|---:|---|---:|---:|---:|---:|---:|
| 1 | every quote | 42 µs / 6.6 ms | 50 µs / 15 ms | 98 µs / 20 ms | 265 µs / 24 ms | 49 ms |
| 10 | every quote | 67 µs / 0.5 ms | 79 µs / 11 ms | 144 µs / 17 ms | 342 µs / 20 ms | 74 ms |
| 100 | every quote | 296 µs / 0.8 ms | 324 µs / 1.3 ms | 561 µs / 2.6 ms | 1.1 ms / 4.7 ms | 301 ms |
| 1,000 | every quote | 2.6 ms / 6.8 ms | 2.7 ms / 11 ms | 4.9 ms / 22 ms | 9.3 ms / 39 ms | 2.6 s |
| 1,000 | one asset's | 92 µs / 0.3 ms | 106 µs / 3.3 ms | 186 µs / 12 ms | 386 µs / 15 ms | 98 ms |

Each pair is the median wait and the 99th percentile, from arriving to being dealt with.
They are worked out from the times above and a stated arrival pattern, not observed on a
feed: a real one arrives in bursts, and the last column is the plainest thing to compare
one with.

---

## Reading these for a deployment

- **A run is one thread, by design.** It is a pure fold over its records, which is what
  makes it replay exactly. More cores are more runs, one a process, which the host starts
  and divides the strategies or the assets between.
- **A deployment is slower than this.** A feed's parsing, a socket, a disk and a
  strategy's own arithmetic all come on top, and none of them is here.
- **Measure your own.** Both benchmarks take their workload from a few constants at the
  top of the file; a strategy of yours in place of theirs is the figure that matters.
