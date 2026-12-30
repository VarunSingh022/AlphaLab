"""An instrument's terms, and a venue's week, change on the day they changed (V45-F08, ADR-0107).

* United States shares settled two business days after the trade until 27 May 2024, and one day
  after from the 28th (SEC, rule 15c6-1). 27 May 2024 was Memorial Day.
* Tel Aviv traded Sunday to Thursday until 4 January 2026, and Monday to Friday from the 5th
  (Globes, 5 January 2026).

A record said one thing for the whole of a run, and a calendar one week, so a backtest across
either date was wrong on one side of it.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from alphalab.allocation.budget import CapitalBudget
from alphalab.backtesting import BacktestEngine, RunSchedule
from alphalab.backtesting.replay_snapshot import capture as capture_replay
from alphalab.backtesting.replay_snapshot import from_primitives as replay_from_primitives
from alphalab.common.order_terms import OrderTerms
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.conventions.lot import LotSpecification
from alphalab.conventions.settlement import SettlementBasis, SettlementRule
from alphalab.conventions.tick import TickSchedule
from alphalab.core.enums import AssetType
from alphalab.data.calendar import MarketCalendar, SessionWindow
from alphalab.execution.policy import FillTiming
from alphalab.instrument.exceptions import InstrumentInputError
from alphalab.instrument.margin import MarginBasis, MarginTerms
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.revision import TermsRevision
from alphalab.instrument.snapshot import capture, from_primitives, registry_digest, restore
from alphalab.lifecycle import digest_run
from alphalab.market.bar import Bar, TimeFrame
from alphalab.persistence import deserialize, serialize
from alphalab.portfolio.settlement import SETTLES_AT
from alphalab.risk.limits import MarginLimit
from alphalab.runtime import VenueCalendars
from alphalab.runtime import snapshot as pipeline_snapshot
from alphalab.runtime.run import RunConfig, RunState
from alphalab.strategy.events import Intent, IntentKind, TimerEvent
from alphalab.strategy.protocol import BaseStrategy
from tests.integration.families import SID, family, through_every_driver
from tests.integration.harness import registry_of

D = Decimal
NEW_YORK = ZoneInfo("America/New_York")
WEEKDAYS = (SessionWindow(time(9, 30), time(16)),)
NYSE = MarketCalendar(
    "XNYS", "America/New_York", dict.fromkeys(range(5), WEEKDAYS), frozenset({date(2024, 5, 27)})
)
CASH = InstrumentEconomics(D(1), SettlementModel.CASH_EQUITY)


def _days(n: int) -> SettlementRule:
    return SettlementRule(SettlementBasis.TRADING_DAYS, n)


def _ny(day: date, hour: int = 16, minute: int = 0) -> float:
    return datetime.combine(day, time(hour, minute), tzinfo=NEW_YORK).timestamp()


class _Asks(BaseStrategy):
    """Asks at the ``n``-th bar, and keeps what it was shown of its instrument there."""

    def __init__(self, asset: str, plan: Mapping[int, Sequence[Intent]], show: Any = None) -> None:
        self._asset, self._plan, self._show, self._seen = asset, plan, show, 0
        self.shown: list[Any] = []
        self.refused: list[str] = []

    def _next(self, context: Any, at: float) -> Iterable[Intent]:
        self._seen += 1
        if self._show is not None:
            self.shown.append(self._show(context.universe.instrument(self._asset)))
        return tuple(replace(i, timestamp=at) for i in self._plan.get(self._seen, ()))

    def on_bar(self, context: Any, event: Any) -> Iterable[Intent]:
        return self._next(context, event.timestamp)

    def on_timer(self, context: Any, event: Any) -> Iterable[Intent]:
        return self._next(context, event.timestamp)

    def on_order(self, context: Any, event: Any) -> Iterable[Intent]:
        if event.reason:
            self.refused.append(event.reason)
        return ()

    def strategy_state_version(self) -> int:
        return 1

    def capture_state(self) -> Any:
        return [self._seen, self.shown, self.refused]

    def restore_state(self, payload: Any, version: int) -> None:
        self._seen, self.shown, self.refused = payload[0], list(payload[1]), list(payload[2])


def _bars(asset: str, stamps: Iterable[float], prices: Iterable[str] | None = None) -> list[Bar]:
    stamps = list(stamps)
    held = ["10"] * len(stamps) if prices is None else list(prices)
    return [
        Bar(asset, at, *(D(p),) * 4, D(10**7), None, None, TimeFrame.D1)
        for at, p in zip(stamps, held, strict=True)
    ]


def _inputs(
    record: InstrumentRecord,
    data: Sequence[Bar],
    make: Callable[[], _Asks],
    *,
    calendars: VenueCalendars | None = None,
    schedule: RunSchedule | None = None,
    timing: FillTiming = FillTiming.SAME_EVENT,
    **changes: Any,
) -> Any:
    def configure(config: RunConfig) -> RunConfig:
        held = replace(
            config.pipeline, calendars=calendars or VenueCalendars({"XNYS": NYSE}), **changes
        )
        return replace(config, pipeline=held)

    return family(
        [record], data, make, subscriptions=("bars", "orders", "timers"), timing=timing,
        schedule=schedule or RunSchedule(), configure=configure,
    )  # fmt: skip


def _order(record: InstrumentRecord, quantity: str, limit: str | None = None) -> Intent:
    terms = OrderTerms() if limit is None else OrderTerms.limit(D(limit))
    return Intent(SID, record.asset_id, D(quantity), terms=terms, kind=IntentKind.DELTA)


def _own(run: RunState) -> _Asks:
    held = run.pipeline.strategy.strategies[SID].instance
    assert isinstance(held, _Asks)
    return held


# --------------------------------------------------------------------------- #
# Settlement, across the change of 28 May 2024
# --------------------------------------------------------------------------- #

TRADED = [date(2024, 5, d) for d in (23, 24, 28, 29, 30, 31)] + [date(2024, 6, 3)]


def _american(*revisions: TermsRevision) -> InstrumentRecord:
    return InstrumentRecord(
        "SPY", AssetType.EQUITY, "XNYS", "USD", economics=CASH, settlement=_days(2),
        revisions=revisions,
    )  # fmt: skip


ONE_DAY = TermsRevision(_ny(date(2024, 5, 28), 0), settlement=_days(1))


def _settles(run: RunState) -> list[str]:
    """The local date each trade settles on, in the order they were made."""

    made = [entry.metadata.get(SETTLES_AT) for entry in run.pipeline.portfolio.ledger.transactions]
    return [
        datetime.fromtimestamp(float(at), NEW_YORK).date().isoformat()
        for at in made
        if at is not None
    ]


def test_a_trade_keeps_the_cycle_of_the_day_it_was_made() -> None:
    """Friday the 24th settles in two days, past a holiday, and Tuesday the 28th in one.

    Both settle on Wednesday the 29th: the day the American market settled two days' trades.
    """

    record = _american(ONE_DAY)
    data = _bars(record.asset_id, [_ny(day) for day in TRADED])
    plan = {n: [_order(record, "100")] for n in (1, 2, 3, 4)}
    run = through_every_driver(_inputs(record, data, lambda: _Asks(record.asset_id, plan)))
    assert _settles(run) == ["2024-05-28", "2024-05-29", "2024-05-29", "2024-05-30"]
    before = _inputs(_american(), data, lambda: _Asks(record.asset_id, plan))
    assert _settles(through_every_driver(before)) == [
        "2024-05-28", "2024-05-29", "2024-05-30", "2024-05-31",
    ]  # fmt: skip


def test_a_run_saved_before_the_change_takes_it_up_after() -> None:
    record = _american(ONE_DAY)
    data = _bars(record.asset_id, [_ny(day) for day in TRADED])
    plan = {n: [_order(record, "100")] for n in (1, 2, 3, 4)}
    inputs = _inputs(record, data, lambda: _Asks(record.asset_id, plan))
    whole = digest_run(inputs.uninterrupted()).result_id
    for after in range(1, len(data)):
        text = serialize(capture_replay(inputs.paused(after)))
        resumed = inputs.resumed(replay_from_primitives(deserialize(text)))
        assert digest_run(resumed).result_id == whole, after


# --------------------------------------------------------------------------- #
# A lot, a tick, a least order
# --------------------------------------------------------------------------- #

START = datetime(2025, 3, 3, 21, tzinfo=UTC).timestamp()
DAY = 86_400.0
ALWAYS = MarketCalendar.continuous("ALWAYS", "UTC")
OPEN = VenueCalendars({"XSYN": ALWAYS})
HUNDREDS = InstrumentEconomics(
    D(1), SettlementModel.CASH_EQUITY, lot=LotSpecification(D(100), D(100))
)


def _share(
    *revisions: TermsRevision,
    economics: InstrumentEconomics | None = HUNDREDS,
    tick: TickSchedule | None = None,
) -> InstrumentRecord:
    return InstrumentRecord(
        "SYN", AssetType.EQUITY, "XSYN", "USD", economics=economics, tick=tick,
        revisions=revisions,
    )  # fmt: skip


def _daily(record: InstrumentRecord, n: int = 6) -> list[Bar]:
    return _bars(record.asset_id, [START + k * DAY for k in range(n)])


def _sizes(run: RunState) -> list[int]:
    return [int(f.quantity if f.side.name == "BUY" else -f.quantity) for f in run.pipeline.fills]


def test_a_lot_cut_while_a_position_is_open_is_the_lot_from_then_on() -> None:
    """A hundred held in lots of a hundred; from the third day in tens, and 130 is an order."""

    tens = TermsRevision(START + 2 * DAY, lot=LotSpecification(D(10), D(10)))
    record = _share(tens)
    plan = {
        1: [_order(record, "100")],
        2: [_order(record, "130")],  # still in hundreds: refused
        3: [_order(record, "130")],
        4: [_order(record, "-230")],
    }
    run = through_every_driver(
        _inputs(record, _daily(record), lambda: _Asks(record.asset_id, plan), calendars=OPEN)
    )
    assert _sizes(run) == [100, 130, -230]
    assert not run.pipeline.portfolio.positions


def test_a_tick_narrowed_admits_a_price_it_refused() -> None:
    half = TermsRevision(START + 2 * DAY, tick=TickSchedule.flat(D("0.005")))
    record = _share(half, tick=TickSchedule.flat(D("0.01")))
    offer = [_order(record, "100", limit="10.005")]
    plan = {2: offer, 3: offer}
    run = through_every_driver(
        _inputs(record, _daily(record), lambda: _Asks(record.asset_id, plan), calendars=OPEN)
    )
    assert _sizes(run) == [100]
    (refused,) = _own(run).refused
    assert "10.005" in refused
    assert run.pipeline.fills[0].filled_at == START + 2 * DAY


def test_a_least_order_is_asked_from_the_day_it_is_stated() -> None:
    least = TermsRevision(START + 2 * DAY, minimum_notional=D(1500))
    record = _share(least)
    plan = {n: [_order(record, "100")] for n in (1, 3)}
    run = through_every_driver(
        _inputs(record, _daily(record), lambda: _Asks(record.asset_id, plan), calendars=OPEN)
    )
    assert _sizes(run) == [100]


# --------------------------------------------------------------------------- #
# Margin, raised overnight
# --------------------------------------------------------------------------- #


def test_a_margin_raised_overnight_is_called_for_at_the_next_price() -> None:
    """Three contracts on 20,000, at 5,000 and 4,000 a contract, then at 8,000 and 7,000.

    Nothing moved but the clearing house's requirement: 21,000 to keep what 20,000 holds. One
    is sold, since two may be kept on 16,000.
    """

    before = MarginTerms(MarginBasis.PER_CONTRACT, D(5000), D(4000))
    after = MarginTerms(MarginBasis.PER_CONTRACT, D(8000), D(7000))
    future = InstrumentRecord(
        "ES", AssetType.FUTURE, "XSYN", "USD",
        economics=InstrumentEconomics(D(100), SettlementModel.FUTURES_VARIATION), margin=before,
        revisions=(TermsRevision(START + 2.5 * DAY, margin=after),),
    )  # fmt: skip

    def run_of(record: InstrumentRecord) -> RunState:
        plan = {1: [_order(record, "3")]}
        inputs = _inputs(
            record, _daily(record), lambda: _Asks(record.asset_id, plan), calendars=OPEN,
            timing=FillTiming.NEXT_EVENT, starting_cash=D(20_000),
            budget=CapitalBudget(D(10**7), D(10**7), strategy_budgets={SID: D(10**7)}),
        )  # fmt: skip
        held = inputs.config.pipeline
        loose = replace(held.risk_limits, margin=MarginLimit(D(1000)))
        config = replace(inputs.config, pipeline=replace(held, risk_limits=loose))
        return through_every_driver(replace(inputs, config=config))

    assert _sizes(run_of(future)) == [3, -1]
    assert _sizes(run_of(replace(future, revisions=()))) == [3]


# --------------------------------------------------------------------------- #
# What a strategy is shown, and when a change is taken up
# --------------------------------------------------------------------------- #


def test_a_strategy_is_shown_the_terms_in_effect_and_none_to_come() -> None:
    first = TermsRevision(START + 2 * DAY, lot=LotSpecification(D(10), D(10)))
    second = TermsRevision(START + 4 * DAY, lot=LotSpecification(D(1), D(1)))
    record = _share(second, first)
    assert record.revisions == (first, second)  # held in the order they take effect

    def show(held: InstrumentRecord) -> list[str]:
        assert held.economics is not None and held.economics.lot is not None
        return [str(held.economics.lot.lot_size), str(len(held.revisions))]

    asks = _inputs(record, _daily(record), lambda: _Asks(record.asset_id, {}, show), calendars=OPEN)
    run = BacktestEngine.run(asks.config, asks.dataset, asks.strategies(), asks.contexts).run
    assert _own(run).shown == [["100", "0"]] * 2 + [["10", "0"]] * 2 + [["1", "0"]] * 2


def test_a_change_between_two_prices_is_in_effect_at_a_timer_after_it() -> None:
    tens = TermsRevision(START + 0.5 * DAY, lot=LotSpecification(D(10), D(10)))
    record = _share(tens)
    timers = [TimerEvent(f"T-{part}", START + part * DAY, "T", "once") for part in (0.4, 0.6)]
    schedule = RunSchedule.of(timers=timers)
    plan = {n: [_order(record, "30")] for n in (2, 3)}
    run = through_every_driver(
        _inputs(
            record, _daily(record), lambda: _Asks(record.asset_id, plan), calendars=OPEN,
            schedule=schedule,
        )
    )  # fmt: skip
    assert _sizes(run) == [30]


# --------------------------------------------------------------------------- #
# A trading week that moved
# --------------------------------------------------------------------------- #


def test_a_market_whose_week_moved_trades_the_week_it_had() -> None:
    """Tel Aviv: Sunday the 4th of January 2026 was a session, and so was Friday the 9th."""

    hours = (SessionWindow(time(10), time(17)),)
    calendar = MarketCalendar(
        "XTAE", "Asia/Jerusalem", dict.fromkeys((6, 0, 1, 2, 3), hours),
        later_weeks={date(2026, 1, 5): dict.fromkeys(range(5), hours)},
    )  # fmt: skip
    days = [date(2026, 1, n) for n in range(1, 17)]
    assert [day.day for day in days if calendar.is_trading_day(day)] == [
        1, 4, 5, 6, 7, 8, 9, 12, 13, 14, 15, 16,
    ]  # fmt: skip
    # Two days after Thursday the 1st is Monday the 5th; one after Friday the 9th, the 12th.
    assert calendar.add_trading_days(date(2026, 1, 1), 2) == date(2026, 1, 5)
    assert calendar.add_trading_days(date(2026, 1, 9), 1) == date(2026, 1, 12)
    assert calendar.week_of(date(2026, 1, 4)) is calendar.weekly_sessions

    venues = VenueCalendars({"XTAE": calendar})
    share = _share()
    asks = _inputs(share, _daily(share), lambda: _Asks(share.asset_id, {}), calendars=venues)
    run = BacktestEngine.run(asks.config, asks.dataset, asks.strategies(), asks.contexts).run
    payload = deserialize(serialize(pipeline_snapshot.capture(run.pipeline)))
    assert payload["schema_version"] == 11
    assert pipeline_snapshot.from_primitives(payload).config.calendars == venues


# --------------------------------------------------------------------------- #
# Written down
# --------------------------------------------------------------------------- #


def test_revisions_are_written_only_where_there_are_any() -> None:
    margin = MarginTerms(MarginBasis.VALUE_RATE, D("0.6"), D("0.4"))
    everything = TermsRevision(
        START, TickSchedule.flat(D("0.05")), LotSpecification(D(10), D(20), True), D("5.5"),
        _days(1), margin, _days(0),
    )  # fmt: skip
    registry = registry_of(_share(everything, TermsRevision(START + 1, resale=_days(2))))
    payload = json.loads(serialize(capture(registry)))
    assert payload["schema_version"] == 6
    back = restore(from_primitives(payload))
    assert back.instruments == registry.instruments
    assert back.revised == registry.revised

    plain = json.loads(serialize(capture(registry_of(_share()))))
    assert plain["schema_version"] == 4
    assert "revisions" not in plain["instruments"][0]


def test_a_registry_is_written_as_it_was_declared_whatever_the_day() -> None:
    declared = registry_of(_share(TermsRevision(START, lot=LotSpecification(D(10), D(10)))))
    now = declared.in_effect(START)
    (record,) = now.instruments.values()
    assert record.economics is not None and record.economics.lot is not None
    assert record.economics.lot.lot_size == 10
    assert record.revisions == ()
    assert now.declared is declared
    assert now.in_effect(START + 1) is now
    assert registry_digest(now) == registry_digest(declared)
    assert now.in_effect(START - 1).instruments == declared.in_effect(START - 1).instruments
    plain = registry_of(_share())
    assert plain.in_effect(START) is plain


def test_what_cannot_be_revised_is_refused() -> None:
    with pytest.raises(InstrumentInputError, match="states nothing that changed"):
        TermsRevision(START)
    with pytest.raises(InstrumentInputError, match="an instant in Unix seconds"):
        TermsRevision(float("nan"), settlement=_days(1))
    with pytest.raises(InstrumentInputError, match="lot is a LotSpecification or None"):
        TermsRevision(START, lot=D(10))  # type: ignore[arg-type]
    twice = TermsRevision(START, settlement=_days(1)), TermsRevision(START, resale=_days(1))
    with pytest.raises(InstrumentInputError, match="two revisions at"):
        _share(*twice)
    with pytest.raises(InstrumentInputError, match="declares no economics"):
        _share(TermsRevision(START, minimum_notional=D(5)), economics=None)
