"""What a venue lets a holder sell: its odd part, and not what was bought today (ADR-0105).

Mainland China's rules, from the Shanghai Stock Exchange's Trading Rules (2026 revision):
shares are bought in lots of a hundred and what of a balance is less than a lot is sold in one
order (3.3.8), and shares bought are not sold before the next trading day (3.1.4, 3.1.5). Both
are an instrument's to state, and an instrument that states neither is what it was.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any

import pytest

from alphalab.backtesting import BacktestEngine, RunSchedule
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.backtesting.schedule import ScheduledSplit
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.lot import LotSpecification
from alphalab.conventions.settlement import SettlementBasis, SettlementRule
from alphalab.core.enums import AssetType
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.execution.policy import FillTiming
from alphalab.instrument.margin import MarginBasis, MarginTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.snapshot import (
    INSTRUMENT_SNAPSHOT_SCHEMA,
    capture,
    from_primitives,
    restore,
)
from alphalab.lifecycle import digest_run
from alphalab.market.bar import Bar, TimeFrame
from alphalab.persistence import deserialize, serialize
from alphalab.portfolio.corporate_actions import Split
from alphalab.risk.limits import MarginLimit
from alphalab.runtime import VenueCalendars
from alphalab.runtime.retention import RetentionPolicy
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy.context import ResaleViewProtocol
from alphalab.strategy.events import Intent, IntentKind
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, book, family, through_every_driver
from tests.integration.harness import registry_of

D = Decimal
DELTA, TARGET = IntentKind.DELTA, IntentKind.TARGET_QUANTITY
HUNDRED = LotSpecification(D(100), D(100), closes_remainder=True)
#: Shanghai's main sessions, and two holidays of its own in the days these tests use.
SHANGHAI = MarketCalendar(
    "SYN-SHANGHAI",
    "Asia/Shanghai",
    dict.fromkeys(
        range(5), (SessionWindow(time(9, 30), time(11, 30)), SessionWindow(time(13), time(15)))
    ),
    frozenset({date(2026, 5, 1), date(2026, 5, 4)}),
)
NEXT_DAY = SettlementRule(SettlementBasis.TRADING_DAYS, 1)


def _share(
    *,
    lot: LotSpecification | None = HUNDRED,
    resale: SettlementRule | None = None,
    margin: MarginTerms | None = None,
) -> InstrumentRecord:
    economics = InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY, lot=lot)
    return InstrumentRecord(
        "600000", AssetType.EQUITY, "XSHG", "USD", economics=economics, resale=resale,
        margin=margin,
    )  # fmt: skip


def _at(day: date, hour: int, minute: int = 0) -> float:
    """An hour of Shanghai's clock, eight ahead of Greenwich the year round."""

    return datetime(day.year, day.month, day.day, hour - 8, minute, tzinfo=UTC).timestamp()


type Asked = Sequence[tuple[IntentKind, str]]


class _Asks(BaseStrategy):
    """States its intents at the ``n``-th bar, and remembers what it was told it could sell."""

    def __init__(self, asset_id: str, plan: Mapping[int, Asked], name: str = SID) -> None:
        self._asset, self._plan, self._name, self._seen = asset_id, plan, name, 0
        self.told: list[str] = []

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        self._seen += 1
        assert isinstance(context.portfolio, ResaleViewProtocol)
        self.told.append(str(context.portfolio.sellable(self._asset)))
        return tuple(
            Intent(self._name, self._asset, D(quantity), timestamp=event.timestamp, kind=kind)
            for kind, quantity in self._plan.get(self._seen, ())
        )

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return [self._seen, self.told]

    def restore_state(self, payload: Any, version: int) -> None:
        self._seen, self.told = payload[0], list(payload[1])


def _bars(asset_id: str, stamps: Sequence[float], price: str = "10") -> list[Bar]:
    p = D(price)
    return [
        Bar(asset_id, at, p, p, p, p, D(1_000_000), None, None, TimeFrame.parse("30m"))
        for at in stamps
    ]


def _configured(change: Callable[[RunConfig], RunConfig]) -> Callable[[RunConfig], RunConfig]:
    def configure(config: RunConfig) -> RunConfig:
        pipeline = replace(config.pipeline, calendars=VenueCalendars({"XSHG": SHANGHAI}))
        return change(replace(config, pipeline=pipeline))

    return configure


def _filled(run: RunState) -> list[int]:
    return [
        int(fill.quantity if fill.side.name == "BUY" else -fill.quantity)
        for fill in run.pipeline.fills
    ]


