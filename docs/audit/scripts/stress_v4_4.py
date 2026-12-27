"""The v4.4 programme's stress run: v4.3's scenarios, and one per workstream that needs one.

Kept for provenance and re-runnable, not run by the suite (it takes minutes)::

    PYTHONHASHSEED=0 python docs/audit/scripts/stress_v4_4.py [scenario ...]

The scenarios of ``stress_v4_3.py`` -- and through it every earlier
programme's -- are re-run as they were written. Each v4.4 scenario asserts its
outcome as well as printing its cost, in CPU seconds by ``time.process_time``,
as the earlier programmes measured.

``overnight_book`` (W11, ADR-0080)
            Book a two-year and a ten-year SOFR OIS -- quarterly, compounded in
            arrears, paid two business days late -- from every business day's
            published rate: the booking must cost about the same per year, and
            every coupon pays on its payment day. Then value a thirty-year
            compounded swap, no rate yet published, beside the same swap read
            as a term rate: the projected days must telescope to the period
            forwards, the two values within 1e-9 of each other.
``captured_pauses`` (W05, FUT-049)
            Capture a replay of 800 records, then the same replay paused every
            fortieth record and resumed through its checkpoint each time: the
            resumed capture's record must be the uninterrupted one's. What a
            pause costs is printed, early and late: it grows with the state the
            checkpoint carries -- the run's history and the capture's series and
            trace -- as every checkpoint's does (2026-12-20: 0.09 s at the
            fortieth record, 0.61 s at the 760th).
``note_book`` (W10, FUT-055)
            Build the payments of 200 and then 1,000 five-year notes, each with
            quarterly barrier coupons and early redemptions: every note settles
            exactly once, and the cost of a note stays flat as the book grows.
``watched_book`` (W22, ADR-0083)
            Three contracts read from a published figure for every business
            day, two years and then ten: a note on the worst of three watched
            continuously, touched on its last day; a loan marked each day; and an
            index of 125 names, thirty in default. Each is held to an
            independent count of the same figures, and a year of each must cost
            about the same however long the contract.
``walked_book`` (W25, ADR-0086)
            Orders for half of what a side displays, every tenth book, walked
            price after price: over 2,000 and then 8,000 books of ten prices, over
            books of a hundred prices, and over 400 instruments. Every execution is
            held to an account of its own of what each book displayed and what had
            been taken of it, and a book must cost about the same however long the
            feed and however many the instruments.
``recorded_queue`` (W26, ADR-0087)
            Bids resting among the orders of an order-by-order feed: over 4,000 and
            then 16,000 events of a book of 200 orders, over a book of 8,000, and
            over 400 instruments. Every execution is held to lists of the orders at
            each price, the run's in their places, and an event must cost about the
            same however long the feed and however many the orders and instruments.
``limited_books`` (W27, ADR-0088)
            Books of 20 and then 60 assets built within limits on their volatility,
            on one half's and on turnover -- the most diversified, the nearest to its
            risk budgets with half of them short, and mean-variance -- each limit
            what a book halfway to the least variance has, so that every problem has
            an answer. Each answer's first-order condition is handed to the linear
            program, a method of its own, which must find nothing allowed that is
            better.
``long_order_book`` (W28, ADR-0089)
            A run that bounds its histories places 200,000 orders, five of them
            resting from its first records to its last. Every fortieth is asked
            for again at the end: it and its report must read as they did when it
            closed, the report must book nothing when it is delivered again, and a
            new fill must be refused. An order must cost about the same late in the
            run as early, and what is kept of a closed one, its places in every
            index included, no more than 360 bytes.
``nanosecond_race`` (W31, ADR-0092)
            Two feeds stamped 1 to 400 nanoseconds apart, merged into one order: over
            6,000 and then 24,000 records, an order at every sixth of the one that
            takes 350 nanoseconds to reach the other, stopped half way and finished
            from its file. Every fill is held to an integer count of the stamps, kept
            here: no float tells most of them apart. A record must cost about the same
            however long the feeds.
``bracketed_book`` (W34, ADR-0099)
            A bracket kept in place over 2,000 and then 8,000 bars, each order given a
            tenth of a bar's volume, so that the target and the stop fill in parts: every
            fill, and the cash, is what a bracket kept by hand from the same bars has.
``margined_book`` (W34, ADR-0097)
            Ten shares bought on half their value, falling together and called again and
            again over 2,020 and then 8,020 quotes: every call and every forced sale is what
            the same account works out for itself from the terms.
``order_flow`` (W34, ADR-0100)
            A strategy reads every order of an order-by-order feed at each of 4,000 and
            then 16,000 events, and trades on which were withdrawn and which were traded
            with: what it read is a book kept outside, and what it traded follows.
``heard_session`` (W34, ADR-0098)
            A session at a stand-in venue that makes a backtest's fills, over 300 and then
            1,200 quotes: its strategy is told, and asks for, what it was in the backtest.
``moved_capital`` (W34, ADR-0096)
            Capital moved between two strategies every third day, over 1,000 and then 4,000
            days: each holds half of what it was last given, from the next day on.
``corrupt_payloads`` (W14, PER-011)
            Corrupt every frozen v4.2.1, v4.3.0 and v4.4.0 payload one change at a time
            -- each field removed, retyped and given a value no state holds, two
            hundred fields a payload -- and decode each: every one must be read
            or refused by its decoder's declared error.
"""

from __future__ import annotations

import importlib.util
import json
import math
import random
import sys
import time
from bisect import bisect_left
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date, datetime, timedelta
from datetime import time as clock
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

if TYPE_CHECKING:
    from alphalab.rates import SwapTerms

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


V43 = _load("stress_v4_3", Path(__file__).with_name("stress_v4_3.py"))

D = Decimal
NY = ZoneInfo("America/New_York")


class _Weekdays:
    calendar_id = "USGS"

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5


_CALENDARS = {"USGS": _Weekdays()}


def _business_days(first: date, last: date) -> list[date]:
    days, day = [], first
    while day <= last:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def _ois(years: int, start: date) -> SwapTerms:
    from alphalab.conventions import BusinessDayConvention, DayCount, Tenor
    from alphalab.rates import CompoundedInArrears, FixedLeg, FloatingLeg, LegSchedule, SwapTerms

    schedule = LegSchedule(
        Tenor.parse("3M"), BusinessDayConvention.MODIFIED_FOLLOWING, ("USGS",), False, 2
    )
    return SwapTerms(
        "USD",
        start,
        Tenor.parse(f"{years}Y"),
        FixedLeg(D("1"), D("0.035"), DayCount.ACT_360, schedule),
        FloatingLeg(
            D("1"),
            "USD-SOFR",
            D("0"),
            DayCount.ACT_360,
            schedule,
            0,
            "FRBNY",
            CompoundedInArrears(),
        ),
    )


def _booked(years: int) -> tuple[float, int]:
    from alphalab.backtesting.rates_payments import PaymentTime, PublishedFixing, rates_payments
    from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
    from alphalab.core.enums import AssetType
    from alphalab.instrument.record import InstrumentRecord

    start = date(2026, 1, 5)
    terms = _ois(years, start)
    days = _business_days(start - timedelta(days=10), start + timedelta(days=366 * years + 30))
    fixings = [
        PublishedFixing(
            "USD-SOFR",
            day,
            D("0.035") + D("0.0001") * (index % 7),
            datetime.combine(day + timedelta(days=1), clock(8), tzinfo=NY).timestamp(),
        )
        for index, day in enumerate(days)
    ]
    end = start + timedelta(days=366 * years + 20)
    record = InstrumentRecord(
        f"OIS-{years}Y",
        AssetType.SWAP,
        "XOTC",
        "USD",
        economics=InstrumentEconomics(
            D("1"), SettlementModel.CASH_EQUITY, allows_negative_prices=True
        ),
        # Stops trading at its start: the booking, not the trading, is measured.
        last_trade_at=datetime.combine(start, clock(17), tzinfo=NY).timestamp(),
        terms=terms,
    )
    paid = PaymentTime("America/New_York", clock(17))
    begun = time.process_time()
    payments = rates_payments(
        record,
        _CALENDARS,
        paid,
        start=datetime.combine(start, clock(10), tzinfo=NY).timestamp(),
        end=datetime.combine(end, clock(18), tzinfo=NY).timestamp(),
        fixings=fixings,
    )
    spent = time.process_time() - begun
    return spent, len(payments.distributions)


