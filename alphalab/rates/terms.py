"""A rates instrument's declared terms (v4.3, ADR-0065 section 4).

Each instrument states every leg's notional, currency and day count; its step,
business-day convention and calendars; and, for a floating leg, its index,
reset lag and fixing source. None has a default (AC-12): a swap whose fixed
leg's day count was assumed would accrue a different coupon in every market.

* :class:`SwapTerms`: a single-currency interest rate swap. One unit held
  receives its fixed leg and pays its floating leg, each on its leg's notional
  per unit; a negative quantity is the payer's side.
* :class:`FraTerms`: a forward rate agreement. One unit held receives the
  period's fixing and pays the contract rate on its notional, settled at the
  period's start, discounted at the fixing.
* :class:`FloaterTerms`: a floating-rate note -- a bond whose coupons are a
  floating leg's -- and its redemption.
* :class:`LinkerTerms`: an inflation-linked bond -- real coupons and principal
  scaled by an index's ratio to its base -- read from the index's monthly
  prints by a stated lag and :class:`Indexation`, floored at par or not.
* :class:`RepoTerms`: a repurchase agreement -- cash lent or borrowed from a
  start to an end at a rate, against collateral less a haircut.

Calendars are named by ``calendar_id``. Terms ride on an instrument's record
and are persisted with it, so a calendar is supplied where the terms are used
-- by the run, or by the caller of a valuation -- and one they name that nobody
supplies is refused there.

Rates and notionals are ``Decimal``: a coupon is booked from them exactly, and
the shortest ``repr`` of a period's year fraction -- a correctly rounded value
on every host -- is the only float a booked amount reads.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import Enum
from itertools import pairwise
from types import MappingProxyType
from typing import Any, Final

from alphalab.conventions.business_days import BusinessDayConvention, Tenor
from alphalab.conventions.daycount import DayCount
from alphalab.conventions.exceptions import ConventionInputError
from alphalab.conventions.settlement import TradingDayCalendar
from alphalab.rates._checks import require_basis, require_currency, require_day, require_line
from alphalab.rates.exceptions import RatesInputError
from alphalab.rates.schedule import tenor_months

__all__ = [
    "OVERNIGHT_BASES",
    "RATES_TERMS_KINDS",
    "CompoundedInArrears",
    "CouponTerms",
    "CreditDefaultSwapTerms",
    "FixedLeg",
    "FloaterTerms",
    "FloatingLeg",
    "FraTerms",
    "Indexation",
    "LegSchedule",
    "LinkerTerms",
    "NoteAutocall",
    "NoteCoupon",
    "PayoffSegment",
    "RatesTerms",
    "RepoTerms",
    "SecuritiesLoanTerms",
    "StructuredNoteTerms",
    "SwapTerms",
    "TotalReturnSwapTerms",
    "pays_late_or_compounds",
    "rates_terms_from_primitives",
    "rates_terms_to_primitives",
    "resolve_calendars",
]


def _decimal(value: object, what: str, *, positive: bool = False) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise RatesInputError(f"{what} is a finite Decimal, got {value!r}.")
    if positive and value <= 0:
        raise RatesInputError(f"{what} is positive, got {value}.")
    return value


def _lag(value: object, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise RatesInputError(f"{what} is {value!r}; a non-negative number of business days.")
    return value


def _on_time(schedule: LegSchedule, what: str) -> None:
    """Refuse a payment lag where the contract pays on each period's end (ADR-0079)."""

    if schedule.payment_lag:
        raise RatesInputError(
            f"{what} pays on each period's end, as ADR-0079 books it: a payment lag is not "
            "one of its terms."
        )


def _calendar_ids(value: object, what: str) -> tuple[str, ...]:
    ids = tuple(value) if isinstance(value, tuple | list) else ()
    if not ids or any(not isinstance(i, str) or not i.strip() for i in ids):
        raise RatesInputError(
            f"{what} names at least one calendar by its calendar_id, got {value!r}: no calendar "
            "is assumed open."
        )
    if len(set(ids)) != len(ids):
        raise RatesInputError(f"{what} names a calendar twice: {list(ids)}.")
    return ids


def resolve_calendars(
    ids: Sequence[str], calendars: Mapping[str, TradingDayCalendar], what: str
) -> tuple[TradingDayCalendar, ...]:
    """The calendars ``ids`` name, each supplied in ``calendars``.

    Raises:
        RatesInputError: If an id is not supplied.
    """

    missing = [i for i in ids if i not in calendars]
    if missing:
        raise RatesInputError(
            f"{what} names {', '.join(missing)}, and no calendar of that id is supplied: a "
            "date it would place cannot be."
        )
    return tuple(calendars[i] for i in ids)


@dataclass(frozen=True, slots=True)
class LegSchedule:
    """How a leg's dates are placed: a whole number of steps from the instrument's start.

    Attributes:
        step: The period, in months or years.
        convention: How a date off a business day moves.
        calendars: The calendars a date must be a business day of, by id.
        end_of_month: Whether a start on its month's last business day holds
            each date to its month's last business day.
        payment_lag: Business days, in ``calendars``, from each period's end
            to the day it pays: an overnight-rate swap's payment delay (v4.4,
            ADR-0080). Zero, the default, pays on the period's end, as every
            leg did before.
    """

    step: Tenor
    convention: BusinessDayConvention
    calendars: tuple[str, ...]
    end_of_month: bool
    payment_lag: int = 0

    def __post_init__(self) -> None:
        tenor_months(self.step)
        if not isinstance(self.convention, BusinessDayConvention):
            raise RatesInputError(
                f"A leg's convention is a BusinessDayConvention, got {self.convention!r}."
            )
        object.__setattr__(self, "calendars", _calendar_ids(self.calendars, "A leg"))
        if not isinstance(self.end_of_month, bool):
            raise RatesInputError(f"end_of_month is True or False, got {self.end_of_month!r}.")
        _lag(self.payment_lag, "A leg's payment lag")


