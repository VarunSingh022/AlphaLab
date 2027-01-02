"""Exercises and elections, and an option's resolution.

Part of :mod:`alphalab.runtime.execution_pipeline`'s decomposition (v4.3, GAP-34):
it imports only from the pipeline's lower modules, and the pipeline module
imports what it needs from here. Nothing here is public API.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

from alphalab.allocation.engine import AllocationEngine
from alphalab.common.arithmetic import ACCOUNTING_CONTEXT
from alphalab.common.evolve import evolve
from alphalab.common.ids import new_id
from alphalab.common.instant import instant_key
from alphalab.conventions.economics import InstrumentEconomics
from alphalab.instrument.record import InstrumentRecord
from alphalab.instrument.terms import OptionTerms
from alphalab.options.enums import OptionType
from alphalab.options.expiration import SettlementStyle
from alphalab.portfolio.fx import FxRates
from alphalab.runtime._pipeline.conversions import _conversions_requested
from alphalab.runtime._pipeline.exchange import _package_values
from alphalab.runtime._pipeline.instruments import (
    _declared_option,
    _deliverable_multiplier,
    _require_in_window,
    _require_no_working_orders,
    _require_settlement_value,
    _strategy_parts,
)
from alphalab.runtime._pipeline.lifecycle import _deliver, _lifecycle_fill, _require_deliverable
from alphalab.runtime._pipeline.margin import margin_position
from alphalab.runtime._pipeline.model import ExecutionPipelineState, ExecutionRouting
from alphalab.runtime._pipeline.packages import _book_package, _package_plan
from alphalab.runtime._pipeline.records import _after_book_change
from alphalab.runtime._pipeline.wakes import _wakes_asked
from alphalab.runtime.exceptions import RuntimeValidationError
from alphalab.strategy.events import ElectionMade, ExerciseRefused, Intent, IntentKind, UnitsElected


def _instructed_at_the_end(
    state: ExecutionPipelineState,
    intents: tuple[Intent, ...],
    timestamp: float,
    rates: FxRates,
) -> ExecutionPipelineState:
    """Carry out what a step's strategies instruct for its end: exercises, conversions, the rest.

    One function for every step a strategy answers in -- a market event, a
    slice, a timer, an observation, a child's fill, its own shutdown -- so none
    carries out the one and not the other. Until v4.4.0 an election returned
    from a slice, a timer, an observation or a shutdown was dropped without a
    record, and its holder was given the action's default (V44-F52).
    """

    current = _exercises_requested(state, intents, timestamp, rates)
    current = _conversions_requested(current, intents, timestamp, rates)
    return _wakes_asked(_elections_requested(current, intents, timestamp), intents, timestamp)


def _exercises_requested(
    state: ExecutionPipelineState,
    intents: tuple[Intent, ...],
    timestamp: float,
    rates: FxRates,
) -> ExecutionPipelineState:
    """Carry out the exercise instructions among ``intents``, in the order asked (FUT-014).

    Each is the strategy's own: it exercises contracts of the strategy's own
    long position, through the checks a scheduled exercise passes, effective at
    ``timestamp``. One the run cannot carry out is recorded as an
    :class:`~alphalab.strategy.events.ExerciseRefused` and moves nothing; the
    strategy keeps running.
    """

    current = state
    number = 0
    for intent in intents:
        if intent.kind is not IntentKind.EXERCISE:
            continue
        try:
            current = _strategy_exercise(current, intent, timestamp, rates, number)
        except RuntimeValidationError as refused:
            current = _refuse_exercise(current, intent, timestamp, str(refused))
        number += 1
    return current


def _elections_requested(
    state: ExecutionPipelineState, intents: tuple[Intent, ...], timestamp: float
) -> ExecutionPipelineState:
    """Record each election among ``intents`` in the strategy runtime's log (FUT-024).

    Kept as made: which counts is the action's to decide when it takes effect,
    by its announcement, its deadline and its alternatives.
    """

    # A list built and made a tuple: the same events in the same order, their
    # identifiers minted in the same order, without a generator (v4.3, WS-15, TD-144).
    made = tuple(
        [
            ElectionMade(
                event_id=str(new_id()),
                timestamp=timestamp,
                strategy_id=intent.strategy_id,
                asset_id=intent.instrument,
                action=str(intent.metadata["action"]),
                alternative=int(intent.target),
            )
            if "units" not in intent.metadata
            # Part of the holding (FUT-030): the units the election names.
            else UnitsElected(
                event_id=str(new_id()),
                timestamp=timestamp,
                strategy_id=intent.strategy_id,
                asset_id=intent.instrument,
                action=str(intent.metadata["action"]),
                alternative=int(intent.target),
                units=Decimal(str(intent.metadata["units"])),
            )
            for intent in intents
            if intent.kind is IntentKind.ELECT
        ]
    )
    if not made:
        return state
    strategy = state.strategy
    return evolve(
        state, strategy=strategy.evolved(strategy.strategies, (*strategy.events, *made), ())
    )


def _strategy_exercise(
    state: ExecutionPipelineState,
    intent: Intent,
    timestamp: float,
    rates: FxRates,
    number: int,
) -> ExecutionPipelineState:
    """Exercise ``intent.target`` contracts of the asking strategy's own position."""

    asset_id = intent.instrument
    strategy_id = intent.strategy_id
    contracts = intent.target
    record, terms, economics, named = _declared_option(state, asset_id, timestamp)
    _require_in_window(record, terms, timestamp, named, "exercised")
    _require_no_working_orders(state, asset_id, named, "exercised")
    own = dict(AllocationEngine.shares_of(state.allocation, asset_id)).get(strategy_id, Decimal(0))
    if own < contracts:
        raise RuntimeValidationError(
            f"{strategy_id} asked to exercise {contracts} contracts of {named} and holds "
            f"{own}: a strategy exercises its own long position, and only that."
        )
    if state.config.routing is ExecutionRouting.EXTERNAL:
        raise RuntimeValidationError(
            f"{named} is exercised by whoever holds it for the account, and not by this run: "
            "instruct them, and book it when it is done (LiveSession.exercise)."
        )
    value: Decimal | None = None
    if terms.settlement is SettlementStyle.CASH and (terms.basket or terms.cash_per_contract):
        pass  # a package is valued at its components' observed prices (FUT-016)
    elif terms.settlement is SettlementStyle.CASH:
        underlying = terms.deliverable.asset_id
        value = state.market_prices.get(underlying)
        if value is None:
            raise RuntimeValidationError(
                f"{named} is cash-settled against {underlying}, and the run has observed no "
                f"price for it by {timestamp!r}: an exercise a strategy asks for settles "
                "against what the run has seen, never a value it supplies."
            )
    return _resolve_option(
        state,
        record,
        terms,
        economics,
        contracts,
        value,
        timestamp,
        rates,
        f"EXERCISE-{asset_id}-{instant_key(timestamp)}-{strategy_id}-{number}",
        parts={strategy_id: contracts},
        instructed=True,
    )


