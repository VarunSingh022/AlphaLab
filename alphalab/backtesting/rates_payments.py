"""A rates instrument's payments on a run's schedule, from its declared terms (ADR-0065 s. 5).

A rates position books its cash flows on their payment dates, in its currency,
by its terms. :func:`rates_payments` turns one record's terms into the
schedule's own entries, which the run books as it books any other:

* **Coupons** are a :class:`~alphalab.backtesting.schedule.ScheduledDistribution`
  per unit held, ``INTEREST``, at the payment instant: received on a long, paid
  on a short.
  - a swap's fixed coupon less its floating coupon, netted where both legs
    pay on one date, as a swap's payments are, so a receiver pays when the
    floating coupon is larger;
  - a floater's fixing plus its spread;
  - a linker's real coupon scaled by its index ratio;
  - a cap's or a floor's excess over its strike, where there is any (v4.5);
  - each side of a swap of two legs in its own currency, netted where both
    are of one, and the principal it exchanges beside it (v4.5, ADR-0113).
* **The final payment** is a :class:`~alphalab.backtesting.schedule.ScheduledSettlement`
  closing every position at the price its terms state:
  - an FRA at its settlement, on its start;
  - a repo at its repayment, on its end;
  - a floater at its redemption and a linker at its indexed principal, at
    maturity;
  - a swap, a cap or a floor at nothing, once its last coupon is paid.

  The price is per unit of the record's quoted price, so a stated amount per
  unit held is divided by the record's multiplier.

Fixings and prints arrive as published observations
---------------------------------------------------
Each :class:`PublishedFixing` and :class:`PublishedPrint` carries the instant it
was published. A payment reads only what was published by its own instant, the
latest when a value was republished. A fixing or a print a payment needs that
is not supplied, or was published only after the payment, is refused when the
schedule is built: never assumed, and never read early.

When a payment is booked
------------------------
A payment's instant is its date at a stated time of day on a stated zone's
clock (:class:`PaymentTime`). Only payments from ``start`` to ``end`` are
placed, so a run over part of an instrument's life needs only that part's
fixings. A record that still trades after its final payment is refused, since
its settlement would close a position that could still be traded.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal

from alphalab.backtesting.schedule import (
    ScheduledDistribution,
    ScheduledSettlement,
    ScheduleValidationError,
)
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.conventions.business_days import subtract_business_days
from alphalab.conventions.exceptions import ConventionError
from alphalab.conventions.settlement import TradingDayCalendar
from alphalab.data.exceptions import DataValidationError
from alphalab.data.time import resolve_zone
from alphalab.instrument.economics import economics_for
from alphalab.instrument.record import InstrumentRecord
from alphalab.portfolio.corporate_actions import CashFlowKind, ContractSettlement
from alphalab.rates import (
    CapFloorTerms,
    CouponPeriod,
    CouponTerms,
    FixedLeg,
    FloaterTerms,
    FloatingLeg,
    FraTerms,
    LinkerTerms,
    PrincipalExchange,
    RateOption,
    RatesError,
    SwapSide,
    SwapTerms,
    TwoLegSwapTerms,
    fra_settlement,
    index_ratio,
    leg_periods,
    linker_principal,
    overnight_rate,
    period_notional,
    repo_repayment,
    reset_days,
    resolve_calendars,
)

__all__ = [
    "PaymentTime",
    "PublishedFixing",
    "PublishedPrint",
    "RatesPayments",
    "rates_payments",
    "term_rate",
]


@dataclass(frozen=True, slots=True)
class PublishedFixing:
    """A rate fixing as it was published.

    Attributes:
        index: The index's name, as a floating leg names it.
        fixed_on: The day the rate is fixed for.
        value: The rate, a fraction a year.
        at: The instant it was published: a payment reads it from then on.
    """

    index: str
    fixed_on: date
    value: Decimal
    at: float


@dataclass(frozen=True, slots=True)
class PublishedPrint:
    """An index's monthly print as it was published.

    Attributes:
        index: The index's name, as a linker names it.
        month: The first day of the month it measures.
        value: The index level.
        at: The instant it was published.
    """

    index: str
    month: date
    value: Decimal
    at: float


@dataclass(frozen=True, slots=True)
class PaymentTime:
    """When on its date a payment is booked: a time of day on an IANA zone's clock, stated.

    Raises:
        ScheduleValidationError: If the time carries a zone of its own, or the
            zone is not one.
    """

    zone: str
    at: time

    def __post_init__(self) -> None:
        if not isinstance(self.at, time) or self.at.tzinfo is not None:
            raise ScheduleValidationError(
                f"A payment time is a naive time of day on its zone's clock, got {self.at!r}."
            )
        try:
            resolve_zone(self.zone)
        except DataValidationError as exc:
            raise ScheduleValidationError(f"A payment time's zone: {exc}") from exc

    def instant(self, day: date) -> float:
        """The instant a payment on ``day`` is booked at."""

        return datetime.combine(day, self.at, tzinfo=resolve_zone(self.zone)).timestamp()


@dataclass(frozen=True, slots=True)
class RatesPayments:
    """A record's payments, as the schedule takes them.

    Attributes:
        distributions: Each coupon, per unit held, for
            ``RunSchedule.of(distributions=...)``.
        settlements: The final payment, if it falls in the window, for
            ``RunSchedule.of(settlements=...)``.
    """

    distributions: tuple[ScheduledDistribution, ...]
    settlements: tuple[ScheduledSettlement, ...]


def term_rate(
    leg: FloatingLeg,
    period: CouponPeriod,
    fixings: Sequence[PublishedFixing],
    instant: float,
    named: str,
) -> Decimal:
    """A term period's rate as published by ``instant``: its index's, or what a broken one reads."""

    if period.stated is not None:
        return period.stated
    assert period.fixing is not None
    if not period.reads:
        return _published(fixings, leg.index, period.fixing, instant, named)
    ctx, rate = ACCOUNTING_CONTEXT, Decimal(0)
    for index, weight in period.reads:
        fixed = _published(fixings, index, period.fixing, instant, named)
        rate = ctx.add(rate, ctx.multiply(weight, fixed))
    return rate


def _published(
    fixings: Sequence[PublishedFixing], index: str, day: date, instant: float, named: str
) -> Decimal:
    stated = [f for f in fixings if f.index == index and f.fixed_on == day]
    if not stated:
        raise ScheduleValidationError(
            f"{named}'s payment at {instant!r} needs {index}'s fixing on {day}, and none is "
            "supplied: a payment's fixing is never assumed."
        )
    known = [f for f in stated if f.at <= instant]
    if not known:
        first = min(f.at for f in stated)
        raise ScheduleValidationError(
            f"{named}'s payment at {instant!r} needs {index}'s fixing on {day}, first published "
            f"at {first!r}, after it: a payment reads only what was published by its instant."
        )
    latest = max(f.at for f in known)
    values = {f.value for f in known if f.at == latest}
    if len(values) > 1:
        raise ScheduleValidationError(
            f"{index}'s fixing on {day} is published twice at {latest!r}, as {sorted(values)}: "
            "two answers to one fixing."
        )
    (value,) = values
    return value


def _fixing_index(
    fixings: Sequence[PublishedFixing],
) -> dict[tuple[str, date], list[PublishedFixing]]:
    """Every publication of each index's fixing on each day: a compounded leg reads hundreds."""

    found: dict[tuple[str, date], list[PublishedFixing]] = {}
    for item in fixings:
        found.setdefault((item.index, item.fixed_on), []).append(item)
    return found


