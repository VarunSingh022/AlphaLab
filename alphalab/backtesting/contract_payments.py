"""Booking a CDS, a total return swap, a securities loan and a structured note (v4.4, ADR-0079).

Ledger FUT-055. As ADR-0065's rates instruments are booked by
:mod:`alphalab.backtesting.rates_payments`, these four are booked from their
declared terms (:mod:`alphalab.rates.terms`) as the run's own schedule entries:
each payment a :class:`~alphalab.backtesting.schedule.ScheduledDistribution`
per unit held -- received on a long, paid on a short -- and the contract's end a
:class:`~alphalab.backtesting.schedule.ScheduledSettlement` closing every
position at the price its terms state, per unit of the record's quoted price.

* **A credit default swap**: each premium coupon, paid by the protection buyer,
  ``-coupon * notional * tau``. A :class:`CreditEvent` of its reference
  determined on or before the last period's end stops the premium: the buyer
  pays the premium accrued from the period's start to the determination day,
  and the swap settles at the auction's settlement at ``(1 - recovery)`` of its
  notional. Without one, it settles at nothing once its last coupon is paid.
* **A total return swap**: at each period's end, ``units`` times the
  reference's change in published price over the period and every dividend
  it went ex in it, less the funding coupon; at nothing after its last.
* **A securities loan**: the fee billed at each billing period's end,
  ``fee * value * tau``, booked as a ``FEE`` -- earned by the lender, charged
  to the borrower; at nothing at its end. Every other payment is ``INTEREST``,
  as a swap's coupons are.
* **A structured note**: each coupon whose condition holds on its observation
  day, at its payment day; the first early redemption reached, at its payment
  day and nothing after it; else the redemption at maturity of the final
  performance.

Every price, fixing, dividend and event is read only from what was published
by the instant of the payment that needs it, the latest where something was
republished, and a payment that needs one not supplied, or published only
after it, is refused when the schedule is built: never assumed, never read
early. A contract that ends early -- at a credit event, or an early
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
    CreditDefaultSwapTerms,
    FixedLeg,
    RatesError,
    SecuritiesLoanTerms,
    StructuredNoteTerms,
    TotalReturnSwapTerms,
    leg_periods,
    loan_periods,
)

__all__ = [
    "CreditEvent",
    "PublishedPrice",
    "ReferenceDividend",
    "credit_default_payments",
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


def _price(
    prices: Sequence[PublishedPrice], asset_id: str, day: date, instant: float, named: str
) -> Decimal:
    stated = [p for p in prices if p.asset_id == asset_id and p.on == day]
    if not stated:
        raise ScheduleValidationError(
            f"{named}'s payment at {instant!r} needs {asset_id}'s price on {day}, and none is "
            "supplied: a payment's price is never assumed."
        )
    known = [p for p in stated if p.at <= instant]
    if not known:
        raise ScheduleValidationError(
            f"{named}'s payment at {instant!r} needs {asset_id}'s price on {day}, published "
            f"only at {min(p.at for p in stated)!r}, after it."
        )
    latest = max(p.at for p in known)
    values = {p.value for p in known if p.at == latest}
    if len(values) > 1:
        raise ScheduleValidationError(
            f"{asset_id}'s price on {day} is published twice at {latest!r}, as {sorted(values)}."
        )
    (value,) = values
    if not value.is_finite() or value <= 0:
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


# --- a credit default swap ------------------------------------------------------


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
    try:
        periods = leg_periods(terms.premium, terms.start, terms.length, calendars)
    except (RatesError, ConventionError) as exc:
        raise ScheduleValidationError(f"{named}: {exc}") from exc
    last = periods[-1].end
    covered = {
        event
        for event in events
        if event.reference == terms.reference and terms.start <= event.determined_on <= last
    }
    if len(covered) > 1:
        raise ScheduleValidationError(
            f"{terms.reference} has {len(covered)} different credit events in {named}'s life: a "
            "swap is triggered once."
        )
    event = next(iter(covered), None)
    leg = terms.premium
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
    if event is None:
        closes = paid.instant(last)
        if start <= closes <= end:
            settlements.append(_settlement(record, Decimal(0), closes, "expired", named))
        return RatesPayments(tuple(distributions), tuple(settlements))
    closes = paid.instant(event.settled_on)
    if event.at > closes:
        raise ScheduleValidationError(
            f"{named} settles {terms.reference}'s credit event at {closes!r}, and the auction's "
            f"result was published at {event.at!r}, after it: a settlement reads only what was "
            "published by its instant."
        )
    # The period the event falls inside, if any: one determined on a coupon day
    # owes nothing beyond the coupon that day paid.
    current = next((p for p in periods if p.start <= event.determined_on < p.end), None)
    if start <= closes <= end:
        accrued = Decimal(0)
        if current is not None:
            span = (current.end - current.start).days
            elapsed = (event.determined_on - current.start).days
            accrued = _CTX.divide(
                _CTX.multiply(_CTX.multiply(coupon, _tau(current)), Decimal(elapsed)),
                Decimal(span),
            )
        if accrued:
            distributions.append(
                _distribution(
                    record, _CTX.minus(accrued), closes, f"{event.determined_on}:accrued premium"
                )
            )
        protection = _CTX.multiply(leg.notional, _CTX.subtract(Decimal(1), event.recovery))
        settlements.append(_settlement(record, protection, closes, "credit event", named))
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
    published = _fixing_index(fixings)
    for period in periods:
        at = paid.instant(period.end)
        if not start <= at <= end:
            continue
        opening = _price(prices, terms.reference, period.start, at, named)
        closing = _price(prices, terms.reference, period.end, at, named)
        paid_out = Decimal(0)
        for dividend in dividends:
            if (
                dividend.asset_id == terms.reference
                and period.start < dividend.ex_on <= period.end
                and dividend.at <= at
            ):
                paid_out = _CTX.add(paid_out, dividend.amount)
        performance = _CTX.multiply(
            terms.units, _CTX.add(_CTX.subtract(closing, opening), paid_out)
        )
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
        cost = _CTX.multiply(_CTX.multiply(funding.notional, rate), _tau(period))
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
) -> RatesPayments:
    """A securities loan's fees and its return from ``start`` to ``end``: see above.

    Raises:
        ScheduleValidationError: If the record declares no
            :class:`~alphalab.rates.terms.SecuritiesLoanTerms`, or trades after
            the loan ends.
    """

    _window(paid, start, end)
    terms = _terms(record, SecuritiesLoanTerms, "securities loan")
    named = _named(record)
    rate = _CTX.multiply(terms.fee, terms.value)
    distributions = []
    periods = loan_periods(terms, calendars)
    for period in periods:
        at = paid.instant(period.end)
        if start <= at <= end:
            fee = _CTX.multiply(rate, _tau(period))
            distributions.append(
                _distribution(record, fee, at, f"{period.end}:fee", CashFlowKind.FEE)
            )
    settlements = []
    closes = paid.instant(terms.end)
    if start <= closes <= end:
        settlements.append(_settlement(record, Decimal(0), closes, "returned", named))
    return RatesPayments(tuple(distributions), tuple(settlements))


# --- a structured note -----------------------------------------------------------------


def structured_note_payments(
    record: InstrumentRecord,
    paid: PaymentTime,
    *,
    start: float,
    end: float,
    prices: Sequence[PublishedPrice],
) -> RatesPayments:
    """A structured note's coupons and its redemption from ``start`` to ``end``: see above.

    Every observation up to ``end`` is read -- an early redemption before the
    window redeems the note before it, leaving nothing to pay in it -- and only
    payments in the window are placed.

    Raises:
        ScheduleValidationError: If the record declares no
            :class:`~alphalab.rates.terms.StructuredNoteTerms`, a price an
            observation needs is not supplied or was published after its
            payment, or the record trades after the note is redeemed.
    """

    _window(paid, start, end)
    terms = _terms(record, StructuredNoteTerms, "structured note")
    named = _named(record)
    initial = terms.initial
    if initial is None:
        initial = _price(prices, terms.underlying, terms.issue, paid.instant(terms.issue), named)
    coupons = {c.observed: c for c in terms.coupons}
    calls = {a.observed: a for a in terms.autocalls}
    days = sorted(set(coupons) | set(calls) | {terms.final_observed})
    distributions: list[ScheduledDistribution] = []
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
        level = _price(prices, terms.underlying, day, payment, named)
        performance = _CTX.divide(level, initial)
        if coupon is not None and (coupon.barrier is None or performance >= coupon.barrier):
            at = paid.instant(coupon.paid)
            if start <= at <= end:
                amount = _CTX.multiply(terms.notional, coupon.rate)
                distributions.append(_distribution(record, amount, at, f"{coupon.paid}:coupon"))
        if call is not None and performance >= call.level:
            closes = paid.instant(call.paid)
            if start <= closes <= end:
                per_unit = _CTX.multiply(terms.notional, call.redemption)
                settlements.append(_settlement(record, per_unit, closes, "autocall", named))
            break
        if day == terms.final_observed:
            closes = paid.instant(terms.maturity)
            if start <= closes <= end:
                per_unit = _CTX.multiply(terms.notional, terms.redemption(performance))
                settlements.append(_settlement(record, per_unit, closes, "maturity", named))
    return RatesPayments(tuple(distributions), tuple(settlements))
