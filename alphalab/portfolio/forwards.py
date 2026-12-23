"""Forward exchange rates, and what a forward is worth before it settles (v4.4, ADR-0084).

An FX deal is booked as what it exchanges (ADR-0067). Until its value date a
non-deliverable forward is in the book at nothing, its gain or loss entering at
its fixing, and a deliverable forward is worth its two pending amounts at spot.
Both stay so for an account that states nothing. An account that states a
:class:`ForwardValuationPolicy` values its unsettled forwards instead, at forward
rates the caller supplies.

Supplied, never derived
-----------------------
A forward rate has the standing a spot rate has (:mod:`alphalab.portfolio.fx`):
it is supplied, with the instant it was true at and where it came from. An
:class:`FxForwardCurve` is one pair's forward rates by value date, as of one
instant. It is never read inverted or crossed, and never computed here: a curve
from covered interest parity is one the caller computes
(:func:`~alphalab.portfolio.fx_research.covered_forward_rate`), states as
``derived`` and attributes. :class:`SettlementDiscounts` are one currency's
discount factors, on the same terms, and are ``Decimal`` so a mark is the same
on every host.

A value date between two quoted ones is priced only as the policy states:
:attr:`ForwardInterpolation.LINEAR` between them by calendar days, or not at
all. A date outside the curve is refused. Extrapolating one would put a rate
nobody quoted into an account's equity.

What a forward is worth
-----------------------
A deal of ``q`` units of its base at ``K``, whose value date's forward is ``F``:

* a **non-deliverable** one is worth what its fixing would owe it if it were
  fixed at ``F`` -- :func:`fixing_amount`, the function the fixing itself uses.
  So the last mark before a fixing at the same rate is exactly what the fixing
  books;
* a **deliverable** one is worth ``q x F`` less the quote currency it pays.

Either is an amount paid at the value date, multiplied by the settlement
currency's discount factor when the policy discounts, and rounded once.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum, unique
from itertools import pairwise
from typing import Protocol

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT, plain
from alphalab.portfolio.exceptions import PortfolioError

__all__ = [
    "DiscountPoint",
    "ForwardInterpolation",
    "ForwardMark",
    "ForwardRate",
    "ForwardValuationPolicy",
    "FxForwardCurve",
    "FxForwardPoint",
    "MissingForwardError",
    "SettlementDiscounts",
    "UnsettledForward",
    "fixing_amount",
]


class MissingForwardError(PortfolioError):
    """Raised when a forward's value needs a rate or a factor nobody supplied.

    No curve for the pair, a value date the curve does not reach, one between
    two quoted dates under a policy that interpolates nothing, or no discount
    factors for the currency a discounted value is paid in.
    """


@unique
class ForwardInterpolation(StrEnum):
    """What prices a value date a curve does not quote. Stated, never defaulted."""

    #: Nothing: only a quoted value date is priced, and any other is refused.
    EXACT = "exact"
    #: The two quoted dates it falls between, linearly by calendar days. A date
    #: before the first or after the last is refused.
    LINEAR = "linear"


@dataclass(frozen=True, slots=True)
class ForwardValuationPolicy:
    """How an account values its forwards before they settle (v4.4, ADR-0084).

    Every field is a choice that changes what the account is worth, so none has
    a default. An :class:`~alphalab.portfolio.account.Account` stating none
    values its forwards as it did before v4.4.

    Attributes:
        interpolation: What prices a value date between two quoted ones.
        discounted: Whether a value paid later is multiplied by its currency's
            discount factor. ``True`` needs :class:`SettlementDiscounts` for
            every currency a valued deal settles in; ``False`` values the
            payment at its face.
        deliverable: Whether deliverable forwards are valued at the curve too.
            ``False`` leaves them at their two pending amounts, at spot.
            Non-deliverable forwards are valued either way.
        max_age_seconds: How old a curve or a set of factors may be when it is
            used; ``None`` checks nothing. A forward curve is commonly quoted
            less often than spot, so this is not the rate table's own limit.

    Raises:
        PortfolioError: If a field is not of its type, or the age is not a
            positive finite number of seconds.
    """

    interpolation: ForwardInterpolation
    discounted: bool
    deliverable: bool
    max_age_seconds: float | None

    def __post_init__(self) -> None:
        if not isinstance(self.interpolation, ForwardInterpolation):
            raise PortfolioError(
                "A forward valuation states its interpolation as a ForwardInterpolation, got "
                f"{self.interpolation!r}."
            )
        for name in ("discounted", "deliverable"):
            stated = getattr(self, name)
            if not isinstance(stated, bool):
                raise PortfolioError(
                    f"A forward valuation's {name} is True or False, got {stated!r}."
                )
        age = self.max_age_seconds
        if age is not None and (
            isinstance(age, bool)
            or not isinstance(age, int | float)
            or not math.isfinite(age)
            or age <= 0
        ):
            raise PortfolioError(
                "A forward valuation's max_age_seconds is a positive number of seconds, or None "
                f"for no limit, got {age!r}."
            )

    @property
    def statement(self) -> str:
        """The policy in one sentence, for a report beside the figures it gave."""

        what = "forwards" if self.deliverable else "non-deliverable forwards"
        dates = (
            "linearly between quoted value dates"
            if self.interpolation is ForwardInterpolation.LINEAR
            else "at quoted value dates only"
        )
        paid = "discounted from" if self.discounted else "undiscounted from"
        age = "" if self.max_age_seconds is None else f", at most {self.max_age_seconds}s old"
        return (
            f"unsettled {what} valued at supplied forward rates, {dates}, {paid} their value "
            f"dates{age}"
        )


class _Dated(Protocol):
    @property
    def value_date(self) -> date: ...


def _require_dates(points: tuple[_Dated, ...], named: str) -> None:
    if not points:
        raise PortfolioError(f"{named} quotes no value date.")
    for before, after in pairwise(points):
        if after.value_date <= before.value_date:
            raise PortfolioError(
                f"{named} quotes {after.value_date.isoformat()} after "
                f"{before.value_date.isoformat()}: its value dates are in order, and each is "
                "quoted once."
            )


def _require_day(value: date, named: str) -> None:
    if type(value) is not date:
        raise PortfolioError(f"{named} is a calendar date, got {value!r}.")


def _require_positive(value: Decimal, named: str) -> None:
    if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
        raise PortfolioError(f"{named} is a positive finite Decimal, got {value!r}.")


def _require_provenance(as_of: float, source: str, named: str) -> None:
    if (
        isinstance(as_of, bool)
        or not isinstance(as_of, int | float)
        or not math.isfinite(as_of)
        or not isinstance(source, str)
        or not source.strip()
    ):
        raise PortfolioError(
            f"{named} states the instant it was true at and where it came from, got as_of="
            f"{as_of!r} and source={source!r}. A figure from an unattributed rate looks exactly "
            "as authoritative as one from a real quote."
        )


@dataclass(frozen=True, slots=True)
class FxForwardPoint:
    """One value date's forward rate: ``rate`` of the quote for one unit of the base."""

    value_date: date
    rate: Decimal

    def __post_init__(self) -> None:
        _require_day(self.value_date, "A forward point's value date")
        _require_positive(self.rate, f"The forward rate for {self.value_date.isoformat()}")


