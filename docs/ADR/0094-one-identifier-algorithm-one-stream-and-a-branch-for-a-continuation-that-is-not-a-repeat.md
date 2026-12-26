# ADR-0094: One Identifier Algorithm, One Stream a Run -- and a Branch for a Continuation That Is Not a Repeat

## Status

**Accepted** (2026-12-26), under the owner's mandate of 2026-12-23 (D-18), whose
sixth phase asks that the five open questions about identifiers be decided together
and not left to a later release: the choice of an algorithm (HIS-012.47), a version for
the generator (HIS-012.48), persistence of its state (HIS-012.49), sources passed
through the engines (HIS-012.51) and separate streams (HIS-012.53). It ends the
research D-15 had left to a major version (workstream W33). It amends ADR-0022, keeps
its two permanent boundaries as they were (HIS-012.50, HIS-012.52), and corrects four
defects it found (V44-F48 to V44-F51).

---

# Context

**A seeded run draws every identifier from one stream**, and where the run has got to is
two integers: its seed, and how many identifiers it has drawn (ADR-0022). That record
ruled five things out for version 4 in a line each. Each is an answer to some failure,
so the failures were looked for first.

**Nothing a run decides depends on its seed.** Each of v4.3.0's twenty frozen workloads
was run under three seeds and under none, and their records compared with every
identifier numbered in the order it was met. They are the same record. A seed names a
run's facts and settles none of them. The one part of the engine that reads an
identifier to decide anything is `DeterministicLatency`, which draws a delay from an
order's, and says so.

**A place in the stream was wrong at its edges**, in every release that records one.

* *Between a run's records.* A state is to say how many identifiers its run has drawn.
  Four transitions drew some and did not say: a deposit, a conversion of cash, a day's
  accrual, and the close of an accrual that rounds to nothing. A run saved right after
  one gave its next facts the names the deposit already had.
* *At the venue.* An adapter that names its events from the run's stream does so after
  the run's step has recorded where the stream stood; the paper venue names four things
  a market order. A seeded paper session saved at any of twelve points and taken up again
  reached the uninterrupted session's record from none of them (V44-F48).

**An order's name reaches its venue.** The handle an order is sent under is derived from the order's identifier, so that sending it again addresses the same order.
A seeded session restored from an envelope older than its last sent order named its next
order as it had named the lost one. The venue filled the order it held -- ten of one
share at 100 -- and the session booked ten of another (V44-F49). A session with no seed
answers that fill as one of an order it does not know, which is right.

**A declared seed was taken for a stream that was used.** `manifest_for_run` refuses an
unseeded run, since no rerun reproduces its record. It read the configuration. A run
that declares a seed and is stepped by hand with no scope open is named by `uuid4`, and
was vouched for with no gap; an identical rerun had another result (V44-F50). It is easily
done: 105 of AlphaLab's own tests step a run that declares a seed and open no stream.

**An episode's names were whatever was open.** `EpisodeEnvironment` says its run's
identifiers come from its configuration's seed. They came from the caller's stream, or
from none: the same seeded episode played twice was two records, and one played inside
another run's scope took 951 of that run's identifiers (V44-F51).

**The schema version stopped naming the algorithm.** ADR-0022's decision 6 gave
`PIPELINE_SNAPSHOT_SCHEMA` that job. Since ADR-0060 a payload is written at the earliest
version that can say what it says, so the number says nothing of the build.

---

# Decision drivers

1. **No identity moves.** Every seed mints the stream it did, and a run that takes no
   branch is written with the bytes it was.
2. **One identifier, one fact**: within a run, across its restarts, and at its venue.
3. **A record says what its next identifiers are a function of**, in terms a person can
   read and check.
4. **What cannot be continued is refused**, by name, and never continued otherwise.
5. **No plumbing** on interfaces that have nothing to do with reproducibility.

---

# Decision

| | Was asked | Is decided |
| --- | --- | --- |
| HIS-012.47 | A choice of identifier algorithms | One. No registry, no parameter |
| HIS-012.48 | A version for the generator | One algorithm is known by being the only one; a second would be stated, and a reader that does not know it refuses it. The interpreter is held to the one there is |
| HIS-012.49 | Saving the generator's state | No. A place in the stream, taken up without writing what is passed over |
| HIS-012.51 | A source passed into every engine | No. The ambient source stays |
| HIS-012.53 | A stream for each engine or kind | No. One a run -- and a branch, for the one case that needs another |

