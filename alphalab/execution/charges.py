"""What an order is charged, as a market and a broker state it (v4.5, ADR-0103).

The fee models of :mod:`alphalab.execution.costs` charge each fill by itself. Most real
charges are not stated so. A broker's commission has a minimum for the *order*, which a
model of one fill takes again at every fill. A tax changed its rate on a date. One market
rounds its stamp duty up to the dollar, another a tax to the nearest rupee. And a goods and
services tax is a fraction of other charges, not of the trade.

A :class:`Charge` states one of them: what it is a fraction of, its rates and from when, the
sides it falls on, the least and the most it takes of an order, and its rounding. A
:class:`ChargeSchedule` is all of a market's or a broker's, by name, and serves as the
commission, the fee and the tax model of an
:class:`~alphalab.execution.costs.ExecutionCostModel` at once::

    from alphalab.conventions import RoundingDirection, Ties

    hong_kong = ChargeSchedule(
        (
            Charge(
                "stamp duty",
                ChargeBasis.VALUE,
                (ChargeRate(Decimal("0.001")),),
                BOTH_SIDES,
                role=ChargeRole.TAX,
                rounding=ChargeRounding(Decimal(1), RoundingDirection.UP),
            ),
            Charge(
                "trading fee",
                ChargeBasis.VALUE,
                (ChargeRate(Decimal("0.0000565")),),
                BOTH_SIDES,
                rounding=ChargeRounding(Decimal("0.01"), RoundingDirection.NEAREST, Ties.UP),
            ),
        )
    )
    costs = hong_kong.costs(spread=..., slippage=..., impact=...)

The order is what is charged
----------------------------

A charge is worked out on what the order has come to. A fill pays what it adds: the charge
on the order with it, less the charge on the order before it. So a minimum is taken once,
a cap once, a flat charge once, and a rounded charge is rounded once on the whole order,
whether it filled at a stroke or in fifty parts. One that is a plain fraction, with nothing
taken once, is the same either way and is worked out on the fill alone.

What nothing here can know is what an account has done outside the order: a rate that falls
with the month's volume, or a tax rounded on a day's total. State the rate that applied.

The rates are those of the fill's instant. An order still working when a rate changes pays
the new one on what it fills from then.

No rate, date or rounding has a default. Each is a market's or a broker's, and one that is
left out is refused or, where leaving it out says something, says it: no ``effective_at`` is a
rate in force before any run, and no ``rounding`` is a charge exact until it is money, which
is once for each fill.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import (
    ROUND_CEILING,
    ROUND_FLOOR,
    ROUND_HALF_DOWN,
    ROUND_HALF_EVEN,
    ROUND_HALF_UP,
    Decimal,
)
from enum import Enum
from itertools import pairwise
from types import MappingProxyType
from typing import Final

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.conventions.rounding import Ties
from alphalab.conventions.tick import RoundingDirection
from alphalab.core.enums import Side
from alphalab.execution.costs import (
    CostContext,
    ExecutionCostModel,
    ImpactModel,
    SpreadModel,
)
from alphalab.execution.exceptions import ExecutionValidationError
from alphalab.execution.slippage import SlippageModel

__all__ = [
    "BOTH_SIDES",
    "Charge",
    "ChargeBasis",
    "ChargeRate",
    "ChargeRole",
    "ChargeRounding",
    "ChargeSchedule",
]

_ZERO = Decimal("0")

#: A charge that falls on a purchase and on a sale alike.
BOTH_SIDES: Final = frozenset({Side.BUY, Side.SELL})


class ChargeBasis(Enum):
    """What a charge's rate is taken on."""

    #: A fraction of what was traded is worth, a contract's multiplier in it.
    VALUE = "value"
    #: An amount for every unit traded: a share, a contract.
    UNIT = "unit"
    #: An amount for the order.
    ORDER = "order"
    #: A fraction of other charges of the same schedule: a goods and services tax.
    CHARGES = "charges"


class ChargeRole(Enum):
    """Which of an itemization's three cash costs a charge is counted in."""

    COMMISSION = "commission"
    FEE = "fee"
    TAX = "tax"


