"""The v4.3 defect-injection harness: v4.1's table, and the v4.3 programme's own series.

Kept for provenance and re-runnable, not run by the suite (it takes hours in
full). The method is v3.12's through v4.1's (``mutation_v4_1.py``), which this
script loads and runs unchanged: scratch copies of the tree, one mutation at a
time, the whole suite with ``-x``, the tests that read a clock and the
certificate's source-digest test deselected, an unmutated baseline first. The
table is v4.1's 236 mutations and one series per v4.3 milestone, each mutation a
defect that milestone's tests exist to catch (plan WS-21). Usage::

    python docs/audit/scripts/mutation_v4_3.py --check <tree>
    python docs/audit/scripts/mutation_v4_3.py <scratch-dir> --worktree [--workers N] [--only J01]

``--check`` proves only that each pattern applies exactly once; a run is what
proves a test fails. A mutation that survives a run is explained in the
progress register, beside the series' results.

Three of v4.1's patterns no longer matched the code v4.2.0 restructured -- they
fail ``mutation_v4_1.py --check`` against the v4.2.1 tag too -- and are
re-targeted here as the same defect in today's code (``RETARGETED``): X15
(observation delivery moved into the schedule cursor), A04 (``PausedReplay``
gained its schedule, book and queue) and G02 (INTEGRATION's commands name
4.2.1's assets). M8 re-targets a fourth, v3.12's V02: the held fill timings are
a set since ``NEXT_OPEN`` joined ``NEXT_EVENT`` (ADR-0060). M9 re-targets a
fifth, v3.13's Y50: ``construct``'s last branch is the objective protocol's
(ADR-0063). M11 re-targets Y50 again, its result passing through ``_through``
(TD-117), and a sixth, v3.12's V13: the daily loss is measured in
``_day_after``, which ``mark`` and ``refresh`` both call (TD-112).

M0's series:

* **J** -- WS-01: the v4.2.1 payloads and the schedule-digest pins.
* **K** -- WS-02, DET-007 and D-54-7: isolated scopes, derived registry ids.
* **L** -- WS-23, SEC-002: the HTTP transport's schemes and redirects.
* **N** -- WS-29: artifacts held to their commit, the build reproduced.
* **O** -- WS-20 and WS-00: the corrected statements and the charter.

M1's series:

* **P** -- WS-02, ADR-0053: a run held to its schedule, its provenance, and the
  manifest's identity versions. CR-53-9's three are P01 and P02 (the binding
  not checked), P03 (the digest's formula not pinned) and P04 (VERIFIED without
  the run's record).

M2's series:

* **Q** -- WS-03, ADR-0058: the numerical foundation, its oracles and its pins.
* **R** -- WS-06, ADR-0054: the selection statistics and their exact counts.
* **S** -- WS-13, N21: the world's day counts and the terms they take.

M2's run caught 42 of 42. R04 survived the first run -- the trimming test
compared PBOs, which coincided -- and is caught by the test added for it, which
names the trimmed end by the trials selected.

M3's series:

* **T** -- WS-04 and WS-06, ADR-0055: the capture, its trace and its series,
  ``keep_equity``, and the selection bridge.
* **U** -- WS-13, ADR-0059: dated membership, what a strategy reads, the
  survivorship review, and reference packs.

M3's run caught 33 of 33 on the first run, none surviving. The test that caught
each is recorded in the progress register, in M3's evidence.

M4's series:

* **EX** -- WS-05 and WS-23, ADR-0072 (two letters: every single letter is
  taken by an earlier table): the ledger's identities, outcomes, resume,
  nondeterminism and lockbox; the spawned worker's refusals, its time limit,
  its lifetime and its order; the one registry; the cluster's cycle and
  executor; a record reproduced; identifiers drawn from no caller; and the
  ledger's consumers.

M4's first run (EX01 to EX29) is not evidence. Nearly every catch it reported
was the time-limit tests failing under the harness's four parallel suites,
whatever the mutation: a worker's start outran a two-second limit that counted
it. The limit now times the trial (TD-24), and the series was re-run on the
final tree. There, 37 of 39 were caught by the tests that exercise them. EX05
survived: no runner raised AlphaLab's own error, a test that was added. EX15's
first failure was the import-site scan flagging the mutation's own
``__import__``, because ``run_experiment`` reads records back in submission
order whatever an executor yields. It was restated as a reversed yield, and the
yield order is tested on the executor itself, with EX40 for the cluster. The
test that caught each is recorded in the progress register, in M4's evidence.

M5's series:

* **VD** -- WS-24 and WS-06, ADR-0073: validation designs, their windows and
  folds; CPCV's splits and paths; the ledger's selections and joins; the
  assessment's family and the members it leaves out; selection-aware
  evidence. The plan's four leaks are VD01 (the lockbox reused), VD02 (the
  embargo off), VD03 and VD14 (the warm-up scored) and VD10 (a purge boundary
  off by one).

M5's run caught 35 of 36 on the tree as it stood. VD21 survived: under it, the
cross-validation test's incomplete candidate scored a reduced mean below the
selection's, so nothing it read changed. A candidate strongest on every fold it
completed is now never selected, and VD21 and VD16 were run again: both
caught. VD16 was caught through the pinned walk-forward identity: a fold
selected a strategy failure tied with the squeeze candidate, first of equals.
Its direct test was added beside it. When the stated ``N`` joined the
assessment, VD27 was retargeted, and the assessment's mutations (VD25 to VD32)
were run on the final tree: 8 of 8 caught. The other mutations
target code unchanged since their run. The test that caught each is recorded
in the progress register, in M5's evidence.

M6's series:

* **EC** -- WS-07 and WS-25, ADR-0074 and ADR-0075: the unit-root tests and
  MacKinnon's tables; Engle and Granger, Johansen and the half-life; the VAR's
  criterion and sample; the GARCH family's recursions; the Kalman filter, the
  smoother and the diffuse start; the regime models' recursions, labelling,
  collapse and structural zeros; ARMA's coordinates and likelihood; the
  curvature every likelihood fit shares; Fama-MacBeth; principal components;
  and S-02's screen.

M6's run caught 39 of 40 on the tree as it stood. EC28 survived: flipping the
MA polynomial's sign only mirrors an MA(1)'s coordinate, exactly, so every
case of MA order one or none fitted the same. An MA(2) with complex roots
whose coefficients sum above one, outside the flipped region, was added to
the recovery cases, and EC28 was run again: caught. No first failure read a
clock. The test that caught each is recorded in the progress register, in
M6's evidence.

M7's series:

* **ML** -- WS-08 and WS-09, ADR-0064: the training set's identity, the
  capture's checks, the reference models' arithmetic and refusals, labels'
  barriers, windows, sides and spans, point-in-time panels -- what they know
  by an instant, their purge ends and their lineage -- the samplers and
  successive halving, candidates' scores, and Feature Store's as-of reads.

M7's first run (ML01 to ML35) caught 33 of 35 on the working tree, and one of
those catches was false:

* **ML20's mutant called ``bisect_left``**, which ``labels.py`` never imports,
  so every test it failed raised a ``NameError``. It was restated in the
  module's own names, and a sweep of every mutation in the table for names
  their modules lack found no other.
* **ML08 survived.** Newton's method converges quadratically, so at the
  suite's tolerance of 1e-12 a stop at a thousand times it fell on the same
  step. A test now reads each step's change from the refusal of a fit one
  step short, and holds the fit to stop at the first step within a tolerance
  set between two changes.
* **ML32 survived.** Every candidate the suite failed, failed in every fold, so
  the mean over the folds it completed was still none. A runner that fails
  one candidate in one fold was added.

ML08, ML20 and ML32 were run again: all caught. ML18's first failure is the
end-to-end panel's ``IndexError``, the mutant reading a close past the
series' last; the volatility estimate is now also checked against closes
continuing past its event, and fails by value. ML03 is caught by the
refusal's reason: without the kind check, the hyperparameter check still
refuses another kind's bytes, under a message naming the wrong difference. No
first failure read a clock. The test that caught each is recorded in the
progress register, in M7's evidence.

M8's series:

* **XR** -- WS-10, WS-11 and WS-26, ADR-0060 to ADR-0062: ``NEXT_OPEN`` and the
  intraday opening rule, resting remainders and the strict cap, latency
  pricing and its arriving rule, plans with queues, child fills, package
  intents, the conservative builder, and per-venue execution with its routing,
  record and restore.

Reading the series against the suite before its run added two tests:
venues declared without a router at version 9 (XR38), and two contributors'
shares of one parent's child fills. The run (XR01 to XR40, with V02
re-targeted) caught 38 of 41 on 2313baa's tree. Three survived:

* **XR14's check is redundant with the queue's cap** for any policy that
  fills or does not: a child behind its queue fills nothing either way. It
  matters for a venue that refuses or expires whatever it is asked, which the
  check never asks. The queue suite held that for orders; a test now holds it
  for children.
* **XR17's first form changed no output.** It removed the plan's filter after
  each event, and both drivers filter the book again at every boundary a
  caller sees -- each pause and the end. It was restated as the end's filter,
  which a child cancelled by the run's end depends on, and a split after the
  parent's asset's last record now tests it.
* **XR20 cannot move a plan's run**: a plan adopts an answer at its asset's
  next record whatever the step says. ``deliver_child_fills`` is public and
  promises the answer rests; a test now holds that on a run that fills its
  own orders.

The three were caught when run again. M8's one-percent budget then guarded
lines XR04 and XR29 target, so the whole series was run again on the final
tree, f990eca's: all 41 caught. Every first failure was replayed alone under its
mutant and read: most are assertions; XR05, XR31 and XR40 do not raise; XR13
is the mutated refusal itself; XR21 and XR27 leave no refusal to read; XR24
reads a leg's event at an instant that never priced it, and XR36 records a
venue from a refusal's reason -- each the defect's own effect. None is a
``NameError``, and none read a clock. The test that caught each is recorded in
the progress register, in M8's evidence.

M9's series:

* **CR** -- WS-12, ADR-0063: the linear program's certificate, Farkas threshold,
  stall rule, resume, scaling and guard, finish and Phase I; the objective
  protocol's refusals; scenario risk's liftings and limits checked at their
  value; cardinality's names, ties and gap; and the rebalancing strategy's
  triggers, capital, book, execution, records and state.

Its first run (CR01 to CR13) shows why a first failure must be read. Five
linear-program mutants failed first at the end-to-end test's pinned experiment
record, which tests/integration reaches before tests/unit. A pin moves for any
change of the run's bits, not only a wrong one. Each was replayed against the
optimizer's and rebalancing's own tests, without the pin. CR01, CR03, CR07,
CR10 and CR13 were caught there, by the exact vertex enumeration, the captured
programs and the cost-lifting tests. Two were not:

* **CR02 certified a feasible point whatever its gap.** In every test program
  the first feasible candidate happened to be optimal. Budgets too small to
  converge now finish early iterates at vertices that meet every row short of
  the optimum, and a test holds that no such vertex is certified.
* **CR04, which survived, called any positive Farkas margin a proof.** A program
  that misses by half its tolerance has a point within it, so claiming
  infeasibility is false. Three such programs, solved under budgets that send
  them to Phase I, are now held never to be called infeasible.

CR08, a floor in absolute rather than relative terms, moved only the pin: every
other end-to-end check held, and an absolute floor bounds an infeasible
program's growth too. It changes which iterate a construction certifies, not
whether it is right, and is recorded as such. The run was paused for hours by
the machine's sleep, and resumed from CR09 with the two new tests.

The rest of the series caught 43 of 49. The six survivors each lacked the case
that tells the defect apart, and each now has its test:

* **CR09, the overflow guard,** is unreachable from a program: the floor bounds
  an infeasible program's multipliers, and the factorization refuses a matrix
  that has overflowed, even with coefficients of 1e+200. It is held directly,
  with a factor whose answers are infinite.
* **CR14, a one-sided Phase I,** still proves an equality the box keeps above its
  bound, but in 146 iterations against 26. Both directions of an equality's miss
  are now held to a few dozen.
* **CR27, a sliver within the tolerance counted as a name:** a bound now holds
  one at 1e-11.
* **CR37, a distance over the target's assets only:** the threshold test's case
  also moved an asset the target holds, so it fired either way. It now moves
  only the one the target leaves out.
* **CR41, the book read from the fill's quantity rather than the strategy's
  share:** S-10's test never had the two strategies trade one asset in one step,
  so no order was netted. They now do, and the test reads the netted fill.
* **CR50, stale purchases kept:** every later rebalance in the tests split again,
  which overwrote them. One that needs no sale now ends the first's waiting
  purchases.

Six catches were first made by an end-to-end assertion: CR15, CR16, CR21 and
CR49 by the pin, CR20 and CR26 by the limit's test. Each is caught by the
optimizer's or rebalancing's own tests too. The seven survivors, CR02 and CR08
were run again on the final tree: 9 of 9 caught. Every catcher was then replayed
alone under its mutant and read. Each fails by the defect's own effect, and each
passes on the clean tree: mostly assertions, a refusal that no longer raises,
or the error a removed refusal let through (CR18, CR45, CR48 and CR57). None is
a ``NameError``, and none reads a clock.

M10's series:

* **MA** -- WS-13, WS-27, WS-14 and WS-28; ADR-0059, ADR-0065 to ADR-0067, ADR-0076
  and ADR-0077: business days and value dates, a pack's venues and holidays, and
  lot relief; FX deals booked as two currencies, their value dates and
  refusals, a pair's line, pending entries read along their dates, and a
  construction across currencies; curves, the bootstrap, swaps and FRAs,
  floaters, linkers, repos, credit and a rates position's payments; fitted
  smiles, static arbitrage, local volatility, Heston and Monte Carlo,
  continuous futures and forwards.

Its first run caught 81 of 94 on ``c49b8aa``'s tree. Thirteen survived, each lacking the
case that tells its defect apart, and each now has its test:

* **MA14, the 30-day rule reaching a 31st day:** no test reacquired on the 30th or
  the 31st day after a sale. One now does both.
* **MA23 to MA25, an outright before the trade day or on a closed day, and an NDF
  that would fix before it is struck:** no test dealt one. Each is refused by name.
* **MA58, a floating spread dropped:** no swap carried one. Ten basis points now
  cost the floating leg's own annuity, to the identity's measured floor.
* **MA61, an FRA's known fixing projected:** no FRA was valued between its fixing
  and its start. One now reads the fixing supplied, by hand, and is refused
  without it.
* **MA73, MA74 and MA76, a linker's payments on the run's path:** TD-93 decided
  that a payment reads only the prints published by its instant, the latest of
  each month, and no test held a linker's payments at all. Its coupons and
  principal are now booked by hand from prints revised before a payment and after.
* **MA77, a quote's weight left out of a fit's value:** every test smile weighed
  its quotes alike. An outlier at a millionth of the weight now leaves the smile
  recovered.
* **MA82, MA83 and MA85, the surface's edges:** a violation reaching the grid's
  last point, local volatility before the first expiry -- read only on flat
  slices, where the scaling cancels -- and a local variance that is not positive.
  Each now has its case.

The thirteen were run again on the final tree: all caught. Every first failure was
replayed alone under its mutant and read. Each fails by the defect's own effect, and
none is a ``NameError`` or reads a clock: mostly assertions on a value or a refusal;
a fill the account cannot pay (MA17, MA20, MA27, MA30); a root not bracketed (MA56);
a curve read before its date, the effect of projecting what is known (MA57, MA59).
Five were caught first by the Monte Carlo pricer's bit pin, which moves for any
change of its bits. MA87 is caught by the price against Black and Scholes too, MA88
and MA89 by a knock-in and its knock-out summing to the vanilla, and MA90 and MA91 by
two paths rebuilt by hand, added for them. The test that caught each is recorded in
the progress register, in M10's evidence.

M11's series:

* **SP** -- WS-15, WS-09 and WS-25; ADR-0057: the incremental evaluator's exact
  window sum and its tiers, its kernels, its time order, its remembered failure
  and its captured state; characteristic-sorted portfolios, their weights, skips,
  identity and lag; the array backend's handoff and the cross-check; screening's
  accounting and its cross-check; the columnar table; and the identifiers the
  spine mints (SP01 to SP38). SP39 to SP141 are the spine's speed-ups, TD-126 to
  TD-145, one defect for each rule a speed-up keeps: a state copied by its
  dictionary and built through its slots, the risk refresh's day, identifiers
  drawn a batch at a time, an order submitted and accepted in one state, the cost
  model kept for a simulator's roles, the book's marks, the accounting context's
  switches, what a quiet record skips, a capture's writing and its series, what
  a run asks of every record, and the states a record fuses.

Writing the series found one guard that no mutation could reach: the exact sum's
second tier never meets a zero, so its signed-zero guard was unreachable (its
bound is at least ``(n - 1) * 2**-1074`` there). The guard was removed, with the
reason in its place, and SP03 mutates the third tier instead.

The series ran on ``f929cfb``'s tree, the final one, with the six earlier
mutations whose code M11 rewrote (M08, T08, V01, V13, W01 and Y50, re-targeted
above): 147 of 147 caught. Every first failure was replayed alone under its
mutant and read. Each passes on the clean tree and fails by the defect's own
effect, and none is a ``NameError`` or reads a clock. Eight were first caught
as ``test_phase5_interactions``' collection: it imports, through the surface
feeds, the option book ``test_margin_option_repricing`` runs at import, and that
run fails. SP57 fails ``alphalab``'s own import, where ``order_terms`` builds its
default terms. Two fail their first catcher only once earlier tests have left
state -- SP36 a forked child's leftover draws, SP51 a kept cost model -- and the
tests named for each catch it alone.

Twenty-seven were first caught by a pin -- a pinned identity or value table,
which moves for any change of its bits. Each was replayed with every pin it
reached deselected, frozen payloads among them, or against the tests written
for its rule. Twenty-four are caught by a test of behaviour. SP76, SP77 and SP135 were
caught by pins alone -- a resync that computes in a context user code changed,
and an approved order's judgement dropped from the state -- and each now has a
test that fails by its own effect: a book valued at three digits, and an order
whose decision the risk history lacks. The test that caught each is recorded in
the progress register, in M11's evidence.

M12's series:

* **EP** -- WS-16, WS-18 and WS-05; ADR-0069, ADR-0078 and TD-148: the episode
  driver's refusals of what it was not given, its name, its period, its draw,
  its warm-up, its reward, its insolvency and its counts (EP01 to EP21); the
  protocol's observations, action spaces and intents, an observation's values
  and weights, and a policy traded, recorded and restored (EP22 to EP46); path
  stresses' declarations and names, their application on a price's grid, a
  break's anchor, permutations and moves, schedule shocks, the stressed data's
  name, and a stress family's experiments, refusals, identity and counts (EP47
  to EP77); evaluation by regime, its decodings, labels, figures and name (EP78
  to EP91); and a spawned worker's collector, back on and its start frozen (EP92
  and EP93).

Writing the series found one defect no mutation could reach: a correlation
break scaled the path after its window by the window's end over the base's, a
factor of one by construction, since the rebuilt path is carried at full
precision. EP64 mutates the break's moves instead. Fifteen mutations were
predicted to survive the tests then written -- an environment named by its
data's name (EP07) or drawing past its period (EP11), a step's fills counted
from the run's start (EP19), values named feature by feature (EP38), a restored
policy strategy's lost observations (EP43), a policy recorded beside a name
that is not a digest (EP44) or restored by one that is not an artifact id
(EP46), a break's seed outside its name (EP54), a price rounded half up (EP56),
a break anchored at the last price (EP62), a family over a schedule its
experiment does not bind (EP75), its identity blind to its scenarios' records
(EP76) or counting recorded trials as completed (EP77), a tie going to the
higher state (EP78), and a flat period counted as a hit (EP86). Each has a
test, written before the run, that passes on the clean tree and fails under its
mutant. EP92 and EP93 are caught by the test written with TD-148.

The series ran on ``44eaada``'s tree: 91 of 93 caught. Every first failure was
replayed alone under its mutant, on the tree after it, and read. Each passes on
the clean tree and fails by the defect's own effect -- a refusal no longer
made, a value moved, a refusal's message changed, EP36's book weighed at no
value dividing by zero -- and none is a ``NameError``, a pin or a clock. Every
first failure is in a test of the mutated module's own rules.

The two survivors were checks that a second validator also made. A regime's
volatility and Sharpe ratio go through ``research.metrics``, which refuses a
bool year and a rate that is not finite, so the tests, whose regimes each held
two periods or more, passed under EP90 and EP91. Where every regime holds one
period, no statistic reads them and these checks stand alone. A test of that
case now catches both: EP90 by an infinite rate reaching the report's identity,
EP91 by a bool taken as one period a year.

M13's series:

* **RL** -- the guarded release (WS-29, ADR-0071): the draft-assets guard, the
  release environment, the rehearsal, release builds and the record.
* **VC** -- venue controls delivered during a run (WS-22, FUT-044).
* **HL** -- a strategy's own position on its context (TD-153).
* **LB** -- the researcher's entry module (WS-19, ADR-0068).
* **CP** -- composition (TD-150).
* **CB** -- the capture's batched reading (TD-154).

The series ran on ``8bdf253``'s tree, from a clean clone and an environment of
its own, with M12's EP35 to EP40, EP90 and EP91: 52 of M13's 62 caught. Every
first failure was read, each a test of the mutated rule. VC11 and CB03, caught
first by the pinned assessment identity, and CB05, caught first by a comparison
of two runs of the same mutated code, are each caught by their own rules' tests
when replayed: ``test_deliveries_are_kept_with_their_provenance_and_written_only_when_made``
and the batched-reading tests. Ten survived, and each now has a test that fails
under its mutant:

* RL11 and RL16 -- a checksum file naming other files, a record stating other
  checksums: each is also refused by comparison with what the approving
  preflight kept, so the tests give the guard a preflight that kept the same
  inconsistent file. RL19 -- a release found for another tag -- had no test.
* CP02 -- a tie across the count; HL05 -- a book holding an asset it does not
  trade; LB01 -- a boolean benchmark; LB02 -- a store over a missing directory;
  VC07 -- a control dated before the run's last event; VC12 -- a control at a
  record's instant scheduled after that record.
* VC01 -- a delivery taking effect at the later of its instant and its
  knowledge. For halts and bands the knowledge filter makes the later of the
  two redundant; it shows in a reference's ordering against a declared one,
  which the test holds.

The ten, and VC06, VC11, HL01 and HL02, whose targets the depth work changed,
re-ran on the final tree with After M13's series below.

After M13's series:

* **DP** -- the depth path (WS-17, ADR-0070, TD-155 to TD-157): the replay's
  refusals and its arithmetic, the engine's publication, the price gate, the
  queue models over depth, the hook and topic, the market view's book and the
  reader of depth tables.

Each of the 29 was read against the tests before the run, and all were
predicted caught. The series ran on ``e392c55``'s tree, the final one, from a
clean clone and an environment of its own, with M13's ten survivors and the
four M13 mutations whose targets the depth work changed: 43 of 43 caught. Every
first failure was read, each a test of the mutated rule: the oracles of
``test_depth_replay``, the queue models' hand-worked scenarios, the reader's
refusals, the depth backtest, the routing pin, the guide's recipes and the
market-making study. DP15 and DP29 are first caught where
``test_depth_replay_resumes`` builds its replay at import, by the defect's own
refusal -- an order the book no longer holds, a depth record not published --
and the tests of each rule catch them too. VC11 is again first caught by the
pinned assessment identity and caught by its own test when replayed. RL11,
RL16, RL19, CP02, HL05, LB01, LB02, VC01, VC07 and VC12 are each caught by the
test written for it.
"""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


V41 = _load("mutation_v4_1", Path(__file__).with_name("mutation_v4_1.py"))
Mutation: Any = V41.Mutation

_SCHEDULE = "alphalab/backtesting/schedule.py"
_TRACKER = "alphalab/experiment_tracking/tracker.py"
_CLUSTER = "alphalab/cloud_research/cluster.py"
_TRANSPORT = "alphalab/marketdata/transport.py"
_PREFLIGHT = "docs/audit/scripts/release_preflight.py"
_CHECKPOINT = "alphalab/runtime/checkpoint.py"
_PROVENANCE = "alphalab/backtesting/provenance.py"
_MANIFEST = "alphalab/lifecycle/reproducibility.py"

#: M0's behaviour, one rule each.
V43_M0: tuple[Any, ...] = (
    # --- J: the v4.2.1 payloads, and the schedule's digest (WS-01, GAP-07, R53-6)
    Mutation(
        "J01",
        "a schedule's digest changes its separator",
        _SCHEDULE,
        '            line = f"{entry.kind.value}|{entry.at!r}|{serialize(entry.item)}\\n"\n',
        '            line = f"{entry.kind.value};{entry.at!r};{serialize(entry.item)}\\n"\n',
    ),
    Mutation(
        "J02",
        "a schedule kind's persisted value is renamed",
        _SCHEDULE,
        '    RATE = "rate"\n',
        '    RATE = "fx_rate"\n',
    ),
    Mutation(
        "J03",
        "a registry's digest hashes another rendering of its terms",
        "alphalab/instrument/snapshot.py",
        '    return hashlib.sha256(serialize(capture(registry)).encode("utf-8")).hexdigest()\n',
        '    return hashlib.sha256(repr(capture(registry)).encode("utf-8")).hexdigest()\n',
    ),
    Mutation(
        "J04",
        "a paused replay's recorded registry digest is not read back",
        "alphalab/backtesting/replay_snapshot.py",
        "        instruments_digest=as_optional_str(\n"
        '            require(payload, "instruments_digest"), "instruments_digest"\n'
        "        ),\n",
        "        instruments_digest=None,\n",
    ),
    # --- K: an unseeded scope is isolated; registries derive their ids (DET-007, D-54-7)
    Mutation(
        "K01",
        "an unseeded scope inherits the stream around it again",
        "alphalab/common/ids.py",
        "    return use_id_source(id_source(seed))\n",
        "    return use_id_source(id_source(seed) if seed is not None else _ID_SOURCE.get())\n",
    ),
    Mutation(
        "K02",
        "a tracker run's id forgets its place in the tracker",
        _TRACKER,
        '            f"sequence={len(tracker.runs)}",\n',
        '            "sequence=0",\n',
    ),
    Mutation(
        "K03",
        "a tracker run's parameters enter its id in the order they were given",
        _TRACKER,
        '            f"parameters={_canonical(dict(parameters))}",\n',
        '            f"parameters={dict(parameters)}",\n',
    ),
    Mutation(
        "K04",
        "a tracker run's tags do not enter its id",
        _TRACKER,
        '            f"tags={_canonical(dict(tags) if tags else {})}",\n',
        '            "tags={}",\n',
    ),
    Mutation(
        "K05",
        "a research job's id forgets its place in the cluster",
        _CLUSTER,
        '            f"sequence={distributed.statistics.total_jobs_submitted}",\n',
        '            "sequence=0",\n',
    ),
    # --- L: the HTTP transport opens http and https only (SEC-002)
    Mutation(
        "L01",
        "the transport admits file:// again",
        _TRANSPORT,
        '_HTTP_SCHEMES: Final = frozenset({"http", "https"})\n',
        '_HTTP_SCHEMES: Final = frozenset({"http", "https", "file"})\n',
    ),
    Mutation(
        "L02",
        "the transport opens a URL without checking it",
        _TRANSPORT,
        "        _require_http(url)\n",
        "        pass\n",
    ),
    Mutation(
        "L03",
        "a redirect to ftp:// is followed",
        _TRANSPORT,
        "            if urlsplit(target).scheme not in _HTTP_SCHEMES:\n",
        '            if urlsplit(target).scheme in {"file", "data"}:\n',
    ),
    Mutation(
        "L04",
        "a URL that names no host is opened",
        _TRANSPORT,
        "    if not parts.hostname:\n",
        "    if False:\n",
    ),
    # --- N: artifacts held to their commit; the build reproduced (WS-29)
    Mutation(
        "N01",
        "a packaged file that differs from the commit passes",
        _PREFLIGHT,
        "        name for name in packaged.keys() & committed.keys() if packaged[name] != "
        "committed[name]\n",
        "        name for name in packaged.keys() & committed.keys() if False\n",
    ),
    Mutation(
        "N02",
        "the sdist's licence is treated as generated",
        _PREFLIGHT,
        '_GENERATED = frozenset({"PKG-INFO"})\n',
        '_GENERATED = frozenset({"PKG-INFO", "LICENSE"})\n',
    ),
    Mutation(
        "N03",
        "only the sdist is rebuilt and compared",
        _PREFLIGHT,
        "        for name in (sdist_name, wheel_name):\n",
        "        for name in (sdist_name,):\n",
    ),
    Mutation(
        "N04",
        "the distributions check never rebuilds",
        _PREFLIGHT,
        "            found, log = reproduction_problems(dist, version, source[0], sys.executable, "
        "root=root)\n",
        "            found, log = [], []\n",
    ),
    Mutation(
        "N05",
        "the record does not name its commit",
        _PREFLIGHT,
        '    built = [f"Built from commit {source[0]}, tree {source[1]}.", ""] if source is not '
        "None else []\n",
        "    built: list[str] = []\n",
    ),
    # --- O: the corrected statements and the charter stay (WS-20, WS-00)
    Mutation(
        "O01",
        "COMPOSING says a refused amend loses the original again",
        "docs/COMPOSING_STRATEGIES.md",
        "placed. If any of them refuses it, the original keeps working with its\n",
        "placed. If any of them refuses it, the original is gone, with its\n",
    ),
    Mutation(
        "O02",
        "ROADMAP calls the engine complete and frozen again",
        "ROADMAP.md",
        "What v4.0 froze is the contract, not the capability: one execution spine with\n",
        "At v4.0 that engine is complete and frozen: one execution spine with\n",
    ),
    Mutation(
        "O03",
        "ARCHITECTURE's status section loses the current minor release",
        "docs/ARCHITECTURE.md",
        "**v4.2** (v4.1.1 and v4.2.0) moved no boundary. One `RunSchedule` applies every\n",
        "v4.1.1 and v4.2.0 moved no boundary. One `RunSchedule` applies every\n",
    ),
)

