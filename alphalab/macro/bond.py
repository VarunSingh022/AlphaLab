"""Bond analytics: cash flows, clean and dirty price, yield, duration, convexity.

A **foundation**, and the docstring says so because the release notes are not
the place to discover it. What is here is the arithmetic that a fixed-rate bond
with known coupon dates admits exactly: its cash flows, the interest accrued
between coupons, the price implied by a yield, the yield implied by a price, and
the first two derivatives of that relationship. Every one of those is a closed
expression or a monotone inversion, and none of them needs a model.

What is deliberately **not** here is everything that does need one: credit
spreads and default, embedded calls and puts, floating coupons, inflation
linkage, and the bootstrapping of a discount curve from traded instruments. Each
requires choices -- a hazard-rate model, a short-rate model, an interpolation
scheme over an incomplete set of quotes -- and a choice made silently by a
library is the thing this repository refuses everywhere else. ROADMAP.md records
the boundary.

Clean, dirty and accrued are three numbers
-------------------------------------------

A bond quoted at 98.50 does not cost 98.50. The buyer also pays the seller the
coupon that has accrued since the last payment date, and the total -- the dirty
price -- is what changes hands. The difference is not a rounding: a 5% annual
coupon eleven months into its period is nearly five points of a hundred-point
price.

So :func:`clean_price`, :func:`dirty_price` and :func:`accrued_interest` are
three functions returning three numbers, and the identity between them is
checked rather than assumed. Which one a market quotes is a convention -- most
government markets quote clean, some quote dirty -- and no function here assumes
either.

Every convention is declared
-----------------------------

:class:`Bond` requires its day-count basis and its coupon frequency. Neither has
a default: the same coupon and the same dates under ACT/365F and 30/360 give
different accrued interest, and a yield quoted annually and one quoted
semi-annually differ by the compounding.

Units
-----

Prices and accrued interest are money, in whatever currency the face value is
in, and are :class:`~decimal.Decimal`. Yields are annualized decimal fractions
and are ``float``, like every other rate AlphaLab takes. Macaulay and modified
duration are **years**; convexity is **years squared**. They are separate
dimensions and are never added.
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from itertools import pairwise
from typing import Final

from alphalab.conventions.daycount import DayCount, DayCountTerms, required_terms, year_fraction
from alphalab.conventions.rates import Compounding
from alphalab.macro.exceptions import MacroComputationError, MacroInputError

__all__ = [
    "MAX_YIELD",
    "MIN_YIELD",
    "YIELD_ITERATIONS",
    "YIELD_TOLERANCE",
    "Bond",
    "CashFlow",
    "accrued_interest",
    "cash_flows",
    "clean_price",
    "convexity",
    "dirty_price",
    "macaulay_duration",
    "modified_duration",
    "yield_from_clean_price",
]

_MONEY = Decimal("0.00000001")


def _periods(bond: Bond) -> int:
    """Coupons a year. What is no coupon schedule is refused at construction, so this
    is an integer that divides a year of months, for every ``Bond`` that exists."""

    periods = bond.frequency.periods_per_year
    assert periods is not None  # refused by Bond.__post_init__
    return periods


#: Bounds the yield inversion searches between, as decimal fractions.
#:
#: -99% to +1000%. Wide enough for every traded bond including the deeply
#: negative yields European government paper printed from 2015, and bounded so
#: that a price outside the reachable range is a refusal rather than a search
#: that wanders.
MIN_YIELD: Final = -0.99
MAX_YIELD: Final = 10.0

#: Bisection steps before the inversion gives up, and how close the re-priced
#: value must come. The same shape as the options solver, for the same reason.
YIELD_ITERATIONS: Final = 200
YIELD_TOLERANCE: Final = 1e-12


@dataclass(frozen=True, slots=True)
class CashFlow:
    """One payment a bond makes.

    Attributes:
        payment_date: When it is paid.
        amount: How much, in the face value's currency.
        is_principal: Whether this payment includes the redemption of principal.
            The final flow carries both a coupon and the face, and reporting
            them as one payment with a flag is how a reader can tell the last
            flow from a large coupon.
    """

    payment_date: date
    amount: Decimal
    is_principal: bool


@dataclass(frozen=True, slots=True)
class Bond:
    """A fixed-rate bond with known coupon dates.

    Attributes:
        face: Redemption amount, in its own currency. Conventionally 100.
        coupon_rate: Annual coupon as a decimal fraction -- ``0.05`` for a 5%
            coupon, never ``5.0``. Zero is a valid zero-coupon bond.
        frequency: Coupons a year, and the yield's compounding basis. One
            field because for a conventional bond they are one convention: a
            semi-annual bond quotes a semi-annual yield, and pricing it off an
            annually-compounded yield is a different number reported under the
            same name. :attr:`~alphalab.conventions.rates.Compounding.CONTINUOUS`
            is refused -- no bond pays continuously. A zero-coupon bond is
            ``ANNUAL`` with a zero coupon rate, which prices correctly and still
            states its compounding.
        issue_date: The date interest accrues from: a Treasury's dated date. Coupon
            dates are generated **backwards from maturity**, so this bounds the
            schedule rather than anchoring it, and a first coupon that a whole
            period does not lead up to is paid for the time that does (see
            :func:`cash_flows`).
        maturity: When principal is repaid. The last coupon falls here.
        day_count: The basis accrued interest and the first stub period are
            measured under. Required.
        currency: What ``face`` is denominated in. Required and carried, so a
            price is never a number without a currency.
        first_coupon: When the first coupon is paid, for a bond with a long first
            period: one of the regular dates, and a later one than the first after
            issue (v4.5). ``None`` for that first one.
        end_of_month: Whether a bond that matures on its month's last day pays every
            coupon on its month's last day, as United States Treasury securities do
            (v4.5): one of 30 June then pays on 31 December, and not on the 30th.
            Refused of a bond that matures on any other day.

    Raises:
        MacroInputError: If the face is not positive, the coupon is negative,
            maturity does not follow issue, the currency is unnamed, the first
            coupon is not paid on one of the bond's regular dates, or
            ``end_of_month`` is stated of one that does not mature on a month's end.
    """

    face: Decimal
    coupon_rate: float
    frequency: Compounding
    issue_date: date
    maturity: date
    day_count: DayCount
    currency: str
    first_coupon: date | None = None
    end_of_month: bool = False

    def __post_init__(self) -> None:
        periods = self.frequency.periods_per_year
        if periods is None or 12 % periods:
            raise MacroInputError(
                f"{self.frequency.name} is not a coupon schedule; no bond pays continuously, and "
                "a coupon is paid every so many whole months. Name the frequency the coupons are "
                "actually paid at."
            )
        if self.face <= Decimal("0"):
            raise MacroInputError(f"face must be positive, got {self.face}.")
        if self.coupon_rate < 0.0:
            raise MacroInputError(
                f"coupon_rate is {self.coupon_rate}; a bond paying a negative coupon is the "
                "holder paying the issuer, which is not a coupon. A negative *yield* is real "
                "and is expressible -- it is a price above par, not a coupon sign."
            )
        if self.maturity <= self.issue_date:
            raise MacroInputError(
                f"maturity {self.maturity} does not follow issue_date {self.issue_date}."
            )
        if not self.currency.strip():
            raise MacroInputError(
                "A bond's face value is money and names its currency; a price without one "
                "cannot be added to a portfolio or converted."
            )
        if "holidays" in required_terms(self.day_count):
            raise MacroInputError(
                f"{self.day_count.name} counts business days, and a bond here carries no "
                "business calendar to count them by."
            )
        if self.end_of_month and self.maturity != _month_end(self.maturity):
            raise MacroInputError(
                f"A bond that matures on {self.maturity} does not mature on its month's last day, "
                "so its coupons are not paid on theirs."
            )
        if self.first_coupon is not None and self.first_coupon not in _grid(self)[1:]:
            raise MacroInputError(
                f"The first coupon, on {self.first_coupon}, is on none of the bond's regular dates "
                f"after its issue: they are counted back from {self.maturity} at "
                f"{self.frequency.name.lower()} intervals."
            )

    @property
    def coupon_amount(self) -> Decimal:
        """One periodic coupon payment, in the face's currency."""

        return self.face * Decimal(str(self.coupon_rate)) / Decimal(_periods(self))


