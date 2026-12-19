"""RiskEngine.refresh is update_exposure, update_margin and mark in turn (v4.3, TD-112).

The pipeline refreshes its risk state from the marked book on every event and
every fill. Since M11 it does so in one transition rather than three, and the
transition must give the state the three give: the same exposure, margin and
figures, the same two events in the same order, minted from the same stream.
"""

from __future__ import annotations

from datetime import time
from decimal import Decimal

import pytest

from alphalab.common.ids import DeterministicIdSource, use_id_source
from alphalab.risk import (
    DailyLossLimit,
    DrawdownLimit,
    ExposureLimit,
    LeverageLimit,
    MarginLimit,
    OrderSizeLimit,
    PositionLimit,
    RiskEngine,
    RiskLimits,
)
from alphalab.risk.exposure import ExposureStatus
from alphalab.risk.margin import MarginStatus
from alphalab.risk.state import RiskState

DAY = 86_400.0
#: 2025-03-03 14:30 UTC, a Monday.
MONDAY = 1_741_012_200.0


def _exposure(gross: str, net: str) -> ExposureStatus:
    return ExposureStatus(gross_exposure=Decimal(gross), net_exposure=Decimal(net))


def _limits(daily: bool) -> RiskLimits:
    return RiskLimits(
        order_size=OrderSizeLimit(Decimal("1000"), Decimal("100000")),
        position=PositionLimit(Decimal("5000"), Decimal("500000")),
        exposure=ExposureLimit(Decimal("1000000"), Decimal("500000")),
        leverage=LeverageLimit(Decimal("2.0")),
        margin=MarginLimit(Decimal("0.80")),
        daily_loss=(
            DailyLossLimit(Decimal("500"), zone="America/New_York", day_start=time(17))
            if daily
            else None
        ),
        drawdown=DrawdownLimit(Decimal("0.10")),
    )


def _in_turn(
    state: RiskState,
    exposure: ExposureStatus,
    margin: MarginStatus,
    nav: Decimal,
    cash: Decimal,
    timestamp: float,
) -> RiskState:
    with_exposure = RiskEngine.update_exposure(state, exposure, timestamp)
    with_margin = RiskEngine.update_margin(with_exposure, margin, timestamp)
    return RiskEngine.mark(with_margin, nav=nav, cash=cash, timestamp=timestamp)


def _refreshed(
    state: RiskState,
    exposure: ExposureStatus,
    margin: MarginStatus,
    nav: Decimal,
    cash: Decimal,
    timestamp: float,
) -> RiskState:
    return RiskEngine.refresh(
        state, exposure=exposure, margin=margin, nav=nav, cash=cash, timestamp=timestamp
    )


#: Marks along a path: a first mark, the same day, a new trading day, a fall, a
#: rise past the high-water mark, and negative cash.
PATH = (
    (MONDAY, "10000.00", "4000.00", "6000.00", "6000.00"),
    (MONDAY + 600, "9800.00", "3900.00", "-3900.00", "5900.00"),
    (MONDAY + DAY, "9700.00", "0.00", "0.00", "9700.00"),
    (MONDAY + DAY + 3_600, "9100.50", "1200.25", "1200.25", "7900.25"),
    (MONDAY + 2 * DAY, "10500.00", "2000.00", "-500.00", "-12.00"),
)


@pytest.mark.parametrize("daily", [False, True])
def test_refresh_gives_the_state_the_three_give_in_turn(daily: bool) -> None:
    states: list[list[RiskState]] = []
    for step in (_in_turn, _refreshed):
        with use_id_source(DeterministicIdSource(41)):
            state = RiskEngine.reset(_limits(daily))
            seen = []
            for timestamp, nav, gross, net, cash in PATH:
                margin = MarginStatus(available_margin=Decimal(nav), margin_used=Decimal(gross))
                state = step(
                    state, _exposure(gross, net), margin, Decimal(nav), Decimal(cash), timestamp
                )
                seen.append(state)
        states.append(seen)

    in_turn, refreshed = states
    assert refreshed == in_turn
    for left, right in zip(refreshed, in_turn, strict=True):
        assert left.events.to_tuple() == right.events.to_tuple()
        assert [event.event_id for event in left.events] == [
            event.event_id for event in right.events
        ]
        assert left.trading_day == right.trading_day
        assert left.day_start_nav == right.day_start_nav
        assert str(left.daily_loss) == str(right.daily_loss)
        assert str(left.buying_power) == str(right.buying_power)
    final = refreshed[-1]
    assert [type(event).__name__ for event in final.events][:2] == [
        "ExposureUpdated",
        "MarginUpdated",
    ]
    if daily:
        assert final.trading_day is not None
        assert final.daily_loss >= 0
