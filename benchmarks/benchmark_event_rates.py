"""How many events a second one process takes in, and how long each waits (v4.4, W28; LIM-006).

A run is one thread. A record is handed to it, every strategy that hears the record is
asked, what they order is sized, judged and filled, and only then is the next one taken.
So what one process keeps up with is set by how long it takes over an event, and what an
event waits by how long the ones before it took.

The workload is synthetic, and the same everywhere: quotes in ``ASSETS`` assets drawn by
a seeded generator, their digest pinned below, with an order on one in ``ORDER_EVERY``.
From 1 to 1,000 strategies hear every quote, or each only the quotes of one asset. A
strategy here decides whether to trade and nothing else, so what is measured is the
engine: add what yours take. For each case this reports:

* **events a second**, and how long an event took -- the median, the 99th and 99.9th
  percentiles and the longest -- by the wall clock, with the collector running, and how
  often it ran and for how long at most;
* **what an event waits** from arriving to being dealt with, when they arrive at random
  at a quarter, a half, three quarters and nine tenths of what the process can take, and
  when a thousand arrive at once. This is worked out from the times measured (Lindley's
  recursion) and not clocked: nothing is sent and nothing queues.

**This is a benchmark of a library, not a test of a deployment or a venue.** There is no
feed, socket, queue, disk, broker or exchange in it, and no other process on the machine
that matters. A rate read here is the most one process could take in if none of those
cost anything. Whether a deployment keeps up is measured on the deployment, with its own
feed, strategies, machine and venue.

One strategy more should cost an event the same whether a hundred hear it or a thousand.
The benchmark fails when it does not, by more than ``MAX_GROWTH``, or when the quotes are
not the ones pinned. ``--full`` measures ten times as many events, for steadier tails,
and ``--json PATH`` keeps the readings. Run it alone.
"""

from __future__ import annotations

import argparse
import gc
import json
import math
import random
import sys
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from functools import partial
from hashlib import sha256
from pathlib import Path
from statistics import fmean
from typing import Any, Final
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parent))

import benchmark_scale_envelope as scale
import benchmark_universe_scaling as book
from _stable_timing import SAMPLES, fastest

from alphalab.market.quote import Quote
from alphalab.market.record import MarketRecord
from alphalab.runtime.run import RunEngine
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy

ASSETS: Final = 50
ORDER_EVERY: Final = 50
SEED: Final = 20_240_327
#: What the first ``PINNED`` quotes are, so a changed workload is a changed line here.
PINNED: Final = 10_000
STREAM: Final = "08d60327430a5324ed5eff84c56347534e01b6cd36752020883087e0a685ea6c"
#: How many strategies there are, and whether each hears every quote or one asset's.
CASES: Final = ((1, True), (10, True), (100, True), (1_000, True), (1_000, False))
#: Quotes heard before any is timed.
WARM: Final = 200
#: How much of what a process can take arrives at random, in the waits worked out.
LOADS: Final = (0.25, 0.5, 0.75, 0.9)
BURST: Final = 1_000
#: What a strategy more may cost an event a thousand hear, in times what it costs one a
#: hundred do.
MAX_GROWTH: Final = 1.5

_NOW: Final = time.perf_counter
_CENT: Final = Decimal("0.01")
_SIZE: Final = Decimal(1_000)
_ONE: Final = Decimal(1)


# -- the workload -------------------------------------------------------------


def stream(count: int) -> list[tuple[int, int]]:
    """``count`` quotes: which asset each is in, and its mid in cents, a cent from its last."""

    drawn = random.Random(SEED)
    cents, made = [10_000] * ASSETS, []
    for _ in range(count):
        which = drawn.randrange(ASSETS)
        cents[which] += drawn.choice((-1, 1))
        made.append((which, cents[which]))
    return made


def identity(quotes: Sequence[tuple[int, int]]) -> str:
    return sha256("\n".join(f"{which} {cents}" for which, cents in quotes).encode()).hexdigest()


def _record(number: int, which: int, cents: int) -> MarketRecord:
    """The ``number``-th quote as a record, a millisecond after the one before it."""

    at, mid = scale.NOON + number / 1_000, cents * _CENT
    quote = Quote(scale._asset(which), at, mid - _CENT, mid + _CENT, _SIZE, _SIZE, "XNYS", "USD")
    return MarketRecord(f"Q-{number}", at, quote)


