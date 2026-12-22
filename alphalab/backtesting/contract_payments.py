"""Booking a CDS, a credit index, a total return swap, a securities loan and a note (v4.4).

ADR-0079 and ADR-0083 (ledger FUT-055, LIM-014). As ADR-0065's rates
instruments are booked by :mod:`alphalab.backtesting.rates_payments`, these are
booked from their declared terms (:mod:`alphalab.rates.terms`) as the run's own
schedule entries: each payment a
:class:`~alphalab.backtesting.schedule.ScheduledDistribution` per unit held --
received on a long, paid on a short -- and the contract's end a
:class:`~alphalab.backtesting.schedule.ScheduledSettlement` closing every
position at the price its terms state, per unit of the record's quoted price.

* **A credit default swap**: each premium coupon, paid by the protection buyer,
  ``-coupon * notional * tau``. A :class:`CreditEvent` of its reference
  determined on or before the last period's end stops the premium: the buyer
  pays the premium accrued from the period's start to the determination day,
  and the swap settles at the auction's settlement at ``(1 - recovery)`` of its
  notional. Without one, it settles at nothing once its last coupon is paid.
* **A credit index swap**: the same premium on what survives of it, the weights
  of the constituents no event has been determined of by a period's end. Each
  constituent's event pays its share at its own auction's settlement -- its
  weight of ``(1 - recovery)`` of the notional, less the premium accrued on it
  -- and the swap goes on with the rest. It settles at nothing once its last
  coupon and its last auction are paid. What falls due at one instant is one
  payment, its net.
* **A total return swap**: at each period's end, its units times the
  reference's change in published price over the period and every dividend
  it went ex in it, less the funding coupon, on the units and the notional its
  ``reset`` gives the period; at nothing after its last.
* **A securities loan**: the fee billed at each billing period's end, booked as
  a ``FEE`` -- earned by the lender, charged to the borrower -- on its stated
  value, ``fee * value * tau``, or, marked again each day, on each day's
  published price; at nothing at its end. Every other payment is ``INTEREST``,
  as a swap's coupons are.
* **A structured note**: each coupon whose condition holds on its observation
  day, at its payment day; the first early redemption reached, at its payment
  day and nothing after it; else the redemption at maturity of the final
  performance, by the payoff its barrier leaves it with. A barrier watched
  continuously is read from each day's :class:`PublishedRange`, one watched on
  each day's close from its :class:`PublishedPrice`, on every business day of
  its window to the first that touches it.

Every price, range, fixing, dividend and event is read only from what was
published by the instant of the payment that needs it, the latest where
something was republished, and a payment that needs one not supplied, or
published only after it, is refused when the schedule is built: never assumed,
never read early. A contract that ends early -- at a credit event, or an early
redemption -- settles then, so its record must stop trading by then.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from alphalab.backtesting.rates_payments import (
    PaymentTime,
    PublishedFixing,
    RatesPayments,
    _compounded,
    _fixing_index,
    _net,
    _published,
    _settlement_price,
    _tau,
)
from alphalab.backtesting.schedule import (
    ScheduledDistribution,
    ScheduledSettlement,
    ScheduleValidationError,
)
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.conventions.exceptions import ConventionError
from alphalab.conventions.settlement import TradingDayCalendar
from alphalab.instrument.record import InstrumentRecord
from alphalab.portfolio.corporate_actions import CashFlowKind, ContractSettlement
from alphalab.rates import (
    BarrierDirection,
    BarrierObservation,
    CouponPeriod,
    CreditDefaultSwapTerms,
    CreditIndexTerms,
    FixedLeg,
    RatesError,
    SecuritiesLoanTerms,
    StructuredNoteTerms,
    TotalReturnSwapTerms,
    barrier_days,
    leg_periods,
    loan_marks,
    loan_periods,
)
from alphalab.rates.terms import OVERNIGHT_BASES

__all__ = [
    "CreditEvent",
    "PublishedPrice",
    "PublishedRange",
    "ReferenceDividend",
    "barrier_touched",
    "credit_default_payments",
    "credit_index_payments",
    "securities_loan_payments",
    "structured_note_payments",
    "total_return_payments",
]

_CTX = ACCOUNTING_CONTEXT


@dataclass(frozen=True, slots=True)
class CreditEvent:
    """A credit event of a reference entity, as its auction published it.

    Attributes:
        reference: The reference entity, as a credit default swap names it.
        determined_on: The event's determination day: protection covers an
            event determined on or before a swap's last period's end.
        recovery: The auction's final price, a fraction of par in ``[0, 1]``.
        settled_on: The auction's settlement day, on or after the determination.
        at: The instant the result was published: a settlement reads it from
            then on.

    Raises:
        ScheduleValidationError: If a field is malformed.
    """

    reference: str
    determined_on: date
    recovery: Decimal
    settled_on: date
    at: float

    def __post_init__(self) -> None:
        if not isinstance(self.reference, str) or not self.reference.strip():
            raise ScheduleValidationError("A credit event names its reference entity.")
        if not isinstance(self.recovery, Decimal) or not 0 <= self.recovery <= 1:
            raise ScheduleValidationError(
                f"A recovery is a fraction of par in [0, 1], got {self.recovery!r}."
            )
        if self.settled_on < self.determined_on:
            raise ScheduleValidationError(
                "An auction settles on or after the event it settles is determined."
            )


@dataclass(frozen=True, slots=True)
class PublishedPrice:
    """An instrument's price on a day, as it was published.

    Attributes:
        asset_id: The instrument, as a contract's terms name it.
        on: The day the price is for: a reset's, or an observation's.
        value: The price.
        at: The instant it was published.
    """

    asset_id: str
    on: date
    value: Decimal
    at: float


@dataclass(frozen=True, slots=True)
class PublishedRange:
    """The lowest and highest price an instrument traded at on a day, as published.

    What a barrier watched continuously is read from (ADR-0083): a day whose
    range reached the level touched it, whatever its close. It is the range of
    every trade the terms count, as the source they name publishes it.

    Attributes:
        asset_id: The instrument, as a contract's terms name it.
        on: The day.
        low: Its lowest price.
        high: Its highest.
        at: The instant it was published, after the day's last trade.

    Raises:
        ScheduleValidationError: If the range is not one: a price not
            positive, or a low above its high.
    """

    asset_id: str
    on: date
    low: Decimal
    high: Decimal
    at: float

    def __post_init__(self) -> None:
        for value in (self.low, self.high):
            if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
                raise ScheduleValidationError(
                    f"{self.asset_id}'s range on {self.on} is two positive prices, got {value!r}."
                )
        if self.low > self.high:
            raise ScheduleValidationError(
                f"{self.asset_id}'s range on {self.on} runs from {self.low} to {self.high}."
            )


@dataclass(frozen=True, slots=True)
class ReferenceDividend:
    """A dividend of a total return swap's reference, per reference unit, as declared.

    Attributes:
        asset_id: The reference.
        ex_on: Its ex day: it belongs to the period that day falls in.
        amount: Per reference unit, in the swap's currency.
        at: The instant it was declared.
    """

    asset_id: str
    ex_on: date
    amount: Decimal
    at: float


def _named(record: InstrumentRecord) -> str:
    return f"{record.symbol} on {record.exchange}"


def _window(paid: PaymentTime, start: float, end: float) -> None:
    if not isinstance(paid, PaymentTime):
        raise ScheduleValidationError(f"paid is a PaymentTime, got {paid!r}.")
    if end < start:
        raise ScheduleValidationError(f"A window runs forward: {start!r} to {end!r} does not.")


type _Published[T: (PublishedPrice, PublishedRange)] = Mapping[tuple[str, date], Sequence[T]]


def _by_day[T: (PublishedPrice, PublishedRange)](items: Sequence[T]) -> _Published[T]:
    """Every publication of each asset's day, so a payment that reads many scans none."""

    found: dict[tuple[str, date], list[T]] = {}
    for item in items:
        found.setdefault((item.asset_id, item.on), []).append(item)
    return found