@dataclass(frozen=True, slots=True)
class DiscountPoint:
    """What one unit of a currency paid on ``value_date`` is worth now."""

    value_date: date
    factor: Decimal

    def __post_init__(self) -> None:
        _require_day(self.value_date, "A discount factor's date")
        # Above one is a negative rate, which markets have quoted.
        _require_positive(self.factor, f"The discount factor for {self.value_date.isoformat()}")


@dataclass(frozen=True, slots=True)
class ForwardRate:
    """The forward rate one deal was valued at, and what it rests on.

    Attributes:
        base: The currency bought or sold forward.
        quote: What ``rate`` is in.
        value_date: The date it is for.
        rate: The forward rate.
        as_of: When its curve was true.
        source: Where its curve came from.
        interpolated: Whether it lies between two quoted dates.
        derived: Whether its curve was computed rather than quoted.
    """

    base: str
    quote: str
    value_date: date
    rate: Decimal
    as_of: float
    source: str
    interpolated: bool
    derived: bool


@dataclass(frozen=True, slots=True)
class FxForwardCurve:
    """One pair's forward rates by value date, as of one instant (v4.4, ADR-0084).

    Every rate is an outright: units of ``quote`` for one of ``base`` on that
    date, not points over spot. A caller holding points adds them to the spot
    they were quoted over. The spot date may be a point like any other. A deal
    nearer than the first point is not priced, so a deliverable forward in its
    last days, inside the spot date, needs the overnight and tom-next outrights
    too; a non-deliverable one is fixed by then.

    Attributes:
        base: The currency bought or sold forward.
        quote: What the rates are in.
        points: The rates, in strictly ascending order of value date.
        as_of: When the curve was true, in Unix seconds.
        source: Where it came from. Required, and never interpreted.
        derived: Whether it was computed rather than quoted.

    Raises:
        PortfolioError: If the pair is not two currencies, no point is given,
            two points name one date or are out of order, or the curve does not
            say when it was true and where it came from.
    """

    base: str
    quote: str
    points: tuple[FxForwardPoint, ...]
    as_of: float
    source: str
    derived: bool = False

    def __post_init__(self) -> None:
        if not self.base.strip() or not self.quote.strip() or self.base == self.quote:
            raise PortfolioError(
                f"A forward curve is for two currencies, got {self.base!r} and {self.quote!r}."
            )
        named = f"The {self.base}/{self.quote} forward curve"
        object.__setattr__(self, "points", tuple(self.points))
        _require_dates(self.points, named)
        _require_provenance(self.as_of, self.source, named)

    @classmethod
    def of(
        cls,
        base: str,
        quote: str,
        rates: Mapping[date, Decimal] | Iterable[tuple[date, Decimal]],
        as_of: float,
        source: str,
        *,
        derived: bool = False,
    ) -> FxForwardCurve:
        """A curve of ``rates``, a rate for each value date, in any order.

        Raises:
            PortfolioError: If one date is given twice, or as the class states.
        """

        pairs = rates.items() if isinstance(rates, Mapping) else rates
        points = sorted((FxForwardPoint(*pair) for pair in pairs), key=lambda p: p.value_date)
        return cls(base, quote, tuple(points), as_of, source, derived)

    @property
    def pair(self) -> tuple[str, str]:
        """The ``(base, quote)`` this curve is for."""

        return (self.base, self.quote)

    def rate_on(self, value_date: date, interpolation: ForwardInterpolation) -> ForwardRate:
        """The forward for ``value_date``, as ``interpolation`` allows.

        Raises:
            MissingForwardError: If the curve does not reach the date, or quotes
                no rate for it and nothing may be interpolated.
        """

        rate, interpolated = _read(
            tuple((point.value_date, point.rate) for point in self.points),
            value_date,
            interpolation,
            f"The {self.base}/{self.quote} forward curve from {self.source!r} as of {self.as_of}",
        )
        return ForwardRate(
            self.base,
            self.quote,
            value_date,
            rate,
            self.as_of,
            self.source,
            interpolated,
            self.derived,
        )