## 1. The source stays ambient

Seventy-one places in thirty-six modules mint an identifier, all through `new_id`. A
source passed to each would reach engines, adapters and a strategy's context, and none
of the four defects is one it would have prevented: each is a place not recorded, or a
stream not opened. `HIS-012.50` stands with it.

## 2. One algorithm, and a rule for a second

`random.Random` over the seed, 128 bits an identifier, written as a version-4 UUID. Two
others were measured in pure Python. An identifier from SHA-256 over a counter takes 4.4
to 4.9 times as long as one of these, and one from `uuid5` 7.6 to 8.9 times (CPython 3.12
to 3.14). Either would reach any place in its stream at once, which section 3 makes
cheap enough, and would give every seeded run new identities.

* **A position that states no algorithm was minted by this one**, whatever the payload's
  version. That replaces the last part of ADR-0022's decision 6.
* **A second would be stated in the position**, at a new pipeline version. A position is
  now read whole: a key this build does not know is refused, where v4.3.0 passed it over,
  since it would say how the next identifiers are minted. So is a count or a seed below
  zero, and a place in a stream with no seed.
* **The interpreter is held to it.** Python documents what `random()` draws from a seed
  and not what `getrandbits` does. This repository pins the stream on the interpreters it
  is tested on; an installation runs none of those tests. The first seeded source a
  process builds asks its generator for an answer known in advance, one identifier at a
  time and several at once, and refuses an interpreter that gives another.

## 3. A place in the stream, not the generator

The generator's state is 625 words nobody can read or check, and it ties the record to
one implementation (ADR-0022). What it would buy is a restore that does not redraw what
was drawn. Most of that cost was writing each identifier out again. Passed over in
blocks and not written, a million take 15 to 24 milliseconds where they took 171 to 204,
on a laptop on battery power.

## 4. One stream a run

A stream for each engine or kind would keep one's draws from moving another's names. No
decision reads a name, so there is nothing to keep apart, and every identity would move.
Nor is there time in it: a draw takes as long from one stream as from ten. It would make
one place into several, each to be recorded and none to be forgotten, and forgetting one
was the defect.

## 5. A branch, for a continuation that is not a repeat

Continued from its place, a run mints what it would have minted. That is right when the
run stopped there, and wrong when it did not: when the save is behind what happened, or
the same save is continued twice, two ways.

`RunEngine.resume(state, branch="2026-12-26T09:14")` takes such a run up on a stream of
its own. So do `LiveSession.resume`, `TradingSession.resume` and `BacktestEngine.resume`.

* **What it mints is a function of the seed, the place it left and the name given.** Its
  generator is seeded with 128 bits of a SHA-256 over the three, written as JSON. It
  shares nothing with the stream it left or with another name's branch.
* **It is recorded.** `id_position.branches` holds where each branch left and under what
  name; `draws` counts from the last. It is written only by a run that took one, at
  pipeline version 10, which v4.4.0 introduces and older releases refuse.
* **The name is the caller's**, and is to be one no other continuation of that save has:
  the instant it is made, or a count kept outside the save. The same name from the same
  place is the same branch, so a test of a restart repeats.
* **An unseeded run needs none.** `uuid4` gives no identifier twice; `branch` is accepted
  and changes nothing.

## 6. Every step records where the stream stands

The four transitions do now, and so does every `LiveSession` call that reaches the
adapter: `connect`, `disconnect`, the routing of an order or a child, `cancel` and
`amend`. Each reads the position only from the run's own stream, and never moves it
back. A test reads each public transition of `ExecutionPipeline` and fails if one reaches
no reading of the position, so a transition added later is held to it.

## 7. A stream behind its run is refused

`with id_scope(seed)` opens the stream at its first identifier. Opened again around a run
that is past it, it gave the run its own first names a second time: the defect ADR-0022
removed from a restored run, made by hand. A step served by such a stream is refused,
naming both counts and `RunEngine.resume`. Over the repository's whole suite, 2.2 million
engine calls in 20,000 tests, nothing does it. A stream further on, another seed's, and
none at all serve a run as they did.