#: M1's behaviour, one rule each (ADR-0053).
V43_M1: tuple[Any, ...] = (
    Mutation(
        "P01",
        "a cursor given the binding a run was given checks nothing",
        _SCHEDULE,
        "        if expected is not None:\n",
        "        if False:\n",
    ),
    Mutation(
        "P02",
        "a checkpoint chain's binding is read and never compared",
        _CHECKPOINT,
        "        verify_schedule_binding(recorded, schedule_binding)\n",
        "        pass\n",
    ),
    Mutation(
        "P03",
        "the scheme's name is rendered into the schedule's digest",
        _SCHEDULE,
        "        digest.update(repr(self.rate_max_age_seconds).encode(DEFAULT_ENCODING))\n",
        "        digest.update((RUN_SCHEDULE_DIGEST_SCHEME + repr(self.rate_max_age_seconds))"
        ".encode(DEFAULT_ENCODING))\n",
    ),
    Mutation(
        "P04",
        "VERIFIED without reading the run's own delivery record",
        _PROVENANCE,
        "    disagreement = _provenance_disagreement(subject.run, effective)\n",
        "    disagreement = None\n",
    ),
    Mutation(
        "P05",
        "an older checkpoint is read as bound to no schedule: a binding invented",
        _CHECKPOINT,
        "    if version != CHECKPOINT_SCHEMA:\n        return None\n",
        "    if version != CHECKPOINT_SCHEMA:\n"
        '        return ScheduleBinding("alphalab.run_schedule.v1", None)\n',
    ),
    Mutation(
        "P06",
        "issuing provenance draws an identifier",
        _PROVENANCE,
        "    disagreement = _provenance_disagreement(result.run, effective)\n",
        '    __import__("alphalab.common.ids", fromlist=["new_id"]).new_id()\n'
        "    disagreement = _provenance_disagreement(result.run, effective)\n",
    ),
    Mutation(
        "P07",
        "provenance of another subject passes: the subject's digest not recomputed",
        _PROVENANCE,
        "    if provenance.subject_kind != kind or provenance.subject_digest != digest:\n",
        "    if provenance.subject_kind != kind:\n",
    ),
    Mutation(
        "P08",
        "a subject with no provenance is reported VERIFIED",
        _PROVENANCE,
        "        return ScheduleVerification.UNRECORDED\n",
        "        return ScheduleVerification.VERIFIED\n",
    ),
    Mutation(
        "P09",
        "a manifest given the run's provenance never checks it",
        _MANIFEST,
        "    if provenance is not None:\n"
        "        _require_provenance_of(result, digest.result_id, provenance, schedule)\n",
        "    if False:\n"
        "        _require_provenance_of(result, digest.result_id, provenance, schedule)\n",
    ),
    Mutation(
        "P10",
        "a version-2 manifest's key does not name its version",
        _MANIFEST,
        "    if identity_version != 1:\n",
        "    if False:\n",
    ),
    Mutation(
        "P11",
        "an unbound checkpoint is written as version 3",
        _CHECKPOINT,
        '        "schema_version": _UNBOUND if schedule is None else CHECKPOINT_SCHEMA,\n',
        '        "schema_version": CHECKPOINT_SCHEMA,\n',
    ),
    Mutation(
        "P12",
        "a run's provenance does not record the registry it held",
        _PROVENANCE,
        "        instruments_digest=_registry_digest(result.run),\n",
        "        instruments_digest=None,\n",
    ),
    Mutation(
        "P13",
        "a rerun's manifest is made under version 1 whatever the original's",
        "alphalab/lifecycle/rerun.py",
        "            identity_version=manifest.identity_version,\n",
        "            identity_version=1,\n",
    ),
    Mutation(
        "P14",
        "a version-2 rerun of a version-1 original is compared by version 2's rules",
        _MANIFEST,
        '        if label == "instruments" and _by_version_1(original, rerun):\n',
        "        if False:\n",
    ),
)

_LINALG = "alphalab/common/linalg.py"
_OPTIMIZE = "alphalab/common/optimize.py"
_SELECTION = "alphalab/research/selection.py"
_SNOOPING = "alphalab/research/data_snooping.py"
_DAYCOUNT = "alphalab/conventions/daycount.py"

#: M2's behaviour, one rule each.
V43_M2: tuple[Any, ...] = (
    # --- Q: the numerical foundation (WS-03, ADR-0058)
    Mutation(
        "Q01",
        "a Cholesky pivot exactly at the floor is factored",
        _LINALG,
        "                if total <= floor:\n",
        "                if total < floor:\n",
    ),
    Mutation(
        "Q02",
        "an implicit QL rotation turns the eigenvectors the wrong way",
        _LINALG,
        "                vectors[i] = [cosine * x - sine * y"
        " for x, y in zip(first, second, strict=True)]\n",
        "                vectors[i] = [cosine * x + sine * y"
        " for x, y in zip(first, second, strict=True)]\n",
    ),
    Mutation(
        "Q03",
        "eigenvalues come smallest first",
        _LINALG,
        "    order = sorted(range(size), key=lambda index: diagonal[index], reverse=True)\n",
        "    order = sorted(range(size), key=lambda index: diagonal[index])\n",
    ),
    Mutation(
        "Q04",
        "a vector's largest component is made negative",
        _LINALG,
        "    if vector[leading] < 0.0:\n",
        "    if vector[leading] > 0.0:\n",
    ),
    Mutation(
        "Q05",
        "a zero singular value's column is normalized by zero",
        _LINALG,
        "        if norms[index] > 0.0:\n",
        "        if norms[index] >= 0.0:\n",
    ),
    Mutation(
        "Q06",
        "the pseudo-inverse inverts a singular value at its cutoff",
        _LINALG,
        "    rank = sum(1 for value in values if value > threshold)\n",
        "    rank = sum(1 for value in values if value >= threshold)\n",
    ),
    Mutation(
        "Q07",
        "the factorization moved from the optimizer forgets its size in the floor",
        _LINALG,
        "    floor = size * _EPSILON * largest\n",
        "    floor = _EPSILON * largest\n",
    ),
    Mutation(
        "Q08",
        "a Cholesky back substitution reads the factor untransposed",
        _LINALG,
        "                forward[row] - math.fsum(lower[k][row] * solution[k]"
        " for k in range(row + 1, size))\n",
        "                forward[row] - math.fsum(lower[row][k] * solution[k]"
        " for k in range(row + 1, size))\n",
    ),
    Mutation(
        "Q09",
        "a convergence report accepts a criterion that was not met",
        "alphalab/common/convergence.py",
        "            math.isfinite(self.reached) and 0.0 <= self.reached <= self.tolerance\n",
        "            math.isfinite(self.reached) and 0.0 <= self.reached\n",
    ),
    Mutation(
        "Q10",
        "a Kronrod weight is wrong in its sixteenth digit",
        "alphalab/common/quadrature.py",
        '    "0.022935322010529224963732008058970",\n',
        '    "0.022935322010529324963732008058970",\n',
    ),
    Mutation(
        "Q11",
        "an interval too narrow to resolve is halved anyway, onto its endpoint",
        "alphalab/common/quadrature.py",
        "        if not (_resolvable(left, middle) and _resolvable(middle, right)):\n",
        "        if False:\n",
    ),
    Mutation(
        "Q12",
        "Brent's bracket is not kept around the sign change",
        _OPTIMIZE,
        "        if (fb > 0.0) == (fc > 0.0):\n",
        "        if False:\n",
    ),
    Mutation(
        "Q13",
        "the line search's curvature condition demands an exact minimum",
        _OPTIMIZE,
        "CURVATURE: Final = 0.9\n",
        "CURVATURE: Final = 0.0\n",
    ),
    Mutation(
        "Q14",
        "L-BFGS-B's Cauchy point pins a variable to the wrong bound",
        _OPTIMIZE,
        "        cauchy[b] = highs[b] if direction[b] > 0.0 else lows[b]\n",
        "        cauchy[b] = lows[b] if direction[b] > 0.0 else highs[b]\n",
    ),
    Mutation(
        "Q15",
        "a central difference takes an absolute step",
        _OPTIMIZE,
        "        width = step * max(1.0, abs(coordinate))\n",
        "        width = step\n",
    ),
    Mutation(
        "Q16",
        "a class-3 value enters an estimate's identity",
        "alphalab/common/estimate.py",
        "    if estimate.numerical_class.identity_bearing:\n",
        "    if True:\n",
    ),
    Mutation(
        "Q17",
        "an integer setting renders as the float it equals",
        "alphalab/common/estimate.py",
        '        return f"int:{value}"\n',
        '        return f"float:{float(value)!r}"\n',
    ),
    Mutation(
        "Q18",
        "the normal CDF loses its lower tail again (NUM-017)",
        "alphalab/common/statistics.py",
        "    if x < 0.0:\n",
        "    if x < -1e300:\n",
    ),
    Mutation(
        "Q19",
        "the distributions' stated criterion is loosened to a millionth",
        "alphalab/common/distributions.py",
        "RELATIVE_TOLERANCE: Final = 4.0 * sys.float_info.epsilon\n",
        "RELATIVE_TOLERANCE: Final = 1e-6\n",
    ),
    # --- R: the selection statistics (WS-06, ADR-0054)
    Mutation(
        "R01",
        "PBO no longer counts a selection at the median",
        _SELECTION,
        "        if doubled <= matrix.trials + 1:\n",
        "        if doubled < matrix.trials + 1:\n",
    ),
    Mutation(
        "R02",
        "out-of-sample ranks ignore ties",
        _SELECTION,
        "        doubled = 2 * below + equal + 1\n",
        "        doubled = 2 * below + 2\n",
    ),
    Mutation(
        "R03",
        "the in-sample best is the last of equal trials",
        _SELECTION,
        "        best = max(trials, key=lambda trial: in_sample[trial])\n",
        "        best = max(reversed(trials), key=lambda trial: in_sample[trial])\n",
    ),
    Mutation(
        "R04",
        "Trim.OLDEST drops the newest periods",
        _SELECTION,
        "    start = leftover if trim is Trim.OLDEST else 0\n",
        "    start = 0\n",
    ),
    Mutation(
        "R05",
        "a trial matrix accepts a repeated label",
        _SELECTION,
        "        if len(set(labels)) != len(labels):\n",
        "        if False:\n",
    ),
    Mutation(
        "R06",
        "MinTRL rewards negative skewness",
        _SELECTION,
        "    spread = 1.0 - skewness * sharpe + (kurtosis - 1.0) / 4.0 * sharpe * sharpe\n",
        "    spread = 1.0 + skewness * sharpe + (kurtosis - 1.0) / 4.0 * sharpe * sharpe\n",
    ),
    Mutation(
        "R07",
        "the autocovariances are summed without Bartlett's weights",
        _SELECTION,
        "        weight = 1.0 - lag / (lags + 1)\n",
        "        weight = 1.0\n",
    ),
    Mutation(
        "R08",
        "the Reality Check's bootstrap is not centred",
        _SNOOPING,
        "        if max(root * (b - m) for b, m in zip(row, means, strict=True)) >= statistic\n",
        "        if max(root * b for b, m in zip(row, means, strict=True)) >= statistic\n",
    ),
    Mutation(
        "R09",
        "SPA's lower recentering takes the negative part",
        _SNOOPING,
        '        "lower": [max(m, 0.0) for m in means],\n',
        '        "lower": [min(m, 0.0) for m in means],\n',
    ),
    Mutation(
        "R10",
        "SPA's consistent threshold is on the wrong side of zero",
        _SNOOPING,
        '        "consistent": [m if m >= -deviations[k] * factor else 0.0'
        " for k, m in enumerate(means)],\n",
        '        "consistent": [m if m >= deviations[k] * factor else 0.0'
        " for k, m in enumerate(means)],\n",
    ),
    Mutation(
        "R11",
        "a stationary-bootstrap block stops advancing",
        "alphalab/research/perturbation.py",
        "                current = (current + 1) % count\n",
        "                current = current % count\n",
    ),
    Mutation(
        "R12",
        "the bootstrap's hash stream changes scheme silently",
        "alphalab/research/perturbation.py",
        'STATIONARY_BOOTSTRAP_SCHEME: Final = "alphalab.stationary_bootstrap.v1"\n',
        'STATIONARY_BOOTSTRAP_SCHEME: Final = "alphalab.stationary_bootstrap.v2"\n',
    ),
    # --- S: the world's day counts (WS-13, N21, GAP-36)
    Mutation(
        "S01",
        "30E/360 keeps an end day of 31",
        _DAYCOUNT,
        "        d1, d2 = min(start.day, 30), min(end.day, 30)\n",
        "        d1, d2 = min(start.day, 30), end.day\n",
    ),
    Mutation(
        "S02",
        "30E/360 (ISDA) forgets the February termination date",
        _DAYCOUNT,
        "        february_termination = end == stated.termination and end.month == 2\n",
        "        february_termination = False\n",
    ),
    Mutation(
        "S03",
        "ACT/ACT (ISDA) divides a leap year by 365",
        _DAYCOUNT,
        "                (boundary - cursor).days, 366 if calendar.isleap(cursor.year) else 365\n",
        "                (boundary - cursor).days, 365\n",
    ),
    Mutation(
        "S04",
        "an ICMA accrual outside its coupon period is measured anyway",
        _DAYCOUNT,
        "    if not period_start <= start <= end <= period_end:\n",
        "    if False:\n",
    ),
    Mutation(
        "S05",
        "ACT/365L applies its annual rule to semi-annual coupons",
        _DAYCOUNT,
        "        if stated.frequency == 1:\n",
        "        if stated.frequency == 2:\n",
    ),
    Mutation(
        "S06",
        "NL/365 counts every 29 February",
        _DAYCOUNT,
        "        if calendar.isleap(year) and start < date(year, 2, 29) <= end:\n",
        "        if False:\n",
    ),
    Mutation(
        "S07",
        "BUS/252 counts the weekend",
        _DAYCOUNT,
        "        if day.weekday() not in weekend and day not in holidays:\n",
        "        if day not in holidays:\n",
    ),
    Mutation(
        "S08",
        "a term the basis does not use is ignored",
        _DAYCOUNT,
        "    if unused:\n",
        "    if False:\n",
    ),
    Mutation(
        "S09",
        "a daily accrual takes a basis with no single year",
        _DAYCOUNT,
        "    days_in_year(basis)\n",
        "    return None\n",
    ),
    Mutation(
        "S10",
        "a bond does not pass its coupon period to ICMA",
        "alphalab/macro/bond.py",
        "    needed = required_terms(bond.day_count)\n",
        "    needed: frozenset[str] = frozenset()\n",
    ),
    Mutation(
        "S11",
        "borrow terms accept a basis that cannot weight a day",
        "alphalab/instrument/borrow.py",
        "            require_accrual_basis(self.day_count)\n",
        "            pass\n",
    ),
)


#: v4.1's mutations whose patterns v4.2.0's restructuring moved: the same defect, now.
RETARGETED: dict[str, Any] = {
    # M13 (ADR-0071): a release build's settings join the isolated environment.
    "B06": Mutation(
        "B06",
        "an inherited PYTHONPATH reaches the fresh environment's interpreter (PKG-003)",
        "docs/audit/scripts/release_preflight.py",
        "        env={**isolated_environment(), **(settings or {})},\n",
        "        env={**os.environ, **(settings or {})},\n",
    ),
    "X15": Mutation(
        "X15",
        "an observation delivered before the records of its own instant (OFE-009)",
        _SCHEDULE,
        "    ScheduleKind.OBSERVATION: SchedulePlace.AFTER_RECORDS,\n",
        "    ScheduleKind.OBSERVATION: SchedulePlace.BEFORE_RECORDS,\n",
    ),
    "A04": Mutation(
        "A04",
        "a pause closes the open instant's slice early",
        "alphalab/backtesting/replay.py",
        "                return PausedReplay(state, paused, position, schedule, book, queue)\n",
        "                return PausedReplay(\n"
        "                    RunEngine.close_slice(state, context_factory, inputs.rates),\n"
        "                    paused, position, schedule, book, queue,\n"
        "                )\n",
    ),
    "G02": Mutation(
        "G02",
        "a continuation broken by a trailing space",
        "docs/INTEGRATION.md",
        'curl -fsSLO "${RELEASE}/SHA256SUMS-4.2.1"\n',
        'curl -fsSLO \\ \n  "${RELEASE}/SHA256SUMS-4.2.1"\n',
    ),
    # M9 (ADR-0063): construct's last branch is the objective protocol's now --
    # the method an objective of the protocol was admitted to -- so the final
    # result is anchored on that line. M11 (TD-117): the result passes through
    # _through, which names a backend's.
    "Y50": Mutation(
        "Y50",
        "a structure solved densely answers as the matrix's problem (PRF-013)",
        "alphalab/portfolio_optimizer/construction.py",
        (
            "        outcome = admitted(problem, compiled)\n"
            "    return _through(\n"
            "        _result(stated, method, outcome, compiled, "
            "evidence.pivot_ratio, expected), backend\n"
        ),
        (
            "        outcome = admitted(problem, compiled)\n"
            "    return _through(\n"
            "        _result(problem, method, outcome, compiled, "
            "evidence.pivot_ratio, expected), backend\n"
        ),
    ),
    # M11 (TD-133): a mark takes nothing pending without sorting it, and the
    # book reads a replaced or re-marked position's old entry once, as old_entry.
    "V01": Mutation(
        "V01",
        "incremental marking forgets pending marks",
        "alphalab/portfolio/engine.py",
        "        pending = state.pending_marks\n        if changed is None:\n",
        "        pending = ()\n        if changed is None:\n",
    ),
    "V15": Mutation(
        "V15",
        "position book keeps a replaced position's totals",
        "alphalab/portfolio/book.py",
        "            totals[previous.currency] = _apply(totals[previous.currency], previous, "
        "old_entry, -1)\n",
        "            pass\n",
    ),
    "W35": Mutation(
        "W35",
        "a same-side re-mark leaves the book's totals (PRF-006)",
        "alphalab/portfolio/book.py",
        "                            old_entry,\n                            entry,\n",
        "                            entry,\n                            entry,\n",
    ),
    # M11 (TD-112): the daily loss is measured in _day_after, which mark and
    # refresh both call; since TD-127 its zero is the module's constant.
    "V13": Mutation(
        "V13",
        "daily loss never maintained",
        "alphalab/risk/engine.py",
        "        daily_loss = max(_ZERO_MONEY, day_start - nav)",
        "        daily_loss = _ZERO_MONEY",
    ),
    # M8 (ADR-0060): the held timings are a set since NEXT_OPEN joined NEXT_EVENT.
    "V02": Mutation(
        "V02",
        "NEXT_EVENT fills at the deciding event",
        "alphalab/runtime/_pipeline/routing.py",
        "        if rest or current.config.fill_timing in _HELD_TIMINGS:\n",
        "        if rest:\n",
    ),
    # M11 (GAP-34): moved with the execution pipeline's helpers to
    # alphalab/runtime/_pipeline, the same text in the module that now holds it.
    "M07": Mutation(
        "M07",
        "risk rejection does not release reservation",
        "alphalab/runtime/_pipeline/routing.py",
        (
            "            dropped.append((request, decision.reason))\n"
            "            current = _retire_dropped_request(current, request.order_id, instant)\n"
            "            continue\n"
        ),
        "            dropped.append((request, decision.reason))\n            continue\n",
    ),
    "M08": Mutation(
        "M08",
        "quote price uses bid not mid",
        "alphalab/runtime/_pipeline/records.py",
        # TD-140: the divisor is the module's constant.
        "mid = ACCOUNTING_CONTEXT.divide(ACCOUNTING_CONTEXT.add(quote.bid, quote.ask), _TWO)",
        "mid = quote.bid",
    ),
    "M20": Mutation(
        "M20",
        "unpriced request not dropped (price 0 order)",
        "alphalab/runtime/_pipeline/routing.py",
        "        if request.asset_id not in current.market_prices:",
        "        if False and request.asset_id not in current.market_prices:",
    ),
    "V05": Mutation(
        "V05",
        "long-only ignores working orders",
        "alphalab/runtime/_pipeline/risk_checks.py",
        "                total, remaining if order.side is CoreSide.BUY else -remaining\n",
        "                total, 0 * remaining\n",
    ),
    "V10": Mutation(
        "V10",
        "pipeline currency not the account's",
        "alphalab/runtime/_pipeline/model.py",
        '            object.__setattr__(self, "currency", self.account.base_currency)',
        '            object.__setattr__(self, "currency", "USD")',
    ),
    "W08": Mutation(
        "W08",
        "a buy limit fills at an open above its limit (EXE-003)",
        "alphalab/runtime/_pipeline/venues.py",
        "            return min(bar.open, limit) if bar.low <= limit else None\n",
        "            return max(bar.open, limit) if bar.low <= limit else None\n",
    ),
    "W09": Mutation(
        "W09",
        "a sell limit crosses on a lower bid (EXE-003)",
        "alphalab/runtime/_pipeline/venues.py",
        "        crossed = quote.ask <= limit if buy else quote.bid >= limit\n",
        "        crossed = quote.ask <= limit if buy else quote.bid <= limit\n",
    ),
    "W10": Mutation(
        "W10",
        "a buy stop triggers below its stop (EXE-003)",
        "alphalab/runtime/_pipeline/venues.py",
        "    reached = observed >= stop if buy else observed <= stop\n",
        "    reached = observed <= stop if buy else observed <= stop\n",
    ),
    "X43": Mutation(
        "X43",
        "a kept bucket gross leaves out working orders (v3.12 stress finding)",
        "alphalab/runtime/_pipeline/risk_checks.py",
        (
            "        for asset_id in working:\n"
            "            if instruments.label_of(asset_id, dimension) != label:\n"
        ),
        (
            "        for asset_id in ():\n"
            "            if instruments.label_of(asset_id, dimension) != label:\n"
        ),
    ),
    "X44": Mutation(
        "X44",
        "totals kept for one registry read under another (v3.12 stress finding)",
        "alphalab/runtime/_pipeline/risk_checks.py",
        "    if groups is None or groups.source is not instruments:\n",
        "    if groups is None:\n",
    ),
    "Z08": Mutation(
        "Z08",
        "a whole-unit run's partial fill left fractional (EXE-011)",
        "alphalab/runtime/_pipeline/values.py",
        "    if not whole_units or decision.status is not FillStatus.PARTIAL_FILL:\n",
        "    if True:\n",
    ),
    # M11 (TD-138): allocation's zero is the module's constant.
    "W01": Mutation(
        "W01",
        "a reduction commits its whole notional (ALC-007)",
        "alphalab/allocation/engine.py",
        "                adding = max(_ZERO, after - abs(held))\n",
        "                adding = abs_qty\n",
    ),
}

_RETENTION = "alphalab/runtime/retention.py"
_PIPELINE = "alphalab/runtime/execution_pipeline.py"
# M11 (GAP-34): the pipeline's helpers, in the modules that now hold them.
_PIPE_AMENDMENTS = "alphalab/runtime/_pipeline/amendments.py"
_PIPE_AUCTIONS = "alphalab/runtime/_pipeline/auctions.py"
_PIPE_CALENDARS = "alphalab/runtime/_pipeline/calendars.py"
_PIPE_CASH = "alphalab/runtime/_pipeline/cash.py"
_PIPE_INSTRUMENTS = "alphalab/runtime/_pipeline/instruments.py"
_PIPE_PACKAGES = "alphalab/runtime/_pipeline/packages.py"
_PIPE_REPORTS = "alphalab/runtime/_pipeline/reports.py"
_PIPE_RETENTION = "alphalab/runtime/_pipeline/retention.py"
_PIPE_RISK_SYNC = "alphalab/runtime/_pipeline/risk_sync.py"
_PIPE_ROUTING = "alphalab/runtime/_pipeline/routing.py"
_PIPE_VENUES = "alphalab/runtime/_pipeline/venues.py"
_PIPE_WORKING = "alphalab/runtime/_pipeline/working.py"
_RUN_SNAPSHOT = "alphalab/runtime/snapshot.py"
_CAPTURE = "alphalab/backtesting/capture.py"
_ENGINE = "alphalab/backtesting/engine.py"
_BRIDGE = "alphalab/lifecycle/selection.py"
_MEMBERSHIP = "alphalab/instrument/membership.py"
_REGISTRY = "alphalab/instrument/registry.py"
_INSTRUMENT_SNAPSHOT = "alphalab/instrument/snapshot.py"
_VIEWS = "alphalab/runtime/context_views.py"
_BIAS = "alphalab/research/bias.py"
_PACKS = "alphalab/data/packs.py"

V43_M3: tuple[Any, ...] = (
    # --- T: capture, its trace, keep_equity, the selection bridge (WS-04, WS-06)
    Mutation(
        "T01",
        "keep_equity is ignored: the equity curve is trimmed with the results",
        _PIPE_RETENTION,
        "        bound = policy.equity_bound if name == "
        '"portfolio_snapshots" else policy.results\n',
        "        bound = policy.results\n",
    ),
    Mutation(
        "T02",
        "keep_equity is written into every snapshot, false included",
        _RETENTION,
        '        if self.keep_equity:\n            stored["keep_equity"] = True\n',
        '        stored["keep_equity"] = self.keep_equity\n',
    ),
    Mutation(
        "T03",
        "a stored keep_equity is read back as false",
        _RUN_SNAPSHOT,
        '    keep_equity = payload.get("keep_equity", False)\n',
        "    keep_equity = False\n",
    ),
    Mutation(
        "T04",
        "keep_equity accepts any value",
        _RETENTION,
        "        if not isinstance(self.keep_equity, bool):\n",
        "        if False:\n",
    ),
    Mutation(
        "T05",
        "the trace starts from the run's own configuration, retention included",
        _CAPTURE,
        "            self._trace = _Trace(_sha256(whole))\n",
        "            self._trace = _Trace(_sha256(configuration))\n",
    ),
    Mutation(
        "T06",
        "the trace leaves out the order events",
        _CAPTURE,
        "            trace.absorb(fills, transactions, order_events)\n",
        "            trace.absorb(fills, transactions, ())\n",
    ),
    Mutation(
        "T07",
        "entries retention dropped before they were read are traced as if present",
        _CAPTURE,
        "    if added > kept:\n",
        "    if added > kept + 1_000_000:\n",
    ),
    Mutation(
        "T08",
        "a return is taken over its end, not its start",
        _CAPTURE,
        # TD-143: the period's start is read once, as before.
        "                value = float(_ACCOUNTING.divide(change, before))\n",
        "                value = float(_ACCOUNTING.divide(change, equity))\n",
    ),
    Mutation(
        "T09",
        "every point is a grid instant, two at one instant included",
        _CAPTURE,
        "        elif latest is not None and timestamp > latest[0]:\n",
        "        elif latest is not None and timestamp >= latest[0]:\n",
    ),
    Mutation(
        "T10",
        "a fixed grid instant reads the point before one exactly on it",
        _CAPTURE,
        "                while self._next < timestamp:\n",
        "                while self._next <= timestamp:\n",
    ),
    Mutation(
        "T11",
        "GROSS adds back nothing",
        _CAPTURE,
        "                series.point((point.timestamp, "
        "point.total_equity + commission, flows, rates))\n",
        "                series.point((point.timestamp, point.total_equity, flows, rates))\n",
    ),
    Mutation(
        "T12",
        "EXCLUDED counts a withdrawal as cash coming in",
        _CAPTURE,
        "                amount = -event.amount\n",
        "                amount = event.amount\n",
    ),
    Mutation(
        "T13",
        "a truncated series does not say where it ended",
        _CAPTURE,
        "            self.insolvent_at = instant\n",
        "            self.insolvent_at = None\n",
    ),
    Mutation(
        "T14",
        "the record's operation is not observed: its point is read a step late",
        _ENGINE,
        "            if observe is not None:\n                observe(state, cursor.rates)\n"
        "            if result is not None and result.queue is not None:\n",
        "            if result is not None and result.queue is not None:\n",
    ),
    Mutation(
        "T15",
        "the bridge compares captures under two extractors",
        _BRIDGE,
        "        if record.extractor_id != first.extractor_id:\n",
        "        if record.extractor_id != first.extractor_id and False:\n",
    ),
    Mutation(
        "T16",
        "the bridge's columns are not its labels' order",
        _BRIDGE,
        "            columns=tuple(record.returns for record in records),\n",
        "            columns=tuple(record.returns for record in reversed(records)),\n",
    ),
    # --- U: dated membership, the survivorship review, reference packs (WS-13)
    Mutation(
        "U01",
        "a change announced after it took effect is accepted",
        _MEMBERSHIP,
        "        if self.announced_at > self.effective_at:\n",
        "        if self.announced_at > self.effective_at + 1e9:\n",
    ),
    Mutation(
        "U02",
        "membership reads changes before they were announced",
        _MEMBERSHIP,
        "            if change.announced_at <= as_of:\n",
        "            if True:\n",
    ),
    Mutation(
        "U03",
        "an asset is added while already a member",
        _MEMBERSHIP,
        "            if change.kind is MembershipKind.ADDITION and held:\n",
        "            if change.kind is MembershipKind.ADDITION and held and False:\n",
    ),
    Mutation(
        "U04",
        "an asset changes membership twice at one instant",
        _MEMBERSHIP,
        "            if last.get(asset) == change.effective_at:\n",
        "            if last.get(asset) == change.effective_at and False:\n",
    ),
    Mutation(
        "U05",
        "a bounded universe answers outside its coverage",
        _MEMBERSHIP,
        "        if self.coverage is not None and not self.coverage[0] <= at < self.coverage[1]:\n",
        "        if False:\n",
    ),
    Mutation(
        "U06",
        "a bounded universe answers as known after its horizon",
        _MEMBERSHIP,
        "        if self.known_until is not None and as_of > self.known_until:\n",
        "        if False:\n",
    ),
    Mutation(
        "U07",
        "a pack's universe loses the pack's bounds",
        _MEMBERSHIP,
        "        name, changes, coverage=(pack.valid_from, "
        "pack.valid_to), known_until=pack.as_of\n",
        "        name, changes\n",
    ),
    Mutation(
        "U08",
        "a registry without universes writes an empty universes field",
        _INSTRUMENT_SNAPSHOT,
        '        if not self.universes:\n            del stored["universes"]\n',
        "",
    ),
    Mutation(
        "U09",
        "a universe naming an unregistered asset is registered",
        _REGISTRY,
        "    if unknown:\n",
        "    if unknown and False:\n",
    ),
    Mutation(
        "U10",
        "a strategy reads membership as known at the instant it asks about",
        _VIEWS,
        "        return history.members(at, as_of=self._as_of)\n",
        "        return history.members(at, as_of=at)\n",
    ),
    Mutation(
        "U11",
        "a missing universe is not refused",
        _VIEWS,
        "        if history is None:\n",
        "        if history is None and False:\n",
    ),
    Mutation(
        "U12",
        "the review never names a trade before its announcement",
        _BIAS,
        "        unannounced = later is not None and later.announced_at > fill.filled_at\n",
        "        unannounced = False\n",
    ),
    Mutation(
        "U13",
        "the review reports trades in members",
        _BIAS,
        "        if taken and changes[taken - 1].kind is "
        "MembershipKind.ADDITION:\n            continue\n",
        "        if taken and changes[taken - 1].kind is "
        "MembershipKind.ADDITION:\n            pass\n",
    ),
    Mutation(
        "U14",
        "a pack's stated digest is not checked",
        _PACKS,
        "        if computed != self.digest:\n",
        "        if computed != self.digest and False:\n",
    ),
    Mutation(
        "U15",
        "a pack's digest depends on its entries' order",
        _PACKS,
        "    return tuple(sorted((_entry(value, index) for index, "
        "value in enumerate(entries)), key=_order))\n",
        "    return tuple(_entry(value, index) for index, value in enumerate(entries))\n",
    ),
    Mutation(
        "U16",
        "a pack holds an entry announced after it was taken",
        _PACKS,
        '            if entry["announced_at"] > self.as_of:\n',
        '            if entry["announced_at"] > self.as_of + 1e9:\n',
    ),
    Mutation(
        "U17",
        "a pack answers a missing universe as empty",
        _PACKS,
        "        if not held:\n",
        "        if False:\n",
    ),
)