@dataclass(frozen=True, slots=True)
class SettlementDiscounts:
    """One currency's discount factors by payment date, as of one instant (v4.4, ADR-0084).

    What a unit of ``currency`` paid on each date is worth at ``as_of``. Stated
    as factors rather than read off a :class:`~alphalab.rates.curve.DiscountCurve`:
    a curve's factors are floats through ``exp`` and ``log``, whose last bits can
    differ between hosts, and an account's equity does not. A caller holding a
    curve states the factors it gives as ``Decimal``.

    Attributes:
        currency: What is paid.
        points: The factors, in strictly ascending order of date.
        as_of: When they were true, in Unix seconds.
        source: Where they came from. Required, and never interpreted.

    Raises:
        PortfolioError: As :class:`FxForwardCurve` does.
    """

    currency: str
    points: tuple[DiscountPoint, ...]
    as_of: float
    source: str

    def __post_init__(self) -> None:
        if not self.currency.strip():
            raise PortfolioError("A set of discount factors names the currency it discounts.")
        named = f"The set of {self.currency} discount factors"
        object.__setattr__(self, "points", tuple(self.points))
        _require_dates(self.points, named)
        _require_provenance(self.as_of, self.source, named)

    @classmethod
    def of(
        cls,
        currency: str,
        factors: Mapping[date, Decimal] | Iterable[tuple[date, Decimal]],
        as_of: float,
        source: str,
    ) -> SettlementDiscounts:
        """Discounts of ``factors``, a factor for each date, in any order."""

        pairs = factors.items() if isinstance(factors, Mapping) else factors
        points = sorted((DiscountPoint(*pair) for pair in pairs), key=lambda p: p.value_date)
        return cls(currency, tuple(points), as_of, source)

    def factor_on(self, value_date: date, interpolation: ForwardInterpolation) -> Decimal:
        """The factor for ``value_date``, as ``interpolation`` allows.

        Raises:
            MissingForwardError: If the factors do not reach the date, or state
                none for it and nothing may be interpolated.
        """

        factor, _ = _read(
            tuple((point.value_date, point.factor) for point in self.points),
            value_date,
            interpolation,
            f"The set of {self.currency} discount factors from {self.source!r} as of {self.as_of}",
        )
        return factor