def _run(
    record: InstrumentRecord,
    stamps: Sequence[float],
    plan: Mapping[int, Asked],
    *,
    schedule: RunSchedule | None = None,
    change: Callable[[RunConfig], RunConfig] = lambda config: config,
) -> RunState:
    return through_every_driver(
        family(
            [record],
            _bars(record.asset_id, stamps),
            lambda: _Asks(record.asset_id, plan),
            subscriptions=("bars",),
            schedule=RunSchedule() if schedule is None else schedule,
            timing=FillTiming.NEXT_EVENT,
            configure=_configured(change),
        )
    )


# --------------------------------------------------------------------------- #
# V45-F04: the odd part of a holding
# --------------------------------------------------------------------------- #

MONDAY = date(2026, 5, 11)
WEEK = [_at(date(2026, 5, day), 15) for day in (11, 12, 13, 14, 15)]


def _after_a_bonus(plan: Mapping[int, Asked], lot: LotSpecification) -> RunState:
    """A hundred bought, and three more for every ten the night after: 130."""

    record = _share(lot=lot)
    bonus = ScheduledSplit(Split(record.asset_id, D("1.3")), WEEK[1] + 3600)
    return _run(
        record, WEEK, {1: [(DELTA, "100")], **plan}, schedule=RunSchedule.of(splits=[bonus])
    )


@pytest.mark.parametrize(
    ("asks", "sold"),
    [
        ([(DELTA, "-130")], [-130]),
        ([(TARGET, "0")], [-130]),
        ([(DELTA, "-100")], [-100]),
        ([(DELTA, "-30")], [-30]),
        ([(TARGET, "100")], [-30]),
        ([(TARGET, "50")], [-30]),
        ([(TARGET, "30")], [-100]),
        ([(TARGET, "20")], [-100]),
        ([(DELTA, "-20")], []),
        ([(TARGET, "110")], []),
    ],
)
def test_the_odd_part_of_a_holding_is_sold_whole_or_not_at_all(
    asks: Asked, sold: list[int]
) -> None:
    run = _after_a_bonus({3: asks}, HUNDRED)
    assert _filled(run) == [100, *sold]


def test_a_lot_that_does_not_say_so_leaves_the_odd_part_where_it_is() -> None:
    plain = LotSpecification(D(100), D(100))
    assert _filled(_after_a_bonus({3: [(TARGET, "0")]}, plain)) == [100, -100]
    refused = _after_a_bonus({3: [(DELTA, "-130")]}, plain)
    assert _filled(refused) == [100]
    reasons = [getattr(event, "reason", "") for event in refused.pipeline.allocation.events]
    assert any("is not a whole number of its 100 lots" in reason for reason in reasons)


def test_two_strategies_whose_parts_are_no_lots_leave_together() -> None:
    """Sixty-five of 130 each, and both go flat: one order for 130, which the venue takes."""

    record = _share()
    asset = record.asset_id
    bonus = ScheduledSplit(Split(asset, D("1.3")), WEEK[1] + 3600)
    plan = {1: [(DELTA, "50")], 3: [(TARGET, "0")]}  # a lot between them
    inputs = book(
        [record],
        _bars(asset, WEEK),
        lambda: {name: _Asks(asset, plan, name) for name in "AB"},
        capital={"A": D(500_000), "B": D(500_000)},
        subscriptions=("bars",),
        schedule=RunSchedule.of(splits=[bonus]),
        timing=FillTiming.NEXT_EVENT,
    )
    run = through_every_driver(inputs)
    assert _filled(run) == [100, -130]
    assert not run.pipeline.portfolio.positions
    held = run.pipeline.allocation.strategy_positions
    assert held is not None
    assert all(not any(each.values()) for each in held.values())


@pytest.mark.parametrize(("fallen", "sold"), [("4", -100), ("3.2", -130)])
def test_a_forced_sale_takes_the_odd_part_where_it_must(fallen: str, sold: int) -> None:
    """600 of cash and 400 borrowed hold 130 shares, at half of their value to begin with.

    At 4 the call is for 70 of them, and a lot is the least that answers it. At 3.20 it is for
    120: more than a lot, so all 130 go, where 30 had been left behind.
    """

    terms = MarginTerms(MarginBasis.VALUE_RATE, D("0.5"), D("0.4"), purchase_on_margin=True)
    record = _share(margin=terms)
    asset = record.asset_id
    bonus = ScheduledSplit(Split(asset, D("1.3")), WEEK[1] + 3600)
    prices = ["10", "10", "7", fallen, fallen, fallen]
    stamps = [*WEEK, _at(date(2026, 5, 18), 15)]
    data = [
        Bar(asset, at, D(p), D(p), D(p), D(p), D(1_000_000), None, None, TimeFrame.parse("30m"))
        for at, p in zip(stamps, prices, strict=True)
    ]

    def poor(config: RunConfig) -> RunConfig:
        held = config.pipeline
        pipeline = replace(
            held,
            starting_cash=D(600),
            budget=replace(held.budget, strategy_budgets={SID: D(2000)}),
            risk_limits=replace(held.risk_limits, margin=MarginLimit(D(10))),
        )
        return replace(config, pipeline=pipeline)

    inputs = family(
        [record], data, lambda: _Asks(asset, {1: [(DELTA, "100")]}), subscriptions=("bars",),
        schedule=RunSchedule.of(splits=[bonus]), timing=FillTiming.NEXT_EVENT,
        configure=_configured(poor),
    )  # fmt: skip
    run = through_every_driver(inputs)
    assert _filled(run) == [100, sold]


