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
``corrupt_payloads`` (W14, PER-011)
            Corrupt every frozen v4.2.1 and v4.3.0 payload one change at a time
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
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, timedelta
from datetime import time as clock
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING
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
    for version in ("v4.2.1", "v4.3.0"):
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
    "corrupt_payloads": scenario_corrupt_payloads,
}

if __name__ == "__main__":
    chosen = sys.argv[1:] or list(SCENARIOS)
    for name in chosen:
        started = time.perf_counter()
        SCENARIOS[name]()
        print(f"  ({name}: {time.perf_counter() - started:.1f}s wall)")