def _latest[T: (PublishedPrice, PublishedRange)](
    published: _Published[T], asset_id: str, day: date, instant: float, named: str, what: str
) -> T:
    """What was published of ``asset_id``'s ``day`` by ``instant``, the latest."""

    stated = published.get((asset_id, day))
    if not stated:
        raise ScheduleValidationError(
            f"{named}'s payment at {instant!r} needs {asset_id}'s {what} on {day}, and none is "
            f"supplied: a payment's {what} is never assumed."
        )
    known = [item for item in stated if item.at <= instant]
    if not known:
        raise ScheduleValidationError(
            f"{named}'s payment at {instant!r} needs {asset_id}'s {what} on {day}, published "
            f"only at {min(item.at for item in stated)!r}, after it."
        )
    last = max(item.at for item in known)
    found = {item for item in known if item.at == last}
    if len(found) > 1:
        raise ScheduleValidationError(
            f"{asset_id}'s {what} on {day} is published twice at {last!r}, as "
            f"{' and '.join(sorted(repr(item) for item in found))}."
        )
    return found.pop()


def _price(
    prices: _Published[PublishedPrice], asset_id: str, day: date, instant: float, named: str
) -> Decimal:
    value = _latest(prices, asset_id, day, instant, named, "price").value
    if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
        raise ScheduleValidationError(f"{asset_id}'s price on {day} is {value}, not a price.")
    return value