def _read(
    points: tuple[tuple[date, Decimal], ...],
    value_date: date,
    interpolation: ForwardInterpolation,
    named: str,
) -> tuple[Decimal, bool]:
    """The figure for ``value_date``, and whether it was interpolated."""

    before: tuple[date, Decimal] | None = None
    for day, figure in points:
        if day == value_date:
            return figure, False
        if day > value_date:
            if before is None:
                break
            if interpolation is ForwardInterpolation.EXACT:
                raise MissingForwardError(
                    f"{named} does not quote {value_date.isoformat()}, which falls between "
                    f"{before[0].isoformat()} and {day.isoformat()}, and this account's policy "
                    "interpolates nothing (ForwardInterpolation.EXACT). Supply the date."
                )
            ctx = ACCOUNTING_CONTEXT
            gone = Decimal((value_date - before[0]).days)
            span = Decimal((day - before[0]).days)
            step = ctx.divide(ctx.multiply(ctx.subtract(figure, before[1]), gone), span)
            return plain(ctx.add(before[1], step)), True
        before = (day, figure)
    raise MissingForwardError(
        f"{named} quotes {points[0][0].isoformat()} to {points[-1][0].isoformat()}, which does "
        f"not reach {value_date.isoformat()}. Nothing is extrapolated: supply a point at or "
        "beyond it."
    )


@dataclass(frozen=True, slots=True)
class UnsettledForward:
    """A forward deal its account values before it settles (v4.4, ADR-0084).

    Derived from the deal's ledger entry, and kept on its pending settlement.

    Attributes:
        base: The currency bought or sold forward.
        quote: What the rate is in.
        notional: Units of ``base``, positive bought.
        rate: The deal's rate.
        value_date: When it settles.
        settles_in: The currency a non-deliverable forward's difference is paid
            in; ``None`` for a deliverable one.
        quote_cash: The quote currency a deliverable one moves at its value
            date, signed as cash is and without its commission; zero for a
            non-deliverable one, which moves none.
    """

    base: str
    quote: str
    notional: Decimal
    rate: Decimal
    value_date: date
    settles_in: str | None
    quote_cash: Decimal

    @property
    def currency(self) -> str:
        """The currency its value is in: where it settles, or its quote."""

        return self.quote if self.settles_in is None else self.settles_in

    def worth(self, forward: Decimal) -> Decimal:
        """What the deal pays at its value date if the rate then is ``forward``, unrounded."""

        if self.settles_in is None:
            return ACCOUNTING_CONTEXT.add(
                ACCOUNTING_CONTEXT.multiply(self.notional, forward), self.quote_cash
            )
        return fixing_amount(
            self.notional, self.rate, forward, in_base=self.settles_in == self.base
        )


def fixing_amount(notional: Decimal, rate: Decimal, fixing: Decimal, *, in_base: bool) -> Decimal:
    """What a non-deliverable forward pays when fixed at ``fixing``, unrounded (ADR-0067).

    ``notional x (fixing - rate)`` of the quote currency; paid in the base, that
    divided by the fixing. The one formula a fixing books and a mark values by.
    """

    ctx = ACCOUNTING_CONTEXT
    difference = ctx.multiply(notional, ctx.subtract(fixing, rate))
    return ctx.divide(difference, fixing) if in_base else difference


@dataclass(frozen=True, slots=True)
class ForwardMark:
    """One unsettled forward's value at an instant, and every input to it (v4.4, ADR-0084).

    Attributes:
        transaction_id: The deal's ledger entry: a deliverable's base leg.
        asset_id: The pair it was dealt in.
        forward: The forward rate it was valued at.
        discount: The discount factor applied; ``None`` when the policy states
            that nothing is discounted.
        currency: What ``value`` is in.
        value: What the deal is worth, rounded to ``currency``'s minor unit.
        added: What valuing it added to the account's equity, in the
            valuation's currency. For a non-deliverable forward that is its
            value converted. A deliverable one's two amounts are already in the
            account's cash at spot, so it is its value less those.
    """

    transaction_id: str
    asset_id: str
    forward: ForwardRate
    discount: Decimal | None
    currency: str
    value: Decimal
    added: Decimal
