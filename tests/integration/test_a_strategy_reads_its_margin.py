"""What a strategy is shown of its account's margin (v4.4, ADR-0097).

``context.risk_view`` is there so that a strategy limits itself rather than learn its limits
by being refused, and of an account on margin it said nothing: ``margin`` is gross exposure
against net asset value, with no requirement in it. ``account_margin`` is the position the
run itself calls margin on, and ``dealer_margin`` what each FX dealer requires and holds.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import RunSchedule
from alphalab.execution import FillTiming
from alphalab.portfolio.fx import NO_RATES, FxRate
from alphalab.runtime.execution_pipeline import MarginPosition, margin_position
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy.context import MarginViewProtocol, NoRiskView, StrategyContext
from alphalab.strategy.events import Intent, TimerEvent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration import test_fx_margin_in_a_run as fx
from tests.integration.families import SID, family, through_every_driver
from tests.integration.harness import equity, quote
from tests.integration.test_a_forced_trade_is_placed import (
    AFTER,
    FALL,
    LEVERED,
    account,
    alone,
    calls,
    traded,
)
from tests.integration.test_fx_booking import FORWARD, WED, Trader

D = Decimal
#: Equity, initial and maintenance requirements, what is over the one, and what is lent.
type Figures = tuple[Decimal, Decimal, Decimal, Decimal, Decimal]


def margins(context: StrategyContext) -> MarginViewProtocol:
    """What ``context`` shows of margin: a protocol of its own, which the run's view satisfies."""

    view = context.risk_view
    assert isinstance(view, MarginViewProtocol)
    return view


def figures(margin: MarginPosition | None) -> Figures | None:
    if margin is None:
        return None
    return margin.equity, margin.initial, margin.maintenance, margin.excess, margin.lent


def expected(price: int, held: int = 180, cash: int = -8_000) -> Figures:
    """The same, of ``held`` levered shares at ``price``, from their terms."""

    worth, half = D(held * price), D(held * price) / 2
    return worth + cash, half, worth * D("0.3"), max(D(0), worth + cash - half), half