_EXPERIMENTS = "alphalab/lifecycle/experiments.py"
_WORKER = "alphalab/lifecycle/_trial_worker.py"
_RUNNERS = "alphalab/common/registry.py"
_GENERATION = "alphalab/research_assistant/generation.py"

V43_M4: tuple[Any, ...] = (
    # --- EX: the trial ledger, its executors, the one registry and its consumers
    # (WS-05, WS-23, ADR-0072)
    Mutation(
        "EX01",
        "the hypothesis leaves the experiment's identity",
        _EXPERIMENTS,
        '            "hypothesis_sha256": _sha256(spec.hypothesis),\n',
        '            "hypothesis_sha256": _sha256(""),\n',
    ),
    Mutation(
        "EX02",
        "a trial's seed ignores its candidate",
        _EXPERIMENTS,
        "                trial_seed=_seed(self.seed, fold, phase, _render(candidate)),\n",
        '                trial_seed=_seed(self.seed, fold, phase, ""),\n',
    ),
    Mutation(
        "EX03",
        "a trial's identity leaves out its experiment",
        _EXPERIMENTS,
        '                "experiment_id": self.experiment_id,\n'
        '                "fold": self.fold,\n',
        '                "experiment_id": "",\n                "fold": self.fold,\n',
    ),
    Mutation(
        "EX04",
        "a record's diagnostics enter its identity",
        _EXPERIMENTS,
        '    del payload["diagnostics"]\n    return payload\n',
        "    return payload\n",
    ),
    Mutation(
        "EX05",
        "a runner raising AlphaLab's own error is FAILED, not REFUSED",
        _EXPERIMENTS,
        "        inputs = runner(trial)\n    except AlphaLabError as error:\n"
        "        return record(TrialOutcome.REFUSED, _diagnosis(error))\n",
        "        inputs = runner(trial)\n    except AlphaLabError as error:\n"
        "        return record(TrialOutcome.FAILED, _diagnosis(error))\n",
    ),
    Mutation(
        "EX06",
        "a series truncated at insolvency is COMPLETED",
        _EXPERIMENTS,
        "        if captured.record.insolvent_at is not None\n",
        "        if False\n",
    ),
    Mutation(
        "EX07",
        "a capture refused at insolvency is FAILED, not INSOLVENT",
        _EXPERIMENTS,
        "    except InsolventCaptureError as error:\n"
        "        return record(TrialOutcome.INSOLVENT, _diagnosis(error))\n",
        "    except InsolventCaptureError as error:\n"
        "        return record(TrialOutcome.FAILED, _diagnosis(error))\n",
    ),
    Mutation(
        "EX08",
        "another dataset is not refused",
        _EXPERIMENTS,
        "    if dataset_identity(inputs.dataset) != spec.dataset:\n",
        "    if False:\n",
    ),
    Mutation(
        "EX09",
        "a run keeps the runner's seed, not the trial's",
        _EXPERIMENTS,
        "        seed=trial.trial_seed,\n",
        "        seed=inputs.config.seed,\n",
    ),
    Mutation(
        "EX10",
        "a run keeps the runner's retention, not the experiment's",
        _EXPERIMENTS,
        "        pipeline=replace(inputs.config.pipeline, retention=spec.retention),\n",
        "        pipeline=inputs.config.pipeline,\n",
    ),
    Mutation(
        "EX11",
        "a resume runs every trial again",
        _EXPERIMENTS,
        "    missing = [trial for trial in trials if ledger.find(trial.trial_id) is None]\n",
        "    missing = list(trials)\n",
    ),
    Mutation(
        "EX12",
        "a trial that leaves another record replaces the first",
        _EXPERIMENTS,
        "            if _identified(held) != _identified(record):\n",
        "            if False:\n",
    ),
    Mutation(
        "EX13",
        "the lockbox is not held back from the trials",
        _EXPERIMENTS,
        "    kept = tuple(record for record in dataset.records "
        "if record.timestamp < lockbox.start)\n",
        "    kept = tuple(dataset.records)\n",
    ),
    Mutation(
        "EX14",
        "the lockbox can be read twice",
        _EXPERIMENTS,
        "    if ledger.lockbox_reads(lockbox_id) and lockbox.reread is None:\n",
        "    if False:\n",
    ),
    Mutation(
        "EX15",
        "a spawned executor yields its trials in another order than submitted",
        _EXPERIMENTS,
        "            for future in running:\n                ran = future.result()\n",
        "            for future in reversed(running):\n                ran = future.result()\n",
    ),
    Mutation(
        "EX16",
        "the worker imports the definition before it refuses the network",
        _WORKER,
        "    sys.addaudithook(refuse_the_network)\n",
        '    sys.path[:0] = [entry for entry in header.get("path", ()) if entry not in sys.path]\n'
        '    _load(header["definition"])\n'
        "    sys.addaudithook(refuse_the_network)\n",
    ),
    Mutation(
        "EX17",
        "the worker never refuses the network",
        _WORKER,
        "    if event.startswith(NETWORK_EVENTS):\n",
        "    if False:\n",
    ),
    Mutation(
        "EX18",
        "the worker runs another experiment's definition",
        _WORKER,
        '    if spec.experiment_id != request["experiment_id"]:\n',
        "    if False:\n",
    ),
    Mutation(
        "EX19",
        "an interrupted trial is recorded as FAILED",
        _EXPERIMENTS,
        "    if answer is None:\n        return None\n    held = json.loads(answer)\n",
        "    if answer is None:\n"
        '        return _trial_left(spec, trial, TrialOutcome.FAILED, "interrupted")\n'
        "    held = json.loads(answer)\n",
    ),
    Mutation(
        "EX20",
        "the registry resolves a dotted name it does not hold (SEC-001)",
        _RUNNERS,
        "        held = self.runners.get(name) if isinstance(name, str) else None\n",
        "        held = self.runners.get(name) if isinstance(name, str) else None\n"
        '        if held is None and isinstance(name, str) and "." in name:\n'
        '            module, _, attribute = name.rpartition(".")\n'
        '            held = getattr(__import__("importlib")'
        ".import_module(module), attribute, None)\n",
    ),
    Mutation(
        "EX21",
        "a cycle given a registry still resolves a path it does not hold",
        _CLUSTER,
        '    except AlphaLabRegistryError as exc:\n        return f"{type(exc).__name__}: {exc}"\n',
        "    except AlphaLabRegistryError:\n"
        "        from alphalab.cloud_research.task import resolve_task\n\n"
        "        task = resolve_task(name)\n",
    ),
    Mutation(
        "EX22",
        "the cycle ignores the assignment policy it is given",
        _CLUSTER,
        "    policy = DistributedEngine.assign_jobs if assign is None else assign\n",
        "    policy = DistributedEngine.assign_jobs\n",
    ),
    Mutation(
        "EX23",
        "registered outcomes are applied in reverse submission order",
        _CLUSTER,
        "    for job_id, held in running:\n",
        "    for job_id, held in reversed(running):\n",
    ),
    Mutation(
        "EX24",
        "a cluster with jobs of its own is accepted",
        _EXPERIMENTS,
        "        if distributed.queued_jobs or distributed.running_jobs:\n",
        "        if False:\n",
    ),
    Mutation(
        "EX25",
        "a cluster's trial that raised is taken as interrupted",
        _EXPERIMENTS,
        "                if raised:\n",
        "                if False:\n",
    ),
    Mutation(
        "EX26",
        "a candidate space mixes templates",
        _GENERATION,
        "    if len(templates) != 1:\n",
        "    if len(templates) > 2:\n",
    ),
    Mutation(
        "EX27",
        "a candidate space keeps only the first candidate",
        _GENERATION,
        "        return ParameterSpace.of([candidate.parameters for candidate in candidates])\n",
        "        return ParameterSpace.of("
        "[candidate.parameters for candidate in candidates[:1]])\n",
    ),
    Mutation(
        "EX28",
        "a tracker run cites the experiment's name, not its identity",
        _EXPERIMENTS,
        "    return {EXPERIMENT_TAG: spec.experiment_id}\n",
        "    return {EXPERIMENT_TAG: spec.name}\n",
    ),
    Mutation(
        "EX29",
        "the runs of every experiment are its runs",
        _EXPERIMENTS,
        "        run for run in tracker.runs.values() "
        "if run.tags.get(EXPERIMENT_TAG) == experiment_id\n",
        "        run for run in tracker.runs.values() if EXPERIMENT_TAG in run.tags\n",
    ),
    Mutation(
        "EX30",
        "a rerun always reproduces its record",
        _EXPERIMENTS,
        "    return TrialRerun(trial_id, held.record_id, "
        "left[0].record.record_id if left else None)\n",
        "    return TrialRerun(trial_id, held.record_id, held.record_id)\n",
    ),
    Mutation(
        "EX31",
        "a rerun files the record it left",
        _EXPERIMENTS,
        "    left = list(executor.execute(spec, registry, runner, [trial]))\n",
        "    left = list(executor.execute(spec, registry, runner, [trial]))\n"
        "    for ran in left:\n"
        "        ledger.keep(ran)\n",
    ),
    Mutation(
        "EX32",
        "the runner draws identifiers from the scope around the experiment",
        _EXPERIMENTS,
        "        with id_scope(_seed(trial.trial_seed, trial.fold, _RUNNER_PHASE, trial.label)):\n"
        "            inputs = runner(trial)\n",
        "        inputs = runner(trial)\n",
    ),
    Mutation(
        "EX33",
        "the cluster's submissions draw from the scope around the experiment",
        _EXPERIMENTS,
        "        with id_scope(None):\n            for trial in trials:\n",
        "        if True:\n            for trial in trials:\n",
    ),
    Mutation(
        "EX34",
        "the cluster's cycles draw from the scope around the experiment",
        _EXPERIMENTS,
        "                with id_scope(None):\n                    state = run_cluster_cycle(\n",
        "                if True:\n                    state = run_cluster_cycle(\n",
    ),
    Mutation(
        "EX35",
        "the parent times a worker's start against the trial's limit",
        _EXPERIMENTS,
        "                timeout=None if seconds is None else seconds + _START_ALLOWANCE\n",
        "                timeout=seconds\n",
    ),
    Mutation(
        "EX36",
        "the worker never stops a trial at its limit",
        _WORKER,
        "    watchdog = _watch(spec.limits.seconds)\n",
        "    watchdog = _watch(None)\n",
    ),
    Mutation(
        "EX37",
        "a worker never runs a second trial",
        _EXPERIMENTS,
        "            if answer is None or (limit is not None and held.served >= limit):\n",
        "            if True:\n",
    ),
    Mutation(
        "EX38",
        "a worker that ended is asked for the next trial",
        _EXPERIMENTS,
        "            if answer is None or (limit is not None and held.served >= limit):\n",
        "            if limit is not None and held.served >= limit:\n",
    ),
    Mutation(
        "EX39",
        "what a trial writes to its standard output reaches the worker's answers",
        _WORKER,
        "    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())\n",
        "    answers = sys.stdout\n",
    ),
    Mutation(
        "EX40",
        "a cluster yields a cycle's trials in another order than submitted",
        _EXPERIMENTS,
        "                    held = state.results.get(pending.pop(0))\n",
        "                    held = state.results.get(pending.pop())\n",
    ),
)

_DESIGNS = "alphalab/lifecycle/designs.py"
_CPCV = "alphalab/research/combinatorial_cv.py"
_ASSESSMENT = "alphalab/lifecycle/assessment.py"
_EVIDENCE = "alphalab/lifecycle/evidence.py"

V43_M5: tuple[Any, ...] = (
    # --- VD: validation over backtests, the ledger's statistics and selection-aware
    # evidence (WS-24, WS-06, ADR-0073). VD01, VD02, VD03, VD10 and VD14 are the
    # plan's four leaks: the lockbox reused, the embargo off, the warm-up scored
    # (twice: a window's own and a trial's series) and a purge boundary off by one.
    Mutation(
        "VD01",
        "the lockbox reused: a design splits the lockbox's instants into folds",
        _DESIGNS,
        "    return tuple(instants) if lockbox is None else tuple(t"
        " for t in instants if t < lockbox.start)\n",
        "    return tuple(instants)\n",
    ),
    Mutation(
        "VD02",
        "the embargo off: a design's purge policy embargoes nothing",
        _DESIGNS,
        "            label_ends_from_horizon(instants,"
        " self.horizon), embargo_seconds=self.embargo_seconds\n",
        "            label_ends_from_horizon(instants, self.horizon), embargo_seconds=0.0\n",
    ),
    Mutation(
        "VD03",
        "the warm-up scored: a window short of its warm-up scores what it warmed up on",
        _DESIGNS,
        "    scored = tuple(evaluate)[short:]\n",
        "    scored = tuple(evaluate)\n",
    ),
    Mutation(
        "VD04",
        "a trial's warm-up starts an instant late",
        _DESIGNS,
        "    return TrialWindow(fit=tuple(fit), evaluate=scored,"
        " start=instants[max(0, first - warm_up)])\n",
        "    return TrialWindow(\n"
        "        fit=tuple(fit), evaluate=scored, start=instants[max(0, first - warm_up + 1)]\n"
        "    )\n",
    ),
    Mutation(
        "VD05",
        "a window left one instant to score is accepted",
        _DESIGNS,
        "    if len(scored) < 2:\n",
        "    if len(scored) < 1:\n",
    ),
    Mutation(
        "VD06",
        "a refit on train and validation fits the selection on train alone",
        _DESIGNS,
        "        if design.refit is Refit.TRAIN\n",
        "        if True\n",
    ),
    Mutation(
        "VD07",
        "a walk-forward fold selects on its test window",
        _DESIGNS,
        "            _window(held, fold.train, fold.validation,"
        ' design.warm_up, f"Fold {fold.index}"),\n',
        '            _window(held, fold.train, fold.test, design.warm_up, f"Fold {fold.index}"),\n',
    ),
    Mutation(
        "VD08",
        "a CPCV split's test groups are one trial",
        _DESIGNS,
        '                        f"{TEST}:{group}",\n',
        "                        TEST,\n",
    ),
    Mutation(
        "VD09",
        "the warm-up leaves a walk-forward experiment's identity",
        _DESIGNS,
        '            "validation": design.validation,\n            "warm_up": design.warm_up,\n',
        '            "validation": design.validation,\n            "warm_up": 0,\n',
    ),
    Mutation(
        "VD10",
        "a purge boundary off by one: a CPCV test group's span begins at its second instant",
        _CPCV,
        "            result = apply_purge_and_embargo(kept, _span(blocks[g]), policy)\n",
        "            result = apply_purge_and_embargo(kept, _span(blocks[g][1:]), policy)\n",
    ),
    Mutation(
        "VD11",
        "a CPCV split trains on its own test groups",
        _CPCV,
        "        kept = tuple(stamp for g in range(groups) if g"
        " not in chosen for stamp in blocks[g])\n",
        "        kept = tuple(stamp for g in range(groups) for stamp in blocks[g])\n",
    ),
    Mutation(
        "VD12",
        "a CPCV path takes every group from the same split",
        _CPCV,
        "    paths = tuple(tuple(occurrences[g][p] for g in"
        " range(groups)) for p in range(count))\n",
        "    paths = tuple(tuple(occurrences[0][p] for g in"
        " range(groups)) for p in range(count))\n",
    ),
    Mutation(
        "VD13",
        "CPCV's last group drops the remainder",
        _CPCV,
        "        instants[g * width : len(instants) if g == groups - 1 else (g + 1) * width]\n",
        "        instants[g * width : (g + 1) * width]\n",
    ),
    Mutation(
        "VD14",
        "the warm-up scored: a trial's series keeps the periods of its warm-up",
        _EXPERIMENTS,
        "    first = max(bisect.bisect_left(capture.instants, window.evaluate[0]) - 1, 0)\n",
        "    first = 0\n",
    ),
    Mutation(
        "VD15",
        "a trial runs past its window's end",
        _EXPERIMENTS,
        "    kept = tuple(record for record in dataset.records if"
        " window.start <= record.timestamp <= end)\n",
        "    kept = tuple(record for record in dataset.records"
        " if window.start <= record.timestamp)\n",
    ),
    Mutation(
        "VD16",
        "a fold selects a candidate whose trial did not complete, but left a series",
        _EXPERIMENTS,
        "            if held is None or held.outcome is not TrialOutcome.COMPLETED:\n"
        "                continue\n"
        "            assert held.series_id is not None\n",
        "            if held is None or held.series_id is None:\n"
        "                continue\n"
        "            assert held.series_id is not None\n",
    ),
    Mutation(
        "VD17",
        "a fold's tie goes to the last candidate",
        _EXPERIMENTS,
        "            if best is None or score > best[0]:\n",
        "            if best is None or score >= best[0]:\n",
    ),
    Mutation(
        "VD18",
        "the mean selection's tie goes to the last candidate",
        _EXPERIMENTS,
        "        if best is None or mean > best[0]:\n",
        "        if best is None or mean >= best[0]:\n",
    ),
    Mutation(
        "VD19",
        "series that do not tile the sample are joined over the gap",
        _EXPERIMENTS,
        "        if instants and held_instants[0] != instants[-1]:\n            return None\n",
        "        if False:\n            return None\n",
    ),
    Mutation(
        "VD20",
        "the out-of-sample series joins the folds' test windows in reverse",
        _EXPERIMENTS,
        "    for report in reports:\n        held = ledger.find(report.trial_id)\n",
        "    for report in reversed(reports):\n        held = ledger.find(report.trial_id)\n",
    ),
    Mutation(
        "VD21",
        "a candidate that did not complete in every fold is eligible",
        _EXPERIMENTS,
        "        if not held or any(each is None for each in held):\n",
        "        if not held or all(each is None for each in held):\n",
    ),
    Mutation(
        "VD22",
        "a CPCV path joins its groups out of order",
        _EXPERIMENTS,
        "            for group, split in enumerate(path):\n",
        "            for group, split in reversed(list(enumerate(path))):\n",
    ),
    Mutation(
        "VD23",
        "a full-sample record writes the selections it does not have",
        _EXPERIMENTS,
        "        if self.selections:\n",
        "        if True:\n",
    ),
    Mutation(
        "VD24",
        "a spawned worker holds no test-window trial",
        _EXPERIMENTS,
        "    if not isinstance(spec.validation, WalkForward):\n        return trials\n",
        "    if True:\n        return trials\n",
    ),
    Mutation(
        "VD25",
        "a member without a dispersion is given a Sharpe ratio",
        _ASSESSMENT,
        "    flat = {k for k, column in"
        " enumerate(matrix.columns) if sample_variance(column) == 0.0}\n",
        "    flat: set[int] = set()\n",
    ),
    Mutation(
        "VD26",
        "SPA tests a member whose relative performance is constant",
        _ASSESSMENT,
        "        if any(value != column[0] for value in column)\n",
        "        if True\n",
    ),
    Mutation(
        "VD27",
        "the deflation's N is one short of the members with a Sharpe ratio",
        _ASSESSMENT,
        "    trials = len(sharpes) if effective is None else effective.count\n",
        "    trials = len(sharpes) - 1 if effective is None else effective.count\n",
    ),
    Mutation(
        "VD28",
        "the assessment's identity leaves out the bootstrap's seed",
        _ASSESSMENT,
        '                "seed": self.reality_check.seed,\n',
        "",
    ),
    Mutation(
        "VD29",
        "the benchmark is not subtracted from the family",
        _ASSESSMENT,
        "            tuple(value - base for value, base in zip(column, held, strict=True))\n",
        "            tuple(value for value, base in zip(column, held, strict=True))\n",
    ),
    Mutation(
        "VD30",
        "a walk-forward family joins a candidate that failed in a fold",
        _ASSESSMENT,
        "        if any(each is None for each in fold_ids):\n            continue\n",
        "        if False:\n            continue\n",
    ),
    Mutation(
        "VD31",
        "a CPCV family reads the first path, whichever is named",
        _ASSESSMENT,
        "                joined = _joined(ledger, [ids[path]], extractor)\n",
        "                joined = _joined(ledger, [ids[0]], extractor)\n",
    ),
    Mutation(
        "VD32",
        "the assessment selects the last of equals",
        _ASSESSMENT,
        "    best = scores.index(max(scores))\n",
        "    best = len(scores) - 1 - scores[::-1].index(max(scores))\n",
    ),
    Mutation(
        "VD33",
        "EXPERIMENT evidence without its family count passes a policy",
        _EVIDENCE,
        "    if evidence.method is ValidationMethod.EXPERIMENT:\n",
        "    if False:\n",
    ),
    Mutation(
        "VD34",
        "a fractional family count passes",
        _EVIDENCE,
        "        or count != int(count)\n",
        "        or False\n",
    ),
    Mutation(
        "VD35",
        "the family count leaves out the trials that did not complete",
        _EVIDENCE,
        "        EXPERIMENT_FAMILY_METRIC: float(assessment.family),\n",
        "        EXPERIMENT_FAMILY_METRIC: float(record.counts.completed),\n",
    ),
    Mutation(
        "VD36",
        "evidence is made from the assessment of another record",
        _EVIDENCE,
        "    if assessment.experiment_record_id != record.experiment_record_id:\n",
        "    if False:\n",
    ),
)

_UNIT_ROOT = "alphalab/econometrics/unit_root.py"
_CRITICAL = "alphalab/econometrics/critical_values.py"
_COINTEGRATION = "alphalab/econometrics/cointegration.py"
_REVERSION = "alphalab/econometrics/mean_reversion.py"
_VAR = "alphalab/econometrics/var.py"
_VOLATILITY = "alphalab/econometrics/volatility.py"
_STATE_SPACE = "alphalab/econometrics/state_space.py"
_REGIMES = "alphalab/econometrics/regimes.py"
_ARMA = "alphalab/econometrics/arma.py"
_CURVATURE = "alphalab/econometrics/_likelihood.py"
_FAMA_MACBETH = "alphalab/factor_library/fama_macbeth.py"
_COMPONENTS = "alphalab/analytics/statistical_factors.py"
_SCREEN = "alphalab/research/cointegration_screen.py"

#: M6's behaviour, one rule each.
V43_M6: tuple[Any, ...] = (
    # --- EC: econometrics (WS-07, ADR-0074, ADR-0075), factor research (WS-25), S-02
    Mutation(
        "EC01",
        "the ADF statistic reads the constant's t-ratio, not the level's",
        _UNIT_ROOT,
        "    statistic = fit.coefficients[level] / fit.standard_errors[level]\n",
        "    statistic = fit.coefficients[0] / fit.standard_errors[0]\n",
    ),
    Mutation(
        "EC02",
        "a statistic below MacKinnon's table reports a bound from below",
        _CRITICAL,
        "        return PValue(_approximation(low, deterministic, "
        "variables), PBound.AT_MOST, MACKINNON_1994)\n",
        "        return PValue(_approximation(low, deterministic, "
        "variables), PBound.AT_LEAST, MACKINNON_1994)\n",
    ),
    Mutation(
        "EC03",
        "MacKinnon's response surface drops its 1/T term",
        _CRITICAL,
        "            values[level] = asymptotic + u * (first + u * (second + u * third))\n",
        "            values[level] = asymptotic + u * (u * (second + u * third))\n",
    ),
    Mutation(
        "EC04",
        "KPSS's long-run variance takes no lags",
        _UNIT_ROOT,
        "levels, maximum_condition\n    )\n    lam2 = long_run_variance(fit.residuals, lags)\n",
        "levels, maximum_condition\n    )\n    lam2 = long_run_variance(fit.residuals, 0)\n",
    ),
    Mutation(
        "EC05",
        "Engle and Granger's residual regression takes a constant",
        _COINTEGRATION,
        "        shifted, padded, Deterministic.NONE, chosen, chosen + 1, maximum_condition\n",
        "        shifted, padded, Deterministic.CONSTANT, chosen, chosen + 1, maximum_condition\n",
    ),
    Mutation(
        "EC06",
        "Engle and Granger's critical values count the regressors, not every series",
        _COINTEGRATION,
        "    variables = count + 1\n",
        "    variables = count\n",
    ),
    Mutation(
        "EC07",
        "Johansen's trace leaves out the eigenvalue its null sets to zero",
        _COINTEGRATION,
        "        trace = _statistic(observations, logs[rank:])\n",
        "        trace = _statistic(observations, logs[rank + 1 :])\n",
    ),
    Mutation(
        "EC08",
        "the half-life is 1 / theta, not ln 2 / theta",
        _REVERSION,
        "    half_life = _log(2.0) / theta\n",
        "    half_life = 1.0 / theta\n",
    ),
    Mutation(
        "EC09",
        "an explosive coefficient, no mean reversion, is accepted",
        _REVERSION,
        "    if not 0.0 < b < 1.0:\n",
        "    if not 0.0 < b:\n",
    ),
    Mutation(
        "EC10",
        "BIC's penalty is AIC's",
        _VAR,
        "                2 * coefficients if rule.criterion is "
        "LagCriterion.AIC else coefficients * size.ln()\n",
        "                2 * coefficients\n",
    ),
    Mutation(
        "EC11",
        "each VAR candidate is fitted on its own sample, not the maximum's",
        _VAR,
        "_design(xs, deterministic, candidate, rule.maximum)\n        residuals = [\n"
        "            ordinary_least_squares(design, x[rule.maximum "
        ":], maximum_condition).residuals\n",
        "_design(xs, deterministic, candidate, candidate)\n        residuals = [\n"
        "            ordinary_least_squares(design, x[candidate:], maximum_condition).residuals\n",
    ),
    Mutation(
        "EC12",
        "GJR's asymmetry moves the variance on good news",
        _VOLATILITY,
        "            weight = alpha + (gamma if last < 0.0 else 0.0)\n",
        "            weight = alpha + (gamma if last > 0.0 else 0.0)\n",
    ),
    Mutation(
        "EC13",
        "EGARCH centres |z| at one, not at its expectation",
        _VOLATILITY,
        "                    + alpha * (abs(previous) - _EXPECTED_ABSOLUTE)\n",
        "                    + alpha * (abs(previous) - 1.0)\n",
    ),
    Mutation(
        "EC14",
        "Joseph's form forgets the observation noise's term",
        _STATE_SPACE,
        "            noise = [[(k_i * r[0][0]) * k_j for k_j in k] for k_i in k]\n",
        "            noise = [[0.0 for k_j in k] for k_i in k]\n",
    ),
    Mutation(
        "EC15",
        "a random walk's prediction leaves out its drift",
        _STATE_SPACE,
        "                tuple(p + w for p, w in zip(p_row, q_row, strict=True))\n",
        "                tuple(p + 0.0 * w for p, w in zip(p_row, q_row, strict=True))\n",
    ),
    Mutation(
        "EC16",
        "the smoother's spread is against the filtered, not the predicted, covariance",
        _STATE_SPACE,
        "        spread = _minus(later_covariance, filtered.predicted_covariances[j])\n",
        "        spread = _minus(later_covariance, filtered.filtered_covariances[j])\n",
    ),
    Mutation(
        "EC17",
        "the diffuse start counts one drift too many",
        _STATE_SPACE,
        "                (size - 1 - max(t, s))\n",
        "                (size - max(t, s))\n",
    ),
    Mutation(
        "EC18",
        "a state-space variance's standard error drops the delta method's factor",
        _STATE_SPACE,
        "            name: variance * error\n",
        "            name: error\n",
    ),
    Mutation(
        "EC19",
        "the backward recursion forgets the normaliser",
        _REGIMES,
        "        weighted = [scaled[t + 1][k] * backward[k] / "
        "normalisers[t + 1] for k in states]\n",
        "        weighted = [scaled[t + 1][k] * backward[k] for k in states]\n",
    ),
    Mutation(
        "EC20",
        "an HMM's states are ordered by descending mean",
        _REGIMES,
        "            states, key=lambda k: "
        "(parameters.coefficients[k][0], parameters.variances[k])\n",
        "            states, key=lambda k: "
        "(-parameters.coefficients[k][0], parameters.variances[k])\n",
    ),
    Mutation(
        "EC21",
        "the initial distribution keeps an even start",
        _REGIMES,
        "    return _Parameters(coefficients, variances, transition, "
        "list(posterior.smoothed[0]))\n",
        "    return _Parameters(coefficients, variances, transition, [0.5] * len(variances))\n",
    ),
    Mutation(
        "EC22",
        "a state whose variance collapses to zero is accepted",
        _REGIMES,
        "        if not (math.isfinite(variance) and variance > 0.0):\n",
        "        if not math.isfinite(variance):\n",
    ),
    Mutation(
        "EC23",
        "Viterbi's tie goes to the higher state",
        _REGIMES,
        "                if value > best:\n",
        "                if value >= best:\n",
    ),
    Mutation(
        "EC24",
        "a structural zero is a free coordinate",
        _REGIMES,
        "        if k != references[j] and transition[j][k] > 0.0\n",
        "        if k != references[j]\n",
    ),
    Mutation(
        "EC25",
        "EM stops at a change a thousand times its tolerance",
        _REGIMES,
        "        if change <= tolerance:\n",
        "        if change <= 1e3 * tolerance:\n",
    ),
    Mutation(
        "EC26",
        "ARMA's coordinate map is not its inverse's",
        _ARMA,
        "    return u / math.sqrt(1.0 + u * u)\n",
        "    return u / math.sqrt(0.25 + u * u)\n",
    ),
    Mutation(
        "EC27",
        "Durbin and Levinson's recursion adds where it subtracts",
        _ARMA,
        "        coefficients = [coefficients[j] - r * "
        "coefficients[k - 2 - j] for j in range(k - 1)] + [r]\n",
        "        coefficients = [coefficients[j] + r * "
        "coefficients[k - 2 - j] for j in range(k - 1)] + [r]\n",
    ),
    Mutation(
        "EC28",
        "the MA polynomial keeps the recursion's sign",
        _ARMA,
        "        ma = [-a for a in _from_partial([_bounded(u) for u "
        "in point[offset + self.p :]])]\n",
        "        ma = [a for a in _from_partial([_bounded(u) for u "
        "in point[offset + self.p :]])]\n",
    ),
    Mutation(
        "EC29",
        "Harvey's transition leaves the AR coefficients out",
        _ARMA,
        "        transition[i][0] = phi\n",
        "        transition[i][0] = 0.0 * phi\n",
    ),
    Mutation(
        "EC30",
        "ARMA's variance error is over m, not 2 / m",
        _ARMA,
        '            "variance": variance * math.sqrt(2.0 / scored),\n',
        '            "variance": variance * math.sqrt(1.0 / scored),\n',
    ),
    Mutation(
        "EC31",
        "ARMA's selection conditions every candidate on none",
        _ARMA,
        "    conditioned = most_ar if least_squares else 0\n",
        "    conditioned = 0\n",
    ),
    Mutation(
        "EC32",
        "the curvature's off-diagonal is halved",
        _CURVATURE,
        "            ) / (4.0 * hi * hk)\n",
        "            ) / (8.0 * hi * hk)\n",
    ),
    Mutation(
        "EC33",
        "Fama-MacBeth's standard error ignores the stated lag",
        _FAMA_MACBETH,
        "            errors[name] = newey_west_standard_error(series, lag)\n",
        "            errors[name] = newey_west_standard_error(series, 0)\n",
    ),
    Mutation(
        "EC34",
        "a cross-section too small is regressed anyway",
        _FAMA_MACBETH,
        "        if len(assets) < minimum:\n",
        "        if len(assets) < 2:\n",
    ),
    Mutation(
        "EC35",
        "Fama-MacBeth's data identity leaves out the values read",
        _FAMA_MACBETH,
        '            f"{asset}," + ",".join(map(repr, row)) + f",{value!r}"\n',
        '            f"{asset},"\n',
    ),
    Mutation(
        "EC36",
        "the specific variances come from the components kept",
        _COMPONENTS,
        "        asset: math.fsum([eigenvalues[j] * vectors[j][i] ** "
        "2 for j in range(factors, size)])\n",
        "        asset: math.fsum([eigenvalues[j] * vectors[j][i] ** 2 for j in range(factors)])\n",
    ),
    Mutation(
        "EC37",
        "a singular covariance is decomposed",
        _COMPONENTS,
        '    covariance.require_positive_definite("Principal-component factors")\n',
        "    covariance.definiteness()\n",
    ),
    Mutation(
        "EC38",
        "a refused pair leaves the screen's family",
        _SCREEN,
        "        {pair.hypothesis: pair.p_value for pair in screened}, correction, alpha\n",
        "        {p.hypothesis: p.p_value for p in screened if p.test}, correction, alpha\n",
    ),
    Mutation(
        "EC39",
        "a p-value bounded from below enters the family as its bound",
        _SCREEN,
        "    if value is None or value.bound is PBound.AT_LEAST:\n",
        "    if value is None:\n",
    ),
    Mutation(
        "EC40",
        "the screen's identity leaves out its sample",
        _SCREEN,
        '        f"sample=[{start}, {stop})",\n',
        '        "sample",\n',
    ),
)

