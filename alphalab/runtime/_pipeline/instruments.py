"""Instrument lookups the step makes: declared records, funds and FX pairs, expiry,
sectors and currencies.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.conventions.economics import InstrumentEconomics
from alphalab.core.contribution import StrategyContribution
from alphalab.execution.algorithms import _apportion as _largest_remainder
from alphalab.instrument.economics import economics_for
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.registry import InstrumentRegistry
from alphalab.instrument.terms import Deliverable, ForwardContractTerms, OptionTerms
from alphalab.options.enums import ExerciseStyle
from alphalab.portfolio.corporate_actions import ContractSettlement, ForwardDelivery
from alphalab.portfolio.engine import PortfolioState
from alphalab.runtime._pipeline.model import ExecutionPipelineState
from alphalab.runtime.exceptions import RuntimeValidationError


def _expired_at(state: ExecutionPipelineState, asset_id: str) -> float | None:
    """The last trading instant ``asset_id``'s record declares, or ``None`` (FUT-012).

    Read from the registry's index of expiring instruments, so a run whose
    registry declares none -- every run before v4.1.1 -- pays one emptiness test.
    """

    registry = state.config.instruments
    if registry is None or not registry.expiring:
        return None
    return registry.expiring.get(asset_id)


def held_past_expiry(state: ExecutionPipelineState, at: float) -> tuple[str, ...]:
    """Every contract the book still holds whose last trading instant is before ``at`` (FUT-012).

    What a :class:`~alphalab.portfolio.corporate_actions.ContractSettlement`
    should have closed. Sorted, so the answer does not depend on the order the
    positions were opened in.
    """

    return tuple(
        sorted(
            asset_id
            for asset_id, position in state.portfolio.positions.items()
            if position.quantity != 0
            and (expired := _expired_at(state, asset_id)) is not None
            and expired < at
        )
    )


def _declared(state: ExecutionPipelineState, asset_id: str) -> InstrumentRecord | None:
    """An instrument's declaration, for a lifecycle event: a contract or its deliverable.

    The one keyed read a lifecycle event takes, once per contract or deliverable
    it names -- never per record.
    """

    registry = state.config.instruments
    return None if registry is None else registry.record_for(asset_id)


def _fx_record(state: ExecutionPipelineState, asset_id: str) -> InstrumentRecord | None:
    """The record of ``asset_id`` when it declares an FX deal's terms, else ``None`` (ADR-0067).

    Read through the registry's ``fx_pairs`` index, so a run declaring no FX
    pair pays one emptiness check for it.
    """

    return _fx_record_in(state.config.instruments, asset_id)


def _fx_record_in(registry: InstrumentRegistry | None, asset_id: str) -> InstrumentRecord | None:
    """:func:`_fx_record`, for a caller holding the registry rather than the state."""

    return None if registry is None else _indexed_record(registry, registry.fx_pairs, asset_id)


def _fund_record(state: ExecutionPipelineState, asset_id: str) -> InstrumentRecord | None:
    """The record of ``asset_id`` when it is an open-ended fund, else ``None`` (ADR-0076).

    Read through the registry's ``funds`` index, so a run holding no fund pays
    one emptiness check for it.
    """

    registry = state.config.instruments
    return None if registry is None else _indexed_record(registry, registry.funds, asset_id)


def _indexed_record(
    registry: InstrumentRegistry, index: Mapping[str, None] | None, asset_id: str
) -> InstrumentRecord | None:
    """The record of ``asset_id`` when ``index`` -- one of the registry's own -- holds it."""

    if not index or asset_id not in index:
        return None
    return registry.record_for(asset_id)


def _declared_option(
    state: ExecutionPipelineState, asset_id: str, timestamp: float
) -> tuple[InstrumentRecord, OptionTerms, InstrumentEconomics, str]:
    """The option's record, terms and economics, or a refusal naming what is missing."""

    _require_not_before_last_event(state, timestamp, "An option's exercise, assignment or expiry")
    record = _declared(state, asset_id)
    if record is None:
        raise RuntimeValidationError(
            f"{asset_id} is not declared in this run's instrument registry, so nothing says "
            "what exercising it does."
        )
    named = f"{record.symbol} on {record.exchange}"
    terms = record.terms
    if not isinstance(terms, OptionTerms):
        raise RuntimeValidationError(
            f"{named} declares no OptionTerms, so nothing says what exercising it delivers or "
            "pays. Declare its terms, or settle it with a ContractSettlement at a stated price."
        )
    economics = economics_for(record.asset_type, record.economics, named)
    # The terms in force now: a declared adjustment -- a split's, a merger's --
    # applies from its own instant (FUT-016).
    return record, terms.effective(timestamp), economics, named