def _amount(value: object, what: str, *, negative: bool = False) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ExecutionValidationError(f"{what} is a finite Decimal, got {value!r}.")
    if value < _ZERO and not negative:
        raise ExecutionValidationError(f"{what} is {value}; it is not negative.")
    return value


@dataclass(frozen=True, slots=True)
class ChargeRate:
    """A rate, from when it applies and to how much of an order.

    Attributes:
        rate: A fraction for :attr:`ChargeBasis.VALUE` and :attr:`ChargeBasis.CHARGES` --
            ``Decimal("0.001")`` is a tenth of one percent -- and money for the other two.
            Negative only for a rebate, which is a commission.
        effective_at: The instant it takes effect, in Unix seconds, or ``None`` for one in
            force before any run.
        above: What the order must have come to for it to apply: its value, or its units
            for a charge by the unit. Zero for the first.
    """

    rate: Decimal
    effective_at: float | None = None
    above: Decimal = _ZERO

    def __post_init__(self) -> None:
        _amount(self.rate, "A charge's rate", negative=True)
        _amount(self.above, "What a rate applies above")
        at = self.effective_at
        if at is not None and (
            isinstance(at, bool) or not isinstance(at, int | float) or not math.isfinite(at)
        ):
            raise ExecutionValidationError(
                f"A rate takes effect at an instant in Unix seconds, got {at!r}."
            )


@dataclass(frozen=True, slots=True)
class ChargeRounding:
    """How a charge on an order is rounded, before it is money.

    Attributes:
        step: What it is rounded to a multiple of: ``Decimal(1)`` for a dollar.
        direction: Up, down, or to the nearest.
        ties: Where a charge half-way between two steps goes. Stated with
            :attr:`~alphalab.conventions.tick.RoundingDirection.NEAREST` and only with it.
    """

    step: Decimal
    direction: RoundingDirection
    ties: Ties | None = None

    def __post_init__(self) -> None:
        if _amount(self.step, "A rounding step") == _ZERO:
            raise ExecutionValidationError("A charge is rounded to a step above zero.")
        if not isinstance(self.direction, RoundingDirection):
            raise ExecutionValidationError(
                f"direction is a RoundingDirection, got {self.direction!r}."
            )
        nearest = self.direction is RoundingDirection.NEAREST
        if nearest != isinstance(self.ties, Ties):
            raise ExecutionValidationError(
                "A charge rounded to the nearest step states where a tie goes, as Ties: markets "
                "do not agree."
                if nearest
                else f"A charge rounded {self.direction.name} has no tie to settle, and states "
                f"{self.ties!r}."
            )

    def round(self, amount: Decimal) -> Decimal:
        """``amount`` at a multiple of the step."""

        if self.direction is RoundingDirection.UP:
            way = ROUND_CEILING
        elif self.direction is RoundingDirection.DOWN:
            way = ROUND_FLOOR
        elif self.ties is Ties.EVEN:
            way = ROUND_HALF_EVEN
        elif self.ties is Ties.AWAY_FROM_ZERO or amount >= _ZERO:
            way = ROUND_HALF_UP
        else:
            way = ROUND_HALF_DOWN
        steps = ACCOUNTING_CONTEXT.divide(amount, self.step).to_integral_value(rounding=way)
        return ACCOUNTING_CONTEXT.multiply(steps, self.step)