def _distribution(
    record: InstrumentRecord,
    amount: Decimal,
    at: float,
    label: str,
    kind: CashFlowKind = CashFlowKind.INTEREST,
) -> ScheduledDistribution:
    return ScheduledDistribution(
        record.asset_id, amount, record.currency, at, kind, f"{record.symbol}:{label}"
    )


def _netted(
    record: InstrumentRecord, parts: Sequence[tuple[float, str, Decimal]]
) -> list[ScheduledDistribution]:
    """One distribution for each instant something is paid at, in order: the net of all it pays.

    A run applies one distribution of a kind to an asset at an instant, so what
    is due together is booked together: a constituent's loss with the premium
    accrued on it, or two coupons with one payment day.
    """

    due: dict[float, list[tuple[str, Decimal]]] = {}
    for at, label, amount in parts:
        due.setdefault(at, []).append((label, amount))
    return [
        _distribution(record, _net(legs), at, "+".join(label for label, _ in legs))
        for at, legs in sorted(due.items())
    ]


def _settlement(
    record: InstrumentRecord, per_unit: Decimal, closes: float, label: str, named: str
) -> ScheduledSettlement:
    if record.last_trade_at is None or record.last_trade_at > closes:
        raise ScheduleValidationError(
            f"{named} settles at {closes!r} ({label}), and "
            + (
                "declares no last trading instant"
                if record.last_trade_at is None
                else f"trades until {record.last_trade_at!r}"
            )
            + ": its settlement closes every position, so it stops trading by then. Declare "
            "InstrumentRecord.last_trade_at at or before it -- a contract that ends early, at a "
            "credit event or an early redemption, stops trading then."
        )
    price = _settlement_price(record, per_unit, named)
    return ScheduledSettlement(
        ContractSettlement(record.asset_id, price, f"{record.symbol}:{label}"), closes
    )


def _terms[T](record: InstrumentRecord, kind: type[T], what: str) -> T:
    terms = record.terms
    if not isinstance(terms, kind):
        raise ScheduleValidationError(
            f"{_named(record)} declares no {what} terms, so nothing states what it pays."
        )
    return terms


# --- credit: a default swap and an index --------------------------------------------


def _credit_events(
    events: Sequence[CreditEvent],
    references: Sequence[str],
    life: tuple[date, date],
    paid: PaymentTime,
    named: str,
) -> dict[str, CreditEvent]:
    """The event each reference has in a contract's life, refusing two of one or one read early."""

    first, last = life
    covered: dict[str, set[CreditEvent]] = {}
    wanted = set(references)
    for event in events:
        if event.reference in wanted and first <= event.determined_on <= last:
            covered.setdefault(event.reference, set()).add(event)
    found: dict[str, CreditEvent] = {}
    for reference, stated in covered.items():
        if len(stated) > 1:
            raise ScheduleValidationError(
                f"{reference} has {len(stated)} different credit events in {named}'s life: "
                "protection on it is triggered once."
            )
        (event,) = stated
        closes = paid.instant(event.settled_on)
        if event.at > closes:
            raise ScheduleValidationError(
                f"{named} settles {reference}'s credit event at {closes!r}, and the auction's "
                f"result was published at {event.at!r}, after it: a settlement reads only what "
                "was published by its instant."
            )
        found[reference] = event
    return found


def _accrued_to(event: CreditEvent, periods: Sequence[CouponPeriod]) -> Decimal:
    """The year fraction the premium accrued to an event, since the last coupon it paid.

    Nothing where the event was determined on a coupon day: that day's coupon
    paid for all of it.
    """

    current = next((p for p in periods if p.start <= event.determined_on < p.end), None)
    if current is None:
        return Decimal(0)
    elapsed = Decimal((event.determined_on - current.start).days)
    span = Decimal((current.end - current.start).days)
    return _CTX.divide(_CTX.multiply(_tau(current), elapsed), span)