@dataclass
class _Turn:
    """Whose turn it is to trade, set by what plays the quotes."""

    trader: str | None = None


class _Decides(BaseStrategy):
    """Buys one of what it is shown when it is its turn, and does nothing else."""

    def __init__(self, strategy_id: str, turn: _Turn) -> None:
        self._id, self._turn = strategy_id, turn

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        if self._turn.trader != self._id:
            return ()
        quote = event.quote
        return (Intent(self._id, quote.asset_id, _ONE, timestamp=quote.timestamp),)


class _Session:
    """One run of ``strategies``, each hearing ``every`` quote or those of one asset."""

    def __init__(self, strategies: int, every: bool, events: int) -> None:
        self.turn = _Turn()
        self.ids = [str(UUID(int=0x20_0000 + i, version=4)) for i in range(strategies)]
        assets = {sid: scale._asset(i % ASSETS) for i, sid in enumerate(self.ids)}
        runtime = scale._runtime(
            {sid: _Decides(sid, self.turn) for sid in self.ids},
            lambda sid: frozenset({"quotes" if every else f"quotes:{assets[sid]}"}),
        )
        base = book._config()
        config = replace(base, pipeline=replace(base.pipeline, retention=scale.BOUNDED))
        self.every, self.state = every, RunEngine.initialize(config, runtime)
        self.quotes = stream(WARM + events)
        self.played = self.ordered = 0
        self.play(WARM)

    def play(self, count: int) -> list[float]:
        """The seconds each of the next ``count`` quotes takes, from given to dealt with.

        Each is made just before it is given and dropped once it is dealt with, so what the
        collector has to look through is the run's own and not a day of quotes in waiting.
        """

        took = []
        for number in range(self.played, self.played + count):
            self.turn.trader = self._whose(number)
            record = _record(number, *self.quotes[number])
            start = _NOW()
            self.state, _ = RunEngine.advance(self.state, record, book._context)
            took.append(_NOW() - start)
        self.played += count
        return took

    def _whose(self, number: int) -> str | None:
        """Who trades on the quote: one of those that hear it, in turn, on one in fifty."""

        if number % ORDER_EVERY:
            return None
        hearing = self.ids if self.every else self.ids[self.quotes[number][0] :: ASSETS]
        self.ordered += 1
        return hearing[number // ORDER_EVERY % len(hearing)]

    def filled(self) -> int:
        return len(self.state.pipeline.oms.completed_orders)


# -- measuring ----------------------------------------------------------------


class _Collections:
    """How long the interpreter's collections take, by its own callbacks."""

    def __init__(self) -> None:
        self.pauses: list[float] = []
        self._began = 0.0

    def __call__(self, phase: str, info: dict[str, int]) -> None:
        if phase == "start":
            self._began = _NOW()
        else:
            self.pauses.append(_NOW() - self._began)


def _at(ordered: Sequence[float], share: float) -> float:
    """The value ``share`` of the way through ``ordered``, which are in order."""

    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


def waits(took: Sequence[float], load: float) -> list[float]:
    """What each event waits, from arriving to being dealt with, in the order they arrive.

    They arrive at random, on average at ``load`` of the rate they were dealt with, and
    are taken in turn by one thread that takes ``took`` over each.
    """

    gaps, mean = random.Random(SEED), fmean(took)
    behind, waited = 0.0, []
    for each in took:
        waited.append(behind + each)
        behind = max(0.0, behind + each - gaps.expovariate(load / mean))
    return waited


@dataclass(frozen=True)
class Reading:
    """One case; times in microseconds."""

    strategies: int
    hear: str
    events: int
    rate: float
    median: float
    p99: float
    p999: float
    longest: float
    collections: int
    longest_collection: float
    #: By how much of what the process can take arrives: the median wait, and the 99th.
    waits: dict[str, tuple[float, float]]
    #: Until the last of a thousand that arrive at once is dealt with.
    burst: float


def measure(strategies: int, every: bool, events: int) -> Reading:
    session, collector = _Session(strategies, every, events), _Collections()
    gc.collect()
    gc.callbacks.append(collector)
    try:
        took = session.play(events)
    finally:
        gc.callbacks.remove(collector)
    assert session.filled() == session.ordered, "every order asked for was filled"
    ordered = sorted(took)
    waited = {f"{load:.0%}": sorted(waits(took, load)) for load in LOADS}
    return Reading(
        strategies=strategies,
        hear="every quote" if every else "one asset's",
        events=events,
        rate=len(took) / sum(took),
        median=_at(ordered, 0.5) * 1e6,
        p99=_at(ordered, 0.99) * 1e6,
        p999=_at(ordered, 0.999) * 1e6,
        longest=ordered[-1] * 1e6,
        collections=len(collector.pauses),
        longest_collection=max(collector.pauses, default=0.0) * 1e6,
        waits={at: (_at(each, 0.5) * 1e6, _at(each, 0.99) * 1e6) for at, each in waited.items()},
        burst=fmean(took) * BURST * 1e6,
    )


def _one_more_costs() -> tuple[float, float]:
    """What a strategy hearing a quote adds to it, in microseconds, of a hundred and a thousand."""

    few, many, quotes = 100, 1_000, 40
    sessions = [_Session(count, True, SAMPLES * quotes) for count in (few, many)]
    small, large = fastest([partial(session.play, quotes) for session in sessions])
    return small / quotes / few * 1e6, large / quotes / many * 1e6


# -- reporting ----------------------------------------------------------------


def _said(microseconds: float) -> str:
    if microseconds < 1_000:
        return f"{microseconds:,.0f} us"
    if microseconds < 1_000_000:
        return f"{microseconds / 1_000:,.1f} ms"
    return f"{microseconds / 1_000_000:,.1f} s"


def _report(readings: Sequence[Reading]) -> None:
    print(
        f"  {'strategies':>10}  {'each hears':<12} {'events/s':>9} {'median':>8} {'99%':>8} "
        f"{'99.9%':>8} {'longest':>8} {'collections':>12} {'longest':>8}"
    )
    for each in readings:
        print(
            f"  {each.strategies:>10,}  {each.hear:<12} {each.rate:>9,.0f} "
            f"{_said(each.median):>8} {_said(each.p99):>8} {_said(each.p999):>8} "
            f"{_said(each.longest):>8} {each.collections:>12,} "
            f"{_said(each.longest_collection):>8}"
        )
    print(
        "\nWhat an event waits, from arriving to being dealt with, worked out from those times:\n"
        "the median and the 99th percentile, arriving at random at a share of the rate above,\n"
        f"and until the last of {BURST:,} that arrive at once is done"
    )
    print(
        f"  {'strategies':>10}  {'each hears':<12} "
        + " ".join(f"{f'at {load:.0%}':>19}" for load in LOADS)
        + f" {f'{BURST:,} at once':>14}"
    )
    for each in readings:
        waited = " ".join(
            f"{f'{_said(median)} / {_said(high)}':>19}" for median, high in each.waits.values()
        )
        print(
            f"  {each.strategies:>10,}  {each.hear:<12} {waited} {_said(each.burst):>14}",
            flush=True,
        )


def run_benchmark(*, full: bool = False, kept: Path | None = None) -> None:
    pinned = identity(stream(PINNED))
    if pinned != STREAM:
        raise SystemExit(f"The quotes are not the pinned ones: {pinned}, not {STREAM}.")
    print(
        f"One process, one thread: quotes in {ASSETS} assets, an order on one in {ORDER_EVERY}, "
        "strategies that only decide.\nA benchmark of the library: no feed, network, broker, "
        "venue or deployment is in it."
    )
    readings = []
    for strategies, every in CASES:
        heard = strategies if every else strategies // ASSETS
        events = max(1_000, 20_000 // max(1, heard // 4)) * (10 if full else 1)
        readings.append(measure(strategies, every, events))
    _report(readings)
    few, many = _one_more_costs()
    print(
        f"\n  judged (CPU time, collector paused, fastest of {SAMPLES}): a strategy more costs "
        f"an event {few:.2f} us\n  when a hundred hear it and {many:.2f} us when a thousand do, "
        f"{many / few:.2f}x"
    )
    if kept is not None:
        kept.write_text(json.dumps([vars(each) for each in readings], indent=1) + "\n")
    if many > MAX_GROWTH * few:
        raise SystemExit(
            f"A strategy more costs an event {many / few:.2f}x as much when a thousand hear it: "
            "what an event costs grows faster than what hears it."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="What one process takes in, and what waits.")
    parser.add_argument("--full", action="store_true", help="ten times the events")
    parser.add_argument("--json", type=Path, help="keep the readings here")
    asked = parser.parse_args()
    run_benchmark(full=asked.full, kept=asked.json)