@dataclass(frozen=True, slots=True)
class Charge:
    """One charge, as its market or broker states it. See the module.

    Attributes:
        name: What it is called; an itemization is by it.
        basis: What its rates are taken on.
        rates: At least one. Those of one ``effective_at`` are one schedule, from what
            applies above zero up; each later ``effective_at`` replaces the schedule before it.
        sides: The sides it falls on. It has no default: a tax on purchases charged on sales
            too is twice itself.
        role: Whether an itemization counts it as commission, a fee or tax.
        minimum: The least an order pays, or ``None``.
        maximum: The most an order pays, or ``None``.
        maximum_fraction: The most an order pays as a fraction of its value, or ``None``. It
            and ``maximum`` hold where the minimum is above them.
        rounding: How the charge on an order is rounded, or ``None`` for exactly.
        whole: Whether the whole order is charged at the rate it has reached, and not each
            part at its own. A charge for the order always is.
        of: The charges :attr:`ChargeBasis.CHARGES` is a fraction of, by name. Each comes
            before it in the schedule.
        assets: The only instruments it falls on, by asset id, or ``None`` for every one.
        passive: ``True`` for a charge only a fill that rested pays, ``False`` for one only a
            fill that took pays, ``None`` for both.

    Raises:
        ExecutionValidationError: If any of these does not hold, or the charge could come to
            less as an order grows and is not a commission, which alone can be given back.
    """

    name: str
    basis: ChargeBasis
    rates: tuple[ChargeRate, ...]
    sides: frozenset[Side]
    role: ChargeRole = ChargeRole.FEE
    minimum: Decimal | None = None
    maximum: Decimal | None = None
    maximum_fraction: Decimal | None = None
    rounding: ChargeRounding | None = None
    whole: bool = False
    of: tuple[str, ...] = ()
    assets: frozenset[str] | None = None
    passive: bool | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ExecutionValidationError("A charge has a name: its itemization is by it.")
        named = f"The charge {self.name!r}"
        if not isinstance(self.basis, ChargeBasis) or not isinstance(self.role, ChargeRole):
            raise ExecutionValidationError(
                f"{named} states a ChargeBasis and a ChargeRole, got {self.basis!r} and "
                f"{self.role!r}."
            )
        object.__setattr__(self, "rates", tuple(self.rates))
        object.__setattr__(self, "sides", frozenset(self.sides))
        object.__setattr__(self, "of", tuple(self.of))
        if self.assets is not None:
            object.__setattr__(self, "assets", frozenset(self.assets))
        if not self.rates or not all(isinstance(r, ChargeRate) for r in self.rates):
            raise ExecutionValidationError(f"{named} states at least one ChargeRate.")
        if not self.sides or not all(isinstance(side, Side) for side in self.sides):
            raise ExecutionValidationError(
                f"{named} names no side it falls on, so it would never be taken."
            )
        for what, bound in (
            ("minimum", self.minimum),
            ("maximum", self.maximum),
            ("maximum_fraction", self.maximum_fraction),
        ):
            if bound is not None:
                _amount(bound, f"{named}'s {what}")
        if (self.basis is ChargeBasis.CHARGES) != bool(self.of):
            raise ExecutionValidationError(
                f"{named} is a fraction of other charges exactly when it names them."
            )
        self._require_schedules(named)
        if self.passive is not None and self.counts_the_order:
            raise ExecutionValidationError(
                f"{named} falls on fills that {'rested' if self.passive else 'took'} and is taken "
                "of the order as a whole: an order may do both, and what it is charged on would "
                "have two answers."
            )

    def _require_schedules(self, named: str) -> None:
        for at, bands in self._schedules():
            when = "" if at is None else f" at {at!r}"
            if bands[0].above != _ZERO:
                raise ExecutionValidationError(
                    f"{named}{when} says nothing of an order up to {bands[0].above}."
                )
            if any(later.above == earlier.above for earlier, later in pairwise(bands)):
                raise ExecutionValidationError(f"{named}{when} states two rates for one size.")
            if self.role is ChargeRole.COMMISSION:
                continue
            if any(band.rate < _ZERO for band in bands):
                raise ExecutionValidationError(
                    f"{named} is negative{when}: only a commission may be a rebate."
                )
            if self._whole and any(b.rate < a.rate for a, b in pairwise(bands)):
                raise ExecutionValidationError(
                    f"{named}{when} falls as an order grows, so an order's last fill would be "
                    "paid: only a commission is given back. State the rates of each part, or "
                    "make it one."
                )

    def _schedules(self) -> list[tuple[float | None, tuple[ChargeRate, ...]]]:
        """The rates of each instant they take effect at, in time, each from the least up."""

        by_instant: dict[float | None, list[ChargeRate]] = {}
        for rate in self.rates:
            by_instant.setdefault(rate.effective_at, []).append(rate)
        order = sorted(by_instant, key=lambda at: (at is not None, at or 0.0))
        return [(at, tuple(sorted(by_instant[at], key=lambda r: r.above))) for at in order]

    @property
    def _whole(self) -> bool:
        return self.whole or self.basis is ChargeBasis.ORDER

    @property
    def counts_the_order(self) -> bool:
        """Whether it is taken of an order as a whole, so that a fill's part needs the rest."""

        return (
            self.basis is ChargeBasis.ORDER
            or self.minimum is not None
            or self.maximum is not None
            or self.maximum_fraction is not None
            or self.rounding is not None
            or any(rate.above != _ZERO for rate in self.rates)
        )

    def bands_at(self, at: float) -> tuple[ChargeRate, ...]:
        """The rates in force at ``at``, from the least an order comes to up; none before any."""

        found: tuple[ChargeRate, ...] = ()
        for effective_at, bands in self._schedules():
            if effective_at is not None and effective_at > at:
                break
            found = bands
        return found

    def falls_on(self, context: CostContext) -> bool:
        """Whether the fill ``context`` describes is one it is taken of."""

        return (
            context.side in self.sides
            and (self.assets is None or context.asset_id in self.assets)
            and (self.passive is None or self.passive is context.passive)
        )

    def on_an_order(
        self, units: Decimal, value: Decimal, measure: Decimal, bands: tuple[ChargeRate, ...]
    ) -> Decimal:
        """What an order that filled ``units``, worth ``value``, is charged in all.

        ``measure`` is what its rates are taken on: the value, the units, or the other
        charges it is a fraction of. For a charge by the order, the value picks the rate.
        """

        if units <= _ZERO or not bands:
            return _ZERO
        ctx = ACCOUNTING_CONTEXT
        if self._whole:
            rate = next(b.rate for b in reversed(bands) if b.above < measure or not b.above)
            taken = rate if self.basis is ChargeBasis.ORDER else ctx.multiply(rate, measure)
        else:
            taken = _ZERO
            for band, following in zip(bands, (*bands[1:], None), strict=True):
                top = measure if following is None else min(measure, following.above)
                if top > band.above:
                    part = ctx.subtract(top, band.above)
                    taken = ctx.add(taken, ctx.multiply(band.rate, part))
        if self.minimum is not None:
            taken = max(taken, self.minimum)
        if self.maximum is not None:
            taken = min(taken, self.maximum)
        if self.maximum_fraction is not None:
            taken = min(taken, ctx.multiply(self.maximum_fraction, value))
        return taken if self.rounding is None else self.rounding.round(taken)