_PROTOCOL = "alphalab/ml/protocol.py"
_MODELS = "alphalab/ml/models.py"
_LABELS = "alphalab/ml/labels.py"
_PANELS = "alphalab/ml/point_in_time.py"
_SAMPLING = "alphalab/research/sampling.py"
_HALVING = "alphalab/lifecycle/search.py"
_SCORES = "alphalab/lifecycle/experiments.py"
_AS_OF = "alphalab/feature_store/views.py"
_TIMELINE = "alphalab/feature_store/store.py"

#: M7's behaviour, one rule each.
V43_M7: tuple[Any, ...] = (
    # --- ML: the model protocol and its artifacts, point-in-time data, searches (WS-08, ADR-0064)
    Mutation(
        "ML01",
        "a training set's identity leaves out its labels",
        _PROTOCOL,
        '            line = ",".join(repr(value) for value in row) + "|" + repr(label)\n',
        '            line = ",".join(repr(value) for value in row)\n',
    ),
    Mutation(
        "ML02",
        "a restore keeps bytes that are not the model's own capture",
        _PROTOCOL,
        "    if model.capture() != artifact:\n",
        "    if False:\n",
    ),
    Mutation(
        "ML03",
        "a capture of another kind is read",
        _PROTOCOL,
        '    if document["model_kind"] != model_kind:\n',
        "    if False:\n",
    ),
    Mutation(
        "ML04",
        "rows naming the features in another order are predicted from",
        _MODELS,
        "    if features.names != fitted:\n",
        "    if sorted(features.names) != sorted(fitted):\n",
    ),
    Mutation(
        "ML05",
        "the ridge penalizes the intercept too",
        _MODELS,
        "        for column in range(offset, width):\n",
        "        for column in range(width):\n",
    ),
    Mutation(
        "ML06",
        "a row's weight is ignored",
        _MODELS,
        "        root = math.sqrt(weight)\n",
        "        root = 1.0\n",
    ),
    Mutation(
        "ML07",
        "logistic regression's working response flips its residual",
        _MODELS,
        "                working.append(eta + (label - probability) / variance)\n",
        "                working.append(eta - (label - probability) / variance)\n",
    ),
    Mutation(
        "ML08",
        "logistic regression stops at a change a thousand times its tolerance",
        _MODELS,
        "            if change <= self.tolerance:\n",
        "            if change <= 1e3 * self.tolerance:\n",
    ),
    Mutation(
        "ML09",
        "separated classes are fitted on",
        _MODELS,
        "                if variance == 0.0:\n",
        "                if False:\n",
    ),
    Mutation(
        "ML10",
        "a split's threshold is the midpoint of the values beside it",
        _MODELS,
        "                low = self.rows[previous][feature]\n",
        "                low = (self.rows[previous][feature] + "
        "self.rows[ordered[position]][feature]) / 2\n",
    ),
    Mutation(
        "ML11",
        "a tie between splits goes to the later feature",
        _MODELS,
        "                if best is None or gain > best[0]:\n",
        "                if best is None or gain >= best[0]:\n",
    ),
    Mutation(
        "ML12",
        "a leaf may hold fewer rows than minimum_leaf",
        _MODELS,
        "                if position < self.minimum_leaf or len(ordered) - position < "
        "self.minimum_leaf:\n",
        "                if position < 1 or len(ordered) - position < 1:\n",
    ),
    Mutation(
        "ML13",
        "a tree's subsample ignores the seed",
        _MODELS,
        '        key=lambda row: (hashlib.sha256(f"{seed}|{tree}|{row}".encode()).digest(), '
        "row),\n",
        '        key=lambda row: (hashlib.sha256(f"0|{tree}|{row}".encode()).digest(), row),\n',
    ),
    Mutation(
        "ML14",
        "a leaf ignores the learning rate",
        _MODELS,
        "        return TreeLeaf(self.learning_rate * (gradient / hessian))\n",
        "        return TreeLeaf(gradient / hessian)\n",
    ),
    Mutation(
        "ML15",
        "a logistic ensemble starts from even odds, not the labels' log-odds",
        _MODELS,
        "        base = math.log(mean / (1.0 - mean)) if logistic else mean\n",
        "        base = 0.0 if logistic else mean\n",
    ),
    Mutation(
        "ML16",
        "a barrier is touched only when passed, not when reached",
        _LABELS,
        "        if upper is not None and signed >= upper:\n",
        "        if upper is not None and signed > upper:\n",
    ),
    Mutation(
        "ML17",
        "a vertical outcome of zero is read as the return's sign",
        _LABELS,
        "    if maker.at_vertical is VerticalOutcome.ZERO or vertical == 0.0:\n",
        "    if vertical == 0.0:\n",
    ),
    Mutation(
        "ML18",
        "the volatility window reaches one observation past its event",
        _LABELS,
        "            prices[j] / prices[j - 1] - 1.0 for j in range(index - self.window + 1, index "
        "+ 1)\n",
        "            prices[j] / prices[j - 1] - 1.0 for j in range(index - self.window + 2, index "
        "+ 2)\n",
    ),
    Mutation(
        "ML19",
        "a meta-label ignores the primary side",
        _LABELS,
        "        signed = side * (values[ahead] / start - 1.0)\n",
        "        signed = values[ahead] / start - 1.0\n",
    ),
    Mutation(
        "ML20",
        "uniqueness counts the event's own observation",
        _LABELS,
        "        low = bisect_right(clock, start)\n",
        "        low = bisect_right(clock, start) - 1\n",
    ),
    Mutation(
        "ML21",
        "a fixed-horizon label ends one observation early",
        _LABELS,
        "            labels.append(Label(subject, instants[index], instants[ahead], value, "
        "outcome))\n"
        '    return _label_set(maker.describe(), labels, prices, {"unresolved": unresolved})\n',
        "            labels.append(Label(subject, instants[index], instants[ahead - 1], value, "
        "outcome))\n"
        '    return _label_set(maker.describe(), labels, prices, {"unresolved": unresolved})\n',
    ),
    Mutation(
        "ML22",
        "known_by keeps rows by their start, not their label's end",
        _PANELS,
        "            (i for i, end in enumerate(self.ends) if end <= instant),\n",
        "            (i for i, start in enumerate(self.starts) if start <= instant),\n",
    ),
    Mutation(
        "ML23",
        "an instant's label end is its last row's, not its latest",
        _PANELS,
        "            ends[start] = max(ends[start], end)\n",
        "            ends[start] = end\n",
    ),
    Mutation(
        "ML24",
        "a panel's lineage names its label set's identity",
        _PANELS,
        '        f"labels: {labels.method}, from {labels.source} on {labels.dataset_version} "\n',
        '        f"labels {labels.label_id}: {labels.method}, from {labels.source} on '
        '{labels.dataset_version} "\n',
    ),
    Mutation(
        "ML25",
        "a training set by uniqueness is given no weights",
        _PANELS,
        "            self.uniqueness() if weights is SampleWeights.UNIQUENESS else None,\n",
        "            None,\n",
    ),
    Mutation(
        "ML26",
        "successive halving's tie goes to the later candidate",
        _SAMPLING,
        "        best = sorted(scored, key=lambda pair: (-pair[0], pair[1]))[:number]\n",
        "        best = sorted(scored, key=lambda pair: (-pair[0], -pair[1]))[:number]\n",
    ),
    Mutation(
        "ML27",
        "successive halving keeps the floor of its fraction",
        _SAMPLING,
        "        number = max(1, math.ceil(len(space.candidates) * self.keep))\n",
        "        number = max(1, math.floor(len(space.candidates) * self.keep))\n",
    ),
    Mutation(
        "ML28",
        "a random space passes a repeated candidate on",
        _SAMPLING,
        "        if rendered in seen:\n",
        "        if False:\n",
    ),
    Mutation(
        "ML29",
        "a Latin hypercube deals its strata in order",
        _SAMPLING,
        '                hashlib.sha256(f"{seed}|deal|{name}|{stratum}".encode()).digest(),\n',
        '                b"",\n',
    ),
    Mutation(
        "ML30",
        "a later round's parent is the search's, not the round before",
        _HALVING,
        "            spec, space=halving.round(index + 1, kept), parent_id=current.experiment_id\n",
        "            spec, space=halving.round(index + 1, kept), parent_id=spec.parent_id\n",
    ),
    Mutation(
        "ML31",
        "a search's record counts its last round only",
        _HALVING,
        "        counts=_total([each.record.counts for each in rounds]),\n",
        "        counts=rounds[-1].record.counts,\n",
    ),
    Mutation(
        "ML32",
        "a candidate that failed a fold still has a score",
        _SCORES,
        "        means[label] = math.fsum(known) / len(known) if held and len(known) == len(held) "
        "else None\n",
        "        means[label] = math.fsum(known) / len(known) if known else None\n",
    ),
    Mutation(
        "ML33",
        "an as-of read answers by when a value was computed, not when it was known",
        _AS_OF,
        "        if known.known_at <= instant and (best is None or known.known_at >= "
        "best.known_at):\n",
        "        if known.value.timestamp <= instant and (\n"
        "            best is None or known.value.timestamp >= best.value.timestamp\n"
        "        ):\n",
    ),
    Mutation(
        "ML34",
        "an as-of read's tie goes to the earlier write",
        _AS_OF,
        "        if known.known_at <= instant and (best is None or known.known_at >= "
        "best.known_at):\n",
        "        if known.known_at <= instant and (best is None or known.known_at > "
        "best.known_at):\n",
    ),
    Mutation(
        "ML35",
        "a value is known from its computation alone, whenever it was written",
        _TIMELINE,
        "        known = KnownFeatureValue(value, max(value.timestamp, timestamp))\n",
        "        known = KnownFeatureValue(value, value.timestamp)\n",
    ),
)


_EXEC_PIPE = "alphalab/runtime/execution_pipeline.py"
_EXEC_POLICY = "alphalab/execution/policy.py"
_EXEC_SNAP = "alphalab/runtime/snapshot.py"
_EXEC_ALGO = "alphalab/backtesting/algorithmic.py"
_EXEC_QUEUEING = "alphalab/backtesting/queueing.py"
_EXEC_VENUES = "alphalab/execution/venue_models.py"
_EXEC_ASSUME = "alphalab/runtime/assumptions.py"
_EXEC_TERMS = "alphalab/common/order_terms.py"
_EXEC_ALLOC = "alphalab/allocation/engine.py"
_EXEC_RUN = "alphalab/runtime/run.py"

#: M8's behaviour, one rule each.
V43_M8: tuple[Any, ...] = (
    # --- XR: execution realism -- fill timing, remainders, strict caps, latency
    # pricing, plans with queues, child fills, packages, the conservative
    # builder and per-venue execution (WS-10, WS-11, WS-26; ADR-0060 to ADR-0062)
    Mutation(
        "XR01",
        "NEXT_OPEN fills a market order at the bar's close",
        _PIPE_VENUES,
        ("        return event.bar.open\n    return None\n"),
        ("        return None\n    return None\n"),
    ),
    Mutation(
        "XR02",
        "a pre- or post-market bar gives orders their turn",
        _PIPE_AUCTIONS,
        (
            "    if state.config.fill_timing is not FillTiming.NEXT_OPEN "
            "or not isinstance(event, BarClosed):\n"
        ),
        "    if True:\n",
    ),
    Mutation(
        "XR03",
        "a resting remainder's turn that fills nothing closes it",
        _PIPE_WORKING,
        "        if decision.status is FillStatus.NO_FILL and _resting(order):\n",
        "        if False:\n",
    ),
    Mutation(
        "XR04",
        "a seconds rest is not checked before the turn",
        _PIPE_WORKING,
        "    if state.config.remainder is not None and _rest_over(order, timestamp):\n",
        "    if False:\n",
    ),
    Mutation(
        "XR05",
        "the strict cap fills in full on an event with no size",
        _EXEC_POLICY,
        (
            "            raise ExecutionValidationError(\n"
            '                f"The event for {context.asset_id}'
        ),
        (
            "            return FillDecision(FillStatus.FULL_FILL, context.requested_quantity)\n"
            "            raise ExecutionValidationError(\n"
            '                f"The event for {context.asset_id}'
        ),
    ),
    Mutation(
        "XR06",
        "latency pricing keeps no order from the market",
        _PIPE_VENUES,
        ("    if ready <= now:\n        return state, None\n"),
        ("    if True:\n        return state, None\n"),
    ),
    Mutation(
        "XR07",
        "an order meets the market before its latency has passed",
        _PIPE_VENUES,
        "    return ready is None or timestamp >= float(ready)\n",
        "    return True\n",
    ),
    Mutation(
        "XR08",
        "an order arriving within an intraday bar meets its open",
        _PIPE_VENUES,
        "    return bar.timestamp - seconds < float(ready)\n",
        "    return False\n",
    ),
    Mutation(
        "XR09",
        "every later turn of a latency-kept order arrives too",
        _PIPE_VENUES,
        (
            "    if ready is None or _FIRST_TURN in order.metadata or not"
            " isinstance(event, BarClosed):\n"
        ),
        "    if ready is None or not isinstance(event, BarClosed):\n",
    ),
    Mutation(
        "XR10",
        "an order on its way joins a queue at the event it was placed on",
        _PIPE_AUCTIONS,
        "        if not _queued(order) or not _ready(order, event.timestamp):\n",
        "        if not _queued(order):\n",
    ),
    Mutation(
        "XR11",
        "a computed auction counts an order by its placement, not its arrival",
        _PIPE_AUCTIONS,
        "        if _arrived_at(order) < ended\n",
        "        if order.created_at < ended\n",
    ),
    Mutation(
        "XR12",
        "a latency-priced fill keeps its latency stamp",
        _PIPE_VENUES,
        "    return state.config.latency_pricing is LatencyPricing.POST_LATENCY_EVENT\n",
        "    return False\n",
    ),
    Mutation(
        "XR13",
        "a queue model is refused beside an execution plan",
        _EXEC_QUEUEING,
        "    if routing is ExecutionRouting.EXTERNAL:\n",
        "    if routing is not ExecutionRouting.SIMULATED:\n",
    ),
    Mutation(
        "XR14",
        "a resting child fills before it reaches the front of its level",
        _EXEC_PIPE,
        "                if queue_turn is not None and not queue_turn.may_fill:\n",
        "                if False:\n",
    ),
    Mutation(
        "XR15",
        "a resting child fills more than the queue allows",
        _EXEC_PIPE,
        "        if passive and queue_turn is not None and queue_turn.eligible is not None:\n",
        "        if False:\n",
    ),
    Mutation(
        "XR16",
        "a released limit child joins no queue",
        _EXEC_ALGO,
        (
            "                queue = queue.placed(\n"
            "                    child.child_id, queue.model.join(child.s"
            "ide, child.limit_price, observation)\n"
            "                )\n"
        ),
        "                pass\n",
    ),
    # Restated (M8's run): its first form removed _work's filter after each event,
    # which every boundary a caller sees filters again -- each pause and the end --
    # so no output could change. The end's filter is the one a child cancelled by
    # the run's end, after every event, depends on.
    Mutation(
        "XR17",
        "a child the run's end cancels keeps its place in the result's queue book",
        _EXEC_QUEUEING,
        (
            "        run=RunEngine.finalize(state), algorithms=book, "
            "queue=queue.keeping(_resting_children(book))\n"
        ),
        "        run=RunEngine.finalize(state), algorithms=book, queue=queue\n",
    ),
    Mutation(
        "XR18",
        "each contributor hears a child's whole fill as its share",
        _EXEC_PIPE,
        (
            "                            side=parent.side.value,\n"
            "                            attributed_quantity=share,\n"
        ),
        (
            "                            side=parent.side.value,\n"
            "                            attributed_quantity=report.fill_quantity,\n"
        ),
    ),
    Mutation(
        "XR19",
        "a child's fill reaches no strategy",
        _EXEC_ALGO,
        "    if context_factory is not None and len(book.fills) > fills_before:\n",
        "    if False:\n",
    ),
    Mutation(
        "XR20",
        "an answer to a child's fill trades in the step that reported it",
        _EXEC_PIPE,
        (
            "                current, event, ordered, requests, fill_poli"
            "cy, rates, rest=True, at=instant\n"
        ),
        (
            "                current, event, ordered, requests, fill_poli"
            "cy, rates, rest=False, at=instant\n"
        ),
    ),
    Mutation(
        "XR21",
        "a package of one leg is placed",
        _PIPE_PACKAGES,
        "    if len(legs) < 2:\n",
        "    if len(legs) < 1:\n",
    ),
    Mutation(
        "XR22",
        "a package naming a leg twice is placed",
        _PIPE_PACKAGES,
        "        if leg.instrument in seen:\n",
        "        if False:\n",
    ),
    Mutation(
        "XR23",
        "a package fills when only some legs would fill in full",
        _PIPE_PACKAGES,
        ("    if not all(\n        decision.status is FillStatus.FULL_FILL\n"),
        ("    if not any(\n        decision.status is FillStatus.FULL_FILL\n"),
    ),
    Mutation(
        "XR24",
        "a package fills at an instant that did not price every leg",
        _PIPE_PACKAGES,
        "    if any(leg.asset_id not in assets or not _ready(leg, at) for leg in legs):\n",
        "    if any(not _ready(leg, at) for leg in legs):\n",
    ),
    Mutation(
        "XR25",
        "a package under NEXT_EVENT fills at the instant it was decided",
        _PIPE_PACKAGES,
        (
            "    if (after is not None and at <= float(after)) or (from_ "
            "is not None and at < float(from_)):\n"
        ),
        "    if from_ is not None and at < float(from_):\n",
    ),
    Mutation(
        "XR26",
        "a leg takes a turn alone at its asset's event",
        _PIPE_AUCTIONS,
        (
            "        if _PACKAGE in order.metadata:\n"
            "            # A leg is worked with its package, at a slice close (ADR-0062).\n"
            "            continue\n"
        ),
        "",
    ),
    Mutation(
        "XR27",
        "a cancel withdraws one leg of a package",
        _PIPE_AMENDMENTS,
        "            if _PACKAGE in current.oms.orders.find(order_id).metadata:\n",
        "            if False:\n",
    ),
    Mutation(
        "XR28",
        "risk refusing one leg leaves the package placed",
        _PIPE_PACKAGES,
        ("        if not decision.approved:\n            return refuse("),
        ("        if False:\n            return refuse("),
    ),
    Mutation(
        "XR29",
        "a package works only when a strategy wants the slice",
        _EXEC_RUN,
        (
            "        if not wants_slices(pipeline.strategy) and not (\n"
            "            pipeline.oms.active_orders and _packages_working(pipeline, "
            "_instant_assets(events, at))\n"
            "        ):\n"
        ),
        "        if not wants_slices(pipeline.strategy):\n",
    ),
    Mutation(
        "XR30",
        "allocation sizes a package given to it directly",
        _EXEC_ALLOC,
        "            if intent.kind is IntentKind.PACKAGE:\n",
        "            if False:\n",
    ),
    Mutation(
        "XR31",
        "the conservative builder accepts a cost model that charges nothing",
        _EXEC_ASSUME,
        ("    if simulator.is_frictionless:\n        raise RuntimeValidationError(\n"),
        ("    if False:\n        raise RuntimeValidationError(\n"),
    ),
    Mutation(
        "XR32",
        "an order's named venue is ignored",
        _PIPE_REPORTS,
        "    named = request.terms.venue\n",
        "    named = None\n",
    ),
    Mutation(
        "XR33",
        "the cheapest venue is the dearest",
        _EXEC_VENUES,
        "            if best is None or cost < best[0]:\n",
        "            if best is None or cost > best[0]:\n",
    ),
    Mutation(
        "XR34",
        "a tie goes to the last venue by code",
        _EXEC_VENUES,
        "            if best is None or cost < best[0]:\n",
        "            if best is None or cost <= best[0]:\n",
    ),
    Mutation(
        "XR35",
        "a routed order is filled by the run's own simulator",
        _PIPE_VENUES,
        (
            "    return state.config.simulator if venue is None else stat"
            "e.config.venues[venue].simulator\n"
        ),
        "    return state.config.simulator\n",
    ),
    Mutation(
        "XR36",
        "an order no venue routes is not refused",
        _PIPE_ROUTING,
        (
            "        if isinstance(venue, str):\n"
            "            # No declared venue routes it: refused, never filled by a model\n"
        ),
        (
            "        if False:\n"
            "            # No declared venue routes it: refused, never filled by a model\n"
        ),
    ),
    Mutation(
        "XR37",
        "the report names the run's venue, not the routed one",
        _PIPE_REPORTS,
        "        order.metadata.get(_VENUE, state.config.venue),\n",
        "        state.config.venue,\n",
    ),
    Mutation(
        "XR38",
        "a run declaring venues without a router writes version 8",
        _EXEC_SNAP,
        ("        or config.venues\n        or config.router_type is not None\n"),
        "        or config.router_type is not None\n",
    ),
    Mutation(
        "XR39",
        "terms naming no venue write one",
        _EXEC_TERMS,
        '            **({"venue": self.venue} if self.venue is not None else {}),\n',
        '            "venue": self.venue,\n',
    ),
    Mutation(
        "XR40",
        "a restore accepts a venue configured otherwise",
        _EXEC_SNAP,
        ("        _require_object(\n            model.simulator,\n"),
        ("        (\n            model.simulator,\n"),
    ),
)

_LP = "alphalab/portfolio_optimizer/linear.py"
_CONSTRUCTION = "alphalab/portfolio_optimizer/construction.py"
_RB_TRIGGERS = "alphalab/rebalancing/triggers.py"
_RB_CAPITAL = "alphalab/rebalancing/capital.py"
_RB_STRATEGY = "alphalab/rebalancing/strategy.py"

