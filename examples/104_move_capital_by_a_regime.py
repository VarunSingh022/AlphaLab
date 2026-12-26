"""
AlphaLab Examples
=================

Example 104 : Move Capital Between Strategies by a Published Regime

Difficulty : Intermediate

Estimated Time : 10 minutes

Prerequisites
-------------

✓ Example 58 (a multi-strategy portfolio)
✓ Example 60 (capital allocation before a run)

Topics
------

• Several strategies in one account, each sized against an amount of its own
• Naming the one strategy that may move those amounts while the run goes on (ADR-0096)
• What a published figure changes, from when it was known and not from when it was for
• What the move does to a member's position, and what it leaves alone
• The same book with its capital left where it started

What this shows
---------------

Two strategies each hold nine tenths of whatever capital they have: one in shares, one
in bonds. A third trades nothing. When a statistics office publishes whether output
grew, it gives the growing regime's capital to shares and the shrinking one's to bonds.

1. **It is asked first.** At every event the strategy that divides the capital answers
   before the others, so they trade on what it has just decided.
2. **It moves amounts, not positions.** Each member moves to its new amount at its own
   next decision. The allocation's log has every move, with what it replaced.
3. **It cannot lend.** The account's own capital and exposure limit are not its to change,
   and a strategy the budget does not name as its allocator is refused, on the record.

The prices and the figures are **synthetic**: shares are made to drift up while the figure
says growth and down while it does not, so that there is something to see. Nothing here
says that such a figure predicts returns.

Run

    python examples/104_move_capital_by_a_regime.py
"""

from __future__ import annotations

import random
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from alphalab.allocation import StrategyCapitalSet
from alphalab.alt_data import (
    ExternalObservation,
    ObservationSource,
    build_observation_set,
    delivery_schedule,
)
from alphalab.backtesting import BacktestEngine, BacktestResult, MarketDataset, RunSchedule
from alphalab.common.point_in_time import AvailabilityBasis, PointInTimeStamp, VisibilityRule
from alphalab.core.enums import AssetType
from alphalab.execution.commission import PerShareCommission
from alphalab.execution.policy import FillTiming, ImmediateFill
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry, register_instruments
from alphalab.lab import cash_account_limits, run_config, with_allocator
from alphalab.market.bar import Bar, TimeFrame
from alphalab.strategy import (
    BaseStrategy,
    CapitalRefused,
    Intent,
    IntentKind,
    Member,
    context_factory,
    create_runtime,
    start_ensemble,
)
from alphalab.strategy.context import DiscardingLogger, FixedClock

SHARES = InstrumentRecord("STOX", AssetType.EQUITY, "XSYN", "USD")
BONDS = InstrumentRecord("BNDS", AssetType.EQUITY, "XSYN", "USD")
REGISTRY = register_instruments(InstrumentRegistry(), (SHARES, BONDS))
OWNS = {"GROWTH": SHARES.asset_id, "SAFETY": BONDS.asset_id}
CASH = Decimal("100000.00")
DAY = 86_400.0
#: 1 March 2024, 21:00 UTC.
START = 1_709_326_800.0
DAYS = 80
CONTEXTS = context_factory(FixedClock(START), DiscardingLogger())

#: Under half the account between them, so that a move can be paid for on the day.
EVEN = {"GROWTH": Decimal(22_000), "SAFETY": Decimal(22_000)}
GROWING = {"GROWTH": Decimal(36_000), "SAFETY": Decimal(8_000)}
SHRINKING = {"GROWTH": Decimal(4_000), "SAFETY": Decimal(40_000)}

#: The day each figure is for, the day it was published, and whether output grew.
FIGURES = ((0, 9, True), (20, 31, False), (40, 52, True))


class HoldsNineTenths(BaseStrategy):
    """Holds nine tenths of its capital in its asset, whatever that capital is."""

    def __init__(self, name: str) -> None:
        self.name = name

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        asset, at, kind = OWNS[self.name], event.timestamp, IntentKind.TARGET_WEIGHT
        return (Intent(self.name, asset, Decimal("0.9"), timestamp=at, kind=kind),)


class FollowsTheRegime(BaseStrategy):
    """Divides the capital as the newest published figure says."""

    def on_observation(self, context: Any, event: Any) -> Iterable[Intent]:
        split = GROWING if event.record.value else SHRINKING
        return tuple(
            Intent("REGIME", member, split[member], timestamp=event.timestamp,
                   kind=IntentKind.CAPITAL)
            for member in split
        )  # fmt: skip


