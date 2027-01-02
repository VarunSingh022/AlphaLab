# ADR-0089: A Bounded Run Keeps Its Closed Orders as Bytes

## Status

**Accepted** (2026-12-24), under the owner's mandate of 2026-12-23 (D-18), which
brings this work into v4.4.0 and delegates its engineering decisions. It settles
the growth ADR-0048 section 8 stated as a limitation (ledger PRF-011, HIS-037.243,
workstream W28) as far as it can be settled without dropping anything, and keeps
that section's rule: no order a run placed is forgotten.

---

# Context

A `RetentionPolicy` bounds what a run keeps of its histories. It never bounded what
the run keeps of its orders. An execution report can arrive for any order ever
placed, late, twice, or after the order was cancelled, and is judged against that
order and against the reports already booked. So the order book, the set of
completed orders, the reports by identifier and, in a live session, the venue's
mirror, its bindings, requests and logs hold an entry for every order.

Measured on CPython 3.12 with every history bounded to 500 entries, one order costs
a simulated run 2,573 bytes and a live session 5,668: gigabytes, for a session of a
million orders that are nearly all over. The collector walks them too: at 40,000
orders it takes 46 of the 236 microseconds an order costs.

Little of that is information. An order's own fields take about a hundred bytes to
write down. The rest is the objects that hold them: a header each, a pointer each,
a dictionary entry in each index.

---

# Decision drivers

1. **Nothing is dropped.** A late, duplicate or repeated report is answered as it
   was, whichever order it names and however long ago that order closed.
2. **Nothing observable changes**: values, their types, their order, identities,
   snapshots, checkpoints, refusals.
3. **A state stays immutable, and any earlier one stays readable.** A run may be
   continued from any state it passed through.
4. **The cost of an order does not grow with how many came before it.**
5. **Pure Python, and no format of anyone else's** to be kept compatible with.

---

# Decision

## 1. An entry that will not change again is kept as bytes

`alphalab.common.packed` gives back a persistent map, set or log with some entries
written end to end in one buffer. A map's and a set's are found through an
open-addressed table of their keys' hashes. The result is a view of the same class
that equals the one it was made from: every operation answers what it answered, in
the same order.

A value is written by the exact type of everything in it. A number keeps its
trailing zeros, its sign of zero and its payload; an `int` where a `float` is usual
reads back an `int`. A dataclass is written field by field if the form names its
class, and rebuilt by its own constructor. Anything the codec has no form for -- an
enum's member, a number of another library's, an instance of a class nobody named --
is kept as the object it is, so there is nothing it can refuse or approximate.
Texts that repeat, such as an instrument or a venue, are kept once.

An entry written over after it was packed is kept as an object from then on, and is
read before the bytes are. Records are only ever added to. A view that packs again
after another view of the same records did copies them first, so no state can see
what a later one, or another branch, has added.

## 2. What is kept so, and when

| Where | What | Once |
|---|---|---|
| A run | the order book's orders, the completed set, both indexes, the reports | the order is closed; a report is booked |
| A live session | the mirror's orders | the venue has ended them |
| | the mirror's executions and events, both directions of the mapping, a child's parent, the routed and settled logs, the reconciliation's | written |
| | a parent's children; the latest cancel and amendment of an order | the order is no longer working |

It happens between records, where retention trims its logs, once more than 1,024
entries wait and as many again as were left waiting the last time. An order that
rests for a year is therefore looked at a bounded number of times, and each order
costs the same to pack however many there are. 4,096 and 8,192 measured no better.

Only a run whose policy bounds something does it. One that keeps every history holds
each order in its events as well, and the bytes would be a second copy.

A mirror is an adapter's to build. A container of the adapter's own kind is left as
it is.

## 3. A checkpoint compares maps

A `CheckpointMark` held a list of every entry for the next segment to compare
against. It now holds the maps. `changed_since` finds what changed between two views
of one map without reading what both take from the same records, so a mark costs
nothing to hold and a segment costs what the run did since the last.
`CheckpointMark.entries` lists what it always did, when it is asked for, and a mark
built from such a list serves as before.