def _month_end(day: date) -> date:
    """The last day of ``day``'s month."""

    return day.replace(day=monthrange(day.year, day.month)[1])


def _regular(bond: Bond, periods_back: int) -> date:
    """The bond's regular date ``periods_back`` periods before its maturity."""

    day = _months_back(bond.maturity, 12 // _periods(bond) * periods_back)
    return _month_end(day) if bond.end_of_month else day


def _months_back(anchor: date, months: int) -> date:
    """``anchor`` shifted back whole months, clamped to the month's last day."""

    total = anchor.year * 12 + (anchor.month - 1) - months
    year, month = divmod(total, 12)
    month += 1
    for day in range(anchor.day, 0, -1):
        try:
            return date(year, month, day)
        except ValueError:
            continue
    raise MacroComputationError(  # pragma: no cover - a month always has a day 1
        f"No valid date {months} month(s) before {anchor}."
    )


def _grid(bond: Bond) -> tuple[date, ...]:
    """The bond's regular dates, ascending: from the last at or before its issue to maturity.

    Generated backwards from maturity because that is how a bond is actually
    structured: the redemption date is fixed and the coupons count back from it,
    which is what produces the short or long first period a forward generation
    would misplace.
    """

    dates = [bond.maturity]
    while dates[-1] > bond.issue_date:
        dates.append(_regular(bond, len(dates)))
    return tuple(reversed(dates))


def _schedule(bond: Bond) -> tuple[date, ...]:
    """Coupon dates, ascending: the regular ones after issue, from the first coupon on."""

    first = bond.first_coupon
    return tuple(day for day in _grid(bond)[1:] if first is None or day >= first)


def _periods_between(bond: Bond, start: date, end: date) -> float:
    """How many of the bond's regular periods ``start`` to ``end`` is, by its day count.

    Each regular period it reaches into counts for the part of it that it covers, so a
    long first period of a whole one and a stub is one and that stub's fraction.
    """

    covered = 0.0
    for opened, closed in pairwise(_grid(bond)):
        since, until = max(start, opened), min(end, closed)
        if since >= until:
            continue
        terms = _day_count_terms(bond, closed)
        period = year_fraction(opened, closed, bond.day_count, terms=terms)
        if period <= 0.0:  # pragma: no cover - the grid is strictly increasing
            raise MacroComputationError(f"{opened} to {closed} spans no time.")
        covered += year_fraction(since, until, bond.day_count, terms=terms) / period
    return covered


def _first_amount(bond: Bond) -> Decimal:
    """The first coupon: the whole of one where a regular period leads up to it."""

    grid, first = _grid(bond), _schedule(bond)[0]
    if bond.issue_date == grid[0] and first == grid[1]:
        return bond.coupon_amount
    periods = Decimal(str(_periods_between(bond, bond.issue_date, first)))
    return (bond.coupon_amount * periods).quantize(_MONEY, rounding=ROUND_HALF_EVEN)


def cash_flows(bond: Bond) -> tuple[CashFlow, ...]:
    """Every payment the bond makes, ascending by date.

    The final flow carries the last coupon **and** the face, as one payment
    marked :attr:`CashFlow.is_principal` -- which is what the issuer actually
    pays on that day.

    The first coupon is interest from the issue date. Where that is not a whole
    period before it, it is a coupon times the regular periods between them: 35
    days of 180 for a short one under 30/360, a period and a stub for a long one.
    Until v4.5 it was a whole coupon whatever the issue date (V45-F17).
    """

    dates = _schedule(bond)
    coupon, last = bond.coupon_amount, len(dates) - 1
    flows = []
    for index, payment_date in enumerate(dates):
        amount = coupon if index else _first_amount(bond)
        principal = index == last
        flows.append(
            CashFlow(
                payment_date=payment_date,
                amount=amount + bond.face if principal else amount,
                is_principal=principal,
            )
        )
    return tuple(flows)


def _remaining(bond: Bond, settlement: date) -> tuple[CashFlow, ...]:
    """Flows strictly after settlement. A coupon paid *on* settlement date
    belongs to the seller and is not bought."""

    return tuple(flow for flow in cash_flows(bond) if flow.payment_date > settlement)


def _day_count_terms(bond: Bond, following: date) -> DayCountTerms | None:
    """What the bond's day count needs from it, for the coupon period ending at ``following``.

    ACT/ACT (ICMA) and ACT/365L measure against the regular period ending at
    the coupon: one step back from it, as the schedule counts back from
    maturity. For a short first period that is ICMA's notional period. 30E/360
    (ISDA) takes the maturity as its termination date.
    """

    needed = required_terms(bond.day_count)
    if not needed:
        return None
    if needed == {"termination"}:
        return DayCountTerms(termination=bond.maturity)
    back = 0
    while _regular(bond, back) > following:
        back += 1
    return DayCountTerms(
        period_start=_regular(bond, back + 1),
        period_end=following,
        frequency=_periods(bond),
    )


def _coupon_period(bond: Bond, settlement: date) -> tuple[date, date]:
    """The coupon period settlement falls in, as ``(previous, next)``; the first from issue."""

    dates = _schedule(bond)
    following = next((day for day in dates if day > settlement), None)
    if following is None:
        raise MacroInputError(
            f"Settlement {settlement} is at or after the final coupon on {dates[-1]}; a "
            "matured bond has no accrual period and no price."
        )
    return max((day for day in dates if day <= settlement), default=bond.issue_date), following


def accrued_interest(bond: Bond, settlement: date) -> Decimal:
    """Coupon earned by the seller between the last payment and settlement.

    Measured under the bond's declared :attr:`Bond.day_count`, as the fraction
    of the current coupon period elapsed. Zero on a coupon date, which is
    correct: the coupon was just paid. In the first period it is counted from the
    issue date, so nothing has accrued on it.

    Raises:
        MacroInputError: If settlement is at or after maturity, or before the
            issue date.
    """

    if settlement < bond.issue_date:
        raise MacroInputError(
            f"Settlement {settlement} precedes issue {bond.issue_date}; nothing has accrued "
            "on a bond that does not exist yet."
        )
    previous, _ = _coupon_period(bond, settlement)
    periods = Decimal(str(_periods_between(bond, previous, settlement)))
    return (bond.coupon_amount * periods).quantize(_MONEY, rounding=ROUND_HALF_EVEN)


def _discounted(bond: Bond, yield_rate: float, settlement: date) -> list[tuple[float, float]]:
    """``(years, present value)`` for every remaining flow, in float.

    Time is measured in coupon periods rather than in calendar years so that the
    discounting agrees with the compounding basis: a semi-annual yield discounts
    over half-year periods, and measuring the exponent any other way prices a
    different bond.
    """

    periods = _periods(bond)
    _, following = _coupon_period(bond, settlement)
    to_next = _periods_between(bond, settlement, following)

    factor = 1.0 + yield_rate / periods
    if factor <= 0.0:
        raise MacroComputationError(
            f"A yield of {yield_rate} compounded {periods} times a year makes the per-period "
            "growth factor non-positive, so a present value is not defined."
        )

    values: list[tuple[float, float]] = []
    for index, flow in enumerate(_remaining(bond, settlement)):
        exponent = to_next + index
        years = exponent / periods
        values.append((years, float(flow.amount) * factor**-exponent))
    return values


def dirty_price(bond: Bond, yield_rate: float, settlement: date) -> Decimal:
    """Present value of every remaining flow: what a buyer actually pays.

    Raises:
        MacroInputError: If settlement is outside the bond's life.
        MacroComputationError: If the yield makes the discount factor undefined.
    """

    total = sum(value for _, value in _discounted(bond, yield_rate, settlement))
    return Decimal(str(total)).quantize(_MONEY, rounding=ROUND_HALF_EVEN)


def clean_price(bond: Bond, yield_rate: float, settlement: date) -> Decimal:
    """The quoted price: dirty price less accrued interest."""

    return dirty_price(bond, yield_rate, settlement) - accrued_interest(bond, settlement)


def yield_from_clean_price(bond: Bond, price: Decimal, settlement: date) -> float:
    """The yield that reproduces a quoted clean price.

    Price falls monotonically as yield rises, so when an answer exists it is
    unique and a bisection finds it. When one does not -- a price above the
    undiscounted sum of the remaining flows, or at or below zero -- this refuses
    rather than returning a bound.

    Raises:
        MacroInputError: If the price is not positive.
        MacroComputationError: If no yield in ``[MIN_YIELD, MAX_YIELD]``
            reproduces the price, or the bisection does not converge.
    """

    if price <= Decimal("0"):
        raise MacroInputError(
            f"A clean price of {price} is not a price. A bond trading at zero has defaulted, "
            "which is a credit event this module does not model rather than a yield."
        )

    target = float(price)
    low, high = MIN_YIELD, MAX_YIELD
    at_low = float(clean_price(bond, low, settlement))
    at_high = float(clean_price(bond, high, settlement))
    if target > at_low:
        raise MacroComputationError(
            f"A clean price of {price} exceeds {at_low:.8g}, the price at the lowest yield "
            f"searched ({MIN_YIELD:.0%}). No yield in range reproduces it, and reporting the "
            "bound would present a limit as a measurement."
        )
    if target < at_high:
        raise MacroComputationError(
            f"A clean price of {price} is below {at_high:.8g}, the price at the highest yield "
            f"searched ({MAX_YIELD:.0%})."
        )

    for _ in range(YIELD_ITERATIONS):
        middle = (low + high) / 2.0
        value = float(clean_price(bond, middle, settlement))
        if abs(value - target) <= YIELD_TOLERANCE or (high - low) <= 1e-15:
            return middle
        if value > target:
            low = middle
        else:
            high = middle
    raise MacroComputationError(
        f"The yield bracket for a clean price of {price} did not close within "
        f"{YIELD_ITERATIONS} steps."
    )


def macaulay_duration(bond: Bond, yield_rate: float, settlement: date) -> float:
    """The present-value-weighted average time to a cash flow, **in years**.

    Raises:
        MacroComputationError: If the discounted flows sum to zero, which leaves
            the weighted average undefined rather than zero.
    """

    discounted = _discounted(bond, yield_rate, settlement)
    total = sum(value for _, value in discounted)
    if total == 0.0:
        raise MacroComputationError(
            "The remaining flows discount to zero, so there is no present value to weight "
            "times against and no duration."
        )
    return sum(years * value for years, value in discounted) / total


def modified_duration(bond: Bond, yield_rate: float, settlement: date) -> float:
    """Price sensitivity to a yield change, **in years**.

    ``macaulay / (1 + y/m)``. A modified duration of 7 means a 1% rise in yield
    moves the price about 7% down -- an approximation that :func:`convexity`
    corrects, and which is why both are reported.
    """

    periods = _periods(bond)
    return macaulay_duration(bond, yield_rate, settlement) / (1.0 + yield_rate / periods)


def convexity(bond: Bond, yield_rate: float, settlement: date) -> float:
    """The second derivative of price with respect to yield, **in years squared**.

    Not in years, and not comparable with a duration. The units are stated here
    because a convexity added to or compared against a duration is a category
    error that produces a plausible number.

    Raises:
        MacroComputationError: If the discounted flows sum to zero.
    """

    periods = _periods(bond)
    discounted = _discounted(bond, yield_rate, settlement)
    total = sum(value for _, value in discounted)
    if total == 0.0:
        raise MacroComputationError(
            "The remaining flows discount to zero, so convexity is undefined."
        )
    factor = 1.0 + yield_rate / periods
    weighted = sum(value * years * (years + 1.0 / periods) for years, value in discounted)
    return weighted / total / factor**2