#: M9's behaviour, one rule each.
V43_M9: tuple[Any, ...] = (
    # --- CR: construction in runs -- the linear program and its certificate, the
    # objective protocol, scenario risk, cardinality, and the rebalancing
    # strategy's triggers, capital, book, execution, records and state (WS-12;
    # ADR-0063)
    Mutation(
        "CR01",
        "the certificate's bound ignores the box",
        _LP,
        (
            "        [b * value for b, value in zip(form.rhs, y, strict=True)]\n"
            "        + [min(0.0, reduced * upper) for reduced, upper in zip(d, "
            "form.upper, strict=True)]\n"
        ),
        "        [b * value for b, value in zip(form.rhs, y, strict=True)]\n",
    ),
    Mutation(
        "CR02",
        "a feasible point is optimal whatever its gap",
        _LP,
        ("        if checked.feasible and checked.gap <= context.convergence_tolerance:\n"),
        "        if checked.feasible:\n",
    ),
    Mutation(
        "CR03",
        "a point near the bound is optimal whatever its rows",
        _LP,
        ("        if checked.feasible and checked.gap <= context.convergence_tolerance:\n"),
        "        if checked.gap <= context.convergence_tolerance:\n",
    ),
    Mutation(
        "CR04",
        "any positive Farkas margin proves infeasibility",
        _LP,
        ("    if margin > feasibility_tolerance * math.fsum(abs(value) for value in trial.y):\n"),
        "    if margin > 0.0:\n",
    ),
    Mutation(
        "CR05",
        "the stall rule waits for the residual to double",
        _LP,
        "                and residual > 0.5 * history[-1 - _STALL]\n",
        "                and residual > 2.0 * history[-1 - _STALL]\n",
    ),
    Mutation(
        "CR06",
        "a stalled feasible program is not resumed",
        _LP,
        "    if stalled and iterations < max_iterations:\n",
        "    if False:\n",
    ),
    Mutation(
        "CR07",
        "the lift is set by the largest diagonal entry again",
        _LP,
        ("    scale = [1.0 / math.sqrt(max(matrix[i][i], floor)) for i in range(size)]\n"),
        ("    scale = [1.0 / math.sqrt(floor / _REGULARIZATION) for i in range(size)]\n"),
    ),
    Mutation(
        "CR08",
        "the scaling's floor is not relative to the largest entry",
        _LP,
        ("    floor = _REGULARIZATION * max((matrix[i][i] for i in range(size)), default=1.0)\n"),
        "    floor = 0.0 * max((matrix[i][i] for i in range(size)), default=1.0)\n",
    ),
    Mutation(
        "CR09",
        "a direction past the floating-point range is taken",
        _LP,
        ("    if not all(math.isfinite(value) for value in values):\n        raise _Overflow\n"),
        ("    if False:\n        raise _Overflow\n"),
    ),
    Mutation(
        "CR10",
        "a degenerate vertex is not checked with the iterate's multipliers",
        _LP,
        ("        candidates.append((LinearCertificate.VERTEX, vertex[0], point.y))\n"),
        "",
    ),
    Mutation(
        "CR11",
        "a constraint of fixed variables that misses is not decided",
        _LP,
        ("    missed = {number: sign for number, miss, sign in form.vacuous if miss > limit}\n"),
        "    missed: dict[int, float] = {}\n",
    ),
    Mutation(
        "CR12",
        ("a program with no row sets each variable at the bound its cost does not prefer"),
        _LP,
        "            0.0 if cost >= 0.0 else bound\n",
        "            bound if cost >= 0.0 else 0.0\n",
    ),
    Mutation(
        "CR13",
        "the step goes all the way to the boundary",
        _LP,
        "_STEP: Final = 0.995\n",
        "_STEP: Final = 1.0\n",
    ),
    Mutation(
        "CR14",
        "Phase I corrects a row's violation in one direction only",
        _LP,
        "            for sign in (1.0, -1.0):\n",
        "            for sign in (1.0,):\n",
    ),
    Mutation(
        "CR15",
        "an inequality's slack spans half its row's reach",
        _LP,
        "            slack = max(most - target, 0.0)\n",
        "            slack = max(most - target, 0.0) / 2.0\n",
    ),
    Mutation(
        "CR16",
        "the Farkas margin counts the box's least, not its most",
        _LP,
        (
            "    most = math.fsum(max(0.0, value) * upper for value, upper in zip(g, "
            "form.upper, strict=True))\n"
        ),
        (
            "    most = math.fsum(min(0.0, value) * upper for value, upper in zip(g, "
            "form.upper, strict=True))\n"
        ),
    ),
    Mutation(
        "CR17",
        "a NONCONVEX objective is not refused as such",
        _CONSTRUCTION,
        "    if kind is Convexity.NONCONVEX:\n",
        "    if False:\n",
    ),
    Mutation(
        "CR18",
        "a quadratic form over another universe is taken",
        _CONSTRUCTION,
        "    if set(form.linear) != set(universe):\n",
        "    if False:\n",
    ),
    Mutation(
        "CR19",
        "a scenario limit under a quadratic objective is admitted",
        _CONSTRUCTION,
        "    if problem.constraints.limits and not linear:\n",
        "    if False:\n",
    ),
    Mutation(
        "CR20",
        "CVaR's fractional scenario is dropped from its tail",
        _CONSTRUCTION,
        ("        [part * ordered[whole]] if part > 0.0 and whole < len(ordered) else []\n"),
        "        []\n",
    ),
    Mutation(
        "CR21",
        "CVaR's lifting spreads its excesses over one scenario too many",
        _CONSTRUCTION,
        "    share = 1.0 / ((1.0 - level) * len(rows))\n",
        "    share = 1.0 / ((1.0 - level) * (len(rows) + 1))\n",
    ),
    Mutation(
        "CR22",
        "minimum CVaR does not price its threshold",
        _CONSTRUCTION,
        ('    variables = [LinearVariable("alpha", floor, ceiling, 1.0 if priced else 0.0)]\n'),
        '    variables = [LinearVariable("alpha", floor, ceiling, 0.0)]\n',
    ),
    Mutation(
        "CR23",
        "a drawdown's peak need not be the running maximum",
        _CONSTRUCTION,
        (
            "        lifted.extend(\n"
            '            LinearRow(f"rising[{t}]", {}, {f"peak[{t}]": 1.0, f"peak[{t - '
            '1}]": -1.0}, 0.0, None)\n'
            "            for t in range(1, len(path))\n"
            "        )\n"
        ),
        "",
    ),
    Mutation(
        "CR24",
        "a maximum drawdown is not bounded at level one",
        _CONSTRUCTION,
        "        top = self.limit if self.level == 1.0 else None\n",
        "        top = None\n",
    ),
    Mutation(
        "CR25",
        "a limit's own value is not checked",
        _CONSTRUCTION,
        "        violation = max(violation, value - limit.limit)\n",
        "        violation = max(violation, 0.0)\n",
    ),
    Mutation(
        "CR26",
        "a binding limit is not named",
        _CONSTRUCTION,
        "            binding = (*binding, limit.label)\n",
        "            binding = binding\n",
    ),
    Mutation(
        "CR27",
        "a weight within the tolerance of zero holds a name",
        _CONSTRUCTION,
        (
            "    held = tuple(asset for asset in problem.universe if "
            "abs(weights[asset]) > tolerance)\n"
        ),
        ("    held = tuple(asset for asset in problem.universe if abs(weights[asset]) > 0.0)\n"),
    ),
    Mutation(
        "CR28",
        "a relaxed optimum one name over the limit is taken as within it",
        _CONSTRUCTION,
        "    if len(held) <= max_names:\n",
        "    if len(held) <= max_names + 1:\n",
    ),
    Mutation(
        "CR29",
        "names the bounds keep away from zero are not kept",
        _CONSTRUCTION,
        (
            "    kept = [asset for asset in problem.universe if _held_away(bounds, "
            "asset, tolerance)]\n"
        ),
        "    kept: list[str] = []\n",
    ),
    Mutation(
        "CR30",
        "ties go against the asset id",
        _CONSTRUCTION,
        "        key=lambda asset: (-abs(weights[asset]), asset),\n",
        ("        key=lambda asset: (-abs(weights[asset]), [-ord(c) for c in asset]),\n"),
    ),
    Mutation(
        "CR31",
        "the gap is measured in the wrong sense",
        _CONSTRUCTION,
        "        else max(0.0, _sense(problem.objective) * (value - bound))\n",
        "        else max(0.0, -_sense(problem.objective) * (value - bound))\n",
    ),
    Mutation(
        "CR32",
        "a restriction that fails is reported as restricted",
        _CONSTRUCTION,
        "    if not restricted.succeeded:\n",
        "    if False:\n",
    ),
    Mutation(
        "CR33",
        "a calendar trigger fires at every slice",
        _RB_TRIGGERS,
        "        return key != memory, key\n",
        "        return True, key\n",
    ),
    Mutation(
        "CR34",
        "a week is counted from the first of January, not by ISO",
        _RB_TRIGGERS,
        "            year, week, _ = day.isocalendar()\n",
        ("            year, week = day.year, (day.timetuple().tm_yday - 1) // 7 + 1\n"),
    ),
    Mutation(
        "CR35",
        "a slice outside every session fires",
        _RB_TRIGGERS,
        ("        if day is None:\n            return False, memory\n"),
        ("        if day is None:\n            return True, memory\n"),
    ),
    Mutation(
        "CR36",
        "the zone stated is read as UTC",
        _RB_TRIGGERS,
        ("        return datetime.fromtimestamp(instant, resolve_zone(self.zone)).date()\n"),
        ('        return datetime.fromtimestamp(instant, resolve_zone("UTC")).date()\n'),
    ),
    Mutation(
        "CR37",
        "a distance counts only the assets the target holds",
        _RB_TRIGGERS,
        "    assets = sorted(set(moment.weights) | set(target))\n",
        "    assets = sorted(target)\n",
    ),
    Mutation(
        "CR38",
        "a threshold does not fire before a first target",
        _RB_TRIGGERS,
        (
            "            return True, memory\n"
            "        return any(distance > self.distance for distance in distances), "
            "memory\n"
        ),
        (
            "            return False, memory\n"
            "        return any(distance > self.distance for distance in distances), "
            "memory\n"
        ),
    ),
    Mutation(
        "CR39",
        "drift is the largest distance, not the total",
        _RB_TRIGGERS,
        "        return math.fsum(distances) > self.amount, memory\n",
        "        return max(distances) > self.amount, memory\n",
    ),
    Mutation(
        "CR40",
        "account equity ignores a contract's multiplier",
        _RB_CAPITAL,
        "                total += quantity * prices[asset] * multipliers[asset]\n",
        "                total += quantity * prices[asset]\n",
    ),
    Mutation(
        "CR41",
        "the book is the side-signed fill, not the strategy's share of it",
        _RB_STRATEGY,
        "        share = event.attributed_quantity\n",
        "        share = None\n",
    ),
    Mutation(
        "CR42",
        "the book leaves out the orders still working",
        _RB_STRATEGY,
        (
            "            held = self._holdings.get(asset, _ZERO) + "
            "context.orders.net_quantity(asset)\n"
        ),
        "            held = self._holdings.get(asset, _ZERO)\n",
    ),
    Mutation(
        "CR43",
        "the triggers read the position, not the planned one",
        _RB_STRATEGY,
        "        planned = weigh({**position, **self._pending})\n",
        "        planned = weigh(position)\n",
    ),
    Mutation(
        "CR44",
        "a model's problem over assets the strategy was not given is taken",
        _RB_STRATEGY,
        "        if outside:\n",
        "        if False:\n",
    ),
    Mutation(
        "CR45",
        "a problem weighting an unpriced asset is taken",
        _RB_STRATEGY,
        "        if unpriced:\n",
        "        if False:\n",
    ),
    Mutation(
        "CR46",
        "a refused rebalance is not recorded",
        _RB_STRATEGY,
        ("        if answer is None:\n            self._records.append(\n"),
        ("        if answer is None:\n            (\n"),
    ),
    Mutation(
        "CR47",
        "the targets are sized at twice the capital",
        _RB_STRATEGY,
        (
            "            capital=capital,\n"
            "            prices={asset: prices[asset] for asset in universe},\n"
        ),
        (
            "            capital=capital * 2,\n"
            "            prices={asset: prices[asset] for asset in universe},\n"
        ),
    ),
    Mutation(
        "CR48",
        "a held asset the problem leaves is not sold",
        _RB_STRATEGY,
        ("                targets[asset] = _ZERO\n                target_weights[asset] = 0.0\n"),
        "                pass\n",
    ),
    Mutation(
        "CR49",
        "sells first sends the purchases too",
        _RB_STRATEGY,
        "                sent = sales\n",
        "                sent = targets\n",
    ),
    Mutation(
        "CR50",
        "a later rebalance keeps the purchases still waiting",
        _RB_STRATEGY,
        (
            "        sent = targets\n"
            "        self._pending, self._awaiting, self._pending_sequence = {}, {}, "
            "None\n"
        ),
        "        sent = targets\n",
    ),
    Mutation(
        "CR51",
        "the purchases go before every sale has filled",
        _RB_STRATEGY,
        ("        if any(self._holdings.get(a, _ZERO) != q for a, q in self._awaiting.items()):\n"),
        "        if False:\n",
    ),
    Mutation(
        "CR52",
        "costs from another book are taken",
        _RB_STRATEGY,
        "            if differ:\n",
        "            if False:\n",
    ),
    Mutation(
        "CR53",
        "a turnover limit that leaves a held asset is taken",
        _RB_STRATEGY,
        "            if left:\n",
        "            if False:\n",
    ),
    Mutation(
        "CR54",
        "a rebalance's intents carry no correlation id",
        _RB_STRATEGY,
        "                correlation_id=record.correlation_id,\n",
        "                correlation_id=None,\n",
    ),
    Mutation(
        "CR55",
        "state from another version is read",
        _RB_STRATEGY,
        "        if version != REBALANCING_STATE_VERSION:\n",
        "        if False:\n",
    ),
    Mutation(
        "CR56",
        "state with another strategy's trigger memories is read",
        _RB_STRATEGY,
        "        if len(memories) != len(self._triggers):\n",
        "        if False:\n",
    ),
    Mutation(
        "CR57",
        "an asset outside the run's registry is sized without its economics",
        _RB_STRATEGY,
        "    if not isinstance(record, InstrumentRecord):\n",
        "    if False:\n",
    ),
)

_BUSINESS_DAYS = "alphalab/conventions/business_days.py"
_FX_BOOKING = "alphalab/portfolio/engine.py"
_CONVERSION = "alphalab/rebalancing/currency.py"
_FX_TERMS = "alphalab/instrument/terms.py"
_CURVE = "alphalab/rates/curve.py"
_BOOTSTRAP = "alphalab/rates/bootstrap.py"
_RATES_PRICING = "alphalab/rates/pricing.py"
_SECURITIES = "alphalab/rates/securities.py"
_CREDIT = "alphalab/rates/credit.py"
_RATES_PAYMENTS = "alphalab/backtesting/rates_payments.py"
_ARBITRAGE = "alphalab/options/models/arbitrage.py"
_HESTON = "alphalab/options/models/heston.py"
_MONTE_CARLO = "alphalab/options/models/monte_carlo.py"
_SMILE = "alphalab/options/models/smile.py"
_CONTINUOUS = "alphalab/futures/continuous.py"
_FORWARD = "alphalab/futures/forward.py"
_LOTS = "alphalab/portfolio/lots.py"

#: M10's behaviour, one rule each.
V43_M10: tuple[Any, ...] = (
    # --- MA: markets across assets -- value dates, packs and lot relief (WS-13);
    # FX deals, lines, pending entries along their dates and a construction
    # across currencies (WS-27); curves, the bootstrap, swaps, FRAs, floaters,
    # linkers, repos, credit and a rates position's payments (WS-14); fitted
    # smiles, static arbitrage, local volatility, Heston, Monte Carlo,
    # continuous futures and forwards (WS-28) (ADR-0059, ADR-0065 to ADR-0067,
    # ADR-0077)
    Mutation(
        "MA01",
        "a business day needs one calendar open, not every",
        _BUSINESS_DAYS,
        "    return all(calendar.is_trading_day(day) for calendar in calendars)\n",
        "    return any(calendar.is_trading_day(day) for calendar in calendars)\n",
    ),
    Mutation(
        "MA02",
        "modified following crosses into the next month",
        _BUSINESS_DAYS,
        (
            "    if convention is BusinessDayConvention.MODIFIED_FOLLOWING and follow"
            "ing.month != day.month:\n"
        ),
        "    if False:\n",
    ),
    Mutation(
        "MA03",
        "preceding rolls forward",
        _BUSINESS_DAYS,
        (
            "    if convention is BusinessDayConvention.PRECEDING:\n"
            "        return _step(day, -1, calendars)\n"
        ),
        (
            "    if convention is BusinessDayConvention.PRECEDING:\n"
            "        return _step(day, 1, calendars)\n"
        ),
    ),
    Mutation(
        "MA04",
        "the end-of-month rule is ignored",
        _BUSINESS_DAYS,
        (
            "    if end_of_month and start == _last_business_day(start.year, start.mo"
            "nth, calendars):\n"
        ),
        "    if False:\n",
    ),
    Mutation(
        "MA05",
        "spot's days are counted in the settlement calendars",
        _BUSINESS_DAYS,
        "    counted = add_business_days(trade_day, rule.spot_lag, rule.counted)\n",
        "    counted = add_business_days(trade_day, rule.spot_lag, rule.settles)\n",
    ),
    Mutation(
        "MA06",
        "spot is not rolled to a day every settlement calendar is open",
        _BUSINESS_DAYS,
        "    if is_business_day(counted, rule.settles):\n        return counted\n",
        "    if True:\n        return counted\n",
    ),
    Mutation(
        "MA07",
        "a forward's tenor runs from the trade day, not spot",
        _BUSINESS_DAYS,
        (
            "    return add_tenor(spot, tenor, convention, rule.settles, end_of_month"
            "=end_of_month)\n"
        ),
        (
            "    return add_tenor(trade_day, tenor, convention, rule.settles, end_of_"
            "month=end_of_month)\n"
        ),
    ),
    Mutation(
        "MA08",
        "an NDF's fixing is counted forward from its value date",
        _BUSINESS_DAYS,
        "        cursor = _step(cursor, -1, calendars)\n",
        "        cursor = _step(cursor, 1, calendars)\n",
    ),
    Mutation(
        "MA09",
        "another calendar's holidays are taken",
        _PACKS,
        ('        if entry["calendar_id"] != calendar_id:\n            continue\n        try:\n'),
        "        try:\n",
    ),
    Mutation(
        "MA10",
        "a holiday outside the pack's range is kept",
        _PACKS,
        "        if not first <= day < last:\n",
        "        if False:\n",
    ),
    Mutation(
        "MA11",
        "an entry announced after the pack was taken is accepted",
        _PACKS,
        '            if entry["announced_at"] > self.as_of:\n',
        "            if False:\n",
    ),
    Mutation(
        "MA12",
        "LIFO relieves the earliest acquisitions",
        _LOTS,
        "        return sorted(lots, key=lambda lot: -lot.order)\n",
        "        return sorted(lots, key=lambda lot: lot.order)\n",
    ),
    Mutation(
        "MA13",
        "highest cost relieves the cheapest units",
        _LOTS,
        "    dearest = method is LotRelief.HIGHEST_COST\n",
        "    dearest = method is LotRelief.LOWEST_COST\n",
    ),
    Mutation(
        "MA14",
        "the 30-day rule reaches a 31st day",
        _LOTS,
        "        for offset in range(1, _WINDOW_DAYS + 1):\n",
        "        for offset in range(1, _WINDOW_DAYS + 2):\n",
    ),
    Mutation(
        "MA15",
        "a same-day acquisition is not matched first",
        _LOTS,
        (
            "        if same is None or same.quantity == 0 or disposal.remaining == 0"
            ":\n            continue\n"
        ),
        "        if True:\n            continue\n",
    ),
    Mutation(
        "MA16",
        "a part of a day's acquisitions relieves the whole day's cost",
        _LOTS,
        "    if quantity == day.quantity:\n        cost = day.cost\n",
        "    if True:\n        cost = day.cost\n",
    ),
    Mutation(
        "MA17",
        "a purchase pays the base and receives the quote",
        _FX_BOOKING,
        "        base_cash = base_amount if buying else -base_amount\n",
        "        base_cash = -base_amount if buying else base_amount\n",
    ),
    Mutation(
        "MA18",
        "an FX deal's commission is not paid",
        _FX_BOOKING,
        "        quote_settled = quote_cash - commission\n",
        "        quote_settled = quote_cash\n",
    ),
    Mutation(
        "MA19",
        "a leg that rounds to nothing is booked",
        _FX_BOOKING,
        "        if base_amount == 0 or quote_amount == 0:\n",
        "        if False:\n",
    ),
    Mutation(
        "MA20",
        "a leg on its pair's line is withdrawn from cash",
        _FX_BOOKING,
        "            elif amount < 0 and currency == financed:\n",
        "            elif False:\n",
    ),
    Mutation(
        "MA21",
        "an NDF's difference is the rate less the fixing",
        _FX_BOOKING,
        "        difference = ctx.multiply(notional, ctx.subtract(fixing, rate))\n",
        "        difference = ctx.multiply(notional, ctx.subtract(rate, fixing))\n",
    ),
    Mutation(
        "MA22",
        "an NDF paid in its base is not divided by the fixing",
        _FX_BOOKING,
        (
            "        owed = difference if currency == deal.currency else ctx.divide(d"
            "ifference, fixing)\n"
        ),
        "        owed = difference\n",
    ),
    Mutation(
        "MA23",
        "an outright before the trade day is dealt",
        _PIPE_CALENDARS,
        ("            if value < day:\n                raise RuntimeValidationError(\n"),
        "            if False:\n                raise RuntimeValidationError(\n",
    ),
    Mutation(
        "MA24",
        "an outright on a day a settlement calendar is closed is dealt",
        _PIPE_CALENDARS,
        "            if not is_business_day(value, dates.settles):\n",
        "            if False:\n",
    ),
    Mutation(
        "MA25",
        "an NDF that would fix before it is struck is dealt",
        _PIPE_CALENDARS,
        ("    if terms.kind is FxKind.NDF and _ndf_fixes_on(state, terms, value) < day:\n"),
        "    if False:\n",
    ),
    Mutation(
        "MA26",
        "an NDF unfixed at its value date runs on",
        _PIPE_CALENDARS,
        ("        if entry.fixes_on is None or entry.settles_at > at:\n            continue\n"),
        "        if True:\n            continue\n",
    ),
    Mutation(
        "MA27",
        "a swap's legs are booked in the order the strategy names them",
        _PIPE_PACKAGES,
        "    return tuple(sorted(requests, key=settles))\n",
        "    return tuple(requests)\n",
    ),
    Mutation(
        "MA28",
        "a forward delivers before its delivery instant",
        _PIPE_INSTRUMENTS,
        "    if timestamp < terms.delivers_at:\n",
        "    if False:\n",
    ),
    Mutation(
        "MA29",
        "a line bounds one deal, not what is owed outstanding",
        _PIPE_CASH,
        "        if ctx.add(owed, need) <= line:\n",
        "        if need <= line:\n",
    ),
    Mutation(
        "MA30",
        "a line in one currency pays another",
        _PIPE_CASH,
        ("    return line.amount if line is not None and line.currency == currency else None\n"),
        "    return line.amount if line is not None else None\n",
    ),
    Mutation(
        "MA31",
        "a line is declared on an NDF",
        _FX_TERMS,
        (
            "            if self.kind is FxKind.NDF:\n"
            "                raise InstrumentInputError(\n"
            '                    "An NDF pays a difference in one currency and exchan'
            'ges nothing; a line "\n'
        ),
        (
            "            if False:\n                raise InstrumentInputError(\n"
            '                    "An NDF pays a difference in one currency and exchan'
            'ges nothing; a line "\n'
        ),
    ),
    Mutation(
        "MA32",
        "a line is declared in a third currency",
        _FX_TERMS,
        "            if self.line.currency not in (self.base, self.quote):\n",
        "            if False:\n",
    ),
    Mutation(
        "MA33",
        "buying power counts no line's owed legs back",
        _PIPE_RISK_SYNC,
        (
            "        elif entry.cash < 0 and _on_a_line(instruments, entry.asset_id, "
            "entry.currency):\n            owed += (\n"
        ),
        "        elif False:\n            owed += (\n",
    ),
    Mutation(
        "MA34",
        "a pending debit falls due at the payment, whatever its date",
        _PIPE_CASH,
        (
            "        moves[entry.settles_at] = ctx.add(moves.get(entry.settles_at, ze"
            "ro), entry.cash)\n"
        ),
        (
            "        due = entry.settles_at if entry.cash > 0 else min(entry.settles_"
            "at, start)\n"
            "        moves[due] = ctx.add(moves.get(due, zero), entry.cash)\n"
        ),
    ),
    Mutation(
        "MA35",
        "a purchase holds every funded debit back",
        _PIPE_CASH,
        (
            "            state.portfolio.unsettled, state.config.instruments, currenc"
            "y, at, at\n        )\n"
            "        available = ctx.add(available, ctx.subtract(lowest, pending))\n"
        ),
        (
            "            state.portfolio.unsettled, state.config.instruments, currenc"
            "y, at, at\n        )\n        lowest = -_\n"
            "        available = ctx.add(available, ctx.subtract(lowest, pending))\n"
        ),
    ),
    Mutation(
        "MA36",
        "an FX deal reads the path from now, not its value date",
        _PIPE_CASH,
        (
            "            state.portfolio.unsettled, state.config.instruments, currenc"
            "y, at, settles_at\n"
        ),
        ("            state.portfolio.unsettled, state.config.instruments, currency, at, at\n"),
    ),
    Mutation(
        "MA37",
        "a pending entry's date is ignored",
        _PIPE_CASH,
        ("        if instant <= start:\n            running = ctx.add(running, moves[instant])\n"),
        "        if True:\n            running = ctx.add(running, moves[instant])\n",
    ),
    Mutation(
        "MA38",
        "a line's legs are paid from cash on the path",
        _PIPE_CASH,
        (
            "            if _on_a_line(registry, entry.asset_id, currency):\n"
            "                continue  # owed on the line, not paid from cash\n"
        ),
        "",
    ),
    Mutation(
        "MA39",
        "buying power counts back nothing the credits pay",
        _PIPE_RISK_SYNC,
        "        if paid > 0:\n            owed += (\n",
        "        if False:\n            owed += (\n",
    ),
    Mutation(
        "MA40",
        "a pair quoted the other way is multiplied",
        _CONVERSION,
        (
            "        if terms.base == currency:\n            return price\n"
            "        return ACCOUNTING_CONTEXT.divide(_ONE, price)\n"
        ),
        "        return price\n",
    ),
    Mutation(
        "MA41",
        "a forward's price converts",
        _CONVERSION,
        "            or terms.kind is not FxKind.SPOT\n",
        "",
    ),
    Mutation(
        "MA42",
        "a currency the conversion does not state converts at one",
        _CONVERSION,
        "        if currency == self.currency:\n            return _ONE\n",
        (
            "        if currency == self.currency or currency not in self.rates:\n"
            "            return _ONE\n"
        ),
    ),
    Mutation(
        "MA43",
        "a slice whose stated rate is unpriced rebalances",
        _RB_STRATEGY,
        (
            "                    if rate is None:\n"
            "                        return None  # a stated rate has no price: nothi"
            "ng is converted\n"
        ),
        ("                    if rate is None:\n                        rate = Decimal(1)\n"),
    ),
    Mutation(
        "MA44",
        "log-linear interpolation is linear in the discount factors",
        _CURVE,
        "            return log_earlier + weight * (log_later - log_earlier)\n",
        (
            "            return math.log(math.exp(log_earlier) + weight * (math.exp(l"
            "og_later) - math.exp(log_earlier)))\n"
        ),
    ),
    Mutation(
        "MA45",
        "linear zero interpolation starts from the later zero",
        _CURVE,
        ("        return -(zero_earlier + weight * (zero_later - zero_earlier)) * time\n"),
        ("        return -(zero_later + weight * (zero_later - zero_earlier)) * time\n"),
    ),
    Mutation(
        "MA46",
        "a curve extrapolates without an extrapolation stated",
        _CURVE,
        "        if self.extrapolation is None:\n            return None\n",
        "        if False:\n            return None\n",
    ),
    Mutation(
        "MA47",
        "a compounded zero rate ignores its compounding",
        _CURVE,
        ("        return periods * (float(discount ** (-1.0 / (periods * time))) - 1.0)\n"),
        "        return periods * (float(discount ** (-1.0 / time)) - 1.0)\n",
    ),
    Mutation(
        "MA48",
        "a forward rate accrues on the curve's axis, not its basis",
        _CURVE,
        ("        tau = accrual(start, end, basis, terms)\n        return (self.discount(start)"),
        ("        tau = self.time(end) - self.time(start)\n        return (self.discount(start)"),
    ),
    Mutation(
        "MA49",
        "a parallel shift moves the discount factors, not the zero rates",
        _CURVE,
        "            Pillar(pillar.day, math.exp(log - amount * time))\n",
        "            Pillar(pillar.day, math.exp(log) - amount * time)\n",
    ),
    Mutation(
        "MA50",
        "pillars out of order are accepted",
        _CURVE,
        "            if pillar.day <= previous_day:\n",
        "            if False:\n",
    ),
    Mutation(
        "MA51",
        "a deposit's equation drops its accrual",
        _BOOTSTRAP,
        (
            "        return _read(grid, self.end) * (1.0 + self.rate * self.tau) - _r"
            "ead(grid, self.start)\n"
        ),
        ("        return _read(grid, self.end) * (1.0 + self.rate) - _read(grid, self.start)\n"),
    ),
    Mutation(
        "MA52",
        "a swap's annuity reads each period's start",
        _BOOTSTRAP,
        (
            "                tau * _read(grid, time) for tau, time in zip(self.taus, "
            "self.fixed[1:], strict=True)\n"
        ),
        (
            "                tau * _read(grid, time) for tau, time in zip(self.taus, "
            "self.fixed[:-1], strict=True)\n"
        ),
    ),
    Mutation(
        "MA53",
        "a two-curve swap's floating leg is undiscounted",
        _BOOTSTRAP,
        "            (_read(grid, start) / _read(grid, end) - 1.0) * discount\n",
        "            (_read(grid, start) / _read(grid, end) - 1.0)\n",
    ),
    Mutation(
        "MA54",
        "a bond's price is not carried to its settlement",
        _BOOTSTRAP,
        ("        return self._flows(grid) - self.price * _read(grid, self.settlement)\n"),
        "        return self._flows(grid) - self.price\n",
    ),
    Mutation(
        "MA55",
        "a future's convexity adjustment is added to its forward",
        _BOOTSTRAP,
        ("        return 100.0 * (1.0 - _Simple.implied(self, grid) - self.adjustment)\n"),
        ("        return 100.0 * (1.0 - _Simple.implied(self, grid) + self.adjustment)\n"),
    ),
    Mutation(
        "MA56",
        "a pillar no rate in the search reprices is searched anyway",
        _BOOTSTRAP,
        (
            "        if at_lower != 0.0 and at_upper != 0.0 and (at_lower > 0.0) == ("
            "at_upper > 0.0):\n"
        ),
        "        if False:\n",
    ),
    Mutation(
        "MA57",
        "a known fixing is projected",
        _RATES_PRICING,
        (
            "    if period.fixing < as_of:\n"
            "        return _fixing(fixings, leg.index, period.fixing, read)\n"
        ),
        ("    if False:\n        return _fixing(fixings, leg.index, period.fixing, read)\n"),
    ),
    Mutation(
        "MA58",
        "a floating leg's spread is dropped",
        _RATES_PRICING,
        "            * (rate + float(floating.spread))\n",
        "            * rate\n",
    ),
    Mutation(
        "MA59",
        "a fixed coupon is discounted from its period's start",
        _RATES_PRICING,
        (
            "        weight = float(fixed.notional) * period.accrual * discount.disco"
            "unt(period.end)\n"
        ),
        (
            "        weight = float(fixed.notional) * period.accrual * discount.disco"
            "unt(period.start)\n"
        ),
    ),
    Mutation(
        "MA60",
        "a swap is valued as the floating leg less the fixed",
        _RATES_PRICING,
        "        fixed_value - floating_value,\n",
        "        floating_value - fixed_value,\n",
    ),
    Mutation(
        "MA61",
        "an FRA's known fixing is projected",
        _RATES_PRICING,
        (
            "    if fixed_on < as_of:\n"
            "        forward = _fixing(fixings, terms.index, fixed_on, read)\n"
        ),
        ("    if False:\n        forward = _fixing(fixings, terms.index, fixed_on, read)\n"),
    ),
    Mutation(
        "MA62",
        "an FRA settles its difference undiscounted",
        _RATES_PRICING,
        ("    return terms.notional * (fixing - terms.rate) * tau / (1 + fixing * tau)\n"),
        "    return terms.notional * (fixing - terms.rate) * tau\n",
    ),
    Mutation(
        "MA63",
        "a daily-interpolated index weighs the day itself",
        _SECURITIES,
        "    weight = ctx.divide(Decimal(day.day - 1), Decimal(days))\n",
        "    weight = ctx.divide(Decimal(day.day), Decimal(days))\n",
    ),
    Mutation(
        "MA64",
        "a linker's lag is a month short",
        _SECURITIES,
        ("    first = _print(prints, terms.index, _month_back(day, terms.lag_months))\n"),
        ("    first = _print(prints, terms.index, _month_back(day, terms.lag_months - 1))\n"),
    ),
    Mutation(
        "MA65",
        "a floored linker is not floored",
        _SECURITIES,
        "    if terms.floored and ratio < 1:\n",
        "    if False:\n",
    ),
    Mutation(
        "MA66",
        "a repo repays without its interest",
        _SECURITIES,
        "    return ctx.add(Decimal(1), ctx.multiply(terms.rate, tau))\n",
        "    return Decimal(1)\n",
    ),
    Mutation(
        "MA67",
        "a forward repo omits the cash it lends",
        _SECURITIES,
        "        value, accrued = repaid - lent, 0.0\n",
        "        value, accrued = repaid, 0.0\n",
    ),
    Mutation(
        "MA68",
        "a hazard is applied from the anchor, not its period",
        _CREDIT,
        "        log -= hazard * (time - previous)\n",
        "        log -= hazard * time\n",
    ),
    Mutation(
        "MA69",
        "a spread value is not discounted",
        _CREDIT,
        (
            "        amount * discount.discount(day) * spread.discount(day) for day, "
            "amount in stated\n"
        ),
        "        amount * spread.discount(day) for day, amount in stated\n",
    ),
    Mutation(
        "MA70",
        "a recovery is earned on survival, not default",
        _CREDIT,
        "        recover.append(d * (previous - q))\n",
        "        recover.append(d * q)\n",
    ),
    Mutation(
        "MA71",
        "a recovery of the whole notional is accepted",
        _CREDIT,
        "        if not 0.0 <= recovery < 1.0:\n",
        "        if not 0.0 <= recovery <= 1.0:\n",
    ),
    Mutation(
        "MA72",
        "a fixing published after its payment is read",
        _RATES_PAYMENTS,
        "    known = [f for f in stated if f.at <= instant]\n",
        "    known = stated\n",
    ),
    Mutation(
        "MA73",
        "a print published after its payment is read",
        _RATES_PAYMENTS,
        "        if item.index != index or item.at > instant:\n",
        "        if item.index != index:\n",
    ),
    Mutation(
        "MA74",
        "the first of a month's prints is read, not the latest",
        _RATES_PAYMENTS,
        "        if held is None or item.at > held.at:\n",
        "        if held is None:\n",
    ),
    Mutation(
        "MA75",
        "a swap's floating coupon is received",
        _RATES_PAYMENTS,
        (
            '            add(period.end, "floating", -amount if isinstance(terms, Swa'
            "pTerms) else amount)\n"
        ),
        '            add(period.end, "floating", amount)\n',
    ),
    Mutation(
        "MA76",
        "a linker's coupon is not indexed",
        _RATES_PAYMENTS,
        '            add(period.end, "indexed", ctx.multiply(real, ratio))\n',
        '            add(period.end, "indexed", real)\n',
    ),
    Mutation(
        "MA77",
        "a quote's weight is ignored by the fit's value",
        _SMILE,
        "            terms.append(weight * error * error)\n",
        "            terms.append(error * error)\n",
    ),
    Mutation(
        "MA78",
        "the fit's gradient in m has its sign flipped",
        _SMILE,
        "            parts[3].append(scale * b * (-rho - shift / root))\n",
        "            parts[3].append(scale * b * (rho + shift / root))\n",
    ),
    Mutation(
        "MA79",
        "a slice whose least variance is negative is accepted",
        _SMILE,
        ("        if self.a + self.b * self.sigma * math.sqrt(1.0 - self.rho * self.rho) < 0.0:\n"),
        "        if False:\n",
    ),
    Mutation(
        "MA80",
        "Gatheral's g drops its curvature",
        _ARBITRAGE,
        ("    return lead * lead - first * first / 4.0 * (1.0 / w + 0.25) + second / 2.0\n"),
        "    return lead * lead - first * first / 4.0 * (1.0 / w + 0.25)\n",
    ),
    Mutation(
        "MA81",
        "a calendar arbitrage reads the earlier slice less the later",
        _ARBITRAGE,
        ("            later.parameters.total_variance(k) - earlier.parameters.total_variance(k)\n"),
        ("            earlier.parameters.total_variance(k) - later.parameters.total_variance(k)\n"),
    ),
    Mutation(
        "MA82",
        "a run of violations reaching the grid's end is dropped",
        _ARBITRAGE,
        "    for index, value in enumerate([*values, 0.0]):\n",
        "    for index, value in enumerate(values):\n",
    ),
    Mutation(
        "MA83",
        "local volatility before the first expiry is not scaled",
        _ARBITRAGE,
        "        scale = maturity / slices[0].expiry\n",
        "        scale = 1.0\n",
    ),
    Mutation(
        "MA84",
        "Dupire's denominator drops its curvature",
        _ARBITRAGE,
        "        + 0.5 * second\n    )\n",
        "    )\n",
    ),
    Mutation(
        "MA85",
        "a local variance that is not positive is read",
        _ARBITRAGE,
        "    if slope <= 0.0 or denominator <= 0.0:\n",
        "    if False:\n",
    ),
    Mutation(
        "MA86",
        "Heston's put is its call",
        _HESTON,
        "    return call - s * math.exp(-q * t) + k * discount\n",
        "    return call\n",
    ),
    Mutation(
        "MA87",
        "a GBM step drops its Ito term",
        _MONTE_CARLO,
        "            step_drift = (drift - 0.5 * sigma * sigma) * dt\n",
        "            step_drift = drift * dt\n",
    ),
    Mutation(
        "MA88",
        "a knock-out pays only once it has crossed",
        _MONTE_CARLO,
        "        alive = barrier is None or crossed == barrier.kind.knocks_in\n",
        "        alive = barrier is None or crossed\n",
    ),
    Mutation(
        "MA89",
        "a down barrier is crossed upward",
        _MONTE_CARLO,
        ("    return price >= payoff.barrier if payoff.kind.up else price <= payoff.barrier\n"),
        "    return price >= payoff.barrier\n",
    ),
    Mutation(
        "MA90",
        "Heston's variance is reflected at zero, not truncated",
        _MONTE_CARLO,
        "                held = v if v > 0.0 else 0.0\n",
        "                held = abs(v)\n",
    ),
    Mutation(
        "MA91",
        "a standard error divides by the paths, not one fewer",
        _MONTE_CARLO,
        (
            "    variance = math.fsum((value - mean) * (value - mean) for value in va"
            "lues) / (paths - 1)\n"
        ),
        ("    variance = math.fsum((value - mean) * (value - mean) for value in values) / paths\n"),
    ),
    Mutation(
        "MA92",
        "a continuous series' identity omits its rolls",
        _CONTINUOUS,
        (
            "            *(\n"
            '                f"roll={event.timestamp!r}|{futures_symbol(event.outgoin'
            'g)}|{futures_symbol(event.incoming)}"\n'
            "                for event in rolls\n            ),\n"
        ),
        "",
    ),
    Mutation(
        "MA93",
        "a forward is valued undiscounted",
        _FORWARD,
        ("        discount, ACCOUNTING_CONTEXT.subtract(forward, terms.delivery_price)\n"),
        (
            "        ACCOUNTING_CONTEXT.divide(discount, discount), ACCOUNTING_CONTEX"
            "T.subtract(forward, terms.delivery_price)\n"
        ),
    ),
    Mutation(
        "MA94",
        "a forward settles at its delivery price less the underlying",
        _FX_TERMS,
        ("        return ACCOUNTING_CONTEXT.subtract(underlying_value, self.delivery_price)\n"),
        ("        return ACCOUNTING_CONTEXT.subtract(self.delivery_price, underlying_value)\n"),
    ),
)

