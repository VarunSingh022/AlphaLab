"""An account may be judged once the whole of an instant is in (V45-F68, ADR-0127).

Records that share a timestamp are one instant, and a run is handed them one at a time. After
the first of a day's settlements a spread's short leg was marked at today and its long leg at
yesterday. The account's margin was read there: a book that had gained on the day was called, and
part of it sold, for a loss nobody had made. Its highest value was read there too, and a drawdown
measured from it. Found by experiment S45-21, in the week oil fell by a third.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.common.order_terms import OrderTerms
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.enums import AssetType
from alphalab.execution.policy import FillTiming
from alphalab.instrument.margin import MarginBasis, MarginTerms, PerPositionMargin
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import declare_margin_model
from alphalab.market.bar import Bar, TimeFrame
from alphalab.market.quote import Quote
from alphalab.persistence import serialize
from alphalab.persistence.exceptions import StateDecodeError
from alphalab.risk.events import MarginCall
from alphalab.risk.limits import DailyLossLimit, DrawdownLimit, RiskLimits
from alphalab.runtime import JudgedAt
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.runtime.run import RunConfig, RunState
from alphalab.runtime.snapshot import capture, from_primitives
from alphalab.strategy import KeepsState
from alphalab.strategy.events import Intent
from tests.integration.families import SID, book, family, through_every_driver
from tests.integration.harness import permissive_risk_limits
from tests.regression.v4_2_1_workloads import Inputs

D = Decimal
WHOLE, EACH = JudgedAt.WHOLE_INSTANT, JudgedAt.EACH_RECORD
CONTRACT = InstrumentEconomics(D(100), SettlementModel.FUTURES_VARIATION)
MARGIN = MarginTerms(MarginBasis.PER_CONTRACT, D(1000), D(900))
NEAR, FAR = (
    InstrumentRecord(name, AssetType.FUTURE, "XNYM", "USD", economics=CONTRACT, margin=MARGIN)
    for name in ("NEAR", "FAR")
)

#: Near and far at each instant: both rise and fall together by ten, and then by more.
TOGETHER = [(50, 51), (50, 51), (60, 61), (48, 49), (70, 71), (50, 51), (50, 51)]


class _Plan(KeepsState):
    """Asks at each instant's last record for what its plan says, and keeps what it hears."""

    KEEPS = ("seen", "heard")

    def __init__(self, plan: Mapping[int, tuple[Intent, ...]]) -> None:
        self.plan, self.seen = plan, 0
        self.heard: list[tuple[str, str]] = []

    def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.quote.asset_id != FAR.asset_id:
            return ()
        self.seen += 1
        now = event.quote.timestamp
        return [replace(each, timestamp=now) for each in self.plan.get(self.seen, ())]

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.status in ("rejected", "cancelled"):
            self.heard.append((event.status, event.instrument))
        return ()


def _asks(record: InstrumentRecord, units: int, terms: OrderTerms | None = None) -> Intent:
    return Intent(SID, record.asset_id, D(units), terms=terms or OrderTerms.market())


SPREAD = {1: (_asks(NEAR, -10), _asks(FAR, 10))}


def _inputs(
    plan: Mapping[int, tuple[Intent, ...]] = SPREAD,
    prices: Iterable[tuple[float, float]] = TOGETHER,
    *,
    at: JudgedAt = WHOLE,
    cash: int = 25_000,
    limits: Callable[[RiskLimits], RiskLimits] = lambda limits: limits,
    apart: float = 0.0,
    make: Callable[[], _Plan] | None = None,
) -> Inputs:
    def configured(config: RunConfig) -> RunConfig:
        pipeline = config.pipeline
        assert pipeline.instruments is not None
        wide = permissive_risk_limits(D(10**9))
        return replace(config, pipeline=replace(
            pipeline, judged_at=at, starting_cash=D(cash), risk_limits=limits(wide),
            instruments=declare_margin_model(pipeline.instruments, PerPositionMargin()),
        ))  # fmt: skip

    quotes = [
        Quote(each.asset_id, 100.0 * n + place * apart, D(price), D(price), D(10**6), D(10**6),
              "XNYM", "USD")
        for n, pair in enumerate(prices, 1)
        for place, (each, price) in enumerate(zip((NEAR, FAR), pair, strict=True))
    ]  # fmt: skip
    return family(
        [NEAR, FAR], quotes, make or (lambda: _Plan(plan)), configure=configured,
        subscriptions=("quotes", "orders"), timing=FillTiming.SAME_EVENT,
    )  # fmt: skip


def _calls(run: RunState) -> list[MarginCall]:
    return [each for each in run.pipeline.risk.events if isinstance(each, MarginCall)]


