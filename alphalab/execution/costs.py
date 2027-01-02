"""What one fill costs, itemized, and the order the items are applied in.

Until v3.3 a simulated fill carried two cost numbers: ``slippage`` -- a per-unit
price concession -- and ``commission``. Everything else an institution pays was
either folded into one of those two or absent entirely. A backtest could not say
whether a concession came from crossing a quoted spread, from an explicit
slippage assumption, or from the size of the order itself, and it had nowhere at
all to put an exchange fee or a transaction tax.

This module is the answer, and it is deliberately *not* a second cost engine.
:class:`ExecutionCostModel` composes the models that already exist --
:class:`~alphalab.execution.slippage.SlippageModel` and
:class:`~alphalab.execution.commission.CommissionModel` -- alongside the three
roles nothing owned before (spread, fee, tax) and the one that could not be
expressed (liquidity-aware impact). :class:`~alphalab.execution.simulator.ExecutionSimulator`
routes every fill through it, including a fill configured the pre-v3.3 way, so
there is one code path rather than a legacy one and a new one.

Two settlements, and why the distinction is the whole design
-------------------------------------------------------------

Every cost here is exactly one of two kinds, named by :class:`CostSettlement`:

``PRICE_EMBEDDED``
    Spread, slippage and impact. These move the price the fill happens at. They
    are **never** charged to cash, because they are already in the cash the fill
    moved: a buy that pays a concession pays it by paying more per share.

``CASH_CHARGED``
    Commission, fees and tax. These are debited separately from the traded
    notional.

Collapsing the two would double-count, and AlphaLab's accounting identity would
be the thing that broke. :meth:`~alphalab.portfolio.engine.PortfolioEngine.apply_fill`
takes a price and *one* cash cost, which is the single cash channel invariant 3
of ``nowandfuture.md`` section 14 protects. So this module does not add a second
channel: :attr:`ExecutionCosts.price_concession` is what moves the fill price and
:attr:`ExecutionCosts.cash_charged` is what goes down that one channel, and
:func:`reconciles` is the assertion that the itemization still sums to exactly
the two figures the report carries.

Ordering is a decision, not an implementation detail
-----------------------------------------------------

Several of these costs are computed from a price, and which price changes the
answer. The order is fixed here and stated once::

    order intent
      -> latency model            when the fill is stamped
      -> reference price          what the event showed
      -> liquidity / fill policy  how much fills            (FillPolicy)
      -> spread                   per-unit concession
      -> slippage                 per-unit concession
      -> impact                   per-unit concession
      -> fill price = reference +/- (spread + slippage + impact)
      -> cash base  = |what a unit is worth at the fill price| * filled quantity
      -> commission, fee, tax     charged on that cash base
      -> execution result

The three price concessions are computed from the **reference** price and are
additive, so they do not compound and their order among themselves does not
matter. The three cash costs are computed from the **post-concession** cash base,
because that is the notional that actually changed hands -- a fee quoted as a
fraction of consideration is a fraction of what was paid, not of what was quoted.

What a unit is worth is the instrument's to say
------------------------------------------------

One unit of a share is worth its price. One of an index future is worth fifty times it, a
London share quoted in pence a hundredth of it, and an inverse contract a sum divided by it.
:attr:`CostContext.economics` says which (v4.5), and the cash base is read from it, as a
magnitude: a fee on crude oil at -37 is a fee on what was traded, not a payment to the trader.
Until v4.5 the base was the price times the quantity whatever the instrument, so a
proportional charge on a contract was wrong by its multiplier, and one at a negative price
stopped the run (V45-F01, V45-F02).

The three concessions stay per unit of *price*, as a market quotes them.
:meth:`ExecutionCostModel.in_money` puts a whole fill's costs in one currency.

Nothing here assumes a cost
---------------------------

Every role has a ``No*`` member meaning "this participant does not pay this",
and :data:`FREE` composes the six of them. That is an *absence* of cost, which is
honest, and it is the only thing this module will supply without being asked --
in the same way ``NO_RATES`` is the empty FX table rather than a default rate.
No spread, impact, fee or tax model here carries a defaulted coefficient: a rate
that decides money is named by the caller or it does not exist. See
``tests/regression/test_no_silent_financial_defaults.py``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, DivisionByZero, InvalidOperation, Overflow
from enum import Enum, auto
from typing import Protocol, runtime_checkable

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.currency_units import ISO_4217_MINOR_UNITS
from alphalab.common.evolve import slot_init
from alphalab.conventions.economics import InstrumentEconomics
from alphalab.core.enums import Side
from alphalab.execution.commission import CommissionModel, FixedCommission
from alphalab.execution.exceptions import ExecutionValidationError
from alphalab.execution.slippage import SlippageModel

#: One unit of each minor-unit count a cost was rounded to: ``Decimal(1).scaleb(-units)``.
_MINOR_UNIT: dict[int, Decimal] = {}

__all__ = [
    "CONCESSION_DIGITS",
    "FREE",
    "AuctionImpact",
    "BookImpact",
    "BookSpread",
    "ContextCommissionModel",
    "CostContext",
    "CostSettlement",
    "ExecutionCostModel",
    "ExecutionCosts",
    "FeeModel",
    "FixedHalfSpread",
    "ImpactModel",
    "LinearImpact",
    "NoFee",
    "NoImpact",
    "NoSlippage",
    "NoSpread",
    "NoTax",
    "PerTradeFee",
    "ProportionalFee",
    "ProportionalTax",
    "QuotedHalfSpread",
    "SpreadModel",
    "SquareRootImpact",
    "TaxModel",
    "itemized",
    "reconciles",
]

#: Significant digits a per-unit price concession is carried to.
#:
#: Until v3.10 every concession was rounded to four *decimal places*, so the
#: half-spread of an instrument quoted in hundredths of a cent was zero and a
#: percentage slippage on a sub-penny price vanished. A concession is now kept
#: to eighteen *significant* digits, whatever the price's magnitude: exact for
#: every terminating model (a quoted half-spread, a fixed or percentage
#: slippage), and a fixed representation for the ones that are not (a
#: square-root impact is irrational; a participation rate is a quotient).
#:
#: Why not the full 34 digits of the accounting context: the fill price is
#: ``reference + concession``, and the report's all-in cost identity
#: ``(fill_price - reference) * quantity == concession * quantity`` is only exact
#: when that sum and those products fit in the context. Eighteen digits leave
#: room for a reference price's own digits and a quantity's, so the identity
#: holds exactly rather than to within the last digit of the context. Cash costs
#: are money and are rounded once, to the fill currency's minor unit, by
#: :meth:`ExecutionCostModel.quote` through :meth:`CostContext.money`.
CONCESSION_DIGITS = 18

_CONCESSION_CONTEXT = Context(
    prec=CONCESSION_DIGITS,
    rounding=ROUND_HALF_EVEN,
    traps=[InvalidOperation, DivisionByZero, Overflow],
)

_ZERO = Decimal("0")
_ONE = Decimal("1")


def _concession(amount: Decimal) -> Decimal:
    """``amount`` carried to :data:`CONCESSION_DIGITS` significant digits."""

    return _CONCESSION_CONTEXT.plus(amount)


class CostSettlement(Enum):
    """How a cost reaches the portfolio, and therefore where it may be counted.

    The two members are exhaustive by construction: a cost that moved the price
    cannot also be charged to cash without being paid twice.
    """

    #: Moves the fill price. Already inside the traded notional.
    PRICE_EMBEDDED = auto()

    #: Debited from cash separately, alongside the traded notional.
    CASH_CHARGED = auto()


@slot_init
@dataclass(frozen=True, slots=True)
class CostContext:
    """Everything a cost model is allowed to read about one fill.

    A cost model reads this and nothing else -- no pipeline state, no portfolio,
    no registry -- which is what makes a configured cost model reproduce a run
    from its configuration alone.

    Attributes:
        asset_id: Asset being filled.
        side: Direction of the fill.
        quantity: Quantity actually filling, after the fill policy has capped
            it. A cost is charged on what executed, never on what was asked for.
        reference_price: The price the market event showed, before any
            concession. All three price concessions are computed from this.
        currency: Currency the fill settles in. Costs are expressed in it, and
            this module converts nothing -- a model handed a context in one
            currency returns a figure in that currency.
        venue: Execution venue the fill happened at.
        timestamp: Fill timestamp, after the latency model has moved it.
        bid: Best bid at the event, or ``None`` when the event carried no quote.
        ask: Best ask at the event, or ``None`` when the event carried no quote.
        available_liquidity: Quantity the venue was showing, or ``None`` when the
            event carried no size. An impact model that needs a participation
            rate refuses without it rather than inventing a denominator.
        minor_units: Decimals of ``currency``'s minor unit, which a cash cost is
            rounded to. ``None`` means ISO 4217's figure; the pipeline passes
            the account's, so a currency the account declared is honoured.
        level_price: The displayed price this fill took, when it took one of a
            book's (v4.4, ADR-0086); ``bid`` and ``ask`` are then that book's
            best. ``None`` for a fill at the event's one price.
        economics: What one unit of the asset is worth, or ``None`` for one worth its
            price (v4.5).
        order_filled: What the order had filled before this fill (v4.5).
        order_consideration: What that came to, in ``currency``. With these a charge
            stated by the order -- a minimum commission, a flat fee an order -- is taken
            once, however many fills it takes (:mod:`alphalab.execution.charges`).
        passive: Whether the fill rested and was taken, and did not take (v4.5): what a
            venue that charges the two apart asks.
    """

    asset_id: str
    side: Side
    quantity: Decimal
    reference_price: Decimal
    currency: str
    venue: str
    timestamp: float
    bid: Decimal | None = None
    ask: Decimal | None = None
    available_liquidity: Decimal | None = None
    minor_units: int | None = None
    level_price: Decimal | None = None
    economics: InstrumentEconomics | None = None
    order_filled: Decimal = _ZERO
    order_consideration: Decimal = _ZERO
    passive: bool = False

    def worth(self, price: Decimal) -> Decimal:
        """What this fill is worth at ``price``, in ``currency``: a magnitude, exact."""

        economics = self.economics
        unit = price if economics is None else economics.size(price)
        return ACCOUNTING_CONTEXT.abs(ACCOUNTING_CONTEXT.multiply(unit, self.quantity))

    def money(self, amount: Decimal) -> Decimal:
        """``amount`` rounded half-even to ``currency``'s minor unit.

        The one rounding point for a simulated fill's cash costs. A currency
        outside ISO 4217 whose units this context was not given is left exact
        rather than rounded to a unit nobody stated; the portfolio rounds it
        once, with the account's declared units, when the fill is booked.
        """

        units = self.minor_units
        if units is None:
            units = ISO_4217_MINOR_UNITS.get(self.currency)
        if units is None:
            return amount
        quantum = _MINOR_UNIT.get(units)
        if quantum is None:
            # Built once a unit and kept: the same exact value every time (v4.3,
            # WS-15, TD-140), where it was built three times a fill.
            quantum = _MINOR_UNIT[units] = Decimal(1).scaleb(-units)
        return amount.quantize(quantum, rounding=ROUND_HALF_EVEN, context=ACCOUNTING_CONTEXT)

    @property
    def participation(self) -> Decimal | None:
        """``quantity / available_liquidity``, or ``None`` when size is unknown.

        The share of the shown liquidity this fill is taking. ``None`` rather
        than a guess: an impact model that reads this refuses when it is absent.
        """

        available = self.available_liquidity
        if available is None or available <= _ZERO:
            return None
        return ACCOUNTING_CONTEXT.divide(self.quantity, available)


@slot_init
@dataclass(frozen=True, slots=True)
class ExecutionCosts:
    """One fill's costs, itemized by role and separated by settlement.

    The first three are **per unit** price concessions; the last three are cash
    amounts for the whole fill. Mixing those two scales is the mistake this
    class exists to make impossible to write by accident, which is why
    :meth:`total` requires the quantity to combine them.

    Every field but ``commission`` is non-negative: a cost is a cost. Direction
    is applied by :meth:`ExecutionCostModel.fill_price`, which adds the
    concession for a buy and subtracts it for a sell -- a negative concession
    here would mean a fill that improved on the reference price, which is price
    improvement rather than a cost and is not what this records. A negative
    ``commission`` is a rebate, a venue paying a liquidity provider in cash
    (v3.11, ledger ACC-007): real money, which a price concession is not.
    """

    spread: Decimal
    slippage: Decimal
    impact: Decimal
    commission: Decimal
    fees: Decimal
    tax: Decimal

    def __post_init__(self) -> None:
        for name in ("spread", "slippage", "impact", "fees", "tax"):
            value: Decimal = getattr(self, name)
            if value < _ZERO:
                raise ExecutionValidationError(
                    f"{name} is {value}, which is negative. ExecutionCosts records what a "
                    "fill cost; a concession that improved on the reference price is price "
                    "improvement, not a negative cost, and has no field here."
                )

    @property
    def price_concession(self) -> Decimal:
        """Per-unit total of the three ``PRICE_EMBEDDED`` costs."""

        ctx = ACCOUNTING_CONTEXT
        return ctx.add(ctx.add(self.spread, self.slippage), self.impact)

    @property
    def cash_charged(self) -> Decimal:
        """Total of the three ``CASH_CHARGED`` costs, for the whole fill."""

        ctx = ACCOUNTING_CONTEXT
        return ctx.add(ctx.add(self.commission, self.fees), self.tax)

    def total(self, quantity: Decimal, multiplier: Decimal = _ONE) -> Decimal:
        """All-in cost of a fill of ``quantity``, in the fill's currency.

        ``price_concession * quantity * multiplier + cash_charged``. The quantity is
        required rather than remembered because the concessions are per-unit: an
        ``ExecutionCosts`` describes a *rate* of concession and an *amount* of
        cash, and only the caller knows which fill it is being applied to.
        ``multiplier`` is what a unit of price is worth on one unit of the asset (v4.5):
        a concession of 0.01 on an option of 100 costs a whole unit of currency.
        """

        conceded = ACCOUNTING_CONTEXT.multiply(self.price_concession, quantity)
        if multiplier != _ONE:
            conceded = ACCOUNTING_CONTEXT.multiply(conceded, multiplier)
        return ACCOUNTING_CONTEXT.add(conceded, self.cash_charged)

    def by_settlement(self, settlement: CostSettlement) -> Mapping[str, Decimal]:
        """The components of one settlement kind, keyed by role name."""

        if settlement is CostSettlement.PRICE_EMBEDDED:
            return {"spread": self.spread, "slippage": self.slippage, "impact": self.impact}
        return {"commission": self.commission, "fees": self.fees, "tax": self.tax}


# --------------------------------------------------------------------------- #
# The four roles nothing owned before v3.3
# --------------------------------------------------------------------------- #


class SpreadModel(Protocol):
    """The per-unit concession from crossing the quoted spread.

    Separate from slippage because it is *observable*: when the event carried a
    quote, half the quoted spread is a measured fact about the venue, not an
    assumption about the participant. :class:`QuotedHalfSpread` uses that fact
    and refuses when the quote is absent; the other members are assumptions and
    say so.
    """

    def half_spread(self, context: CostContext) -> Decimal: ...


class ImpactModel(Protocol):
    """The per-unit concession caused by the order's own size.

    Distinct from :class:`~alphalab.execution.slippage.SlippageModel` by its
    inputs, not by its units: an impact model reads
    :attr:`CostContext.participation` and is therefore a function of how much of
    the available liquidity the order takes. ``SlippageModel`` sees only
    ``(quantity, price, side)`` and cannot express that -- which is also why
    :class:`~alphalab.execution.slippage.MarketImpactSlippage`, despite its name,
    stays a slippage-role model. The two are pinned apart in
    ``tests/regression/test_shared_names_stay_distinct.py``.
    """

    def impact(self, context: CostContext) -> Decimal: ...


@runtime_checkable
class ContextCommissionModel(CommissionModel, Protocol):
    """A commission model that reads the whole fill, not its quantity and price alone (v4.5).

    A model that defines :meth:`commission` is asked it wherever a fill is priced, and
    ``calculate`` nowhere there: what a contract is worth, which order the fill is of and
    when it happened are the context's to say. One that does not is asked what it always was.
    """

    def commission(self, context: CostContext, cash_base: Decimal) -> Decimal:
        """What is charged for the fill ``context`` describes, worth ``cash_base``."""
        ...


class FeeModel(Protocol):
    """A venue or broker fee, charged in cash on the consideration."""

    def fee(self, context: CostContext, cash_base: Decimal) -> Decimal: ...


class TaxModel(Protocol):
    """A transaction tax, charged in cash on the consideration.

    Taxes are side-dependent in most jurisdictions that levy them -- UK stamp
    duty falls on purchases and not on sales -- so this reads the context rather
    than only the base, which is what distinguishes it from :class:`FeeModel`.
    """

    def tax(self, context: CostContext, cash_base: Decimal) -> Decimal: ...


# --------------------------------------------------------------------------- #
# Absence
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class NoSpread:
    """This participant crosses no spread. Zero because it was asked for."""

    def half_spread(self, context: CostContext) -> Decimal:
        return _ZERO


@dataclass(frozen=True, slots=True)
class NoSlippage:
    """No explicit slippage assumption.

    Provided so a cost model can be written with all six roles named, rather
    than leaving the reader to infer that an omitted model meant zero.
    """

    def calculate(self, fill_quantity: Decimal, fill_price: Decimal, side: Side) -> Decimal:
        return _ZERO


@dataclass(frozen=True, slots=True)
class NoImpact:
    """This order is assumed too small to move the price."""

    def impact(self, context: CostContext) -> Decimal:
        return _ZERO


@dataclass(frozen=True, slots=True)
class NoFee:
    """No venue or broker fee."""

    def fee(self, context: CostContext, cash_base: Decimal) -> Decimal:
        return _ZERO


@dataclass(frozen=True, slots=True)
class NoTax:
    """No transaction tax."""

    def tax(self, context: CostContext, cash_base: Decimal) -> Decimal:
        return _ZERO


# --------------------------------------------------------------------------- #
# Spread
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class QuotedHalfSpread:
    """Half the spread the event actually quoted.

    The only cost model in this module that reports a *measurement* rather than
    an assumption. It needs both sides of the quote and refuses without them:
    a run whose feed carries no sizes or no quotes has not observed a spread,
    and substituting one would put an invented number where the absence of a
    measurement belongs.

    Raises:
        ExecutionValidationError: If either side of the quote is missing, or if
            the quote is crossed (``bid > ask``), which is not a spread.
    """

    def half_spread(self, context: CostContext) -> Decimal:
        bid, ask = context.bid, context.ask
        if bid is None or ask is None:
            missing = "bid" if bid is None else "ask"
            raise ExecutionValidationError(
                f"QuotedHalfSpread needs both sides of the quote and {missing} is absent "
                f"for {context.asset_id} at {context.timestamp}. The event quoted no "
                "spread, so none was observed; use FixedHalfSpread to state an assumed "
                "one, or NoSpread to charge none."
            )
        if bid > ask:
            raise ExecutionValidationError(
                f"Crossed quote for {context.asset_id}: bid {bid} is above ask {ask}. "
                "Half of a negative spread is not a cost."
            )
        return ACCOUNTING_CONTEXT.divide(ACCOUNTING_CONTEXT.subtract(ask, bid), Decimal("2"))


@dataclass(frozen=True, slots=True)
class FixedHalfSpread:
    """An assumed half-spread, in price units per share.

    Stated by the caller, which is the point: it is an assumption, and naming it
    in the configuration is what makes it visible in the run that used it.
    """

    amount: Decimal

    def __post_init__(self) -> None:
        if self.amount < _ZERO:
            raise ExecutionValidationError(
                f"FixedHalfSpread amount is {self.amount}; a half-spread is not negative."
            )

    def half_spread(self, context: CostContext) -> Decimal:
        return self.amount


# --------------------------------------------------------------------------- #
# Impact
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class LinearImpact:
    """Concession proportional to participation: ``coefficient * p * price``.

    ``p`` is :attr:`CostContext.participation` -- the share of shown liquidity
    the fill takes. Linear impact is the simplest form that responds to
    liquidity at all, and it is offered alongside :class:`SquareRootImpact`
    rather than instead of it because the two disagree materially at small
    participation and the literature does not settle which is right for a given
    venue. Choosing is the caller's.

    Raises:
        ExecutionValidationError: At construction if ``coefficient`` is
            negative; at call time if the event showed no liquidity, because a
            participation rate has no denominator then.
    """

    coefficient: Decimal

    def __post_init__(self) -> None:
        if self.coefficient < _ZERO:
            raise ExecutionValidationError(
                f"LinearImpact coefficient is {self.coefficient}; impact is not negative."
            )

    def impact(self, context: CostContext) -> Decimal:
        participation = _require_participation(context, "LinearImpact")
        ctx = ACCOUNTING_CONTEXT
        return ctx.multiply(ctx.multiply(self.coefficient, participation), context.reference_price)


@dataclass(frozen=True, slots=True)
class SquareRootImpact:
    """Concession proportional to ``sqrt(participation)``: the square-root law.

    ``coefficient * sqrt(p) * price``. The square root is taken on
    :class:`~decimal.Decimal` rather than through :mod:`math`, so the result is
    exact to the working precision and identical on every platform -- a float
    ``sqrt`` would make a backtest's costs depend on the machine it ran on.

    Raises:
        ExecutionValidationError: At construction if ``coefficient`` is
            negative; at call time if the event showed no liquidity.
    """

    coefficient: Decimal

    def __post_init__(self) -> None:
        if self.coefficient < _ZERO:
            raise ExecutionValidationError(
                f"SquareRootImpact coefficient is {self.coefficient}; impact is not negative."
            )

    def impact(self, context: CostContext) -> Decimal:
        participation = _require_participation(context, "SquareRootImpact")
        ctx = ACCOUNTING_CONTEXT
        return ctx.multiply(
            ctx.multiply(self.coefficient, participation.sqrt(ctx)), context.reference_price
        )


@dataclass(frozen=True, slots=True)
class AuctionImpact:
    """What an order's size costs in trading, and what it costs in an auction (v4.5, ADR-0120).

    An order for the opening or the closing auction trades at the auction's price, and crosses no
    spread. It is still a part of the auction, and a large one moves it. A run whose impact model
    is any other charges such an order nothing for its size, as every run did before v4.5.

    Attributes:
        trading: What an order that takes the market pays.
        auction: What one that trades in an opening or closing auction does, by its part of the
            bar's volume: a daily bar shows the day's, and not the auction's alone, so its
            coefficient is stated for that.
    """

    trading: ImpactModel
    auction: ImpactModel

    def __post_init__(self) -> None:
        if isinstance(self.trading, AuctionImpact) or isinstance(self.auction, AuctionImpact):
            raise ExecutionValidationError(
                "An AuctionImpact is made of two impact models that say nothing of auctions."
            )

    def impact(self, context: CostContext) -> Decimal:
        return self.trading.impact(context)


@dataclass(frozen=True, slots=True)
class BookSpread:
    """The spread a fill that took a displayed price crossed: measured, not modelled (ADR-0086).

    From the reference price to the best price displayed on the side the fill
    took -- half the book's spread when the reference is its midpoint. What the
    fill paid beyond that best price is :class:`BookImpact`'s.
    """

    def half_spread(self, context: CostContext) -> Decimal:
        _, best = _taken_price(context, "BookSpread")
        return ACCOUNTING_CONTEXT.subtract(best, context.reference_price).copy_abs()


@dataclass(frozen=True, slots=True)
class BookImpact:
    """What a fill paid beyond the best displayed price, for taking the next (ADR-0086).

    From the best price the book displayed on the side the fill took to the price
    it took: nothing for the part of an order the best price filled, and the
    distance walked for each price after it.
    """

    def impact(self, context: CostContext) -> Decimal:
        price, best = _taken_price(context, "BookImpact")
        return ACCOUNTING_CONTEXT.subtract(price, best).copy_abs()


def _taken_price(context: CostContext, model: str) -> tuple[Decimal, Decimal]:
    """The displayed price a fill took and the best displayed beside it, or a refusal."""

    best = context.ask if context.side is Side.BUY else context.bid
    if context.level_price is None or best is None:
        raise ExecutionValidationError(
            f"{model} reads what a book displayed, and this fill of {context.asset_id} took no "
            "displayed price. It prices the executions of a run whose fill policy walks the book "
            "(BookWalkFill); price any other fill by a spread and an impact model."
        )
    return context.level_price, best


def _require_participation(context: CostContext, model: str) -> Decimal:
    participation = context.participation
    if participation is None:
        raise ExecutionValidationError(
            f"{model} needs the liquidity the event showed to form a participation rate, "
            f"and {context.asset_id} at {context.timestamp} showed none. An impact model "
            "without a denominator would be charging a rate against a quantity it invented; "
            "use NoImpact, or a slippage-role model that reads notional alone."
        )
    return participation


# --------------------------------------------------------------------------- #
# Fees and taxes
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class PerTradeFee:
    """A flat fee per fill, in the fill's settlement currency."""

    amount: Decimal

    def __post_init__(self) -> None:
        if self.amount < _ZERO:
            raise ExecutionValidationError(
                f"PerTradeFee amount is {self.amount}; a fee is not negative."
            )

    def fee(self, context: CostContext, cash_base: Decimal) -> Decimal:
        return self.amount if context.quantity > _ZERO else _ZERO


