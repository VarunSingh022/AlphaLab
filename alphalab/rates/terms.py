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
* :class:`TwoLegSwapTerms` (v4.5, ADR-0113): a swap of any two legs -- floating
  against floating, or of two currencies, its principal exchanged or not.
* :class:`CapFloorTerms` (v4.5, ADR-0113): each period's excess of a floating
  rate over a strike, or its shortfall.

Any leg may have a broken first or last period (:attr:`LegSchedule.stub`), and
a swap's legs a notional of each period's own (v4.5, ADR-0113).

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
from decimal import Decimal
from enum import Enum
from itertools import pairwise
from types import MappingProxyType
from typing import Any, Final

from alphalab.common.arithmetic import in_accounting_context
from alphalab.conventions.business_days import BusinessDayConvention, Tenor, TenorUnit
from alphalab.conventions.daycount import DayCount
from alphalab.conventions.exceptions import ConventionInputError
from alphalab.conventions.rounding import DecimalRounding, Ties
from alphalab.conventions.settlement import TradingDayCalendar
from alphalab.rates._checks import require_basis, require_currency, require_day, require_line
from alphalab.rates.exceptions import RatesInputError
from alphalab.rates.schedule import StubPlacement, tenor_months

__all__ = [
    "OVERNIGHT_BASES",
    "RATES_TERMS_KINDS",
    "AveragedInArrears",
    "BarrierDirection",
    "BarrierObservation",
    "BasketMember",
    "BasketPerformance",
    "CapFloorTerms",
    "CompoundedInArrears",
    "CouponTerms",
    "CreditDefaultSwapTerms",
    "CreditIndexTerms",
    "FixedLeg",
    "FloaterTerms",
    "FloatingLeg",
    "FraTerms",
    "FxReset",
    "IndexConstituent",
    "IndexConventions",
    "Indexation",
    "LegSchedule",
    "LinkerTerms",
    "LoanRevaluation",
    "NoteAutocall",
    "NoteBarrier",
    "NoteBasket",
    "NoteCoupon",
    "PayoffSegment",
    "PrincipalExchange",
    "RateOption",
    "RatesTerms",
    "RepoTerms",
    "SecuritiesLoanTerms",
    "StructuredNoteTerms",
    "StubRate",
    "SwapSide",
    "SwapTerms",
    "TotalReturnReset",
    "TotalReturnSwapTerms",
    "TwoLegSwapTerms",
    "rates_terms_from_primitives",
    "rates_terms_to_primitives",
    "resolve_calendars",
    "states_v44_terms",
    "states_v45_rates_terms",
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
    """Refuse a payment day of its own where the contract pays on each period's end (ADR-0079)."""

    if schedule.states_payment:
        raise RatesInputError(
            f"{what} pays on each period's end, as ADR-0079 books it: a payment lag, and a "
            "payment day on other calendars, are not among its terms."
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
        payment_lag: Business days from each period's end to the day it pays:
            an overnight-rate swap's payment delay (v4.4, ADR-0080). Zero, the
            default, pays on the period's end, as every leg did before.
        payment_calendars: The calendars a payment day is a business day of,
            by id, where they are not ``calendars`` (v4.4, ADR-0090): a period
            that accrues on one market's days and pays on another's. The same
            calendars stated twice are the same terms, kept as none.
        payment_convention: Where the day a period pays goes when it pays with
            no lag and its end is no business day of the payment's calendars
            (v4.4, ADR-0090): a schedule left unadjusted, or one paid on
            another market's days. ``None``, the default, pays on the end.
        last_payment_lag: The last period's own payment lag, where it is not
            the others' (v4.4, ADR-0090): zero for a note that pays each coupon
            two business days late and its last at maturity. ``None``, the
            default, pays it as the others.
        stub: Where the broken period is, of an instrument that does not run a
            whole number of steps (v4.5, ADR-0113). Its length may then be in
            days, as one from a stated date to another is. ``None``, the
            default, has none, and refuses a length that would leave one.

    Raises:
        RatesInputError: If a field is malformed, or one of the payment's
            terms would move nothing, or leaves unsaid where a day moves.
    """

    step: Tenor
    convention: BusinessDayConvention
    calendars: tuple[str, ...]
    end_of_month: bool
    payment_lag: int = 0
    payment_calendars: tuple[str, ...] = ()
    payment_convention: BusinessDayConvention | None = None
    last_payment_lag: int | None = None
    stub: StubPlacement | None = None

    def __post_init__(self) -> None:
        tenor_months(self.step)
        if self.stub is not None and not isinstance(self.stub, StubPlacement):
            raise RatesInputError(f"A leg's stub is a StubPlacement or None, got {self.stub!r}.")
        if not isinstance(self.convention, BusinessDayConvention):
            raise RatesInputError(
                f"A leg's convention is a BusinessDayConvention, got {self.convention!r}."
            )
        object.__setattr__(self, "calendars", _calendar_ids(self.calendars, "A leg"))
        if not isinstance(self.end_of_month, bool):
            raise RatesInputError(f"end_of_month is True or False, got {self.end_of_month!r}.")
        _lag(self.payment_lag, "A leg's payment lag")
        self._check_payment()

    def _check_payment(self) -> None:
        if self.payment_calendars != ():
            paid = _calendar_ids(self.payment_calendars, "A leg's payment")
            same = set(paid) == set(self.calendars)
            object.__setattr__(self, "payment_calendars", () if same else paid)
        lag, last, moves = self.payment_lag, self.last_payment_lag, self.payment_convention
        if last is not None:
            _lag(last, "A leg's last payment lag")
            if last == lag:
                raise RatesInputError(
                    f"A leg's last period pays {last} business days after its end, as the others "
                    "do: a lag of its own states nothing."
                )
        on_the_end = lag == 0 or last == 0
        # Whether every period already ends on a day its payment may fall on.
        placed = self.convention is not BusinessDayConvention.UNADJUSTED and set(
            self.payment_calendars
        ) <= set(self.calendars)
        if moves is None:
            if self.payment_calendars and on_the_end and not placed:
                raise RatesInputError(
                    f"A leg accrues on {', '.join(self.calendars)} and pays on "
                    f"{', '.join(self.payment_calendars)} with no lag: where an end that is no "
                    "business day of the payment's calendars moves is its payment_convention, "
                    "and none is assumed."
                )
            if self.payment_calendars and not (lag or last) and placed:
                raise RatesInputError(
                    f"Every period ends on a business day of {', '.join(self.payment_calendars)} "
                    "already and pays with no lag: the payment's calendars move nothing."
                )
            return
        if not isinstance(moves, BusinessDayConvention):
            raise RatesInputError(
                f"A leg's payment convention is a BusinessDayConvention or None, got {moves!r}."
            )
        if moves is BusinessDayConvention.UNADJUSTED:
            raise RatesInputError(
                "A payment convention says where a payment day moves, and UNADJUSTED moves none: "
                "leave it out."
            )
        if not on_the_end:
            raise RatesInputError(
                f"A payment lag of {lag} counts to a business day, so {moves.name} would move no "
                "payment: state one or the other."
            )
        if placed:
            raise RatesInputError(
                f"A leg's periods end on business days of {', '.join(self.calendars)}, so "
                f"{moves.name} would move no payment: state the payment's own calendars, or "
                "leave its convention out."
            )

    @property
    def states_payment(self) -> bool:
        """Whether a period may pay on another day than its end."""

        return bool(self.payment_lag or self.last_payment_lag or self.payment_convention)


#: The day counts an overnight rate compounds under: a day's interest is its
#: rate times its calendar days over a fixed year of days (ADR-0080).
OVERNIGHT_BASES: Final[Mapping[DayCount, int]] = MappingProxyType(
    {DayCount.ACT_360: 360, DayCount.ACT_365_FIXED: 365}
)


@dataclass(frozen=True, slots=True)
class CompoundedInArrears:
    """An overnight index compounded over each period, in arrears (v4.4, ADR-0080, ADR-0090).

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
        calendars: The index's own calendars, by id, where its rate is not
            published on the leg's business days: SOFR's under a swap that pays
            on New York and London days. Every count of days above is then made
            in them. A day of the period on which no rate is published reads
            the last one before it. Empty, the default, reads the leg's.
        rounding: How the period's rate is rounded before the spread is added,
            where the document says: a note's to the nearest hundred-thousandth
            of a percentage point. ``None``, the default, rounds nothing.
        daily_rounding: How each day's interest on one unit of principal is
            rounded as it is added, so the compounded factor is kept to that
            many places. ``None``, the default, rounds nothing.
        last_lockout: The last period's own lockout, where it is not the
            others': a note that pays late, and its last coupon at maturity,
            reads the rate of a cut-off day to the end. ``None``, the default,
            locks it out as the others.

    Raises:
        RatesInputError: If a count is not a non-negative integer, a shift has
            no lookback, a lockout is combined with one, a calendar or a
            rounding is malformed, or a last lockout states nothing.
    """

    lookback: int = 0
    observation_shift: bool = False
    lockout: int = 0
    calendars: tuple[str, ...] = ()
    rounding: DecimalRounding | None = None
    daily_rounding: DecimalRounding | None = None
    last_lockout: int | None = None

    def __post_init__(self) -> None:
        _check_overnight(self, "A compounded leg")


@dataclass(frozen=True, slots=True)
class AveragedInArrears:
    """An overnight index averaged over each period, in arrears (v4.4, ADR-0090).

    The arithmetic average of a period's published overnight rates, each
    weighted by the calendar days it holds for: ``sum(r_i * d_i) / D``. A
    federal funds swap's, and what the loan market calls daily simple interest.
    Its options are :class:`CompoundedInArrears`'s, and mean what they mean
    there; ``daily_rounding`` rounds each day's interest as it is added.

    Raises:
        RatesInputError: As :class:`CompoundedInArrears`.
    """

    lookback: int = 0
    observation_shift: bool = False
    lockout: int = 0
    calendars: tuple[str, ...] = ()
    rounding: DecimalRounding | None = None
    daily_rounding: DecimalRounding | None = None
    last_lockout: int | None = None

    def __post_init__(self) -> None:
        _check_overnight(self, "An averaged leg")


def _check_overnight(terms: CompoundedInArrears | AveragedInArrears, what: str) -> None:
    _lag(terms.lookback, f"{what}'s lookback")
    _lag(terms.lockout, f"{what}'s lockout")
    if not isinstance(terms.observation_shift, bool):
        raise RatesInputError(
            f"observation_shift is True or False, got {terms.observation_shift!r}."
        )
    if terms.observation_shift and not terms.lookback:
        raise RatesInputError(
            "An observation shift moves the period back by its lookback, and the lookback "
            "is zero: it would shift nothing."
        )
    last = terms.last_lockout
    if last is not None:
        _lag(last, f"{what}'s last lockout")
        if last == terms.lockout:
            raise RatesInputError(
                f"{what}'s last period locks out {last} business days, as the others do: a "
                "lockout of its own states nothing."
            )
    if (terms.lockout or last) and terms.lookback:
        raise RatesInputError(
            f"A lockout of {terms.lockout or last} with a lookback of {terms.lookback}: the 2021 "
            "definitions state each as its own option, and this states one at a time."
        )
    if terms.calendars != ():
        object.__setattr__(terms, "calendars", _calendar_ids(terms.calendars, f"{what}'s index"))
    for name in ("rounding", "daily_rounding"):
        rounding = getattr(terms, name)
        if rounding is not None and not isinstance(rounding, DecimalRounding):
            raise RatesInputError(
                f"{what}'s {name} is a DecimalRounding or None, got {rounding!r}."
            )


@dataclass(frozen=True, slots=True)
class IndexConventions:
    """The dates and basis a term index's fixing is quoted on (v4.4, ADR-0090).

    A term rate is the simple rate of a deposit of its own: it starts a stated
    number of business days after the fixing, runs for the index's tenor, and
    accrues under the index's basis. A leg's period is close to those dates and
    seldom on all of them -- a three-month period a roll moved is a day or two
    longer or shorter than the index's three months -- so the forward a leg
    projects for its fixing is read over the index's dates, not the period's.

    Attributes:
        tenor: How long the index's deposit runs.
        spot_lag: Business days from the fixing to the deposit's start.
        day_count: The basis its rate accrues under.
        convention: How its maturity moves off a business day.
        calendars: The calendars its business days are counted in, by id: the
            leg's reset lag is counted in them too.
        end_of_month: Whether a deposit from its month's last business day
            matures on its month's last business day.

    Raises:
        RatesInputError: If a field is malformed.
    """

    tenor: Tenor
    spot_lag: int
    day_count: DayCount
    convention: BusinessDayConvention
    calendars: tuple[str, ...]
    end_of_month: bool

    def __post_init__(self) -> None:
        if not isinstance(self.tenor, Tenor):
            raise RatesInputError(f"An index's tenor is a Tenor, got {self.tenor!r}.")
        _lag(self.spot_lag, "An index's spot lag")
        require_basis(self.day_count, "An index's day count", terms_free=True)
        if not isinstance(self.convention, BusinessDayConvention):
            raise RatesInputError(
                f"An index's convention is a BusinessDayConvention, got {self.convention!r}."
            )
        object.__setattr__(self, "calendars", _calendar_ids(self.calendars, "An index"))
        if not isinstance(self.end_of_month, bool):
            raise RatesInputError(f"end_of_month is True or False, got {self.end_of_month!r}.")


def _check_notionals(leg: FixedLeg | FloatingLeg) -> None:
    stated = tuple(leg.notionals)
    object.__setattr__(leg, "notionals", stated)
    if not stated:
        return
    for notional in stated:
        _decimal(notional, "A period's notional", positive=True)
    if stated[0] != leg.notional or len(set(stated)) == 1:
        raise RatesInputError(
            f"A leg's notionals are each period's own, the first its notional of {leg.notional} "
            f"and not all the same, got {', '.join(map(str, stated))}."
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
        notionals: Each period's own notional, first to last, where they are
            not all :attr:`notional` (v4.5, ADR-0113): one that amortises, or
            accretes, or follows a loan. The first is :attr:`notional`.
    """

    notional: Decimal
    rate: Decimal
    day_count: DayCount
    schedule: LegSchedule
    notionals: tuple[Decimal, ...] = ()

    def __post_init__(self) -> None:
        _decimal(self.notional, "A fixed leg's notional", positive=True)
        _decimal(self.rate, "A fixed leg's rate")
        require_basis(self.day_count, "A fixed leg's day count", terms_free=False)
        if not isinstance(self.schedule, LegSchedule):
            raise RatesInputError(f"A leg's schedule is a LegSchedule, got {self.schedule!r}.")
        _check_notionals(self)


@dataclass(frozen=True, slots=True)
class StubRate:
    """What a term floating leg's broken period is paid at (v4.5, ADR-0113).

    A leg on a six-month index has no six-month rate for a period of two. What it pays instead
    is the contract's to say, and it says one of these.

    Attributes:
        rate: A rate the contract fixes, a fraction a year.
        between: One index and its tenor, whose fixing the period pays; or two, the shorter
            first, between whose fixings it pays by the days each runs for from the period's
            start: the market's linear interpolation.

    Raises:
        RatesInputError: If neither is stated, or both, or an index is malformed or twice.
    """

    rate: Decimal | None = None
    between: tuple[tuple[str, Tenor], ...] = ()

    def __post_init__(self) -> None:
        between = tuple(tuple(each) for each in self.between)
        object.__setattr__(self, "between", between)
        if (self.rate is None) is (not between):
            raise RatesInputError(
                "A broken period is paid at a rate the contract states or at one read off its "
                "indices: one of the two."
            )
        if self.rate is not None:
            _decimal(self.rate, "A broken period's rate")
            return
        if len(between) > 2 or any(len(each) != 2 for each in between):
            raise RatesInputError(
                f"A broken period reads one index or two, each with its tenor, got {between!r}."
            )
        for index, tenor in between:
            require_line(index, "A broken period's index")
            if not isinstance(tenor, Tenor):
                raise RatesInputError(f"An index's tenor is a Tenor, got {tenor!r}.")
        if len({index for index, _ in between}) != len(between):
            raise RatesInputError("A broken period interpolates between two different indices.")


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
            daily rates (v4.4, ADR-0080), or averages them (ADR-0090);
            ``None``, the default, reads one fixing a period, as every leg did
            before. Such a leg reads a rate for every business day, so its
            ``reset_lag`` is zero -- its lookback states how far back it reads
            -- and its basis is ACT/360 or ACT/365 (fixed). Its dates are
            business days of its calendars, unless it states the index's own.
        index_conventions: For a term index, the dates and basis its fixing is
            quoted on (v4.4, ADR-0090), which its projected forwards are read
            over and its fixing dates counted in. ``None``, the default, reads
            each forward over its period, as every leg did before.
        notionals: Each period's own notional, as :attr:`FixedLeg.notionals`.
        stub_rate: What the broken period of a leg on a term index is paid at
            (v4.5, ADR-0113): stated where :attr:`LegSchedule.stub` is. An
            overnight leg reads that period's days as it reads any other's, and
            states none.
    """

    notional: Decimal
    index: str
    spread: Decimal
    day_count: DayCount
    schedule: LegSchedule
    reset_lag: int
    fixing_source: str
    compounding: CompoundedInArrears | AveragedInArrears | None = None
    index_conventions: IndexConventions | None = None
    notionals: tuple[Decimal, ...] = ()
    stub_rate: StubRate | None = None

    def __post_init__(self) -> None:
        _decimal(self.notional, "A floating leg's notional", positive=True)
        _check_notionals(self)
        self._check_stub()
        require_line(self.index, "A floating leg's index")
        _decimal(self.spread, "A floating leg's spread")
        require_basis(self.day_count, "A floating leg's day count", terms_free=False)
        if not isinstance(self.schedule, LegSchedule):
            raise RatesInputError(f"A leg's schedule is a LegSchedule, got {self.schedule!r}.")
        _lag(self.reset_lag, "A floating leg's reset lag")
        require_line(self.fixing_source, "A floating leg's fixing source")
        compounding, own = self.compounding, self.index_conventions
        if own is not None and not isinstance(own, IndexConventions):
            raise RatesInputError(
                f"A floating leg's index_conventions are IndexConventions or None, got {own!r}."
            )
        if compounding is None:
            return
        if not isinstance(compounding, CompoundedInArrears | AveragedInArrears):
            raise RatesInputError(
                "A floating leg's compounding is CompoundedInArrears, AveragedInArrears or None, "
                f"got {compounding!r}."
            )
        if own is not None:
            raise RatesInputError(
                f"{self.index} is read every business day, and its leg states a term index's "
                "conventions: an overnight rate has no deposit dates of its own to state."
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
        if (
            self.schedule.convention is BusinessDayConvention.UNADJUSTED
            and not compounding.calendars
        ):
            raise RatesInputError(
                "A compounded leg's dates are business days, and its schedule is UNADJUSTED: "
                "a period starting on a holiday has no rate to read that day. State the "
                "index's own calendars, and it reads the last rate before."
            )

    def _check_stub(self) -> None:
        stated = self.stub_rate
        if stated is not None and not isinstance(stated, StubRate):
            raise RatesInputError(f"A leg's stub_rate is a StubRate or None, got {stated!r}.")
        if not isinstance(self.schedule, LegSchedule):
            return  # refused by name
        broken = self.schedule.stub is not None
        if self.compounding is None and broken and stated is None:
            raise RatesInputError(
                f"{self.index} is no rate for a broken period, and the leg does not say what it "
                "pays then: state its stub_rate."
            )
        if stated is not None and (self.compounding is not None or not broken):
            raise RatesInputError(
                "A stub_rate is what a term index's leg pays for its broken period: this one "
                + ("reads every day's rate." if self.compounding is not None else "has none.")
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
        if not isinstance(self.fixed, FixedLeg) or not isinstance(self.floating, FloatingLeg):
            raise RatesInputError("A swap states a FixedLeg and a FloatingLeg.")
        for leg in (self.fixed, self.floating):
            _whole(self.length, leg.schedule, "A swap", notionals=leg.notionals)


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
        _one_notional(self.leg, "A floater")
        _decimal(self.redemption, "A floater's redemption", positive=True)


@dataclass(frozen=True, slots=True)
class LinkerTerms:
    """An inflation-linked bond's coupon terms: real coupons scaled by an index ratio.

    Each coupon pays ``notional * rate * tau * I(t) / base``, where ``I(t)`` is
    the reference index for its period's end by ``indexation`` and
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
        index_rounding: How the reference index, and then its ratio to the
            base, are each rounded, where the document says (v4.4, ADR-0091):
            to five places for a US inflation-protected security, which moves
            a payment on 1,000,000 by as much as 5. ``None``, the default,
            rounds neither.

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
    index_rounding: DecimalRounding | None = None

    def __post_init__(self) -> None:
        require_currency(self.currency, "A linker's currency")
        require_day(self.start, "A linker's start")
        if not isinstance(self.leg, FixedLeg):
            raise RatesInputError(f"A linker's leg is a FixedLeg, got {self.leg!r}.")
        _whole(self.length, self.leg.schedule, "A linker")
        _one_notional(self.leg, "A linker")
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
        if self.index_rounding is not None and not isinstance(self.index_rounding, DecimalRounding):
            raise RatesInputError(
                f"A linker's index_rounding is a DecimalRounding or None, got "
                f"{self.index_rounding!r}."
            )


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


def _whole(
    length: Tenor, schedule: LegSchedule, what: str, *, notionals: Sequence[Decimal] = ()
) -> None:
    """Refuse a length that leaves a broken period its schedule does not place, or places none.

    How many periods there are is known here where the length is in months, and so then is
    whether ``notionals`` states one of each; of a length in days it is known once the
    calendars are (:func:`~alphalab.rates.pricing.leg_periods`).
    """

    if schedule.stub is not None:
        if not isinstance(length, Tenor):
            raise RatesInputError(f"{length!r} is not a Tenor.")
        if length.unit in (TenorUnit.DAYS, TenorUnit.WEEKS):
            return
    months = tenor_months(length)  # refuses a length that is not a Tenor in months or years
    periods, over = divmod(months, tenor_months(schedule.step))
    if over and schedule.stub is None:
        raise RatesInputError(
            f"{what} of {length.label} is not a whole number of {schedule.step.label} periods; "
            "a stub is refused, not placed."
        )
    if not over and schedule.stub is not None:
        raise RatesInputError(
            f"{what} of {length.label} is {periods} whole {schedule.step.label} periods: its stub "
            "would place nothing, so leave it out."
        )
    if over and schedule.stub is not None and not schedule.stub.long:
        periods += 1
    if notionals and len(notionals) != periods:
        raise RatesInputError(
            f"{what}'s leg has {periods} periods and states {len(notionals)} notionals: each "
            "period has its own."
        )


def _one_notional(leg: FixedLeg | FloatingLeg, what: str) -> None:
    """Refuse a notional of each period's own where what is owed on it is one (ADR-0113)."""

    if leg.notionals:
        raise RatesInputError(
            f"{what} is on one notional, repaid or settled whole: a notional of each period's own "
            "is a swap's, a cap's or a floor's."
        )


# --------------------------------------------------------------------------- #
# Swaps of any two legs, and caps and floors (v4.5, ADR-0113)
# --------------------------------------------------------------------------- #


class PrincipalExchange(Enum):
    """What of a swap's notionals changes hands."""

    #: Nothing: only interest is paid, as in a swap of one currency.
    NONE = "none"
    #: At the end, each side returns its notional, and earlier what a notional falls by.
    FINAL = "final"
    #: At the start too, the other way: a cross-currency swap's two loans.
    INITIAL_AND_FINAL = "initial_and_final"


@dataclass(frozen=True, slots=True)
class SwapSide:
    """One side of a swap: the currency it is paid in, and its leg."""

    currency: str
    leg: FixedLeg | FloatingLeg

    def __post_init__(self) -> None:
        require_currency(self.currency, "A swap side's currency")
        if not isinstance(self.leg, FixedLeg | FloatingLeg):
            raise RatesInputError(
                f"A swap side's leg is a FixedLeg or a FloatingLeg, got {self.leg!r}."
            )


@dataclass(frozen=True, slots=True)
class FxReset:
    """One side's notional set again each period to what the other's is worth (v4.5, ADR-0113).

    What a cross-currency swap between dealers does: the notional of the dollar side is restated
    at the start of each period at that day's exchange rate, and the difference is paid. So what
    either owes the other never strays far from nothing.

    Attributes:
        currency: The side whose notional is set again. Its first period's is its leg's own.
        index: The exchange rate's name, as the supplied fixings name it: units of
            :attr:`currency` for one of the other's.
        lag: Business days before a period's start that its rate is fixed.
        calendars: The calendars those are counted in, by id.
        fixing_source: Where it is published.

    Raises:
        RatesInputError: If a field is malformed.
    """

    currency: str
    index: str
    lag: int
    calendars: tuple[str, ...]
    fixing_source: str

    def __post_init__(self) -> None:
        require_currency(self.currency, "A reset's currency")
        require_line(self.index, "A reset's exchange rate")
        _lag(self.lag, "A reset's lag")
        object.__setattr__(self, "calendars", _calendar_ids(self.calendars, "A reset"))
        require_line(self.fixing_source, "A reset's fixing source")


@dataclass(frozen=True, slots=True)
class TwoLegSwapTerms:
    """A swap of any two legs, in one currency or two (v4.5, ADR-0113).

    One unit held receives ``receives`` and pays ``pays``: a basis swap is one floating leg against
    another, and a cross-currency swap a leg of each currency with the notionals exchanged. A
    negative quantity is the other side.

    Attributes:
        currency: What the swap is valued and quoted in: one of the two sides'.
        start: Where both legs begin.
        length: How long both run.
        receives: What one unit held is paid.
        pays: What it pays.
        exchange: What of the notionals changes hands.
        reset: The side whose notional follows the exchange rate, or ``None``.

    Raises:
        RatesInputError: If a field is malformed; the sides are of two currencies and nothing is
            exchanged at the end, which would pay each in money the other never returns; a reset
            names neither side's currency or both, comes with notionals that are stated, or
            exchanges nothing.
    """

    currency: str
    start: date
    length: Tenor
    receives: SwapSide
    pays: SwapSide
    exchange: PrincipalExchange
    reset: FxReset | None = None

    def __post_init__(self) -> None:
        require_currency(self.currency, "A swap's currency")
        require_day(self.start, "A swap's start")
        if not isinstance(self.receives, SwapSide) or not isinstance(self.pays, SwapSide):
            raise RatesInputError("A swap of two legs states a SwapSide received and one paid.")
        if not isinstance(self.exchange, PrincipalExchange):
            raise RatesInputError(f"exchange is a PrincipalExchange, got {self.exchange!r}.")
        paid_in = {self.receives.currency, self.pays.currency}
        if self.currency not in paid_in:
            raise RatesInputError(
                f"A swap of {' against '.join(sorted(paid_in))} is not valued in {self.currency}."
            )
        for side in (self.receives, self.pays):
            _whole(self.length, side.leg.schedule, "A swap", notionals=side.leg.notionals)
        reset = self.reset
        if reset is None:
            return
        if not isinstance(reset, FxReset):
            raise RatesInputError(f"reset is an FxReset or None, got {reset!r}.")
        if len(paid_in) != 2 or reset.currency not in paid_in:
            raise RatesInputError(
                f"A reset restates the notional of one of two currencies, and {reset.currency} is "
                f"not one of {', '.join(sorted(paid_in))}."
            )
        if self.exchange is not PrincipalExchange.INITIAL_AND_FINAL:
            raise RatesInputError(
                "A notional set again each period is lent again: its swap exchanges notionals at "
                "the start and at the end."
            )
        if self.receives.leg.notionals or self.pays.leg.notionals:
            raise RatesInputError(
                "A notional is set again from the other side's, which is one: neither leg states a "
                "notional of each period's own."
            )


class RateOption(Enum):
    """Which side of its strike a rate option pays."""

    CAP = "cap"
    FLOOR = "floor"


@dataclass(frozen=True, slots=True)
class CapFloorTerms:
    """A cap or a floor on a floating rate (v4.5, ADR-0113).

    One unit held is paid, for each period of ``leg``, its notional times what the period's rate is
    past ``strike`` -- above it for a cap, below it for a floor -- over the period, on the day the
    leg pays. The rate is the leg's fixing and its spread, or what an overnight leg's days come to.
    A cap less a floor at one strike is a swap that pays it.

    Attributes:
        currency: What it is paid and quoted in.
        start: Where the first period begins.
        length: How long it runs.
        leg: The rate, its notional and its dates.
        strike: The rate it is struck at, a fraction a year.
        kind: A cap or a floor.
        first: The first period it pays for, from zero. A cap bought spot pays from the second,
            ``1``, as the first period's rate is already known.

    Raises:
        RatesInputError: If a field is malformed.
    """

    currency: str
    start: date
    length: Tenor
    leg: FloatingLeg
    strike: Decimal
    kind: RateOption
    first: int = 0

    def __post_init__(self) -> None:
        require_currency(self.currency, "A cap's or a floor's currency")
        require_day(self.start, "A cap's or a floor's start")
        if not isinstance(self.leg, FloatingLeg):
            raise RatesInputError(f"A cap's or a floor's leg is a FloatingLeg, got {self.leg!r}.")
        _whole(self.length, self.leg.schedule, "A cap or a floor", notionals=self.leg.notionals)
        _decimal(self.strike, "A strike")
        if not isinstance(self.kind, RateOption):
            raise RatesInputError(f"kind is a RateOption, got {self.kind!r}.")
        _lag(self.first, "The first period a cap or a floor pays for")


# --------------------------------------------------------------------------- #
# Credit default swaps and indices, total return swaps, securities loans and
# structured notes (v4.4, ADR-0079 and ADR-0083, ledger FUT-055 and LIM-014)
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
        require_line(self.reference, "A credit default swap's reference entity")
        if not isinstance(self.premium, FixedLeg):
            raise RatesInputError("A credit default swap states its premium as a FixedLeg.")
        if self.premium.rate < 0:
            raise RatesInputError(
                f"A credit default swap's coupon is {self.premium.rate}: protection is paid "
                "for, not paid to the buyer."
            )
        _whole(self.length, self.premium.schedule, "A credit default swap")
        _one_notional(self.premium, "A credit default swap")
        _on_time(self.premium.schedule, "A credit default swap's premium")


@dataclass(frozen=True, slots=True)
class IndexConstituent:
    """One reference entity of a credit index, and its share of the index's notional."""

    reference: str
    weight: Decimal

    def __post_init__(self) -> None:
        require_line(self.reference, "An index constituent's reference entity")
        _decimal(self.weight, "An index constituent's weight", positive=True)


@dataclass(frozen=True, slots=True)
class CreditIndexTerms:
    """A credit index swap's terms: protection on every constituent at its weight (v4.4, ADR-0083).

    One unit held buys protection on ``premium.notional`` of ``index``, each
    constituent's share its weight. It pays the premium on what survives: the
    weights of the constituents with no credit event determined by a period's
    end. An event of one of them is paid at its auction's settlement -- the
    constituent's share of the notional less the recovery, for the premium that
    share accrued since the last payment -- and the swap goes on with the
    rest, its unit worth that much less. A negative quantity sells protection.

    The weights are of the premium's notional. They sum to one for a new
    series, and to its factor for one a constituent has already left: they
    never sum to more.

    Raises:
        RatesInputError: If a field is malformed, a constituent is named twice,
            the weights sum to more than one, or ``length`` is not a whole
            number of the premium's steps.
    """

    currency: str
    start: date
    length: Tenor
    index: str
    constituents: tuple[IndexConstituent, ...]
    premium: FixedLeg

    def __post_init__(self) -> None:
        require_currency(self.currency, "A credit index swap's currency")
        require_day(self.start, "A credit index swap's start")
        require_line(self.index, "A credit index swap's index")
        members = tuple(self.constituents)
        object.__setattr__(self, "constituents", members)
        if not members or not all(isinstance(m, IndexConstituent) for m in members):
            raise RatesInputError(
                "A credit index swap states its constituents as IndexConstituent values."
            )
        names = [m.reference for m in members]
        if len(set(names)) != len(names):
            twice = sorted({name for name in names if names.count(name) > 1})
            raise RatesInputError(f"{self.index} names a constituent twice: {twice}.")
        total = sum((m.weight for m in members), Decimal(0))
        if total > 1:
            raise RatesInputError(
                f"{self.index}'s weights sum to {total}: they are shares of its notional, one "
                "in all, or its factor once a constituent has left it."
            )
        if not isinstance(self.premium, FixedLeg):
            raise RatesInputError("A credit index swap states its premium as a FixedLeg.")
        if self.premium.rate < 0:
            raise RatesInputError(
                f"A credit index swap's coupon is {self.premium.rate}: protection is paid for, "
                "not paid to the buyer."
            )
        _whole(self.length, self.premium.schedule, "A credit index swap")
        _one_notional(self.premium, "A credit index swap")
        _on_time(self.premium.schedule, "A credit index swap's premium")


class TotalReturnReset(Enum):
    """What a total return swap sets again at each period's start (v4.4, ADR-0083)."""

    #: Nothing: the units and the funding notional are the terms' throughout.
    NONE = "none"
    #: The funding notional: after the first period, the units at the reference's
    #: price at the period's start. The exposure is a number of units.
    FUNDING = "funding"
    #: The units: after the first period, the funding notional over the
    #: reference's price at the period's start. The exposure is an amount of money.
    UNITS = "units"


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

    The first period is on ``units`` and the leg's notional as stated. What the
    later ones are on is ``reset``'s (ADR-0083): the same, the funding notional
    set again to the units' value, or the units set again to the notional's
    worth.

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
    reset: TotalReturnReset = TotalReturnReset.NONE

    def __post_init__(self) -> None:
        require_currency(self.currency, "A total return swap's currency")
        require_day(self.start, "A total return swap's start")
        require_line(self.reference, "A total return swap's reference")
        _decimal(self.units, "A total return swap's reference units", positive=True)
        if not isinstance(self.funding, FixedLeg | FloatingLeg):
            raise RatesInputError(
                "A total return swap states its funding as a FixedLeg or a FloatingLeg."
            )
        _whole(self.length, self.funding.schedule, "A total return swap")
        _one_notional(self.funding, "A total return swap")
        _on_time(self.funding.schedule, "A total return swap's funding")
        if not isinstance(self.reset, TotalReturnReset):
            raise RatesInputError(
                f"A total return swap's reset is a TotalReturnReset, got {self.reset!r}."
            )

    @in_accounting_context
    def exposure(self, opening: Decimal, *, first: bool) -> tuple[Decimal, Decimal]:
        """A period's units and its funding notional, the reference opening it at ``opening``."""

        if first or self.reset is TotalReturnReset.NONE:
            return self.units, self.funding.notional
        if self.reset is TotalReturnReset.FUNDING:
            return self.units, self.units * opening
        return self.funding.notional / opening, self.funding.notional


@dataclass(frozen=True, slots=True)
class LoanRevaluation:
    """How a securities loan is marked again each day (v4.4, ADR-0083).

    Each calendar day of the loan its fee accrues on ``units`` at the
    security's price ``lag`` business days before that day, times ``margin``: a
    day that is not a business day keeps the mark of the last one that was. With
    ``lag`` zero a day is on its own close, with one on the close before it, as
    lending agreements mark. ``margin`` is the loan's value over the security's
    -- 1.02 where a loan is valued, and secured, at 102% -- and one where it is
    the security's own.

    Raises:
        RatesInputError: If a field is malformed.
    """

    margin: Decimal
    lag: int
    calendars: tuple[str, ...]

    def __post_init__(self) -> None:
        _decimal(self.margin, "A loan revaluation's margin", positive=True)
        _lag(self.lag, "A loan revaluation's lag")
        object.__setattr__(self, "calendars", _calendar_ids(self.calendars, "A loan revaluation"))


@dataclass(frozen=True, slots=True)
class SecuritiesLoanTerms:
    """A securities loan's terms, as an instrument (v4.4, ADR-0079).

    One unit held lends ``units`` of ``security`` from ``start`` to ``end`` and
    earns ``fee`` a year on the loan's value -- ``value``, stated once for its
    life, or ``revaluation``'s, marked again each day to the security's price
    (ADR-0083), and never both -- accrued under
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
            units, value or fee is negative; if both or neither of ``value`` and
            ``revaluation`` are stated; or if a loan marked daily accrues under a
            basis that does not count days.
    """

    currency: str
    security: str
    units: Decimal
    value: Decimal | None
    fee: Decimal
    day_count: DayCount
    start: date
    end: date
    billing: LegSchedule | None
    collateral: str
    revaluation: LoanRevaluation | None = None

    def __post_init__(self) -> None:
        require_currency(self.currency, "A securities loan's currency")
        require_line(self.security, "A securities loan's security")
        _decimal(self.units, "A securities loan's units", positive=True)
        if self.revaluation is not None:
            if not isinstance(self.revaluation, LoanRevaluation):
                raise RatesInputError(
                    f"A securities loan's revaluation is a LoanRevaluation or None, got "
                    f"{self.revaluation!r}."
                )
            if self.day_count not in OVERNIGHT_BASES:
                raise RatesInputError(
                    f"A securities loan marked daily accrues a day at a time, under one of "
                    f"{', '.join(sorted(b.name for b in OVERNIGHT_BASES))}: "
                    f"{self.day_count!r} does not count days."
                )
        if (self.value is None) == (self.revaluation is None):
            raise RatesInputError(
                "A securities loan is on a stated value or on one marked again each day: state "
                "value or revaluation, and not both."
            )
        if self.value is not None:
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

    @in_accounting_context
    def redemption(self, performance: Decimal) -> Decimal:
        """``intercept + slope * performance``, a fraction of the notional."""

        return self.intercept + self.slope * performance


def _require_payoff(segments: Sequence[PayoffSegment], what: str) -> None:
    """Refuse a payoff whose segments do not cover every performance from zero, once, in order."""

    if not all(isinstance(segment, PayoffSegment) for segment in segments):
        raise RatesInputError(f"{what} payoff are PayoffSegment values.")
    if not segments or segments[0].lower != 0:
        raise RatesInputError(f"{what} payoff covers every performance from zero.")
    for previous, current in pairwise(segments):
        if previous.upper != current.lower:
            raise RatesInputError(
                f"{what} payoff segments meet: each one's upper bound is the next one's "
                "lower bound."
            )
    if segments[-1].upper is not None:
        raise RatesInputError(f"{what} last payoff segment covers every higher performance.")


def _redemption(segments: Sequence[PayoffSegment], performance: Decimal) -> Decimal:
    for segment in segments:
        if segment.upper is None or performance < segment.upper:
            return segment.redemption(performance)
    raise AssertionError("the payoff covers every performance")  # pragma: no cover


class BasketPerformance(Enum):
    """What a note on several underlyings reads as their performance (v4.4, ADR-0083)."""

    #: The lowest of the members' own performances.
    WORST_OF = "worst_of"
    #: The highest.
    BEST_OF = "best_of"
    #: Their average, weighted by the members' stated weights over the weights' sum.
    WEIGHTED = "weighted"


@dataclass(frozen=True, slots=True)
class BasketMember:
    """One underlying of a note on several.

    Attributes:
        asset_id: The underlying.
        initial: Its initial level, or ``None`` to read the price published for
            the note's issue.
        weight: Its weight in a ``WEIGHTED`` basket, relative to the others';
            ``None`` in one that reads the worst or the best.
    """

    asset_id: str
    initial: Decimal | None
    weight: Decimal | None = None

    def __post_init__(self) -> None:
        require_line(self.asset_id, "A basket member")
        if self.initial is not None:
            _decimal(self.initial, "A basket member's initial level", positive=True)
        if self.weight is not None:
            _decimal(self.weight, "A basket member's weight", positive=True)


@dataclass(frozen=True, slots=True)
class NoteBasket:
    """Several underlyings read as one performance (v4.4, ADR-0083).

    Raises:
        RatesInputError: If there are fewer than two members, one is named
            twice, or weights are stated for a basket that reads none, or not
            for every member of one that does.
    """

    members: tuple[BasketMember, ...]
    performance: BasketPerformance

    def __post_init__(self) -> None:
        members = tuple(self.members)
        object.__setattr__(self, "members", members)
        if len(members) < 2 or not all(isinstance(m, BasketMember) for m in members):
            raise RatesInputError("A note's basket is two BasketMember values or more.")
        names = [m.asset_id for m in members]
        if len(set(names)) != len(names):
            raise RatesInputError(f"A note's basket names a member twice: {sorted(names)}.")
        if not isinstance(self.performance, BasketPerformance):
            raise RatesInputError(
                f"A basket's performance is a BasketPerformance, got {self.performance!r}."
            )
        weighted = self.performance is BasketPerformance.WEIGHTED
        if any((m.weight is not None) != weighted for m in members):
            raise RatesInputError(
                "Every member of a WEIGHTED basket states its weight."
                if weighted
                else f"A {self.performance.name} basket reads no weight: state none."
            )


class BarrierDirection(Enum):
    """Which side of a barrier touches it (v4.4, ADR-0083)."""

    #: At or below its level.
    DOWN = "down"
    #: At or above it.
    UP = "up"


class BarrierObservation(Enum):
    """What of an underlying's day a barrier is observed against (v4.4, ADR-0083)."""

    #: Every price it trades at, read from the day's published range.
    CONTINUOUS = "continuous"
    #: The day's published price, and nothing between two of them.
    DAILY_CLOSE = "daily_close"


@dataclass(frozen=True, slots=True)
class NoteBarrier:
    """A barrier that changes what a note redeems at maturity (v4.4, ADR-0083).

    It is observed on every business day of ``calendars`` from ``first`` to
    ``last``, both included. A performance at ``level`` or beyond it, in
    ``direction``, touches it, once and for good; the note then redeems
    ``payoff``'s redemption of its final performance in place of its own: a
    knock-in names the payoff it brings in, a knock-out the one it leaves.

    A basket's barrier is on its performance: the worst or the best member's,
    or their average. Observed continuously, a day's ranges say when a basket's
    lowest member touched a level from above, or its highest from below, since
    one member did; they do not say when several stood beyond a level at once,
    nor what an average reached, and those are refused.

    Raises:
        RatesInputError: If a field is malformed, the window does not run
            forward, or the payoff does not cover every performance from zero.
    """

    level: Decimal
    direction: BarrierDirection
    observation: BarrierObservation
    first: date
    last: date
    calendars: tuple[str, ...]
    payoff: tuple[PayoffSegment, ...]

    def __post_init__(self) -> None:
        _decimal(self.level, "A note barrier's level", positive=True)
        if not isinstance(self.direction, BarrierDirection):
            raise RatesInputError(
                f"A note barrier's direction is a BarrierDirection, got {self.direction!r}."
            )
        if not isinstance(self.observation, BarrierObservation):
            raise RatesInputError(
                f"A note barrier's observation is a BarrierObservation, got {self.observation!r}."
            )
        require_day(self.first, "A note barrier's first day")
        require_day(self.last, "A note barrier's last day")
        if self.last < self.first:
            raise RatesInputError(
                f"A note barrier is observed from {self.first} on, not back to {self.last}."
            )
        object.__setattr__(self, "calendars", _calendar_ids(self.calendars, "A note barrier"))
        object.__setattr__(self, "payoff", tuple(self.payoff))
        _require_payoff(self.payoff, "A note barrier's")

    def touched_by(self, performance: Decimal) -> bool:
        """Whether ``performance`` is at the level or beyond it."""

        if self.direction is BarrierDirection.DOWN:
            return performance <= self.level
        return performance >= self.level


@dataclass(frozen=True, slots=True)
class StructuredNoteTerms:
    """A structured note's terms: coupons, early redemptions and a redemption at maturity (v4.4).

    One unit held is ``notional`` of a note on ``underlying``, one asset or a
    :class:`NoteBasket` read as one performance: it receives each
    coupon whose condition holds on its observation day, is redeemed early at
    the first autocall whose level is reached, and otherwise at ``maturity`` at
    ``payoff``'s redemption of the performance on ``final_observed``. Levels are
    fractions of the initial level: ``initial``, stated, or ``None`` to read it
    from the price published for ``issue``. Payments after an early redemption
    are not made. The issuer's credit is not modelled: a note pays what its
    terms say (ADR-0079). With a ``barrier`` (ADR-0083), a note that touches it
    redeems the barrier's payoff at maturity in place of ``payoff``.

    Raises:
        RatesInputError: If a field is malformed; coupons or autocalls are out
            of order or fall after the final observation; the payoff's
            segments do not cover every performance from zero, once, in order; a
            basket states its initial levels anywhere but on its members; or a
            barrier is observed outside the note's life, or continuously on what
            a day's ranges do not determine.
    """

    currency: str
    issue: date
    maturity: date
    notional: Decimal
    underlying: str | NoteBasket
    initial: Decimal | None
    coupons: tuple[NoteCoupon, ...]
    autocalls: tuple[NoteAutocall, ...]
    final_observed: date
    payoff: tuple[PayoffSegment, ...]
    barrier: NoteBarrier | None = None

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
        if not isinstance(self.underlying, NoteBasket):
            require_line(self.underlying, "A structured note's underlying")
        elif self.initial is not None:
            raise RatesInputError(
                "A note on several underlyings states each one's initial level on its "
                "BasketMember, and none of its own."
            )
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
        _require_payoff(self.payoff, "A note's")
        if self.barrier is not None:
            self._require_barrier(self.barrier)

    def _require_barrier(self, barrier: object) -> None:
        if not isinstance(barrier, NoteBarrier):
            raise RatesInputError(f"A note's barrier is a NoteBarrier or None, got {barrier!r}.")
        if barrier.first < self.issue or barrier.last > self.final_observed:
            raise RatesInputError(
                f"A note's barrier is observed from its issue, {self.issue}, to its final "
                f"observation, {self.final_observed}: {barrier.first} to {barrier.last} is not "
                "inside it."
            )
        basket = self.underlying
        if (
            isinstance(basket, NoteBasket)
            and barrier.observation is BarrierObservation.CONTINUOUS
            and (basket.performance, barrier.direction)
            not in (
                (BasketPerformance.WORST_OF, BarrierDirection.DOWN),
                (BasketPerformance.BEST_OF, BarrierDirection.UP),
            )
        ):
            raise RatesInputError(
                f"A {basket.performance.name} basket's {barrier.direction.name} barrier cannot be "
                "observed continuously: each member's daily range does not say what they reached "
                "at one instant. Observe it on each day's close."
            )

    @property
    def members(self) -> tuple[BasketMember, ...]:
        """Its underlyings: the basket's members, or the one it names, with its initial level."""

        if isinstance(self.underlying, NoteBasket):
            return self.underlying.members
        return (BasketMember(self.underlying, self.initial),)

    @in_accounting_context
    def performance(self, performances: Sequence[Decimal]) -> Decimal:
        """What the note reads of its members' own performances, given in :attr:`members`' order."""

        basket = self.underlying
        if not isinstance(basket, NoteBasket):
            (alone,) = performances
            return alone
        if basket.performance is BasketPerformance.WORST_OF:
            return min(performances)
        if basket.performance is BasketPerformance.BEST_OF:
            return max(performances)
        weights = [m.weight for m in basket.members if m.weight is not None]
        weighed = sum(
            (weight * value for weight, value in zip(weights, performances, strict=True)),
            Decimal(0),
        )
        return weighed / sum(weights, Decimal(0))

    def redemption(self, performance: Decimal, *, touched: bool = False) -> Decimal:
        """The redemption at maturity of ``performance``, a fraction of the notional.

        ``touched`` says the note's barrier was: its payoff's, then.
        """

        if touched:
            if self.barrier is None:
                raise RatesInputError("A note without a barrier has none to touch.")
            return _redemption(self.barrier.payoff, performance)
        return _redemption(self.payoff, performance)


#: A rates instrument's terms -- since v4.4 (ADR-0079), the credit, total return,
#: lending and structured contracts too.
RatesTerms = (
    SwapTerms
    | FraTerms
    | FloaterTerms
    | LinkerTerms
    | RepoTerms
    | CreditDefaultSwapTerms
    | CreditIndexTerms
    | TotalReturnSwapTerms
    | SecuritiesLoanTerms
    | StructuredNoteTerms
    | TwoLegSwapTerms
    | CapFloorTerms
)

#: The terms ``backtesting.rates_payments`` books: ADR-0065's, and since v4.5
#: ADR-0113's.
CouponTerms = (
    SwapTerms | FraTerms | FloaterTerms | LinkerTerms | RepoTerms | TwoLegSwapTerms | CapFloorTerms
)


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
    if schedule.payment_calendars:
        written["payment_calendars"] = list(schedule.payment_calendars)
    if schedule.payment_convention is not None:
        written["payment_convention"] = schedule.payment_convention.name
    if schedule.last_payment_lag is not None:
        written["last_payment_lag"] = schedule.last_payment_lag
    if schedule.stub is not None:
        written["stub"] = schedule.stub.name
    return written


def _schedule_in(value: Mapping[str, Any]) -> LegSchedule:
    moves, stub = value.get("payment_convention"), value.get("stub")
    return LegSchedule(
        Tenor.parse(str(value["step"])),
        BusinessDayConvention[value["convention"]],
        tuple(str(i) for i in value["calendars"]),
        value["end_of_month"],
        value.get("payment_lag", 0),
        tuple(str(i) for i in value.get("payment_calendars", ())),
        None if moves is None else BusinessDayConvention[moves],
        value.get("last_payment_lag"),
        None if stub is None else StubPlacement[stub],
    )


def _rounding_out(rounding: DecimalRounding) -> dict[str, Any]:
    return {"places": rounding.places, "ties": rounding.ties.name}


def _rounding_in(value: Mapping[str, Any] | None) -> DecimalRounding | None:
    return None if value is None else DecimalRounding(value["places"], Ties[value["ties"]])


def _overnight_out(terms: CompoundedInArrears | AveragedInArrears) -> dict[str, Any]:
    written: dict[str, Any] = {
        "lookback": terms.lookback,
        "observation_shift": terms.observation_shift,
        "lockout": terms.lockout,
    }
    # Each written only when stated (ADR-0090).
    if isinstance(terms, AveragedInArrears):
        written["method"] = "averaged"
    if terms.calendars:
        written["calendars"] = list(terms.calendars)
    if terms.rounding is not None:
        written["rounding"] = _rounding_out(terms.rounding)
    if terms.daily_rounding is not None:
        written["daily_rounding"] = _rounding_out(terms.daily_rounding)
    if terms.last_lockout is not None:
        written["last_lockout"] = terms.last_lockout
    return written


def _overnight_in(value: Mapping[str, Any]) -> CompoundedInArrears | AveragedInArrears:
    method = value.get("method")
    if method not in (None, "averaged"):
        raise RatesInputError(f"An overnight leg is compounded or averaged, not {method!r}.")
    return (CompoundedInArrears if method is None else AveragedInArrears)(
        value["lookback"],
        value["observation_shift"],
        value["lockout"],
        tuple(str(i) for i in value.get("calendars", ())),
        _rounding_in(value.get("rounding")),
        _rounding_in(value.get("daily_rounding")),
        value.get("last_lockout"),
    )


def _index_out(own: IndexConventions) -> dict[str, Any]:
    return {
        "tenor": own.tenor.label,
        "spot_lag": own.spot_lag,
        "day_count": own.day_count.name,
        "convention": own.convention.name,
        "calendars": list(own.calendars),
        "end_of_month": own.end_of_month,
    }


def _index_in(value: Mapping[str, Any]) -> IndexConventions:
    return IndexConventions(
        Tenor.parse(str(value["tenor"])),
        value["spot_lag"],
        DayCount[value["day_count"]],
        BusinessDayConvention[value["convention"]],
        tuple(str(i) for i in value["calendars"]),
        value["end_of_month"],
    )


def _notionals_out(leg: FixedLeg | FloatingLeg) -> dict[str, Any]:
    """A notional of each period's own, written only when stated (v4.5, ADR-0113)."""

    return {"notionals": [str(each) for each in leg.notionals]} if leg.notionals else {}


def _notionals_in(value: Mapping[str, Any]) -> tuple[Decimal, ...]:
    return tuple(Decimal(each) for each in value.get("notionals", ()))


def _stub_rate_out(stated: StubRate) -> dict[str, Any]:
    if stated.rate is not None:
        return {"rate": str(stated.rate)}
    return {"between": [[index, tenor.label] for index, tenor in stated.between]}


def _stub_rate_in(value: Mapping[str, Any]) -> StubRate:
    return StubRate(
        _optional_decimal(value.get("rate")),
        tuple((str(index), Tenor.parse(str(tenor))) for index, tenor in value.get("between", ())),
    )


def _fixed_out(leg: FixedLeg) -> dict[str, Any]:
    return {
        "notional": str(leg.notional),
        "rate": str(leg.rate),
        "day_count": leg.day_count.name,
        "schedule": _schedule_out(leg.schedule),
        **_notionals_out(leg),
    }


def _fixed_in(value: Mapping[str, Any]) -> FixedLeg:
    return FixedLeg(
        Decimal(value["notional"]),
        Decimal(value["rate"]),
        DayCount[value["day_count"]],
        _schedule_in(value["schedule"]),
        _notionals_in(value),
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
        written["compounding"] = _overnight_out(compounding)
    if leg.index_conventions is not None:
        written["index_conventions"] = _index_out(leg.index_conventions)
    if leg.stub_rate is not None:
        written["stub_rate"] = _stub_rate_out(leg.stub_rate)
    return {**written, **_notionals_out(leg)}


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
        compounding = _overnight_in(stated)
    own, broken = value.get("index_conventions"), value.get("stub_rate")
    return FloatingLeg(
        Decimal(value["notional"]),
        str(value["index"]),
        Decimal(value["spread"]),
        DayCount[value["day_count"]],
        _schedule_in(value["schedule"]),
        reset_lag,
        str(value["fixing_source"]),
        compounding,
        None if own is None else _index_in(own),
        _notionals_in(value),
        None if broken is None else _stub_rate_in(broken),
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


def _side_out(side: SwapSide) -> dict[str, Any]:
    return {"currency": side.currency, **_leg_out(side.leg)}


def _side_in(value: Mapping[str, Any]) -> SwapSide:
    leg = {name: stated for name, stated in value.items() if name != "currency"}
    return SwapSide(str(value["currency"]), _leg_in(leg))


def _reset_out(reset: FxReset) -> dict[str, Any]:
    return {
        "currency": reset.currency,
        "index": reset.index,
        "lag": reset.lag,
        "calendars": list(reset.calendars),
        "fixing_source": reset.fixing_source,
    }


def _reset_in(value: Mapping[str, Any]) -> FxReset:
    return FxReset(
        str(value["currency"]),
        str(value["index"]),
        value["lag"],
        tuple(str(i) for i in value["calendars"]),
        str(value["fixing_source"]),
    )


def _optional_decimal(value: Any) -> Decimal | None:
    return None if value is None else Decimal(value)


def _payoff_out(segments: Sequence[PayoffSegment]) -> list[list[str | None]]:
    return [
        [str(p.lower), None if p.upper is None else str(p.upper), str(p.intercept), str(p.slope)]
        for p in segments
    ]


def _payoff_in(value: Sequence[Any]) -> tuple[PayoffSegment, ...]:
    return tuple(
        PayoffSegment(Decimal(lower), _optional_decimal(upper), Decimal(intercept), Decimal(slope))
        for lower, upper, intercept, slope in value
    )


def _barrier_out(barrier: NoteBarrier) -> dict[str, Any]:
    return {
        "level": str(barrier.level),
        "direction": barrier.direction.name,
        "observation": barrier.observation.name,
        "first": barrier.first.isoformat(),
        "last": barrier.last.isoformat(),
        "calendars": list(barrier.calendars),
        "payoff": _payoff_out(barrier.payoff),
    }


def _barrier_in(value: Mapping[str, Any]) -> NoteBarrier:
    return NoteBarrier(
        level=Decimal(value["level"]),
        direction=BarrierDirection[value["direction"]],
        observation=BarrierObservation[value["observation"]],
        first=date.fromisoformat(value["first"]),
        last=date.fromisoformat(value["last"]),
        calendars=tuple(str(i) for i in value["calendars"]),
        payoff=_payoff_in(value["payoff"]),
    )


def _underlying_out(terms: StructuredNoteTerms) -> dict[str, Any]:
    """What a note is on: one asset and its initial level, or a basket in their place."""

    basket = terms.underlying
    if isinstance(basket, NoteBasket):
        return {
            "basket": {
                "performance": basket.performance.name,
                "members": [
                    [
                        m.asset_id,
                        None if m.initial is None else str(m.initial),
                        None if m.weight is None else str(m.weight),
                    ]
                    for m in basket.members
                ],
            }
        }
    return {
        "underlying": basket,
        "initial": None if terms.initial is None else str(terms.initial),
    }


def _underlying_in(value: Mapping[str, Any]) -> tuple[str | NoteBasket, Decimal | None]:
    if "basket" not in value:
        return str(value["underlying"]), _optional_decimal(value["initial"])
    if "underlying" in value or "initial" in value:
        raise RatesInputError("A note is on one asset or on a basket: this one states both.")
    basket = value["basket"]
    return (
        NoteBasket(
            tuple(
                BasketMember(str(asset_id), _optional_decimal(initial), _optional_decimal(weight))
                for asset_id, initial, weight in basket["members"]
            ),
            BasketPerformance[basket["performance"]],
        ),
        None,
    )


def _contract_out(terms: RatesTerms) -> dict[str, Any] | None:
    """ADR-0079's and ADR-0083's contracts as primitives; ``None`` for ADR-0065's terms."""

    if isinstance(terms, CreditDefaultSwapTerms):
        return {
            "kind": "credit_default_swap",
            "currency": terms.currency,
            "start": terms.start.isoformat(),
            "length": terms.length.label,
            "reference": terms.reference,
            "premium": _fixed_out(terms.premium),
        }
    if isinstance(terms, CreditIndexTerms):
        return {
            "kind": "credit_index_swap",
            "currency": terms.currency,
            "start": terms.start.isoformat(),
            "length": terms.length.label,
            "index": terms.index,
            "constituents": [[m.reference, str(m.weight)] for m in terms.constituents],
            "premium": _fixed_out(terms.premium),
        }
    if isinstance(terms, TotalReturnSwapTerms):
        written: dict[str, Any] = {
            "kind": "total_return_swap",
            "currency": terms.currency,
            "start": terms.start.isoformat(),
            "length": terms.length.label,
            "reference": terms.reference,
            "units": str(terms.units),
            "funding": _leg_out(terms.funding),
        }
        # Each of ADR-0083's choices is written when it is made, and only then.
        if terms.reset is not TotalReturnReset.NONE:
            written["reset"] = terms.reset.name
        return written
    if isinstance(terms, SecuritiesLoanTerms):
        loan: dict[str, Any] = {
            "kind": "securities_loan",
            "currency": terms.currency,
            "security": terms.security,
            "units": str(terms.units),
            "value": None if terms.value is None else str(terms.value),
            "fee": str(terms.fee),
            "day_count": terms.day_count.name,
            "start": terms.start.isoformat(),
            "end": terms.end.isoformat(),
            "billing": None if terms.billing is None else _schedule_out(terms.billing),
            "collateral": terms.collateral,
        }
        if terms.revaluation is not None:
            loan["revaluation"] = {
                "margin": str(terms.revaluation.margin),
                "lag": terms.revaluation.lag,
                "calendars": list(terms.revaluation.calendars),
            }
        return loan
    if isinstance(terms, StructuredNoteTerms):
        note: dict[str, Any] = {
            "kind": "structured_note",
            "currency": terms.currency,
            "issue": terms.issue.isoformat(),
            "maturity": terms.maturity.isoformat(),
            "notional": str(terms.notional),
            **_underlying_out(terms),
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
            "payoff": _payoff_out(terms.payoff),
        }
        if terms.barrier is not None:
            note["barrier"] = _barrier_out(terms.barrier)
        return note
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
    if kind == "credit_index_swap":
        return CreditIndexTerms(
            currency=str(value["currency"]),
            start=date.fromisoformat(value["start"]),
            length=Tenor.parse(str(value["length"])),
            index=str(value["index"]),
            constituents=tuple(
                IndexConstituent(str(reference), Decimal(weight))
                for reference, weight in value["constituents"]
            ),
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
            reset=TotalReturnReset[value.get("reset", "NONE")],
        )
    if kind == "securities_loan":
        billing, marked = value["billing"], value.get("revaluation")
        return SecuritiesLoanTerms(
            currency=str(value["currency"]),
            security=str(value["security"]),
            units=Decimal(value["units"]),
            value=_optional_decimal(value["value"]),
            fee=Decimal(value["fee"]),
            day_count=DayCount[value["day_count"]],
            start=date.fromisoformat(value["start"]),
            end=date.fromisoformat(value["end"]),
            billing=None if billing is None else _schedule_in(billing),
            collateral=str(value["collateral"]),
            revaluation=(
                None
                if marked is None
                else LoanRevaluation(
                    Decimal(marked["margin"]),
                    marked["lag"],
                    tuple(str(i) for i in marked["calendars"]),
                )
            ),
        )
    underlying, initial = _underlying_in(value)
    barrier = value.get("barrier")
    return StructuredNoteTerms(
        currency=str(value["currency"]),
        issue=date.fromisoformat(value["issue"]),
        maturity=date.fromisoformat(value["maturity"]),
        notional=Decimal(value["notional"]),
        underlying=underlying,
        initial=initial,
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
        payoff=_payoff_in(value["payoff"]),
        barrier=None if barrier is None else _barrier_in(barrier),
    )


def rates_terms_to_primitives(terms: RatesTerms) -> dict[str, Any]:
    """The terms as plain primitives: enum members by name, amounts and dates as text."""

    contract = _contract_out(terms)
    if contract is not None:
        return contract
    if isinstance(terms, TwoLegSwapTerms):
        return {
            "kind": "two_leg_swap",
            "currency": terms.currency,
            "start": terms.start.isoformat(),
            "length": terms.length.label,
            "receives": _side_out(terms.receives),
            "pays": _side_out(terms.pays),
            "exchange": terms.exchange.name,
            **({} if terms.reset is None else {"reset": _reset_out(terms.reset)}),
        }
    if isinstance(terms, CapFloorTerms):
        return {
            "kind": "cap_floor",
            "currency": terms.currency,
            "start": terms.start.isoformat(),
            "length": terms.length.label,
            "leg": _floating_out(terms.leg),
            "strike": str(terms.strike),
            "option": terms.kind.name,
            "first": terms.first,
        }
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
        linker: dict[str, Any] = {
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
        if terms.index_rounding is not None:
            linker["index_rounding"] = _rounding_out(terms.index_rounding)
        return linker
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


#: The kinds :func:`rates_terms_to_primitives` writes; five since v4.4
#: (ADR-0079, ADR-0083), and the last two since v4.5 (ADR-0113).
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
    "credit_index_swap",
    "two_leg_swap",
    "cap_floor",
)

_CONTRACT_KINDS: Final = frozenset(RATES_TERMS_KINDS[5:10])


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
        if kind == "two_leg_swap":
            reset = value.get("reset")
            return TwoLegSwapTerms(
                currency=str(value["currency"]),
                start=date.fromisoformat(value["start"]),
                length=Tenor.parse(str(value["length"])),
                receives=_side_in(value["receives"]),
                pays=_side_in(value["pays"]),
                exchange=PrincipalExchange[value["exchange"]],
                reset=None if reset is None else _reset_in(reset),
            )
        if kind == "cap_floor":
            return CapFloorTerms(
                currency=str(value["currency"]),
                start=date.fromisoformat(value["start"]),
                length=Tenor.parse(str(value["length"])),
                leg=_floating_in(value["leg"]),
                strike=Decimal(value["strike"]),
                kind=RateOption[value["option"]],
                first=value["first"],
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
                index_rounding=_rounding_in(value.get("index_rounding")),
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
    except (
        AttributeError,
        KeyError,
        TypeError,
        ValueError,
        ArithmeticError,
        ConventionInputError,
    ) as exc:
        raise RatesInputError(f"These are not rates terms: {exc}.") from exc
    raise RatesInputError(
        f"Rates terms are of kind {value.get('kind')!r}, not one of {', '.join(RATES_TERMS_KINDS)}."
    )


def states_v44_terms(terms: object) -> bool:
    """Whether ``terms`` state a convention that v4.4 added (ADR-0080, ADR-0090, ADR-0091).

    A payment day other than a period's end, an overnight rate compounded or
    averaged, a term index's own dates, or a linker's rounded index. What a
    payload must be written at a version that states them for: a reader that
    knows none of them would read such terms as paying on each period's end,
    as reading one fixing a period and projecting it over the period, or as
    rounding nothing.
    """

    if isinstance(terms, LinkerTerms) and terms.index_rounding is not None:
        return True
    if isinstance(terms, SecuritiesLoanTerms):
        return terms.billing is not None and terms.billing.states_payment
    return any(
        leg.schedule.states_payment
        or (
            isinstance(leg, FloatingLeg)
            and (leg.compounding is not None or leg.index_conventions is not None)
        )
        for leg in _legs(terms)
    )


def _legs(terms: object) -> tuple[FixedLeg | FloatingLeg, ...]:
    """Every leg of a rates instrument that pays by one."""

    if isinstance(terms, SwapTerms):
        return terms.fixed, terms.floating
    if isinstance(terms, TwoLegSwapTerms):
        return terms.receives.leg, terms.pays.leg
    if isinstance(terms, LinkerTerms | FloaterTerms | CapFloorTerms):
        return (terms.leg,)
    if isinstance(terms, CreditDefaultSwapTerms | CreditIndexTerms):
        return (terms.premium,)
    if isinstance(terms, TotalReturnSwapTerms):
        return (terms.funding,)
    return ()


def states_v45_rates_terms(terms: object) -> bool:
    """Whether ``terms`` state something v4.5 added (ADR-0113).

    A swap of any two legs, a cap or a floor; a broken period, or a notional of each period's
    own. A reader that knows none of them would refuse the first two, and place no broken
    period and one notional for the others.
    """

    if isinstance(terms, TwoLegSwapTerms | CapFloorTerms):
        return True
    if isinstance(terms, SecuritiesLoanTerms):
        return terms.billing is not None and terms.billing.stub is not None
    return any(leg.schedule.stub is not None or leg.notionals for leg in _legs(terms))
