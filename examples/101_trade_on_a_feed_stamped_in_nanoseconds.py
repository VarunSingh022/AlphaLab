"""
AlphaLab Examples
=================

Example 101 : Trade on a Feed Stamped in Nanoseconds

Difficulty : Intermediate

Estimated Time : 10 minutes

Prerequisites
-------------

✓ Example 94 (depth replayed into a run's book)

Topics
------

• Reading a nanosecond stamp exactly: ``TimestampFormat.EPOCH_NANOSECONDS`` and
  ``Instant`` (ADR-0092)
• Two feeds merged into one order by time (``merge_records``)
• A latency of a few hundred nanoseconds (``LatencyPricing.POST_LATENCY_EVENT``),
  and what decimal seconds make of it
• A run saved part way, and finished from what was saved
• An older run, kept in decimal seconds, migrated and carried on

What this shows
---------------

A future's price rises, and a venue raises its offer in the share half a
microsecond to a microsecond and a half later. A strategy buys the share the
moment it sees the future move. Whether it gets the old offer turns on whether
its order takes 600 nanoseconds to arrive, or 800.

A float of Unix seconds cannot say. Today's floats are 238 nanoseconds apart, so
the order and the offer's rise round to the same few numbers. The example runs
one feed both ways, works each purchase out by hand from the stamps, and counts
those each run got wrong. It then saves a run part way and finishes it from the
text, and migrates one that was recorded in decimal seconds.

The feeds are **synthetic**, drawn from a fixed seed. Nothing here says how fast
an order or a venue is.

Run

    python examples/101_trade_on_a_feed_stamped_in_nanoseconds.py
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Sequence
from dataclasses import replace
from decimal import Decimal
from functools import partial
from typing import Any

from alphalab.backtesting import BacktestEngine, BacktestResult, MarketDataset
from alphalab.common import AlphaLabValidationError, Instant, id_scope
from alphalab.core.enums import AssetType
from alphalab.data.csv_source import read_delimited
from alphalab.data.time import TimestampFormat
from alphalab.execution import ExecutionSimulator
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.costs import FREE, QuotedHalfSpread
from alphalab.execution.latency import ConstantLatency
from alphalab.execution.policy import FillTiming, ImmediateFill, LatencyPricing
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lab import cash_account_limits, run_config
from alphalab.lifecycle import digest_run
from alphalab.market import BookSide, DepthColumns, DepthUpdate, merge_records, read_depth_updates
from alphalab.market.record import MarketRecord, records_from_inputs, restamp_records
from alphalab.persistence import (
    deserialize,
    serialize,
    to_whole_nanoseconds,
)
from alphalab.runtime.run import RunConfig, RunEngine, RunState
from alphalab.runtime.run_snapshot import RunObjects, capture, from_primitives, restore
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.strategy import BaseStrategy, Intent, context_factory
from alphalab.strategy.context import DiscardingLogger, FixedClock
from alphalab.strategy.runtime import create_runtime, start_strategy
from alphalab.strategy.state import RuntimeState

FUTURE = InstrumentRecord("FUT", AssetType.EQUITY, "XFUT", "USD")
SHARE = InstrumentRecord("SHARE", AssetType.EQUITY, "XSHR", "USD")
REGISTRY = register_instruments(InstrumentRegistry(), (FUTURE, SHARE))
STRATEGY = "FOLLOWER"
CASH = Decimal("5000000.00")
#: Thursday 12 June 2025, 13:30 UTC, in seconds; and what the feeds are stamped in.
OPEN = 1_749_735_000
SECOND = 1_000_000_000
RISES = 120
CONTEXT = context_factory(FixedClock(OPEN), DiscardingLogger())


def feeds(seed: int = 101) -> tuple[str, str, list[int]]:
    """Two venues' files, and when the future rose. A price a side, each stamp in nanoseconds."""

    draw = random.Random(seed)
    future = ["time,seq,side,price,size"]
    share = ["time,seq,side,price,size"]
    seen = {"future": 0, "share": 0}
    rises: list[int] = []

    def row(rows: list[str], name: str, at: int, *levels: tuple[str, int, int]) -> None:
        seen[name] += 1
        rows += [f"{at},{seen[name]},{side},{p / 100:.2f},{size}" for side, p, size in levels]

    def changes(at: int, until: int, offer: int) -> None:
        """Sizes come and go at one offer."""

        at += draw.randrange(20, 120)
        while at < until:
            row(share, "share", at, ("S", offer, draw.randint(5, 30) * 100))
            at += draw.randrange(40, 160)

    offer = 5_001
    row(future, "future", OPEN * SECOND, ("B", 9_999, 10), ("S", 10_001, 10))
    row(share, "share", OPEN * SECOND + 7, ("B", offer - 2, 900), ("S", offer, 900))
    for n in range(RISES):
        rise = OPEN * SECOND + (n + 1) * 1_000_000 + draw.randrange(400_000)
        follows = rise + draw.randrange(500, 1_500)
        rises.append(rise)
        row(future, "future", rise, ("B", 9_999, 10 + n % 2))
        changes(rise, follows, offer)
        row(share, "share", follows, ("S", offer, 0), ("S", offer + 1, 900), ("B", offer - 1, 900))
        offer += 1
        changes(follows, rise + 2_000, offer)
    return "\n".join(future) + "\n", "\n".join(share) + "\n", rises


