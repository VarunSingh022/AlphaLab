"""What a holder may turn an instrument into, when it chooses (v4.5, ADR-0111).

A convertible bond becomes its shares, a depositary receipt the share it stands for, and a unit
of an exchange-traded fund the basket it is a claim on. An issuer's exchange happens to every
holder on a day it names, and is stated on the run's schedule. This is the holder's own right:
it asks, with :attr:`~alphalab.strategy.events.IntentKind.CONVERT`, and the run does it by the
terms the record states here.

Some go both ways. A share deposited is a receipt issued, and a basket delivered is a unit
created. An arbitrage between the two is closed by whichever way the difference runs.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from alphalab.common.instant import kept_instant, stated_instant
from alphalab.conventions.exceptions import ConventionInputError
from alphalab.conventions.settlement import SettlementBasis, SettlementRule
from alphalab.instrument.exceptions import InstrumentInputError

__all__ = [
    "ConversionComponent",
    "ConversionTerms",
    "conversion_from_primitives",
    "conversion_to_primitives",
]

_ZERO = Decimal("0")


def _require_amount(value: Any, what: str, *, positive: bool = False) -> None:
    if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
        raise InstrumentInputError(f"{what} is a finite Decimal, zero at least, got {value!r}.")
    if positive and value == 0:
        raise InstrumentInputError(f"{what} is more than nothing, got {value}.")


@dataclass(frozen=True, slots=True)
class ConversionComponent:
    """One instrument a unit is converted into, and how much of it.

    Attributes:
        asset_id: The instrument.
        units: Its units for each unit converted, above zero.
    """

    asset_id: str
    units: Decimal

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not self.asset_id:
            raise InstrumentInputError(
                f"A conversion's component names its instrument, got {self.asset_id!r}."
            )
        _require_amount(self.units, "A component's units", positive=True)


@dataclass(frozen=True, slots=True)
class ConversionTerms:
    """The terms a holder converts an instrument on.

    Attributes:
        components: What each unit becomes, each instrument once.
        cash_per_unit: The cash paid with them for each unit, in :attr:`cash_currency`: a
            fund's cash component, a bond's accrued interest. Whoever makes a unit pays it.
        cash_currency: The currency of the cash and of the fees; ``None`` is the instrument's.
        fee_per_unit: What the converter is charged for each unit, either way.
        fee: What it is charged for each conversion, however large.
        multiple: How many units are converted at a time: a fund's creation unit, a bond's
            denomination.
        opens: The first instant it may be converted at, or ``None``: at any.
        closes: The last, or ``None``.
        settles: When what is received arrives, counted by the instrument's venue's calendar,
            or ``None``: at once.
        both_ways: Whether units may be made of the components too.
        paid_per_unit: What the holder pays for each unit to turn it, in :attr:`cash_currency`:
            the subscription price of a right, the strike of a warrant. It is no fee: what is
            received cost it, beside what the unit did.

    Raises:
        InstrumentInputError: If it has no component or one twice, an amount is negative or not
            finite, the multiple is not above zero, it closes before it opens, or a price is
            paid for a unit that also brings cash or may be made.
    """

    components: tuple[ConversionComponent, ...]
    cash_per_unit: Decimal = _ZERO
    cash_currency: str | None = None
    fee_per_unit: Decimal = _ZERO
    fee: Decimal = _ZERO
    multiple: Decimal = Decimal("1")
    opens: float | None = None
    closes: float | None = None
    settles: SettlementRule | None = None
    both_ways: bool = False
    paid_per_unit: Decimal = _ZERO

    def __post_init__(self) -> None:
        components = tuple(self.components)
        object.__setattr__(self, "components", components)
        if not components or not all(isinstance(c, ConversionComponent) for c in components):
            raise InstrumentInputError(
                f"A conversion is into one ConversionComponent at least, got {components!r}."
            )
        if len({component.asset_id for component in components}) != len(components):
            raise InstrumentInputError("A conversion names each of its components once.")
        _require_amount(self.cash_per_unit, "A conversion's cash per unit")
        _require_amount(self.fee_per_unit, "A conversion's fee per unit")
        _require_amount(self.fee, "A conversion's fee")
        _require_amount(self.multiple, "A conversion's multiple", positive=True)
        if self.cash_currency is not None and (
            not isinstance(self.cash_currency, str) or not self.cash_currency.strip()
        ):
            raise InstrumentInputError(
                f"A conversion's cash currency is named, got {self.cash_currency!r}."
            )
        for name in ("opens", "closes"):
            at = getattr(self, name)
            if at is None:
                continue
            if isinstance(at, bool) or not isinstance(at, int | float) or not math.isfinite(at):
                raise InstrumentInputError(f"{name} is an instant in Unix seconds, got {at!r}.")
            object.__setattr__(self, name, kept_instant(at))
        if self.opens is not None and self.closes is not None and self.closes < self.opens:
            raise InstrumentInputError(
                f"A conversion closes at {self.closes!r}, before it opens at {self.opens!r}."
            )
        if self.settles is not None and not isinstance(self.settles, SettlementRule):
            raise InstrumentInputError(
                f"settles is a SettlementRule or None, got {self.settles!r}."
            )
        if not isinstance(self.both_ways, bool):
            raise InstrumentInputError(f"both_ways is True or False, got {self.both_ways!r}.")
        _require_amount(self.paid_per_unit, "What a conversion costs per unit")
        if self.paid_per_unit and (self.cash_per_unit or self.both_ways):
            raise InstrumentInputError(
                "A unit its holder pays to turn brings no cash with it, and is not made of what "
                "it becomes: state its price less the cash, and one way."
            )

    def open_at(self, at: float) -> bool:
        """Whether an instrument may be converted at ``at``."""

        return (self.opens is None or self.opens <= at) and (
            self.closes is None or at <= self.closes
        )


def conversion_to_primitives(terms: ConversionTerms | None) -> dict[str, Any] | None:
    """The terms as plain primitives: amounts as text, a rule by its basis and its days."""

    if terms is None:
        return None
    rule = terms.settles
    return {
        "components": [
            {"asset_id": component.asset_id, "units": str(component.units)}
            for component in terms.components
        ],
        "cash_per_unit": str(terms.cash_per_unit),
        "cash_currency": terms.cash_currency,
        "fee_per_unit": str(terms.fee_per_unit),
        "fee": str(terms.fee),
        "multiple": str(terms.multiple),
        "opens": terms.opens,
        "closes": terms.closes,
        "settles": None
        if rule is None
        else {"basis": rule.basis.name, "offset_days": rule.offset_days},
        "both_ways": terms.both_ways,
        "paid_per_unit": str(terms.paid_per_unit),
    }


def conversion_from_primitives(value: Any, where: str = "conversion") -> ConversionTerms | None:
    """Read terms :func:`conversion_to_primitives` wrote.

    Raises:
        InstrumentInputError: If the value is not that shape or does not validate.
    """

    if value is None:
        return None
    try:
        rule: Mapping[str, Any] | None = value["settles"]
        return ConversionTerms(
            tuple(
                ConversionComponent(each["asset_id"], Decimal(each["units"]))
                for each in value["components"]
            ),
            Decimal(value["cash_per_unit"]),
            value["cash_currency"],
            Decimal(value["fee_per_unit"]),
            Decimal(value["fee"]),
            Decimal(value["multiple"]),
            stated_instant(value["opens"]),
            stated_instant(value["closes"]),
            None
            if rule is None
            else SettlementRule(SettlementBasis[rule["basis"]], rule["offset_days"]),
            value["both_ways"],
            Decimal(value["paid_per_unit"]),
        )
    except (
        ArithmeticError, AttributeError, KeyError, TypeError, ValueError, ConventionInputError
    ) as exc:  # fmt: skip
        raise InstrumentInputError(f"{where} is not a conversion's terms: {exc}.") from exc
