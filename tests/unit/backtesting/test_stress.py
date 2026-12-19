"""A stress scenario applied to a backtest's dataset and schedule (v4.3, ADR-0078).

Held here: each stress does what its declaration says to the records it names
and nothing to the rest; prices stay on their grids; a correlation break keeps
each asset's moves, reorders them, and goes on from where its window left the
path; schedule shocks touch only their pair or asset within their window; the
same scenario gives the same bytes; and the inputs are never changed.
"""

from __future__ import annotations

import itertools
import math
import statistics
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import MarketDataset
from alphalab.backtesting.schedule import RunSchedule, ScheduledDistribution
from alphalab.backtesting.stress import StressError, stressed
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.quote import Quote
from alphalab.market.tick import Tick
from alphalab.portfolio.fx import FxRate
from alphalab.scenario import (
    CorrelationBreak,
    DistributionCut,
    LiquidityDrought,
    PriceGap,
    RateShock,
    StressScenario,
)

D = Decimal
EMPTY = RunSchedule.of()


def _bar(asset: str, at: float, close: str) -> Bar:
    c = D(close)
    return Bar(asset, at, c, c + D("1.00"), c - D("1.00"), c, D("1000"), None, None, TimeFrame.D1)


def _quote(asset: str, at: float, bid: str, ask: str) -> Quote:
    return Quote(asset, at, D(bid), D(ask), D("200"), D("300"), "X", "USD")


def _dataset(*payloads: Any) -> MarketDataset:
    return MarketDataset.of("base", sorted(payloads, key=lambda p: (p.timestamp, p.asset_id)))


def _closes(dataset: MarketDataset, asset: str) -> list[Decimal]:
    out = []
    for record in dataset.records:
        payload = record.payload
        if payload.asset_id != asset:
            continue
        if isinstance(payload, Bar):
            out.append(payload.close)
        elif isinstance(payload, Quote):
            out.append((payload.bid + payload.ask) / 2)
    return out


def test_a_gap_moves_every_price_of_its_asset_from_its_instant_on_each_on_its_grid() -> None:
    base = _dataset(
        *(_bar("A", float(t), f"{100 + t}.25") for t in range(1, 7)),
        *(_quote("B", t + 0.5, f"{50 + t}.00", f"{50 + t}.10") for t in range(1, 7)),
        Tick("A", 3.75, D("103.333"), D("10"), "T1", "X", "USD"),
    )
    data, schedule = stressed(base, EMPTY, StressScenario("gap", (PriceGap("A", 4.0, D("-0.2")),)))
    assert schedule is EMPTY and data.dataset_id.startswith("base+")
    moved = [r.payload for r in data.records if r.payload.asset_id == "A"]
    kept = [r.payload for r in base.records if r.payload.asset_id == "A"]
    for after, before in zip(moved, kept, strict=True):
        if before.timestamp < 4.0:
            assert after == before
        else:
            assert isinstance(after, Bar) and isinstance(before, Bar)
            assert after.close == (before.close * D("0.8")).quantize(D("0.01"))
            assert after.high == (before.high * D("0.8")).quantize(D("0.01"))
    assert [r.payload for r in data.records if r.payload.asset_id == "B"] == [
        r.payload for r in base.records if r.payload.asset_id == "B"
    ]
    tick = next(r.payload for r in data.records if isinstance(r.payload, Tick))
    assert tick.price == D("103.333"), "the tick is before the gap"


def test_a_drought_widens_a_quoted_spread_around_its_mid_and_shrinks_depth_within_its_window() -> (
    None
):
    base = _dataset(*(_quote("B", float(t), f"{50 + t}.00", f"{50 + t}.10") for t in range(1, 7)))
    drought = LiquidityDrought("B", 2.0, 4.0, D("5"), D("0.25"))
    data, _ = stressed(base, EMPTY, StressScenario("drought", (drought,)))
    for after, before in zip(data.records, base.records, strict=True):
        a, b = after.payload, before.payload
        assert isinstance(a, Quote) and isinstance(b, Quote)
        assert a.bid + a.ask == b.bid + b.ask, "the mid is kept"
        if 2.0 <= b.timestamp <= 4.0:
            assert a.ask - a.bid == (b.ask - b.bid) * 5
            assert (a.bid_size, a.ask_size) == (D("50"), D("75"))
        else:
            assert a == b


def test_a_drought_keeps_a_fraction_of_a_bars_volume_and_a_ticks_quantity() -> None:
    base = _dataset(_bar("A", 1.0, "100.00"), Tick("A", 1.5, D("100.50"), D("40"), "T", "X", "USD"))
    data, _ = stressed(
        base, EMPTY, StressScenario("dry", (LiquidityDrought("A", 0.0, 2.0, D("1"), D("0.1")),))
    )
    bar, tick = (r.payload for r in data.records)
    assert isinstance(bar, Bar) and bar.volume == D("100") and bar.close == D("100.00")
    assert isinstance(tick, Tick) and tick.quantity == D("4") and tick.price == D("100.50")


def _together(count: int) -> MarketDataset:
    """Two assets whose prices move identically: a correlation of one."""

    payloads = []
    price = D("100.00")
    for index in range(count):
        price = (price * (D(1) + D(((index * 7) % 11) - 5) / 200)).quantize(D("0.01"))
        payloads.append(_bar("A", float(index), str(price)))
        payloads.append(_bar("B", float(index), str(price)))
    return _dataset(*payloads)


def _returns(prices: list[Decimal]) -> list[float]:
    return [float(b / a) - 1.0 for a, b in itertools.pairwise(prices)]