def credit_default_payments(
    record: InstrumentRecord,
    calendars: Mapping[str, TradingDayCalendar],
    paid: PaymentTime,
    *,
    start: float,
    end: float,
    events: Sequence[CreditEvent] = (),
) -> RatesPayments:
    """A credit default swap's premium and its settlement from ``start`` to ``end``: see above.

    Raises:
        ScheduleValidationError: If the record declares no
            :class:`~alphalab.rates.terms.CreditDefaultSwapTerms`, a calendar is
            missing, its reference has two different events in its life, an
            event's result was published after the settlement that reads it,
            or the record trades after it settles.
    """

    _window(paid, start, end)
    terms = _terms(record, CreditDefaultSwapTerms, "credit default swap")
    named = _named(record)
    leg = terms.premium
    try:
        periods = leg_periods(leg, terms.start, terms.length, calendars)
    except (RatesError, ConventionError) as exc:
        raise ScheduleValidationError(f"{named}: {exc}") from exc
    last = periods[-1].end
    event = _credit_events(events, (terms.reference,), (terms.start, last), paid, named).get(
        terms.reference
    )
    coupon = _CTX.multiply(leg.notional, leg.rate)
    distributions = []
    for period in periods:
        if event is not None and period.end > event.determined_on:
            break
        at = paid.instant(period.end)
        if start <= at <= end:
            amount = _CTX.minus(_CTX.multiply(coupon, _tau(period)))
            distributions.append(_distribution(record, amount, at, f"{period.end}:premium"))
    settlements = []
    closes = paid.instant(last if event is None else event.settled_on)
    if start <= closes <= end:
        if event is None:
            settlements.append(_settlement(record, Decimal(0), closes, "expired", named))
        else:
            accrued = _CTX.multiply(coupon, _accrued_to(event, periods))
            if accrued:
                label = f"{event.determined_on}:accrued premium"
                distributions.append(_distribution(record, _CTX.minus(accrued), closes, label))
            protection = _CTX.multiply(leg.notional, _CTX.subtract(Decimal(1), event.recovery))
            settlements.append(_settlement(record, protection, closes, "credit event", named))
    return RatesPayments(tuple(distributions), tuple(settlements))


def credit_index_payments(
    record: InstrumentRecord,
    calendars: Mapping[str, TradingDayCalendar],
    paid: PaymentTime,
    *,
    start: float,
    end: float,
    events: Sequence[CreditEvent] = (),
) -> RatesPayments:
    """A credit index swap's premium, each event it covers, and its end (ADR-0083): see above.

    ``events`` may hold any reference's: one of no constituent, or determined
    outside the swap's life, is none of its business.

    Raises:
        ScheduleValidationError: If the record declares no
            :class:`~alphalab.rates.terms.CreditIndexTerms`, a calendar is
            missing, a constituent has two different events in the swap's life,
            an event's result was published after the settlement that reads it,
            or the record trades after the swap ends.
    """

    _window(paid, start, end)
    terms = _terms(record, CreditIndexTerms, "credit index")
    named = _named(record)
    leg = terms.premium
    try:
        periods = leg_periods(leg, terms.start, terms.length, calendars)
    except (RatesError, ConventionError) as exc:
        raise ScheduleValidationError(f"{named}: {exc}") from exc
    names = [member.reference for member in terms.constituents]
    found = _credit_events(events, names, (terms.start, periods[-1].end), paid, named)
    coupon = _CTX.multiply(leg.notional, leg.rate)
    parts: list[tuple[float, str, Decimal]] = []
    for period in periods:
        surviving = Decimal(0)
        for member in terms.constituents:
            event = found.get(member.reference)
            if event is None or period.end <= event.determined_on:
                surviving = _CTX.add(surviving, member.weight)
        if surviving:
            owed = _CTX.multiply(_CTX.multiply(coupon, surviving), _tau(period))
            parts.append((paid.instant(period.end), f"{period.end}:premium", _CTX.minus(owed)))
    for member in terms.constituents:
        event = found.get(member.reference)
        if event is None:
            continue
        at, label = paid.instant(event.settled_on), f"{member.reference}:{event.determined_on}"
        accrued = _CTX.multiply(_CTX.multiply(coupon, member.weight), _accrued_to(event, periods))
        if accrued:
            parts.append((at, f"{label}:accrued premium", _CTX.minus(accrued)))
        loss = _CTX.multiply(
            _CTX.multiply(leg.notional, member.weight), _CTX.subtract(Decimal(1), event.recovery)
        )
        parts.append((at, f"{label}:protection", loss))
    distributions = _netted(record, [part for part in parts if start <= part[0] <= end])
    # It stands until its last coupon and its last auction are paid; with no constituent
    # left there is no coupon to wait for.
    auctions = [paid.instant(event.settled_on) for event in found.values()]
    left = len(found) < len(names)
    closes = max([*auctions, *((paid.instant(periods[-1].end),) if left else ())])
    settlements = []
    if start <= closes <= end:
        label = "expired" if left else "every constituent defaulted"
        settlements.append(_settlement(record, Decimal(0), closes, label, named))
    return RatesPayments(tuple(distributions), tuple(settlements))


