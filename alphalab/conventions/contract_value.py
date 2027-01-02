"""How a contract's price becomes its value, where that is no multiple of the price (v4.5).

Most contracts are worth their price times a constant, and
:class:`~alphalab.conventions.economics.InstrumentEconomics` states that constant. Two
kinds that trade in size are not:

* **A contract quoted as a yield.** Australia and New Zealand quote rate futures as 100
  less a yearly yield, and value them as the bond or the bill the yield discounts. A tick
  is worth more the lower the yield: on the ten-year bond, 98.50 dollars at 97.00 and 61.90
  at 92.00. No constant is right at both.
* **A contract settled in the coin it is on.** An inverse future or perpetual is a fixed
  sum of dollars paid in the coin, so a long gains the difference of two reciprocals.

Until v4.5 both were booked at a constant, which is right at one price and wrong at every
other.

Two questions, and why they are two
------------------------------------
A :class:`ContractValue` answers what one contract is **worth** at a price, whose change is
what its holder gains, and how **large** it is, which exposure, margin and costs are
fractions of. For a bond quoted by its yield they are one figure. For an inverse contract
they are not: a long's holding shrinks in coins as the price rises, and the long gains. Its
worth is therefore the negative of its size, and only differences of it mean anything.

Both are per contract and in the currency it settles in. Each is computed as its rule says
to, rounding included: a clearing house that rounds a discount factor to eight places before
using it publishes the figure that comes of that, and a variation margin is the difference of
two such figures.

A contract may also be worth something this module does not know. Any object with ``worth``
and ``size`` serves a run. One of the caller's own is written as its type and its own
:func:`~alphalab.common.description.describe`, and read back as a :class:`SuppliedContractValue`,
which is worth nothing until whoever restores the run supplies the object again (ADR-0129).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Final, Protocol, runtime_checkable

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.description import describe, type_named
from alphalab.conventions.exceptions import ConventionInputError, ConventionViolationError
from alphalab.conventions.rounding import DecimalRounding, Ties

__all__ = [
    "ContractValue",
    "InverseValue",
    "SuppliedContractValue",
    "YieldQuotedBill",
    "YieldQuotedBond",
    "contract_value_from_primitives",
    "contract_value_to_primitives",
]

_ONE: Final = Decimal(1)
_HUNDRED: Final = Decimal(100)
_CTX: Final = ACCOUNTING_CONTEXT


@runtime_checkable
class ContractValue(Protocol):
    """What one contract is worth at a price, and how large it is. See the module."""

    def worth(self, price: Decimal) -> Decimal:
        """What one contract is worth at ``price``: a holder gains the change of this."""
        ...

    def size(self, price: Decimal) -> Decimal:
        """How large one contract is at ``price``: positive, whatever its worth."""
        ...


def _positive(value: object, what: str) -> None:
    if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
        raise ConventionInputError(f"{what} is a positive finite Decimal, got {value!r}.")


def _count(value: object, what: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ConventionInputError(f"{what} is a positive whole number, got {value!r}.")


def _rounding(value: object, what: str) -> None:
    if not isinstance(value, DecimalRounding):
        raise ConventionInputError(
            f"{what} is stated as a DecimalRounding, got {value!r}: clearing houses do not "
            "agree, so none is assumed."
        )


def _at(price: Decimal) -> None:
    if not isinstance(price, Decimal) or not price.is_finite():
        raise ConventionViolationError(f"A contract is valued at a finite Decimal, got {price!r}.")


@dataclass(frozen=True, slots=True)
class InverseValue:
    """A contract on a fixed sum of the quote currency, settled in the base (v4.5).

    One contract of ``face`` at a price ``P`` is ``face / P`` of the coin. A long of ``n``
    from ``P0`` to ``P1`` gains ``n * face * (1/P0 - 1/P1)``, in the coin.

    Attributes:
        face: What one contract is of, in the quote currency: 1 dollar, 10, or 100, as its
            venue states.

    Raises:
        ConventionInputError: If ``face`` is not a positive finite Decimal.
    """

    face: Decimal

    def __post_init__(self) -> None:
        _positive(self.face, "An inverse contract's face")

    def size(self, price: Decimal) -> Decimal:
        _at(price)
        if price <= 0:
            raise ConventionViolationError(
                f"An inverse contract at {price}: its size is a sum divided by the price, which "
                "must be above zero."
            )
        return _CTX.divide(self.face, price)

    def worth(self, price: Decimal) -> Decimal:
        return _CTX.minus(self.size(price))


@dataclass(frozen=True, slots=True)
class YieldQuotedBond:
    """A contract on a notional bond, quoted as 100 less its yearly yield (v4.5).

    With ``i = (100 - price) / 200`` and ``v = 1 / (1 + i)``, a contract is worth
    ``face / 100 * (c * (1 - v**n) / i + 100 * v**n)``, where ``c`` is half the coupon and
    ``n`` the half-years to maturity. At a yield of nothing the annuity is ``c * n``.

    ASX Clear rounds ``v``, ``v**n`` and the annuity's term to eight decimal places, a half
    up, and the contract to the cent; ``step`` and ``result`` state both. Its published
    examples are reproduced in ``tests/unit/conventions/test_contract_value.py``.

    Attributes:
        face: What the contract is of: 100,000 for the three and ten-year Australian bonds.
        coupon: The notional bond's yearly coupon, in percent: 6 for those.
        half_years: How many coupons it has left: 6 and 20.
        step: How the discount factor, its power and the annuity's term are rounded.
        result: How the contract's value is rounded.

    Raises:
        ConventionInputError: If a figure is not as above, or a rounding is not stated.
    """

    face: Decimal
    coupon: Decimal
    half_years: int
    step: DecimalRounding
    result: DecimalRounding

    def __post_init__(self) -> None:
        _positive(self.face, "A bond contract's face")
        if not isinstance(self.coupon, Decimal) or not self.coupon.is_finite() or self.coupon < 0:
            raise ConventionInputError(
                f"A bond contract's coupon is a non-negative finite Decimal, got {self.coupon!r}."
            )
        _count(self.half_years, "A bond contract's half-years")
        _rounding(self.step, "How a bond contract's factors are rounded")
        _rounding(self.result, "How a bond contract's value is rounded")

    def worth(self, price: Decimal) -> Decimal:
        _at(price)
        rate = _CTX.divide(_CTX.subtract(_HUNDRED, price), Decimal(200))
        growth = _CTX.add(_ONE, rate)
        if growth <= 0:
            raise ConventionViolationError(
                f"A bond quoted at {price} yields {_CTX.subtract(_HUNDRED, price)} a year, at "
                "which nothing can be discounted."
            )
        half = _CTX.divide(self.coupon, Decimal(2))
        if rate == 0:
            per_hundred = _CTX.add(_CTX.multiply(half, Decimal(self.half_years)), _HUNDRED)
        else:
            factor = self.step.round(_CTX.divide(_ONE, growth))
            final = self.step.round(_CTX.power(factor, Decimal(self.half_years)))
            paid = _CTX.multiply(half, _CTX.subtract(_ONE, final))
            annuity = self.step.round(_CTX.divide(paid, rate))
            per_hundred = _CTX.add(annuity, _CTX.multiply(_HUNDRED, final))
        return self.result.round(_CTX.multiply(_CTX.divide(self.face, _HUNDRED), per_hundred))

    def size(self, price: Decimal) -> Decimal:
        return self.worth(price)


@dataclass(frozen=True, slots=True)
class YieldQuotedBill:
    """A contract on a discount bill, quoted as 100 less its yearly yield (v4.5).

    Worth ``face * basis / (basis + (100 - price) * days / 100)``: simple interest over
    ``days`` of a year of ``basis``.

    Attributes:
        face: What the bill pays at maturity: 1,000,000.
        days: Its days to maturity: 90.
        basis: The days its yield counts in a year: 365.
        result: How the contract's value is rounded.

    Raises:
        ConventionInputError: If a figure is not as above, or the rounding is not stated.
    """

    face: Decimal
    days: int
    basis: int
    result: DecimalRounding

    def __post_init__(self) -> None:
        _positive(self.face, "A bill contract's face")
        _count(self.days, "A bill contract's days")
        _count(self.basis, "The days in a bill's year")
        _rounding(self.result, "How a bill contract's value is rounded")

    def worth(self, price: Decimal) -> Decimal:
        _at(price)
        basis = Decimal(self.basis)
        interest = _CTX.divide(
            _CTX.multiply(_CTX.subtract(_HUNDRED, price), Decimal(self.days)), _HUNDRED
        )
        divisor = _CTX.add(basis, interest)
        if divisor <= 0:
            raise ConventionViolationError(
                f"A bill quoted at {price} yields {_CTX.subtract(_HUNDRED, price)} a year, at "
                "which nothing can be discounted."
            )
        return self.result.round(_CTX.divide(_CTX.multiply(self.face, basis), divisor))

    def size(self, price: Decimal) -> Decimal:
        return self.worth(price)


# --------------------------------------------------------------------------- #
# As a payload states them
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class SuppliedContractValue:
    """A contract value of the caller's own, as a payload names it (v4.5, ADR-0129).

    It stands for the object until that is supplied again, and values nothing.

    Attributes:
        type: The object's qualified type.
        description: What it said of itself when it was written.
    """

    type: str
    description: str

    def worth(self, price: Decimal) -> Decimal:
        raise ConventionViolationError(self._missing())

    def size(self, price: Decimal) -> Decimal:
        raise ConventionViolationError(self._missing())

    def _missing(self) -> str:
        return (
            f"What the contract is worth is the caller's own {self.type}, which was not supplied "
            "again when this was restored; nothing else can value it."
        )

    def is_of(self, value: ContractValue) -> bool:
        """Whether ``value`` is the object this stands for: of its type, saying the same."""

        return type_named(value) == self.type and describe(value) == self.description


def _rounding_out(rounding: DecimalRounding) -> dict[str, Any]:
    return {"places": rounding.places, "ties": rounding.ties.value}


def contract_value_to_primitives(value: ContractValue) -> dict[str, Any]:
    """``value`` as plain primitives, amounts as text.

    One of the caller's own is written as what it is, and not as what it does (ADR-0129).
    """

    if isinstance(value, InverseValue):
        return {"kind": "inverse", "face": str(value.face)}
    if isinstance(value, YieldQuotedBond):
        return {
            "kind": "yield_quoted_bond",
            "face": str(value.face),
            "coupon": str(value.coupon),
            "half_years": value.half_years,
            "step": _rounding_out(value.step),
            "result": _rounding_out(value.result),
        }
    if isinstance(value, YieldQuotedBill):
        return {
            "kind": "yield_quoted_bill",
            "face": str(value.face),
            "days": value.days,
            "basis": value.basis,
            "result": _rounding_out(value.result),
        }
    if not isinstance(value, SuppliedContractValue):
        value = SuppliedContractValue(type_named(value), describe(value))
    return {"kind": "supplied", "type": value.type, "description": value.description}


def _read(payload: Mapping[str, Any], where: str, fields: frozenset[str]) -> None:
    if set(payload) != fields:
        held = ", ".join(sorted(map(str, payload)))
        raise ConventionInputError(f"{where} holds {', '.join(sorted(fields))}, got {held}.")


def _amount(value: Any, where: str) -> Decimal:
    if not isinstance(value, str):
        raise ConventionInputError(f"{where} is a decimal written as text, got {value!r}.")
    try:
        return Decimal(value)
    except InvalidOperation as exc:
        raise ConventionInputError(f"{where} is not a decimal: {value!r}.") from exc


def _rounding_in(value: Any, where: str) -> DecimalRounding:
    if not isinstance(value, Mapping):
        raise ConventionInputError(f"{where} is a mapping, got {value!r}.")
    _read(value, where, frozenset({"places", "ties"}))
    try:
        ties = Ties(value["ties"])
    except ValueError as exc:
        raise ConventionInputError(f"{where}.ties {value['ties']!r} is not one.") from exc
    return DecimalRounding(value["places"], ties)


def contract_value_from_primitives(value: Any, where: str = "value") -> ContractValue:
    """Read what :func:`contract_value_to_primitives` wrote.

    One of the caller's own is read as the :class:`SuppliedContractValue` that stands for it.

    Raises:
        ConventionInputError: If it is of no kind this build reads, or a field is missing,
            unknown or malformed.
    """

    if not isinstance(value, Mapping):
        raise ConventionInputError(f"{where} is a mapping, got {type(value).__name__}.")
    kind = value.get("kind")
    if kind == "inverse":
        _read(value, where, frozenset({"kind", "face"}))
        return InverseValue(_amount(value["face"], f"{where}.face"))
    if kind == "yield_quoted_bond":
        _read(
            value,
            where,
            frozenset({"kind", "face", "coupon", "half_years", "step", "result"}),
        )
        return YieldQuotedBond(
            face=_amount(value["face"], f"{where}.face"),
            coupon=_amount(value["coupon"], f"{where}.coupon"),
            half_years=value["half_years"],
            step=_rounding_in(value["step"], f"{where}.step"),
            result=_rounding_in(value["result"], f"{where}.result"),
        )
    if kind == "yield_quoted_bill":
        _read(value, where, frozenset({"kind", "face", "days", "basis", "result"}))
        return YieldQuotedBill(
            face=_amount(value["face"], f"{where}.face"),
            days=value["days"],
            basis=value["basis"],
            result=_rounding_in(value["result"], f"{where}.result"),
        )
    if kind == "supplied":
        _read(value, where, frozenset({"kind", "type", "description"}))
        named = value["type"], value["description"]
        if not all(isinstance(each, str) and each for each in named):
            raise ConventionInputError(f"{where} names its type and what it said, got {named!r}.")
        return SuppliedContractValue(*named)
    raise ConventionInputError(f"{where}.kind {kind!r} is not a contract value this build reads.")