@dataclass(frozen=True, slots=True)
class ProportionalFee:
    """A fee quoted as a fraction of consideration.

    ``fraction`` is a fraction, not basis points and not a percentage: ``0.0001``
    is one basis point. Spelled out because a factor-of-ten error here is
    invisible in a result and expensive in a live account.
    """

    fraction: Decimal

    def __post_init__(self) -> None:
        if self.fraction < _ZERO:
            raise ExecutionValidationError(
                f"ProportionalFee fraction is {self.fraction}; a fee is not negative."
            )

    def fee(self, context: CostContext, cash_base: Decimal) -> Decimal:
        return ACCOUNTING_CONTEXT.multiply(cash_base, self.fraction)


@dataclass(frozen=True, slots=True)
class ProportionalTax:
    """A transaction tax on consideration, levied on the named sides only.

    ``sides`` is required and has no default. Which side a tax falls on is the
    substance of the tax -- UK stamp duty is charged on purchases of UK shares
    and not on sales, and a model that assumed "both" would overstate the cost
    of every sell by the full rate. There is no universal answer to default to,
    so there is no default.
    """

    fraction: Decimal
    sides: frozenset[Side]

    def __post_init__(self) -> None:
        if self.fraction < _ZERO:
            raise ExecutionValidationError(
                f"ProportionalTax fraction is {self.fraction}; a tax is not negative."
            )
        if not self.sides:
            raise ExecutionValidationError(
                "ProportionalTax names no side, so it would never be levied. Name the "
                "side or sides the tax falls on, or use NoTax."
            )

    def tax(self, context: CostContext, cash_base: Decimal) -> Decimal:
        if context.side not in self.sides:
            return _ZERO
        return ACCOUNTING_CONTEXT.multiply(cash_base, self.fraction)


