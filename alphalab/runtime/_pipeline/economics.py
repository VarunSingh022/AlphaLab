"""An asset's economics as the step reads them: units, values, multipliers and
working shares.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from types import MappingProxyType
from typing import Final

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.conventions.economics import InstrumentEconomics, SettlementModel
from alphalab.core.contribution import split_by_contribution
from alphalab.core.enums import AssetType
from alphalab.oms.status import Side as OMSSide
from alphalab.portfolio.fx import FxRates
from alphalab.runtime._pipeline.alternatives import _counting
from alphalab.runtime._pipeline.common import _ATTRIBUTION_QUANTUM
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime._pipeline.values import _price_in_base
from alphalab.strategy.events import Intent, IntentKind


def _multiplier(economics: InstrumentEconomics | None) -> Decimal:
    return Decimal("1") if economics is None else economics.multiplier


def _economics_of(state: ExecutionPipelineState, asset_id: str) -> InstrumentEconomics | None:
    """The economics ``asset_id`` is booked by: what its record declares (ledger ACC-005).

    ``None`` is a fully paid unit with a multiplier of one -- what every
    instrument was booked as before v3.11, and still is when the run configures
    no registry to read economics from, when the registry does not hold the
    asset, or when the record declares nothing for an asset type that is fully
    paid (:func:`~alphalab.instrument.economics.economics_for`). A future or an
    option that declares nothing never reaches a book: :func:`_settlement_refusal`
    refuses its request before an order exists. One keyed lookup, the only one
    on the registry for economics.
    """

    registry = state.config.instruments
    if registry is None:
        return None
    record = registry.record_for(asset_id)
    economics = None if record is None else record.economics
    return None if economics is None or economics.is_cash_equity else economics


def _unit_value(state: ExecutionPipelineState, asset_id: str, price: Decimal) -> Decimal:
    """How large one unit of ``asset_id`` is at ``price``: the price times its multiplier.

    The figure a notional limit, a working-order commitment and a budget
    compare -- a contract on 50 units of an index is worth 50 times its quoted
    price. ``price`` itself for every instrument whose multiplier is one. Signed
    as the price is; each caller that compares a commitment takes its
    magnitude, since a contract priced below zero commits as much as one priced
    as far above it (ACC-007). A contract whose value is no multiple of its price
    is as large as its economics say (v4.5).
    """

    economics = _economics_of(state, asset_id)
    if economics is None or (economics.multiplier == 1 and economics.value is None):
        return price
    return economics.size(price)


def _unit_in_base(
    state: ExecutionPipelineState, asset_id: str, price: Decimal, rates: FxRates, as_of: float
) -> Decimal:
    """How large one unit of ``asset_id`` is at ``price``, in the base currency; a magnitude.

    A price converted is a price still where a unit is worth a multiple of it, and it is
    converted first, as it always was. Where it is not -- a bond future quoted as a yield --
    a converted price is one nobody quotes, so what the unit is worth is what is converted
    (v4.5).
    """

    economics = _economics_of(state, asset_id)
    if economics is not None and economics.value is not None:
        return _price_in_base(state, asset_id, economics.size(price), rates, as_of).copy_abs()
    unit = _price_in_base(state, asset_id, price, rates, as_of)
    if economics is not None and economics.multiplier != 1:
        unit = ACCOUNTING_CONTEXT.multiply(unit, economics.multiplier)
    return unit.copy_abs()


def _sized(economics: InstrumentEconomics | None, quantity: Decimal, price: Decimal) -> Decimal:
    """How large ``quantity`` units are at ``price``, signed as the two are, unrounded.

    ``quantity * price * multiplier``, taken in that order, or what the economics' stated
    value makes a unit (v4.5).
    """

    if economics is not None and economics.value is not None:
        return ACCOUNTING_CONTEXT.multiply(quantity, economics.size(price))
    size = ACCOUNTING_CONTEXT.multiply(quantity, price)
    if economics is None or economics.multiplier == 1:
        return size
    return ACCOUNTING_CONTEXT.multiply(size, economics.multiplier)


def _recorded_notional(
    economics: InstrumentEconomics | None, quantity: Decimal, price: Decimal
) -> Decimal:
    """What a trade record states of a fill's size: ``quantity * price``, without a multiplier.

    A contract worth no multiple of its price has no such product that says how much was
    traded, and its record states how large the fill was (v4.5).
    """

    if economics is not None and economics.value is not None:
        return ACCOUNTING_CONTEXT.multiply(quantity, economics.size(price))
    return ACCOUNTING_CONTEXT.multiply(quantity, price)


def _working_shares(
    state: ExecutionPipelineState, intents: tuple[Intent, ...]
) -> Mapping[tuple[str, str], Decimal]:
    """Each target intent's strategy's signed share of what is still working in its asset.

    What a target is measured against beside the strategy's own position: an
    order already working toward it must not be asked for twice. Each working
    order's remaining quantity is divided among the strategies that asked for it
    by contribution, as its fills are. Computed only when a target is asked for
    -- or, when the budget enforces per-strategy ceilings, for every intent of a
    ceilinged strategy, whose order commits only the exposure it adds to that
    same position (OFE-003). A set of alternatives counts once (ADR-0099).
    """

    budget = state.allocation.budget
    wanted = {
        (intent.strategy_id, intent.instrument)
        for intent in intents
        if intent.kind is not IntentKind.DELTA
        or budget.strategy_ceiling(intent.strategy_id) is not None
    }
    if not wanted:
        return _NO_WORKING
    shares: dict[tuple[str, str], Decimal] = {}
    for asset_id in {asset for _, asset in wanted}:
        for order in _counting(state, asset_id):
            contributions = state.allocation.contributions.get(str(order.order_id.value), ())
            remaining = order.remaining_quantity
            signed = remaining if order.side is OMSSide.BUY else -remaining
            for strategy_id, share in split_by_contribution(
                signed, contributions, _ATTRIBUTION_QUANTUM
            ):
                key = (strategy_id, asset_id)
                if key in wanted:
                    shares[key] = ACCOUNTING_CONTEXT.add(shares.get(key, Decimal("0")), share)
    return shares


#: The settlement models of what expires: futures and options (FUT-012).
_EXPIRING: Final = frozenset({SettlementModel.FUTURES_VARIATION, SettlementModel.OPTION_PREMIUM})

#: What is closed at a final payment the caller states, whatever its economics: a
#: bond at its redemption (v4.1.1, FUT-010) and, since v4.3.0 (ADR-0065), a swap,
#: an FRA and a repo at the price their terms state (``backtesting.rates_payments``).
#: Since v4.4 (ADR-0079), a credit default swap, a total return swap, a securities
#: loan and a structured note too (``backtesting.contract_payments``).
_REDEEMED: Final = frozenset(
    {
        AssetType.BOND,
        AssetType.SWAP,
        AssetType.FRA,
        AssetType.REPO,
        AssetType.CREDIT_DEFAULT_SWAP,
        AssetType.TOTAL_RETURN_SWAP,
        AssetType.SECURITIES_LOAN,
        AssetType.STRUCTURED_NOTE,
    }
)

_NO_WORKING: Mapping[tuple[str, str], Decimal] = MappingProxyType({})
