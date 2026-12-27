"""A delisting that states its settlement settles every position held through it (v4.4, FUT-050).

FUT-050's completion criterion: a delisting carrying its stated value settles
every position held through it at its effective instant, with the cash-out
recorded and pinned. Three equities in one universe, all delisted:

* **DLA**, held long, delisted for a cash-out of 12.50 a share -- a cash merger;
* **DLB**, held short, delisted worthless (a stated zero) -- extinguished, the
  short keeping the proceeds it sold for;
* **DLC**, held long, delisted with no settlement stated -- membership ends and
  the position stays, as before v4.4.

Every figure below is computed by hand from the quotes: DLA bought 10 at 12,
DLB sold 5 at 18, DLC bought 4 at 5, from 1,000,000 of cash.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting.dataset import MarketDataset
from alphalab.backtesting.engine import BacktestEngine
from alphalab.backtesting.replay import PausedReplay, ReplayBacktest
from alphalab.backtesting.schedule import (
    RunSchedule,
    ScheduledExchange,
    ScheduleValidationError,
)
from alphalab.backtesting.state import BacktestResult, ReplayResult
from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.membership import (
    HistoricalUniverse,
    MembershipChange,
    MembershipKind,
    universe_from_primitives,
    universe_to_primitives,
)
from alphalab.instrument.registry import InstrumentRegistry, register_universe
from alphalab.instrument.snapshot import registry_digest
from alphalab.market.source import SequenceSource
from alphalab.portfolio.amounts import CurrencyAmounts
from alphalab.portfolio.corporate_actions import HoldingExchange
from alphalab.portfolio.events import PositionExchanged
from alphalab.runtime.run import ExecutionMode, RunConfig
from alphalab.runtime.session import TradingSession
from alphalab.strategy.context import StrategyContext
from alphalab.strategy.events import Intent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.harness import (
    backtest_config,
    context_factory,
    equity,
    registry_of,
    running_strategy_state,
    sized_quote,
)

LONG, SHORT, KEPT = (equity(symbol) for symbol in ("DLA", "DLB", "DLC"))
UNIVERSE = "IDX"
DELISTED_AT = 6.5
PLAN = {LONG.asset_id: Decimal("10"), SHORT.asset_id: Decimal("-5"), KEPT.asset_id: Decimal("4")}


class _Opener(BaseStrategy):
    """Opens each planned position at its instrument's first quote, then holds."""

    def __init__(self) -> None:
        self._opened: set[str] = set()

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        quote = event.quote
        if quote.asset_id not in PLAN or quote.asset_id in self._opened:
            return ()
        self._opened.add(quote.asset_id)
        return (
            Intent(
                strategy_id="S",
                instrument=quote.asset_id,
                target=PLAN[quote.asset_id],
                timestamp=quote.timestamp,
            ),
        )


def _history(*, long_cash: Decimal | None = Decimal("12.5")) -> HistoricalUniverse:
    return HistoricalUniverse(
        UNIVERSE,
        (
            *(
                MembershipChange(UNIVERSE, record.asset_id, MembershipKind.ADDITION, 0.0, 0.0)
                for record in (LONG, SHORT, KEPT)
            ),
            MembershipChange(
                UNIVERSE,
                LONG.asset_id,
                MembershipKind.DELISTING,
                DELISTED_AT,
                5.0,
                cash_per_unit=long_cash,
            ),
            MembershipChange(
                UNIVERSE,
                SHORT.asset_id,
                MembershipKind.DELISTING,
                DELISTED_AT,
                5.0,
                cash_per_unit=Decimal("0"),
            ),
            MembershipChange(UNIVERSE, KEPT.asset_id, MembershipKind.DELISTING, 8.5, 5.0),
        ),
    )


def _registry(history: HistoricalUniverse | None = None) -> InstrumentRegistry:
    return register_universe(registry_of(LONG, SHORT, KEPT), history or _history())


def _config(registry: InstrumentRegistry) -> RunConfig:
    config = backtest_config("S")
    return replace(config, pipeline=replace(config.pipeline, instruments=registry))


