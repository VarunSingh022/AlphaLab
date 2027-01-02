"""Two strategies' schedules are one run's (V45-F88, ADR-0137).

A schedule was made of its parts or not at all, so two strategies that each came with what they
need told of could share an account only if somebody took both apart. Found by the strategies of
the experiments, put together.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pytest

from alphalab.backtesting.schedule import (
    EMPTY_SCHEDULE,
    Funding,
    RunSchedule,
    ScheduledDistribution,
    ScheduleValidationError,
)
from alphalab.portfolio.fx import FxRate
from alphalab.strategy.events import TimerEvent

D = Decimal
YEN = FxRate("JPY", "USD", D("0.0067"), 100.0, "test")
EURO = FxRate("EUR", "USD", D("1.08"), 100.0, "test")
DIVIDEND = ScheduledDistribution("ACME", D("0.5"), "USD", 200.0)
WAKES = TimerEvent("T-1", 150.0, "look", "once")


def test_what_two_state_alike_happens_once() -> None:
    one = RunSchedule.of(rates=[YEN], distributions=[DIVIDEND])
    other = RunSchedule.of(rates=[YEN, EURO], distributions=[DIVIDEND], timers=[WAKES])
    whole = RunSchedule.of(rates=[YEN, EURO], distributions=[DIVIDEND], timers=[WAKES])
    for both in (one.with_schedule(other), other.with_schedule(one), one.with_schedule(other, one)):
        assert both == whole and both.digest == whole.digest
    assert one.with_schedule() == one.with_schedule(EMPTY_SCHEDULE) == one


@pytest.mark.parametrize(
    ("other", "what"),
    [
        (RunSchedule.of(rates=[replace(YEN, rate=D("0.0068"))]), "rate of 'JPY/USD' at 100.0"),
        (RunSchedule.of(distributions=[replace(DIVIDEND, per_unit=D(1))]), "distribution of"),
    ],
)
def test_what_two_state_otherwise_is_refused(other: RunSchedule, what: str) -> None:
    one = RunSchedule.of(rates=[YEN], distributions=[DIVIDEND])
    with pytest.raises(ScheduleValidationError, match=f"{what}.*not alike"):
        one.with_schedule(other)


def test_one_run_holds_its_rates_to_one_age() -> None:
    day, week = 86_400.0, 604_800.0
    one = RunSchedule.of(rates=[YEN], rate_max_age_seconds=day)
    assert one.with_schedule(RunSchedule.of(rates=[EURO])).rate_max_age_seconds == day
    assert RunSchedule.of(rates=[EURO]).with_schedule(one).rate_max_age_seconds == day
    with pytest.raises(ScheduleValidationError, match="one run has one tolerance"):
        one.with_schedule(RunSchedule.of(rates=[EURO], rate_max_age_seconds=week))
    with pytest.raises(ScheduleValidationError, match="A schedule joins a schedule"):
        one.with_schedule("another")  # type: ignore[arg-type]


def test_fundings_of_one_size_are_two_strategies_or_one() -> None:
    """One deposit stated by both is one deposit, as one rate is one rate."""

    paid = RunSchedule.of(fundings=[Funding(D(1000), "EUR", 50.0)])
    assert len(paid.with_schedule(paid)) == 1