class Reads(BaseStrategy):
    """Buys at the first quote, and keeps what it is shown at every hook it has."""

    def __init__(self, reads: bool = True) -> None:
        self._reads = reads
        self.seen: list[tuple[str, float, Figures | None]] = []

    def _look(self, hook: str, at: float, context: StrategyContext) -> tuple[Intent, ...]:
        if self._reads:
            self.seen.append((hook, at, figures(margins(context).account_margin)))
            assert margins(context).dealer_margin == ()
        return ()

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        self._look("quote", event.quote.timestamp, context)
        if event.quote.timestamp != 2.0:
            return ()
        return (Intent(SID, LEVERED.asset_id, D(180), timestamp=2.0),)

    def on_slice(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._look("slice", event.timestamp, context)

    def on_timer(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._look("timer", event.timestamp, context)

    def on_fill(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._look("fill", event.timestamp, context)

    def on_order(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        return self._look("order", event.timestamp, context)

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return [[hook, at, shown and [str(f) for f in shown]] for hook, at, shown in self.seen]

    def restore_state(self, payload: Any, version: int) -> None:
        self.seen = [
            (hook, at, shown and tuple(D(figure) for figure in shown))
            for hook, at, shown in payload
        ]


TOPICS = ("quotes", "slices", "timers", "fills", "orders")


def _inputs(make: Any, marks: Mapping[float, int], **stated: Any) -> Any:
    return family(
        [LEVERED],
        [quote(LEVERED.asset_id, at, D(price)) for at, price in marks.items()],
        make,
        subscriptions=TOPICS,
        timing=FillTiming.SAME_EVENT,
        schedule=RunSchedule.of(
            timers=[TimerEvent(f"T{at}", at, "look", "once") for at in (3.5, 5.5)]
        ),
        configure=account(**stated),
    )


def _strategy(run: RunState) -> Any:
    return run.pipeline.strategy.strategies[SID].instance


def test_every_hook_is_shown_the_margin_as_it_then_stands() -> None:
    run = through_every_driver(_inputs(Reads, {2.0: 100, 3.0: 90, 4.0: 80, 6.0: 95}))
    assert _strategy(run).seen == [
        ("quote", 2.0, None),  # nothing is held yet
        ("fill", 2.0, expected(100)),
        ("order", 2.0, expected(100)),
        ("slice", 2.0, expected(100)),
        ("quote", 3.0, expected(90)),
        ("slice", 3.0, expected(90)),
        ("timer", 3.5, expected(90)),
        ("quote", 4.0, expected(80)),
        ("slice", 4.0, expected(80)),
        ("timer", 5.5, expected(80)),
        ("quote", 6.0, expected(95)),
        ("slice", 6.0, expected(95)),
    ]
    assert figures(margin_position(run.pipeline, NO_RATES, 6.0)) == expected(95)


def test_reading_it_changes_nothing_the_run_does() -> None:
    reads = _inputs(Reads, FALL).uninterrupted().run.pipeline
    looks_away = _inputs(lambda: Reads(reads=False), FALL).uninterrupted().run.pipeline
    assert reads.fills.to_tuple() == looks_away.fills.to_tuple()
    assert reads.risk.events.to_tuple() == looks_away.risk.events.to_tuple()
    assert reads.id_position == looks_away.id_position


class KeepsAway(BaseStrategy):
    """Sells, as a call would, the least that restores what is required at first, but sooner."""

    def __init__(self, cushion: str) -> None:
        self._cushion = D(cushion)

    def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
        at = event.quote.timestamp
        if at == 2.0:
            return (Intent(SID, LEVERED.asset_id, D(180), timestamp=at),)
        margin = margins(context).account_margin
        if margin is None or margin.equity >= margin.maintenance * self._cushion:
            return ()
        (held,) = margin.holdings
        less = (margin.deficit / held.unit_initial).to_integral_value(rounding="ROUND_CEILING")
        return (Intent(SID, held.asset_id, -less, timestamp=at),)


def test_a_strategy_that_reads_it_need_never_be_called() -> None:
    """Held to a half more than is to be kept, it sells into the fall and is left with more."""

    run = through_every_driver(_inputs(lambda: KeepsAway("1.5"), FALL))
    assert calls(run) == []
    # At 75 the equity is 5,500 against 4,050 and half as much again: it sells 34 at once.
    assert traded(run, LEVERED)[:2] == [(2.0, 180), (5.0, -34)]
    points = [point.total_equity for point in run.pipeline.portfolio_snapshots]
    called, sold = alone(AFTER)
    left = 10_000 - 180 * 100 - sum(units * FALL[at] for at, units in sold)
    left += (180 + sum(units for _, units in sold)) * 40
    assert len(called) == 3 and points[-1] > left == 505


@pytest.mark.parametrize("margined", [True, False])
def test_an_account_with_nothing_on_margin_is_shown_none(margined: bool) -> None:
    """Holding a share that declares none, whether or not another of the run's does."""

    plain = equity("PLAN")
    shown: list[Any] = []

    class Holds(BaseStrategy):
        def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
            view, used = margins(context), context.risk_view.margin.margin_used
            shown.append((view.account_margin, view.dealer_margin, used))
            if event.quote.timestamp != 2.0:
                return ()
            return (Intent(SID, plain.asset_id, D(10), timestamp=2.0),)

    records = [plain, LEVERED] if margined else [plain]
    marks = [quote(plain.asset_id, float(at), D(100)) for at in range(2, 5)]
    family(
        records,
        marks,
        Holds,
        subscriptions=("quotes",),
        timing=FillTiming.SAME_EVENT,
        configure=account(),
    ).uninterrupted()
    assert shown[-1] == (None, (), D(1_000))
    empty = NoRiskView()
    assert (empty.account_margin, empty.dealer_margin, empty.available) == (None, (), False)


def test_what_each_dealer_requires_and_holds_is_shown() -> None:
    """The hedge of ADR-0085: 46,000 posted at its deal, and 38,000 more called for at 1.0600."""

    shown: dict[float, list[tuple[str, Decimal, Decimal]]] = {}

    class Hedger(Trader):
        def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
            shown[event.quote.timestamp] = [
                (each.agreement.dealer, each.initial, each.posted)
                for each in margins(context).dealer_margin
            ]
            assert margins(context).account_margin is None
            return super().on_quote(context, event)

    result, _ = fx.played("200000", trader=Hedger(dict(fx.HEDGE)))
    assert list(shown) == [WED, fx.MID, fx.LATE, fx.AUG, fx.AFTER]
    assert shown[WED] == [("Dealer", D(0), D(0))]
    # What it was posted at the deal, and what the deal requires of it at each rate since.
    assert shown[fx.MID] == [("Dealer", D("64025.00"), D("46000"))]
    assert shown[fx.LATE] == [("Dealer", D("83025.00"), D("46000"))]
    assert shown[fx.AUG] == [("Dealer", D("26025.00"), D("84000"))]
    assert [call.timestamp for call in fx.calls(result)] == [fx.LATE]
    assert FORWARD.asset_id in {fill.asset_id for fill in result.fills}


def test_a_position_in_another_currency_is_shown_in_the_accounts() -> None:
    """A hundred at 100 euros, at a euro to 1.25 dollars: 12,500 of value, half of it required."""

    euro = replace(LEVERED, symbol="LEVE", currency="EUR", exchange="XETR")
    shown: list[Figures | None] = []

    class Buys(BaseStrategy):
        def on_quote(self, context: StrategyContext, event: Any) -> Iterable[Intent]:
            shown.append(figures(margins(context).account_margin))
            if event.quote.timestamp != 2.0:
                return ()
            return (Intent(SID, euro.asset_id, D(100), timestamp=2.0),)

    def stated(config: RunConfig) -> RunConfig:
        config = account()(config)
        budget = replace(config.pipeline.budget, currency="USD")
        pipeline = replace(config.pipeline, also_settles=frozenset({"EUR"}), budget=budget)
        return replace(config, pipeline=pipeline)

    rates = [
        FxRate("EUR", "USD", D("1.25"), 1.0, "test"),
        FxRate("USD", "EUR", D("0.8"), 1.0, "test"),
    ]
    family(
        [euro],
        [quote(euro.asset_id, float(at), D(100)) for at in range(2, 5)],
        Buys,
        subscriptions=("quotes",),
        timing=FillTiming.SAME_EVENT,
        configure=stated,
        schedule=RunSchedule.of(rates=rates),
    ).uninterrupted()
    assert shown[-1] == (D(10_000), D(6_250), D(3_750), D(3_750), D(6_250))