_INCREMENTAL = "alphalab/factor_library/incremental.py"
_SORTS = "alphalab/factor_library/characteristic_portfolios.py"
_CONSTRUCTION = "alphalab/portfolio_optimizer/construction.py"
_SCREENING = "alphalab/research/screening.py"
_CSV_SOURCE = "alphalab/data/csv_source.py"
_COMMON_IDS = "alphalab/common/ids.py"
_CORE_IDS = "alphalab/core/ids.py"

#: M11's behaviour, one rule each.
V43_M11: tuple[Any, ...] = (
    # --- SP: the spine and what M11 added beside it -- the incremental evaluator
    # and characteristic-sorted portfolios (WS-25, TD-120, TD-121)
    Mutation(
        "SP01",
        "the window's compensation taken as always exact",
        _INCREMENTAL,
        "        if not (2 * (count - 1) * absolute) >> _ROUNDOFF_BITS:\n",
        "        if True:\n",
    ),
    Mutation(
        "SP02",
        "the second tier accepts a sum without its bracket",
        _INCREMENTAL,
        "            if low == (exact + bound) / unit:\n",
        "            if True:\n",
    ),
    Mutation(
        "SP03",
        "the third tier sums with fsum, not sum",
        _INCREMENTAL,
        "        return sum(window)\n",
        "        return math.fsum(window)\n",
    ),
    Mutation(
        "SP04",
        "the rolling minimum keeps the latest of equal values",
        _INCREMENTAL,
        "            while candidates and candidates[-1][1] > value:\n",
        "            while candidates and candidates[-1][1] >= value:\n",
    ),
    Mutation(
        "SP05",
        "an extreme expires one observation late",
        _INCREMENTAL,
        "        if candidates[0][0] <= index - self._window:\n",
        "        if candidates[0][0] < index - self._window:\n",
    ),
    Mutation(
        "SP06",
        "the exponential mean's weight is 2 / n",
        _INCREMENTAL,
        "        self._alpha = 2.0 / (window + 1.0)\n",
        "        self._alpha = 2.0 / window\n",
    ),
    Mutation(
        "SP07",
        "momentum ignores its skipped periods",
        _INCREMENTAL,
        "        return values[-1 - self._skip] / base - 1.0\n",
        "        return values[-1] / base - 1.0\n",
    ),
    Mutation(
        "SP08",
        "the volatility regime raises the long window's undefined return first",
        _INCREMENTAL,
        "                if at >= short_first:\n",
        "                if False:\n",
    ),
    Mutation(
        "SP09",
        "an observation at the last instant is read",
        _INCREMENTAL,
        "        if not math.isfinite(stamp) or (last is not None and stamp <= last):\n",
        "        if not math.isfinite(stamp) or (last is not None and stamp < last):\n",
    ),
    Mutation(
        "SP10",
        "a failure is forgotten after it is raised",
        _INCREMENTAL,
        "            self._failure = (type(error).__name__, str(error))\n",
        "            pass\n",
    ),
    Mutation(
        "SP11",
        "a state captured for another definition is restored",
        _INCREMENTAL,
        '    if state["feature_version"] != definition.feature_version:\n',
        "    if False:\n",
    ),
    Mutation(
        "SP12",
        "the window's sum keeps one term too many",
        _INCREMENTAL,
        "        if len(values) == self._window:\n",
        "        if len(values) > self._window:\n",
    ),
    Mutation(
        "SP13",
        "a ratio over a zero mean is divided anyway",
        _INCREMENTAL,
        "        if average == 0.0:\n",
        "        if False:\n",
    ),
    Mutation(
        "SP14",
        "the spread is the bottom less the top",
        _SORTS,
        "        measured.append((instant, (*series, series[-1] - series[0])))\n",
        "        measured.append((instant, (*series, series[0] - series[-1])))\n",
    ),
    Mutation(
        "SP15",
        "an equal-weighted portfolio averages over every asset sorted",
        _SORTS,
        (
            "            series = [math.fsum(outcomes[p] for p in group) / len(group) for group"
            " in members]\n"
        ),
        (
            "            series = [math.fsum(outcomes[p] for p in group) / len(assets) for grou"
            "p in members]\n"
        ),
    ),
    Mutation(
        "SP16",
        "a weighted portfolio divides by its members, not its weights",
        _SORTS,
        "                / math.fsum(masses[p] for p in group)\n",
        "                / len(group)\n",
    ),
    Mutation(
        "SP17",
        "an instant holding exactly the minimum is skipped",
        _SORTS,
        "        if len(assets) < minimum:\n",
        "        if len(assets) <= minimum:\n",
    ),
    Mutation(
        "SP18",
        "an asset with no forward return goes uncounted",
        _SORTS,
        "                unreturned += 1\n",
        "                unreturned += 0\n",
    ),
    Mutation(
        "SP19",
        "the sorts' data identity leaves out the returns",
        _SORTS,
        '                f"{asset},{value!r},{outcome!r}"\n',
        '                f"{asset},{value!r}"\n',
    ),
    Mutation(
        "SP20",
        "the sorts' standard errors ignore the stated lag",
        _SORTS,
        "            errors[name] = newey_west_standard_error(history, lag)\n",
        "            errors[name] = newey_west_standard_error(history, 0)\n",
    ),
    Mutation(
        "SP21",
        "a zero weight is accepted",
        _SORTS,
        "            if not (math.isfinite(mass) and mass > 0.0):\n",
        "            if not (math.isfinite(mass) and mass >= 0.0):\n",
    ),
    Mutation(
        "SP22",
        "the sort ignores the stated tie rule",
        _SORTS,
        "        placed = bucket_index(values, count, tie_break)\n",
        "        placed = bucket_index(values, count, TieBreak.LOW)\n",
    ),
    # --- SP: the array backend, screening and the columnar source (WS-09,
    # TD-117 to TD-119, ADR-0057)
    Mutation(
        "SP23",
        "a backend's construction is returned as the core's, with an identity",
        _CONSTRUCTION,
        "    if backend is None:\n        return result\n    return BackendConstructionResult(\n",
        "    if True:\n        return result\n    return BackendConstructionResult(\n",
    ),
    Mutation(
        "SP24",
        "the cross-check accepts a backend that ends in another status",
        _CONSTRUCTION,
        "    if through.status is not core.status:\n",
        "    if False:\n",
    ),
    Mutation(
        "SP25",
        "the cross-check accepts weights beyond its tolerance",
        _CONSTRUCTION,
        "        if apart > tolerance:\n",
        "        if False:\n",
    ),
    Mutation(
        "SP26",
        "the cross-check returns the backend's result",
        _CONSTRUCTION,
        "    return core\n",
        "    return through\n",
    ),
    Mutation(
        "SP27",
        "a screened book does not drift with its returns",
        _SCREENING,
        ("            [w * (1.0 + ret) / grown for w, ret in zip(weights, period, strict=True)]\n"),
        "            [w for w, ret in zip(weights, period, strict=True)]\n",
    ),
    Mutation(
        "SP28",
        "screening charges the cost rate whatever is traded",
        _SCREENING,
        "        r = gross - rate * turnover\n",
        "        r = gross - rate\n",
    ),
    Mutation(
        "SP29",
        "screening measures drawdowns from the start, not the peak",
        _SCREENING,
        "        peak = max(peak, wealth)\n",
        "        peak = peak\n",
    ),
    Mutation(
        "SP30",
        "screening's Sharpe ratio is not annualised",
        _SCREENING,
        "            sharpe = mean / volatility * math.sqrt(panel.periods_per_year)\n",
        "            sharpe = mean / volatility\n",
    ),
    Mutation(
        "SP31",
        "the screening cross-check accepts any figure",
        _SCREENING,
        "            if abs(yours - mine) > limit * (1.0 + abs(mine)):\n",
        "            if False:\n",
    ),
    Mutation(
        "SP32",
        "the screening cross-check accepts a missing figure",
        _SCREENING,
        "                if mine is not yours:\n",
        "                if False:\n",
    ),
    Mutation(
        "SP33",
        "a missing value in a column reads as the text None",
        _CSV_SOURCE,
        (
            '        rendered = [["" if value is None else str(value) for value in column] for c'
            "olumn in columns]\n"
        ),
        "        rendered = [[str(value) for value in column] for column in columns]\n",
    ),
    Mutation(
        "SP34",
        "a columnar table's rows are numbered from the header's line",
        _CSV_SOURCE,
        (
            "            RawRow(line_number=index + 2, values=tuple(column[index] for column in r"
            "endered))\n"
        ),
        (
            "            RawRow(line_number=index + 1, values=tuple(column[index] for column in r"
            "endered))\n"
        ),
    ),
    Mutation(
        "SP35",
        "columns of different lengths are read",
        _CSV_SOURCE,
        "        if len(lengths) > 1:\n",
        "        if False:\n",
    ),
    # --- SP: identifiers on the spine (WS-15, TD-114 and TD-116)
    Mutation(
        "SP36",
        "a forked child keeps its parent's unminted draws",
        _COMMON_IDS,
        "    _entropy.clear()\n",
        "    pass\n",
    ),
    Mutation(
        "SP37",
        "the version-4 bits are set a place off",
        _COMMON_IDS,
        "_VERSION_4_SET: Final = (0x8000 << 48) | (4 << 76)\n",
        "_VERSION_4_SET: Final = (0x8000 << 48) | (4 << 75)\n",
    ),
    Mutation(
        "SP38",
        "the canonical shortcut accepts a short last group",
        _CORE_IDS,
        '    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"\n',
        '    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{11,12}"\n',
    ),
    # TD-126: the execution path's states copied by their dictionary.
    Mutation(
        "SP39",
        "clonable admits a class whose __post_init__ would not run",
        "alphalab/common/evolve.py",
        '    if "__slots__" in cls.__dict__ or hasattr(cls, "__post_init__"):\n',
        '    if "__slots__" in cls.__dict__:\n',
    ),
    Mutation(
        "SP40",
        "a copy keeps the old values over the changed ones",
        "alphalab/common/evolve.py",
        # TD-141: the copy's dictionary is one merge.
        '        _set(clone, "__dict__", instance.__dict__ | changes)\n',
        '        _set(clone, "__dict__", changes | instance.__dict__)\n',
    ),
    # TD-127: the risk refresh's per-call work.
    Mutation(
        "SP41",
        "a UTC trading day is taken at a boundary's own instant",
        "alphalab/risk/limits.py",
        "            if _CLEAR_OF_A_BOUNDARY <= into <= _SECONDS_A_DAY - _CLEAR_OF_A_BOUNDARY:\n",
        "            if 0 <= into <= _SECONDS_A_DAY:\n",
    ),
    Mutation(
        "SP42",
        "a one-currency book is any book holding its base currency",
        "alphalab/portfolio/book.py",
        "        return not totals or (len(totals) == 1 and currency in totals)\n",
        "        return not totals or currency in totals\n",
    ),
    # TD-128: identifiers written a batch at a time.
    Mutation(
        "SP43",
        "a batch writes the wrong version digit",
        _COMMON_IDS,
        '    text[14::37] = b"4" * count\n',
        '    text[14::37] = b"1" * count\n',
    ),
    Mutation(
        "SP44",
        "a batch leaves the variant's digit as drawn",
        _COMMON_IDS,
        "    text[19::37] = digits[16::32].translate(_VARIANT_DIGITS)\n",
        "    text[19::37] = digits[16::32]\n",
    ),
    Mutation(
        "SP45",
        "a seeded batch is handed out last draw first",
        _COMMON_IDS,
        # Since TD-134 the batch is written in the order it is popped in.
        "        self._minted = batch\n        return batch.pop()\n",
        "        batch.reverse()\n        self._minted = batch\n        return batch.pop()\n",
    ),
    Mutation(
        "SP46",
        "an identifier's last group is written a column early",
        _COMMON_IDS,
        "*range(19, 23), *range(24, 36))\n",
        "*range(19, 23), *range(23, 35))\n",
    ),
    # TD-130: an order submitted and accepted in one state.
    Mutation(
        "SP47",
        "the fused transition stores the order as submitted",
        "alphalab/oms/engine.py",
        "        return OMSEngine._store(state, accepted, submitted, event, new=True), accepted\n",
        "        return OMSEngine._store(state, order, submitted, event, new=True), accepted\n",
    ),
    Mutation(
        "SP48",
        "the fused transition records the acceptance first",
        "alphalab/oms/engine.py",
        "        return OMSEngine._store(state, accepted, submitted, event, new=True), accepted\n",
        "        return OMSEngine._store(state, accepted, event, submitted, new=True), accepted\n",
    ),
    # TD-131: the default fill policy and the lifted cost model built once.
    Mutation(
        "SP49",
        "the default full fill used whatever quantity was stated",
        _PIPELINE,
        "        elif fill_status is FillStatus.FULL_FILL and fill_quantity is None:\n",
        "        elif fill_status is FillStatus.FULL_FILL:\n",
    ),
    Mutation(
        "SP50",
        "the default full fill used whatever outcome was stated",
        _PIPELINE,
        "        elif fill_status is FillStatus.FULL_FILL and fill_quantity is None:\n",
        "        elif fill_quantity is None:\n",
    ),
    Mutation(
        "SP51",
        "a kept cost model used whatever commission role it holds",
        "alphalab/execution/simulator.py",
        "            if lifted.commission_model is commission"
        " and lifted.slippage_model is slippage:\n",
        "            if lifted.slippage_model is slippage:\n",
    ),
    Mutation(
        "SP52",
        "a kept cost model used whatever slippage role it holds",
        "alphalab/execution/simulator.py",
        "            if lifted.commission_model is commission"
        " and lifted.slippage_model is slippage:\n",
        "            if lifted.commission_model is commission:\n",
    ),
    Mutation(
        "SP53",
        "the kept cost models never let go",
        "alphalab/execution/simulator.py",
        "        del _LIFTED[_LIFTED_KEPT:]\n",
        "        pass\n",
    ),
    Mutation(
        "SP54",
        "a strategy's holdings start afresh at every fill",
        "alphalab/allocation/engine.py",
        "            held = positions.get(strategy_id)\n",
        "            held = None\n",
    ),
    # TD-132: frozen slotted dataclasses built through their slots.
    Mutation(
        "SP55",
        "a default_factory's marker kept as the field's value",
        "alphalab/common/evolve.py",
        '            value = f"__factory_{index}__() if {item.name} is __absent_{index}__ else'
        ' {item.name}"\n',
        "            value = item.name\n",
    ),
    Mutation(
        "SP56",
        "__post_init__ never called",
        "alphalab/common/evolve.py",
        '        body.append(f"        {this}.__post_init__()")\n',
        "        pass\n",
    ),
    Mutation(
        "SP57",
        "the generated __init__'s defaults not kept",
        "alphalab/common/evolve.py",
        "    init.__defaults__ = generated.__defaults__  # type: ignore[union-attr]\n",
        "    init.__defaults__ = None\n",
    ),
    Mutation(
        "SP58",
        "the generated __init__'s annotations not kept",
        "alphalab/common/evolve.py",
        "        init.__annotations__ = dict(generated.__annotations__)\n",
        "        init.__annotations__ = {}\n",
    ),
    Mutation(
        "SP59",
        "a field outside the slots admitted",
        "alphalab/common/evolve.py",
        "        if type(slot) is not types.MemberDescriptorType:\n",
        "        if slot is None:\n",
    ),
    Mutation(
        "SP60",
        "the __init__ left named as it was built",
        "alphalab/common/evolve.py",
        '    init.__qualname__ = f"{cls.__qualname__}.__init__"\n',
        '    init.__qualname__ = "__init__"\n',
    ),
    Mutation(
        "SP61",
        "an order built by its generated __init__",
        "alphalab/oms/order.py",
        "@slot_init\n@dataclass(frozen=True, slots=True)\nclass Order:\n",
        "@dataclass(frozen=True, slots=True)\nclass Order:\n",
    ),
    # TD-133: the position book's same-side change and a single mark.
    Mutation(
        "SP62",
        "the inline move adds a long's change to the short total",
        "alphalab/portfolio/book.py",
        "            long_value = ZERO_MONEY if longs == 0 else add(long_value, change)\n",
        "            short_value = ZERO_MONEY if longs == 0 else add(short_value, change)\n",
    ),
    Mutation(
        "SP63",
        "the inline move sums a side nobody holds",
        "alphalab/portfolio/book.py",
        "            long_value = ZERO_MONEY if longs == 0 else add(long_value, change)\n",
        "            long_value = add(long_value, change)\n",
    ),
    Mutation(
        "SP64",
        "an inexact move raised as decimal's own signal",
        "alphalab/portfolio/book.py",
        "    except decimal.Inexact:\n        pass\n",
        "    except decimal.Inexact:\n        raise\n",
    ),
    Mutation(
        "SP65",
        "the old entry taken as nothing",
        "alphalab/portfolio/book.py",
        "        old_entry = _NO_ENTRY if previous is None else entries[asset_id]\n",
        "        old_entry = _NO_ENTRY\n",
    ),
    Mutation(
        "SP66",
        "a grouped book's groups left as they were",
        "alphalab/portfolio/book.py",
        "            if groups is None\n            else _regrouped(\n",
        "            if groups is not None\n            else _regrouped(\n",
    ),
    Mutation(
        "SP67",
        "a mark with nothing pending re-marks nothing",
        "alphalab/portfolio/engine.py",
        "            assets = (changed,)\n",
        "            assets = ()\n",
    ),
    Mutation(
        "SP68",
        "a mark clears every pending mark",
        "alphalab/portfolio/engine.py",
        "        pending_marks=(_pending(state.pending_marks, remove=marked) if state.pending_marks"
        " else ()),\n",
        "        pending_marks=(),\n",
    ),
    Mutation(
        "SP69",
        "a fill's commission not checked finite",
        "alphalab/portfolio/engine.py",
        '        require_finite(commission, "A fill\'s commission", '
        "exception_type=InvalidTransactionError)\n",
        "        pass\n",
    ),
    # TD-127, amended: the arithmetic ends where Windows' conversion does.
    Mutation(
        "SP70",
        "the trading day's arithmetic past the year 3000",
        "alphalab/risk/limits.py",
        "_ARITHMETIC_SPAN: Final = (0.0, 32_535_216_000.0)\n",
        "_ARITHMETIC_SPAN: Final = (0.0, 253_402_214_400.0)\n",
    ),
    # TD-134: a seeded batch's bits drawn in one call.
    Mutation(
        "SP71",
        "a seeded batch's bytes written least significant first",
        _COMMON_IDS,
        '            self._random.getrandbits(128 * _BATCH).to_bytes(16 * _BATCH, "big")\n',
        '            self._random.getrandbits(128 * _BATCH).to_bytes(16 * _BATCH, "little")\n',
    ),
    # A CVaR tail emptied by the interpolation's rounding (fixed at M11).
    Mutation(
        "SP75",
        "a CVaR tail rounded empty left empty",
        "alphalab/analytics/metrics.py",
        "    tail = [r for r in ordered if r <= threshold]"
        " or [r for r in ordered if r <= ordered[0]]\n",
        "    tail = [r for r in ordered if r <= threshold]\n",
    ),
    # TD-137: the accounting context switched once where switching again changes nothing.
    Mutation(
        "SP76",
        "the resync after a fill keeps a context user code may have changed",
        _PIPE_REPORTS,
        "        state.risk, portfolio, state.config.instruments, rates, as_of=report.timestamp\n",
        "        state.risk, portfolio, state.config.instruments, rates, as_of=report.timestamp,"
        " context_kept=True\n",
    ),
    Mutation(
        "SP77",
        "a resync told to switch computes its net asset value and refresh without switching",
        "alphalab/runtime/_pipeline/risk_sync.py",
        "    marked = (_valued_and_refreshed_body if context_kept else _valued_and_refreshed)(\n",
        "    marked = _valued_and_refreshed_body(\n",
    ),
    Mutation(
        "SP78",
        "a slice close with an order working answered as nothing to close",
        "alphalab/runtime/run.py",
        "    return not wants_slices(pipeline.strategy) and not pipeline.oms.active_orders\n",
        "    return not wants_slices(pipeline.strategy)\n",
    ),
    Mutation(
        "SP79",
        "a function the decorator never wrapped taken as its body",
        "alphalab/common/arithmetic.py",
        '        raise TypeError(f"{pinned!r} is not a function in_accounting_context decorated")'
        " from None\n",
        "        return pinned\n",
    ),
    Mutation(
        "SP80",
        "a portfolio fill computed in its caller's context",
        "alphalab/portfolio/engine.py",
        "    @staticmethod\n    @in_accounting_context\n    def apply_fill(\n",
        "    @staticmethod\n    def apply_fill(\n",
    ),
    # TD-138: transitions that ran back to back share one switch; one execution state a fill.
    Mutation(
        "SP81",
        "a fill's execution left unapplied to the allocation ledger",
        _PIPE_REPORTS,
        "    return _apply_execution(recorded, order_id, executed_notional, timestamp)\n",
        "    return recorded\n",
    ),
    Mutation(
        "SP82",
        "a fill's allocation recorded in its caller's context",
        _PIPE_REPORTS,
        "@in_accounting_context\ndef _fill_allocated(\n",
        "def _fill_allocated(\n",
    ),
    Mutation(
        "SP83",
        "the merged resync's margin taken as exposure and used as net asset value",
        "alphalab/runtime/_pipeline/risk_sync.py",
        "    margin = MarginStatus(available_margin=nav, margin_used=exposure.gross_exposure)\n",
        "    margin = MarginStatus(available_margin=exposure.gross_exposure, margin_used=nav)\n",
    ),
    Mutation(
        "SP84",
        "a simulated full fill recorded without its submission",
        "alphalab/execution/engine.py",
        "            return _executed(state, submitted, report)\n",
        "            return _executed(state, state.events, report)\n",
    ),
    Mutation(
        "SP85",
        "a batch of two orders sent without its reductions first",
        "alphalab/allocation/engine.py",
        "        if len(emitted) > 1:\n",
        "        if len(emitted) > 2:\n",
    ),
    Mutation(
        "SP86",
        "the budget read without its cash buffer",
        "alphalab/allocation/engine.py",
        "        available = state.budget.available_global_capital\n",
        "        available = state.budget.global_capital\n",
    ),
    # TD-139: an order id's text kept; a first working order's set built directly.
    Mutation(
        "SP87",
        "an order id's kept text not its UUID's",
        "alphalab/oms/ids.py",
        "        text = str(order_id.value)\n",
        "        text = order_id.value.hex\n",
    ),
    Mutation(
        "SP88",
        "a one-member set's size recorded as none",
        "alphalab/common/persistent_map.py",
        "        members._size = 1\n",
        "        members._size = 0\n",
    ),
    # TD-140: work a record did twice, or rebuilt where nothing changed, done once.
    Mutation(
        "SP89",
        "a kept trading day read for another limit at the same instant",
        "alphalab/risk/engine.py",
        "        if last[0] is limit and last[1] == timestamp:\n",
        "        if last[1] == timestamp:\n",
    ),
    Mutation(
        "SP90",
        "a zero price shown refused as a negative one",
        "alphalab/runtime/_pipeline/records.py",
        "            if not price >= 0:\n",
        "            if not price > 0:\n",
    ),
    Mutation(
        "SP91",
        "a log extended from an older view keeps the entries past its end",
        "alphalab/common/append_log.py",
        "            buffer = buffer[start : start + length]\n            buffer.extend(added)\n",
        "            buffer = buffer[:]\n            buffer.extend(added)\n",
    ),
    Mutation(
        "SP92",
        "a fused transition's acceptance logged before its submission",
        "alphalab/oms/engine.py",
        "            pair = (event, then)\n",
        "            pair = (then, event)\n",
    ),
    Mutation(
        "SP93",
        "a refused transition's text left unformatted",
        "alphalab/oms/order.py",
        "            raise InvalidTransitionError(refusal.format(self.status))\n",
        "            raise InvalidTransitionError(refusal)\n",
    ),
    Mutation(
        "SP94",
        "a stop-limit order validated without its stop",
        "alphalab/oms/validation.py",
        "_STOPS: Final = frozenset({OrderType.STOP, OrderType.STOP_LIMIT})\n",
        "_STOPS: Final = frozenset({OrderType.STOP})\n",
    ),
    Mutation(
        "SP95",
        "a cost rounded to the unit kept for another currency",
        "alphalab/execution/costs.py",
        "        quantum = _MINOR_UNIT.get(units)\n",
        "        quantum = _MINOR_UNIT.get(2)\n",
    ),
    Mutation(
        "SP96",
        "a quiet record's allocation start dropped",
        _PIPELINE,
        "            current = evolve(current, strategy=strategy, allocation=allocation)\n",
        "            current = evolve(current, strategy=strategy)\n",
    ),
    # TD-141: a clonable state's copy given its dictionary whole.
    Mutation(
        "SP97",
        "a copy shares its dictionary with the original",
        "alphalab/common/evolve.py",
        '        _set(clone, "__dict__", instance.__dict__ | changes)\n',
        '        _set(clone, "__dict__", instance.__dict__.__ior__(changes))\n',
    ),
    # TD-142: a fill's allocation and its release in one state; no growth asked without
    # a registry.
    Mutation(
        "SP98",
        "a terminal order's reservation released whether or not it is held",
        "alphalab/runtime/_pipeline/risk_checks.py",
        "    if text in allocation.reservations:\n",
        "    if True:\n",
    ),
    Mutation(
        "SP99",
        "a terminal order's contributions kept",
        "alphalab/runtime/_pipeline/risk_checks.py",
        "    return AllocationEngine.retire_contributions(allocation, text)\n",
        "    return allocation\n",
    ),
    Mutation(
        "SP100",
        "a fill's release left out of the state its allocation is taken into",
        _PIPE_REPORTS,
        # TD-145: the release is kept in the allocation the state takes in later.
        "            allocation = released\n",
        "            pass\n",
    ),
    Mutation(
        "SP101",
        "growth left unasked of a run that declares instruments",
        "alphalab/runtime/_pipeline/routing.py",
        "        if current.config.instruments is not None and _increases(current, request):\n",
        "        if current.config.instruments is None and _increases(current, request):\n",
    ),
    # TD-143: a capture's writing and its series made cheaper, every output the same.
    Mutation(
        "SP102",
        "an exact float's infinity written as a number",
        _CAPTURE,
        "    if value - value == 0.0:\n",
        "    if value == value:\n",
    ),
    Mutation(
        "SP103",
        "a mapping's key quoted whatever its type",
        _CAPTURE,
        '                (_quote(key) if type(key) is str else _key(key)) + ":" + '
        "writers[type(item)](item)\n",
        '                _quote(key) + ":" + writers[type(item)](item)\n',
    ),
    Mutation(
        "SP104",
        "a log of one entry written without its brackets",
        _CAPTURE,
        '        return "[" + entries[type(entry)](entry) + "]"\n',
        "        return entries[type(entry)](entry)\n",
    ),
    Mutation(
        "SP105",
        "a step of one equity point written without the fourth log's brackets",
        _CAPTURE,
        '                return "[[],[],[],[" + _ENTRIES[type(point)](point) + "]]"\n',
        '                return "[[],[],[]," + _ENTRIES[type(point)](point) + "]"\n',
    ),
    Mutation(
        "SP106",
        "an unmoved period's return written as -0.0",
        _CAPTURE,
        "                self.returns.append(0.0)\n",
        "                self.returns.append(-0.0)\n",
    ),
    Mutation(
        "SP107",
        "an excluded series' flows short-cut away",
        _CAPTURE,
        "                and not self._excluded\n",
        "                and True\n",
    ),
    Mutation(
        "SP108",
        "an infinite unmoved equity short-cut",
        _CAPTURE,
        "                and equity.is_finite()\n",
        "                and True\n",
    ),
    Mutation(
        "SP109",
        "an equity that is not a Decimal asked whether it is finite",
        _CAPTURE,
        "                and type(equity) is Decimal\n",
        "                and True\n",
    ),
    Mutation(
        "SP110",
        "a record's series id taken from another series' identification",
        _CAPTURE,
        "    if held is not None and held[0] is instants and held[1] is returns and held[2] is "
        "insolvent_at:\n",
        "    if held is not None and held[1] is returns and held[2] is insolvent_at:\n",
    ),
    Mutation(
        "SP111",
        "a finished capture's identification kept",
        _CAPTURE,
        "            _IDENTIFIED[0] = None\n",
        "            pass\n",
    ),
    Mutation(
        "SP112",
        "a record's instants checked for order the wrong way round",
        _CAPTURE,
        "        if any(map(le, instants[1:], instants)):\n",
        "        if any(map(le, instants, instants[1:])):\n",
    ),
    Mutation(
        "SP113",
        "a record's values asked whether any is finite, not all",
        _CAPTURE,
        "            if not all(map(math.isfinite, getattr(self, name))):\n",
        "            if not any(map(math.isfinite, getattr(self, name))):\n",
    ),
    Mutation(
        "SP114",
        "the observer not told of a slice close",
        _ENGINE,
        "                # the observer was last told of (TD-143).\n                if observe "
        "is not None:\n                    observe(state, cursor.rates)\n",
        "                # the observer was last told of (TD-143).\n",
    ),
    Mutation(
        "SP115",
        "the observer told again of the state it was last told of",
        _ENGINE,
        "                # the observer was last told of (TD-143).\n                if observe "
        "is not None:\n                    observe(state, cursor.rates)\n",
        "                # the observer was last told of (TD-143).\n            if observe is "
        "not None:\n                observe(state, cursor.rates)\n",
    ),
    Mutation(
        "SP116",
        "a one-field record's field read off the record itself",
        _CAPTURE,
        "            item = read_one(value)\n",
        "            item = value\n",
    ),
    Mutation(
        "SP117",
        "a numeric record's values written by its template whatever their types",
        _CAPTURE,
        "        if tuple(map(type, values)) == signature:\n",
        "        if True:\n",
    ),
    Mutation(
        "SP118",
        "a numeric record's infinite float written by its template",
        _CAPTURE,
        "                if item - item != 0.0:\n",
        "                if False:\n",
    ),
    Mutation(
        "SP119",
        "a numeric record's float quoted as a Decimal is",
        _CAPTURE,
        '_NUMERIC_FORMS: Final[Mapping[type, str]] = {Decimal: \':"%s"\', float: ":%r", int: '
        '":%d"}\n',
        "_NUMERIC_FORMS: Final[Mapping[type, str]] = {Decimal: ':\"%s\"', float: ':\"%r\"', "
        'int: ":%d"}\n',
    ),
    # TD-144: generators taken out of what a run asks of every record.
    Mutation(
        "SP120",
        "a daily loss breach dropped when no drawdown is breached",
        "alphalab/risk/engine.py",
        "            return () if daily is None else (daily,)\n",
        "            return ()\n",
    ),
    Mutation(
        "SP121",
        "the two breaches given the other way round",
        "alphalab/risk/engine.py",
        "        return (drawdown,) if daily is None else (drawdown, daily)\n",
        "        return (drawdown,) if daily is None else (daily, drawdown)\n",
    ),
    Mutation(
        "SP122",
        "feedback wanted by the first strategy a topic reaches alone",
        "alphalab/runtime/_pipeline/feedback.py",
        "            if held[strategy_id].status is StrategyStatus.RUNNING:\n                "
        "return True\n",
        "            return held[strategy_id].status is StrategyStatus.RUNNING\n",
    ),
    Mutation(
        "SP123",
        "slices wanted by the first strategy they reach alone",
        "alphalab/runtime/execution_pipeline.py",
        "        if held[strategy_id].status is StrategyStatus.RUNNING and defines_on_slice(\n "
        "           held[strategy_id].instance\n        ):\n            return True\n",
        "        return held[strategy_id].status is StrategyStatus.RUNNING and "
        "defines_on_slice(\n            held[strategy_id].instance\n        )\n",
    ),
    Mutation(
        "SP124",
        "child fills wanted by the first strategy they reach alone",
        "alphalab/runtime/_pipeline/feedback.py",
        "        if held[strategy_id].status is StrategyStatus.RUNNING and "
        "defines_on_child_fill(\n            held[strategy_id].instance\n        ):\n          "
        "  return True\n",
        "        return held[strategy_id].status is StrategyStatus.RUNNING and "
        "defines_on_child_fill(\n            held[strategy_id].instance\n        )\n",
    ),
    Mutation(
        "SP125",
        "an unpriced intent's finding cleared by the loop's end",
        "alphalab/runtime/_pipeline/routing.py",
        "            unpriced_intents = True\n            break\n",
        "            unpriced_intents = True\n",
    ),
    Mutation(
        "SP126",
        "a run's cancels skipped when one is asked for",
        "alphalab/runtime/_pipeline/amendments.py",
        "        if intent.kind is IntentKind.CANCEL:\n            break\n",
        "        if intent.kind is IntentKind.CANCEL:\n            return state\n",
    ),
    Mutation(
        "SP127",
        "a run's amends skipped when one is asked for",
        "alphalab/runtime/_pipeline/amendments.py",
        "        if intent.kind is IntentKind.AMEND:\n            break\n",
        "        if intent.kind is IntentKind.AMEND:\n            return state, _NO_ROUTING\n",
    ),
    Mutation(
        "SP128",
        "an exercise left among the intents sized into orders",
        "alphalab/runtime/_pipeline/packages.py",
        "        if intent.kind in _NOT_ORDERS:\n            break\n",
        "        if intent.kind in _NOT_ORDERS:\n            return intents\n",
    ),
    Mutation(
        "SP129",
        "contributions in the order they were met, not by strategy",
        "alphalab/core/contribution.py",
        "        [StrategyContribution(strategy_id, totals[strategy_id]) for strategy_id in "
        "sorted(totals)]\n",
        "        [StrategyContribution(strategy_id, totals[strategy_id]) for strategy_id in "
        "totals]\n",
    ),
    Mutation(
        "SP130",
        "an election recorded for every intent but an election",
        "alphalab/runtime/_pipeline/exercises.py",
        "            if intent.kind is IntentKind.ELECT\n",
        "            if intent.kind is not IntentKind.ELECT\n",
    ),
    Mutation(
        "SP131",
        "pending marks asked whether each is after the next",
        "alphalab/portfolio/engine.py",
        "        if type(pending) is not tuple or any(map(le, pending[1:], pending)):\n",
        "        if type(pending) is not tuple or any(map(le, pending, pending[1:])):\n",
    ),
    Mutation(
        "SP132",
        "a topic's strategies given in reverse",
        "alphalab/strategy/subscription.py",
        "        return tuple(map(self.ids.__getitem__, positions))\n",
        "        return tuple(map(self.ids.__getitem__, reversed(positions)))\n",
    ),
    Mutation(
        "SP133",
        "a record's violations kept whether or not found",
        "alphalab/risk/engine.py",
        "        violations = tuple([result for result in checks if result is not None])\n",
        "        violations = tuple([result for result in checks])\n",
    ),
    # TD-145: a record's pipeline states fused where nothing reads between them.
    Mutation(
        "SP134",
        "no batch taken for an instruction",
        "alphalab/runtime/_pipeline/amendments.py",
        "    else:\n        return False\n    return True\n",
        "    else:\n        return False\n    return False\n",
    ),
    Mutation(
        "SP135",
        "an approved order's risk judgement left out of its state",
        "alphalab/runtime/_pipeline/routing.py",
        "        current = evolve(current, risk=risk, oms=oms)\n",
        "        current = evolve(current, oms=oms)\n",
    ),
    Mutation(
        "SP136",
        "a refused order's risk judgement left out of the state",
        "alphalab/runtime/_pipeline/routing.py",
        "            current = evolve(current, risk=risk)\n",
        "            pass\n",
    ),
    Mutation(
        "SP137",
        "a report's fill left out of the OMS the state takes in",
        _PIPE_REPORTS,
        "        current = _apply_report_to_portfolio(current, report, order.side, rates, "
        "oms=oms)\n",
        "        current = _apply_report_to_portfolio(current, report, order.side, rates)\n",
    ),
    Mutation(
        "SP138",
        "an earlier report's allocation not taken in before the next is booked",
        _PIPE_REPORTS,
        "        if allocation is not None:\n            current = evolve(current, "
        "allocation=allocation)\n",
        "        if False:\n            current = evolve(current, allocation=allocation)\n",
    ),
    Mutation(
        "SP139",
        "the last report's allocation left out of the reports' state",
        _PIPE_REPORTS,
        "            allocation=allocation,\n            fills=current.fills.extend(fills),\n",
        "            fills=current.fills.extend(fills),\n",
    ),
    Mutation(
        "SP140",
        "the OMS a report left dropped by the portfolio's state",
        _PIPE_REPORTS,
        "    return evolve(state, oms=oms, portfolio=portfolio, risk=risk, "
        "trade_records=trade_records)\n",
        "    return evolve(state, portfolio=portfolio, risk=risk, trade_records=trade_records)\n",
    ),
    Mutation(
        "SP141",
        "a batch with an instruction allocated without the instructions step",
        "alphalab/runtime/execution_pipeline.py",
        "        if _instructs(intents):\n",
        "        if False:\n",
    ),
    # TD-135: a record that asks nothing skips what an empty batch leaves undone.
    Mutation(
        "SP72",
        "a batch whose every intent was refused goes unrouted",
        _PIPELINE,
        "        if ordered:\n"
        "            current, routed = _route_requests("
        "current, event, ordered, requests, policy, rates)\n",
        "        if requests:\n"
        "            current, routed = _route_requests("
        "current, event, ordered, requests, policy, rates)\n",
    ),
    Mutation(
        "SP73",
        "what only feedback asked is neither exercised nor elected",
        _PIPELINE,
        "        asked = (*intents, *feedback_intents)\n        if asked:\n",
        "        asked = (*intents, *feedback_intents)\n        if intents:\n",
    ),
    Mutation(
        "SP74",
        "an empty batch's budget prices left unread",
        "alphalab/runtime/_pipeline/routing.py",
        "            timestamp,\n"
        "            _budget_prices(state, market_prices, rates, timestamp),\n"
        "        )\n"
        "    lots, minimums, multipliers = _instrument_grid(state, intents)\n",
        "            timestamp,\n"
        "        )\n"
        "    lots, minimums, multipliers = _instrument_grid(state, intents)\n",
    ),
)


