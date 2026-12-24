"""What a captured run costs over the run it captures (v4.3, ADR-0055 section 4, PC-07).

The plan budgets a capture at 10 percent of the run's time, where identifying
the run by ``digest_run`` costs 62 to 69 percent of it at the plan's scale
probe. Measured here at four trade densities -- a trade on every record, every
second, every fourth, every eighth -- on the backtesting benchmark's engine
workload, whose strategy does no work of its own, so the run is the engine's
cost alone and every ratio is as large as it gets:

* **the series** costs 1.1 to 3.4 percent of the run, inside the plan's budget,
  and is judged against it;
* **the trace** adds a fixed cost per step -- the canonical serialization of
  what the step added, an equity point at the least, and one SHA-256 link --
  of about 5 to 7 percent more, so series and trace together cost 7.2 to 9.1
  percent on the reference machine (CPython 3.12, 3.13 and 3.14, Apple arm64).
  The cost is fixed, so whatever makes the run faster makes its share larger.

How it got there, every change output-identical (the pinned identities hold):

* 12.6 to 14.4 percent when PC-07 was proposed.
* 12.1 to 13.3 after two changes to the trace's writer.
* 10.9 to 12.8 after a third (v4.3 M6): one lookup by a value's exact type, one
  template per record. It was made when a hosted runner read 15.0 percent at
  one density (CPython 3.12, Ubuntu). The owner approved it on 2026-11-16.
  Hosted runners then read it at 11.9 to 16.8 percent on CPython 3.12, over the
  ceiling at a trade on every eighth record, 10.8 to 13.1 on 3.13 and 10.7 to
  14.7 on 3.14.
* 7.6 to 8.9 after a fourth (v4.3 M6): the chain computed 64 steps at a time,
  not between two of the run's steps, where it ran on code and data the step
  had pushed out of the processor's caches. Hosted Linux runners then read 7.6
  to 8.0 percent on CPython 3.12, 8.2 to 10.5 on 3.13 and 7.0 to 9.5 on 3.14.
  Hosted macOS runners read 3.6 to 25.3, figures that cannot all be true (see
  below), as failed gates.
* PC-07 passed on hosted Linux, by the paired median (run 43821336553,
  ``3a95cef``). Series and trace read 7.41 to 9.92 percent on CPython 3.12, 3.13
  and 3.14, and the series alone 1.29 to 4.55, every figure unrounded.
* M11 made the run faster and the capture's share larger: its per-step work
  stayed what it was. Hosted Linux failed PC-07 at ``0299dd9`` (CPython 3.12,
  16.23 percent) and at ``a9ea9f0`` (3.13, 16.33 percent, run 49118699511),
  each at a trade on every eighth record. A fifth change (v4.3 M11, TD-143)
  made the writing cheaper after the first.
* 8.7 to 10.3 percent after a sixth (TD-154): the capture reads its steps 64 at
  a time, as the chain computes its links, where it read each between two of
  the run's steps on caches the step had just filled. Paired on the reference
  machine at a trade on every eighth record under CPython 3.13: 9.1 to 9.5
  percent, from 13.0 to 13.1; on 2026-12-14, on battery power, every density
  read 8.73 to 10.15 under CPython 3.12.4 and 9.03 to 10.31 under 3.13.18.
* 7.18 to 9.11 percent after a seventh (v4.4, D-16). The run was made about 14
  percent cheaper and the capture was not, and hosted Linux failed PC-07 at
  ``edfdc0e`` (CPython 3.14, 15.59 percent, at a trade on every record, run
  51061017774). Each kind of record is now written by one function built from
  its field names, an order's id from the text it keeps, and a step's lists in
  one write. On the reference machine, on mains power on 2026-12-22, every
  density went to that from 10.19 to 11.88, under CPython 3.12.4, 3.13.18 and
  3.14.10. Hosted Linux then read 6.82 to 11.90 (runs 51075512082, 51075535671,
  51086587884 and 51086617254).
* An eighth (v4.4, W28): whether a record's plain fields hold what they declare is
  asked once a record, and its text put together in one write. What a capture adds
  to a step fell 5 to 6 percent under each interpreter, old and new read in turn on
  the reference machine on 2026-12-24 (11.6 to 11.0 microseconds at a trade on every
  record, 3.77 to 3.57 at one on every eighth). This benchmark then read 6.81 to
  7.29 percent under CPython 3.12.4, from 7.64 to 7.87 just before it, 6.93 to 8.09
  under 3.14.10, and up to 8.16 under 3.13.18.

The figures before the fourth change bear on what narrowing would buy: with a
trade on every eighth record the trace cost 12.2 percent without the order
events and 11.4 without the equity points. Narrowing would not have brought
it to 10 percent, because most of its cost is the work it does every step.

The owner approved plan change PC-07 (2026-11-15). The series is held to the
plan's 10 percent, ``MAX_SERIES_OVERHEAD``, and series and trace together to
``MAX_TRACED_OVERHEAD``, 15 percent: a ceiling, not a target. A combined result
above it fails this benchmark. That is a failed performance gate, to be taken
to the owner for a new decision, never met by raising the limit or by narrowing
what the trace covers.

``digest_run``'s share is printed beside each figure, not gated. Every ceiling is
judged through ``_stable_timing``: CPU time, collector paused, workloads
interleaved, fastest of several.

The overheads are the median of paired ratios over nine rounds (v4.3 M6, TD-35,
TD-36). Each round runs the four workloads back to back; its ratios are the
captures' times over the run's in that round, and the median of each ratio is
the figure judged. The capture's cost is about a tenth of the run, judged
against a ceiling at a seventh, so a few percent of noise decides a verdict.

On hosted macOS runners the fastest of three samples, then of nine, read
figures that cannot all be true: a series alone dearer than series and trace,
which include it, and a capture cheaper than no capture. The fastest of each
workload compared samples the runner had run at different speeds. Within a round
a slow phase, or a slower core, covers numerator and denominator alike, and the
median discards a round that one of them fell into alone.

A measurement that still contradicts itself proves nothing either way, so it
fails, as **INCONSISTENT**, beside any limit it is over: a series cheaper than
no capture by more than two points, or series and trace cheaper than the series
alone by more than two. The limits, the workload and what the trace covers are
unchanged.

Where PC-07 is judged (the owner's decision, 2026-11-16)
---------------------------------------------------------
* **Hosted Linux is authoritative.** Linux x86-64 under CPython 3.12, 3.13 and
  3.14, by the paired median above, on unrounded figures. A figure over either
  limit is a failure there. The benchmarks workflow sets
  ``ALPHALAB_BENCHMARK_ROLE=authoritative`` on those cells, which is also what a
  run told nothing does.
* **The reference machine monitors.** A fixed machine, documented below, reads
  the same benchmark for regressions and comparison, never in place of a failed
  Linux gate.
* **Hosted macOS is diagnostic.** Its cells set
  ``ALPHALAB_BENCHMARK_ROLE=diagnostic``: every figure is printed and none fails
  the job. A figure that contradicts another is reported as an **UNRELIABLE**
  measurement, never as a pass. Hosted macOS stays in the functional CI matrix.
  Its timing showed single back-to-back rounds varying by 30 to 90 percent, and
  readings that cannot all be true under every estimator tried (TD-35, TD-36).

The reference machine
---------------------
An Apple M2 (Mac14,2): eight cores, four performance and four efficiency, and
16 GB of memory. It runs macOS 27.0.1 (build 26A434) and CPython 3.12.4
(Anaconda's build, Clang 14.0.6). The configuration is this file's: 4,000
records at four trade densities, nine rounds, CPU time, the collector paused.
On 2026-11-16, at ``3a95cef``, it read series and trace at 7.5 to 8.7 percent,
and the series alone at 1.2 to 3.6.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from statistics import median
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from uuid import uuid4

from _stable_timing import rounds

# The engine workload is the backtesting benchmark's, shared rather than copied.
from benchmark_backtesting import _config, _context_factory, _dataset

from alphalab.backtesting.capture import (
    EVERY_INSTANT,
    CaptureSpec,
    CashFlows,
    Costs,
    Insolvency,
    ReturnExtractor,
    run_captured,
)
from alphalab.backtesting.engine import BacktestEngine
from alphalab.lifecycle.reproducibility import digest_run
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from alphalab.strategy.runtime import create_runtime, register_strategy
from alphalab.strategy.state import RuntimeState
from alphalab.strategy.supervisor import RuntimeSupervisor

#: The plan's budget, which the series alone is judged against.
MAX_SERIES_OVERHEAD = 0.10
#: PC-07, approved by the owner: series and trace together, a ceiling.
MAX_TRACED_OVERHEAD = 0.15
RECORDS = 4_000
DENSITIES = (1, 2, 4, 8)
#: Rounds of the four workloads, each ratio's median judged (TD-35, TD-36).
SAMPLES = 9
#: How far a figure may contradict another before the measurement is refused.
CONSISTENCY = 0.02
#: Whether this run's verdicts fail it: hosted Linux and any run told nothing are
#: ``authoritative``; hosted macOS is ``diagnostic`` (the owner's decision, 2026-11-16).
ROLE = os.environ.get("ALPHALAB_BENCHMARK_ROLE", "authoritative")

EXTRACTOR = ReturnExtractor(EVERY_INSTANT, Costs.NET, CashFlows.INCLUDED, "USD", Insolvency.REFUSE)
SERIES = CaptureSpec(EXTRACTOR, trace=False)
TRACED = CaptureSpec(EXTRACTOR, trace=True)


class _Periodic(BaseStrategy):
    """Flips between long and short one share on every ``every``-th record."""

    def __init__(self, strategy_id: str, asset_id: str, every: int) -> None:
        self._strategy_id, self._asset_id, self._every = strategy_id, asset_id, every

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        index = int(event.quote.timestamp)
        if index % self._every:
            return ()
        target = Decimal(1) if (index // self._every) % 2 == 0 else Decimal(-1)
        return (Intent(self._strategy_id, self._asset_id, target, timestamp=event.quote.timestamp),)


def _running(strategy_id: str, asset_id: str, every: int) -> RuntimeState:
    state = register_strategy(
        create_runtime(), strategy_id, _Periodic(strategy_id, asset_id, every)
    )
    entry = state.strategies[strategy_id]
    entry, _ = RuntimeSupervisor.configure(entry, {}, 1.0)
    entry, _ = RuntimeSupervisor.initialize(entry, 1.1)
    entry, _ = RuntimeSupervisor.subscribe(entry, frozenset({"quotes"}), 1.2)
    entry, _ = RuntimeSupervisor.start(entry, 1.3)
    return replace(state, strategies={strategy_id: entry})


def _measure(config: Any, dataset: Any, runtime: RuntimeState) -> list[list[float]]:
    """The run, its series capture, its traced capture and ``digest_run``, in nine rounds."""

    plain = BacktestEngine.run(config, dataset, runtime, _context_factory)
    return rounds(
        [
            lambda: BacktestEngine.run(config, dataset, runtime, _context_factory),
            lambda: run_captured(config, dataset, runtime, _context_factory, capture=SERIES),
            lambda: run_captured(config, dataset, runtime, _context_factory, capture=TRACED),
            lambda: digest_run(plain),
        ],
        SAMPLES,
    )


def _ratio(table: list[list[float]], index: int) -> tuple[float, float, float]:
    """The median, least and greatest of workload ``index``'s time over the run's, by round."""

    ratios = sorted(row[index] / max(row[0], 1e-9) for row in table)
    return median(ratios), ratios[0], ratios[-1]


def run_benchmark() -> int:
    if ROLE not in ("authoritative", "diagnostic"):
        raise SystemExit(f"ALPHALAB_BENCHMARK_ROLE is authoritative or diagnostic, not {ROLE!r}.")
    print(f"Starting Capture Benchmark ({RECORDS} records at four trade densities, {ROLE})...")
    failures = 0
    for every in DENSITIES:
        strategy_id, asset_id = str(uuid4()), str(uuid4())
        config, dataset = _config(strategy_id), _dataset(asset_id, RECORDS)
        runtime = _running(strategy_id, asset_id, every)
        plain = BacktestEngine.run(config, dataset, runtime, _context_factory)
        captured = run_captured(config, dataset, runtime, _context_factory, capture=TRACED)
        if captured.result != plain:
            raise SystemExit("A captured run's result differs from the run it captures.")

        table = _measure(config, dataset, runtime)
        run_time = min(row[0] for row in table)
        series, series_low, series_high = (value - 1.0 for value in _ratio(table, 1))
        traced, traced_low, traced_high = (value - 1.0 for value in _ratio(table, 2))
        digest, _, _ = _ratio(table, 3)
        per_step = traced * run_time / (RECORDS + 2) * 1e6
        verdicts = []
        unreliable = series < -CONSISTENCY or traced < series - CONSISTENCY
        if ROLE == "diagnostic":
            if unreliable:
                verdicts.append("UNRELIABLE MEASUREMENT: it contradicts itself")
            if series > MAX_SERIES_OVERHEAD or traced > MAX_TRACED_OVERHEAD:
                verdicts.append("over a limit")
            verdicts.append("diagnostic, not judged: PC-07 is judged on hosted Linux")
        else:
            if series > MAX_SERIES_OVERHEAD:
                verdicts.append("OVER THE SERIES BUDGET")
            if traced > MAX_TRACED_OVERHEAD:
                verdicts.append("OVER PC-07's CEILING: a failed performance gate")
            if unreliable:
                verdicts.append(
                    "INCONSISTENT: the measurement contradicts itself, so proves nothing"
                )
        print(
            f"  a trade every {every}: run {run_time:.3f}s, digest_run {digest:.0%} of it; "
            f"series {series:+.2%} (rounds {series_low:+.1%} to {series_high:+.1%}; budget "
            f"{MAX_SERIES_OVERHEAD:.0%}), series and trace {traced:+.2%} (rounds "
            f"{traced_low:+.1%} to {traced_high:+.1%}; PC-07: {MAX_TRACED_OVERHEAD:.0%}), "
            f"{per_step:.1f} us a step {'; '.join(verdicts) or 'ok'}"
        )
        failures += ROLE == "authoritative" and bool(verdicts)
    print(
        f"  judged: CPU time, collector paused, the median of paired ratios over {SAMPLES} rounds"
    )
    print(f"  the trace absorbed, at a trade every {DENSITIES[-1]}: {captured.record.traced}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(run_benchmark())
