"""How a document rounds a figure: its decimal places, and where a tie goes (v4.4, ADR-0090).

A note that rounds its compounded rate "to the nearest one hundred-thousandth of
a percentage point, with 0.000005 being rounded upwards" states both. The places
are the rate's as a fraction, as every rate in AlphaLab is: a hundred-thousandth
of a percentage point is the seventh, 0.0531234 for 5.31234%. An inflation-linked
bond rounds its reference index and its index ratio by the same two (ADR-0091).

What a tie does is stated because documents do not agree about a negative one.
Upwards is towards zero for a rate below it, and a document that means away from
zero pays another coupon.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation
from enum import Enum
from typing import Final

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.conventions.exceptions import ConventionInputError

__all__ = ["MAX_ROUNDING_PLACES", "DecimalRounding", "Ties"]

#: The most places a figure is rounded to: far finer than any document states.
MAX_ROUNDING_PLACES: Final = 20


class Ties(Enum):
    """Where a value exactly half-way between two of a rounding's steps goes."""

    #: To the greater of the two: 0.5 to 1, and -0.5 to 0.
    UP = "up"
    #: To the one further from zero: 0.5 to 1, and -0.5 to -1.
    AWAY_FROM_ZERO = "away_from_zero"
    #: To the one whose last digit is even: 0.5 to 0, and 1.5 to 2.
    EVEN = "even"


@dataclass(frozen=True, slots=True)
class DecimalRounding:
    """A decimal figure rounded to its nearest step.

    Attributes:
        places: Decimal places: of a rate, as a fraction, 7 is a
            hundred-thousandth of a percentage point.
        ties: Where a figure half-way between two steps goes.

    Raises:
        ConventionInputError: If ``places`` is not a whole number from 0 to
            :data:`MAX_ROUNDING_PLACES`, or ``ties`` is not a :class:`Ties`.
    """

    places: int
    ties: Ties

    def __post_init__(self) -> None:
        places = self.places
        if (
            isinstance(places, bool)
            or not isinstance(places, int)
            or not 0 <= places <= MAX_ROUNDING_PLACES
        ):
            raise ConventionInputError(
                "A figure is rounded to a whole number of decimal places from 0 to "
                f"{MAX_ROUNDING_PLACES}, got {places!r}."
            )
        if not isinstance(self.ties, Ties):
            raise ConventionInputError(
                f"A rounding states where a tie goes, as Ties, got {self.ties!r}: documents do "
                "not agree, so none is assumed."
            )

    def round(self, value: Decimal) -> Decimal:
        """``value`` at its nearest step, the same on every host.

        Raises:
            ConventionInputError: If ``value`` is not a finite Decimal, or has
                too many digits before its point to be kept to these places.
        """

        if not isinstance(value, Decimal) or not value.is_finite():
            raise ConventionInputError(f"A finite Decimal is rounded, got {value!r}.")
        if self.ties is Ties.EVEN:
            way = ROUND_HALF_EVEN
        elif self.ties is Ties.AWAY_FROM_ZERO or value >= 0:
            way = ROUND_HALF_UP  # decimal's name for away from zero
        else:
            way = ROUND_HALF_DOWN
        step = Decimal(1).scaleb(-self.places)
        try:
            rounded = value.quantize(step, rounding=way, context=ACCOUNTING_CONTEXT)
        except InvalidOperation as exc:
            raise ConventionInputError(
                f"{value} to {self.places} places needs more than {ACCOUNTING_CONTEXT.prec} digits."
            ) from exc
        # A small negative figure rounds to nothing, not to a negative nothing.
        return ACCOUNTING_CONTEXT.add(rounded, Decimal(0))