#: The day counts an overnight rate compounds under: a day's interest is its
#: rate times its calendar days over a fixed year of days (ADR-0080).
OVERNIGHT_BASES: Final[Mapping[DayCount, int]] = MappingProxyType(
    {DayCount.ACT_360: 360, DayCount.ACT_365_FIXED: 365}
)


@dataclass(frozen=True, slots=True)
class CompoundedInArrears:
    """An overnight index compounded over each period, in arrears (v4.4, ADR-0080).

    The convention of an overnight-rate swap or note -- SOFR, ESTR, SONIA,
    TONA -- as the 2021 ISDA definitions state its options. Each business day
    of a period reads one published overnight rate, weighted by the calendar
    days to the next business day, and the period's rate is
    ``(prod(1 + r_i * d_i / B) - 1) * B / D`` over its ``D`` days, ``B`` the
    basis's days, the spread added after compounding.

    Attributes:
        lookback: Business days back from each day to the day whose rate it
            reads: zero reads each day's own.
        observation_shift: Whether the weights are the observation period's
            -- the period shifted back ``lookback`` business days -- rather
            than the accrual period's. Needs a lookback to shift by.
        lockout: The period's last business days that read the rate before
            them: zero locks none out. Not with a lookback.

    Raises:
        RatesInputError: If a count is not a non-negative integer, a shift has
            no lookback, or a lockout is combined with one.
    """

    lookback: int = 0
    observation_shift: bool = False
    lockout: int = 0

    def __post_init__(self) -> None:
        _lag(self.lookback, "A compounded leg's lookback")
        _lag(self.lockout, "A compounded leg's lockout")
        if not isinstance(self.observation_shift, bool):
            raise RatesInputError(
                f"observation_shift is True or False, got {self.observation_shift!r}."
            )
        if self.observation_shift and not self.lookback:
            raise RatesInputError(
                "An observation shift moves the period back by its lookback, and the lookback "
                "is zero: it would shift nothing."
            )
        if self.lockout and self.lookback:
            raise RatesInputError(
                f"A lockout of {self.lockout} with a lookback of {self.lookback}: the 2021 "
                "definitions state each as its own option, and this states one at a time."
            )


@dataclass(frozen=True, slots=True)
class FixedLeg:
    """A leg paying a fixed rate on its notional, accrued under its basis.

    Attributes:
        notional: Per unit held.
        rate: A year's rate, as a fraction: ``Decimal("0.0425")`` is 4.25%.
        day_count: How each period accrues. A basis that needs a coupon
            period's terms reads each period's own.
        schedule: Its dates.
    """

    notional: Decimal
    rate: Decimal
    day_count: DayCount
    schedule: LegSchedule

    def __post_init__(self) -> None:
        _decimal(self.notional, "A fixed leg's notional", positive=True)
        _decimal(self.rate, "A fixed leg's rate")
        require_basis(self.day_count, "A fixed leg's day count", terms_free=False)
        if not isinstance(self.schedule, LegSchedule):
            raise RatesInputError(f"A leg's schedule is a LegSchedule, got {self.schedule!r}.")


@dataclass(frozen=True, slots=True)
class FloatingLeg:
    """A leg paying an index's fixing plus a spread on its notional.

    Each period's rate is the index's fixing on its fixing date, ``reset_lag``
    business days before the period's start in the schedule's calendars, from
    ``fixing_source``. A fixing a payment needs and nobody supplies is refused
    where it is needed, never assumed.

    Attributes:
        notional: Per unit held.
        index: The index's name, as the supplied fixings name it:
            ``"USD-SOFR"``, ``"EUR-EURIBOR-6M"``.
        spread: Added to each fixing, as a fraction a year.
        day_count: How each period accrues.
        schedule: Its dates.
        reset_lag: Business days from a period's fixing to its start.
        fixing_source: Where its fixings are published, as the supplied
            fixings name it.
        compounding: For an overnight index, how each period compounds its
            daily rates (v4.4, ADR-0080); ``None``, the default, reads one
            fixing a period, as every leg did before. A compounded leg reads
            a rate for every business day, so its ``reset_lag`` is zero -- its
            lookback states how far back it reads -- and its basis is ACT/360
            or ACT/365 (fixed). Its dates are business days of its calendars.
    """

    notional: Decimal
    index: str
    spread: Decimal
    day_count: DayCount
    schedule: LegSchedule
    reset_lag: int
    fixing_source: str
    compounding: CompoundedInArrears | None = None

    def __post_init__(self) -> None:
        _decimal(self.notional, "A floating leg's notional", positive=True)
        require_line(self.index, "A floating leg's index")
        _decimal(self.spread, "A floating leg's spread")
        require_basis(self.day_count, "A floating leg's day count", terms_free=False)
        if not isinstance(self.schedule, LegSchedule):
            raise RatesInputError(f"A leg's schedule is a LegSchedule, got {self.schedule!r}.")
        _lag(self.reset_lag, "A floating leg's reset lag")
        require_line(self.fixing_source, "A floating leg's fixing source")
        compounding = self.compounding
        if compounding is None:
            return
        if not isinstance(compounding, CompoundedInArrears):
            raise RatesInputError(
                f"A floating leg's compounding is CompoundedInArrears or None, got {compounding!r}."
            )
        if self.reset_lag:
            raise RatesInputError(
                f"A compounded leg reads every business day's rate, so it has no reset lag, got "
                f"{self.reset_lag}: a lookback states how far back it reads."
            )
        if self.day_count not in OVERNIGHT_BASES:
            raise RatesInputError(
                f"A compounded leg accrues ACT/360 or ACT/365 (fixed), got {self.day_count.name}: "
                "a day's interest is its rate times its days over a fixed year."
            )
        if self.schedule.convention is BusinessDayConvention.UNADJUSTED:
            raise RatesInputError(
                "A compounded leg's dates are business days, and its schedule is UNADJUSTED: "
                "a period starting on a holiday has no rate to read that day."
            )