def _heard(run: RunState) -> list[tuple[str, str]]:
    held: _Plan = run.pipeline.strategy.strategies[SID].instance  # type: ignore[assignment]
    return held.heard


def test_a_spread_that_lost_nothing_is_not_called() -> None:
    """Ten of each: the near one's rise of ten is 10,000 dollars gone until the far one's is read.

    Of 25,000 that leaves less than the 18,000 twenty contracts need, and nothing has been lost.
    """

    whole = through_every_driver(_inputs())
    assert _calls(whole) == [] and len(whole.pipeline.fills) == 2
    assert whole.pipeline.portfolio.cash.balance("USD") == 25_000
    assert whole.pipeline.risk.peak_nav == 25_000

    each = through_every_driver(_inputs(at=EACH))
    called = _calls(each)
    assert called and called[0].equity == 15_000 and len(each.pipeline.fills) > 2
    assert each.pipeline.risk.peak_nav > 25_000, "the far leg's rise before the near one's"


def test_a_loss_that_is_one_is_called_once_it_is_whole() -> None:
    """The far one does not follow: 10,000 dollars are gone when the day is in, and it is called."""

    prices = [(50, 51), (50, 51), (60, 51), (60, 51), (60, 51)]
    whole = through_every_driver(_inputs(prices=prices))
    (call,) = _calls(whole)
    assert call.timestamp == 300.0
    assert (call.equity, call.maintenance_requirement) == (D(15_000), D(18_000))
    # Placed when the instant was whole, it trades at the next, as any order that rests does.
    forced = whole.pipeline.fills.to_tuple()[2:]
    assert {fill.filled_at for fill in forced} == {400.0}
    assert sum(fill.quantity for fill in forced) == 5


@pytest.mark.parametrize("at", [EACH, WHOLE])
def test_where_each_record_has_its_instant_it_is_all_one(at: JudgedAt) -> None:
    """A feed whose prints each have a time of their own has no instant part-way through."""

    prices = [(50, 51), (50, 51), (60, 51), (60, 51), (60, 51)]
    run = through_every_driver(_inputs(prices=prices, at=at, apart=1.0))
    (call,) = _calls(run)
    assert call.timestamp == 300.0 and call.equity == 15_000
    assert [(f.filled_at, f.quantity) for f in run.pipeline.fills][2:] == [
        (f.filled_at, f.quantity)
        for f in _inputs(prices=prices, at=EACH, apart=1.0).uninterrupted().run.pipeline.fills
    ][2:]


def test_a_drawdown_is_measured_from_what_the_account_was_worth() -> None:
    """A rise read one leg at a time is a height it never stood at, and a limit measures from it."""

    def careful(limits: RiskLimits) -> RiskLimits:
        return replace(limits, drawdown=DrawdownLimit(D("0.20")))

    rises = [(50, 51), (50, 51), (40, 41), (40, 41), (40, 41)]
    plan = {**SPREAD, 4: (_asks(FAR, 1),)}
    whole = through_every_driver(_inputs(plan, rises, limits=careful, cash=30_000))
    assert len(whole.pipeline.fills) == 3 and _heard(whole) == []
    each = through_every_driver(_inputs(plan, rises, limits=careful, cash=30_000, at=EACH))
    assert each.pipeline.risk.peak_nav == 40_000
    assert len(each.pipeline.fills) == 2 and _heard(each) == [("rejected", FAR.asset_id)]


def test_a_days_loss_is_taken_from_whole_instants() -> None:
    """The near one rises first, and what the day had lost for a record it had not lost."""

    def careful(limits: RiskLimits) -> RiskLimits:
        return replace(limits, daily_loss=DailyLossLimit(D(5_000), "UTC"))

    # Asked for while the instant is open, by the strategy the near leg's own record wakes.
    class _Early(_Plan):
        def on_quote(self, context: Any, event: Any) -> Iterable[Intent]:
            if event.quote.asset_id == NEAR.asset_id and self.seen == 2:
                return (replace(_asks(FAR, 1), timestamp=event.quote.timestamp),)
            return super().on_quote(context, event)

    for at, fills in ((WHOLE, 3), (EACH, 2)):
        given = _inputs(limits=careful, at=at, cash=60_000, make=lambda: _Early(SPREAD))
        assert len(through_every_driver(given).pipeline.fills) == fills


def test_a_resting_order_that_makes_way_is_told_of() -> None:
    """A call at the instant's end withdraws what is in its way, and its strategy hears."""

    prices = [(50, 51), (50, 51), (62, 51), (62, 51), (62, 51)]
    plan = {**SPREAD, 2: (_asks(NEAR, 10, OrderTerms.limit(D(10))),
                          _asks(FAR, -10, OrderTerms.limit(D(99))))}  # fmt: skip
    run = through_every_driver(_inputs(plan, prices))
    (call,) = _calls(run)
    assert call.equity == 13_000
    assert ("cancelled", FAR.asset_id) in _heard(run) or ("cancelled", NEAR.asset_id) in _heard(run)