def _require_settlement_value(
    state: ExecutionPipelineState, terms: OptionTerms, value: Decimal | None, named: str
) -> None:
    """Refuse a value below zero of what is never worth less than nothing (ADR-0112)."""

    if value is None or value >= 0 or terms.allows_negative_prices:
        return
    delivered = _declared(state, terms.deliverable.asset_id)
    economics = None if delivered is None else delivered.economics
    if economics is None or not economics.allows_negative_prices:
        raise RuntimeValidationError(
            f"{named} is settled against {value}, and nothing says that its deliverable may be "
            "worth less than nothing (InstrumentEconomics.allows_negative_prices of the "
            "deliverable, or OptionTerms.allows_negative_prices)."
        )


def _require_in_window(
    record: InstrumentRecord, terms: OptionTerms, timestamp: float, named: str, done: str
) -> None:
    assert record.last_trade_at is not None  # terms are declared only with one
    if terms.exercise_style is ExerciseStyle.BERMUDAN:
        if not terms.may_exercise(timestamp, record.last_trade_at):
            windows = ", ".join(f"{a!r} to {b!r}" for a, b in terms.exercise_windows)
            raise RuntimeValidationError(
                f"{named} is BERMUDAN: it may be {done} in its windows, {windows}; "
                f"{timestamp!r} is in none of them."
            )
        return
    start, end = terms.exercise_window(record.last_trade_at)
    if not start <= timestamp <= end:
        raise RuntimeValidationError(
            f"{named} is {terms.exercise_style.name}: it may be {done} from {start!r} to "
            f"{end!r}, and not at {timestamp!r}."
        )


def _require_no_working_orders(
    state: ExecutionPipelineState, asset_id: str, named: str, done: str
) -> None:
    working = state.oms.working_orders_for(asset_id)
    if working:
        raise RuntimeValidationError(
            f"{len(working)} order(s) are working in {named}; contracts are not {done} while "
            "orders may still trade the position. Resolve them first."
        )


def _held(state: ExecutionPipelineState, asset_id: str) -> Decimal:
    position = state.portfolio.positions.get(asset_id)
    return Decimal("0") if position is None else position.quantity


def _strategy_parts(
    shares: tuple[tuple[str, Decimal], ...], closing: Decimal
) -> dict[str, Decimal]:
    """Each strategy's part of ``closing`` contracts, from its own signed share.

    The whole position is each share as it stands. Part of it is apportioned in
    proportion to the shares -- whole contracts by largest remainder, ties to the
    earlier strategy, when every share is whole -- and is refused when the
    strategies hold opposite sides: which side a part of a netted book belongs to
    is not something the book can say.
    """

    if not shares:
        return {}
    total = sum((held for _, held in shares), Decimal("0"))
    if closing == total:
        return dict(shares)
    if any((held > 0) != (closing > 0) for _, held in shares):
        raise RuntimeValidationError(
            "Part of a position whose strategies hold opposite sides cannot be attributed to "
            "them; exercise or assign the whole position."
        )
    ctx = ACCOUNTING_CONTEXT
    if all(held == held.to_integral_value() for _, held in shares):
        # Whole contracts, by the one largest-remainder rule the algorithms
        # package apportions a schedule by.
        units = _largest_remainder(int(closing.copy_abs()), [held.copy_abs() for _, held in shares])
        sign = Decimal("1") if closing > 0 else Decimal("-1")
        return {sid: sign * Decimal(part) for (sid, _), part in zip(shares, units, strict=True)}
    parts = {sid: ctx.divide(ctx.multiply(closing, held), total) for sid, held in shares[:-1]}
    parts[shares[-1][0]] = ctx.subtract(closing, sum(parts.values(), Decimal("0")))
    return parts


def _contributions(parts: Mapping[str, Decimal]) -> tuple[StrategyContribution, ...]:
    """Each strategy's part of a position closed, less than nothing for one on the other side.

    What the close made is divided by the parts over their sum. Until v4.4 a part had lost its
    sign, so a short held against a longer position was given a share of its gain (V44-F73).
    """

    net = sum(parts.values(), Decimal("0"))
    return tuple(
        StrategyContribution(sid, -part if net < 0 else part) for sid, part in parts.items() if part
    )


def _deliverable_multiplier(
    state: ExecutionPipelineState, contract: InstrumentRecord, deliverable: Deliverable
) -> Decimal:
    """What one quoted unit of the deliverable is worth per unit of its price.

    Read from the deliverable's own declaration -- a cash-settled index option
    names its index as an instrument too -- so a contract on a future or on an
    instrument with a multiplier of its own is valued by it, not by an assumed one.
    A deliverable worth no multiple of its price, a bond future quoted as a yield, is
    struck and delivered in that price: one point of it is one of the contract's (v4.5).
    """

    underlying = _declared(state, deliverable.asset_id)
    if underlying is None:
        raise RuntimeValidationError(
            f"{contract.symbol} on {contract.exchange} settles against "
            f"{deliverable.asset_id}, which the run's registry does not declare; what one unit "
            "of it is worth is that declaration's to say."
        )
    named = f"{underlying.symbol} on {underlying.exchange}"
    economics = economics_for(underlying.asset_type, underlying.economics, named)
    if economics.value is None:
        return economics.multiplier
    own = economics_for(
        contract.asset_type, contract.economics, f"{contract.symbol} on {contract.exchange}"
    )
    return ACCOUNTING_CONTEXT.divide(own.multiplier, deliverable.units)