@dataclass(frozen=True, slots=True)
class SwapTerms:
    """A single-currency interest rate swap's terms (ADR-0065 section 4).

    One unit held receives the fixed leg and pays the floating leg. Both run
    from ``start`` for ``length``, each by its own schedule.

    Raises:
        RatesInputError: If a field is malformed, or ``length`` is not a whole
            number of either leg's steps.
    """

    currency: str
    start: date
    length: Tenor
    fixed: FixedLeg
    floating: FloatingLeg

    def __post_init__(self) -> None:
        require_currency(self.currency, "A swap's currency")
        require_day(self.start, "A swap's start")
        tenor_months(self.length)
        if not isinstance(self.fixed, FixedLeg) or not isinstance(self.floating, FloatingLeg):
            raise RatesInputError("A swap states a FixedLeg and a FloatingLeg.")
        for leg in (self.fixed, self.floating):
            _whole(self.length, leg.schedule, "A swap")


@dataclass(frozen=True, slots=True)
class FraTerms:
    """A forward rate agreement's terms (ADR-0065 section 4).

    One unit held receives the period's fixing and pays ``rate``, each on
    ``notional`` accrued over ``[start, end]`` under ``day_count``. It settles
    at ``start``: ``notional * (fixing - rate) * tau / (1 + fixing * tau)``,
    the difference discounted from ``end`` at the fixing itself, as the
    market's FRAs settle.

    Raises:
        RatesInputError: If a field is malformed or the period is not one.
    """

    currency: str
    notional: Decimal
    rate: Decimal
    start: date
    end: date
    day_count: DayCount
    index: str
    fixing_lag: int
    calendars: tuple[str, ...]
    fixing_source: str

    def __post_init__(self) -> None:
        require_currency(self.currency, "An FRA's currency")
        _decimal(self.notional, "An FRA's notional", positive=True)
        _decimal(self.rate, "An FRA's rate")
        require_day(self.start, "An FRA's start")
        require_day(self.end, "An FRA's end")
        if self.end <= self.start:
            raise RatesInputError(
                f"An FRA's period runs from {self.start} to a later date, not {self.end}."
            )
        require_basis(self.day_count, "An FRA's day count", terms_free=True)
        require_line(self.index, "An FRA's index")
        _lag(self.fixing_lag, "An FRA's fixing lag")
        object.__setattr__(self, "calendars", _calendar_ids(self.calendars, "An FRA"))
        require_line(self.fixing_source, "An FRA's fixing source")


class Indexation(Enum):
    """How a linker's reference index is read for a date, from monthly prints (ADR-0065 s. 4)."""

    #: The print of the month ``lag_months`` before the date's month.
    MONTHLY = "monthly"
    #: Interpolated by the day of the month between the prints of the months
    #: ``lag_months`` and ``lag_months - 1`` before the date's: on day ``d`` of a
    #: month of ``D`` days, ``I(m - lag) + (d - 1) / D * (I(m - lag + 1) - I(m - lag))``.
    #: The method of US TIPS and of index-linked gilts issued since 2005.
    DAILY_INTERPOLATED = "daily_interpolated"


@dataclass(frozen=True, slots=True)
class FloaterTerms:
    """A floating-rate note's coupon terms: a bond whose coupons are fixings plus a spread.

    One unit held receives each period's ``notional * (fixing + spread) *
    tau``, its fixing as its leg states, and ``redemption`` at maturity: the
    end of ``length`` from ``start``.

    Raises:
        RatesInputError: If a field is malformed, or ``length`` is not a whole
            number of the leg's steps.
    """

    currency: str
    start: date
    length: Tenor
    leg: FloatingLeg
    redemption: Decimal

    def __post_init__(self) -> None:
        require_currency(self.currency, "A floater's currency")
        require_day(self.start, "A floater's start")
        if not isinstance(self.leg, FloatingLeg):
            raise RatesInputError(f"A floater's leg is a FloatingLeg, got {self.leg!r}.")
        _whole(self.length, self.leg.schedule, "A floater")
        _decimal(self.redemption, "A floater's redemption", positive=True)


@dataclass(frozen=True, slots=True)
class LinkerTerms:
    """An inflation-linked bond's coupon terms: real coupons scaled by an index ratio.

    Each coupon pays ``notional * rate * tau * I(t) / base``, where ``I(t)`` is
    the reference index for its payment date by ``indexation`` and
    ``lag_months``, read from the index's monthly prints. At maturity the
    principal pays ``notional * I(T) / base``, or the notional itself when
    ``floored`` and the ratio is below one.

    Attributes:
        leg: The real coupon: its notional, rate, day count and schedule.
        index: The index's name, as its supplied prints name it.
        lag_months: How many months before a date its reference print is.
        indexation: How a date's reference index is read from the prints.
        base: The reference index the bond was issued against.
        floored: Whether the principal is paid at no less than par.

    Raises:
        RatesInputError: If a field is malformed, or ``length`` is not a whole
            number of the leg's steps.
    """

    currency: str
    start: date
    length: Tenor
    leg: FixedLeg
    index: str
    lag_months: int
    indexation: Indexation
    base: Decimal
    floored: bool

    def __post_init__(self) -> None:
        require_currency(self.currency, "A linker's currency")
        require_day(self.start, "A linker's start")
        if not isinstance(self.leg, FixedLeg):
            raise RatesInputError(f"A linker's leg is a FixedLeg, got {self.leg!r}.")
        _whole(self.length, self.leg.schedule, "A linker")
        require_line(self.index, "A linker's index")
        if (
            isinstance(self.lag_months, bool)
            or not isinstance(self.lag_months, int)
            or self.lag_months < 1
        ):
            raise RatesInputError(
                f"A linker's lag is {self.lag_months!r}; a positive number of months, since an "
                "index is printed after the month it measures."
            )
        if not isinstance(self.indexation, Indexation):
            raise RatesInputError(f"indexation is an Indexation, got {self.indexation!r}.")
        _decimal(self.base, "A linker's base index", positive=True)
        if not isinstance(self.floored, bool):
            raise RatesInputError(f"floored is True or False, got {self.floored!r}.")