# --------------------------------------------------------------------------- #
# The model
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class ExecutionCostModel:
    """The six cost roles of one execution configuration, applied in one order.

    Every field is required. A cost model with an unstated role would be a cost
    model with a hidden assumption in it, which is the thing this release exists
    to remove -- :data:`FREE` is how a caller says "none of these", once and
    visibly, rather than by omission.

    The model owns no state and reads nothing but its :class:`CostContext`, so
    two runs with the same configuration produce the same costs, in this process
    or another.
    """

    spread_model: SpreadModel
    slippage_model: SlippageModel
    impact_model: ImpactModel
    commission_model: CommissionModel
    fee_model: FeeModel
    tax_model: TaxModel

    def __post_init__(self) -> None:
        for role in (self.commission_model, self.fee_model, self.tax_model):
            answers = getattr(role, "require_every_role", None)
            if answers is not None:
                answers(self)

    def quote(self, context: CostContext) -> ExecutionCosts:
        """Itemize what a fill described by ``context`` costs.

        Applies the ordering stated in this module's docstring: the three price
        concessions from the reference price, then the three cash costs from the
        resulting consideration. The concessions are exact; each cash cost is
        money and is rounded once, here, to the fill currency's minor unit
        (:meth:`CostContext.money`), so the report's cash charge is the amount
        the portfolio books.

        A fill of zero quantity costs nothing and is not passed to any model --
        there is no fill to charge for, and a per-trade fee on a non-event would
        be a charge for nothing.
        """

        if context.quantity <= _ZERO:
            return ExecutionCosts(_ZERO, _ZERO, _ZERO, _ZERO, _ZERO, _ZERO)

        spread = _concession(self.spread_model.half_spread(context))
        slippage = _concession(
            self.slippage_model.calculate(context.quantity, context.reference_price, context.side)
        )
        impact = _concession(self.impact_model.impact(context))

        ctx = ACCOUNTING_CONTEXT
        fill_price = self.fill_price_from(context, ctx.add(ctx.add(spread, slippage), impact))
        commission, fees, tax = self.charged(context, fill_price)

        return ExecutionCosts(
            spread,
            slippage,
            impact,
            commission,
            fees,
            tax,
        )

    def charged(
        self, context: CostContext, fill_price: Decimal
    ) -> tuple[Decimal, Decimal, Decimal]:
        """The commission, the fees and the tax on a fill at ``fill_price``, each as money.

        What :meth:`quote` charges, once the price is known (v4.5): what a recorded fill paid
        is worked out again from its own price by it.
        """

        cash_base = context.worth(fill_price)
        model = self.commission_model
        commission = (
            model.commission(context, cash_base)
            if hasattr(model, "commission")
            else model.calculate(context.quantity, fill_price)
        )
        return (
            context.money(commission),
            context.money(self.fee_model.fee(context, cash_base)),
            context.money(self.tax_model.tax(context, cash_base)),
        )

    @staticmethod
    def fill_price_from(context: CostContext, concession: Decimal) -> Decimal:
        """Apply a per-unit concession to the reference price, directionally.

        A buy pays more, a sell receives less.

        Until v3.10 a sale's price was floored at ``0.01``, which did two wrong
        things silently: a concession that exceeded the price produced a fill at
        one cent rather than a refusal, and -- worse -- an instrument quoted
        *below* one cent (a sub-penny equity, most crypto pairs against a major)
        was sold at ``0.01`` with no concession at all, a price the market never
        showed. There is no floor now: a concession that would take a sale to
        zero or below is refused, because it describes a cost model that does not
        fit the instrument rather than a market.

        Raises:
            ExecutionValidationError: If a sale's concession is at least the
                reference price, of a fill at the event's price or at a displayed
                one above zero.
        """

        if context.side is Side.BUY:
            return ACCOUNTING_CONTEXT.add(context.reference_price, concession)
        price = ACCOUNTING_CONTEXT.subtract(context.reference_price, concession)
        # A concession that carries a positive price through zero is a model
        # that does not fit the instrument. One already at or below zero -- an
        # instrument whose economics allow it, admitted by the pipeline's price
        # gate (ACC-007) -- simply trades lower. So does a sale to a displayed bid
        # at or below zero, which the gate admitted, whatever the midpoint above
        # it (ADR-0086).
        shown = context.reference_price if context.level_price is None else context.level_price
        if shown > _ZERO and price <= _ZERO:
            raise ExecutionValidationError(
                f"A per-unit concession of {concession} on a sale of {context.asset_id} at "
                f"{context.reference_price} leaves a price of {price}. A sale cannot happen "
                "at or below zero; the cost model does not fit this instrument's price."
            )
        return price

    def fill_price(self, context: CostContext, costs: ExecutionCosts) -> Decimal:
        """The price a fill happens at once ``costs`` are embedded in it."""

        return self.fill_price_from(context, costs.price_concession)

    def in_money(self, context: CostContext, costs: ExecutionCosts) -> Decimal:
        """What the fill ``context`` describes costs in all, in its currency (v4.5).

        What its concession is worth on every unit of it, and its cash. Two venues'
        costs of one order are compared by this: a hundredth of a price and a commission
        are of one kind only once both are money.
        """

        economics = context.economics
        if economics is None:
            return costs.total(context.quantity)
        if economics.value is None:
            return costs.total(context.quantity, economics.multiplier)
        ctx = ACCOUNTING_CONTEXT
        moved = ctx.subtract(
            economics.worth(self.fill_price(context, costs)),
            economics.worth(context.reference_price),
        )
        return ctx.add(ctx.multiply(ctx.abs(moved), context.quantity), costs.cash_charged)


