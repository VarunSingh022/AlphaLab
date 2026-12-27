# ADR-0092: Time Counted in Whole Nanoseconds -- an Instant That Is Still a Number of Seconds, Chosen by What a Caller Supplies

## Status

**Accepted** (2026-12-26), under the owner's mandate of 2026-12-23 (D-18), which
brings this work into v4.4.0 and says what it must hold: an unambiguous
representation, a deterministic order, versioned payloads and readers, a safe
migration, and no change to a legacy record's identifiers, digests or bytes. It
settles ledger DAT-008 and ADR-0070's limitation on float-second time (workstream
W31), and with them GAP-22's remainder. It amends ADR-0047, which kept the
limitation, and ADR-0070 section 8.

---

# Context

**Every instant of a run is a float of Unix seconds.** Floats at today's epoch are
238 nanoseconds apart. A feed stamped to the microsecond is told apart by them, and
one stamped to the nanosecond is not: a thousand consecutive stamps are five floats.

**What that costs.** Two events of a nanosecond feed come out at one instant, so
their order rests on their place in the feed alone, and merging two feeds by time is
not possible. A latency under a quarter of a microsecond is lost or doubled. The
last stamps of a second round to the next second, and at midnight to the next day.

**808 fields in 226 modules are annotated `float` and hold an instant.** They are in
every record, event, order, fill, schedule entry and payload; their text is in
derived identifiers, and their JSON in every digest. v3.12 called the representation
frozen for that reason (ADR-0047), and v4.3 left integer nanoseconds to a major
version, because "integer nanoseconds move every identity" (ADR-0070).

**They need not.** What moves an identity is restating an instant that was given as a
float. A caller who has whole nanoseconds, and says so, has no older identity to move.

---

# Decision drivers

1. **A run given floats is unchanged to the byte**: its values, identifiers, digests
   and payloads, those of v4.2.1 and v4.3.0 included.
2. **Which one an instant is, is never a guess.** Not by its size, not from a
   setting somewhere else, not by a reader.
3. **What was lost is not made up.** A float that was rounded says so.
4. **One order.** Two instants compare the same way everywhere, however each is held.
5. **One API.** No second set of records, events or fields.

---

# Decision

## 1. `Instant`: a count that stands where a float does

`alphalab.common.Instant` holds an `int` of whole nanoseconds since the Unix epoch,
exactly. It is a `float`: the nearest one, to whatever asks no more of it. Every
annotation, protocol and signature that takes an instant takes one, and none changed.

It compares, hashes, adds, subtracts and divides into periods by the count. Two
moments a nanosecond apart are two, in order. An instant equals a float when the float
is exactly that number of seconds, and then hashes as it does. Moving one by a
duration gives an instant, to the nearest nanosecond; the time between two is a float
of seconds. The class's documentation states each rule.

It is made by a name that says what is meant: `Instant(nanoseconds=...)`,
`Instant.of(seconds=..., nanoseconds=...)`, `Instant.fromisoformat(...)`. A float
becomes one in three ways, and each says what becomes of its fraction:

| | A float that is a whole number of nanoseconds | One that is not |
| --- | --- | --- |
| `Instant.exactly(seconds)` | that moment | refused |
| `Instant.recorded(seconds, resolution=n)` | the multiple of `n` ns that rounds to it | the same; refused if none does, or if several do |
| `Instant.nearest(seconds)` | that moment | the nearest nanosecond to the float |

`Instant(nanoseconds=1.5)` is refused. A float is never read as a count, nor an
integer as nanoseconds because it is large.

## 2. A run counts nanoseconds because it was given them

There is no setting. An instant supplied as an `Instant` is kept as one, through the
market engine, the book, orders, latency, the queue, fills, the ledger, schedules,
the capture and the payload; one supplied as a float is kept as a float. Nothing
converts either to the other, except where a caller asks by name.

What a run computes follows its inputs. An order placed at a counted instant and held
back by a latency arrives at a counted instant. A computed moment that is no whole
number of nanoseconds, such as the boundary of a third of a second, is the nearest
one. A length of time is a float, as it always was.

## 3. The order of events

* **By instant, exactly.** A float is compared as the number it is.
* **At one instant, by the order delivered.** The records of a dataset or a source
  keep their order, a depth feed's sequence numbers must not go back, and a schedule's
  entries are placed by kind and identity, before or after the records of their
  instant. None of that changed.