@dataclass(frozen=True, slots=True)
class RepoTerms:
    """A repurchase agreement's terms: cash lent from its start to its end against collateral.

    One unit held is one unit of cash lent at ``rate`` -- a reverse repo -- and
    repaid at ``end`` with ``rate * tau`` of interest under ``day_count``; a
    negative quantity is cash borrowed, a repo. ``collateral`` names the
    instrument that secures it, and ``haircut`` the fraction of its value that
    lends nothing: cash of ``q`` needs collateral worth ``q / (1 - haircut)``.

    Raises:
        RatesInputError: If a field is malformed, the period is not one, or the
            haircut is not in ``[0, 1)``.
    """

    currency: str
    collateral: str
    rate: Decimal
    start: date
    end: date
    day_count: DayCount
    haircut: Decimal

    def __post_init__(self) -> None:
        require_currency(self.currency, "A repo's currency")
        require_line(self.collateral, "A repo's collateral")
        _decimal(self.rate, "A repo's rate")
        require_day(self.start, "A repo's start")
        require_day(self.end, "A repo's end")
        if self.end <= self.start:
            raise RatesInputError(f"A repo runs from {self.start} to a later date, not {self.end}.")
        require_basis(self.day_count, "A repo's day count", terms_free=True)
        _decimal(self.haircut, "A repo's haircut")
        if not 0 <= self.haircut < 1:
            raise RatesInputError(
                f"A repo's haircut is {self.haircut}; a fraction of the collateral's value, at "
                "least zero and below one."
            )


def _whole(length: Tenor, schedule: LegSchedule, what: str) -> None:
    months = tenor_months(length)  # refuses a length that is not a Tenor in months or years
    if months % tenor_months(schedule.step):
        raise RatesInputError(
            f"{what} of {length.label} is not a whole number of {schedule.step.label} periods; "
            "a stub is refused, not placed."
        )


# --------------------------------------------------------------------------- #
# Credit default swaps, total return swaps, securities loans and structured
# notes (v4.4, ADR-0079, ledger FUT-055)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class CreditDefaultSwapTerms:
    """A single-name credit default swap's terms (v4.4, ADR-0079).

    One unit held buys protection on ``reference``. It pays the premium leg --
    ``premium.rate`` a year on ``premium.notional``, accrued under
    ``premium.day_count`` over each period of ``premium.schedule`` from
    ``start`` for ``length`` -- and, if a credit event of ``reference`` is
    determined on or before the last period's end, receives the notional less
    the recovery the event's auction sets, paying the premium accrued since the
    last payment. A negative quantity sells protection. Which events count, and
    the auction that settles them, are the market's (ISDA's); the run is given
    each event as published (``backtesting.contract_payments.CreditEvent``).

    Raises:
        RatesInputError: If a field is malformed, or ``length`` is not a whole
            number of the premium's steps.
    """

    currency: str
    start: date
    length: Tenor
    reference: str
    premium: FixedLeg

    def __post_init__(self) -> None:
        require_currency(self.currency, "A credit default swap's currency")
        require_day(self.start, "A credit default swap's start")
        tenor_months(self.length)
        require_line(self.reference, "A credit default swap's reference entity")
        if not isinstance(self.premium, FixedLeg):
            raise RatesInputError("A credit default swap states its premium as a FixedLeg.")
        if self.premium.rate < 0:
            raise RatesInputError(
                f"A credit default swap's coupon is {self.premium.rate}: protection is paid "
                "for, not paid to the buyer."
            )
        _whole(self.length, self.premium.schedule, "A credit default swap")
        _on_time(self.premium.schedule, "A credit default swap's premium")


@dataclass(frozen=True, slots=True)
class TotalReturnSwapTerms:
    """A total return swap's terms (v4.4, ADR-0079).

    One unit held receives the total return of ``units`` of ``reference`` --
    the change in its published price over each period of the funding leg's
    schedule, and every dividend it goes ex in the period -- and pays the
    funding leg on the leg's own notional: a floating index plus a spread, or a
    fixed rate. Each period is settled at its end, the reference's price then
    its next start, so the swap is reset to its reference every period. A
    negative quantity pays the total return and receives the funding.

    Raises:
        RatesInputError: If a field is malformed, the units are not positive,
            or ``length`` is not a whole number of the funding leg's steps.
    """

    currency: str
    start: date
    length: Tenor
    reference: str
    units: Decimal
    funding: FixedLeg | FloatingLeg

    def __post_init__(self) -> None:
        require_currency(self.currency, "A total return swap's currency")
        require_day(self.start, "A total return swap's start")
        tenor_months(self.length)
        require_line(self.reference, "A total return swap's reference")
        _decimal(self.units, "A total return swap's reference units", positive=True)
        if not isinstance(self.funding, FixedLeg | FloatingLeg):
            raise RatesInputError(
                "A total return swap states its funding as a FixedLeg or a FloatingLeg."
            )
        _whole(self.length, self.funding.schedule, "A total return swap")
        _on_time(self.funding.schedule, "A total return swap's funding")