def read(
    text: str,
    record: InstrumentRecord,
    stamped: TimestampFormat = TimestampFormat.EPOCH_NANOSECONDS,
) -> tuple[DepthUpdate, ...]:
    """A venue's file. A stamp in nanoseconds is read as a count, and never by way of a float."""

    sides = {"B": BookSide.BID, "S": BookSide.ASK}
    return read_depth_updates(
        read_delimited(text, None),
        DepthColumns("time", "seq", "side", "price", "size", side_codes=sides),
        asset_id=record.asset_id,
        venue=record.exchange,
        currency="USD",
        timestamp_format=stamped,
    )


class Follower(BaseStrategy):
    """Buys 100 shares each time the future's book changes."""

    def on_depth(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.book.asset_id != FUTURE.asset_id or event.book.sequence == 1:
            return ()
        return (Intent(STRATEGY, SHARE.asset_id, Decimal(100), timestamp=event.timestamp),)


def configured(latency: float) -> RunConfig:
    """Every order takes ``latency`` seconds to arrive, and buys at the first offer it meets.

    That it cannot meet the market sooner is a choice a run states
    (``POST_LATENCY_EVENT``); left out, a latency only stamps the fill.
    """

    config = run_config(
        account="ACC-101",
        currency="USD",
        cash=CASH,
        strategies={STRATEGY: CASH},
        cash_buffer=Decimal(0),
        limits=cash_account_limits(CASH, units=Decimal(50_000), zone="UTC"),
        shorting=False,
        whole_units=True,
        commission=PerShareCommission(Decimal(0)),
        instruments=REGISTRY,
        fill_timing=FillTiming.SAME_EVENT,
        fill_policy=ImmediateFill(),
        seed=101,
        start=OPEN - 1.0,
    )
    simulator = ExecutionSimulator(
        cost_model=replace(FREE, spread_model=QuotedHalfSpread()),
        latency_model=ConstantLatency(latency),
    )
    pipeline = replace(
        config.pipeline,
        simulator=simulator,
        latency_pricing=LatencyPricing.POST_LATENCY_EVENT,
    )
    return replace(config, pipeline=pipeline)


def started(strategy: Follower) -> RuntimeState:
    return start_strategy(
        create_runtime(), STRATEGY, strategy, config={}, subscriptions={"depth"}, at=OPEN - 1.0
    )


def bought(records: Sequence[MarketRecord], latency: float) -> list[Decimal]:
    """What each purchase of a run over ``records`` paid."""

    result: BacktestResult = BacktestEngine.run(
        configured(latency), MarketDataset("feed", tuple(records)), started(Follower()), CONTEXT
    )
    return [fill.price for fill in result.fills]


def by_hand(share: Sequence[DepthUpdate], rises: Sequence[int], nanoseconds: int) -> list[Decimal]:
    """The offer each order met: the first shown at or after it arrived, read off the stamps."""

    offers: list[tuple[int, Decimal]] = []
    for update in share:
        shown = [c.price for c in update.changes if c.side is BookSide.ASK and c.size > 0]
        assert isinstance(update.timestamp, Instant)
        offers.append((update.timestamp.nanoseconds, shown[-1]))
    return [next(p for at, p in offers if at >= rise + nanoseconds) for rise in rises]


def in_decimal_seconds(records: Iterable[MarketRecord]) -> list[MarketRecord]:
    """The same records as a reader of floats would have them: each stamp the nearest float."""

    return [
        replace(record, timestamp=at, payload=replace(record.payload, timestamp=at))
        for record, at in ((record, float(record.timestamp)) for record in records)
    ]


def in_microseconds(text: str) -> str:
    """The file as an older feed gave it: seconds, to six places."""

    heading, *rows = text.splitlines()
    stamped = ((int(at), rest) for at, rest in (row.split(",", 1) for row in rows))
    return "\n".join(
        [heading] + [f"{at // SECOND}.{at % SECOND // 1_000:06d},{rest}" for at, rest in stamped]
    )


def advanced(state: RunState, records: Iterable[MarketRecord]) -> RunState:
    for record in records:
        state, _ = RunEngine.advance(state, record, CONTEXT)
    return state


def begun(config: RunConfig, strategies: RuntimeState, records: Iterable[MarketRecord]) -> RunState:
    """A run over ``records``, its identifiers drawn from its own seed."""

    with id_scope(config.seed):
        return advanced(RunEngine.initialize(config, strategies), records)


def saved(state: RunState) -> str:
    return serialize(capture(state))


def opened(text: str, config: RunConfig) -> RunState:
    """The run ``text`` holds, given back the objects no payload can carry."""

    built = RuntimeObjects(
        sizing_model=config.pipeline.sizing_model,
        simulator=config.pipeline.simulator,
        strategies={STRATEGY: Follower()},
        instruments=REGISTRY,
    )
    objects = RunObjects(pipeline=built, fill_policy=config.fill_policy)
    return restore(from_primitives(deserialize(text)), objects)


def raced(records: Sequence[MarketRecord], share: Sequence[DepthUpdate], rises: list[int]) -> None:
    """Buy at every rise, on counts and on floats, beside what the stamps say."""

    floats = in_decimal_seconds(records)
    print(f"{RISES} rises of the future, and the share bought at each:\n")
    print("  an order takes   meets the old offer   paid another price than the stamps say")
    print("                   by the stamps         nanoseconds   decimal seconds")
    for nanoseconds in (600, 800, 1_000, 1_200):
        truth = by_hand(share, rises, nanoseconds)
        old = sum(paid == Decimal(5_001 + n) / 100 for n, paid in enumerate(truth))
        counted, rounded = (bought(feed, nanoseconds / SECOND) for feed in (records, floats))
        wrong = sum(paid != met for paid, met in zip(rounded, truth, strict=True))
        assert counted == truth, "counted, every order meets the offer the stamps say it did"
        print(f"  {nanoseconds:>8,} ns {old:>13} of {RISES} {0:>16} {wrong:>16}")


def finished_from_a_file(records: Sequence[MarketRecord], strategies: RuntimeState) -> None:
    config, half = configured(800 / SECOND), len(records) // 2
    text = saved(begun(config, strategies, records[:half]))
    restored = opened(text, config)
    with RunEngine.resume(restored):
        finished = advanced(restored, records[half:])
    whole = begun(config, strategies, records)
    at = records[half - 1].timestamp
    assert restored.last_record_timestamp == at and f'"{at}"' in text
    assert digest_run(BacktestResult(run=whole)) == digest_run(BacktestResult(run=finished))
    print(f'\nsaved at record {half:,}, whose instant the file states as "{at}", and opened')
    print("again: finished from there, it is the run that never stopped, identity and all")


def carried_on(files: tuple[str, str], strategies: RuntimeState) -> None:
    """A run recorded in decimal seconds, on a feed stamped in microseconds, migrated."""

    older = merge_records(
        records_from_inputs(
            record.symbol, read(in_microseconds(text), record, TimestampFormat.EPOCH_SECONDS)
        )
        for record, text in zip((FUTURE, SHARE), files, strict=True)
    )
    microsecond = partial(Instant.recorded, resolution=1_000)
    counted = restamp_records(older, microsecond)
    config, half = configured(0.0), len(older) // 2
    text = saved(begun(config, strategies, older[:half]))
    migration = to_whole_nanoseconds(lambda: opened(text, config), microsecond)
    print(f"\nan older run, in decimal seconds: {len(migration.moments):,} instants migrated,")
    print(f"{len(migration.rounded):,} of them the rounded floats of whole microseconds")
    with RunEngine.resume(migration.state):
        carried = advanced(migration.state, counted[half:])
    always = begun(config, strategies, counted)
    assert carried.pipeline.fills == always.pipeline.fills
    assert carried.pipeline.portfolio == always.pipeline.portfolio
    print("carried on by the same feed counted, it has the fills and the book of a run that")
    print("counted from the start")
    try:
        to_whole_nanoseconds(lambda: opened(text, config), partial(Instant.recorded, resolution=1))
    except AlphaLabValidationError as refusal:
        print(f"asked which nanosecond each was, it refuses:\n  {refusal}")
    else:
        raise AssertionError("which nanosecond it was is not in a float")


def main() -> None:
    print("Example 101: a feed stamped in nanoseconds\n")
    future_file, share_file, rises = feeds()
    files = (future_file, share_file)
    future, share = read(files[0], FUTURE), read(files[1], SHARE)
    records = merge_records(
        (records_from_inputs("FUT", future), records_from_inputs("SHARE", share))
    )
    first, second = share[1].timestamp, share[2].timestamp
    assert first < second
    print(f"{len(future)} changes of the future's book and {len(share):,} of the share's, merged")
    print(f"two stamps of the share's file: {first} and {second}")
    print(f"as decimal seconds:             {float(first)!r} and {float(second)!r}")
    moments = {record.timestamp for record in records}
    print(f"{len(moments):,} moments, and {len(set(map(float, moments))):,} floats for them\n")

    raced(records, share, rises)
    strategies = started(Follower())
    finished_from_a_file(records, strategies)
    carried_on(files, strategies)


if __name__ == "__main__":
    main()