def _overnight(
    leg: FloatingLeg,
    period: CouponPeriod,
    published: Mapping[tuple[str, date], Sequence[PublishedFixing]],
    instant: float,
    named: str,
) -> Decimal:
    """An overnight period's rate from each day's rate as published by ``instant`` (ADR-0080)."""

    rates = {
        day.rate_on: _published(
            published.get((leg.index, day.rate_on), ()), leg.index, day.rate_on, instant, named
        )
        for day in period.overnight
    }
    return overnight_rate(leg, period.overnight, rates)


def _prints(
    prints: Sequence[PublishedPrint], index: str, instant: float
) -> dict[tuple[str, date], Decimal]:
    """The prints of ``index`` published by ``instant``, the latest of each month."""

    latest: dict[date, PublishedPrint] = {}
    for item in prints:
        if item.index != index or item.at > instant:
            continue
        held = latest.get(item.month)
        if held is None or item.at > held.at:
            latest[item.month] = item
    return {(index, month): item.value for month, item in latest.items()}


def _net(legs: Sequence[tuple[str, Decimal]]) -> Decimal:
    """One date's coupons, netted under the accounting context."""

    total = Decimal(0)
    for _, amount in legs:
        total = ACCOUNTING_CONTEXT.add(total, amount)
    return total