@dataclass(frozen=True, slots=True)
class SecuritiesLoanTerms:
    """A securities loan's terms, as an instrument (v4.4, ADR-0079).

    One unit held lends ``units`` of ``security`` from ``start`` to ``end`` and
    earns ``fee`` a year on the loan's stated ``value``, accrued under
    ``day_count`` and billed at the end of each step of ``billing`` from
    ``start``, each date a business day by its convention and calendars, the
    last period ending at ``end`` -- short, if the term is not a whole number
    of steps, as a lending agreement's last bill is -- or once, at ``end``,
    when ``billing`` is ``None``. ``start`` and ``end`` are the loan's own
    dates, stated as a repo's are. A negative quantity borrows, and pays the fee.
    The lent units stay the lender's economically: a dividend they go ex in the
    loan reaches the lender through its holding, as the borrower's manufactured
    payment would. What secures the loan is ``collateral``, named and not booked.

    Raises:
        RatesInputError: If a field is malformed, the period is not one, or a
            units, value or fee is negative.
    """

    currency: str
    security: str
    units: Decimal
    value: Decimal
    fee: Decimal
    day_count: DayCount
    start: date
    end: date
    billing: LegSchedule | None
    collateral: str

    def __post_init__(self) -> None:
        require_currency(self.currency, "A securities loan's currency")
        require_line(self.security, "A securities loan's security")
        _decimal(self.units, "A securities loan's units", positive=True)
        _decimal(self.value, "A securities loan's value", positive=True)
        _decimal(self.fee, "A securities loan's fee")
        if self.fee < 0:
            raise RatesInputError(
                f"A securities loan's fee is {self.fee}: a lender is paid for lending."
            )
        require_basis(self.day_count, "A securities loan's day count", terms_free=True)
        require_day(self.start, "A securities loan's start")
        require_day(self.end, "A securities loan's end")
        if self.end <= self.start:
            raise RatesInputError(
                f"A securities loan runs from {self.start} to a later date, not {self.end}."
            )
        if self.billing is not None and not isinstance(self.billing, LegSchedule):
            raise RatesInputError(
                f"A securities loan's billing is a LegSchedule or None, got {self.billing!r}."
            )
        if self.billing is not None:
            _on_time(self.billing, "A securities loan's billing")
        require_line(self.collateral, "A securities loan's collateral")


@dataclass(frozen=True, slots=True)
class NoteCoupon:
    """One coupon of a structured note.

    Attributes:
        observed: The day the underlying is observed for it.
        paid: The day it is paid: on or after ``observed``.
        rate: The coupon, a fraction of the notional (not a year's rate).
        barrier: Paid only if the underlying closes at or above this fraction
            of its initial level on ``observed``; ``None`` pays it whatever the
            level.
    """

    observed: date
    paid: date
    rate: Decimal
    barrier: Decimal | None

    def __post_init__(self) -> None:
        require_day(self.observed, "A coupon's observation")
        require_day(self.paid, "A coupon's payment")
        if self.paid < self.observed:
            raise RatesInputError("A coupon is paid on or after the day it is observed for.")
        _decimal(self.rate, "A coupon's rate")
        if self.rate < 0:
            raise RatesInputError(f"A coupon is not negative, got {self.rate}.")
        if self.barrier is not None:
            _decimal(self.barrier, "A coupon's barrier", positive=True)


@dataclass(frozen=True, slots=True)
class NoteAutocall:
    """One early redemption of a structured note.

    Attributes:
        observed: The day the underlying is observed for it.
        paid: The day the note is redeemed, if it is: on or after ``observed``.
        level: Redeemed if the underlying closes at or above this fraction of
            its initial level on ``observed``.
        redemption: What it is redeemed at, a fraction of the notional.
    """

    observed: date
    paid: date
    level: Decimal
    redemption: Decimal

    def __post_init__(self) -> None:
        require_day(self.observed, "An autocall's observation")
        require_day(self.paid, "An autocall's payment")
        if self.paid < self.observed:
            raise RatesInputError("An autocall is paid on or after the day it is observed for.")
        _decimal(self.level, "An autocall's level", positive=True)
        _decimal(self.redemption, "An autocall's redemption")
        if self.redemption < 0:
            raise RatesInputError(f"A redemption is not negative, got {self.redemption}.")


@dataclass(frozen=True, slots=True)
class PayoffSegment:
    """One piece of a note's redemption at maturity, linear in the underlying's performance.

    On performances ``x`` -- the final level over the initial -- in
    ``[lower, upper)`` (``upper`` ``None`` for every ``x`` above ``lower``), the
    note redeems ``intercept + slope * x`` of its notional.
    """

    lower: Decimal
    upper: Decimal | None
    intercept: Decimal
    slope: Decimal

    def __post_init__(self) -> None:
        _decimal(self.lower, "A payoff segment's lower bound")
        if self.lower < 0:
            raise RatesInputError(f"A performance is not negative, got {self.lower}.")
        if self.upper is not None:
            _decimal(self.upper, "A payoff segment's upper bound")
            if self.upper <= self.lower:
                raise RatesInputError(
                    f"A payoff segment covers [{self.lower}, {self.upper}), which is empty."
                )
        _decimal(self.intercept, "A payoff segment's intercept")
        _decimal(self.slope, "A payoff segment's slope")

    def redemption(self, performance: Decimal) -> Decimal:
        """``intercept + slope * performance``, a fraction of the notional."""

        return self.intercept + self.slope * performance