def _parts_exercised(
    state: ExecutionPipelineState,
    asset_id: str,
    contracts: Decimal,
    part: Mapping[str, Decimal],
    named: str,
) -> dict[str, Decimal]:
    """Whose contracts an exercise made elsewhere was of, held to what each strategy has."""

    own = dict(AllocationEngine.shares_of(state.allocation, asset_id))
    for strategy_id, units in part.items():
        held = own.get(strategy_id, Decimal(0))
        if not 0 <= units <= held:
            raise RuntimeValidationError(
                f"{strategy_id}'s part of an exercise of {named}, {units}, is not of its {held}."
            )
    if sum(part.values(), Decimal(0)) != contracts:
        raise RuntimeValidationError(
            f"The parts of an exercise of {contracts} of {named} come to "
            f"{sum(part.values(), Decimal(0))}: together they say whose every contract was."
        )
    return {strategy_id: units for strategy_id, units in sorted(part.items()) if units}


def _refuse_exercise(
    state: ExecutionPipelineState, intent: Intent, timestamp: float, reason: str
) -> ExecutionPipelineState:
    """Record that ``intent`` was refused, in the strategy runtime's event log."""

    strategy = state.strategy
    refused = ExerciseRefused(
        event_id=str(new_id()),
        timestamp=timestamp,
        strategy_id=intent.strategy_id,
        asset_id=intent.instrument,
        contracts=intent.target,
        reason=reason,
    )
    return evolve(
        state, strategy=strategy.evolved(strategy.strategies, (*strategy.events, refused), ())
    )


