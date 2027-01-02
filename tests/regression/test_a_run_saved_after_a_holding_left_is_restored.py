"""A run saved after a holding left the account by no trade is read back (V45-F58).

A position a fill opened waits for the market to price it, and the account keeps its name until
then. Where the holding was gone first -- exchanged by its issuer, converted by its holder,
delisted -- the name stayed. The account saved then listed a mark for something it did not hold,
and could not be read: a run stopped there was lost. Found by experiment S45-10.

``tests/fixtures/saved/v4_4_0_mark_of_a_holding_gone.json`` is such a save: v4.4.0's own code wrote
it from :func:`_inputs`, stopped after seven records, and v4.4.0 could not read it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from alphalab.backtesting import RunSchedule
from alphalab.backtesting.replay_snapshot import capture, from_primitives
from alphalab.backtesting.schedule import ScheduledExchange
from alphalab.execution.policy import FillTiming
from alphalab.instrument.conversion import ConversionComponent, ConversionTerms
from alphalab.lifecycle import digest_run
from alphalab.persistence import deserialize, serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.portfolio.corporate_actions import ExchangeLeg, HoldingExchange
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import DAY, SID, T0, bars, family, through_every_driver
from tests.integration.harness import equity
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
SAVED = (
    Path(__file__).resolve().parents[1]
    / "fixtures" / "saved" / "v4_4_0_mark_of_a_holding_gone.json"
)  # fmt: skip
NEW, OTHER = equity("NEW"), equity("OTHER")
TERMS = ConversionTerms((ConversionComponent(NEW.asset_id, D(2)),))
OLD = equity("OLD")


class _Buys(BaseStrategy):
    """Buys a hundred of the old one, and converts them as they come where it is told to."""

    def __init__(self, converts: bool) -> None:
        self.converts, self.seen = converts, 0

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> int:
        return self.seen

    def restore_state(self, payload: Any, version: int) -> None:
        self.seen = payload

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.bar.asset_id != OLD.asset_id:
            return ()
        self.seen += 1
        now = event.bar.timestamp
        return (Intent(SID, OLD.asset_id, D(100), timestamp=now),) if self.seen == 2 else ()

    def on_fill(self, context: Any, event: Any) -> Iterable[Intent]:
        if not self.converts or event.instrument != OLD.asset_id:
            return ()
        now = event.timestamp
        return (Intent(SID, OLD.asset_id, D(100), kind=IntentKind.CONVERT, timestamp=now),)


#: Just after the bar whose close filled the purchase, and before the next one prices it.
SOON = T0 + DAY + 60
LEAVES: Mapping[str, HoldingExchange | None] = {
    "converted": None,
    "exchanged for shares": HoldingExchange(OLD.asset_id, (ExchangeLeg(NEW.asset_id, D(2), D(1)),)),
    "paid for in cash": HoldingExchange(OLD.asset_id, cash_per_unit=D(120), cash_currency="USD"),
}


def _inputs(leaves: HoldingExchange | None) -> Inputs:
    data = [
        bar
        # The old one's bar is the last of each instant: nothing prices it between its fill and
        # what takes it away.
        for record, price in ((NEW, 50.0), (OTHER, 10.0), (OLD, 100.0))
        for bar in bars(record.asset_id, [price] * 6)
    ]
    schedule = RunSchedule.of(exchanges=[ScheduledExchange(leaves, SOON)] if leaves else [])
    return family(
        [replace(OLD, conversion=None if leaves else TERMS), NEW, OTHER], data,
        lambda: _Buys(leaves is None), schedule=schedule, subscriptions=("bars", "fills"),
        timing=FillTiming.SAME_EVENT,
    )  # fmt: skip


@pytest.mark.parametrize("leaves", LEAVES.values(), ids=list(LEAVES))
def test_wherever_it_is_saved_it_goes_on_to_the_same_end(leaves: HoldingExchange | None) -> None:
    inputs = _inputs(leaves)
    run = through_every_driver(inputs)
    assert OLD.asset_id not in run.pipeline.portfolio.positions
    whole = digest_run(inputs.uninterrupted()).result_id
    for place in range(len(inputs.dataset.records)):
        paused = inputs.paused(place)
        held = paused.run.pipeline.portfolio
        assert set(held.pending_marks) <= set(held.positions)
        resumed = inputs.resumed(from_primitives(deserialize(serialize(capture(paused)))))
        assert digest_run(resumed).result_id == whole


def test_what_v4_4_saved_and_could_not_read_is_read() -> None:
    """Its run goes on to the end it has when it is never stopped."""

    text = SAVED.read_text(encoding="utf-8")
    portfolio = deserialize(text)["run"]["pipeline"]["portfolio"]
    held = {position["asset_id"] for position in portfolio["positions"]}
    assert portfolio["pending_marks"] == [OLD.asset_id] and OLD.asset_id not in held
    inputs = _inputs(LEAVES["paid for in cash"])
    resumed = inputs.resumed(from_primitives(deserialize(text)))
    assert digest_run(resumed).result_id == digest_run(inputs.uninterrupted()).result_id


def test_marks_out_of_order_or_twice_are_still_refused() -> None:
    payload = deserialize(SAVED.read_text(encoding="utf-8"))
    portfolio = payload["run"]["pipeline"]["portfolio"]
    for marks in (["b", "a"], ["a", "a"]):
        portfolio["pending_marks"] = marks
        with pytest.raises(StateDecodeError, match="each once and sorted"):
            from_primitives(payload)
