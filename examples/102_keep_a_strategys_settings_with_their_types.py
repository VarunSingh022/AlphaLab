"""
AlphaLab Examples
=================

Example 102 : Keep a Strategy's Settings With Their Types

Difficulty : Intermediate

Estimated Time : 10 minutes

Prerequisites
-------------

✓ Example 71 (a replay paused, kept and resumed)

Topics
------

• What a saved run makes of a strategy's settings when nobody says their types
• ``TypedConfiguration``: settings kept with the type of every value (ADR-0093)
• A strategy built again from nothing but the settings its file holds
• What is refused: a class not supplied, an edited file, a setting that could not
  be read back

What this shows
---------------

A strategy somebody else wrote takes its settings as a mapping, and its class says
nothing of their types. Its user gives it decimals, a table keyed by whole numbers,
a set of dates, a member of an enum and a small dataclass.

A saved run writes settings as JSON. Read back, each of those is something else, and
a set cannot be written at all. Given as a ``TypedConfiguration`` they are written
with their types. A process that has only the file then reads them, builds the
strategy from them and finishes the run, which is the run that never stopped.

An author who can say the types does not need this: a class that declares
``configuration_type`` reads its settings back from the plain record (FUT-002).

The closes are **synthetic**, written out by hand; nothing here is a claim about
returns.

Run

    python examples/102_keep_a_strategys_settings_with_their_types.py
"""

from __future__ import annotations

import enum
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from alphalab.backtesting import MarketDataset, PausedReplay, ReplayBacktest, RunConfig
from alphalab.backtesting.replay_snapshot import capture, from_primitives, restore
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lab import cash_account_limits, run_config
from alphalab.lifecycle import digest_run
from alphalab.market.bar import Bar, TimeFrame
from alphalab.persistence import SerializationError, StateDecodeError, deserialize, serialize
from alphalab.runtime.run_snapshot import RunObjects
from alphalab.runtime.snapshot import RuntimeObjects
from alphalab.strategy import (
    BaseStrategy,
    Intent,
    IntentKind,
    RuntimeState,
    StrategyConfigurationError,
    StrategyContext,
    TypedConfiguration,
    context_factory,
    create_runtime,
    start_strategy,
)
from alphalab.strategy.context import DiscardingLogger, FixedClock

STRATEGY = "EX102-STEPS"
DAY = 86_400.0
START = 1_704_153_600.0
CASH = Decimal("100000.00")
PAUSE_AFTER = 14

SHARE = InstrumentRecord("SYNTH", AssetType.EQUITY, "XSYN", "USD")
REGISTRY: InstrumentRegistry = register_instruments(InstrumentRegistry(), (SHARE,))
CONTEXTS = context_factory(FixedClock(START), DiscardingLogger())

#: Thirty synthetic daily closes: a rise, a fall, a second rise. Hand-written.
CLOSES = (
    100, 100, 101, 103, 106, 108, 107, 104, 100, 97, 95, 94, 95, 97, 100,
    104, 107, 109, 108, 105, 101, 98, 96, 97, 99, 102, 105, 106, 104, 103,
)  # fmt: skip
DATA = MarketDataset.of(
    "EX102-SYNTHETIC",
    [
        Bar(SHARE.asset_id, START + day * DAY, close, close, close, close, Decimal(1_000_000),
            None, None, TimeFrame.D1)
        for day, close in enumerate(map(Decimal, CLOSES))
    ],
)  # fmt: skip


class AtEnd(enum.Enum):
    """What to do with the shares when the trend ends."""

    SELL = enum.auto()
    KEEP = enum.auto()


@dataclass(frozen=True)
class Averages:
    """The days in each of the two averages."""

    fast: int
    slow: int