@dataclass(frozen=True, slots=True)
class StructuredNoteTerms:
    """A structured note's terms: coupons, early redemptions and a redemption at maturity (v4.4).

    One unit held is ``notional`` of a note on ``underlying``: it receives each
    coupon whose condition holds on its observation day, is redeemed early at
    the first autocall whose level is reached, and otherwise at ``maturity`` at
    ``payoff``'s redemption of the performance on ``final_observed``. Levels are
    fractions of the initial level: ``initial``, stated, or ``None`` to read it
    from the price published for ``issue``. Payments after an early redemption
    are not made. The issuer's credit is not modelled: a note pays what its
    terms say (ADR-0079).

    Raises:
        RatesInputError: If a field is malformed; coupons or autocalls are out
            of order or fall after the final observation; or the payoff's
            segments do not cover every performance from zero, once, in order.
    """

    currency: str
    issue: date
    maturity: date
    notional: Decimal
    underlying: str
    initial: Decimal | None
    coupons: tuple[NoteCoupon, ...]
    autocalls: tuple[NoteAutocall, ...]
    final_observed: date
    payoff: tuple[PayoffSegment, ...]

    def __post_init__(self) -> None:
        require_currency(self.currency, "A structured note's currency")
        require_day(self.issue, "A structured note's issue")
        require_day(self.maturity, "A structured note's maturity")
        require_day(self.final_observed, "A structured note's final observation")
        if not self.issue < self.final_observed <= self.maturity:
            raise RatesInputError(
                "A structured note is issued, observed for the last time and matures in that "
                f"order: {self.issue}, {self.final_observed}, {self.maturity}."
            )
        _decimal(self.notional, "A structured note's notional", positive=True)
        require_line(self.underlying, "A structured note's underlying")
        if self.initial is not None:
            _decimal(self.initial, "A structured note's initial level", positive=True)
        for name, kind in (
            ("coupons", NoteCoupon),
            ("autocalls", NoteAutocall),
            ("payoff", PayoffSegment),
        ):
            items = tuple(getattr(self, name))
            object.__setattr__(self, name, items)
            if not all(isinstance(item, kind) for item in items):
                raise RatesInputError(f"A structured note's {name} are {kind.__name__} values.")
        for name, items in (("coupons", self.coupons), ("autocalls", self.autocalls)):
            observed = [item.observed for item in items]
            if observed != sorted(set(observed)):
                raise RatesInputError(f"A structured note's {name} are observed in order, once.")
            if any(day <= self.issue or day > self.final_observed for day in observed):
                raise RatesInputError(
                    f"A structured note's {name} are observed after its issue and by its final "
                    "observation."
                )
        segments = self.payoff
        if not segments or segments[0].lower != 0:
            raise RatesInputError("A note's payoff covers every performance from zero.")
        for previous, current in pairwise(segments):
            if previous.upper != current.lower:
                raise RatesInputError(
                    "A note's payoff segments meet: each one's upper bound is the next one's "
                    "lower bound."
                )
        if segments[-1].upper is not None:
            raise RatesInputError("A note's last payoff segment covers every higher performance.")

    def redemption(self, performance: Decimal) -> Decimal:
        """The redemption at maturity of ``performance``, a fraction of the notional."""

        for segment in self.payoff:
            if segment.upper is None or performance < segment.upper:
                return segment.redemption(performance)
        raise AssertionError("the payoff covers every performance")  # pragma: no cover


#: A rates instrument's terms -- since v4.4 (ADR-0079), the credit, total return,
#: lending and structured contracts too.
RatesTerms = (
    SwapTerms
    | FraTerms
    | FloaterTerms
    | LinkerTerms
    | RepoTerms
    | CreditDefaultSwapTerms
    | TotalReturnSwapTerms
    | SecuritiesLoanTerms
    | StructuredNoteTerms
)

#: The terms ADR-0065 books through ``backtesting.rates_payments``.
CouponTerms = SwapTerms | FraTerms | FloaterTerms | LinkerTerms | RepoTerms


# --------------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------------- #


def _schedule_out(schedule: LegSchedule) -> dict[str, Any]:
    written: dict[str, Any] = {
        "step": schedule.step.label,
        "convention": schedule.convention.name,
        "calendars": list(schedule.calendars),
        "end_of_month": schedule.end_of_month,
    }
    if schedule.payment_lag:
        # Written only when stated (v4.4, ADR-0080): every other schedule is
        # written, and so identified, as v4.3 wrote it.
        written["payment_lag"] = schedule.payment_lag
    return written


def _schedule_in(value: Mapping[str, Any]) -> LegSchedule:
    return LegSchedule(
        Tenor.parse(str(value["step"])),
        BusinessDayConvention[value["convention"]],
        tuple(str(i) for i in value["calendars"]),
        value["end_of_month"],
        value.get("payment_lag", 0),
    )


def _fixed_out(leg: FixedLeg) -> dict[str, Any]:
    return {
        "notional": str(leg.notional),
        "rate": str(leg.rate),
        "day_count": leg.day_count.name,
        "schedule": _schedule_out(leg.schedule),
    }


def _fixed_in(value: Mapping[str, Any]) -> FixedLeg:
    return FixedLeg(
        Decimal(value["notional"]),
        Decimal(value["rate"]),
        DayCount[value["day_count"]],
        _schedule_in(value["schedule"]),
    )


def _floating_out(leg: FloatingLeg) -> dict[str, Any]:
    written: dict[str, Any] = {
        "notional": str(leg.notional),
        "index": leg.index,
        "spread": str(leg.spread),
        "day_count": leg.day_count.name,
        "schedule": _schedule_out(leg.schedule),
        "reset_lag": leg.reset_lag,
        "fixing_source": leg.fixing_source,
    }
    compounding = leg.compounding
    if compounding is not None:
        # A compounded leg is written with its compounding in place of a reset
        # lag it cannot have (v4.4, ADR-0080), so a reader that knows only
        # one fixing a period refuses it rather than reading one.
        del written["reset_lag"]
        written["compounding"] = {
            "lookback": compounding.lookback,
            "observation_shift": compounding.observation_shift,
            "lockout": compounding.lockout,
        }
    return written


def _floating_in(value: Mapping[str, Any]) -> FloatingLeg:
    stated = value.get("compounding")
    compounding = None
    reset_lag = 0
    if stated is None:
        reset_lag = value["reset_lag"]
    else:
        if "reset_lag" in value:
            raise RatesInputError(
                "A compounded leg is written with no reset lag: this one states both."
            )
        compounding = CompoundedInArrears(
            stated["lookback"], stated["observation_shift"], stated["lockout"]
        )
    return FloatingLeg(
        Decimal(value["notional"]),
        str(value["index"]),
        Decimal(value["spread"]),
        DayCount[value["day_count"]],
        _schedule_in(value["schedule"]),
        reset_lag,
        str(value["fixing_source"]),
        compounding,
    )


