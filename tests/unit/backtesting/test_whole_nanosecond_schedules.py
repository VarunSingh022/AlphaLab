"""A schedule among records that count whole nanoseconds (v4.4, ADR-0092)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from alphalab.backtesting.dataset import MarketDataset
from alphalab.backtesting.engine import BacktestEngine
from alphalab.backtesting.replay import ReplayBacktest
from alphalab.backtesting.schedule import (
    EMPTY_SCHEDULE,
    RunSchedule,
    ScheduledCashFlow,
    ScheduledSplit,
    ScheduleValidationError,
    require_one_clock,
)
from alphalab.common.exceptions import AlphaLabValidationError
from alphalab.common.instant import Instant
from alphalab.portfolio.corporate_actions import CashFlow, CashFlowKind, Split
from tests.integration.harness import (
    ScriptedStrategy,
    backtest_config,
    context_factory,
    running_strategy_state,
    sized_quote,
)

EPOCH = 1_766_710_000
AT = Instant.of(seconds=EPOCH, nanoseconds=123_456_789)
ROUNDED = float(AT)
ASSET = "3b7e0f3c-6f0a-4c4e-9f43-5a3c4a7c2b10"


def _flow(at: float, reference: str = "") -> ScheduledCashFlow:
    flow = CashFlow(CashFlowKind.FEE, Decimal("-1"), "USD", reference=reference)
    return ScheduledCashFlow(flow, at)


def test_an_entry_is_kept_in_the_form_it_was_given() -> None:
    schedule = RunSchedule.of(
        cash_flows=[_flow(AT, "a"), _flow(EPOCH, "b"), _flow(EPOCH + 0.5, "c")]
    )
    assert [(type(entry.at), entry.at) for entry in schedule.entries] == [
        (float, float(EPOCH)),
        (Instant, AT),
        (float, EPOCH + 0.5),
    ]


def test_entries_a_nanosecond_apart_are_applied_in_their_order() -> None:
    later = Instant(nanoseconds=AT.nanoseconds + 1)
    assert float(later) == float(AT)
    # Named so that their identities would order them the other way.
    schedule = RunSchedule.of(cash_flows=[_flow(later, "a"), _flow(AT, "b")])
    assert [entry.at for entry in schedule.entries] == [AT, later]


def test_one_input_is_not_given_twice_in_two_forms() -> None:
    """A moment is one however it is held, and so is what happens at it."""

    split = Split(ASSET, Decimal(2))
    given = [ScheduledSplit(split, float(EPOCH)), ScheduledSplit(split, Instant.of(seconds=EPOCH))]
    with pytest.raises(ScheduleValidationError, match="cannot be applied twice"):
        RunSchedule.of(splits=given)


def test_a_schedule_is_named_by_its_instants_as_they_are_stated() -> None:
    stated = RunSchedule.of(cash_flows=[_flow(float(EPOCH))])
    counted = RunSchedule.of(cash_flows=[_flow(Instant.of(seconds=EPOCH))])
    assert stated.digest != counted.digest
    assert stated.digest == RunSchedule.of(cash_flows=[_flow(float(EPOCH))]).digest


@pytest.mark.parametrize(
    ("entry", "record", "refusal"),
    [
        (AT, ROUNDED, "A record is at"),
        (ROUNDED, AT, "The schedule's cash_flow is at"),
        (Instant.of(seconds=EPOCH), EPOCH + 0.1, "A record is at"),
    ],
)
def test_a_rounded_float_on_either_side_has_no_place(
    entry: float, record: float, refusal: str
) -> None:
    schedule = RunSchedule.of(cash_flows=[_flow(entry)])
    with pytest.raises(ScheduleValidationError, match=refusal):
        require_one_clock(schedule, [float(EPOCH), record])


def test_what_names_a_moment_exactly_has_one_whichever_form_it_is_in() -> None:
    for entry, record in ((AT, float(EPOCH)), (EPOCH + 0.5, AT), (ROUNDED, 0.1), (AT, AT)):
        require_one_clock(RunSchedule.of(cash_flows=[_flow(entry)]), [record])
    require_one_clock(EMPTY_SCHEDULE, [AT, ROUNDED])  # Records alone are the dataset's to order.


def test_a_run_and_a_replay_are_refused_before_their_first_record() -> None:
    quotes = [sized_quote(ASSET, at, Decimal(100), Decimal(10)) for at in (AT, EPOCH + 1.0)]
    dataset = MarketDataset.of("D", quotes)
    heard: list[float] = []
    for run in (BacktestEngine.run, ReplayBacktest.run):
        strategy = ScriptedStrategy("S", ASSET, {})
        state = running_strategy_state("S", strategy)
        with pytest.raises(ScheduleValidationError, match="The schedule's cash_flow is at"):
            run(
                backtest_config("S"),
                dataset,
                state,
                lambda *given: heard.append(1.0) or context_factory(*given),  # type: ignore[func-returns-value]
                schedule=RunSchedule.of(cash_flows=[_flow(EPOCH + 0.3)]),
            )
    assert heard == []


def test_the_refusal_says_how_to_state_the_moment() -> None:
    schedule = RunSchedule.of(cash_flows=[_flow(ROUNDED)])
    with pytest.raises(ScheduleValidationError) as info:
        require_one_clock(schedule, [AT])
    assert repr(ROUNDED) in str(info.value)
    assert "Instant.recorded(..., resolution=...) or Instant.nearest" in str(info.value)
    with pytest.raises(AlphaLabValidationError):
        Instant.recorded(ROUNDED, resolution=1)
    require_one_clock(RunSchedule.of(cash_flows=[_flow(Instant.nearest(ROUNDED))]), [AT])