def _dataset() -> MarketDataset:
    records = []
    for t in range(2, 11):
        for record, mid in (
            (LONG, Decimal(10 + t)),
            (SHORT, Decimal(20 - t)),
            (KEPT, Decimal("5")),
        ):
            # The delisted names stop quoting before their delisting.
            if record is KEPT or t <= 6:
                records.append(sized_quote(record.asset_id, float(t), mid, Decimal("100")))
    return MarketDataset.of("DELISTINGS", records)


def _backtest(registry: InstrumentRegistry | None = None, **kwargs: Any) -> BacktestResult:
    result: BacktestResult = BacktestEngine.run(
        _config(registry or _registry()),
        _dataset(),
        running_strategy_state("S", _Opener()),
        context_factory,
        **kwargs,
    )
    return result


def _exchanged(result: BacktestResult) -> dict[str, PositionExchanged]:
    return {
        event.asset_id: event
        for event in result.run.pipeline.portfolio.events
        if isinstance(event, PositionExchanged)
    }


def test_each_position_held_through_its_delisting_is_settled_as_stated() -> None:
    result = _backtest()
    portfolio = result.run.pipeline.portfolio
    exchanged = _exchanged(result)

    # DLA: 10 held, paid 12.50 each -- 125.00 -- against a basis of 120.00.
    long = exchanged[LONG.asset_id]
    assert long.timestamp == DELISTED_AT
    assert long.quantity == Decimal("10")
    assert long.consideration == {"USD": Decimal("125.00")}
    assert long.realized_pnl == Decimal("5.00")
    assert long.reference == f"delisted from {UNIVERSE}"
    # DLB: 5 short, extinguished for nothing: the 90.00 it was sold for is kept.
    short = exchanged[SHORT.asset_id]
    assert short.quantity == Decimal("-5")
    assert short.consideration == {}
    assert short.realized_pnl == Decimal("90.00")
    # DLC states no settlement: it is still held.
    assert KEPT.asset_id not in exchanged
    assert set(portfolio.positions) == {KEPT.asset_id}
    assert portfolio.positions[KEPT.asset_id].quantity == Decimal("4")
    # 1,000,000 - 120 + 90 - 20 + 125.
    assert portfolio.cash.balances == {"USD": Decimal("1000075.00")}
    assert portfolio.realized_pnl == CurrencyAmounts({"USD": Decimal("95.00")})


def test_a_registry_stating_no_settlement_runs_as_before() -> None:
    """Without a stated settlement nothing settles: v4.3's behaviour, identity for identity."""

    quiet = HistoricalUniverse(
        UNIVERSE,
        tuple(
            change
            if change.kind is MembershipKind.ADDITION
            else replace(change, cash_per_unit=None)
            for change in _history().changes
        ),
    )
    result = _backtest(_registry(quiet))

    assert _exchanged(result) == {}
    assert set(result.run.pipeline.portfolio.positions) == {
        LONG.asset_id,
        SHORT.asset_id,
        KEPT.asset_id,
    }
    schedule = RunSchedule()
    assert schedule.with_delistings(_registry(quiet)) is schedule
    assert schedule.with_delistings(None) is schedule


def test_a_replay_and_a_paused_replay_settle_as_the_backtest_does() -> None:
    backtest = _backtest()
    config = _config(_registry())

    replayed = ReplayBacktest.run(
        config, _dataset(), running_strategy_state("S", _Opener()), context_factory
    )
    assert isinstance(replayed, ReplayResult)
    paused = ReplayBacktest.run(
        config,
        _dataset(),
        running_strategy_state("S", _Opener()),
        context_factory,
        pause_when=lambda progress: progress.records_replayed == 9,
    )
    assert isinstance(paused, PausedReplay)
    # The paused replay keeps the schedule it was given; the resume merges the
    # registry's settlement again.
    assert paused.schedule == RunSchedule()
    resumed = ReplayBacktest.resume(paused, context_factory)
    assert isinstance(resumed, ReplayResult)

    for result in (replayed.backtest, resumed.backtest):
        portfolio = result.run.pipeline.portfolio
        assert portfolio.cash.balances == backtest.run.pipeline.portfolio.cash.balances
        assert portfolio.realized_pnl == CurrencyAmounts({"USD": Decimal("95.00")})
        assert set(portfolio.positions) == {KEPT.asset_id}