# --------------------------------------------------------------------------- #
# V45-F05: what was bought today
# --------------------------------------------------------------------------- #

APRIL_30, MAY_5, MAY_6 = date(2026, 4, 30), date(2026, 5, 5), date(2026, 5, 6)
ACROSS_A_HOLIDAY = [
    _at(APRIL_30, 10), _at(APRIL_30, 11), _at(APRIL_30, 14),
    _at(MAY_5, 10), _at(MAY_5, 11), _at(MAY_5, 14), _at(MAY_6, 10), _at(MAY_6, 11),
]  # fmt: skip


def _refusals(run: RunState) -> list[str]:
    news = [getattr(event, "reason", "") for event in run.pipeline.allocation.events]
    return [reason for reason in news if "bought too recently" in reason]


def test_shares_bought_today_are_sold_from_the_next_trading_day() -> None:
    """Bought on Thursday the 30th of April; Friday and Monday are holidays; sold on Tuesday."""

    record = _share(resale=NEXT_DAY)
    plan = {1: [(DELTA, "100")], 2: [(DELTA, "-100")], 3: [(DELTA, "-100")], 4: [(DELTA, "-100")]}
    run = _run(record, ACROSS_A_HOLIDAY, plan)
    fills = run.pipeline.fills
    assert _filled(run) == [100, -100]
    assert [fill.filled_at for fill in fills] == [_at(APRIL_30, 11), _at(MAY_5, 11)]
    # The same strategy where the venue lets it: out within the hour.
    free = _run(_share(), ACROSS_A_HOLIDAY, plan)
    assert [fill.filled_at for fill in free.pipeline.fills][:2] == [
        _at(APRIL_30, 11), _at(APRIL_30, 14),
    ]  # fmt: skip


def test_what_was_held_before_stays_saleable() -> None:
    """Three hundred from before, two hundred more today: three hundred may be sold today."""

    record = _share(resale=NEXT_DAY)
    plan = {
        1: [(DELTA, "300")],
        4: [(DELTA, "200")],
        5: [(DELTA, "-400")],  # refused: a hundred of it was bought an hour ago
        6: [(DELTA, "-300")],
        7: [(DELTA, "-200")],
    }
    run = _run(record, ACROSS_A_HOLIDAY, plan)
    assert _filled(run) == [300, 200, -300, -200]


def test_a_target_goes_as_far_as_the_venue_lets_it() -> None:
    record = _share(resale=NEXT_DAY)
    plan = {1: [(DELTA, "300")], 4: [(DELTA, "200")], 5: [(TARGET, "0")], 7: [(TARGET, "0")]}
    run = _run(record, ACROSS_A_HOLIDAY, plan)
    assert _filled(run) == [300, 200, -300, -200]
    none = _run(record, ACROSS_A_HOLIDAY, {1: [(DELTA, "100")], 2: [(TARGET, "0")]})
    assert _filled(none) == [100]
    assert len(_refusals(none)) == 1


def test_a_strategy_reads_what_it_may_sell() -> None:
    record = _share(resale=NEXT_DAY)
    plan = {1: [(DELTA, "300")], 4: [(DELTA, "200")]}
    inputs = family(
        [record], _bars(record.asset_id, ACROSS_A_HOLIDAY),
        lambda: _Asks(record.asset_id, plan), subscriptions=("bars",),
        timing=FillTiming.NEXT_EVENT, configure=_configured(lambda config: config),
    )  # fmt: skip
    state = inputs.strategies()
    run = BacktestEngine.run(inputs.config, inputs.dataset, state, inputs.contexts).run
    asked = run.pipeline.strategy.strategies[SID].instance
    assert isinstance(asked, _Asks)
    assert asked.told == ["0", "0", "0", "300.000000", "300.000000", "300.000000",
                    "500.000000", "500.000000"]  # fmt: skip