def scenario_overnight_book() -> None:
    from alphalab.conventions import DayCount
    from alphalab.rates import value_swap
    from alphalab.rates.curve import DiscountCurve, Interpolation, Pillar

    print("overnight_book (W11, ADR-0080)")
    short, coupons_short = _booked(2)
    long, coupons_long = _booked(10)
    print(
        f"  2 years: {coupons_short} coupons in {short:.3f}s; "
        f"10 years: {coupons_long} in {long:.3f}s"
    )
    assert coupons_short == 8 and coupons_long == 40, "one netted coupon a quarter"
    per_year = (long / 10) / (short / 2)
    print(f"  cost a year, 10 against 2: {per_year:.2f}x")
    assert per_year < 2.0, "booking costs about the same per year"

    anchor = date(2026, 1, 2)
    pillars = tuple(
        Pillar(date(2026 + k, 1, 2), math.exp(-0.035 * k * 365.25 / 365.0)) for k in range(1, 32)
    )
    curve = DiscountCurve(
        "OIS",
        "USD",
        anchor,
        DayCount.ACT_365_FIXED,
        pillars,
        Interpolation.LOG_LINEAR_DISCOUNT,
        None,
    )
    terms = _ois(30, date(2026, 1, 5))
    term_terms = replace(
        terms,
        floating=replace(terms.floating, compounding=None),
    )
    begun = time.process_time()
    compounded = value_swap(
        terms, discount=curve, projection=curve, calendars=_CALENDARS, fixings={}
    )
    spent = time.process_time() - begun
    as_term = value_swap(
        term_terms, discount=curve, projection=curve, calendars=_CALENDARS, fixings={}
    )
    print(
        f"  30-year compounded swap valued in {spent:.3f}s; against a term read: "
        f"{abs(compounded.value - as_term.value):.2e}"
    )
    assert abs(compounded.value - as_term.value) < 1e-9, "projected days telescope"


def scenario_captured_pauses() -> None:
    from alphalab.backtesting.capture import (
        EVERY_INSTANT,
        CapturedReplay,
        CaptureSpec,
        CashFlows,
        Costs,
        Insolvency,
        ReturnExtractor,
        resume_captured_replay,
        run_captured_replay,
    )
    from alphalab.backtesting.replay import PausedReplay
    from tests.integration import replay_workload as workload
    from tests.integration.harness import context_factory

    print("captured_pauses (W05, FUT-049)")
    instants = 400
    spec = CaptureSpec(
        ReturnExtractor(
            grid=EVERY_INSTANT,
            costs=Costs.NET,
            cash_flows=CashFlows.INCLUDED,
            currency="USD",
            insolvency=Insolvency.REFUSE,
        ),
        trace=True,
    )
    begun = time.process_time()
    reference = run_captured_replay(
        workload.config(),
        workload.dataset(instants),
        workload.strategy_state(),
        context_factory,
        capture=spec,
    )
    uninterrupted = time.process_time() - begun
    assert isinstance(reference, CapturedReplay)
    pauses = tuple(range(40, 2 * instants, 40))
    begun = time.process_time()
    outcome = run_captured_replay(
        workload.config(),
        workload.dataset(instants),
        workload.strategy_state(),
        context_factory,
        capture=spec,
        pause_when=workload.pause_at(*pauses),
    )
    hops: list[float] = []
    while isinstance(outcome, PausedReplay):
        hop = time.process_time()
        outcome = resume_captured_replay(
            workload.round_trip(outcome, instants=instants),
            context_factory,
            pause_when=workload.pause_at(*pauses),
        )
        hops.append(time.process_time() - hop)
    paused = time.process_time() - begun
    print(
        f"  {2 * instants} records: uninterrupted {uninterrupted:.2f}s, {len(hops)} pauses "
        f"{paused:.2f}s"
    )
    assert len(hops) == len(pauses)
    assert outcome.record == reference.record, "every pause resumes to the same capture"
    early, late = sum(hops[:4]) / 4, sum(hops[-4:]) / 4
    print(f"  a pause early {early:.3f}s, late {late:.3f}s")