_EPISODES = "alphalab/backtesting/episodes.py"
_RL_PROTOCOL = "alphalab/reinforcement_learning/protocol.py"
_RL_OBSERVING = "alphalab/reinforcement_learning/observing.py"
_RL_STRATEGY = "alphalab/reinforcement_learning/strategy.py"
_PATHS = "alphalab/scenario/paths.py"
_STRESS = "alphalab/backtesting/stress.py"
_FAMILIES = "alphalab/lifecycle/stress.py"
_REGIME_EVALUATION = "alphalab/research/regime_evaluation.py"

#: M12's behaviour, one rule each.
V43_M12: tuple[Any, ...] = (
    # --- EP: episodes over datasets, the protocol, observations and policies
    # (WS-16, ADR-0069, TD-146)
    Mutation(
        "EP01",
        "an episode runs under a configuration that is not a RunConfig",
        _EPISODES,
        "        if not isinstance(self.config, RunConfig):\n",
        "        if False:\n",
    ),
    Mutation(
        "EP02",
        "an episode runs with no RiskLimits declared",
        _EPISODES,
        "        if not isinstance(self.config.pipeline.risk_limits, RiskLimits):\n",
        "        if False:\n",
    ),
    Mutation(
        "EP03",
        "an episode runs in a mode other than a backtest",
        _EPISODES,
        "        if self.config.mode is not ExecutionMode.BACKTEST:\n",
        "        if False:\n",
    ),
    Mutation(
        "EP04",
        "an episode trades an asset no record is about",
        _EPISODES,
        "        if absent:\n",
        "        if False:\n",
    ),
    Mutation(
        "EP05",
        "an action space weighing other assets than the episode trades",
        _EPISODES,
        "        if self.actions.width != len(assets):\n",
        "        if False:\n",
    ),
    Mutation(
        "EP06",
        "a period whose first instant is after its last",
        _EPISODES,
        "        if first > last:\n",
        "        if False:\n",
    ),
    Mutation(
        "EP07",
        "an environment named by its dataset's id, not its content",
        _EPISODES,
        '                "digest": dataset_digest(self.dataset),\n',
        '                "digest": self.dataset.dataset_id,\n',
    ),
    Mutation(
        "EP08",
        "an environment's name blind to its warm-up",
        _EPISODES,
        '            "warm_up": self.warm_up,\n',
        '            "warm_up": 0,\n',
    ),
    Mutation(
        "EP09",
        "an environment's name blind to its period",
        _EPISODES,
        '            "period": [float(self.period[0]), float(self.period[1])],\n',
        '            "period": [],\n',
    ),
    Mutation(
        "EP10",
        "an environment's name blind to its run's configuration",
        _EPISODES,
        "        text = serialize(spec.key(configuration_id))\n",
        '        text = serialize(spec.key(""))\n',
    ),
    Mutation(
        "EP11",
        "episodes drawn past the period's last instant",
        _EPISODES,
        "        if instant < first or instant > last:\n",
        "        if instant < first:\n",
    ),
    Mutation(
        "EP12",
        "a period one instant too short for an episode accepted",
        _EPISODES,
        "        span = spec.warm_up + spec.length + 1\n        if len(slices) < span:\n",
        "        span = spec.warm_up + spec.length\n        if len(slices) < span:\n",
    ),
    Mutation(
        "EP13",
        "a configuration funded inside the period accepted",
        _EPISODES,
        "        if spec.config.start_timestamp >= slices[0][0]:\n",
        "        if False:\n",
    ),
    Mutation(
        "EP14",
        "the episode drawn without its seed",
        _EPISODES,
        "        start = random.Random(seed).randrange(self.episodes)\n",
        "        start = random.Random(0).randrange(self.episodes)\n",
    ),
    Mutation(
        "EP15",
        "the warm-up one instant short of the first decision",
        _EPISODES,
        "        for instant, records in window[: spec.warm_up + 1]:\n",
        "        for instant, records in window[: spec.warm_up]:\n",
    ),
    Mutation(
        "EP16",
        "the reward's sign reversed",
        _EPISODES,
        "        reward = ACCOUNTING_CONTEXT.subtract(nav, episode.nav)\n",
        "        reward = ACCOUNTING_CONTEXT.subtract(episode.nav, nav)\n",
    ),
    Mutation(
        "EP17",
        "an insolvent step does not end the episode",
        _EPISODES,
        "        episode.done = insolvent or episode.index == len(episode.window) - 1\n",
        "        episode.done = episode.index == len(episode.window) - 1\n",
    ),
    Mutation(
        "EP18",
        "the approved orders counted as the refused",
        _EPISODES,
        "        refused = sum(1 for decision in judged if not decision.approved)\n",
        "        refused = sum(1 for decision in judged if decision.approved)\n",
    ),
    Mutation(
        "EP19",
        "a step's fills counted from the run's start",
        _EPISODES,
        "        fills = len(state.pipeline.fills) + state.pipeline.fills.dropped - filled\n",
        "        fills = len(state.pipeline.fills) + state.pipeline.fills.dropped\n",
    ),
    Mutation(
        "EP20",
        "a done episode steps on",
        _EPISODES,
        "        if episode.done:\n",
        "        if False:\n",
    ),
    Mutation(
        "EP21",
        "an insolvent book observed",
        _EPISODES,
        "        if insolvent:\n            observation = episode.observation\n",
        "        if False:\n            observation = episode.observation\n",
    ),
    Mutation(
        "EP22",
        "an observation holding a value that is not finite",
        _RL_PROTOCOL,
        "            if type(value) is not float or not math.isfinite(value):\n",
        "            if type(value) is not float:\n",
    ),
    Mutation(
        "EP23",
        "an observation naming a value twice",
        _RL_PROTOCOL,
        "        if len(set(self.names)) != len(self.names):\n",
        "        if False:\n",
    ),
    Mutation(
        "EP24",
        "a discrete action given as a bool",
        _RL_PROTOCOL,
        "        if isinstance(action, bool) or not isinstance(action, int):\n",
        "        if not isinstance(action, int):\n",
    ),
    Mutation(
        "EP25",
        "a negative index chooses from the end",
        _RL_PROTOCOL,
        "        if not 0 <= action < len(self.choices):\n",
        "        if not action < len(self.choices):\n",
    ),
    Mutation(
        "EP26",
        "choices weighing different numbers of assets",
        _RL_PROTOCOL,
        "            if width is not None and len(choice) != width:\n",
        "            if False:\n",
    ),
    Mutation(
        "EP27",
        "a weight on its bound refused",
        _RL_PROTOCOL,
        "            if not self.lower <= weight <= self.upper:\n",
        "            if not self.lower < weight < self.upper:\n",
    ),
    Mutation(
        "EP28",
        "a weight outside its bounds accepted",
        _RL_PROTOCOL,
        "            if not self.lower <= weight <= self.upper:\n",
        "            if False:\n",
    ),
    Mutation(
        "EP29",
        "the gross bound never checked",
        _RL_PROTOCOL,
        "        if total > self.gross:\n",
        "        if False:\n",
    ),
    Mutation(
        "EP30",
        "the gross bound measured on signed weights",
        _RL_PROTOCOL,
        "        total = math.fsum(abs(weight) for weight in weights)\n",
        "        total = math.fsum(weights)\n",
    ),
    Mutation(
        "EP31",
        "a weight written as its binary expansion",
        _RL_PROTOCOL,
        "            target=Decimal(repr(weight)),\n",
        "            target=Decimal(weight),\n",
    ),
    Mutation(
        "EP32",
        "an action's intents asking for quantities, not weights",
        _RL_PROTOCOL,
        "            kind=IntentKind.TARGET_WEIGHT,\n",
        "            kind=IntentKind.TARGET_QUANTITY,\n",
    ),
    Mutation(
        "EP33",
        "a gross bound of zero accepted",
        _RL_PROTOCOL,
        "        if gross <= 0.0:\n",
        "        if gross < 0.0:\n",
    ),
    Mutation(
        "EP34",
        "a lower bound above the upper accepted",
        _RL_PROTOCOL,
        "        if lower > upper:\n",
        "        if False:\n",
    ),
    Mutation(
        "EP35",
        "a position in another currency weighed as if in the book's",
        _RL_OBSERVING,
        "        if position.currency != currency:\n",
        "        if False:\n",
    ),
    Mutation(
        "EP36",
        "weights read from a book at or below zero",
        _RL_OBSERVING,
        "    if nav <= 0:\n",
        "    if False:\n",
    ),
    Mutation(
        "EP37",
        "net asset value without the cash",
        _RL_OBSERVING,
        "    nav = cash\n",
        "    nav = Decimal(0)\n",
    ),
    Mutation(
        "EP38",
        "the values named feature by feature, held asset by asset",
        _RL_OBSERVING,
        '        names = [f"{asset}:{d.feature_id}" for asset in assets for d in self.features]\n',
        '        names = [f"{asset}:{d.feature_id}" for d in self.features for asset in assets]\n',
    ),
    Mutation(
        "EP39",
        "a feature with no value yet observed",
        _RL_OBSERVING,
        "                if value is None:\n",
        "                if False:\n",
    ),
    Mutation(
        "EP40",
        "a record of an asset not traded read",
        _RL_OBSERVING,
        "        if features is None:\n            return\n",
        "        if False:\n            return\n",
    ),
    Mutation(
        "EP41",
        "a policy deciding before it may trade",
        _RL_STRATEGY,
        "        if event.timestamp < self._trade_from:\n",
        "        if False:\n",
    ),
    Mutation(
        "EP42",
        "a policy's first decision skipped",
        _RL_STRATEGY,
        "        if event.timestamp < self._trade_from:\n",
        "        if event.timestamp <= self._trade_from:\n",
    ),
    Mutation(
        "EP43",
        "a restored policy strategy forgetting what it observed",
        _RL_STRATEGY,
        "        self._builder = ObservationBuilder.restore(\n",
        "        self._builder = ObservationBuilder(self._observation, self._assets)\n"
        "        ObservationBuilder.restore(\n",
    ),
    Mutation(
        "EP44",
        "a policy recorded beside an environment that is not a digest",
        _RL_STRATEGY,
        "    if not isinstance(environment_id, str) or len(environment_id) != 64:\n",
        "    if not isinstance(environment_id, str):\n",
    ),
    Mutation(
        "EP45",
        "a policy recorded beside another seed",
        _RL_STRATEGY,
        "        seed=seed,\n",
        "        seed=0,\n",
    ),
    Mutation(
        "EP46",
        "a policy restored by a name that is not an artifact id",
        _RL_STRATEGY,
        "    if not isinstance(artifact_id, str) or not"
        " artifact_id.startswith(ARTIFACT_URI_SCHEME):\n",
        "    if not isinstance(artifact_id, str):\n",
    ),
    # --- EP: path stresses, stress families and evaluation by regime (WS-18,
    # ADR-0078, TD-147)
    Mutation(
        "EP47",
        "a gap that takes a price to zero accepted",
        _PATHS,
        '        if _decimal(self.move, "PriceGap.move") <= Decimal(-1):\n',
        '        if _decimal(self.move, "PriceGap.move") < Decimal(-1):\n',
    ),
    Mutation(
        "EP48",
        "a drought that narrows the spread accepted",
        _PATHS,
        '        if _decimal(self.spread, "LiquidityDrought.spread") < Decimal(1):\n',
        '        if _decimal(self.spread, "LiquidityDrought.spread") < Decimal(0):\n',
    ),
    Mutation(
        "EP49",
        "a drought leaving no depth accepted",
        _PATHS,
        "        if not Decimal(0) < depth <= Decimal(1):\n",
        "        if not Decimal(0) <= depth <= Decimal(1):\n",
    ),
    Mutation(
        "EP50",
        "a correlation break of one asset accepted",
        _PATHS,
        "        if not isinstance(self.assets, tuple) or len(self.assets) < 2:\n",
        "        if not isinstance(self.assets, tuple) or len(self.assets) < 1:\n",
    ),
    Mutation(
        "EP51",
        "a correlation break naming an asset twice",
        _PATHS,
        "        if len(set(self.assets)) != len(self.assets):\n",
        "        if False:\n",
    ),
    Mutation(
        "EP52",
        "a window that ends before it starts",
        _PATHS,
        '    if _instant(start, f"{owner}.start") > _instant(end, f"{owner}.end"):\n',
        "    if False:\n",
    ),
    Mutation(
        "EP53",
        "a scenario named regardless of its stresses' order",
        _PATHS,
        '            "stresses": [stress.key() for stress in self.stresses],\n',
        '            "stresses": sorted((stress.key() for stress in self.stresses), key=str),\n',
    ),
    Mutation(
        "EP54",
        "a break named without its seed",
        _PATHS,
        '            "seed": self.seed,\n',
        '            "seed": 0,\n',
    ),
    Mutation(
        "EP55",
        "a negative distribution scale accepted",
        _PATHS,
        '        if _decimal(self.scale, "DistributionCut.scale") < Decimal(0):\n',
        "        if False:\n",
    ),
    Mutation(
        "EP56",
        "a stressed price rounded half up",
        _STRESS,
        "    return value.quantize(Decimal(1).scaleb(like.as_tuple().exponent), ROUND_HALF_EVEN)",
        '    return value.quantize(Decimal(1).scaleb(like.as_tuple().exponent), "ROUND_HALF_UP")',
    ),
    Mutation(
        "EP57",
        "a stressed price left off its grid",
        _STRESS,
        "    return value.quantize(Decimal(1).scaleb(like.as_tuple().exponent), ROUND_HALF_EVEN)",
        "    return value + 0 * like",
    ),
    Mutation(
        "EP58",
        "a gap leaving the record at its own instant",
        _STRESS,
        "        _scaled(p, factor) if p.asset_id == stress.asset_id"
        " and p.timestamp >= stress.at else p\n",
        "        _scaled(p, factor) if p.asset_id == stress.asset_id"
        " and p.timestamp > stress.at else p\n",
    ),
    Mutation(
        "EP59",
        "a drought's spread widened around the bid, not the mid",
        _STRESS,
        "        mid = (payload.bid + payload.ask) / 2\n",
        "        mid = payload.bid\n",
    ),
    Mutation(
        "EP60",
        "a drought leaving a bar's volume",
        _STRESS,
        "        return replace(payload,"
        " volume=_on_grid(payload.volume * stress.depth, payload.volume))\n",
        "        return payload\n",
    ),
    Mutation(
        "EP61",
        "a drought running past its window",
        _STRESS,
        "        if p.asset_id == stress.asset_id and stress.start <= p.timestamp <= stress.end\n",
        "        if p.asset_id == stress.asset_id and stress.start <= p.timestamp\n",
    ),
    Mutation(
        "EP62",
        "a break reordering its asset's first return from the last price",
        _STRESS,
        "            if k > 0 and stress.start <= payloads[i].timestamp <= stress.end\n",
        "            if stress.start <= payloads[i].timestamp <= stress.end\n",
    ),
    Mutation(
        "EP63",
        "every asset of a break reordered by one permutation",
        _STRESS,
        "        order = random.Random(draws.getrandbits(64))\n",
        "        order = random.Random(stress.seed)\n",
    ),
    Mutation(
        "EP64",
        "a break's moves inverted",
        _STRESS,
        "        ratios = [prices[k] / prices[k - 1] for k in inside]\n",
        "        ratios = [prices[k - 1] / prices[k] for k in inside]\n",
    ),
    Mutation(
        "EP65",
        "a rate shock running past its window",
        _STRESS,
        "            and stress.start <= item.as_of <= stress.end\n",
        "            and stress.start <= item.as_of\n",
    ),
    Mutation(
        "EP66",
        "a rate shock moving the rate the other way",
        _STRESS,
        "            entry = replace(entry, item=replace(item,"
        " rate=item.rate * (Decimal(1) + stress.move)))\n",
        "            entry = replace(entry, item=replace(item,"
        " rate=item.rate * (Decimal(1) - stress.move)))\n",
    ),
    Mutation(
        "EP67",
        "a distribution cut applied to every other asset",
        _STRESS,
        "            and item.asset_id == stress.asset_id\n",
        "            and item.asset_id != stress.asset_id\n",
    ),
    Mutation(
        "EP68",
        "a scenario of schedule stresses renaming the base data",
        _STRESS,
        "    if not moved:\n        return dataset, schedule\n",
        "    if False:\n        return dataset, schedule\n",
    ),
    Mutation(
        "EP69",
        "the stressed data keeping the base's name",
        _STRESS,
        '    return MarketDataset.of(f"{dataset.dataset_id}+'
        '{scenario.scenario_id[:12]}", payloads), schedule\n',
        "    return MarketDataset.of(dataset.dataset_id, payloads), schedule\n",
    ),
    Mutation(
        "EP70",
        "a scenario's experiment declaring the base data",
        _FAMILIES,
        "        dataset=dataset_identity(data),\n",
        "        dataset=dataset_identity(dataset),\n",
    ),
    Mutation(
        "EP71",
        "a scenario's experiment without its parent",
        _FAMILIES,
        "        parent_id=spec.experiment_id,\n",
        "        parent_id=None,\n",
    ),
    Mutation(
        "EP72",
        "a scenario's trials given the base data",
        _FAMILIES,
        "            return replace(inputs, dataset=data, schedule=timed)\n",
        "            return inputs\n",
    ),
    Mutation(
        "EP73",
        "a family run under any executor",
        _FAMILIES,
        "    if type(executor) is not SequentialExecutor:\n",
        "    if False:\n",
    ),
    Mutation(
        "EP74",
        "a family run over data that is not the experiment's",
        _FAMILIES,
        "    if dataset_identity(dataset) != spec.dataset:\n",
        "    if False:\n",
    ),
    Mutation(
        "EP75",
        "a family run over a schedule the experiment does not bind",
        _FAMILIES,
        "    if schedule.binding != spec.schedule:\n",
        "    if False:\n",
    ),
    Mutation(
        "EP76",
        "a family's identity blind to its scenarios' records",
        _FAMILIES,
        "                    [s.scenario, s.scenario_id,"
        " s.experiment_id, s.experiment_record_id]\n",
        "                    [s.scenario, s.scenario_id, s.experiment_id]\n",
    ),
    Mutation(
        "EP77",
        "a scenario's recorded trials counted as completed",
        _FAMILIES,
        "                completed=done.counts.completed,\n",
        "                completed=done.counts.recorded,\n",
    ),
    Mutation(
        "EP78",
        "a tie between filtered probabilities going to the higher state",
        _REGIME_EVALUATION,
        "        if probability > row[best]:\n",
        "        if probability >= row[best]:\n",
    ),
    Mutation(
        "EP79",
        "a Viterbi state named one state up",
        _REGIME_EVALUATION,
        "        states = [state - 1 for state in fit.path]\n",
        "        states = [min(state, fit.states - 1) for state in fit.path]\n",
    ),
    Mutation(
        "EP80",
        "the decodings swapped",
        _REGIME_EVALUATION,
        "    if decoding is Decoding.FILTERED:\n",
        "    if decoding is not Decoding.FILTERED:\n",
    ),
    Mutation(
        "EP81",
        "a period read in the regime of its end",
        _REGIME_EVALUATION,
        "    for start, value in zip(stamps, series, strict=False):\n",
        "    for start, value in zip(stamps[1:], series, strict=False):\n",
    ),
    Mutation(
        "EP82",
        "an unlabelled period dropped without being counted",
        _REGIME_EVALUATION,
        "            unlabelled += 1\n",
        "            pass\n",
    ),
    Mutation(
        "EP83",
        "a regime of one period given a dispersion",
        _REGIME_EVALUATION,
        "        several = len(sample) >= 2\n",
        "        several = len(sample) >= 1\n",
    ),
    Mutation(
        "EP84",
        "a regime's return summed, not compounded",
        _REGIME_EVALUATION,
        "                compounded=math.prod(1.0 + value for value in sample) - 1.0,\n",
        "                compounded=math.fsum(sample),\n",
    ),
    Mutation(
        "EP85",
        "a regime's mean not annualised",
        _REGIME_EVALUATION,
        "                mean=math.fsum(sample) / len(sample) * periods_per_year,\n",
        "                mean=math.fsum(sample) / len(sample),\n",
    ),
    Mutation(
        "EP86",
        "a flat period counted as a hit",
        _REGIME_EVALUATION,
        "                hit_rate=sum(1 for value in sample if value > 0.0) / len(sample),\n",
        "                hit_rate=sum(1 for value in sample if value >= 0.0) / len(sample),\n",
    ),
    Mutation(
        "EP87",
        "a regime's share of every period, the unlabelled included",
        _REGIME_EVALUATION,
        "                share=len(sample) / total,\n",
        "                share=len(sample) / len(series),\n",
    ),
    Mutation(
        "EP88",
        "a report named without its labels",
        _REGIME_EVALUATION,
        '            "labels": sorted([stamp, label] for stamp,'
        " label in labels.items() if stamp in present),\n",
        '            "labels": [],\n',
    ),
    Mutation(
        "EP89",
        "a report named without its risk-free rate",
        _REGIME_EVALUATION,
        '            "risk_free_rate": float(risk_free_rate),\n',
        '            "risk_free_rate": 0.0,\n',
    ),
    Mutation(
        "EP90",
        "a risk-free rate that is not finite accepted",
        _REGIME_EVALUATION,
        "    if not math.isfinite(risk_free_rate):\n",
        "    if False:\n",
    ),
    Mutation(
        "EP91",
        "a bool taken as a year of one period",
        _REGIME_EVALUATION,
        "        isinstance(periods_per_year, bool)\n",
        "        False\n",
    ),
    # --- EP: a spawned worker freezes what it loads (WS-05 item 15, TD-148)
    Mutation(
        "EP92",
        "the collector left off for a spawned worker's trials",
        _WORKER,
        "        gc.enable()\n",
        "        pass\n",
    ),
    Mutation(
        "EP93",
        "nothing a spawned worker loaded frozen",
        _WORKER,
        "        gc.freeze()\n        gc.enable()\n",
        "        gc.enable()\n",
    ),
)