def _resolve_option(
    state: ExecutionPipelineState,
    record: InstrumentRecord,
    terms: OptionTerms,
    economics: InstrumentEconomics,
    closing: Decimal,
    underlying_value: Decimal | None,
    timestamp: float,
    rates: FxRates,
    trade_id: str,
    parts: Mapping[str, Decimal] | None = None,
    *,
    instructed: bool = False,
) -> ExecutionPipelineState:
    """Exercise (``closing`` > 0) or assign (< 0) contracts by the option's terms.

    ``parts`` is whose contracts they are, when that is named -- a strategy
    exercising its own (FUT-014) -- rather than apportioned across every
    strategy holding the position.

    ``instructed`` is an exercise someone asked for -- scheduled, or a
    strategy's -- rather than an obligation: an assignment, or an expiry's
    automatic exercise. A delivery financed on margin (FUT-017) is booked for an
    obligation whatever it leaves, and the account's next margin check calls
    it; an instructed one is refused unless the account still meets its initial
    margin requirement afterwards -- financing extends no further than the
    declared terms do.
    """

    named = f"{record.symbol} on {record.exchange}"
    _require_settlement_value(state, terms, underlying_value, named)
    asset_id = record.asset_id
    parts = (
        _strategy_parts(AllocationEngine.shares_of(state.allocation, asset_id), closing)
        if parts is None
        else dict(parts)
    )
    cash_settled = terms.settlement is SettlementStyle.CASH
    packaged = bool(terms.basket) or terms.cash_per_contract != 0
    if cash_settled and packaged:
        if underlying_value is not None:
            raise RuntimeValidationError(
                f"{named} settles against a package of {len(terms.deliverables)} deliverables"
                + (" and cash" if terms.cash_per_contract else "")
                + ": one underlying value cannot state it. Its components are valued at the "
                "prices the run has observed for them."
            )
        plan = None
    elif cash_settled and underlying_value is None:
        raise RuntimeValidationError(
            f"{named} is cash-settled: its exercise pays the intrinsic value against the "
            "underlying's settlement value, which was not supplied."
        )
    if not cash_settled and underlying_value is not None:
        raise RuntimeValidationError(
            f"{named} is physically settled: the deliverable moves against the strike, and a "
            "settlement value would be read by nothing."
        )
    direction = Decimal("1") if terms.option_type is OptionType.CALL else Decimal("-1")
    delivered_units = ACCOUNTING_CONTEXT.multiply(
        ACCOUNTING_CONTEXT.multiply(direction, terms.deliverable.units), closing
    )
    plan = None
    financed = False
    if not cash_settled and not terms.is_single:
        # Refused before anything moves (FUT-016).
        plan = _package_plan(state, record, terms, economics, closing, timestamp, rates)
        financed = plan.financed
    elif not cash_settled:
        # Refused before anything moves.
        financed = _require_deliverable(
            state,
            record,
            terms.deliverable,
            delivered_units,
            terms.strike,
            economics.multiplier,
            timestamp,
        )[3]
    current = evolve(
        state, allocation=AllocationEngine.apply_lifecycle(state.allocation, asset_id, parts)
    )
    if cash_settled:
        if packaged:
            values, multipliers = _package_values(current, record, terms, timestamp)
            paid = terms.basket_intrinsic(values, multipliers, economics.multiplier)
        else:
            assert underlying_value is not None
            paid = terms.intrinsic(
                underlying_value,
                economics.multiplier,
                _deliverable_multiplier(current, record, terms.deliverable),
            )
        current = _lifecycle_fill(
            current,
            asset_id,
            -closing,
            paid,
            timestamp,
            record.currency,
            economics,
            parts,
            trade_id,
        )
    else:
        # The contracts are surrendered for nothing; the deliverable moves
        # against the strike.
        current = _lifecycle_fill(
            current,
            asset_id,
            -closing,
            Decimal("0"),
            timestamp,
            record.currency,
            economics,
            parts,
            trade_id,
        )
        if plan is not None:
            current = _book_package(current, record, plan, parts, timestamp, rates, trade_id)
            if financed and instructed:
                _require_initial_margin(current, record, timestamp, rates)
            return _after_book_change(current, current.portfolio, timestamp, rates)
        current = _deliver(
            current,
            record,
            terms.deliverable,
            {
                sid: ACCOUNTING_CONTEXT.multiply(
                    ACCOUNTING_CONTEXT.multiply(direction, terms.deliverable.units), part
                )
                for sid, part in parts.items()
            },
            delivered_units,
            terms.strike,
            economics.multiplier,
            timestamp,
            rates,
            f"DELIVERY-{trade_id}",
        )
        if financed and instructed:
            _require_initial_margin(current, record, timestamp, rates)
    return _after_book_change(current, current.portfolio, timestamp, rates)


def _require_initial_margin(
    state: ExecutionPipelineState, contract: InstrumentRecord, timestamp: float, rates: FxRates
) -> None:
    """Refuse an instructed exercise whose financed delivery leaves equity below initial margin.

    Read on the state the delivery produced, which is discarded with the refusal:
    nothing moves (FUT-017).
    """

    margin = margin_position(state, rates, timestamp)
    if margin is not None and margin.equity >= margin.initial:
        return
    named = f"{contract.symbol} on {contract.exchange}"
    detail = (
        "no position declares margin"
        if margin is None
        else f"equity {margin.equity} against an initial requirement of {margin.initial}"
    )
    raise RuntimeValidationError(
        f"Exercising {named} takes a delivery its cash does not cover, financed on margin, and "
        f"would leave {detail}: an exercise is financed only within the initial requirement."
    )