def test_a_run_says_when_it_judges_and_is_saved_part_way_through() -> None:
    for at, version in ((WHOLE, 11), (EACH, 8)):
        paused = _inputs(at=at).paused(5)  # the near one of the third instant, and not the far
        payload = json.loads(serialize(capture_replay(paused)))["run"]["pipeline"]
        assert payload["schema_version"] == version
        assert payload["config"].get("judged_at") == ("whole_instant" if at is WHOLE else None)
        assert payload["risk"].get("instant_open") is (True if at is WHOLE else None)
        assert from_primitives(payload).risk.instant_open is (at is WHOLE)
    payload["config"]["judged_at"] = "now and then"
    with pytest.raises(StateDecodeError, match="judged_at"):
        from_primitives(payload)
    closed = _inputs().uninterrupted().run
    assert "instant_open" not in json.loads(serialize(capture(closed.pipeline)))["risk"]


def test_what_is_no_way_to_judge_is_refused() -> None:
    config = _inputs().config.pipeline
    with pytest.raises(RuntimeValidationError, match="judged_at is a JudgedAt"):
        replace(config, judged_at="whole_instant")  # type: ignore[arg-type]


def test_a_run_of_one_instrument_is_what_it_was() -> None:
    plan = {1: (_asks(FAR, 10),)}
    runs = [
        BacktestEngine.run(i.config, i.dataset, i.strategies(), i.contexts).run
        for i in (_inputs(plan, at=at, apart=1.0) for at in (WHOLE, EACH))
    ]
    first, second = (
        ([(f.price, f.quantity, f.filled_at) for f in run.pipeline.fills],
         run.pipeline.portfolio.cash.balance("USD"), run.pipeline.risk.peak_nav, len(_calls(run)))
        for run in runs
    )  # fmt: skip
    assert first == second


# --------------------------------------------------------------------------- #
# What a fill paid is not what it is worth (V45-F84)
# --------------------------------------------------------------------------- #

SHARE = InstrumentRecord("ONE", AssetType.EQUITY, "XSYN", "USD")
OPENS, CLOSES = (100, 101, 110, 118), (100, 108, 115, 120)


def _daily(at: JudgedAt, orders: Mapping[float, int], timing: FillTiming) -> RunState:
    class _Trades(KeepsState):
        KEEPS = ()

        def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
            now = event.bar.timestamp
            units = orders.get(now, 0)
            return (Intent("A", SHARE.asset_id, D(units), timestamp=now),) if units else ()

    bars = [
        Bar(SHARE.asset_id, 100.0 * n, D(a), D(max(a, b)), D(min(a, b)), D(b), D(10**6), None,
            None, TimeFrame.parse("1d"))
        for n, (a, b) in enumerate(zip(OPENS, CLOSES, strict=True), 1)
    ]  # fmt: skip
    return through_every_driver(
        book(
            [SHARE], bars, lambda: {"A": _Trades()}, capital={"A": D(10**6)}, timing=timing,
            subscriptions=("bars",),
            configure=lambda c: replace(c, pipeline=replace(c.pipeline, judged_at=at)),
        )
    )  # fmt: skip


def _gains(run: RunState) -> list[Decimal]:
    """What the account is worth over what it began with, at the last of each instant."""

    last = {point.timestamp: point.total_equity for point in run.pipeline.portfolio_snapshots}
    return [last[100.0 * n] - 1_000_000 for n in range(1, 5)]


def test_what_is_bought_at_the_open_is_worth_the_close_that_evening() -> None:
    """A hundred at 101, on a day that closes at 108, are 700 up. They were nothing up until the
    next day, and are still to an account judged at each record: what a release has recorded."""

    held = {100.0: 100}
    assert _gains(_daily(WHOLE, held, FillTiming.NEXT_OPEN)) == [0, 700, 1400, 1900]
    assert _gains(_daily(EACH, held, FillTiming.NEXT_OPEN)) == [0, 0, 1400, 1900]
    # It adds a hundred at 110 to them, and is 1,900 up on the third day and 2,900 on the last.
    more = {100.0: 100, 200.0: 100}
    assert _gains(_daily(WHOLE, more, FillTiming.NEXT_OPEN)) == [0, 700, 1900, 2900]
    assert _gains(_daily(EACH, more, FillTiming.NEXT_OPEN)) == [0, 0, 900, 2900]


def test_what_is_bought_at_the_close_is_worth_it() -> None:
    for at in JudgedAt:
        assert _gains(_daily(at, {100.0: 100}, FillTiming.NEXT_EVENT)) == [0, 0, 700, 1200]