def _leg_out(leg: FixedLeg | FloatingLeg) -> dict[str, Any]:
    if isinstance(leg, FixedLeg):
        return {"fixed": _fixed_out(leg)}
    return {"floating": _floating_out(leg)}


def _leg_in(value: Mapping[str, Any]) -> FixedLeg | FloatingLeg:
    if set(value) == {"fixed"}:
        return _fixed_in(value["fixed"])
    if set(value) == {"floating"}:
        return _floating_in(value["floating"])
    raise RatesInputError(f"A leg is written as fixed or floating, got {sorted(value)}.")


def _optional_decimal(value: Any) -> Decimal | None:
    return None if value is None else Decimal(value)


def _contract_out(terms: RatesTerms) -> dict[str, Any] | None:
    """ADR-0079's four contracts as primitives, or ``None`` for ADR-0065's terms."""

    if isinstance(terms, CreditDefaultSwapTerms):
        return {
            "kind": "credit_default_swap",
            "currency": terms.currency,
            "start": terms.start.isoformat(),
            "length": terms.length.label,
            "reference": terms.reference,
            "premium": _fixed_out(terms.premium),
        }
    if isinstance(terms, TotalReturnSwapTerms):
        return {
            "kind": "total_return_swap",
            "currency": terms.currency,
            "start": terms.start.isoformat(),
            "length": terms.length.label,
            "reference": terms.reference,
            "units": str(terms.units),
            "funding": _leg_out(terms.funding),
        }
    if isinstance(terms, SecuritiesLoanTerms):
        return {
            "kind": "securities_loan",
            "currency": terms.currency,
            "security": terms.security,
            "units": str(terms.units),
            "value": str(terms.value),
            "fee": str(terms.fee),
            "day_count": terms.day_count.name,
            "start": terms.start.isoformat(),
            "end": terms.end.isoformat(),
            "billing": None if terms.billing is None else _schedule_out(terms.billing),
            "collateral": terms.collateral,
        }
    if isinstance(terms, StructuredNoteTerms):
        return {
            "kind": "structured_note",
            "currency": terms.currency,
            "issue": terms.issue.isoformat(),
            "maturity": terms.maturity.isoformat(),
            "notional": str(terms.notional),
            "underlying": terms.underlying,
            "initial": None if terms.initial is None else str(terms.initial),
            "coupons": [
                [
                    c.observed.isoformat(),
                    c.paid.isoformat(),
                    str(c.rate),
                    None if c.barrier is None else str(c.barrier),
                ]
                for c in terms.coupons
            ],
            "autocalls": [
                [a.observed.isoformat(), a.paid.isoformat(), str(a.level), str(a.redemption)]
                for a in terms.autocalls
            ],
            "final_observed": terms.final_observed.isoformat(),
            "payoff": [
                [
                    str(p.lower),
                    None if p.upper is None else str(p.upper),
                    str(p.intercept),
                    str(p.slope),
                ]
                for p in terms.payoff
            ],
        }
    return None


def _contract_in(kind: str, value: Mapping[str, Any]) -> RatesTerms:
    if kind == "credit_default_swap":
        return CreditDefaultSwapTerms(
            currency=str(value["currency"]),
            start=date.fromisoformat(value["start"]),
            length=Tenor.parse(str(value["length"])),
            reference=str(value["reference"]),
            premium=_fixed_in(value["premium"]),
        )
    if kind == "total_return_swap":
        return TotalReturnSwapTerms(
            currency=str(value["currency"]),
            start=date.fromisoformat(value["start"]),
            length=Tenor.parse(str(value["length"])),
            reference=str(value["reference"]),
            units=Decimal(value["units"]),
            funding=_leg_in(value["funding"]),
        )
    if kind == "securities_loan":
        billing = value["billing"]
        return SecuritiesLoanTerms(
            currency=str(value["currency"]),
            security=str(value["security"]),
            units=Decimal(value["units"]),
            value=Decimal(value["value"]),
            fee=Decimal(value["fee"]),
            day_count=DayCount[value["day_count"]],
            start=date.fromisoformat(value["start"]),
            end=date.fromisoformat(value["end"]),
            billing=None if billing is None else _schedule_in(billing),
            collateral=str(value["collateral"]),
        )
    return StructuredNoteTerms(
        currency=str(value["currency"]),
        issue=date.fromisoformat(value["issue"]),
        maturity=date.fromisoformat(value["maturity"]),
        notional=Decimal(value["notional"]),
        underlying=str(value["underlying"]),
        initial=_optional_decimal(value["initial"]),
        coupons=tuple(
            NoteCoupon(
                date.fromisoformat(observed),
                date.fromisoformat(paid),
                Decimal(rate),
                _optional_decimal(barrier),
            )
            for observed, paid, rate, barrier in value["coupons"]
        ),
        autocalls=tuple(
            NoteAutocall(
                date.fromisoformat(observed),
                date.fromisoformat(paid),
                Decimal(level),
                Decimal(redemption),
            )
            for observed, paid, level, redemption in value["autocalls"]
        ),
        final_observed=date.fromisoformat(value["final_observed"]),
        payoff=tuple(
            PayoffSegment(
                Decimal(lower), _optional_decimal(upper), Decimal(intercept), Decimal(slope)
            )
            for lower, upper, intercept, slope in value["payoff"]
        ),
    )