def test_a_paper_session_settles_as_the_backtest_does() -> None:
    """Though it is given a schedule that says nothing of it: the registry does (ADR-0095)."""

    registry = _registry()
    backtest = _backtest(registry)
    dataset = _dataset()
    source = SequenceSource.from_records(dataset.dataset_id, dataset.records)
    session = TradingSession.run(
        replace(_config(registry), mode=ExecutionMode.PAPER),
        source,
        running_strategy_state("S", _Opener()),
        context_factory,
        schedule=RunSchedule(),
    )
    assert _exchanged(BacktestResult(session)) == _exchanged(backtest) != {}
    assert session.pipeline.portfolio.cash == backtest.run.pipeline.portfolio.cash


def test_the_settlement_survives_the_registrys_snapshot_and_moves_no_older_digest() -> None:
    history = _history()
    written = universe_to_primitives(history)

    assert universe_from_primitives(UNIVERSE, written) == history
    long = next(
        c for c in written["changes"] if c["asset_id"] == LONG.asset_id and "cash_per_unit" in c
    )
    assert long["cash_per_unit"] == "12.5"
    # A history stating no settlement writes what v4.3 wrote, key for key.
    plain = HistoricalUniverse(
        UNIVERSE, tuple(c for c in history.changes if c.cash_per_unit is None)
    )
    assert all(
        set(change) == {"announced_at", "asset_id", "effective_at", "kind"}
        for change in universe_to_primitives(plain)["changes"]
    )
    assert registry_digest(_registry(plain)) != registry_digest(_registry(history))


def test_contradictory_delistings_and_a_second_exchange_are_refused() -> None:
    other = HistoricalUniverse(
        "OTHER",
        (
            MembershipChange("OTHER", LONG.asset_id, MembershipKind.ADDITION, 0.0, 0.0),
            MembershipChange(
                "OTHER",
                LONG.asset_id,
                MembershipKind.DELISTING,
                DELISTED_AT,
                5.0,
                cash_per_unit=Decimal("11"),
            ),
        ),
    )
    both = register_universe(_registry(), other)
    with pytest.raises(ScheduleValidationError, match="delisted once, for one settlement"):
        RunSchedule().with_delistings(both)

    merger = RunSchedule.of(
        exchanges=[
            ScheduledExchange(
                HoldingExchange(LONG.asset_id, cash_per_unit=Decimal("12.5")), DELISTED_AT
            )
        ]
    )
    with pytest.raises(ScheduleValidationError, match="schedule one or the other"):
        _backtest(schedule=merger)


@pytest.mark.parametrize(
    ("change", "found"),
    [
        (
            lambda: MembershipChange(
                UNIVERSE, "X", MembershipKind.REMOVAL, 1.0, 1.0, cash_per_unit=Decimal("1")
            ),
            "only a delisting",
        ),
        (
            lambda: MembershipChange(
                UNIVERSE, "X", MembershipKind.DELISTING, 1.0, 1.0, cash_per_unit=Decimal("-1")
            ),
            "non-negative",
        ),
        (
            lambda: MembershipChange(
                UNIVERSE,
                "X",
                MembershipKind.DELISTING,
                1.0,
                1.0,
                cash_per_unit=1.5,  # type: ignore[arg-type]
            ),
            "non-negative",
        ),
        (
            lambda: MembershipChange(
                UNIVERSE, "X", MembershipKind.DELISTING, 1.0, 1.0, cash_currency="EUR"
            ),
            "non-negative",
        ),
    ],
    ids=["removal", "negative", "float", "currency-alone"],
)
def test_a_settlement_that_cannot_be_one_is_refused(change: Any, found: str) -> None:
    with pytest.raises(InstrumentInputError, match=found):
        change()
