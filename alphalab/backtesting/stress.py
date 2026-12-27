"""A stress scenario applied to a backtest's inputs: its dataset and its schedule (v4.3, ADR-0078).

:func:`stressed` takes a dataset, a schedule and a
:class:`~alphalab.scenario.paths.StressScenario`, and returns the dataset and
schedule its stresses describe, leaving both inputs as they were. A strategy run
over the result meets the stressed path as it would any other: nothing in the
run knows a stress was applied.

How each stress reads the records
---------------------------------
A record's price is a bar's close, a quote's mid and a tick's price.

* A **gap** multiplies every price field of the asset's records from its
  instant on -- a bar's open, high, low and close alike, a quote's bid and ask.
* A **drought** widens a quote's spread around its mid by its multiple and keeps
  a fraction of its sizes; a bar keeps that fraction of its volume and a tick of
  its quantity. Prices of bars and ticks are unchanged.
* A **correlation break** reads each asset's returns, record to record, within
  its window, reorders them by the asset's own seeded permutation, and rebuilds
  its prices from the price before the window. Every record of the asset after
  the window is scaled by the rebuilt end over the base's, so the path goes on
  from where the window left it rather than jumping back. A record whose price
  has no earlier record to return from keeps its price.

A **rate shock** and a **distribution cut** read the schedule instead: the pair's
exchange rates, with every rate of its forward curves (v4.4, ADR-0084), and the
asset's distributions.

Every stressed decimal is quantized to its field's own decimal places, half to
even, so a price stays on its grid. Every random draw is ``random.Random``'s,
which gives the same sequence on every host.

The stressed dataset is ``<base id>+<scenario id's first 12 hex>``, its records
renumbered from it. The stressed schedule's entries keep their instants, places
and identities, so it orders as the base does; its binding is its own.
"""

from __future__ import annotations

import random
from dataclasses import replace
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import Any

from alphalab.backtesting.dataset import MarketDataset, MarketInput
from alphalab.backtesting.exceptions import BacktestError
from alphalab.backtesting.schedule import RunSchedule, ScheduleEntry, ScheduleKind
from alphalab.common.arithmetic import STARTING_CONTEXT
from alphalab.market.bar import Bar
from alphalab.market.quote import Quote
from alphalab.market.tick import Tick
from alphalab.scenario.paths import (
    CorrelationBreak,
    DistributionCut,
    LiquidityDrought,
    PriceGap,
    RateShock,
    StressScenario,
)

__all__ = ["StressError", "stressed"]


class StressError(BacktestError):
    """Raised when a stress cannot be applied to the inputs it is given."""


def _on_grid(value: Decimal, like: Decimal) -> Decimal:
    """``value`` to ``like``'s decimal places, half to even."""

    return value.quantize(Decimal(1).scaleb(like.as_tuple().exponent), ROUND_HALF_EVEN)  # type: ignore[arg-type]


def _price(payload: MarketInput) -> Decimal:
    if isinstance(payload, Bar):
        return payload.close
    if isinstance(payload, Quote):
        return (payload.bid + payload.ask) / 2
    if isinstance(payload, Tick):
        return payload.price
    raise StressError(f"A stress reads bars, quotes and ticks, not {type(payload).__name__}.")


def _scaled(payload: MarketInput, factor: Decimal) -> MarketInput:
    """Every price field of ``payload`` multiplied by ``factor``, each on its own grid."""

    if isinstance(payload, Bar):
        return replace(
            payload,
            open=_on_grid(payload.open * factor, payload.open),
            high=_on_grid(payload.high * factor, payload.high),
            low=_on_grid(payload.low * factor, payload.low),
            close=_on_grid(payload.close * factor, payload.close),
        )
    if isinstance(payload, Quote):
        return replace(
            payload,
            bid=_on_grid(payload.bid * factor, payload.bid),
            ask=_on_grid(payload.ask * factor, payload.ask),
        )
    if isinstance(payload, Tick):
        return replace(payload, price=_on_grid(payload.price * factor, payload.price))
    raise StressError(f"A stress reads bars, quotes and ticks, not {type(payload).__name__}.")


def _gap(payloads: list[MarketInput], stress: PriceGap) -> list[MarketInput]:
    factor = Decimal(1) + stress.move
    return [
        _scaled(p, factor) if p.asset_id == stress.asset_id and p.timestamp >= stress.at else p
        for p in payloads
    ]


def _dried(payload: MarketInput, stress: LiquidityDrought) -> MarketInput:
    if isinstance(payload, Quote):
        mid = (payload.bid + payload.ask) / 2
        half = (payload.ask - payload.bid) / 2 * stress.spread
        return replace(
            payload,
            bid=_on_grid(mid - half, payload.bid),
            ask=_on_grid(mid + half, payload.ask),
            bid_size=_on_grid(payload.bid_size * stress.depth, payload.bid_size),
            ask_size=_on_grid(payload.ask_size * stress.depth, payload.ask_size),
        )
    if isinstance(payload, Bar):
        return replace(payload, volume=_on_grid(payload.volume * stress.depth, payload.volume))
    if isinstance(payload, Tick):
        return replace(
            payload, quantity=_on_grid(payload.quantity * stress.depth, payload.quantity)
        )
    raise StressError(f"A stress reads bars, quotes and ticks, not {type(payload).__name__}.")