def _tau(period: CouponPeriod) -> Decimal:
    return Decimal(repr(period.accrual))


def _settlement_price(record: InstrumentRecord, per_unit: Decimal, named: str) -> Decimal:
    multiplier = economics_for(record.asset_type, record.economics, named).multiplier
    return ACCOUNTING_CONTEXT.divide(per_unit, multiplier)


def rates_payments(
    record: InstrumentRecord,
    calendars: Mapping[str, TradingDayCalendar],
    paid: PaymentTime,
    *,
    start: float,
    end: float,
    fixings: Sequence[PublishedFixing] = (),
    prints: Sequence[PublishedPrint] = (),
) -> RatesPayments:
    """``record``'s payments from ``start`` to ``end``, from its declared terms.

    Args:
        record: A swap, an FRA, a repo, or a bond declaring floater or linker
            terms.
        calendars: Each calendar its terms name, by id.
        paid: When on its date a payment is booked.
        start: The first instant a payment is placed at.
        end: The last.
        fixings: The fixings its floating periods read, as published.
        prints: The index prints a linker reads, as published.

    Raises:
        ScheduleValidationError: If the record declares no rates terms, a
            calendar is missing, a fixing or a print a payment needs is not
            supplied or was published after it, or the record trades after its
            final payment.
    """

    if not isinstance(paid, PaymentTime):
        raise ScheduleValidationError(f"paid is a PaymentTime, got {paid!r}.")
    if end < start:
        raise ScheduleValidationError(f"A window runs forward: {start!r} to {end!r} does not.")
    terms = record.terms
    named = f"{record.symbol} on {record.exchange}"
    if not isinstance(terms, CouponTerms):
        raise ScheduleValidationError(
            f"{named} declares no rates terms this books -- a swap's, an FRA's, a floater's, a "
            "linker's, a repo's, a cap's or a floor's -- so nothing here states what it pays. A "
            "credit default "
            "swap, a total return swap, a securities loan and a structured note are booked by "
            "backtesting.contract_payments (ADR-0079)."
        )
    try:
        return _payments(record, terms, calendars, paid, start, end, fixings, prints, named)
    except (RatesError, ConventionError) as exc:
        raise ScheduleValidationError(f"{named}: {exc}") from exc