def test_a_correlation_break_reorders_each_assets_moves_and_breaks_their_alignment() -> None:
    base = _together(80)
    brk = StressScenario("break", (CorrelationBreak(("A", "B"), 20.0, 59.0, 7),))
    data, _ = stressed(base, EMPTY, brk)
    for asset in ("A", "B"):
        before, after = _closes(base, asset), _closes(data, asset)
        assert after[:20] == before[:20], "nothing before the window moves"
        kept, moved = _returns(before)[19:59], _returns(after)[19:59]
        assert moved != kept
        assert sorted(moved) == pytest.approx(sorted(kept), abs=2e-4), "each move is kept"
        assert _returns(after)[60:] == pytest.approx(_returns(before)[60:], abs=2e-4)
        assert float(after[-1]) == pytest.approx(float(before[-1]), rel=1e-3), (
            "goes on from its end"
        )
    a, b = _returns(_closes(data, "A"))[19:59], _returns(_closes(data, "B"))[19:59]
    assert statistics.correlation(a, b) < 0.5
    assert stressed(base, EMPTY, brk)[0] == data
    other = StressScenario("break", (CorrelationBreak(("A", "B"), 20.0, 59.0, 8),))
    assert stressed(base, EMPTY, other)[0] != data


def test_a_stressed_price_on_a_half_is_rounded_to_even() -> None:
    base = _dataset(_bar("A", 1.0, "100.25"), _bar("A", 2.0, "100.45"))
    data, _ = stressed(base, EMPTY, StressScenario("tie", (PriceGap("A", 0.0, D("-0.1")),)))
    first, second = (record.payload for record in data.records)
    assert isinstance(first, Bar) and isinstance(second, Bar)
    # 90.225, 91.125 and 89.325; then 90.405: each a half, each to its even neighbour.
    assert (first.close, first.high, first.low) == (D("90.22"), D("91.12"), D("89.32"))
    assert second.close == D("90.40")


def test_a_break_opening_at_an_assets_first_record_anchors_its_path_there() -> None:
    base = _together(30)
    brk = StressScenario("break", (CorrelationBreak(("A", "B"), 0.0, 29.0, 3),))
    data, _ = stressed(base, EMPTY, brk)
    for asset in ("A", "B"):
        before, after = _closes(base, asset), _closes(data, asset)
        assert after[0] == before[0], "the first record anchors the path"
        assert after != before
        assert sorted(_returns(after)) == pytest.approx(sorted(_returns(before)), abs=2e-4)
        assert after[-1] == before[-1]


def test_schedule_shocks_touch_their_pair_or_asset_within_their_window_alone() -> None:
    schedule = RunSchedule.of(
        rates=[
            FxRate("EUR", "USD", D("1.10"), 5.0, "x"),
            FxRate("EUR", "USD", D("1.20"), 15.0, "x"),
            FxRate("GBP", "USD", D("1.30"), 5.0, "x"),
        ],
        distributions=[
            ScheduledDistribution("A", D("0.50"), "USD", 6.0),
            ScheduledDistribution("B", D("0.40"), "USD", 6.0),
        ],
    )
    scenario = StressScenario(
        "schedule",
        (RateShock("EUR", "USD", 0.0, 10.0, D("-0.15")), DistributionCut("A", 0.0, 10.0, D("0.5"))),
    )
    base = _dataset(_bar("A", 1.0, "100.00"))
    data, shocked = stressed(base, schedule, scenario)
    assert data is base

    def value(entry: Any) -> Decimal:
        held: Decimal = entry.item.rate if entry.kind.value == "rate" else entry.item.per_unit
        return held

    def identity(asset: str) -> str:
        return next(
            e.identity for e in schedule.entries if getattr(e.item, "asset_id", "") == asset
        )

    held = {(e.kind.value, e.identity, e.at): value(e) for e in shocked.entries}
    assert held == {
        ("rate", "EUR/USD", 5.0): D("0.9350"),
        ("rate", "EUR/USD", 15.0): D("1.20"),
        ("rate", "GBP/USD", 5.0): D("1.30"),
        ("distribution", identity("A"), 6.0): D("0.25"),
        ("distribution", identity("B"), 6.0): D("0.40"),
    }
    assert [e.at for e in shocked.entries] == [e.at for e in schedule.entries]
    assert shocked.binding != schedule.binding


def test_the_inputs_are_never_changed_and_what_cannot_be_applied_is_refused() -> None:
    base = _together(10)
    records = base.records
    stressed(base, EMPTY, StressScenario("gap", (PriceGap("A", 3.0, D("0.5")),)))
    assert base.records == records
    with pytest.raises(StressError, match="No record"):
        stressed(base, EMPTY, StressScenario("x", (PriceGap("Z", 3.0, D("0.1")),)))
    with pytest.raises(StressError, match="No record"):
        stressed(base, EMPTY, StressScenario("x", (CorrelationBreak(("A", "Z"), 1.0, 5.0, 1),)))
    with pytest.raises(StressError, match="StressScenario"):
        stressed(base, EMPTY, "gap")  # type: ignore[arg-type]
    zero = _dataset(
        _bar("A", 1.0, "1.00"), _quote("A", 2.0, "-1.00", "1.00"), _bar("B", 1.0, "5.00")
    )
    with pytest.raises(StressError, match="<= 0"):
        stressed(zero, EMPTY, StressScenario("x", (CorrelationBreak(("A", "B"), 0.0, 5.0, 1),)))
    first = base.records[0].payload
    assert isinstance(first, Bar) and math.isfinite(float(first.close))