* **A rounded float has no place among counted instants.** A float that is no whole
  number of nanoseconds was rounded from the moment it names. Beside counts, which of
  the two comes first would be an accident of the rounding. A dataset, a finite
  request, a merge of feeds, a schedule beside its records, and a run's next record
  after one that counts are each refused when they mix the two. The message names
  `Instant.recorded` and `Instant.nearest`. Whole seconds, and every other float that
  is exactly a moment, mix freely.
* **Two feeds are merged by `merge_records`**: by instant, then by the feed's place in
  the argument, then by the record's place in its feed. A feed that goes backwards is
  refused.

A venue's report is never refused for the form of its instant. A session that counts
nanoseconds books a fill stamped in decimal seconds, at the float it was given.

## 4. Reading a source

`TimestampFormat` gains seven formats that read every digit of a stamp, to nine
places, as an `Instant`: `EPOCH_NANOSECONDS`, `EPOCH_MICROSECONDS`,
`EPOCH_MILLISECONDS_EXACT`, `EPOCH_SECONDS_EXACT`, `ISO_8601_AWARE_EXACT`,
`ISO_8601_NAIVE_EXACT` and `DATE_ONLY_EXACT`. They are declared and never detected: a
column read as floats today stays one. A tenth digit that is not zero is refused, and
so is a number written with an exponent, which is how a spreadsheet writes one whose
last digits it has dropped.

A stream's message may state its timestamp as the text of a count (section 5). A
number there is decimal seconds, as it was. `NanosecondClock` reads the wall clock of
a live session whose feed counts them, beside `SystemClock`, which is unchanged.
`restamp_records` restates records already held as floats, by the rule its caller
gives.

## 5. What is written

**A count is written `1766710000123456789ns`**: by `repr`, by `str`, and as a string in
JSON. A number in a payload is always decimal seconds. So neither can be read as the
other, and a build that knows no such text refuses it instead of reading a count of
nanoseconds as seconds.

`json` writes any subclass of `float` as the nearest float, and asks no encoder. Every
payload, digest and export therefore passes `with_instants_written` first, or a writer
of its own that does the same; tests hold each to it.

**A payload is written at the version that may state a count when it holds one, and
otherwise at the version it always was.**

| Payload | v4.3.0 wrote | With a count | The newer version is written for this too |
| --- | ---: | ---: | --- |
| OMS | 2 | 3 | |
| Broker | 2 | 3 | |
| Live session | 3 | 4 | |
| Lifecycle | 2 | 3 | |
| Allocation | 3 | 4 | |
| Run provenance | 1 | 2 | |
| Portfolio | 5 | 6 | a forward valued before it settles, or dealt on margin (ADR-0084, ADR-0085) |
| Pipeline | 8, 9 | 10 | those accounts, and a fill policy that walks the book (ADR-0086) |
| Run | 5 | 6 | a schedule recorded in the run's record (FUT-047) |
| Paused replay | 3 | 4 | a capture (FUT-049) |
| FX feed | 1 | 2 | forward curves and discount factors (ADR-0084) |
| Instrument registry | 4 | 5 | the conventions of ADR-0080, ADR-0090 and ADR-0091 |
| Algorithm book | 1 | 2 | a child still to meet a displayed book (ADR-0086) |

A payload that states a count and declares an older version is refused, and so is one
that declares the newer version and needs nothing of it. Each speaks for the instants
it holds itself: a live session's payload stays at version 3 while the run inside it,
which has the counts, says 6. A chain of checkpoints declares the highest version any
of its links did, and may since have dropped the entry that needed it.

A float in a caller's own text -- `metadata`, a strategy's saved state, a hypothesis's
parameters -- is returned as the text a payload carries. An `Instant` there comes back
as the text of its count, and `read_instant` turns it into one again. `float(...)`
raises on it, so a strategy that saved an instant and reads it back as a float is
stopped and not misled.

## 6. Keys, identifiers and digests

**What is matched within a run names a moment one way.** The key of a payment, a
schedule entry's place, and the identifiers a run derives from an instant use
`instant_key`: a float's own text where a float is that moment, and the count where
none is. Two instants that are equal have one key.