V43_M13: tuple[Any, ...] = (
    # --- RL: the guarded release -- the draft-assets guard, the release
    # environment, the rehearsal, release builds and the record (WS-29, ADR-0071)
    Mutation(
        "RL01",
        "a release that is not a draft is published",
        _PREFLIGHT,
        '    elif not published and release.get("draft") is not True:\n',
        "    elif False:\n",
    ),
    Mutation(
        "RL02",
        "a release still a draft passes the post-publication check",
        _PREFLIGHT,
        '    if published and release.get("draft") is not False:\n',
        "    if False:\n",
    ),
    Mutation(
        "RL03",
        "a draft lacking an asset passes",
        _PREFLIGHT,
        '    if missing:\n        problems.append(f"the release lacks',
        '    if False:\n        problems.append(f"the release lacks',
    ),
    Mutation(
        "RL04",
        "a draft carrying an extra asset passes",
        _PREFLIGHT,
        '    if extra:\n        problems.append(\n            f"the release carries',
        '    if False:\n        problems.append(\n            f"the release carries',
    ),
    Mutation(
        "RL05",
        "a draft carrying an asset twice passes",
        _PREFLIGHT,
        "    if len(names) != len(set(names)):\n",
        "    if False:\n",
    ),
    Mutation(
        "RL06",
        "no approving preflight's artifact, and nothing said",
        _PREFLIGHT,
        "    if preflight is None:\n        problems.append(\n",
        "    if False:\n        problems.append(\n",
    ),
    Mutation(
        "RL07",
        "an asset that is not the approving preflight's file passes",
        _PREFLIGHT,
        "            elif hashlib.sha256(content).digest() != hashlib.sha256(kept).digest():\n",
        "            elif False:\n",
    ),
    Mutation(
        "RL08",
        "a file the preflight's artifact lacks passes",
        _PREFLIGHT,
        "            if kept is None:\n",
        "            if False:\n",
    ),
    Mutation(
        "RL09",
        "an asset that could not be downloaded passes",
        _PREFLIGHT,
        "            if name in names:\n",
        "            if False:\n",
    ),
    Mutation(
        "RL10",
        "an artifact not hashing to SHA256SUMS passes",
        _PREFLIGHT,
        "            if hashed is not None and name in stated and hashed != stated[name]:\n",
        "            if False:\n",
    ),
    Mutation(
        "RL11",
        "a SHA256SUMS naming other files passes",
        _PREFLIGHT,
        "        if set(stated) != {wheel, sdist}:\n",
        "        if False:\n",
    ),
    Mutation(
        "RL12",
        "a record that does not read PASSED passes",
        _PREFLIGHT,
        '        if first != f"AlphaLab {version} -- distribution verification: PASSED":\n',
        "        if False:\n",
    ),
    Mutation(
        "RL13",
        "a record lacking an RQ-04 field passes",
        _PREFLIGHT,
        "        if absent:\n",
        "        if False:\n",
    ),
    Mutation(
        "RL14",
        "a record naming another tree passes",
        _PREFLIGHT,
        '        elif fields.get("Tree") != tagged[1]:\n',
        "        elif False:\n",
    ),
    Mutation(
        "RL15",
        "a record naming another commit than the approving run's passes",
        _PREFLIGHT,
        '        if approved_head is not None and fields.get("Commit") != approved_head:\n',
        "        if False:\n",
    ),
    Mutation(
        "RL16",
        "a record stating other checksums passes",
        _PREFLIGHT,
        "        if sums_text is not None and sums_text.rstrip() not in text:\n",
        "        if False:\n",
    ),
    Mutation(
        "RL17",
        "an unapproved tree's release passes the guard",
        _PREFLIGHT,
        "    return [*problems, *approval]\n",
        "    return problems\n",
    ),
    Mutation(
        "RL18",
        "a tag naming another version than the package's passes",
        _PREFLIGHT,
        '    if version != package:\n        problems.append(f"the tag {tag} names',
        '    if False:\n        problems.append(f"the tag {tag} names',
    ),
    Mutation(
        "RL19",
        "a release for another tag passes",
        _PREFLIGHT,
        '    if release.get("tag_name") != tag:\n',
        "    if False:\n",
    ),
    Mutation(
        "RL20",
        "a team named like the owner stands in for the owner's review",
        _PREFLIGHT,
        '        if reviewer.get("type") == "User"\n',
        "        if True\n",
    ),
    Mutation(
        "RL21",
        "an environment that does not require the owner's review passes",
        _PREFLIGHT,
        "    if owner not in reviewers:\n",
        "    if False:\n",
    ),
    Mutation(
        "RL22",
        "the rehearsal does not name a guard that lets a wrong release through",
        _PREFLIGHT,
        '        if not refused:\n            problems.append(f"the guard let through {what}")\n',
        '        if False:\n            problems.append(f"the guard let through {what}")\n',
    ),
    Mutation(
        "RL23",
        "a release build stamped with the backend's default instant, not the commit's",
        _PREFLIGHT,
        '    settings = {"SOURCE_DATE_EPOCH": str(epoch)}\n',
        "    settings: dict[str, str] = {}\n",
    ),
    Mutation(
        "RL24",
        "a release build not held to the pinned backend",
        _PREFLIGHT,
        '        settings["PIP_CONSTRAINT"] = str(constraints.resolve())\n',
        "        pass\n",
    ),
    Mutation(
        "RL25",
        "a wheel another backend built passes",
        _PREFLIGHT,
        "            if pin is not None and generator != pin:\n",
        "            if False:\n",
    ),
    Mutation(
        "RL26",
        "a wheel's backend is never read",
        _PREFLIGHT,
        '                        if line.startswith("Generator:"):\n',
        "                        if False:\n",
    ),
    Mutation(
        "RL27",
        "a record reads PASSED whatever was found",
        _PREFLIGHT,
        '    fields["Verdict"] = "PASSED" if not problems else "FAILED"\n',
        '    fields["Verdict"] = "PASSED"\n',
    ),
    Mutation(
        "RL28",
        "a failed install or smoke recorded as passed",
        _PREFLIGHT,
        '            return "passed" if line.startswith(f"{name} {step}: exit 0;") else "failed"\n',
        '            return "passed"\n',
    ),
    Mutation(
        "RL29",
        "the Record block read past its end",
        _PREFLIGHT,
        "        if not line.strip():\n            break\n",
        "        if False:\n            break\n",
    ),
    Mutation(
        "RL32",
        "the reproducibility rebuild made at another instant than a release build",
        _PREFLIGHT,
        "        settings = build_settings(source, source_date_epoch(commit, root))\n",
        "        settings = build_settings(source, 0)\n",
    ),
    # --- VC: controls delivered during a run (FUT-044, WS-22, TD-151)
    Mutation(
        "VC01",
        "a delivered control applies before the run knew of it",
        "alphalab/instrument/controls.py",
        "        return max(own, self.known_at)\n",
        "        return own\n",
    ),
    Mutation(
        "VC02",
        "a notice's later version read before it was known",
        "alphalab/instrument/controls.py",
        "        if item.known_at > at:\n            break",
        "        if False:\n            break",
    ),
    Mutation(
        "VC03",
        "a delivered halt that reopens by auction accepted",
        "alphalab/instrument/controls.py",
        "        if isinstance(self.control, TradingHalt) and self.control.auction:\n",
        "        if False:\n",
    ),
    Mutation(
        "VC04",
        "a delivered halt's end ignored: it never reopens",
        "alphalab/instrument/controls.py",
        "            if item.applies_from() <= at and (halt.end is None or at < halt.end):\n",
        "            if item.applies_from() <= at:\n",
    ),
    Mutation(
        "VC05",
        "a declared band read before a delivered one",
        "alphalab/instrument/controls.py",
        "        if found is not None or self.declared is None:\n",
        "        if self.declared is None:\n",
    ),
    Mutation(
        "VC06",
        "a delivered notice's version delivered twice accepted",
        "alphalab/runtime/execution_pipeline.py",
        "        if any(item.key == delivered.key for item in earlier):\n",
        "        if False:\n",
    ),
    Mutation(
        "VC07",
        "a control delivered before the run's last event accepted",
        "alphalab/runtime/execution_pipeline.py",
        "        _require_not_before_last_event(state, delivered.know"
        'n_at, "A control\'s delivery")\n',
        "",
    ),
    Mutation(
        "VC08",
        "a live control claiming to be known after it arrived accepted",
        "alphalab/runtime/live.py",
        "        if delivered.known_at > now:\n"
        "            raise RuntimeValidationError(\n"
        '                f"A {what} known at',
        "        if False:\n"
        "            raise RuntimeValidationError(\n"
        '                f"A {what} known at',
    ),
    Mutation(
        "VC09",
        "a live control recorded as known when the venue stated, not when it arrived",
        "alphalab/runtime/live.py",
        "        arrived = replace(delivered, known_at=now)\n"
        "        return evolve(state, run=RunEngine.deliver_control(",
        "        arrived = delivered\n        return evolve(state, run=RunEngine.deliver_control(",
    ),
    Mutation(
        "VC10",
        "the order gate reads the declared controls only",
        "alphalab/runtime/_pipeline/margin.py",
        "    if not delivered:\n"
        "        return declared\n"
        "    return KnownControls(declared, delivered)\n",
        "    return declared\n",
    ),
    Mutation(
        "VC11",
        "a pipeline payload writes its controls when there are none",
        "alphalab/runtime/snapshot.py",
        "                if self.controls\n                else {}\n",
        "                if True\n                else {}\n",
    ),
    Mutation(
        "VC12",
        "a scheduled control delivered after its instant's records",
        "alphalab/backtesting/schedule.py",
        "    ScheduleKind.CONTROL: SchedulePlace.BEFORE_RECORDS,\n",
        "    ScheduleKind.CONTROL: SchedulePlace.AFTER_RECORDS,\n",
    ),
    # --- HL: a strategy's own position on its context (TD-153)
    Mutation(
        "HL01",
        "holdings a run never recorded read as a flat book",
        "alphalab/runtime/context_views.py",
        "    def available(self) -> bool:\n        return self._positions is not None\n",
        "    def available(self) -> bool:\n        return True\n",
    ),
    Mutation(
        "HL02",
        "a zero holding listed as held",
        "alphalab/runtime/context_views.py",
        "        return tuple(sorted((asset, held) for asset, held in"
        " self._positions.items() if held))\n",
        "        return tuple(sorted((asset, held) for asset, held in self._positions.items()))\n",
    ),
    Mutation(
        "HL03",
        "the pipeline overlays no holdings",
        "alphalab/runtime/_pipeline/context.py",
        "            holdings=HoldingsView(\n"
        "                None if holdings is None else holdings.get(strategy_id, _NO_HOLDINGS)\n"
        "            ),\n",
        "            holdings=HoldingsView(None),\n",
    ),
    Mutation(
        "HL04",
        "the rebalancer never reconciles its book to the run's measure",
        "alphalab/rebalancing/strategy.py",
        "        self._reconcile(context)\n",
        "",
    ),
    Mutation(
        "HL05",
        "the rebalancer's book reconciled to assets it does not trade",
        "alphalab/rebalancing/strategy.py",
        "        self._holdings = {asset: held for asset, held in hol"
        "dings.items() if asset in assets}\n",
        "        self._holdings = dict(holdings.items())\n",
    ),
    # --- LB: the researcher's entry module (ADR-0068, TD-149)
    Mutation(
        "LB01",
        "a boolean taken as a benchmark return",
        "alphalab/lab/_records.py",
        "    if isinstance(benchmark, bool):\n",
        "    if False:\n",
    ),
    Mutation(
        "LB02",
        "a file store over a directory that does not exist",
        "alphalab/lab/_session.py",
        "    if not base.is_dir():\n",
        "    if False:\n",
    ),
    Mutation(
        "LB03",
        "a comparison holding one assessment twice accepted",
        "alphalab/lab/_records.py",
        "    if len(set(ids)) != len(ids):\n",
        "    if False:\n",
    ),
    Mutation(
        "LB04",
        "an export of an assessment of another record accepted",
        "alphalab/lab/_records.py",
        "    if assessment is not None and assessment.experiment_reco"
        "rd_id != record.experiment_record_id:\n",
        "    if False:\n",
    ),
    Mutation(
        "LB05",
        "an export's identity not over its content",
        "alphalab/lab/_records.py",
        '    return hashlib.sha256(text.encode("ascii")).hexdigest()\n',
        '    return "0" * 64\n',
    ),
    Mutation(
        "LB06",
        "a run giving no strategy capital accepted",
        "alphalab/lab/_configure.py",
        "    if not isinstance(strategies, Mapping) or not strategies:\n",
        "    if False:\n",
    ),
    Mutation(
        "LB07",
        "a fingerprint not of the form name@digest accepted",
        "alphalab/lab/_experiment.py",
        "    if not strategy_id or not at:\n",
        "    if False:\n",
    ),
    # --- CP: strategy.compose (WS-10, TD-150)
    Mutation(
        "CP01",
        "a non-finite score ranked",
        "alphalab/strategy/compose.py",
        "            if not math.isfinite(score):\n",
        "            if False:\n",
    ),
    Mutation(
        "CP02",
        "tied scores ranked to the higher asset id",
        "alphalab/strategy/compose.py",
        "        ranked = sorted(scores, key=lambda asset: (-scores[asset], asset))\n",
        "        ranked = sorted(scores, key=lambda asset: (-scores[a"
        "sset], tuple(-ord(c) for c in asset)))\n",
    ),
    Mutation(
        "CP03",
        "an ensemble of no members accepted",
        "alphalab/strategy/compose.py",
        "    if not isinstance(members, Sequence) or isinstance(members, str) or not members:\n",
        "    if False:\n",
    ),
    # --- CB: the capture reads its steps in batches (TD-154, ADR-0055 point 7)
    Mutation(
        "CB01",
        "the run's initialization read with the first batch, not at once",
        "alphalab/backtesting/capture.py",
        "        self._unread = _READ_BATCH - 1\n",
        "        self._unread = 0\n",
    ),
    Mutation(
        "CB02",
        "a read that fails not chaining what the trace took before it",
        "alphalab/backtesting/capture.py",
        "        except Exception:\n            if self._trace is not None:\n"
        "                self._trace.chain()\n            raise\n\n    def _read(",
        "        except Exception:\n            raise\n\n    def _read(",
    ),
    Mutation(
        "CB03",
        "a batch read without being taken out first",
        "alphalab/backtesting/capture.py",
        "        self._pending = []\n        self._unread = 0\n        read, step =",
        "        self._unread = 0\n        read, step =",
    ),
    Mutation(
        "CB04",
        "a batch holding one step more than its size",
        "alphalab/backtesting/capture.py",
        "        if self._unread >= _READ_BATCH:\n",
        "        if self._unread > _READ_BATCH:\n",
    ),
    Mutation(
        "CB05",
        "settling without reading the last batch",
        "alphalab/backtesting/capture.py",
        '        """Read every step taken, then chain every step the trace has taken."""\n\n'
        "        self._read_pending()\n",
        '        """Read every step taken, then chain every step the trace has taken."""\n\n',
    ),
)

#: After M13 (v4.3, WS-17, ADR-0070): the depth path, its queue models and its reader.
V43_AFTER_M13: tuple[Any, ...] = (
    Mutation(
        "DP01",
        "a depth record repeating the book's last sequence accepted",
        "alphalab/market/depth.py",
        "    if book is not None and payload.sequence <= book.sequence:\n",
        "    if book is not None and payload.sequence < book.sequence:\n",
    ),
    Mutation(
        "DP02",
        "a locked book refused as crossed",
        "alphalab/market/depth.py",
        "    if book.bids and book.asks and book.asks[0].price < book.bids[0].price:\n",
        "    if book.bids and book.asks and book.asks[0].price <= book.bids[0].price:\n",
    ),
    Mutation(
        "DP03",
        "an update leaving the book crossed accepted",
        "alphalab/market/depth.py",
        "\n    _uncrossed(built)\n    return built, None\n",
        "\n    return built, None\n",
    ),
    Mutation(
        "DP04",
        "a snapshot level of no size accepted",
        "alphalab/market/depth.py",
        "        if not level.size.is_finite() or not level.size > _ZERO:\n",
        "        if not level.size.is_finite() or level.size < _ZERO:\n",
    ),
    Mutation(
        "DP05",
        "a snapshot's levels taken in any order",
        "alphalab/market/depth.py",
        "        if previous is not None and not (\n",
        "        if False and previous is not None and not (\n",
    ),
    Mutation(
        "DP06",
        "the removal of a level the book does not hold inserting it instead",
        "alphalab/market/depth.py",
        "    if size != _ZERO:\n"
        "        levels.insert(index, OrderBookLevel(price, size, change.orders))\n"
        "        return\n",
        "    if True:\n"
        "        levels.insert(index, OrderBookLevel(price, size, change.orders))\n"
        "        return\n",
    ),
    Mutation(
        "DP07",
        "an L3 order added twice accepted",
        "alphalab/market/depth.py",
        "        if current is not None:\n"
        "            raise MarketValidationError(f\"{asset_id}'s order "
        '{order_id!r} was added already.")\n',
        "        if False:\n"
        "            raise MarketValidationError(f\"{asset_id}'s order "
        '{order_id!r} was added already.")\n',
    ),
    Mutation(
        "DP08",
        "an execution larger than the order accepted",
        "alphalab/market/depth.py",
        "            if event.size > current.size:\n",
        "            if False:\n",
    ),
    Mutation(
        "DP09",
        "a modification to a new price kept at the old level",
        "alphalab/market/depth.py",
        "            if event.side is current.side and event.price == current.price:\n",
        "            if event.side is current.side:\n",
    ),
    Mutation(
        "DP10",
        "an order's level counting it once whatever was added or removed",
        "alphalab/market/depth.py",
        "            levels[index] = OrderBookLevel(price, total, level.orders + count)\n",
        "            levels[index] = OrderBookLevel(price, total, level.orders)\n",
    ),
    Mutation(
        "DP11",
        "an L2 record accepted for a book built from L3 orders",
        "alphalab/market/depth.py",
        "    if orders is not None:\n        raise MarketValidationError(\n",
        "    if False:\n        raise MarketValidationError(\n",
    ),
    Mutation(
        "DP12",
        "the top of the book's sizes swapped",
        "alphalab/market/depth.py",
        "        book.asset_id, book.timestamp, bid.price, ask.price, "
        "bid.size, ask.size, venue, currency\n",
        "        book.asset_id, book.timestamp, bid.price, ask.price, "
        "ask.size, bid.size, venue, currency\n",
    ),
    Mutation(
        "DP13",
        "bids searched as if lowest first",
        "alphalab/market/depth.py",
        "        return bisect_left(levels, price.copy_negate(), key=_negated_price)\n",
        "        return bisect_left(levels, price, key=_PRICE)\n",
    ),
    Mutation(
        "DP14",
        "sizes summed in the caller's decimal context",
        "alphalab/market/depth.py",
        "_ADD: Final = ACCOUNTING_CONTEXT.add\n",
        "_ADD: Final = Decimal.__add__\n",
    ),
    Mutation(
        "DP15",
        "an L3 feed's resting orders not kept",
        "alphalab/market/engine.py",
        "                depth_orders=state.depth_orders.set(asset_id, resting),\n",
        "                depth_orders=state.depth_orders,\n",
    ),
    Mutation(
        "DP16",
        "a depth record's price gate passing every price",
        "alphalab/runtime/_pipeline/records.py",
        "    elif isinstance(payload, DEPTH_INPUTS):\n"
        "        return _depth_refusal(state, payload)\n",
        "    elif isinstance(payload, DEPTH_INPUTS):\n        return None\n",
    ),
    Mutation(
        "DP17",
        "a depth event's levels not given to the queue models",
        "alphalab/runtime/_pipeline/auctions.py",
        "            bid_levels=tuple([(level.price, level.size) for level in book.bids]),\n",
        "",
    ),
    Mutation(
        "DP18",
        "a strategy without a depth hook handed a book anyway",
        "alphalab/strategy/dispatcher.py",
        "                    on_depth = getattr(instance, DEPTH_HOOK, None)\n",
        "                    on_depth = getattr(instance, DEPTH_HOOK)\n",
    ),
    Mutation(
        "DP19",
        "a depth event delivered under the quotes topic",
        "alphalab/strategy/subscription.py",
        '        "DepthReceived": (Topic.DEPTH, "quote"),\n',
        '        "DepthReceived": (Topic.QUOTES, "quote"),\n',
    ),
    Mutation(
        "DP20",
        "a strategy's market view reading no book",
        "alphalab/runtime/context_views.py",
        "        return self._market.latest_books.get(asset_id)\n",
        "        return None\n",
    ),
    Mutation(
        "DP21",
        "a price within the displayed levels holding none read as unknown",
        "alphalab/execution/queue.py",
        "        if _better(side, limit, price):\n            return _ZERO\n    return None\n",
        "        if _better(side, limit, price):\n            return None\n    return None\n",
    ),
    Mutation(
        "DP22",
        "a pro-rata share rounded half up",
        "alphalab/execution/queue.py",
        "min(share.quantize(step, rounding=ROUND_DOWN), quantity)",
        'min(share.quantize(step, rounding="ROUND_HALF_UP"), quantity)',
    ),
    Mutation(
        "DP23",
        "a pro-rata share larger than the order",
        "alphalab/execution/queue.py",
        "min(share.quantize(step, rounding=ROUND_DOWN), quantity)",
        "share.quantize(step, rounding=ROUND_DOWN)",
    ),
    Mutation(
        "DP24",
        "hidden liquidity assumed on the other side of the book",
        "alphalab/execution/queue.py",
        "        if side is Side.BUY:\n            return replace(\n",
        "        if side is Side.SELL:\n            return replace(\n",
    ),
    Mutation(
        "DP25",
        "a trade through the level drawn for like a touch",
        "alphalab/execution/queue.py",
        "        if through or fill_draw(self.seed, key, "
        "observation.timestamp) < self.probability:\n",
        "        if fill_draw(self.seed, key, observation.timestamp) < self.probability:\n",
    ),
    Mutation(
        "DP26",
        "a model's order-aware advance never called",
        "alphalab/execution/queue.py",
        '    aware = getattr(model, "advance_order", None)\n',
        "    aware = None\n",
    ),
    Mutation(
        "DP27",
        "a packet's rows at two instants read as one",
        "alphalab/market/depth_files.py",
        "            if instant != current[1]:\n",
        "            if False:\n",
    ),
    Mutation(
        "DP28",
        "a depth table's malformed line passed over",
        "alphalab/market/depth_files.py",
        "        if table.malformed:\n",
        "        if False:\n",
    ),
    Mutation(
        "DP29",
        "a depth record not published on the run's path",
        "alphalab/runtime/execution_pipeline.py",
        "        if isinstance(payload, DEPTH_INPUTS):\n",
        "        if False:\n",
    ),
)


MUTATIONS: tuple[Any, ...] = (
    tuple(RETARGETED.get(mutation.ident, mutation) for mutation in V41.MUTATIONS)
    + V43_M0
    + V43_M1
    + V43_M2
    + V43_M3
    + V43_M4
    + V43_M5
    + V43_M6
    + V43_M7
    + V43_M8
    + V43_M9
    + V43_M10
    + V43_M11
    + V43_M12
    + V43_M13
    + V43_AFTER_M13
)


def main(argv: Sequence[str] | None = None) -> int:
    """v4.1's runner over this table."""

    vars(V41.V40)["MUTATIONS"] = MUTATIONS
    vars(V41)["MUTATIONS"] = MUTATIONS
    vars(V41.V40)["__doc__"] = __doc__
    result: int = V41.V40.main(argv)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
