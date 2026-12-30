"""How often a rate compounds, which is part of the rate.

"5%" is not a number until the compounding is stated. Over one year, 5%
compounded annually grows 1.0500, semi-annually 1.050625, monthly 1.051162 and
continuously 1.051271. Those differ by more than a basis point at the short end
and by a great deal more over a decade, and nothing in the figure ``0.05``
distinguishes them.

So :class:`Compounding` is required wherever a rate becomes a discount factor,
and there is no default. It is the same position
:class:`alphalab.data.assets.RateSpec` already takes on ``day_count`` and
``quoted_in_percent``: the convention travels with the rate or the rate means
nothing.

One enum, two uses
------------------

A conventional bond's yield compounds at its coupon frequency -- a semi-annual
bond quotes a semi-annual yield -- so :class:`alphalab.macro.bond.Bond` uses
this enum for both facts rather than carrying two that must agree.
:attr:`Compounding.CONTINUOUS`, :attr:`Compounding.SIMPLE` and
:attr:`Compounding.DAILY` are the members a coupon schedule cannot take, and
``Bond`` refuses each explicitly rather than silently reading it as something
else.

Where the year is counted another way
-------------------------------------

How often a rate compounds and how a year is counted are two statements. Brazil's
interbank deposit rate grows as ``(1 + rate) ** (n / 252)`` over ``n`` business
days: it is :attr:`Compounding.ANNUAL`, and its year is counted by
:attr:`~alphalab.conventions.daycount.DayCount.BUSINESS_252`.
"""

from __future__ import annotations

import math
from enum import Enum, auto

from alphalab.conventions.exceptions import ConventionInputError

__all__ = ["Compounding", "compound_factor", "discount_factor"]


class Compounding(Enum):
    """How often interest is added to principal."""

    ANNUAL = auto()
    SEMI_ANNUAL = auto()
    QUARTERLY = auto()
    MONTHLY = auto()

    #: The limit as the period goes to zero. The convention of option pricing
    #: and of most curve mathematics, and not a coupon schedule.
    CONTINUOUS = auto()

    #: Interest on the principal alone (v4.5): ``1 + rate x years``. What a
    #: deposit, an overnight loan and a bill's money-market yield are quoted at.
    SIMPLE = auto()

    #: A 365th of the rate added each day, and earning from the next (v4.5): what
    #: a deposit account compounded daily pays.
    DAILY = auto()

    @property
    def periods_per_year(self) -> int | None:
        """Compounding periods a year, or ``None`` for continuous and for simple.

        ``None`` rather than a large number: continuous compounding is a limit
        and has no period count, and any integer stood in for it would be an
        approximation presented as the convention. Simple interest never
        compounds.
        """

        return {
            Compounding.ANNUAL: 1,
            Compounding.SEMI_ANNUAL: 2,
            Compounding.QUARTERLY: 4,
            Compounding.MONTHLY: 12,
            Compounding.DAILY: 365,
        }.get(self)

    @property
    def is_periodic(self) -> bool:
        """Whether this compounding has a finite period count."""

        return self.periods_per_year is not None


def compound_factor(rate: float, years: float, compounding: Compounding) -> float:
    """What one unit grows to over ``years`` at ``rate``, under ``compounding``.

    Raises:
        ConventionInputError: If ``years`` is negative, or the rate makes the
            per-period growth factor non-positive -- at which point a power of
            it is not a real number and the result would be either a complex
            value or a silent ``nan``. Under simple interest the period is the
            whole of ``years``, and the factor is what is left of the principal.
    """

    if years < 0.0:
        raise ConventionInputError(
            f"years is {years}; growing over a negative period is discounting, which "
            ":func:`discount_factor` does and says so."
        )
    if compounding is Compounding.CONTINUOUS:
        return math.exp(rate * years)
    if compounding is Compounding.SIMPLE:
        grown = 1.0 + rate * years
        if grown <= 0.0:
            raise ConventionInputError(
                f"A simple rate of {rate} over {years} years leaves {grown} of each unit: nothing "
                "is lent at a rate that takes the principal whole."
            )
        return grown
    periods = compounding.periods_per_year
    assert periods is not None  # CONTINUOUS and SIMPLE are handled above
    base = 1.0 + rate / periods
    if base <= 0.0:
        raise ConventionInputError(
            f"A rate of {rate} compounded {periods} times a year gives a per-period factor "
            f"of {base}, which has no real power. The rate is below -{periods * 100}%."
        )
    return float(base ** (periods * years))


def discount_factor(rate: float, years: float, compounding: Compounding) -> float:
    """What one unit received in ``years`` is worth now.

    The reciprocal of :func:`compound_factor`, and separate from it so that a
    caller reads which direction they asked for rather than inferring it from a
    sign.
    """

    return 1.0 / compound_factor(rate, years, compounding)