def bars() -> MarketDataset:
    """Shares that drift with the regime they are in, and bonds that hardly move."""

    draws, made = random.Random(104), []
    for asset, calm in ((SHARES.asset_id, 0.006), (BONDS.asset_id, 0.001)):
        price = 100.0
        for day in range(DAYS):
            regime = [grew for of, _, grew in FIGURES if of <= day][-1]
            drift = (0.003 if regime else -0.003) if asset == SHARES.asset_id else 0.0001
            opened = price
            price *= 1.0 + drift + calm * draws.gauss(0.0, 1.0)
            prices = [Decimal(f"{p:.2f}") for p in (opened, max(opened, price), min(opened, price))]
            close = Decimal(f"{price:.2f}")
            made.append(
                Bar(asset, START + day * DAY, prices[0], prices[1], prices[2], close,
                    Decimal(1_000_000), None, None, TimeFrame.D1)
            )  # fmt: skip
    return MarketDataset.of("regimes", sorted(made, key=lambda bar: bar.timestamp))


def published() -> RunSchedule:
    """Each figure delivered an hour after the close of the day it came out."""

    source = ObservationSource("statistics_office", None, None, None)
    figures = [
        ExternalObservation(
            "macro", "ANYLAND", "output_grew", Decimal(int(grew)), "flag",
            PointInTimeStamp(
                START + of * DAY, START + out * DAY + 3_600.0, AvailabilityBasis.DECLARED
            ),
            source, None, 1,
        )
        for of, out, grew in FIGURES
    ]  # fmt: skip
    deliveries = delivery_schedule(
        build_observation_set("output", figures, source), VisibilityRule.PUBLICATION
    )
    return RunSchedule.of(observations=deliveries)


def run(*, divided: bool) -> BacktestResult:
    """The book, with ``REGIME`` named as the strategy that divides its capital, or not."""

    config = run_config(
        account="ACC-104", currency="USD", cash=CASH, strategies=EVEN, cash_buffer=Decimal(0),
        limits=cash_account_limits(CASH, units=Decimal(10_000), zone="UTC"), shorting=False,
        whole_units=True, commission=PerShareCommission(Decimal("0.005")), instruments=REGISTRY,
        fill_timing=FillTiming.NEXT_OPEN, fill_policy=ImmediateFill(), seed=104,
        start=START - 1.0,
    )  # fmt: skip
    if divided:
        config = with_allocator(config, "REGIME")
    members = [
        *(Member(name, HoldsNineTenths(name), {}, frozenset({"slices"})) for name in OWNS),
        Member("REGIME", FollowsTheRegime(), {}, frozenset({"observations"})),
    ]
    state = start_ensemble(create_runtime(), members, at=START - 1.0)
    return BacktestEngine.run(config, bars(), state, CONTEXTS, schedule=published())


def held(result: BacktestResult, asset: str, day: int) -> int:
    signed = 0
    for fill in result.state.fills:
        if fill.asset_id == asset and fill.filled_at <= START + day * DAY:
            signed += int(fill.quantity) * (1 if fill.side.value == "buy" else -1)
    return signed


def main() -> None:
    divided = run(divided=True)
    closes = {
        (record.asset_id, round((record.timestamp - START) / DAY)): record.payload.close
        for record in bars().records
        if isinstance(record.payload, Bar)
    }

    print("What the allocator set, and when it knew")
    print("-" * 72)
    for event in divided.state.allocation.events:
        if isinstance(event, StrategyCapitalSet):
            day = (event.timestamp - START) / DAY
            print(
                f"  day {day:5.2f}  {event.strategy_id:7s} {event.previous:>9,} -> "
                f"{event.capital:>9,}   by {event.allocator}"
            )

    print("\nWhat the members held, in units and as a share of their capital")
    print("-" * 72)
    capital = dict(EVEN)
    moves = {out: GROWING if grew else SHRINKING for _, out, grew in FIGURES}
    for day in range(DAYS):
        capital = moves.get(day - 2, capital)
        if day in (1, 10, 11, 32, 33, 53, 54, DAYS - 1):
            told = []
            for name, asset in OWNS.items():
                units = held(divided, asset, day)
                # Decided at the close before, and filled at the open after it.
                share = units * closes[asset, day - 1] / capital[name]
                assert abs(share - Decimal("0.9")) < Decimal("0.03"), (day, name, share)
                told.append(f"{name} {units:4d} ({share:.3f} of {capital[name]:>6,})")
            print(f"  day {day:3d}   " + "   ".join(told))

    before, after = (held(divided, SHARES.asset_id, day) for day in (32, 33))
    print(f"\nThe figure for day 20 came out on day 31: {before} shares until then, {after} after")
    assert before > 250 > 50 > after

    print("\nThe same members with their capital left alone")
    print("-" * 72)
    still = run(divided=False)
    refused = [event for event in still.state.strategy.events if isinstance(event, CapitalRefused)]
    for name, result in (("moved", divided), ("left alone", still)):
        worth = result.state.portfolio.cash.balance("USD") + sum(
            position.quantity * closes[asset, DAYS - 1]
            for asset, position in result.state.portfolio.positions.items()
        )
        print(f"  {name:11s} ends at {worth:>12,.2f}, commissions paid")
    print(f"\n  With no allocator named, {len(refused)} instructions were refused. The first said:")
    print(f"  {refused[0].reason}")
    assert len(refused) == 2 * len(FIGURES)


if __name__ == "__main__":
    main()