**What identifies a run states an instant as it was supplied.** A schedule's digest, a
configuration's, a series', a plan's and a run's own are over the text written. A run
given counts has its own identities, though it did the same as one given equal floats.
No digest of a run given floats moved.

## 7. An older state, carried on or migrated

**Reading an older payload changes nothing.** Its instants are the floats they were.
Continued on records that count nanoseconds, a run holds both, each as it was stated.
This is allowed, tested, and needs no migration.

**`to_whole_nanoseconds(read, moment)`**, in `alphalab.persistence`, is for an owner
who wants one form throughout. It reads a saved state with each recorded number of
seconds restated by `moment`, and returns the state with every float it restated and
what as.

| A migration keeps | It cannot |
| --- | --- |
| Every stamp of a source of known resolution, exactly, while its floats tell its stamps apart: a quarter of a microsecond or coarser, today | Say which nanosecond a finer source stamped. `recorded(..., resolution=1)` refuses |
| Every other field, exactly | Recover a moment the run computed. `nearest` gives the nanosecond nearest its float, and `rounded` lists each |
| The original payload, which stays readable and says what it said | Give the migrated state the old digest. It is another statement, with its own |
| Text as it was written: identifiers, digests, metadata, a strategy's own state | Restate an instant spelled inside such text |

A state migrated at its source's resolution is, value for value, the state of a run
that counted from the start, and so is the run continued from it.

**A paused replay is refused.** It continues only on the records it was reading, held
to their digest, and those state floats. It resumes on them as it is. To replay them as
counts, restate them with `restamp_records` and start again; its run alone can be
migrated as a run.

---

# Alternatives considered

* **An `int` in the same fields.** `1_700_000_000` is a valid number of seconds and of
  nanoseconds. Which one it is would depend on its size, or on a flag kept elsewhere.
* **A second field beside each instant** -- `timestamp_ns` next to `timestamp`. Two
  statements of one fact, that every constructor, copy, comparison and reader must keep
  in step, in 808 places.
* **A class that is no float.** Every annotation, every protocol a caller implements
  and every signature would change. Existing strategies would not accept it.
* **A run-wide setting.** A record would not say what its own number means, and a
  payload read without its configuration could not be understood.
* **`datetime` or `Decimal`.** A `datetime` stops at microseconds. A `Decimal` is not
  what the fields take, and compares with a float only by its exact value.
* **Restating every float when an older payload is read.** It would give a nanosecond
  the source never stamped, and move every digest.
* **Picoseconds.** No feed this engine reads states them; one that does is refused.

---

# Compatibility

* Every frozen payload of v3.9.0 to v4.3.0 is read, written back and digested as it
  was. A run given floats writes no new version, and its code path makes no `Instant`.
* `RunProvenance.schema_version` is now what the record's own `produced_at` needs,
  whatever is passed, and is left out of equality as `produced_at` is. It was 1.
* v4.3.0 refuses a payload that states a count, by its version.
* A caller's own code that writes `json.dumps(event.timestamp)` writes the nearest
  float of an `Instant`. `repr`, `isoformat` or `serialize` write it whole.
* `Instant - float` is an `Instant`, since the float may be a duration.
  `seconds_between(earlier, later)` is the time between two instants held in different
  forms.

---

# Known limitations

- **A float's rounding is not undone.** What a source finer than about 0.24
  microseconds stamped is lost from any record kept as floats, and from any payload
  written of one. Read the source again with an exact format.
- **Counting costs a little.** A run on an order-book feed takes 3 to 4 percent longer
  a record when its instants are counted, and the book alone processes 4 to 8 percent
  fewer events a second (CPython 3.12 to 3.14, `benchmarks/benchmark_depth.py`): an
  `Instant` compares in 55 nanoseconds where a float takes 10, and is moved by a
  duration in 700 where a float takes 13. A run given floats takes what it did, to
  within half a percent on each path.

---

# Consequences

* A run on a nanosecond feed orders, delays, queues and records each event at the
  nanosecond it was stamped. Two feeds can be merged by time.
* Existing runs, payloads and strategies are untouched. An older run can be carried on
  by a nanosecond feed, or migrated.
* A new field that holds an instant keeps it with `kept_instant`, reads it with
  `as_instant`, writes a length of time with `seconds_between`, and puts a moment in an
  identifier by `instant_key`. The tests that run one workload on floats and on counts
  find a field that does not.