def rates_terms_to_primitives(terms: RatesTerms) -> dict[str, Any]:
    """The terms as plain primitives: enum members by name, amounts and dates as text."""

    contract = _contract_out(terms)
    if contract is not None:
        return contract
    if isinstance(terms, SwapTerms):
        return {
            "kind": "swap",
            "currency": terms.currency,
            "start": terms.start.isoformat(),
            "length": terms.length.label,
            "fixed": _fixed_out(terms.fixed),
            "floating": _floating_out(terms.floating),
        }
    if isinstance(terms, FloaterTerms):
        return {
            "kind": "floater",
            "currency": terms.currency,
            "start": terms.start.isoformat(),
            "length": terms.length.label,
            "leg": _floating_out(terms.leg),
            "redemption": str(terms.redemption),
        }
    if isinstance(terms, LinkerTerms):
        return {
            "kind": "linker",
            "currency": terms.currency,
            "start": terms.start.isoformat(),
            "length": terms.length.label,
            "leg": _fixed_out(terms.leg),
            "index": terms.index,
            "lag_months": terms.lag_months,
            "indexation": terms.indexation.name,
            "base": str(terms.base),
            "floored": terms.floored,
        }
    if isinstance(terms, RepoTerms):
        return {
            "kind": "repo",
            "currency": terms.currency,
            "collateral": terms.collateral,
            "rate": str(terms.rate),
            "start": terms.start.isoformat(),
            "end": terms.end.isoformat(),
            "day_count": terms.day_count.name,
            "haircut": str(terms.haircut),
        }
    assert isinstance(terms, FraTerms), "every other kind is written above"
    return {
        "kind": "fra",
        "currency": terms.currency,
        "notional": str(terms.notional),
        "rate": str(terms.rate),
        "start": terms.start.isoformat(),
        "end": terms.end.isoformat(),
        "day_count": terms.day_count.name,
        "index": terms.index,
        "fixing_lag": terms.fixing_lag,
        "calendars": list(terms.calendars),
        "fixing_source": terms.fixing_source,
    }


#: The kinds :func:`rates_terms_to_primitives` writes; the last four since v4.4 (ADR-0079).
RATES_TERMS_KINDS: Final = (
    "swap",
    "fra",
    "floater",
    "linker",
    "repo",
    "credit_default_swap",
    "total_return_swap",
    "securities_loan",
    "structured_note",
)

_CONTRACT_KINDS: Final = frozenset(RATES_TERMS_KINDS[5:])


def rates_terms_from_primitives(value: Mapping[str, Any]) -> RatesTerms:
    """Read terms :func:`rates_terms_to_primitives` wrote.

    Raises:
        RatesInputError: If the value is not one of the shapes, names an enum
            member this build does not have, or states terms that do not
            validate.
    """

    try:
        kind = value["kind"]
        if kind in _CONTRACT_KINDS:
            return _contract_in(kind, value)
        if kind == "swap":
            return SwapTerms(
                currency=str(value["currency"]),
                start=date.fromisoformat(value["start"]),
                length=Tenor.parse(str(value["length"])),
                fixed=_fixed_in(value["fixed"]),
                floating=_floating_in(value["floating"]),
            )
        if kind == "fra":
            return FraTerms(
                currency=str(value["currency"]),
                notional=Decimal(value["notional"]),
                rate=Decimal(value["rate"]),
                start=date.fromisoformat(value["start"]),
                end=date.fromisoformat(value["end"]),
                day_count=DayCount[value["day_count"]],
                index=str(value["index"]),
                fixing_lag=value["fixing_lag"],
                calendars=tuple(str(i) for i in value["calendars"]),
                fixing_source=str(value["fixing_source"]),
            )
        if kind == "floater":
            return FloaterTerms(
                currency=str(value["currency"]),
                start=date.fromisoformat(value["start"]),
                length=Tenor.parse(str(value["length"])),
                leg=_floating_in(value["leg"]),
                redemption=Decimal(value["redemption"]),
            )
        if kind == "linker":
            return LinkerTerms(
                currency=str(value["currency"]),
                start=date.fromisoformat(value["start"]),
                length=Tenor.parse(str(value["length"])),
                leg=_fixed_in(value["leg"]),
                index=str(value["index"]),
                lag_months=value["lag_months"],
                indexation=Indexation[value["indexation"]],
                base=Decimal(value["base"]),
                floored=value["floored"],
            )
        if kind == "repo":
            return RepoTerms(
                currency=str(value["currency"]),
                collateral=str(value["collateral"]),
                rate=Decimal(value["rate"]),
                start=date.fromisoformat(value["start"]),
                end=date.fromisoformat(value["end"]),
                day_count=DayCount[value["day_count"]],
                haircut=Decimal(value["haircut"]),
            )
    except (KeyError, TypeError, ValueError, InvalidOperation, ConventionInputError) as exc:
        raise RatesInputError(f"These are not rates terms: {exc}.") from exc
    raise RatesInputError(
        f"Rates terms are of kind {value.get('kind')!r}, not one of {', '.join(RATES_TERMS_KINDS)}."
    )


def pays_late_or_compounds(terms: object) -> bool:
    """Whether ``terms`` state a leg that pays late or compounds an overnight rate (v4.4).

    What a payload must be written at a version that states them for: a
    reader that knows neither convention would read such terms as paying on
    each period's end, or reading one fixing a period (ADR-0080).
    """

    legs: tuple[object, ...]
    if isinstance(terms, SwapTerms):
        legs = (terms.fixed, terms.floating)
    elif isinstance(terms, FloaterTerms | LinkerTerms):
        legs = (terms.leg,)
    elif isinstance(terms, CreditDefaultSwapTerms):
        legs = (terms.premium,)
    elif isinstance(terms, TotalReturnSwapTerms):
        legs = (terms.funding,)
    elif isinstance(terms, SecuritiesLoanTerms):
        return terms.billing is not None and bool(terms.billing.payment_lag)
    else:
        return False
    for leg in legs:
        if isinstance(leg, FixedLeg | FloatingLeg) and leg.schedule.payment_lag:
            return True
        if isinstance(leg, FloatingLeg) and leg.compounding is not None:
            return True
    return False