## 8. A fill of another instrument is not the order's

`classify_execution` compares the two when both are AlphaLab's identifiers, and answers a
fill of another instrument as `INVALID`: a break, booked nowhere, kept for reconciling. A
venue's own word for an instrument is not compared, since a ticker says nothing against
an `asset_id` and only a declared mapping joins the two (ADR-0040).

## 9. A manifest is held to the names

`manifest_for_run` and `migrate_manifest` check the record: the run ended on its own
seed's stream, on no branch, and every order, fill, trade, report and transaction it kept
is one that stream minted, naming one fact. A live run's reports are its venue's to name.
All 5,572 runs the suite finishes on a seeded stream satisfy it.

## 10. An episode is its configuration's

Each episode mints from the start of its configuration's seed and leaves the caller's
stream alone, as every driver's run does (DET-007). The same seeded episode is one
record. No `environment_id` moves: an identifier was never part of it.

---

# Alternatives considered

* **Open a run's own scope when none is open.** It would make V44-F50 impossible.
  Rejected. Two live sessions of one seed would then send their orders under the same
  handles, where today, unopened, they are random; and a backtest stepped by hand would
  change its names in a minor release without being asked to.
* **Continue every restart on `uuid4`.** Safe, and possible already. Rejected as the
  answer: the run then says nothing of why its names stopped being its seed's, a test of
  a restart cannot be repeated, and a mistake looks the same as a decision.
* **Take a branch on every restore.** Rejected. A run saved at its last step is taken up
  exactly today, and tests across a process boundary hold that it is.
* **A handle for each sending of an order.** Rejected: a retry after a lost answer would
  be a second order at the venue, which the derived handle exists to prevent.
* **Mark a run that has once left its stream.** Rejected: the names themselves say it,
  and are what a manifest is about.
* **Refuse a step outside the run's scope.** Rejected. A section opted out of
  determinism is documented, and forty-three tests end or inspect a run after its scope.

---

# Compatibility

| | v4.3.0 | v4.4.0 |
| --- | --- | --- |
| The stream a seed mints | pinned | the same |
| Payloads and digests of a run that takes no branch | | the same bytes, v4.2.1's and v4.3.0's fixtures included |
| A run saved after a deposit, a conversion or an accrual, and continued | names used twice | the uninterrupted run's |
| A paper session saved and continued | not the uninterrupted one's | the uninterrupted one's |
| `id_position` with a key this build does not know, or a count below zero | read | refused |
| A step on a stream behind its run | names used twice | refused |
| A venue's fill of another AlphaLab instrument | booked on the order | a break |
| A manifest of a run its seed did not name | made, with no gap | refused |
| An episode's identifiers | the caller's stream | its configuration's seed |

A run that was saved with its place recorded short -- by an earlier release, after one of
the transitions above -- is continued as that release would have continued it: the place
is what the payload says. Taken up with a `branch`, it repeats nothing.

---

# Known limitations

- **A fill of a lost order in the same instrument is not told apart.** A venue's report
  names a handle, an instrument, a quantity and a price. Where two orders for one
  instrument went out under one handle, nothing in it says which was filled. What
  prevents it is that they do not: a session that saves before it sends, one restarted
  on a branch, or one with no seed.
- **Two sessions started from one seed name their orders alike.** The stream is the
  seed's. Start each on a branch named for it, or leave a live session's seed unset, which
  is the default.
- **What a caller mints is recorded at the run's next step.** Identifiers drawn by the
  caller's own code inside the run's scope count from then on, and a state saved before
  that does not know of them.

---

# Consequences

* A restart repeats the run it continues or shares nothing with it, and says which.
* A manifest's claim that a seed reproduces a run is checked against the run.
* `docs/LIVE_SESSIONS.md` says what an order is called at its venue, and how a session is
  saved and taken up so that no two are called alike. Example 103 does it.
* A new transition that mints records its place with `id_position_after`; a new driver
  that owns a run opens its scope.
* The five questions are closed. Another algorithm, or another stream, would need a run
  whose outcome depends on one, and an ADR that says which.
