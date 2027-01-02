"""Execution Simulator composing models to generate reports.

The simulator turns an instruction plus a decided fill quantity into an
:class:`~alphalab.execution.report.ExecutionReport`. Since v3.3 every fill it
produces is priced by one :class:`~alphalab.execution.costs.ExecutionCostModel`,
including a simulator configured the pre-v3.3 way -- there is one costing path,
not a legacy one beside a new one. A simulator given only ``slippage_model`` and
``commission_model`` is exactly a cost model whose other four roles are the
named absences, and it produces byte-identical reports to the ones it produced
before.

What the report carries, and what it cannot
--------------------------------------------

:class:`~alphalab.execution.report.ExecutionReport` is a persisted record: it is
captured into the run-state envelope by :mod:`alphalab.runtime.snapshot` under
ADR-0023, so its shape is not a thing v3.3 may extend casually. It keeps the two
cost figures it has always carried -- ``slippage``, the per-unit price
concession, and ``commission``, the one cash charge that reaches
:meth:`~alphalab.portfolio.engine.PortfolioEngine.apply_fill`.

The itemization behind those two totals is not stored. It does not need to be:
:meth:`ExecutionSimulator.simulate_costs` is a pure function of the instruction,
the quantity and the configuration, so the breakdown for any fill is
recomputable exactly and for ever from the run's own configuration. Storing it
would create a second copy of a derived fact, and a second copy is a second
thing that can disagree.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final

from alphalab.common.ids import _new_id_text
from alphalab.core.enums import Side
from alphalab.execution.commission import CommissionModel, FixedCommission
from alphalab.execution.costs import (
    AuctionImpact,
    BookImpact,
    BookSpread,
    CostContext,
    ExecutionCostModel,
    ExecutionCosts,
    ImpactModel,
    NoFee,
    NoImpact,
    NoSlippage,
    NoSpread,
    NoTax,
)
from alphalab.execution.fill import FillStatus, OrderInstruction
from alphalab.execution.latency import ConstantLatency, LatencyModel
from alphalab.execution.report import ExecutionReport
from alphalab.execution.slippage import FixedSlippage, SlippageModel
from alphalab.execution.validation import validate_execution_parameters

DEFAULT_COMMISSION = FixedCommission(Decimal("0.00"))
DEFAULT_SLIPPAGE = FixedSlippage(Decimal("0.00"))
DEFAULT_LATENCY = ConstantLatency(0.0)


#: The cost models the two legacy roles were lifted into, newest first, each found
#: by the very role objects it holds (v4.3, WS-15); at most :data:`_LIFTED_KEPT`
#: are kept. Searched with ``is`` rather than keyed by ``id()``: ``id`` raises an
#: audit event on every call, and a trial worker refuses the network through an
#: audit hook, which then ran twice on every fill (TD-131, amended).
_LIFTED: list[ExecutionCostModel] = []
_LIFTED_KEPT: Final = 8


@dataclass(frozen=True, slots=True)
class ExecutionSimulator:
    """Deterministic simulator combining latency, costs, and fill accounting.

    Attributes:
        commission_model: The commission role. Read only when ``cost_model`` is
            ``None``; naming a ``cost_model`` means this is expressed there.
        slippage_model: The explicit-slippage role, on the same terms.
        latency_model: Decides when the fill is stamped. Not part of the cost
            model, because latency moves a timestamp rather than a price.
        cost_model: The full six-role itemization. ``None`` means "the two
            models above and no other cost", which is what every pre-v3.3
            simulator meant.
        maker_commission_model: What a resting fill -- one that provided
            liquidity -- is charged instead of the commission role, or ``None``
            for the same commission a taker pays. A negative rate is a rebate,
            which a venue pays its liquidity providers (v3.11, ledger ACC-007).
    """

    commission_model: CommissionModel = DEFAULT_COMMISSION
    slippage_model: SlippageModel = DEFAULT_SLIPPAGE
    latency_model: LatencyModel = DEFAULT_LATENCY
    cost_model: ExecutionCostModel | None = field(default=None)
    maker_commission_model: CommissionModel | None = None

    def __post_init__(self) -> None:
        if self.maker_commission_model is not None:
            # Two answers to what a resting fill pays are refused here, and not at the first.
            _ = self.passive_costs

    @property
    def is_frictionless(self) -> bool:
        """Whether every cost role charges nothing by construction.

        True for :data:`~alphalab.execution.costs.FREE` and for the default
        simulator, whose two legacy roles are fixed charges of zero -- a run
        that states no costs pays none (ledger EXE-002). It says which
        configuration was chosen, not what a fill happened to be charged: a
        percentage model at a zero rate charges nothing too, and is reported as
        the model it is.
        """

        maker = self.maker_commission_model
        return all(_charges_nothing(role) for role in astuple_shallow(self.costs)) and (
            maker is None or _charges_nothing(maker)
        )

    @property
    def costs(self) -> ExecutionCostModel:
        """The cost model every fill is priced by.

        Either the one given, or the two legacy models lifted into the four
        absences. Building it here rather than at each call site is what keeps
        one costing path.
        """

        if self.cost_model is not None:
            return self.cost_model
        commission, slippage = self.commission_model, self.slippage_model
        # Built once per pair of legacy models rather than on every fill (v4.3,
        # WS-15). Found by identity: a kept model holds the very models this
        # simulator names, so it prices exactly as one built here would.
        for lifted in _LIFTED:
            if lifted.commission_model is commission and lifted.slippage_model is slippage:
                return lifted
        lifted = ExecutionCostModel(
            spread_model=NoSpread(),
            slippage_model=slippage,
            impact_model=NoImpact(),
            commission_model=commission,
            fee_model=NoFee(),
            tax_model=NoTax(),
        )
        _LIFTED.insert(0, lifted)
        del _LIFTED[_LIFTED_KEPT:]
        return lifted

    @property
    def passive_costs(self) -> ExecutionCostModel:
        """What a *resting* fill is priced by: the cash charges and no price concession.

        A limit order that rested and was filled at its own price did not cross
        the spread, walk the book or move the market; it was the liquidity. Its
        spread, slippage and impact are therefore nothing, and its commission,
        fees and tax are what the configuration charges -- the commission being
        :attr:`maker_commission_model` when one is set, which may be a rebate
        (ACC-007). Since v3.11 (ledger EXE-003), for fills :func:`simulate_fill`
        is told are passive.
        """

        costs = self.costs
        maker = self.maker_commission_model
        return ExecutionCostModel(
            spread_model=NoSpread(),
            slippage_model=NoSlippage(),
            impact_model=self._resting_impact(),
            commission_model=costs.commission_model if maker is None else maker,
            fee_model=costs.fee_model,
            tax_model=costs.tax_model,
        )

    def _resting_impact(self) -> ImpactModel:
        """What a resting fill pays for its size: nothing, but in an auction that says otherwise."""

        return NoImpact()

    @property
    def in_auctions(self) -> "ExecutionSimulator":
        """This simulator as an order in an opening or closing auction meets it (ADR-0120).

        Itself, unless its impact model says what size costs there
        (:class:`~alphalab.execution.costs.AuctionImpact`): a resting fill then pays that as
        well, beside the commission, fees and tax any resting fill does.
        """

        if not isinstance(self.costs.impact_model, AuctionImpact):
            return self
        return _InAuctions(
            self.commission_model,
            self.slippage_model,
            self.latency_model,
            self.cost_model,
            self.maker_commission_model,
        )

    @property
    def book_costs(self) -> ExecutionCostModel:
        """What a fill that took one of a book's displayed prices is priced by (v4.4, ADR-0086).

        The spread it crossed and the distance it walked are read from the book
        (:class:`~alphalab.execution.costs.BookSpread`,
        :class:`~alphalab.execution.costs.BookImpact`), so the configured spread
        and impact models, which estimate them where no book is shown, are not
        asked: applied as well, each would be paid twice. The configured
        slippage, commission, fees and tax are charged as on any fill.
        """

        costs = self.costs
        return ExecutionCostModel(
            spread_model=BookSpread(),
            slippage_model=costs.slippage_model,
            impact_model=BookImpact(),
            commission_model=costs.commission_model,
            fee_model=costs.fee_model,
            tax_model=costs.tax_model,
        )

    def context(
        self,
        instruction: OrderInstruction,
        fill_quantity: Decimal,
        market_price: Decimal,
        timestamp: float,
        bid: Decimal | None = None,
        ask: Decimal | None = None,
        available_liquidity: Decimal | None = None,
        level_price: Decimal | None = None,
        *,
        passive: bool = False,
    ) -> CostContext:
        """Project one instruction and its decided quantity into a cost context.

        ``timestamp`` is the *event* time; the returned context carries the
        post-latency time, because that is when the fill happens and therefore
        what a cost model asking "when" should see.
        """

        return CostContext(
            instruction.asset_id,
            instruction.side,
            fill_quantity,  # quantity
            market_price,  # reference_price
            instruction.currency,
            instruction.venue,
            timestamp + self.latency_model.calculate(instruction.order_id, timestamp),  # timestamp
            bid,
            ask,
            available_liquidity,
            instruction.minor_units,
            level_price,
            instruction.economics,
            instruction.filled,  # order_filled
            instruction.consideration,  # order_consideration
            passive,
        )

    def simulate_costs(
        self,
        instruction: OrderInstruction,
        fill_quantity: Decimal,
        market_price: Decimal,
        timestamp: float,
        bid: Decimal | None = None,
        ask: Decimal | None = None,
        available_liquidity: Decimal | None = None,
        *,
        passive: bool = False,
        level_price: Decimal | None = None,
    ) -> ExecutionCosts:
        """Itemize what this fill costs, without producing a report.

        ``passive`` itemizes a resting fill -- see :attr:`passive_costs`; a
        report says which a fill was by its ``liquidity_flag``. ``level_price``
        itemizes a fill that took that displayed price of a book, whose best
        prices are ``bid`` and ``ask`` -- see :attr:`book_costs`.

        The breakdown behind :attr:`~alphalab.execution.report.ExecutionReport.slippage`
        and :attr:`~alphalab.execution.report.ExecutionReport.commission`. Pure,
        so calling it after the fact reproduces exactly the itemization the fill
        was priced with.
        """

        return self._pricing(passive, level_price).quote(
            self.context(
                instruction,
                fill_quantity,
                market_price,
                timestamp,
                bid,
                ask,
                available_liquidity,
                level_price,
                passive=passive,
            )
        )

    def _pricing(self, passive: bool, level_price: Decimal | None) -> ExecutionCostModel:
        """The model a fill is priced by: a resting one, one of a displayed price, or any other."""

        if passive:
            return self.passive_costs
        return self.costs if level_price is None else self.book_costs

    def simulate_fill(
        self,
        instruction: OrderInstruction,
        fill_quantity: Decimal,
        market_price: Decimal,
        timestamp: float,
        status: FillStatus,
        bid: Decimal | None = None,
        ask: Decimal | None = None,
        available_liquidity: Decimal | None = None,
        *,
        passive: bool = False,
        level_price: Decimal | None = None,
    ) -> ExecutionReport:
        """Simulates a fill deterministically.

        ``bid``, ``ask`` and ``available_liquidity`` are what the market event
        showed, and each is ``None`` when the event showed nothing of the kind.
        They reach the cost model and nothing else: a cost role that needs one
        of them refuses when it is absent rather than substituting a figure, so
        a feed without sizes cannot silently produce an impact charge.

        ``passive`` prices a resting order's fill at ``market_price`` itself --
        its limit, or better -- charging only commission, fees and tax (see
        :attr:`passive_costs`), and flags it ``MAKER``. Otherwise the fill takes
        liquidity and is flagged ``TAKER``, as every simulated fill was before
        v3.11.

        ``level_price`` prices a fill at that displayed price of a book, whose
        best prices are ``bid`` and ``ask`` and whose midpoint is
        ``market_price``: the spread and the impact are read from it (see
        :attr:`book_costs`), and the configured slippage is added (v4.4,
        ADR-0086).
        """

        context = self.context(
            instruction,
            fill_quantity,
            market_price,
            timestamp,
            bid,
            ask,
            available_liquidity,
            level_price,
            passive=passive,
        )
        model = (
            self.costs
            if level_price is None and not passive
            else self._pricing(passive, level_price)
        )
        costs = model.quote(context)
        fill_price = model.fill_price(context, costs)

        if status in (FillStatus.FULL_FILL, FillStatus.PARTIAL_FILL):
            validate_execution_parameters(
                fill_quantity, fill_price, costs.cash_charged, context.timestamp
            )

        return ExecutionReport(
            _new_id_text(),  # execution_id
            instruction.order_id,
            instruction.asset_id,
            instruction.strategy_id,
            context.timestamp,
            fill_price,
            fill_quantity,
            # The single cash channel: commission, fees and tax reach the
            # portfolio as one debit, because apply_fill takes one. The split
            # between the three is recovered from simulate_costs, never by
            # adding a second charge here -- that would be the double count
            # alphalab.execution.costs exists to prevent.
            costs.cash_charged,  # commission
            # The per-unit concession, which is already inside fill_price.
            costs.price_concession,  # slippage
            "MAKER" if passive else "TAKER",  # liquidity_flag
            instruction.venue,
            instruction.currency,
            status,
        )


class _InAuctions(ExecutionSimulator):
    """A simulator whose resting fills are an auction's, and pay for their part of it."""

    __slots__ = ()

    def _resting_impact(self) -> ImpactModel:
        impact = self.costs.impact_model
        assert isinstance(impact, AuctionImpact)  # ``in_auctions`` makes one of nothing else
        return impact.auction


def astuple_shallow(costs: ExecutionCostModel) -> tuple[object, ...]:
    """The six roles of a cost model, in declaration order."""

    return (
        costs.spread_model,
        costs.slippage_model,
        costs.impact_model,
        costs.commission_model,
        costs.fee_model,
        costs.tax_model,
    )


def _charges_nothing(role: object) -> bool:
    """Whether a cost role is a no-cost member, or a fixed charge of zero."""

    if isinstance(role, NoSpread | NoSlippage | NoImpact | NoFee | NoTax):
        return True
    # A fixed charge is asked for what it charges: one unit at a price of one.
    if isinstance(role, FixedCommission):
        return role.calculate(_ONE, _ONE) == 0
    if isinstance(role, FixedSlippage):
        return role.calculate(_ONE, _ONE, Side.BUY) == 0
    return False


_ONE = Decimal(1)