def test_a_day_of_a_split_restates_what_is_held_back() -> None:
    """Sold from the second day after: a hundred, split two for one overnight, is two hundred."""

    record = _share(resale=SettlementRule(SettlementBasis.TRADING_DAYS, 2))
    split = ScheduledSplit(Split(record.asset_id, D(2)), _at(MAY_5, 9))
    plan = {1: [(DELTA, "100")], 4: [(DELTA, "-100")], 7: [(DELTA, "-200")]}
    run = _run(record, ACROSS_A_HOLIDAY, plan, schedule=RunSchedule.of(splits=[split]))
    assert _filled(run) == [100, -200]
    assert run.pipeline.fills[-1].filled_at == _at(MAY_6, 11)


def test_a_bounded_ledger_keeps_what_may_not_be_sold_yet() -> None:
    """Many trades of another instrument do not make the run forget this one's purchase."""

    record = _share(resale=NEXT_DAY)
    other = InstrumentRecord("600001", AssetType.EQUITY, "XSHG", "USD")
    stamps = [_at(MONDAY, 10) + 60 * n for n in range(60)]
    data = sorted(
        _bars(record.asset_id, stamps) + _bars(other.asset_id, stamps), key=lambda b: b.timestamp
    )

    class Busy(BaseStrategy):
        def __init__(self) -> None:
            self._seen = 0

        def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
            self._seen += 1
            at = event.timestamp
            if self._seen == 1:
                return (Intent(SID, record.asset_id, D(100), timestamp=at),)
            if event.bar.asset_id == other.asset_id:
                side = 1 if self._seen % 4 else -1
                return (Intent(SID, other.asset_id, D(side), timestamp=at),)
            if self._seen > 80:
                return (Intent(SID, record.asset_id, D(-100), timestamp=at),)
            return ()

        def strategy_state_version(self) -> int:
            return 1

        def capture_state(self) -> Any:
            return self._seen

        def restore_state(self, payload: Any, version: int) -> None:
            self._seen = payload

    def bounded(config: RunConfig) -> RunConfig:
        pipeline = replace(config.pipeline, retention=RetentionPolicy(results=2, audit_events=2))
        return replace(config, pipeline=pipeline, compile_analytics=False)

    inputs = family(
        [record, other], data, Busy, subscriptions=("bars",), timing=FillTiming.NEXT_EVENT,
        configure=_configured(bounded),
    )  # fmt: skip
    run = through_every_driver(inputs)
    assert run.pipeline.fills.dropped
    assert run.pipeline.portfolio.positions[record.asset_id].quantity == 100


def test_a_venue_with_no_calendar_is_asked_for_one() -> None:
    record = _share(resale=NEXT_DAY)
    plan = {1: [(DELTA, "100")], 2: [(DELTA, "-100")]}
    inputs = family(
        [record], _bars(record.asset_id, ACROSS_A_HOLIDAY),
        lambda: _Asks(record.asset_id, plan), subscriptions=("bars",),
    )  # fmt: skip
    run = BacktestEngine.run(inputs.config, inputs.dataset, inputs.strategies(), inputs.contexts)
    (failure,) = run.run.strategy_failures
    assert "no calendar is declared for XSHG" in failure.error


# --------------------------------------------------------------------------- #
# Written down
# --------------------------------------------------------------------------- #


def test_both_are_written_only_where_they_are_stated() -> None:
    stated = registry_of(_share(resale=NEXT_DAY))
    payload = json.loads(serialize(capture(stated)))
    assert payload["schema_version"] == INSTRUMENT_SNAPSHOT_SCHEMA == 6
    (entry,) = payload["instruments"]
    assert entry["resale"] == {"basis": "TRADING_DAYS", "offset_days": 1}
    assert entry["economics"]["lot"]["closes_remainder"] is True
    back = restore(from_primitives(payload))
    assert back.instruments == stated.instruments
    assert back.resold == stated.resold

    plain = json.loads(serialize(capture(registry_of(_share(lot=LotSpecification(D(1), D(1)))))))
    assert plain["schema_version"] == 4
    assert "resale" not in plain["instruments"][0]
    assert set(plain["instruments"][0]["economics"]["lot"]) == {"lot_size", "minimum_quantity"}


def test_a_run_saved_before_the_shares_may_be_sold_goes_on_holding_them() -> None:
    record = _share(resale=NEXT_DAY)
    plan = {1: [(DELTA, "100")], 3: [(DELTA, "-100")], 4: [(DELTA, "-100")]}
    inputs = family(
        [record], _bars(record.asset_id, ACROSS_A_HOLIDAY),
        lambda: _Asks(record.asset_id, plan), subscriptions=("bars",),
        timing=FillTiming.NEXT_EVENT, configure=_configured(lambda config: config),
    )  # fmt: skip
    whole = digest_run(inputs.uninterrupted()).result_id
    for after in range(1, len(ACROSS_A_HOLIDAY)):
        text = serialize(capture_replay(inputs.paused(after)))
        resumed = inputs.resumed(replay_from_primitives(deserialize(text)))
        assert digest_run(resumed).result_id == whole