@dataclass(frozen=True, slots=True)
class ChargeSchedule:
    """Every charge of a market or a broker, each worked out on the order. See the module.

    It is a commission model, a fee model and a tax model at once, and answers as each with
    the charges of that role: :meth:`costs` puts it in all three places, and an
    :class:`~alphalab.execution.costs.ExecutionCostModel` that leaves one of its roles out is
    refused, since a charge nobody asks for would be a charge nobody pays.

    Raises:
        ExecutionValidationError: If two charges have one name, or one is a fraction of a
            charge that does not come before it, or of one it cannot be worked out from.
    """

    charges: tuple[Charge, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "charges", tuple(self.charges))
        before: dict[str, Charge] = {}
        by_fill: set[str] = set()  # charges that only some of an order's fills pay
        for charge in self.charges:
            if not isinstance(charge, Charge):
                raise ExecutionValidationError(f"A schedule holds Charges, got {charge!r}.")
            if charge.name in before:
                raise ExecutionValidationError(
                    f"Two charges are called {charge.name!r}: an itemization is by name."
                )
            for name in charge.of:
                if name not in before:
                    raise ExecutionValidationError(
                        f"The charge {charge.name!r} is a fraction of {name!r}, which does not "
                        "come before it in the schedule."
                    )
                if name in by_fill:
                    by_fill.add(charge.name)
            if charge.passive is not None:
                by_fill.add(charge.name)
            if charge.name in by_fill and charge.counts_the_order:
                raise ExecutionValidationError(
                    f"The charge {charge.name!r} is taken of the order as a whole and is a "
                    "fraction of one that falls on some of its fills and not others."
                )
            before[charge.name] = charge

    def costs(
        self, *, spread: SpreadModel, slippage: SlippageModel, impact: ImpactModel
    ) -> ExecutionCostModel:
        """The cost model that takes these charges, beside the three price concessions."""

        return ExecutionCostModel(spread, slippage, impact, self, self, self)

    def require_every_role(self, model: ExecutionCostModel) -> None:
        """Refuse a cost model that would leave some of its charges out.

        Raises:
            ExecutionValidationError: If a charge's role is another model's to answer.
        """

        asked = {
            ChargeRole.COMMISSION: model.commission_model,
            ChargeRole.FEE: model.fee_model,
            ChargeRole.TAX: model.tax_model,
        }
        for charge in self.charges:
            if asked[charge.role] != self:
                raise ExecutionValidationError(
                    f"The charge {charge.name!r} is a {charge.role.value}, and the cost model "
                    f"asks {type(asked[charge.role]).__name__} for that: it would never be taken. "
                    "Use ChargeSchedule.costs, which asks the schedule for all three."
                )

    def itemize(self, context: CostContext, cash_base: Decimal) -> Mapping[str, Decimal]:
        """What the fill ``context`` describes adds to each charge, by name, as they are listed.

        ``cash_base`` is what the fill is worth. A charge that does not fall on it adds zero.
        """

        ctx = ACCOUNTING_CONTEXT
        units, value = context.order_filled, context.order_consideration
        units_after = ctx.add(units, context.quantity)
        value_after = ctx.add(value, cash_base)
        added: dict[str, Decimal] = {}
        before: dict[str, Decimal] = {}
        after: dict[str, Decimal] = {}
        for charge in self.charges:
            name = charge.name
            if not charge.falls_on(context):
                added[name] = before[name] = after[name] = _ZERO
                continue
            bands = charge.bands_at(context.timestamp)
            if charge.basis is ChargeBasis.CHARGES:
                fill, was, now = (_sum(of[n] for n in charge.of) for of in (added, before, after))
            elif charge.basis is ChargeBasis.UNIT:
                fill, was, now = context.quantity, units, units_after
            else:
                fill, was, now = cash_base, value, value_after
            before[name] = charge.on_an_order(units, value, was, bands)
            after[name] = charge.on_an_order(units_after, value_after, now, bands)
            if charge.counts_the_order:
                added[name] = ctx.subtract(after[name], before[name])
            else:
                added[name] = ctx.multiply(bands[0].rate, fill) if bands else _ZERO
        return MappingProxyType(added)

    def _taken(self, context: CostContext, cash_base: Decimal, role: ChargeRole) -> Decimal:
        added = self.itemize(context, cash_base)
        return _sum(added[charge.name] for charge in self.charges if charge.role is role)

    def commission(self, context: CostContext, cash_base: Decimal) -> Decimal:
        """The commissions the fill pays."""

        return self._taken(context, cash_base, ChargeRole.COMMISSION)

    def fee(self, context: CostContext, cash_base: Decimal) -> Decimal:
        """The fees the fill pays."""

        return self._taken(context, cash_base, ChargeRole.FEE)

    def tax(self, context: CostContext, cash_base: Decimal) -> Decimal:
        """The taxes the fill pays."""

        return self._taken(context, cash_base, ChargeRole.TAX)

    def calculate(self, fill_quantity: Decimal, fill_price: Decimal) -> Decimal:
        """Refused: a schedule reads the whole fill (:meth:`commission`).

        Raises:
            ExecutionValidationError: Always.
        """

        raise ExecutionValidationError(
            "A ChargeSchedule is worked out on the order, its instrument and its instant; a "
            "quantity and a price do not say which. Ask an ExecutionCostModel for a quote."
        )


def _sum(amounts: Iterable[Decimal]) -> Decimal:
    total = _ZERO
    for amount in amounts:
        total = ACCOUNTING_CONTEXT.add(total, amount)
    return total
