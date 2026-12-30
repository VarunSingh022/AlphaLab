"""An order nobody will place is no reason to refuse the others (V45-F47).

A run settles the currencies it says it does, and drops a request for an instrument of any other,
naming the currency. The budget was asked first, and counted the request at its price: a thousand
shares at 2,400 yen came to 2,400,000 dollars, and every order of the batch was refused for it, the
run saying only that the budget was exceeded. Found writing example 113.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from alphalab.allocation.events import AllocationCompleted, BudgetExceeded
from alphalab.backtesting import BacktestEngine, BacktestResult
from alphalab.instrument.record import InstrumentRecord
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, bars, family, through_every_driver
from tests.integration.harness import equity

D = Decimal
HERE = equity("HERE")
YEN = InstrumentRecord("YEN", HERE.asset_type, "XTKS", "JPY")


#: What a strategy was told of its orders, by the strategy that asked.
_TOLD: list[tuple[str, str]] = []


class _BuysBoth(BaseStrategy):
    here, yen = D(1000), D(1000)

    def __init__(self) -> None:
        self.asked = False

    def on_slice(self, context: Any, event: Any) -> Iterable[Intent]:
        if self.asked:
            return ()
        self.asked = True
        return (
            Intent(SID, HERE.asset_id, self.here, timestamp=event.timestamp),
            Intent(SID, YEN.asset_id, self.yen, timestamp=event.timestamp),
        )

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.reason:
            _TOLD.append((event.instrument, event.reason))
        return ()

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return self.asked

    def restore_state(self, payload: Any, version: int) -> None:
        self.asked = payload


class _TooMuch(_BuysBoth):
    here = D(100_000_000)


def _run(strategy: type[_BuysBoth], yen: float = 2400.0) -> BacktestResult:
    records = sorted(
        [*bars(HERE.asset_id, [30.0] * 4), *bars(YEN.asset_id, [yen] * 4)],
        key=lambda bar: bar.timestamp,
    )
    inputs = family([HERE, YEN], records, strategy, subscriptions=("slices", "orders"))
    if strategy is _BuysBoth:
        through_every_driver(inputs)
    _TOLD.clear()
    return BacktestEngine.run(
        inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts,
        schedule=inputs.schedule,
    )  # fmt: skip


def _allocated(result: BacktestResult, kind: type[Any]) -> list[Any]:
    return [event for event in result.state.allocation.events if isinstance(event, kind)]


def test_the_rest_of_the_batch_is_placed_and_the_currency_is_named() -> None:
    result = _run(_BuysBoth, yen=2_400_000.0)
    (fill,) = result.state.fills
    assert (fill.asset_id, fill.quantity) == (HERE.asset_id, D(1000))
    assert not _allocated(result, BudgetExceeded)
    (batch,) = _allocated(result, AllocationCompleted)
    assert batch.total_notional == 30 * 1000
    ((asset, reason),) = _TOLD
    assert asset == YEN.asset_id and "trades in 'JPY' and this pipeline settles in 'USD'" in reason


def test_one_that_passed_is_recorded_as_it_was() -> None:
    """What v4.4 recorded of a batch it did not refuse is what is recorded now."""

    result = _run(_BuysBoth, yen=240.0)
    (batch,) = _allocated(result, AllocationCompleted)
    assert batch.total_notional == 30 * 1000 + 240 * 1000
    assert [fill.asset_id for fill in result.state.fills] == [HERE.asset_id]


def test_an_order_that_is_too_much_by_itself_is_still_refused() -> None:
    result = _run(_TooMuch, yen=2_400_000.0)
    assert not result.state.fills
    (refused,) = _allocated(result, BudgetExceeded)
    assert refused.requested_notional == 30 * _TooMuch.here
    assert {reason for _, reason in _TOLD} == {refused.reason}