# --- a total return swap ---------------------------------------------------------


def total_return_payments(
    record: InstrumentRecord,
    calendars: Mapping[str, TradingDayCalendar],
    paid: PaymentTime,
    *,
    start: float,
    end: float,
    prices: Sequence[PublishedPrice],
    fixings: Sequence[PublishedFixing] = (),
    dividends: Sequence[ReferenceDividend] = (),
) -> RatesPayments:
    """A total return swap's period payments and its end from ``start`` to ``end``: see above.

    Raises:
        ScheduleValidationError: If the record declares no
            :class:`~alphalab.rates.terms.TotalReturnSwapTerms`, a calendar is
            missing, a price or fixing a payment needs is not supplied or was
            published after it, or the record trades after its end.
    """

    _window(paid, start, end)
    terms = _terms(record, TotalReturnSwapTerms, "total return swap")
    named = _named(record)
    funding = terms.funding
    try:
        periods = leg_periods(funding, terms.start, terms.length, calendars)
    except (RatesError, ConventionError) as exc:
        raise ScheduleValidationError(f"{named}: {exc}") from exc
    distributions = []
    published, stated = _fixing_index(fixings), _by_day(prices)
    for index, period in enumerate(periods):
        at = paid.instant(period.end)
        if not start <= at <= end:
            continue
        opening = _price(stated, terms.reference, period.start, at, named)
        closing = _price(stated, terms.reference, period.end, at, named)
        units, notional = terms.exposure(opening, first=index == 0)
        paid_out = Decimal(0)
        for dividend in dividends:
            if (
                dividend.asset_id == terms.reference
                and period.start < dividend.ex_on <= period.end
                and dividend.at <= at
            ):
                paid_out = _CTX.add(paid_out, dividend.amount)
        performance = _CTX.multiply(units, _CTX.add(_CTX.subtract(closing, opening), paid_out))
        if isinstance(funding, FixedLeg):
            rate = funding.rate
        elif funding.compounding is not None:
            # An overnight index compounded over the period (ADR-0080), each
            # day's rate as published by the payment.
            try:
                compounded = _compounded(funding, period, calendars, published, at, named)
            except RatesError as exc:
                raise ScheduleValidationError(f"{named}: {exc}") from exc
            rate = _CTX.add(compounded, funding.spread)
        else:
            assert period.fixing is not None
            rate = _CTX.add(
                _published(fixings, funding.index, period.fixing, at, named), funding.spread
            )
        cost = _CTX.multiply(_CTX.multiply(notional, rate), _tau(period))
        distributions.append(
            _distribution(
                record, _CTX.subtract(performance, cost), at, f"{period.end}:total return"
            )
        )
    settlements = []
    closes = paid.instant(periods[-1].end)
    if start <= closes <= end:
        settlements.append(_settlement(record, Decimal(0), closes, "final", named))
    return RatesPayments(tuple(distributions), tuple(settlements))


# --- a securities loan --------------------------------------------------------------