def _payments(
    record: InstrumentRecord,
    terms: CouponTerms,
    calendars: Mapping[str, TradingDayCalendar],
    paid: PaymentTime,
    start: float,
    end: float,
    fixings: Sequence[PublishedFixing],
    prints: Sequence[PublishedPrint],
    named: str,
) -> RatesPayments:
    ctx = ACCOUNTING_CONTEXT
    # By day, currency and what it is: a side of a swap of two currencies is paid in its own.
    coupons: dict[tuple[date, str, CashFlowKind], list[tuple[str, Decimal]]] = {}

    def owes(day: date, leg: str, amount: Decimal, currency: str, kind: CashFlowKind) -> None:
        coupons.setdefault((day, currency, kind), []).append((leg, amount))

    def add(day: date, leg: str, amount: Decimal) -> None:
        owes(day, leg, amount, record.currency, CashFlowKind.INTEREST)

    final: date
    final_price: Decimal
    if isinstance(terms, SwapTerms | FloaterTerms):
        floating = terms.floating if isinstance(terms, SwapTerms) else terms.leg
        floating_periods = leg_periods(floating, terms.start, terms.length, calendars)
        published = _fixing_index(fixings) if floating.compounding is not None else {}
        for period in floating_periods:
            # Each coupon on the day it pays: its period's end, or its leg's
            # payment lag after it (v4.4, ADR-0080).
            at = paid.instant(period.pays)
            if not start <= at <= end:
                continue
            if floating.compounding is not None:
                rate = _overnight(floating, period, published, at, named)
            else:
                rate = term_rate(floating, period, fixings, at, named)
            amount = ctx.multiply(
                ctx.multiply(period_notional(floating, period), ctx.add(rate, floating.spread)),
                _tau(period),
            )
            add(period.pays, "floating", -amount if isinstance(terms, SwapTerms) else amount)
        if isinstance(terms, SwapTerms):
            fixed = leg_periods(terms.fixed, terms.start, terms.length, calendars)
            for period in fixed:
                at = paid.instant(period.pays)
                if start <= at <= end:
                    add(
                        period.pays,
                        "fixed",
                        ctx.multiply(
                            ctx.multiply(period_notional(terms.fixed, period), terms.fixed.rate),
                            _tau(period),
                        ),
                    )
            # Closed after both legs' last payments: legs whose conventions end
            # them on different days each pay their last before it (v4.4).
            final, final_price = max(fixed[-1].pays, floating_periods[-1].pays), Decimal(0)
        else:
            final = floating_periods[-1].pays
            final_price = terms.redemption
    elif isinstance(terms, LinkerTerms):
        periods = leg_periods(terms.leg, terms.start, terms.length, calendars)
        for period in periods:
            at = paid.instant(period.pays)
            if not start <= at <= end:
                continue
            ratio = index_ratio(terms, period.end, _prints(prints, terms.index, at))
            real = ctx.multiply(ctx.multiply(terms.leg.notional, terms.leg.rate), _tau(period))
            add(period.pays, "indexed", ctx.multiply(real, ratio))
        final, final_price = periods[-1].pays, Decimal(0)
        # What it is repaid at is read from prints no one has until it is: asked for only where
        # the window reaches it (V45-F60).
        if start <= paid.instant(final) <= end:
            final_price = linker_principal(
                terms, _prints(prints, terms.index, paid.instant(final)), calendars
            )
    elif isinstance(terms, CapFloorTerms):
        periods = leg_periods(terms.leg, terms.start, terms.length, calendars)
        published = _fixing_index(fixings) if terms.leg.compounding is not None else {}
        for period in periods[terms.first :]:
            at = paid.instant(period.pays)
            if not start <= at <= end:
                continue
            rate = (
                term_rate(terms.leg, period, fixings, at, named)
                if terms.leg.compounding is None
                else _overnight(terms.leg, period, published, at, named)
            )
            past = ctx.subtract(ctx.add(rate, terms.leg.spread), terms.strike)
            if terms.kind is RateOption.FLOOR:
                past = -past
            if past > 0:
                notional = period_notional(terms.leg, period)
                amount = ctx.multiply(ctx.multiply(notional, past), _tau(period))
                add(period.pays, terms.kind.value, amount)
        final, final_price = periods[-1].pays, Decimal(0)
    elif isinstance(terms, TwoLegSwapTerms):
        final = _two_legs(terms, calendars, paid, start, end, fixings, named, owes)
        final_price = Decimal(0)
    elif isinstance(terms, FraTerms):
        final, final_price = terms.start, Decimal(0)
        at = paid.instant(final)
        if start <= at <= end:
            found = resolve_calendars(terms.calendars, calendars, "An FRA")
            fixed_on = subtract_business_days(terms.start, terms.fixing_lag, found)
            final_price = fra_settlement(
                terms, _published(fixings, terms.index, fixed_on, at, named)
            )
    else:
        final, final_price = terms.end, repo_repayment(terms)
    distributions = [
        ScheduledDistribution(
            record.asset_id,
            _net(legs),
            currency,
            paid.instant(day),
            kind,
            f"{record.symbol}:{day.isoformat()}:{'+'.join(leg for leg, _ in legs)}",
        )
        for (day, currency, kind), legs in sorted(coupons.items(), key=lambda item: item[0])
    ]
    settlements = []
    closes = paid.instant(final)
    if start <= closes <= end:
        last = record.as_of(closes).last_trade_at
        if last is None or last > closes:
            raise ScheduleValidationError(
                f"{named} pays its last on {final}, at {closes!r}, and "
                + ("declares no last trading instant" if last is None else f"trades until {last!r}")
                + ": its settlement closes every position, so it stops trading by then. "
                "Declare InstrumentRecord.last_trade_at at or before it."
            )
        price = _settlement_price(record, final_price, named)
        settlements.append(
            ScheduledSettlement(
                ContractSettlement(record.asset_id, price, f"{record.symbol}:final"), closes
            )
        )
    return RatesPayments(tuple(distributions), tuple(settlements))