def _notes(count: int) -> tuple[float, int]:
    from alphalab.backtesting.contract_payments import PublishedPrice, structured_note_payments
    from alphalab.backtesting.rates_payments import PaymentTime
    from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
    from alphalab.core.enums import AssetType
    from alphalab.instrument.record import InstrumentRecord
    from alphalab.rates import NoteAutocall, NoteCoupon, PayoffSegment, StructuredNoteTerms

    paid = PaymentTime("America/New_York", clock(17))
    issue, maturity = date(2025, 1, 15), date(2030, 1, 15)
    quarters = [date(2025 + (3 * k) // 12, 1 + (3 * k) % 12, 15) for k in range(1, 20)]
    rng = random.Random(4404)
    spent, settled = 0.0, 0
    for index in range(count):
        path = [D("100")]
        for _ in quarters:
            path.append((path[-1] * D(str(round(1 + rng.gauss(0.0, 0.08), 4)))).quantize(D("0.01")))
        prices = [
            PublishedPrice(
                "UND", issue, D("100"), datetime.combine(issue, clock(16), tzinfo=NY).timestamp()
            )
        ]
        prices += [
            PublishedPrice(
                "UND", day, level, datetime.combine(day, clock(16), tzinfo=NY).timestamp()
            )
            for day, level in zip(quarters, path[1:], strict=True)
        ]
        prices.append(
            PublishedPrice(
                "UND",
                maturity,
                path[-1],
                datetime.combine(maturity, clock(16), tzinfo=NY).timestamp(),
            )
        )
        terms = StructuredNoteTerms(
            "USD",
            issue,
            maturity,
            D("1000"),
            "UND",
            None,
            tuple(
                NoteCoupon(day, day + timedelta(days=2), D("0.02"), D("0.7")) for day in quarters
            ),
            tuple(
                NoteAutocall(day, day + timedelta(days=2), D("1.1"), D("1")) for day in quarters[3:]
            ),
            maturity,
            (PayoffSegment(D(0), D("0.6"), D(0), D(1)), PayoffSegment(D("0.6"), None, D(1), D(0))),
        )
        record = InstrumentRecord(
            f"NOTE-{index}",
            AssetType.STRUCTURED_NOTE,
            "XOTC",
            "USD",
            economics=InstrumentEconomics(D("10"), SettlementModel.CASH_EQUITY),
            # Stops trading at issue: whenever it ends, it ends after that.
            last_trade_at=datetime.combine(issue, clock(17), tzinfo=NY).timestamp(),
            terms=terms,
        )
        begun = time.process_time()
        payments = structured_note_payments(
            record,
            {},
            paid,
            start=datetime.combine(issue, clock(10), tzinfo=NY).timestamp(),
            end=datetime.combine(maturity + timedelta(days=5), clock(18), tzinfo=NY).timestamp(),
            prices=prices,
        )
        spent += time.process_time() - begun
        settled += len(payments.settlements)
    return spent, settled


def scenario_note_book() -> None:
    print("note_book (W10, FUT-055)")
    small, settled_small = _notes(200)
    large, settled_large = _notes(1_000)
    print(f"  200 notes {small:.2f}s, 1,000 notes {large:.2f}s")
    assert settled_small == 200 and settled_large == 1_000, "every note settles exactly once"
    ratio = (large / 1_000) / (small / 200)
    print(f"  a note's cost, 1,000 against 200: {ratio:.2f}x")
    assert ratio < 1.5, "a note's cost stays flat as the book grows"


def _stamp(day: date, hour: int) -> float:
    return datetime.combine(day, clock(hour), tzinfo=NY).timestamp()


def _watched_note(years: int) -> tuple[float, int]:
    """A worst-of-three note whose third member trades through its barrier on the last day."""

    from alphalab.backtesting import (
        PaymentTime,
        PublishedPrice,
        PublishedRange,
        structured_note_payments,
    )
    from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
    from alphalab.core.enums import AssetType
    from alphalab.instrument.record import InstrumentRecord
    from alphalab.rates import (
        BarrierDirection,
        BarrierObservation,
        BasketMember,
        BasketPerformance,
        NoteBarrier,
        NoteBasket,
        PayoffSegment,
        StructuredNoteTerms,
    )

    issue, last = date(2025, 1, 15), date(2025 + years, 1, 15)
    final = _business_days(issue, last)[-1]
    days = _business_days(issue + timedelta(days=1), final)
    names = ("AAA", "BBB", "CCC")
    worse = (PayoffSegment(D(0), D(1), D(0), D(1)), PayoffSegment(D(1), None, D(1), D(0)))
    terms = StructuredNoteTerms(
        "USD",
        issue,
        final + timedelta(days=2),
        D("1000"),
        NoteBasket(tuple(BasketMember(n, D("100")) for n in names), BasketPerformance.WORST_OF),
        None,
        (),
        (),
        final,
        (PayoffSegment(D(0), None, D(1), D(0)),),
        NoteBarrier(
            D("0.7"),
            BarrierDirection.DOWN,
            BarrierObservation.CONTINUOUS,
            days[0],
            final,
            ("USGS",),
            worse,
        ),
    )
    record = InstrumentRecord(
        "WATCHED",
        AssetType.STRUCTURED_NOTE,
        "XOTC",
        "USD",
        economics=InstrumentEconomics(D("10"), SettlementModel.CASH_EQUITY),
        last_trade_at=_stamp(issue, 17),
        terms=terms,
    )
    ranges = [
        PublishedRange(
            name,
            day,
            D("69") if name == "CCC" and day == final else D("80"),
            D("105"),
            _stamp(day, 18),
        )
        for day in days
        for name in names
    ]
    prices = [PublishedPrice(name, final, D("90"), _stamp(final, 16)) for name in names]
    begun = time.process_time()
    payments = structured_note_payments(
        record,
        _CALENDARS,
        PaymentTime("America/New_York", clock(17)),
        start=_stamp(issue, 10),
        end=_stamp(final + timedelta(days=5), 18),
        prices=prices,
        ranges=ranges,
    )
    spent = time.process_time() - begun
    (settled,) = payments.settlements
    assert settled.settlement.price == D("90"), "touched on its last day, it redeems the worst"
    return spent, len(ranges)


def _marked_loan(years: int) -> tuple[float, int]:
    from alphalab.backtesting import PaymentTime, PublishedPrice, securities_loan_payments
    from alphalab.common.arithmetic import accounting_context
    from alphalab.conventions import BusinessDayConvention, DayCount, Tenor
    from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
    from alphalab.core.enums import AssetType
    from alphalab.instrument.record import InstrumentRecord
    from alphalab.rates import LegSchedule, LoanRevaluation, SecuritiesLoanTerms
    from alphalab.rates.contracts import loan_periods

    start, end = date(2025, 1, 15), _business_days(date(2025, 1, 15), date(2025 + years, 1, 15))[-1]
    terms = SecuritiesLoanTerms(
        currency="USD",
        security="SHARE",
        units=D("1000"),
        value=None,
        fee=D("0.02"),
        day_count=DayCount.ACT_360,
        start=start,
        end=end,
        billing=LegSchedule(
            Tenor.parse("1M"), BusinessDayConvention.MODIFIED_FOLLOWING, ("USGS",), False
        ),
        collateral="cash",
        revaluation=LoanRevaluation(D("1.02"), 1, ("USGS",)),
    )
    record = InstrumentRecord(
        "LOAN",
        AssetType.SECURITIES_LOAN,
        "XOTC",
        "USD",
        economics=InstrumentEconomics(
            D("1"), SettlementModel.CASH_EQUITY, allows_negative_prices=True
        ),
        last_trade_at=_stamp(end, 17),
        terms=terms,
    )
    rng = random.Random(4422)
    days = _business_days(start - timedelta(days=5), end)
    level = {day: D(rng.randint(4000, 6000)) / 100 for day in days}
    prices = [PublishedPrice("SHARE", day, value, _stamp(day, 16)) for day, value in level.items()]
    begun = time.process_time()
    payments = securities_loan_payments(
        record,
        _CALENDARS,
        PaymentTime("America/New_York", clock(17)),
        start=_stamp(start, 10),
        end=_stamp(end, 18),
        prices=prices,
    )
    spent = time.process_time() - begun
    # Independently: each calendar day on the close of the business day before it, or before
    # the last open one where it is shut.
    placed = {day: index for index, day in enumerate(days)}
    with accounting_context():
        total, day = D(0), start
        while day < end:
            opened = day
            while opened.weekday() >= 5:
                opened -= timedelta(days=1)
            total += level[days[placed[opened] - 1]]
            day += timedelta(days=1)
        expected = D("0.02") * D("1020") * total / 360
        booked = sum((d.per_unit for d in payments.distributions), D(0))
        assert abs(booked - expected) < D("1e-20"), "every day of the loan is marked once"
    assert len(payments.distributions) == len(loan_periods(terms, _CALENDARS))
    return spent, (end - start).days


def _index(years: int, names: int, events: int) -> tuple[float, int]:
    from alphalab.backtesting import CreditEvent, PaymentTime, credit_index_payments
    from alphalab.common.arithmetic import accounting_context
    from alphalab.conventions import BusinessDayConvention, DayCount, Tenor
    from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
    from alphalab.core.enums import AssetType
    from alphalab.instrument.record import InstrumentRecord
    from alphalab.rates import (
        CreditIndexTerms,
        FixedLeg,
        IndexConstituent,
        LegSchedule,
        leg_periods,
    )

    start = date(2025, 1, 15)
    weight = D(1) / D(names)
    schedule = LegSchedule(
        Tenor.parse("3M"), BusinessDayConvention.MODIFIED_FOLLOWING, ("USGS",), False
    )
    terms = CreditIndexTerms(
        "USD",
        start,
        Tenor.parse(f"{years}Y"),
        "IDX",
        tuple(IndexConstituent(f"N{k}", weight) for k in range(names)),
        FixedLeg(D("1"), D("0.01"), DayCount.ACT_360, schedule),
    )
    periods = leg_periods(terms.premium, start, terms.length, _CALENDARS)
    end = periods[-1].end
    record = InstrumentRecord(
        "INDEX",
        AssetType.CREDIT_DEFAULT_SWAP,
        "XOTC",
        "USD",
        economics=InstrumentEconomics(
            D("1"), SettlementModel.CASH_EQUITY, allows_negative_prices=True
        ),
        last_trade_at=_stamp(end, 17),
        terms=terms,
    )
    rng = random.Random(4483)
    open_days = _business_days(start + timedelta(days=1), end - timedelta(days=60))
    struck = [
        CreditEvent(f"N{k}", day, D("0.4"), day + timedelta(days=28), _stamp(day, 12))
        for k, day in enumerate(rng.sample(open_days, events))
    ]
    begun = time.process_time()
    payments = credit_index_payments(
        record,
        _CALENDARS,
        PaymentTime("America/New_York", clock(17)),
        start=_stamp(start, 10),
        end=_stamp(end, 18),
        events=struck,
    )
    spent = time.process_time() - begun
    # Independently: every name pays the coupon a day at a time until it goes.
    gone = {event.reference: event.determined_on for event in struck}
    with accounting_context():
        paid = D(0)
        for name in range(names):
            until = gone.get(f"N{name}", end)
            for period in periods:
                span = (min(period.end, until) - period.start).days
                if span > 0:
                    paid += D("0.01") * weight * D(span) / 360
        lost = weight * D(events) * D("0.6")
        booked = sum((d.per_unit for d in payments.distributions), D(0))
        # An accrual's binary year fraction, as every valuation reads it, is the difference.
        assert abs(booked - (lost - paid)) < D("1e-14"), (booked, lost - paid)
    (settled,) = payments.settlements
    assert settled.settlement.price == 0
    return spent, len(periods)


def scenario_watched_book() -> None:
    print("watched_book (W22, ADR-0083)")
    for what, build, rounds in (
        ("a note watched continuously", _watched_note, 12),
        ("a loan marked each day", _marked_loan, 4),
        ("an index of 125 names, thirty in default", lambda y: _index(y, 125, 30), 8),
    ):
        short = min(build(2)[0] for _ in range(rounds))
        long, read = min(build(10) for _ in range(rounds))
        ratio = (long / 10) / (short / 2)
        print(f"  {what}: two years {short:.3f}s, ten {long:.3f}s, {read:,} read; {ratio:.2f}x")
        assert ratio < 1.5, "a year's cost stays flat as the contract lengthens"


def _walked(books: int, levels: int, assets: int) -> tuple[float, int]:
    """``books`` of ``levels`` prices a side over ``assets`` instruments, half a side at each tenth.

    Returns the CPU seconds of the run and its executions, each held to an account kept here from
    the feed alone.
    """

    from alphalab.backtesting import BacktestEngine, MarketDataset
    from alphalab.execution.policy import BookWalkFill
    from alphalab.market.depth import DepthSnapshot
    from alphalab.market.events import DepthReceived
    from alphalab.market.level import OrderBookLevel
    from alphalab.strategy.context import StrategyContext
    from alphalab.strategy.events import Intent
    from alphalab.strategy.protocol import BaseStrategy
    from tests.integration.harness import (
        backtest_config,
        context_factory,
        equity,
        registry_of,
        running_strategy_state,
    )

    rng, tick = random.Random(20261223), D("0.01")
    records = [equity(f"W{n}") for n in range(assets)]
    shown: dict[str, tuple[dict[Decimal, Decimal], dict[Decimal, Decimal]]] = {}
    feed: list[DepthSnapshot] = []
    for n in range(books):
        asset_id = records[n % assets].asset_id
        if asset_id not in shown or rng.random() < 0.1:  # a new book, elsewhere
            middle = D(100) + tick * rng.randint(-40, 40)
            shown[asset_id] = (
                {middle - tick * k: D(rng.randint(1, 90)) for k in range(1, levels + 1)},
                {middle + tick * k: D(rng.randint(1, 90)) for k in range(1, levels + 1)},
            )
        else:  # the same one, a size or two changed
            for side in shown[asset_id]:
                side[rng.choice(list(side))] = D(rng.randint(1, 90))
        bids, asks = (
            tuple(OrderBookLevel(price, size, 1) for price, size in side.items())
            for side in shown[asset_id]
        )
        feed.append(DepthSnapshot(asset_id, float(n + 1), n, bids, asks, "XNAS", "USD"))

    class Halves(BaseStrategy):
        """Buys half of what is offered at one book, and sells as much at its next turn."""

        def __init__(self) -> None:
            self.held: dict[str, Decimal] = {}

        def on_depth(self, context: StrategyContext, event: DepthReceived) -> tuple[Intent, ...]:
            asset_id = event.quote.asset_id
            if int(event.timestamp) // assets % 10 != 9:
                return ()
            held = self.held.pop(asset_id, None)
            offered = sum((level.size for level in event.book.asks), D(0)) // 2
            size = offered if held is None else -held
            if held is None:
                self.held[asset_id] = size
            return (Intent("S", asset_id, size, timestamp=event.timestamp),)

    config = backtest_config("S", fill_policy=BookWalkFill(), starting_cash=D(10**12))
    config = replace(config, pipeline=replace(config.pipeline, instruments=registry_of(*records)))
    begun = time.process_time()
    result = BacktestEngine.run(
        config,
        MarketDataset.of("walked", tuple(feed)),
        running_strategy_state("S", Halves(), subscriptions=frozenset({"depth"})),
        context_factory,
    )
    spent = time.process_time() - begun
    done: dict[tuple[str, float], list[tuple[Decimal, Decimal]]] = {}
    for report in result.state.execution.history:
        done.setdefault((report.asset_id, report.timestamp), []).append(
            (report.fill_price, report.fill_quantity)
        )
    taken: dict[tuple[str, bool], dict[Decimal, Decimal]] = {}
    held: dict[str, Decimal] = {}
    executions = 0
    for book in feed:
        for buys, levels_of in ((False, book.bids), (True, book.asks)):
            left = {level.price: level.size for level in levels_of}
            deepest = levels_of[-1].price
            taken[book.asset_id, buys] = {
                price: min(size, left.get(price, size))
                for price, size in taken.get((book.asset_id, buys), {}).items()
                if price in left or (price > deepest if buys else price < deepest)
            }
        if int(book.timestamp) // assets % 10 != 9:
            assert (book.asset_id, book.timestamp) not in done, "nothing was asked for here"
            continue
        buys = book.asset_id not in held
        if buys:
            wanted = held[book.asset_id] = sum((level.size for level in book.asks), D(0)) // 2
        else:
            wanted = held.pop(book.asset_id)
        used, expected = taken[book.asset_id, buys], []
        for level in book.asks if buys else book.bids:
            part = min(wanted, level.size - used.get(level.price, D(0)))
            if part > 0:
                expected.append((level.price, part))
                used[level.price] = used.get(level.price, D(0)) + part
                wanted -= part
        assert done.get((book.asset_id, book.timestamp), []) == expected, book.timestamp
        executions += len(expected)
    assert executions == sum(len(fills) for fills in done.values())
    return spent, executions


def scenario_walked_book() -> None:
    print("walked_book (W25, ADR-0086)")
    base = min(_walked(2_000, 10, 1)[0] for _ in range(3)) / 2_000
    for what, books, levels, assets, most in (
        ("8,000 books of ten prices", 8_000, 10, 1, 1.5),
        ("8,000 books over 400 instruments", 8_000, 10, 400, 2.0),
        ("2,000 books of a hundred prices", 2_000, 100, 1, 10.0),
    ):
        spent, executions = min(_walked(books, levels, assets) for _ in range(3))
        each = spent / books
        print(
            f"  {what}: {spent:.2f}s, {executions:,} executions, {each * 1e6:.0f} us a book, "
            f"{each / base:.2f}x a short feed of ten prices"
        )
        assert each / base < most, "what a book costs does not grow with the run"


def _queued_by_order(events: int, resting: int, assets: int, every: int) -> tuple[float, int, int]:
    """``events`` of an order-by-order feed after ``resting`` orders, over ``assets`` instruments.

    Returns the CPU seconds of a run whose bids queue among them, its executions, and the feed's
    length. Each execution is held to the feed's own orders, kept here in a list a price. A bid is
    placed at one event in ``every``, small enough to be filled: each that rests has a turn at each
    event of its instrument, so what an event costs is read with few of them resting throughout.
    """

    from alphalab.backtesting import BacktestEngine, MarketDataset
    from alphalab.common.order_terms import OrderTerms
    from alphalab.execution import ExecutionSimulator
    from alphalab.execution.costs import FREE, QuotedHalfSpread
    from alphalab.execution.queue import MarketByOrderQueue
    from alphalab.market.depth import BookSide, DepthAction, DepthOrderEvent
    from alphalab.market.events import DepthReceived
    from alphalab.strategy.context import StrategyContext
    from alphalab.strategy.events import Intent
    from alphalab.strategy.protocol import BaseStrategy
    from tests.integration.harness import (
        backtest_config,
        context_factory,
        equity,
        registry_of,
        running_strategy_state,
    )

    rng, tick, prices = random.Random(20261224), D("0.1"), 10
    records = [equity(f"Q{n}") for n in range(assets)]
    #: Each price's orders, first come first; and each order's price and size while it rests.
    lines: dict[tuple[str, BookSide, Decimal], list[str]] = {}
    held: dict[str, tuple[str, BookSide, Decimal, int]] = {}
    names: list[str] = []
    feed: list[DepthOrderEvent] = []

    def touch(asset_id: str, side: BookSide) -> tuple[str, BookSide, Decimal] | None:
        for away in range(prices):
            price = D(100) - tick * away if side is BookSide.BID else D(100) + tick * (away + 1)
            if lines.get((asset_id, side, price)):
                return asset_id, side, price
        return None

    for n in range(resting + events):
        asset_id = records[n % assets].asset_id
        side = rng.choice((BookSide.BID, BookSide.ASK))
        front = touch(asset_id, side)
        action = rng.choice((DepthAction.ADD, DepthAction.CANCEL, DepthAction.EXECUTE))
        if n < resting or len(held) < resting or front is None:
            action = DepthAction.ADD
        if action is DepthAction.ADD:
            away = rng.randrange(prices)
            price = D(100) - tick * away if side is BookSide.BID else D(100) + tick * (away + 1)
            name, size = f"o{n}", rng.randint(1, 50)
            held[name] = asset_id, side, price, size
            lines.setdefault((asset_id, side, price), []).append(name)
            names.append(name)
        else:
            if action is DepthAction.EXECUTE:
                assert front is not None
                name = lines[front][0]
            else:
                index = rng.randrange(len(names))
                while names[index] not in held:  # it left since it was listed
                    names[index] = names[-1]
                    names.pop()
                    index = rng.randrange(len(names))
                name = names[index]
            asset_id, side, price, left = held[name]
            size = left if rng.random() < 0.7 else rng.randint(1, left)
            if size == left:
                del held[name]
                lines[asset_id, side, price].remove(name)
            else:
                held[name] = asset_id, side, price, left - size
        feed.append(
            DepthOrderEvent(
                asset_id, float(n + 1), n, action, name, side, price, D(size), "XNAS", "USD"
            )
        )

    bids: dict[float, tuple[Decimal, int]] = {
        float(n + 1): (D(100) - tick * rng.randrange(3), rng.randint(1, 12))
        for n in range(resting, resting + events, every)
    }

    class Joins(BaseStrategy):
        """Bids what ``bids`` says at each instant it names, and lets it rest."""

        def on_depth(self, context: StrategyContext, event: DepthReceived) -> tuple[Intent, ...]:
            asked = bids.get(event.timestamp)
            if asked is None:
                return ()
            price, size = asked
            placed.append((event.timestamp, event.quote.asset_id, price, size))
            terms = OrderTerms.limit(price)
            at = event.timestamp
            return (Intent("S", event.quote.asset_id, D(size), timestamp=at, terms=terms),)

    placed: list[tuple[float, str, Decimal, int]] = []
    # An order that crosses pays the displayed spread, so no bid of the run's does.
    simulator = ExecutionSimulator(cost_model=replace(FREE, spread_model=QuotedHalfSpread()))
    config = backtest_config("S", simulator=simulator, starting_cash=D(10**12))
    config = replace(config, pipeline=replace(config.pipeline, instruments=registry_of(*records)))
    begun = time.process_time()
    result = BacktestEngine.run(
        config,
        MarketDataset.of("recorded", tuple(feed)),
        running_strategy_state("S", Joins(), subscriptions=frozenset({"depth"})),
        context_factory,
        queue=MarketByOrderQueue(),
    )
    spent = time.process_time() - begun
    order = {str(o.order_id.value): n for n, o in enumerate(result.state.oms.orders.orders())}
    assert len(order) == len(placed), "every bid was accepted"
    done = [
        (report.timestamp, order[report.order_id], report.fill_price, int(report.fill_quantity))
        for report in result.state.execution.history
    ]

    # The same feed again, the run's bids standing in the lists where they joined them.
    book: dict[tuple[str, Decimal], list[str | int]] = {}
    size_of: dict[str | int, int] = {}
    joining = {
        at: (n, asset_id, price, size) for n, (at, asset_id, price, size) in enumerate(placed)
    }
    expected: list[tuple[float, int, Decimal, int]] = []
    for event in feed:
        name, size = event.order_id, int(event.size)
        if event.side is BookSide.BID:
            line = book.setdefault((event.asset_id, event.price), [])
            if event.action is DepthAction.ADD:
                line.append(name)
                size_of[name] = size
            else:
                if event.action is DepthAction.EXECUTE:
                    given: list[tuple[float, int, Decimal, int]] = []
                    left = size
                    for away in range(prices):
                        price = D(100) - tick * away
                        ours = book.get((event.asset_id, price), [])
                        for one in tuple(ours):
                            if isinstance(one, str) or left == 0:
                                break  # the first recorded order met it, or it is all taken
                            part = min(left, size_of[one])
                            given.append((event.timestamp, one, price, part))
                            left -= part
                            size_of[one] -= part
                            if size_of[one] == 0:
                                ours.remove(one)
                        if price == event.price:
                            break
                    expected.extend(sorted(given))
                size_of[name] -= size
                if size_of[name] == 0:
                    line.remove(name)
        if event.timestamp in joining:
            n, asset_id, price, size = joining[event.timestamp]
            book.setdefault((asset_id, price), []).append(n)
            size_of[n] = size
    assert done == expected, "every execution is the one the lists give"
    return spent, len(done), len(feed)


def scenario_recorded_queue() -> None:
    print("recorded_queue (W26, ADR-0087)")

    def each(events: int, resting: int, assets: int, every: int) -> tuple[float, int]:
        runs = [_queued_by_order(events, resting, assets, every) for _ in range(3)]
        return min(spent / length for spent, _, length in runs), runs[0][1]

    base, executions = each(4_000, 200, 1, 10)
    print(
        f"  4,000 events among 200 orders: {executions:,} executions, {base * 1e6:.0f} us an event"
    )
    for what, events, resting, assets, every, most in (
        ("16,000 events among 200 orders", 16_000, 200, 1, 10, 1.5),
        ("8,000 events among 8,000 orders", 8_000, 8_000, 1, 200, 2.0),
        ("16,000 events over 400 instruments", 16_000, 4_000, 400, 10, 2.0),
    ):
        spent, executions = each(events, resting, assets, every)
        print(
            f"  {what}: {executions:,} executions, {spent * 1e6:.0f} us an event, "
            f"{spent / base:.2f}x the short feed"
        )
        assert spent / base < most, "what an event costs does not grow with the run"


def _limited(size: int, count: int) -> tuple[dict[str, float], dict[str, float], int]:
    """``count`` books of ``size`` assets under each objective: seconds a book, and doubt.

    Each volatility limit is what the book halfway from the unlimited answer to the least
    variance has, so every problem has an answer and the limits decide most of them. The
    doubt is what the linear program finds left in the answer's first-order condition: over
    the constraints, with each volatility limit that binds replaced by its tangent there,
    which allows no less, no portfolio's value along the objective's slope is better by
    more. For mean-variance that bounds how much better any portfolio is; for the other two
    no gain to first order means none at all.
    """

    from alphalab.analytics.risk_model import Classification, CovarianceMatrix, FactorLoadings
    from alphalab.portfolio_optimizer import (
        ConstraintSet,
        ConstructionProblem,
        ExpectedReturns,
        ExposureRange,
        FactorBound,
        GroupVolatilityLimit,
        MaximumDiversification,
        MaximumReturn,
        MeanVariance,
        MinimumVariance,
        NearestRiskParity,
        Objective,
        RiskParity,
        SolverSettings,
        TurnoverLimit,
        WeightBounds,
        construct,
    )

    rng = random.Random(size)
    names = [f"A{index:03d}" for index in range(size)]
    everyone, low = range(size), range(size // 2)
    halves = Classification(
        "half", {n: "low" if i in low else "high" for i, n in enumerate(names)}, "stress", None
    )
    settings = SolverSettings(1e-10, 1e-10, 40_000)
    spent = dict.fromkeys(("diversified", "nearest parity", "mean-variance"), 0.0)
    doubt = dict.fromkeys(spent, 0.0)
    binding = 0

    def exposed(w: Sequence[float], held: Sequence[int]) -> list[float]:
        return [math.fsum(rows[i][j] * w[j] for j in held) for i in held]

    def volatility(w: Sequence[float], held: Sequence[int]) -> float:
        products = zip(held, exposed(w, held), strict=True)
        return math.sqrt(math.fsum(w[i] * value for i, value in products))

    def built(objective: Objective, limits: ConstraintSet) -> tuple[list[float], float]:
        start = time.process_time()
        answer = construct(ConstructionProblem(covariance, objective, limits, settings))
        cost = time.process_time() - start
        assert answer.weights is not None, (what, answer.status, answer.diagnostics.detail)
        return [answer.weights[n] for n in names], cost

    def rows_of(rises: dict[str, dict[int, float]]) -> FactorLoadings:
        """A linear row over the book for each entry: its coefficients, zero where not given."""

        return FactorLoadings.of(
            {n: {row: of.get(i, 0.0) for row, of in rises.items()} for i, n in enumerate(names)},
            source="stress",
            lineage=dict.fromkeys(rises, "stress"),
            as_of=None,
        )

    for _ in range(count):
        loads = [[rng.gauss(0.0, 0.12) for _ in range(4)] for _ in everyone]
        own = [rng.uniform(0.05, 0.25) ** 2 for _ in everyone]
        rows = [
            [
                math.fsum(a * b for a, b in zip(loads[i], loads[j], strict=True))
                + (own[i] if i == j else 0.0)
                for j in everyone
            ]
            for i in everyone
        ]
        covariance = CovarianceMatrix.from_rows(
            names, rows, currency="USD", period="1M", source="stress", observations=None
        )
        returns = ExpectedReturns({n: rng.gauss(0.01, 0.02) for n in names}, "USD", "1M", "stress")
        parts = {n: Decimal(rng.randint(1, 9)) for n in names}
        budgets = {n: part / sum(parts.values(), Decimal(0)) for n, part in parts.items()}
        budgets[names[-1]] = 1 - sum((budgets[n] for n in names[:-1]), Decimal(0))
        shorts = frozenset(names[1::2])
        sides = {i: -1.0 if n in shorts else 1.0 for i, n in enumerate(names)}

        for what in spent:
            most = 4.0 / size
            fixed: tuple[FactorBound, ...] = ()
            turnover = None
            objective: Objective = MeanVariance(returns, 3.0)
            bounds = WeightBounds.long_only(most)
            if what == "diversified":
                objective = MaximumDiversification()
                turnover = TurnoverLimit(dict.fromkeys(names, 1.0 / size), 0.6)
            elif what == "nearest parity":
                objective = NearestRiskParity(RiskParity(budgets, shorts, 2.0))
                for i, n in enumerate(names):
                    ends = (-2.0 * most, 0.0) if sides[i] < 0.0 else (0.0, 2.0 * most)
                    bounds = bounds.with_asset(n, *ends)
                # The objective holds the gross exposure; the others have to be told of it.
                fixed = (FactorBound(rows_of({"gross": sides}), "gross", 2.0, 2.0),)
            net = ExposureRange.exactly(0.0 if fixed else 1.0)
            free = ConstraintSet(net, bounds, turnover=turnover)
            plain = replace(free, factors=fixed)
            ends_at = zip(
                built(objective, free)[0], built(MinimumVariance(), plain)[0], strict=True
            )
            between = [0.5 * (a + b) for a, b in ends_at]
            banded = GroupVolatilityLimit(halves, "low", volatility(between, low))
            cap = None if what == "mean-variance" else volatility(between, everyone)
            limits = replace(free, max_volatility=cap, group_volatility=(banded,))

            w, cost = built(objective, limits)
            spent[what] += cost
            product = exposed(w, everyone)
            variance = math.fsum(v * p for v, p in zip(w, product, strict=True))
            # How the objective, as a thing to maximize, rises with each weight there.
            if what == "diversified":
                sigma = [math.sqrt(rows[i][i]) for i in everyone]
                along = math.fsum(s * v for s, v in zip(sigma, w, strict=True))
                slope = [s / along - p / variance for s, p in zip(sigma, product, strict=True)]
            elif what == "nearest parity":
                shares = [float(budgets[n]) for n in names]
                slope = [b / v - p / variance for b, v, p in zip(shares, w, product, strict=True)]
            else:
                slope = [returns.values[n] - 3.0 * p for n, p in zip(names, product, strict=True)]

            tangents = list(fixed)
            for row, held, maximum in (("all", everyone, cap), ("half", low, banded.maximum)):
                reached = volatility(w, held)
                if maximum is None or reached < maximum - 1e-9:
                    continue
                steep = {i: e / reached for i, e in zip(held, exposed(w, held), strict=True)}
                tangents.append(FactorBound(rows_of({row: steep}), row, None, maximum))
                binding += 1
            gain = ExpectedReturns(dict(zip(names, slope, strict=True)), "USD", "1M", "slope")
            best, _ = built(MaximumReturn(gain), replace(free, factors=tuple(tangents)))
            better = math.fsum(s * (b - v) for s, b, v in zip(slope, best, w, strict=True))
            doubt[what] = max(doubt[what], better)
    return {what: value / count for what, value in spent.items()}, doubt, binding


def scenario_limited_books() -> None:
    print("limited_books (W27, ADR-0088)")
    for size, count in ((20, 25), (60, 6)):
        spent, doubt, binding = _limited(size, count)
        print(f"  {count} books of {size} assets, {binding} volatility limits in force:")
        for what, cost in spent.items():
            print(
                f"    {what}: {cost * 1e3:,.0f} ms a book, and nothing allowed is better by "
                f"more than {doubt[what]:.1e} along its slope"
            )
        assert max(doubt.values()) <= 1e-7, "each answer meets its first-order condition"
        assert binding >= 3 * count, "the volatility limits decide the books"


def _long_order_book(orders: int) -> tuple[float, float, float, int]:
    """A bounded run of ``orders`` orders, five resting throughout.

    Returns the CPU seconds an order took in the run's second tenth and in its last, the bytes
    kept of each closed order, and how many were asked for again.
    """

    from alphalab.common.ids import id_scope
    from alphalab.common.order_terms import MARKET, OrderTerms, TimeInForce
    from alphalab.common.packed import PackedMap
    from alphalab.core.enums import OrderType
    from alphalab.execution.report import ExecutionReport
    from alphalab.market.record import MarketRecord
    from alphalab.oms.exceptions import InvalidTransitionError
    from alphalab.oms.order import Order
    from alphalab.runtime.execution_pipeline import ExecutionPipeline
    from alphalab.runtime.retention import RetentionPolicy
    from alphalab.runtime.run import RunEngine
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

    resting = 5
    assets = [equity(f"L{n}") for n in range(20)]
    low = OrderTerms(OrderType.LIMIT, limit_price=D(50), time_in_force=TimeInForce.GTC)
    missed = OrderTerms(OrderType.LIMIT, limit_price=D(90), time_in_force=TimeInForce.IOC)

    class Trades(BaseStrategy):
        """An order at every quote: one unit bought or sold, and every tenth at a price not met."""

        def on_quote(self, context: StrategyContext, event: object) -> tuple[Intent, ...]:
            quote = event.quote  # type: ignore[attr-defined]
            n = int(quote.timestamp)
            size, terms = D(1 if n // len(assets) % 2 else -1), MARKET
            if n <= resting or n % 10 == 0:
                size, terms = D(1), low if n <= resting else missed
            return (Intent("S", quote.asset_id, size, terms=terms, timestamp=quote.timestamp),)

    config = backtest_config("S", starting_cash=D(10**12), compile_analytics=False)
    bounded = RetentionPolicy(market_history=500, steps=500, audit_events=500, results=500)
    config = replace(
        config,
        pipeline=replace(config.pipeline, instruments=registry_of(*assets), retention=bounded),
    )
    said: list[tuple[Order, str, ExecutionReport | None]] = []
    marks: dict[int, float] = {}
    with id_scope(20261224):
        state = RunEngine.initialize(config, running_strategy_state("S", Trades()))
        for n in range(1, orders + 1):
            if n % (orders // 10) == 1:
                marks[n // (orders // 10)] = time.process_time()
            quote = sized_quote(assets[n % len(assets)].asset_id, float(n), D(100), D(1000))
            state, _ = RunEngine.advance(
                state, MarketRecord(f"R{n}", float(n), quote), context_factory
            )
            if n % 40 == 0 or n % 40 == 1:  # one missed, one filled
                step = state.steps[-1]
                (placed,) = (order for order in step.orders if order.created_at == n)
                order = state.pipeline.oms.orders.find(placed.order_id)
                said.append((order, repr(order), step.reports[0] if step.reports else None))
    marks[10] = time.process_time()

    pipeline = state.pipeline
    assert len(pipeline.oms.orders.orders()) == orders
    assert len(state.working_orders) == resting
    assert len(pipeline.oms.completed_orders) == orders - resting
    late = 0
    for order, was, report in said:
        held = pipeline.oms.orders.find(order.order_id)
        assert repr(held) == was and held == order
        if order.is_open:
            continue
        if report is not None:
            assert pipeline.execution.reports[report.execution_id] == report
            again, fills, trades = ExecutionPipeline.apply_execution_report(pipeline, held, report)
            assert again is pipeline and not fills and not trades, "booked twice"
        else:
            report = next(iter(pipeline.execution.reports.values()))
            report = replace(report, order_id=str(order.order_id.value), asset_id=order.asset_id)
        new = replace(report, execution_id=f"LATE-{late}")
        try:
            ExecutionPipeline.apply_execution_report(pipeline, held, new)
        except InvalidTransitionError:
            late += 1
    assert late == sum(not order.is_open for order, _, _ in said), "a closed order was filled"

    book = pipeline.oms.orders
    maps = [book._orders, pipeline.oms.completed_orders._members, pipeline.execution.reports]
    for index in (book._by_asset, book._by_strategy):
        maps += [members._members for members in index.values()]
    kept = 0
    for held_map in maps:
        assert isinstance(held_map, PackedMap)
        records = held_map._share.records
        kept += len(records.data) + 8 * len(records.starts) + 4 * len(records.hashes)
        kept += 4 * len(records.slots)
    tenth = orders // 10
    early, last = (marks[2] - marks[1]) / tenth, (marks[10] - marks[9]) / tenth
    return early, last, kept / orders, len(said)


def scenario_long_order_book() -> None:
    print("long_order_book (W28, ADR-0089)")
    orders = 200_000
    early, last, kept, asked = _long_order_book(orders)
    print(
        f"  {orders:,} orders: {early * 1e6:.0f} us an order early, {last * 1e6:.0f} us at the "
        f"end, {last / early:.2f}x; {kept:.0f} bytes kept of each; {asked:,} asked for again"
    )
    assert last / early < 1.5, "an order costs the same however many came before it"
    assert kept < 360, "a closed order is kept as bytes"


def _raced(records: int) -> tuple[float, int, int]:
    """``records`` of two feeds a few nanoseconds apart, and an order racing one after the other.

    Returns the CPU seconds the run took, its fills -- each held to an integer count of the
    stamps -- and how many of the records' instants a float would have told apart.
    """

    from alphalab.backtesting import BacktestResult
    from alphalab.common.ids import id_scope
    from alphalab.common.instant import Instant
    from alphalab.execution.latency import ConstantLatency
    from alphalab.execution.policy import LatencyPricing
    from alphalab.execution.simulator import ExecutionSimulator
    from alphalab.lifecycle import digest_run
    from alphalab.market.events import QuoteReceived
    from alphalab.market.quote import Quote
    from alphalab.market.record import MarketRecord, merge_records, records_from_inputs
    from alphalab.persistence import deserialize, serialize
    from alphalab.runtime.run import RunConfig, RunEngine, RunState
    from alphalab.runtime.run_snapshot import RunObjects, capture, from_primitives, restore
    from alphalab.runtime.snapshot import RuntimeObjects
    from alphalab.strategy.context import StrategyContext
    from alphalab.strategy.events import Intent
    from alphalab.strategy.protocol import BaseStrategy
    from tests.integration.harness import (
        backtest_config,
        context_factory,
        equity,
        quote,
        registry_of,
        running_strategy_state,
    )

    delay, opened = 350, 1_749_735_000 * 10**9
    draw = random.Random(20261226)
    leads, follows = equity("LEADS"), equity("FOLLOWS")
    feeds: dict[str, list[Quote]] = {}
    for record in (leads, follows):
        at, shown = opened + draw.randrange(400), []
        for _ in range(records // 2):
            at += draw.randrange(1, 401)
            middle = D(100) + D(draw.randint(-500, 500)) / 100
            shown.append(quote(record.asset_id, Instant(nanoseconds=at), middle))
        feeds[record.asset_id] = shown
    merged = merge_records(records_from_inputs(name, feed) for name, feed in feeds.items())
    decided = [q.timestamp for q in feeds[leads.asset_id][2::3]]

    class Races(BaseStrategy):
        """Buys one, then sells it, at every third quote of the feed that leads."""

        def __init__(self) -> None:
            self.seen = 0

        def on_quote(self, context: StrategyContext, event: QuoteReceived) -> tuple[Intent, ...]:
            if event.quote.asset_id != leads.asset_id:
                return ()
            self.seen += 1
            if self.seen % 3:
                return ()
            size = D(1) if self.seen % 2 else D(-1)
            return (Intent("S", follows.asset_id, size, timestamp=event.timestamp),)

        def strategy_state_version(self) -> int:
            return 1

        def capture_state(self) -> int:
            return self.seen

        def restore_state(self, payload: int, version: int) -> None:
            self.seen = payload

    config: RunConfig = backtest_config("S", starting_cash=D(10**9))
    base = config.pipeline
    config = replace(
        config,
        pipeline=replace(
            base,
            instruments=registry_of(leads, follows),
            simulator=ExecutionSimulator(latency_model=ConstantLatency(delay / 1e9)),
            latency_pricing=LatencyPricing.POST_LATENCY_EVENT,
            allocation_constraints=replace(base.allocation_constraints, allow_shorting=True),
        ),
    )

    def advanced(state: RunState, some: Sequence[MarketRecord]) -> RunState:
        for record in some:
            state, _ = RunEngine.advance(state, record, context_factory)
        return state

    def begun() -> RunState:
        return RunEngine.initialize(config, running_strategy_state("S", Races()))

    started = time.process_time()
    with id_scope(config.seed):
        whole = advanced(begun(), merged)
    spent = time.process_time() - started
    half = len(merged) // 2
    with id_scope(config.seed):
        text = serialize(capture(advanced(begun(), merged[:half])))
    objects = RuntimeObjects(
        sizing_model=config.pipeline.sizing_model,
        simulator=config.pipeline.simulator,
        strategies={"S": Races()},
        instruments=config.pipeline.instruments,
    )
    restored = restore(
        from_primitives(deserialize(text)), RunObjects(objects, fill_policy=config.fill_policy)
    )
    with RunEngine.resume(restored):
        finished = advanced(restored, merged[half:])
    assert digest_run(BacktestResult(run=finished)) == digest_run(BacktestResult(run=whole))

    def count(at: float) -> int:
        assert isinstance(at, Instant), "every instant of the run is counted"
        return at.nanoseconds

    stamps = [count(q.timestamp) for q in feeds[follows.asset_id]]
    met = [bisect_left(stamps, count(at) + delay) for at in decided]
    expected = sorted((stamps[n], feeds[follows.asset_id][n].bid) for n in met if n < len(stamps))
    fills = whole.pipeline.fills.to_tuple()
    assert sorted((count(fill.filled_at), fill.price) for fill in fills) == expected
    return spent, len(fills), len({float(record.timestamp) for record in merged})


def scenario_nanosecond_race() -> None:
    print("nanosecond_race (W31, ADR-0092)")
    each = {}
    for records in (6_000, 24_000):
        spent, fills, floats = min(_raced(records) for _ in range(2))
        each[records] = spent / records
        print(
            f"  {records:,} records, {floats:,} of them apart as floats: {spent:.2f}s, "
            f"{fills:,} fills, {each[records] * 1e6:.0f} us a record"
        )
    ratio = each[24_000] / each[6_000]
    print(f"  a record of the long feeds costs {ratio:.2f}x one of the short")
    assert ratio < 1.5, "what a record costs does not grow with the run"


def _ran(inputs: Any) -> tuple[Any, float]:
    """``inputs`` as a backtest, and the CPU seconds it took."""

    from alphalab.backtesting import BacktestEngine

    started = time.process_time()
    result = BacktestEngine.run(
        inputs.config,
        inputs.dataset,
        inputs.strategies(),
        inputs.contexts,
        schedule=inputs.schedule,
    )
    spent = time.process_time() - started
    assert result.run.strategy_failures == ()
    return result.run, spent


def _flat(name: str, each: dict[int, float], what: str) -> None:
    short, long = sorted(each)
    ratio = each[long] / each[short]
    print(f"  {what} of the long run costs {ratio:.2f}x one of the short")
    assert ratio < 1.5, f"{name}: what {what} costs does not grow with the run"


def scenario_bracketed_book() -> None:
    from alphalab.execution.policy import FillTiming, LiquidityCappedFill
    from tests.integration import test_orders_that_are_alternatives as sets
    from tests.integration.families import family

    print("bracketed_book (W34, ADR-0099)")
    share = D("0.1")

    def configure(config: Any) -> Any:
        whole = replace(config.pipeline.allocation_constraints, enforce_integer_quantities=True)
        units = sets.allocated(allocation_constraints=whole)(config)
        return replace(units, fill_policy=LiquidityCappedFill(share))

    each = {}
    for days in (2_000, 8_000):
        data = sets.wandering(20261227, days)
        inputs = family(
            [sets.SHARE],
            data,
            lambda: sets.Brackets(1, 4, 3),
            subscriptions=("bars", "fills"),
            timing=FillTiming.NEXT_EVENT,
            configure=configure,
        )
        run, spent = min((_ran(inputs) for _ in range(2)), key=lambda one: one[1])
        fills, cash = sets.oracle(data, 1, 4, 3, at_open=False, share=share)
        assert [
            (f.filled_at, f.quantity if f.side.value == "buy" else -f.quantity, f.price)
            for f in run.pipeline.fills
        ] == fills
        started = inputs.config.pipeline.starting_cash
        assert run.pipeline.portfolio.cash.balance("USD") - started == cash
        each[days] = spent / days
        print(
            f"  {days:,} bars: {spent:.2f}s, {len(fills):,} fills, {each[days] * 1e6:.0f} us each"
        )
    _flat("bracketed_book", each, "a bar")


def scenario_margined_book() -> None:
    from tests.integration import test_a_forced_trade_is_placed as forced
    from tests.integration.families import SID

    print("margined_book (W34, ADR-0097)")
    names = [f"M{n}" for n in range(10)]
    records = [forced.share(name, priority=n) for n, name in enumerate(names)]
    each = {}
    for turns in (200, 800):
        draw = random.Random(20261227)
        # To a thirtieth, however long the run is, and all of them together: a call sells what
        # restores half the value, and a fall of two sevenths more is another.
        marks: dict[str, dict[float, int]] = {name: {2.0: 1_000, 3.0: 1_000} for name in names}
        last = dict.fromkeys(names, 1_000.0)
        for turn in range(4, 4 + turns):
            together = draw.gauss(-math.log(30) / turns, 0.004)
            for name in names:
                last[name] *= math.exp(together + draw.gauss(0, 0.004))
                marks[name][float(turn)] = round(last[name])
        plan = {(2.0, record.asset_id): ((1_800, ""),) for record in records}
        inputs = forced.played(records, marks, {SID: plan}, forced.account(cash=10_000_000))
        run, spent = min((_ran(inputs) for _ in range(2)), key=lambda one: one[1])
        outside = forced.Outside(dict.fromkeys(names, 1_800), -8_000_000)
        after = [
            (at, name, marks[name][at])
            for at in sorted(marks[names[0]])
            if at > 3.0
            for name in names
        ]
        outside.through(*after, marks=dict.fromkeys(names, 1_000))
        assert forced.calls(run) == outside.called and len(outside.called) > 5
        for record in records:
            assert forced.traded(run, record) == [(2.0, 1_800), *outside.traded[record.symbol]]
        quotes = 10 * (turns + 2)
        each[turns] = spent / quotes
        print(
            f"  {quotes:,} quotes of ten shares: {spent:.2f}s, {len(outside.called)} calls met by "
            f"{sum(map(len, outside.traded.values()))} sales, {each[turns] * 1e6:.0f} us a quote"
        )
    _flat("margined_book", each, "a quote")


def scenario_order_flow() -> None:
    from alphalab.execution.policy import FillTiming
    from tests.integration import test_an_order_feed_is_read_by_a_strategy as flow
    from tests.integration.families import family

    print("order_flow (W34, ADR-0100)")
    each = {}
    for events in (4_000, 16_000):
        data, books = flow.feed(20261227, events, 200)
        kept: list[Any] = []

        def make(kept: list[Any] = kept) -> Any:
            kept.append(flow.PulledOrTaken())
            return kept[-1]

        inputs = family(
            [flow.SHARE], data, make, subscriptions=("depth",), timing=FillTiming.SAME_EVENT
        )
        run, spent = min((_ran(inputs) for _ in range(2)), key=lambda one: one[1])
        assert [orders for _, orders in kept[-1].read] == [sorted(b.items()) for b in books]
        pressures = [flow.pressure(record) for record in data]
        held, trades = D(0), []
        for n, record in enumerate(data):
            wanted = flow.target(pressures[max(0, n + 1 - flow.PulledOrTaken.LAST) : n + 1])
            if wanted != held:
                trades.append((record.timestamp, wanted - held))
                held = wanted
        assert [
            (f.filled_at, f.quantity if f.side.value == "buy" else -f.quantity)
            for f in run.pipeline.fills
        ] == trades
        each[events] = spent / events
        print(
            f"  {events:,} events, {sum(map(len, books)) // events} orders resting, read at each: "
            f"{spent:.2f}s, {len(trades):,} trades, {each[events] * 1e6:.0f} us an event"
        )
    _flat("order_flow", each, "an event")


def scenario_heard_session() -> None:
    from alphalab.runtime.live import LiveSession
    from tests.integration import test_a_session_hears_its_venue as hears

    print("heard_session (W34, ADR-0098)")
    make = hears.FAMILIES["bracket"]
    advance, clock = LiveSession.advance, [0.0]

    def timed(*args: Any, **kwargs: Any) -> Any:
        started = time.process_time()
        try:
            return advance(*args, **kwargs)
        finally:
            clock[0] += time.process_time() - started

    each = {}
    LiveSession.advance = timed  # type: ignore[method-assign]
    try:
        for quotes in (300, 1_200):
            data = hears.walk(1, quotes)
            run, tested = hears.backtested(make, data)
            clock[0] = 0.0
            state, live_ones = hears.lived(make, data, hears.by_record(run))
            for was, now in zip(tested, live_ones, strict=True):
                assert hears.news(now, state.run) == hears.news(was, run)
            assert (
                state.run.pipeline.portfolio.cash.balances == run.pipeline.portfolio.cash.balances
            )
            told = sum(len(one.heard) for one in live_ones)
            each[quotes] = clock[0] / quotes
            print(
                f"  {quotes:,} quotes: {clock[0]:.2f}s, {told:,} things told, the backtest's, "
                f"{each[quotes] * 1e6:.0f} us a quote"
            )
    finally:
        LiveSession.advance = advance  # type: ignore[method-assign]
    _flat("heard_session", each, "a quote")


def scenario_moved_capital() -> None:
    from tests.integration import test_capital_divided_during_a_run as divided
    from tests.integration.families import DAY, T0

    print("moved_capital (W34, ADR-0096)")
    each = {}
    for days in (1_000, 4_000):
        draw = random.Random(20261227)
        plan = {}
        for day in range(3, days - 1, 3):
            first = 200 * draw.randint(0, 4_000)
            plan[day] = {divided.FIRST: D(first), divided.SECOND: D(800_000 - first)}
        run, spent = min(
            (_ran(divided.workload(plan, days=days)) for _ in range(2)), key=lambda one: one[1]
        )
        # Half its capital at a price that stands still: what each holds from the next day.
        for sid, asset, price in (
            (divided.FIRST, divided.ONE.asset_id, 100),
            (divided.SECOND, divided.TWO.asset_id, 50),
        ):
            held = D(400_000) / 2 / price
            expected: dict[float, Decimal] = {}
            for day, amounts in plan.items():
                if (units := amounts[sid] / 2 / price) != held:
                    expected[T0 + (day + 1) * DAY] = held = units
            total = D(0)
            found: dict[float, Decimal] = {}
            for fill in run.pipeline.fills:
                if fill.asset_id == asset:
                    total += fill.quantity if fill.side.name == "BUY" else -fill.quantity
                    found[fill.filled_at] = total
            assert {at: units for at, units in found.items() if at > T0 + 3 * DAY} == expected
        each[days] = spent / days
        print(
            f"  {days:,} days, {len(plan):,} moves: {spent:.2f}s, {each[days] * 1e6:.0f} us a day"
        )
    _flat("moved_capital", each, "a day")


def scenario_corrupt_payloads() -> None:
    print("corrupt_payloads (W14, PER-011)")
    guard = _load(
        "test_corrupt_payloads_are_refused",
        ROOT / "tests" / "regression" / "test_corrupt_payloads_are_refused.py",
    )
    rng = random.Random(20261220)
    begun = time.process_time()
    decoded = escaped = 0
    failures: list[str] = []
    for version in ("v4.2.1", "v4.3.0", "v4.4.0"):
        for path_to in sorted((guard.FIXTURES / version).glob("*.json")):
            payload = json.loads(path_to.read_text(encoding="utf-8"))
            candidates = [p for p, _ in guard._paths(payload) if p[0] != "schema_version"]
            for path in rng.sample(candidates, min(200, len(candidates))):
                parent = payload
                for step in path[:-1]:
                    parent = parent[step]
                for how in ("delete", "retype", "semantic"):
                    corrupted = guard._changed(
                        payload, path, guard._corrupted(parent[path[-1]], how, rng)
                    )
                    decoded += 1
                    try:
                        guard._decode(path_to.name, corrupted)
                    except guard.DECLARED:
                        continue
                    except Exception as exc:  # the defect this scenario exists to find
                        escaped += 1
                        failures.append(f"{path_to.name} {path} {how}: {type(exc).__name__}")
    spent = time.process_time() - begun
    print(f"  {decoded} corrupted payloads decoded in {spent:.1f}s; {escaped} escaped")
    assert escaped == 0, failures[:10]


SCENARIOS: dict[str, Callable[[], None]] = {
    **V43.SCENARIOS,
    "overnight_book": scenario_overnight_book,
    "captured_pauses": scenario_captured_pauses,
    "note_book": scenario_note_book,
    "watched_book": scenario_watched_book,
    "walked_book": scenario_walked_book,
    "recorded_queue": scenario_recorded_queue,
    "limited_books": scenario_limited_books,
    "long_order_book": scenario_long_order_book,
    "nanosecond_race": scenario_nanosecond_race,
    "bracketed_book": scenario_bracketed_book,
    "margined_book": scenario_margined_book,
    "order_flow": scenario_order_flow,
    "heard_session": scenario_heard_session,
    "moved_capital": scenario_moved_capital,
    "corrupt_payloads": scenario_corrupt_payloads,
}

if __name__ == "__main__":
    chosen = sys.argv[1:] or list(SCENARIOS)
    for name in chosen:
        started = time.perf_counter()
        SCENARIOS[name]()
        print(f"  ({name}: {time.perf_counter() - started:.1f}s wall)")