#: The cost model of a participant who pays nothing: six absences, named.
#:
#: This is the empty table rather than a default, the distinction
#: ``tests/regression/test_no_silent_financial_defaults.py`` draws for
#: ``NO_RATES``. A frictionless backtest is a legitimate and common thing to
#: want; what is not legitimate is getting one without having said so.
FREE = ExecutionCostModel(
    spread_model=NoSpread(),
    slippage_model=NoSlippage(),
    impact_model=NoImpact(),
    commission_model=FixedCommission(Decimal("0.00")),
    fee_model=NoFee(),
    tax_model=NoTax(),
)


def reconciles(costs: ExecutionCosts, concession: Decimal, cash: Decimal) -> bool:
    """Whether an itemization still sums to the two figures a report carries.

    The invariant that keeps the itemization honest: an
    :class:`~alphalab.execution.report.ExecutionReport` records one per-unit
    concession and one cash cost, and the six items here must reproduce both
    exactly. Used by ``tests/regression/`` to assert that no component is
    dropped, counted twice, or quietly rounded away between the cost model and
    the report.
    """

    return costs.price_concession == concession and costs.cash_charged == cash


def itemized(
    costs: ExecutionCosts, quantity: Decimal, multiplier: Decimal = _ONE
) -> Mapping[str, Decimal]:
    """The **money** one fill paid in each of the six roles, keyed by role name.

    ``quantity`` is required, and required for the reason :meth:`ExecutionCosts.total`
    requires it: the three price concessions are stored per unit and the three
    cash costs are stored as amounts, so a mapping of the raw fields would put
    two different units in one table. Anything consuming this -- an execution
    attribution, a cost report, a comparison between venues -- sums across the
    roles, and summing a per-share concession into a commission is a
    dimensionally incoherent number that looks entirely plausible.

    So the concessions are multiplied out here, once, and every value returned
    is an amount in the fill's settlement currency. The values therefore sum to
    :meth:`ExecutionCosts.total`, of the same ``quantity`` and ``multiplier``: what a unit
    of price is worth on one unit of the asset (v4.5).

    This is the projection :mod:`alphalab.analytics.attribution` consumes for
    execution attribution. It is a function here rather than a second dataclass
    there: analytics must not import :mod:`alphalab.execution` -- the two are
    siblings over :mod:`alphalab.core` and joining them would be a new package
    edge for no gain -- and a parallel six-field record in analytics would be a
    second definition of this itemization. A mapping is the shape that crosses
    the boundary without either.
    """

    units = quantity if multiplier == _ONE else ACCOUNTING_CONTEXT.multiply(quantity, multiplier)
    return {
        "spread": ACCOUNTING_CONTEXT.multiply(costs.spread, units),
        "slippage": ACCOUNTING_CONTEXT.multiply(costs.slippage, units),
        "impact": ACCOUNTING_CONTEXT.multiply(costs.impact, units),
        "commission": costs.commission,
        "fees": costs.fees,
        "tax": costs.tax,
    }