def _two_legs(
    terms: TwoLegSwapTerms,
    calendars: Mapping[str, TradingDayCalendar],
    paid: PaymentTime,
    start: float,
    end: float,
    fixings: Sequence[PublishedFixing],
    named: str,
    owes: Callable[[date, str, Decimal, str, CashFlowKind], None],
) -> date:
    """Each side's interest and principal, in its own currency; when the last of either is paid.

    A side's notional is lent at the start, the other way from its interest, and returned at the
    end; and what it falls by between two periods, or rises by, is paid on the day they meet.
    """

    ctx = ACCOUNTING_CONTEXT

    def within(day: date) -> float | None:
        at = paid.instant(day)
        return at if start <= at <= end else None

    last = terms.start
    for name, side, sign in (("receives", terms.receives, 1), ("pays", terms.pays, -1)):
        leg = side.leg
        periods = leg_periods(leg, terms.start, terms.length, calendars)
        last = max(last, periods[-1].pays, periods[-1].end)
        published = (
            _fixing_index(fixings)
            if isinstance(leg, FloatingLeg) and leg.compounding is not None
            else {}
        )
        days = reset_days(terms, side, periods, calendars)

        def notional(
            number: int,
            at: float,
            *,
            days: Sequence[date | None] = days,
            side: SwapSide = side,
            periods: Sequence[CouponPeriod] = periods,
        ) -> Decimal:
            """A period's notional as ``at`` knows it: its own, or set by a published rate."""

            day = days[number]
            if day is None:
                return period_notional(side.leg, periods[number])
            assert terms.reset is not None
            other = terms.pays if side is terms.receives else terms.receives
            rate = _published(fixings, terms.reset.index, day, at, named)
            return ctx.multiply(other.leg.notional, rate)

        for number, period in enumerate(periods):
            at = within(period.pays)
            if at is None:
                continue
            if isinstance(leg, FixedLeg):
                rate = leg.rate
            elif leg.compounding is not None:
                rate = ctx.add(_overnight(leg, period, published, at, named), leg.spread)
            else:
                rate = ctx.add(term_rate(leg, period, fixings, at, named), leg.spread)
            interest = ctx.multiply(ctx.multiply(notional(number, at), rate), _tau(period))
            owes(period.pays, name, sign * interest, side.currency, CashFlowKind.INTEREST)
        if terms.exchange is PrincipalExchange.NONE:
            continue
        lent = terms.exchange is PrincipalExchange.INITIAL_AND_FINAL
        # (the day, the period that ends then, the period that starts then)
        meets: list[tuple[date, int | None, int | None]] = []
        if lent:
            meets.append((periods[0].start, None, 0))
        for n, period in enumerate(periods):
            meets.append((period.end, n, n + 1 if n + 1 < len(periods) else None))
        for day, over, begins in meets:
            at = within(day)
            if at is None:
                continue
            returned = Decimal(0) if over is None else notional(over, at)
            lends = Decimal(0) if begins is None else notional(begins, at)
            moved = ctx.subtract(returned, lends)
            if moved:
                owes(day, name, sign * moved, side.currency, CashFlowKind.PRINCIPAL)
    return last