def securities_loan_payments(
    record: InstrumentRecord,
    calendars: Mapping[str, TradingDayCalendar],
    paid: PaymentTime,
    *,
    start: float,
    end: float,
    prices: Sequence[PublishedPrice] = (),
) -> RatesPayments:
    """A securities loan's fees and its return from ``start`` to ``end``: see above.

    ``prices`` holds the security's for a loan marked again each day; one on a
    stated value reads none.

    Raises:
        ScheduleValidationError: If the record declares no
            :class:`~alphalab.rates.terms.SecuritiesLoanTerms`, a calendar is
            missing, a price a bill is marked at is not supplied or was
            published after it, or the record trades after the loan ends.
    """

    _window(paid, start, end)
    terms = _terms(record, SecuritiesLoanTerms, "securities loan")
    named = _named(record)
    stated = _by_day(prices)
    distributions = []
    try:
        periods = loan_periods(terms, calendars)
        for period in periods:
            at = paid.instant(period.end)
            if start <= at <= end:
                accrued = _loan_accrual(terms, period, calendars, stated, at, named)
                fee = _CTX.multiply(terms.fee, accrued)
                distributions.append(
                    _distribution(record, fee, at, f"{period.end}:fee", CashFlowKind.FEE)
                )
    except (RatesError, ConventionError) as exc:
        raise ScheduleValidationError(f"{named}: {exc}") from exc
    settlements = []
    closes = paid.instant(terms.end)
    if start <= closes <= end:
        settlements.append(_settlement(record, Decimal(0), closes, "returned", named))
    return RatesPayments(tuple(distributions), tuple(settlements))


def _loan_accrual(
    terms: SecuritiesLoanTerms,
    period: CouponPeriod,
    calendars: Mapping[str, TradingDayCalendar],
    prices: _Published[PublishedPrice],
    instant: float,
    named: str,
) -> Decimal:
    """A billing period's loan value times its year fraction: stated, or summed a day at a time."""

    marking = terms.revaluation
    if marking is None:
        assert terms.value is not None
        return _CTX.multiply(terms.value, _tau(period))
    weighed = Decimal(0)
    for mark in loan_marks(terms, period, calendars):
        price = _price(prices, terms.security, mark.price_on, instant, named)
        weighed = _CTX.add(weighed, _CTX.multiply(price, Decimal(mark.days)))
    scale = _CTX.multiply(terms.units, marking.margin)
    return _CTX.divide(_CTX.multiply(scale, weighed), Decimal(OVERNIGHT_BASES[terms.day_count]))


# --- a structured note -----------------------------------------------------------------


def _initials(
    terms: StructuredNoteTerms,
    prices: _Published[PublishedPrice],
    instant: float,
    named: str,
) -> list[Decimal]:
    """Each underlying's initial level: stated, or its price on the issue day."""

    return [
        _price(prices, member.asset_id, terms.issue, instant, named)
        if member.initial is None
        else member.initial
        for member in terms.members
    ]


def _touched(
    terms: StructuredNoteTerms,
    initials: Sequence[Decimal],
    days: Sequence[date],
    prices: _Published[PublishedPrice],
    ranges: _Published[PublishedRange],
    instant: float,
    named: str,
) -> bool:
    """Whether one of ``days`` touched the note's barrier, as published by ``instant``.

    A day's lowest prices are what a barrier from above can be touched by, its
    highest one from below, and its closes one watched on them. Days are read in
    order, to the first that touches it.
    """

    barrier = terms.barrier
    assert barrier is not None
    down = barrier.direction is BarrierDirection.DOWN
    for day in days:
        reached = []
        for member, initial in zip(terms.members, initials, strict=True):
            if barrier.observation is BarrierObservation.CONTINUOUS:
                traded = _latest(ranges, member.asset_id, day, instant, named, "range")
                extreme = traded.low if down else traded.high
            else:
                extreme = _price(prices, member.asset_id, day, instant, named)
            reached.append(_CTX.divide(extreme, initial))
        if barrier.touched_by(terms.performance(reached)):
            return True
    return False