class TrendSteps(BaseStrategy):
    """Holds more of the share the longer its fast average has been above its slow one.

    Its settings are a mapping, and it declares no type for them.
    """

    def __init__(self, settings: Mapping[str, Any]) -> None:
        self._settings = settings
        self._closes: list[Decimal] = []
        self._days_above = 0

    def on_bar(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        bar, averages = event.bar, self._settings["averages"]
        self._closes.append(bar.close)
        if len(self._closes) < averages.slow:
            return ()
        fast = sum(self._closes[-averages.fast :]) / averages.fast
        slow = sum(self._closes[-averages.slow :]) / averages.slow
        self._days_above = self._days_above + 1 if fast > slow else 0
        reached = [days for days in self._settings["steps"] if days <= self._days_above]
        if datetime.fromtimestamp(bar.timestamp, UTC).date() in self._settings["quiet"]:
            return ()
        if not reached and self._settings["at_end"] is AtEnd.KEEP:
            return ()
        shares = self._settings["steps"][max(reached)] if reached else Decimal(0)
        return (
            Intent(
                strategy_id=STRATEGY,
                instrument=SHARE.asset_id,
                target=shares,
                timestamp=bar.timestamp,
                kind=IntentKind.TARGET_QUANTITY,
            ),
        )

    # What it remembers between bars is its declared state: a saved run carries it.
    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> dict[str, Any]:
        return {"closes": [str(close) for close in self._closes], "above": self._days_above}

    def restore_state(self, payload: Any, version: int) -> None:
        if version != 1:
            raise ValueError(f"TrendSteps cannot read state version {version}")
        self._closes = [Decimal(close) for close in payload["closes"]]
        self._days_above = payload["above"]


#: What its user wants: shares by days in the trend, and two days to ask for nothing.
SETTINGS: dict[str, Any] = {
    "averages": Averages(fast=2, slow=5),
    "steps": {1: Decimal("10"), 3: Decimal("25.5")},
    "quiet": {date(2024, 1, 8), date(2024, 1, 17)},
    "at_end": AtEnd.SELL,
}


def configured() -> RunConfig:
    return run_config(
        account="ACC-EX102", currency="USD", cash=CASH, strategies={STRATEGY: CASH},
        cash_buffer=Decimal(0), limits=cash_account_limits(CASH, units=CASH, zone="UTC"),
        shorting=False, whole_units=False, commission=PerShareCommission(Decimal("0.01")),
        instruments=REGISTRY, fill_timing=FillTiming.NEXT_EVENT, fill_policy=ImmediateFill(),
        seed=102, start=START - 1.0,
    )  # fmt: skip


def started(given: Any, settings: Mapping[str, Any]) -> RuntimeState:
    return start_strategy(
        create_runtime(), STRATEGY, TrendSteps(settings), config=given,
        subscriptions={"bars"}, at=START - 1.0,
    )  # fmt: skip


def paused(given: Any, settings: Mapping[str, Any]) -> PausedReplay:
    replay = ReplayBacktest.run(
        configured(), DATA, started(given, settings), CONTEXTS,
        pause_when=lambda progress: progress.records_replayed == PAUSE_AFTER,
    )  # fmt: skip
    assert isinstance(replay, PausedReplay)
    return replay


def objects(strategy: BaseStrategy, classes: tuple[type, ...] = ()) -> RunObjects:
    """What a new process builds again; ``classes`` are those the settings are made of."""

    config = configured()
    built = RuntimeObjects(
        sizing_model=config.pipeline.sizing_model,
        simulator=config.pipeline.simulator,
        strategies={STRATEGY: strategy},
        instruments=REGISTRY,
        configuration_types={STRATEGY: classes},
    )
    return RunObjects(pipeline=built, fill_policy=config.fill_policy)


def given_plainly() -> None:
    try:
        serialize(capture(paused(SETTINGS, SETTINGS)))
    except SerializationError as refused:
        print(f"   with a set of dates among them the run cannot be saved:\n     {refused}")
    else:
        raise AssertionError("JSON has no set")

    listed = SETTINGS | {"quiet": tuple(sorted(SETTINGS["quiet"]))}
    text = serialize(capture(paused(listed, listed)))
    restored = restore(from_primitives(deserialize(text)), objects(TrendSteps(listed)), DATA)
    read = restored.run.pipeline.strategy.strategies[STRATEGY].config
    print("   with a tuple of them it can, and the file gives back:\n")
    for name, value in listed.items():
        print(f"     {name:<9} {value!r}\n     {'':<9} -> {read[name]!r}")
        assert read[name] != value
    day = listed["quiet"][0]
    print(f"\n   {day} is a quiet day: {day in listed['quiet']}, and by the file: ", end="")
    print(day in read["quiet"])
    assert day not in read["quiet"]


def finished_from(text: str) -> tuple[TypedConfiguration, str]:
    """Everything a process does that has the file, the code and the data, and no settings."""

    snapshot = from_primitives(deserialize(text))
    (record,) = snapshot.run.pipeline.strategy
    recorded = record.config
    assert isinstance(recorded, TypedConfiguration)
    settings = recorded.resolved((Averages, AtEnd))
    restored = restore(snapshot, objects(TrendSteps(settings.value), settings.classes), DATA)
    replay = ReplayBacktest.resume(restored, CONTEXTS)
    return settings, digest_run(replay.backtest).result_id


def given_typed() -> str:
    given = TypedConfiguration.of(SETTINGS)
    whole = ReplayBacktest.run(configured(), DATA, started(given, SETTINGS), CONTEXTS)
    text = serialize(capture(paused(given, SETTINGS)))
    print(f"   {len(whole.backtest.fills)} fills in the run that never stops")
    print(
        f"   another is saved after {PAUSE_AFTER} of {len(DATA.records)} records; its file says\n"
    )
    (record,) = deserialize(text)["run"]["pipeline"]["strategy"]
    for name, written in record["typed_config"]["value"]["dict"]:
        print(f"     {name:<9} {json.dumps(written)}")

    settings, result_id = finished_from(text)
    assert settings.value == SETTINGS and settings.value is not SETTINGS
    print(
        f"\n   a process with that file alone sees it needs {' and '.join(settings.names)}, reads"
    )
    print("   the settings, builds the strategy from them and finishes the run:")
    print(f"     {result_id}")
    assert result_id == digest_run(whole.backtest).result_id
    print("   which is the result id of the run that never stopped")
    return text


def refused(text: str) -> None:
    def shown(label: str, action: Any) -> None:
        try:
            action()
        except (StateDecodeError, StrategyConfigurationError) as refusal:
            print(f"   {label}:\n     {refusal}")
        else:
            raise AssertionError(label)

    snapshot = from_primitives(deserialize(text))
    shown(
        "the class of a setting, not supplied",
        lambda: restore(snapshot, objects(TrendSteps(SETTINGS), (Averages,)), DATA),
    )
    edited = text.replace('{"decimal":"25.5"}', '{"decimal":"25,5"}')
    assert edited != text
    shown("an edited file", lambda: from_primitives(deserialize(edited)))
    shown(
        "a setting that is a function",
        lambda: TypedConfiguration.of(SETTINGS | {"rank": lambda close: close}),
    )


def main() -> None:
    print("Example 102: a strategy's settings, kept with their types")
    print("Synthetic closes, hand-written; no claim about returns.\n")
    print("1. Given as they are")
    given_plainly()
    print("\n2. Given as a TypedConfiguration")
    text = given_typed()
    print("\n3. Refused")
    refused(text)


if __name__ == "__main__":
    main()