def _drought(payloads: list[MarketInput], stress: LiquidityDrought) -> list[MarketInput]:
    return [
        _dried(p, stress)
        if p.asset_id == stress.asset_id and stress.start <= p.timestamp <= stress.end
        else p
        for p in payloads
    ]


def _break(payloads: list[MarketInput], stress: CorrelationBreak) -> list[MarketInput]:
    draws = random.Random(stress.seed)
    result = list(payloads)
    for asset in stress.assets:
        order = random.Random(draws.getrandbits(64))
        positions = [i for i, p in enumerate(payloads) if p.asset_id == asset]
        if not positions:
            raise StressError(f"No record of the dataset is about {asset}, which the break names.")
        prices = [_price(payloads[i]) for i in positions]
        if any(price <= 0 for price in prices):
            raise StressError(f"A correlation break reads returns, and {asset} has a price <= 0.")
        inside = [
            k
            for k, i in enumerate(positions)
            if k > 0 and stress.start <= payloads[i].timestamp <= stress.end
        ]
        if not inside:
            continue
        ratios = [prices[k] / prices[k - 1] for k in inside]
        order.shuffle(ratios)
        rebuilt = prices[inside[0] - 1]
        for k, ratio in zip(inside, ratios, strict=True):
            rebuilt = rebuilt * ratio
            result[positions[k]] = _scaled(payloads[positions[k]], rebuilt / prices[k])
        after = rebuilt / prices[inside[-1]]
        for k in range(inside[-1] + 1, len(positions)):
            result[positions[k]] = _scaled(payloads[positions[k]], after)
    return result


def _schedule(schedule: RunSchedule, stress: RateShock | DistributionCut) -> RunSchedule:
    entries: list[ScheduleEntry] = []
    for entry in schedule.entries:
        item: Any = entry.item
        if (
            isinstance(stress, RateShock)
            and entry.kind is ScheduleKind.RATE
            and (item.base, item.quote) == (stress.base, stress.quote)
            and stress.start <= item.as_of <= stress.end
        ):
            entry = replace(entry, item=replace(item, rate=item.rate * (Decimal(1) + stress.move)))
        elif (
            isinstance(stress, RateShock)
            and entry.kind is ScheduleKind.FORWARDS
            and item.pair == (stress.base, stress.quote)
            and stress.start <= item.as_of <= stress.end
        ):
            # The pair's forwards move with its spot, by the same factor, so the
            # interest differential between them stays as quoted (ADR-0084).
            points = tuple(
                replace(point, rate=point.rate * (Decimal(1) + stress.move))
                for point in item.points
            )
            entry = replace(entry, item=replace(item, points=points))
        elif (
            isinstance(stress, DistributionCut)
            and entry.kind is ScheduleKind.DISTRIBUTION
            and item.asset_id == stress.asset_id
            and stress.start <= item.at <= stress.end
        ):
            cut = _on_grid(item.per_unit * stress.scale, item.per_unit)
            entry = replace(entry, item=replace(item, per_unit=cut))
        entries.append(entry)
    return replace(schedule, entries=tuple(entries))


def stressed(
    dataset: MarketDataset, schedule: RunSchedule, scenario: StressScenario
) -> tuple[MarketDataset, RunSchedule]:
    """The dataset and schedule ``scenario``'s stresses describe; the inputs are left as they were.

    One dataset of one name, wherever it is made: the name is of the dataset stressed and of
    the scenario, so neither the prices nor the rates follow the caller's decimal context
    (v4.4, V44-F69).

    Raises:
        StressError: If a stress names an asset no record is about, a
            correlation break meets a price at or below zero, or a record is
            not a bar, quote or tick.
    """

    if not isinstance(scenario, StressScenario):
        raise StressError(f"A stress is applied by a StressScenario, got {scenario!r}.")
    with localcontext(STARTING_CONTEXT):
        return _stressed(dataset, schedule, scenario)


def _stressed(
    dataset: MarketDataset, schedule: RunSchedule, scenario: StressScenario
) -> tuple[MarketDataset, RunSchedule]:
    payloads: list[MarketInput] = [record.payload for record in dataset.records]
    assets = {payload.asset_id for payload in payloads}
    moved = False
    for stress in scenario.stresses:
        if isinstance(stress, PriceGap | LiquidityDrought) and stress.asset_id not in assets:
            raise StressError(f"No record of the dataset is about {stress.asset_id}.")
        if isinstance(stress, PriceGap):
            payloads, moved = _gap(payloads, stress), True
        elif isinstance(stress, LiquidityDrought):
            payloads, moved = _drought(payloads, stress), True
        elif isinstance(stress, CorrelationBreak):
            payloads, moved = _break(payloads, stress), True
        else:
            schedule = _schedule(schedule, stress)
    if not moved:
        return dataset, schedule
    return MarketDataset.of(f"{dataset.dataset_id}+{scenario.scenario_id[:12]}", payloads), schedule