## 4. No setting

When to pack is not a choice a caller can make better, and changes nothing a caller
can see. The threshold is a constant and the module is not public API.

---

# What it is worth

| CPython 3.12, histories bounded to 500 | before | after |
|---|---|---|
| Bytes an order, simulated run | 2,573 | 430 |
| Bytes an order, live session | 5,668 | about 1,050 |
| Peak memory of a run of 40,000 orders | 180 MB | 86 to 91 MB |

Over a run of 200,000 orders the peak grows by 425 bytes an order throughout, and an
order takes 1.03 times as long in the last tenth as in the second.

Packing an order, its report and its identifier takes about 12 microseconds. On one
laptop that made a run of 6,000 orders 6% slower an order, and the collector's
smaller share made a run of 40,000 orders 6% faster; the two meet near 27,000. A run
that does not bound its histories pays nothing.

---

# Alternatives considered

* **Dropping closed orders and keeping a mark that each had closed.** The smallest
  answer, and the wrong one: a late fill is judged against the order's side, price
  and filled quantity, a venue's repeated report against the report it repeats, and
  a reconciliation against both. ADR-0048 rejected it, and still does.
* **Writing them to a file.** A step is a function of its state. Input and output
  belong to the host, which already has checkpoints for it.
* **A dictionary of byte strings.** About 620 bytes an order: a key object, a bytes
  object and a dictionary entry each, before the content.
* **Sharing equal numbers and texts between orders.** It saves a quarter. Most of an
  order's objects are its own.
* **`pickle` or `marshal` as the record's form.** A record is read alone, and alone a
  pickled order takes 485 bytes where this form takes 112, and a report 338 where it
  takes 87. `marshal` has no `Decimal`.
* **Columns, an array for each field.** A `Decimal` has no fixed width, and every
  class would need a layout that a field of an unusual type breaks.
* **Doing it inside `PersistentMap`.** Every map in the engine would pay to ask
  whether it holds bytes, for the few that grow with orders.

---

# Compatibility

* Every state a run passes through equals the one it passed through before, and so
  does every snapshot, checkpoint segment and identity. A run packed after every
  record and one never packed are held to one another record by record, simulated and
  live (`tests/regression/test_closed_orders_are_kept_as_bytes.py`).
* A snapshot says nothing of it. A restored run packs again as it goes on.
* Calling the class of a run's container makes an ordinary one, as does copying or
  pickling it.
* An order read twice is two equal objects once it is packed. Nothing in the engine
  compares a closed order by identity; a caller that did should compare by value.

---

# Amended in v4.5: what strategies were refused (V45-F98)

One log of a long run had no bound under any policy. The strategies' own records each request the run did not carry
out, and a strategy whose cancels are refused at every quote grows it by one each: 294 bytes of every checkpoint for
each. It is not history alone, since later steps read back the elections and the failures in it, so it cannot be cut
by age.

`RetentionPolicy.refusals` bounds the refusals in it and nothing else. The oldest go, each strategy has been told of
every one, and how many went is counted beside what the other logs dropped. It is a bound of its own rather than part
of `audit_events`, which every run that states one was recorded under: none of them is written otherwise than it was.

---

# Known limitations

- **Memory still grows with the orders a run places**, by about 430 bytes each and in
  a live session about 1,050. That is what judging a report for any of them costs.
- **A run that keeps every history is not packed.** Its events hold each order and
  report as well, and they are what it asked to keep.
- **A closed order costs a few microseconds each time it is read.** Listing every
  order of a long run costs 9 microseconds for each closed one.

---

# Consequences

* By the same figures a live session of a million orders keeps about a gigabyte of
  them, where it would have kept 5.7.
* Garbage collection no longer grows with the orders a run has closed.
* `docs/audit/scripts/stress_v4_4.py` runs 200,000 orders as `long_order_book`, asks
  again for every fortieth, delivers its report twice and refuses it a new fill.