def _forward_settlement(
    terms: ForwardContractTerms | None,
    settlement: ContractSettlement | ForwardDelivery,
    timestamp: float,
    named: str,
) -> tuple[Decimal, Decimal]:
    """A forward's closing price and its deliverable's, resolved from its terms (ADR-0066).

    Every position closes at what one unit is worth at delivery -- the
    underlying's settlement value less the delivery price -- and a physical
    forward's deliverable moves at the settlement value.
    """

    if terms is None:
        raise RuntimeValidationError(
            f"{named} declares no ForwardContractTerms, and a ForwardDelivery settles a forward "
            "by its terms. Settle this contract with a ContractSettlement at its stated price."
        )
    if not isinstance(settlement, ForwardDelivery):
        raise RuntimeValidationError(
            f"{named} declares its forward terms, so its delivery is resolved from them: give a "
            "ForwardDelivery with the underlying's settlement value, not a ContractSettlement at "
            "a price the caller computed."
        )
    if timestamp < terms.delivers_at:
        raise RuntimeValidationError(
            f"{named} delivers at {terms.delivers_at!r}; a delivery at {timestamp!r} would settle "
            "it before its delivery instant."
        )
    value = settlement.underlying_value
    return terms.settlement_value(value), value


def _opened_at(portfolio: PortfolioState, asset_id: str) -> float | None:
    """When the position this fill is about to touch began, if it exists."""

    position = portfolio.positions.get(asset_id)
    return None if position is None else position.opened_at


def _sector_of(registry: InstrumentRegistry, asset_id: str) -> str | None:
    """What ``registry`` classifies ``asset_id`` as, in one keyed lookup.

    The single rule both readers share -- :func:`_sector_for` on the fill path
    and :func:`_risk_exposure` on the position path -- so the two cannot come to
    disagree about what an unregistered or unclassified asset means. Never
    scans; ``record_for`` is a ``PersistentMap`` lookup.
    """

    record = registry.record_for(asset_id)
    return None if record is None else record.sector


def _currency_of(registry: InstrumentRegistry, asset_id: str) -> str | None:
    """What ``registry`` says ``asset_id`` trades in, in one keyed lookup.

    The exact sibling of :func:`_sector_of`, and deliberately so: same shape,
    same ``None``-for-absent rule, same single ``record_for`` call on a
    ``PersistentMap``. Never scans, and mints no identifier.

    The two differ in one way that matters, and it makes currency the easier
    case. A sector is descriptive and mutable, so ADR-0027 had to freeze it onto
    each fill to stop a reclassification rewriting a finished run. A currency is
    one of the four fields ``asset_id`` is *derived* from (ADR-0016): changing it
    derives a different identifier, so it names a different instrument, and the
    registry's classification write exposes no identity field to reach it with.
    The answer here is therefore already frozen by identity, which is why
    nothing is copied onto :class:`~alphalab.analytics.attribution.TradeRecord`.

    ``None`` means the registry does not hold this ``asset_id``. That is not a
    settlement fault and must not be reported as one:
    :attr:`UnpricedReason.NOT_REGISTERED` already owns "a strategy named an
    instrument the registry does not hold", and one fault reported twice under
    two names is worse than the fault.
    """

    record = registry.record_for(asset_id)
    return None if record is None else record.currency


def _sector_for(state: ExecutionPipelineState, asset_id: str) -> str | None:
    """The sector this run's registry classifies ``asset_id`` as, right now.

    One keyed lookup on a registry the pipeline already holds, taken on the
    **fill** path rather than the event path: fills are strictly rarer than
    events, the fact is only needed when a fill exists, and the sector has to be
    frozen as of the fill anyway (ADR-0027 decision 5). Nothing is scanned and
    no identifier is minted.

    ``None`` is the answer in three different situations -- no registry was
    configured, the asset is not registered, the instrument is registered but
    unclassified -- and they are deliberately **not** distinguished. Unlike
    :class:`UnpricedReason`, where three cases call for opposite fixes and the
    run otherwise produced nothing with no explanation, the only question a
    consumer asks here is whether a sector is known, and the absence is already
    visible as an empty breakdown. Recording a reason would add a field to
    :class:`~alphalab.analytics.attribution.TradeRecord`, and therefore to the
    snapshot payload, for observability nobody needs.
    """

    registry = state.config.instruments
    return None if registry is None else _sector_of(registry, asset_id)


def _require_not_before_last_event(
    state: ExecutionPipelineState, timestamp: float, what: str
) -> None:
    last = state.market.events[-1] if len(state.market.events) else None
    if last is not None and timestamp < last.timestamp:
        raise RuntimeValidationError(
            f"{what} at {timestamp!r} would be booked before the last event this pipeline "
            f"processed, at {last.timestamp!r}."
        )


# Public names keep the module they are read from (GAP-34): the manifest, every
# identity and every pickled reference name them there.
held_past_expiry.__module__ = "alphalab.runtime.execution_pipeline"