def barrier_touched(
    terms: StructuredNoteTerms,
    calendars: Mapping[str, TradingDayCalendar],
    *,
    through: date,
    at: float,
    prices: Sequence[PublishedPrice] = (),
    ranges: Sequence[PublishedRange] = (),
) -> bool:
    """Whether a note's barrier was touched on a day of its window up to ``through``.

    What :func:`~alphalab.rates.notes.value_structured_note` is told of a
    barrier whose window has begun, read as the booking reads it: from what was
    published by ``at``, the latest where something was republished.

    Args:
        terms: The note.
        calendars: The calendars its barrier names.
        through: The last day read; its window's own last, if that is sooner.
        at: The instant everything read was published by.
        prices: The underlyings' published prices: a barrier watched on each
            day's close, and an initial level the note leaves to its issue.
        ranges: Their published ranges: a barrier watched continuously.

    Raises:
        ScheduleValidationError: If the note has no barrier, a calendar is
            missing, or a day before the first that touched it has no price or
            range published by ``at``.
    """

    if not isinstance(terms, StructuredNoteTerms) or terms.barrier is None:
        raise ScheduleValidationError(f"A note with a barrier has one to touch, got {terms!r}.")
    named = "The note"
    stated = _by_day(prices)
    days = [day for day in _barrier_days(terms, calendars, named) if day <= through]
    if not days:
        return False
    return _touched(
        terms, _initials(terms, stated, at, named), days, stated, _by_day(ranges), at, named
    )


def _barrier_days(
    terms: StructuredNoteTerms, calendars: Mapping[str, TradingDayCalendar], named: str
) -> tuple[date, ...]:
    try:
        return barrier_days(terms, calendars)
    except RatesError as exc:
        raise ScheduleValidationError(f"{named}: {exc}") from exc


def structured_note_payments(
    record: InstrumentRecord,
    calendars: Mapping[str, TradingDayCalendar],
    paid: PaymentTime,
    *,
    start: float,
    end: float,
    prices: Sequence[PublishedPrice],
    ranges: Sequence[PublishedRange] = (),
) -> RatesPayments:
    """A structured note's coupons and its redemption from ``start`` to ``end``: see above.

    Every observation up to ``end`` is read -- an early redemption before the
    window redeems the note before it, leaving nothing to pay in it -- and only
    payments in the window are placed. ``calendars`` holds those a barrier
    names, and ``ranges`` what one watched continuously is read from; a note
    without a barrier reads neither.

    Raises:
        ScheduleValidationError: If the record declares no
            :class:`~alphalab.rates.terms.StructuredNoteTerms`, a calendar is
            missing, a price an observation needs or a day's range its barrier
            does is not supplied or was published after its payment, or the
            record trades after the note is redeemed.
    """

    _window(paid, start, end)
    terms = _terms(record, StructuredNoteTerms, "structured note")
    named = _named(record)
    stated = _by_day(prices)
    coupons = {c.observed: c for c in terms.coupons}
    calls = {a.observed: a for a in terms.autocalls}
    days = sorted(set(coupons) | set(calls) | {terms.final_observed})
    parts: list[tuple[float, str, Decimal]] = []
    settlements: list[ScheduledSettlement] = []
    for day in days:
        coupon, call = coupons.get(day), calls.get(day)
        payment = min(
            paid.instant(item)
            for item in (
                *(() if coupon is None else (coupon.paid,)),
                *(() if call is None else (call.paid,)),
                *((terms.maturity,) if day == terms.final_observed else ()),
            )
        )
        if payment > end:
            break
        # An observation is read once, by the first payment it decides, and an
        # initial level the note leaves to its issue as published by then.
        initials = _initials(terms, stated, payment, named)
        performance = terms.performance(
            [
                _CTX.divide(_price(stated, member.asset_id, day, payment, named), initial)
                for member, initial in zip(terms.members, initials, strict=True)
            ]
        )
        if coupon is not None and (coupon.barrier is None or performance >= coupon.barrier):
            at = paid.instant(coupon.paid)
            if start <= at <= end:
                amount = _CTX.multiply(terms.notional, coupon.rate)
                parts.append((at, f"{coupon.paid}:coupon", amount))
        if call is not None and performance >= call.level:
            closes = paid.instant(call.paid)
            if start <= closes <= end:
                per_unit = _CTX.multiply(terms.notional, call.redemption)
                settlements.append(_settlement(record, per_unit, closes, "autocall", named))
            break
        if day == terms.final_observed:
            closes = paid.instant(terms.maturity)
            if start <= closes <= end:
                touched = terms.barrier is not None and _touched(
                    terms,
                    initials,
                    _barrier_days(terms, calendars, named),
                    stated,
                    _by_day(ranges),
                    closes,
                    named,
                )
                redemption = terms.redemption(performance, touched=touched)
                per_unit = _CTX.multiply(terms.notional, redemption)
                settlements.append(_settlement(record, per_unit, closes, "maturity", named))
    return RatesPayments(tuple(_netted(record, parts)), tuple(settlements))
